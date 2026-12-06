"""SRV-GOAL INV-GOAL-3: no goal text reaches a model without its consent flag. [api, Hypothesis, bounded examples]

@trace INV-GOAL-3
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anyio
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from .conftest import (
    FakeJobs,
    FakeProvider,
    Pg,
    Reply,
    client,
    execute,
    fresh_pg,
    need,
    rows,
    run_turn,
    start_intake,
    world,
)

ACTIONS = st.lists(st.sampled_from(["answer", "consent_on", "consent_off", "run_job", "flip_db_consent_off"]),
                   min_size=1, max_size=10)
PROMPT_KEYS = {"task", "language", "course_title", "transcript", "slot"}


@settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(start_consent=st.booleans(), actions=ACTIONS)
def test_calls_only_under_consent(
    pg_container: tuple[Pg, Any], tmp_path: Path, start_consent: bool, actions: list[str]
) -> None:
    need("reader.goal.routes")
    reads = need("reader.goal.reads")

    async def run() -> None:
        async with world(fresh_pg(pg_container), tmp_path) as w:
            jobs = FakeJobs()
            provider = FakeProvider([Reply('{"probe": "Где?"}') for _ in range(20)])
            consent_at_call: list[bool] = []
            consent_at_enqueue: dict[str, bool] = {}  # call id → the stored flag right after its enqueue
            called_ids: list[str] = []
            async with client(w, jobs=jobs) as c:
                v = await start_intake(c, w, consent=start_consent)
                for action in actions:
                    enqueued_before = len(jobs.enqueued)
                    v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
                    if action == "answer" and v["phase"] == "ask" and v["kind"] == "text":
                        v = (await c.post(f"/api/goal/intakes/{v['intake_id']}/steps",
                                          json={"step": v["step"], "answer": "ответ"})).json()
                    elif action in ("consent_on", "consent_off"):
                        await c.post(f"/api/goal/intakes/{v['intake_id']}/consent",
                                     json={"intake": action == "consent_on"})
                    elif action == "flip_db_consent_off":
                        await execute(w.engine, "UPDATE learner_goals SET consent_intake = false")
                    elif action == "run_job" and jobs.enqueued:
                        before = len(provider.calls)
                        consent = (await rows(w.engine, "SELECT consent_intake FROM learner_goals"))[0][0]
                        call_id = str(jobs.enqueued[-1][1]["call_id"])
                        await run_turn(w, call_id, provider)
                        if len(provider.calls) > before:
                            consent_at_call.append(consent)
                            called_ids.append(call_id)
                    if len(jobs.enqueued) > enqueued_before:
                        flag = (await rows(w.engine, "SELECT consent_intake FROM learner_goals"))[0][0]
                        for _kind, args in jobs.enqueued[enqueued_before:]:
                            consent_at_enqueue[str(args["call_id"])] = flag
            assert all(consent_at_call)  # call time
            assert all(consent_at_enqueue[i] for i in called_ids)  # enqueue time, for every call that was made
            for call in provider.calls:
                prompt = json.loads(call.prompt)
                assert set(prompt) <= PROMPT_KEYS
                assert all(set(t) == {"slot", "asked", "answer"} for t in prompt["transcript"])
                if "slot" in prompt:
                    assert set(prompt["slot"]) == {"id", "name", "question", "probes_left"}
            if not start_consent and "consent_on" not in actions:
                assert provider.calls == [] and jobs.enqueued == []
            async with w.engine.connect() as conn:
                assert await reads.tutor_input(conn, w.users["ivan"], w.courses["ivan"]) is None
                assert await reads.compile_input(conn, w.users["ivan"], w.courses["ivan"]) is None

    anyio.run(run)


@pytest.mark.anyio
async def test_stored_flag_flipped_in_the_database_is_the_witness(pg: Pg, tmp_path: Path) -> None:
    """FR-GOAL-6 consent at request time: the sequence [flip_db_consent_off, answer, consent_on, run_job], fixed."""
    need("reader.goal.routes")
    jobs = FakeJobs()
    provider = FakeProvider([Reply('{"probe": "Где?"}') for _ in range(3)])
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True)
        assert (v["slot"], v["probe"]) == ("Q1", 0)
        await execute(w.engine, "UPDATE learner_goals SET consent_intake = false")
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/steps", json={"step": v["step"], "answer": "ответ"})
        assert r.status_code == 200, r.text  # the reconcile does not move `step` when no call is pending
        v = r.json()
        assert (v["slot"], v["probe"], v["by"], v["phase"]) == ("Q1", 1, "script", "ask")
        assert jobs.enqueued == []
        assert await rows(w.engine, "SELECT id FROM goal_calls") == []
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/consent", json={"intake": True})
        assert r.status_code == 200, r.text
        assert jobs.enqueued == []  # nothing pending survived to be run
        assert provider.calls == []
        # the positive control: with the stored flag true again, the next answer asks the model
        v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
        v = (await c.post(f"/api/goal/intakes/{v['intake_id']}/steps",
                          json={"step": v["step"], "answer": "ещё ответ"})).json()
        assert v["phase"] == "pending" and len(jobs.enqueued) == 1
        await run_turn(w, jobs.enqueued[-1][1]["call_id"], provider)
        assert len(provider.calls) == 1
