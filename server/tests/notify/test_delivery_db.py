"""SRV-NOTIFY [db]: fan-out in the emitting transaction (FR-NOTIFY-10), the delivery handler and the pump
(FR-NOTIFY-11), the test notification's bypass (FR-NOTIFY-12), the fake webhook adapter (FR-NOTIFY-2), the
log line (FR-NOTIFY-15) and the idempotency invariant (INV-NOTIFY-1). The Bot API is a fake transport.

Interpretation (x): a transaction opened before the quiet window that sleeps across its start gets
`not_before` = the window's end, because `fanout` reads `clock_timestamp()` after the sleep.

@trace FR-NOTIFY-2 FR-NOTIFY-10 FR-NOTIFY-11 FR-NOTIFY-12 FR-NOTIFY-15 INV-NOTIFY-1 INV-NOTIFY-3 FR-NOTIFY-19
"""

from __future__ import annotations

import inspect
import logging
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import text

from .conftest import (
    CHANNELS_DICT,
    CHAT_ID,
    BotApi,
    Pg,
    anyio_backend,  # noqa: F401
    append_test_event,
    execute,
    link_chat,
    make_user,
    need,
    notify_env,
    now_utc,
    publish,
    require_events,
    rows,
    run_pump,
    scalar,
    serving_env,
    slot_now,
)

pytestmark = pytest.mark.anyio

SENT_TEXT = "reader-ai: тестовое уведомление. Канал работает."


def hhmm(moment: datetime) -> str:
    return moment.strftime("%H:%M")


def clock(value: str | None) -> time | None:
    """An "HH:MM" string as the `time` asyncpg binds (a str is refused for a `time` parameter)."""
    return None if value is None else time.fromisoformat(value)


async def set_prefs(engine: Any, owner: Any, **columns: Any) -> None:
    await execute(
        engine,
        "INSERT INTO notify_prefs (owner_id, events, quiet_start, quiet_end, timezone, updated_at)"
        " VALUES (:o, :e, CAST(:s AS time), CAST(:n AS time), :z, now())",
        o=owner,
        e=columns.get("events"),
        s=clock(columns.get("quiet_start")),
        n=clock(columns.get("quiet_end")),
        z=columns.get("timezone"),
    )


async def delivery_rows(engine: Any, owner: Any) -> list[Any]:
    return await rows(
        engine,
        "SELECT channel, event_id, state, error_code, not_before, sent_at FROM notify_deliveries"
        " WHERE owner_id = :o ORDER BY created_at, channel",
        o=owner,
    )


async def only_row(engine: Any, owner: Any) -> tuple[str, str, str | None]:
    ((_channel, _event, state, error_code, _nb, _sent),) = await delivery_rows(engine, owner)
    return _channel, state, error_code


async def insert_pending(engine: Any, owner: Any, event_id: int, not_before: datetime) -> None:
    await execute(
        engine,
        "INSERT INTO notify_deliveries (owner_id, event_id, channel, state, not_before, created_at)"
        " VALUES (:o, :e, 'telegram', 'pending', :n, now())",
        o=owner,
        e=event_id,
        n=not_before,
    )


async def run_deliver(env: Any, owner: Any, event_id: int, channel: str = "telegram") -> None:
    """Enqueue `notify.deliver` by hand (what the pump does for a row) and run the lane."""
    await env.jobs.enqueue("notify.deliver", {"owner_id": owner, "event_id": event_id, "channel": channel})
    await env.work()


async def test_fanout_reads_the_owner_and_kind_from_the_event(pg: Pg) -> None:
    delivery = need("reader.notify.delivery")
    assert "owner_id" not in inspect.signature(delivery.fanout).parameters
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        out = await publish(env, event_id)
        assert [(row.owner_id, row.event_id, row.channel, row.due) for row in out] == [
            (owner, event_id, "telegram", True)
        ]


async def test_an_empty_events_list_filters_the_kind_out(pg: Pg) -> None:
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        await set_prefs(env.engine, owner, events=[])
        event_id = await append_test_event(env.engine, owner)
        assert await publish(env, event_id) == []
        assert await delivery_rows(env.engine, owner) == []


async def test_a_kind_that_is_not_notifiable_writes_nothing(pg: Pg) -> None:
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        async with env.engine.begin() as conn:
            event_id = await require_events().append(conn, "dev.ping", {"nonce": "n1"}, owner_id=owner)
        assert await publish(env, event_id) == []


