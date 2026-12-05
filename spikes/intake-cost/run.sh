#!/usr/bin/env bash
# Spike intake-cost (ADR-0046 Decision 9; README.md is the pre-registration). Three synthetic personas, each run once
# through the I2 goal intake with claude-sonnet-5-5 (the tutor's model).
#
#   bash spikes/intake-cost/run.sh             # paid: lifetime cap $1.00 (budget.intake_cost_by_agent)
#   bash spikes/intake-cost/run.sh --dry-run   # free: a fake model, no network, no Keychain, no Docker
#
# Output: spikes/intake-cost/results/<UTC run id>/ (synthetic personas only, no book text, no secret): budget.json,
# run.json, spend.jsonl, calls.jsonl, transcripts.jsonl, verdict.json. The container's stderr goes to
# ~/reader-live/intake-cost/<run id>.stderr (0600, outside the repository). stdout: counts, codes and USD only, then
# the budget.ledger row.
#
# Refuses before any call: a live budget left (docs/progress.yaml) below the $1.00 cap; an earlier measured run (no
# re-roll); an upper estimate above what is left of the lifetime cap after every earlier run under results/;
# pre-registered files that differ from HEAD. During the run a call starts only when what is left covers its reserve.
#
# Token: as spikes/lesson-dataset/label.sh, this runner reads the Keychain item reader-ai/claude-oauth-token and pipes
# it to the container on stdin, never printed, never in `docker inspect`. The agent may run it (budget
# intake_cost_by_agent, owner 2026-12-05). The dry run reads no secret.
set -euo pipefail
umask 077
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
IMAGE=reader-spike-intake-cost      # built from spikes/compile-cost (python 3.14 + claude-agent-sdk, non-root)
DRY=0
while (($#)); do
  case "$1" in
    --dry-run) DRY=1; shift ;;
    *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
  esac
done

cd "$REPO"
py() { uv run --quiet --project server python -I "$HERE/intake.py" "$@"; }
py self-test
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
# The container's (and the dry run's) entry: the first stdin line is the token; an empty line stops before any call.
ENTRY='IFS= read -r CLAUDE_CODE_OAUTH_TOKEN || exit 3; [ -n "$CLAUDE_CODE_OAUTH_TOKEN" ] || exit 3; export CLAUDE_CODE_OAUTH_TOKEN; exec "$@"'

if ((DRY)); then
  BASE="$(mktemp -d)"
  trap 'rm -rf "$BASE"' EXIT
  RESULTS="$BASE/results"
  mkdir -m 700 "$RESULTS"
  STDERR="$BASE/call.stderr"
else
  # the pre-registered configuration is the committed one
  if ! git diff --quiet HEAD -- spikes/intake-cost ':(exclude)spikes/intake-cost/results' \
     || [[ -n "$(git ls-files --others --exclude-standard -- spikes/intake-cost ':(exclude)spikes/intake-cost/results')" ]]; then
    echo "refused: spikes/intake-cost differs from HEAD (commit the pre-registered files first)" >&2; exit 3
  fi
  RESULTS="$HERE/results"
  mkdir -p "$RESULTS"
  PRIV="$HOME/reader-live/intake-cost"
  mkdir -p -m 700 "$PRIV"
  STDERR="$PRIV/$RUN_ID.stderr"
  # the item's attributes only (no -w): refuse before anything is prepared when the Keychain item is missing
  security find-generic-password -s reader-ai -a claude-oauth-token >/dev/null 2>&1 \
    || { echo "refused: the Keychain item reader-ai/claude-oauth-token is missing" >&2; exit 3; }
  docker build -q --platform linux/arm64 --label intake-cost -t "$IMAGE" "$HERE/../compile-cost" >/dev/null \
    || { echo "refused: the image $IMAGE did not build" >&2; exit 3; }
fi
# One run at a time: the cap check reads the other runs' spend
LOCK="$RESULTS/.lock"
mkdir "$LOCK" 2>/dev/null || { echo "refused: another run holds $LOCK (remove it if none runs)" >&2; exit 3; }
if ((DRY)); then trap 'rm -rf "$BASE"' EXIT; else trap 'rmdir "$LOCK"' EXIT; fi

OUT="$RESULTS/$RUN_ID"
echo "run $RUN_ID$( ((DRY)) && echo ' (dry run: fake token line, fake model, numbers are not measurements)')"
INTAKE_COST_COMMIT="$(git rev-parse HEAD)" py prepare --out "$OUT" --results "$RESULTS" \
  --progress "$REPO/docs/progress.yaml" $( ((DRY)) && echo --dry-run) || exit 3
LEFT="$(jq -r .left_usd "$OUT/budget.json")"

set +e
if ((DRY)); then
  echo dry-run-placeholder-not-a-token \
    | sh -c "$ENTRY" sh env CAP_REMAINING="$LEFT" \
        uv run --quiet --project server python -I "$HERE/intake.py" call --dir "$HERE" --fake 2>"$STDERR" \
    | py collect --out "$OUT" --dry-run
  status=("${PIPESTATUS[@]}")
else
  # The Keychain read's output is the container's only stdin; when it fails, `read` gets EOF and no call starts
  security find-generic-password -s reader-ai -a claude-oauth-token -w \
    | docker run --rm -i --platform linux/arm64 --name "intake-cost-$RUN_ID" --label intake-cost \
        -e CAP_REMAINING="$LEFT" \
        --read-only --tmpfs /home/worker:uid=1000,size=256m --tmpfs /tmp:uid=1000,size=256m \
        --cap-drop ALL --security-opt no-new-privileges --memory 2g --memory-swap 2g --pids-limit 256 \
        -v "$HERE/intake.py:/app/intake.py:ro" -v "$HERE/script.json:/app/script.json:ro" \
        -v "$HERE/personas.json:/app/personas.json:ro" -v "$HERE/intake-v1.md:/app/intake-v1.md:ro" \
        --entrypoint sh "$IMAGE" -c "$ENTRY" sh timeout -s KILL 900 python /app/intake.py call --dir /app \
        2>"$STDERR" \
    | py collect --out "$OUT"
  status=("${PIPESTATUS[@]}")
fi
set -e
echo "exit codes: ${status[*]} (token line, intakes, collector)"
echo "call stderr: $(wc -c < "$STDERR" | tr -d ' ') bytes$( ((DRY)) || echo " in ~/reader-live/intake-cost/$RUN_ID.stderr (owner only)")"
read -r settled counted < <(py spent --out "$OUT")
echo "spend settled_usd $settled counted_usd $counted (counted >= settled when a call never settled)"
if ((!DRY)); then
  outcome="$(jq -r .outcome "$OUT/verdict.json" 2>/dev/null || echo none)"
  echo "budget.ledger row: - { task: V.spike.intake-cost, usd: $counted, date: $(date -u +%F), funding: live_runs_usd, what: \"intake-cost run $RUN_ID, 3 synthetic personas through I2 on claude-sonnet-5-5, outcome $outcome; spikes/intake-cost/results/$RUN_ID/\" }"
fi
for s in "${status[@]}"; do ((s == 0)) || exit 1; done
