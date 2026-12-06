"""SRV-GOAL FR-GOAL-23: the intake report (M1, M2, the fallback share), counters only. [db]

@trace FR-GOAL-23
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from .conftest import FakeJobs, FakeProvider, Pg, Reply, client, need, run_turn, start_intake, step, world

pytestmark = pytest.mark.anyio
CANARY = "CANARY-REPORT-31b"


async def test_counters_after_an_i2_intake(pg: Pg, tmp_path: Path) -> None:
    report = need("reader.goal.report")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True)
        v = await step(c, v, answer=f"Q1 {CANARY}")
        await run_turn(w, jobs.enqueued[-1][1]["call_id"], FakeProvider([Reply('{"probe": "no question"}')]))  # invalid
        v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
        v = await step(c, v, answer="probe answer")
        await run_turn(w, jobs.enqueued[-1][1]["call_id"], FakeProvider([Reply(code="daily_budget_exhausted")]))
        v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
        v = await step(c, v, answer="second probe answer")  # Q1 done: next Q2
        v = await step(c, v, answer="Q2 answer")
        w.clock.advance(11)  # the job never runs: late_queued
        v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/done", json={})
        await run_turn(w, jobs.enqueued[-1][1]["call_id"], FakeProvider([Reply('{"statement": "Я хочу ABCD."}')]))
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/approve", json={"statement": "Я хочу ABXD."})
        assert r.status_code == 201
        async with w.engine.connect() as conn:
            [row] = await report.intakes(conn, w.users["ivan"])
    assert row["learner_turns"] == 4
    assert row["calls"] == 2  # Provider calls made: the invalid probe and the summary
    assert row["fallbacks"] == 1 and row["refused"] == 1 and row["late_queued"] == 1
    assert row["summary_source"] == "model"
    assert row["statement_draft_chars"] == len("Я хочу ABCD.")
    assert row["statement_edit_chars"] == 1  # Levenshtein("Я хочу ABCD.", "Я хочу ABXD.")
    assert row["slots"]["Q1"] == "answered" and row["slots"]["Q3"] == "not_reached"
    assert CANARY not in json.dumps(row, ensure_ascii=False, default=str)
