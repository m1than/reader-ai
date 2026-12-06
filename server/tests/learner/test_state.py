"""SRV-LEARNER concept state: replay over VEC-LEARNER-2, the transition table, disputes, day rule, due dates.
[unit]

@trace FR-LEARNER-9 FR-LEARNER-10 FR-LEARNER-14 VEC-LEARNER-2
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from .conftest import at_day, day_date, empty_registry, fixture, need, rules

VECTOR = fixture("transitions.yaml")
CONCEPTS = {"c": VECTOR["defaults"]["concept"]}


def rows_of(events: list[list[Any]], r: Any) -> list[Any]:
    """VEC-LEARNER-2 shorthand to `Row`s; seq is the list order; labelled sessions share their uuid."""
    state = need("reader.learner.state")
    sessions: dict[str, uuid.UUID] = {}
    out = []
    for seq, ev in enumerate(events, start=1):
        day, kind = ev[0], ev[1]
        base: dict[str, Any] = {
            "id": uuid.UUID(int=seq),
            "seq": seq,
            "recorded_at": at_day(day, r),
            "kind": kind,
            "session_id": uuid.UUID(int=10_000 + seq),
            "session_kind": None,
            "cell_kind": None,
            "answer_type": None,
            "concepts": (),
            "outcome": None,
            "attempt": None,
            "served_as": None,
            "statement_id": None,
        }
        if kind in ("session_start", "session_end"):
            base["session_id"] = sessions.setdefault(ev[2], uuid.uuid5(uuid.NAMESPACE_URL, ev[2]))
            if kind == "session_start":
                base["session_kind"] = "lesson"
        elif kind == "serve":
            base["session_id"] = sessions.setdefault(ev[2], uuid.uuid5(uuid.NAMESPACE_URL, ev[2]))
            base.update(concepts=(CONCEPTS[ev[3]],), served_as=ev[4], cell_kind="check", answer_type="choice")
        elif kind == "dispute":
            base.update(concepts=(CONCEPTS[ev[4]],), statement_id="0" * 64)
        else:
            base.update(
                cell_kind=ev[2],
                answer_type=ev[3],
                concepts=(CONCEPTS[ev[4]],),
                outcome=ev[5],
                attempt=ev[6],
                served_as=ev[7],
            )
        out.append(state.Row(**base))
    return out


def _cases() -> list[dict[str, Any]]:
    return [c for c in VECTOR["cases"] if "events" in c]


@pytest.mark.parametrize("case", _cases(), ids=[c["name"] for c in _cases()])
def test_vector_case(case: dict[str, Any]) -> None:
    state = need("reader.learner.state")
    r = rules()
    result = state.replay(rows_of(case["events"], r), r, empty_registry())
    cs = result.concepts["con:a"]
    expect = case["expect"]
    assert (cs.state, cs.streak, cs.error_run, cs.attempts) == (
        expect["state"],
        expect["streak"],
        expect["error_run"],
        expect["attempts"],
    )
    if "disputed" in expect:
        assert (cs.disputed is not None) == expect["disputed"]
    if "due" in expect:
        due = state.due_date("con:a", cs, r)
        assert due == (None if expect["due"] is None else day_date(expect["due"]))


def test_interval_stops_at_its_maximum() -> None:
    state = need("reader.learner.state")
    r = rules()
    events: list[list[Any]] = [[0, "answer", "check", "choice", "c", "correct", 1, "in_lesson"]] * 3
    cs = state.replay(rows_of(events, r), r, empty_registry()).concepts["con:a"]
    assert (cs.state, cs.mastered_interval_days) == ("mastered", 1)
    day = 0
    for _ in range(10):
        due = state.due_date("con:a", cs, r)
        day = (due - day_date(0)).days
        events.append([day, "answer", "check", "choice", "c", "correct", 1, "recheck"])
        cs = state.replay(rows_of(events, r), r, empty_registry()).concepts["con:a"]
    assert (cs.state, cs.mastered_interval_days) == ("mastered", 64)
    assert [2**k for k in range(7)] == [1, 2, 4, 8, 16, 32, 64]


def test_step_one_case_per_table_row() -> None:
    state = need("reader.learner.state")
    r = rules()
    cs = state.ConceptState(
        state="new",
        streak=0,
        error_run=0,
        attempts=0,
        last_counted_day=None,
        mastered_interval_days=None,
        disputed=None,
    )
    learning = dataclasses.replace(cs, state="learning", streak=2, error_run=0, attempts=2)
    after, rule = state.step(learning, "correct", r)
    assert (after.state, after.streak, after.error_run, after.attempts, rule) == (
        "mastered",
        3,
        0,
        0,
        "mastered.streak",
    )
    after, rule = state.step(dataclasses.replace(learning, streak=1, error_run=1), "wrong", r)
    assert (after.state, after.streak, after.error_run, after.attempts, rule) == (
        "gap",
        0,
        0,
        0,
        "gap.error_run",
    )
    after, rule = state.step(dataclasses.replace(learning, streak=1, error_run=0, attempts=9), "wrong", r)
    assert (after.state, after.error_run, after.attempts, rule) == ("gap", 0, 0, "gap.attempts")
    mastered = dataclasses.replace(cs, state="mastered", streak=3, attempts=0, mastered_interval_days=1)
    after, rule = state.step(mastered, "correct", r)
    assert (after.state, after.streak, after.attempts, rule) == ("mastered", 3, 1, None)
    after, rule = state.step(mastered, "wrong", r)
    assert (after.state, after.streak, after.error_run, after.attempts, rule) == (
        "learning",
        0,
        1,
        1,
        "mastered.revoked",
    )
    gap = dataclasses.replace(cs, state="gap", streak=2, attempts=0)
    after, rule = state.step(gap, "correct", r)
    assert (after.state, after.streak, rule) == ("mastered", 3, "mastered.streak")
    after, rule = state.step(dataclasses.replace(gap, streak=1), "wrong", r)
    assert (after.state, after.streak, rule) == ("gap", 0, None)
    after, rule = state.step(cs, "correct", r)  # new behaves as learning and is stored as learning
    assert (after.state, after.streak, after.attempts, rule) == ("learning", 1, 1, None)


def test_mastery_streak_follows_the_rules_copy() -> None:
    state = need("reader.learner.state")
    r = dataclasses.replace(rules(), mastery_streak=4)
    events = [[0, "answer", "check", "choice", "c", "correct", 1, "in_lesson"]] * 3
    assert state.replay(rows_of(events, r), r, empty_registry()).concepts["con:a"].state == "learning"
    events = [*events, [0, "answer", "check", "choice", "c", "correct", 1, "in_lesson"]]
    assert state.replay(rows_of(events, r), r, empty_registry()).concepts["con:a"].state == "mastered"


def test_day_boundary_in_asia_dubai() -> None:
    """23:59 and 00:00 Dubai time are different days, both on one UTC date (19:59 and 20:00 UTC)."""
    state = need("reader.learner.state")
    r = rules()
    assert r.day_zone == "Asia/Dubai"
    first = datetime(2026, 1, 1, 19, 59, tzinfo=UTC)  # 23:59 in Dubai (UTC+4)
    second = first + timedelta(minutes=1)  # 00:00 on 2 January in Dubai, still 1 January in UTC
    assert state.day_of(first, r) == day_date(0)
    assert state.day_of(second, r) == day_date(1)
    rows = rows_of(
        [
            [0, "answer", "check", "choice", "c", "wrong", 1, "in_lesson"],
            [0, "answer", "check", "choice", "c", "correct", 1, "recheck"],
        ],
        r,
    )
    rows[0] = dataclasses.replace(rows[0], recorded_at=first)
    rows[1] = dataclasses.replace(rows[1], recorded_at=second)
    cs = state.replay(rows, r, empty_registry()).concepts["con:a"]
    assert cs.attempts == 2  # the re-check is a calendar day later in Dubai, so it counts


def test_unnamed_concept_is_new_and_alias_merges_pool() -> None:
    state = need("reader.learner.state")
    registry = need("reader.kb.registry")
    r = rules()
    reg = registry.view([registry.Batch(1, (("con:a", "A"), ("con:b", "B")), (("con:b", "con:a"),), ())])
    assert registry.resolve(reg, "con:b") == "con:a"
    events = rows_of([[0, "answer", "check", "choice", "c", "wrong", 1, "in_lesson"]], r)
    events.append(
        dataclasses.replace(
            rows_of([[0, "answer", "check", "choice", "c", "wrong", 1, "in_lesson"]], r)[0],
            id=uuid.UUID(int=99),
            seq=2,
            concepts=("con:b",),
        )
    )
    result = state.replay(events, r, reg)
    assert result.concepts["con:a"].state == "gap"
    assert "con:b" not in result.concepts
    assert state.concept_state(result, "con:zzz").state == "new"
