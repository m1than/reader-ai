"""SRV-LEARNER diagram events (diagram_revision FR-LEARNER-26) and graph answers (FR-LEARNER-6), over
Postgres. [api]

@trace FR-LEARNER-5 FR-LEARNER-6 FR-LEARNER-26
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    Pg,
    answer,
    client,
    diagram_learner,
    drawn,
    execute,
    make_world,
    need,
    new_id,
    open_lesson,
    post,
    rows,
    run_diagnose,
    seed_session,
    shown,
)

pytestmark = pytest.mark.anyio


def _jsonb(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


async def _row(w: Any, handle: str, event_id: uuid.UUID) -> Any:
    found = await rows(
        w, "SELECT * FROM learner_events WHERE owner_id = :o AND id = :i", o=w.users[handle], i=event_id
    )
    assert len(found) == 1, event_id
    return found[0]


async def _derived(w: Any, handle: str, session: str, diagram: str, kind: str = "diagram_shown") -> uuid.UUID:
    ids = need("reader.learner.ids")
    return uuid.uuid5(ids.NAMESPACE, f"{kind}:{w.users[handle]}:{session}:{diagram}")


def _codes(results: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    return [(r["status"], r.get("code")) for r in results]


async def test_shown_takes_the_derived_id_and_a_repeat_is_a_duplicate(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            derived = await _derived(w, handle, sid, "dia:fork")
            (first,) = await post(c, shown(sid, "f01-explain", "dia:fork"))
            assert first == {"id": str(derived), "status": "inserted"}
            (again,) = await post(
                c, shown(sid, "f01-explain", "dia:fork", client={"started_at": "2026-12-05T10:00:00Z"})
            )
            assert again == {"id": str(derived), "status": "duplicate"}
        row = await _row(w, handle, derived)
        start = (
            await rows(
                w,
                "SELECT rules_version, registry_version, diagram_roles FROM learner_events"
                " WHERE owner_id = :o AND session_id = :s AND kind = 'session_start'",
                o=w.users[handle],
                s=uuid.UUID(sid),
            )
        )[0]
        assert (row["kind"], row["diagram_id"], row["cell_id"], row["cell_kind"]) == (
            "diagram_shown",
            "dia:fork",
            "f01-explain",
            None,
        )
        assert row["diagram_role"] == _jsonb(start["diagram_roles"])["dia:fork"] == "worked"
        assert (row["rules_version"], row["registry_version"]) == (2, start["registry_version"])
        assert (row["concepts"], row["course_id"], row["lesson_id"]) == (
            ["con:longest-chain"],
            w.courses[handle],
            w.lessons[handle],
        )
        assert row["revision_sha256"] == w.shas[handle]
        assert _jsonb(row["detail"]) == {}  # the retry with another body kept the first row
    finally:
        await w.engine.dispose()


async def test_a_review_session_refuses_diagram_events(pg: Pg, tmp_path: Path) -> None:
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
            sid = r.json()["session_id"]
            results = await post(
                c,
                shown(sid, "f01-explain", "dia:fork"),
                drawn(sid, "f01-explain", "dia:fork", [["a", "b"]]),
            )
        assert _codes(results) == [("refused", "event_invalid")] * 2
        # FR-LEARNER-26: a refused diagram event still reports the id it would have had
        assert [r["id"] for r in results] == [
            str(await _derived(w, handle, sid, "dia:fork")),
            str(await _derived(w, handle, sid, "dia:fork", "diagram_drawn")),
        ]
    finally:
        await w.engine.dispose()


async def test_unknown_cell_or_diagram_is_item_unknown_and_a_deleted_lesson_is_lesson_unknown(
    pg: Pg, tmp_path: Path
) -> None:
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            results = await post(
                c,
                shown(sid, "f01-check", "dia:fork"),  # the cell shows no diagram
                shown(sid, "f01-explain", "dia:graph"),  # a graph item's diagram is shown by no cell
                shown(sid, "f01-explain", "dia:nope"),
            )
            assert _codes(results) == [("refused", "item_unknown")] * 3
            assert [r["id"] for r in results] == [
                str(await _derived(w, handle, sid, diagram))
                for diagram in ("dia:fork", "dia:graph", "dia:nope")
            ]
            await execute(w, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=w.lessons[handle])
            (gone,) = await post(c, shown(sid, "f01-explain", "dia:fork"))
        assert _codes([gone]) == [("refused", "lesson_unknown")]
        assert gone["id"] == str(await _derived(w, handle, sid, "dia:fork"))
    finally:
        await w.engine.dispose()


async def test_drawn_needs_the_draw_or_completion_role_and_valid_pairs(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        worked = await diagram_learner(w)
        async with client(w, worked) as c:
            sid = (await open_lesson(c, w.lessons[worked]))["session_id"]
            (refused,) = await post(c, drawn(sid, "f01-explain", "dia:fork", [["a", "b"]]))
        assert _codes([refused]) == [("refused", "event_invalid")]  # role worked: nothing to draw
        assert refused["id"] == str(await _derived(w, worked, sid, "dia:fork", "diagram_drawn"))

        gap = await diagram_learner(w, "g", fork_concept="con:catch-up-probability")
        session = await seed_session(w, gap, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await run_diagnose(w, gap, session)  # a gap on the diagram's concept: role draw
        async with client(w, gap) as c:
            sid = (await open_lesson(c, w.lessons[gap]))["session_id"]
            derived = await _derived(w, gap, sid, "dia:fork", "diagram_drawn")
            bad = await post(
                c,
                drawn(sid, "f01-explain", "dia:fork", [["a", "zz"]]),
                drawn(sid, "f01-explain", "dia:fork", [["a", "a"]]),
            )
            assert _codes(bad) == [("refused", "event_invalid")] * 2
            assert [r["id"] for r in bad] == [
                str(await _derived(w, gap, sid, "dia:fork", "diagram_drawn"))
            ] * 2
            (ok,) = await post(c, drawn(sid, "f01-explain", "dia:fork", [["a", "b"], ["c", "a"], ["a", "b"]]))
        assert ok == {"id": str(derived), "status": "inserted"}
        row = await _row(w, gap, derived)
        assert (row["kind"], row["diagram_role"], row["cell_id"]) == ("diagram_drawn", "draw", "f01-explain")
        detail = _jsonb(row["detail"])
        assert detail["pairs"] == [["a", "b"], ["c", "a"]]  # deduplicated and sorted
        # hidden: a->b (causes), b->c (flows_to), a-c (contrasts); drawn a->b and c->a: b->c is missing
        assert (detail["missing"], detail["reversed"], detail["extra"]) == (1, 0, 0)
    finally:
        await w.engine.dispose()


async def test_graph_answers_are_graded_from_the_stored_key(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            (wrong,) = await post(c, answer(sid, "g1", [["x", "y"], ["y", "x"]], cell_id="f01-check"))
            assert (wrong["status"], wrong["outcome"], wrong["attempt"], wrong["served_as"]) == (
                "inserted",
                "wrong",
                1,
                "in_lesson",
            )
            (right,) = await post(
                c, answer(sid, "g1", [["y", "z"], ["x", "y"], ["y", "x"]], cell_id="f01-check")
            )
            assert (right["outcome"], right["attempt"]) == ("correct", 2)
            (skip,) = await post(c, answer(sid, "g1", [], cell_id="f01-check"))
            assert skip["outcome"] == "skipped"
            assert "attempt" not in skip
            refused = await post(
                c,
                answer(sid, "g1", [["x", "nope"]], cell_id="f01-check"),
                answer(sid, "g1", [["y", "y"]], cell_id="f01-check"),
            )
            assert _codes(refused) == [("refused", "event_invalid")] * 2
        graded = await rows(
            w,
            "SELECT outcome, attempt, answer_type, detail FROM learner_events"
            " WHERE owner_id = :o AND kind = 'answer' AND item_id = 'g1' ORDER BY seq",
            o=w.users[handle],
        )
        assert [r["outcome"] for r in graded] == [
            "wrong",
            "correct",
            "skipped",
        ]  # refused pairs wrote nothing
        assert [r["attempt"] for r in graded] == [1, 2, None]
        assert {r["answer_type"] for r in graded} == {"graph"}
        first = _jsonb(graded[0]["detail"])
        assert first["response"] == [["x", "y"], ["y", "x"]]
        assert (first["missing"], first["reversed"], first["extra"]) == (1, 0, 0)
        skipped = _jsonb(graded[2]["detail"])
        assert (skipped["response"], skipped["missing"], skipped["reversed"], skipped["extra"]) == (
            [],
            3,
            0,
            0,
        )
    finally:
        await w.engine.dispose()


async def test_a_diagram_event_counts_as_activity_in_the_idle_sweep(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        rules = need("reader.learner.rules").load()
        store = need("reader.learner.store")
        handle = await diagram_learner(w)
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            (posted,) = await post(c, shown(sid, "f01-explain", "dia:fork"))
        row = await _row(w, handle, uuid.UUID(posted["id"]))
        window = timedelta(hours=rules.idle_end_hours)
        recorded = row["recorded_at"]
        at_window = [s for _, s in await store.idle_sessions(w.engine, recorded + window, rules)]
        after_window = [
            s
            for _, s in await store.idle_sessions(
                w.engine, recorded + window * 1 + timedelta(minutes=1), rules
            )
        ]
        assert uuid.UUID(sid) not in at_window  # the shown event is the last activity
        assert uuid.UUID(sid) in after_window
    finally:
        await w.engine.dispose()


async def test_the_largest_drawn_and_graph_details_fit_the_detail_bound(pg: Pg, tmp_path: Path) -> None:
    """Three nodes allow six ordered pairs, so six is the largest response these diagrams take: its stored
    detail is canonical JSON under contract.DETAIL_BYTES, with every pair kept."""
    contract = need("reader.learner.contract")
    w = await make_world(pg, tmp_path)
    try:
        gap = await diagram_learner(w, "m", fork_concept="con:catch-up-probability")
        session = await seed_session(w, gap, [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
        await run_diagnose(w, gap, session)
        fork_pairs = [[a, b] for a in "abc" for b in "abc" if a != b]
        graph_pairs = [[a, b] for a in "xyz" for b in "xyz" if a != b]
        async with client(w, gap) as c:
            sid = (await open_lesson(c, w.lessons[gap]))["session_id"]
            (shown_drawn,) = await post(c, drawn(sid, "f01-explain", "dia:fork", fork_pairs))
            (graded,) = await post(c, answer(sid, "g1", graph_pairs, cell_id="f01-check"))
        drawn_row = await _row(w, gap, uuid.UUID(shown_drawn["id"]))
        graph_row = (
            await rows(
                w,
                "SELECT detail FROM learner_events WHERE owner_id = :o AND kind = 'answer'"
                " AND item_id = 'g1'",
                o=w.users[gap],
            )
        )[0]
        for detail in (_jsonb(drawn_row["detail"]), _jsonb(graph_row["detail"])):
            size = len(json.dumps(detail, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())
            assert size <= contract.DETAIL_BYTES
        assert len(_jsonb(drawn_row["detail"])["pairs"]) == 6
        assert len(_jsonb(graph_row["detail"])["response"]) == 6
        assert graded["outcome"] == "wrong"
    finally:
        await w.engine.dispose()
