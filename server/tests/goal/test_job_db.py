"""SRV-GOAL FR-GOAL-7, FR-GOAL-9: the `goal.turn` job — its JobKind, the StageCall it makes, its pre-call checks,
the SRV-AGENT code mapping, exactly-once resolution and its write set. [db, fake Provider]

@trace FR-GOAL-7 FR-GOAL-9
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    FIXTURES,
    FakeJobs,
    FakeProvider,
    Pg,
    Reply,
    World,
    bounds,
    client,
    execute,
    fresh_pg,
    need,
    rows,
    run_turn,
    scalar,
    start_intake,
    step,
    world,
)

pytestmark = pytest.mark.anyio


async def pending_call(w: World, jobs: FakeJobs, c: Any, answer: str = "a") -> tuple[dict[str, Any], str]:
    v = await start_intake(c, w, consent=True)
    v = await step(c, v, answer=answer)
    return v, str(jobs.enqueued[-1][1]["call_id"])


async def test_job_kind_records() -> None:
    jobs = need("reader.goal.jobs")
    turn, sweep = jobs.make_kinds(jobs.default_deps())
    assert (turn.name, turn.queue, turn.key, turn.max_attempts, turn.transient, turn.timeout_s, turn.priority) == (
        "goal.turn", "goal", ("call_id",), 1, (), bounds()["call_timeout_s"], 100,
    )
    assert set(turn.args.model_json_schema()["properties"]) == {"call_id"}
    assert (sweep.name, sweep.queue, sweep.key, sweep.max_attempts, sweep.timeout_s, sweep.priority) == (
        "goal.sweep", "goal", ("slot",), 1, 60, 0,
    )
    assert sweep.periodic is not None
    assert [k.name for k in jobs.JOB_KINDS] == ["goal.turn", "goal.sweep"]


async def test_the_stage_call(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.jobs")
    jobs, provider = FakeJobs(), FakeProvider([Reply('{"done": true}')])
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        _v, call_id = await pending_call(w, jobs, c)
        w.clock.advance(2)
        await run_turn(w, call_id, provider)
        call = provider.calls[0]
        intake = await scalar(w.engine, "SELECT intake_id FROM goal_calls WHERE id = :i", i=call_id)
        b = bounds()
        assert (call.owner_id, call.run_id, call.lesson_id, call.stage, call.task, call.attempt) == (
            w.users["ivan"], intake, None, "intake", "intake", 1,
        )
        assert call.system == (FIXTURES / "intake-v1.md").read_text(encoding="utf-8")
        assert (call.max_output_tokens, call.run_cap_usd, call.daily_budget_usd) == (
            b["max_output_tokens"], Decimal(str(b["intake_cap_usd"])), Decimal(str(b["intake_daily_usd"])),
        )
        assert call.floor_usd == Decimal(0)
        assert call.thinking_off is True and call.abort_on_retry is True
        assert call.api_thinking_off is False  # FR-GOAL-7: the intake does not opt in to FR-AGENT-13 (a2)
        assert 7.5 <= call.deadline_s <= 8.0  # 10 s from submission, 2 s already gone
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=call_id) == "done"


async def test_no_call_when_not_pending_or_too_late_or_without_consent(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.jobs")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v, call_id = await pending_call(w, jobs, c)
        w.clock.advance(bounds()["queue_wait_max_s"] + 0.5)
        provider = FakeProvider()
        await run_turn(w, call_id, provider)
        assert provider.calls == []
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=call_id) == "late_queued"
        await run_turn(w, call_id, provider)  # no longer pending
        assert provider.calls == []
        v = await step(c, (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json(), answer="b")
        second = str(jobs.enqueued[-1][1]["call_id"])
        await execute(w.engine, "UPDATE learner_goals SET consent_intake = false")
        await run_turn(w, second, provider)
        assert provider.calls == []
        assert (await rows(w.engine, "SELECT state, codes FROM goal_calls WHERE id = :i", i=second))[0] == (
            "refused", ["consent_off"],
        )


async def test_a_tombstoned_course_refuses_the_call(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.jobs")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        _v, call_id = await pending_call(w, jobs, c)
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c",
                      c=w.courses["ivan"])
        provider = FakeProvider()
        await run_turn(w, call_id, provider)
        assert provider.calls == []
        assert (await rows(w.engine, "SELECT state, codes FROM goal_calls WHERE id = :i", i=call_id))[0] == (
            "refused", ["course_deleted"],
        )


CODES = [
    ("budget_exhausted", "refused"), ("daily_budget_exhausted", "refused"), ("monthly_budget_exhausted", "refused"),
    ("task_budget_exhausted", "refused"), ("index_budget_exhausted", "refused"), ("eval_budget_exhausted", "refused"),
    ("provider_missing", "refused"), ("unknown_model", "refused"), ("line_invalid", "refused"),
    ("cap_missing", "refused"), ("deadline_exceeded", "late"), ("sdk_error", "error"), ("rate_limited", "error"),
    ("provider_unavailable", "error"), ("upstream_retry", "error"), ("tools_mismatch", "error"),
]


@pytest.mark.parametrize(("code", "state"), CODES)
async def test_code_mapping(pg: Pg, tmp_path: Path, code: str, state: str) -> None:
    need("reader.goal.jobs")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        _v, call_id = await pending_call(w, jobs, c)
        await run_turn(w, call_id, FakeProvider([Reply(code=code)]))
        got = (await rows(w.engine, "SELECT state, codes FROM goal_calls WHERE id = :i", i=call_id))[0]
        assert got[0] == state
        if state in ("refused", "error"):
            assert code in got[1]


async def race_once(w: World, calls: Any) -> None:
    jobs = FakeJobs()
    async with client(w, jobs=jobs) as c:
        v, call_id = await pending_call(w, jobs, c)
        await execute(w.engine, "UPDATE goal_calls SET started_at = :t WHERE id = :i", t=w.clock(), i=call_id)
        w.clock.advance(9.99)
        job_now = w.clock()  # the job's clock reading, before the deadline, taken before the reader advances the clock

        async def job() -> None:
            async with w.engine.connect() as conn, conn.begin():
                await calls.resolve(conn, call_id, "ok", [], "Где?", now=job_now)  # as the job, on its clock

        async def reader() -> None:
            w.clock.advance(0.02)
            await c.get(f"/api/goal/intakes/{v['intake_id']}")

        await asyncio.gather(job(), reader())
    turns = await rows(w.engine, "SELECT probe, asked_by FROM goal_turns WHERE probe = 1")
    assert len(turns) == 1  # one outcome applied, by whichever won
    assert await scalar(w.engine, "SELECT step FROM goal_intakes") == 3  # start 1, the answer 2, one resolution 3


async def test_exactly_once_against_a_racing_deadline_read(pg_container: tuple[Pg, Any], tmp_path: Path) -> None:
    calls = need("reader.goal.calls")
    for n in range(bounds()["concurrent_runs"] // 10):  # each repetition migrates a fresh database
        async with world(fresh_pg(pg_container), tmp_path / f"r{n}") as w:
            await race_once(w, calls)


async def test_the_write_set(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.jobs")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        _v, call_id = await pending_call(w, jobs, c)
        cols = "goal_kind, self_level, focus_lessons, skip_lessons, consent_intake, consent_tutor, consent_compile," \
               " outcome, why, evidence, experience, obstacle, if_then, statement, use_contexts, state, version"
        before = await rows(w.engine, f"SELECT {cols} FROM learner_goals")
        others = await rows(w.engine, "SELECT count(*) FROM agent_spend")
        await run_turn(w, call_id, FakeProvider([Reply('{"probe": "Почему?"}')]))
        assert await rows(w.engine, f"SELECT {cols} FROM learner_goals") == before
        assert await rows(w.engine, "SELECT count(*) FROM agent_spend") == others  # the fake writes no ledger
