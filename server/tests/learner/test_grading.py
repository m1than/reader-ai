"""SRV-LEARNER grading of machine-graded answers from the key (FR-LEARNER-6). [unit]

@trace FR-LEARNER-6
"""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import need

CHOICE = ("choice", {"type": "choice", "options": ["A", "B", "C"], "correct": 1})
NUMBER = ("number", {"type": "number", "value": 1.0, "tolerance": 0.1})
EXACT = ("exact", {"type": "exact", "values": ["Poisson", "Café"]})
SELF = ("self", {"type": "self", "key": "k"})


def grade(spec: tuple[str, dict[str, Any]], response: Any, verdict: str | None = None) -> str:
    grading = need("reader.learner.grading")
    outcome: str = grading.grade(spec[0], spec[1], response, verdict)
    return outcome


@pytest.mark.parametrize(
    ("spec", "response", "verdict", "outcome"),
    [
        (CHOICE, 1, None, "correct"),
        (CHOICE, 0, None, "wrong"),
        (CHOICE, 9, None, "wrong"),
        (CHOICE, None, None, "skipped"),
        (NUMBER, 1.0, None, "correct"),
        (NUMBER, 0.9, None, "correct"),  # binary64: |0.9 - 1.0| = 0.09999999999999998 <= 0.1
        (NUMBER, 1.1, None, "wrong"),  # binary64: |1.1 - 1.0| = 0.10000000000000009 > 0.1
        (NUMBER, 1, None, "correct"),
        (NUMBER, 2, None, "wrong"),
        (NUMBER, None, None, "skipped"),
        (EXACT, "Poisson", None, "correct"),
        (EXACT, "  Poisson\n", None, "correct"),
        (EXACT, "poisson", None, "wrong"),  # case kept
        (EXACT, "Café", None, "correct"),  # NFC: e + combining acute equals é
        (EXACT, "Pois son", None, "wrong"),
        (SELF, "anything", "correct", "correct"),
        (SELF, 3, "wrong", "wrong"),
        (SELF, None, None, "skipped"),
    ],
)
def test_outcomes(spec: tuple[str, dict[str, Any]], response: Any, verdict: str | None, outcome: str) -> None:
    assert grade(spec, response, verdict) == outcome


@pytest.mark.parametrize(
    ("spec", "response", "verdict"),
    [
        (CHOICE, "1", None),  # type mismatch
        (CHOICE, 1.0, None),
        (CHOICE, True, None),
        (NUMBER, "1.0", None),
        (NUMBER, True, None),
        (NUMBER, float("nan"), None),
        (NUMBER, float("inf"), None),
        (EXACT, 1, None),
        (SELF, "x", None),  # self needs a verdict when answered
        (CHOICE, 1, "correct"),  # a verdict only for self items
    ],
)
def test_refused(spec: tuple[str, dict[str, Any]], response: Any, verdict: str | None) -> None:
    contract = need("reader.learner.contract")
    with pytest.raises(contract.Refused) as refused:
        grade(spec, response, verdict)
    assert refused.value.code == "event_invalid"
