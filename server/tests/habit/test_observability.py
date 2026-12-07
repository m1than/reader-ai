"""SRV-HABIT logs counts only and does not expose intention text (FR-HABIT-9)."""

# @trace FR-HABIT-9

from typing import Any

import pytest

from .conftest import client, need


def test_observability_contract_is_declared() -> None:
    assert callable(need("reader.habit.cues").send_due)


@pytest.mark.anyio
async def test_user_text_never_enters_route_logs(habit_world: Any, caplog: pytest.LogCaptureFixture) -> None:
    course = habit_world.courses["anna"]
    canaries = ("place-canary-928", "stack-canary-417", "obstacle-canary-626", "ifthen-canary-513")
    caplog.set_level("INFO", logger="reader")
    async with client(habit_world, "anna") as c:
        response = await c.post("/api/habit/intention", json={"course_id": str(course), "cue_time": "08:00",
                                                                 "place": canaries[0], "stack": canaries[1],
                                                                 "obstacle": canaries[2], "if_then": canaries[3]})
    assert response.status_code == 200, response.text
    rendered = "\n".join(record.getMessage() for record in caplog.records)
    assert all(canary not in rendered for canary in canaries)
