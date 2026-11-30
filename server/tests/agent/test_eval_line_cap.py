# @trace FR-AGENT-24
"""[unit] The `eval` cap's value from reader.yaml and the judge.eval.* call shape (V.kl-eval-run)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from .conftest import CONFIG, need, spec_bounds

HEAD = 'version: 1\ninstance: { url: "https://localhost", data_dir: ./data }\n'
EVAL = ("relevance", "sufficiency", "groundedness", "self_contained", "citation_supports_claim")


def _config(tmp: Path, text: str) -> object:
    from reader.config import load_config

    path = tmp / "reader.yaml"
    path.write_text(text, encoding="utf-8")
    return load_config(path)


def test_line_caps_read_the_file_cap(tmp_path: Path) -> None:
    judges = need("reader.agent.judges")
    none = {"index_usd_per_pack": None, "index_usd_per_pair_run": None, "eval_usd_per_run": None}
    assert dict(judges.line_caps(_config(tmp_path, HEAD))) == none
    assert dict(judges.line_caps(_config(tmp_path, CONFIG))) == none  # budgets without the key
    with_cap = CONFIG.replace("budgets: { monthly_usd: 200,", "budgets: { monthly_usd: 200, eval_usd_per_run: 1.50,")
    assert dict(judges.line_caps(_config(tmp_path, with_cap))) == {**none, "eval_usd_per_run": Decimal("1.50")}


def test_eval_slots_carry_their_output_cap_and_floor() -> None:
    judges = need("reader.agent.judges")
    b = spec_bounds()
    assert b["judge_eval_max_output_tokens"] == 256
    for name in EVAL:
        slot = judges.JUDGE_SLOTS[f"judge.eval.{name}"]
        assert (slot.line, slot.v1, slot.max_output_tokens, slot.floor_usd) == (
            "eval", "opus", 256, Decimal(str(b["judge_eval_floor_usd"])))
    align, find = judges.JUDGE_SLOTS["judge.align"], judges.JUDGE_SLOTS["judge.find"]
    assert (align.max_output_tokens, align.floor_usd) == (None, None)
    assert (find.max_output_tokens, find.floor_usd) == (512, Decimal("0.002"))
