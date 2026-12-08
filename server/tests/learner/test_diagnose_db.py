"""SRV-LEARNER diagnosis job: statements citing events, route actions with minutes, route-only adaptation,
the transient classification. [db]

@trace FR-LEARNER-11 FR-LEARNER-13 FR-LEARNER-22 INV-LEARNER-4 INV-LEARNER-5
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, execute, fixture, make_world, need, rows, run_diagnose, scalar, seed_session

pytestmark = pytest.mark.anyio
SNAPSHOT_TABLES = ("lesson_revisions", "lessons", "courses", "course_plans", "study_plans")


async def _snapshot(w: Any) -> list[Any]:
    out = []
    for table in SNAPSHOT_TABLES:
        out.append(
            sorted(
                json.dumps(dict(r), default=str, sort_keys=True)
                for r in await rows(w, f"SELECT * FROM {table}")  # noqa: S608 - a name from SNAPSHOT_TABLES
            )
        )
    return out


def _sid(rule: str, concept: str, events: list[Any], version: int = 2) -> str:
    body = json.dumps(
        [rule, concept, sorted(str(e) for e in events), version],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


async def _answers(w: Any, session: uuid.UUID) -> list[Any]:
    return await rows(
        w,
        "SELECT id, item_id, outcome FROM learner_events WHERE session_id = :s AND kind = 'answer'"
        " ORDER BY seq",
        s=session,
    )


async def test_gap_mastery_and_revocation_statements(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        before = await _snapshot(w)
        # day -3: k1 correct three times -> mastered (longest-chain); k2, k3 wrong -> gap (catch-up)
        s1 = await seed_session(
            w,
            "anna",
            [("k1", "correct"), ("k1", "correct"), ("k1", "correct"), ("k2", "wrong"), ("k3", "wrong")],
            days_ago=3,
        )
        counts = await run_diagnose(w, "anna", s1)
        a1 = await _answers(w, s1)
        stmts = await rows(w, "SELECT * FROM diagnoses ORDER BY rule")
        assert [(s["rule"], s["concept"]) for s in stmts] == [
            ("gap.error_run", "con:catch-up-probability"),
            ("mastered.streak", "con:longest-chain"),
        ]
        gap, mastered = stmts
        assert gap["events"] == [a1[3]["id"], a1[4]["id"]]
        assert mastered["events"] == [a1[0]["id"], a1[1]["id"], a1[2]["id"]]
        assert gap["id"] == _sid("gap.error_run", "con:catch-up-probability", gap["events"])
        assert (gap["route_action"], mastered["route_action"]) == ("review", None)
        assert (gap["language"], gap["rules_version"], gap["registry_version"]) == ("en", 2, 0)
        assert gap["text"] == (
            "con:catch-up-probability: the last 2 check answers on this concept were wrong"
            " (items L1.4, L1.5). A review session is scheduled."
        )
        assert (counts.statements, counts.routes) == (2, 2)
        # day -1: a re-check on longest-chain answered wrong -> revoked
        s2 = await seed_session(w, "anna", [("k1", "wrong")], days_ago=1, served_as="recheck")
        await run_diagnose(w, "anna", s2)
        revoked = await rows(w, "SELECT * FROM diagnoses WHERE rule = 'mastered.revoked'")
        assert revoked[0]["events"] == [(await _answers(w, s2))[0]["id"]]
        assert revoked[0]["text"].endswith("(item L1.3). The concept is back in learning.")
        # rerun, duplicate and reordered deliveries write nothing new
        total = await scalar(w, "SELECT count(*) FROM diagnoses")
        routes = await scalar(w, "SELECT count(*) FROM learner_routes")
        for session in (s2, s1, s2):
            again = await run_diagnose(w, "anna", session)
            assert (again.statements, again.routes) == (0, 0)
        assert (
            await scalar(w, "SELECT count(*) FROM diagnoses"),
            await scalar(w, "SELECT count(*) FROM learner_routes"),
        ) == (total, routes)
        # INV-LEARNER-5 over stored rows: every cited id is a counted answer of the learner on the concept
        for s in await rows(w, "SELECT * FROM diagnoses"):
            cited = await rows(
                w,
                "SELECT owner_id, kind, concepts, attempt, cell_kind FROM learner_events WHERE id = ANY(:e)",
                e=s["events"],
            )
            assert len(cited) == len(s["events"]) >= 1
            assert all(
                c["owner_id"] == w.users["anna"]
                and c["kind"] == "answer"
                and s["concept"] in c["concepts"]
                and c["attempt"] == 1
                and c["cell_kind"] == "check"
                for c in cited
            )
        assert await _snapshot(w) == before  # INV-LEARNER-4
    finally:
        await w.engine.dispose()


async def test_language_and_label(pg: Pg, tmp_path: Path) -> None:
    from reader.kb import store as kb

    w = await make_world(pg, tmp_path)
    try:
        async with w.engine.begin() as conn:
            batch = await kb.propose(
                conn,
                w.users["anna"],
                lesson_id=None,
                concepts=[("con:catch-up-probability", "Catch-up")],
                aliases=[],
                edges=[],
            )
            await kb.decide(conn, w.users["anna"], batch, approve=True)
        s = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        await run_diagnose(w, "anna", s)
        stmt = (await rows(w, "SELECT text, registry_version FROM diagnoses"))[0]
        assert stmt["text"].startswith("Catch-up: the last 2")
        assert stmt["registry_version"] == 1
    finally:
        await w.engine.dispose()


async def test_review_and_recall_routes_minutes_and_budget(pg: Pg, tmp_path: Path) -> None:
    from reader.lessons.store import ensure_lesson, write_revision

    from .conftest import choice_item, graded_notebook

    w = await make_world(pg, tmp_path)
    try:
        # lesson 2 adds 12 more check items on con:catch-up-probability: the pool exceeds review.max_items
        async with w.engine.begin() as conn:
            l2 = await ensure_lesson(conn, w.users["anna"], w.courses["anna"], 2, "Two")
            await write_revision(
                conn,
                w.blobs,
                w.users["anna"],
                l2,
                graded_notebook([choice_item(f"x{i}", "con:catch-up-probability") for i in range(12)]),
                "draft",
                {},
            )
        s = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await run_diagnose(w, "anna", s)
        routes = {r["action"]: r for r in await rows(w, "SELECT * FROM learner_routes")}
        assert set(routes) == {"review", "recall"}
        review, recall = routes["review"], routes["recall"]
        statement = (await rows(w, "SELECT id FROM diagnoses"))[0]["id"]
        assert (
            review["id"]
            == hashlib.sha256(json.dumps([statement, "review"], separators=(",", ":")).encode()).hexdigest()
        )
        assert len(review["items"]) == 10
        assert review["minutes"] == 10
        assert review["optional"] is True
        assert review["items"][0] == {
            "lesson_id": str(w.lessons["anna"]),
            "revision_sha256": w.shas["anna"],
            "cell_id": "f01-recall",
            "item_id": "f01-recall",
        }  # never-answered first
        today = await scalar(w, "SELECT (now() AT TIME ZONE 'Asia/Dubai')::date")
        assert review["offered_from"] == today  # yesterday's statement + 1 day
        assert (recall["concepts"], recall["items"], recall["minutes"]) == (
            ["con:catch-up-probability"],
            [],
            None,
        )
        # minutes_per_day caps; a day budget makes the route non-optional
        jobs = need("reader.learner.jobs")
        cases = [
            (10, None, 5, True),
            (15, None, 10, True),
            (None, lambda c, d: None, 10, True),
            (None, lambda c, d: 3, 3, False),
            (None, lambda c, d: 0, 10, True),
        ]
        for minutes, budget, items, optional in cases:
            learner = await _fresh_learner(w)
            if minutes is not None:
                await _study_plan(w, learner, minutes)
            sess = await seed_session(w, learner, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
            async with w.engine.begin() as conn:
                await jobs.diagnose(
                    conn,
                    w.blobs,
                    w.users[learner],
                    sess,
                    **({} if budget is None else {"day_budget": budget}),
                )
            got = (
                await rows(
                    w,
                    "SELECT items, minutes, optional FROM learner_routes WHERE owner_id = :o"
                    " AND action = 'review'",
                    o=w.users[learner],
                )
            )[0]
            assert (len(got["items"]), got["minutes"], got["optional"]) == (items, items, optional), (
                minutes,
                items,
            )
        # an empty review pool: the recall row only
        learner = await _fresh_learner(w)
        sess = await seed_session(w, learner, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await execute(w, "UPDATE lessons SET skipped_at = now() WHERE course_id = :c", c=w.courses[learner])
        await run_diagnose(w, learner, sess)
        assert [
            r["action"]
            for r in await rows(
                w, "SELECT action FROM learner_routes WHERE owner_id = :o", o=w.users[learner]
            )
        ] == ["recall"]
    finally:
        await w.engine.dispose()


async def _fresh_learner(w: Any) -> str:
    """A new learner with own course: lesson 1 graded, lesson 2 with 12 more items on the gap concept."""
    from .conftest import add_lesson, choice_item, fresh_learner, graded_notebook, write

    handle = await fresh_learner(w)
    course = w.courses[handle]
    _, second = await add_lesson(w, handle, course, 2)
    await write(
        w,
        handle,
        second,
        graded_notebook([choice_item(f"x{i}", "con:catch-up-probability") for i in range(12)]),
    )
    return handle


async def _study_plan(w: Any, handle: str, minutes: int) -> None:
    sha = hashlib.sha256(handle.encode()).hexdigest()
    material = await scalar(
        w,
        "INSERT INTO materials (owner_id, sha256, config_id, page_count) VALUES (:o, :s, 'synthetic-1', 1)"
        " RETURNING id",
        o=w.users[handle],
        s=sha,
    )
    ingest = await scalar(
        w,
        "INSERT INTO ingests (owner_id, material_id, converter_version, artifact_id, span_count,"
        " outline_count, outline_source, pages_without_text)"
        " VALUES (:o, :m, 'v1', :a, 0, 0, 'bookmarks', '{}') RETURNING id",
        o=w.users[handle],
        m=material,
        a="0" * 64,
    )
    await execute(
        w,
        "INSERT INTO study_plans (course_id, owner_id, plan_course_id, material_sha256, ingest_id,"
        " total_weeks, minutes_per_day, rate_centi, start_date, plan_sha256)"
        " VALUES (:c, :o, :p, :m, :i, 4, :min, 100, current_date, :s)",
        c=w.courses[handle],
        o=w.users[handle],
        p="p-" + handle,
        m=sha,
        i=ingest,
        min=minutes,
        s="d" * 64,
    )


async def test_deleted_learner_session_is_a_no_op(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.learner.store")
    w = await make_world(pg, tmp_path)
    try:
        s = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        async with w.engine.begin() as conn:
            await store.delete_learner_data(conn, w.users["anna"])
        counts = await run_diagnose(w, "anna", s)
        assert (counts.statements, counts.routes) == (0, 0)
        assert await scalar(w, "SELECT count(*) FROM diagnoses") == 0
    finally:
        await w.engine.dispose()


async def test_deadlock_is_retryable(pg: Pg, tmp_path: Path) -> None:
    jobs = need("reader.learner.jobs")
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    w = await make_world(pg, tmp_path)
    try:
        await execute(w, "CREATE TABLE t_dl (i int PRIMARY KEY, n int CHECK (n >= 0))")
        await execute(w, "INSERT INTO t_dl VALUES (1, 0), (2, 0)")
        errors: list[BaseException] = []

        async def tx(a: int, b: int) -> None:
            try:
                async with w.engine.begin() as conn:
                    await conn.execute(text("UPDATE t_dl SET n = n WHERE i = :a"), {"a": a})
                    await asyncio.sleep(0.5)
                    await conn.execute(text("UPDATE t_dl SET n = n WHERE i = :b"), {"b": b})
            except DBAPIError as error:
                errors.append(error)

        await asyncio.gather(tx(1, 2), tx(2, 1))
        assert len(errors) == 1
        kind = next(k for k in jobs.JOB_KINDS if k.name == "learner.diagnose")
        assert isinstance(jobs.retryable(errors[0]), kind.transient)
        with pytest.raises(DBAPIError) as raised:
            await execute(w, "UPDATE t_dl SET n = -1")
        check = raised.value
        assert jobs.retryable(check) is check
        assert not isinstance(check, kind.transient)
    finally:
        await w.engine.dispose()


async def test_vector_three_statements_render_from_the_job(pg: Pg, tmp_path: Path) -> None:
    """VEC-LEARNER-3's gap.error_run text shape is what the job writes in ru for a ru notebook."""
    from .conftest import graded_notebook, write

    w = await make_world(pg, tmp_path)
    try:
        w.shas["anna"] = await write(w, "anna", w.lessons["anna"], graded_notebook(language="ru"))
        s = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        await run_diagnose(w, "anna", s)
        stmt = (await rows(w, "SELECT language, text FROM diagnoses"))[0]
        case = next(c for c in fixture("statements.yaml")["cases"] if c["rule"] == "gap.error_run")
        expected = (
            case["ru"]
            .replace(case["values"]["label"], "con:catch-up-probability")
            .replace(case["values"]["items"], "L1.4, L1.5")
        )
        assert (stmt["language"], stmt["text"]) == ("ru", expected)
    finally:
        await w.engine.dispose()
