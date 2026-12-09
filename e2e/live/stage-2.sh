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
# Writes this stage makes (all free): one owner session row (deleted on exit); `dev.ping` events (3 per run) and one
# `dev.slept` event with a `dev.sleep` job row (1 s) through the loopback-only dev routes; the owner's events log keeps them.
# --out must be outside the repository (obs.sh's screenshots show lesson titles). Output: one PASS/FAIL line per
# check, then `STAGE 2: PASS|FAIL`. Nothing here prints a secret, a token or the environment.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# shellcheck source=e2e/live/lib.sh
source "$ROOT/e2e/live/lib.sh"
# shellcheck source=e2e/live/lib/owner_api.sh
source "$ROOT/e2e/live/lib/owner_api.sh"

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
for tool in reader jq curl uv docker openssl shasum; do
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

# The dev routes (SRV-EVENTS FR-EVENTS-45) serve a loopback instance's owner: one owner session row for this run, deleted on exit.
trap close_session EXIT
open_session || true
check "owner session row created for this run (deleted on exit)" \
  test "$(db "SELECT count(*) FROM sessions WHERE id_sha256 = decode('$SESSION_HASH', 'hex')")" = 1

# sse_read SECONDS FILE [LAST_EVENT_ID]: GET /api/events with curl -N for SECONDS (a timeout is the normal end), the
# stream into FILE. The cookie reaches curl through a config on a file descriptor, never a command line.
sse_read() {
  local -a extra=()
  [[ -z "${3-}" ]] || extra=(-H "Last-Event-ID: $3")
  curl -sS -k -N --max-time "$1" ${extra[@]+"${extra[@]}"} -o "$2" \
    -K <(printf 'cookie = "%s=%s"\n' "$COOKIE_NAME" "$SESSION") "$READER_URL/api/events" || true
}
# ping_pos NONCE: POST /api/dev/ping and print the event's pos.
ping_pos() { body_of "$(api POST /api/dev/ping "$(jq -cn --arg n "$1" '{nonce: $n}')")" | jq -er '.pos'; }

sse_ping_arrives() {   # a ping appended while a stream is open arrives as `event: dev.ping` with that nonce
  local nonce file="$OUT/sse-ping.txt" pos i
  nonce="s2-$(openssl rand -hex 4)"
  : >"$file" 2>/dev/null || true
  sse_read 8 "$file" &
  for ((i = 0; i < 40; i++)); do   # the stream is open once its first `id: <start>` line is written
    grep -q '^id: ' "$file" 2>/dev/null && break
    sleep 0.25
  done
  pos="$(ping_pos "$nonce")"
  wait
  grep -q '^event: dev.ping$' "$file" && grep -q "^id: $pos\$" "$file" && grep -q "\"nonce\":\"$nonce\"" "$file"
}
check "SSE: a dev ping arrives on GET /api/events over curl -N (SRV-EVENTS FR-EVENTS-44, -45)" sse_ping_arrives

sse_resume_no_gap() {   # two pings appended while no stream is open; a stream resumed after the first shows the second, not the first
  local a b file="$OUT/sse-resume.txt" pos_a pos_b
  a="s2-$(openssl rand -hex 4)"
  b="s2-$(openssl rand -hex 4)"
  pos_a="$(ping_pos "$a")" && pos_b="$(ping_pos "$b")" || return 1
  rm -f "$file"   # a failed curl writes no file: never read an earlier run's
  sse_read 4 "$file" "$pos_a"
  grep -q "^id: $pos_b\$" "$file" && grep -q "\"nonce\":\"$b\"" "$file" && ! grep -q "\"nonce\":\"$a\"" "$file"
}
check "SSE: resuming with Last-Event-ID shows the missed event and no repeat (SRV-EVENTS FR-EVENTS-44)" sse_resume_no_gap
malformed_last_event_id() {   # --max-time: a server that accepted the header would stream for ever
  local out
  out="$(curl -sS -k --max-time 5 -H 'Last-Event-ID: +5' -w '\n%{http_code}' \
    -K <(printf 'cookie = "%s=%s"\n' "$COOKIE_NAME" "$SESSION") "$READER_URL/api/events")" || return 1
  [[ "$(code_of "$out")" == 400 ]] && grep -q 'last_event_id_invalid' <<<"$(body_of "$out")"
}
check "SSE: a malformed Last-Event-ID is 400 last_event_id_invalid before the stream opens (FR-EVENTS-44)" malformed_last_event_id

sleep_job_completes_once() {   # a 1 s dev.sleep job ends succeeded with exactly one dev.slept event (FR-EVENTS-46)
  local nonce i
  nonce="s2-$(openssl rand -hex 4)"
  [[ "$(code_of "$(api POST /api/dev/sleep "$(jq -cn --arg n "$nonce" '{seconds: 1, nonce: $n}')")")" == 202 ]] || return 1
  for ((i = 0; i < 30; i++)); do
    body_of "$(api GET "/api/dev/sleep/$nonce")" | jq -e '.status == "succeeded" and .slept == 1' >/dev/null && return 0
    sleep 1
  done
  return 1
}
check "a dev.sleep job (1 s) completes once: status succeeded, one dev.slept event (POST /api/dev/sleep, FR-EVENTS-45, -46)" sleep_job_completes_once
gap "worker killed during a sleep job, the job completes once: kills the worker container, owner-run only (INV-EVENTS-2/-4 run offline in server/tests/jobs/test_jobs_db.py)"

section "Observability (SRV-OBS, e2e/live/obs.sh)"
child obs "$OUT/obs.log" bash "$ROOT/e2e/live/obs.sh" --out "$OUT/obs" --project "$PROJECT" ${OBS_ARGS[@]+"${OBS_ARGS[@]}"}

section "Notifications (SRV-NOTIFY)"
check "notification settings answer with channels, prefs and event kinds (GET /api/notifications, SRV-NOTIFY)" \
  expect 200 '(.channels | type == "array") and (.prefs | type == "object") and (.event_kinds | type == "array")' GET /api/notifications
gap "Telegram linked, POST /api/notifications/test reaches the phone: sends a real Telegram message, owner-run only"

if ((LIVE_FAIL == 0)); then echo "STAGE 2: PASS"; else echo "STAGE 2: FAIL"; fi
summary
