"""SRV-LEARNER export and import of the log (FR-LEARNER-17, INV-LEARNER-3). [db, Hypothesis]

@trace FR-LEARNER-17 INV-LEARNER-3
"""

from __future__ import annotations

import json
import secrets
import uuid
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from .conftest import (
    CORRECT,
    INSERT_LEARNER,
    WRONG,
    Pg,
    answer,
    client,
    make_world,
    need,
    new_id,
    open_lesson,
    post,
    rows,
    run_diagnose,
    seed_session,
)

pytestmark = pytest.mark.anyio


async def _new_learner(w: Any) -> uuid.UUID:
    from sqlalchemy import text

    handle = "imp" + secrets.token_hex(3)
    async with w.engine.begin() as conn:
        uid: uuid.UUID = (
            await conn.execute(
                text(INSERT_LEARNER),
                {"h": handle, "b": secrets.token_bytes(64)},
            )
        ).scalar_one()
    return uid


async def _state(w: Any, owner: uuid.UUID, upto: int | None = None) -> Any:
    store = need("reader.learner.store")
    state = need("reader.learner.state")
    rules = need("reader.learner.rules").load()
    async with w.engine.connect() as conn:
        log = await store.load_rows(conn, owner)
    if upto is not None:
        log = log[:upto]
    return state.replay(log, rules, need("reader.kb.registry").view([])).concepts


async def _served(w: Any, owner: uuid.UUID) -> list[Any]:
    return [
        (r["kind"], r["item_id"], r["served_as"])
        for r in await rows(
            w,
            "SELECT kind, item_id, served_as FROM learner_events WHERE owner_id = :o"
            " AND kind IN ('serve', 'answer', 'recall_rating') ORDER BY seq",
            o=owner,
        )
    ]


async def test_round_trip_byte_stability_and_refusal(pg: Pg, tmp_path: Path) -> None:
    export = need("reader.learner.export")
    w = await make_world(pg, tmp_path)
    try:
        s = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        await run_diagnose(w, "anna", s)
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            await post(
                c,
                answer(opened["session_id"], "k2", 0.628, client={"started_at": "2026-12-05T10:00:00Z"}),
                answer(opened["session_id"], "k1", None),
            )
        async with w.engine.connect() as conn:
            data = await export.events_jsonl(conn, w.users["anna"])
            again = await export.events_jsonl(conn, w.users["anna"])
            md = await export.diagnoses_md(conn, w.users["anna"])
        assert data == again
        assert data.endswith(b"\n")
        lines = data.decode("utf-8").splitlines()
        first = json.loads(lines[0])
        assert list(first) == sorted(first)
        assert "owner_id" not in first
        assert "seq" not in first
        assert first["kind"] == "session_start"
        assert b"\\u" not in data
        target = await _new_learner(w)
        async with w.engine.begin() as conn:
            await export.import_events(conn, target, data)
        assert await _state(w, target) == await _state(w, w.users["anna"])
        assert await _served(w, target) == await _served(w, w.users["anna"])
        async with w.engine.connect() as conn:
            assert await export.events_jsonl(conn, target) == data
        store = need("reader.learner.store")
        with pytest.raises(store.LearnerError) as refused:
            async with w.engine.begin() as conn:
                await export.import_events(conn, target, data)
        assert refused.value.code == "not_empty"
        assert md.startswith(b"## ")
        assert b"gap\\.error\\_run" in md
    finally:
        await w.engine.dispose()


async def test_markdown_escapes_a_heading_label(pg: Pg, tmp_path: Path) -> None:
    from reader.kb import store as kb

    export = need("reader.learner.export")
    w = await make_world(pg, tmp_path)
    try:
        async with w.engine.begin() as conn:
            batch = await kb.propose(
                conn,
                w.users["anna"],
                lesson_id=None,
                concepts=[("con:catch-up-probability", "# Not a heading")],
                aliases=[],
                edges=[],
            )
            await kb.decide(conn, w.users["anna"], batch, approve=True)
        s = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        await run_diagnose(w, "anna", s)
        async with w.engine.connect() as conn:
            md = (await export.diagnoses_md(conn, w.users["anna"])).decode("utf-8")
        assert "\\# Not a heading" in md
        assert not any(line.startswith("# ") for line in md.splitlines())
    finally:
        await w.engine.dispose()


ACTIONS = st.lists(
    st.tuples(st.sampled_from(["k1", "k2", "k3", "q2", "skip", "rate", "new_session"]), st.booleans()),
    min_size=1,
    max_size=12,
)


def _examples() -> list[list[tuple[str, bool]]]:
    """Hypothesis-generated action lists (bounded); the database part runs once per example below."""
    found: list[list[tuple[str, bool]]] = []

    @settings(max_examples=6, deadline=None, suppress_health_check=list(HealthCheck), database=None)
    @given(ACTIONS)
    def collect(actions: list[tuple[str, bool]]) -> None:
        found.append(actions)

    collect()
    return found


async def test_every_prefix_round_trips(pg: Pg, tmp_path: Path) -> None:
    export = need("reader.learner.export")
    w = await make_world(pg, tmp_path)
    try:
        for actions in _examples():
            learner = await _new_learner(w)
            await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")], days_ago=2)
            async with client(w, "anna") as c:
                opened = await open_lesson(c, w.lessons["anna"])
                sid = opened["session_id"]
                for item, good in actions:
                    if item == "new_session":
                        sid = (await open_lesson(c, w.lessons["anna"]))["session_id"]
                    elif item == "skip":
                        await post(c, answer(sid, "k1", None))
                    elif item == "rate":
                        await post(
                            c,
                            {
                                "id": new_id(),
                                "kind": "recall_rating",
                                "session_id": sid,
                                "cell_id": "f01-recall",
                                "rating": "good",
                            },
                        )
                    else:
                        cell = "f01-diagnostic" if item == "q2" else "f01-check"
                        await post(c, answer(sid, item, (CORRECT if good else WRONG)[item], cell_id=cell))
            async with w.engine.connect() as conn:
                data = await export.events_jsonl(conn, w.users["anna"])
            async with w.engine.begin() as conn:
                await export.import_events(conn, learner, data)
            total = len(data.splitlines())
            for upto in range(total + 1):
                assert await _state(w, learner, upto) == await _state(w, w.users["anna"], upto)
            assert await _served(w, learner) == await _served(w, w.users["anna"])
    finally:
        await w.engine.dispose()
