"""The intention body and its texts (SRV-HABIT FR-HABIT-2): one rule for the four texts, and the prefill's
normalisation from SRV-GOAL's WOOP pair (ADR-0046 row 11)."""

from __future__ import annotations

import re
import unicodedata
from datetime import time
from typing import Any, Final
from uuid import UUID

from reader.learner.ids import canonical_uuid

TEXT_CHARS: Final = 120  # bounds.text_chars: a place or a habit stack
WOOP_CHARS: Final = 500  # bounds.woop_chars: SRV-GOAL's cap on obstacle and if_then
REFUSED: Final = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})
_CUE_TIME: Final = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
_KEYS: Final = frozenset({"course_id", "cue_time", "place", "stack", "obstacle", "if_then"})
_REQUIRED: Final = frozenset({"course_id", "cue_time", "place"})


def checked(value: object, limit: int) -> str | None:
    """NFC and white space stripped at both ends; None when not 1..limit characters or a refused category."""
    if not isinstance(value, str):
        return None
    text = unicodedata.normalize("NFC", value).strip()
    if not 1 <= len(text) <= limit or any(unicodedata.category(ch) in REFUSED for ch in text):
        return None
    return text


def prefilled(value: str | None) -> str | None:
    """A goal's text for the form: refused characters removed, cut to the cap, stripped again; None if empty."""
    if value is None:
        return None
    text = unicodedata.normalize("NFC", value).strip()
    text = "".join(ch for ch in text if unicodedata.category(ch) not in REFUSED)
    return text[:WOOP_CHARS].strip() or None


def parse(body: object) -> dict[str, Any] | None:
    """The validated intention: course_id (UUID), cue_time (time), place, stack, obstacle, if_then (text or None).
    None when the body is not exactly these keys with valid values."""
    if not isinstance(body, dict) or not _REQUIRED <= set(body) <= _KEYS:
        return None
    course: UUID | None = canonical_uuid(body["course_id"])
    cue = body["cue_time"]
    place = checked(body["place"], TEXT_CHARS)
    if course is None or not isinstance(cue, str) or not _CUE_TIME.fullmatch(cue) or place is None:
        return None
    values: dict[str, Any] = {"course_id": course, "cue_time": time.fromisoformat(cue), "place": place}
    for key, limit in (("stack", TEXT_CHARS), ("obstacle", WOOP_CHARS), ("if_then", WOOP_CHARS)):
        raw = body.get(key)
        text = None if raw is None else checked(raw, limit)
        if raw is not None and text is None:
            return None
        values[key] = text
    return values
