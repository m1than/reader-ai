"""SRV-RECALL card reads over the database: cards from ratings posted through SRV-LEARNER (FR-RECALL-1), the course
read with isolation and recall routes (FR-RECALL-4), the hooks (FR-RECALL-8) and card state never stored
(INV-RECALL-2). [db] [api]

@trace FR-RECALL-1 FR-RECALL-4 FR-RECALL-8 INV-RECALL-2
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from learner.conftest import run_diagnose, seed_session

from .conftest import (
    ZONE,
    Pg,
    backdated_rating,
    client,
    execute,
    make_world,
    need,
    new_id,
    notebook_with_cards,
    open_lesson,
    post,
    rate,
    rows,
    scalar,
    write,
)

pytestmark = pytest.mark.anyio
CARD = "f01-recall"


async def _cards(w: Any, handle: str, course: uuid.UUID | None = None, now: Any = None) -> Any:
    store = need("reader.recall.store")
    async with w.engine.connect() as conn:
        return await store.course_cards(conn, w.blobs, w.users[handle], course or w.courses[handle], now=now)


async def _today(w: Any) -> date:
    now = await scalar(w, "SELECT now()")
    return now.astimezone(ZONE).date()


async def test_rating_through_learner_routes_gives_a_card(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        before = await _cards(w, "anna")
        [card] = before.cards
        assert card.cell_id == CARD and card.due_day is None and card.ratings == 0
        assert card.concepts == ("con:catch-up-probability",)
        assert before.retention_percent == 90
        async with client(w, "anna") as c:
            await rate(c, w.lessons["anna"], CARD, "good")
        today = await _today(w)
        [card] = (await _cards(w, "anna")).cards
        assert card.ratings == 1 and card.due_day == today + timedelta(days=2)
        assert card.revision_sha256 == w.shas["anna"]
    finally:
        await w.engine.dispose()


async def test_revision_without_the_cell_drops_the_card_and_a_later_one_restores_it(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        await backdated_rating(w, "anna", CARD, "good", days_ago=3)
        await write(w, "anna", w.lessons["anna"], notebook_with_cards([("other-card", ["con:longest-chain"])], True))
        cells = [c.cell_id for c in (await _cards(w, "anna")).cards]
        assert cells == ["other-card"]
        await write(w, "anna", w.lessons["anna"], notebook_with_cards([("other-card", ["con:longest-chain"])]))
        by_cell = {c.cell_id: c for c in (await _cards(w, "anna")).cards}
        assert by_cell[CARD].ratings == 1 and by_cell[CARD].due_day is not None
        assert by_cell["other-card"].ratings == 0
    finally:
        await w.engine.dispose()


async def test_skipped_or_deleted_lesson_drops_the_card(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        await backdated_rating(w, "anna", CARD, "good", days_ago=3)
        assert len((await _cards(w, "anna")).cards) == 1
        await execute(w, "UPDATE lessons SET skipped_at = now() WHERE id = :l", l=w.lessons["anna"])
        assert (await _cards(w, "anna")).cards == []
        await execute(w, "UPDATE lessons SET skipped_at = NULL, deleted_at = now() WHERE id = :l", l=w.lessons["anna"])
        assert (await _cards(w, "anna")).cards == []
    finally:
        await w.engine.dispose()


async def test_isolation_foreign_and_deleted_course(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        # ivan's rating rows aimed at anna's lesson never reach anna's card
        await execute(
            w,
            "INSERT INTO learner_events (id, owner_id, kind, session_id, course_id, lesson_id, revision_sha256,"
            " cell_id, item_id, cell_kind, concepts, served_as, detail) VALUES (:id, :o, 'recall_rating', :s, :c,"
            " :l, :r, :cell, :cell, 'recall', ARRAY['con:catch-up-probability'], 'in_lesson',"
            " CAST('{\"rating\": \"again\"}' AS jsonb))",
            id=uuid.uuid4(), o=w.users["ivan"], s=uuid.uuid4(), c=w.courses["anna"], l=w.lessons["anna"],
            r=w.shas["anna"], cell=CARD,
        )
        [card] = (await _cards(w, "anna")).cards
        assert card.ratings == 0
        # a foreign course gives no cards to ivan
        assert (await _cards(w, "ivan", w.courses["anna"])).cards == []
        await backdated_rating(w, "anna", CARD, "good", days_ago=1)
        await execute(w, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c", c=w.courses["anna"])
        deleted = await _cards(w, "anna")
        assert deleted.cards == [] and deleted.retention_percent == 90
    finally:
        await w.engine.dispose()


async def _gap_route(w: Any) -> tuple[str, str]:
    """A gap statement on the card's concept yesterday; returns (statement id, recall route id)."""
    session = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")], days_ago=1)
    await run_diagnose(w, "anna", session)
    [route] = await rows(w, "SELECT id, statement_id, offered_from FROM learner_routes WHERE action = 'recall'")
    assert route["offered_from"] == await _today(w)
    return route["statement_id"], route["id"]


