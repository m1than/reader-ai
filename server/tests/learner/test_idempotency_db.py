"""SRV-LEARNER idempotency of posts, ends and diagnosis (INV-LEARNER-2). [db, Hypothesis, bounded examples]

@trace INV-LEARNER-2
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from .conftest import (
    CORRECT,
    WRONG,
    Pg,
    answer,
    client,
    fresh_learner,
    make_world,
    need,
    post,
    rows,
    seed_session,
)

pytestmark = pytest.mark.anyio
PLAN = st.lists(st.tuples(st.sampled_from(["k1", "k2", "k3"]), st.booleans()), min_size=1, max_size=8)
RETRIES = st.lists(st.integers(0, 7), max_size=6)


def _examples() -> list[tuple[list[tuple[str, bool]], list[int], int]]:
    found: list[tuple[list[tuple[str, bool]], list[int], int]] = []

    @settings(max_examples=5, deadline=None, suppress_health_check=list(HealthCheck), database=None)
    @given(PLAN, RETRIES, st.integers(1, 3))
    def collect(plan: list[tuple[str, bool]], retries: list[int], ends: int) -> None:
        found.append((plan, retries, ends))

    collect()
    return found


async def _snapshot(w: Any, owner: uuid.UUID) -> tuple[Any, ...]:
    events = [
        (r["id"], r["kind"], r["item_id"], r["outcome"], r["attempt"], r["served_as"])
        for r in await rows(w, "SELECT * FROM learner_events WHERE owner_id = :o ORDER BY seq", o=owner)
    ]
    diagnoses = sorted(
        (r["id"], tuple(r["events"]))
        for r in await rows(w, "SELECT * FROM diagnoses WHERE owner_id = :o", o=owner)
    )
    routes = sorted(
        (r["id"], str(r["items"]))
        for r in await rows(w, "SELECT * FROM learner_routes WHERE owner_id = :o", o=owner)
    )
    ends = await rows(
        w, "SELECT count(*) AS n FROM learner_events WHERE owner_id = :o AND kind = 'session_end'", o=owner
    )
    return events, diagnoses, routes, ends[0]["n"]


async def _deliver(
    w: Any, handle: str, session: str, events: list[dict[str, Any]], retries: list[int], ends: int
) -> None:
    store = need("reader.learner.store")
    jobs = need("reader.learner.jobs")
    async with client(w, handle) as c:
        for i, event in enumerate(events):
            await post(c, event)
            for r in retries:
                if r == i:
                    await post(c, *events[: i + 1])  # a retried batch: every earlier event again
        for n in range(ends):
            if n % 2:
                await store.end_idle(w.engine, w.jobs, now=await _later(w))
            else:
                await c.post(f"/api/learner/sessions/{session}/end")
    for _ in range(ends):
        async with w.engine.begin() as conn:
            await jobs.diagnose(conn, w.blobs, w.users[handle], uuid.UUID(session))


async def _later(w: Any) -> Any:
    from .conftest import scalar

    return await scalar(w, "SELECT now() + interval '1 day'")


async def test_retries_and_repeated_ends_equal_one_clean_delivery(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        for plan, retries, ends in _examples():
            session = str(uuid.uuid4())
            events = [answer(session, item, (CORRECT if good else WRONG)[item]) for item, good in plan]
            shapes = []
            for mode in ("clean", "noisy"):
                handle = await fresh_learner(w, mode)
                await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
                await _open(w, handle, session)  # event and session ids are per learner, so both reuse them
                await _deliver(
                    w,
                    handle,
                    session,
                    events,
                    [] if mode == "clean" else retries,
                    1 if mode == "clean" else ends,
                )
                shapes.append(await _normalised(w, handle))
            assert shapes[0] == shapes[1]
    finally:
        await w.engine.dispose()


async def _open(w: Any, handle: str, session: str) -> None:
    async with client(w, handle) as c:
        r = await c.post(
            "/api/learner/sessions", json={"session_id": session, "lesson_id": str(w.lessons[handle])}
        )
        assert r.status_code == 201, r.text


async def _normalised(w: Any, handle: str) -> Any:
    """The learner's rows without their learner-specific ids (seeded, serve and session_end rows)."""
    events, diagnoses, routes, ends = await _snapshot(w, w.users[handle])
    shape = [(k, item, outcome, attempt, served_as) for _, k, item, outcome, attempt, served_as in events]
    return shape, len(diagnoses), len(routes), ends
