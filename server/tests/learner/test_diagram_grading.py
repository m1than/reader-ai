"""SRV-LEARNER diagram grading: graph answers (FR-LEARNER-6) and drawn views (FR-LEARNER-26), over the shared
VEC-DIAGRAM-3 oracle (spec/fixtures/WEB-DIAGRAM/graph.yaml). [unit]

Red until `reader.learner.grading.grade_graph` and `grade_drawn` exist (ADR-0047 D3, D6).

@trace FR-LEARNER-6 FR-LEARNER-26
"""

from __future__ import annotations

from typing import Any

import pytest
from ruamel.yaml import YAML

from .conftest import REPO, need

ORACLE: dict[str, Any] = YAML(typ="safe", pure=True).load(
    (REPO / "spec" / "fixtures" / "WEB-DIAGRAM" / "graph.yaml").read_text(encoding="utf-8")
)
GRAPH_CASES = ORACLE["graph"]["cases"]
DRAWN_CASES = ORACLE["drawn"]
NODES: list[str] = ORACLE["graph"]["nodes"]


def expand(case: dict[str, Any]) -> list[tuple[str, str]]:
    """`generate: pairs:N` is N distinct ordered pairs over the nodes in a fixed order (VEC-DIAGRAM-3)."""
    if "generate" in case:
        count = int(case["generate"].split(":")[1])
        every = [(a, b) for a in NODES for b in NODES if a != b]
        return every[:count]
    return [(a, b) for a, b in case["response"]]


def key_of(case: dict[str, Any]) -> list[tuple[str, str]]:
    return [(a, b) for a, b in case["key"]]


@pytest.mark.parametrize("case", GRAPH_CASES, ids=lambda c: c["name"])
def test_grade_graph_matches_the_shared_oracle(case: dict[str, Any]) -> None:
    grading = need("reader.learner.grading")
    result = grading.grade_graph(key_of(case), NODES, expand(case))
    if "refused" in case:
        # a refused response names the code and records nothing (FR-LEARNER-6)
        assert result.refused == case["refused"]
        return
    assert result.refused is None
    # the oracle's `incorrect` is this spec's `wrong` (spec shared_vector_mapping)
    assert result.outcome == {"incorrect": "wrong"}.get(case["outcome"], case["outcome"])
    want = (case["missing"], case["reversed"], case["extra"])
    assert (result.missing, result.reversed, result.extra) == want


def test_empty_and_null_responses_record_skipped_counters() -> None:
    grading = need("reader.learner.grading")
    key = [("a", "b"), ("b", "c")]
    for response in ([], None):
        result = grading.grade_graph(key, NODES, response)
        assert result.outcome == "skipped"
        # FR-LEARNER-6: missing equals the key size, reversed and extra are zero, attempt is null
        assert (result.missing, result.reversed, result.extra) == (2, 0, 0)
        assert result.attempt is None


@pytest.mark.parametrize("case", DRAWN_CASES, ids=lambda c: c["name"])
def test_grade_drawn_matches_the_shared_oracle(case: dict[str, Any]) -> None:
    grading = need("reader.learner.grading")
    hidden = [(a, b, rel) for a, b, rel in case["hidden"]]
    drawn = [(a, b) for a, b in case["drawn"]]
    result = grading.grade_drawn(hidden, drawn)
    want = (case["missing"], case["reversed"], case["extra"])
    assert (result.missing, result.reversed, result.extra) == want


def test_grade_drawn_is_pure_and_deduplicated() -> None:
    grading = need("reader.learner.grading")
    hidden = [("A", "B", "causes")]
    assert grading.grade_drawn(hidden, [("A", "B")]) == grading.grade_drawn(hidden, [("A", "B"), ("A", "B")])
