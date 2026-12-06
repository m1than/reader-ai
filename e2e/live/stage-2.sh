#!/usr/bin/env bash
# Stage-2 live check (docs/roadmap.md stage 2, "Event backbone and notifications"; AGENTS.md loop step 7) against
# `reader up`. Thin: it reuses e2e/live/obs.sh for SRV-OBS and adds only what no other script checks. Exit items with
# no code or no live step yet are printed as `FAIL GAP ...` (lib.sh `gap`), so the stage cannot pass with them open;
# the mapping is in docs/progress.yaml (V.stage-closure, S2.*).
#
#   bash e2e/live/stage-2.sh --config PATH --out DIR [--no-browser] [--with-credit]
#
# Zero credit by default. --with-credit (opt-in, PAID) passes --with-credit to obs.sh: one tutor question, capped by
# SRV-TUTOR's per-question cap of $0.30, to check the job → agent.call → CLI span chain. The script refuses to start
# when this checkout's search policy has a judge gate on (then obs.sh's owner `find` could call the judge).
# --out must be outside the repository (obs.sh's screenshots show lesson titles). Output: one PASS/FAIL line per
# check, then `STAGE 2: PASS|FAIL`. Nothing here prints a secret, a token or the environment.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# shellcheck source=e2e/live/lib.sh
source "$ROOT/e2e/live/lib.sh"

USAGE="usage: $0 --config PATH --out DIR [--no-browser] [--with-credit]"
CONFIG="" OUT=""
OBS_ARGS=()
while (($#)); do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --no-browser) OBS_ARGS+=(--no-browser); shift ;;
    --with-credit) OBS_ARGS+=(--with-credit); shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" && -n "$OUT" ]] || { echo "$USAGE" >&2; exit 2; }
command -v reader >/dev/null || { [[ -x "$ROOT/server/.venv/bin/reader" ]] && export PATH="$ROOT/server/.venv/bin:$PATH"; }
for tool in reader jq curl uv; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
OUT="$(out_dir "$OUT" "$ROOT")" || exit 2
# obs.sh's owner `find` is free only while no judge gate is on (obs_live.py reads this checkout's policy): refuse to
# start otherwise, so neither the default path nor --with-credit can reach a judge call.
POLICY="$ROOT/server/src/reader/search/policy/policy.json"
jq -e '.gate.mode == "never_judge" and ((.channels.owner.judge_first.gate.mode // "never_judge") == "never_judge")' \
  "$POLICY" >/dev/null || { echo "search policy has a judge gate on: a find may spend credit; not started" >&2; exit 2; }
if [[ " ${OBS_ARGS[*]-} " == *" --with-credit "* ]]; then
  echo "PAID STEP: obs.sh --with-credit asks the tutor one question (cap \$0.30, SRV-TUTOR QUESTION_CAP_USD)."
fi
STATUS="$(reader status --config "$CONFIG" --json 2>/dev/null || true)"
PROJECT="$(jq -r '.project // empty' <<<"$STATUS" 2>/dev/null || true)"
[[ -n "$PROJECT" ]] || { echo "no project: run reader up --config $CONFIG first" >&2; exit 2; }

section "Jobs (SRV-EVENTS, jobs half)"
lanes_healthy() {
  jq -e '[.services[] | select(.name == "worker" or .name == "worker-judge")
          | select(.state == "running" and .health == "healthy")] | length == 2' <<<"$STATUS"
}
check "worker and worker-judge running and healthy (reader status)" lanes_healthy
gap "SSE /api/events: a dev ping arrives on curl -N (SRV-EVENTS stage-2 revision: typed events, outbox, SSE; deferred, not built)"
gap "SSE resume with Last-Event-ID shows no gap (same revision; not built)"
gap "worker killed during a sleep job, the job completes once (no live sleep job kind; INV-EVENTS-2/-4 run offline in server/tests/jobs/test_jobs_db.py)"

section "Observability (SRV-OBS, e2e/live/obs.sh)"
child obs "$OUT/obs.log" bash "$ROOT/e2e/live/obs.sh" --out "$OUT/obs" --project "$PROJECT" ${OBS_ARGS[@]+"${OBS_ARGS[@]}"}

section "Notifications (SRV-NOTIFY)"
gap "Telegram linked, POST /api/notifications/test reaches the phone (SRV-NOTIFY: no spec, no server/src/reader/notify)"

if ((LIVE_FAIL == 0)); then echo "STAGE 2: PASS"; else echo "STAGE 2: FAIL"; fi
summary
