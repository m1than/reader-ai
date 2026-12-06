"""Item pools and the session schedule (SRV-LEARNER FR-LEARNER-4, FR-LEARNER-23; ADR-0043 Decision 3): due
re-checks first (cap, order, reserved mastered slots), then dispute items, then a review route's items."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Final

from reader.kb.registry import Registry
from reader.learner.rules import Rules
from reader.learner.state import CardDue, State, canonical, due_date
from reader.lessons.store import GradedItem

MACHINE_GRADED: Final = frozenset({"choice", "number", "exact"})  # SRV-LESSON's machine-graded answer types
ItemKey = tuple[uuid.UUID, str, str]


def key_of(g: GradedItem) -> ItemKey:
    return (g.lesson_id, g.item.cell_id, g.item.item_id)


def _eligible(g: GradedItem, purpose: str) -> bool:
    machine = g.item.cell_kind == "check" and g.item.answer_type in MACHINE_GRADED
    return machine or (purpose == "review" and g.item.cell_kind == "recall")


def pool(
    course_items: Sequence[GradedItem],
    answered: Mapping[ItemKey, int],
    registry: Registry,
    concept: str,
    purpose: str,
) -> list[GradedItem]:
    """FR-LEARNER-23: the concept's items of the course in pool order for `recheck` or `review`."""
    items = [
        g
        for g in course_items
        if _eligible(g, purpose) and any(canonical(registry, c) == concept for c in g.item.concepts)
    ]

    def order(g: GradedItem) -> tuple[int, int, int, int, int]:
        tie = (g.ordinal, g.item.cell_index, g.item.item_index)
        seq = answered.get(key_of(g))
        if purpose == "recheck":
            return (0, seq, *tie) if seq is not None else (1, 0, *tie)
        return (0, 0, *tie) if seq is None else (1, seq, *tie)

    return sorted(items, key=order)


def schedule(
    state: State,
    rules: Rules,
    registry: Registry,
    course_items: Sequence[GradedItem],
    answered: Mapping[ItemKey, int],
    day: date,
    route_items: Sequence[GradedItem] | None = None,
    minutes_per_day: int | None = None,
    card_due: CardDue | None = None,
) -> list[tuple[GradedItem, str]]:
    """The ordered (item, served_as) list a session opened on `day` serves (FR-LEARNER-4 a, b, c)."""
    recheck = rules.recheck
    due: list[tuple[int, date, str, GradedItem]] = []
    for concept, cs in state.concepts.items():
        if cs.state not in recheck.order or cs.disputed is not None:
            continue
        when = due_date(concept, cs, rules, card_due)
        if when is None or when > day:
            continue
        items = pool(course_items, answered, registry, concept, "recheck")
        if items:
            due.append((recheck.order.index(cs.state), when, concept, items[0]))
    due.sort(key=lambda d: (d[0], d[1], d[2]))
    mastered = [d for d in due if state.concepts[d[2]].state == "mastered"][: recheck.reserved_mastered_slots]
    rest = [d for d in due if d not in mastered][: recheck.cap - len(mastered)]
    plan: list[tuple[GradedItem, str]] = [(d[3], "recheck") for d in due if d in mastered or d in rest]
    taken = {key_of(g) for g, _ in plan}
    for concept in sorted(state.concepts):
        cs = state.concepts[concept]
        if cs.disputed is None:
            continue
        last = cs.last_counted_day
        if last is not None and day < last + timedelta(days=recheck.min_days):
            continue
        items = pool(course_items, answered, registry, concept, "recheck")
        if items and key_of(items[0]) not in taken:
            plan.append((items[0], "dispute"))
            taken.add(key_of(items[0]))
    if route_items is not None:
        limit = len(route_items)
        if minutes_per_day is not None:
            limit = max(1, minutes_per_day // rules.review.minutes_per_item - len(plan))
        for g in route_items:
            if limit <= 0:
                break
            if key_of(g) not in taken:
                plan.append((g, "review"))
                taken.add(key_of(g))
                limit -= 1
    return plan
