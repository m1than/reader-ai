"""SRV-LEARNER session open of a review route (diagram_revision FR-LEARNER-4 (c)): serve.schedule cuts the
stored route by the minutes left after the re-checks; each item weighs its answer type's minutes (graph: 3).
[unit]

@trace FR-LEARNER-4 FR-LEARNER-27 VEC-LEARNER-4
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from ruamel.yaml import YAML

from .conftest import FIXTURES, day_date, empty_registry, need, rules
from .test_serve import L1, cs, item, make_state

VEC: dict[str, Any] = YAML(typ="safe", pure=True).load(
    (FIXTURES / "diagrams.yaml").read_text(encoding="utf-8")
)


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


@pytest.mark.parametrize("case", VEC["open"], ids=lambda c: c["name"])
def test_vec_learner_4_open_cases_through_schedule_with_rechecks_and_disputes(case: dict[str, Any]) -> None:
    """Each VEC-LEARNER-4 open case, with |a| due re-checks and |b| disputes in its state (FR-LEARNER-4 a, b).

    A skipped route item is either already a re-check of this session (one of the re-check items, still in the
    route list), or its lesson is deleted (the store leaves it out of the route list)."""
    serve = need("reader.learner.serve")
    spec = {name: (k, answer_type) for k, (name, answer_type) in enumerate(case["route"])}
    recheck_names = case["skipped"] if "re-check item" in case["name"] else []
    concepts: dict[str, Any] = {}
    course_items = []
    for n in range(case["rechecks"]):
        concepts[f"con:r{n}"] = cs("gap", 0)
        if n < len(recheck_names):
            k, answer_type = spec[recheck_names[n]]
            course_items.append(
                item(L1, 2, 50 + k, 0, f"con:r{n}", answer_type=answer_type, item_id=recheck_names[n])
            )
        else:
            course_items.append(item(L1, 1, 10 + n, 0, f"con:r{n}"))
    for n in range(case["disputes"]):
        concepts[f"con:d{n}"] = cs("gap", 0, disputed=True)
        course_items.append(item(L1, 1, 30 + n, 0, f"con:d{n}"))
    route = [
        item(L1, 2, 50 + k, 0, "con:route", answer_type=answer_type, item_id=name)
        for k, (name, answer_type) in enumerate(case["route"])
        if name not in case["skipped"] or name in recheck_names
    ]
    plan = serve.schedule(
        make_state(concepts),
        rules(),
        empty_registry(),
        course_items,
        {},
        day_date(1),
        route_items=route,
        minutes_per_day=case["minutes_per_day"],
    )
    kinds = [how for _, how in plan]
    assert kinds.count("recheck") == case["rechecks"]
    assert kinds.count("dispute") == case["disputes"]
    assert [g.item.item_id for g, how in plan if how == "review"] == case["served"]
