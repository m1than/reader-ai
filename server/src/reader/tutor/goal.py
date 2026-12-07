"""The learner's goal in the tutor (SRV-TUTOR goal_tutor_revision: FR-TUTOR-23, -24; ADR-0046 D4, D9).

Pure functions: the M3 arm, the cells that may carry the goal, the goal prompt file, the closing question.
Nothing here logs; goal text never leaves the prompt and the stored answer.
"""

from __future__ import annotations

import functools
import hashlib
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from reader.tutor import params
from reader.tutor.answer import ALIAS_TOKEN, LOCATOR_PREFIX, Checked, Source

SYSTEM_PROMPT: Final = Path(__file__).resolve().parent / "prompts" / "answer-v4.md"
# Graded cells and principle cells: M3 never touches an item ADR-0044's A1 counts (ADR-0046 D4).
NO_GOAL_KINDS: Final = frozenset({"diagnostic", "check", "principle_pair"})
# C0 and C1 controls (line breaks among them), the line and the paragraph separator.
_CONTROL: Final = re.compile("[\\x00-\\x1f\\x7f-\\x9f" + chr(0x2028) + chr(0x2029) + "]")
_QUESTION_MARKS: Final = ("?", chr(0xFF1F), chr(0x061F))  # ASCII, fullwidth and Arabic question marks


@dataclass(frozen=True)
class GoalKey:
    """The goal text the prompt carries: the statement and the first use context (empty strings when none)."""

    statement: str
    use_where: str
    use_how: str


def arm(question_id: uuid.UUID | str) -> str:
    """FR-TUTOR-23 (a): `goal` iff the last byte of sha256(the id's lowercase canonical text) is even."""
    digest = hashlib.sha256(str(uuid.UUID(str(question_id))).encode("utf-8")).digest()
    return "goal" if digest[-1] % 2 == 0 else "none"


def framed(question_id: uuid.UUID, switch: str | None = None) -> bool:
    """Whether the switch (and, under `m3`, the arm) lets this question carry a goal."""
    value = params.GOAL_FRAMING if switch is None else switch
    return value == "all" or (value == "m3" and arm(question_id) == "goal")


def cell_allows_goal(kind: str | None) -> bool:
    """No focused cell, or a cell that is neither graded nor a principle cell."""
    return kind is None or kind not in NO_GOAL_KINDS


@functools.cache
def system_prompt() -> tuple[str, str]:
    """answer-v4.md and the sha256 of its bytes (FR-TUTOR-23 e)."""
    data = SYSTEM_PROMPT.read_bytes()
    return data.decode("utf-8"), hashlib.sha256(data).hexdigest()


def closing_question(value: Any, checked: Checked, sent: Sequence[Source]) -> str | None:
    """FR-TUTOR-24: the stripped closing question when it is kept, else None (dropped, never an error)."""
    if not isinstance(value, str) or checked.insufficient:
        return None
    text = value.strip()
    if not text or len(text) > params.CLOSING_QUESTION_CHARS_MAX or _CONTROL.search(text):
        return None
    if not text.endswith(_QUESTION_MARKS):
        return None
    # The gap rule's citation test (FR-TUTOR-8): no span locator and no alias actually sent as a token.
    aliases = {s.alias for s in sent}
    if LOCATOR_PREFIX in text or any(m.group(0) in aliases for m in ALIAS_TOKEN.finditer(text)):
        return None
    return text
