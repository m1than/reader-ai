"""SRV-HABIT intention route contract (FR-HABIT-2)."""

# @trace FR-HABIT-2

from typing import Any

import pytest

from .conftest import client, habit_world, need


def test_intention_handlers_are_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert {route.path for route in routes} >= {"/api/habit/intention"}


@pytest.mark.anyio
async def test_intention_is_normalized_replaced_and_private(habit_world: Any) -> None:
    course = habit_world.courses["anna"]
    async with client(habit_world, "anna") as c:
        first = await c.post("/api/habit/intention", json={"course_id": str(course), "cue_time": "08:00",
                                                               "place": "  Cafe\u0301  ", "stack": "After tea"})
        assert first.status_code == 200, first.text
        initial = first.json()["intention"]
        assert initial["place"] == "Café" and initial["stack"] == "After tea"
        updated = await c.post("/api/habit/intention", json={"course_id": str(course), "cue_time": "20:00",
                                                                 "place": "Desk"})
        assert updated.status_code == 200, updated.text
        replacement = updated.json()["intention"]
        assert replacement["cue_time"] == "20:00" and replacement["place"] == "Desk"
        assert replacement["stack"] is None and replacement["started_on"] == initial["started_on"]
        assert (await c.get("/api/habit/intention", params={"course_id": str(course)})).json()["intention"] == replacement
        bad = await c.post("/api/habit/intention", json={"course_id": str(course), "cue_time": "8:00",
                                                            "place": "Desk"})
        assert bad.status_code == 400 and bad.json()["error"] == "body_invalid"
    async with client(habit_world, "ivan") as c:
        foreign = await c.get("/api/habit/intention", params={"course_id": str(course)})
        assert foreign.status_code == 404 and foreign.json()["error"] == "course_unknown"
