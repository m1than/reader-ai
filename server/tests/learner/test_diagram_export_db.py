"""SRV-LEARNER export and import with the diagram columns (diagram_revision FR-LEARNER-17, INV-LEARNER-3).
[db, Hypothesis]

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
from sqlalchemy import text

from .conftest import (
    CORRECT,
    INSERT_LEARNER,
    WRONG,
    Pg,
    answer,
    client,
    diagram_learner,
    make_world,
    need,
    open_lesson,
    post,
    rows,
    shown,
)

pytestmark = pytest.mark.anyio
DIAGRAM_KEYS = ("diagram_id", "diagram_role", "diagram_roles", "rules_version", "registry_version")
DIAGRAM_KINDS = ("diagram_shown", "diagram_drawn")
GOOD = [["x", "y"], ["y", "x"], ["y", "z"]]
BAD = [["x", "y"], ["z", "x"]]
COLUMNS = (
    "id, recorded_at, kind, session_id, course_id, lesson_id, revision_sha256, session_kind, serve_id,"
    " cell_id, item_id, cell_kind, answer_type, concepts, outcome, attempt, served_as, statement_id,"
    " route_id, detail, diagram_id, diagram_role, diagram_roles, rules_version, registry_version"
)


async def _new_learner(w: Any) -> uuid.UUID:
    handle = "dimp" + secrets.token_hex(3)
    async with w.engine.begin() as conn:
        uid: uuid.UUID = (
            await conn.execute(text(INSERT_LEARNER), {"h": handle, "b": secrets.token_bytes(64)})
        ).scalar_one()
    return uid


async def _export(w: Any, owner: uuid.UUID) -> bytes:
    export = need("reader.learner.export")
    async with w.engine.connect() as conn:
        return await export.events_jsonl(conn, owner)


async def _log(w: Any, owner: uuid.UUID) -> list[dict[str, Any]]:
    sql = f"SELECT {COLUMNS} FROM learner_events WHERE owner_id = :o ORDER BY seq"  # noqa: S608 - fixed columns
    return [dict(r) for r in await rows(w, sql, o=owner)]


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


async def _diagram_session(w: Any, handle: str) -> None:
    async with client(w, handle) as c:
        sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
        await post(c, shown(sid, "f01-explain", "dia:fork"))
        await post(c, answer(sid, "g1", GOOD, cell_id="f01-check"))


async def test_export_keeps_the_five_columns_and_import_restores_them(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        source = await diagram_learner(w)
        await _diagram_session(w, source)
        data = await _export(w, w.users[source])
        lines = [json.loads(line) for line in data.decode("utf-8").splitlines()]
        assert all(set(DIAGRAM_KEYS) <= set(line) for line in lines)  # null where unset
        start = next(line for line in lines if line["kind"] == "session_start")
        assert start["diagram_roles"] == {"dia:fork": "worked"}
        assert start["rules_version"] == 2
        shown_line = next(line for line in lines if line["kind"] == "diagram_shown")
        assert (shown_line["diagram_id"], shown_line["diagram_role"]) == ("dia:fork", "worked")
        graded = next(line for line in lines if line["kind"] == "answer")
        assert (graded["answer_type"], graded["diagram_id"]) == ("graph", None)
        target = await _new_learner(w)
        async with w.engine.begin() as conn:
            await need("reader.learner.export").import_events(conn, target, data)
        assert await _log(w, target) == await _log(w, w.users[source])  # every column but seq and owner
        assert await _state(w, target) == await _state(w, w.users[source])
        assert await _served(w, target) == await _served(w, w.users[source])
        assert await _export(w, target) == data
    finally:
        await w.engine.dispose()


async def test_import_of_lines_without_the_new_keys_restores_nulls(pg: Pg, tmp_path: Path) -> None:
    """An export written before learner_0002: no diagram kinds, no graph answers, no five keys."""
    export = need("reader.learner.export")
    w = await make_world(pg, tmp_path)
    try:
        source = await diagram_learner(w)
        await _diagram_session(w, source)
        lines = [
            json.loads(line) for line in (await _export(w, w.users[source])).decode("utf-8").splitlines()
        ]
        old = [
            {k: v for k, v in line.items() if k not in DIAGRAM_KEYS}
            for line in lines
            if line["kind"] not in DIAGRAM_KINDS and line.get("answer_type") != "graph"
        ]
        data = "".join(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n" for line in old).encode(
            "utf-8"
        )
        target = await _new_learner(w)
        async with w.engine.begin() as conn:
            await export.import_events(conn, target, data)
        restored = await rows(
            w,
            "SELECT diagram_id, diagram_role, diagram_roles, rules_version, registry_version"
            " FROM learner_events WHERE owner_id = :o",
            o=target,
        )
        assert restored
        assert all(all(v is None for v in r.values()) for r in restored)
    finally:
        await w.engine.dispose()


ACTIONS = st.lists(
    st.tuples(st.sampled_from(["shown", "graph", "graph_skip", "answer", "new_session"]), st.booleans()),
    min_size=1,
    max_size=8,
)


def _examples() -> list[list[tuple[str, bool]]]:
    found: list[list[tuple[str, bool]]] = []

    @settings(max_examples=4, deadline=None, suppress_health_check=list(HealthCheck), database=None)
    @given(ACTIONS)
    def collect(actions: list[tuple[str, bool]]) -> None:
        found.append(actions)

    collect()
    return found


async def test_every_prefix_with_diagram_rows_and_graph_answers_round_trips(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        for actions in _examples():
            source = await diagram_learner(w, "s")
            learner = await _new_learner(w)
            async with client(w, source) as c:
                sid = (await open_lesson(c, w.lessons[source]))["session_id"]
                for item, good in actions:
                    if item == "new_session":
                        sid = (await open_lesson(c, w.lessons[source]))["session_id"]
                    elif item == "shown":
                        await post(c, shown(sid, "f01-explain", "dia:fork"))
                    elif item == "graph":
                        await post(c, answer(sid, "g1", GOOD if good else BAD, cell_id="f01-check"))
                    elif item == "graph_skip":
                        await post(c, answer(sid, "g1", [], cell_id="f01-check"))
                    else:
                        await post(c, answer(sid, "k2", (CORRECT if good else WRONG)["k2"]))
            data = await _export(w, w.users[source])
            export = need("reader.learner.export")
            async with w.engine.begin() as conn:
                await export.import_events(conn, learner, data)
            for upto in range(len(data.splitlines()) + 1):
                assert await _state(w, learner, upto) == await _state(w, w.users[source], upto)
            assert await _served(w, learner) == await _served(w, w.users[source])
    finally:
        await w.engine.dispose()
