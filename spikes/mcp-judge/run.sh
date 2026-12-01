#!/usr/bin/env bash
# Spike mcp-judge (ADR-0039 B10 follow-up; docs/progress.yaml V.spike.mcp-judge). THE OWNER RUNS THIS SCRIPT, against
# the running stack (`reader up`, tasks.judge.find bound to haiku in reader.yaml, the pilot imported, its prefixes
# overlay active):
#
#   bash spikes/mcp-judge/run.sh [--mode levers|e] [--arms e0[,e3[,e4]]] [--allot USD] [--cap USD]
#                                [--concurrency N] [--project NAME] [--dry-run]
#   (--mode e: the arm E grader run, RESULT.md "Arm E: cards without context, graded")
#
# Spends Agent SDK credit (Haiku 5.5 only). Prints the cap, the live budget left (docs/progress.yaml) and the estimate
# (estimate.py) first; refuses when the estimate exceeds the cap, the cap exceeds ALLOT_USD or the budget left.
# The cap is also enforced server-side, as in spikes/judge-gate: every call carries a daily budget of (today's
# mcp-line spend + what is left of the cap). Same mechanics as spikes/judge-gate/run.sh: restarts worker-judge (its
# cgroup memory.peak then covers this run), samples its memory every second, runs judge-gate's driver as a library
# plus this spike's driver.py inside the `worker` container (no secret is read, printed or passed), analyze.py on the
# host. policy.json is not touched (spike policies are built in memory). Do not compile at the same time.
# Outputs in spikes/mcp-judge/results/<UTC time>/: rows.jsonl, mem.tsv, memory.peak, summary.json.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
# The coordinator's limits (2026-12-01): $2.50 for the levers run, $1.00 for the arm E run (MODE e). `--allot` is the
# owner's decision to raise it, never above the live budget left.
MODE=levers
ARMS=e0
ALLOT_USD=""
CAP=""
CONCURRENCY=4
PROJECT=reader
DRY=0
while (($#)); do
  case "$1" in
    --mode) MODE="$2"; shift 2 ;;
    --arms) ARMS="$2"; shift 2 ;;
    --allot) ALLOT_USD="$2"; shift 2 ;;
    --cap) CAP="$2"; shift 2 ;;
    --concurrency) CONCURRENCY="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "usage: $0 [--mode levers|e] [--arms e0[,e3[,e4]]] [--allot USD] [--cap USD] [--concurrency 1-8]" \
         "[--project NAME] [--dry-run]" >&2; exit 2 ;;
  esac
done
case "$MODE" in
  levers) ALLOT_USD="${ALLOT_USD:-2.50}" ;;
  e) ALLOT_USD="${ALLOT_USD:-1.00}"
     [[ "$ARMS" =~ ^e0(,e3(,e4)?)?$ ]] || { echo "--arms must be e0, e0,e3 or e0,e3,e4" >&2; exit 2; } ;;
  *) echo "--mode must be levers or e" >&2; exit 2 ;;
esac
CAP="${CAP:-$ALLOT_USD}"
[[ "$ALLOT_USD" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]] || { echo "--allot must be a USD amount like 1.15" >&2; exit 2; }
[[ "$CAP" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]] || { echo "--cap must be a USD amount like 2.50" >&2; exit 2; }
[[ "$CONCURRENCY" =~ ^[1-8]$ ]] || { echo "--concurrency must be 1-8" >&2; exit 2; }
EVAL="$REPO/spec/fixtures/eval/pilot-eval-v1.yaml"
QUESTIONS=$(grep -c '^  - id: ' "$EVAL" || true)
[[ "$QUESTIONS" -gt 0 ]] || { echo "no questions found in $EVAL" >&2; exit 2; }

estimate_json="$(python3 "$HERE/estimate.py" --questions "$QUESTIONS" --mode "$MODE" --arms "$ARMS" --json)"
echo "mode $MODE$([[ "$MODE" == e ]] && echo ", arms $ARMS")"
python3 - "$CAP" "$ALLOT_USD" "$estimate_json" "$REPO/docs/progress.yaml" "$CONCURRENCY" <<'PY' || exit 3
import json, re, sys
from decimal import Decimal
cap, allot = Decimal(sys.argv[1]), Decimal(sys.argv[2])
est = json.loads(sys.argv[3])
text = open(sys.argv[4], encoding="utf-8").read()
budget = Decimal(re.search(r"^  live_runs_usd: ([0-9.]+)", text, re.M).group(1))
spent = Decimal(re.search(r"^  spent_usd: ([0-9.]+)", text, re.M).group(1))
left = budget - spent
upper = Decimal(str(est["usd_upper"]))
print(f"mcp-judge: cost cap ${cap} (allotment ${allot}); live budget left ${left:.2f} (live_runs_usd {budget} - "
      f"spent {spent}); estimate upper ${upper} (calls {est['calls_max']} at ${est['upper_per_call_usd']} each), "
      f"expected ${est['usd_expected']}; judge.input_cap_tokens 3000, find p95 limit 2.5 s, concurrency {sys.argv[5]}")
