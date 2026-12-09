"""SRV-HABIT exposes its habit metrics route (FR-HABIT-7)."""

# @trace FR-HABIT-7

from typing import Any

import pytest

from .conftest import client, need


def test_metrics_route_is_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert ("GET", "/api/habit/metrics") in {(route.method, route.path) for route in routes}


@pytest.mark.anyio
async def test_metrics_rejects_invalid_and_foreign_course(habit_world: Any) -> None:
    course = habit_world.courses["anna"]
    async with client(habit_world, "ivan") as c:
        foreign = await c.get("/api/habit/metrics", params={"course_id": str(course)})
        invalid = await c.get("/api/habit/metrics", params={"course_id": "not-a-uuid"})
    assert foreign.status_code == 404 and foreign.json()["error"] == "course_unknown"
    assert invalid.status_code == 400 and invalid.json()["error"] == "course_invalid"


@pytest.mark.anyio
async def test_empty_course_metrics_have_defined_nulls(habit_world: Any) -> None:
    course = habit_world.courses["anna"]
    async with client(habit_world, "anna") as c:
        response = await c.get("/api/habit/metrics", params={"course_id": str(course)})
    assert response.status_code == 200, response.text
    metrics = response.json()
    assert metrics["days_studied"] == metrics["misses"] == metrics["double_misses"] == 0
    assert metrics["cue"] == {"sessions": 0, "on_time": 0, "cues_sent": 0}
    assert metrics["first_action"] == {"count": 0, "median_interactions": None, "median_seconds": None,
                                       "within_nfr": 0}
    assert metrics["recall"]["ratings"] == 0 and metrics["recall"]["accuracy"] is None
