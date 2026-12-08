"""SRV-KB revision 2, pure part: sector ids (FR-KB-13), the bounds and per-origin data of findings (FR-KB-14,
-18), the finding input shape, and the book turned around (FR-KB-19)."""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

SECTOR_ID: Final = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*(?:/[a-z0-9]+(?:-[a-z0-9]+)*){0,2}")
SECTOR_ID_CHARS: Final = 96
SECTOR_TITLE_CHARS: Final = 200
FINDING_CHARS: Final = 240
CITATIONS_PER_FINDING: Final = 8
SECTORS_PER_FINDING: Final = 4
CONCEPTS_PER_FINDING: Final = 10
CARD_CITES: Final = 3
CARD_NEXT: Final = 5
LIST_MAX: Final = 200
CELL_CHARS: Final = 128
KINDS: Final = ("conclusion", "tradeoff", "decision", "measurement", "definition", "erratum", "open_question")
LINK_TYPES: Final = ("supports", "contradicts", "supersedes", "depends_on")
ORIGINS: Final = ("pipeline", "tutor", "learner", "mcp")
INITIAL_STATUS: Final = {
    "pipeline": "proposed",
    "mcp": "proposed",
    "tutor": "reviewed",
    "learner": "reviewed",
}
AUTHOR: Final = {"pipeline": "agent", "mcp": "agent", "tutor": "learner", "learner": "learner"}
# what add_sectors accepts; `finding` is written by findings only
SECTOR_ORIGINS: Final = ("taxonomy", "user")


def is_sector_id(s: str) -> bool:
    return isinstance(s, str) and len(s) <= SECTOR_ID_CHARS and SECTOR_ID.fullmatch(s) is not None


def parent(s: str) -> str | None:
    head, sep, _ = s.rpartition("/")
    return head if sep else None


def lineage(s: str) -> list[str]:
    """The sector and its ancestors, top first: `a/b/c` → [a, a/b, a/b/c]."""
    parts = s.split("/")
    return ["/".join(parts[: i + 1]) for i in range(len(parts))]


def storable(s: str) -> bool:
    """Postgres text holds no U+0000, and the driver sends UTF-8 (a lone surrogate is not encodable)."""
    try:
        s.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in s


def clean(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()


@dataclass(frozen=True)
class NewFinding:
    kind: str
    body: str
    origin: str
    citations: Sequence[str]
    sectors: Sequence[str]
    concepts: Sequence[str] = ()
    verified: bool = False
    credibility: int | None = None
    lesson_id: uuid.UUID | None = None
    cell_id: str | None = None


def shape_ok(new: NewFinding) -> bool:
    """FR-KB-14's refusals that need no database."""
    body = clean(new.body) if isinstance(new.body, str) else ""
    cites, sectors, concepts = list(new.citations), list(new.sectors), list(new.concepts)
    return (
        new.kind in KINDS
        and new.origin in ORIGINS
        and 0 < len(body) <= FINDING_CHARS
        and storable(body)
        and 0 < len(cites) <= CITATIONS_PER_FINDING
        and all(isinstance(c, str) and storable(c) for c in cites)
        and len(set(cites)) == len(cites)
        and 0 < len(sectors) <= SECTORS_PER_FINDING
        and all(is_sector_id(s) for s in sectors)
        and len(set(sectors)) == len(sectors)
        and len(concepts) <= CONCEPTS_PER_FINDING
        and all(isinstance(c, str) and storable(c) for c in concepts)
        and (not new.verified or new.origin == "pipeline")
        and isinstance(new.verified, bool)
        and (new.credibility is None or (type(new.credibility) is int and 1 <= new.credibility <= 6))
        and (new.cell_id is None or (new.lesson_id is not None and isinstance(new.cell_id, str)
                                     and 0 < len(new.cell_id) <= CELL_CHARS and storable(new.cell_id)))
    )


# ---- FR-KB-19: the book turned around ----


@dataclass(frozen=True)
class Section:
    seq: int
    level: int
    title: str
    page: int | None


@dataclass(frozen=True)
class Cited:
    """One active finding as `turn` sees it: its cited pages in the material, sectors, canonical concepts."""

    pages: frozenset[int]
    sectors: tuple[str, ...]
    concepts: tuple[str, ...]


@dataclass(frozen=True)
class Missing:
    concept: str
    sectors: tuple[str, ...]


@dataclass(frozen=True)
class Turned:
    seq: int
    level: int
    title: str
    pages: tuple[int, int] | None
    findings: int
    sectors: tuple[str, ...]
    concepts: tuple[str, ...]
    mark: str
    missing: tuple[Missing, ...] = field(default=())


def ranges(sections: Sequence[Section], last_page: int) -> list[tuple[int, int] | None]:
    """Section i with page p covers p..max(p, q - 1), q the page of the next entry with level <= its
    level and a page >= p; last_page when none. Without a page: None."""
    out: list[tuple[int, int] | None] = []
    for i, s in enumerate(sections):
        if s.page is None:
            out.append(None)
            continue
        q = next((t.page for t in sections[i + 1:] if t.level <= s.level and t.page is not None
                  and t.page >= s.page), None)
        out.append((s.page, last_page if q is None else max(s.page, q - 1)))
    return out


def turn(
    sections: Sequence[Section],
    last_page: int,
    findings: Iterable[Cited],
    states: Mapping[str, str],
    requires: Iterable[tuple[str, str]],
    concept_sectors: Mapping[str, Sequence[str]],
) -> list[Turned]:
    found = list(findings)
    needs: dict[str, set[str]] = {}
    for a, b in requires:
        needs.setdefault(a, set()).add(b)
    out: list[Turned] = []
    for s, span in zip(sections, ranges(sections, last_page), strict=True):
        hits = [] if span is None else [f for f in found if any(span[0] <= p <= span[1] for p in f.pages)]
        sectors = tuple(sorted({x for f in hits for x in f.sectors}))
        concepts = tuple(sorted({c for f in hits for c in f.concepts}))
        own = set(concepts)
        lacking = sorted({b for c in concepts for b in needs.get(c, ())
                          if b not in own and states.get(b, "new") != "mastered"})
        missing = tuple(Missing(b, tuple(sorted(set(concept_sectors.get(b, ()))))) for b in lacking)
        if not hits:
            mark = "no_findings"
        elif not concepts:
            mark = "no_concepts"
        elif all(states.get(c, "new") == "mastered" for c in concepts):
            mark = "skim"
        elif lacking:
            mark = "prerequisite"
        else:
            mark = "read"
        out.append(Turned(s.seq, s.level, s.title, span, len(hits), sectors, concepts, mark,
                          missing if mark == "prerequisite" else ()))
    return out
