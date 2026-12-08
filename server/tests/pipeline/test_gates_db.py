# @trace FR-PIPELINE-34, FR-PIPELINE-35, FR-PIPELINE-36, FR-PIPELINE-37, FR-PIPELINE-38, FR-PIPELINE-39, FR-PIPELINE-40, FR-PIPELINE-41, FR-PIPELINE-42
"""G1 sector proposals and their decisions, G2 wait and publish, per-lesson costs, and the gates' recovery and
tombstone rules. [db] The provider is the fake CLI (no credit); the worker is the real job machinery."""

from __future__ import annotations

import json
import logging
import uuid
from decimal import Decimal
from typing import Any

import pytest

from agent.conftest import Script

from .conftest import BY_NAME_HINT, Pg, client, need, pipeline_env, scripts_for

pytestmark = pytest.mark.anyio

OUT_BASICS = json.dumps({"sectors": [{"id": "basics", "title": "Basics", "lessons": ["L01", "L02"]}]})
OUT_SPLIT = json.dumps(
    {
        "sectors": [
            {"id": "first", "title": "First steps", "lessons": ["L01"]},
            {"id": "second", "title": "Second steps", "lessons": ["L02"]},
        ]
    }
)
CLEAN = [
    {"stage": "draft", "cost": 0.6},
    {"stage": "fact_check", "cost": 0.24, "unsupported": 0, "contradicted": 0},
    {"stage": "adversarial_review", "cost": 0.5, "blocking": 0, "nonblocking": 1},
    {"stage": "prerequisites", "cost": 0.43},
]


def _recording(store: list[tuple[Any, ...]]) -> Any:
    """An async stand-in for `signals.gate_waiting` (FR-PIPELINE-44: the seam is awaited)."""

    async def stand_in(conn: Any, *args: Any) -> None:
        store.append(args)

    return stand_in


def _sectors_script(text: str, cost: float = 0.2) -> Script:
    return Script(text=text, cost=cost)


async def _course(env: Any, lesson: Any) -> str:
    return str(await env.scalar("SELECT course_id FROM lessons WHERE id = :l", l=lesson))


async def _status(env: Any, proposal: str) -> str:
    return str(await env.scalar("SELECT status FROM sector_proposals WHERE id = :p", p=proposal))


async def _insert_proposal(env: Any, course: str, status: str) -> Any:
    """A committed proposal row written directly (a crash after its commit, or a terminal state)."""
    from sqlalchemy import text

    async with env.engine.begin() as conn:
        result = await conn.execute(
            text(
                "INSERT INTO sector_proposals (id, owner_id, course_id, status, outline_cut, created_at)"
                " VALUES (gen_random_uuid(), :o, :c, :s, 0, now()) RETURNING id"
            ),
            {"o": env.users["ivan"], "c": course, "s": status},
        )
        return result.scalar()


async def _until_blocked_by(env: Any, blocker: int, *, advisory: bool = False) -> None:
    """Poll `pg_blocking_pids` until a backend waits on a lock the blocker holds; with `advisory`, the wait must
    be on an advisory lock (pg_locks). Fails after about five seconds."""
    import asyncio

    for _ in range(500):
        if advisory:
            found = await env.scalar(
                "SELECT count(*) FROM pg_locks l WHERE l.locktype = 'advisory' AND NOT l.granted"
                " AND CAST(:b AS int) = ANY(pg_blocking_pids(l.pid))",
                b=blocker,
            )
        else:
            found = await env.scalar(
                "SELECT count(*) FROM pg_stat_activity WHERE CAST(:b AS int) = ANY(pg_blocking_pids(pid))",
                b=blocker,
            )
        if found:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("no backend waits on the blocker")


async def _sector_jobs(env: Any, proposal: str) -> int:
    return int(
        await env.scalar(
            "SELECT count(*) FROM job_keys WHERE kind = 'pipeline.sectors' AND args->>'proposal_id' = :p",
            p=proposal,
        )
    )


async def _propose(c: Any, course: str) -> dict[str, Any]:
    r = await c.post(f"/api/courses/{course}/sectors/proposals")
    assert r.status_code == 202, r.text
    body: dict[str, Any] = r.json()
    return body


# ---- FR-34: the proposal, the job, the output -------------------------------------------------------------


