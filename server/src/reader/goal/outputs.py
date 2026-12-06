"""Model output validation (SRV-GOAL FR-GOAL-8, VEC-GOAL-3): a probe turn is {"done": true} or
{"probe": text}, a summary is {"statement": text}; every failing rule code is returned in order. No code-read
field is taken from an output."""

from __future__ import annotations

import json
import re
from typing import Final

from reader.goal import script

DONE: Final = object()  # the sentinel value of a valid {"done": true}
# C0 controls other than newline and tab, and lone surrogates (UTF-8 cannot store them)
_CONTROL: Final = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]")


def _unfence(text: str) -> str:
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return raw


def _probe_codes(text: str, max_chars: int) -> list[str]:
    codes: list[str] = []
    if not text.strip():
        codes.append("probe_empty")
    if len(text) > max_chars:
        codes.append("probe_too_long")
    if not text.rstrip().endswith("?"):
        codes.append("probe_no_question_end")
    if text.count("?") != 1:
        codes.append("probe_question_count")
    if _CONTROL.search(text):
        codes.append("probe_control")
    return codes


def _statement_codes(text: str, max_chars: int) -> list[str]:
    codes: list[str] = []
    if not text.strip():
        codes.append("statement_empty")
    if len(text) > max_chars:
        codes.append("statement_too_long")
    if _CONTROL.search(text):
        codes.append("statement_control")
    return codes


def check(kind: str, text: str) -> tuple[list[str], object | None]:
    """(codes, value): value is the probe's text, `DONE` or the statement when codes is empty, else None."""
    if kind not in ("probe", "summary"):
        raise ValueError(f"unknown output kind {kind!r}")
    caps = script.load().caps
    try:
        obj = json.loads(_unfence(text))
    except ValueError:
        return ["json_parse"], None
    if not isinstance(obj, dict):
        return ["not_object"], None
    keys = set(obj)
    if kind == "summary":
        if keys != {"statement"}:
            return ["keys"], None
        statement = obj["statement"]
        if not isinstance(statement, str):
            return ["statement_type"], None
        codes = _statement_codes(statement, caps.statement_chars)
        return (codes, None) if codes else ([], statement)
    if keys == {"done"}:
        return ([], DONE) if obj["done"] is True else (["done_not_true"], None)
    if keys != {"probe"}:
        return ["keys"], None
    probe = obj["probe"]
    if not isinstance(probe, str):
        return ["probe_type"], None
    codes = _probe_codes(probe, caps.probe_chars)
    return (codes, None) if codes else ([], probe)
