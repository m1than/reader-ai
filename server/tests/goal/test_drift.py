"""SRV-GOAL FR-GOAL-17: the drift re-ask trigger, every VEC-GOAL-6 case. [unit]

@trace FR-GOAL-17 VEC-GOAL-6
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from .conftest import fixture, need

DATA = fixture("drift.yaml")


def at(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


@pytest.mark.parametrize("case", DATA["cases"], ids=[c["id"] for c in DATA["cases"]])
def test_vector_case(case: dict[str, Any]) -> None:
    drift = need("reader.goal.drift")
    goal = None if case["goal"] is None else drift.GoalInfo(approved_at=at(case["goal"]["approved_at"]))
    p = case["plan"]
    plan = None if p is None else drift.PlanInfo(
        start_date=dt.date.fromisoformat(p["start_date"]), total_weeks=p["total_weeks"],
        confirmed_at=at(p["confirmed_at"]),
    )
    lessons = drift.Lessons(total=case["lessons"]["total"], done=case["lessons"]["done"])
    reasks = [drift.Reask(trigger=r["trigger"], offered_at=at(r["offered_at"])) for r in case["reasks"]]
    policy = drift.Policy(**DATA["policy"])
    assert drift.due(at(case["now"]), goal, plan, lessons, reasks, policy) == case["expect"]


def test_policy_matches_the_spec_bound() -> None:
    from .conftest import bounds

    need("reader.goal.drift")
    assert DATA["policy"]["min_days_between"] == bounds()["reask_min_days"]
