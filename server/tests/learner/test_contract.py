"""SRV-LEARNER event contract as data (FR-LEARNER-5, item shape). [unit]

@trace FR-LEARNER-5
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

from .conftest import need

SID = str(uuid.uuid4())


def ev(kind: str, **fields: Any) -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "kind": kind, "session_id": SID, **fields}


VALID = [
    ev("answer", cell_id="f01-check", item_id="k1", response=0),
    ev("answer", cell_id="f01-check", item_id="k1"),
    ev("answer", cell_id="f01-check", item_id="k1", response=None),
    ev("answer", cell_id="f01-check", item_id="k2", response=1e15, serve_id=str(uuid.uuid4())),
    ev(
        "answer",
        cell_id="f01-check",
        item_id="k3",
        response="Poisson",
        client={"started_at": "2026-12-05T10:00:00Z"},
    ),
    ev(
        "answer",
        cell_id="f01-check",
        item_id="k4",
        response="x",
        self_verdict="correct",
        client={"revisions": 10000},
    ),
    ev("recall_rating", cell_id="f01-recall", rating="good"),
    ev("recall_rating", cell_id="f01-recall", rating="again", item_id="f01-recall"),
    ev("lab_run", cell_id="f01-lab", passed=True),
    ev("lab_run", cell_id="f01-lab"),
    ev("dispute", statement_id="a" * 64, reason="Ответ был верным"),
    ev("decline", route_id="b" * 64),
]

INVALID = [
    ("missing id", {"kind": "answer", "session_id": SID, "cell_id": "c", "item_id": "k"}),
    ("version-5 id", {**ev("decline", route_id="b" * 64), "id": str(uuid.uuid5(uuid.NAMESPACE_URL, "x"))}),
    ("uppercase id", {**ev("decline", route_id="b" * 64), "id": str(uuid.uuid4()).upper()}),
    ("bad session id", {**ev("decline", route_id="b" * 64), "session_id": "nope"}),
    ("server kind", ev("serve", cell_id="c", item_id="k")),
    ("session_end kind", ev("session_end")),
    ("unknown key", ev("decline", route_id="b" * 64, colour="red")),
    *[
        (f"forbidden {k}", ev("answer", cell_id="c", item_id="k", response=0, **{k: v}))
        for k, v in [
            ("seq", 1),
            ("recorded_at", "2026-01-01T00:00:00Z"),
            ("attempt", 1),
            ("outcome", "correct"),
            ("served_as", "recheck"),
            ("session_kind", "review"),
            ("concepts", ["con:a"]),
            ("lesson_id", str(uuid.uuid4())),
            ("revision_sha256", "a" * 64),
            ("course_id", SID),
            ("cell_kind", "check"),
            ("answer_type", "choice"),
            ("skill", "A1"),
            ("skills_version", 1),
            ("facet", "far"),
            ("far_label", "x"),
        ]
    ],
    ("cell id shape", ev("answer", cell_id="bad id", item_id="k", response=0)),
    ("cell id too long", ev("answer", cell_id="c" * 65, item_id="k", response=0)),
    ("item id too long", ev("answer", cell_id="c", item_id="k" * 65, response=0)),
    ("bool response", ev("answer", cell_id="c", item_id="k", response=True)),
    ("number above 1e15", ev("answer", cell_id="c", item_id="k", response=1.0000001e15)),
    ("exact too long", ev("answer", cell_id="c", item_id="k", response="x" * 201)),
    ("list response", ev("answer", cell_id="c", item_id="k", response=[1])),
    ("bad verdict", ev("answer", cell_id="c", item_id="k", response="x", self_verdict="maybe")),
    ("bad serve id", ev("answer", cell_id="c", item_id="k", response=0, serve_id="x")),
    ("bad rating", ev("recall_rating", cell_id="c", rating="perfect")),
    ("rating item differs", ev("recall_rating", cell_id="c", rating="good", item_id="d")),
    ("lab passed not bool", ev("lab_run", cell_id="c", passed="yes")),
    ("reason too long", ev("dispute", statement_id="a" * 64, reason="x" * 501)),
    ("statement id shape", ev("dispute", statement_id="A" * 64)),
    ("route id shape", ev("decline", route_id="b" * 63)),
    ("client not object", ev("decline", route_id="b" * 64, client="now")),
    ("client unknown key", ev("decline", route_id="b" * 64, client={"tz": "x"})),
    ("client time too long", ev("decline", route_id="b" * 64, client={"started_at": "2" * 65})),
    ("client time not RFC 3339", ev("decline", route_id="b" * 64, client={"started_at": "yesterday"})),
    ("revisions bool", ev("decline", route_id="b" * 64, client={"revisions": True})),
    ("revisions too high", ev("decline", route_id="b" * 64, client={"revisions": 10001})),
    ("revisions negative", ev("decline", route_id="b" * 64, client={"revisions": -1})),
]


@pytest.mark.parametrize("raw", VALID)
def test_valid_items_parse(raw: dict[str, Any]) -> None:
    contract = need("reader.learner.contract")
    parsed = contract.parse(raw)
    assert (str(parsed.id), parsed.kind, str(parsed.session_id)) == (
        raw["id"],
        raw["kind"],
        raw["session_id"],
    )


@pytest.mark.parametrize(("name", "raw"), INVALID, ids=[n for n, _ in INVALID])
def test_invalid_items_are_event_invalid(name: str, raw: dict[str, Any]) -> None:
    contract = need("reader.learner.contract")
    with pytest.raises(contract.Refused) as refused:
        contract.parse(raw)
    assert refused.value.code == "event_invalid"


def _nested(depth: int) -> list[Any]:
    value: list[Any] = []
    for _ in range(depth - 1):
        value = [value]
    return value


BAD_STRINGS = [
    ("rating list", ev("recall_rating", cell_id="c", rating=[])),
    ("verdict object", ev("answer", cell_id="c", item_id="k", response="x", self_verdict={})),
    ("400-digit response", ev("answer", cell_id="c", item_id="k", response=int("9" * 400))),
    ("NUL in response", ev("answer", cell_id="c", item_id="k", response="x\u0000y")),
    ("surrogate in response", ev("answer", cell_id="c", item_id="k", response="x\ud800")),
    ("NUL in item id", ev("answer", cell_id="c", item_id="k\u0000", response=0)),
    ("surrogate in item id", ev("answer", cell_id="c", item_id="k\ud800", response=0)),
    ("NUL in reason", ev("dispute", statement_id="a" * 64, reason="a\u0000")),
    ("surrogate in id", {**ev("decline", route_id="b" * 64), "id": "\ud800"}),
    ("rating object", ev("recall_rating", cell_id="c", rating={"x": 1})),
    ("response nested 600 deep", ev("answer", cell_id="c", item_id="k", response=_nested(600))),
    ("client nested 600 deep", ev("decline", route_id="b" * 64, client=_nested(600))),
]


@pytest.mark.parametrize(("name", "raw"), BAD_STRINGS, ids=[n for n, _ in BAD_STRINGS])
def test_unstorable_or_mistyped_values_are_event_invalid(name: str, raw: dict[str, Any]) -> None:
    contract = need("reader.learner.contract")
    with pytest.raises(contract.Refused) as refused:
        contract.parse(raw)
    assert refused.value.code == "event_invalid"


def test_grading_handles_huge_integers() -> None:
    contract = need("reader.learner.contract")
    grading = need("reader.learner.grading")
    with pytest.raises(contract.Refused):
        grading.grade("number", {"type": "number", "value": 1, "tolerance": 0}, int("9" * 400), None)


@pytest.mark.parametrize("response", [10, -1])
def test_choice_range_is_checked_with_the_item_type(response: int) -> None:
    """10 and -1 are valid number responses, so the choice range applies once the item is known."""
    contract = need("reader.learner.contract")
    grading = need("reader.learner.grading")
    raw = ev("answer", cell_id="c", item_id="k", response=response)
    assert contract.parse(raw).response == response
    with pytest.raises(contract.Refused) as refused:
        grading.grade("choice", {"type": "choice", "options": ["A", "B"], "correct": 0}, response, None)
    assert refused.value.code == "event_invalid"


def test_largest_valid_detail_fits() -> None:
    """Every string at its bound in control characters (6 bytes each, JSON-escaped) stays under 4096 bytes."""
    contract = need("reader.learner.contract")
    client = {
        "started_at": "2026-12-05T10:00:00.123456789+04:00",
        "ended_at": "2026-12-05T10:00:00.123456789+04:00",
        "revisions": 10000,
    }
    worst = [
        ev(
            "answer",
            cell_id="c" * 64,
            item_id="\x01" * 64,
            response="\x01" * 200,
            self_verdict="correct",
            client=client,
        ),
        ev("dispute", statement_id="a" * 64, reason="\x01" * 500, client=client),
        ev("recall_rating", cell_id="c" * 64, rating="again", client=client),
        ev("lab_run", cell_id="c" * 64, passed=False, client=client),
    ]
    for raw in worst:
        detail = contract.detail_bytes(contract.parse(raw))
        assert len(detail) < 4096, (raw["kind"], len(detail))
        assert json.loads(detail) == json.loads(json.dumps(json.loads(detail), sort_keys=True))
