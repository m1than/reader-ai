"""The notification routes (SRV-NOTIFY FR-NOTIFY-5, -7, -8, -12, -13), declared as data for SRV-AUTH's
ROUTERS.

The declared channels are parsed per request from the settings' `notifications` mapping (SRV-CONFIG
FR-CONFIG-32); a section that does not parse answers 503 `notifications_invalid` (the code only). Nothing
here reads the bot token.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import zoneinfo
from datetime import datetime, time
from typing import Any, Final

from sqlalchemy import text
from starlette.responses import JSONResponse, Response

from reader.api.http import Ctx, Route, error
from reader.events.store import append, newest_of
from reader.notify import adapters as adapters_module
from reader.notify.config import Channel, Channels, NotifyConfigError, notifiable_kinds, parse_channels
from reader.notify.delivery import Delivery, dispatch, fanout
from reader.notify.events import NOTIFY_TEST
from reader.notify.port import Adapter

LINK_TTL_S: Final = 600  # FR-NOTIFY-5; structural: the user opens the link right after asking for it
TEST_SPACING_S: Final = 10  # FR-NOTIFY-12; structural: stops a held button from flooding the chat
TIME_PATTERN: Final = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
PREFS_KEYS: Final = frozenset({"events", "quiet_hours"})
QUIET_KEYS: Final = frozenset({"start", "end", "timezone"})


def _declared(ctx: Ctx) -> Channels | None:
    """The declared channels, or None when the `notifications` section does not parse (answered as 503)."""
    try:
        return parse_channels(ctx.settings.notifications, adapters=adapters_module.ADAPTERS)
    except NotifyConfigError:
        return None


def _invalid() -> JSONResponse:
    return error(503, "notifications_invalid")


def _channel_named(channels: Channels, name: str) -> Channel | None:
    return next((channel for channel in channels if channel.kind == name), None)


def _adapter_named(name: str) -> Adapter | None:
    return next((adapter for adapter in adapters_module.ADAPTERS if adapter.kind == name), None)


def _iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()


async def get_settings(ctx: Ctx) -> Response:
    channels = _declared(ctx)
    if channels is None:
        return _invalid()
    owner = ctx.signed_in.id
    async with ctx.engine.connect() as conn:
        link_rows = await conn.execute(
            text("SELECT channel, linked_at FROM notify_links WHERE owner_id = :o"), {"o": owner}
        )
        links = {str(row.channel): row.linked_at for row in link_rows.all()}
        prefs = (
            await conn.execute(
                text("SELECT events, quiet_start, quiet_end, timezone FROM notify_prefs WHERE owner_id = :o"),
                {"o": owner},
            )
        ).first()
        entries: list[dict[str, Any]] = []
        for channel in channels:
            last = (
                await conn.execute(
                    text(
                        "SELECT state, error_code, COALESCE(sent_at, created_at) AS at FROM notify_deliveries"
                        " WHERE owner_id = :o AND channel = :c ORDER BY created_at DESC LIMIT 1"
                    ),
                    {"o": owner, "c": channel.kind},
                )
            ).first()
            adapter = _adapter_named(channel.kind)
            latest = None if last is None else {
                "state": last.state,
                "error_code": last.error_code,
                "at": _iso(last.at),
            }
            entries.append(
                {
                    "channel": channel.kind,
                    "linkable": adapter is not None and adapter.link_url is not None,
                    "linked": channel.kind in links,
                    "linked_at": _iso(links.get(channel.kind)),
                    "last": latest,
                }
            )
    quiet = None
    if prefs is not None and prefs.quiet_start is not None:
        quiet = {
            "start": prefs.quiet_start.strftime("%H:%M"),
            "end": prefs.quiet_end.strftime("%H:%M"),
            "timezone": prefs.timezone,
        }
    events = None if prefs is None or prefs.events is None else list(prefs.events)
    return JSONResponse(
        {
            "channels": entries,
            "prefs": {"events": events, "quiet_hours": quiet},
            "event_kinds": _event_kinds(),
        }
    )


async def link(ctx: Ctx) -> Response:
    channels = _declared(ctx)
    if channels is None:
        return _invalid()
    name = str(ctx.request.path_params["channel"])
    channel = _channel_named(channels, name)
    if channel is None:
        return error(404, "channel_unknown")
    adapter = _adapter_named(name)
    if adapter is None or adapter.link_url is None:
        return error(409, "not_linkable")
    token = secrets.token_urlsafe(24)  # 32 characters, 192 bits (SRV-NOTIFY bounds)
    owner = ctx.signed_in.id
    async with ctx.engine.begin() as conn:
        await conn.execute(
            text(
                "DELETE FROM notify_link_tokens"
                " WHERE owner_id = :o AND channel = :c AND consumed_at IS NULL"
            ),
            {"o": owner, "c": name},
        )
        expires_at = (
            await conn.execute(
                text(
                    "INSERT INTO notify_link_tokens (token_sha256, owner_id, channel, created_at, expires_at)"
                    " VALUES (:h, :o, :c, now(), now() + make_interval(secs => :s)) RETURNING expires_at"
                ),
                {"h": hashlib.sha256(token.encode("utf-8")).digest(), "o": owner, "c": name, "s": LINK_TTL_S},
            )
        ).scalar_one()
    return JSONResponse(
        {"url": adapter.link_url(channel.config, token), "expires_at": _iso(expires_at)}, status_code=201
    )


async def unlink(ctx: Ctx) -> Response:
    channels = _declared(ctx)
    if channels is None:
        return _invalid()
    name = str(ctx.request.path_params["channel"])
    if _channel_named(channels, name) is None:
        return error(404, "channel_unknown")
    owner = ctx.signed_in.id
    async with ctx.engine.begin() as conn:
        removed = (
            await conn.execute(
                text("DELETE FROM notify_links WHERE owner_id = :o AND channel = :c RETURNING channel"),
                {"o": owner, "c": name},
            )
        ).first()
        if removed is None:
            return error(404, "not_linked")
        await conn.execute(
            text(
                "UPDATE notify_deliveries SET state = 'dropped', error_code = 'unlinked'"
                " WHERE owner_id = :o AND channel = :c AND state = 'pending'"
            ),
            {"o": owner, "c": name},
        )
    return Response(status_code=204)


def _event_kinds() -> list[str]:
    """FR-NOTIFY-13's `event_kinds`: the notifiable kinds except `notify.test` (no filter affects it)."""
    return [kind for kind in notifiable_kinds() if kind != NOTIFY_TEST]


