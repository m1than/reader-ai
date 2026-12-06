#!/usr/bin/env bash
# Spike prerequisites-cost (README.md). Now the re-measure of 2026-12-06 (driver.PREREG): two L02 compiles without
# A1, draft and revise at 64,000 output tokens, each capped at $8; $16 lifetime over every run in results/, the
# 2026-12-05 joint runs included ($12.74 left for the re-measure).
#   bash spikes/prerequisites-cost/run.sh --dry-run    fake model, synthetic source: no network, no Keychain, $0
#   bash spikes/prerequisites-cost/run.sh              the paid runs (owner, or the agent under a *_by_agent line)
# Paid: runs until two measured runs of the re-measure exist (or run 1 already fails), re-running one void run once; before
# each run driver.py refuses unless budget.live_runs_usd - budget.spent_usd - this spike's recorded spend
# (docs/progress.yaml) covers the remaining cap and the spike's lifetime spend + $8 <= $16. A harness void (no summary)
# stops the loop until a fixing commit. Numbers go to results/<run-id>/ (committed); stage outputs (book-derived
# text) to the gitignored data/spikes/prerequisites-cost/runs/<run-id>/. Source pages: data/spikes/compile-cost/source
# (PDF pages 60-84, as spikes/compile-cost; override with SOURCE_DIR); their rendering must hash to the pre-registered
# sha256. Token: the Keychain item reader-ai/claude-oauth-token is piped straight into the container on stdin,
# exported only inside it, never printed and never in `docker inspect` (the spikes/compile-cost pattern).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"

if [[ "${1:-}" == "--dry-run" ]]; then
  cd "$HERE" && exec python3 -E dryrun.py
fi
[[ $# -eq 0 ]] || { echo "usage: bash spikes/prerequisites-cost/run.sh [--dry-run]"; exit 2; }

SRC="${SOURCE_DIR:-$REPO/data/spikes/compile-cost/source}"
RESULTS="$HERE/results"
TEXT_ROOT="$REPO/data/spikes/prerequisites-cost/runs"
cd "$HERE"

# The pre-registration, the code and the inputs it reads are committed (spike skill §1): no change outside results/.
if [[ -n "$(git -C "$REPO" status --porcelain -- spikes/prerequisites-cost ':(exclude)spikes/prerequisites-cost/results' \
      spec/fixtures/SRV-SKILLS/skills.yaml spec/fixtures/SRV-AGENT/pricing.yaml spikes/compile-cost/lesson-L02.json)" ]]; then
  echo "uncommitted changes in the spike or its inputs: commit the pre-registration first"; exit 1
fi
COMMIT="$(git -C "$REPO" rev-parse HEAD)"
python3 -E driver.py source-sha "$SRC" >/dev/null || { echo "source does not match the pre-registered sha256"; exit 1; }

# No run of this spike may still be spending (a killed run.sh leaves its container running).
if [[ -n "$(docker ps -q --filter label=prereq-cost)" ]]; then
  echo "a prereq-cost container is still running: wait for it or stop it first"; exit 1
fi
# The Keychain item exists (checked without its value: no -w, output discarded).
security find-generic-password -s reader-ai -a claude-oauth-token >/dev/null 2>&1 \
  || { echo "Keychain item reader-ai/claude-oauth-token not found (or locked)"; exit 1; }

IMAGE="reader-spike-prereq-cost:${COMMIT:0:12}"
docker build -q --platform linux/arm64 --label prereq-cost=1 -t "$IMAGE" "$HERE" >/dev/null
mkdir -p "$RESULTS"
while :; do
  next="$(python3 -E driver.py next "$RESULTS" "$REPO/docs/progress.yaml" "$COMMIT")"
  echo "next: $next"
  [[ "$next" == run ]] || break
  RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
  NUM="$RESULTS/$RUN_ID"
  TEXT="$TEXT_ROOT/$RUN_ID"
  WORK="$(mktemp -d)"
  mkdir -p "$NUM" "$TEXT"
  python3 -E driver.py prep "$WORK/config.json" "$RUN_ID" "$COMMIT"
  security find-generic-password -s reader-ai -a claude-oauth-token -w | docker run --rm -i --platform linux/arm64 \
    --name "prereq-cost-$RUN_ID" --label prereq-cost=1 -e CAP_S=7200 -e SPIKE_IMAGE="$IMAGE" \
    --read-only --tmpfs /home/worker:uid=1000,size=256m --tmpfs /tmp:uid=1000,size=256m \
    --cap-drop ALL --security-opt no-new-privileges --memory 2g --memory-swap 2g --pids-limit 256 \
    -v "$SRC:/in/source:ro" -v "$WORK/config.json:/in/config.json:ro" \
    -v "$TEXT:/out/text" -v "$NUM:/out/numbers" \
    "$IMAGE" /in/config.json || echo "container exited non-zero (the run is closed as void if it left no summary)"
  python3 -E driver.py close "$NUM" "$COMMIT"
  echo "run $RUN_ID spent \$$(python3 -E driver.py spent "$NUM")"
  rm -rf "$WORK"
  if grep -q '"stop": "no_summary"' "$NUM/summary.json"; then
    echo "the container left no summary: investigate before running again"; break
  fi
done
python3 -E evaluate.py "$RESULTS"
