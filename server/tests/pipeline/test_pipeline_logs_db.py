# @trace FR-PIPELINE-28, FR-PIPELINE-29, INV-PIPELINE-6
"""The course import and compile status log lines (FR-PIPELINE-28), both status routes while the G2 report is
absent (FR-PIPELINE-29: running, stalled, stage_failed) and no course text in logs or spans (INV-PIPELINE-6),
through the ASGI app with SRV-OBS's tracing on an in-memory exporter. [db] No credit is spent: the provider is
the fake CLI."""

from __future__ import annotations

import copy
import logging
from pathlib import Path
from typing import Any

import pytest

from obs.conftest import finished, obs_setup

from .conftest import BY_NAME_HINT, Pg, client, need, pipeline_env, plan, scripts_for

pytestmark = pytest.mark.anyio
CANARY = "coursecanary-8c2f"


def _canary_plan() -> dict[str, Any]:
    p = copy.deepcopy(plan())
    p["course"]["title"] = f"Course {CANARY}"
    for lesson in p["lessons"]:
        lesson["title"] = f"{lesson['title']} {CANARY}"
    return p


def _lines(caplog: pytest.LogCaptureFixture, *prefixes: str) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == "reader.pipeline" and r.getMessage().startswith(prefixes)
    ]


def _no_canary(caplog: pytest.LogCaptureFixture, spans: list[Any]) -> None:
    for record in caplog.records:
        assert CANARY not in record.getMessage(), record.name
        assert CANARY not in repr(record.args), record.name
        assert CANARY not in (record.exc_text or ""), record.name
    for span in spans:
        assert CANARY not in span.to_json(), span.name


def _templates() -> frozenset[str]:
    from reader.api.app import ROUTES

    return frozenset(r.path for r in ROUTES)


async def _both(c: Any, run: str, lesson: str) -> list[dict[str, Any]]:
    """FR-PIPELINE-29: both status routes answer 200 with the full body."""
    bodies = []
    for path in (f"/api/compiles/{run}", f"/api/lessons/{lesson}/compile"):
        r = await c.get(path)
        assert r.status_code == 200, (path, r.text)
        body = r.json()
        assert body["run_id"] == run and body["lesson_id"] == lesson
        assert {"state", "steps", "spent_usd", "g2", "error", "latest_sha256"} <= set(body)
        bodies.append(body)
    return bodies


async def test_import_and_status_lines_and_no_course_text(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        with obs_setup("api", route_templates=_templates()) as (handle, memory):
            async with client(env) as c:
                imported = await c.post("/api/pipeline/courses", json=_canary_plan())
                assert imported.status_code == 200, imported.text
                course = imported.json()["course_id"]
                lesson = imported.json()["lessons"][1]["lesson_id"]
                assert (await c.post("/api/pipeline/courses", json=_canary_plan())).status_code == 200
                bad = _canary_plan()
                bad["lessons"].append({"id": "L9", "title": CANARY, "chapter": 1, "pages": {"pdf": [5, 4]}})
                r = await c.post("/api/pipeline/courses", json=bad)
                assert (r.status_code, r.json()) == (400, {"error": "plan_invalid"})
                other = _canary_plan()
                other["course"]["material_sha256"] = "cd" * 32
                r = await c.post("/api/pipeline/courses", json=other)
                assert (r.status_code, r.json()) == (409, {"error": "no_material"})
            async with client(env, "anna") as c:
                assert (await c.post("/api/pipeline/courses", json=_canary_plan())).status_code == 404
            assert _lines(caplog, "course_import") == [
                f"course_import course={course} lessons=2",
                f"course_import course={course} lessons=2",
                "course_import_refused code=plan_invalid",
                "course_import_refused code=no_material",
            ]

            # FR-PIPELINE-29: running, then stage_failed (fact_check invalid three times), then converged.
            bad_step = {"stage": "fact_check", "cost": 0.24, "invalid": "summary_only"}
            env.cli.scripts[:] = scripts_for([{"stage": "draft", "cost": 0.6}, bad_step, bad_step, bad_step], "pass")
            async with client(env) as c:
                compiled = await c.post(f"/api/lessons/{lesson}/compile")
                assert compiled.status_code == 202, compiled.text
                run = compiled.json()["run_id"]
                for body in await _both(c, run, lesson):
                    assert (body["state"], body["g2"]) == ("running", None)
                for _ in range(4):
                    await env.work()
                for body in await _both(c, run, lesson):
                    # an invalid fact_check output is not an AgentError: no recorded code (FR-PIPELINE-16)
                    assert (body["state"], body["g2"], body["error"]) == ("stage_failed", None, None)
                env.cli.scripts[:] = scripts_for(
                    [
                        {"stage": "fact_check", "cost": 0.24, "unsupported": 0, "contradicted": 0},
                        {"stage": "adversarial_review", "cost": 0.5, "blocking": 0, "nonblocking": 0},
                        {"stage": "prerequisites", "cost": 0.43},  # graded_revision
                    ],
                    "pass",
                )
                assert (await c.post(f"/api/compiles/{run}/resume")).status_code == 202
                for _ in range(3):
                    await env.work()
                for body in await _both(c, run, lesson):
                    assert body["state"] == "converged" and body["g2"] is not None
                assert (await c.get(f"/api/compiles/{'0' * 8}-0000-0000-0000-{'0' * 12}")).status_code == 404
            spans = finished(handle, memory)
    assert _lines(caplog, "compile_status") == [
        f"compile_status run={run} state=running g2=absent",
        f"compile_status run={run} state=running g2=absent",
        f"compile_status run={run} state=stage_failed g2=absent",
        f"compile_status run={run} state=stage_failed g2=absent",
        f"compile_status run={run} state=converged g2=present",
        f"compile_status run={run} state=converged g2=present",
    ]  # the 404 adds no line of its own
    assert {s.name for s in spans} >= {"POST /api/pipeline/courses", "GET /api/compiles/{run_id}"}
    _no_canary(caplog, spans)


async def test_a_stalled_run_reads_200_with_no_g2(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """FR-PIPELINE-29: a run whose next step cannot be prepared reads as stalled on both routes, g2 null."""
    runs = need("reader.pipeline.runs")
    errors = need("reader.agent.errors")
    caplog.set_level(logging.DEBUG)
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = str(await env.import_plan())
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile")).json()["run_id"]

            def unpriced(*_args: Any, **_kwargs: Any) -> str:
                raise errors.agent_error("unknown_model")

            monkeypatch.setattr(runs, "step_input", unpriced)
            for body in await _both(c, run, lesson):
                assert (body["state"], body["g2"]) == ("stalled", None)
    assert _lines(caplog, "compile_status") == [f"compile_status run={run} state=stalled g2=absent"] * 2
