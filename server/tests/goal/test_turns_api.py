"""SRV-GOAL FR-GOAL-6: model turns over HTTP with a fake Provider — the prompt, resolution exactly once, late and
late_queued, discards and the I1 fallback. [api]

@trace FR-GOAL-6
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    FakeJobs,
    FakeProvider,
    Pg,
    Reply,
    client,
    execute,
    fixture,
    need,
    rows,
    run_turn,
    scalar,
    start_intake,
    step,
    world,
)

pytestmark = pytest.mark.anyio
SCRIPT = fixture("intake.yaml")
Q1_PROBES = SCRIPT["slots"][1]["scripted_probes"]["ru"]


async def last_call(jobs: FakeJobs) -> str:
    kind, args = jobs.enqueued[-1]
    assert kind == "goal.turn" and set(args) == {"call_id"}
    return str(args["call_id"])


async def view(c: Any, v: dict[str, Any]) -> dict[str, Any]:
    r = await c.get(f"/api/goal/intakes/{v['intake_id']}")
    assert r.status_code == 200
    out: dict[str, Any] = r.json()
    return out


async def test_probe_prompt_and_a_model_probe(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    jobs, provider = FakeJobs(), FakeProvider([Reply('{"probe": "Вы хотите проверять подписи. Где именно?"}')])
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True)
        v = await step(c, v, answer="Проверять подписи сам")
        assert v["phase"] == "pending"
        await run_turn(w, await last_call(jobs), provider)
        call = provider.calls[0]
        prompt = json.loads(call.prompt)
        assert set(prompt) == {"task", "language", "course_title", "transcript", "slot"}
        assert prompt["task"] == "probe" and prompt["language"] == "ru" and prompt["course_title"] == "Course ivan"
        assert prompt["slot"] == {"id": "Q1", "name": "outcome", "question": SCRIPT["slots"][1]["question"]["ru"],
                                  "probes_left": 2}
        assert prompt["transcript"] == [
            {"slot": "Q1", "asked": SCRIPT["slots"][1]["question"]["ru"], "answer": "Проверять подписи сам"}
        ]
        assert call.prompt == json.dumps(prompt, ensure_ascii=False, sort_keys=True)
        v = await view(c, v)
        assert (v["phase"], v["probe"], v["by"], v["text"]) == ("ask", 1, "model", "Вы хотите проверять подписи. Где именно?")
        assert await scalar(w.engine, "SELECT asked_by FROM goal_turns WHERE probe = 1") == "model"


async def test_summary_prompt_has_no_code_read_value(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    jobs = FakeJobs()
    provider = FakeProvider([Reply('{"done": true}'), Reply('{"done": true}'), Reply('{"statement": "Я хочу X."}')])
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True)
        v = await step(c, v, answer="a")
        await run_turn(w, await last_call(jobs), provider)
        v = await step(c, await view(c, v), answer="b", goal_kind="exam")
        await run_turn(w, await last_call(jobs), provider)
        v = await view(c, v)
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/done", json={})
        assert r.json()["phase"] == "summary_pending"
        await run_turn(w, await last_call(jobs), provider)
        summary = json.loads(provider.calls[-1].prompt)
        assert set(summary) == {"task", "language", "course_title", "transcript"}
        assert all(set(t) == {"slot", "asked", "answer"} for t in summary["transcript"])
        assert "exam" not in [t["answer"] for t in summary["transcript"]]
        v = await view(c, v)
        assert (v["phase"], v["by"], v["statement_draft"]) == ("summary", "model", "Я хочу X.")


@pytest.mark.parametrize(
    ("reply", "state"),
    [
        (Reply('{"probe": "Без вопроса."}'), "invalid"),
        (Reply(code="sdk_error"), "error"),
        (Reply(code="daily_budget_exhausted"), "refused"),
        (Reply(code="unknown_model"), "refused"),
    ],
)
async def test_failed_calls_fall_back_to_the_scripted_probe(
    pg: Pg, tmp_path: Path, reply: Reply, state: str
) -> None:
    need("reader.goal.routes")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True)
        v = await step(c, v, answer="a")
        await run_turn(w, await last_call(jobs), FakeProvider([reply]))
        v = await view(c, v)
        assert (v["phase"], v["probe"], v["by"], v["text"]) == ("ask", 1, "script", Q1_PROBES[0])
        assert await scalar(w.engine, "SELECT state FROM goal_calls") == state


async def test_late_and_late_queued(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True)
        v = await step(c, v, answer="a")
        w.clock.advance(10)
        v = await view(c, v)  # no job ran: resolved on read, no Provider call started
        assert (v["phase"], v["by"]) == ("ask", "script")
        assert await scalar(w.engine, "SELECT state FROM goal_calls") == "late_queued"
        provider = FakeProvider([Reply('{"probe": "Поздно. Где?"}')])
        await run_turn(w, await last_call(jobs), provider)
        assert provider.calls == []  # no longer pending: no call
        v = await step(c, v, answer="b")
        call_id = await last_call(jobs)
        from reader.goal import calls

        # the job started the call, then the deadline passed
        await execute(w.engine, "UPDATE goal_calls SET started_at = :t WHERE id = :i", t=w.clock(), i=call_id)
        w.clock.advance(11)
        v = await view(c, v)
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=call_id) == "late"
        assert (v["probe"], v["by"]) == (2, "script")
        async with w.engine.connect() as conn, conn.begin():
            await calls.resolve(conn, call_id, "ok", [], "Опоздавший вопрос?", now=w.clock())
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=call_id) == "late"
        assert (await view(c, v))["text"] != "Опоздавший вопрос?"


async def test_done_for_now_and_consent_off_discard(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True)
        v = await step(c, v, answer="a")
        first = await last_call(jobs)
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/consent", json={"intake": False})
        assert (r.json()["phase"], r.json()["by"]) == ("ask", "script")
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=first) == "discarded"
        await c.post(f"/api/goal/intakes/{v['intake_id']}/consent", json={"intake": True})
        v = await step(c, await view(c, v), answer="b")
        second = await last_call(jobs)
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/done", json={})
        assert r.json()["phase"] == "summary_pending"
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=second) == "discarded"
        summary = await last_call(jobs)
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/consent", json={"intake": False})
        assert (r.json()["phase"], r.json()["by"]) == ("summary", "template")
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=summary) == "discarded"
        states = [r[0] for r in await rows(w.engine, "SELECT state FROM goal_calls ORDER BY submitted_at")]
        assert states == ["discarded", "discarded", "discarded"]


async def test_enqueue_error_resolves_error(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w, jobs=FakeJobs(fail=True)) as c:
        v = await start_intake(c, w, consent=True)
        v = await step(c, v, answer="a")
        assert (v["phase"], v["by"]) == ("ask", "script")
        got = (await rows(w.engine, "SELECT state, codes FROM goal_calls"))[0]
        assert (got[0], list(got[1])) == ("error", ["enqueue_failed"])


async def at_q7_pending(c: Any, w: Any, jobs: FakeJobs) -> tuple[dict[str, Any], str]:
    """VEC-GOAL-4 `model-done-at-the-last-slot-requests-the-summary` over HTTP: consent off to Q7, then on, then
    Q7 answered; returns the view (phase pending) and the probe call's id."""
    v = await start_intake(c, w, consent=False)
    for _slot in ("Q1", "Q2", "Q3"):
        v = await step(c, v, answer="ответ")
        v = await step(c, v, skip=True)  # at the probe
    v = await step(c, v, skip=True)  # Q4
    v = await step(c, v, form=True)  # Q5
    v = await step(c, v, focus_lessons=[str(w.lessons["ivan"][0])], skip_lessons=[])  # Q6
    assert (v["slot"], v["probe"]) == ("Q7", 0)
    r = await c.post(f"/api/goal/intakes/{v['intake_id']}/consent", json={"intake": True})
    assert r.status_code == 200, r.text
    v = await step(c, r.json(), answer="на работе")
    assert v["phase"] == "pending"
    return v, await last_call(jobs)


