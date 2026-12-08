"""SRV-HABIT stores each cue and its transactional notifier write atomically (FR-HABIT-5/-6/-10, INV-HABIT-2)."""

# @trace FR-HABIT-5
# @trace FR-HABIT-6
# @trace FR-HABIT-10
# @trace INV-HABIT-2

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text

from .conftest import ZONE, client, need, scalar


async def _send_one(world: Any, notifier: Any, now: Any) -> None:
    """One candidate's `habit.send_cue` transaction for Anna's cue of the zone's day of `now` (FR-HABIT-11)."""
    cues = need("reader.habit.cues")
    async with world.engine.begin() as conn:
        await cues.send_one(conn, notifier, world.users["anna"], world.courses["anna"],
                            now.astimezone(ZONE).date(), now)


async def _save_intention(world: Any, cue_time: str, **extra: Any) -> None:
    async with client(world, "anna") as c:
        saved = await c.post("/api/habit/intention", json={"course_id": str(world.courses["anna"]),
                                                            "cue_time": cue_time, "place": "Desk", **extra})
        assert saved.status_code == 200, saved.text


def test_cue_runner_is_declared() -> None:
    cues = need("reader.habit.cues")
    jobs = need("reader.habit.jobs")
    assert callable(cues.send_one)
    assert callable(jobs.make_kinds)
    assert not hasattr(cues, "send_due")


@pytest.mark.anyio
async def test_notifier_failure_rolls_back_cue_and_noop_produces_it(habit_world: Any) -> None:
    notify = need("reader.habit.notify")
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time)

    class RaisingNotifier:
        async def notify(self, conn: Any, user_id: Any, cue: Any) -> None:
            raise RuntimeError("outbox unavailable")

    with pytest.raises(RuntimeError):
        await _send_one(habit_world, RaisingNotifier(), now)
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0
    await _send_one(habit_world, notify.NOOP, now)  # NOOP still records the produced cue, with no delivery work.
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1


@pytest.mark.anyio
async def test_recording_notifier_receives_the_cue_fields(habit_world: Any) -> None:
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time, stack="After coffee")
    received: list[Any] = []

    class RecordingNotifier:
        async def notify(self, conn: Any, user_id: Any, cue: Any) -> None:
            received.append((user_id, cue))

    await _send_one(habit_world, RecordingNotifier(), now)
    assert len(received) == 1
    user_id, cue = received[0]
    assert user_id == habit_world.users["anna"]
    assert cue.kind == "daily_cue"
    assert cue.plan == "normal"
    assert cue.cue_time == cue_time
    assert cue.place == "Desk"
    assert cue.stack == "After coffee"
    assert cue.event_id == f"habit:{habit_world.courses['anna']}:{now.astimezone(ZONE).date().isoformat()}"


@pytest.mark.anyio
async def test_events_notifier_appends_the_cue_event_with_its_row(habit_world: Any) -> None:
    notify = need("reader.habit.notify")
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time)
    await _send_one(habit_world, notify.EventsNotifier(), now)

    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1
    kind = await scalar(habit_world, "SELECT kind FROM events WHERE owner_id = :o", o=habit_world.users["anna"])
    assert kind == "habit.daily_cue"
    payload = await scalar(habit_world, "SELECT payload FROM events WHERE owner_id = :o",
                           o=habit_world.users["anna"])
    assert payload["day"] == now.astimezone(ZONE).date().isoformat()
    assert payload["cue_time"] == cue_time
    assert payload["plan"] == "normal"
    assert payload["place"] == "Desk"
    assert payload["stack"] is None
    assert payload["until"].endswith("+00:00")
    assert len(str(payload).encode("utf-8")) < 4096


@pytest.mark.anyio
async def test_events_notifier_raise_after_append_rolls_back_event_and_cue(habit_world: Any,
                                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    notify = need("reader.habit.notify")
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time)

    def boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("fanout failed after the append")

    monkeypatch.setattr(notify, "fanout", boom)
    with pytest.raises(RuntimeError):
        await _send_one(habit_world, notify.EventsNotifier(), now)
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0
    assert await scalar(habit_world, "SELECT count(*) FROM events WHERE owner_id = :o",
                        o=habit_world.users["anna"]) == 0


@pytest.mark.anyio
async def test_enqueue_rechecks_intention_after_listing(habit_world: Any) -> None:
    notify = need("reader.habit.notify")
    course = habit_world.courses["anna"]
    now = await scalar(habit_world, "SELECT now()")
    at_0801 = now.astimezone(ZONE).replace(hour=8, minute=1, second=0, microsecond=0).astimezone(now.tzinfo)
    await _save_intention(habit_world, "08:00")

    # Hold an update uncommitted. The candidate was listed on the committed 08:00 version, then its row lock must
    # wait; after the update commits the send_cue run must reread 20:00 and send nothing at 08:01.
    conn = await habit_world.engine.connect()
    transaction = await conn.begin()
    await conn.execute(text("UPDATE habit_intentions SET cue_time = '20:00' WHERE owner_id = :owner "
                            "AND course_id = :course"),
                       {"owner": habit_world.users["anna"], "course": course})
    runner = asyncio.create_task(_send_one(habit_world, notify.NOOP, at_0801))
    try:
        waiting = False
        for _ in range(500):
            waiting = bool(await scalar(habit_world,
                                        "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                                        "AND query ILIKE '%habit_intentions%'"))
            if waiting:
                break
            if runner.done():
                break
            await asyncio.sleep(0.01)
        assert waiting, "send_one must reach the current-intention row lock after the candidate was listed"
    finally:
        await transaction.commit()
        await conn.close()
    await runner
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0
