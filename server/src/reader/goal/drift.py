"""The drift re-ask trigger (SRV-GOAL FR-GOAL-17, ADR-0046 D3 slice 1, VEC-GOAL-6). Pure: code, never a model,
decides when to ask."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

from . import params

TRIGGERS: Final = ("end_passed", "replan", "half")


@dataclass(frozen=True)
class GoalInfo:
    approved_at: dt.datetime


@dataclass(frozen=True)
class PlanInfo:
    start_date: dt.date
    total_weeks: int
    confirmed_at: dt.datetime


@dataclass(frozen=True)
class Lessons:
    total: int  # lessons not deleted and not skipped
    done: int  # of those, with a lesson_progress row of the learner


@dataclass(frozen=True)
class Reask:
    trigger: str
    offered_at: dt.datetime


@dataclass(frozen=True)
class Policy:
    min_days_between: int = params.REASK_MIN_DAYS
    half_share: float = 0.5
    order: Sequence[str] = field(default=TRIGGERS)


POLICY: Final = Policy()  # drift.yaml `policy`; min_days_between = SRV-GOAL bounds.reask_min_days


def due(
    now: dt.datetime,
    goal: GoalInfo | None,
    plan: PlanInfo | None,
    lessons: Lessons,
    reasks: Sequence[Reask],
    policy: Policy = POLICY,
) -> str | None:
    """The first trigger of `policy.order` that holds, or None (no goal, or approved or re-asked too
    recently)."""
    if goal is None:
        return None
    gap = dt.timedelta(days=policy.min_days_between)
    if now - goal.approved_at < gap or any(now - r.offered_at < gap for r in reasks):
        return None
    holds: dict[str, bool] = {
        "end_passed": plan is not None
        and now.astimezone(dt.UTC).date() > plan.start_date + dt.timedelta(days=7 * plan.total_weeks - 1)
        and not any(r.trigger == "end_passed" and r.offered_at >= plan.confirmed_at for r in reasks),
        "replan": plan is not None
        and plan.confirmed_at > max([goal.approved_at, *(r.offered_at for r in reasks)]),
        "half": lessons.total > 0
        and lessons.done >= policy.half_share * lessons.total
        and not any(r.trigger == "half" for r in reasks),
    }
    return next((t for t in policy.order if holds.get(t, False)), None)
