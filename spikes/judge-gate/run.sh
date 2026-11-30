#!/usr/bin/env bash
# Spike judge-gate (ADR-0039 B10; docs/progress.yaml V.spike.judge-gate). THE OWNER RUNS THIS SCRIPT, against the
# running stack (`reader up`, the judge slots bound in reader.yaml, the pilot imported):
#
#   bash spikes/judge-gate/run.sh [--cap USD] [--concurrency N] [--project NAME] [--dry-run]
#
# Spends Agent SDK credit (Haiku 5.5 only). Before anything runs it prints the cost cap and the estimate
# (estimate.py, from measured numbers in this repository) and refuses when the estimate exceeds the cap or the cap
# exceeds WAVE_CAP_USD, the owner's allotment for this spike in the 2026-11-30 wave ($12 in all). The cap is also
# enforced server-side: every call carries a daily budget of (today's mcp-line spend + what is left of the cap), so
# SRV-AGENT's ledger refuses any call past it; the driver stops at the cap too.
#
# What it does: restarts worker-judge (so its cgroup memory.peak covers this run only), samples its memory with
# `docker stats` every second, runs driver.py inside the `worker` container (`docker compose exec`, the same way the
# live checks reach the stack; no secret is read, printed or passed: the container already holds its own), with the
# evaluation set on stdin, then analyze.py on the host. The shipped policy.json is not touched: the driver builds the
# spike policies in memory. Do not run a compile at the same time (the worker's agent-proxy quota is shared).
# Outputs in spikes/judge-gate/results/<UTC time>/: rows.jsonl (ids, enums, counts, seconds, USD; no question, card or
# model text), mem.tsv, memory.peak, summary.json. The last lines printed are the budget.ledger row and the summary.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
WAVE_CAP_USD=2.50   # owner 2026-11-30: the judge-gate spike's share of this wave's $12; raising it is the owner's call
CAP="$WAVE_CAP_USD"
CONCURRENCY=4
PROJECT=reader
DRY=0
while (($#)); do
  case "$1" in
    --cap) CAP="$2"; shift 2 ;;
    --concurrency) CONCURRENCY="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "usage: $0 [--cap USD] [--concurrency 1-8] [--project NAME] [--dry-run]" >&2; exit 2 ;;
  esac
done
[[ "$CAP" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]] || { echo "--cap must be a USD amount like 2.50" >&2; exit 2; }
[[ "$CONCURRENCY" =~ ^[1-8]$ ]] || { echo "--concurrency must be 1-8" >&2; exit 2; }
EVAL="$REPO/spec/fixtures/eval/pilot-eval-v1.yaml"
QUESTIONS=$(grep -c '^  - id: ' "$EVAL" || true)
[[ "$QUESTIONS" -gt 0 ]] || { echo "no questions found in $EVAL" >&2; exit 2; }

estimate_json="$(python3 "$HERE/estimate.py" --questions "$QUESTIONS" --json)"
upper="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["usd_upper"])' "$estimate_json")"
echo "judge-gate: cost cap \$$CAP (owner allotment \$$WAVE_CAP_USD); estimate upper \$$upper for $QUESTIONS questions"
python3 "$HERE/estimate.py" --questions "$QUESTIONS"
python3 - "$CAP" "$WAVE_CAP_USD" "$upper" <<'PY' || exit 3
import sys
from decimal import Decimal
cap, wave, upper = (Decimal(v) for v in sys.argv[1:])
if cap > wave:
    sys.exit(f"refused: the cap ${cap} exceeds the owner's allotment ${wave}; raising it is the owner's decision")
if upper > cap:
    sys.exit(f"refused: the estimate ${upper} exceeds the cap ${cap}")
PY
((DRY)) && { echo "dry run: nothing started"; exit 0; }

dc() { docker compose -p "$PROJECT" "$@"; }
worker="$(dc ps -q worker)"; lane="$(dc ps -q worker-judge)"
[[ -n "$worker" && -n "$lane" ]] || { echo "refused: the stack '$PROJECT' is not running (reader up)" >&2; exit 3; }
OUT="$HERE/results/$(date -u +%Y%m%dT%H%M%SZ)"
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

set +e
dc exec -T -e CAP_USD="$CAP" -e CONCURRENCY="$CONCURRENCY" worker python -c "$(cat "$HERE/driver.py")" \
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
echo "budget.ledger row: - { task: V.spike.judge-gate, usd: $spent, date: $(date -u +%F), funding: test_budget_usd, what: \"spikes/judge-gate/results/$(basename "$OUT")\" }"
exit "$status"
