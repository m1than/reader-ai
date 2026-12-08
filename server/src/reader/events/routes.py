"""The event routes (SRV-EVENTS FR-EVENTS-44, FR-EVENTS-45), declared as data for SRV-AUTH's ROUTERS.

`GET /api/events` is the SSE stream of the signed-in user's events, resumable by `Last-Event-ID` (a `pos`).
The `/api/dev/*` routes serve the stage-2 live check only: a loopback instance's owner (FR-EVENTS-45).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse, Response, StreamingResponse

from reader.api.http import Ctx, Route, error
from reader.auth import store
from reader.events.listener import Hub
from reader.events.registry import EventError
from reader.events.store import append
from reader.jobs.model import idempotency_key
from reader.jobs.queue import job_status_of

log = logging.getLogger("reader.events")

SESSION_RECHECK_S: float = 60.0  # FR-EVENTS-44; a module constant the tests may lower
KEEPALIVE_S: Final = 15.0  # structural: below common proxy idle timeouts; bounds a lost NOTIFY's delay
READ_BATCH: Final = 200  # structural: one read stays small; the stream loops until drained
MAX_STREAMS: Final = 8  # structural: a few tabs per user per api process
RETRY_MS: Final = 3000  # structural: EventSource reconnect delay
POS_MAX: Final = 2**63  # a Last-Event-ID at or above this is refused (FR-EVENTS-44)
NONCE_PATTERN: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
LAST_EVENT_ID: Final = re.compile(r"[0-9]{1,19}")  # ASCII digits only
SLEEP_SECONDS: Final = (1, 120)  # FR-EVENTS-45, the dev.sleep args bound (FR-EVENTS-46)


def _hub(ctx: Ctx) -> Hub:
    app = ctx.request.app
    hub: Hub | None = getattr(app.state, "events_hub", None)
    if hub is None:
        hub = Hub(ctx.engine)
        app.state.events_hub = hub
    return hub


def _start_requested(value: str) -> int | None:
    """None when the header is absent or empty; the position it names otherwise (400 when malformed)."""
    if value == "":
        return None
    if LAST_EVENT_ID.fullmatch(value) is None:
        raise ValueError("last_event_id_invalid")
    number = int(value)
    if number >= POS_MAX:
        raise ValueError("last_event_id_invalid")
    return number


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _message(row: Any) -> bytes:
    data = json.dumps(
        {
            "id": int(row.id),
            "pos": int(row.pos),
            "kind": row.kind,
            "payload": row.payload,
            "created_at": _iso(row.created_at),
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return f"id: {row.pos}\nevent: {row.kind}\ndata: {data}\n\n".encode()


async def _head(ctx: Ctx, owner: UUID) -> int:
    async with ctx.engine.connect() as conn:
        value = await conn.scalar(
            text("SELECT COALESCE(max(pos), 0) FROM events WHERE owner_id = CAST(:o AS uuid)"),
            {"o": str(owner)},
        )
    return int(value or 0)


async def _read(ctx: Ctx, owner: UUID, after: int) -> list[Any]:
    async with ctx.engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT id, pos, kind, payload, created_at FROM events"
                " WHERE owner_id = CAST(:o AS uuid) AND pos > :after ORDER BY pos LIMIT :n"
            ),
            {"o": str(owner), "after": after, "n": READ_BATCH},
        )
        return list(result.all())


async def _wait(flag: asyncio.Event, seconds: float) -> bool:
    try:
        await asyncio.wait_for(flag.wait(), seconds)
    except TimeoutError:
        return False
    return True


Release = Callable[[], Awaitable[None]]


def _slot_release(hub: Hub, owner: UUID) -> Release:
    """Gives back one of `owner`'s stream slots; idempotent, so the response and the body may both call it."""
    released = False

    async def release() -> None:
        nonlocal released
        if released:
            return
        released = True
        key = str(owner)
        hub.streams[key] -= 1
        if hub.streams[key] <= 0:
            del hub.streams[key]
        if not hub.streams:
            with contextlib.suppress(BaseException):
                await hub.listener.close()

    return release


class _Stream(StreamingResponse):
    """A stream response that gives its slot back when the response ends, even when the body never starts
    (a disconnect before the first chunk, FR-EVENTS-44): the body's finally cannot run then."""

    def __init__(self, content: AsyncIterator[bytes], release: Release, **kwargs: Any) -> None:
        super().__init__(content, **kwargs)
        self._release = release

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._release()


async def _stream(
    ctx: Ctx, hub: Hub, owner: UUID, cookie: str | None, requested: int | None, release: Release
) -> AsyncIterator[bytes]:
    """The body of one stream (FR-EVENTS-44): listener, wake flag, head, then read/wait until closed."""
    sent = 0
    reason = "closed"
    try:
        await hub.listener.ensure()
        flag = hub.listener.register(owner)
        try:
            head = await _head(ctx, owner)
            start = head if requested is None else min(requested, head)
            log.info("events stream open user=%s start=%d", owner, start)
            yield f"retry: {RETRY_MS}\n".encode()
            yield f"id: {start}\n\n".encode()
            after = start
            next_check = time.monotonic() + SESSION_RECHECK_S
            while True:
                flag.clear()
                while True:
                    rows = await _read(ctx, owner, after)
                    for row in rows:
                        yield _message(row)
                        sent += 1
                    if rows:
                        after = int(rows[-1].pos)
                    if len(rows) < READ_BATCH:
                        break
                if not await _wait(flag, KEEPALIVE_S):
                    await hub.listener.ensure()  # restart a dead listener; the reads above catch up
                    yield b": keepalive\n\n"
                if time.monotonic() >= next_check:
                    next_check = time.monotonic() + SESSION_RECHECK_S
                    if await store.session_user(ctx.engine, cookie) is None:
                        reason = "session_ended"
                        return
        finally:
            hub.listener.unregister(owner, flag)
    except asyncio.CancelledError:
        reason = "server_stop"
        raise
    except (SQLAlchemyError, OSError):
        reason = "database"
    finally:
        log.info("events stream close user=%s sent=%d reason=%s", owner, sent, reason)
        await release()


