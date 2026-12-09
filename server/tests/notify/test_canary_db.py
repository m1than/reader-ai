"""SRV-NOTIFY [db]: the bot-token canary (INV-NOTIFY-2). The token and a link token must not appear in any log
record of any logger at DEBUG (httpx, httpcore and procrastinate included), in any notify, event or job
table, in job arguments, or in an HTTP response, across a successful send, a pull and each VEC-NOTIFY-2
failure class.

@trace INV-NOTIFY-2 FR-NOTIFY-3 FR-NOTIFY-15
"""

from __future__ import annotations

import logging
import secrets
from pathlib import Path
from typing import Any

import httpx
import pytest

from .conftest import (
    BOT_TOKEN,
    TELEGRAM_BLOCK,
    BotApi,
    Pg,
    anyio_backend,  # noqa: F401
    api_client,
    append_test_event,
    link_chat,
    make_user,
    migrated_engine,
    notify_env,
    now_utc,
    publish,
    rows,
    run_pump,
    update_for,
)

pytestmark = pytest.mark.anyio

TABLES = (
    "notify_links",
    "notify_prefs",
    "notify_link_tokens",
    "notify_deliveries",
    "notify_telegram_state",
    "events",
    "job_keys",
    "procrastinate_jobs",
)
FAILURES: list[Any] = [
    (500, {"ok": False, "error_code": 500, "description": f"echo {BOT_TOKEN}"}),
    (
        429,
        {
            "ok": False,
            "error_code": 429,
            "description": "Too Many Requests",
            "parameters": {"retry_after": 1},
        },
    ),
    (403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"}),
    ("raw", "<html>unavailable</html>"),
    httpx.ConnectError(f"connect failed for bot{BOT_TOKEN}"),
    httpx.ReadTimeout("timed out"),
]


@pytest.fixture(autouse=True)
def _debug_everywhere(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    for name in ("", "httpx", "httpcore", "procrastinate", "reader", "reader.notify"):
        logging.getLogger(name).setLevel(logging.DEBUG)


async def dump_tables(engine: Any) -> str:
    parts = []
    for table in TABLES:
        # the table names are this module's TABLES constant, never input
        for row in await rows(engine, f"SELECT row_to_json(t)::text FROM {table} t"):  # noqa: S608
            parts.append(str(row[0]))
    return "\n".join(parts)


async def job_arguments(engine: Any) -> str:
    return "\n".join(str(row[0]) for row in await rows(engine, "SELECT args::text FROM procrastinate_jobs"))


def assert_no_token(caplog: pytest.LogCaptureFixture, *texts: str) -> None:
    for text in texts:
        assert BOT_TOKEN not in text
    for record in caplog.records:
        assert BOT_TOKEN not in record.getMessage(), record.name
        assert BOT_TOKEN not in str(record.args), record.name
        assert BOT_TOKEN not in (record.exc_text or ""), record.name


@pytest.mark.parametrize("failure", FAILURES, ids=["500", "429", "403", "raw", "connect", "timeout"])
async def test_the_token_stays_out_of_logs_and_tables_on_each_failure(
    pg: Pg, caplog: pytest.LogCaptureFixture, failure: Any
) -> None:
    bot = BotApi(answers=[failure])
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id)
        await env.work()
        assert_no_token(caplog, await dump_tables(env.engine), await job_arguments(env.engine))


async def test_the_token_stays_out_of_logs_and_tables_across_a_send_and_a_pull(
    pg: Pg, caplog: pytest.LogCaptureFixture
) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id)
        await env.work()
        link_token = secrets.token_urlsafe(24)
        bot.by_method["getUpdates"] = (
            200,
            {"ok": True, "result": [update_for(3, f"/start {link_token}", date=now_utc())]},
        )
        await run_pump(env)
        assert_no_token(caplog, await dump_tables(env.engine), await job_arguments(env.engine))
        assert link_token not in await dump_tables(env.engine)


async def test_a_link_token_never_appears_in_tables_or_logs_after_its_201(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client, migrated_engine(pg) as engine:
        response = await client.post("/api/notifications/telegram/link")
        assert response.status_code == 201
        token = response.json()["url"].split("start=", 1)[1]
        assert token not in await dump_tables(engine)
        assert all(token not in record.getMessage() for record in caplog.records)
