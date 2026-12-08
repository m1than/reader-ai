"""SRV-RECALL review reads (FR-RECALL-6) and per-learner isolation (INV-RECALL-3). [api]

@trace FR-RECALL-6 INV-RECALL-3
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    ZONE,
    Pg,
    add_lesson_to,
    backdated_rating,
    client,
    make_world,
    need,
    notebook_with_cards,
    rate,
    scalar,
    write,
)

pytestmark = pytest.mark.anyio
CARD = "f01-recall"


async def _today(w: Any) -> date:
    return (await scalar(w, "SELECT now()")).astimezone(ZONE).date()


async def _get(c: Any, path: str, course: Any) -> dict[str, Any]:
    r = await c.get(f"/api/recall/{path}", params={"course_id": str(course)})
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


async def test_due_card_then_a_review_reschedules_it(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        course, lesson = w.courses["anna"], w.lessons["anna"]
        await backdated_rating(w, "anna", CARD, "good", days_ago=2)  # due day = today
        today = await _today(w)
        async with client(w, "anna") as c:
            due = await _get(c, "due", course)
            assert due["day"] == today.isoformat() and due["retention_percent"] == 90
            assert due["due_count"] == 1 and due["reviewed_today"] == 0
            [card] = due["cards"]
            assert set(card) == {"lesson_id", "revision_sha256", "cell_id", "concepts", "due", "last_rated_at",
                                 "ratings", "lapses", "stability", "difficulty"}
            assert (card["lesson_id"], card["cell_id"], card["due"]) == (str(lesson), CARD, today.isoformat())
            assert card["concepts"] == ["con:catch-up-probability"] and card["ratings"] == 1
            assert card["last_rated_at"].endswith("+00:00") or card["last_rated_at"][-6] in "+-"
            nxt = await _get(c, "next", course)
            assert nxt["card"] == card and nxt["due_count"] == 1 and nxt["reviewed_today"] == 0

            await rate(c, lesson, CARD, "good")
            await rate(c, lesson, CARD, "hard")  # a second rating of the same card today counts once

            due = await _get(c, "due", course)
            assert due["due_count"] == 0 and due["cards"] == [] and due["reviewed_today"] == 1
            nxt = await _get(c, "next", course)
            assert nxt["card"] is None and nxt["reviewed_today"] == 1
            cards = await _get(c, "cards", course)
            assert cards["rated_count"] == 1 and cards["new_count"] == 0
            [card] = cards["cards"]
            assert date.fromisoformat(card["due"]) > today and card["ratings"] == 3
    finally:
        await w.engine.dispose()


async def test_order_cap_and_new_count(pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = await make_world(pg, tmp_path)
    try:
        course, l1 = w.courses["anna"], w.lessons["anna"]
        w.shas["anna"] = await write(w, "anna", l1, notebook_with_cards([("z-card", ["con:longest-chain"]),
                                                                        ("new-card", ["con:longest-chain"])]))
        l2 = await add_lesson_to(w, "anna", 2, notebook_with_cards([], drop_default=False))
        # due days: lesson 2's card and lesson 1's z-card today (again, 1 day ago), f01-recall yesterday
        await backdated_rating(w, "anna", CARD, "again", days_ago=2)
        await backdated_rating(w, "anna", "z-card", "again", days_ago=1)
        await backdated_rating(w, "anna", CARD, "again", days_ago=1, lesson=l2)
        today = await _today(w)
        async with client(w, "anna") as c:
            due = await _get(c, "due", course)
            got = [(x["lesson_id"], x["cell_id"], x["due"]) for x in due["cards"]]
            assert got == [
                (str(l1), CARD, (today - timedelta(days=1)).isoformat()),
                (str(l1), "z-card", today.isoformat()),
                (str(l2), CARD, today.isoformat()),
            ]
            cards = await _get(c, "cards", course)
            assert cards["rated_count"] == 3 and cards["new_count"] == 1
            monkeypatch.setattr(need("reader.recall.cards"), "LIST_MAX", 1)
            due = await _get(c, "due", course)
            assert len(due["cards"]) == 1 and due["due_count"] == 3
            cards = await _get(c, "cards", course)
            assert len(cards["cards"]) == 1 and cards["rated_count"] == 3
    finally:
        await w.engine.dispose()


async def test_other_learners_and_the_owner_see_nothing(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        course = w.courses["anna"]
        await backdated_rating(w, "anna", CARD, "good", days_ago=2)
        # ivan (the instance owner) has rating rows on the same lesson and cell ids in his own log
        await backdated_rating(w, "ivan", CARD, "again", days_ago=5, lesson=w.lessons["anna"])
        async with client(w, "ivan") as c:
            for path in ("due", "next", "cards"):
                body = await _get(c, path, course)
                assert body.get("cards", []) == [] and body.get("card") is None
                assert body.get("due_count", 0) == 0 and body.get("reviewed_today", 0) == 0
                assert body.get("rated_count", 0) == 0
            r = await c.get("/api/recall/due", params={"course_id": "x"})
            assert r.status_code == 400 and r.json()["error"] == "course_invalid"
        async with client(w, "anna") as c:
            [card] = (await _get(c, "cards", course))["cards"]
            assert card["ratings"] == 1 and card["lapses"] == 0
    finally:
        await w.engine.dispose()
