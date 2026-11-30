"""Spike judge-gate: the cost estimate printed before a run (stdlib only; no model call, no network).

    python3 spikes/judge-gate/estimate.py [--questions 90] [--json]

Every constant below is a measured or declared number in this repository; its source is next to it. The estimate is
an upper bound per call (every input token billed as a 1-hour cache write, the most expensive input rate the CLI was
seen to use) times the largest number of calls the driver can make; `expected` uses the measured mean outputs.
"""

from __future__ import annotations

import argparse
import json
import math

# server/src/reader/agent/pricing.yaml, claude-haiku-5-5 (USD per million tokens)
HAIKU_CACHE_WRITE_1H = 0.20
HAIKU_OUTPUT = 0.50
# spikes/retrieval-ablation/RESULT.md: "Chapter context, tokens per character 0.392 (ch. 6), 0.382 (ch. 13)",
# L02 0.398; the prefix projection used 0.40. Russian book text.
TOKENS_PER_CHAR = 0.40
# spikes/retrieval-ablation/RESULT.md (prices paragraph): "410 CLI overhead tokens per call (spikes/tutor-call,
# custom system prompt)"
CLI_OVERHEAD_TOKENS = 410
# spikes/retrieval-ablation/RESULT.md stage 1: the CLI wrote each call's input to the 1-hour cache at 2x the input
# price (+15% against the projection); so every input token is priced at the 1-hour write rate here.
# server/src/reader/agent/prompts/judge_find.md: 1,122 bytes (ASCII English) at about 4 characters per token
JUDGE_PROMPT_TOKENS = math.ceil(1122 / 4)
# server/src/reader/agent/judges.py: the judge.find slot's max_output_tokens
JUDGE_MAX_OUTPUT = 512
# spikes/retrieval-ablation/RESULT.md: prefix calls averaged 111 output tokens (Haiku); the sufficiency grader
# averaged 59 output tokens per verdict ("mean output 59 tokens")
MEAN_OUTPUT_JUDGE = 111
MEAN_OUTPUT_GRADE = 59
GRADE_MAX_OUTPUT = 300  # driver.py GRADE_MAX_OUTPUT
# The judge input cap: policy.json judge.input_cap_tokens 3,000 estimator tokens = 6,000 characters
# (SRV-AGENT bounds.chars_per_token_floor 2.0)
JUDGE_INPUT_CHARS = 3000 * 2
# The reference (judge on the top 20 before the selection): 20 L1 cards cut at card_budgets.L1 600 estimator tokens
# = 1,200 characters each, plus the question (the ADR-0039 B6 estimate for 20 cards is 4,600-5,600 tokens)
REFERENCE_INPUT_CHARS = 20 * 1200 + 400
# Response sizes on the owner channel: budget 2,000 (MCP) and 21,000 (tutor) estimator tokens, i.e. at most
# 4,000 and 42,000 characters of card JSON (policy.json channels); spikes/tutor-find-m1 measured 44.8 L1 cards
# at 21,000 and a mean L1 card cost of 400.6 estimator tokens.
RESPONSE_CHARS = {"mcp": 2000 * 2, "tutor": 21000 * 2}
GRADE_FRAME_TOKENS = 700  # grader instructions (~250) + question and expected facts (<= 4 x 300 characters)
# Calls: per channel, one live judge.find per question (always_judge), at most one reference call per question,
# and at most 4 graded card sets per question (score-only, judged, expanded unjudged, reference), deduplicated.
CHANNELS = ("mcp", "tutor")
GRADED_SETS_MAX = 4


def usd(input_tokens: float, output_tokens: float) -> float:
    return (input_tokens * HAIKU_CACHE_WRITE_1H + output_tokens * HAIKU_OUTPUT) / 1e6


def estimate(questions: int) -> dict[str, object]:
    judge_in = JUDGE_INPUT_CHARS * TOKENS_PER_CHAR + JUDGE_PROMPT_TOKENS + CLI_OVERHEAD_TOKENS
    ref_in = REFERENCE_INPUT_CHARS * TOKENS_PER_CHAR + JUDGE_PROMPT_TOKENS + CLI_OVERHEAD_TOKENS
    per_call = {
        "judge_find": (usd(judge_in, JUDGE_MAX_OUTPUT), usd(judge_in, MEAN_OUTPUT_JUDGE)),
        "reference": (usd(ref_in, JUDGE_MAX_OUTPUT), usd(ref_in, MEAN_OUTPUT_JUDGE)),
    }
    for channel in CHANNELS:
        grade_in = RESPONSE_CHARS[channel] * TOKENS_PER_CHAR + GRADE_FRAME_TOKENS + CLI_OVERHEAD_TOKENS
        per_call[f"grade_{channel}"] = (usd(grade_in, GRADE_MAX_OUTPUT), usd(grade_in, MEAN_OUTPUT_GRADE))
    calls = {"judge_find": questions * len(CHANNELS), "reference": questions * len(CHANNELS)}
    for channel in CHANNELS:
        calls[f"grade_{channel}"] = questions * GRADED_SETS_MAX
    upper = sum(per_call[k][0] * n for k, n in calls.items())
    expected = sum(per_call[k][1] * n for k, n in calls.items())
    return {
        "questions": questions,
        "calls_max": calls,
        "usd_per_call_upper": {k: round(v[0], 6) for k, v in per_call.items()},
        "usd_upper": round(upper, 4),
        "usd_expected_at_max_calls": round(expected, 4),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", type=int, default=90)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    found = estimate(args.questions)
    if args.json:
        print(json.dumps(found, sort_keys=True))
    else:
        print(f"estimate: upper ${found['usd_upper']:.2f}, expected at the maximum call count "
              f"${found['usd_expected_at_max_calls']:.2f} ({found['calls_max']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
