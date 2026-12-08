"""SRV-NOTIFY's job kinds (FR-NOTIFY-6, FR-NOTIFY-11; SRV-EVENTS KIND_MODULES): `notify.deliver`, one
send of one delivery row, and `notify.pump`, the per-minute pump that pulls Telegram links, expires,
relays and cleans up.

Both are on queue `notify`, served only by the notify lane (SRV-EVENTS FR-EVENTS-49). Logs carry ids,
states and codes, never a token, a chat id, an address or a message text (FR-NOTIFY-15).
"""

from __future__ import annotations

import asyncio
import functools
import hashlib
import logging
import re
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, TypeIs

import httpx
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

import reader.jobs as jobs_package
from reader.events.store import append, event_of
from reader.jobs.model import JobContext, JobKind
from reader.notify.adapters import ADAPTERS
from reader.notify.config import Channel, Channels, served
from reader.notify.delivery import DELIVER_KIND
from reader.notify.events import NOTIFY_LINKED, NOTIFY_TEST
from reader.notify.messages import DEADLINE_FIELDS, MESSAGES, fit_length
from reader.notify.port import Adapter, DeliveryError, Notifier, Resolve
from reader.notify.telegram import TelegramNotifier

log = logging.getLogger("reader.notify.jobs")
QUEUE: Final = "notify"
PUMP_KIND: Final = "notify.pump"
PUMP_CRON: Final = "* * * * *"
RETENTION_S: Final = 86_400  # FR-NOTIFY-11: finished key rows of both kinds are kept a day (FR-EVENTS-48)
DELIVER_ATTEMPTS: Final = 3  # SRV-EVENTS FR-EVENTS-6 default
DELIVER_TIMEOUT_S: Final = 30.0
PUMP_TIMEOUT_S: Final = 30.0
# above notify.deliver's 0: a pump waits only for the running delivery (FR-NOTIFY-11)
PUMP_PRIORITY: Final = 100
STALE_SLOT_MIN: Final = 5  # structural: a backlog of ticks after the lane was down collapses to one run
PULL_DEADLINE_S: Final = 15.0  # structural: below the pump's 30 s, so an overrun is a logged `network`
CONFIRM_DEADLINE_S: Final = 5.0  # structural: all of one pump's confirmations together
RELAY_BATCH: Final = 200  # structural: far above v1's notifications per minute
CONFIRMATION: Final = "Готово: этот чат будет получать уведомления reader-ai."  # FR-NOTIFY-6 text
START: Final = re.compile(r"/start ([A-Za-z0-9_-]{32})")