async def test_proposal_is_proposed_by_the_job_and_signals_once(pg: Pg, tmp_path: Any, monkeypatch: Any) -> None:
    signals = need("reader.pipeline.signals")
    signalled: list[tuple[Any, ...]] = []
    monkeypatch.setattr(signals, "gate_waiting", _recording(signalled))
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script(OUT_BASICS)]
        async with client(env) as c:
            r = await c.post(f"/api/courses/{course}/sectors/proposals")
            assert r.status_code == 202
            body = r.json()
            assert body["state"] == "drafting" and body["sectors"] is None
            assert await _status(env, body["id"]) == "drafting"
            await env.work()
            got = (await c.get(f"/api/courses/{course}/sectors")).json()
        assert await _status(env, body["id"]) == "proposed"
        assert [p["state"] for p in got["proposals"]] == ["proposed"]
        assert got["approved"] is None
        assert got["proposals"][0]["sectors"][0]["lessons"] == ["L01", "L02"]
        assert float(got["proposals"][0]["cost_usd"]) > 0  # the ledger is the source of the cost
        assert len(signalled) == 1 and signalled[0][1] == "g1" and str(signalled[0][2]) == body["id"]
        # the provider was called on the sectors stage's own run (run_id = proposal id, no lesson)
        row = await env.rows("SELECT lesson_id, stage, task FROM agent_spend WHERE run_id = :p", p=body["id"])
        assert row and row[0][1] == "sectors" and row[0][2] == "draft" and row[0][0] is None


async def test_a_learner_and_a_course_without_plan_get_404_and_409(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        async with client(env, "anna") as c:
            assert (await c.post(f"/api/courses/{course}/sectors/proposals")).status_code == 404
        async with client(env) as c:
            await _sql(
                env, "DELETE FROM course_plans WHERE lesson_id IN (SELECT id FROM lessons WHERE course_id = :c)", c=course
            )
            r = await c.post(f"/api/courses/{course}/sectors/proposals")
            assert (r.status_code, r.json()["error"]) == (409, "no_plan")


async def _sql(env: Any, sql: str, **params: Any) -> None:
    from sqlalchemy import text

    async with env.engine.begin() as conn:
        await conn.execute(text(sql), params)


async def test_invalid_output_leaves_drafting_and_the_dead_job_derives_failed(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script('{"sectors": []}') for _ in range(3)]
        async with client(env) as c:
            body = await _propose(c, course)
            for _ in range(4):
                await env.work()
            assert await _status(env, body["id"]) == "drafting"
            got = (await c.get(f"/api/courses/{course}/sectors")).json()
        assert got["proposals"][0]["state"] == "failed"
        assert float(got["proposals"][0]["cost_usd"]) > 0  # every paid attempt is in the ledger


async def test_replacement_during_the_provider_call_keeps_the_withdrawn_row_and_its_cost(
    pg: Pg, tmp_path: Any, monkeypatch: Any
) -> None:
    gates = need("reader.pipeline.gates")
    signals = need("reader.pipeline.signals")
    signalled: list[Any] = []
    monkeypatch.setattr(signals, "gate_waiting", _recording(signalled))
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script(OUT_BASICS)]
        real = env.runtime.provider.run
        replaced: list[Any] = []

        async def replaced_mid_call(call: Any) -> Any:
            result = await real(call)  # the paid call completes ...
            # ... then the owner's replacement, through the production propose, commits before the job's recheck
            replaced.append(await gates.propose(env.engine, env.jobs, env.users["ivan"], uuid.UUID(course)))
            return result

        monkeypatch.setattr(env.runtime.provider, "run", replaced_mid_call)
        async with client(env) as c:
            body = await _propose(c, course)
            await env.work()
        assert await _status(env, body["id"]) == "withdrawn"
        assert await env.scalar("SELECT sectors FROM sector_proposals WHERE id = :p", p=body["id"]) is None
        assert await env.scalar("SELECT count(*) FROM agent_spend WHERE run_id = :p", p=body["id"]) > 0
        # the original job succeeded (not dead, so not `failed`) and the row's cost is the ledger's, exactly
        from reader.jobs import idempotency_key

        key = idempotency_key(env.jobs.catalog["pipeline.sectors"], {"proposal_id": body["id"]})
        assert await env.jobs.job_status("pipeline.sectors", key) == "succeeded"
        ledger = need("reader.agent.ledger")
        spent = await ledger.spent(env.engine, run_id=uuid.UUID(body["id"]))
        stored = await env.scalar("SELECT cost_usd FROM sector_proposals WHERE id = :p", p=body["id"])
        assert spent > 0 and Decimal(str(stored)) == spent
        async with client(env) as c:
            state = (await c.get(f"/api/courses/{course}/sectors")).json()["proposals"]
        assert [p["state"] for p in state if p["id"] == body["id"]] == ["withdrawn"]
        assert all(s[2] != uuid.UUID(body["id"]) for s in signalled)  # no G1 signal for the withdrawn row
        assert await _status(env, replaced[0]["id"]) == "drafting"


