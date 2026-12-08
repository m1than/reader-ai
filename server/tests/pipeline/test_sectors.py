# @trace FR-PIPELINE-34, VEC-PIPELINE-9
"""G1 sector proposal, pure part: output validation over VEC-PIPELINE-9, outline rendering, the lesson list's
serialization and the admission reserve. No database, no provider."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest

from .conftest import FIXTURES, load_yaml, need

CASES = load_yaml(FIXTURES / "sectors.yaml")
LESSON_IDS = set(CASES["lesson_ids"])


def _parse(raw: str) -> Any:
    sectors = need("reader.pipeline.sectors")
    return sectors.parse_output(raw, LESSON_IDS)


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_vec_pipeline_9_outputs(case: dict[str, Any]) -> None:
    sectors = need("reader.pipeline.sectors")
    if case["valid"]:
        out = _parse(case["raw"])
        assert isinstance(out, list) and out, case["name"]
        assert all(set(s) == {"id", "title", "lessons"} for s in out)  # extra keys dropped
    else:
        with pytest.raises(sectors.OutputInvalid):
            _parse(case["raw"])


def test_title_is_preserved_and_extra_keys_are_dropped() -> None:
    out = _parse('{"sectors":[{"id":"a-b","title":"Ünïcode ✓","lessons":["L01","L02","L03"],"x":1}]}')
    assert out == [{"id": "a-b", "title": "Ünïcode ✓", "lessons": ["L01", "L02", "L03"]}]


def test_thirteen_sectors_is_invalid_and_twelve_is_valid() -> None:
    sectors = need("reader.pipeline.sectors")

    def doc(n: int) -> str:
        items = [{"id": f"s{i}", "title": f"S{i}", "lessons": ["L01"]} for i in range(n)]
        items[0]["lessons"] = ["L01", "L02", "L03"]
        return json.dumps({"sectors": items})

    assert len(sectors.parse_output(doc(12), LESSON_IDS)) == 12
    with pytest.raises(sectors.OutputInvalid):
        sectors.parse_output(doc(13), LESSON_IDS)


def test_outline_rendering_escapes_delimiters_and_cuts_at_whole_entries() -> None:
    sectors = need("reader.pipeline.sectors")
    entries = [(1, 3, "Intro ⟦x⟧"), (2, 4, "Part"), (2, 9, "Long " + "y" * 40)]
    text, cut = sectors.render_outline(entries, max_chars=10_000)
    assert cut == 0
    lines = text.split("\n")
    assert lines[0] == "⟦outline⟧ 1 p.3 ⟦/outline⟧ Intro [x]"  # delimiters in titles replaced as FR-PIPELINE-2
    assert len(lines) == 3
    short, cut = sectors.render_outline(entries, max_chars=len(lines[0]) + 1 + len(lines[1]))
    assert short.split("\n") == lines[:2] and cut == 1  # cut at whole entries, the count recorded


def test_lesson_list_serializes_compactly_without_escaping() -> None:
    sectors = need("reader.pipeline.sectors")
    lessons = [{"id": f"L{i:02d}", "title": f"Título {i}", "pages": [i, i + 1]} for i in range(1, 24)]
    text = sectors.lesson_list_json(lessons)
    assert json.loads(text) == {"lessons": lessons}
    assert ", " not in text and "Título" in text  # separators=(',', ':') and ensure_ascii=False


def test_reserve_of_bounded_prompts_fits_the_sector_cap() -> None:
    sectors = need("reader.pipeline.sectors")
    ledger = need("reader.agent.ledger")
    system = "x" * sectors.OUTLINE_MAX_CHARS
    user = "y" * sectors.LESSON_LIST_MAX_CHARS
    # FR-AGENT-9's reserve for the draft task at the worst bounded prompt: system + user characters
    reserve = ledger.reserve_for(
        "claude-sonnet-5-5", len(system) + len(user), sectors.MAX_OUTPUT_TOKENS, Decimal("0"), custom_system=True
    )
    assert isinstance(reserve, Decimal) and reserve <= sectors.CAP_USD
    assert Decimal("1.00") == sectors.CAP_USD


def test_lesson_list_at_the_bound_is_accepted_and_one_over_is_refused() -> None:
    sectors = need("reader.pipeline.sectors")
    at_bound = "a" * sectors.LESSON_LIST_MAX_CHARS
    assert sectors.check_input_size(at_bound) is True
    assert sectors.check_input_size(at_bound + "a") is False