def _valid_events(value: Any) -> bool:
    kinds = _event_kinds()
    return isinstance(value, list) and all(isinstance(kind, str) and kind in kinds for kind in value)


def _quiet_problem(value: Any) -> str | None:
    """The code of a refused `quiet_hours` value, or None when it is valid (FR-NOTIFY-8)."""
    if not isinstance(value, dict) or set(value) != QUIET_KEYS:
        return "quiet_hours_invalid"
    start, end, zone = value["start"], value["end"], value["timezone"]
    if not isinstance(start, str) or not isinstance(end, str) or TIME_PATTERN.fullmatch(start) is None:
        return "quiet_hours_invalid"
    if TIME_PATTERN.fullmatch(end) is None or start == end:
        return "quiet_hours_invalid"
    if not isinstance(zone, str) or zone not in zoneinfo.available_timezones():
        return "timezone_invalid"
    return None


async def put_prefs(ctx: Ctx) -> Response:
    body = await ctx.json()
    if not isinstance(body, dict) or set(body) != PREFS_KEYS:
        return error(400, "body_invalid")
    events, quiet = body["events"], body["quiet_hours"]
    if events is not None:
        if not isinstance(events, list):
            return error(400, "body_invalid")
        if not _valid_events(events):
            return error(400, "event_unknown")
    if quiet is not None:
        problem = _quiet_problem(quiet)
        if problem is not None:
            return error(400, problem)
    owner = ctx.signed_in.id
    async with ctx.engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO notify_prefs (owner_id, events, quiet_start, quiet_end, timezone, updated_at)"
                " VALUES (:o, CAST(:e AS text[]), CAST(:s AS time), CAST(:n AS time), :z, now())"
                " ON CONFLICT (owner_id) DO UPDATE SET events = excluded.events,"
                " quiet_start = excluded.quiet_start, quiet_end = excluded.quiet_end,"
                " timezone = excluded.timezone, updated_at = now()"
            ),
            {
                "o": owner,
                "e": events,
                # asyncpg binds a `time` parameter only as a time object; the pattern check above holds the format.
                "s": None if quiet is None else time.fromisoformat(quiet["start"]),
                "n": None if quiet is None else time.fromisoformat(quiet["end"]),
                "z": None if quiet is None else quiet["timezone"],
            },
        )
    return JSONResponse({"events": events, "quiet_hours": quiet})


async def send_test(ctx: Ctx) -> Response:
    channels = _declared(ctx)
    if channels is None:
        return _invalid()
    owner = ctx.signed_in.id
    declared = {channel.kind for channel in channels}
    async with ctx.engine.begin() as conn:
        link_rows = await conn.execute(
            text("SELECT channel FROM notify_links WHERE owner_id = :o"), {"o": owner}
        )
        if not {str(row.channel) for row in link_rows.all()} & declared:
            return error(409, "no_channel")
        newest = await newest_of(conn, owner, NOTIFY_TEST)
        now: datetime = (await conn.execute(text("SELECT now()"))).scalar_one()
        if newest is not None and (now - newest.created_at).total_seconds() < TEST_SPACING_S:
            return error(429, "too_soon")
        event_id = await append(conn, NOTIFY_TEST, {}, owner_id=owner)
        rows: list[Delivery] = await fanout(conn, event_id=event_id, bypass=True)
    await dispatch(ctx.request.app.state.jobs, rows)
    written = sorted(row.channel for row in rows if row.channel in declared)
    return JSONResponse({"event_id": event_id, "channels": written}, status_code=202)


ROUTES: Final[tuple[Route, ...]] = (
    Route("GET", "/api/notifications", "session", get_settings),
    Route("POST", "/api/notifications/test", "session", send_test),
    Route("PUT", "/api/notifications/prefs", "session", put_prefs),
    Route("POST", "/api/notifications/{channel}/link", "session", link),
    Route("DELETE", "/api/notifications/{channel}", "session", unlink),
)
