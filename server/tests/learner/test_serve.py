"""SRV-LEARNER item pools and the session schedule (FR-LEARNER-4, FR-LEARNER-23, INV-LEARNER-7). [unit]

@trace FR-LEARNER-4 FR-LEARNER-23 INV-LEARNER-7
"""

from __future__ import annotations

import dataclasses
import uuid
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import day_date, empty_registry, need, rules

L1, L2 = uuid.UUID(int=1), uuid.UUID(int=2)
SHA = "a" * 64


def item(
    lesson: uuid.UUID,
    ordinal: int,
    cell_index: int,
    item_index: int,
    concept: str,
    kind: str = "check",
    answer_type: str | None = "choice",
    cell_id: str | None = None,
    item_id: str | None = None,
) -> Any:
    from reader.lessons.schema import Item
    from reader.lessons.store import GradedItem

    cid = cell_id or f"c{cell_index}"
    return GradedItem(
        lesson,
        ordinal,
        SHA,
        Item(
            cell_id=cid,
            cell_index=cell_index,
            item_id=item_id or (cid if kind == "recall" else f"i{item_index}"),
            item_index=item_index,
            cell_kind=kind,
            answer_type=answer_type,
            concepts=(concept,),
            answer=None,
        ),
    )


def key(g: Any) -> tuple[Any, str, str]:
    return (g.lesson_id, g.item.cell_id, g.item.item_id)


def cs(state_name: str, last: int | None, interval: int | None = None, disputed: bool = False) -> Any:
    state = need("reader.learner.state")
    return state.ConceptState(
        state=state_name,
        streak=0,
        error_run=0,
        attempts=0,
        last_counted_day=None if last is None else day_date(last),
        mastered_interval_days=interval,
        disputed=state.Dispute(seq=1, day=day_date(0), qualified_ended=0) if disputed else None,
    )


def make_state(concepts: dict[str, Any]) -> Any:
    state = need("reader.learner.state")
    return state.State(concepts=concepts, transitions=())


def test_pool_orders() -> None:
    serve = need("reader.learner.serve")
    a1, a2, a3 = item(L1, 1, 5, 0, "con:a"), item(L1, 1, 5, 1, "con:a"), item(L2, 2, 3, 0, "con:a")
    selfg = item(L1, 1, 5, 2, "con:a", answer_type="self")
    rec = item(L1, 1, 7, 0, "con:a", kind="recall", answer_type=None)
    diag = item(L1, 1, 0, 1, "con:a", kind="diagnostic")
    other = item(L1, 1, 5, 3, "con:b")
    items = [diag, a1, a2, selfg, rec, other, a3]
    answered = {key(a2): 10, key(a3): 5}
    reg = empty_registry()
    assert serve.pool(items, answered, reg, "con:a", "recheck") == [a3, a2, a1]
    assert serve.pool(items, answered, reg, "con:a", "review") == [a1, rec, a3, a2]
    assert serve.pool(items, {}, reg, "con:a", "recheck") == [a1, a2, a3]


def test_pool_alias_merge() -> None:
    serve = need("reader.learner.serve")
    registry = need("reader.kb.registry")
    reg = registry.view([registry.Batch(1, (("con:a", "A"), ("con:b", "B")), (("con:b", "con:a"),), ())])
    a, b = item(L1, 1, 5, 0, "con:a"), item(L1, 1, 5, 1, "con:b")
    assert serve.pool([a, b], {}, reg, "con:a", "recheck") == [a, b]


def _items_for(concepts: list[str]) -> list[Any]:
    return [item(L1, 1, 5, i, c) for i, c in enumerate(concepts)]


