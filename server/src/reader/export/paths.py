"""Archive paths (SRV-EXPORT FR-EXPORT-4, VEC-EXPORT-2): the slug rule, course directories, lesson files and
member-name validity (FR-EXPORT-7)."""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections import Counter
from collections.abc import Iterable
from typing import Final

_KEEP: Final = frozenset(" -_.()")
_SPACES: Final = re.compile(" +")
SLUG_MAX: Final = 60

# FR-EXPORT-4's core paths: a file name, or a directory prefix ending in "/".
CORE: Final = (
    "manifest.json",
    "data/library.json",
    "revisions/",
    "lessons/",
    "notes/",
    "transcripts/",
    "learner/",
    "materials/",
)


def slug(title: str) -> str:
    out = []
    for ch in unicodedata.normalize("NFC", title):
        if ch.isalnum() or unicodedata.category(ch).startswith("M") or ch in _KEEP:
            out.append(ch)
        elif ch.isspace():
            out.append(" ")
        else:
            out.append("_")
    text = _SPACES.sub(" ", "".join(out)).strip(" .")
    return text[:SLUG_MAX].strip(" .") or "untitled"


def course_dirs(courses: Iterable[tuple[uuid.UUID, str]]) -> dict[uuid.UUID, str]:
    """`slug (8 hex)`, or all 32 hex digits for courses whose first 8 collide."""
    items = list(courses)
    short = Counter(course_id.hex[:8] for course_id, _ in items)
    return {
        course_id: f"{slug(title)} ({course_id.hex[:8] if short[course_id.hex[:8]] == 1 else course_id.hex})"
        for course_id, title in items
    }


def lesson_file(ordinal: int, title: str) -> str:
    return f"{ordinal:02d} {slug(title)}"


def owns(prefixes: Iterable[str], path: str) -> bool:
    """A prefix ending in "/" owns that directory; any other prefix names one file."""
    return any(path.startswith(p) if p.endswith("/") else path == p for p in prefixes)


def valid_name(name: str) -> bool:
    """FR-EXPORT-7: relative, "/"-separated, no empty, "." or ".." segment, no backslash, no C0 control."""
    if not name or name.startswith("/") or name.endswith("/") or "\\" in name:
        return False
    if any(ord(ch) < 0x20 for ch in name):
        return False
    return all(segment not in ("", ".", "..") for segment in name.split("/"))
