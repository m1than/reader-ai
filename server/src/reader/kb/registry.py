"""SRV-KB pure functions: concept ids (FR-KB-1), alias normalization (FR-KB-2), the cycle check (FR-KB-3)
and the registry view over approved batches (FR-KB-4)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

Pair = tuple[str, str]

CONCEPT_ID: Final = re.compile(r"con:[a-z0-9]+(?:-[a-z0-9]+)*")
CONCEPT_ID_CHARS: Final = 64  # bounds.concept_id
LABEL_CHARS: Final = 200  # bounds.label_chars
ALIAS_CHARS: Final = 200  # bounds.alias_chars
SOURCE_CHARS: Final = 500  # bounds.source_chars
BATCH_ITEMS: Final = 200  # bounds.batch_items


def is_concept_id(s: str) -> bool:
    return len(s) <= CONCEPT_ID_CHARS and CONCEPT_ID.fullmatch(s) is not None


def normalize(term: str) -> str:
    """NFC(casefold(NFC(term))), white space (str.split) collapsed to one space; idempotent."""
    folded = unicodedata.normalize("NFC", unicodedata.normalize("NFC", term).casefold())
    return " ".join(folded.split())


def _closes(out: Mapping[str, set[str]], a: str, b: str) -> bool:
    """True if adding a -> b closes a cycle: a = b, or a is reachable from b (REF-KB-3)."""
    seen: set[str] = set()
    stack = [b]
    while stack:
        n = stack.pop()
        if n == a:
            return True
        if n not in seen:
            seen.add(n)
            stack.extend(out.get(n, ()))
    return False


def _fold(out: dict[str, set[str]], a: str, b: str) -> bool:
    """Adds a -> b unless it closes a cycle; True if kept (an edge already present is kept)."""
    if b in out.get(a, ()):
        return True
    if _closes(out, a, b):
        return False
    out.setdefault(a, set()).add(b)
    return True


def acyclic(edges: Iterable[Pair], candidates: Sequence[Pair]) -> tuple[tuple[Pair, ...], tuple[Pair, ...]]:
    """FR-KB-3: (kept, dropped), each in the candidates' order."""
    out: dict[str, set[str]] = {}
    for a, b in edges:
        out.setdefault(a, set()).add(b)
    kept: list[Pair] = []
    dropped: list[Pair] = []
    for pair in candidates:
        (kept if _fold(out, *pair) else dropped).append(pair)
    return tuple(kept), tuple(dropped)


@dataclass(frozen=True)
class Batch:
    version: int
    concepts: tuple[Pair, ...]  # (id, label)
    aliases: tuple[Pair, ...]  # (alias, target id)
    edges: tuple[Pair, ...]  # (concept id, requires id)


@dataclass(frozen=True)
class Drop:
    version: int
    kind: str  # concept | alias | edge
    item: str | Pair
    reason: str  # duplicate | unknown | conflict | cycle


@dataclass(frozen=True)
class Registry:
    version: int
    concepts: Mapping[str, str]
    canonical: Mapping[str, str]
    aliases: Mapping[str, str]
    requires: frozenset[Pair]
    dropped: tuple[Drop, ...]


def _alias(key: str, target: str, canonical: dict[str, str], aliases: dict[str, str]) -> str | None:
    """FR-KB-4 rules (b)-(d) for one alias; the drop reason, or None when applied (or a no-op)."""
    if target not in canonical:
        return "unknown"
    root = canonical[target]
    if is_concept_id(key):
        if key not in canonical:
            return "unknown"
        if root == key:
            return "cycle"
        if canonical[key] != key:
            return None if canonical[key] == root else "conflict"
        for i, c in canonical.items():
            if c == key:
                canonical[i] = root
        for k, c in aliases.items():
            if c == key:
                aliases[k] = root
        return None
    if key in aliases:
        return None if aliases[key] == root else "conflict"
    aliases[key] = root
    return None


def view(batches: Iterable[Batch]) -> Registry:
    """FR-KB-4: the registry of the approved batches, applied in version order in two passes."""
    ordered = sorted(batches, key=lambda b: b.version)
    concepts: dict[str, str] = {}
    canonical: dict[str, str] = {}
    aliases: dict[str, str] = {}
    dropped: list[Drop] = []
    for b in ordered:
        for cid, label in sorted(b.concepts):
            if cid in concepts:
                dropped.append(Drop(b.version, "concept", cid, "duplicate"))
            else:
                concepts[cid], canonical[cid] = label, cid
        for key, target in sorted((normalize(k), t) for k, t in b.aliases):
            reason = _alias(key, target, canonical, aliases)
            if reason is not None:
                dropped.append(Drop(b.version, "alias", key, reason))
    out: dict[str, set[str]] = {}
    requires: set[Pair] = set()
    for b in ordered:
        for a, c in sorted(b.edges):
            if a not in canonical or c not in canonical:
                dropped.append(Drop(b.version, "edge", (a, c), "unknown"))
            elif _fold(out, canonical[a], canonical[c]):
                requires.add((canonical[a], canonical[c]))
            else:
                dropped.append(Drop(b.version, "edge", (a, c), "cycle"))
    return Registry(
        version=ordered[-1].version if ordered else 0,
        concepts=concepts,
        canonical=canonical,
        aliases=aliases,
        requires=frozenset(requires),
        dropped=tuple(dropped),
    )


def resolve(registry: Registry, term: str) -> str | None:
    """The canonical id of a known `con:` id or of an alias (by exact id or alias, ADR-0041 Decision 1)."""
    if term in registry.canonical:
        return registry.canonical[term]
    return registry.aliases.get(normalize(term))
