"""SRV-LEARNER idempotency of diagram events (diagram_revision INV-LEARNER-2): a retry with another body keeps
the first row, and after export and import into another owner a replay still finds the one row.
[db, Hypothesis]

@trace INV-LEARNER-2
"""

from __future__ import annotations

import secrets
import uuid
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import text

from .conftest import (
    INSERT_LEARNER,
    Pg,
    client,
    diagram_learner,
    drawn,
    execute,
    make_world,
    need,
    open_lesson,
    post,
    rows,
    run_diagnose,
    scalar,
    seed_session,
    shown,
)

pytestmark = pytest.mark.anyio
PAIRS = [[["a", "b"], ["c", "a"]], [["a", "b"]], [["b", "c"], ["c", "a"], ["a", "b"]]]
CLIENTS = [{"revisions": 1}, {"revisions": 2}, {"started_at": "2026-12-05T10:00:00Z"}]


def _jsonb(value: Any) -> Any:
    import json

    return json.loads(value) if isinstance(value, str) else value


async def _adopt(w: Any, prefix: str) -> tuple[str, uuid.UUID]:
    """A learner of the database that the test signs in as (client(w, handle))."""
    handle = prefix + secrets.token_hex(3)
    async with w.engine.begin() as conn:
        uid: uuid.UUID = (
            await conn.execute(text(INSERT_LEARNER), {"h": handle, "b": secrets.token_bytes(64)})
        ).scalar_one()
    w.users[handle] = uid
    return handle, uid


def _examples() -> list[list[int]]:
    found: list[list[int]] = []

    @settings(max_examples=3, deadline=None, suppress_health_check=list(HealthCheck), database=None)
    @given(st.lists(st.integers(0, 2), min_size=1, max_size=3))
    def collect(variants: list[int]) -> None:
        found.append(variants)

    collect()
    return found


async def test_retries_with_other_bodies_keep_the_first_shown_row(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        for variants in _examples():
            handle = await diagram_learner(w)
            async with client(w, handle) as c:
                sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
                first = await post(c, shown(sid, "f01-explain", "dia:fork", client=CLIENTS[0]))
                for variant in variants:
                    again = await post(c, shown(sid, "f01-explain", "dia:fork", client=CLIENTS[variant]))
                    assert again == [{"id": first[0]["id"], "status": "duplicate"}]
            stored = await rows(
                w,
                "SELECT id, detail FROM learner_events WHERE owner_id = :o AND kind = 'diagram_shown'"
                " AND session_id = :s",
                o=w.users[handle],
                s=uuid.UUID(sid),
            )
            assert len(stored) == 1
            assert str(stored[0]["id"]) == first[0]["id"]
            assert _jsonb(stored[0]["detail"]) == {"client": CLIENTS[0]}
    finally:
        await w.engine.dispose()


async def test_a_drawn_retry_with_other_pairs_keeps_the_first_row(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w, fork_concept="con:catch-up-probability")
        session = await seed_session(w, handle, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await run_diagnose(w, handle, session)  # a gap on the diagram's concept: role draw
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            first = await post(c, drawn(sid, "f01-explain", "dia:fork", PAIRS[0]))
            for pairs in PAIRS[1:]:
                assert await post(c, drawn(sid, "f01-explain", "dia:fork", pairs)) == [
                    {"id": first[0]["id"], "status": "duplicate"}
                ]
        stored = await rows(
            w,
            "SELECT detail FROM learner_events WHERE owner_id = :o AND kind = 'diagram_drawn'",
            o=w.users[handle],
        )
        assert len(stored) == 1
        assert _jsonb(stored[0]["detail"])["pairs"] == [["a", "b"], ["c", "a"]]
    finally:
        await w.engine.dispose()


async def test_a_replay_after_import_to_another_owner_finds_the_imported_row(pg: Pg, tmp_path: Path) -> None:
    export = need("reader.learner.export")
    w = await make_world(pg, tmp_path)
    try:
        source = await diagram_learner(w)
        async with client(w, source) as c:
            sid = (await open_lesson(c, w.lessons[source]))["session_id"]
            (posted,) = await post(c, shown(sid, "f01-explain", "dia:fork", client=CLIENTS[0]))
        imported_id = uuid.UUID(posted["id"])
        async with w.engine.connect() as conn:
            data = await export.events_jsonl(conn, w.users[source])
        target, uid = await _adopt(w, "dup")
        async with w.engine.begin() as conn:
            await export.import_events(conn, uid, data)
        before = await rows(
            w, "SELECT id, detail FROM learner_events WHERE owner_id = :o AND kind = 'diagram_shown'", o=uid
        )
        async with client(w, target) as c:
            (replayed,) = await post(c, shown(sid, "f01-explain", "dia:fork", client=CLIENTS[1]))
        # another owner: the derived id differs, the tuple finds the imported row
        assert replayed == {"id": str(imported_id), "status": "duplicate"}
        after = await rows(
            w, "SELECT id, detail FROM learner_events WHERE owner_id = :o AND kind = 'diagram_shown'", o=uid
        )
        assert after == before
        assert _jsonb(after[0]["detail"]) == {"client": CLIENTS[0]}
        with pytest.raises(Exception, match=r"unique|duplicate"):
            await execute(
                w,
                "INSERT INTO learner_events (id, owner_id, kind, session_id, course_id, lesson_id,"
                " revision_sha256, cell_id, diagram_id, diagram_role, rules_version, registry_version)"
                " VALUES (:i, :o, 'diagram_shown', :s, :c, :l, :r, 'f01-explain', 'dia:fork', 'draw', 2, 0)",
                i=uuid.uuid4(),
                o=uid,
                s=uuid.UUID(sid),
                c=w.courses[source],
                l=w.lessons[source],
                r=w.shas[source],
            )
        assert (
            await scalar(
                w, "SELECT count(*) FROM learner_events WHERE owner_id = :o AND kind = 'diagram_shown'", o=uid
            )
            == 1
        )
    finally:
        await w.engine.dispose()
