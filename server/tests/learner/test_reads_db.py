"""SRV-LEARNER reads, decline and deletion. [api] [db]

@trace FR-LEARNER-15 FR-LEARNER-16 FR-LEARNER-18
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    WRONG,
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


async def _gap(w: Any, handle: str = "anna") -> None:
    s = await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")])
    await run_diagnose(w, handle, s)


async def test_reads_and_their_fields(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        await _gap(w)
        course = str(w.courses["anna"])
        async with client(w, "anna") as c:
            state = (await c.get("/api/learner/state", params={"course_id": course})).json()
            assert (state["rules_version"], state["registry_version"]) == (1, 0)
            by = {x["concept"]: x for x in state["concepts"]}
            assert list(by) == ["con:catch-up-probability", "con:longest-chain"]
            assert by["con:catch-up-probability"] == {
                "concept": "con:catch-up-probability",
                "label": "con:catch-up-probability",
                "state": "gap",
                "streak": 0,
                "error_run": 0,
                "disputed": False,
                "recheck_due": (
                    await scalar(w, "SELECT (now() AT TIME ZONE 'Asia/Dubai')::date")
                ).isoformat(),
            }
            assert (by["con:longest-chain"]["state"], by["con:longest-chain"]["recheck_due"]) == ("new", None)
            diagnoses = (await c.get("/api/learner/diagnoses", params={"course_id": course})).json()[
                "diagnoses"
            ]
            stored = (await rows(w, "SELECT * FROM diagnoses"))[0]
            assert diagnoses == [
                {
                    "id": stored["id"],
                    "rule": "gap.error_run",
                    "concept": stored["concept"],
                    "text": stored["text"],
                    "events": [str(e) for e in stored["events"]],
                    "created_at": stored["created_at"].isoformat(),
                    "disputed": False,
                }
            ]
            routes = (await c.get("/api/learner/routes", params={"course_id": course})).json()["routes"]
            review = (await rows(w, "SELECT * FROM learner_routes WHERE action = 'review'"))[0]
            assert routes == [
                {
                    "id": review["id"],
                    "action": "review",
                    "concepts": review["concepts"],
                    "items": review["items"],
                    "minutes": review["minutes"],
                    "optional": review["optional"],
                    "statement_id": review["statement_id"],
                    "offered_from": review["offered_from"].isoformat(),
                }
            ]
            for path in ("state", "diagnoses", "routes"):
                for bad in ({}, {"course_id": "x"}):
                    r = await c.get(f"/api/learner/{path}", params=bad)
                    assert (r.status_code, r.json()) == (400, {"error": "course_invalid"})
            # the route becomes done once a review session answered every served route item
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": review["id"]})
            body = r.json()
            events = []
            for s in body["served"]:
                if s["item_id"] == "f01-recall":
                    events.append(
                        {
                            "id": new_id(),
                            "kind": "recall_rating",
                            "session_id": body["session_id"],
                            "cell_id": "f01-recall",
                            "rating": "good",
                        }
                    )
                else:
                    events.append(answer(body["session_id"], s["item_id"], WRONG[s["item_id"]]))
            await post(c, *events[:-1])
            assert (
                len((await c.get("/api/learner/routes", params={"course_id": course})).json()["routes"]) == 1
            )
            await post(c, events[-1])
            assert (await c.get("/api/learner/routes", params={"course_id": course})).json()["routes"] == []
        for other in ("ivan",):  # the instance owner reads nothing of anna's
            async with client(w, other) as c:
                assert (await c.get("/api/learner/diagnoses", params={"course_id": course})).json() == {
                    "diagnoses": []
                }
                assert (await c.get("/api/learner/routes", params={"course_id": course})).json() == {
                    "routes": []
                }
                state = (await c.get("/api/learner/state", params={"course_id": course})).json()
                assert state["concepts"] == []
    finally:
        await w.engine.dispose()


async def test_decline_hides_and_refuses_and_changes_no_state(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path, extra_users=("bob",))
    try:
        await _gap(w)
        await _gap(w, "bob")
        route = (
            await rows(
                w,
                "SELECT id FROM learner_routes WHERE action = 'review' AND owner_id = :o",
                o=w.users["anna"],
            )
        )[0]["id"]
        bob_route = (
            await rows(
                w, "SELECT id FROM learner_routes WHERE action = 'review' AND owner_id = :o", o=w.users["bob"]
            )
        )[0]["id"]
        course = str(w.courses["anna"])
        async with client(w, "anna") as c:
            before = (await c.get("/api/learner/state", params={"course_id": course})).json()
            opened = await open_lesson(c, w.lessons["anna"])
            res = await post(
                c,
                {
                    "id": new_id(),
                    "kind": "decline",
                    "session_id": opened["session_id"],
                    "route_id": bob_route,
                },
                {"id": new_id(), "kind": "decline", "session_id": opened["session_id"], "route_id": route},
            )
            assert [(x["status"], x.get("code")) for x in res] == [
                ("refused", "route_unknown"),
                ("inserted", None),
            ]
            assert (await c.get("/api/learner/routes", params={"course_id": course})).json() == {"routes": []}
            r = await c.post("/api/learner/sessions", json={"session_id": new_id(), "route_id": route})
            assert r.status_code == 404
            after = (await c.get("/api/learner/state", params={"course_id": course})).json()
            assert after == before
    finally:
        await w.engine.dispose()


async def test_deletion(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    need("reader.learner.store")
    w = await make_world(pg, tmp_path, extra_users=("bob",))
    try:
        await _gap(w)
        await _gap(w, "bob")
        s = await seed_session(w, "anna", [("k1", "correct")])
        async with w.engine.begin() as conn:
            await w.jobs.insert_key(
                conn, "learner.diagnose", {"owner_id": str(w.users["anna"]), "session_id": str(s)}
            )
        bob_before = [
            await scalar(w, f"SELECT count(*) FROM {t} WHERE owner_id = :o", o=w.users["bob"])  # noqa: S608
            for t in ("learner_events", "diagnoses", "learner_routes")
        ]
        # outside the function a DELETE raises
        with pytest.raises(Exception, match="append-only"):
            await execute(w, "DELETE FROM learner_events WHERE owner_id = :o", o=w.users["anna"])
        async with client(w, "anna") as c:
            r = await c.request("DELETE", "/api/learner/data", json={"confirm": "bob"})
            assert (r.status_code, r.json()) == (400, {"error": "confirm_mismatch"})
            assert (
                await scalar(w, "SELECT count(*) FROM learner_events WHERE owner_id = :o", o=w.users["anna"])
                > 0
            )
            r = await c.request("DELETE", "/api/learner/data", json={"confirm": "anna"})
            assert r.status_code == 204
        for t in ("learner_events", "diagnoses", "learner_routes"):
            assert await scalar(w, f"SELECT count(*) FROM {t} WHERE owner_id = :o", o=w.users["anna"]) == 0  # noqa: S608
        assert (
            await scalar(
                w,
                "SELECT count(*) FROM job_keys WHERE kind = 'learner.diagnose' AND args->>'owner_id' = :o",
                o=str(w.users["anna"]),
            )
            == 0
        )
        assert [
            await scalar(w, f"SELECT count(*) FROM {t} WHERE owner_id = :o", o=w.users["bob"])  # noqa: S608
            for t in ("learner_events", "diagnoses", "learner_routes")
        ] == bob_before
        assert bob_before[0] > 0
    finally:
        await w.engine.dispose()


async def test_diagnose_racing_the_delete_writes_nothing(pg: Pg, tmp_path: Path) -> None:
    import asyncio

    store = need("reader.learner.store")
    jobs = need("reader.learner.jobs")
    w = await make_world(pg, tmp_path)
    try:
        s = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        async with w.engine.connect() as holder, holder.begin():
            await store.lock(holder, w.users["anna"])  # the delete's transaction holds the learner lock
            await store.delete_learner_data(holder, w.users["anna"])

            async def run() -> Any:
                async with w.engine.begin() as conn:
                    return await jobs.diagnose(conn, w.blobs, w.users["anna"], s)

            task = asyncio.create_task(run())
            await asyncio.sleep(0.5)
            assert not task.done()  # it waits on the learner lock
        counts = await task
        assert (counts.statements, counts.routes) == (0, 0)
        assert await scalar(w, "SELECT count(*) FROM diagnoses") == 0
    finally:
        await w.engine.dispose()


async def test_stale_session_cannot_delete(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    try:
        await _gap(w)
        async with client(w, "anna") as c:
            await execute(w, "UPDATE sessions SET created_at = created_at - interval '1 day'")
            r = await c.request("DELETE", "/api/learner/data", json={"confirm": "anna"})
            assert r.status_code == 401
        assert await scalar(w, "SELECT count(*) FROM learner_events") > 0
    finally:
        await w.engine.dispose()
