#!/usr/bin/env bash
# Spike retrieval-search (RESULT.md). THE OWNER RUNS THIS SCRIPT against the running stack (`reader up` from this
# checkout, bashir-2025 imported, its prefixes overlay active). Zero credit: never_judge, no judge wired.
#
#   bash spikes/retrieval-search/run.sh --out DIR [--project NAME] [--dry-run]
#
# 1. refuses unless the checkout's policy.json gate is never_judge; analyze.py --self-test;
# 2. --dry-run: prints the split and the plan (configs, finds at most; driver.py --plan on the host) and stops;
# 3. ledger-before.json (prefix-find's http_find.py --ledger);
# 4. driver.py inside `worker` (one `docker compose exec`): the whole search, in memory (RESULT.md "Method");
# 5. ledger-after.json; analyze.py OUT prints the summary JSON (also OUT/summary.json).
# DIR must be outside the repository; outputs hold ids, pages, counts and sizes only. Exit 0 only when valid.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
OUT=""
PROJECT=reader
DRY=0
USAGE="usage: $0 --out DIR [--project NAME] [--dry-run]"
while (($#)); do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$OUT" ]] || { echo "$USAGE  (--out is required)" >&2; exit 2; }
parent="$(cd "$(dirname "$OUT")" 2>/dev/null && pwd -P)" || { echo "the parent of $OUT must exist" >&2; exit 2; }
OUT="$parent/$(basename "$OUT")"
case "$OUT/" in "$REPO/"*) echo "$OUT must be outside the repository" >&2; exit 2 ;; esac

py() { (cd "$REPO" && uv run --quiet --project server python -I "$@"); }
gate="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["gate"]["mode"])' \
  "$REPO/server/src/reader/search/policy/policy.json")"
[[ "$gate" == never_judge ]] || { echo "refused: the search policy's gate is $gate, not never_judge" >&2; exit 3; }
py spikes/retrieval-search/analyze.py --self-test >/dev/null
input() { py spikes/prefix-find/http_find.py --questions-json | py spikes/retrieval-search/analyze.py --driver-input; }
echo "retrieval-search: zero credit; one in-memory policy search in the worker (owner channel at 2,000, then" \
  "the tutor channel for the finalists); output $OUT" >&2
if ((DRY)); then
  py spikes/retrieval-search/analyze.py --split
  input | py spikes/retrieval-search/driver.py --plan | sed -n 's/^RS //p'
  exit 0
fi

dc() { docker compose -p "$PROJECT" "$@"; }
[[ -n "$(dc ps -q worker)" ]] || { echo "refused: the stack '$PROJECT' is not running (reader up)" >&2; exit 3; }
mkdir -p "$OUT"
py spikes/prefix-find/http_find.py --ledger "$OUT/ledger-before.json" --project "$PROJECT"
set +e
input | dc exec -T worker python -c "$(cat "$HERE/driver.py")" | sed -n 's/^RS //p' > "$OUT/search.jsonl"
status=${PIPESTATUS[1]}
set -e
py spikes/prefix-find/http_find.py --ledger "$OUT/ledger-after.json" --project "$PROJECT"
py spikes/retrieval-search/analyze.py "$OUT"
valid="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["valid"])' "$OUT/summary.json")"
[[ "$valid" == True ]] || { echo "retrieval-search: the run is NOT valid (see checks in $OUT/summary.json)" >&2; exit 1; }
exit "$status"
