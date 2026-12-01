"""Spike mcp-judge: the cost estimate printed before a run (stdlib only; no model call, no network).

    python3 spikes/mcp-judge/estimate.py [--questions 90] [--json]

Rates and sizes are judge-gate's (spikes/judge-gate/estimate.py, every constant sourced there). Two bounds:
- `usd_upper`: every call settles at max(SDK cost, reserve), the rule the ledger applied to every judge-gate call
  under WARNING multiple_2xx (SRV-AGENT FR-AGENT-9, ledger.settle_amount), and the reserve is at least the floor
  $0.002 the driver passes (SRV-AGENT bounds.judge_find_floor_usd); the worst case of each call here is below the
  floor (computed below at 0.5 tokens per character, the estimator's own floor), so every call is priced at $0.002;
  times the largest number of calls the driver can make.
- `usd_expected`: the SDK cost at 0.40 tokens per character and the measured mean outputs, with V3's judge calls
  replayed at $0 and every grade counted (sets that repeat across variants are graded once, so fewer in practice).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "judge-gate"))
import estimate as jg  # noqa: E402

FLOOR_USD = 0.002  # SRV-AGENT bounds.judge_find_floor_usd; driver FLOOR
WORST_TOKENS_PER_CHAR = 0.5  # SRV-AGENT bounds.chars_per_token_floor 2.0: the estimator never counts fewer
INPUT_CAP_CHARS = 3000 * 2  # policy.json judge.input_cap_tokens, at 2.0 characters per estimator token
# Variants (driver.py VARIANTS): budgets of the graded card sets; judged variants' live calls.
GRADED_BUDGETS = {"V0": 2000, "V2b4000": 4000, "V2b6000": 6000, "X2000": 2000, "X4000": 4000,
                  "V1k10": 2000, "V1k20": 2000, "V3k10b4000": 4000, "V3k20b4000": 4000}
LIVE_JUDGED = ("V1k10", "V1k20")
REPLAYED = ("V3k10b4000", "V3k20b4000")  # recorded outputs; a live call only when V1's call left no output


def call_usd(input_chars: float, frame_tokens: float, out_tokens: float, per_char: float) -> float:
    return jg.usd(input_chars * per_char + frame_tokens + jg.CLI_OVERHEAD_TOKENS, out_tokens)


def estimate(questions: int) -> dict[str, object]:
    judge_frame = jg.JUDGE_PROMPT_TOKENS
    judge = {"worst": call_usd(INPUT_CAP_CHARS, judge_frame, jg.JUDGE_MAX_OUTPUT, WORST_TOKENS_PER_CHAR),
             "mean": call_usd(INPUT_CAP_CHARS, judge_frame, jg.MEAN_OUTPUT_JUDGE, jg.TOKENS_PER_CHAR)}
    grades = {name: {"worst": call_usd(b * 2, jg.GRADE_FRAME_TOKENS, jg.GRADE_MAX_OUTPUT, WORST_TOKENS_PER_CHAR),
                     "mean": call_usd(b * 2, jg.GRADE_FRAME_TOKENS, jg.MEAN_OUTPUT_GRADE, jg.TOKENS_PER_CHAR)}
              for name, b in GRADED_BUDGETS.items()}
    worst = max([judge["worst"], *(g["worst"] for g in grades.values())])
    calls_max = {"judge_live": questions * len(LIVE_JUDGED), "judge_replay_max": questions * len(REPLAYED),
                 "grades": questions * len(GRADED_BUDGETS)}
    upper = sum(calls_max.values()) * max(FLOOR_USD, worst)
    expected = questions * (len(LIVE_JUDGED) * judge["mean"] + sum(g["mean"] for g in grades.values()))
    return {"questions": questions, "calls_max": calls_max, "worst_call_usd": round(worst, 6),
            "upper_per_call_usd": max(FLOOR_USD, worst), "usd_upper": round(upper, 4),
            "usd_expected": round(expected, 4),
            "judge_usd_per_query_expected": round(judge["mean"], 6)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", type=int, default=90)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    found = estimate(args.questions)
    if args.json:
        print(json.dumps(found, sort_keys=True))
    else:
        print(f"estimate: upper ${found['usd_upper']:.2f} ({found['calls_max']} at "
              f"${found['upper_per_call_usd']:.4f} each, the reserve floor), expected ${found['usd_expected']:.2f}; "
              f"worst call ${found['worst_call_usd']:.5f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
