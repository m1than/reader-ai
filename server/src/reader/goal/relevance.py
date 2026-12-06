"""Goal relevance (SRV-GOAL FR-GOAL-16, ADR-0046 D1, VEC-GOAL-7): derived, never stored. Pure. No state rule,
count, cap or eligibility reads it (ADR-0046 Forbidden)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Relevance:
    focus_concepts: frozenset[str]
    needed_concepts: frozenset[str]
    relevant: frozenset[str]


def relevance(
    focus: Iterable[Any], teaches: Callable[[Any], Iterable[str]], requires: Mapping[str, Iterable[str]]
) -> Relevance:
    """focus_concepts = the union of the focus lessons' teaches; needed = every concept reachable by one or
    more `requires` edges (cycle safe, no subtraction); relevant = their union."""
    focus_concepts = frozenset(c for lesson in focus for c in teaches(lesson))
    needed: set[str] = set()
    frontier = [r for c in focus_concepts for r in requires.get(c, ())]
    while frontier:
        concept = frontier.pop()
        if concept in needed:
            continue
        needed.add(concept)
        frontier.extend(requires.get(concept, ()))
    return Relevance(focus_concepts, frozenset(needed), focus_concepts | needed)
