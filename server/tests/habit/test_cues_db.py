"""SRV-HABIT stores each cue and transactional notifier write atomically (FR-HABIT-5/-6, INV-HABIT-2)."""

# @trace FR-HABIT-5
# @trace FR-HABIT-6
# @trace INV-HABIT-2

from datetime import timedelta
from typing import Any

import pytest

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
