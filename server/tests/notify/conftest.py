"""Fixtures and helpers for the SRV-NOTIFY tests (spec/modules/SRV-NOTIFY.yaml: FR-NOTIFY-1..17,
INV-NOTIFY-1..3).

@trace FR-NOTIFY-11

The event half (`reader.events`, its migrations, `Jobs` on the `notify` queue) comes from
tests/events/conftest.py, re-exported here, so the [db] tests use the same OPS-DEPLOY Postgres. The modules
under test are reached only through `need()` inside test bodies: in the Red phase each test fails on its own
assertion ("does not exist yet"), never at collection.

The bot token of these tests is a canary (INV-NOTIFY-2): `BOT_TOKEN` must never appear in a log record, a
table, a job argument or a response. The Bot API is a fake: an httpx transport that records each request and
answers from a script.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import ModuleType
from typing import Any

import httpx

from events.conftest import (  # noqa: F401 (re-exported fixtures and helpers)
    api_client,
    execute,
    free_port,
    make_user,
    migrated_engine,
    need,
    pg,
    require_events,
    rows,
    scalar,
    served,
)
from jobs.conftest import Pg, anyio_backend, jobs_env, pg_container, target  # noqa: F401

BOT_TOKEN = "1234567:CANARY-bot-token-value"  # noqa: S105 (a canary, not a credential)
BOT_USERNAME = "reader_test_bot"
CHANNEL_REF = "secret://hostfile/telegram-bot-token"
TELEGRAM_BLOCK = f"""\
notifications:
  channels:
    - {{ kind: telegram, bot_token: {CHANNEL_REF}, bot_username: {BOT_USERNAME} }}
"""
CHANNELS_DICT: dict[str, Any] = {
    "channels": [{"kind": "telegram", "bot_token": CHANNEL_REF, "bot_username": BOT_USERNAME}],
}
CHAT_ID = 424242


def require_notify(name: str) -> ModuleType:
    """Import a module of SRV-NOTIFY; a missing one fails the calling test by name."""
    return need(name)


def notify_config() -> Any:
    return require_notify("reader.notify.config")


def adapters() -> Any:
    return require_notify("reader.notify.adapters").ADAPTERS


def secret(value: str = BOT_TOKEN) -> Any:
    from reader.config import Secret

    return Secret(value)


@dataclass
class BotApi:
    """A fake Telegram Bot API: each call is recorded. `by_method` gives a method its own answer (a callable
    is called with the request body and returns the answer); otherwise `answers` are consumed in order, the
    last one repeats. An answer is `(status, json_body)`, `("raw", text)` for a non-JSON body, or an exception
    to raise."""

    answers: list[Any] = field(default_factory=lambda: [(200, {"ok": True, "result": {"message_id": 1}})])
    by_method: dict[str, Any] = field(default_factory=dict)
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content) if request.content else {}
        self.calls.append((method, body))
        if method in self.by_method:
            answer = self.by_method[method]
            answer = answer(body) if callable(answer) else answer
        else:
            answer = self.answers[0] if len(self.answers) == 1 else self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        status, payload = answer
        if status == "raw":
            return httpx.Response(200, content=str(payload).encode())
        return httpx.Response(status, json=payload)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def sent_texts(self) -> list[str]:
        return [body["text"] for method, body in self.calls if method == "sendMessage"]


def deps_for(bot: BotApi | None = None, channels: dict[str, Any] | None = None) -> Any:
    """The `Deps` of SRV-NOTIFY's jobs (FR-NOTIFY-11): parsed channels, a resolver, ADAPTERS, the fake
    transport. `jobs` is None: the handlers enqueue through the process's running `Jobs` (the one `jobs_env`
    builds)."""
    jobs_mod = require_notify("reader.notify.jobs")
    parsed = notify_config().parse_channels(channels or CHANNELS_DICT, adapters=adapters())
    return jobs_mod.Deps(
        channels=parsed,
        resolve=lambda _ref: secret(),
        adapters=adapters(),
        transport=(bot or BotApi()).transport(),
        jobs=None,
    )


def notify_kinds(bot: BotApi | None = None, channels: dict[str, Any] | None = None) -> Any:
    jobs_mod = require_notify("reader.notify.jobs")
    return jobs_mod.make_kinds(deps_for(bot, channels))


@asynccontextmanager
async def serving_env(pg: Pg, kinds: list[Any]) -> AsyncIterator[Any]:  # noqa: F811 (the imported fixture)
    """`jobs_env` (a migrated database and a real `Jobs` on the `notify` lane, FR-EVENTS-49) with `kinds`.
    `running()` returns the env's `Jobs` while the env is open, as it does while a worker serves
    (FR-EVENTS-1): the handlers enqueue follow-up jobs through it (deps.jobs is None)."""
    import procrastinate.periodic as periodic

    import reader.jobs.worker as worker

    async with jobs_env(pg, kinds=kinds, lane="notify") as env:
        # No periodic tick in these envs: each pump is run by `run_pump`. The tick a worker starts would
        # enqueue the current minute's pump, which relays rows of the test's own run and takes that minute's
        # slot key.
        env.app.periodic_registry = periodic.PeriodicRegistry()
        worker._RUNNING[0] = env.jobs
        try:
            yield env
        finally:
            worker._RUNNING[0] = None


@asynccontextmanager
async def notify_env(
    pg: Pg,  # noqa: F811 (the imported fixture)
    bot: BotApi | None = None,
    channels: dict[str, Any] | None = None,
) -> AsyncIterator[Any]:
    """`serving_env` with SRV-NOTIFY's two kinds."""
    async with serving_env(pg, list(notify_kinds(bot, channels))) as env:
        yield env


