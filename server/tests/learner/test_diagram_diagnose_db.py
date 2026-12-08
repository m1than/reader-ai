"""SRV-LEARNER diagnosis identity across a rules deploy (diagram_revision FR-LEARNER-11) and the review
route's guaranteed item and minutes cut (FR-LEARNER-13), over Postgres. [db]

@trace FR-LEARNER-11 FR-LEARNER-13
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    Pg,
    client,
    fresh_learner,
    make_world,
    need,
    new_id,
    open_lesson,
    route_learner,
    rows,
    run_diagnose,
    seed_session,
)
from .test_diagnose_db import _study_plan

pytestmark = pytest.mark.anyio


def _jsonb(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _hash(rule: str, concept: str, events: list[Any], version: int) -> str:
    """FR-LEARNER-11's id formula: sha256 of the canonical JSON of [rule, concept, sorted events, version]."""
    text = json.dumps([rule, concept, sorted(str(e) for e in events), version], separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def _diagnoses(w: Any, handle: str) -> list[Any]:
    return await rows(
        w, "SELECT * FROM diagnoses WHERE owner_id = :o ORDER BY created_at, id", o=w.users[handle]
    )


async def _routes(w: Any, handle: str) -> list[Any]:
    return await rows(
        w, "SELECT * FROM learner_routes WHERE owner_id = :o ORDER BY created_at, id", o=w.users[handle]
    )


async def test_a_rules_deploy_reuses_the_statement_and_its_route(pg: Pg, tmp_path: Path) -> None:
    rules = need("reader.learner.rules").load()
    previous = dataclasses.replace(rules, rules_version=1)
    w = await make_world(pg, tmp_path)
    try:
        handle = await fresh_learner(w)
        session = await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await run_diagnose(w, handle, session, rules=previous)
        (statement,) = await _diagnoses(w, handle)
        assert str(statement["id"]) == _hash(statement["rule"], statement["concept"], statement["events"], 1)
        routes = {r["action"]: r["id"] for r in await _routes(w, handle)}
        assert statement["rules_version"] == 1

        await run_diagnose(w, handle, session)  # rules_version 2, the same transition
        assert await _diagnoses(w, handle) == [statement]
        assert {r["action"]: r["id"] for r in await _routes(w, handle)} == routes
    finally:
        await w.engine.dispose()


async def test_a_rejected_route_stays_rejected_across_a_rules_deploy(pg: Pg, tmp_path: Path) -> None:
    rules = need("reader.learner.rules").load()
    previous = dataclasses.replace(rules, rules_version=1)
    store = need("reader.learner.store")
    w = await make_world(pg, tmp_path)
    try:
        handle = await fresh_learner(w)
        session = await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await run_diagnose(w, handle, session, rules=previous)
        review = next(r for r in await _routes(w, handle) if r["action"] == "review")
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            declined = await c.post(
                "/api/learner/events",
                json={
                    "events": [
                        {"id": new_id(), "kind": "decline", "session_id": sid, "route_id": review["id"]}
                    ]
                },
            )
        assert declined.json()["results"][0]["status"] == "inserted"
        await run_diagnose(w, handle, session)
        assert len(await _routes(w, handle)) == 2  # no replacement route
        async with w.engine.connect() as conn:
            assert await store.offered_routes(conn, w.users[handle]) == []
    finally:
        await w.engine.dispose()


async def test_a_new_transition_records_rules_version_2_and_its_hash(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        handle = await route_learner(w)
        first = await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")], days_ago=2)
        await run_diagnose(w, handle, first)
        second = await seed_session(w, handle, [("c1", "wrong"), ("c2", "wrong")], days_ago=1)
        await run_diagnose(w, handle, second)  # a second gap, on con:second: a new transition
        new = [d for d in await _diagnoses(w, handle) if d["concept"] == "con:second"]
        assert len(new) == 1
        assert new[0]["rules_version"] == 2
        assert str(new[0]["id"]) == _hash(new[0]["rule"], new[0]["concept"], new[0]["events"], 2)
    finally:
        await w.engine.dispose()


@pytest.mark.parametrize(
    ("minutes", "budget", "items", "total", "optional"),
    [
        (None, None, ["c1", "g", "c2"], 5, True),  # no study plan: no cut, the pool's order with c1 first
        (15, None, ["c1", "g", "c2"], 5, True),  # 15 - recheck.cap (5) = 10 minutes left: all fit
        (None, 3, ["c1", "c2"], 2, False),  # a free day of 3 minutes: the graph item (3) does not fit
    ],
)
async def test_the_review_route_leads_with_the_guaranteed_item_and_cuts_by_minutes(
    pg: Pg,
    tmp_path: Path,
    minutes: int | None,
    budget: int | None,
    items: list[str],
    total: int,
    optional: bool,
) -> None:
    """FR-LEARNER-13 over the pool [c1, g, c2] of con:second (a graph item g between two checks)."""
    w = await make_world(pg, tmp_path)
    try:
        handle = await route_learner(w)
        if minutes is not None:
            await _study_plan(w, handle, minutes)
        session = await seed_session(w, handle, [("c1", "wrong"), ("c2", "wrong")], days_ago=1)
        jobs = need("reader.learner.jobs")
        async with w.engine.begin() as conn:
            await jobs.diagnose(
                conn,
                w.blobs,
                w.users[handle],
                session,
                **({} if budget is None else {"day_budget": lambda course, day: budget}),
            )
        (route,) = [r for r in await _routes(w, handle) if r["action"] == "review"]
        assert [i["item_id"] for i in _jsonb(route["items"])] == items
        assert (route["minutes"], route["optional"]) == (total, optional)
    finally:
        await w.engine.dispose()
