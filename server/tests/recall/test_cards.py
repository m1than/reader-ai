"""SRV-RECALL pure card building: cards from items and ratings (FR-RECALL-1), due days in the zone with the route
pull (FR-RECALL-3, VEC-RECALL-2), and concept_due (FR-RECALL-8).

@trace FR-RECALL-1 FR-RECALL-3 FR-RECALL-8 VEC-RECALL-2
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from .conftest import (
    LESSON,
    ZONE,
    at,
    build_case,
    card_item,
    day,
    empty_registry,
    fixture,
    graded,
    need,
    rating_rows,
    route_rows,
)

CASES = fixture("cards.yaml")["cases"]


def test_vector_zone() -> None:
    assert fixture("cards.yaml")["zone"] == "Asia/Dubai"


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_vector_cards(case: dict) -> None:
    cards = need("reader.recall.cards")
    expect = case["expect"]
    for t in expect.get("due_on", []):
        card = build_case(case, t)
        assert card.due_day == day(expect["due_day"]), (case["id"], t)
        assert cards.is_due(card, day(t)), (case["id"], t)
    for t in expect.get("not_due_on", []):
        card = build_case(case, t)
        assert not cards.is_due(card, day(t)), (case["id"], t)
    if expect.get("due_day", "absent") is None:
        assert build_case(case, 0).due_day is None


def _build(items: list, ratings: list, today: int = 0, **kw: object) -> list:
    cards = need("reader.recall.cards")
    routes, declined = route_rows(kw.pop("routes", []))  # type: ignore[arg-type]
    return cards.build(
        items,
        ratings,
        routes,
        declined,
        set(kw.pop("disputed", ())),  # type: ignore[call-overload]
        kw.pop("registry", empty_registry()),
        kw.pop("retention", 90),
        day(today),
        kw.pop("zone", ZONE),
    )


def test_unrated_card_is_new_and_never_due() -> None:
    cards = need("reader.recall.cards")
    [card] = _build([graded(card_item())], [], today=100)
    assert card.due_day is None and card.ratings == 0
    assert not cards.is_due(card, day(100))


def test_ratings_of_a_missing_cell_give_no_card_and_other_cells_do_not_touch() -> None:
    items = [graded(card_item("c1", ("con:a",), 0)), graded(card_item("c2", ("con:b", "con:c"), 1))]
    ratings = rating_rows([{"day": 0, "at": "12:00", "rating": "easy"}], cell="c2")
    ratings += rating_rows([{"day": 0, "at": "12:00", "rating": "good"}], cell="gone")
    other_lesson = rating_rows([{"day": 0, "at": "12:00", "rating": "good"}], lesson=uuid.UUID(int=7), cell="c1")
    built = _build(items, ratings + other_lesson, today=1)
    by_cell = {c.cell_id: c for c in built}
    assert set(by_cell) == {"c1", "c2"}
    assert by_cell["c1"].ratings == 0 and by_cell["c1"].due_day is None
    assert by_cell["c2"].ratings == 1 and by_cell["c2"].due_day == day(8)
    assert by_cell["c2"].concepts == ("con:b", "con:c")
    assert by_cell["c2"].lesson_id == LESSON


def test_lapses_count_again_after_the_first_rating() -> None:
    specs = [
        {"day": 0, "at": "12:00", "rating": "again"},
        {"day": 1, "at": "12:00", "rating": "good"},
        {"day": 3, "at": "12:00", "rating": "again"},
        {"day": 4, "at": "12:00", "rating": "again"},
    ]
    [card] = _build([graded(card_item())], rating_rows(specs), today=5)
    assert card.ratings == 4 and card.lapses == 2
    assert card.last_rated_at == at(4)


def test_local_midnight_decides_the_day() -> None:
    # 23:59 local on day 0 and 00:01 local on day 1 share one UTC date.
    assert at(0, "23:59").date() == at(1, "00:01").date()
    [late] = _build([graded(card_item())], rating_rows([{"day": 0, "at": "23:59", "rating": "good"}]), today=0)
    [early] = _build([graded(card_item())], rating_rows([{"day": 1, "at": "00:01", "rating": "good"}]), today=1)
    assert late.due_day == day(2) and early.due_day == day(3)


def test_floor_after_a_daylight_saving_fall_back() -> None:
    cards = need("reader.recall.cards")
    ny = ZoneInfo("America/New_York")
    # 2026-11-01 00:30 EDT + 24 h = 2026-11-01 23:30 EST: py-fsrs's due instant is on the same local date.
    rated = datetime.combine(date(2026, 11, 1), time(0, 30), tzinfo=ny).astimezone(UTC)
    row = cards.RatingRow(seq=1, recorded_at=rated, lesson_id=LESSON, cell_id="c1", rating="again")
    [card] = cards.build([graded(card_item())], [row], [], set(), set(), empty_registry(), 90, date(2026, 11, 1), ny)
    assert card.due_day == date(2026, 11, 2)
    assert not cards.is_due(card, date(2026, 11, 1))


def test_alias_merged_concept_matches_its_route_both_ways() -> None:
    registry = need("reader.kb.registry")
    reg = registry.view([registry.Batch(1, (("con:a", "A"), ("con:b", "B")), (("con:b", "con:a"),), ())])
    good = rating_rows([{"day": 0, "at": "12:00", "rating": "good"}])
    # the card names the alias, the route the canonical id
    [card] = _build([graded(card_item("c1", ("con:b",)))], good, today=1,
                    routes=[{"concept": "con:a", "offered_from": 1}], registry=reg)
    assert card.due_day == day(1)
    # the card names the canonical id, the route the alias (written before the merge)
    [card] = _build([graded(card_item("c1", ("con:a",)))], good, today=1,
                    routes=[{"concept": "con:b", "offered_from": 1}], registry=reg)
    assert card.due_day == day(1)


def test_disputed_concept_suspends_its_route() -> None:
    easy = rating_rows([{"day": 0, "at": "12:00", "rating": "easy"}])
    [card] = _build([graded(card_item())], easy, today=1, routes=[{"concept": "con:a", "offered_from": 1}],
                    disputed={"con:a"})
    assert card.due_day == day(8)


def test_concept_due_takes_the_earliest_due_day_and_skips_new_cards() -> None:
    cards = need("reader.recall.cards")
    items = [
        graded(card_item("c1", ("con:a",), 0)),
        graded(card_item("c2", ("con:a", "con:b"), 1)),
        graded(card_item("c3", ("con:c",), 2)),
    ]
    ratings = rating_rows([{"day": 0, "at": "12:00", "rating": "easy"}], cell="c1")
    ratings += [r.__class__(seq=10, recorded_at=r.recorded_at, lesson_id=r.lesson_id, cell_id="c2", rating=r.rating)
                for r in rating_rows([{"day": 0, "at": "12:00", "rating": "again"}])]
    built = _build(items, ratings, today=0)
    due = cards.concept_due(built, empty_registry())
    assert due == {"con:a": day(1), "con:b": day(1)}


def test_due_order_is_due_day_then_ordinal_then_cell_index() -> None:
    cards = need("reader.recall.cards")
    l2 = uuid.UUID(int=2)
    items = [
        graded(card_item("a", ("con:a",), 3), LESSON, 1),
        graded(card_item("b", ("con:a",), 1), LESSON, 1),
        graded(card_item("c", ("con:a",), 0), l2, 2),
    ]
    rows = []
    for seq, (lesson, cell, rating) in enumerate([(l2, "c", "again"), (LESSON, "a", "again"), (LESSON, "b", "again")]):
        rows.append(cards.RatingRow(seq=seq + 1, recorded_at=at(0), lesson_id=lesson, cell_id=cell, rating=rating))
    built = _build(items, rows, today=5)
    assert [c.cell_id for c in cards.due(built, day(5))] == ["b", "a", "c"]
