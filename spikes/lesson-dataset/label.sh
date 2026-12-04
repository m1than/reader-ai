#!/usr/bin/env bash
# Spike lesson-dataset, labelling pass (README "Labelling pass"; owner approval: docs/decisions/2026-12-04-owner-confirm.md
# item 3). One Claude Haiku 5.5 call per thinking moment of the newest private dataset.
#
#   bash spikes/lesson-dataset/label.sh [--cap USD]     # paid: at most the cap, hard cap $0.10
#   bash spikes/lesson-dataset/label.sh --dry-run       # free: synthetic fixture F01, a fake model, no network
#
# Input: the newest ~/reader-live/datasets/lessons-<ts>/ with a manifest.json (from run.sh). Output, in that
# directory: labels.jsonl and labels-manifest.json (0600), and labels-work-<ts>/ (0700: requests, replies, the
# per-call spend, the container's stderr). stdout carries counts, rule codes and USD only.
#
# Spends Agent SDK credit (Haiku 5.5 only). Refuses before any call: a cap above $0.10 or above the live budget left
# (docs/progress.yaml), an estimate (upper bound) above what is left of the cap after every earlier labelling run,
# a dataset that is already labelled. During the run a call starts only when what is left covers its reserve.
#
# Token: like spikes/tutor-call/run.sh, this runner reads the Keychain item reader-ai/claude-oauth-token and pipes it
# to the container on stdin, never printed, never in `docker inspect`. THE OWNER RUNS THIS SCRIPT, or the agent once
# the owner grants it (a budget.*_by_agent line and an allow rule, as for tutor-call). The dry run reads no secret.
set -euo pipefail
umask 077
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
IMAGE=reader-spike-compile          # the compile-cost image: python 3.14 + claude-agent-sdk, non-root (as tutor-call)
CAP_USD=0.10
DRY=0
while (($#)); do
  case "$1" in
    --cap) CAP_USD="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "usage: $0 [--cap USD] [--dry-run]" >&2; exit 2 ;;
  esac
done
[[ "$CAP_USD" =~ ^0?\.[0-9]{1,2}$|^0$ ]] || { echo "--cap must be a USD amount like 0.10" >&2; exit 2; }

cd "$REPO"
py() { uv run --quiet --project server python -I "$HERE/label.py" "$@"; }
py self-test
# The container's (and the dry run's) entry: the first stdin line is the token; an empty line or a line that looks
# like a request (a failed Keychain read) stops before any call. The rest of stdin is the requests.
ENTRY='IFS= read -r CLAUDE_CODE_OAUTH_TOKEN || exit 3; case "$CLAUDE_CODE_OAUTH_TOKEN" in ""|"{"*) exit 3 ;; esac; export CLAUDE_CODE_OAUTH_TOKEN; exec "$@"'

if ((DRY)); then
  BASE="$(mktemp -d)"
  chmod 700 "$BASE"
  DATASET="$BASE/lessons-dryrun"
  mkdir -m 700 "$DATASET"
  uv run --quiet --project server python -I "$HERE/build.py" --selftest --out "$DATASET" >/dev/null
else
  BASE="$HOME/reader-live/datasets"
  DATASET=""
  for d in "$BASE"/lessons-*/; do
    [[ -f "$d/manifest.json" && -f "$d/moments.jsonl" ]] && DATASET="${d%/}"
  done
  [[ -n "$DATASET" ]] || { echo "refused: no dataset under ~/reader-live/datasets (run spikes/lesson-dataset/run.sh)" >&2; exit 3; }
  # the item's attributes only (no -w): refuse before anything is prepared when the Keychain item is missing
  security find-generic-password -s reader-ai -a claude-oauth-token >/dev/null 2>&1 \
    || { echo "refused: the Keychain item reader-ai/claude-oauth-token is missing" >&2; exit 3; }
  docker build -q --platform linux/arm64 -t "$IMAGE" "$HERE/../compile-cost" >/dev/null \
    || { echo "refused: the image $IMAGE did not build" >&2; exit 3; }
fi
# One labelling run at a time under BASE: the cap check reads the other runs' spend
LOCK="$BASE/.label-lock"
mkdir "$LOCK" 2>/dev/null || { echo "refused: another labelling run holds $(basename "$LOCK") (remove it if none runs)" >&2; exit 3; }
if ((DRY)); then trap 'rm -rf "$BASE"' EXIT; else trap 'rmdir "$LOCK"' EXIT; fi

echo "dataset $(basename "$DATASET")$( ((DRY)) && echo ' (dry run: synthetic fixture F01, fake token line, fake model)')"
WORK="$DATASET/labels-work-$(date -u +%Y%m%dT%H%M%SZ)"
py prepare --dataset "$DATASET" --work "$WORK" --cap "$CAP_USD" --progress "$REPO/docs/progress.yaml" || exit 3
LEFT="$(jq -r .left_usd "$WORK/budget.json")"

set +e
if ((DRY)); then
  { echo dry-run-placeholder-not-a-token && cat "$WORK/requests.jsonl"; } \
    | sh -c "$ENTRY" sh env CAP_REMAINING="$LEFT" \
        uv run --quiet --project server python -I "$HERE/label.py" call --fake 2>"$WORK/call.stderr" \
    | py collect --dataset "$DATASET" --work "$WORK"
  status=("${PIPESTATUS[@]}")
else
  # `&&`: when the Keychain read fails nothing follows, the container's `read` gets EOF and no call starts
  { security find-generic-password -s reader-ai -a claude-oauth-token -w && cat "$WORK/requests.jsonl"; } \
    | docker run --rm -i --platform linux/arm64 -e CAP_REMAINING="$LEFT" \
        --read-only --tmpfs /home/worker:uid=1000,size=256m --tmpfs /tmp:uid=1000,size=256m \
        --cap-drop ALL --security-opt no-new-privileges --memory 2g --memory-swap 2g --pids-limit 256 \
        -v "$HERE/label.py:/app/label.py:ro" \
        --entrypoint sh "$IMAGE" -c "$ENTRY" sh timeout -s KILL 1800 python /app/label.py call \
        2>"$WORK/call.stderr" \
    | py collect --dataset "$DATASET" --work "$WORK"
  status=("${PIPESTATUS[@]}")
fi
set -e
echo "exit codes: ${status[*]} (Keychain read + requests, model calls, collector)"
echo "call stderr: $(wc -c < "$WORK/call.stderr" | tr -d ' ') bytes in $(basename "$WORK")/call.stderr (owner only; may hold text)"
read -r settled counted < <(py spent --work "$WORK")
echo "spend settled_usd $settled counted_usd $counted (counted >= settled when a call never settled)"
if ((!DRY)); then
  echo "budget.ledger row: - { task: V.lesson-dataset-label, usd: $counted, date: $(date -u +%F), funding: live_runs_usd, what: \"label.sh, Haiku 5.5, $(basename "$DATASET")\" }"
fi
for s in "${status[@]}"; do ((s == 0)) || exit 1; done
