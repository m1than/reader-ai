"""SRV-TUTOR goal_tutor_revision [db]: when the goal is sent, the closing question's storage and its re-read under
the goal lock, deletion with the goal, the root's prompt version and the log line (ADR-0046 D4, D6, D9).

@trace FR-TUTOR-23 FR-TUTOR-24 FR-TUTOR-25 FR-TUTOR-2 FR-TUTOR-3 FR-TUTOR-9 FR-TUTOR-12
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from pathlib import Path
from typing import Any

import anyio
import pytest

from .conftest import (
    F01,
    FakeProvider,
    Pg,
    Reply,
    answer_json,
    client,
    deps,
    execute,
    insert_question,
    need,
    question_row,
    rows,
    run_handler,
    scalar,
    world,
)

pytestmark = pytest.mark.anyio
STATEMENT = "I want to judge confirmation counts."
CLOSING = "How would a nonce search show up in your payment reviews?"
GOAL_ARM = uuid.UUID("00000000-0000-4000-8000-000000000004")  # VEC-TUTOR-10: arm goal
NONE_ARM = uuid.UUID("00000000-0000-4000-8000-000000000001")  # arm none


def closing_reply(text: str = CLOSING) -> Reply:
    out = json.loads(answer_json())
    out["closing_question"] = text
    return Reply(json.dumps(out))


async def course_of(w: Any, handle: str = "ivan") -> uuid.UUID:
    value: uuid.UUID = await scalar(w.engine, "SELECT course_id FROM lessons WHERE id = :l", l=w.lessons[handle])
    return value


async def approve_goal(w: Any, handle: str = "ivan", *, consent: bool = True, version: int = 1) -> uuid.UUID:
    from sqlalchemy import text

    values = {
        "o": w.users[handle], "c": await course_of(w, handle), "v": version, "s": STATEMENT, "t": consent,
        "u": json.dumps([{"where": "at work", "how": "payment reviews"}]), "a": dt.datetime.now(dt.UTC),
    }
    async with w.engine.begin() as conn:
        gid: uuid.UUID = (await conn.execute(text(
            "INSERT INTO learner_goals (owner_id, course_id, version, state, source, statement, consent_tutor,"
            " use_contexts, approved_at) VALUES (:o, :c, :v, 'approved', 'intake', :s, :t, CAST(:u AS jsonb), :a)"
            " RETURNING id"), values)).scalar_one()
    return gid


async def withdraw_goal(w: Any, handle: str = "ivan", version: int = 2) -> None:
    await execute(
        w.engine,
        "INSERT INTO learner_goals (owner_id, course_id, version, supersedes, state, source, statement)"
        " VALUES (:o, :c, :v, :p, 'withdrawn', 'edit', :s)",
        o=w.users[handle], c=await course_of(w, handle), v=version, p=version - 1, s=STATEMENT,
    )


async def ask(w: Any, qid_value: uuid.UUID | None = None, cell_id: str | None = "f01-explain",
              handle: str = "ivan") -> uuid.UUID:
    qid = await insert_question(w, handle=handle, cell_id=cell_id)
    if qid_value is not None:
        await execute(w.engine, "UPDATE tutor_questions SET id = :n WHERE id = :o", n=qid_value, o=qid)
        return qid_value
    return qid


def framing(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(need("reader.tutor.params"), "GOAL_FRAMING", value)


def sent(provider: FakeProvider) -> tuple[str, dict[str, Any]]:
    (call,) = provider.calls
    return call.system, json.loads(call.prompt)


# ---- FR-TUTOR-23 (b), (c), (e): when the goal is sent


async def test_a_consented_goal_is_sent_with_v4_and_its_closing_question_stored(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    goal_mod = need("reader.tutor.goal")
    framing(monkeypatch, "all")
    w = await world(pg, tmp_path)
    await approve_goal(w)
    qid = await ask(w)
    provider = FakeProvider([closing_reply()])
    await run_handler(w, qid, deps(w, provider))
    system, doc = sent(provider)
    assert system == goal_mod.system_prompt()[0]
    assert doc["goal"] == {"statement": STATEMENT, "use": {"where": "at work", "how": "payment reviews"}}
    state, stored, grounded, _, _ = await question_row(w, qid)
    assert (state, grounded) == ("answered", True)
    assert stored["goal_version"] == 1
    assert stored["closing_question"] == CLOSING
    assert stored["prompt_sha256"] == goal_mod.system_prompt()[1]
    async with client(w) as c:  # FR-TUTOR-2: the GET returns it as stored
        body = (await c.get(f"/api/lessons/{w.lessons['ivan']}/questions/{qid}")).json()
    assert body["answer"]["closing_question"] == CLOSING and body["answer"]["goal_version"] == 1


@pytest.mark.parametrize("case", ["consent_off", "withdrawn", "no_goal", "deleted_course", "diagnostic_cell"])
async def test_no_goal_is_sent(case: str, pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    answer = need("reader.tutor.answer")
    framing(monkeypatch, "all")
    w = await world(pg, tmp_path)
    cell = "f01-explain"
    if case != "no_goal":
        await approve_goal(w, consent=case != "consent_off")
    if case == "withdrawn":
        await withdraw_goal(w)
    if case == "deleted_course":
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c",
                      c=await course_of(w))
    if case == "diagnostic_cell":
        cell = "f01-diagnostic"
    qid = await ask(w, cell_id=cell)
    provider = FakeProvider([Reply()])
    await run_handler(w, qid, deps(w, provider))
    system, doc = sent(provider) if provider.calls else (None, {})
    if case == "deleted_course":  # can_open hides a tombstoned course's lesson: expired, no call (FR-TUTOR-21)
        assert provider.calls == [] and (await question_row(w, qid))[0] == "expired"
        return
    assert system == answer.system_prompt()[0]
    assert "goal" not in doc
    _, stored, _, _, _ = await question_row(w, qid)
    assert stored["goal_version"] is None and "closing_question" not in stored


async def test_a_check_cell_never_gets_the_goal(pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from reader.lessons import store

    framing(monkeypatch, "all")
    w = await world(pg, tmp_path)
    nb = json.loads(F01)
    nb["cells"].append({"cell_type": "markdown", "id": "f01-check", "source": ["Check."], "metadata": {"reader": {
        "kind": "check", "sectors": ["consensus"], "provenance": {"stage": "fixture"},
        "items": [{"id": "k1", "text": "Which?", "concepts": ["con:a"],
                   "answer": {"type": "choice", "options": ["A", "B"], "correct": 0}}]}}})
    async with w.engine.begin() as conn:
        sha, _ = await store.write_revision(conn, w.blobs, w.users["ivan"], w.lessons["ivan"],
                                            json.dumps(nb).encode(), "draft", {})
    w.revisions["ivan"] = sha
    await approve_goal(w)
    qid = await ask(w, cell_id="f01-check")
    provider = FakeProvider([Reply()])
    await run_handler(w, qid, deps(w, provider))
    assert "goal" not in sent(provider)[1]


async def test_the_switch(pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = await world(pg, tmp_path)
    await approve_goal(w)
    results: dict[str, bool] = {}
    for name, value, qid_value in (("off", "off", GOAL_ARM), ("m3-goal", "m3", None), ("m3-none", "m3", NONE_ARM)):
        framing(monkeypatch, value)
        if name == "m3-goal":
            await execute(w.engine, "DELETE FROM tutor_questions WHERE id = :q", q=GOAL_ARM)
            qid_value = GOAL_ARM
        qid = await ask(w, qid_value)
        provider = FakeProvider([Reply()])
        await run_handler(w, qid, deps(w, provider))
        results[name] = "goal" in sent(provider)[1]
        if name == "off":
            await execute(w.engine, "DELETE FROM tutor_questions WHERE id = :q", q=GOAL_ARM)
    assert results == {"off": False, "m3-goal": True, "m3-none": False}


async def test_root_prompt_version_and_log_line(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    jobs = need("reader.tutor.jobs")
    from reader.obs import prompts

    roots: list[dict[str, Any]] = []
    monkeypatch.setattr(jobs, "annotate_job", lambda attrs: roots.append(dict(attrs)))

    async def version_of(name: str) -> int | None:
        return 4 if name == "reader.tutor" else None

    monkeypatch.setattr(prompts, "version_of", version_of)
    caplog.set_level(logging.INFO, logger="reader.tutor")
    w = await world(pg, tmp_path)
    await approve_goal(w)
    for value in ("off", "all"):
        framing(monkeypatch, value)
        roots.clear()
        qid = await ask(w)
        reply = closing_reply() if value == "all" else Reply()  # without a goal the key is output_invalid
        await run_handler(w, qid, deps(w, FakeProvider([reply])))
        versions = [r["reader.prompt.version"] for r in roots if "reader.prompt.version" in r]
        assert versions == ([4] if value == "off" else [])
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("tutor_answer")]
    assert [("goal=0" in m, "goal=1" in m) for m in lines] == [(True, False), (False, True)]
    assert not [m for m in (r.getMessage() for r in caplog.records) if STATEMENT in m or CLOSING in m]
    # framing allows a goal, but consent_tutor is false: no goal is sent, and the root still gets answer-v2's version
    await withdraw_goal(w, version=2)
    await approve_goal(w, consent=False, version=3)
    roots.clear()
    qid = await ask(w)
    provider = FakeProvider([Reply()])
    await run_handler(w, qid, deps(w, provider))
    assert "goal" not in sent(provider)[1]
    versions = [r["reader.prompt.version"] for r in roots if "reader.prompt.version" in r]
    assert versions == [4]


# ---- FR-TUTOR-24: a dropped closing question leaves no key


async def test_a_dropped_closing_question_leaves_no_key(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    framing(monkeypatch, "all")
    w = await world(pg, tmp_path)
    await approve_goal(w)
    qid = await ask(w)
    await run_handler(w, qid, deps(w, FakeProvider([closing_reply("No question mark here.")])))
    _, stored, grounded, _, _ = await question_row(w, qid)
    assert grounded is True and "closing_question" not in stored and stored["goal_version"] == 1


# ---- FR-TUTOR-23 (g): the re-read under the goal lock


class MidCall(FakeProvider):
    """Runs `during(engine)` in its own connection before returning the scripted reply."""

    def __init__(self, during: Any) -> None:
        super().__init__([closing_reply()])
        self.during = during
        self.engine: Any = None

    async def run(self, call: Any) -> Any:
        await self.during(self.engine)
        return await super().run(call)


async def _run_mid(w: Any, during: Any, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    framing(monkeypatch, "all")
    qid = await ask(w)
    provider = MidCall(during)
    provider.engine = w.engine
    await run_handler(w, qid, deps(w, provider))
    stored: dict[str, Any] = (await question_row(w, qid))[1]
    return stored


async def test_a_goal_deleted_during_the_call_drops_the_closing_question(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from reader.goal import store

    w = await world(pg, tmp_path)
    await approve_goal(w)
    course = await course_of(w)

    async def delete(engine: Any) -> None:
        async with engine.begin() as conn:
            await store.delete_goal_data(conn, w.users["ivan"], course)

    stored = await _run_mid(w, delete, monkeypatch)
    assert "closing_question" not in stored and stored["goal_version"] == 1


async def test_a_goal_withdrawn_or_reimported_during_the_call_drops_it(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from reader.goal import store

    w = await world(pg, tmp_path)
    await approve_goal(w)

    async def withdraw(engine: Any) -> None:
        await withdraw_goal(w)

    assert "closing_question" not in await _run_mid(w, withdraw, monkeypatch)
    course = await course_of(w)

    async def reimport(engine: Any) -> None:
        async with engine.begin() as conn:
            await store.delete_goal_data(conn, w.users["ivan"], course)
        await approve_goal(w, version=3)  # the same version the call read; only the row id differs

    await approve_goal(w, version=3)
    assert "closing_question" not in await _run_mid(w, reimport, monkeypatch)


async def test_the_final_write_waits_for_the_goal_lock_holding_no_users_or_question_row_lock(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import text

    from reader.goal import store

    framing(monkeypatch, "all")
    w = await world(pg, tmp_path)
    await approve_goal(w)
    course, owner = await course_of(w), w.users["ivan"]
    qid = await ask(w)
    holder = await w.engine.connect()
    tx = await holder.begin()

    async def take_lock(engine: Any) -> None:
        await store.lock(holder, owner)

    provider = MidCall(take_lock)
    provider.engine = w.engine
    async with anyio.create_task_group() as tg:
        tg.start_soon(run_handler, w, qid, deps(w, provider))
        waiting: Any = None
        with anyio.fail_after(20):
            while waiting is None:
                await anyio.sleep(0.05)
                waiting = await scalar(
                    w.engine, "SELECT pid FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
                    " AND database = (SELECT oid FROM pg_database WHERE datname = current_database()) LIMIT 1")
        strong = await scalar(
            w.engine,
            "SELECT count(*) FROM pg_locks WHERE pid = :p AND relation = 'users'::regclass"
            " AND mode NOT IN ('AccessShareLock')", p=waiting)
        assert strong == 0
        async with w.engine.connect() as third, third.begin():
            await third.execute(text("SELECT 1 FROM users WHERE id = :u FOR UPDATE NOWAIT"), {"u": owner})
            await third.execute(text("SELECT 1 FROM tutor_questions WHERE id = :q FOR UPDATE NOWAIT"), {"q": qid})
        await store.delete_goal_data(holder, owner, course)
        await tx.commit()
    await holder.close()
    stored = (await question_row(w, qid))[1]
    assert "closing_question" not in stored


# ---- FR-TUTOR-25: deletion with the goal


async def test_closing_questions_go_with_the_goal(pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from reader.goal import store

    framing(monkeypatch, "all")
    w = await world(pg, tmp_path)
    await approve_goal(w)
    await approve_goal(w, "anna")
    mine = await ask(w)
    theirs = await ask(w, handle="anna")
    for q in (mine, theirs):
        await run_handler(w, q, deps(w, FakeProvider([closing_reply()])))
    before = (await question_row(w, mine))[1]
    assert store.GOAL_TEXT_HOLDERS.count("reader.tutor.store:clear_closing_questions") == 1
    async with w.engine.begin() as conn:
        await store.delete_goal_data(conn, w.users["ivan"], await course_of(w))
    after = (await question_row(w, mine))[1]
    assert "closing_question" not in after
    assert after == {k: v for k, v in before.items() if k != "closing_question"}
    assert (await question_row(w, theirs))[1]["closing_question"] == CLOSING
    tutor_store = need("reader.tutor.store")
    async with w.engine.begin() as conn:  # idempotent, and None clears every course of the learner
        await tutor_store.clear_closing_questions(conn, w.users["ivan"], None)
        await tutor_store.clear_closing_questions(conn, w.users["ivan"], None)
    assert (await question_row(w, mine))[1] == after
    assert await rows(w.engine, "SELECT 1 FROM tutor_questions WHERE owner_id = :o AND answer ? 'closing_question'",
                      o=w.users["ivan"]) == []
