# @trace FR-PIPELINE-32, FR-PIPELINE-33, FR-PIPELINE-8, FR-PIPELINE-12, INV-PIPELINE-7, INV-PIPELINE-2
"""The `prerequisites` stage on the real job machinery and SRV-KB's real registry (SRV-PIPELINE graded_revision;
ADR-0041 Decisions 1 and 4): its place after a passed stop, its call, no lesson revision, the concept batch, the
G2 record, reuse, cycle and G1-order reports, the withdrawal of a stale batch and the cancel reads. [db]"""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import BY_NAME_HINT, MATERIAL, Pg, need, pipeline_env, plan, scripts_for

pytestmark = pytest.mark.anyio
CLEAN = [
    {"stage": "draft", "cost": 0.6},
    {"stage": "fact_check", "cost": 0.24, "unsupported": 0, "contradicted": 0},
    {"stage": "adversarial_review", "cost": 0.5, "blocking": 0, "nonblocking": 1},
    {"stage": "prerequisites", "cost": 0.43},
]
FAILING = [  # VEC-PIPELINE-2 four-checks-fail-once: stops loop_limit, so no prerequisites step
    {"stage": "draft", "cost": 0.6, "rules": "fail"},
    {"stage": "revise", "cost": 0.87, "lab": "fail"},
    {"stage": "revise", "cost": 0.87},
    {"stage": "fact_check", "cost": 0.24, "unsupported": 1, "contradicted": 0},
    {"stage": "revise", "cost": 0.87},
    {"stage": "fact_check", "cost": 0.24, "unsupported": 0, "contradicted": 0},
    {"stage": "adversarial_review", "cost": 0.5, "blocking": 1, "nonblocking": 2},
]


async def _compile(env: Any, results: list[dict[str, Any]]) -> tuple[uuid.UUID, dict[str, Any]]:
    from .conftest import lab_modes

    env.cli.scripts[:] = scripts_for(results, "pass")
    env.verify.modes[:] = lab_modes(results)
    run = await env.compile()
    for _ in range(6):
        await env.work()
    return run, await env.state(run)


async def _step(env: Any, run: uuid.UUID, stage: str) -> Any:
    rows = await env.rows(
        "SELECT report, output_sha256, input_sha256 FROM compile_steps WHERE run_id = :r AND stage = :s", r=run, s=stage
    )
    return rows[0] if rows else None


async def _batches(env: Any) -> list[Any]:
    return await env.rows("SELECT id, status FROM kb_batches WHERE owner_id = :o ORDER BY created_at, id",
                          o=env.users["ivan"])


async def _approve(env: Any, batch: Any) -> None:
    store = need("reader.kb.store")
    async with env.engine.begin() as conn:
        await store.decide(conn, env.users["ivan"], batch, approve=True)


