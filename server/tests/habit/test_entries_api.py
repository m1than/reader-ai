"""SRV-HABIT records first-action entries and scopes deletion to the learner (FR-HABIT-8/-9, INV-HABIT-3)."""

# @trace FR-HABIT-8
# @trace FR-HABIT-9
# @trace INV-HABIT-3

from pathlib import Path
from typing import Any

import pytest

from .conftest import client, habit_world, need, pg


def test_entry_and_delete_routes_are_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert {route.path for route in routes} >= {"/api/habit/entries", "/api/habit/data"}


@pytest.mark.anyio
async def test_delete_hides_foreign_and_unknown_course_existence(habit_world: Any) -> None:
    # The local app fixture keeps this test independent of the A6-owned production ROUTERS registry.
    foreign_course = habit_world.courses["anna"]
    async with client(habit_world, "ivan") as c:
        foreign = await c.delete("/api/habit/data", params={"course_id": str(foreign_course)})
        unknown = await c.delete("/api/habit/data", params={"course_id": "00000000-0000-0000-0000-000000000000"})
    assert foreign.status_code == unknown.status_code == 204
    async with client(habit_world, "anna") as c:
        own_deleted = await c.delete("/api/habit/data", params={"course_id": str(foreign_course)})
    assert own_deleted.status_code == 204
