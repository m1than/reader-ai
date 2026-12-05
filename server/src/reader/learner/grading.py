"""Grading of an answer from the item's key (SRV-LEARNER FR-LEARNER-6). No model is called (ADR-0041)."""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Mapping
from typing import Any, Final

from reader.learner.contract import EXACT_CHARS, NUMBER_ABS_MAX, VERDICTS, Refused, response_shape_ok

CHOICE_MAX: Final = 9  # FR-LESSON-33: 2..10 options


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return abs(value) <= NUMBER_ABS_MAX and math.isfinite(value)  # the bound first: a huge int overflows


def _exact(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()


def grade(answer_type: str, key: Mapping[str, Any] | None, response: Any, verdict: str | None) -> str:
    """`skipped`, `correct` or `wrong`; Refused('event_invalid') when the response or verdict does not fit."""
    if not response_shape_ok(response):
        raise Refused("event_invalid")
    if response is None:
        if verdict is not None:
            raise Refused("event_invalid")
        return "skipped"
    if answer_type == "self":
        if verdict not in VERDICTS:
            raise Refused("event_invalid")
        return str(verdict)
    if verdict is not None or key is None:
        raise Refused("event_invalid")
    if answer_type == "choice":
        if not _is_int(response) or not 0 <= response <= CHOICE_MAX:
            raise Refused("event_invalid")
        return "correct" if response == key["correct"] else "wrong"
    if answer_type == "number":
        if not _number(response):
            raise Refused("event_invalid")
        ok = abs(float(response) - float(key["value"])) <= float(key["tolerance"])
        return "correct" if ok else "wrong"
    if answer_type == "exact":
        if not isinstance(response, str) or len(response) > EXACT_CHARS:
            raise Refused("event_invalid")
        return "correct" if _exact(response) in {_exact(v) for v in key["values"]} else "wrong"
    raise Refused("event_invalid")
