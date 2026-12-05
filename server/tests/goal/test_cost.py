"""SRV-GOAL FR-GOAL-7, FR-GOAL-24: the intake's cost bounds derived from VEC-GOAL-8, the longest prompt, and the
prompt file (VEC-GOAL-2). [unit]

@trace FR-GOAL-7 FR-GOAL-24 VEC-GOAL-8 VEC-GOAL-2
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from .conftest import FIXTURES, REPO, bounds, fixture, need

COST = fixture("cost.yaml")
PROMPT_FILE = REPO / "server" / "src" / "reader" / "goal" / "prompts" / "intake-v1.md"


def derived() -> dict[str, Any]:
    i, m = COST["inputs"], COST["measured"]
    p = i["price_per_mtok"]
    formula = i["transcript_entries_max"] * (
        2 * i["answer_chars"] + 2 * i["probe_chars"] + i["entry_overhead_chars"]
    ) + (2 * i["title_chars"] + 2 * i["probe_chars"] + i["header_overhead_chars"])
    bytes_formula = i["transcript_entries_max"] * (
        i["input_bytes_per_char_max"] * (i["answer_chars"] + i["probe_chars"]) + i["entry_overhead_chars"]
    ) + (i["input_bytes_per_char_max"] * (i["title_chars"] + i["probe_chars"]) + i["header_overhead_chars"])
    statement_tokens = i["statement_chars"] * i["statement_bytes_per_char"] * i["tokens_per_byte_sizing"]
    max_output = statement_tokens + i["thinking_allowance_tokens"]
    prompt_max = i["prompt_chars_max"]
    reserve = (
        i["cli_overhead_tokens"] + math.ceil((i["system_chars_max"] + prompt_max) / i["chars_per_token_floor"])
    ) * p["cache_write_1h"] / 1e6 + max_output * p["output"] / 1e6
    tokens_in = i["cli_overhead_tokens"] + i["tokens_per_byte_bound"] * (i["system_chars_max"] + i["prompt_bytes_max"])
    again = i["cli_output_recovery_max"]
    rewritten = sum(k * max_output for k in range(1, again + 1))  # 1,500 + 3,000 + 4,500 written back to the cache
    worst = (
        tokens_in * p["cache_write_1h"]
        + again * (tokens_in + (1 + again) * max_output) * p["cache_read"]
        + rewritten * p["cache_write_1h"]
        + (1 + again) * max_output * p["output"]
    ) / 1e6
    return {
        "formula": formula, "bytes_formula": bytes_formula, "tokens_in": tokens_in,
        "statement_tokens": statement_tokens, "max_output": max_output, "reserve": reserve, "worst": worst,
        "bound": i["intake_cap_usd"] + worst, "headroom": i["intake_cap_usd"] / m["usd_per_intake_at_7_calls"],
        "largest_plus_reserve": m["usd_intake_max"] + reserve,
    }


def test_written_values_match_the_derivation() -> None:
    need("reader.goal.script")
    d, w = derived(), COST["derived_by_test"]
    assert d["formula"] == w["prompt_chars_formula"] <= COST["inputs"]["prompt_chars_max"]
    assert d["bytes_formula"] == w["prompt_bytes_formula"] <= COST["inputs"]["prompt_bytes_max"]
    assert d["tokens_in"] == w["input_tokens_max"]
    assert d["statement_tokens"] == w["statement_tokens_max"]
    assert d["max_output"] == w["max_output_tokens"]
    assert round(d["reserve"], 6) == w["reserve_per_call_max"]
    assert round(d["worst"], 6) == w["worst_call_actual"]
    assert round(d["bound"], 6) == w["intake_spend_bound"]
    assert round(d["headroom"], 2) == w["headroom_over_measured"]
    assert round(d["largest_plus_reserve"], 6) == w["measured_largest_plus_worst_reserve"]
    assert math.floor(COST["inputs"]["intake_cap_usd"] / d["reserve"]) == w["calls_at_worst_reserve"]


def test_the_caps_follow_the_measurement_with_headroom() -> None:
    need("reader.goal.script")
    d, i, m = derived(), COST["inputs"], COST["measured"]
    cap = i["intake_cap_usd"]
    assert cap >= 4 * m["usd_per_intake_at_7_calls"]
    assert cap >= m["usd_intake_max"] + d["reserve"]
    assert cap >= 2 * d["reserve"]
    assert cap <= i["adr_pass_bar_usd"]
    assert i["intake_daily_usd"] == round(3 * cap, 6)
    assert i["thinking_allowance_tokens"] >= 2.5 * m["thinking_tokens_call_max"]
    assert d["max_output"] >= d["statement_tokens"] + m["thinking_tokens_call_max"]


def test_spec_bounds_equal_the_vector() -> None:
    need("reader.goal.script")
    b, d, i = bounds(), derived(), COST["inputs"]
    assert b["max_output_tokens"] == d["max_output"]
    assert b["prompt_chars_max"] == i["prompt_chars_max"]
    assert b["intake_cap_usd"] == i["intake_cap_usd"]
    assert b["intake_daily_usd"] == i["intake_daily_usd"]
    assert b["system_bytes_max"] == i["system_chars_max"]


def test_the_longest_prompts_fit_the_bound() -> None:
    script = need("reader.goal.script").load()
    prompt = need("reader.goal.prompt")
    worst = '"\\' * 250  # every character escapes to two
    probe = ('"' * 299) + "?"
    transcript = []
    for sid, n in (("Q1", 3), ("Q2", 2), ("Q3", 2), ("Q4", 2), ("Q7", 2)):
        for _k in range(n):
            transcript.append({"slot": sid, "asked": probe, "answer": worst})
    title = '"' * 200
    summary = prompt.build("summary", "ru", title, transcript)
    slot = next(s for s in script.slots if s.id == "Q7")
    probe_prompt = prompt.build("probe", "ru", title, transcript[:-1], slot=slot, probes_left=1)
    limit = bounds()["prompt_chars_max"]
    assert len(summary) <= limit
    assert len(probe_prompt) <= limit
    assert set(json.loads(summary)) == {"task", "language", "course_title", "transcript"}
    assert set(json.loads(probe_prompt)) == {"task", "language", "course_title", "transcript", "slot"}
    assert set(json.loads(probe_prompt)["slot"]) == {"id", "name", "question", "probes_left"}


def test_prompt_file_is_the_measured_prompt() -> None:
    need("reader.goal.prompt")
    data = PROMPT_FILE.read_bytes()
    assert data == (FIXTURES / "intake-v1.md").read_bytes()
    assert len(data) <= bounds()["system_bytes_max"]
    assert hashlib.sha256(data).hexdigest() == "263b0af38a770a994a54e97060d2dcfe18ad6b06c0ad7e3597d9902df3291136"
