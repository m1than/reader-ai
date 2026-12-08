"""SRV-NOTIFY [db]: the notification routes (FR-NOTIFY-5 link, FR-NOTIFY-7 unlink, FR-NOTIFY-8 preferences,
FR-NOTIFY-12 test notification, FR-NOTIFY-13 the settings view). The api is the real app (`api_client`), with
a `notifications:` block in reader.yaml; the Bot API is never reached from these routes.

@trace FR-NOTIFY-5 FR-NOTIFY-7 FR-NOTIFY-8 FR-NOTIFY-12 FR-NOTIFY-13 FR-NOTIFY-18
"""

from __future__ import annotations

import dataclasses
import hashlib
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    CHAT_ID,
    TELEGRAM_BLOCK,
    Pg,
    anyio_backend,  # noqa: F401
    api_client,
    append_test_event,
    execute,
    jobs_env,
    migrated_engine,
    need,
    notify_kinds,
    scalar,
)

pytestmark = pytest.mark.anyio

LINK = "/api/notifications/telegram/link"
PREFS = "/api/notifications/prefs"


async def owner_id(engine: Any) -> Any:
    return await scalar(engine, "SELECT id FROM users WHERE handle = 'ivan'")


async def insert_link(engine: Any, owner: Any) -> None:
    await execute(
        engine,
        "INSERT INTO notify_links (owner_id, channel, address, linked_at) VALUES (:o, 'telegram', :a, now())",
        o=owner,
        a=str(CHAT_ID),
    )


async def test_linking_an_undeclared_channel_is_404(pg: Pg, tmp_path: Path) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client:
        response = await client.post("/api/notifications/sms/link")
    assert response.status_code == 404
    assert "channel_unknown" in response.text


async def test_linking_returns_the_deep_link_and_stores_only_its_hash(pg: Pg, tmp_path: Path) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client, migrated_engine(pg) as engine:
        response = await client.post(LINK)
        assert response.status_code == 201
        body = response.json()
        assert body["url"].startswith("https://t.me/reader_test_bot?start=")
        assert "expires_at" in body
        token = body["url"].split("start=", 1)[1]
        assert len(token) == 32
        stored = await scalar(
            engine,
            "SELECT token_sha256 FROM notify_link_tokens WHERE owner_id = :o",
            o=await owner_id(engine),
        )
        assert bytes(stored) == hashlib.sha256(token.encode()).digest()
        assert token.encode() not in bytes(stored)


async def test_a_second_link_replaces_the_first(pg: Pg, tmp_path: Path) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client, migrated_engine(pg) as engine:
        await client.post(LINK)
        await client.post(LINK)
        count = await scalar(
            engine,
            "SELECT count(*) FROM notify_link_tokens"
            " WHERE owner_id = :o AND consumed_at IS NULL AND channel = 'telegram'",
            o=await owner_id(engine),
        )
        assert count == 1


async def test_linking_a_channel_without_a_link_url_is_409(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapters_mod = need("reader.notify.adapters")
    unlinkable = tuple(dataclasses.replace(a, link_url=None) for a in adapters_mod.ADAPTERS)
    monkeypatch.setattr(adapters_mod, "ADAPTERS", unlinkable)
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client:
        response = await client.post(LINK)
    assert response.status_code == 409
    assert "not_linkable" in response.text


async def test_unlinking_without_a_link_is_404_not_linked(pg: Pg, tmp_path: Path) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client:
        response = await client.delete("/api/notifications/telegram")
    assert response.status_code == 404
    assert "not_linked" in response.text


async def test_unlinking_drops_the_pending_rows_of_that_channel(pg: Pg, tmp_path: Path) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client, migrated_engine(pg) as engine:
        owner = await owner_id(engine)
        await insert_link(engine, owner)
        event_id = await append_test_event(engine, owner)
        await execute(
            engine,
            "INSERT INTO notify_deliveries (owner_id, event_id, channel, state, not_before)"
            " VALUES (:o, :e, 'telegram', 'pending', now())",
            o=owner,
            e=event_id,
        )
        response = await client.delete("/api/notifications/telegram")
        assert response.status_code == 204
        assert await scalar(engine, "SELECT count(*) FROM notify_links WHERE owner_id = :o", o=owner) == 0
        state = await scalar(engine, "SELECT state FROM notify_deliveries WHERE owner_id = :o", o=owner)
        error = await scalar(engine, "SELECT error_code FROM notify_deliveries WHERE owner_id = :o", o=owner)
        assert (state, error) == ("dropped", "unlinked")


async def test_unlinking_an_undeclared_channel_is_404(pg: Pg, tmp_path: Path) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client:
        response = await client.delete("/api/notifications/sms")
    assert response.status_code == 404
    assert "channel_unknown" in response.text


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"events": None, "quiet_hours": None, "extra": 1}, "body_invalid"),
        ({"events": None}, "body_invalid"),
        ({"events": ["dev.ping"], "quiet_hours": None}, "event_unknown"),
        (
            {"events": None, "quiet_hours": {"start": "22:00", "end": "22:00", "timezone": "Europe/Moscow"}},
            "quiet_hours_invalid",
        ),
        (
            {"events": None, "quiet_hours": {"start": "22:00", "end": "07:00", "timezone": "Mars/Olympus"}},
            "timezone_invalid",
        ),
    ],
)
async def test_invalid_preferences_are_refused_with_their_code(
    pg: Pg, tmp_path: Path, body: Any, code: str
) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client:
        response = await client.put(PREFS, json=body)
    assert response.status_code == 400
    assert code in response.text