async def test_quiet_hours_set_not_before_to_the_window_end_and_not_due(pg: Pg) -> None:
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        now = now_utc()
        await set_prefs(
            env.engine,
            owner,
            quiet_start=hhmm(now - timedelta(hours=1)),
            quiet_end=hhmm(now + timedelta(hours=1)),
            timezone="UTC",
        )
        event_id = await append_test_event(env.engine, owner)
        (row,) = await publish(env, event_id)
        assert row.due is False
        assert abs((row.not_before - (now + timedelta(hours=1))).total_seconds()) < 120


async def test_bypass_ignores_quiet_hours_and_the_filter(pg: Pg) -> None:
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        now = now_utc()
        await set_prefs(
            env.engine,
            owner,
            events=[],
            quiet_start=hhmm(now - timedelta(hours=1)),
            quiet_end=hhmm(now + timedelta(hours=1)),
            timezone="UTC",
        )
        event_id = await append_test_event(env.engine, owner)
        (row,) = await publish(env, event_id, bypass=True)
        assert row.due is True
        assert abs((row.not_before - now).total_seconds()) < 120


@pytest.mark.parametrize("sleeps", [True, False], ids=["sleeps across the window start", "control: no sleep"])
async def test_a_transaction_across_quiet_start_takes_the_windows_end(pg: Pg, sleeps: bool) -> None:
    # interpretation (x): fanout reads clock_timestamp() after the sleep, so the window has begun by then.
    # The window starts at the next whole minute, read inside the transaction (now()); the sleep runs until
    # clock_timestamp() has passed that start (at most 60 s). The control never sleeps: its clock is earlier.
    delivery = need("reader.notify.delivery")
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        async with env.engine.begin() as conn:
            start = (
                await conn.execute(text("SELECT date_trunc('minute', now()) + interval '1 minute'"))
            ).scalar_one()
            await conn.execute(
                text(
                    "INSERT INTO notify_prefs"
                    " (owner_id, events, quiet_start, quiet_end, timezone, updated_at)"
                    " VALUES (:o, NULL, :s, :n, 'UTC', now())"
                ),
                {"o": owner, "s": start.time(), "n": (start + timedelta(hours=1)).time()},
            )
            if sleeps:
                for _ in range(120):  # 120 x 0.5 s: at most 60 s
                    passed = text("SELECT clock_timestamp() >= :t")
                    if (await conn.execute(passed, {"t": start})).scalar_one():
                        break
                    await conn.execute(text("SELECT pg_sleep(0.5)"))
                assert (await conn.execute(text("SELECT clock_timestamp() >= :t"), {"t": start})).scalar_one()
            ((row),) = await delivery.fanout(conn, event_id=event_id)
        if sleeps:
            assert row.due is False
            assert abs((row.not_before - (start + timedelta(hours=1))).total_seconds()) < 5
        else:
            assert row.due is True


async def test_dispatch_enqueues_only_the_rows_that_are_due(pg: Pg) -> None:
    delivery = need("reader.notify.delivery")
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        event_id = await append_test_event(env.engine, owner)
        now = now_utc()
        due = delivery.Delivery(
            owner_id=owner, event_id=event_id, channel="telegram", not_before=now, due=True
        )
        later = delivery.Delivery(
            owner_id=owner, event_id=event_id, channel="other", not_before=now + timedelta(hours=1), due=False
        )
        await delivery.dispatch(env.jobs, [due, later])
        count = await scalar(
            env.engine, "SELECT count(*) FROM procrastinate_jobs WHERE task_name = 'notify.deliver'"
        )
        assert count == 1


async def test_a_due_row_is_sent_once_and_marked_sent(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id)
        await env.work()
        ((channel, _event, state, error_code, _nb, sent_at),) = await delivery_rows(env.engine, owner)
        assert (channel, state, error_code) == ("telegram", "sent", None)
        assert sent_at is not None
        assert bot.calls == [
            (
                "sendMessage",
                {"chat_id": CHAT_ID, "text": SENT_TEXT, "link_preview_options": {"is_disabled": True}},
            )
        ]


async def test_a_row_not_yet_due_fails_closed_as_early(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, event_id, now_utc() + timedelta(hours=1))
        await run_deliver(env, owner, event_id)
        assert await only_row(env.engine, owner) == ("telegram", "failed", "early")
        assert bot.calls == []


