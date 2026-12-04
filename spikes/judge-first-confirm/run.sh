#!/usr/bin/env bash
# ADR-0040 stage 2 confirmation run (SRV-SEARCH kl_owner_judge_first (7)-(9); RESULT.md). One command per run:
#
#   bash spikes/judge-first-confirm/run.sh --run 1|2 [--cap USD] [--concurrency N] [--project NAME] [--dry-run]
#
# Against the running stack (`reader up` built from a commit with this task's code; tasks.judge.find bound to haiku;
# the pilot imported with its prefixes overlay active; no compile at the same time). Spends Agent SDK credit (Haiku
# 5.5 only). Refuses, before it touches the stack: a cap above $1.00 or above the live budget left
# (docs/progress.yaml), an estimate above the cap, a start outside the morning (06:00-11:59) and evening
# (18:00-23:59) Gulf-time windows, run 2 within 6 h of run 1 or in run 1's window, and a run number already started
# under this pre-registration (no re-roll). Restarts worker-judge (its cgroup memory.peak then covers this run),
# samples its memory every second, runs driver.py inside the `worker` container (no secret is read, printed or
# passed) and analyze.py on the host; after run 2 it prints the decision and the mem_limit value.
# Outputs: spikes/judge-first-confirm/results/<prereg>/run-<n>-<UTC>/ (rows.jsonl, mem.tsv, memory.peak,
# memory.events, summary.json).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
ALLOT_USD=1.00
RUN=""
CAP="$ALLOT_USD"
CONCURRENCY=4
PROJECT=reader
DRY=0
while (($#)); do
  case "$1" in
    --run) RUN="$2"; shift 2 ;;
    --cap) CAP="$2"; shift 2 ;;
    --concurrency) CONCURRENCY="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "usage: $0 --run 1|2 [--cap USD] [--concurrency 1-8] [--project NAME] [--dry-run]" >&2; exit 2 ;;
  esac
done
[[ "$RUN" =~ ^[12]$ ]] || { echo "--run must be 1 or 2" >&2; exit 2; }
[[ "$CAP" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]] || { echo "--cap must be a USD amount like 1.00" >&2; exit 2; }
[[ "$CONCURRENCY" =~ ^[1-8]$ ]] || { echo "--concurrency must be 1-8" >&2; exit 2; }
EVAL="$REPO/spec/fixtures/eval/pilot-eval-v1.yaml"
QUESTIONS=$(grep -c '^  - id: ' "$EVAL" || true)
[[ "$QUESTIONS" -gt 0 ]] || { echo "no questions found in $EVAL" >&2; exit 2; }
# The pre-registration (kl_owner_judge_first (8)): the harness, RESULT.md down to "## Results", the questions and
# the policy. A change to any of them is a new pre-registration with two new runs.
PREREG="$( { cat "$HERE/run.sh" "$HERE/driver.py" "$HERE/analyze.py" "$HERE/estimate.py"
             sed '/^## Results/,$d' "$HERE/RESULT.md"
             cat "$EVAL" "$REPO/server/src/reader/search/policy/policy.json"; } | shasum -a 256 | cut -c1-12)"
RESULTS="$HERE/results/$PREREG"
if [[ -n "$(git -C "$REPO" status --porcelain --untracked-files=no -- server deploy sandbox spec/fixtures/eval \
  spikes/judge-first-confirm)" ]]; then
  echo "refused: uncommitted changes under server/, deploy/, sandbox/, spec/fixtures/eval/ or the harness" >&2
  ((DRY)) || exit 3
fi
GIT_COMMIT="$(git -C "$REPO" rev-parse HEAD)"
CODE_TREES="$(git -C "$REPO" rev-parse HEAD:server HEAD:deploy HEAD:sandbox | paste -sd, -)"

estimate_json="$(python3 "$HERE/estimate.py" --questions "$QUESTIONS" --json)"
python3 - "$CAP" "$ALLOT_USD" "$estimate_json" "$REPO/docs/progress.yaml" "$RUN" "$PREREG" <<'PY' || exit 3
import json, re, sys
from decimal import Decimal
cap, allot = Decimal(sys.argv[1]), Decimal(sys.argv[2])
est = json.loads(sys.argv[3])
text = open(sys.argv[4], encoding="utf-8").read()
budget = Decimal(re.search(r"^  live_runs_usd: ([0-9.]+)", text, re.M).group(1))
spent = Decimal(re.search(r"^  spent_usd: ([0-9.]+)", text, re.M).group(1))
left = budget - spent
upper = Decimal(str(est["usd_upper"]))
print(f"judge-first-confirm run {sys.argv[5]} (pre-registration {sys.argv[6]}): cap ${cap} (ceiling ${allot}); "
      f"live budget left ${left:.2f} (live_runs_usd {budget} - spent {spent}); estimate per run upper ${upper} "
      f"({est['calls_max']} at ${est['upper_per_call_usd']}), expected ${est['usd_expected']}; two runs upper "
      f"${est['two_runs_upper']}, expected ${est['two_runs_expected']}")
if cap > allot:
    sys.exit(f"refused: the cap ${cap} exceeds ${allot}, this harness's ceiling per run")
