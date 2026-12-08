"""SRV-NOTIFY [db]: linking a Telegram chat by the one-time `/start <token>` deep link, pulled with getUpdates
by the pump (FR-NOTIFY-6), with a fake Bot API. Covers the pull's rules, the offset, the confirmation send and
INV-NOTIFY-3 (a link token links at most one chat, once, from a message dated before it expired).

@trace FR-NOTIFY-6 INV-NOTIFY-3
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Any

import httpx
import pytest

from .conftest import (
    CHAT_ID,
    BotApi,
    Pg,
    anyio_backend,  # noqa: F401
    append_test_event,  # noqa: F401
    execute,
    make_user,
    notify_env,
    now_utc,
    rows,
    run_pump,
    scalar,
    slot_now,
    update_for,
)

pytestmark = pytest.mark.anyio

CONFIRMATION = "Готово: этот чат будет получать уведомления reader-ai."


async def issue(engine: Any, owner: Any, *, expires_at_offset: timedelta = timedelta(minutes=10)) -> str:
    """A `telegram` link token as FR-NOTIFY-5 stores it: the sha256 of the plain value, expiring at now plus
    the offset."""
    token = secrets.token_urlsafe(24)
    digest = hashlib.sha256(token.encode()).digest()
    await execute(
        engine,
        "INSERT INTO notify_link_tokens (token_sha256, owner_id, channel, created_at, expires_at)"
        " VALUES (:h, :o, 'telegram', now(), :x)",
        h=digest,
        o=owner,
        x=now_utc() + expires_at_offset,
    )
    return token


def start(token: str) -> str:
    return f"/start {token}"


async def link_of(engine: Any, owner: Any) -> list[Any]:
    return await rows(
        engine, "SELECT address FROM notify_links WHERE owner_id = :o AND channel = 'telegram'", o=owner
    )


async def linked_events(engine: Any, owner: Any) -> list[Any]:
    return await rows(
        engine, "SELECT payload FROM events WHERE owner_id = :o AND kind = 'notify.linked'", o=owner
    )


async def test_a_pull_links_consumes_appends_and_stores_the_offset(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        token = await issue(env.engine, owner)
        update = update_for(10, start(token), date=now_utc())
        bot.by_method["getUpdates"] = (200, {"ok": True, "result": [update]})
        await run_pump(env)
        assert await link_of(env.engine, owner) == [(str(CHAT_ID),)]
        assert await linked_events(env.engine, owner) == [({"channel": "telegram"},)]
        assert await scalar(env.engine, "SELECT update_offset FROM notify_telegram_state WHERE id = 1") == 11
        assert bot.sent_texts() == [CONFIRMATION]
        unconsumed = "SELECT count(*) FROM notify_link_tokens WHERE consumed_at IS NULL"
        assert await scalar(env.engine, unconsumed) == 0


async def test_a_start_dated_before_expiry_but_pulled_after_it_still_links(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        token = await issue(env.engine, owner, expires_at_offset=-timedelta(seconds=60))
        bot.by_method["getUpdates"] = (
            200,
            {"ok": True, "result": [update_for(5, start(token), date=now_utc() - timedelta(minutes=5))]},
        )
        await run_pump(env)
        assert await link_of(env.engine, owner) == [(str(CHAT_ID),)]


async def test_a_start_dated_after_expiry_is_ignored(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        token = await issue(env.engine, owner, expires_at_offset=-timedelta(seconds=60))
        update = update_for(5, start(token), date=now_utc())
        bot.by_method["getUpdates"] = (200, {"ok": True, "result": [update]})
        await run_pump(env)
        assert await link_of(env.engine, owner) == []


async def test_a_start_dated_before_expiry_links_when_pulled_after_it(pg: Pg) -> None:
    """FR-NOTIFY-6: the `/start`'s own `date` decides, not the pull time: a /start sent before its token
    expired links, even though the token has expired by the pull."""
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        token = await issue(env.engine, owner, expires_at_offset=-timedelta(minutes=1))
        bot.by_method["getUpdates"] = (
            200,
            {"ok": True, "result": [update_for(1, start(token), date=now_utc() - timedelta(minutes=10))]},
        )
        await run_pump(env)
        assert await link_of(env.engine, owner) == [(str(CHAT_ID),)]


async def test_expired_consumed_unknown_group_and_malformed_updates_are_ignored(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        other = await make_user(env.engine, "anna", "learner")
        live = await issue(env.engine, other)
        expired = await issue(env.engine, owner, expires_at_offset=-timedelta(minutes=5))
        used = await issue(env.engine, owner)
        await execute(
            env.engine,
            "UPDATE notify_link_tokens SET consumed_at = now() WHERE token_sha256 = :h",
            h=hashlib.sha256(used.encode()).digest(),
        )
        unknown = secrets.token_urlsafe(24)
        now = now_utc()
        bot.by_method["getUpdates"] = (
            200,
            {
                "ok": True,
                "result": [
                    update_for(1, start(expired), date=now),
                    update_for(2, start(used), date=now),
                    update_for(3, start(unknown), date=now),
                    update_for(4, start(live), date=now, chat_type="group"),
                    update_for(5, "/start short", date=now),
                    update_for(6, f"hello {live}", date=now),
                ],
            },
        )
        await run_pump(env)
        assert await link_of(env.engine, owner) == []
        assert await link_of(env.engine, other) == []
        assert await scalar(env.engine, "SELECT update_offset FROM notify_telegram_state WHERE id = 1") == 7


async def test_no_pull_happens_without_a_waiting_token(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        await run_pump(env)
    assert [method for method, _ in bot.calls if method == "getUpdates"] == []


async def test_a_stale_offset_is_omitted_from_the_pull(pg: Pg) -> None:
    bot = BotApi(by_method={"getUpdates": (200, {"ok": True, "result": []})})
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await issue(env.engine, owner)
        await execute(
            env.engine,
            "INSERT INTO notify_telegram_state (id, update_offset, updated_at)"
            " VALUES (1, 500, now() - interval '25 hours')",
        )
        await run_pump(env)
    (body,) = [body for method, body in bot.calls if method == "getUpdates"]
    assert "offset" not in body


async def test_an_empty_pull_writes_nothing(pg: Pg) -> None:
    bot = BotApi(by_method={"getUpdates": (200, {"ok": True, "result": []})})
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await issue(env.engine, owner)
        await run_pump(env)
        assert await scalar(env.engine, "SELECT count(*) FROM notify_telegram_state") == 0


async def test_one_get_updates_per_pump_drains_a_backlog_over_pumps(pg: Pg) -> None:
    def batch(body: dict[str, Any]) -> Any:
        start_id = int(body.get("offset", 1))
        updates = [update_for(i, "noise", date=now_utc()) for i in range(start_id, start_id + 100)]
        return (200, {"ok": True, "result": updates})

    bot = BotApi(by_method={"getUpdates": batch})
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await issue(env.engine, owner)
        await run_pump(env, slot=slot_now() - 1)
        await run_pump(env)
    pulls = [body for method, body in bot.calls if method == "getUpdates"]
    assert len(pulls) == 2
    assert pulls[1]["offset"] == 101
    assert await scalar(env.engine, "SELECT update_offset FROM notify_telegram_state WHERE id = 1") == 201


async def test_a_failing_get_updates_writes_nothing_and_the_pump_survives(pg: Pg) -> None:
    bot = BotApi(by_method={"getUpdates": (500, {"ok": False, "error_code": 500, "description": "down"})})
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await issue(env.engine, owner)
        await run_pump(env)
        assert await link_of(env.engine, owner) == []
        assert await scalar(env.engine, "SELECT count(*) FROM notify_telegram_state") == 0


@pytest.mark.parametrize(
    "result",
    ["not a list", [{"message": {"text": "/start x"}}], [{"update_id": "7"}]],
)
async def test_a_malformed_result_is_bad_response_and_keeps_the_offset(pg: Pg, result: Any) -> None:
    bot = BotApi(by_method={"getUpdates": (200, {"ok": True, "result": result})})
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await issue(env.engine, owner)
        await run_pump(env)
        assert await scalar(env.engine, "SELECT count(*) FROM notify_telegram_state") == 0
        assert await link_of(env.engine, owner) == []


async def test_a_hanging_confirmation_send_does_not_undo_the_link(pg: Pg) -> None:
    bot = BotApi(by_method={"sendMessage": httpx.ReadTimeout("slow confirmation")})
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        token = await issue(env.engine, owner)
        update = update_for(9, start(token), date=now_utc())
        bot.by_method["getUpdates"] = (200, {"ok": True, "result": [update]})
        await run_pump(env)
        assert await link_of(env.engine, owner) == [(str(CHAT_ID),)]


async def test_a_token_links_at_most_one_chat_once(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        token = await issue(env.engine, owner)
        message = update_for(20, start(token), date=now_utc())
        bot.by_method["getUpdates"] = (200, {"ok": True, "result": [message]})
        await run_pump(env, slot=slot_now() - 1)
        bot.by_method["getUpdates"] = (
            200,
            {"ok": True, "result": [update_for(21, start(token), date=now_utc(), chat_id=CHAT_ID + 1)]},
        )
        await run_pump(env)
        assert await link_of(env.engine, owner) == [(str(CHAT_ID),)]
        assert len(await linked_events(env.engine, owner)) == 1
        assert bot.sent_texts().count(CONFIRMATION) == 1