if allot > Decimal("2.50"):
    sys.exit(f"refused: the allotment ${allot} exceeds $2.50, this spike's ceiling (the driver's own limit)")
if allot > left:
    sys.exit(f"refused: the allotment ${allot} exceeds the live budget left ${left:.2f}")
if cap > allot:
    sys.exit(f"refused: the cap ${cap} exceeds the allotment ${allot}; raising it is the owner's decision (--allot)")
if cap > left:
    sys.exit(f"refused: the cap ${cap} exceeds the live budget left ${left:.2f}")
if upper > cap:
    sys.exit(f"refused: the estimate ${upper} exceeds the cap ${cap}")
PY
python3 "$HERE/analyze.py" --self-test >/dev/null
((DRY)) && { echo "dry run: nothing started"; exit 0; }
# The cap rides on the daily ledger scope (today's mcp-line spend + what is left); a run across 00:00 UTC would
# restart that day and could let the cap be read against the wrong day's spend. About 20 minutes long: keep clear.
minute=$((10#$(date -u +%H) * 60 + 10#$(date -u +%M)))
if ((minute < 30 || minute >= 23 * 60 + 30)); then
  echo "refused: within 30 minutes of 00:00 UTC (the daily ledger scope turns over); start after 00:30 UTC" >&2
  exit 3
fi

dc() { docker compose -p "$PROJECT" "$@"; }
worker="$(dc ps -q worker)"; lane="$(dc ps -q worker-judge)"
[[ -n "$worker" && -n "$lane" ]] || { echo "refused: the stack '$PROJECT' is not running (reader up)" >&2; exit 3; }
OUT="$HERE/results/$([[ "$MODE" == e ]] && echo e-)$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"

docker restart "$lane" >/dev/null   # memory.peak then covers this run
for _ in $(seq 1 60); do
  [[ "$(docker inspect -f '{{.State.Health.Status}}' "$lane")" == healthy ]] && break
  sleep 2
done
[[ "$(docker inspect -f '{{.State.Health.Status}}' "$lane")" == healthy ]] \
  || { echo "refused: worker-judge is not healthy after its restart" >&2; exit 3; }

( while :; do
    printf '%s\t%s\n' "$(date -u +%s)" "$(docker stats --no-stream --format '{{.MemUsage}}' "$lane" 2>/dev/null)"
    sleep 1
  done ) > "$OUT/mem.tsv" &
sampler=$!
trap 'kill "$sampler" 2>/dev/null || true' EXIT

program="$(cat "$REPO/spikes/judge-gate/driver.py")"$'\n'"$(cat "$HERE/driver.py")"
set +e
dc exec -T -e CAP_USD="$CAP" -e CONCURRENCY="$CONCURRENCY" -e JG_AS_LIBRARY=1 -e MODE="$MODE" -e ARMS="$ARMS" \
  worker python -c "$program" \
  < "$EVAL" | sed -n 's/^JG //p' > "$OUT/rows.jsonl"
status=${PIPESTATUS[0]}
set -e
kill "$sampler" 2>/dev/null || true
dc exec -T worker-judge cat /sys/fs/cgroup/memory.peak > "$OUT/memory.peak" 2>/dev/null || true
echo "driver exit $status; rows $(wc -l < "$OUT/rows.jsonl")"
python3 "$HERE/analyze.py" "$OUT"
spent="$(python3 -c 'import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.strip()]
print(next((r["spent_usd"] for r in rows if r["kind"]=="end"), "unknown (no end row)"))' "$OUT/rows.jsonl")"
echo "budget.ledger row: - { task: V.spike.mcp-judge, usd: $spent, date: $(date -u +%F), funding: live_runs_usd, what: \"spikes/mcp-judge/results/$(basename "$OUT")\" }"
exit "$status"
