"""The `prerequisites` stage's pure steps (SRV-PIPELINE FR-PIPELINE-32, -33; ADR-0041 Decision 4).

`parse` validates the model's edge list; `settle` resolves the edges through SRV-KB's registry, drops self,
duplicate, over-cap and cycle-closing ones (FR-KB-3) and finds G1-order conflicts; `proposal` builds the
lesson's concept batch for SRV-KB `propose`. Nothing here reads text other than ids; an invalid candidate is
counted, never stored.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from reader.kb.registry import BATCH_ITEMS, Registry, acyclic, is_concept_id, resolve
from reader.pipeline.reports import ITEMS_MAX, invalid
from reader.pipeline.source import Span

PER_CONCEPT: Final = 5  # graded_revision bounds.prerequisites_per_concept


@dataclass(frozen=True)
class Candidate:
    from_: str
    to: str
    source: str | None  # a span id of the lesson's source, or None

    def as_json(self) -> dict[str, Any]:
        return {"from": self.from_, "to": self.to, "source": self.source}

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Candidate:
        return cls(str(data["from"]), str(data["to"]), data.get("source"))


@dataclass(frozen=True)
class Parsed:
    edges: tuple[Candidate, ...]
    invalid: int


@dataclass(frozen=True)
class Later:
    """A later lesson of the course and the `teaches` of its current revision."""

    lesson_id: str
    ordinal: int
    teaches: tuple[str, ...]


@dataclass(frozen=True)
class Settled:
    kept: tuple[Candidate, ...]  # resolved ends
    dropped: tuple[tuple[str, str, str], ...]  # (from, to, reason), resolved ends
    order_conflicts: tuple[tuple[str, str, str, int], ...]  # (from, to, lesson_id, ordinal)


@dataclass(frozen=True)
class Proposal:
    concepts: tuple[tuple[str, str], ...]  # (id, label), sorted
    edges: tuple[tuple[str, str, str | None], ...]  # (concept, requires, source)
    unproposed: tuple[str, ...]


def parse(raw: Any, teaches: Sequence[str], aliases: Mapping[str, Span]) -> Parsed:
    """FR-PIPELINE-32: `{"edges": [...]}` with at most ITEMS_MAX items, else output_invalid."""
    edges = raw.get("edges") if isinstance(raw, dict) else None
    if not isinstance(edges, list) or len(edges) > ITEMS_MAX:
        raise invalid()
    taught = set(teaches)
    kept: list[Candidate] = []
    bad = 0
    for item in edges:
        start = item.get("from") if isinstance(item, dict) else None
        end = item.get("to") if isinstance(item, dict) else None
        if not (isinstance(start, str) and start in taught and isinstance(end, str) and is_concept_id(end)):
            bad += 1
            continue
        source = item.get("source")
        alias = source.get("span") if isinstance(source, dict) else None
        span = aliases.get(alias) if isinstance(alias, str) else None
        kept.append(Candidate(start, end, None if span is None else span.span_id))
    return Parsed(tuple(kept), bad)


def _canon(registry: Registry, concept: str) -> str:
    return resolve(registry, concept) or concept


def settle(
    edges: Iterable[Candidate], registry: Registry, teaches: Sequence[str], later: Sequence[Later]
) -> Settled:
    """The registry pass: resolution, then in candidate order self, duplicate, over-cap and cycle drops."""
    kept: list[Candidate] = []
    dropped: list[tuple[str, str, str]] = []
    pairs: set[tuple[str, str]] = set()
    per: dict[str, int] = {}
    base = sorted(registry.requires)
    for edge in edges:
        a, b = _canon(registry, edge.from_), _canon(registry, edge.to)
        reason: str | None = None
        if a == b:
            reason = "self"
        elif (a, b) in pairs:
            reason = "duplicate"
        elif per.get(a, 0) >= PER_CONCEPT:
            reason = "over_cap"
        elif acyclic([*base, *sorted(pairs)], [(a, b)])[1]:
            reason = "cycle"
        if reason is not None:
            dropped.append((a, b, reason))
            continue
        kept.append(Candidate(a, b, edge.source))
        pairs.add((a, b))
        per[a] = per.get(a, 0) + 1
    own = {_canon(registry, c) for c in teaches}
    ordered = sorted(later, key=lambda lesson: (lesson.ordinal, lesson.lesson_id))
    taught_later = [(lesson, {_canon(registry, c) for c in lesson.teaches}) for lesson in ordered]
    conflicts: list[tuple[str, str, str, int]] = []
    for edge in kept:
        if edge.to in own:
            continue
        first = next((lesson for lesson, taught in taught_later if edge.to in taught), None)
        if first is not None:
            conflicts.append((edge.from_, edge.to, first.lesson_id, first.ordinal))
    return Settled(tuple(kept), tuple(dropped), tuple(conflicts))


def label(concept: str) -> str:
    """graded_revision P6: `con:double-spend` → `double spend`."""
    return concept.removeprefix("con:").replace("-", " ")


def proposal(
    settled: Settled, registry: Registry, teaches: Sequence[str], items: Sequence[str]
) -> Proposal | None:
    """FR-PIPELINE-33: the new concepts (teaches, item concepts, kept edge ends) and the new edges; None when
    nothing is new. Recall-only concepts are cut from the end when the batch would pass SRV-KB's bound."""
    core = {*teaches, *(e.from_ for e in settled.kept), *(e.to for e in settled.kept)}
    new = sorted({c for c in (*core, *items) if is_concept_id(c) and resolve(registry, c) is None})
    edges = tuple((e.from_, e.to, e.source) for e in settled.kept if (e.from_, e.to) not in registry.requires)
    unproposed: list[str] = []
    # A non-core new concept is recall-only: the pretest and check rules passed, so their concepts are taught.
    while len(new) + len(edges) > BATCH_ITEMS:
        cut = next((c for c in reversed(new) if c not in core), None)
        if cut is None:  # unreachable: teaches and edges give at most 110 items
            break
        new.remove(cut)
        unproposed.insert(0, cut)
    if not new and not edges:
        return None
    return Proposal(tuple((c, label(c)) for c in new), edges, tuple(unproposed))
