"""Pure tracker calculations for SRV-HABIT."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

STUDY_KINDS = ("answer", "recall_rating", "lab_run")


@dataclass(frozen=True)
class Summary:
    plan: str
    missed_yesterday: bool
    studied_today: bool
    misses: int
    double_misses: int
    longest_run_days: int
    current_run_days: int
    days_studied: int


def summarize(started_on: date, studied: set[date], today: date) -> Summary:
    """FR-HABIT-4: a day is missed when it lies strictly between the start and today and was not studied."""
    if today < started_on:
        return Summary("normal", False, False, 0, 0, 0, 0, 0)
    span = [started_on + timedelta(days=i) for i in range((today - started_on).days + 1)]
    last = len(span) - 1
    flags = [d in studied for d in span]
    missed = [0 < i < last and not flags[i] for i in range(len(span))]
    misses = sum(missed)
    double = sum(missed[i] and missed[i - 1] for i in range(1, len(span)))
    # A run is a stretch of days with no two consecutive missed days; a break falls between two missed days.
    runs = [1]
    for i in range(1, len(span)):
        if missed[i] and missed[i - 1]:
            runs.append(1)
        else:
            runs[-1] += 1
    missed_yesterday = len(span) > 1 and missed[-2]
    return Summary("two_minute" if missed_yesterday else "normal", missed_yesterday, flags[-1], misses,
                   double, max(runs), runs[-1], sum(flags))