def test_order_cap_ties_and_reserved_slot() -> None:
    serve = need("reader.learner.serve")
    r = rules()
    names = ["con:g1", "con:g2", "con:l1", "con:l2", "con:l3", "con:m1", "con:m2"]
    st_ = make_state(
        {
            "con:g1": cs("gap", 1),
            "con:g2": cs("gap", 0),
            "con:l1": cs("learning", 0),
            "con:l2": cs("learning", 0),
            "con:l3": cs("learning", 1),
            "con:m1": cs("mastered", 0, 1),
            "con:m2": cs("mastered", 0, 2),
        }
    )
    items = _items_for(names)
    plan = serve.schedule(st_, r, empty_registry(), items, {}, day_date(5))
    concepts = [g.item.concepts[0] for g, _ in plan]
    # gap first (older due first), then learning (due ties by concept id); the reserved slot: oldest mastered.
    assert concepts == ["con:g2", "con:g1", "con:l1", "con:l2", "con:m1"]
    assert {s for _, s in plan} == {"recheck"}
    no_slot = dataclasses.replace(r, recheck=dataclasses.replace(r.recheck, reserved_mastered_slots=0))
    plan = serve.schedule(st_, no_slot, empty_registry(), items, {}, day_date(5))
    assert [g.item.concepts[0] for g, _ in plan] == ["con:g2", "con:g1", "con:l1", "con:l2", "con:l3"]
    two = dataclasses.replace(r, recheck=dataclasses.replace(r.recheck, reserved_mastered_slots=2))
    plan = serve.schedule(st_, two, empty_registry(), items, {}, day_date(5))
    assert [g.item.concepts[0] for g, _ in plan] == ["con:g2", "con:g1", "con:l1", "con:m1", "con:m2"]
    # unused reserved slots go to the others: without due mastered concepts all five go to gap and learning.
    only = make_state({k: v for k, v in st_.concepts.items() if not k.startswith("con:m")})
    plan = serve.schedule(only, two, empty_registry(), items, {}, day_date(5))
    assert len(plan) == 5


def test_not_due_disputed_and_no_pool_item() -> None:
    serve = need("reader.learner.serve")
    r = rules()
    st_ = make_state(
        {
            "con:a": cs("learning", 3),  # due day 4
            "con:b": cs("gap", 0, disputed=True),
            "con:c": cs("gap", 0),  # no item in the course
            "con:d": cs("new", None),
            "con:e": cs("gap", 3, disputed=True),  # day condition not yet met on day 3
        }
    )
    items = _items_for(["con:a", "con:b", "con:d", "con:e"])
    plan = serve.schedule(st_, r, empty_registry(), items, {}, day_date(3))
    assert [(g.item.concepts[0], s) for g, s in plan] == [("con:b", "dispute")]
    plan = serve.schedule(st_, r, empty_registry(), items, {}, day_date(4))
    assert [(g.item.concepts[0], s) for g, s in plan] == [
        ("con:a", "recheck"),
        ("con:b", "dispute"),
        ("con:e", "dispute"),
    ]


def test_review_items_after_capped_and_never_twice() -> None:
    serve = need("reader.learner.serve")
    r = rules()
    st_ = make_state({"con:a": cs("gap", 0)})
    items = [item(L1, 1, 5, i, "con:a") for i in range(4)]
    route = items  # the re-check takes items[0]; the route lists it again
    plan = serve.schedule(st_, r, empty_registry(), items, {}, day_date(1), route_items=route)
    assert [(key(g), s) for g, s in plan] == [(key(items[0]), "recheck")] + [
        (key(g), "review") for g in items[1:]
    ]
    plan = serve.schedule(
        st_, r, empty_registry(), items, {}, day_date(1), route_items=route, minutes_per_day=3
    )
    assert [s for _, s in plan] == ["recheck", "review", "review"]
    plan = serve.schedule(
        st_, r, empty_registry(), items, {}, day_date(1), route_items=route, minutes_per_day=1
    )
    assert [s for _, s in plan] == ["recheck", "review"]  # at least one review item


CONCEPT_IDS = [f"con:k{i}" for i in range(8)]


@st.composite
def worlds(draw: Any) -> tuple[Any, list[Any], list[Any], int]:
    concepts = {}
    for name in CONCEPT_IDS:
        kind = draw(st.sampled_from(["new", "learning", "gap", "mastered"]))
        last = None if kind == "new" else draw(st.integers(0, 6))
        concepts[name] = cs(
            kind,
            last,
            draw(st.sampled_from([1, 2, 4])) if kind == "mastered" else None,
            disputed=draw(st.booleans()) and kind != "new",
        )
    items = [item(L1, 1, 5, i, CONCEPT_IDS[i % 8]) for i in range(draw(st.integers(0, 16)))]
    route = draw(st.lists(st.sampled_from(items), max_size=10, unique_by=key)) if items else []
    return make_state(concepts), items, route, draw(st.integers(0, 8))


@settings(max_examples=200, deadline=None)
@given(worlds())
def test_schedule_invariants(world: tuple[Any, list[Any], list[Any], int]) -> None:
    serve = need("reader.learner.serve")
    st_, items, route, day = world
    r = rules()
    plan = serve.schedule(st_, r, empty_registry(), items, {}, day_date(day), route_items=route)
    kinds = [s for _, s in plan]
    assert kinds == sorted(kinds, key=lambda s: s == "review")
    assert kinds.count("recheck") <= r.recheck.cap
    keys = [key(g) for g, _ in plan]
    assert len(keys) == len(set(keys))
