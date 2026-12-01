#!/usr/bin/env bash
# Spike tutor-sources (SRV-TUTOR FR-TUTOR-5 rule (e); follows spikes/prefix-find T1). THE OWNER RUNS THIS
# SCRIPT, against the running stack (`reader up` from this checkout, the bashir-2025 pilot imported, its prefixes
# overlay active). It spends nothing: the tutor's find runs under the shipped never_judge gate, no judge is wired,
# and no model is called.
#
#   bash spikes/tutor-sources/run.sh --out DIR [--project NAME] [--budgets 27000,35000] [--dry-run]
#
# --budgets: also run fills e and w3 at these sources budgets, in-process only (prompt cap = budget + 8,000;
# RESULT.md "Budget screen"). Nothing on disk changes.
#
#   1. refuses unless the checkout's policy.json gate is never_judge; analyze.py --self-test;
#   2. ledger-before.json: the agent_spend row count and sum (prefix-find's http_find.py --ledger);
#   3. driver.py inside `worker` (`docker compose exec`): the tutor's retrieval for the 40 questions, each
#      question's cards and rows filled by the 4 variants in-process (RESULT.md "Variants");
#   4. ledger-after.json; analyze.py prints the summary JSON (also OUT/summary.json).
# DIR must be outside the repository. Outputs hold ids, pages, counts and byte sizes only. Exit 0 only when the
# run is valid (zero spend, no judge, every question answered, variant e equal to the shipped rule (e)).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
OUT=""
PROJECT=reader
DRY=0
BUDGETS=""
USAGE="usage: $0 --out DIR [--project NAME] [--budgets B1,B2] [--dry-run]"
while (($#)); do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --budgets) BUDGETS="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$OUT" ]] || { echo "$USAGE  (--out is required)" >&2; exit 2; }
[[ -z "$BUDGETS" || "$BUDGETS" =~ ^[0-9]{5,6}(,[0-9]{5,6})*$ ]] || { echo "--budgets: bytes, comma-separated" >&2; exit 2; }
parent="$(cd "$(dirname "$OUT")" 2>/dev/null && pwd -P)" || { echo "the parent of $OUT must exist" >&2; exit 2; }
OUT="$parent/$(basename "$OUT")"
case "$OUT/" in "$REPO/"*) echo "$OUT must be outside the repository" >&2; exit 2 ;; esac

py() { (cd "$REPO" && uv run --quiet --project server python -I "$@"); }
gate="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["gate"]["mode"])' \
  "$REPO/server/src/reader/search/policy/policy.json")"
[[ "$gate" == never_judge ]] || { echo "refused: the search policy's gate is $gate, not never_judge" >&2; exit 3; }
py spikes/tutor-sources/analyze.py --self-test >/dev/null
echo "tutor-sources: zero credit (gate never_judge, no judge, no model); 40 tutor-channel finds in the worker," \
  "4 fill variants each; output $OUT" >&2
if ((DRY)); then
  echo "{\"dry_run\": true, \"out\": \"$OUT\", \"project\": \"$PROJECT\", \"budgets\": \"$BUDGETS\", \"variants\": [\"e\", \"g\", \"w3\", \"W\"]}"
  exit 0
fi

dc() { docker compose -p "$PROJECT" "$@"; }
[[ -n "$(dc ps -q worker)" ]] || { echo "refused: the stack '$PROJECT' is not running (reader up)" >&2; exit 3; }
mkdir -p "$OUT"
py spikes/prefix-find/http_find.py --ledger "$OUT/ledger-before.json" --project "$PROJECT"
set +e
py spikes/prefix-find/http_find.py --questions-json \
  | dc exec -T -e TS_BUDGETS="$BUDGETS" worker python -c "$(cat "$HERE/driver.py")" | sed -n 's/^TS //p' > "$OUT/tutor.jsonl"
status=${PIPESTATUS[1]}
set -e
py spikes/prefix-find/http_find.py --ledger "$OUT/ledger-after.json" --project "$PROJECT"
py spikes/tutor-sources/analyze.py "$OUT"
valid="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["valid"])' "$OUT/summary.json")"
[[ "$valid" == True ]] || { echo "tutor-sources: the run is NOT valid (see checks in $OUT/summary.json)" >&2; exit 1; }
exit "$status"
