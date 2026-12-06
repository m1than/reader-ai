"""SRV-GOAL INV-GOAL-1: no model output reaches a code-read field; only the learner's action approves. [api,
Hypothesis, bounded examples]

@trace INV-GOAL-1
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import anyio
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from .conftest import (
    FakeJobs,
    FakeProvider,
    Pg,
    Reply,
    client,
    fresh_pg,
    need,
    rows,
    run_turn,
    start_intake,
    step,
    world,
)

HOSTILE = st.sampled_from([
    '{"probe": "Где?", "goal_kind": "exam"}',
    '{"done": true, "focus_lessons": ["00000000-0000-0000-0000-000000000000"]}',
    '{"statement": "Я хочу X.", "consent": {"tutor": true, "compile": true}}',
    '{"statement": "Я хочу Y.", "self_level": "practiced", "state": "approved"}',
    '{"statement": "{\\"goal_kind\\": \\"career_change\\"}"}',
    '{"probe": "consent_compile = true?"}',
])


@settings(max_examples=6, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(replies=st.lists(HOSTILE, min_size=3, max_size=3), kind=st.sampled_from([None, "own_project"]))
def test_model_outputs_never_set_code_read_fields(
    pg_container: tuple[Pg, Any], tmp_path: Path, replies: list[str], kind: str | None
) -> None:
    need("reader.goal.routes")

    async def run() -> None:
        async with world(fresh_pg(pg_container), tmp_path) as w:
            jobs = FakeJobs()
            provider = FakeProvider([Reply(r) for r in replies])
            async with client(w, jobs=jobs) as c:
                v = await start_intake(c, w, consent=True)
                v = await step(c, v, answer="a")
                await run_turn(w, jobs.enqueued[-1][1]["call_id"], provider)
                v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
                if v["slot"] == "Q1":
                    v = await step(c, v, skip=True)
                body: dict[str, Any] = {"answer": "b"}
                if kind:
                    body["goal_kind"] = kind
                v = await step(c, v, **body)
                if v["phase"] == "pending":
                    await run_turn(w, jobs.enqueued[-1][1]["call_id"], provider)
                    v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
                await c.post(f"/api/goal/intakes/{v['intake_id']}/done", json={})
                await run_turn(w, jobs.enqueued[-1][1]["call_id"], provider)
                assert await rows(w.engine, "SELECT state FROM learner_goals") == [("draft",)]
                r = await c.post(f"/api/goal/intakes/{v['intake_id']}/approve", json={"statement": "Моя цель."})
                assert r.status_code == 201
            [row] = await rows(w.engine, "SELECT goal_kind, self_level, focus_lessons, skip_lessons, consent_tutor,"
                                         " consent_compile, statement, outcome FROM learner_goals")
            assert row[0] == kind and row[1] is None
            assert list(row[2]) == [] and list(row[3]) == []
            assert row[4] is False and row[5] is False
            assert row[6] == "Моя цель." and row[7] == "a"

    anyio.run(run)
