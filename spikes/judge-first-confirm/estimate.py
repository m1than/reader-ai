"""ADR-0040 stage 2 confirmation run: the cost of one run, printed before it starts (stdlib only, no call).

    python3 spikes/judge-first-confirm/estimate.py [--questions 90] [--json]

Two bounds per run, both from runs already measured in this repository:
- `usd_upper`: every call settles at most at the $0.002 reserve floor (SRV-AGENT bounds.judge_find_floor_usd; the
  worst single call computed in spikes/mcp-judge/estimate.py is below it), times the most calls the driver can make:
  90 lane `judge.find` calls (arm J), at most 4 distinct graded sets per question (V0, V2, J's judged set, D's set)
  and at most 30 grade retries.
- `usd_expected`: the judge at V3's measured $0.00059 per query (spikes/mcp-judge/RESULT.md, levers run, thinking off
  through the capability knob, which V.thinking-off ships); a grade at 2,000 at the arm E run's measured mean, about
  $0.000224 ($0.184746 spent on 180 knob judge calls and 351 grades: (0.184746 - 180 x 0.00059) / 351); a grade at
  4,000 scaled by the grader's input tokens (cards at 0.40 tokens per character, the judge-gate constants), because
  the grader reads up to twice the card text there. Every set is counted, so the real count is lower (V2 and D often
  agree with J on a question that degraded, and J at 1.5 s and 2.0 s mostly coincide).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "judge-gate"))
import estimate as jg  # noqa: E402

FLOOR_USD = 0.002
JUDGE_USD_MEASURED = 0.00059  # V3 / V1offk10 judge $/query, levers run 20261201T113543Z
ARM_E_SPENT = 0.184746  # arm E run e-20261201T174538Z: 180 knob judge calls + 351 grades, 0 retries
ARM_E_JUDGE_CALLS = 180
ARM_E_GRADES = 351
MEAN_CARD_TOKENS_4000 = 3687  # V3's mean card tokens at 4,000 (estimator tokens = characters / 2)
CARD_TOKENS_2000 = 2000  # V0's responses fill at most the 2,000-token budget
SETS_MAX = 4  # V0, V2, J's judged set, D's set
GRADE_RETRIES_MAX = 30  # driver.py RETRY_MAX


def grade_input(card_tokens: float) -> float:
    """Grader input tokens: card characters (2 per estimator token) at 0.40 tokens per character + frame + CLI."""
    return card_tokens * 2 * jg.TOKENS_PER_CHAR + jg.GRADE_FRAME_TOKENS + jg.CLI_OVERHEAD_TOKENS


def estimate(questions: int) -> dict[str, object]:
    grade_2000 = (ARM_E_SPENT - ARM_E_JUDGE_CALLS * JUDGE_USD_MEASURED) / ARM_E_GRADES
    grade_4000 = grade_2000 * grade_input(MEAN_CARD_TOKENS_4000) / grade_input(CARD_TOKENS_2000)
    calls = {"judge": questions, "grades": questions * SETS_MAX, "grade_retries": GRADE_RETRIES_MAX}
    expected = {"judge": questions * JUDGE_USD_MEASURED, "grades_v0": questions * grade_2000,
                "grades_4000": questions * (SETS_MAX - 1) * grade_4000}
    upper = sum(calls.values()) * FLOOR_USD
    return {"questions": questions, "calls_max": calls, "upper_per_call_usd": FLOOR_USD,
            "usd_upper": round(upper, 4), "usd_expected": round(sum(expected.values()), 4),
            "expected_parts": {k: round(v, 4) for k, v in expected.items()},
            "grade_usd_2000": round(grade_2000, 6), "grade_usd_4000": round(grade_4000, 6),
            "two_runs_upper": round(2 * upper, 4), "two_runs_expected": round(2 * sum(expected.values()), 4)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", type=int, default=90)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    found = estimate(args.questions)
    if args.json:
        print(json.dumps(found, sort_keys=True))
    else:
        print(f"one run: upper ${found['usd_upper']:.2f} ({found['calls_max']} at ${FLOOR_USD} each), expected "
              f"${found['usd_expected']:.2f} {found['expected_parts']}; two runs: upper ${found['two_runs_upper']:.2f},"
              f" expected ${found['two_runs_expected']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