async def test_recall_route_pulls_the_rated_card_forward(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        await backdated_rating(w, "anna", CARD, "easy", days_ago=2)  # due 8 days after that rating
        today = await _today(w)
        [card] = (await _cards(w, "anna")).cards
        assert card.due_day == today + timedelta(days=6)
        await _gap_route(w)
        [card] = (await _cards(w, "anna")).cards
        assert card.due_day == today
    finally:
        await w.engine.dispose()


async def test_disputed_route_does_not_pull(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        await backdated_rating(w, "anna", CARD, "easy", days_ago=2)
        today = await _today(w)
        statement, _ = await _gap_route(w)
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            [res] = await post(c, {"id": new_id(), "kind": "dispute", "session_id": opened["session_id"],
                                   "statement_id": statement})
            assert res["status"] == "inserted", res
        [card] = (await _cards(w, "anna")).cards
        assert card.due_day == today + timedelta(days=6)
    finally:
        await w.engine.dispose()


async def test_declined_route_does_not_pull(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        await backdated_rating(w, "anna", CARD, "easy", days_ago=2)
        today = await _today(w)
        _, route = await _gap_route(w)
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            [res] = await post(c, {"id": new_id(), "kind": "decline", "session_id": opened["session_id"],
                                   "route_id": route})
            assert res["status"] == "inserted", res
        [card] = (await _cards(w, "anna")).cards
        assert card.due_day == today + timedelta(days=6)
    finally:
        await w.engine.dispose()


async def test_rating_counts_over_days(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.recall.store")
    w = await make_world(pg, tmp_path)
    try:
        for rating, days_ago in (("again", 3), ("good", 3), ("again", 1), ("easy", 0)):
            await backdated_rating(w, "anna", CARD, rating, days_ago=days_ago)
        today = await _today(w)
        async with w.engine.connect() as conn:
            total = await store.rating_counts(conn, w.users["anna"], w.courses["anna"], today - timedelta(days=3), today)
            last = await store.rating_counts(conn, w.users["anna"], w.courses["anna"], today - timedelta(days=1), today)
            none = await store.rating_counts(conn, w.users["ivan"], w.courses["anna"], today - timedelta(days=9), today)
        assert (total.total, total.again) == (4, 2)
        assert (last.total, last.again) == (2, 1)
        assert (none.total, none.again) == (0, 0)
    finally:
        await w.engine.dispose()


async def test_cards_csv_is_stable_and_lists_only_rated_own_cards(pg: Pg, tmp_path: Path) -> None:
    export = need("reader.recall.export")
    w = await make_world(pg, tmp_path)
    try:
        await backdated_rating(w, "anna", CARD, "good", days_ago=2)
        await backdated_rating(w, "ivan", CARD, "easy", days_ago=2)
        async with w.engine.connect() as conn:
            a = await export.cards_csv(conn, w.blobs, w.users["anna"])
            b = await export.cards_csv(conn, w.blobs, w.users["anna"])
        assert a == b
        lines = a.decode("utf-8").split("\n")
        assert lines[0] == (
            "course_id,lesson_id,cell_id,concepts,ratings,lapses,last_rated_at,due,stability,difficulty,"
            "retention_percent"
        )
        assert lines[-1] == "" and len(lines) == 3
        assert lines[1].startswith(f"{w.courses['anna']},{w.lessons['anna']},{CARD},con:catch-up-probability,1,0,")
        assert lines[1].endswith(",90")
    finally:
        await w.engine.dispose()


async def test_delete_recall_data_removes_only_that_learner(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.recall.store")
    w = await make_world(pg, tmp_path)
    try:
        for handle in ("anna", "ivan"):
            await execute(
                w, "INSERT INTO recall_settings (owner_id, course_id, retention_percent) VALUES (:o, :c, 80)",
                o=w.users[handle], c=w.courses[handle],
            )
        async with w.engine.begin() as conn:
            await store.delete_recall_data(conn, w.users["anna"])
        left = await rows(w, "SELECT owner_id FROM recall_settings")
        assert [r["owner_id"] for r in left] == [w.users["ivan"]]
    finally:
        await w.engine.dispose()


async def _content_snapshot(w: Any) -> tuple[Any, dict[str, str]]:
    revisions = await rows(w, "SELECT * FROM lesson_revisions ORDER BY lesson_id, sha256")
    blobs = {str(p.relative_to(w.blobs)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(w.blobs.rglob("*")) if p.is_file()}
    return [dict(r) for r in revisions], blobs


async def test_card_state_is_never_stored(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        before = await _content_snapshot(w)
        tables_before = await scalar(w, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
        async with client(w, "anna") as c:
            await rate(c, w.lessons["anna"], CARD, "good")
            await rate(c, w.lessons["anna"], CARD, "again")
            for path in ("due", "next", "cards", "settings"):
                r = await c.get(f"/api/recall/{path}", params={"course_id": str(w.courses["anna"])})
                assert r.status_code == 200, (path, r.text)
        assert await _content_snapshot(w) == before
        assert await scalar(w, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'") == tables_before
        assert await scalar(w, "SELECT count(*) FROM recall_settings") == 0
        detail = await rows(w, "SELECT detail FROM learner_events WHERE kind = 'recall_rating'")
        assert [json.loads(json.dumps(d["detail"]))["rating"] for d in detail] == ["good", "again"]
    finally:
        await w.engine.dispose()
