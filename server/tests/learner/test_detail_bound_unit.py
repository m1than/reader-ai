"""SRV-LEARNER stored detail size (diagram_revision FR-LEARNER-5, FR-LEARNER-6, FR-LEARNER-26): 32 distinct
pairs of 32-character node ids, the largest response the contract admits, stay under the detail bound for
diagram_drawn and for a graph answer. The stored detail is built as the store builds it: the deduplicated,
sorted pairs and the counts of the pure grading functions. [unit]

@trace FR-LEARNER-5 FR-LEARNER-6 FR-LEARNER-26
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from .conftest import need

NODES = [f"n{i:02d}" + "a" * 29 for i in range(7)]  # 32 characters each, the node id bound
PAIRS = [[a, b] for a in NODES for b in NODES if a != b][:32]  # 32 distinct ordered pairs, a != b


def _size(detail: dict[str, Any]) -> int:
    return len(json.dumps(detail, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def test_thirty_two_pairs_of_full_length_ids_are_admitted_by_the_contract() -> None:
    contract = need("reader.learner.contract")
    session = str(uuid.uuid4())
    drawn = {
        "kind": "diagram_drawn",
        "session_id": session,
        "cell_id": "f01-explain",
        "diagram_id": "dia:big",
        "pairs": PAIRS,
    }
    graph = {
        "id": str(uuid.uuid4()),
        "kind": "answer",
        "session_id": session,
        "cell_id": "f01-check",
        "item_id": "g1",
        "response": PAIRS,
    }
    assert contract.parse(drawn).kind == "diagram_drawn"
    assert contract.parse(graph).kind == "answer"


def test_stored_detail_of_the_largest_drawn_and_graph_events_is_under_the_bound() -> None:
    contract = need("reader.learner.contract")
    grading = need("reader.learner.grading")
    key = [tuple(p) for p in PAIRS[:6]]  # some hidden edges, a key of six pairs
    hidden = [(a, b, "causes") for a, b in key]

    drawn_counts = grading.grade_drawn(hidden, sorted({tuple(p) for p in PAIRS}))
    drawn_detail = {
        "pairs": [list(p) for p in sorted({tuple(p) for p in PAIRS})],
        "missing": drawn_counts.missing,
        "reversed": drawn_counts.reversed,
        "extra": drawn_counts.extra,
    }
    graded = grading.grade_graph(key, NODES, PAIRS)
    graph_detail = {
        "response": [list(p) for p in sorted({tuple(p) for p in PAIRS})],
        "missing": graded.missing,
        "reversed": graded.reversed,
        "extra": graded.extra,
    }
    assert len(drawn_detail["pairs"]) == 32
    assert len(graph_detail["response"]) == 32
    assert _size(drawn_detail) < contract.DETAIL_BYTES
    assert _size(graph_detail) < contract.DETAIL_BYTES
