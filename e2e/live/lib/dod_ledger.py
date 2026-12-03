"""ledger.jsonl for the Definition-of-Done report (OPS-DOD FR-DOD-4, FR-DOD-10): agent_spend settle rows.

    cd server && uv run python -I ../e2e/live/lib/dod_ledger.py --project reader --print-now
    cd server && uv run python -I ../e2e/live/lib/dod_ledger.py --project reader --since "<db timestamp>" \
        --out ../e2e/live/out/results/ledger.jsonl [--resumed FILE]

Reads the live stack's database through the live library's psql helper (docker compose exec postgres psql,
as passkey_check.py does) and writes only ids, stage, the task's operation, attempt, model, token counts and
usd: never a prompt, an answer, a question or any other text column. Read-only: one SELECT, no write.

Rows: `kind = 'settle'` only (FR-DOD-4: an open reserve is not a cost here), created at or after --since, a
database timestamp taken before the measured run started (`--print-now`), so earlier spend is not counted.
`usd` is `settled_usd` as psql prints numeric(12,6) (a decimal string); `thinking` is the settle row's thinking
tokens or null.

Attribution (FR-DOD-10): task `tutor` → tutor.ask (run_id is the question id, FR-TUTOR-7); the compile tasks
`draft`, `fact_check` and `review` → lesson.compile, or lesson.compile_resume for every row of a run whose id
is in --resumed (one run id per line, written by whoever called the resume route: requeue_dead leaves no marker
in the database). Settle rows of other tasks (freshness, judges, ingest) belong to no operation with a cost
budget yet; they are counted on stderr and not written.

Exit 0 written (or the clock printed), 1 the query failed, 2 bad arguments.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from passkey_check import psql

COMPILE_TASKS = frozenset({"draft", "fact_check", "review"})
STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(\.\d+)?[+-]\d{2}(:\d{2})?$")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
USD_RE = re.compile(r"^\d+(\.\d{1,6})?$")
COLUMNS = ("run_id", "stage", "task", "attempt", "model", "input", "output", "thinking", "cache_write_5m",
           "cache_write_1h", "cache_read", "usd")
TOKENS = ("input", "output", "thinking", "cache_write_5m", "cache_write_1h", "cache_read")


def settle_sql(since: str) -> str:
    """The one read: settle rows since the run started (psql -At: `|` between fields, NULL as empty)."""
    if not STAMP_RE.fullmatch(since):
        raise ValueError("--since is not a database timestamp")
    return (  # noqa: S608 — the only interpolated value matched STAMP_RE above
        "SELECT run_id, stage, task, attempt, model, input, output, thinking, cache_write_5m,"
        " cache_write_1h, cache_read, settled_usd FROM agent_spend"
        f" WHERE kind = 'settle' AND created_at >= '{since}'::timestamptz ORDER BY id;"
    )


def operation_for(task: str, run_id: str, resumed: frozenset[str]) -> str | None:
    """FR-DOD-10's attribution; None for a task no operation measures."""
    if task == "tutor":
        return "tutor.ask"
    if task in COMPILE_TASKS:
        return "lesson.compile_resume" if run_id in resumed else "lesson.compile"
    return None


def ledger_rows(text: str, resumed: frozenset[str]) -> tuple[list[dict[str, object]], dict[str, int]]:
    """psql's rows → ledger.jsonl objects, and the unattributed rows per task. A malformed row raises."""
    rows: list[dict[str, object]] = []
    skipped: dict[str, int] = {}
    for line in text.splitlines():
        if not line:
            continue
        values = line.split("|")  # stage, task and model are identifiers: a `|` shows as a bad column count
        if len(values) != len(COLUMNS):
            raise ValueError("unexpected column count from psql")
        raw = dict(zip(COLUMNS, values, strict=True))
        if not (UUID_RE.fullmatch(raw["run_id"]) and USD_RE.fullmatch(raw["usd"]) and raw["attempt"].isdigit()):
            raise ValueError("unexpected value from psql")
        operation = operation_for(raw["task"], raw["run_id"], resumed)
        if operation is None:
            skipped[raw["task"]] = skipped.get(raw["task"], 0) + 1
            continue
        row: dict[str, object] = {
            "operation": operation, "run_id": raw["run_id"], "stage": raw["stage"],
            "attempt": int(raw["attempt"]), "model": raw["model"], "usd": raw["usd"],
        }
        for key in TOKENS:  # psql -At prints NULL as an empty field
            if raw[key] and not raw[key].isdigit():
                raise ValueError("unexpected token count from psql")
            row[key] = int(raw[key]) if raw[key] else None
        rows.append(row)
    return rows, skipped


def read_resumed(path: str | None) -> frozenset[str]:
    if path is None:
        return frozenset()
    ids = [s.strip() for s in Path(path).read_text(encoding="utf-8").splitlines() if s.strip()]
    if not all(UUID_RE.fullmatch(i) for i in ids):
        raise ValueError("--resumed holds a line that is not a run id")
    return frozenset(ids)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ledger.jsonl for the Definition-of-Done report")
    parser.add_argument("--project", required=True, help="the compose project (reader status --json .project)")
    parser.add_argument("--print-now", action="store_true", help="print the database clock and exit")
    parser.add_argument("--since", help="database timestamp taken before the measured run")
    parser.add_argument("--out", help="ledger.jsonl to write (replaced)")
    parser.add_argument("--resumed", help="file of run ids this run resumed, one per line")
    args = parser.parse_args(argv)
    if args.print_now:
        code, now = psql(args.project, "SELECT now();")
        if code != 0 or not STAMP_RE.fullmatch(now):
            print("dod_ledger: the database clock could not be read", file=sys.stderr)
            return 1
        print(now)
        return 0
    if not args.since or not args.out:
        parser.print_usage(sys.stderr)
        return 2
    try:
        sql = settle_sql(args.since)
        resumed = read_resumed(args.resumed)
    except ValueError as e:
        print(f"dod_ledger: {e}", file=sys.stderr)
        return 2
    except OSError:
        print("dod_ledger: --resumed could not be read", file=sys.stderr)
        return 2
    code, out = psql(args.project, sql)
    if code != 0:
        print("dod_ledger: the agent_spend query failed", file=sys.stderr)
        return 1
    try:
        rows, skipped = ledger_rows(out, resumed)
    except ValueError as e:
        print(f"dod_ledger: {e}", file=sys.stderr)
        return 1
    Path(args.out).write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    for task, n in sorted(skipped.items()):
        print(f"dod_ledger: {n} settle row(s) of task {task} belong to no measured operation (not written)",
              file=sys.stderr)
    print(f"dod_ledger: {len(rows)} settle row(s) written", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