async def events(ctx: Ctx) -> Response:
    user = ctx.signed_in
    try:
        requested = _start_requested(ctx.request.headers.get("last-event-id", ""))
    except ValueError:
        return error(400, "last_event_id_invalid")
    hub = _hub(ctx)
    key = str(user.id)
    if hub.streams[key] >= MAX_STREAMS:
        return error(429, "too_many_streams")
    hub.streams[key] += 1
    release = _slot_release(hub, user.id)
    return _Stream(
        _stream(ctx, hub, user.id, ctx.session, requested, release),
        release,
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


# ---- dev routes (FR-EVENTS-45) ----------------------------------------------------------------------------


def _dev_refused(ctx: Ctx) -> Response | None:
    """The stage-2 live check's routes exist only on a loopback instance, for its owner: 404 otherwise."""
    if ctx.settings.rp_id != "localhost" or ctx.signed_in.role != "owner":
        return error(404, "not_found")
    return None


def _body_fields(body: Any, allowed: set[str], required: set[str]) -> dict[str, Any] | None:
    if not isinstance(body, dict) or not set(body) <= allowed or not required <= set(body):
        return None
    return body


def _nonce_ok(value: Any) -> bool:
    return isinstance(value, str) and NONCE_PATTERN.fullmatch(value) is not None


async def ping(ctx: Ctx) -> Response:
    if (refused := _dev_refused(ctx)) is not None:
        return refused
    fields = _body_fields(await ctx.json(), {"nonce"}, set())
    if fields is None or ("nonce" in fields and not _nonce_ok(fields["nonce"])):
        return error(400, "body_invalid")
    nonce = fields.get("nonce") or secrets.token_hex(8)
    try:
        async with ctx.engine.begin() as conn:
            event_id = await append(conn, "dev.ping", {"nonce": nonce}, owner_id=ctx.signed_in.id)
    except EventError:
        return error(400, "body_invalid")
    async with ctx.engine.connect() as conn:
        pos = await conn.scalar(text("SELECT pos FROM events WHERE id = :i"), {"i": event_id})
    return JSONResponse({"id": event_id, "pos": int(pos), "nonce": nonce}, status_code=201)


async def sleep(ctx: Ctx) -> Response:
    if (refused := _dev_refused(ctx)) is not None:
        return refused
    fields = _body_fields(await ctx.json(), {"seconds", "nonce"}, {"seconds", "nonce"})
    if fields is None or not _nonce_ok(fields["nonce"]):
        return error(400, "body_invalid")
    seconds = fields["seconds"]
    if type(seconds) is not int or not SLEEP_SECONDS[0] <= seconds <= SLEEP_SECONDS[1]:
        return error(400, "body_invalid")
    jobs = ctx.request.app.state.jobs
    if jobs is None:
        return error(503, "unavailable")
    args = {"owner_id": str(ctx.signed_in.id), "nonce": fields["nonce"], "seconds": seconds}
    result = await jobs.enqueue("dev.sleep", args)
    kind = jobs.catalog["dev.sleep"]
    key = idempotency_key(kind, kind.args.model_validate(args).model_dump(mode="json"))
    return JSONResponse({"result": result.kind, "key": key}, status_code=202)


async def sleep_status(ctx: Ctx) -> Response:
    if (refused := _dev_refused(ctx)) is not None:
        return refused
    nonce = ctx.request.path_params["nonce"]
    if not _nonce_ok(nonce):
        return error(400, "body_invalid")
    jobs = ctx.request.app.state.jobs
    if jobs is None:
        return error(503, "unavailable")
    owner = ctx.signed_in.id
    key = idempotency_key(jobs.catalog["dev.sleep"], {"owner_id": str(owner), "nonce": nonce})
    async with ctx.engine.connect() as conn:
        status = await job_status_of(conn, "dev.sleep", key)
        slept = await conn.scalar(
            text(
                "SELECT count(*) FROM events WHERE owner_id = CAST(:o AS uuid) AND kind = 'dev.slept'"
                " AND payload->>'nonce' = :n"
            ),
            {"o": str(owner), "n": nonce},
        )
    return JSONResponse({"status": status, "slept": int(slept or 0)})


ROUTES: tuple[Route, ...] = (
    Route("GET", "/api/events", "session", events),
    Route("POST", "/api/dev/ping", "session", ping),
    Route("POST", "/api/dev/sleep", "session", sleep),
    Route("GET", "/api/dev/sleep/{nonce}", "session", sleep_status),
)
