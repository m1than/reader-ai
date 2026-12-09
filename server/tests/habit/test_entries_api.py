"""SRV-HABIT records first-action entries and scopes deletion to the learner (FR-HABIT-8/-9, INV-HABIT-3)."""

# @trace FR-HABIT-8
# @trace FR-HABIT-9
# @trace INV-HABIT-3

from typing import Any

import pytest
from sqlalchemy import text

from .conftest import client, need, scalar


def test_entry_and_delete_routes_are_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert {route.path for route in routes} >= {"/api/habit/entries", "/api/habit/data"}


@pytest.mark.anyio
async def test_delete_hides_foreign_and_unknown_course_existence(habit_world: Any) -> None:
    # The declared app serves this test: SRV-AUTH FR-AUTH-51 registers Habit's routes in ROUTERS (FR-HABIT-12).
    foreign_course = habit_world.courses["anna"]
    async with client(habit_world, "anna") as c:
        created = await c.post("/api/habit/intention", json={"course_id": str(foreign_course), "cue_time": "08:00",
                                                               "place": "Desk"})
    assert created.status_code == 200, created.text
    async with client(habit_world, "ivan") as c:
        foreign = await c.delete("/api/habit/data", params={"course_id": str(foreign_course)})
        unknown = await c.delete("/api/habit/data", params={"course_id": "00000000-0000-0000-0000-000000000000"})
    assert foreign.status_code == unknown.status_code == 204
    async with client(habit_world, "anna") as c:
        still_owned = await c.get("/api/habit/intention", params={"course_id": str(foreign_course)})
    assert still_owned.status_code == 200 and still_owned.json()["intention"] is not None
    async with habit_world.engine.begin() as conn:
        await conn.execute(text("UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :course"),
                           {"course": foreign_course})
    async with client(habit_world, "anna") as c:
        own_deleted = await c.delete("/api/habit/data", params={"course_id": str(foreign_course)})
    assert own_deleted.status_code == 204
    assert await scalar(habit_world, "SELECT count(*) FROM habit_intentions WHERE owner_id = :owner AND course_id = :course",
                        owner=habit_world.users["anna"], course=foreign_course) == 0
