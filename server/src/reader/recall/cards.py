"""SRV-RECALL pure card building: cards from recall items and ratings (FR-RECALL-1), due days in the zone
with the recall-route pull (FR-RECALL-3), the review order (FR-RECALL-6) and concept_due (FR-RECALL-8)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from reader.kb.registry import Registry, resolve
from reader.lessons.store import GradedItem
from reader.recall import fsrs as spacing

LIST_MAX: Final = 200  # bounds.list_max
DEFAULT_RETENTION: Final = 90  # bounds.retention_default_percent (ADR-0010)
RETENTION_MIN: Final = 70  # bounds.retention_min_percent
RETENTION_MAX: Final = 97  # bounds.retention_max_percent
ONE_DAY: Final = timedelta(days=1)


@dataclass(frozen=True)
class RatingRow:
    seq: int
    recorded_at: datetime
    lesson_id: uuid.UUID
    cell_id: str
    rating: str


@dataclass(frozen=True)
class RouteRow:
    id: str
    concepts: tuple[str, ...]
    offered_from: date


@dataclass(frozen=True)
class CardState:
    lesson_id: uuid.UUID
    revision_sha256: str
    cell_id: str
    concepts: tuple[str, ...]
    ordinal: int
    cell_index: int
    ratings: int
    lapses: int
    last_rated_at: datetime | None
    stability: float | None
    difficulty: float | None
    due_day: date | None


def canonical(registry: Registry, concept: str) -> str:
    return resolve(registry, concept) or concept


def day_of(moment: datetime, zone: ZoneInfo) -> date:
    return moment.astimezone(zone).date()


def build(
    items: Sequence[GradedItem],
    ratings: Iterable[RatingRow],
    routes: Iterable[RouteRow],
    declined: set[str],
    disputed: set[str],
    registry: Registry,
    retention_percent: int,
    today: date,
    zone: ZoneInfo,
) -> list[CardState]:
    """Every card of the items (recall items), in item order; a card without a known rating is new (no due
    day)."""
    by_card: dict[tuple[uuid.UUID, str], list[RatingRow]] = {}
    for row in sorted(ratings, key=lambda r: r.seq):
        if row.rating in spacing.RATINGS:
            by_card.setdefault((row.lesson_id, row.cell_id), []).append(row)
    schedule = spacing.scheduler(retention_percent)
    suspended = {canonical(registry, c) for c in disputed}
    offered = [
        (route.offered_from, {canonical(registry, c) for c in route.concepts} - suspended)
        for route in routes
        if route.id not in declined and route.offered_from <= today
    ]
    cards: list[CardState] = []
    for g in items:
        item = g.item
        if item.cell_kind != "recall":
            continue
        rows = by_card.get((g.lesson_id, item.cell_id), [])
        card = spacing.replay(((r.recorded_at, r.rating) for r in rows), schedule)
        if card is None:
            cards.append(
                CardState(
                    g.lesson_id, g.sha256, item.cell_id, item.concepts, g.ordinal, item.cell_index,
                    0, 0, None, None, None, None,
                )
            )
            continue
        last = day_of(rows[-1].recorded_at, zone)
        due_day = max(day_of(card.due, zone), last + ONE_DAY)
        mine = {canonical(registry, c) for c in item.concepts}
        pulls = [start for start, concepts in offered if concepts & mine and last < start]
        if pulls:
            due_day = min(due_day, min(pulls))
        cards.append(
            CardState(
                lesson_id=g.lesson_id,
                revision_sha256=g.sha256,
                cell_id=item.cell_id,
                concepts=item.concepts,
                ordinal=g.ordinal,
                cell_index=item.cell_index,
                ratings=len(rows),
                lapses=sum(1 for r in rows[1:] if r.rating == "again"),
                last_rated_at=rows[-1].recorded_at,
                stability=card.stability,
                difficulty=card.difficulty,
                due_day=due_day,
            )
        )
    return cards


def is_due(card: CardState, today: date) -> bool:
    return card.due_day is not None and card.due_day <= today


def _order(card: CardState) -> tuple[date, int, int, str]:
    return (card.due_day or date.max, card.ordinal, card.cell_index, str(card.lesson_id))


def rated(cards: Iterable[CardState]) -> list[CardState]:
    """Rated cards by due day, then lesson ordinal, then cell index."""
    return sorted((c for c in cards if c.due_day is not None), key=_order)


def due(cards: Iterable[CardState], today: date) -> list[CardState]:
    return [c for c in rated(cards) if is_due(c, today)]


def concept_due(cards: Iterable[CardState], registry: Registry) -> dict[str, date]:
    """FR-LEARNER-9's `card_due`: the earliest due day per canonical concept among rated cards."""
    earliest: dict[str, date] = {}
    for card in cards:
        if card.due_day is None:
            continue
        for concept in {canonical(registry, c) for c in card.concepts}:
            if concept not in earliest or card.due_day < earliest[concept]:
                earliest[concept] = card.due_day
    return earliest
