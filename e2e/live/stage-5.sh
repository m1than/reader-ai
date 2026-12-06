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
for tool in reader jq curl uv; do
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
gap "G1: an agent-proposed plan with the sector taxonomy waits for the owner and a Telegram message arrives (SRV-PIPELINE defers plan generation; SRV-NOTIFY not built)"

section "Compile (SRV-AGENT, SRV-PIPELINE; e2e/live/slice.sh)"
RES="$OUT/slice/slice-results.json"
rm -f "$RES"   # never check an earlier run's numbers
if ((CREDIT)); then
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
gap "SSE shows each pipeline stage (SRV-EVENTS SSE not built; progress is polled from GET /api/compiles/{run_id})"
gap "G2 waits, then publish (no publish route: SRV-PIPELINE computes the G2 report only and defers publish)"
gap "GET /api/costs?lesson=L02 (no such route; the run's spend is GET /api/compiles/{run_id} spent_usd)"
gap "a seeded uncited claim blocks G2 live (covered offline: server/tests/pipeline/test_g2_and_findings.py, test_rules.py)"
gap "G1 and G2 screens with Telegram on a waiting gate (WEB-AUTHORING: no spec; the compile control and plan screen exist)"

if ((LIVE_FAIL == 0)); then echo "STAGE 5: PASS"; else echo "STAGE 5: FAIL"; fi
summary