async def test_replacement_after_the_result_is_saved_leaves_one_open_proposal(pg: Pg, tmp_path: Any) -> None:
    gates = need("reader.pipeline.gates")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script(OUT_BASICS)]
        async with client(env) as c:
            first = await _propose(c, course)
            await env.work()
        assert await _status(env, first["id"]) == "proposed"
        second = await gates.propose(env.engine, env.jobs, env.users["ivan"], uuid.UUID(course))
        assert await _status(env, first["id"]) == "withdrawn"
        assert await _status(env, second["id"]) == "drafting"
        open_rows = await env.scalar(
            "SELECT count(*) FROM sector_proposals WHERE course_id = :c AND status IN ('drafting', 'proposed')",
            c=course,
        )
        assert open_rows == 1


async def test_input_over_the_bound_is_refused_before_any_provider_call(
    pg: Pg, tmp_path: Any, monkeypatch: Any
) -> None:
    sectors = need("reader.pipeline.sectors")
    monkeypatch.setattr(sectors, "LESSON_LIST_MAX_CHARS", 10)
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        async with client(env) as c:
            body = await _propose(c, course)
            await env.work()
            got = (await c.get(f"/api/courses/{course}/sectors")).json()
        assert await _status(env, body["id"]) == "refused"
        assert got["proposals"][0]["refused"] == "proposal_input_too_large"
        assert env.cli.requests == []


async def test_a_refusal_after_a_paid_call_keeps_its_cost_and_stores_its_code(
    pg: Pg, tmp_path: Any, monkeypatch: Any
) -> None:
    sectors = need("reader.pipeline.sectors")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script('{"sectors": []}')]
        async with client(env) as c:
            first = await _propose(c, course)
            await env.work()
            paid = await env.scalar("SELECT coalesce(sum(usd), 0) FROM agent_spend WHERE run_id = :p", p=first["id"])
            assert float(paid) >= 0
            monkeypatch.setattr(sectors, "CAP_USD", Decimal("0.000001"))  # the reserve no longer fits: refused
            second = await _propose(c, course)
            await env.work()
            got = (await c.get(f"/api/courses/{course}/sectors")).json()
        assert await _status(env, second["id"]) == "refused"
        by_id = {p["id"]: p for p in got["proposals"]}
        assert by_id[second["id"]]["refused"]  # the stored refusal code
        assert by_id[second["id"]]["state"] == "refused"


async def test_enqueue_recovery_reenqueues_the_same_key_once(pg: Pg, tmp_path: Any, monkeypatch: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script(OUT_BASICS)]
        async with client(env) as c:
            # a committed drafting row whose enqueue never happened (process death after the commit)
            pid = await _insert_proposal(env, course, "drafting")
            assert await _sector_jobs(env, str(pid)) == 0
            await c.get(f"/api/courses/{course}/sectors")
            assert await _sector_jobs(env, str(pid)) == 1
            await c.get(f"/api/courses/{course}/sectors")
            assert await _sector_jobs(env, str(pid)) == 1  # a job in any state is not re-enqueued
            assert await _status(env, str(pid)) == "drafting"

        # an enqueue that raises after the commit: 202 with the drafting body; the next POST re-enqueues
        real_enqueue = env.jobs.enqueue
        calls: list[Any] = []

        async def failing(kind: str, args: Any, schedule_in: int = 0) -> Any:
            calls.append(kind)
            raise RuntimeError("queue unavailable")

        monkeypatch.setattr(env.jobs, "enqueue", failing)
        async with client(env) as c:
            first = await _propose(c, course)  # the POST's enqueue raises
            assert first["state"] == "drafting"
            monkeypatch.setattr(env.jobs, "enqueue", real_enqueue)
            again = await _propose(c, course)  # the same drafting row, re-enqueued, no second proposal
        assert again["id"] == first["id"]
        assert await _sector_jobs(env, first["id"]) == 1
        assert calls == ["pipeline.sectors"]


