#!/usr/bin/env bash
# Spike diagram-cost (README.md): ADR-0047 Decision 2, pre-registered in prereg.json (tag diagram-cost-2026-12-09): two
# L02 compiles of the re-measure configuration (draft and revise at 64,000 output tokens, A1 off) with the drafter asked
# for exactly 3 diagrams. Under budget.diagram_cost_by_agent: $8 per run, $16 lifetime over every run in results/. This
# file is the exact script the budget line names (paid_followups_confirm (1), owner 2026-12-09).
#   bash spikes/diagram-cost/run.sh --dry-run    fake model, synthetic source: no network, no Keychain, $0
#   bash spikes/diagram-cost/run.sh              the paid runs (the agent, under diagram_cost_by_agent)
# Paid: runs until two measured runs exist (or run 1 already fails), re-running one void run once; before each run
# driver.py refuses unless budget.live_runs_usd - budget.spent_usd - this spike's recorded spend (docs/progress.yaml)
# covers the cap, and the lifetime spend + $8 <= $16. A harness void (no summary) stops the loop until a fixing commit.
# Numbers go to results/<run-id>/ (committed); stage outputs (book-derived text) to the gitignored
# data/spikes/diagram-cost/runs/<run-id>/. Source pages: data/spikes/compile-cost/source (PDF pages 60-84, as
# spikes/compile-cost; override with SOURCE_DIR); their rendering must hash to the pre-registered sha256. Token: the
# Keychain item reader-ai/claude-oauth-token is piped straight into the container on stdin, exported only inside it,
# never printed and never in `docker inspect` (the spikes/compile-cost pattern).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
LIB="$REPO/spikes/_lib/driver.py"
PREREG="$HERE/prereg.json"

if [[ "${1:-}" == "--dry-run" ]]; then
  (cd "$REPO/spikes/prerequisites-cost" && python3 -E dryrun.py) \
    && python3 -E "$REPO/spikes/_lib/dryrun_driver.py" \
    && cd "$HERE" && exec python3 -E dryrun.py
fi
[[ $# -eq 0 ]] || { echo "usage: bash spikes/diagram-cost/run.sh [--dry-run]"; exit 2; }

SRC="${SOURCE_DIR:-$REPO/data/spikes/compile-cost/source}"
RESULTS="$HERE/results"
TEXT_ROOT="$REPO/data/spikes/diagram-cost/runs"
cd "$HERE"

# The pre-registration, the code and the inputs it reads are committed (spike skill §1): no change outside results/.
python3 -E "$LIB" clean "$PREREG" || { echo "uncommitted changes in the spike or its inputs: commit the pre-registration first"; exit 1; }
COMMIT="$(git -C "$REPO" rev-parse HEAD)"
python3 -E "$LIB" source-sha "$PREREG" "$SRC" >/dev/null || { echo "source does not match the pre-registered sha256"; exit 1; }

# No run of this spike may still be spending (a killed run.sh leaves its container running).
if [[ -n "$(docker ps -q --filter label=prereq-cost)" ]]; then
  echo "a prereq-cost container is still running: wait for it or stop it first"; exit 1
fi
# The Keychain item exists (checked without its value: no -w, output discarded).
security find-generic-password -s reader-ai -a claude-oauth-token >/dev/null 2>&1 \
  || { echo "Keychain item reader-ai/claude-oauth-token not found (or locked)"; exit 1; }

IMAGE="reader-spike-prereq-cost:${COMMIT:0:12}"
docker build -q --platform linux/arm64 --label prereq-cost=1 -t "$IMAGE" "$REPO/spikes/prerequisites-cost" >/dev/null
mkdir -p "$RESULTS"
while :; do
  next="$(python3 -E "$LIB" next "$PREREG" "$RESULTS" "$REPO/docs/progress.yaml")"
  echo "next: $next"
  [[ "$next" == run ]] || break
  RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
  NUM="$RESULTS/$RUN_ID"
  TEXT="$TEXT_ROOT/$RUN_ID"
  WORK="$(mktemp -d)"
  trap 'rm -rf "$WORK"' EXIT
  mkdir -p "$NUM" "$TEXT"
  TREE="$(python3 -E "$LIB" prep "$PREREG" "$WORK/config.json" "$RUN_ID" | jq -r .config_tree)"
  security find-generic-password -s reader-ai -a claude-oauth-token -w | docker run --rm -i --platform linux/arm64 \
    --name "prereq-cost-$RUN_ID" --label prereq-cost=1 -e CAP_S=7200 -e SPIKE_IMAGE="$IMAGE" \
    --read-only --tmpfs /home/worker:uid=1000,size=256m --tmpfs /tmp:uid=1000,size=256m \
    --cap-drop ALL --security-opt no-new-privileges --memory 2g --memory-swap 2g --pids-limit 256 \
    -v "$SRC:/in/source:ro" -v "$WORK/config.json:/in/config.json:ro" \
    -v "$TEXT:/out/text" -v "$NUM:/out/numbers" \
    "$IMAGE" /in/config.json || echo "container exited non-zero (the run is closed as void if it left no summary)"
  python3 -E "$LIB" close "$PREREG" "$NUM" --tree "$TREE"
  echo "run $RUN_ID spent \$$(python3 -E "$LIB" spent "$PREREG" "$NUM")"
  python3 -E "$LIB" ledger-row "$PREREG" "$NUM"
  OUT="$(python3 -E "$HERE/evaluate.py" "$RESULTS" | jq -r --arg r "$RUN_ID" '.runs[] | select(.run_id == $r) | .outcome')"
  python3 -E "$LIB" log-line "$PREREG" "$NUM" agent "${OUT:-void}" -- bash spikes/diagram-cost/run.sh
  rm -rf "$WORK"
  if grep -q '"stop": "no_summary"' "$NUM/summary.json"; then
    echo "the container left no summary: investigate before running again"; break
  fi
done
python3 -E "$HERE/evaluate.py" "$RESULTS"
