"""SRV-LEARNER posting events: request and item refusals, addressing, grading, attempts, served_as, disputes.
[api] [db]

@trace FR-LEARNER-5 FR-LEARNER-6 FR-LEARNER-14
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    Pg,
    answer,
    client,
    execute,
    make_world,
    need,
    new_id,
    open_lesson,
    post,
    rows,
    run_diagnose,
    scalar,
    seed_session,
)

pytestmark = pytest.mark.anyio


async def _count(w: Any) -> int:
    return int(await scalar(w, "SELECT count(*) FROM learner_events"))


async def test_request_level_refusals_write_nothing(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            good = answer(opened["session_id"], "k1", 0)
            before = await _count(w)
            cases = [
                (b"not json", "body_invalid"),
                (b"[]", "body_invalid"),
                (b'{"events": {}}', "body_invalid"),
                (b'{"events": [], "more": 1}', "body_invalid"),
                (b'{"events": []}', "too_many_events"),
                (b'{"events": [1]}', "body_invalid"),
            ]
            for body, code in cases:
                r = await c.post(
                    "/api/learner/events", content=body, headers={"content-type": "application/json"}
                )
                assert (r.status_code, r.json()) == (400, {"error": code}), body
            r = await c.post("/api/learner/events", json={"events": [good] * 101})
            assert (r.status_code, r.json()) == (400, {"error": "too_many_events"})
            r = await c.post("/api/learner/events", json={"events": [good, "x"]})
            assert (r.status_code, r.json()) == (400, {"error": "body_invalid"})
            assert await _count(w) == before
    finally:
        await w.engine.dispose()


async def test_item_refusals_and_duplicates(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            sid = opened["session_id"]
            first = answer(sid, "k1", 0)
            results = await post(
                c,
                first,
                answer(sid, "k1", 0, outcome="correct"),  # forbidden field
                answer(new_id(), "k1", 0),  # unknown session
                answer(sid, "nope", 0),  # item not in the pinned revision
                answer(sid, "f01-recall", 0, cell_id="f01-recall"),  # a recall card is not answered
                answer(sid, "k1", 0, serve_id=new_id()),  # no such serve row
                answer(sid, "k1", "zero"),  # type mismatch for a choice item
                {"id": new_id(), "kind": "dispute", "session_id": sid, "statement_id": "d" * 64},
                {"id": new_id(), "kind": "decline", "session_id": sid, "route_id": "e" * 64},
                answer(sid, "k2", 0.628),
                {**answer(sid, "k1", 1), "id": first["id"]},  # duplicate id with another body
            )
            codes = [(x["status"], x.get("code")) for x in results]
            assert codes == [
                ("inserted", None),
                ("refused", "event_invalid"),
                ("refused", "session_unknown"),
                ("refused", "item_unknown"),
                ("refused", "item_unknown"),
                ("refused", "item_unknown"),
                ("refused", "event_invalid"),
                ("refused", "statement_unknown"),
                ("refused", "route_unknown"),
                ("inserted", None),
                ("duplicate", None),
            ]
            assert results[0]["id"] == first["id"]
            assert (results[0]["outcome"], results[0]["attempt"], results[0]["served_as"]) == (
                "correct",
                1,
                "in_lesson",
            )
            assert (results[-1]["outcome"], results[-1]["attempt"]) == ("correct", 1)  # the stored row
            stored = await rows(w, "SELECT * FROM learner_events WHERE id = :i", i=uuid.UUID(first["id"]))
            assert stored[0]["detail"] == {"response": 0}
            assert (stored[0]["cell_kind"], stored[0]["answer_type"], stored[0]["concepts"]) == (
                "check",
                "choice",
                ["con:longest-chain"],
            )
            # foreign and ended sessions
        async with client(w, "ivan") as c:
            res = await post(c, answer(sid, "k1", 0))
            assert (res[0]["status"], res[0]["code"]) == ("refused", "session_unknown")
        async with client(w, "anna") as c:
            assert (await c.post(f"/api/learner/sessions/{sid}/end")).status_code == 200
            res = await post(c, answer(sid, "k1", 0))
            assert (res[0]["status"], res[0]["code"]) == ("refused", "session_ended")
    finally:
        await w.engine.dispose()


async def test_review_addressing_and_deleted_lessons(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        session = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        await run_diagnose(w, "anna", session)
        route = (await rows(w, "SELECT id FROM learner_routes WHERE action = 'review'"))[0]["id"]
        async with client(w, "anna") as c:
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": route})
            review = r.json()
            sid = review["session_id"]
            k3 = next(s for s in review["served"] if s["item_id"] == "k3")
            # an in-lesson item that the review session did not serve is refused (no pinned-revision fallback)
            res = await post(c, answer(sid, "k1", 0))
            assert (res[0]["status"], res[0]["code"]) == ("refused", "item_unknown")
            other = await open_lesson(c, w.lessons["anna"])
            wrong_session = next(s for s in other["served"])  # the k2 re-check of the other session
            res = await post(c, answer(sid, "k2", 0.7, serve_id=wrong_session["serve_id"]))
            assert (res[0]["status"], res[0]["code"]) == ("refused", "item_unknown")
            res = await post(c, answer(sid, "k2", 0.7, serve_id=k3["serve_id"]))  # another item's serve row
            assert (res[0]["status"], res[0]["code"]) == ("refused", "item_unknown")
            res = await post(c, answer(sid, "k3", "Poisson"))  # no serve_id: the session's serve row is used
            assert (res[0]["status"], res[0]["served_as"], res[0]["outcome"]) == (
                "inserted",
                "review",
                "correct",
            )
            stored = await rows(
                w,
                "SELECT lesson_id, revision_sha256 FROM learner_events WHERE id = :i",
                i=uuid.UUID(res[0]["id"]),
            )
            assert (stored[0]["lesson_id"], stored[0]["revision_sha256"]) == (
                uuid.UUID(k3["lesson_id"]),
                k3["revision_sha256"],
            )
            # a lesson deleted after the session opened: new answers refused
            await execute(w, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=w.lessons["anna"])
            for event in (
                answer(other["session_id"], "k1", 0),
                {"id": new_id(), "kind": "lab_run", "session_id": other["session_id"], "cell_id": "lab"},
                {
                    "id": new_id(),
                    "kind": "recall_rating",
                    "session_id": other["session_id"],
                    "cell_id": "f01-recall",
                    "rating": "good",
                },
            ):
                res = await post(c, event)
                assert (res[0]["status"], res[0]["code"]) == ("refused", "lesson_unknown"), event["kind"]
    finally:
        await w.engine.dispose()


async def test_attempts_served_as_and_concurrency(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            sid = opened["session_id"]
            recheck = opened["served"][0]
            assert (recheck["item_id"], recheck["served_as"]) == ("k2", "recheck")
            res = await post(
                c,
                answer(sid, "k1", None),
                answer(sid, "k1", 1),
                answer(sid, "k1", None),
                answer(sid, "k1", 0),
                answer(sid, "k2", 0.628),
                answer(sid, "k2", 0.7, serve_id=recheck["serve_id"]),
            )
            assert [(x["outcome"], x.get("attempt"), x["served_as"]) for x in res] == [
                ("skipped", None, "in_lesson"),
                ("wrong", 1, "in_lesson"),
                ("skipped", None, "in_lesson"),
                ("correct", 2, "in_lesson"),
                ("correct", 1, "recheck"),
                ("wrong", 2, "recheck"),
            ]
            rating = await post(
                c,
                {
                    "id": new_id(),
                    "kind": "recall_rating",
                    "session_id": sid,
                    "cell_id": "f01-recall",
                    "rating": "hard",
                },
            )
            assert (rating[0]["served_as"], rating[0].get("outcome")) == ("in_lesson", None)

            async def one(_: int) -> Any:
                return (await post(c, answer(sid, "k3", "Gauss")))[0]

            results = await asyncio.gather(*(one(i) for i in range(50)))
            assert sorted(x["attempt"] for x in results) == list(range(1, 51))
    finally:
        await w.engine.dispose()


def _nested(depth: int) -> list[Any]:
    value: list[Any] = []
    for _ in range(depth - 1):
        value = [value]
    return value


async def test_a_malformed_middle_item_never_poisons_the_batch(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        async with client(w, "anna") as c:
            sid = (await open_lesson(c, w.lessons["anna"]))["session_id"]
            middles = [
                answer(sid, "k3", "x\u0000y"),
                {
                    "id": new_id(),
                    "kind": "recall_rating",
                    "session_id": sid,
                    "cell_id": "f01-recall",
                    "rating": [],
                },
                answer(sid, "k2", int("9" * 400)),
                answer(sid, "k1", 10),
                answer(sid, "k1", _nested(600)),
            ]
            for middle in middles:
                before, after = answer(sid, "k1", 0), answer(sid, "k1", 1)
                r = await c.post("/api/learner/events", json={"events": [before, middle, after]})
                assert r.status_code == 200, r.text
                statuses = [(x["status"], x.get("code")) for x in r.json()["results"]]
                assert statuses == [("inserted", None), ("refused", "event_invalid"), ("inserted", None)]
                stored = await scalar(
                    w, "SELECT count(*) FROM learner_events WHERE id = :i", i=uuid.UUID(middle["id"])
                )
                assert stored == 0
    finally:
        await w.engine.dispose()


async def test_session_full(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            sid = opened["session_id"]
            have = int(
                await scalar(w, "SELECT count(*) FROM learner_events WHERE session_id = :s", s=uuid.UUID(sid))
            )
            await execute(
                w,
                "INSERT INTO learner_events (id, owner_id, kind, session_id, course_id, lesson_id,"
                " revision_sha256,"
                " cell_id) SELECT gen_random_uuid(), :o, 'lab_run', :s, :c, :l, :r, 'lab'"
                " FROM generate_series(1, :n)",
                o=w.users["anna"],
                s=uuid.UUID(sid),
                c=w.courses["anna"],
                l=w.lessons["anna"],
                r=w.shas["anna"],
                n=1999 - have,
            )
            res = await post(c, answer(sid, "k1", 0), answer(sid, "k1", 0))
            assert [(x["status"], x.get("code")) for x in res] == [
                ("inserted", None),
                ("refused", "session_full"),
            ]
    finally:
        await w.engine.dispose()


async def test_dispute_copies_the_statement_concept(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        session = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        await run_diagnose(w, "anna", session)
        statement = (await rows(w, "SELECT id, concept FROM diagnoses"))[0]
        ivan_session = await seed_session(w, "ivan", [("k1", "wrong"), ("k1", "wrong")])
        await run_diagnose(w, "ivan", ivan_session)
        foreign = (await rows(w, "SELECT id FROM diagnoses WHERE owner_id = :o", o=w.users["ivan"]))[0]["id"]
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            res = await post(
                c,
                {
                    "id": new_id(),
                    "kind": "dispute",
                    "session_id": opened["session_id"],
                    "statement_id": foreign,
                },
                {
                    "id": new_id(),
                    "kind": "dispute",
                    "session_id": opened["session_id"],
                    "statement_id": statement["id"],
                    "reason": "The key is wrong",
                },
            )
            assert [(x["status"], x.get("code")) for x in res] == [
                ("refused", "statement_unknown"),
                ("inserted", None),
            ]
            stored = await rows(
                w,
                "SELECT concepts, statement_id, detail FROM learner_events WHERE id = :i",
                i=uuid.UUID(res[1]["id"]),
            )
            assert stored[0]["concepts"] == [statement["concept"]]
            assert stored[0]["statement_id"] == statement["id"]
            assert stored[0]["detail"] == {"reason": "The key is wrong"}
    finally:
        await w.engine.dispose()