async def test_preferences_take_the_gate_and_cue_kinds_and_refuse_notify_test(pg: Pg, tmp_path: Path) -> None:
    """FR-NOTIFY-13 (B4 wiring, FR-NOTIFY-18): the four notifiable kinds are accepted; notify.test is not."""
    kinds = ["pipeline.g1_waiting", "pipeline.g2_waiting", "habit.daily_cue", "habit.missed_day"]
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client:
        accepted = await client.put(PREFS, json={"events": kinds, "quiet_hours": None})
        refused = await client.put(PREFS, json={"events": ["notify.test"], "quiet_hours": None})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["events"] == kinds
    assert refused.status_code == 400


async def test_valid_preferences_are_stored_and_echoed(pg: Pg, tmp_path: Path) -> None:
    quiet = {"start": "22:00", "end": "07:00", "timezone": "Europe/Moscow"}
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client:
        response = await client.put(PREFS, json={"events": [], "quiet_hours": quiet})
    assert response.status_code == 200
    assert response.json() == {"events": [], "quiet_hours": quiet}


async def test_the_settings_view_lists_channels_prefs_and_kinds_without_the_chat_id(
    pg: Pg, tmp_path: Path
) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client, migrated_engine(pg) as engine:
        owner = await owner_id(engine)
        await insert_link(engine, owner)
        response = await client.get("/api/notifications")
    assert response.status_code == 200
    body = response.json()
    assert body["channels"][0]["channel"] == "telegram"
    assert body["channels"][0]["linkable"] is True
    assert body["channels"][0]["linked"] is True
    assert body["channels"][0]["last"] is None
    assert body["prefs"] == {"events": None, "quiet_hours": None}
    # FR-NOTIFY-13 (B4 wiring, FR-NOTIFY-18): the four notifiable gate and cue kinds, in registry order
    assert body["event_kinds"] == [
        "pipeline.g1_waiting", "pipeline.g2_waiting", "habit.daily_cue", "habit.missed_day",
    ]
    assert str(CHAT_ID) not in response.text


async def test_the_settings_view_shows_the_last_delivery_state_of_a_channel(pg: Pg, tmp_path: Path) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client, migrated_engine(pg) as engine:
        owner = await owner_id(engine)
        await insert_link(engine, owner)
        event_id = await append_test_event(engine, owner)
        await execute(
            engine,
            "INSERT INTO notify_deliveries"
            " (owner_id, event_id, channel, state, error_code, not_before, created_at)"
            " VALUES (:o, :e, 'telegram', 'failed', 'telegram_403', now(), now())",
            o=owner,
            e=event_id,
        )
        body = (await client.get("/api/notifications")).json()
    assert body["channels"][0]["last"]["state"] == "failed"
    assert body["channels"][0]["last"]["error_code"] == "telegram_403"


async def test_the_test_notification_needs_a_linked_channel(pg: Pg, tmp_path: Path) -> None:
    async with api_client(pg, tmp_path, config_extra=TELEGRAM_BLOCK) as client:
        response = await client.post("/api/notifications/test")
    assert response.status_code == 409
    assert "no_channel" in response.text


async def test_the_test_notification_is_202_and_enqueues_a_delivery(pg: Pg, tmp_path: Path) -> None:
    async with (
        jobs_env(pg, kinds=list(notify_kinds())) as env,
        api_client(pg, tmp_path, jobs=env.jobs, config_extra=TELEGRAM_BLOCK) as client,
    ):
        await insert_link(env.engine, await owner_id(env.engine))
        response = await client.post("/api/notifications/test")
        assert response.status_code == 202
        body = response.json()
        assert body["channels"] == ["telegram"]
        assert "event_id" in body
        queued = "SELECT count(*) FROM procrastinate_jobs WHERE task_name = 'notify.deliver'"
        assert await env.scalar(queued) == 1


async def test_a_second_test_notification_within_ten_seconds_is_429(pg: Pg, tmp_path: Path) -> None:
    async with (
        jobs_env(pg, kinds=list(notify_kinds())) as env,
        api_client(pg, tmp_path, jobs=env.jobs, config_extra=TELEGRAM_BLOCK) as client,
    ):
        await insert_link(env.engine, await owner_id(env.engine))
        assert (await client.post("/api/notifications/test")).status_code == 202
        response = await client.post("/api/notifications/test")
    assert response.status_code == 429
    assert "too_soon" in response.text
