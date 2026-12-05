"""SRV-LEARNER replay properties (INV-LEARNER-1, INV-LEARNER-5, INV-LEARNER-6). [unit, Hypothesis]

@trace INV-LEARNER-1 INV-LEARNER-5 INV-LEARNER-6
"""

from __future__ import annotations

import dataclasses
import random
import uuid
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import at_day, empty_registry, need, rules

CONCEPTS = ["con:a", "con:b"]
ROW_FIELDS = [
    "id",
    "seq",
    "recorded_at",
    "kind",
    "session_id",
    "session_kind",
    "cell_kind",
    "answer_type",
    "concepts",
    "outcome",
    "attempt",
    "served_as",
    "statement_id",
]


@st.composite
def logs(draw: Any) -> list[Any]:
    state = need("reader.learner.state")
    r = rules()
    n = draw(st.integers(1, 40))
    day = 0
    out = []
    sessions = [uuid.UUID(int=900 + i) for i in range(4)]
    for seq in range(1, n + 1):
        day += draw(st.sampled_from([0, 0, 1, 2]))
        kind = draw(
            st.sampled_from(["answer"] * 6 + ["dispute", "session_start", "session_end", "serve", "lab_run"])
        )
        concept = draw(st.sampled_from(CONCEPTS))
        base = {
            "id": uuid.UUID(int=seq),
            "seq": seq,
            "recorded_at": at_day(day, r, hour=draw(st.integers(1, 22))),
            "kind": kind,
            "session_id": draw(st.sampled_from(sessions)),
            "session_kind": None,
            "cell_kind": None,
            "answer_type": None,
            "concepts": (concept,),
            "outcome": None,
            "attempt": None,
            "served_as": None,
            "statement_id": None,
        }
        if kind == "answer":
            base.update(
                cell_kind=draw(st.sampled_from(["check", "check", "check", "diagnostic"])),
                answer_type=draw(st.sampled_from(["choice", "number", "exact", "self"])),
                outcome=draw(st.sampled_from(["correct", "wrong", "wrong", "skipped"])),
                served_as=draw(st.sampled_from(["in_lesson", "recheck", "review", "dispute"])),
            )
            base["attempt"] = None if base["outcome"] == "skipped" else draw(st.sampled_from([1, 1, 1, 2]))
        elif kind == "serve":
            base.update(
                cell_kind="check",
                answer_type="choice",
                served_as=draw(st.sampled_from(["recheck", "review", "dispute"])),
            )
        elif kind == "session_start":
            base.update(session_kind="lesson", concepts=())
        elif kind == "session_end":
            base["concepts"] = ()
        elif kind == "dispute":
            base["statement_id"] = "0" * 64
        out.append(state.Row(**base))
    return out


def _concepts(result: Any) -> dict[str, Any]:
    return dict(result.concepts)


@settings(max_examples=300, deadline=None)
@given(logs(), st.randoms(use_true_random=False))
def test_delivery_order_and_duplicates_do_not_matter(log: list[Any], rnd: random.Random) -> None:
    state = need("reader.learner.state")
    r = rules()
    reg = empty_registry()
    expected = _concepts(state.replay(log, r, reg))
    shuffled = log + [rnd.choice(log) for _ in range(5)]
    rnd.shuffle(shuffled)
    assert _concepts(state.replay(shuffled, r, reg)) == expected


@settings(max_examples=300, deadline=None)
@given(logs(), st.integers(0, 3))
def test_non_counting_changes_change_nothing(log: list[Any], which: int) -> None:
    state = need("reader.learner.state")
    r = rules()
    reg = empty_registry()
    expected = _concepts(state.replay(log, r, reg))
    zone = state.zone_of(r)
    changed = []
    for row in log:
        local = row.recorded_at.astimezone(zone)
        # same calendar day, another time
        moved = local.replace(hour=0, minute=1) if which % 2 else local.replace(hour=23, minute=58)
        changed.append(dataclasses.replace(row, recorded_at=moved))
    assert _concepts(state.replay(changed, r, reg)) == expected
    extra_seq = max(x.seq for x in log) + 1
    extras = [
        dataclasses.replace(
            log[0],
            id=uuid.UUID(int=10**6 + i),
            seq=extra_seq + i,
            kind=k,
            served_as=s,
            outcome=None,
            attempt=None,
            cell_kind=None,
        )
        for i, (k, s) in enumerate(
            [
                ("lab_run", None),
                ("decline", None),
                ("recall_rating", "recheck"),
                ("serve", "recheck"),
                ("serve", "review"),
            ]
        )
    ]
    assert _concepts(state.replay(log + extras, r, reg)) == expected


def test_row_has_only_server_columns() -> None:
    state = need("reader.learner.state")
    assert [f.name for f in dataclasses.fields(state.Row)] == ROW_FIELDS


@settings(max_examples=400, deadline=None)
@given(logs())
def test_every_transition_cites_events_satisfying_its_rule(log: list[Any]) -> None:
    state = need("reader.learner.state")
    r = rules()
    reg = empty_registry()
    result = state.replay(log, r, reg)
    by_id = {row.id: row for row in log}
    ordered = sorted(
        {row.id: row for row in sorted(log, key=lambda x: x.seq, reverse=True)}.values(), key=lambda x: x.seq
    )
    for t in result.transitions:
        assert t.events, t
        cited = [by_id[i] for i in t.events]
        assert all(c.kind == "answer" and t.concept in c.concepts for c in cited)
        assert t.cause == t.events[-1]
        cause_index = next(i for i, row in enumerate(ordered) if row.id == t.cause)
        before = state.replay(ordered[:cause_index], r, reg)
        after = state.replay(ordered[: cause_index + 1], r, reg)
        prev, now = state.concept_state(before, t.concept).state, state.concept_state(after, t.concept).state
        outcomes = [c.outcome for c in cited]
        if t.rule == "gap.error_run":
            assert len(cited) == r.gap_error_run
            assert set(outcomes) == {"wrong"}
            assert (prev, now) in {("learning", "gap"), ("new", "gap")}
        elif t.rule == "gap.attempts":
            assert len(cited) >= r.gap_attempts
            assert outcomes[-1] == "wrong"
            assert (prev, now) == ("learning", "gap")
        elif t.rule == "mastered.streak":
            assert len(cited) == r.mastery_streak
            assert set(outcomes) == {"correct"}
            assert prev != "mastered"
            assert now == "mastered"
        else:
            assert t.rule == "mastered.revoked"
            assert outcomes == ["wrong"]
            assert (prev, now) == ("mastered", "learning")
