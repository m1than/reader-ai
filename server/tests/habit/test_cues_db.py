"""SRV-HABIT stores each cue and transactional notifier write atomically (FR-HABIT-5/-6, INV-HABIT-2)."""

# @trace FR-HABIT-5
# @trace FR-HABIT-6
# @trace INV-HABIT-2

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text

from .conftest import ZONE, client, need, scalar


def test_cue_runner_is_declared() -> None:
    cues = need("reader.habit.cues")
    assert callable(cues.send_due)


@pytest.mark.anyio
async def test_notifier_failure_rolls_back_cue_and_noop_produces_it(habit_world: Any) -> None:
    cues = need("reader.habit.cues")
    course = habit_world.courses["anna"]
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    async with client(habit_world, "anna") as c:
        saved = await c.post("/api/habit/intention", json={"course_id": str(course), "cue_time": cue_time,
                                                            "place": "Desk"})
        assert saved.status_code == 200, saved.text

    class RaisingNotifier:
        async def notify(self, conn: Any, user_id: Any, cue: Any) -> None:
            raise RuntimeError("outbox unavailable")

    failed = await cues.send_due(habit_world.engine, notifier=RaisingNotifier(), now=now)
    assert failed == 0
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0
    produced = await cues.send_due(habit_world.engine, now=now)
    assert produced == 1  # NOOP still creates one produced cue, with no delivery work.
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1


@pytest.mark.anyio
async def test_enqueue_rechecks_intention_after_listing(habit_world: Any) -> None:
    cues = need("reader.habit.cues")
    course = habit_world.courses["anna"]
    now = await scalar(habit_world, "SELECT now()")
    at_0801 = now.astimezone(ZONE).replace(hour=8, minute=1, second=0, microsecond=0).astimezone(now.tzinfo)
    async with client(habit_world, "anna") as c:
        saved = await c.post("/api/habit/intention", json={"course_id": str(course), "cue_time": "08:00",
                                                            "place": "Desk"})
        assert saved.status_code == 200, saved.text

    # Hold an update uncommitted. The candidate list sees the committed 08:00 version, then its row lock must wait;
    # after the update commits the worker must reread 20:00 and skip a cue that is no longer due at 08:01.
    conn = await habit_world.engine.connect()
    transaction = await conn.begin()
    await conn.execute(text("UPDATE habit_intentions SET cue_time = '20:00' WHERE owner_id = :owner "
                            "AND course_id = :course"),
                       {"owner": habit_world.users["anna"], "course": course})
    runner = asyncio.create_task(cues.send_due(habit_world.engine, now=at_0801))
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
        assert waiting, "send_due must reach the current-intention row lock after listing candidates"
    finally:
        await transaction.commit()
        await conn.close()
    assert await runner == 0
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0