async def test_a_row_older_than_a_day_is_dropped_as_expired(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, event_id, now_utc() - timedelta(hours=25))
        await run_deliver(env, owner, event_id)
        assert await only_row(env.engine, owner) == ("telegram", "dropped", "expired")
        assert bot.calls == []


async def test_a_channel_no_longer_declared_drops_its_row(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot, channels={"channels": []}) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, event_id, now_utc())
        await run_deliver(env, owner, event_id)
        assert await only_row(env.engine, owner) == ("telegram", "dropped", "channel_undeclared")
        assert bot.calls == []


async def test_an_unlinked_row_is_dropped_by_code(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        event_id = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, event_id, now_utc())
        await run_deliver(env, owner, event_id)
        assert await only_row(env.engine, owner) == ("telegram", "dropped", "unlinked")
        assert bot.calls == []


async def test_notify_test_is_delivered_although_the_channel_events_list_excludes_it(pg: Pg) -> None:
    bot = BotApi()
    channel = {**CHANNELS_DICT["channels"][0], "events": []}
    async with notify_env(pg, bot, channels={"channels": [channel]}) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id, bypass=True)
        await env.work()
        assert bot.sent_texts() == [SENT_TEXT]


async def test_a_permanent_refusal_fails_the_row_once(pg: Pg) -> None:
    bot = BotApi(answers=[(403, {"ok": False, "error_code": 403, "description": "Forbidden"})])
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id)
        await env.work()
        assert await only_row(env.engine, owner) == ("telegram", "failed", "telegram_403")
        assert len(bot.calls) == 1


async def test_a_transient_error_is_retried_and_then_sent(pg: Pg) -> None:
    bot = BotApi(
        answers=[
            (
                429,
                {
                    "ok": False,
                    "error_code": 429,
                    "description": "Too Many Requests",
                    "parameters": {"retry_after": 1},
                },
            ),
            (200, {"ok": True, "result": {"message_id": 3}}),
        ]
    )
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id)
        await env.work()
        assert await only_row(env.engine, owner) == ("telegram", "sent", None)
        assert len(bot.calls) == 2


async def test_repeated_fanout_dispatch_and_handler_runs_send_once(pg: Pg) -> None:
    # INV-NOTIFY-1: one row per (user, event, channel); a sent row is never sent again.
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id)
        await publish(env, event_id)
        await run_deliver(env, owner, event_id)
        await run_deliver(env, owner, event_id)
        count = "SELECT count(*) FROM notify_deliveries WHERE owner_id = :o"
        assert await scalar(env.engine, count, o=owner) == 1
        assert len(bot.sent_texts()) == 1


async def test_a_fake_webhook_adapter_is_configured_linked_by_row_and_delivered(pg: Pg) -> None:
    port = need("reader.notify.port")
    deps_mod = need("reader.notify.jobs")
    config_mod = need("reader.notify.config")
    sent: list[tuple[str, str]] = []

    class WebhookConfig(BaseModel):
        model_config = {"extra": "forbid"}
        url: str

    class Webhook:
        async def send(self, address: str, body: str) -> None:
            sent.append((address, body))

    webhook = port.Adapter(
        kind="webhook", config=WebhookConfig, build=lambda _config, _resolve: Webhook(), link_url=None
    )
    channels = {"channels": [{"kind": "webhook", "url": "https://example.invalid/hook"}]}
    parsed = config_mod.parse_channels(channels, adapters=(webhook,))
    assert [channel.kind for channel in parsed] == ["webhook"]
    deps = deps_mod.Deps(
        channels=parsed, resolve=lambda _ref: None, adapters=(webhook,), transport=None, jobs=None
    )
    async with serving_env(pg, list(deps_mod.make_kinds(deps))) as env:
        owner = await make_user(env.engine)
        await execute(
            env.engine,
            "INSERT INTO notify_links (owner_id, channel, address, linked_at)"
            " VALUES (:o, 'webhook', 'inbox-1', now())",
            o=owner,
        )
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id, bypass=True)
        await env.work()
    assert sent == [("inbox-1", SENT_TEXT)]


