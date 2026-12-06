#!/usr/bin/env bash
# Spike thinking-probe (V.thinking-off follow-up; README.md is the pre-registration), probe 3 (README "Probe 3"). On
# claude-sonnet-5-5 only (Opus refused the value itself in probe 2): two tool-less calls with MAX_THINKING_TOKENS=0,
# CLAUDE_CODE_DISABLE_THINKING=1 (the CLI adds no clear_thinking edit) and
# CLAUDE_CODE_EXTRA_BODY={"thinking":{"type":"between_tools"}} (no control). Probes 1 (the capability
# override, run 20261205T212903Z) and 2 (between_tools alone, run 20261206T145451Z) are measured; their results stay in
# results/ and count against the lifetime cap.
#
#   bash spikes/thinking-probe/run.sh             # paid: lifetime cap $1.00 over every probe (thinking_probe_by_agent)
#   bash spikes/thinking-probe/run.sh --dry-run   # free: the same image and CLI against a local stub upstream, run
#                                                 # with --network none, a placeholder token line, no Keychain
#
# Output: spikes/thinking-probe/results/<UTC run id>/ (synthetic prompt, no book text, no secret): budget.json,
# run.json, spend.jsonl, calls.jsonl, verdict.json. Host-global, outside the repository (0700):
# ~/reader-live/thinking-probe/ledger.jsonl (one start and one end row per run: the lifetime cap and the per-model
# no-re-roll record every checkout shares) and <run id>.stderr. stdout: codes, counts and USD, then the ledger row.
#
# Refuses before any call: a live budget left (docs/progress.yaml) below the $1.00 cap; every model already measured
# in this probe (no re-roll, per probe; a model measured earlier in it is skipped); an upper estimate above what is
# left of the lifetime cap; files under spikes/thinking-probe that differ from HEAD. During the run a call starts only
# when what is left covers its reserve.
#
# Token: as spikes/intake-cost/run.sh, this runner reads the Keychain item reader-ai/claude-oauth-token and pipes it to
# the container on stdin, never printed, never in `docker inspect`. The paid run of probe 3 waits for a recorded owner
# decision (README "Probe 3", Permission): prepare refuses it until budget.thinking_probe_by_agent grants
# "probe 3's <n>" on that same physical line (ASCII apostrophe).
# The dry run reads no secret.
set -euo pipefail
umask 077
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
IMAGE=reader-spike-thinking-probe
DRY=0
while (($#)); do
  case "$1" in
    --dry-run) DRY=1; shift ;;
    *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
  esac
done

cd "$REPO"
py() { uv run --quiet --project server python -I "$HERE/probe.py" "$@"; }
py self-test
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
# The container's entry: the first stdin line is the token; an empty line stops before any call.
ENTRY='IFS= read -r CLAUDE_CODE_OAUTH_TOKEN || exit 3; [ -n "$CLAUDE_CODE_OAUTH_TOKEN" ] || exit 3; export CLAUDE_CODE_OAUTH_TOKEN; exec "$@"'

if ((DRY)); then
  BASE="$(mktemp -d)"
  trap 'rm -rf "$BASE"' EXIT
  RESULTS="$BASE/results"
  HOSTREC="$BASE/host"
  mkdir -m 700 "$RESULTS" "$HOSTREC"
  STDERR="$BASE/call.stderr"
  NETWORK=none
else
  # the pre-registered configuration is the committed one (the Dockerfile included)
  if ! git diff --quiet HEAD -- spikes/thinking-probe ':(exclude)spikes/thinking-probe/results' \
     || [[ -n "$(git ls-files --others --exclude-standard -- spikes/thinking-probe ':(exclude)spikes/thinking-probe/results')" ]]; then
    echo "refused: spikes/thinking-probe differs from HEAD (commit the pre-registered files first)" >&2; exit 3
  fi
  RESULTS="$HERE/results"
  mkdir -p "$RESULTS"
  HOSTREC="$HOME/reader-live/thinking-probe"
  mkdir -p -m 700 "$HOSTREC"
  STDERR="$HOSTREC/$RUN_ID.stderr"
  # the item's attributes only (no -w): refuse before anything is prepared when the Keychain item is missing
  security find-generic-password -s reader-ai -a claude-oauth-token >/dev/null 2>&1 \
    || { echo "refused: the Keychain item reader-ai/claude-oauth-token is missing" >&2; exit 3; }
  NETWORK=bridge
fi
IMAGE_ID="$(docker build -q --platform linux/arm64 --label thinking-probe -t "$IMAGE" "$HERE")" \
  || { echo "refused: the image $IMAGE did not build" >&2; exit 3; }
LOCK="$HOSTREC/.lock"   # one run at a time: the cap check reads the other runs' spend
mkdir "$LOCK" 2>/dev/null || { echo "refused: another run holds $LOCK (remove it if none runs)" >&2; exit 3; }
if ((DRY)); then trap 'rm -rf "$BASE"' EXIT; else trap 'rmdir "$LOCK"' EXIT; fi

OUT="$RESULTS/$RUN_ID"
echo "run $RUN_ID$( ((DRY)) && echo ' (dry run: stub upstream, placeholder token, numbers are not measurements)')"
MODELS="$(THINKING_PROBE_COMMIT="$(git rev-parse HEAD)" THINKING_PROBE_IMAGE_ID="$IMAGE_ID" py prepare --out "$OUT" \
  --results "$RESULTS" --host "$HOSTREC" --progress "$REPO/docs/progress.yaml" $( ((DRY)) && echo --dry-run) \
  | tee /dev/stderr | tail -n 1)" || exit 3
LEFT="$(jq -r .left_usd "$OUT/budget.json")"

token_line() {
  if ((DRY)); then echo dry-run-placeholder-not-a-token
  else security find-generic-password -s reader-ai -a claude-oauth-token -w; fi
}
set +e
# The Keychain read's output is the container's only stdin; when it fails, `read` gets EOF and no call starts
token_line \
  | docker run --rm -i --platform linux/arm64 --name "thinking-probe-$RUN_ID" --label thinking-probe \
      --network "$NETWORK" -e CAP_REMAINING="$LEFT" -e THINKING_PROBE_DRY="$DRY" \
      --read-only --tmpfs /home/worker:uid=1000,size=256m --tmpfs /tmp:uid=1000,size=256m \
      --cap-drop ALL --security-opt no-new-privileges --memory 2g --memory-swap 2g --pids-limit 256 \
      -v "$HERE/probe.py:/app/probe.py:ro" \
      --entrypoint sh "$IMAGE_ID" -c "$ENTRY" sh timeout -s KILL 900 python -I /app/probe.py call --models "$MODELS" \
      2>"$STDERR" \
  | py collect --out "$OUT" --host "$HOSTREC" $( ((DRY)) && echo --dry-run)
status=("${PIPESTATUS[@]}")
set -e
echo "exit codes: ${status[*]} (token line, container, collector)"
echo "call stderr: $(wc -c < "$STDERR" | tr -d ' ') bytes$( ((DRY)) || echo " in ~/reader-live/thinking-probe/$RUN_ID.stderr (owner only)")"
read -r settled counted < <(py spent --out "$OUT")
if [[ -f "$OUT/verdict.json" ]]; then
  reported="$(jq -r '.spend.reported_usd // 0' "$OUT/verdict.json")"
  outcomes="$(jq -r '[.models | to_entries[] | "\(.key) \(.value.outcome)"] | join(", ")' "$OUT/verdict.json")"
else
  reported="unknown, see counted"; outcomes="none"
fi
echo "spend reported_usd $reported settled_usd $settled counted_usd $counted (counted >= settled >= reported)"
if ((!DRY)); then
  # usd: the SDK-reported total_cost_usd (spike skill section 6), the figure added to budget.spent_usd
  echo "budget.ledger row: - { task: V.spike.thinking-probe, usd: $reported, date: $(date -u +%F), funding: live_runs_usd, what: \"thinking-probe probe 3 (between_tools, CLAUDE_CODE_DISABLE_THINKING=1) run $RUN_ID, 2 calls per model ($MODELS), outcomes $outcomes; counted against the \$1 lifetime cap $counted; spikes/thinking-probe/results/$RUN_ID/\" }"
fi
for s in "${status[@]}"; do ((s == 0)) || exit 1; done
