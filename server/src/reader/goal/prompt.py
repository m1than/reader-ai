"""The intake call's prompts (SRV-GOAL FR-GOAL-6, FR-GOAL-7): the system prompt file (VEC-GOAL-2) and the
user prompt, one JSON object whose learner and course values are JSON strings. No chip, form value, lesson id,
lesson text or source text is ever sent."""

from __future__ import annotations

import functools
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from reader.goal.script import Slot

PROMPT_FILE: Final = Path(__file__).resolve().parent / "prompts" / "intake-v1.md"


@functools.cache
def system_text() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8")


def build(
    task: str,
    language: str,
    course_title: str,
    transcript: Sequence[Mapping[str, Any]],
    slot: Slot | None = None,
    probes_left: int = 0,
) -> str:
    """`task` "probe" (with `slot`) or "summary"; `transcript` items carry exactly slot, asked, answer."""
    if task not in ("probe", "summary") or (task == "probe") != (slot is not None):
        raise ValueError("a probe prompt needs its slot, a summary prompt none")
    body: dict[str, Any] = {
        "task": task,
        "language": language,
        "course_title": str(course_title),
        "transcript": [
            {"slot": str(t["slot"]), "asked": str(t["asked"]), "answer": str(t["answer"])} for t in transcript
        ],
    }
    if slot is not None:
        body["slot"] = {
            "id": slot.id, "name": slot.name, "question": slot.question[language], "probes_left": probes_left,
        }
    return json.dumps(body, ensure_ascii=False, sort_keys=True)