async def test_a_dead_job_is_withdrawn_by_a_post_and_not_reenqueued(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = [_sectors_script('{"sectors": []}') for _ in range(3)]
        async with client(env) as c:
            dead = await _propose(c, course)
            for _ in range(4):
                await env.work()
            fresh = await _propose(c, course)
        assert fresh["id"] != dead["id"]
        assert await _status(env, dead["id"]) == "withdrawn"
        assert await _sector_jobs(env, dead["id"]) == 1


# ---- FR-35: decisions and reads ---------------------------------------------------------------------------


async def _proposed(env: Any, c: Any, course: str, out: str) -> str:
    env.cli.scripts.append(_sectors_script(out))
    body = await _propose(c, course)
    await env.work()
    return str(body["id"])


async def test_approve_versions_reject_keeps_the_version_and_drafting_is_not_ready(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        async with client(env) as c:
            p1 = await _proposed(env, c, course, OUT_BASICS)
            assert (await c.post(f"/api/sectors/proposals/{p1}/approve")).status_code == 200
            p2 = await _proposed(env, c, course, OUT_SPLIT)
            rejected = await c.post(f"/api/sectors/proposals/{p2}/reject")
            assert rejected.status_code == 200 and rejected.json()["state"] == "rejected"
            assert "version" not in rejected.json()
            approved_before = (await c.get(f"/api/courses/{course}/sectors")).json()["approved"]
            p3 = await _proposed(env, c, course, OUT_SPLIT)
            assert (await c.post(f"/api/sectors/proposals/{p3}/approve")).status_code == 200
            got = (await c.get(f"/api/courses/{course}/sectors")).json()
            assert got["approved"]["version"] == 2 and approved_before["version"] == 1
            fresh = await _propose(c, course)  # drafting: a decision is not ready
            assert (await c.post(f"/api/sectors/proposals/{fresh['id']}/approve")).json()["error"] == "proposal_not_ready"
            assert (await c.post(f"/api/sectors/proposals/{p1}/reject")).json()["error"] == "proposal_decided"
            assert (await c.post("/api/sectors/proposals/not-a-uuid/approve")).status_code == 404
        versions = await env.rows("SELECT version FROM course_sectors ORDER BY version")
        assert [v[0] for v in versions] == [1, 2]
        audit = await env.scalar("SELECT count(*) FROM audit_log WHERE action IN ('sectors.approve', 'sectors.reject')")
        assert audit == 3


async def test_concurrent_approvals_of_one_proposal_yield_one_200_and_one_409(pg: Pg, tmp_path: Any) -> None:
    import asyncio

    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        async with client(env) as c:
            p1 = await _proposed(env, c, course, OUT_BASICS)
            a, b = await asyncio.gather(
                c.post(f"/api/sectors/proposals/{p1}/approve"), c.post(f"/api/sectors/proposals/{p1}/approve")
            )
        assert sorted([a.status_code, b.status_code]) == [200, 409]
        assert (a if a.status_code == 409 else b).json()["error"] == "proposal_decided"
        assert await env.scalar("SELECT count(*) FROM course_sectors") == 1


async def test_changed_membership_is_stale_and_writes_nothing(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        async with client(env) as c:
            p1 = await _proposed(env, c, course, OUT_BASICS)
            await _sql(env, "UPDATE lessons SET deleted_at = now() WHERE course_id = :c AND id <> :l", c=course, l=lesson)
            r = await c.post(f"/api/sectors/proposals/{p1}/approve")
        assert (r.status_code, r.json()["error"]) == (409, "proposal_stale")
        assert await env.scalar("SELECT count(*) FROM course_sectors") == 0
        assert await _status(env, p1) == "proposed"


async def test_foreign_deleted_and_archived_courses(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        async with client(env) as c:
            p1 = await _proposed(env, c, course, OUT_BASICS)
        async with client(env, "anna") as c:
            assert (await c.post(f"/api/sectors/proposals/{p1}/approve")).status_code == 404
            assert (await c.get(f"/api/courses/{course}/sectors")).status_code == 404
        async with client(env) as c:
            await _sql(env, "UPDATE courses SET archived_at = now(), position = NULL WHERE id = :c", c=course)
            got = await c.get(f"/api/courses/{course}/sectors")
            assert (got.status_code, got.json()["error"]) == (409, "lesson_inactive")
            r = await c.post(f"/api/sectors/proposals/{p1}/approve")
            assert (r.status_code, r.json()["error"]) == (409, "lesson_inactive")
            await _sql(env, "UPDATE courses SET archived_at = NULL, deleted_at = now(), position = NULL WHERE id = :c", c=course)
            assert (await c.get(f"/api/courses/{course}/sectors")).status_code == 404


async def test_sectors_read_lists_the_membership_in_ordinal_order(pg: Pg, tmp_path: Any) -> None:
    """FR-PIPELINE-35 (WEB-AUTHORING revision): the GET's `lessons` is the course's current membership, in ordinal
    order, with each title; a deleted lesson leaves it; `approved` and `proposals` keep their keys."""
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        expected = await env.rows(
            "SELECT p.plan_lesson_id, l.id, l.title FROM course_plans p JOIN lessons l ON l.id = p.lesson_id"
            " WHERE l.course_id = :c AND p.owner_id = :o AND l.deleted_at IS NULL ORDER BY l.ordinal",
            c=uuid.UUID(course),
            o=env.users["ivan"],
        )
        assert len(expected) >= 2
        # The rows above are in insertion (ordinal) order. Reverse the ordinals, so the order the GET must return is
        # the literal reversal of that insertion order, not the same ORDER BY the server runs.
        await _sql(env, "UPDATE lessons SET ordinal = 1000 - ordinal WHERE course_id = :c", c=uuid.UUID(course))
        reversed_rows = list(reversed(expected))
        async with client(env) as c:
            got = (await c.get(f"/api/courses/{course}/sectors")).json()
            assert got["approved"] is None and got["proposals"] == []
            assert got["lessons"] == [{"plan_lesson_id": p, "lesson_id": str(i), "title": t} for p, i, t in reversed_rows]
            await _sql(env, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=lesson)
            after = (await c.get(f"/api/courses/{course}/sectors")).json()
        assert [x["lesson_id"] for x in after["lessons"]] == [str(i) for _, i, _ in reversed_rows if i != lesson]
        assert set(after) == {"approved", "proposals", "lessons"}


async def test_log_lines_carry_ids_and_counts_only(pg: Pg, tmp_path: Any, caplog: Any) -> None:
    caplog.set_level(logging.INFO, logger="reader.pipeline")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        async with client(env) as c:
            p1 = await _proposed(env, c, course, OUT_BASICS)
            await c.post(f"/api/sectors/proposals/{p1}/approve")
    lines = [r.getMessage() for r in caplog.records if "sectors_" in r.getMessage()]
    assert any(line.startswith("sectors_proposed proposal=") and "sectors=1" in line for line in lines)
    assert any(line.startswith("sectors_decided proposal=") and "approve=True" in line for line in lines)
    assert not any("Basics" in line for line in lines)


# ---- FR-36: the wait and the publish route ---------------------------------------------------------------


async def test_publish_a_publishable_run_and_its_idempotent_second_call(pg: Pg, tmp_path: Any, monkeypatch: Any) -> None:
    signals = need("reader.pipeline.signals")
    gated: list[tuple[Any, ...]] = []
    published: list[tuple[Any, ...]] = []
    monkeypatch.setattr(signals, "gate_waiting", _recording(gated))
    monkeypatch.setattr(signals, "published", lambda conn, *a: published.append(a))
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()
            status = (await c.get(f"/api/compiles/{run}")).json()
            assert status["state"] == "converged" and status["g2_state"] == "waiting"
            r = await c.post(f"/api/compiles/{run}/publish")
            assert r.status_code == 200, r.text
            assert r.json()["published_sha256"] == await env.scalar(
                "SELECT final_sha256 FROM compile_runs WHERE id = :r", r=run
            )
            assert (await c.get(f"/api/compiles/{run}")).json()["g2_state"] == "published"
            again = await c.post(f"/api/compiles/{run}/publish")
            assert again.status_code == 200
        assert await env.scalar("SELECT count(*) FROM audit_log WHERE action = 'lesson.publish'") == 1
        assert len(gated) == 1 and len(published) == 1


async def test_open_findings_stale_unfinished_and_skipped_refuse_publish(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "fail")
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()
            status = (await c.get(f"/api/compiles/{run}")).json()
            if status["state"] != "converged":
                r = await c.post(f"/api/compiles/{run}/publish")
                assert (r.status_code, r.json()["error"]) == (409, "not_publishable")
                assert await env.scalar("SELECT published_sha256 FROM lessons WHERE id = :l", l=lesson) is None
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            unfinished = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            r = await c.post(f"/api/compiles/{unfinished}/publish")
            assert (r.status_code, r.json()["error"]) == (409, "not_finished")
            await _sql(env, "UPDATE lessons SET skipped_at = now() WHERE id = :l", l=lesson)
            r = await c.post(f"/api/compiles/{unfinished}/publish")
            assert (r.status_code, r.json()["error"]) == (409, "lesson_inactive")
        async with client(env, "anna") as c:
            assert (await c.post(f"/api/compiles/{unfinished}/publish")).status_code == 404


async def test_a_newer_revision_makes_the_run_stale(pg: Pg, tmp_path: Any, monkeypatch: Any) -> None:
    store = need("reader.lessons.store")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()
            assert (await c.get(f"/api/compiles/{run}")).json()["g2_state"] == "waiting"

            async def newer(conn: Any, lesson_id: Any) -> str:  # an owner edit wrote a newer revision (FR-LESSON-4)
                return "f" * 64

            monkeypatch.setattr(store, "current_sha256", newer)
            assert (await c.get(f"/api/compiles/{run}")).json()["g2_state"] == "stale"
            r = await c.post(f"/api/compiles/{run}/publish")
            assert (r.status_code, r.json()["error"]) == (409, "stale")


async def test_a_recompile_leaves_the_published_sha_until_its_own_publish(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()
            await c.post(f"/api/compiles/{run}/publish")
            published = await env.scalar("SELECT published_sha256 FROM lessons WHERE id = :l", l=lesson)
            env.cli.scripts[:] = scripts_for(CLEAN, "pass")
            run2 = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            assert await env.scalar("SELECT published_sha256 FROM lessons WHERE id = :l", l=lesson) == published
            assert run2 != run


async def test_publish_that_waits_behind_a_committed_delete_is_404(pg: Pg, tmp_path: Any) -> None:
    import asyncio

    from sqlalchemy import text

    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()
            before = await env.scalar("SELECT count(*) FROM audit_log WHERE action = 'lesson.publish'")
            async with env.engine.begin() as deleting:  # holds the lesson row lock only, until it commits
                deleter = await deleting.scalar(text("SELECT pg_backend_pid()"))
                await deleting.execute(text("UPDATE lessons SET deleted_at = now() WHERE id = :l"), {"l": lesson})
                pending = asyncio.ensure_future(c.post(f"/api/compiles/{run}/publish"))
                await _until_blocked_by(env, deleter)  # publish waits on the delete, before any check
                assert not pending.done()
            r = await pending
        assert (r.status_code, r.json()["error"]) == (404, "not_found")
        assert await env.scalar("SELECT published_sha256 FROM lessons WHERE id = :l", l=lesson) is None
        assert await env.scalar("SELECT count(*) FROM audit_log WHERE action = 'lesson.publish'") == before


async def test_propose_that_waits_behind_a_committed_archive_is_409(pg: Pg, tmp_path: Any) -> None:
    import asyncio

    from sqlalchemy import text

    courses = need("reader.pipeline.courses")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        plan = await env.scalar("SELECT plan_course_id FROM course_plans WHERE lesson_id = :l", l=lesson)
        async with client(env) as c:
            open_id = await _proposed(env, c, course, OUT_BASICS)
            jobs_before = await env.scalar("SELECT count(*) FROM job_keys WHERE kind = 'pipeline.sectors'")
            async with env.engine.begin() as archiving:  # the advisory lock and the archive, until it commits
                archiver = await archiving.scalar(text("SELECT pg_backend_pid()"))
                await courses.lock_course(archiving, env.users["ivan"], str(plan))
                await archiving.execute(
                    text("UPDATE courses SET archived_at = now(), position = NULL WHERE id = :c"), {"c": course}
                )
                pending = asyncio.ensure_future(c.post(f"/api/courses/{course}/sectors/proposals"))
                # propose passed its first check and now waits on the course advisory lock
                await _until_blocked_by(env, archiver, advisory=True)
                assert not pending.done()
            r = await pending
        assert (r.status_code, r.json()["error"]) == (409, "lesson_inactive")
        assert await _status(env, open_id) == "proposed"  # not withdrawn
        assert await env.scalar("SELECT count(*) FROM job_keys WHERE kind = 'pipeline.sectors'") == jobs_before


async def test_history_rows_carry_g2_state(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()

            def row(body: Any, run_id: str) -> Any:
                return next(r for r in body["runs"] if r["run_id"] == run_id)

            history = (await c.get(f"/api/lessons/{lesson}/compiles")).json()
            assert row(history, run)["g2_state"] == "waiting"
            assert (await c.post(f"/api/compiles/{run}/publish")).status_code == 200
            history = (await c.get(f"/api/lessons/{lesson}/compiles")).json()
            assert row(history, run)["g2_state"] == "published"
            unfinished = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            history = (await c.get(f"/api/lessons/{lesson}/compiles")).json()
            assert row(history, unfinished)["g2_state"] is None


async def test_proposal_and_approval_succeed_on_a_one_connection_pool(pg: Pg, tmp_path: Any) -> None:
    """Regression: a response that holds a connection and checks out another (the ledger read, the job status)
    deadlocks on a full pool and times out. Every request here must finish on one connection."""
    from sqlalchemy import text
    from sqlalchemy.engine import URL
    from sqlalchemy.ext.asyncio import create_async_engine

    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        # a proposed row, written before the constrained engine: approval needs no worker run
        async with env.engine.begin() as conn:  # committed: scalar() would roll it back
            proposal = (
                await conn.execute(
                    text(
                        "INSERT INTO sector_proposals (id, owner_id, course_id, status, sectors, outline_cut, created_at)"
                        " VALUES (gen_random_uuid(), :o, :c, 'proposed', CAST(:s AS jsonb), 0, now()) RETURNING id"
                    ),
                    {"o": env.users["ivan"], "c": course, "s": json.dumps(json.loads(OUT_BASICS)["sectors"])},
                )
            ).scalar()
        url = URL.create("postgresql+asyncpg", username=pg.user, host=pg.host, port=pg.port, database=pg.database)
        small = create_async_engine(
            url, connect_args={"password": pg.password}, pool_size=1, max_overflow=0, pool_timeout=3
        )
        # the app's engine and the jobs' engine are both the one connection: a request that holds its connection
        # while it reads a job's status (or enqueues) waits on itself and times out
        env.engine = small
        env.jobs.engine = small  # the same Jobs object the app's routes use (conftest's pipeline_env)
        try:
            async with client(env) as c:
                r = await c.post(f"/api/sectors/proposals/{proposal}/approve")
                assert r.status_code == 200, r.text
                assert r.json()["state"] == "approved"
                r = await c.post(f"/api/courses/{course}/sectors/proposals")  # drafting: reads the job status
                assert r.status_code == 202, r.text
                assert r.json()["state"] == "drafting"
                r = await c.get(f"/api/courses/{course}/sectors")  # reads each proposal's job status
                assert r.status_code == 200, r.text
                assert r.json()["approved"]["version"] == 1
        finally:
            await small.dispose()


# ---- FR-37: per-lesson costs ------------------------------------------------------------------------------


async def test_costs_per_lesson_sums_runs_tasks_and_proposals(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            r1 = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()
            r2 = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            await _proposed(env, c, course, OUT_BASICS)
            body = (await c.get(f"/api/costs?lesson={lesson}")).json()
            assert body["lesson_id"] == str(lesson)
            assert [run["run_id"] for run in body["runs"]][:2] == [r2, r1]
            total = sum(float(run["spent_usd"]) for run in body["runs"])
            assert abs(float(body["spent_usd"]) - total) < 1e-9
            for key in body["by_task"]:
                assert float(body["by_task"][key]) == pytest.approx(
                    sum(float(run["by_task"].get(key, 0)) for run in body["runs"]), abs=1e-9
                )
            assert all(len(v.split(".")[1]) == 6 for v in [body["spent_usd"]])  # six decimal places
            assert [p["state"] for p in body["sector_proposals"]] == ["proposed"]
            assert "title" not in json.dumps(body).lower()
            assert (await c.get("/api/costs?lesson=not-a-uuid")).status_code == 404
        async with client(env, "anna") as c:
            assert (await c.get(f"/api/costs?lesson={lesson}")).status_code == 404


# ---- FR-38 to FR-42 ---------------------------------------------------------------------------------------


async def test_terminal_proposal_states_leave_no_transition(pg: Pg, tmp_path: Any, monkeypatch: Any) -> None:
    sectors = need("reader.pipeline.sectors")
    signals = need("reader.pipeline.signals")
    signalled: list[Any] = []
    monkeypatch.setattr(signals, "gate_waiting", _recording(signalled))
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        owner = env.users["ivan"]
        gates = need("reader.pipeline.gates")
        # FR-PIPELINE-39's predicates, called directly. Drafting probes first: each one moves once, then is terminal.
        probe = uuid.UUID(str(await _insert_proposal(env, course, "drafting")))
        async with env.engine.begin() as conn:
            assert await gates.set_decision(conn, probe, "approved") == 0  # a drafting row is not decided
            assert await gates.set_decision(conn, probe, "rejected") == 0
            assert await sectors.store_drafting(conn, probe, [{"id": "a"}], "m", Decimal(0), 0) == 1
            # on the proposed row, the worker's writes are no-ops
            assert await sectors.refuse_drafting(conn, probe, "x", 0) == 0
            assert await sectors.store_drafting(conn, probe, [{"id": "a"}], "m", Decimal(0), 0) == 0
            assert await gates.withdraw_open(conn, probe) == 1  # proposed is open: withdrawn
        probe = uuid.UUID(str(await _insert_proposal(env, course, "drafting")))
        async with env.engine.begin() as conn:
            assert await sectors.refuse_drafting(conn, probe, "budget_exhausted", 0) == 1
        async with client(env) as c:
            for terminal in ("approved", "rejected", "withdrawn", "refused"):
                pid = str(await _insert_proposal(env, course, terminal))
                async with env.engine.begin() as conn:
                    assert await gates.set_decision(conn, uuid.UUID(pid), "approved") == 0, terminal
                    assert await gates.set_decision(conn, uuid.UUID(pid), "rejected") == 0, terminal
                    assert await gates.withdraw_open(conn, uuid.UUID(pid)) == 0, terminal
                    assert await sectors.refuse_drafting(conn, uuid.UUID(pid), "x", 0) == 0, terminal
                    assert await sectors.store_drafting(conn, uuid.UUID(pid), [{"id": "a"}], "m", Decimal(0), 0) == 0
                assert await _status(env, pid) == terminal
                # the owner's decisions, through the routes: a decided row answers 409, never moves
                for action in ("approve", "reject"):
                    r = await c.post(f"/api/sectors/proposals/{pid}/{action}")
                    assert (r.status_code, r.json()["error"]) == (409, "proposal_decided"), (terminal, action)
                # a replacement POST withdraws only drafting or proposed rows
                await _propose(c, course)
                assert await _status(env, pid) == terminal
                # the worker's transitions, through the production functions
                await sectors._store(env.engine, uuid.UUID(pid), owner, [{"id": "a"}], "m", 0)
                await sectors._refused(env.engine, uuid.UUID(pid), "budget_exhausted", 0)
                assert await _status(env, pid) == terminal
        assert signalled == []  # no worker write on a terminal row signals (FR-PIPELINE-34)


async def test_publish_and_compile_of_a_tombstoned_lesson_are_refused(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()
            await _sql(env, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=lesson)
            assert (await c.post(f"/api/compiles/{run}/publish")).status_code == 404
            assert await env.scalar("SELECT published_sha256 FROM lessons WHERE id = :l", l=lesson) is None
            assert (await c.post(f"/api/lessons/{lesson}/compile", json={})).status_code == 404
            runs_before = await env.scalar("SELECT count(*) FROM compile_runs WHERE lesson_id = :l", l=lesson)
            assert (await c.post(f"/api/lessons/{lesson}/compile", json={})).status_code == 404
            assert await env.scalar("SELECT count(*) FROM compile_runs WHERE lesson_id = :l", l=lesson) == runs_before


async def test_a_proposal_whose_lesson_was_deleted_is_stale(pg: Pg, tmp_path: Any) -> None:
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        course = await _course(env, lesson)
        async with client(env) as c:
            p1 = await _proposed(env, c, course, OUT_BASICS)
            await _sql(env, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=lesson)
            r = await c.post(f"/api/sectors/proposals/{p1}/approve")
            assert (r.status_code, r.json()["error"]) == (409, "proposal_stale")
            assert await env.scalar("SELECT count(*) FROM course_sectors") == 0


async def test_costs_read_is_one_snapshot(pg: Pg, tmp_path: Any, monkeypatch: Any) -> None:
    gates = need("reader.pipeline.gates")
    async with pipeline_env(pg, tmp_path, floors=BY_NAME_HINT) as env:
        lesson = await env.import_plan()
        env.cli.scripts[:] = scripts_for(CLEAN, "pass")
        async with client(env) as c:
            run = (await c.post(f"/api/lessons/{lesson}/compile", json={})).json()["run_id"]
            for _ in range(3):
                await env.work()
            r = await c.get(f"/api/costs?lesson={lesson}")
            assert r.status_code == 200, r.text
            before = r.json()

            async def reserve_elsewhere() -> None:  # a committed open reserve of 0.5 on the same run and task
                await _sql(
                    env,
                    "INSERT INTO agent_spend (owner_id, run_id, lesson_id, stage, task, attempt, kind, model, usd)"
                    " SELECT owner_id, run_id, lesson_id, stage, task, 9, 'reserve', model, 0.5"
                    " FROM agent_spend WHERE run_id = :r AND kind = 'reserve' LIMIT 1",
                    r=run,
                )

            monkeypatch.setattr(gates, "after_first_ledger_read", reserve_elsewhere)
            during = (await c.get(f"/api/costs?lesson={lesson}")).json()
            monkeypatch.setattr(gates, "after_first_ledger_read", None)
            after = (await c.get(f"/api/costs?lesson={lesson}")).json()
            assert "spent_usd" in during and "spent_usd" in after, during
        assert during["spent_usd"] == before["spent_usd"]  # the settlement committed mid-request is not in it
        assert after["spent_usd"] != before["spent_usd"]  # and the next request reads it
        assert float(during["spent_usd"]) == pytest.approx(sum(float(r["spent_usd"]) for r in during["runs"]), abs=1e-9)