async def publish(env: Any, event_id: int, bypass: bool = False) -> list[Any]:
    """Fan an event out on its own transaction, commit, then dispatch (what the emitting caller and the test
    notification do, FR-NOTIFY-10 and FR-NOTIFY-12)."""
    delivery = require_notify("reader.notify.delivery")
    async with env.engine.begin() as conn:
        rows = await delivery.fanout(conn, event_id=event_id, bypass=bypass)
    await delivery.dispatch(env.jobs, rows)
    return list(rows)


async def link_chat(engine: Any, owner: Any, chat_id: int = CHAT_ID) -> None:
    """A committed telegram link for `owner` (as FR-NOTIFY-6 leaves it)."""
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO notify_links (owner_id, channel, address, linked_at)"
                " VALUES (:o, 'telegram', :a, now())"
            ),
            {"o": owner, "a": str(chat_id)},
        )


def now_utc() -> datetime:
    return datetime.now(UTC)


def slot_now() -> int:
    """The pump's slot for this minute: epoch minutes (FR-NOTIFY-11 b)."""
    return int(now_utc().timestamp() // 60)


async def run_pump(env: Any, slot: int | None = None) -> None:
    """Enqueue `notify.pump` for a slot and run the lane until it is empty (the env has no periodic tick)."""
    await env.jobs.enqueue("notify.pump", {"slot": slot_now() if slot is None else slot})
    await env.work()


def update_for(
    update_id: int, text: str, *, date: datetime, chat_type: str = "private", chat_id: int = CHAT_ID
) -> Any:
    """One getUpdates entry: a message from `chat_id`, dated `date` (REF-NOTIFY-2's Update and Message)."""
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "date": int(date.timestamp()),
            "chat": {"id": chat_id, "type": chat_type},
            "text": text,
        },
    }


async def append_test_event(engine: Any, owner: Any) -> int:
    """A committed `notify.test` event for `owner` (the kind a test notification appends)."""
    events = require_events()
    async with engine.begin() as conn:
        return int(await events.append(conn, "notify.test", {}, owner_id=owner))

