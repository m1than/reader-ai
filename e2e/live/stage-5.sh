#!/usr/bin/env bash
# Stage-5 live check (docs/roadmap.md stage 5, "Agents and the compile pipeline"; AGENTS.md loop step 7) against
# `reader up` with the pilot imported and embedded (stage 3). Thin: it reuses e2e/live/plan.sh (course plan preview and
# confirm without compiling) and, only with --with-credit, e2e/live/slice.sh's `compile` and `lesson` steps (L02
# through the pipeline, then rendered with a lab run), and checks the compile's numbers in slice.sh's results. Exit
# items with no code or no live step yet are printed as `FAIL GAP ...` (lib.sh `gap`); the mapping is in
# docs/progress.yaml (V.stage-closure, S5.*).
#
#   bash e2e/live/stage-5.sh --config PATH --out DIR [--with-credit]
#
# Zero credit by default: plan.sh confirms with compile_first false, and slice.sh's `routes` step calls no model. Both
# write: plan.sh's confirm and the `routes` step's POST /api/pipeline/courses (the pilot plan; idempotent) create the
# pilot course and its lessons when they do not exist yet.
# --with-credit (opt-in, PAID): one L02 compile, posted without cap_usd, so the pipeline's default run cap of $8 stops
# it (SRV-PIPELINE RUN_CAP_USD, equal to budget.compile_cap_usd); the reported cap_usd is checked afterwards. A compile
# that reuses earlier steps (same input_sha256) spends less.
# --out must be outside the repository (screenshots show book text). Output: one PASS/FAIL line per check, then
# `STAGE 5: PASS|FAIL`. Nothing here prints a secret, a token, the environment or book text.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# shellcheck source=e2e/live/lib.sh
source "$ROOT/e2e/live/lib.sh"
# shellcheck source=e2e/live/lib/owner_api.sh
source "$ROOT/e2e/live/lib/owner_api.sh"