async def test_model_done_at_q7_requests_the_summary_from_the_job(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    jobs, queue = FakeJobs(), FakeJobs()
    statement = "Я хочу проверять подписи сам."
    provider = FakeProvider([Reply('{"done": true}'), Reply(json.dumps({"statement": statement}, ensure_ascii=False))])
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v, probe_call = await at_q7_pending(c, w, jobs)
        api_enqueued = len(jobs.enqueued)
        await run_turn(w, probe_call, provider, queue)
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=probe_call) == "done"
        summary = await rows(w.engine, "SELECT id, state FROM goal_calls WHERE kind = 'summary'")
        assert len(summary) == 1 and summary[0][1] == "pending"  # inserted by the resolving transaction
        assert [(k, str(a["call_id"])) for k, a in queue.enqueued] == [("goal.turn", str(summary[0][0]))]
        assert len(jobs.enqueued) == api_enqueued  # the job enqueued it, not a route
        assert (await view(c, v))["phase"] == "summary_pending"
        await run_turn(w, summary[0][0], provider, queue)
        assert json.loads(provider.calls[1].prompt)["task"] == "summary"
        v = await view(c, v)
        assert (v["phase"], v["by"], v["statement_draft"]) == ("summary", "model", statement)


async def test_a_job_requested_summary_with_a_failing_queue_resolves_enqueue_failed(pg: Pg, tmp_path: Path) -> None:
    """FR-GOAL-9: the job enqueues the summary call its resolution requested through Deps.jobs; an enqueue error
    resolves that call `error` `enqueue_failed` (FR-GOAL-6), and the summary falls back to the template."""
    need("reader.goal.routes")
    jobs, queue = FakeJobs(), FakeJobs(fail=True)
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v, probe_call = await at_q7_pending(c, w, jobs)
        await run_turn(w, probe_call, FakeProvider([Reply('{"done": true}')]), queue)
        summary = await rows(w.engine, "SELECT state, codes FROM goal_calls WHERE kind = 'summary'")
        assert len(summary) == 1 and (summary[0][0], list(summary[0][1])) == ("error", ["enqueue_failed"])
        v = await view(c, v)
        assert (v["phase"], v["by"]) == ("summary", "template")


