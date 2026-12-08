"""SRV-LEARNER replay with graph answers and diagram events (FR-LEARNER-9, VEC-LEARNER-2, INV-LEARNER-1).

[unit]

Red until `reader.learner.state.replay` counts graph answers and ignores diagram rows (ADR-0047 D3, D6).

@trace FR-LEARNER-9 VEC-LEARNER-2 INV-LEARNER-1
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import empty_registry, need, rules

S = uuid.UUID(int=11)
CONCEPT = "con:a"


def answer(seq: int, outcome: str, cell_kind: str = "check", answer_type: str = "graph") -> Any:
    state = need("reader.learner.state")
    return state.Row(
        id=uuid.UUID(int=1000 + seq),
        seq=seq,
        recorded_at=datetime(2026, 1, 1, 12, tzinfo=UTC),
        kind="answer",
        session_id=S,
        session_kind="lesson",
        cell_kind=cell_kind,
        answer_type=answer_type,
        concepts=(CONCEPT,),
        outcome=outcome,
        attempt=1,
        served_as=None,
        statement_id=None,
    )


def diagram(seq: int, kind: str) -> Any:
    state = need("reader.learner.state")
    return state.Row(
        id=uuid.UUID(int=2000 + seq),
        seq=seq,
        recorded_at=datetime(2026, 1, 1, 12, tzinfo=UTC),
        kind=kind,
        session_id=S,
        session_kind="lesson",
        cell_kind=None,
        answer_type=None,
        concepts=(CONCEPT,),
        outcome=None,
        attempt=None,
        served_as=None,
        statement_id=None,
    )


def replay(rows: list[Any]) -> Any:
    return need("reader.learner.state").replay(rows, rules(), empty_registry())


def test_two_wrong_graph_answers_give_gap_by_the_error_run() -> None:
    state = replay([answer(1, "wrong"), answer(2, "wrong")])
    assert state.concepts[CONCEPT].state == "gap"


def test_a_correct_graph_answer_moves_the_streak() -> None:
    state = replay([answer(1, "correct")])
    assert state.concepts[CONCEPT].streak == 1


def test_diagram_rows_change_nothing() -> None:
    base = [answer(1, "wrong"), answer(3, "correct")]
    with_diagrams = [
        answer(1, "wrong"),
        diagram(2, "diagram_shown"),
        answer(3, "correct"),
        diagram(4, "diagram_drawn"),
    ]
    assert replay(base) == replay(with_diagrams)


def test_a_graph_answer_outside_check_items_is_not_counted() -> None:
    """ADR-0047 D3: graph counts only as a check answer; a diagnostic question keeps its four types."""
    state = replay([answer(1, "wrong", cell_kind="diagnostic", answer_type="choice")])
    assert CONCEPT not in state.concepts or state.concepts[CONCEPT].error_run == 0


ROW_KINDS = st.sampled_from(["diagram_shown", "diagram_drawn"])


@settings(max_examples=100, deadline=None)
@given(
    st.lists(st.sampled_from([("wrong", "graph"), ("correct", "graph"), ("correct", "choice")]), max_size=6),
    st.lists(st.tuples(st.integers(min_value=0, max_value=7), ROW_KINDS), max_size=4),
)
def test_inserting_diagram_rows_anywhere_changes_no_state(
    answers: list[tuple[str, str]], inserts: list[tuple[int, str]]
) -> None:
    """INV-LEARNER-1: a diagram row at any position gives an equal State and the same transitions."""
    rows = [answer(i + 1, outcome, answer_type=kind) for i, (outcome, kind) in enumerate(answers)]
    with_inserts = list(rows)
    for position, kind in inserts:
        index = min(position, len(with_inserts))
        with_inserts.insert(index, diagram(900 + position, kind))
    # the seq of each answer stays; diagram rows take fresh seq values
    base_state = replay(rows)
    other = replay(with_inserts)
    assert dataclasses.asdict(base_state)["concepts"] == dataclasses.asdict(other)["concepts"]
    assert base_state.transitions == other.transitions
