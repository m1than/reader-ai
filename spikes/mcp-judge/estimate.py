"""Spike mcp-judge: the cost estimate printed before a run (stdlib only; no model call, no network).

    python3 spikes/mcp-judge/estimate.py [--questions 90] [--json]

Rates and sizes are judge-gate's (spikes/judge-gate/estimate.py, every constant sourced there). Two bounds:
- `usd_upper`. Every call settles at max(SDK cost, reserve), the rule the ledger applied to every judge-gate call
  under WARNING multiple_2xx (SRV-AGENT FR-AGENT-9, ledger.settle_amount). The reserve is at least the $0.002 floor
  that the driver passes (SRV-AGENT bounds.judge_find_floor_usd). Each call's worst case is below that floor
  (computed below at 0.5 tokens per character, the estimator's own floor, and the grader's output cap of 1,024), so
  every call is priced at $0.002, times the largest number of calls the driver can make, failed-grade retries
  included.
- `usd_expected`. Judge calls with today's thinking_off are priced at $0.0017 per call. That is judge-gate's tutor-lane
  mean, the arm whose judge input reached the 3,000-token cap as V1's does; its MCP lane phase was $0.00044 per call
  on smaller slices (both relayed by the coordinator from results/20261130T113510Z, not in this repository). Calls
  with the knob, and grades, are priced at 0.40 tokens per character with the measured mean outputs. Every grade is
  counted; sets that repeat across arms are graded once, so the real count is lower.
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
TODAY_JUDGE_USD = 0.0017  # judge-gate's tutor-lane judge.find mean (input at the cap; thinking not really off)
GRADE_MAX_OUTPUT = 1024  # driver.py: the grader's cap unless the knob turns thinking off (then 300)
GRADE_RETRIES_MAX = 60  # driver.py RETRY_MAX
# driver.py, per question: the budgets of the graded arms, and the live judge calls of each judged arm
GRADED_BUDGETS = {"V0": 2000, "V2b4000": 4000, "X2000": 2000, "X4000": 4000, "V1k10": 2000, "V1k20": 2000,
                  "V1offk10": 2000, "V1offk20": 2000, "V3": 4000}
JUDGE_TODAY = ("V1k10", "V1k20")  # lane, today's setting
JUDGE_KNOB = ("V1offk10", "V1offk20")  # direct, with the knob (skipped when no knob passes)
FIXED_CALLS = {"CALk10": 5, "V-1 probe": 5}  # direct; at most 5 each (driver CAL_N, KNOBS calls 3 + 2)


def call_usd(input_chars: float, frame_tokens: float, out_tokens: float, per_char: float) -> float:
    return jg.usd(input_chars * per_char + frame_tokens + jg.CLI_OVERHEAD_TOKENS, out_tokens)


def estimate(questions: int) -> dict[str, object]:
    judge = {"worst": call_usd(INPUT_CAP_CHARS, jg.JUDGE_PROMPT_TOKENS, jg.JUDGE_MAX_OUTPUT, WORST_TOKENS_PER_CHAR),
             "mean": call_usd(INPUT_CAP_CHARS, jg.JUDGE_PROMPT_TOKENS, jg.MEAN_OUTPUT_JUDGE, jg.TOKENS_PER_CHAR)}
    grades = {name: {"worst": call_usd(b * 2, jg.GRADE_FRAME_TOKENS, GRADE_MAX_OUTPUT, WORST_TOKENS_PER_CHAR),
                     "mean": call_usd(b * 2, jg.GRADE_FRAME_TOKENS, jg.MEAN_OUTPUT_GRADE, jg.TOKENS_PER_CHAR)}
              for name, b in GRADED_BUDGETS.items()}
    worst = max([judge["worst"], *(g["worst"] for g in grades.values())])
    fixed = sum(FIXED_CALLS.values())
    calls_max = {"judge": questions * (len(JUDGE_TODAY) + len(JUDGE_KNOB)) + fixed,
                 "grades": questions * len(GRADED_BUDGETS), "grade_retries": GRADE_RETRIES_MAX}
    upper = sum(calls_max.values()) * max(FLOOR_USD, worst)
    grade_mean = sum(g["mean"] for g in grades.values()) / len(grades)
    expected = (questions * len(JUDGE_TODAY) * TODAY_JUDGE_USD + fixed * TODAY_JUDGE_USD
                + questions * len(JUDGE_KNOB) * judge["mean"]
                + (questions * len(GRADED_BUDGETS) + GRADE_RETRIES_MAX) * grade_mean)
    return {"questions": questions, "calls_max": calls_max, "worst_call_usd": round(worst, 6),
            "upper_per_call_usd": max(FLOOR_USD, worst), "usd_upper": round(upper, 4),
            "usd_expected": round(expected, 4), "judge_usd_per_call_knob_expected": round(judge["mean"], 6),
            "judge_usd_per_call_today": TODAY_JUDGE_USD}


E_RETRY_MAX = 20  # driver.py E_RETRY_MAX
E_ARMS = {"e0": {"judge": 0, "grades": 2}, "e3": {"judge": 2, "grades": 2}, "e4": {"judge": 0, "grades": 1}}
# e0: V0 and E0 graded; e3: V1offk10 and E3k10 judged (direct, knob) and graded; e4: E4 graded (memo replays)


def estimate_e(questions: int, arms: list[str]) -> dict[str, object]:
    """MODE=e. The knob is on for judge and grader (proven in the levers run: thinking 0, single upstream request),
    so `usd_expected` is the levers run's measured mean per call: $0.600188 over 517 grade attempts and at most 368
    live judge calls (5 + 3 direct, 180 lane, 180 knob), about $0.00068. `usd_upper` is still every call at the
    $0.002 reserve floor."""
    judge = questions * sum(E_ARMS[a]["judge"] for a in arms)
    grades = questions * sum(E_ARMS[a]["grades"] for a in arms)
    calls_max = {"judge": judge, "grades": grades, "grade_retries": E_RETRY_MAX}
    per_call_measured = 0.600188 / (517 + 368)
    return {"questions": questions, "arms": arms, "calls_max": calls_max, "upper_per_call_usd": FLOOR_USD,
            "usd_upper": round(sum(calls_max.values()) * FLOOR_USD, 4),
            "usd_expected": round(sum(calls_max.values()) * per_call_measured, 4), "worst_call_usd": FLOOR_USD}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", type=int, default=90)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--mode", choices=("levers", "e"), default="levers")
    parser.add_argument("--arms", default="e0", help="MODE=e only: e0[,e3[,e4]]")
    args = parser.parse_args()
    found = estimate(args.questions) if args.mode == "levers" else estimate_e(args.questions, args.arms.split(","))
    if args.json:
        print(json.dumps(found, sort_keys=True))
    else:
        print(f"estimate: upper ${found['usd_upper']:.2f} ({found['calls_max']} at "
              f"${found['upper_per_call_usd']:.4f} each, the reserve floor), expected ${found['usd_expected']:.2f}; "
              f"worst call ${found['worst_call_usd']:.5f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
