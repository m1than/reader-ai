"""SRV-GOAL FR-GOAL-16: goal relevance, derived and never stored (VEC-GOAL-7). [unit, Hypothesis]

@trace FR-GOAL-16 VEC-GOAL-7
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import fixture, need

CASES: list[dict[str, Any]] = fixture("relevance.yaml")["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_vector_case(case: dict[str, Any]) -> None:
    relevance = need("reader.goal.relevance")
    teaches = {k: set(v) for k, v in case["teaches"].items()}
    requires = {k: set(v) for k, v in case["requires"].items()}
    got = relevance.relevance(case["focus"], lambda lesson: teaches.get(lesson, set()), requires)
    assert sorted(got.focus_concepts) == case["expect"]["focus_concepts"]
    assert sorted(got.needed_concepts) == case["expect"]["needed_concepts"]
    assert sorted(got.relevant) == case["expect"]["relevant"]


CONCEPTS = st.sampled_from([f"con:{c}" for c in "abcdefgh"])


@settings(max_examples=200, deadline=None)
@given(
    teaches=st.dictionaries(st.sampled_from(["L1", "L2", "L3"]), st.sets(CONCEPTS, max_size=3)),
    requires=st.dictionaries(CONCEPTS, st.sets(CONCEPTS, max_size=3)),
    focus=st.lists(st.sampled_from(["L1", "L2", "L3"]), max_size=3, unique=True),
)
def test_relevant_contains_focus_and_is_closed(
    teaches: dict[str, set[str]], requires: dict[str, set[str]], focus: list[str]
) -> None:
    relevance = need("reader.goal.relevance")
    got = relevance.relevance(focus, lambda lesson: teaches.get(lesson, set()), requires)
    assert set(got.focus_concepts) <= set(got.relevant)
    for concept in got.relevant:
        assert requires.get(concept, set()) <= set(got.relevant)
