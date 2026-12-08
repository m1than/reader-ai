"""Grading of an answer from the item's key (SRV-LEARNER FR-LEARNER-6). No model is called (ADR-0041)."""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from reader.learner.contract import EXACT_CHARS, NUMBER_ABS_MAX, VERDICTS, Refused, response_shape_ok

CHOICE_MAX: Final = 9  # FR-LESSON-33: 2..10 options
RESPONSE_PAIRS_MAX: Final = 32  # ADR-0047 D3: bounds.response_pairs_max
Pair = tuple[str, str]


@dataclass(frozen=True)
class GraphGrade:
    """FR-LEARNER-6: `outcome` is correct, wrong or skipped; `refused` names the code, nothing is recorded."""

    outcome: str | None
    refused: str | None = None
    missing: int = 0
    reversed: int = 0
    extra: int = 0
    attempt: int | None = None


@dataclass(frozen=True)
class Counts:
    missing: int
    reversed: int
    extra: int


def _counts(key: set[Pair], response: set[Pair]) -> Counts:
    """FR-LEARNER-6: reversed counts (a, b) in K minus S with (b, a) in S minus K; the rest follow."""
    reversed_ = sum(1 for a, b in key - response if (b, a) in response - key)
    missing = len(key - response) - reversed_
    extra = len(response - key) - reversed_
    return Counts(missing=missing, reversed=reversed_, extra=extra)


def grade_graph(key: Iterable[Pair], nodes: Iterable[str], response: Sequence[Pair] | None) -> GraphGrade:
    """FR-LEARNER-6 (pure): a graph answer against its key (`Item.graph`); refusals as the contract."""
    key_set = {(a, b) for a, b in key}
    if not response:  # null, absent or empty: skipped, with the key's size as missing
        return GraphGrade(outcome="skipped", missing=len(key_set))
    if len(response) > RESPONSE_PAIRS_MAX:
        return GraphGrade(outcome=None, refused="pairs_too_many")
    known = set(nodes)
    for a, b in response:
        if a not in known or b not in known:
            return GraphGrade(outcome=None, refused="pair_unknown_node")
        if a == b:
            return GraphGrade(outcome=None, refused="pair_self_loop")
    got = {(a, b) for a, b in response}
    counts = _counts(key_set, got)
    return GraphGrade(
        outcome="correct" if got == key_set else "wrong",
        missing=counts.missing,
        reversed=counts.reversed,
        extra=counts.extra,
    )


def grade_drawn(hidden: Iterable[tuple[str, str, str]], drawn: Sequence[Pair]) -> Counts:
    """FR-LEARNER-26 and ADR-0047 D6 (pure): the drawn pairs against the edges a view hid.

    A contrasts edge is an undirected pair unless a hidden directed edge joins its nodes (either way); drawn
    pairs first match the directed pairs exactly, then each undirected pair takes one remaining drawn pair in
    either direction."""
    edges = list(hidden)
    directed = {(a, b) for a, b, rel in edges if rel != "contrasts"}
    undirected = {
        frozenset((a, b))
        for a, b, rel in edges
        if rel == "contrasts" and (a, b) not in directed and (b, a) not in directed
    }
    got = {(a, b) for a, b in drawn}
    left_key = directed - got
    left_got = got - directed
    unmatched = 0
    for pair in sorted(undirected, key=sorted):
        options = sorted(p for p in left_got if frozenset(p) == pair)
        if options:
            left_got.discard(options[0])
        else:
            unmatched += 1
    counts = _counts(left_key, left_got)
    return Counts(missing=counts.missing + unmatched, reversed=counts.reversed, extra=counts.extra)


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
