"""The compile pipeline's emits: stage progress, the G1 and G2 gate events, and their rollback (FR-PIPELINE-43..45).

[db] The provider is the fake CLI (no credit); the worker is the real job machinery. Every emit is an
`events` row (SRV-EVENTS FR-EVENTS-42) written in the transaction of the state change it reports.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any, Final

import pytest

from .conftest import BY_NAME_HINT, Pg, client, need, pipeline_env, scripts_for
from .test_gates_db import CLEAN, OUT_BASICS, _course, _sectors_script
from .test_loop_rule_db import DEFAULTS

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


STAGE_EVENTS: Final = "SELECT count(*) FROM events WHERE kind = 'pipeline.stage_done'"
G2_DELIVERIES: Final = (
    "SELECT count(*) FROM notify_deliveries d JOIN events e ON e.id = d.event_id WHERE e.kind = 'pipeline.g2_waiting'"
)


async def _link_telegram(env: Any) -> None:
    from sqlalchemy import text

    async with env.engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO notify_links (owner_id, channel, address, linked_at) VALUES (:o, 'telegram', '1001', now())"),
            {"o": env.users["ivan"]},
        )


async def _step_counts(conn: Any, run: str) -> tuple[int, int]:
    from sqlalchemy import text

    steps = await conn.execute(text("SELECT count(*) FROM compile_steps WHERE run_id = :r"), {"r": run})
    events = await conn.execute(
        text("SELECT count(*) FROM events WHERE kind = 'pipeline.stage_done' AND payload->>'run_id' = :r"), {"r": run}
    )
    return steps.scalar_one(), events.scalar_one()


async def test_a_replayed_step_appends_no_second_event(pg: Pg, tmp_path: Any) -> None:
    steps_mod = need("reader.pipeline.steps")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        async with client(env) as c:
            run = await _converge(env, c, lesson, CLEAN)
        rows = await env.rows("SELECT step, stage, input_sha256 FROM compile_steps WHERE run_id = :r ORDER BY step", r=run)
        before = await env.scalar(STAGE_EVENTS)
        assert before == len(rows) > 0
        step, stage, sha = rows[0]
        # the step's row exists, so the job only moves the run on: nothing is written, no event is appended
        async with env.engine.begin() as conn:
            await steps_mod.handle(SimpleNamespace(run_id=str(run), step=step, stage=stage, input_sha256=sha), conn, None)
        assert await env.scalar(STAGE_EVENTS) == before
        assert await env.scalar("SELECT count(*) FROM compile_steps WHERE run_id = :r", r=run) == len(rows)


async def test_a_step_whose_event_append_fails_leaves_no_row_and_no_event(
    pg: Pg, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps_mod = need("reader.pipeline.steps")
    real_append = steps_mod.append_event
    failures: list[str] = []

    async def failing(conn: Any, kind: str, payload: Any, **kwargs: Any) -> Any:
        if kind == "pipeline.stage_done":
            failures.append(kind)
            raise RuntimeError("append failed")
        return await real_append(conn, kind, payload, **kwargs)

    monkeypatch.setattr(steps_mod, "append_event", failing)
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        run = await env.compile()
        for _ in range(3):
            await env.work()
        assert failures  # the first step (draft) wrote its row and then failed at the append
        assert await env.scalar("SELECT count(*) FROM compile_steps WHERE run_id = :r", r=run) == 0
        assert await env.scalar(STAGE_EVENTS) == 0


async def test_a_step_row_and_its_event_commit_together(pg: Pg, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    steps_mod = need("reader.pipeline.steps")
    real_append = steps_mod.append_event
    seen: list[tuple[int, int, int, int]] = []

    async def probing(conn: Any, kind: str, payload: Any, **kwargs: Any) -> Any:
        result = await real_append(conn, kind, payload, **kwargs)
        if kind == "pipeline.stage_done":
            # inside the job's transaction (the row and the event are written) and from a second connection
            inside = await _step_counts(conn, payload["run_id"])
            async with env.engine.connect() as other:
                outside = await _step_counts(other, payload["run_id"])
            seen.append((*inside, *outside))
        return result

    monkeypatch.setattr(steps_mod, "append_event", probing)
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        async with client(env) as c:
            run = await _converge(env, c, lesson, CLEAN)
        assert len(seen) == await env.scalar("SELECT count(*) FROM compile_steps WHERE run_id = :r", r=run) > 0
        for own_steps, own_events, out_steps, out_events in seen:
            assert (own_steps, own_events) == (out_steps + 1, out_events + 1)
        assert await env.scalar(STAGE_EVENTS) == len(seen)


async def test_a_run_cancelled_during_its_findings_step_appends_no_g2_and_writes_no_report(
    pg: Pg, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import text

    steps_mod = need("reader.pipeline.steps")
    real_finish = steps_mod._finish
    called: list[str] = []

    async def cancel_then_finish(conn: Any, rt: Any, run: Any, steps: Any, final: Any, final_sha: str, *rest: Any) -> None:
        called.append("_finish")
        # the cancel is in this transaction, before _finish's guarded UPDATE (which then matches no row)
        await conn.execute(text("UPDATE compile_runs SET cancelled_at = now() WHERE id = :r"), {"r": run.id})
        await real_finish(conn, rt, run, steps, final, final_sha, *rest)

    monkeypatch.setattr(steps_mod, "_finish", cancel_then_finish)
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        await _link_telegram(env)
        async with client(env) as c:
            run = await _converge(env, c, lesson, CLEAN)
        assert called == ["_finish"]  # the wrapper ran, so the checks below cover the cancelled path
        assert await _events(env, "pipeline.g2_waiting") == []
        assert await env.scalar(G2_DELIVERIES) == 0
        assert await env.rows("SELECT g2, finished_at FROM compile_runs WHERE id = :r", r=run) == [(None, None)]


async def test_a_budget_refused_run_appends_no_g2_event(pg: Pg, tmp_path: Any) -> None:
    budgets = {"draft": 4.0, "fact_check": 0.3, "review": 4.0}  # the fact_check reserve 0.38 > 0.30 (test_loop_rule_db)
    async with pipeline_env(pg, tmp_path, task_budgets=budgets, floors=DEFAULTS["reserves"]) as env:
        await env.import_plan()
        await _link_telegram(env)
        env.cli.scripts[:] = scripts_for([{"stage": "draft", "cost": 0.6}], "pass")
        run = await env.compile()
        for _ in range(6):
            await env.work()
        assert await env.scalar("SELECT budget_refused FROM compile_runs WHERE id = :r", r=run) is not None
        assert await _events(env, "pipeline.g2_waiting") == []
        assert await env.scalar(G2_DELIVERIES) == 0
        g2 = await env.scalar("SELECT g2 FROM compile_runs WHERE id = :r", r=run)
        assert g2["publishable"] is False  # the findings step still wrote its (refused) report


async def test_a_sectors_run_that_reaches_proposed_appends_one_g1_event(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        await _link_telegram(env)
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
        assert deliveries == 1  # one linked chat, one delivery row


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
        await _link_telegram(env)
        async with client(env) as c:
            run = await _converge(env, c, lesson, CLEAN)
            g2 = await _events(env, "pipeline.g2_waiting")
            assert len(g2) == 1
            assert g2[0][0] == {"course_id": await _course_of(env, lesson), "lesson_id": str(lesson), "run_id": run}
            assert await env.scalar(G2_DELIVERIES) == 1  # one delivery row for the linked chat
            before = await env.scalar("SELECT count(*) FROM events WHERE kind LIKE 'pipeline.%'")
            assert (await c.get(f"/api/compiles/{run}")).status_code == 200  # a status read appends nothing
            assert await env.scalar("SELECT count(*) FROM events WHERE kind LIKE 'pipeline.%'") == before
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
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env, env.engine.begin() as conn:
        with pytest.raises(ValueError, match="unknown gate"):
            await signals.gate_waiting(conn, uuid.uuid4(), "g3", uuid.uuid4())
