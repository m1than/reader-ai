"""The compile pipeline's emits: stage progress, the G1 and G2 gate events, and their rollback (FR-PIPELINE-43..45).

[db] The provider is the fake CLI (no credit); the worker is the real job machinery. Every emit is an
`events` row (SRV-EVENTS FR-EVENTS-42) written in the transaction of the state change it reports.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from .conftest import BY_NAME_HINT, Pg, client, need, pipeline_env, scripts_for
from .test_gates_db import CLEAN, OUT_BASICS, _course, _sectors_script

pytestmark = pytest.mark.anyio

# @trace FR-PIPELINE-43
# @trace FR-PIPELINE-44
# @trace FR-PIPELINE-45

# The adversarial review still reports one blocking finding: the findings step writes an open_findings report.
OPEN = [dict(row) for row in CLEAN]
OPEN[2] = {**OPEN[2], "blocking": 1, "nonblocking": 0}


async def _events(env: Any, kind: str) -> list[Any]:
    return await env.rows("SELECT payload FROM events WHERE kind = :k ORDER BY id", k=kind)


async def _converge(env: Any, c: Any, lesson: Any, results: list[dict[str, Any]]) -> str:
    env.cli.scripts[:] = scripts_for(results, "pass")
    run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
    for _ in range(3):
        await env.work()
    return str(run)


async def test_a_converged_run_appends_one_stage_done_per_completed_step(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        async with client(env) as c:
            run = await _converge(env, c, lesson, CLEAN)
        steps = await env.rows("SELECT step, stage FROM compile_steps WHERE run_id = :r ORDER BY step", r=run)
        events = await _events(env, "pipeline.stage_done")
        assert len(events) == len(steps) > 0
        for (payload,), (step, stage) in zip(events, steps, strict=True):
            assert payload["run_id"] == run
            assert payload["lesson_id"] == str(lesson)
            assert (payload["step"], payload["stage"]) == (step, stage)


async def test_a_step_that_writes_no_row_appends_no_event(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        async with client(env) as c:
            run = await _converge(env, c, lesson, CLEAN)
        # a replayed step: the same run's steps are not written twice, so the event count stays at the row count
        rows = await env.scalar("SELECT count(*) FROM compile_steps WHERE run_id = :r", r=run)
        assert await env.scalar("SELECT count(*) FROM events WHERE kind = 'pipeline.stage_done'") == rows


async def test_a_sectors_run_that_reaches_proposed_appends_one_g1_event(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script(OUT_BASICS)]
        async with client(env) as c:
            body = (await c.post(f"/api/courses/{course}/sectors/proposals")).json()
            await env.work()
        events = await _events(env, "pipeline.g1_waiting")
        assert len(events) == 1
        assert events[0][0] == {"course_id": course, "proposal_id": body["id"]}
        deliveries = await env.scalar(
            "SELECT count(*) FROM notify_deliveries d JOIN events e ON e.id = d.event_id "
            "WHERE e.kind = 'pipeline.g1_waiting'")
        assert deliveries == await env.scalar("SELECT count(*) FROM notify_links")


async def test_a_sectors_run_that_does_not_reach_proposed_appends_no_g1_event(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script("not json")]
        async with client(env) as c:
            await c.post(f"/api/courses/{course}/sectors/proposals")
            await env.work()
        assert await _events(env, "pipeline.g1_waiting") == []


async def test_a_publish_appends_no_event_and_a_publishable_run_appends_one_g2(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        async with client(env) as c:
            run = await _converge(env, c, lesson, CLEAN)
            g2 = await _events(env, "pipeline.g2_waiting")
            assert len(g2) == 1
            assert g2[0][0] == {"course_id": await _course_of(env, lesson), "lesson_id": str(lesson), "run_id": run}
            before = await env.scalar("SELECT count(*) FROM events WHERE kind LIKE 'pipeline.%'")
            assert (await c.post(f"/api/compiles/{run}/publish")).status_code == 200
        assert await env.scalar("SELECT count(*) FROM events WHERE kind LIKE 'pipeline.%'") == before


async def _course_of(env: Any, lesson: Any) -> str:
    return str(await env.scalar("SELECT course_id FROM lessons WHERE id = :l", l=lesson))


async def test_an_open_findings_run_appends_no_g2_event(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        async with client(env) as c:
            await _converge(env, c, lesson, OPEN)
        assert await _events(env, "pipeline.g2_waiting") == []


async def test_an_emit_failure_rolls_back_the_gated_report_and_appends_nothing(
    pg: Pg, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    signals = need("reader.pipeline.signals")

    async def failing(conn: Any, *args: Any) -> None:
        raise RuntimeError("emit failed")

    monkeypatch.setattr(signals, "gate_waiting", failing)
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        async with client(env) as c:
            run = await _converge(env, c, lesson, CLEAN)
        assert await _events(env, "pipeline.g2_waiting") == []
        assert await env.scalar("SELECT g2 FROM compile_runs WHERE id = :r", r=run) is None


async def test_gate_waiting_refuses_an_unknown_gate(pg: Pg, tmp_path: Any) -> None:
    signals = need("reader.pipeline.signals")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        async with env.engine.begin() as conn:
            with pytest.raises(ValueError):
                await signals.gate_waiting(conn, uuid.uuid4(), "g3", uuid.uuid4())