USAGE="usage: $0 --config PATH --out DIR [--with-credit]"
CONFIG="" OUT=""
CREDIT=0
while (($#)); do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --with-credit) CREDIT=1; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" && -n "$OUT" ]] || { echo "$USAGE" >&2; exit 2; }
CONFIG="$(cd "$(dirname "$CONFIG")" && pwd -P)/$(basename "$CONFIG")"
command -v reader >/dev/null || { [[ -x "$ROOT/server/.venv/bin/reader" ]] && export PATH="$ROOT/server/.venv/bin:$PATH"; }
for tool in reader jq curl uv docker openssl shasum; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
OUT="$(out_dir "$OUT" "$ROOT")" || exit 2
PROJECT="$(reader status --config "$CONFIG" --json 2>/dev/null | jq -r '.project // empty' 2>/dev/null || true)"
[[ -n "$PROJECT" ]] || { echo "no project: run reader up --config $CONFIG first" >&2; exit 2; }
if ((CREDIT)); then
  echo "PAID STEP: one L02 compile (Agent SDK credit), run cap \$8 (budget.compile_cap_usd); target \$4.35."
fi

section "Course plan (SRV-PLAN, WEB-PLAN; e2e/live/plan.sh, no compile)"
child plan "$OUT/plan.log" bash "$ROOT/e2e/live/plan.sh" --out "$OUT/plan" --project "$PROJECT"
gap "G1: an agent-proposed sector plan waits for the owner and a Telegram message arrives: POST /api/courses/{id}/sectors/proposals runs the agent (--with-credit) and the gate sends a real Telegram message, owner-run only"

# The head of the owner's events (FR-EVENTS-44: max(pos) over the owner's events, 0 when none), read from the database
# before the compile, so the SSE replay below covers this run's events only. The owner session is opened after the
# compile (a long compile could outlive its 60 minutes).
EVENTS_HEAD="$(db "SELECT COALESCE(max(pos), 0) FROM events WHERE owner_id = (SELECT id FROM users WHERE role = 'owner')" 2>/dev/null || true)"
[[ "$EVENTS_HEAD" =~ ^[0-9]+$ ]] || EVENTS_HEAD=""
trap close_session EXIT
sse_get() {   # sse_get SECONDS FILE LAST_EVENT_ID; curl exits 28 at --max-time: the normal end of a stream
  rm -f "$2"   # a failed curl writes no file: never read an earlier run's
  curl -sS -k -N --max-time "$1" -H "Last-Event-ID: $3" -o "$2" \
    -K <(printf 'cookie = "%s=%s"\n' "$COOKIE_NAME" "$SESSION") "$READER_URL/api/events" 2>/dev/null || true
}

section "Compile (SRV-AGENT, SRV-PIPELINE; e2e/live/slice.sh)"
RES="$OUT/slice/slice-results.json"
rm -f "$RES"   # never check an earlier run's numbers
if ((CREDIT)) && [[ -z "$EVENTS_HEAD" ]]; then
  check "the head of the owner's events is readable before the paid compile (the SSE check needs it)" false
  printf '  SKIP compile of L02 (no events head: no credit spent on a run whose SSE check cannot pass)\n'
elif ((CREDIT)); then
  child slice "$OUT/slice.log" bash "$ROOT/e2e/live/slice.sh" --config "$CONFIG" --out "$OUT/slice" \
    --steps routes,compile,lesson --no-ingest
  # The run route reports money as decimal strings (SRV-PIPELINE runs.py); tonumber takes either form.
  check "compile: run cap reported and at most \$8" jq -e '.compile.cap_usd != null and (.compile.cap_usd | tonumber) <= 8' "$RES"
  check "compile: reached G2 (state converged or open_findings)" \
    jq -e '.compile.state == "converged" or .compile.state == "open_findings"' "$RES"
  check "compile: spend <= \$4.35 (roadmap stage-5 target)" \
    jq -e '.compile.spent_usd != null and (.compile.spent_usd | tonumber) <= 4.35' "$RES"
  check "compile: G2 report present" jq -e '.compile.g2 != null' "$RES"
  # A run that reuses earlier steps (same input_sha256) spends less: the reused count says how full this compile was.
  printf '  INFO compile: %s s wall, $%s, %s of %s steps reused (record for stage 9)\n' \
    "$(jq -r '.compile.wall_s // "n/a"' "$RES" 2>/dev/null || echo n/a)" \
    "$(jq -r '.compile.spent_usd // "n/a"' "$RES" 2>/dev/null || echo n/a)" \
    "$(jq -r '[.compile.steps[]? | select(.reused == true)] | length' "$RES" 2>/dev/null || echo n/a)" \
    "$(jq -r '[.compile.steps[]?] | length' "$RES" 2>/dev/null || echo n/a)"
else
  child slice "$OUT/slice.log" bash "$ROOT/e2e/live/slice.sh" --config "$CONFIG" --out "$OUT/slice" \
    --steps routes --no-ingest
  printf '  SKIP compile of L02 (paid; run with --with-credit)\n'
fi

section "Pipeline events, publish and costs (SRV-PIPELINE FR-PIPELINE-36, -37, -43; owner session of this run, deleted on exit)"
open_session || true
# Each finished stage appends `pipeline.stage_done` (FR-PIPELINE-43), read back over SSE. With --with-credit the stream is
# replayed from the head read before this run's compile, so only this compile's events count and none is a FAIL. Without it
# no compile runs here: the owner's whole history (Last-Event-ID 0) is read, an earlier compile's events count, and none is a gap.
sse_stage_done() {   # sse_stage_done LAST_EVENT_ID
  sse_get 6 "$OUT/sse-stage-done.txt" "$1"
  grep -q '^event: pipeline.stage_done$' "$OUT/sse-stage-done.txt"
}
sse_stage_done_this_run() { [[ -n "$EVENTS_HEAD" ]] && sse_stage_done "$EVENTS_HEAD"; }
if ((CREDIT)); then
  check "SSE shows this compile's stages: pipeline.stage_done events on GET /api/events after the head read before it" sse_stage_done_this_run
elif sse_stage_done 0; then
  check "SSE shows the pipeline stages of an earlier compile: pipeline.stage_done events on GET /api/events (Last-Event-ID 0)" sse_stage_done 0
else
  gap "SSE shows each pipeline stage: needs a compile (--with-credit); no pipeline.stage_done event exists in the log yet"
fi
check "publish of an unknown run is 404 not_found (POST /api/compiles/{run_id}/publish, FR-PIPELINE-36)" \
  expect_code 404 not_found POST /api/compiles/00000000-0000-4000-8000-000000000000/publish
# Every unrouted path is 404 too, so the 404 above does not prove the route: a GET on a POST-only route is 405.
check "the publish route exists: GET /api/compiles/{run_id}/publish is 405 (a POST-only route; an unrouted path is 404)" \
  expect_code 405 '' GET /api/compiles/00000000-0000-4000-8000-000000000000/publish
gap "G2 waits, then publish: needs a compile that reached G2 (--with-credit) and publish writes the lesson, owner-run only"
costs_ok() {   # the lesson of ordinal 2 (L02), else the first lesson: its cost snapshot has the FR-PIPELINE-37 keys
  local lessons lesson
  lessons="$(body_of "$(api GET /api/lessons)")"
  lesson="$(jq -r '(.lessons // .) | ((map(select(.ordinal == 2))[0]) // .[0]) | .lesson_id // empty' <<<"$lessons")"
  [[ -n "$lesson" ]] || { echo "no lesson"; return 1; }
  expect 200 '(.lesson_id == "'"$lesson"'") and (.spent_usd | type == "string") and (.by_task | type == "object")
    and (.runs | type == "array") and (.sector_proposals | type == "array")' GET "/api/costs?lesson=$lesson"
}
check "GET /api/costs?lesson=<L02> answers the lesson's spend, by task, runs and sector proposals (FR-PIPELINE-37)" costs_ok
check "GET /api/costs with a malformed lesson id is 404 (FR-PIPELINE-37)" expect_code 404 not_found GET "/api/costs?lesson=nope"
gap "a seeded uncited claim blocks G2 live: needs a compile that reached G2 (--with-credit) and a seeded run (a DB write); covered offline: server/tests/pipeline/test_g2_and_findings.py, test_rules.py"
gap "G1 and G2 screens with Telegram on a waiting gate: needs a waiting gate (--with-credit) and sends a real Telegram message, owner-run only (the screens are specified in WEB-AUTHORING and tested in web/)"

if ((LIVE_FAIL == 0)); then echo "STAGE 5: PASS"; else echo "STAGE 5: FAIL"; fi
summary
