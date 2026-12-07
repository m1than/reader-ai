"""SRV-HABIT reads study days from the learner event log (FR-HABIT-3)."""

# @trace FR-HABIT-3

from datetime import timedelta
from typing import Any

import pytest

from .conftest import ZONE, need, scalar, seed_session


def test_studied_days_reader_is_declared() -> None:
    store = need("reader.habit.store")
    assert callable(store.studied_days)


@pytest.mark.anyio
async def test_study_days_exclude_session_start_and_other_learner(habit_world: Any) -> None:
    store = need("reader.habit.store")
    await seed_session(habit_world, "anna", [("k1", "correct")], days_ago=1)
    today = (await scalar(habit_world, "SELECT now() ")).astimezone(ZONE).date()
    first = today - timedelta(days=2)
    async with habit_world.engine.connect() as conn:
        anna = await store.studied_days(conn, habit_world.users["anna"], habit_world.courses["anna"], first, today)
        ivan = await store.studied_days(conn, habit_world.users["ivan"], habit_world.courses["anna"], first, today)
    assert anna == {today - timedelta(days=1)}
    assert ivan == set()