if cap > left:
    sys.exit(f"refused: the cap ${cap} exceeds the live budget left ${left:.2f}")
if upper > cap:
    sys.exit(f"refused: the estimate ${upper} exceeds the cap ${cap}")
PY
python3 "$HERE/analyze.py" --self-test >/dev/null
mkdir -p "$RESULTS"
python3 "$HERE/analyze.py" --may-start "$RUN" "$RESULTS" || exit 3
echo "before arm J the owner's recorded judge.find outputs for the pilot pack are deleted (judges.forget_pack)"
((DRY)) && { echo "dry run: nothing started"; exit 0; }

dc() { docker compose -p "$PROJECT" "$@"; }
worker="$(dc ps -q worker)"; lane="$(dc ps -q worker-judge)"
[[ -n "$worker" && -n "$lane" ]] || { echo "refused: the stack '$PROJECT' is not running (reader up)" >&2; exit 3; }
IMAGE_ID="$(docker inspect -f '{{.Image}}' "$worker"),$(docker inspect -f '{{.Image}}' "$lane")"
EXPECT=""
for dir in "$RESULTS"/run-$((3 - RUN))-*; do   # the other run's fingerprint, if it started
  [[ -f "$dir/rows.jsonl" ]] || continue
  EXPECT="$(python3 -c 'import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.strip()]
print(next((json.dumps(r["fingerprint"]) for r in rows if r["kind"]=="start"), ""))' "$dir/rows.jsonl")"
  [[ -n "$EXPECT" ]] && break
done
OUT="$RESULTS/run-$RUN-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"

docker restart "$lane" >/dev/null   # memory.peak then covers this run
for _ in $(seq 1 60); do
  [[ "$(docker inspect -f '{{.State.Health.Status}}' "$lane")" == healthy ]] && break
  sleep 2
done
[[ "$(docker inspect -f '{{.State.Health.Status}}' "$lane")" == healthy ]] \
  || { echo "refused: worker-judge is not healthy after its restart" >&2; exit 3; }
docker inspect -f '{{.RestartCount}} {{.State.StartedAt}}' "$lane" > "$OUT/lane.before"

( while :; do
    printf '%s\t%s\n' "$(date -u +%s)" "$(docker stats --no-stream --format '{{.MemUsage}}' "$lane" 2>/dev/null)"
    sleep 1
  done ) > "$OUT/mem.tsv" &
sampler=$!
trap 'kill "$sampler" 2>/dev/null || true' EXIT

set +e
dc exec -T -e CAP_USD="$CAP" -e CONCURRENCY="$CONCURRENCY" -e RUN="$RUN" -e PREREG="$PREREG" \
  -e GIT_COMMIT="$GIT_COMMIT" -e CODE_TREES="$CODE_TREES" -e IMAGE_ID="$IMAGE_ID" -e EXPECT_FINGERPRINT="$EXPECT" \
  worker python -c "$(cat "$HERE/driver.py")" \
  < "$EVAL" | sed -l -n 's/^JG //p' > "$OUT/rows.jsonl"   # line-buffered (macOS sed): the start row lands at once
status=${PIPESTATUS[0]}
set -e
kill "$sampler" 2>/dev/null || true
docker inspect -f '{{.RestartCount}} {{.State.StartedAt}}' "$lane" > "$OUT/lane.after"
dc exec -T worker-judge cat /sys/fs/cgroup/memory.peak > "$OUT/memory.peak" 2>/dev/null || true
dc exec -T worker-judge cat /sys/fs/cgroup/memory.events > "$OUT/memory.events" 2>/dev/null || true
dc exec -T worker-judge cat /sys/fs/cgroup/memory.stat > "$OUT/memory.stat" 2>/dev/null || true
dc exec -T worker-judge du -sk /tmp > "$OUT/tmp.du" 2>/dev/null || true   # leaked CLI HOMEs would show here
echo "driver exit $status; rows $(wc -l < "$OUT/rows.jsonl")"
if ! grep -q '"kind": "start"' "$OUT/rows.jsonl"; then
  echo "the driver refused before the run started (no spend, no start row); see its message above" >&2
  exit "$status"
fi
other=""
for dir in "$RESULTS"/run-$((3 - RUN))-*; do   # the other run, if it started (a refused attempt has no start row)
  [[ -f "$dir/rows.jsonl" ]] && grep -q '"kind": "start"' "$dir/rows.jsonl" && { other="$dir"; break; }
done
if [[ -n "$other" ]]; then
  python3 "$HERE/analyze.py" "$other" "$OUT"
else
  python3 "$HERE/analyze.py" "$OUT"
fi
spent="$(python3 -c 'import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.strip()]
print(next((r["spent_usd"] for r in rows if r["kind"]=="end"), "unknown (no end row)"))' "$OUT/rows.jsonl")"
echo "budget.ledger row: - { task: V.owner-judge-first, usd: $spent, date: $(date -u +%F), funding: live_runs_usd, what: \"spikes/judge-first-confirm/results/$PREREG/$(basename "$OUT")\" }"
exit "$status"
