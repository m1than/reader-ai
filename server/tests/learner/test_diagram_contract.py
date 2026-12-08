"""SRV-LEARNER event contract for the diagram kinds and graph responses (FR-LEARNER-5, FR-LEARNER-26). [unit]

Red until `reader.learner.contract` knows `diagram_shown` and `diagram_drawn` (ADR-0047 D2, D3, D6).

@trace FR-LEARNER-5 FR-LEARNER-26
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

from .conftest import need

SID = str(uuid.uuid4())
NODE = "n" * 32
DIA = "dia:fork"


def ev(kind: str, **fields: Any) -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "kind": kind, "session_id": SID, **fields}


def drawn(pairs: list[list[str]], **fields: Any) -> dict[str, Any]:
    raw = {"kind": "diagram_drawn", "session_id": SID, "cell_id": "f01-explain", "diagram_id": DIA}
    raw["pairs"] = pairs
    raw.update(fields)
    return raw


def shown(**fields: Any) -> dict[str, Any]:
    raw = {"kind": "diagram_shown", "session_id": SID, "cell_id": "f01-explain", "diagram_id": DIA}
    raw.update(fields)
    return raw


VALID = [
    shown(),
    shown(client={"revisions": 3}),
    drawn([]),
    drawn([["a", "b"], ["b", "c"]], client={"unbound_arrows": 0, "undirected_arrows": 1, "free_texts": 2}),
]


@pytest.mark.parametrize("raw", VALID)
def test_valid_diagram_items_parse_without_a_client_id(raw: dict[str, Any]) -> None:
    contract = need("reader.learner.contract")
    parsed = contract.parse(raw)  # the server derives the id; the client sends none (FR-LEARNER-26)
    assert parsed.kind == raw["kind"]


INVALID = [
    ("an id on a diagram kind", shown(id=str(uuid.uuid4()))),
    ("client count 501", drawn([], client={"unbound_arrows": 501})),
    ("boolean count", drawn([], client={"free_texts": True})),
    ("count on diagram_shown", shown(client={"free_texts": 1})),
    ("33 pairs", drawn([["a", "b"]] * 33)),
    ("a three-string pair", drawn([["a", "b", "c"]])),
    ("a 33-character node id", drawn([[NODE + "x", "b"]])),
    ("diagram_role sent by the client", shown(diagram_role="worked")),
    ("rules_version sent by the client", drawn([], rules_version=2)),
]


@pytest.mark.parametrize(("name", "raw"), INVALID, ids=[n for n, _ in INVALID])
def test_invalid_diagram_items_are_event_invalid(name: str, raw: dict[str, Any]) -> None:
    contract = need("reader.learner.contract")
    with pytest.raises(contract.Refused) as refused:
        contract.parse(raw)
    assert refused.value.code == "event_invalid"


def test_answer_response_admits_a_list_of_pairs_before_addressing() -> None:
    contract = need("reader.learner.contract")
    parsed = contract.parse(ev("answer", cell_id="f01-check", item_id="k5", response=[["a", "b"]]))
    assert parsed.kind == "answer"


def test_largest_valid_diagram_detail_fits_the_detail_bound() -> None:
    contract = need("reader.learner.contract")
    pairs = [[NODE, NODE[:31] + str(i % 10)] for i in range(32)]
    big = drawn(pairs, client={"unbound_arrows": 500, "undirected_arrows": 500, "free_texts": 500})
    parsed = contract.parse(big)
    assert len(contract.detail_bytes(parsed)) <= contract.DETAIL_BYTES
    assert json.loads(contract.detail_bytes(parsed))  # a JSON document
