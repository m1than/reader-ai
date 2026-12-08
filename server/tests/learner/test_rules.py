"""SRV-LEARNER rules as data (FR-LEARNER-1, VEC-LEARNER-1). [unit]

@trace FR-LEARNER-1 VEC-LEARNER-1
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from .conftest import FIXTURES, RULES_RUNTIME, at_day, empty_registry, need

FIXTURE = FIXTURES / "rules.yaml"


def test_runtime_file_equals_the_fixture() -> None:
    assert RULES_RUNTIME.read_bytes() == FIXTURE.read_bytes()


def test_load_reads_every_value() -> None:
    r = need("reader.learner.rules").load()
    assert r.rules_version == 2  # FR-LEARNER-1: the fixture moved to rules_version 2 (VEC-LEARNER-1)
    assert r.day_zone == "Asia/Dubai"
    assert r.default_language == "ru"
    assert (r.idle_end_hours, r.idle_sweep_minutes) == (4, 15)
    assert (r.mastery_streak, r.gap_error_run, r.gap_attempts) == (3, 2, 10)
    assert r.recheck.min_days == 1
    assert r.recheck.cap == 5
    assert r.recheck.order == ("gap", "learning", "mastered")
    assert r.recheck.reserved_mastered_slots == 1
    assert (
        r.recheck.mastered_interval_start_days,
        r.recheck.mastered_interval_factor,
        r.recheck.mastered_interval_max_days,
    ) == (1, 2, 64)
    assert r.dispute.revert_after_sessions == 2
    assert (r.review.max_items, r.review.minutes_per_item, r.review.no_free_days) == (10, 1, 2)
    assert r.counted.answer_types == ("choice", "number", "exact", "graph")
    assert r.counted.day_rule_for_served_as == ("recheck", "dispute")
    assert r.pretest.cell_kind == "diagnostic"
    assert set(r.templates) == {"gap.error_run", "gap.attempts", "mastered.streak", "mastered.revoked"}


def _mutated(tmp_path: Path, old: str, new: str) -> Path:
    text = FIXTURE.read_text(encoding="utf-8")
    assert old in text, old
    path = tmp_path / "rules.yaml"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return path


REFUSALS = [
    ("unknown key", "rules_version: 2\n", "rules_version: 2\nextra_key: 3\n"),
    ("missing key", "gap_attempts: 10 ", "# gap_attempts removed "),
    ("bad zone", "day_zone: Asia/Dubai", "day_zone: Mars/Olympus"),
    ("sweep not dividing 60", "idle_sweep_minutes: 15", "idle_sweep_minutes: 7"),
    ("reserved above cap", "reserved_mastered_slots: 1", "reserved_mastered_slots: 6"),
    ("reserved negative", "reserved_mastered_slots: 1", "reserved_mastered_slots: -1"),
    ("order not a permutation", "order: [gap, learning, mastered]", "order: [gap, gap, mastered]"),
    ("unknown op", "ops: [streak_zero] }", "ops: [streak_zero, explode] }"),
    ("unknown state", "{ state: gap,      outcome: wrong,", "{ state: lost,     outcome: wrong,"),
    (
        "duplicate row",
        "  - { state: gap,      outcome: wrong,   ops: [streak_zero] }",
        "  - { state: gap,      outcome: wrong,   ops: [streak_zero] }\n"
        "  - { state: gap,      outcome: wrong,   ops: [streak_zero] }",
    ),
    ("missing row", "  - { state: gap,      outcome: wrong,   ops: [streak_zero] }\n", ""),
    (
        "undeclared placeholder",
        'en: "{label}: {count} counted answers',
        'en: "{label}: {items} {count} counted answers',
    ),
    (
        "forbidden word",
        'A review session is scheduled."\n    ru: "{label}: неверных',
        'Your review session is scheduled."\n    ru: "{label}: неверных',
    ),
    ("forbidden stem", "The concept is back in learning.", "The concept failed and is back in learning."),
]


@pytest.mark.parametrize(("name", "old", "new"), REFUSALS, ids=[r[0] for r in REFUSALS])
def test_load_refuses(tmp_path: Path, name: str, old: str, new: str) -> None:
    rules = need("reader.learner.rules")
    with pytest.raises(rules.RulesError):
        rules.load(_mutated(tmp_path, old, new))


def _row(day: int, r: Any, outcome: str, served_as: str, seq: int) -> Any:
    state = need("reader.learner.state")
    return state.Row(
        id=uuid.UUID(int=seq),
        seq=seq,
        recorded_at=at_day(day, r),
        kind="answer",
        session_id=uuid.UUID(int=seq),
        session_kind="lesson",
        cell_kind="check",
        answer_type="choice",
        concepts=("con:a",),
        outcome=outcome,
        attempt=1,
        served_as=served_as,
        statement_id=None,
    )


def test_an_altered_copy_drives_replay_and_schedule() -> None:
    """Every number replay and schedule read comes from Rules: a copy with other values changes outcomes."""
    state = need("reader.learner.state")
    r = need("reader.learner.rules").load()
    alt = dataclasses.replace(
        r,
        mastery_streak=4,
        gap_error_run=3,
        gap_attempts=5,
        recheck=dataclasses.replace(
            r.recheck,
            min_days=2,
            cap=1,
            reserved_mastered_slots=0,
            mastered_interval_start_days=3,
            mastered_interval_factor=3,
            mastered_interval_max_days=9,
        ),
    )
    reg = empty_registry()
    three = [
        _row(0, r, "correct", "in_lesson", 1),
        _row(0, r, "correct", "in_lesson", 2),
        _row(0, r, "correct", "in_lesson", 3),
    ]
    assert state.replay(three, r, reg).concepts["con:a"].state == "mastered"
    alt_cs = state.replay(three, alt, reg).concepts["con:a"]
    assert (alt_cs.state, alt_cs.streak) == ("learning", 3)
    four = [*three, _row(0, r, "correct", "in_lesson", 4)]
    cs = state.replay(four, alt, reg).concepts["con:a"]
    assert (cs.state, cs.mastered_interval_days) == ("mastered", 3)
    assert state.due_date("con:a", cs, alt) == date(2026, 1, 4)  # day 0 + 3
    # min_days 2: a re-check one day later is not counted under the copy, counted under the fixture.
    later = [_row(0, r, "wrong", "in_lesson", 1), _row(1, r, "correct", "recheck", 2)]
    assert state.replay(later, r, reg).concepts["con:a"].attempts == 2
    assert state.replay(later, alt, reg).concepts["con:a"].attempts == 1
    # gap_error_run 3: two wrong answers make a gap under the fixture only.
    wrongs = [_row(0, r, "wrong", "in_lesson", 1), _row(0, r, "wrong", "in_lesson", 2)]
    assert state.replay(wrongs, r, reg).concepts["con:a"].state == "gap"
    assert state.replay(wrongs, alt, reg).concepts["con:a"].state == "learning"
    # gap_attempts 5: alternating answers reach gap at the 5th counted answer under the copy.
    alternating = [
        _row(d, r, o, "in_lesson", d + 1) for d, o in enumerate(["wrong", "correct"] * 2 + ["wrong"])
    ]
    assert state.replay(alternating, alt, reg).concepts["con:a"].state == "gap"
    assert state.replay(alternating, r, reg).concepts["con:a"].state == "learning"
