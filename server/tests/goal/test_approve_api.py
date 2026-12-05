"""SRV-GOAL FR-GOAL-11: approving an intake's draft. [api]

@trace FR-GOAL-11
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import Pg, approve, client, i1_to_summary, need, rows, scalar, start_intake, step, world

pytestmark = pytest.mark.anyio


async def test_approve_numbers_versions_and_cleans_turns(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await i1_to_summary(c, w)
        draft = v["statement_draft"]
        out = await approve(c, v, consent_tutor=True)
        assert out["version"] == 1
        row = (await rows(w.engine, "SELECT state, version, supersedes, statement, statement_draft,"
                                    " statement_draft_source, consent_tutor, consent_compile, focus_lessons,"
                                    " skip_lessons, approved_at IS NOT NULL FROM learner_goals"))[0]
        assert row[:8] == ("approved", 1, None, "Я хочу проверять подписи сам.", draft, "template", True, False)
        assert list(row[8]) == [w.lessons["ivan"][0]] and list(row[9]) == [w.lessons["ivan"][3]]
        assert row[10] is True
        assert await scalar(w.engine, "SELECT count(*) FROM goal_turns") == 0
        assert await scalar(w.engine, "SELECT count(*) FROM goal_calls") == 0
        counters = (await rows(w.engine, "SELECT phase, learner_turns, calls, summary_source FROM goal_intakes"))[0]
        assert counters == ("closed", 8, 0, "template")
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/steps", json={"step": v["step"], "skip": True})
        assert (r.status_code, r.json()["error"]) == (409, "intake_closed")
        second = await i1_to_summary(c, w)
        out = await approve(c, second)
        assert out["version"] == 2
        assert await scalar(w.engine, "SELECT supersedes FROM learner_goals WHERE version = 2") == 1


async def test_approve_refusals(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await start_intake(c, w)
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/approve", json={"statement": "Я хочу."})
        assert (r.status_code, r.json()["error"]) == (409, "not_in_summary")
        m = await start_intake(c, w, material="up-1")
        r = await c.post(f"/api/goal/intakes/{m['intake_id']}/done", json={})
        assert r.json()["phase"] == "summary"
        r = await c.post(f"/api/goal/intakes/{m['intake_id']}/approve", json={"statement": "Я хочу."})
        assert (r.status_code, r.json()["error"]) == (409, "not_attached")
        v = await i1_to_summary(c, w)
        for body in ({"statement": "  "}, {"statement": "x", "goal_kind": "hobby"}, {"statement": "x", "extra": 1},
                     {"statement": "x", "use_contexts": [{"where": "w" * 121, "how": ""}]}):
            r = await c.post(f"/api/goal/intakes/{v['intake_id']}/approve", json=body)
            assert (r.status_code, r.json()["error"]) == (400, "goal_invalid"), body
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/approve",
                         json={"statement": "x", "focus_lessons": [str(w.lessons["anna"][0])]})
        assert (r.status_code, r.json()["error"]) == (400, "lesson_unknown")
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals WHERE state = 'approved'") == 0


async def test_absent_keys_keep_the_draft_values(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await i1_to_summary(c, w)
        await approve(c, v, why="Своими словами")
        row = (await rows(w.engine, "SELECT outcome, why, evidence FROM learner_goals"))[0]
        assert row == ("Ответ Q1.0.", "Своими словами", "Ответ Q3.0.\nОтвет Q3.1.")
        v2 = await start_intake(c, w)
        assert v2["intake_id"] != v["intake_id"]
        await step(c, v2, answer="x")
