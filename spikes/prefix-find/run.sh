#!/usr/bin/env bash
# Spike prefix-find (ADR-0039 B1; SRV-INGEST FR-INGEST-47, SRV-SEARCH FR-SEARCH-35). THE OWNER RUNS THIS SCRIPT,
# against the running stack (`reader up` from this checkout, the bashir-2025 pilot imported, its prefixes overlay
# active). It spends nothing: every find runs under the shipped `never_judge` gate and no judge is wired.
#
#   bash spikes/prefix-find/run.sh --out DIR [--project NAME] [--url URL] [--baseline-rows ROWS] [--dry-run]
#
# What it does, in order (spikes/prefix-find/RESULT.md "Method"):
#   1. refuses unless the checkout's policy.json gate is never_judge; analyze.py --self-test;
#   2. ledger-before.json: the agent_spend row count and sum (psql through the live library);
#   3. http_find.py: one owner session (e2e/live/lib/plan_live.session_sql, as kl.sh), POST /api/find on the owner
#      channel: the 90 brain-eval-v1 questions at budget 2,000 (MCP) and 21,000 (tutor), the 40 tutor-bench
#      questions at 21,000 (P2's gold_in_find predictor); the session row is deleted afterwards;
#   4. tutor_driver.py inside the `worker` container (`docker compose exec`, as spikes/judge-gate): the tutor's own
#      retrieval (channel tutor, material scope, rule (e) passages, build_prompt) for the 40 and the 90 questions,
#      plus the prefixes overlay status (ids and counts);
#   5. ledger-after.json; analyze.py prints the summary JSON (also OUT/summary.json).
# DIR must be outside the repository. Outputs hold ids, pages, counts and byte sizes only: no question, card, span
# or prefix text. Exit 0 only when the run is valid (zero spend, no judge, every find answered).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
OUT=""
PROJECT=reader
URL="${READER_URL:-https://localhost}"
ROWS="/Users/m1than/Developer/reader-ai-live/spikes/judge-gate/results/20261130T113510Z/rows.jsonl"
DRY=0
USAGE="usage: $0 --out DIR [--project NAME] [--url URL] [--baseline-rows ROWS] [--dry-run]"
while (($#)); do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --url) URL="$2"; shift 2 ;;
    --baseline-rows) ROWS="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$OUT" ]] || { echo "$USAGE  (--out is required)" >&2; exit 2; }
parent="$(cd "$(dirname "$OUT")" 2>/dev/null && pwd -P)" || { echo "the parent of $OUT must exist" >&2; exit 2; }
OUT="$parent/$(basename "$OUT")"
case "$OUT/" in "$REPO/"*) echo "$OUT must be outside the repository" >&2; exit 2 ;; esac
[[ -f "$ROWS" ]] || { echo "the judge-gate baseline $ROWS is missing (--baseline-rows)" >&2; exit 2; }

py() { (cd "$REPO" && uv run --quiet --project server python -I "$@"); }
gate="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["gate"]["mode"])' \
  "$REPO/server/src/reader/search/policy/policy.json")"
[[ "$gate" == never_judge ]] || { echo "refused: the search policy's gate is $gate, not never_judge" >&2; exit 3; }
py spikes/prefix-find/analyze.py --self-test >/dev/null
echo "prefix-find: zero credit (gate never_judge, no judge wired); 220 owner-channel finds over HTTP, 130 tutor-channel" \
  "finds in the worker; output $OUT" >&2
if ((DRY)); then
  py spikes/prefix-find/analyze.py --baseline-only --baseline-rows "$ROWS" \
    | python3 -c 'import json,sys; print(json.dumps({"dry_run": True, "out": sys.argv[1], "baselines": json.load(sys.stdin)}))' "$OUT"
  exit 0
fi

dc() { docker compose -p "$PROJECT" "$@"; }
[[ -n "$(dc ps -q worker)" && -n "$(dc ps -q api)" ]] || { echo "refused: the stack '$PROJECT' is not running (reader up)" >&2; exit 3; }
mkdir -p "$OUT"
py spikes/prefix-find/http_find.py --ledger "$OUT/ledger-before.json" --project "$PROJECT"
status=0
py spikes/prefix-find/http_find.py --out "$OUT" --url "$URL" --project "$PROJECT" >&2 || status=$?
set +e
py spikes/prefix-find/http_find.py --questions-json \
  | dc exec -T worker python -c "$(cat "$HERE/tutor_driver.py")" | sed -n 's/^PF //p' > "$OUT/tutor.jsonl"
driver=${PIPESTATUS[1]}
set -e
((driver == 0)) || status=$driver
py spikes/prefix-find/http_find.py --ledger "$OUT/ledger-after.json" --project "$PROJECT"
rm -f "$OUT/caddy-root.crt"
py spikes/prefix-find/analyze.py "$OUT" --baseline-rows "$ROWS"
valid="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["valid"])' "$OUT/summary.json")"
[[ "$valid" == True ]] || { echo "prefix-find: the run is NOT valid (see validity in $OUT/summary.json)" >&2; exit 1; }
exit "$status"
