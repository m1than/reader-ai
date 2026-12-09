"""SRV-NOTIFY [unit]: the Telegram adapter (FR-NOTIFY-3) against a fake HTTP transport: VEC-NOTIFY-2
(spec/fixtures/SRV-NOTIFY/bot-api.yaml), the request shapes, the deadline, the link URL, a missing token, and
the token canary (INV-NOTIFY-2) over httpx and httpcore at DEBUG.

@trace FR-NOTIFY-3 FR-NOTIFY-6 VEC-NOTIFY-2 INV-NOTIFY-2
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
from ruamel.yaml import YAML

from .conftest import BOT_TOKEN, BOT_USERNAME, CHAT_ID, BotApi, need, secret

FIXTURE = Path(__file__).resolve().parents[3] / "spec" / "fixtures" / "SRV-NOTIFY" / "bot-api.yaml"
CASES = YAML(typ="safe").load(FIXTURE.read_text(encoding="utf-8"))["cases"]
RAISES: dict[str, type[Exception]] = {"connect": httpx.ConnectError, "timeout": httpx.ReadTimeout}


def scripted(answer: dict[str, Any]) -> Any:
    if "raise" in answer:
        return RAISES[answer["raise"]]("scripted transport failure")
    if "raw" in answer:
        return ("raw", answer["raw"])
    return (answer["status"], answer["json"])


def notifier(bot: BotApi, deadline_s: float = 20.0) -> Any:
    telegram = need("reader.notify.telegram")
    return telegram.TelegramNotifier(secret(), transport=bot.transport(), deadline_s=deadline_s)


async def call_result(answer: dict[str, Any]) -> Any:
    bot = BotApi(answers=[scripted(answer)])
    async with notifier(bot) as client:
        return await client.call("sendMessage", {"chat_id": CHAT_ID, "text": "hi"})


@pytest.mark.anyio
@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
async def test_the_answer_is_classified_as_the_vector_says(case: dict[str, Any]) -> None:
    expect = case["expect"]
    if expect == "ok":
        assert await call_result(case["answer"]) == {"message_id": 7}
        return
    error = need("reader.notify.port").DeliveryError
    with pytest.raises(error) as info:
        await call_result(case["answer"])
    assert info.value.code == expect["code"]
    assert info.value.transient is expect["transient"]


@pytest.mark.anyio
async def test_send_message_is_a_post_with_a_json_body_and_no_preview() -> None:
    bot = BotApi()
    async with notifier(bot) as client:
        await client.send(str(CHAT_ID), "привет")
    assert bot.calls == [
        (
            "sendMessage",
            {"chat_id": CHAT_ID, "text": "привет", "link_preview_options": {"is_disabled": True}},
        )
    ]


@pytest.mark.anyio
async def test_send_message_sends_the_chat_id_as_a_json_integer() -> None:
    bot = BotApi()
    async with notifier(bot) as client:
        await client.send(str(CHAT_ID), "x")
    assert isinstance(bot.calls[0][1]["chat_id"], int)


@pytest.mark.anyio
async def test_get_updates_asks_for_messages_only_with_a_timeout_of_zero() -> None:
    bot = BotApi(answers=[(200, {"ok": True, "result": []})])
    async with notifier(bot) as client:
        pull = {"limit": 100, "timeout": 0, "allowed_updates": ["message"]}
        assert await client.call("getUpdates", pull) == []
    body = bot.calls[0][1]
    assert body == {"limit": 100, "timeout": 0, "allowed_updates": ["message"]}
    assert "offset" not in body


@pytest.mark.anyio
async def test_the_request_goes_to_the_fixed_host_with_the_token_in_the_path() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True, "result": {}})

    telegram = need("reader.notify.telegram")
    async with telegram.TelegramNotifier(secret(), transport=httpx.MockTransport(handler)) as client:
        await client.call("getMe", {})
    assert seen[0].method == "POST"
    assert str(seen[0].url) == f"https://api.telegram.org/bot{BOT_TOKEN}/getMe"


class _Stalled(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return httpx.Response(200, json={"ok": True, "result": {}})


@pytest.mark.anyio
async def test_the_call_deadline_is_a_transient_network_error() -> None:
    telegram = need("reader.notify.telegram")
    error = need("reader.notify.port").DeliveryError
    async with telegram.TelegramNotifier(secret(), transport=_Stalled(), deadline_s=0.05) as client:
        with pytest.raises(error) as info:
            await client.call("getMe", {})
    assert (info.value.code, info.value.transient) == ("network", True)


def test_the_link_url_is_the_deep_link_of_the_bot() -> None:
    telegram = need("reader.notify.telegram")
    config = telegram.TelegramConfig.model_validate(
        {"bot_token": "secret://hostfile/telegram-bot-token", "bot_username": BOT_USERNAME}
    )
    token = "a" * 32
    assert telegram.ADAPTER.link_url(config, token) == f"https://t.me/{BOT_USERNAME}?start={token}"


@pytest.mark.anyio
async def test_a_token_that_cannot_be_resolved_fails_the_build_as_channel_unavailable() -> None:
    telegram = need("reader.notify.telegram")
    error = need("reader.notify.port").DeliveryError
    config = telegram.TelegramConfig.model_validate(
        {"bot_token": "secret://hostfile/telegram-bot-token", "bot_username": BOT_USERNAME}
    )

    def unresolved(_ref: Any) -> Any:
        raise LookupError("not held")

    with pytest.raises(error) as info:
        telegram.ADAPTER.build(config, unresolved)
    assert (info.value.code, info.value.transient) == ("channel_unavailable", False)


@pytest.mark.anyio
async def test_the_token_never_appears_in_a_log_record_or_an_error(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.DEBUG)
    failing = (502, {"ok": False, "error_code": 502, "description": BOT_TOKEN})
    bot = BotApi(answers=[failing, httpx.ConnectError("x")])
    error = need("reader.notify.port").DeliveryError
    telegram = need("reader.notify.telegram")
    for _ in range(2):
        async with telegram.TelegramNotifier(secret(), transport=bot.transport()) as client:
            with pytest.raises(error) as info:
                await client.call("sendMessage", {"chat_id": CHAT_ID, "text": "x"})
            assert BOT_TOKEN not in str(info.value)
            assert BOT_TOKEN not in repr(info.value)
    for record in caplog.records:
        assert BOT_TOKEN not in record.getMessage()
        assert BOT_TOKEN not in str(record.args)


def test_the_adapter_record_names_the_telegram_config_and_is_the_registry_entry() -> None:
    telegram = need("reader.notify.telegram")
    adapters = need("reader.notify.adapters").ADAPTERS
    assert telegram.ADAPTER.kind == "telegram"
    assert telegram.ADAPTER.config is telegram.TelegramConfig
    assert telegram.ADAPTER in adapters
