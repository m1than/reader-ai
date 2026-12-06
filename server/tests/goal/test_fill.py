"""SRV-GOAL FR-GOAL-10: I1's template summary and the draft's prefilled fields (VEC-GOAL-5). [unit]

@trace FR-GOAL-10 VEC-GOAL-5
"""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import fixture, need, text_of

CASES: list[dict[str, Any]] = fixture("templates.yaml")["cases"]


def answers_of(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for slot, a in case["answers"].items():
        entry: dict[str, Any] = {"probes": [text_of(p) for p in a.get("probes", [])]}
        if "question" in a:
            entry["question"] = text_of(a["question"])
        out[slot] = entry
    return out


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_template_statement(case: dict[str, Any]) -> None:
    script = need("reader.goal.script").load()
    fill = need("reader.goal.fill")
    assert fill.template_statement(script, case["language"], answers_of(case)) == text_of(case["statement"])


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_prefill(case: dict[str, Any]) -> None:
    script = need("reader.goal.script").load()
    fill = need("reader.goal.fill")
    expected = {
        k: ([{"where": u["where"], "how": text_of(u["how"])} for u in v] if k == "use_contexts" else text_of(v))
        for k, v in case["fields"].items()
    }
    assert fill.prefill(script, answers_of(case)) == expected
