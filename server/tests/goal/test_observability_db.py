"""SRV-GOAL FR-GOAL-21: no goal text in spans, logs or job arguments. [api, fake Provider]

Tracing is installed as SRV-OBS's own tests install it (reader.obs.setup with an in-memory exporter behind the
allow-list exporter), so the server's tracer records real spans; the test asserts that it captured some.

@trace FR-GOAL-21
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from obs.conftest import catalogs, finished, obs_setup

from .conftest import (
    FakeJobs,
    FakeProvider,
    Pg,
    Reply,
    client,
    execute,
    need,
    rows,
    run_sweep,
    run_turn,
    world,
)

pytestmark = pytest.mark.anyio
CANARY = "CANARY-GOAL-7c1f"


async def exercise(pg: Pg, tmp_path: Path) -> list[str]:
    """Every route (a refused request included) and both jobs, with canaries in every goal text; returns job args."""
    jobs = FakeJobs()
    provider = FakeProvider([
        Reply(json.dumps({"probe": f"{CANARY} отражение. Где?"}, ensure_ascii=False)),
        Reply(json.dumps({"statement": f"Я хочу {CANARY}."}, ensure_ascii=False)),
    ])
    async with world(pg, tmp_path) as w:
        await execute(w.engine, "UPDATE courses SET title = :t WHERE id = :c", t=f"Курс {CANARY}", c=w.courses["ivan"])
        async with client(w, jobs=jobs) as c:
            r = await c.post("/api/goal/intakes", json={"material_id": f"up-{CANARY}", "course_title": CANARY,
                                                         "language": "ru", "consent_intake": True})
            v = r.json()
            v = (await c.post(f"/api/goal/intakes/{v['intake_id']}/steps",
                              json={"step": v["step"], "answer": f"ответ {CANARY}"})).json()
            await run_turn(w, jobs.enqueued[-1][1]["call_id"], provider)
            v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
            r = await c.post(f"/api/goal/intakes/{v['intake_id']}/steps",
                             json={"step": v["step"], "answer": "\x00" + CANARY})  # refused
            assert r.status_code == 400
            await c.post(f"/api/goal/intakes/{v['intake_id']}/done", json={})
            await run_turn(w, jobs.enqueued[-1][1]["call_id"], provider)
            await c.post("/api/goal/attach", json={"material_id": f"up-{CANARY}", "course_id": str(w.courses["ivan"])})
            await c.post(f"/api/goal/intakes/{v['intake_id']}/approve",
                         json={"statement": f"Утверждаю {CANARY}", "use_contexts": [{"where": CANARY, "how": CANARY}]})
            await c.post("/api/goal/versions", json={"course_id": str(w.courses["ivan"]), "base_version": 1,
                                                     "action": "edit", "fields": {"statement": CANARY}})
            await c.post("/api/goal/reasks", json={"course_id": str(w.courses["ivan"])})
            await c.get(f"/api/goal?course_id={w.courses['ivan']}")
        await run_sweep(w)
        job_args = [json.dumps(a, default=str) for _k, a in jobs.enqueued]
        job_args += [r[0] for r in await rows(w.engine, "SELECT args::text FROM job_keys WHERE kind LIKE 'goal.%'")]
    return job_args


async def test_canaries_reach_no_span_log_or_job_args(pg: Pg, tmp_path: Path, caplog: Any) -> None:
    routes = need("reader.goal.routes")
    caplog.set_level(logging.DEBUG)
    # The allow-list catalogs as the server's would be once the goal routes and kinds are wired (SRV-OBS's test
    # default lists four other routes): with the defaults every goal request would export as `reader.unlisted` and
    # log drops, and the no-drop assertion below could pass for no implementation.
    base = catalogs()
    goal_names = {f"{r.method} {r.path}" for r in routes.ROUTES}
    with obs_setup("api", route_templates=frozenset(r.path for r in routes.ROUTES),
                   job_kinds=base.job_kinds | {"goal.turn", "goal.sweep"},
                   tasks=base.tasks | {"intake"}) as (handle, memory):
        job_args = await exercise(pg, tmp_path)
        spans = finished(handle, memory)
    assert spans, "the tracer recorded spans (the oracle is not vacuous)"
    assert any(s.name in goal_names for s in spans), "a goal request exported under its route template"
    # The allow-list exporter drops unlisted keys and every span event before the memory exporter sees them, and
    # logs each drop; a goal attribute or event would show up there.
    assert not [r for r in caplog.records if "obs dropped" in r.getMessage()]
    texts = [json.dumps(dict(s.attributes or {}), ensure_ascii=False) for s in spans]
    texts += [json.dumps(dict(e.attributes or {}), ensure_ascii=False) for s in spans for e in s.events]
    texts += [rec.getMessage() for rec in caplog.records]
    texts += job_args
    assert not [t for t in texts if CANARY in t]
    assert all(set(json.loads(a)) <= {"call_id", "slot"} for a in job_args)
