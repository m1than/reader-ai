# @trace FR-PIPELINE-30, FR-PIPELINE-3
"""Graded drafting (SRV-PIPELINE graded_revision, ADR-0041 Decision 1): `teaches` and the graded cells through
build and to_compact, SRV-LESSON's schema refusals as output_invalid, and the prompt files pinned to the spike's
measured text (spikes/prerequisites-cost/prompts.py, never imported). [unit]"""

from __future__ import annotations

import copy
import hashlib
from typing import Any

import pytest

from .conftest import GRADED_CHECK, GRADED_PRETEST, TEACHES, need, synthetic_spans

# sha256 (UTF-8) of the spike's strings: GRADED.strip(), KEYS_REVIEW, PREREQUISITES (graded_revision tests_planned)
GRADED_SHA256 = "d5cb98015da99501122c634ffde92c0073389a5ed20087360799a8ad61e9ee85"
GRADED_FIRST, GRADED_CHARS = "Graded items (keys and concepts).", 1116
KEYS_SHA256 = "2cf6511dd541c06d408136d53821e9fca5bea6aeb17584e3cad0aa88f888f6f2"
KEYS_FIRST, KEYS_CHARS = "Keyed items.", 188
PREREQUISITES_SHA256 = "fc7fc93c4211732440210ef60d449c1753673c9bf81488e0cbea4b886509e942"
ENVELOPE = '{"teaches": [CONCEPT, ...], "cells": [CELL, ...]}'


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _aliases() -> dict[str, Any]:
    source = need("reader.pipeline.source")
    return source.render(synthetic_spans()).aliases  # type: ignore[no-any-return]


def _compact(**changes: Any) -> dict[str, Any]:
    cells: list[dict[str, Any]] = [
        copy.deepcopy(GRADED_PRETEST),
        {
            "id": "e1", "kind": "explain", "source": "## E",
            "claims": [{"id": "c1", "text": "Claim.", "citations": [{"span": "s1"}]}],
        },
        copy.deepcopy(GRADED_CHECK),
        {"id": "r1", "kind": "recall", "source": "", "front": "f", "back": "b", "concepts": ["con:consensus"]},
        {"id": "notes", "kind": "notes", "source": "## Your notes\n"},
    ]
    return {"teaches": list(TEACHES), "cells": cells} | changes


def _build(compact: Any) -> Any:
    notebook = need("reader.pipeline.notebook")
    return notebook.build(
        compact, title="L", aliases=_aliases(), material_title="Course", stage="draft", prompt_version="v1",
        model="m", previous=None,
    )


def _reader(built: Any, cell_id: str) -> dict[str, Any]:
    cell = next(c for c in built.notebook["cells"] if c["id"] == cell_id)
    reader: dict[str, Any] = cell["metadata"]["reader"]
    return reader


def test_build_copies_teaches_and_keeps_the_graded_fields() -> None:
    built = _build(_compact())
    assert built.notebook["metadata"]["reader"]["teaches"] == list(TEACHES)
    assert _reader(built, "pretest")["questions"] == GRADED_PRETEST["questions"]
    assert _reader(built, "check")["items"] == GRADED_CHECK["items"]
    assert _reader(built, "r1")["concepts"] == ["con:consensus"]


def test_to_compact_gives_teaches_back_and_the_round_trip_is_the_identity() -> None:
    notebook = need("reader.pipeline.notebook")
    built = _build(_compact())
    compact = notebook.to_compact(built.notebook, _aliases())
    assert list(compact) == ["teaches", "cells"]
    assert compact["teaches"] == list(TEACHES)
    assert _build(compact).notebook == built.notebook


def test_a_notebook_without_teaches_builds_and_compacts_as_before() -> None:
    notebook = need("reader.pipeline.notebook")
    compact = _compact()
    del compact["teaches"]
    built = _build(compact)
    assert "teaches" not in built.notebook["metadata"]["reader"]
    assert list(notebook.to_compact(built.notebook, _aliases())) == ["cells"]


def test_other_top_level_keys_are_not_stored() -> None:
    built = _build(_compact(arms={"con:consensus": "pair"}, language="ru"))
    assert set(built.notebook["metadata"]["reader"]) == {"lesson_format", "title", "teaches"}


def _eleven() -> dict[str, Any]:
    return _compact(teaches=[f"con:c{i}" for i in range(11)])


def _key_outside() -> dict[str, Any]:
    compact = _compact()
    compact["cells"][2]["items"][0]["answer"]["correct"] = 2
    return compact


def _no_concepts() -> dict[str, Any]:
    compact = _compact()
    del compact["cells"][2]["items"][0]["concepts"]
    return compact


def _two_concepts() -> dict[str, Any]:
    compact = _compact()
    compact["cells"][2]["items"][0]["concepts"] = ["con:consensus", "con:finality"]
    return compact


def _twenty_one() -> dict[str, Any]:
    compact = _compact()
    item = compact["cells"][2]["items"][0]
    compact["cells"][2]["items"] = [{**item, "id": f"i{n}"} for n in range(21)]
    return compact


@pytest.mark.parametrize("make", [_eleven, _key_outside, _no_concepts, _two_concepts, _twenty_one],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_malformed_graded_field_is_output_invalid(make: Any) -> None:
    """graded_revision P2: SRV-LESSON's schema refuses it at build, so the call is retried (D7), not looped."""
    from reader.agent.errors import AgentError

    with pytest.raises(AgentError) as refused:
        _build(make())
    assert refused.value.code == "output_invalid"


def _prompt(stage: str) -> str:
    prompts = need("reader.pipeline.prompts")
    return str((prompts.PROMPTS_DIR / f"{stage}.v1.md").read_text(encoding="utf-8"))


@pytest.mark.parametrize("stage", ["draft", "revise"])
def test_draft_and_revise_carry_the_measured_graded_block_and_envelope(stage: str) -> None:
    text = _prompt(stage)
    start = text.index(GRADED_FIRST)
    assert _sha(text[start : start + GRADED_CHARS]) == GRADED_SHA256
    assert ENVELOPE in text


def test_the_review_carries_the_keyed_item_question_and_fact_check_neither_block() -> None:
    review = _prompt("adversarial_review")
    start = review.index(KEYS_FIRST)
    assert _sha(review[start : start + KEYS_CHARS]) == KEYS_SHA256
    fact = _prompt("fact_check")
    assert GRADED_FIRST not in fact and KEYS_FIRST not in fact


def test_the_prerequisites_prompt_is_the_measured_text() -> None:
    prompts = need("reader.pipeline.prompts")
    assert "prerequisites" in prompts.MODEL_STAGES
    assert _sha(_prompt("prerequisites").rstrip("\n")) == PREREQUISITES_SHA256
    assert "prerequisites" in prompts.load().texts