async def test_each_delivery_outcome_writes_one_log_line(pg: Pg, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="reader.notify")
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id)
        await env.work()
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("reader.notify")]
    deliver = [line for line in lines if line.startswith("notify deliver ")]
    assert len(deliver) == 1
    assert f"owner={owner}" in deliver[0]
    assert f"event={event_id}" in deliver[0]
    assert "channel=telegram" in deliver[0]
    assert "outcome=sent" in deliver[0]
    assert "1234567" not in deliver[0]


async def test_a_delivery_is_never_written_for_another_users_event(pg: Pg) -> None:
    # INV-NOTIFY-3 / FR-NOTIFY-10: the rows follow the event's owner; a learner with a link gets nothing from
    # the owner's event.
    async with notify_env(pg) as env:
        alice = await make_user(env.engine, "ivan")
        bob = await make_user(env.engine, "anna", "learner")
        await link_chat(env.engine, bob)
        event_id = await append_test_event(env.engine, alice)
        assert await publish(env, event_id, bypass=True) == []
        count = "SELECT count(*) FROM notify_deliveries WHERE owner_id = :o"
        assert await scalar(env.engine, count, o=bob) == 0


async def test_a_pump_slot_older_than_five_minutes_returns_at_once(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, event_id, now_utc())
        await run_pump(env, slot=slot_now() - 10)
        assert await only_row(env.engine, owner) == ("telegram", "pending", None)
        assert bot.calls == []


async def test_the_pump_expires_old_rows_before_it_relays(pg: Pg) -> None:
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, event_id, now_utc() - timedelta(hours=25))
        await run_pump(env)
        assert await only_row(env.engine, owner) == ("telegram", "dropped", "expired")


def cue_payload(until: datetime) -> dict[str, Any]:
    """A `habit.daily_cue` payload (SRV-EVENTS FR-EVENTS-50) whose window ends at `until`."""
    return {
        "course_id": str(uuid.uuid4()), "day": "2026-12-08", "plan": "normal", "minutes": None,
        "cue_time": "08:00", "place": "Desk", "stack": None, "until": until.astimezone(UTC).isoformat(),
    }


async def test_a_habit_cue_whose_window_has_passed_is_dropped_past_window(pg: Pg) -> None:
    """FR-NOTIFY-11 (B4 wiring): the deadline check runs before the send; nothing is sent."""
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        async with env.engine.begin() as conn:
            event_id = await require_events().append(conn, "habit.daily_cue", cue_payload(now_utc() - timedelta(minutes=1)),
                                                     owner_id=owner)
        await publish(env, event_id)
        await env.work()
        assert await only_row(env.engine, owner) == ("telegram", "dropped", "past_window")
        assert bot.calls == []


