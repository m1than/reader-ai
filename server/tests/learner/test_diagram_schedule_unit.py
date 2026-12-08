"""SRV-LEARNER session open of a review route (diagram_revision FR-LEARNER-4 (c)): serve.schedule cuts the
stored route by the minutes left after the re-checks; each item weighs its answer type's minutes (graph: 3).
[unit]

@trace FR-LEARNER-4 FR-LEARNER-27 VEC-LEARNER-4
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from .conftest import day_date, empty_registry, need, rules


def _item(index: int, answer_type: str) -> Any:
    from reader.lessons.schema import Item
    from reader.lessons.store import GradedItem

    item = Item(
        cell_id=f"c{index}",
        cell_index=index,
        item_id=f"i{index}",
        item_index=0,
        cell_kind="check",
        answer_type=answer_type,
        concepts=("con:a",),
        answer=None,
    )
    return GradedItem(uuid.UUID(int=1), 1, "a" * 64, item)


@pytest.mark.parametrize(
    ("minutes", "served"),
    [(3, ["i0", "i2"]), (4, ["i0", "i1"]), (0, ["i0"])],  # the guaranteed item is kept below zero minutes
)
def test_open_cuts_the_stored_route_by_minutes_with_graph_weight_three(
    minutes: int, served: list[str]
) -> None:
    serve = need("reader.learner.serve")
    state = need("reader.learner.state").replay([], rules(), empty_registry())
    route = [_item(0, "choice"), _item(1, "graph"), _item(2, "choice")]
    plan = serve.schedule(
        state, rules(), empty_registry(), [], {}, day_date(1), route_items=route, minutes_per_day=minutes
    )
    assert [g.item.item_id for g, how in plan if how == "review"] == served


def test_open_without_a_study_plan_serves_the_whole_route() -> None:
    serve = need("reader.learner.serve")
    state = need("reader.learner.state").replay([], rules(), empty_registry())
    route = [_item(0, "choice"), _item(1, "graph"), _item(2, "choice")]
    plan = serve.schedule(state, rules(), empty_registry(), [], {}, day_date(1), route_items=route)
    assert [g.item.item_id for g, how in plan] == ["i0", "i1", "i2"]
