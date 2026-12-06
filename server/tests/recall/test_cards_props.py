"""SRV-RECALL INV-RECALL-1: a card's state is a function of its own ratings and the course inputs.

@trace INV-RECALL-1
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import LESSON, ZONE, at, card_item, day, empty_registry, graded, need

RATINGS = st.sampled_from(["again", "hard", "good", "easy"])
# (day 0..60, minute of the day, rating); seq follows list order, recorded_at need not be monotonic in seq
STEPS = st.lists(st.tuples(st.integers(0, 60), st.integers(0, 1439), RATINGS), min_size=0, max_size=12)


def _rows(steps: list[tuple[int, int, str]], cell: str = "c1", lesson: uuid.UUID = LESSON, start: int = 1) -> list:
    cards = need("reader.recall.cards")
    return [
        cards.RatingRow(
            seq=start + i, recorded_at=at(d) - timedelta(hours=12) + timedelta(minutes=m), lesson_id=lesson,
            cell_id=cell, rating=r,
        )
        for i, (d, m, r) in enumerate(steps)
    ]


def _build(rows: list, today: int) -> list:
    cards = need("reader.recall.cards")
    items = [graded(card_item("c1", ("con:a",), 0)), graded(card_item("c2", ("con:b",), 1))]
    return cards.build(items, rows, [], set(), set(), empty_registry(), 90, day(today), ZONE)


def _state(card: object) -> tuple:
    return tuple(getattr(card, f) for f in ("ratings", "lapses", "last_rated_at", "stability", "difficulty", "due_day"))


@settings(max_examples=150, deadline=None)
@given(STEPS, STEPS, st.integers(0, 90))
def test_card_depends_only_on_its_own_ratings(mine: list, other: list, today: int) -> None:
    cards = need("reader.recall.cards")
    alone = _build(_rows(mine), today)
    # another card's ratings interleaved (higher seq), and another learner's lesson ids are not passed at all
    mixed = _build(_rows(mine) + _rows(other, cell="c2", start=1000), today)
    assert _state(alone[0]) == _state(mixed[0])
    assert [_state(c) for c in _build(_rows(mine), today)] == [_state(c) for c in alone]  # deterministic
    card = alone[0]
    if mine:
        last_day = _rows(mine)[-1].recorded_at.astimezone(ZONE).date()
        assert card.due_day is not None and card.due_day > last_day
    else:
        assert card.due_day is None and not cards.is_due(card, day(today))
