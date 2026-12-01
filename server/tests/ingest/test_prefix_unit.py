"""The context-prefix overlay's pure parts: context units, the prompt file, the rendered messages, the
overlay id and the success rule (SRV-INGEST FR-INGEST-47; synthetic texts only).

@trace FR-INGEST-47
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .conftest import need

# sha256 of the first four lines of spikes/retrieval-ablation/paid.py PREFIX_SYSTEM (origin/V/spike-retrieval-
# ablation, c3d846f), the measured instructions, without the trailing newline
SPIKE_INSTRUCTIONS_SHA256 = "442892bfdd8802bc9c1feb2f376e7beb6e00985c2d0def7782c1439c2a8550fa"


@dataclass(frozen=True)
class S:
    locator: str | None
    page: int
    text: str


@dataclass(frozen=True)
class Entry:
    level: int
    page: int | None


def test_units_follow_level_one_entries() -> None:
    prefixes = need("reader.ingest.prefixes")
    spans = [S("l1", 1, "front"), S("l2", 2, "a"), S("l3", 3, "b"), S("l4", 4, ""), S("l5", 5, "c"),
             S(None, 5, "legacy"), S("l6", 6, "d")]
    outline = [Entry(1, 2), Entry(2, 3), Entry(1, None), Entry(1, 5)]
    units, too_long = prefixes.units(spans, outline)
    assert [(u.unit_no, list(u.locators), u.text) for u in units] == [
        (0, ["l1"], "front"), (1, ["l2", "l3"], "a\nb"), (2, ["l5", "l6"], "c\nd")]
    assert too_long == []
    again, _ = prefixes.units(spans, outline)
    assert again == units  # deterministic
    plain, _ = prefixes.units(spans, [Entry(2, 1)])  # no level-1 page: every page is unit 0
    assert [(u.unit_no, list(u.locators)) for u in plain] == [(0, ["l1", "l2", "l3", "l5", "l6"])]


def test_units_split_at_span_boundaries_and_long_spans_get_no_call() -> None:
    prefixes = need("reader.ingest.prefixes")
    limit = prefixes.CONTEXT_CHARS_MAX
    assert limit == 180_000 and prefixes.SPAN_CHARS_MAX == 90_000
    spans = [S(f"l{i}", 1, "x" * 40_000) for i in range(5)] + [S("big", 1, "y" * 90_001), S("z", 1, "z")]
    units, too_long = prefixes.units(spans, [Entry(1, 1)])
    assert too_long == ["big"]
    assert [u.unit_no for u in units] == list(range(len(units)))
    covered = [loc for u in units for loc in u.locators]
    assert covered == [f"l{i}" for i in range(5)] + ["z"]
    for u in units:
        longest = max(len(s.text) for s in spans if s.locator in u.locators)
        assert len(u.text) + longest <= limit
    assert len(units) > 1


def test_prompt_file_and_rendered_messages() -> None:
    prefixes = need("reader.ingest.prefixes")
    raw = prefixes.PROMPT_FILE.read_bytes()
    lines = raw.decode("utf-8").split("\n")
    assert lines[0] == "<<<READER-INSTRUCTIONS"
    assert raw.decode("utf-8").count("<<<READER-INSTRUCTIONS") == 1
    assert raw.decode("utf-8").count("READER-INSTRUCTIONS>>>") == 1
    instructions = prefixes.instructions(raw)
    assert hashlib.sha256(instructions.encode("utf-8")).hexdigest() == SPIKE_INSTRUCTIONS_SHA256
    assert len(instructions.split("\n")) == 4
    system = prefixes.render_system(instructions, "UNIT TEXT")
    assert system == instructions + "\n\n<document>\nUNIT TEXT\n</document>"
    assert "READER-INSTRUCTIONS" not in system
    assert prefixes.render_user("span") == "<chunk>\nspan\n</chunk>"


def test_overlay_id_changes_with_prompt_model_and_builder_only() -> None:
    prefixes = need("reader.ingest.prefixes")
    overlays = need("reader.ingest.overlays")
    pack = "a" * 64
    base = prefixes.overlay_id_for(pack, "1" * 64, "claude-haiku-x")
    inputs = {"prompt_sha256": "1" * 64, "model": "claude-haiku-x"}
    assert base == overlays.overlay_id("prefixes", pack, inputs, prefixes.BUILDER)
    assert prefixes.BUILDER == "ingest.prefix/1"
    assert base == prefixes.overlay_id_for(pack, "1" * 64, "claude-haiku-x")
    assert base != prefixes.overlay_id_for(pack, "2" * 64, "claude-haiku-x")
    assert base != prefixes.overlay_id_for(pack, "1" * 64, "claude-haiku-y")
    assert base != overlays.overlay_id("prefixes", pack, inputs, "ingest.prefix/2")


def test_success_rule() -> None:
    prefixes = need("reader.ingest.prefixes")
    assert prefixes.success("  Контекст.\n") == "Контекст."
    assert prefixes.success("é") == "é"  # NFC
    assert prefixes.success("   \n ") is None
    assert prefixes.success("") is None


def test_bounds() -> None:
    prefixes = need("reader.ingest.prefixes")
    assert (prefixes.BATCH_SPANS, prefixes.MAX_OUTPUT_TOKENS, prefixes.FAILURES_MAX,
            prefixes.CACHE_FLOOR_TOKENS, prefixes.DEADLINE_S) == (25, 300, 10, 4096, 60)
    assert str(prefixes.FLOOR_USD) == "0.0005"
