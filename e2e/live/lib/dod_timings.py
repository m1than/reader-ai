"""timings.jsonl rows from the paid slice steps' result files (OPS-DOD FR-DOD-4, FR-DOD-10). Needs no stack.

    python3 -I e2e/live/lib/dod_timings.py --slice-results DIR/slice-results.json [--tutor-bench DIR] \
        --out e2e/live/out/results/timings.jsonl

Appends one {operation, ms, run} line per measurement to --out (other producers' rows stay):
- lesson.compile: slice-results.json's `compile` (owner.slice.ts step `compile`): wall_s from the compile POST
  to the terminal state, run = the compile run id. A run that ended without a terminal state (the step's
  70-minute deadline) is written too: its time is a lower bound, so it can only fail the budget, never pass it.
- tutor.ask: every record of every tutor-bench-*.json in --tutor-bench (owner.slice.ts step `tutor-bench`, the
  NFR-TUTOR-1 bench) with a question id and a state: wall_s from the ask POST to the first state other than
  queued (the bench polls every 500 ms, so up to 0.5 s high), run = the question id. Pending records (no
  question id yet) are skipped.
Numbers and ids only; nothing else in the files is copied. Exit 0 appended, 2 a file is missing or malformed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
OPERATIONS = ("lesson.compile", "tutor.ask")


def _ms(wall_s: object) -> int:
    if isinstance(wall_s, bool) or not isinstance(wall_s, int | float) or wall_s < 0:
        raise ValueError("wall_s is not a non-negative number")
    return round(wall_s * 1000)


def _run(value: object) -> str:
    if not isinstance(value, str) or not UUID_RE.fullmatch(value):
        raise ValueError("a run or question id is not a uuid")
    return value


def compile_rows(results: dict[str, Any]) -> list[dict[str, object]]:
    c = results.get("compile")
    if not isinstance(c, dict):
        return []
    return [{"operation": "lesson.compile", "ms": _ms(c.get("wall_s")), "run": _run(c.get("run_id"))}]


def tutor_rows(bench: dict[str, Any]) -> list[dict[str, object]]:
    records = bench.get("records")
    if not isinstance(records, list):
        raise ValueError("a tutor-bench file has no records list")
    rows: list[dict[str, object]] = []
    for r in records:
        if not isinstance(r, dict) or r.get("question_id") is None or r.get("state") is None:
            continue
        rows.append({"operation": "tutor.ask", "ms": _ms(r.get("wall_s")), "run": _run(r.get("question_id"))})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="timings.jsonl rows from the paid slice steps' result files")
    parser.add_argument("--slice-results", help="owner.slice.ts's slice-results.json")
    parser.add_argument("--tutor-bench", help="the directory of tutor-bench-*.json run files")
    parser.add_argument("--out", required=True, help="timings.jsonl to append to")
    args = parser.parse_args(argv)
    if not args.slice_results and not args.tutor_bench:
        parser.print_usage(sys.stderr)
        return 2
    rows: list[dict[str, object]] = []
    try:
        if args.slice_results:
            results = json.loads(Path(args.slice_results).read_text(encoding="utf-8"))
            if not isinstance(results, dict):
                raise ValueError("slice-results.json is not an object")
            rows += compile_rows(results)
        if args.tutor_bench:
            for f in sorted(Path(args.tutor_bench).glob("tutor-bench-*.json")):
                bench = json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(bench, dict):
                    raise ValueError("a tutor-bench file is not an object")
                rows += tutor_rows(bench)
    except ValueError as e:  # json.JSONDecodeError is a ValueError; its message holds positions, not text
        print(f"dod_timings: {e}", file=sys.stderr)
        return 2
    except OSError:
        print("dod_timings: a result file could not be read", file=sys.stderr)
        return 2
    with Path(args.out).open("a", encoding="utf-8") as out:
        out.writelines(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    counts = ", ".join(f"{sum(1 for r in rows if r['operation'] == op)} {op}" for op in OPERATIONS)
    print(f"dod_timings: appended {counts}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
