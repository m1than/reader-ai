"""SRV-LEARNER session roles and versions (diagram_revision FR-LEARNER-3, FR-LEARNER-25) and the hidden key
pairs and edges (FR-LEARNER-24) over Postgres. [api]

@trace FR-LEARNER-3 FR-LEARNER-24 FR-LEARNER-25
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    Pg,
    answer,
    client,
    diagram_learner,
    diagram_notebook,
    fresh_learner,
    make_world,
    new_id,
    open_lesson,
    rows,
    run_diagnose,
    seed_session,
    shown,
    write,
)

pytestmark = pytest.mark.anyio


def _jsonb(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _two_diagrams() -> bytes:
    """diagram_notebook with dia:fork on con:catch-up-probability, and a second diagram dia:plain (no concept)
    shown by f01-tradeoff: the revision shows two diagrams."""
    doc = json.loads(diagram_notebook())
    diagrams = doc["metadata"]["reader"]["diagrams"]
    next(d for d in diagrams if d["id"] == "dia:fork")["concept"] = "con:catch-up-probability"
    diagrams.append(
        {
            "id": "dia:plain",
            "nodes": [{"id": "p", "label": "P"}, {"id": "q", "label": "Q"}],
            "edges": [
                {"id": "pq", "from": "p", "to": "q", "rel": "produces", "cite": "spn:" + "0" * 64 + ":p4:0-1"}
            ],
        }
    )
    cells = {c["id"]: c for c in doc["cells"]}
    cells["f01-tradeoff"]["metadata"]["reader"]["diagram"] = "dia:plain"
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


async def _two_learner(w: Any, prefix: str = "t") -> str:
    handle = await fresh_learner(w, prefix)
    w.shas[handle] = await write(w, handle, w.lessons[handle], _two_diagrams())
    return handle


async def _start(w: Any, handle: str, session: str) -> dict[str, Any]:
    found = await rows(
        w,
        "SELECT rules_version, registry_version, diagram_roles FROM learner_events"
        " WHERE owner_id = :o AND session_id = :s AND kind = 'session_start'",
        o=w.users[handle],
        s=uuid.UUID(session),
    )
    assert len(found) == 1
    return dict(found[0])


async def test_open_stores_the_roles_and_versions_and_a_retry_returns_them(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        sid = new_id()
        async with client(w, handle) as c:
            r = await c.post(
                "/api/learner/sessions", json={"session_id": sid, "lesson_id": str(w.lessons[handle])}
            )
            assert r.status_code == 201, r.text
            body = r.json()
            assert body["diagram_roles"] == {"dia:fork": "worked"}  # dia:graph is shown by no cell
            assert body["rules_version"] == 2
            stored = await _start(w, handle, sid)
            assert _jsonb(stored["diagram_roles"]) == body["diagram_roles"]
            assert (stored["rules_version"], stored["registry_version"]) == (2, body["registry_version"])
            count = await rows(
                w, "SELECT count(*) AS n FROM learner_events WHERE owner_id = :o", o=w.users[handle]
            )
            retry = await c.post(
                "/api/learner/sessions", json={"session_id": sid, "lesson_id": str(w.lessons[handle])}
            )
            assert retry.status_code == 200
            assert retry.json() == body
            again = await rows(
                w, "SELECT count(*) AS n FROM learner_events WHERE owner_id = :o", o=w.users[handle]
            )
            assert again == count
    finally:
        await w.engine.dispose()


async def test_a_retry_returns_the_persisted_registry_version(pg: Pg, tmp_path: Path) -> None:
    from reader.kb import store as kb

    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        sid = new_id()
        async with client(w, handle) as c:
            opened = await c.post(
                "/api/learner/sessions", json={"session_id": sid, "lesson_id": str(w.lessons[handle])}
            )
            assert opened.status_code == 201, opened.text
            before = opened.json()["registry_version"]
            async with w.engine.begin() as conn:
                batch = await kb.propose(
                    conn,
                    w.users[handle],
                    lesson_id=None,
                    concepts=[("con:new-one", "New one")],
                    aliases=[],
                    edges=[],
                )
                await kb.decide(conn, w.users[handle], batch, approve=True)
            async with w.engine.connect() as conn:
                current = (await kb.load(conn, w.users[handle])).version
            assert current != before  # the content owner's registry moved on
            retry = await c.post(
                "/api/learner/sessions", json={"session_id": sid, "lesson_id": str(w.lessons[handle])}
            )
            assert retry.status_code == 200
            assert retry.json()["registry_version"] == before
            assert retry.json()["diagram_roles"] == {"dia:fork": "worked"}
    finally:
        await w.engine.dispose()


async def test_a_session_started_before_learner_0002_opens_with_nulls(pg: Pg, tmp_path: Path) -> None:
    """A session_start written before the migration has NULL in the new columns; it is not synthesized."""
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        session = await seed_session(w, handle, [("q2", "correct")], end=False)
        async with client(w, handle) as c:
            r = await c.post(
                "/api/learner/sessions",
                json={"session_id": str(session), "lesson_id": str(w.lessons[handle])},
            )
        assert r.status_code == 200, r.text
        body = r.json()
        assert (body["diagram_roles"], body["rules_version"], body["registry_version"]) == (None, None, None)
    finally:
        await w.engine.dispose()


async def test_a_review_session_stores_an_empty_map(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        session = await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await run_diagnose(w, handle, session)
        found = await rows(
            w, "SELECT id FROM learner_routes WHERE owner_id = :o AND action = 'review'", o=w.users[handle]
        )
        async with client(w, handle) as c:
            r = await c.post(
                "/api/learner/sessions", json={"session_id": new_id(), "route_id": found[0]["id"]}
            )
        assert r.status_code == 201, r.text
        assert r.json()["diagram_roles"] == {}
        assert isinstance(r.json()["rules_version"], int)
    finally:
        await w.engine.dispose()


async def test_roles_follow_the_concept_state_disputes_and_a_pretest(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        # a gap on the diagram's concept gives draw; the diagram without a concept gives worked
        handle = await _two_learner(w)
        session = await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await run_diagnose(w, handle, session)
        statement = (await rows(w, "SELECT id FROM diagnoses WHERE owner_id = :o", o=w.users[handle]))[0][
            "id"
        ]
        async with client(w, handle) as c:
            first = await open_lesson(c, w.lessons[handle])
            assert first["diagram_roles"] == {"dia:fork": "draw", "dia:plain": "worked"}
            (posted,) = (
                await c.post(
                    "/api/learner/events",
                    json={
                        "events": [
                            {
                                "id": new_id(),
                                "kind": "dispute",
                                "session_id": first["session_id"],
                                "statement_id": statement,
                                "reason": "the gap is wrong",
                            }
                        ]
                    },
                )
            ).json()["results"]
            assert posted["status"] == "inserted"
            ended = await c.post(f"/api/learner/sessions/{first['session_id']}/end")
            assert ended.status_code == 200
            nxt = await open_lesson(c, w.lessons[handle])
        assert nxt["diagram_roles"] == {"dia:fork": "worked", "dia:plain": "worked"}  # a dispute suspends

        # only a pretest answer: learning, so completion (the blank edge is present)
        pre = await _two_learner(w, "p")
        await seed_session(w, pre, [("q2", "correct")], end=False)
        async with client(w, pre) as c:
            reopened = await open_lesson(c, w.lessons[pre])
        assert reopened["diagram_roles"] == {"dia:fork": "completion", "dia:plain": "worked"}
    finally:
        await w.engine.dispose()


async def test_no_response_holds_a_key_pair_or_a_hidden_edge(pg: Pg, tmp_path: Path) -> None:
    """FR-LEARNER-24: the graph key (x,y), (y,x), (y,z) and dia:fork's hidden edges never leave the server."""
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        hidden = {("x", "y"), ("y", "x"), ("y", "z"), ("a", "b"), ("b", "c"), ("a", "c"), ("c", "a")}

        def pairs(value: Any, found: set[tuple[str, str]]) -> set[tuple[str, str]]:
            if isinstance(value, list):
                if len(value) == 2 and all(isinstance(v, str) for v in value):
                    found.add((value[0], value[1]))
                for item in value:
                    pairs(item, found)
            elif isinstance(value, dict):
                for item in value.values():
                    pairs(item, found)
            return found

        async with client(w, handle) as c:
            opened = await c.post(
                "/api/learner/sessions", json={"session_id": new_id(), "lesson_id": str(w.lessons[handle])}
            )
            sid = opened.json()["session_id"]
            posted = await c.post(
                "/api/learner/events",
                json={
                    "events": [
                        answer(sid, "g1", [["x", "y"]], cell_id="f01-check"),
                        shown(sid, "f01-explain", "dia:fork"),
                    ]
                },
            )
            params = {"course_id": str(w.courses[handle])}
            responses = [opened, posted] + [
                await c.get(f"/api/learner/{p}", params=params) for p in ("state", "diagnoses", "routes")
            ]
        for response in responses:
            assert response.status_code < 300, response.text
            assert not pairs(response.json(), set()) & hidden
    finally:
        await w.engine.dispose()
