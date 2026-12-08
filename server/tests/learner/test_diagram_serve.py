"""SRV-LEARNER diagram minutes and roles (FR-LEARNER-27, FR-LEARNER-13, FR-LEARNER-4 (c), FR-LEARNER-23,
FR-LEARNER-25) over VEC-LEARNER-4 (spec/fixtures/SRV-LEARNER/diagrams.yaml). [unit]

Red until `reader.learner.serve` has `cut`, `review_order` and `role` (ADR-0047 D4, D5). The weights are
rules.yaml at rules_version 2: a graph item weighs 3 minutes, every other item 1.

@trace FR-LEARNER-27 FR-LEARNER-13 FR-LEARNER-4 FR-LEARNER-23 FR-LEARNER-25 VEC-LEARNER-4
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest

from .conftest import day_date, empty_registry, fixture, need, rules


@dataclass(frozen=True)
class Fake:
    """An item for the minutes rule, shaped as a GradedItem (`item.answer_type`); None is a recall card."""

    name: str
    kind: str | None

    @property
    def item(self) -> SimpleNamespace:
        return SimpleNamespace(answer_type=self.kind)


def items(raw: list[list[Any]]) -> list[Fake]:
    return [Fake(name, kind) for name, kind in raw]


def weight(item: Fake) -> int:
    return 3 if item.item.answer_type == "graph" else 1


def names(seq: list[Fake]) -> list[str]:
    return [item.name for item in seq]


VEC = fixture("diagrams.yaml")


@pytest.mark.parametrize("case", VEC["cut"], ids=lambda c: c["name"])
def test_cut_vec_learner_4(case: dict[str, Any]) -> None:
    serve = need("reader.learner.serve")
    kept = serve.cut(items(case["list"]), case["minutes"], weight)
    assert names(kept) == case["kept"]


def test_cut_keeps_the_guaranteed_item_below_zero_minutes() -> None:
    serve = need("reader.learner.serve")
    kept = serve.cut(items([["c1", "choice"], ["c2", "choice"]]), -2, weight)
    assert names(kept) == ["c1"]


def test_cut_property_guaranteed_kept_and_subsequence() -> None:
    from hypothesis import given, settings
    from hypothesis import strategies as st

    serve = need("reader.learner.serve")
    kinds = st.sampled_from([None, "choice", "number", "graph"])
    pool = st.lists(st.tuples(st.text("abc", min_size=1, max_size=2), kinds), min_size=1, max_size=8)

    @settings(max_examples=200, deadline=None)
    @given(pool, st.integers(min_value=-5, max_value=20))
    def prop(raw: list[tuple[str, str | None]], minutes: int) -> None:
        seq = [Fake(f"{i}{name}", kind) for i, (name, kind) in enumerate(raw)]
        kept = serve.cut(seq, minutes, weight)
        guaranteed = next((x for x in seq if x.item.answer_type != "graph"), seq[0])
        assert guaranteed in kept
        it = iter(seq)
        assert all(any(x is y for y in it) for x in kept)  # a subsequence, in list order
        beyond = sum(weight(x) for x in kept if x is not guaranteed)
        assert beyond <= max(0, minutes - weight(guaranteed))

    prop()


@pytest.mark.parametrize("case", VEC["order"], ids=lambda c: c["name"])
def test_review_order_vec_learner_4(case: dict[str, Any]) -> None:
    serve = need("reader.learner.serve")
    ordered = serve.review_order(items(case["pool"]))
    assert names(ordered) == case["list"]


@pytest.mark.parametrize(
    "case", [c for c in VEC["route"] if c["day_budget"] == [None, None]], ids=lambda c: c["name"]
)
def test_route_minutes_and_optional_flag(case: dict[str, Any]) -> None:
    # the day_budget rows are FR-LEARNER-13's DB test (test_diagnose_diagram_db.py)
    serve = need("reader.learner.serve")
    pool = items([["c1", "choice"], ["g", "graph"], ["c2", "number"]])
    ordered = serve.review_order(pool)
    if case["minutes_per_day"] is None:
        kept = ordered  # no study plan: no cut (FR-LEARNER-13)
    else:
        # minutes left at the route: minutes_per_day minus recheck.cap (5) times minutes_per_item
        kept = serve.cut(ordered, case["minutes_per_day"] - 5, weight)
    assert names(kept) == case["items"]
    assert sum(weight(x) for x in kept) == case["minutes"]


@pytest.mark.parametrize("case", VEC["open"], ids=lambda c: c["name"])
def test_session_open_cut_vec_learner_4(case: dict[str, Any]) -> None:
    serve = need("reader.learner.serve")
    # the stored route is already in review order; skipping re-checked items keeps the order (FR-LEARNER-27)
    route = [x for x in items(case["route"]) if x.name not in case["skipped"]]
    if case["minutes_per_day"] is None:
        served = route
    else:
        left = case["minutes_per_day"] - (case["rechecks"] + case["disputes"]) * 1
        served = serve.cut(route, left, weight)
    assert names(served) == case["served"]


def _check_item(lesson: uuid.UUID, index: int, answer_type: str, concept: str) -> Any:
    from reader.lessons.schema import Item
    from reader.lessons.store import GradedItem

    return GradedItem(
        lesson,
        1,
        "a" * 64,
        Item(
            cell_id=f"c{index}",
            cell_index=index,
            item_id=f"i{index}",
            item_index=0,
            cell_kind="check",
            answer_type=answer_type,
            concepts=(concept,),
            answer=None,
        ),
    )


def test_graph_items_are_never_rechecks_but_stay_in_review_pools() -> None:
    """FR-LEARNER-23: `recheck` takes machine-graded check items but not graph; `review` keeps graph items."""
    serve = need("reader.learner.serve")
    lesson = uuid.UUID(int=7)
    graph_only = [_check_item(lesson, 1, "graph", "con:a"), _check_item(lesson, 2, "graph", "con:a")]
    registry = empty_registry()
    assert serve.pool(graph_only, {}, registry, "con:a", "recheck") == []
    review = serve.pool(graph_only, {}, registry, "con:a", "review")
    assert [g.item.cell_id for g in review] == ["c1", "c2"]


@pytest.mark.parametrize("case", VEC["roles"], ids=lambda c: c["name"])
def test_role_vec_learner_4(case: dict[str, Any]) -> None:
    serve = need("reader.learner.serve")
    state = need("reader.learner.state")
    concept_state = state.NEW
    if case["state"] != "new":
        concept_state = state.ConceptState(
            state=case["state"],
            streak=0,
            error_run=0,
            attempts=0,
            last_counted_day=day_date(0),
            mastered_interval_days=None,
            disputed=(state.Dispute(seq=1, day=day_date(0), qualified_ended=0) if case["disputed"] else None),
        )
    got = serve.role(concept_state, case["concept"], case["blank"], rules())
    assert got == case["role"]