async def test_events_that_keep_the_machine_pending_keep_the_call(pg: Pg, tmp_path: Path) -> None:
    """Code review round 1: a repeated consent on while a probe is pending, and an attach while the summary is
    pending, change no call; the job then runs it and its outcome is shown."""
    need("reader.goal.routes")
    jobs = FakeJobs()
    statement = "Я хочу X."
    provider = FakeProvider([Reply('{"probe": "Где именно?"}'),
                             Reply(json.dumps({"statement": statement}, ensure_ascii=False))])
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True, material="up-5")
        v = await step(c, v, answer="a")
        probe = await last_call(jobs)
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/consent", json={"intake": True})
        assert r.json()["phase"] == "pending"
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=probe) == "pending"
        await run_turn(w, probe, provider)
        v = await view(c, v)
        assert (v["phase"], v["by"], v["text"]) == ("ask", "model", "Где именно?")
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/done", json={})
        assert r.json()["phase"] == "summary_pending"
        summary = await last_call(jobs)
        r = await c.post("/api/goal/attach", json={"material_id": "up-5", "course_id": str(w.courses["ivan"])})
        assert r.json()["attached"] is True
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=summary) == "pending"
        await run_turn(w, summary, provider)
        v = await view(c, v)
        assert (v["phase"], v["by"], v["statement_draft"]) == ("summary", "model", statement)


async def test_a_retry_enqueues_the_call_its_resolution_requested(pg: Pg, tmp_path: Path) -> None:
    """Code review round 1: an idempotent retry that resolves a due probe call (late_queued) whose fallback
    reaches the time cap enqueues the summary call the resolution inserted."""
    need("reader.goal.routes")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await start_intake(c, w, consent=True)
        url = f"/api/goal/intakes/{v['intake_id']}/steps"
        body = {"step": v["step"], "answer": "a"}
        first = await c.post(url, json=body)
        assert first.json()["phase"] == "pending"
        # the learner's time at the cap (as after a long answer): the fallback then binds the time cap
        await execute(w.engine, "UPDATE goal_intakes SET machine = jsonb_set(machine, '{seconds}', '480')")
        before = len(jobs.enqueued)
        w.clock.advance(4)  # the probe call was never started: due as late_queued
        retry = await c.post(url, json=body)
        assert retry.status_code == 200 and retry.json()["phase"] == "summary_pending"
        summary = (await rows(w.engine, "SELECT id FROM goal_calls WHERE kind = 'summary'"))[0][0]
        assert [str(a["call_id"]) for _k, a in jobs.enqueued[before:]] == [str(summary)]


async def test_resolve_under_a_flipped_stored_flag(pg: Pg, tmp_path: Path) -> None:
    calls = need("reader.goal.calls")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v, probe_call = await at_q7_pending(c, w, jobs)
        await execute(w.engine, "UPDATE learner_goals SET consent_intake = false")
        async with w.engine.connect() as conn, conn.begin():
            inserted = await calls.resolve(conn, probe_call, "done", [], None, now=w.clock())
        assert inserted is None
        assert await scalar(w.engine, "SELECT state FROM goal_calls WHERE id = :i", i=probe_call) == "done"
        assert await rows(w.engine, "SELECT id FROM goal_calls WHERE kind = 'summary'") == []
        v = await view(c, v)
        assert (v["phase"], v["slot"], v["probe"], v["by"]) == ("ask", "Q7", 1, "script")
        assert await rows(w.engine, "SELECT id FROM goal_turns WHERE asked_by = 'model'") == []
