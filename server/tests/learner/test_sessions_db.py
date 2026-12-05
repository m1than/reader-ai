"""SRV-LEARNER sessions: open with the serve schedule, end, idle end, no answer key in responses. [api] [db]

@trace FR-LEARNER-3 FR-LEARNER-4 FR-LEARNER-7 FR-LEARNER-8 FR-LEARNER-24
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    WRONG,
    Pg,
    add_lesson,
    answer,
    choice_item,
    client,
    execute,
    graded_notebook,
    make_world,
    need,
    new_id,
    open_lesson,
    post,
    rows,
    run_diagnose,
    scalar,
    seed_session,
    write,
)

pytestmark = pytest.mark.anyio


async def _count(w: Any, handle: str = "anna") -> int:
    return int(await scalar(w, "SELECT count(*) FROM learner_events WHERE owner_id = :o", o=w.users[handle]))


async def _route(w: Any, handle: str = "anna") -> str:
    """A gap on con:catch-up-probability yesterday, diagnosed: its review route, offered from today."""
    session = await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")])
    await run_diagnose(w, handle, session)
    found = await rows(
        w, "SELECT id FROM learner_routes WHERE owner_id = :o AND action = 'review'", o=w.users[handle]
    )
    assert len(found) == 1
    return str(found[0]["id"])


async def test_open_retry_conflicts_and_pinning(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    ids = need("reader.learner.ids")
    from reader.lessons.store import current_sha256

    w = await make_world(pg, tmp_path)
    try:
        await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])  # a gap, due today
        async with client(w, "anna") as c:
            sid = new_id()
            r = await c.post(
                "/api/learner/sessions", json={"session_id": sid, "lesson_id": str(w.lessons["anna"])}
            )
            assert r.status_code == 201, r.text
            body = r.json()
            assert (body["session_id"], body["session_kind"], body["lesson_id"], body["revision_sha256"]) == (
                sid,
                "lesson",
                str(w.lessons["anna"]),
                w.shas["anna"],
            )
            assert [(s["item_id"], s["served_as"]) for s in body["served"]] == [("k2", "recheck")]
            served = body["served"][0]
            assert served["serve_id"] == str(
                ids.serve_id(w.users["anna"], uuid.UUID(sid), w.lessons["anna"], "f01-check", "k2")
            )
            before = await _count(w)
            again = await c.post(
                "/api/learner/sessions", json={"session_id": sid, "lesson_id": str(w.lessons["anna"])}
            )
            assert (again.status_code, again.json()) == (200, body)
            assert await _count(w) == before
            _, other = await add_lesson(w, "anna", w.courses["anna"], 2)
            await write(w, "anna", other, graded_notebook())
            r = await c.post("/api/learner/sessions", json={"session_id": sid, "lesson_id": str(other)})
            assert (r.status_code, r.json()) == (409, {"error": "event_invalid"})
            some_event = (
                await rows(
                    w,
                    "SELECT id FROM learner_events WHERE kind = 'answer' AND owner_id = :o",
                    o=w.users["anna"],
                )
            )[0]["id"]
            r = await c.post(
                "/api/learner/sessions",
                json={"session_id": str(some_event), "lesson_id": str(w.lessons["anna"])},
            )
            assert (r.status_code, r.json()) == (409, {"error": "event_invalid"})
            assert (await c.post(f"/api/learner/sessions/{sid}/end")).status_code == 200
            r = await c.post(
                "/api/learner/sessions", json={"session_id": sid, "lesson_id": str(w.lessons["anna"])}
            )
            assert (r.status_code, r.json()) == (409, {"error": "session_ended"})
            # refusals of the body
            for bad in (
                {"session_id": str(uuid.uuid5(uuid.NAMESPACE_URL, "x")), "lesson_id": str(w.lessons["anna"])},
                {"session_id": new_id(), "lesson_id": str(w.lessons["anna"]), "route_id": "a" * 64},
                {"session_id": new_id()},
                {"session_id": new_id(), "lesson_id": str(w.lessons["anna"]), "extra": 1},
                {"session_id": new_id(), "lesson_id": "not-a-uuid"},
                {"session_id": new_id(), "lesson_id": "garbage", "route_id": "a" * 64},
            ):
                r = await c.post("/api/learner/sessions", json=bad)
                assert (r.status_code, r.json()) == (400, {"error": "body_invalid"}), bad
            # unreadable, revision-less and deleted lessons
            _, bare = await add_lesson(w, "anna", w.courses["anna"], 3)
            for lesson in (w.lessons["ivan"], bare, uuid.uuid4()):
                r = await c.post(
                    "/api/learner/sessions", json={"session_id": new_id(), "lesson_id": str(lesson)}
                )
                assert (r.status_code, r.json()) == (404, {"error": "lesson_unknown"}), lesson
            await execute(w, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=other)
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "lesson_id": str(other)})
            assert (r.status_code, r.json()) == (404, {"error": "lesson_unknown"})
            # pinning: the current revision after a revert; a later revision is not served to an open session
            a = w.shas["anna"]
            b = await write(w, "anna", w.lessons["anna"], graded_notebook([choice_item("k9", "con:new")]))
            await write(w, "anna", w.lessons["anna"], graded_notebook())  # back to A: a new stage record of A
            async with w.engine.connect() as conn:
                assert await current_sha256(conn, w.lessons["anna"]) == a
            opened = await open_lesson(c, w.lessons["anna"])
            assert opened["revision_sha256"] == a
            await write(w, "anna", w.lessons["anna"], graded_notebook([choice_item("k9", "con:new")]))
            result = await post(c, answer(opened["session_id"], "k9", 0))
            assert (result[0]["status"], result[0]["code"]) == ("refused", "item_unknown")
            assert b != a
    finally:
        await w.engine.dispose()


async def test_review_route_openings(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path, extra_users=("bob",))
    try:
        route = await _route(w)
        async with client(w, "bob") as c:  # a foreign route
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": route})
            assert (r.status_code, r.json()) == (404, {"error": "route_unknown"})
        async with client(w, "anna") as c:
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": "c" * 64})
            assert (r.status_code, r.json()) == (404, {"error": "route_unknown"})
            sid = new_id()
            r = await c.post("/api/learner/sessions", json={"session_id": sid, "route_id": route})
            assert r.status_code == 201, r.text
            body = r.json()
            assert body["session_kind"] == "review"
            kinds = [s["served_as"] for s in body["served"]]
            assert kinds[0] == "recheck"
            assert set(kinds[1:]) == {"review"}
            assert len(kinds) >= 2
            # answering every served route item makes the route done: it cannot be opened again
            events = []
            for s in body["served"]:
                if s["item_id"] == "f01-recall":
                    events.append(
                        {
                            "id": new_id(),
                            "kind": "recall_rating",
                            "session_id": sid,
                            "cell_id": "f01-recall",
                            "rating": "good",
                            "serve_id": s["serve_id"],
                        }
                    )
                else:
                    events.append(answer(sid, s["item_id"], WRONG[s["item_id"]], serve_id=s["serve_id"]))
            assert {x["status"] for x in await post(c, *events)} == {"inserted"}
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": route})
            assert (r.status_code, r.json()) == (404, {"error": "route_unknown"})
    finally:
        await w.engine.dispose()


async def test_route_refusals_declined_disputed_not_offered_deleted(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        route = await _route(w)
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            statement = (await rows(w, "SELECT statement_id FROM learner_routes WHERE id = :i", i=route))[0]
            # disputed: not offered
            res = await post(
                c,
                {
                    "id": new_id(),
                    "kind": "dispute",
                    "session_id": opened["session_id"],
                    "statement_id": statement["statement_id"],
                },
            )
            assert res[0]["status"] == "inserted"
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": route})
            assert (r.status_code, r.json()) == (404, {"error": "route_unknown"})
        # not yet offered: a gap diagnosed today is offered from tomorrow
        w2_session = await seed_session(w, "ivan", [("k1", "wrong"), ("k1", "wrong")], days_ago=0)
        await run_diagnose(w, "ivan", w2_session)
        today_route = (
            await rows(
                w,
                "SELECT id FROM learner_routes WHERE owner_id = :o AND action = 'review'",
                o=w.users["ivan"],
            )
        )[0]["id"]
        async with client(w, "ivan") as c:
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": today_route})
            assert (r.status_code, r.json()) == (404, {"error": "route_unknown"})
    finally:
        await w.engine.dispose()


async def test_declined_and_deleted_routes(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path, extra_users=("bob",))
    try:
        route = await _route(w)
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            res = await post(
                c, {"id": new_id(), "kind": "decline", "session_id": opened["session_id"], "route_id": route}
            )
            assert res[0]["status"] == "inserted"
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": route})
            assert (r.status_code, r.json()) == (404, {"error": "route_unknown"})
        route = await _route(w, "bob")
        await execute(w, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=w.lessons["bob"])
        async with client(w, "bob") as c:
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": route})
            assert (r.status_code, r.json()) == (404, {"error": "route_unknown"})
    finally:
        await w.engine.dispose()


async def test_end_route_and_race(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    store = need("reader.learner.store")
    w = await make_world(pg, tmp_path)
    try:
        async with client(w, "anna") as c:
            r = await c.post(f"/api/learner/sessions/{new_id()}/end")
            assert (r.status_code, r.json()) == (404, {"error": "session_unknown"})
            r = await c.post("/api/learner/sessions/not-a-uuid/end")
            assert (r.status_code, r.json()) == (404, {"error": "session_unknown"})
            opened = await open_lesson(c, w.lessons["anna"])
        async with client(w, "ivan") as c:  # foreign
            r = await c.post(f"/api/learner/sessions/{opened['session_id']}/end")
            assert (r.status_code, r.json()) == (404, {"error": "session_unknown"})
        sid = uuid.UUID(opened["session_id"])

        async def end_once(_: int) -> Any:
            async with w.engine.begin() as conn:
                return await store.end_session(conn, w.jobs, w.users["anna"], sid)

        async def idle_once(_: int) -> Any:
            return await store.end_idle(
                w.engine, w.jobs, now=await scalar(w, "SELECT now() + interval '5 hours'")
            )

        await asyncio.gather(*(end_once(i) if i % 2 else idle_once(i) for i in range(50)))
        assert (
            await scalar(
                w, "SELECT count(*) FROM learner_events WHERE kind = 'session_end' AND session_id = :s", s=sid
            )
            == 1
        )
        keys = await rows(w, "SELECT args FROM job_keys WHERE kind = 'learner.diagnose'")
        assert [k["args"] for k in keys] == [{"owner_id": str(w.users["anna"]), "session_id": str(sid)}]
        async with client(w, "anna") as c:
            r = await c.post(f"/api/learner/sessions/{sid}/end")
            assert (r.status_code, r.json()) == (200, {"session_id": str(sid), "ended": True})
    finally:
        await w.engine.dispose()


async def test_post_racing_the_close_never_lands_after(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            sid = opened["session_id"]

            async def one_post(i: int) -> Any:
                return (await post(c, answer(sid, "k1", i % 3)))[0]

            results = await asyncio.gather(
                *(one_post(i) for i in range(25)),
                c.post(f"/api/learner/sessions/{sid}/end"),
                *(one_post(i) for i in range(25)),
            )
        posts = [r for r in results if isinstance(r, dict)]
        assert all(p["status"] == "inserted" or p.get("code") == "session_ended" for p in posts)
        end_seq = await scalar(
            w,
            "SELECT seq FROM learner_events WHERE kind = 'session_end' AND session_id = :s",
            s=uuid.UUID(sid),
        )
        last = await scalar(w, "SELECT max(seq) FROM learner_events WHERE session_id = :s", s=uuid.UUID(sid))
        assert last == end_seq
    finally:
        await w.engine.dispose()


async def test_rolled_back_end_leaves_nothing(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.learner.store")
    w = await make_world(pg, tmp_path)
    try:
        sid = await seed_session(w, "anna", [], days_ago=0, end=False)

        async def end_then_fail() -> None:
            async with w.engine.begin() as conn:
                await store.end_session(conn, w.jobs, w.users["anna"], sid)
                raise RuntimeError("caller fails")

        with pytest.raises(RuntimeError, match="caller fails"):
            await end_then_fail()
        assert await scalar(w, "SELECT count(*) FROM learner_events WHERE kind = 'session_end'") == 0
        assert await scalar(w, "SELECT count(*) FROM job_keys WHERE kind = 'learner.diagnose'") == 0
    finally:
        await w.engine.dispose()


async def test_idle_end_boundaries(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.learner.store")
    w = await make_world(pg, tmp_path)
    try:
        sid = await seed_session(w, "anna", [], days_ago=0, end=False)
        newest = await scalar(w, "SELECT max(recorded_at) FROM learner_events WHERE session_id = :s", s=sid)
        assert await store.end_idle(w.engine, w.jobs, now=newest + timedelta(hours=4, seconds=-1)) == 0
        assert await scalar(w, "SELECT count(*) FROM learner_events WHERE kind = 'session_end'") == 0
        assert await store.end_idle(w.engine, w.jobs, now=newest + timedelta(hours=4, seconds=1)) == 1
        assert await scalar(w, "SELECT count(*) FROM learner_events WHERE kind = 'session_end'") == 1
        assert await scalar(w, "SELECT count(*) FROM job_keys WHERE kind = 'learner.diagnose'") == 1
    finally:
        await w.engine.dispose()


async def test_event_after_listing_keeps_the_session_open(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.learner.store")
    w = await make_world(pg, tmp_path)
    try:
        sid = await seed_session(w, "anna", [], days_ago=1, end=False)
        later = await scalar(w, "SELECT now() + interval '1 day'")
        listed = await store.idle_sessions(w.engine, later)  # the listing step of end_idle
        assert (w.users["anna"], sid) in listed
        async with client(w, "anna") as c:
            result = await post(c, answer(str(sid), "k1", 0))
            assert result[0]["status"] == "inserted"
        newest = await scalar(w, "SELECT max(recorded_at) FROM learner_events WHERE session_id = :s", s=sid)
        assert await store.end_listed(w.engine, w.jobs, listed, now=newest + timedelta(hours=1)) == 0
        assert await scalar(w, "SELECT count(*) FROM learner_events WHERE kind = 'session_end'") == 0
    finally:
        await w.engine.dispose()


async def test_no_response_carries_an_answer_key(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        route = await _route(w)
        async with client(w, "anna") as c:
            texts = []
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": route})
            texts.append(r.text)
            opened = await open_lesson(c, w.lessons["anna"])
            texts.append(json.dumps(opened))
            r = await c.post(
                "/api/learner/events", json={"events": [answer(opened["session_id"], "k3", "x")]}
            )
            texts.append(r.text)
            for path in ("state", "diagnoses", "routes"):
                texts.append(
                    (await c.get(f"/api/learner/{path}", params={"course_id": str(w.courses["anna"])})).text
                )
        blob = "\n".join(texts)
        assert "Poisson" not in blob
        assert "0.628" not in blob
        assert "0.0005" not in blob
        assert not re.search(r'"(correct|options|values|tolerance|key|answer)"\s*:', blob)
    finally:
        await w.engine.dispose()