async def test_a_habit_cue_whose_window_is_ahead_is_sent(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        async with env.engine.begin() as conn:
            event_id = await require_events().append(conn, "habit.daily_cue", cue_payload(now_utc() + timedelta(hours=1)),
                                                     owner_id=owner)
        await publish(env, event_id)
        await env.work()
        assert await only_row(env.engine, owner) == ("telegram", "sent", None)
        assert len(bot.calls) == 1


async def test_a_g2_waiting_row_of_the_same_age_is_sent_without_a_deadline(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        async with env.engine.begin() as conn:
            event_id = await require_events().append(
                conn, "pipeline.g2_waiting",
                {"course_id": str(uuid.uuid4()), "lesson_id": str(uuid.uuid4()), "run_id": str(uuid.uuid4())},
                owner_id=owner,
            )
        await publish(env, event_id)
        await env.work()
        assert await only_row(env.engine, owner) == ("telegram", "sent", None)


async def test_an_emitted_gate_is_relayed_by_the_pump_and_sent_once(pg: Pg) -> None:
    """FR-NOTIFY-19 (B4 wiring): the emitter fans out without dispatch; the pump relays; one send in total."""
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        async with env.engine.begin() as conn:
            event_id = await require_events().append(
                conn, "pipeline.g2_waiting",
                {"course_id": str(uuid.uuid4()), "lesson_id": str(uuid.uuid4()), "run_id": str(uuid.uuid4())},
                owner_id=owner,
            )
            await need("reader.notify.delivery").fanout(conn, event_id=event_id)
        await run_pump(env)
        await env.work()
        await run_pump(env, slot=slot_now() + 1)
        await env.work()
        assert len(bot.calls) == 1
        assert await only_row(env.engine, owner) == ("telegram", "sent", None)


async def test_the_pump_relays_due_pending_rows(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, event_id, now_utc())
        await run_pump(env)
        assert await only_row(env.engine, owner) == ("telegram", "sent", None)
        assert bot.sent_texts() == [SENT_TEXT]


async def test_a_key_that_ran_out_of_attempts_fails_the_row_as_exhausted(pg: Pg) -> None:
    bot = BotApi(answers=[(429, {"ok": False, "error_code": 429, "description": "Too Many Requests"})])
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, event_id, now_utc())
        await run_pump(env, slot=slot_now())
        assert len(bot.calls) == 3
        await run_pump(env, slot=slot_now() - 1)
        assert await only_row(env.engine, owner) == ("telegram", "failed", "exhausted")


async def test_a_key_already_done_fails_the_row_as_orphaned(pg: Pg) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        event_id = await append_test_event(env.engine, owner)
        await publish(env, event_id)
        await env.work()
        await execute(env.engine, "UPDATE notify_deliveries SET state = 'pending', sent_at = NULL")
        await run_pump(env)
        assert await only_row(env.engine, owner) == ("telegram", "failed", "orphaned")
        assert len(bot.calls) == 1


async def test_consumed_or_expired_link_tokens_older_than_a_day_are_deleted(pg: Pg) -> None:
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        await execute(
            env.engine,
            "INSERT INTO notify_link_tokens"
            " (token_sha256, owner_id, channel, created_at, expires_at, consumed_at)"
            " VALUES (decode(repeat('aa', 32), 'hex'), :o, 'telegram', now() - interval '3 days',"
            " now() - interval '3 days' + interval '10 minutes', now() - interval '2 days'),"
            " (decode(repeat('bb', 32), 'hex'), :o, 'telegram', now(), now() + interval '10 minutes', NULL)",
            o=owner,
        )
        await run_pump(env)
        remaining = await scalar(
            env.engine, "SELECT count(*) FROM notify_link_tokens WHERE owner_id = :o", o=owner
        )
        assert remaining == 1


async def test_a_failing_enqueue_skips_only_its_row(pg: Pg, monkeypatch: pytest.MonkeyPatch) -> None:
    bot = BotApi()
    async with notify_env(pg, bot) as env:
        owner = await make_user(env.engine)
        await link_chat(env.engine, owner)
        first = await append_test_event(env.engine, owner)
        second = await append_test_event(env.engine, owner)
        await insert_pending(env.engine, owner, first, now_utc())
        await insert_pending(env.engine, owner, second, now_utc())
        original = env.jobs.enqueue
        failed_once = False

        async def flaky(kind: str, args: Any, *rest: Any, **kwargs: Any) -> Any:
            nonlocal failed_once
            if kind == "notify.deliver" and not failed_once:
                failed_once = True
                raise RuntimeError("enqueue refused")
            return await original(kind, args, *rest, **kwargs)

        monkeypatch.setattr(env.jobs, "enqueue", flaky)
        await run_pump(env)
        states = sorted(state for _c, _e, state, _err, _nb, _sa in await delivery_rows(env.engine, owner))
        assert states == ["pending", "sent"]


async def test_the_pump_writes_one_log_line_with_its_counts(pg: Pg, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="reader.notify")
    async with notify_env(pg) as env:
        await run_pump(env)
    pump = [r.getMessage() for r in caplog.records if r.getMessage().startswith("notify pump ")]
    assert len(pump) == 1
    assert all(field in pump[0] for field in ("expired=", "relayed=", "pulled=", "linked="))


async def test_the_pump_runs_at_priority_100_and_a_delivery_at_0(pg: Pg) -> None:
    delivery = need("reader.notify.delivery")
    async with notify_env(pg) as env:
        owner = await make_user(env.engine)
        event_id = await append_test_event(env.engine, owner)
        await env.jobs.enqueue("notify.pump", {"slot": slot_now()})
        await delivery.dispatch(
            env.jobs,
            [
                delivery.Delivery(
                    owner_id=owner, event_id=event_id, channel="telegram", not_before=now_utc(), due=True
                )
            ],
        )
        priorities = dict(
            await rows(
                env.engine,
                "SELECT task_name, priority FROM procrastinate_jobs WHERE task_name LIKE 'notify.%'",
            )
        )
        assert priorities == {"notify.pump": 100, "notify.deliver": 0}
