"""I1's template summary and the draft's prefilled fields (SRV-GOAL FR-GOAL-10, VEC-GOAL-5). Pure.

`answers` maps a slot id to {"question"?: text, "probes": [text, ...]}, built from the intake's non-superseded
turns only (a slot absent, or without "question", had no question answer)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from reader.goal.script import Script

TEXT_FIELDS: Final = ("outcome", "why", "evidence", "experience", "obstacle", "if_then")
Answers = Mapping[str, Mapping[str, Any]]


def template_statement(script: Script, language: str, answers: Answers) -> str:
    """The parts of `summary_template` whose slot has a question answer, joined by one space, cut and
    right-stripped."""
    parts: list[str] = []
    for part in script.summary_template:
        answer = answers.get(part.slot, {}).get("question")
        if answer is None:
            continue
        cleaned = str(answer).rstrip().rstrip(".!")
        parts.append(part.texts[language].replace("{answer}", cleaned))
    return " ".join(parts)[: script.caps.statement_chars].rstrip()


def prefill(script: Script, answers: Answers) -> dict[str, Any]:
    """Each field from the answers `fills` maps to it (slot order; question, then probes), joined by "\\n",
    cut to the field's cap and right-stripped; `use_how` becomes use_contexts [{where: "", how}]."""
    collected: dict[str, list[str]] = {}
    for slot in script.slots:
        if slot.kind != "text":
            continue
        entry = answers.get(slot.id)
        if not entry:
            continue
        question = entry.get("question")
        if question is not None and "question" in slot.fills:
            collected.setdefault(slot.fills["question"], []).append(str(question))
        if "probes" in slot.fills:
            collected.setdefault(slot.fills["probes"], []).extend(str(p) for p in entry.get("probes", []))
    out: dict[str, Any] = {}
    for name in TEXT_FIELDS:
        texts = collected.get(name, [])
        out[name] = "\n".join(texts)[: script.fields.text_chars].rstrip() if texts else None
    how = collected.get("use_how", [])
    out["use_contexts"] = (
        [{"where": "", "how": "\n".join(how)[: script.fields.how_chars].rstrip()}] if how else []
    )
    return out