async def test_a_clean_run_proposes_one_batch_and_records_it_at_g2(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        run, status = await _compile(env, CLEAN)
        assert status["state"] == "converged", status
        assert [s["stage"] for s in status["steps"]][-3:] == ["adversarial_review", "prerequisites", "findings"]
        # the call: the lesson's source first, the prerequisites prompt last; the compact notebook and teaches
        prompts = need("reader.pipeline.prompts")
        system, _ = env.cli.systems[3]
        assert system.endswith(prompts.load().text("prerequisites"))
        assert system.startswith("⟦source⟧ s1 ")
        user = json.loads(env.cli.requests[3].prompt)
        assert set(user) == {"notebook", "teaches"}
        assert user["teaches"] == ["con:consensus", "con:finality"] == user["notebook"]["teaches"]
        # no lesson revision (FR-PIPELINE-12 revised)
        step = await _step(env, run, "prerequisites")
        assert step[1] is None
        assert await env.scalar(
            "SELECT count(*) FROM lesson_revision_stages WHERE lesson_id = :l AND stage = 'prerequisites'",
            l=env.lesson,
        ) == 0
        report = step[0]
        assert report["invalid"] == 1
        assert report["edges"] == [
            {"from": "con:finality", "to": "con:consensus", "source": None},
            {"from": "con:consensus", "to": "con:hash", "source": f"{MATERIAL}:0"},
        ]
        kb = report["kb"]
        assert (kb["registry_version"], kb["concepts"], kb["edges"], kb["kept"]) == (0, 3, 2, 2)
        assert kb["dropped"] == [] and kb["order_conflicts"] == [] and kb["unproposed"] == []
        (batch,) = await _batches(env)
        assert (str(batch[0]), batch[1]) == (kb["batch"], "proposed")
        concepts = await env.rows("SELECT id, label FROM kb_concepts WHERE batch_id = :b ORDER BY id", b=batch[0])
        assert [tuple(c) for c in concepts] == [
            ("con:consensus", "consensus"), ("con:finality", "finality"), ("con:hash", "hash")
        ]
        edges = await env.rows(
            "SELECT concept_id, requires_id, source FROM kb_edges WHERE batch_id = :b ORDER BY concept_id", b=batch[0]
        )
        assert [tuple(e) for e in edges] == [
            ("con:consensus", "con:hash", f"{MATERIAL}:0"), ("con:finality", "con:consensus", None)
        ]
        # G2 (FR-PIPELINE-8 revised): the record, nothing withdrawn, publishable as before
        assert status["g2"]["prerequisites"] == kb
        assert status["g2"]["withdrawn"] == 0
        assert status["g2"]["publishable"] is True, status["g2"]
        # INV-PIPELINE-4: no concept id in any log line
        assert "con:" not in "\n".join(r.getMessage() for r in caplog.records)


async def test_a_recompile_reuses_the_call_and_settles_against_the_new_registry(pg: Pg, tmp_path: Path) -> None:
    """INV-PIPELINE-2 revised: zero provider calls; after the owner approved the first batch, nothing is new."""
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        run1, _ = await _compile(env, CLEAN)
        (batch,) = await _batches(env)
        await _approve(env, batch[0])
        calls = len(env.cli.requests)
        run2, status = await _compile(env, [])
        assert len(env.cli.requests) == calls
        assert status["state"] == "converged"
        assert [s["stage"] for s in status["steps"] if s["reused"]][-1] == "prerequisites"
        first, second = await _step(env, run1, "prerequisites"), await _step(env, run2, "prerequisites")
        assert second[2] == first[2]  # the same input_sha256
        assert second[0]["edges"] == first[0]["edges"]
        kb = second[0]["kb"]
        assert (kb["registry_version"], kb["batch"], kb["concepts"], kb["edges"], kb["kept"]) == (1, None, 0, 0, 2)
        assert status["g2"]["withdrawn"] == 0
        assert [b[1] for b in await _batches(env)] == ["approved"]


async def test_a_cycle_closing_edge_is_dropped_and_reported(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.kb.store")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        async with env.engine.begin() as conn:
            prior = await store.propose(
                conn, env.users["ivan"], lesson_id=None,
                concepts=[("con:consensus", "consensus"), ("con:hash", "hash")], aliases=[],
                edges=[("con:hash", "con:consensus", None)],
            )
        await _approve(env, prior)
        _, status = await _compile(env, CLEAN)
        kb = status["g2"]["prerequisites"]
        assert kb["dropped"] == [{"from": "con:consensus", "to": "con:hash", "reason": "cycle"}]
        assert (kb["concepts"], kb["edges"], kb["kept"]) == (1, 1, 1)
        edges = await env.rows("SELECT concept_id, requires_id FROM kb_edges WHERE batch_id = :b", b=uuid.UUID(kb["batch"]))
        assert [tuple(e) for e in edges] == [("con:finality", "con:consensus")]


async def test_an_edge_into_a_later_lessons_teaches_is_an_order_conflict(pg: Pg, tmp_path: Path) -> None:
    courses = need("reader.pipeline.courses")
    nb_mod = need("reader.pipeline.notebook")
    store = need("reader.lessons.store")
    source = need("reader.pipeline.source")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        ivan = env.users["ivan"]
        three = plan()
        three["lessons"].append({"id": "L03", "title": "Third", "chapter": 3, "pages": {"pdf": [62, 62]}})
        async with env.engine.begin() as conn:
            await courses.import_plan(conn, ivan, three)
        ids = {r[0]: r[1] for r in await env.rows(
            "SELECT plan_lesson_id, lesson_id FROM course_plans WHERE owner_id = :o", o=ivan)}
        env.lesson = ids["L02"]
        aliases = source.render(env.spans.spans).aliases
        for plan_id in ("L01", "L03"):  # an earlier and a later lesson, both teaching con:hash
            built = nb_mod.build(
                {"teaches": ["con:hash"], "cells": [{"id": "notes", "kind": "notes", "source": ""}]},
                title="T", aliases=aliases, material_title="M", stage="draft", prompt_version="v1", model="m",
                previous=None,
            )
            async with env.engine.begin() as conn:
                await store.write_revision(conn, env.blobs, ivan, ids[plan_id], nb_mod.to_bytes(built.notebook),
                                           "fixture", {})
        ordinal = await env.scalar("SELECT ordinal FROM lessons WHERE id = :l", l=ids["L03"])
        _, status = await _compile(env, CLEAN)
        kb = status["g2"]["prerequisites"]
        assert kb["order_conflicts"] == [
            {"from": "con:consensus", "to": "con:hash", "lesson_id": str(ids["L03"]), "ordinal": ordinal}
        ]
        assert kb["kept"] == 2  # the conflicting edge stays


async def test_a_run_ending_without_a_batch_withdraws_the_stale_one(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        await _compile(env, CLEAN)
        run, status = await _compile(env, FAILING)
        assert status["stop"] == "loop_limit"
        assert await _step(env, run, "prerequisites") is None
        assert status["g2"]["prerequisites"] is None and status["g2"]["withdrawn"] == 1
        assert [b[1] for b in await _batches(env)] == ["withdrawn"]


async def test_a_refused_prerequisites_call_proposes_nothing_and_withdraws(pg: Pg, tmp_path: Path) -> None:
    """Owner item 5: a recompile refused at prerequisites ends budget_exhausted, proposes no batch and withdraws
    the lesson's earlier proposed batch (VEC-PIPELINE-2 prerequisites-refused, after a passed run)."""
    from .conftest import synthetic_spans

    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        await _compile(env, CLEAN)
        env.spans.spans[:] = synthetic_spans(extra=" (edited)")  # every step's input changes
        refused = [*CLEAN[:3], {"stage": "prerequisites", "refused": "budget_exhausted"}]
        env.cli.scripts[:] = scripts_for(refused, "pass")
        env.verify.modes[:] = ["pass"]
        run = await env.compile("1.70")
        for _ in range(6):
            await env.work()
        status = await env.state(run)
        assert (status["state"], status["refusals"]) == ("budget_exhausted", ["budget_exhausted"])
        assert await _step(env, run, "prerequisites") is None
        assert status["g2"]["prerequisites"] is None and status["g2"]["withdrawn"] == 1
        assert [b[1] for b in await _batches(env)] == ["withdrawn"]


async def test_a_prerequisites_output_invalid_three_times_stops_the_run(pg: Pg, tmp_path: Path) -> None:
    from agent.conftest import Script

    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        env.cli.scripts[:] = [*scripts_for(CLEAN[:3], "pass"), *(Script(text="[]", cost=0.1) for _ in range(3))]
        env.verify.modes[:] = ["pass"]
        run = await env.compile()
        for _ in range(6):
            await env.work()
        status = await env.state(run)
        assert status["state"] == "stage_failed"
        assert await _step(env, run, "prerequisites") is None
        assert await _batches(env) == []


async def test_a_cancel_during_the_prerequisites_call_proposes_nothing(
    pg: Pg, tmp_path: Path, monkeypatch: Any
) -> None:
    steps = need("reader.pipeline.steps")
    runs = need("reader.pipeline.runs")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        real = steps._model_step
        holder: dict[str, Any] = {}

        async def cancelling(*args: Any, **kwargs: Any) -> Any:
            result = await real(*args, **kwargs)
            if args[4] == "prerequisites":
                await runs.cancel(env.engine, env.jobs, env.users["ivan"], holder["run"])
            return result

        monkeypatch.setattr(steps, "_model_step", cancelling)
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        env.verify.modes[:] = ["pass"]
        holder["run"] = run = await env.compile()
        for _ in range(6):
            await env.work()
        assert (await env.state(run))["state"] == "cancelled"
        assert await _step(env, run, "prerequisites") is None
        assert await _batches(env) == []


async def test_a_cancel_before_the_findings_read_withdraws_nothing(
    pg: Pg, tmp_path: Path, monkeypatch: Any
) -> None:
    steps = need("reader.pipeline.steps")
    runs = need("reader.pipeline.runs")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        await env.import_plan()
        await _compile(env, CLEAN)
        real = steps._cancelled
        holder: dict[str, Any] = {}

        async def cancel_first(conn: Any, run_id: uuid.UUID) -> bool:
            async with env.engine.connect() as own:
                row = await runs.load_run(own, run_id)
                done = await runs.load_steps(own, run_id)
            if run_id == holder.get("run") and runs.next_step(env.runtime, row, done) == "findings":
                await runs.cancel(env.engine, env.jobs, env.users["ivan"], run_id)
            return await real(conn, run_id)  # type: ignore[no-any-return]

        monkeypatch.setattr(steps, "_cancelled", cancel_first)
        env.cli.scripts[:] = scripts_for(FAILING, "pass")
        from .conftest import lab_modes

        env.verify.modes[:] = lab_modes(FAILING)
        holder["run"] = run = await env.compile()
        for _ in range(6):
            await env.work()
        assert (await env.state(run))["state"] == "cancelled"
        assert await _step(env, run, "findings") is None
        assert [b[1] for b in await _batches(env)] == ["proposed"]