class DeliveryTransient(Exception):
    """A transient send failure; SRV-EVENTS retries the job (FR-EVENTS-6). `code` is fixed text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DeliverArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_id: uuid.UUID
    event_id: int
    channel: str


class PumpArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot: int


@dataclass(frozen=True)
class Deps:
    """The handlers' seams (FR-NOTIFY-11): the lane's channels, the secret resolver, the adapter registry, an
    optional HTTP transport (tests), and the `Jobs` to enqueue through (None: `reader.jobs.running()`)."""

    channels: Channels
    resolve: Resolve
    adapters: Sequence[Adapter]
    transport: httpx.AsyncBaseTransport | None
    jobs: Any = None


def default_deps() -> Deps:
    """The notify lane's deps, read when a handler runs (never at import): the channels and secrets that
    `serving_secrets` kept at start."""
    channels, secrets = served()
    return Deps(channels=channels, resolve=lambda ref: secrets[ref], adapters=ADAPTERS, transport=None)


def _deps(deps: Deps | Callable[[], Deps]) -> Deps:
    return deps if isinstance(deps, Deps) else deps()


def _jobs(deps: Deps) -> Any:
    return deps.jobs if deps.jobs is not None else jobs_package.running()


def _adapter(deps: Deps, kind: str) -> Adapter | None:
    return next((adapter for adapter in deps.adapters if adapter.kind == kind), None)


def _channel(deps: Deps, kind: str) -> Channel | None:
    return next((channel for channel in deps.channels if channel.kind == kind), None)


def _build(
    adapter: Adapter, config: Any, resolve: Resolve, transport: httpx.AsyncBaseTransport | None
) -> Notifier:
    if transport is None:
        return adapter.build(config, resolve)
    return adapter.build(config, resolve, transport)  # a test seam; adapters without it are built without one


def _is_int(value: object) -> TypeIs[int]:
    return isinstance(value, int) and not isinstance(value, bool)


_LOCK_SQL: Final = text(
    "SELECT state, not_before > now() AS early, not_before < now() - interval '24 hours' AS expired,"
    " now() AS clock FROM notify_deliveries WHERE owner_id = :o AND event_id = :e AND channel = :c FOR UPDATE"
)
_LINK_OF_SQL: Final = text("SELECT address FROM notify_links WHERE owner_id = :o AND channel = :c")
_SET_SENT_SQL: Final = text(
    "UPDATE notify_deliveries SET state = 'sent', sent_at = now(), error_code = NULL"
    " WHERE owner_id = :o AND event_id = :e AND channel = :c AND state = 'pending'"
)
_SET_SQL: Final = text(
    "UPDATE notify_deliveries SET state = :s, error_code = :code"
    " WHERE owner_id = :o AND event_id = :e AND channel = :c AND state = 'pending'"
)


def _log_outcome(args: DeliverArgs, outcome: str, code: str | None = None) -> None:
    log.info(
        "notify deliver owner=%s event=%s channel=%s outcome=%s code=%s",
        args.owner_id,
        args.event_id,
        args.channel,
        outcome,
        code or "-",
    )


async def _set_row(conn: AsyncConnection, args: DeliverArgs, state: str, code: str | None) -> None:
    key = {"o": args.owner_id, "e": args.event_id, "c": args.channel}
    if state == "sent":
        await conn.execute(_SET_SENT_SQL, key)
    else:
        await conn.execute(_SET_SQL, {**key, "s": state, "code": code})


async def run_deliver(
    deps: Deps | Callable[[], Deps], args: DeliverArgs, conn: AsyncConnection, ctx: JobContext
) -> None:
    """One send of one pending row (FR-NOTIFY-11 a). The row is locked across the send."""
    del ctx
    d = _deps(deps)
    row = (await conn.execute(_LOCK_SQL, {"o": args.owner_id, "e": args.event_id, "c": args.channel})).first()
    if row is None or row.state != "pending":
        return
    if row.early:
        await _set_row(conn, args, "failed", "early")
        _log_outcome(args, "failed", "early")
        return
    if row.expired:
        await _set_row(conn, args, "dropped", "expired")
        _log_outcome(args, "dropped", "expired")
        return
    # the committed event (FR-EVENTS-42), read before the channel checks (FR-NOTIFY-11 B4)
    event = await event_of(conn, args.event_id)
    if event is None:
        await _set_row(conn, args, "dropped", "event_unknown")
        _log_outcome(args, "dropped", "event_unknown")
        return
    deadline = DEADLINE_FIELDS.get(str(event.kind))
    if deadline is not None and datetime.fromisoformat(str(event.payload[deadline])) <= row.clock:
        # a cue held past its window is never delivered late
        await _set_row(conn, args, "dropped", "past_window")
        _log_outcome(args, "dropped", "past_window")
        return
    channel = _channel(d, args.channel)
    if channel is None:
        await _set_row(conn, args, "dropped", "channel_undeclared")
        _log_outcome(args, "dropped", "channel_undeclared")
        return
    link = (await conn.execute(_LINK_OF_SQL, {"o": args.owner_id, "c": args.channel})).first()
    if link is None:
        await _set_row(conn, args, "dropped", "unlinked")
        _log_outcome(args, "dropped", "unlinked")
        return
    kind = str(event.kind)
    if kind != NOTIFY_TEST and kind not in channel.events:  # the test notification is never filtered
        await _set_row(conn, args, "dropped", "channel_filtered")
        _log_outcome(args, "dropped", "channel_filtered")
        return
    adapter = _adapter(d, args.channel)
    if adapter is None or kind not in MESSAGES:
        await _set_row(conn, args, "failed", "channel_unavailable")
        _log_outcome(args, "failed", "channel_unavailable")
        return
    body = fit_length(MESSAGES[kind].format_map(dict(event.payload)))
    try:
        async with AsyncExitStack() as stack:
            notifier = _build(adapter, channel.config, d.resolve, d.transport)
            if isinstance(notifier, AbstractAsyncContextManager):
                await stack.enter_async_context(notifier)
            await notifier.send(str(link.address), body)
    except DeliveryError as error:
        if error.transient:
            _log_outcome(args, "retry", error.code)
            raise DeliveryTransient(error.code) from None
        await _set_row(conn, args, "failed", error.code)
        _log_outcome(args, "failed", error.code)
        return
    await _set_row(conn, args, "sent", None)
    _log_outcome(args, "sent")


# ---- the pump (FR-NOTIFY-6, FR-NOTIFY-11 b) ----------------------------------------------------------


_MINUTE_SQL: Final = text("SELECT floor(extract(epoch FROM now()) / 60)::bigint")
_WAITING_SQL: Final = text(
    "SELECT 1 FROM notify_link_tokens WHERE channel = 'telegram' AND consumed_at IS NULL"
    " AND expires_at > now() - interval '120 seconds' LIMIT 1"
)
_OFFSET_SQL: Final = text(
    "SELECT update_offset, updated_at < now() - interval '24 hours' AS stale"
    " FROM notify_telegram_state WHERE id = 1"
)
_TOKEN_SQL: Final = text(
    "SELECT owner_id, expires_at FROM notify_link_tokens"
    " WHERE token_sha256 = :h AND channel = 'telegram' AND consumed_at IS NULL"
)
_CONSUME_SQL: Final = text(
    "UPDATE notify_link_tokens SET consumed_at = now()"
    " WHERE token_sha256 = :h AND consumed_at IS NULL"
)
_LINK_SQL: Final = text(
    "INSERT INTO notify_links (owner_id, channel, address, linked_at)"
    " VALUES (:o, 'telegram', :a, now())"
    " ON CONFLICT (owner_id, channel)"
    " DO UPDATE SET address = excluded.address, linked_at = excluded.linked_at"
)
_STATE_SQL: Final = text(
    "INSERT INTO notify_telegram_state (id, update_offset, updated_at) VALUES (1, :u, now())"
    " ON CONFLICT (id) DO UPDATE SET update_offset = excluded.update_offset, updated_at = now()"
)
_EXPIRE_SQL: Final = text(
    "UPDATE notify_deliveries SET state = 'dropped', error_code = 'expired'"
    " WHERE state = 'pending' AND not_before < now() - interval '24 hours'"
)
_DUE_SQL: Final = text(
    "SELECT owner_id, event_id, channel FROM notify_deliveries"
    " WHERE state = 'pending' AND not_before <= now() ORDER BY not_before LIMIT :limit"
)
_TOKENS_SQL: Final = text(
    "DELETE FROM notify_link_tokens WHERE (consumed_at IS NOT NULL OR expires_at < now())"
    " AND created_at < now() - interval '1 day'"
)


def pump_slot(moment: datetime) -> Mapping[str, Any]:
    return {"slot": int(moment.timestamp()) // 60}


def _valid_updates(result: object) -> bool:
    return isinstance(result, list) and all(
        isinstance(update, dict) and _is_int(update.get("update_id")) for update in result
    )


async def _consume(conn: AsyncConnection, update: Mapping[str, Any]) -> str | None:
    """Link the chat of one `/start <token>` update (FR-NOTIFY-6); the chat id when it linked, else None."""
    message = update.get("message")
    if not isinstance(message, dict):
        return None
    chat, body, date = message.get("chat"), message.get("text"), message.get("date")
    if not isinstance(chat, dict) or chat.get("type") != "private" or not _is_int(chat.get("id")):
        return None
    if not isinstance(body, str) or not _is_int(date):
        return None
    match = START.fullmatch(body)
    if match is None:
        return None
    digest = hashlib.sha256(match.group(1).encode("utf-8")).digest()
    token = (await conn.execute(_TOKEN_SQL, {"h": digest})).first()
    if token is None or int(date) > token.expires_at.timestamp():
        return None
    consumed = await conn.execute(_CONSUME_SQL, {"h": digest})
    if consumed.rowcount != 1:  # a token links at most once (INV-NOTIFY-3)
        return None
    owner = uuid.UUID(str(token.owner_id))
    address = str(chat["id"])
    await conn.execute(_LINK_SQL, {"o": owner, "a": address})
    await append(conn, NOTIFY_LINKED, {"channel": "telegram"}, owner_id=owner)
    return address


async def _pull(conn: AsyncConnection, notifier: TelegramNotifier) -> tuple[int, list[str]]:
    """One getUpdates call (FR-NOTIFY-6): returns (updates pulled, chats newly linked)."""
    if (await conn.execute(_WAITING_SQL)).first() is None:
        return 0, []
    body: dict[str, Any] = {"limit": 100, "timeout": 0, "allowed_updates": ["message"]}
    state = (await conn.execute(_OFFSET_SQL)).first()
    if state is not None and not state.stale:
        body["offset"] = int(state.update_offset)
    try:
        async with asyncio.timeout(PULL_DEADLINE_S):
            result = await notifier.call("getUpdates", body)
    except TimeoutError:
        log.warning("notify pump pull failed code=network")
        return 0, []
    except DeliveryError as error:
        log.warning("notify pump pull failed code=%s", error.code)
        return 0, []
    if not _valid_updates(result):
        log.warning("notify pump pull failed code=bad_response")
        return 0, []
    if not result:
        return 0, []
    try:
        async with conn.begin_nested():
            linked: list[str] = []
            for update in result:
                address = await _consume(conn, update)
                if address is not None:
                    linked.append(address)
            await conn.execute(_STATE_SQL, {"u": int(result[-1]["update_id"]) + 1})
    except Exception as failure:  # the savepoint is rolled back; the pump's other steps continue
        log.warning("notify pump pull failed code=%s", type(failure).__name__)
        return 0, []
    return len(result), linked


async def _savepoint[R](
    conn: AsyncConnection, step: str, work: Callable[[], Awaitable[R]], default: R
) -> R:
    """One pump step in its own SAVEPOINT: a database failure rolls back that step only (FR-NOTIFY-11 b)."""
    try:
        async with conn.begin_nested():
            return await work()
    except Exception as failure:
        log.warning("notify pump step=%s failed code=%s", step, type(failure).__name__)
        return default


async def _expire(conn: AsyncConnection) -> int:
    return int((await conn.execute(_EXPIRE_SQL)).rowcount)


async def _relay(conn: AsyncConnection, jobs: Any) -> int:
    """Enqueue `notify.deliver` for each pending due row; a dead or already-done key fails the row."""
    relayed = 0
    for row in (await conn.execute(_DUE_SQL, {"limit": RELAY_BATCH})).all():
        args = {"owner_id": str(row.owner_id), "event_id": int(row.event_id), "channel": str(row.channel)}
        try:
            result = await jobs.enqueue(DELIVER_KIND, args)
        except Exception as failure:  # the row is skipped; the next pump retries it
            log.warning("notify pump relay failed code=%s", type(failure).__name__)
            continue
        if result.kind in ("dead", "already_done"):
            code = "exhausted" if result.kind == "dead" else "orphaned"
            failed = {"o": row.owner_id, "e": row.event_id, "c": row.channel, "s": "failed", "code": code}
            await conn.execute(_SET_SQL, failed)
        else:
            relayed += 1
    return relayed


async def _tokens(conn: AsyncConnection) -> int:
    return int((await conn.execute(_TOKENS_SQL)).rowcount)


async def _telegram(deps: Deps, stack: AsyncExitStack) -> TelegramNotifier | None:
    """The Telegram notifier for this pump, closed with the pump; None when Telegram is not declared."""
    channel, adapter = _channel(deps, "telegram"), _adapter(deps, "telegram")
    if channel is None or adapter is None:
        return None
    try:
        notifier = _build(adapter, channel.config, deps.resolve, deps.transport)
    except DeliveryError as error:
        log.warning("notify pump build failed code=%s", error.code)
        return None
    if not isinstance(notifier, TelegramNotifier):
        return None
    return await stack.enter_async_context(notifier)


async def _confirm(notifier: TelegramNotifier | None, addresses: list[str]) -> None:
    """Confirm each new link under one bound; a failure never undoes a link (FR-NOTIFY-6)."""
    if notifier is None or not addresses:
        return
    try:
        async with asyncio.timeout(CONFIRM_DEADLINE_S):
            for address in addresses:
                try:
                    await notifier.send(address, CONFIRMATION)
                except DeliveryError as error:
                    log.warning("notify pump confirmation failed code=%s", error.code)
    except TimeoutError:
        log.warning("notify pump confirmation failed code=network")


async def run_pump(
    deps: Deps | Callable[[], Deps], args: PumpArgs, conn: AsyncConnection, ctx: JobContext
) -> None:
    """The per-minute pump, in the order of FR-NOTIFY-11 b: pull, expire, relay, clean up, confirm."""
    del ctx
    d = _deps(deps)
    minute = int((await conn.execute(_MINUTE_SQL)).scalar_one())
    if args.slot < minute - STALE_SLOT_MIN:
        return
    async with AsyncExitStack() as stack:
        notifier = await _telegram(d, stack)
        pulled: int = 0
        linked: list[str] = []
        if notifier is not None:
            pull_default: tuple[int, list[str]] = (0, [])
            pulled, linked = await _savepoint(
                conn, "pull", lambda: _pull(conn, notifier), pull_default
            )
        expired = await _savepoint(conn, "expire", lambda: _expire(conn), 0)
        relayed = await _savepoint(conn, "relay", lambda: _relay(conn, _jobs(d)), 0)
        await _savepoint(conn, "tokens", lambda: _tokens(conn), 0)
        await _confirm(notifier, linked)
    log.info("notify pump expired=%d relayed=%d pulled=%d linked=%d", expired, relayed, pulled, len(linked))


def make_kinds(deps: Deps | Callable[[], Deps]) -> tuple[JobKind, JobKind]:
    """The two kinds, their handlers bound to `deps` (a Deps, or a function that returns one at run time)."""
    return (
        JobKind(
            name=DELIVER_KIND,
            queue=QUEUE,
            args=DeliverArgs,
            key=("owner_id", "event_id", "channel"),
            handler=functools.partial(run_deliver, deps),
            max_attempts=DELIVER_ATTEMPTS,
            transient=(DeliveryTransient,),
            timeout_s=DELIVER_TIMEOUT_S,
            priority=0,
            key_retention_s=RETENTION_S,
        ),
        JobKind(
            name=PUMP_KIND,
            queue=QUEUE,
            args=PumpArgs,
            key=("slot",),
            handler=functools.partial(run_pump, deps),
            max_attempts=1,
            transient=(),
            timeout_s=PUMP_TIMEOUT_S,
            priority=PUMP_PRIORITY,
            traced=False,  # as obs.health: no root span per minute
            periodic=(PUMP_CRON, pump_slot),
            key_retention_s=RETENTION_S,
        ),
    )


JOB_KINDS: Final = make_kinds(default_deps)  # SRV-EVENTS KIND_MODULES (paired, FR-EVENTS-1)
