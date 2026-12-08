"""SRV-HABIT logs counts only and does not expose intention text (FR-HABIT-9, FR-HABIT-11)."""

# @trace FR-HABIT-9
# @trace FR-HABIT-11

import re
from datetime import timedelta
from typing import Any

import pytest

from .conftest import ZONE, client, need, scalar


def test_observability_contract_is_declared() -> None:
    jobs = need("reader.habit.jobs")
    assert callable(jobs.make_kinds)
    assert jobs.JOB_KINDS
    assert not hasattr(need("reader.habit.cues"), "send_due")


@pytest.mark.anyio
async def test_cue_job_runs_leave_no_user_text_and_match_their_log_patterns(habit_world: Any, pg: Any,
                                                                             caplog: pytest.LogCaptureFixture) -> None:
    from jobs.conftest import jobs_env  # SRV-EVENTS' job harness runs the declared habit kinds

    course = habit_world.courses["anna"]
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    canaries = ("canary-desk-203", "canary-stack-318")
    async with client(habit_world, "anna") as c:
        saved = await c.post("/api/habit/intention", json={"course_id": str(course), "cue_time": cue_time,
                                                            "place": canaries[0], "stack": canaries[1]})
    assert saved.status_code == 200, saved.text
    caplog.set_level("INFO", logger="reader")
    async with jobs_env(pg, kinds=list(need("reader.habit.jobs").JOB_KINDS)) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 1})
        await env.work()
    lines = [record.getMessage() for record in caplog.records if record.name == "reader.habit"]
    assert lines, "a habit.cues run logs under reader.habit"
    pattern = re.compile(r"^habit\.cue outcome=(sent|noop|failed) owner=\S+ course=\S+( code=\S+)?$")
    assert all(pattern.match(line) or line.startswith("habit.cues enqueued=") for line in lines), lines
    rendered = "\n".join(record.getMessage() for record in caplog.records)
    assert all(canary not in rendered for canary in canaries)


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
