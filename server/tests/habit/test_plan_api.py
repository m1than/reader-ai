"""SRV-HABIT plan and tracker route contract (FR-HABIT-4)."""

# @trace FR-HABIT-4

from typing import Any

import pytest

from .conftest import client, habit_world, need


def test_plan_and_tracker_handlers_are_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert {route.path for route in routes} >= {"/api/habit/plan", "/api/habit/tracker"}


@pytest.mark.anyio
async def test_plan_and_tracker_validate_and_hide_foreign_courses(habit_world: Any) -> None:
    course = habit_world.courses["anna"]
    async with client(habit_world, "ivan") as c:
        plan = await c.get("/api/habit/plan", params={"course_id": str(course)})
        tracker = await c.get("/api/habit/tracker", params={"course_id": str(course)})
        assert (plan.status_code, tracker.status_code) == (404, 404)
        assert plan.json()["error"] == tracker.json()["error"] == "course_unknown"
        invalid = await c.get("/api/habit/tracker", params={"course_id": "invalid", "days": "1"})
        assert invalid.status_code == 400 and invalid.json()["error"] == "course_invalid"
    async with client(habit_world, "anna") as c:
        invalid_days = await c.get("/api/habit/tracker", params={"course_id": str(course), "days": "0"})
        assert invalid_days.status_code == 400 and invalid_days.json()["error"] == "days_invalid"
