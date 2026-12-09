#!/usr/bin/env bash
# Spike mission-cost (README.md): ADR-0046 Decision 9, pre-registered in prereg.json (tag mission-cost-2026-12-09): one L02
# compile at the configuration principle-pair-retest passed (A1 on, draft and revise at 64,000 output tokens, measure_revise
# false), with the owner's mission in the drafter's input and the far cases forced onto the mission surface. Under
# budget.mission_cost_by_agent: $8 for the run and $8 lifetime (one run). This file is the exact script the budget line
# names (paid_followups_confirm (1), owner 2026-12-09).
#   bash spikes/mission-cost/run.sh --dry-run    fake model, synthetic mission: no network, no Keychain, no mission file, $0
#   bash spikes/mission-cost/run.sh              the paid run (the agent, under mission_cost_by_agent), only after the
#                                                principle-pair-retest pass and when the owner's mission file exists
# MISSION_FILE defaults to ~/reader-live/mission.md (the owner writes it; its first ```json block is the mission, ADR-0046
# D5). It is read by driver.py prep only: never printed, never catted, never passed in the environment, and refused when it
# lies inside the repository. Its sha256 and the run's stage outputs stay in ~/reader-live/mission-cost/<run-id>/ (mode 700).
# Before the run driver.py refuses unless budget.live_runs_usd - budget.spent_usd - this spike's recorded spend covers the
# cap, the lifetime spend + $8 <= $8, the requires line (principle-pair-retest passed) and same_harness_as (diagram-cost's
# approved harness tree) hold. Numbers go to results/<run-id>/ (committed).
# Source pages: data/spikes/compile-cost/source (PDF pages 60-84, as spikes/compile-cost; override with SOURCE_DIR); their
# rendering must hash to the pre-registered sha256. Token: the Keychain item reader-ai/claude-oauth-token is piped straight
# into the container on stdin, exported only inside it, never printed and never in `docker inspect` (the
# spikes/compile-cost pattern).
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
[[ $# -eq 0 ]] || { echo "usage: bash spikes/mission-cost/run.sh [--dry-run]"; exit 2; }

SRC="${SOURCE_DIR:-$REPO/data/spikes/compile-cost/source}"
RESULTS="$HERE/results"
MISSION_FILE="${MISSION_FILE:-$HOME/reader-live/mission.md}"
[[ -f "$MISSION_FILE" ]] || { echo "mission file missing: the owner writes it (unit 04 shape)"; exit 2; }
# An absolute, physical path, so that the cd below cannot change what it names; refused inside the repository.
MISSION_FILE="$(cd "$(dirname "$MISSION_FILE")" && pwd -P)/$(basename "$MISSION_FILE")"
REPO_P="$(cd "$REPO" && pwd -P)"
case "$MISSION_FILE" in "$REPO_P"/*) echo "MISSION_FILE is inside the repository: refused (learner data stays outside)"; exit 2;; esac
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
  PRIVATE="$HOME/reader-live/mission-cost/$RUN_ID"
  WORK="$(mktemp -d)"
  trap 'rm -rf "$WORK"' EXIT
  mkdir -p "$NUM"
  mkdir -p -m 700 "$PRIVATE"
  # prep prints counts only (mission keys, outcome characters, use contexts, bytes) and the config tree; the mission's
  # text and sha256 never leave the private directory and the config file in the work directory.
  PREP="$(python3 -E "$LIB" prep "$PREREG" "$WORK/config.json" "$RUN_ID" --mission "$MISSION_FILE" --private-dir "$PRIVATE")"
  echo "mission (counts only): $PREP"
  TREE="$(printf '%s\n' "$PREP" | jq -r .config_tree)"
  security find-generic-password -s reader-ai -a claude-oauth-token -w | docker run --rm -i --platform linux/arm64 \
    --name "prereq-cost-$RUN_ID" --label prereq-cost=1 -e CAP_S=7200 -e SPIKE_IMAGE="$IMAGE" \
    --read-only --tmpfs /home/worker:uid=1000,size=256m --tmpfs /tmp:uid=1000,size=256m \
    --cap-drop ALL --security-opt no-new-privileges --memory 2g --memory-swap 2g --pids-limit 256 \
    -v "$SRC:/in/source:ro" -v "$WORK/config.json:/in/config.json:ro" \
    -v "$PRIVATE:/out/text" -v "$NUM:/out/numbers" \
    "$IMAGE" /in/config.json || echo "container exited non-zero (the run is closed as void if it left no summary)"
  python3 -E "$LIB" close "$PREREG" "$NUM" --tree "$TREE"
  echo "run $RUN_ID spent \$$(python3 -E "$LIB" spent "$PREREG" "$NUM")"
  python3 -E "$LIB" ledger-row "$PREREG" "$NUM"
  OUT="$(python3 -E "$HERE/evaluate.py" "$RESULTS" | jq -r --arg r "$RUN_ID" '.runs[] | select(.run_id == $r) | .outcome')"
  python3 -E "$LIB" log-line "$PREREG" "$NUM" agent "${OUT:-void}" -- bash spikes/mission-cost/run.sh
  rm -rf "$WORK"
  if grep -q '"stop": "no_summary"' "$NUM/summary.json"; then
    echo "the container left no summary: investigate before running again"; break
  fi
done
python3 -E "$HERE/evaluate.py" "$RESULTS"
