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
    if today < started_on:
        return Summary("normal", False, False, 0, 0, 0, 0, 0)
    history = [started_on + timedelta(days=i) for i in range((today-started_on).days + 1)]
    flags = [d in studied for d in history]
    misses = sum(not x for x in flags)
    double = sum(not flags[i] and not flags[i-1] for i in range(1, len(flags)))
    best = run = 0
    for yes in flags:
        run = run + 1 if yes else 0
        best = max(best, run)
    current = 0
    for yes in reversed(flags):
        if not yes:
            break
        current += 1
    missed_yesterday = len(flags) > 1 and not flags[-2]
    return Summary("two_minute" if missed_yesterday else "normal", missed_yesterday, flags[-1], misses,
                   double, best, current, sum(flags))


def studied_days(conn: object, owner_id: object, course_id: object) -> set[date]:
    raise NotImplementedError
