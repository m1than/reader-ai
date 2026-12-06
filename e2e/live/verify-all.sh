#!/usr/bin/env bash
# One command for every automated live check of the slice against the running stack.
#
#   reader up --config ~/path/to/reader.yaml          # first; the reader.yaml declares the learner `live-check`
#   bash e2e/live/verify-all.sh --config ~/path/to/reader.yaml
#
# Runs e2e/live/stage-1.sh --drill (stack, edge, ADR-0026 secrets, software passkey, watcher, and the backup-restore
# drill on a throwaway Compose project) and the Playwright browser suite
# in e2e/web/live/ (CDP virtual passkey, lesson rendering, notebook cells, sandbox probes, CSP, axe), then
# e2e/live/dod-report.sh: the server, web and [browser] suites with their reporters and tools/dod/report.mjs over
# e2e/live/out/results/, which rewrites docs/dod/INDEX.md and report.json (OPS-DOD FR-DOD-10). Writes
# e2e/live/out/REPORT.md (one PASS/FAIL line per check, timings, artifact paths, one line per operation) and exits 1
# on any FAIL, including a report.mjs exit other than 0.
# Starts nothing on the owner's stack; changes only the test learner `live-check` (reset, fixture lesson) and restarts
# api and postgres once (stage-1 watcher checks). The drill (OPS-CLI FR-CLI-18, server/tests/cli/test_restore_drill.py)
# runs `reader up`, backup, down and restore on its own project `restore-seed-<8 hex>` from the local images, with an
# in-memory keyring, and removes it at the end (about 2 min, 114-127 s measured; a run killed mid-drill can leave
# restore-seed-* containers, volumes and networks and the drill's watcher process, to remove by hand); it asserts that name before every destructive step, so the owner's
# project and its volumes are never touched. Never prints a secret, a token or the environment.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/e2e/live/out"
SUITE="$ROOT/e2e/web/live"
READER_URL="${READER_URL:-https://localhost}"

#
# Slice mode (owner's choice, 2026-11-23; e2e/live/slice.sh calls it):
#   bash e2e/live/verify-all.sh --config PATH --slice STEPS --out DIR [--reset-owner-passkeys]
# runs only the owner session (web_live.py --owner: the owner's bootstrap link, CDP virtual passkey, removed again
# after the run) and the slice suite e2e/web/live/owner.slice.ts with the comma-separated STEPS (routes, import,
# embed, bench, compile, lesson, tutor). DIR must be outside the repository (screenshots show book text). The
# owner's link is refused once the owner has a passkey; --reset-owner-passkeys deletes every passkey and session of
# the owner first (including one made in Safari). Stage 1 and the learner suite are not run.
USAGE="usage: $0 --config PATH [--slice STEPS --out DIR [--reset-owner-passkeys]]"
CONFIG=""
SLICE=""
SLICE_OUT=""
RESET_OWNER=0
while (($#)); do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --slice) SLICE="$2"; shift 2 ;;
    --out) SLICE_OUT="$2"; shift 2 ;;
    --reset-owner-passkeys) RESET_OWNER=1; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" ]] || { echo "$USAGE  (reader.yaml not found)" >&2; exit 2; }
if [[ -z "$SLICE" ]] && { [[ -n "$SLICE_OUT" ]] || ((RESET_OWNER)); }; then
  echo "$USAGE  (--out and --reset-owner-passkeys need --slice)" >&2; exit 2
fi
# The project's own `reader` (server/.venv, created by `uv sync`) when none is installed globally; stage-1.sh inherits it.
command -v reader >/dev/null || { [[ -x "$ROOT/server/.venv/bin/reader" ]] && export PATH="$ROOT/server/.venv/bin:$PATH"; }
for tool in reader docker jq curl uv; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
NODE26=/opt/homebrew/opt/node@26/bin
[[ -d "$NODE26" ]] && export PATH="$NODE26:$PATH"
node -e 'process.exit(Number(process.versions.node.split(".")[0]) === 26 ? 0 : 1)' \
  || { echo "Node 26 is required (brew install node@26)" >&2; exit 2; }

# --- Preflight: the stack is up and healthy; nothing is started here -------------------------------------------------
status_json="$(reader status --config "$CONFIG" --json 2>/dev/null || true)"
if ! jq -e '.watcher == "running" and ([.services[] | select(.state == "running" and .health == "healthy") | .name]
            | (index("api") != null and index("caddy") != null and index("postgres") != null and index("worker") != null))' \
     <<<"$status_json" >/dev/null 2>&1; then
  echo "The stack is not up and healthy. Start it first: reader up --config $CONFIG" >&2
  exit 2
fi
PROJECT="$(jq -r '.project // "reader"' <<<"$status_json")"

# --- Slice mode: the owner session and the slice suite only ---------------------------------------------------------
if [[ -n "$SLICE" ]]; then
  # step names are lowercase words joined by hyphens (tutor-bench), comma-separated
  [[ "$SLICE" =~ ^[a-z]+(-[a-z]+)*(,[a-z]+(-[a-z]+)*)*$ ]] || { echo "$USAGE  (STEPS: comma-separated names)" >&2; exit 2; }
  [[ -n "$SLICE_OUT" ]] || { echo "$USAGE  (--slice needs --out)" >&2; exit 2; }
  OUT="$SLICE_OUT"
  mkdir -p "$OUT"
  chmod 700 "$OUT"
  case "$(cd "$OUT" && pwd -P)/" in
    "$(cd "$ROOT" && pwd -P)/"*) echo "--out must be outside the repository (screenshots show book text)" >&2; exit 2 ;;
  esac
  [[ -d "$SUITE/node_modules" ]] || (cd "$SUITE" && npm ci --no-audit --no-fund --silent)
  # --config: the `signup` step derives the expected sign-up mode from reader.yaml (SRV-AUTH FR-AUTH-32).
  owner_args=(--owner --slice-steps "$SLICE" --config "$CONFIG")
  ((RESET_OWNER)) && owner_args+=(--reset-owner-passkeys)
  rc=0
  (cd "$ROOT/server" && uv run --quiet python -I "$ROOT/e2e/live/lib/web_live.py" \
    --project "$PROJECT" --url "$READER_URL" --out "$OUT" --suite "$SUITE" "${owner_args[@]}") >"$OUT/browser.txt" 2>&1 || rc=$?
  grep -E '^(PASS|FAIL|SKIP) ' "$OUT/browser.txt" || echo "FAIL slice: helper produced no result lines (exit $rc)"
  echo "results: $OUT/slice-results.json"
  ((rc == 0)) && ! grep -q '^FAIL ' "$OUT/browser.txt"
  exit $?
fi

rm -rf "$OUT"
mkdir -p "$OUT"
chmod 700 "$OUT"
[[ -d "$SUITE/node_modules" ]] || (cd "$SUITE" && npm ci --no-audit --no-fund --silent)

strip() { sed -E $'s/\x1b\\[[0-9;]*m//g'; }
RESULTS="$OUT/results.txt"
: >"$RESULTS"
LEDGER_PY=(uv run --quiet python -I "$ROOT/e2e/live/lib/dod_ledger.py" --project "$PROJECT")
# The database clock before anything runs: ledger.jsonl counts only this run's settle rows (OPS-DOD FR-DOD-4).
since="$(cd "$ROOT/server" && "${LEDGER_PY[@]}" --print-now 2>/dev/null || true)"

# --- Stage 1 ----------------------------------------------------------------------------------------------------------
t0=$SECONDS
# --drill: the backup-restore drill on a throwaway project restore-seed-<8 hex>, never "$PROJECT" (OPS-DOD P10).
# --junit: the drill's own pytest run, item evidence for FR-CLI-17/-18 (OPS-DOD FR-DOD-4, pytest-<name>.xml).
DOD="$OUT/results"
mkdir -p "$DOD"
bash "$ROOT/e2e/live/stage-1.sh" --config "$CONFIG" --drill --junit "$DOD/pytest-drill.xml" 2>&1 | strip >"$OUT/stage-1.log" || true
stage1_s=$((SECONDS - t0))
# POSIX classes, not \s: macOS grep and sed do not know \s.
grep -E '^[[:space:]]+(PASS|FAIL) ' "$OUT/stage-1.log" | sed -E 's/^[[:space:]]+//; s/^(PASS|FAIL) /\1 stage-1: /' >>"$RESULTS" || true
grep -q '^STAGE 1: PASS' "$OUT/stage-1.log" || grep -q '^STAGE 1:' "$OUT/stage-1.log" \
  || echo "FAIL stage-1: script did not finish (see out/stage-1.log)" >>"$RESULTS"

# --- Browser suite ----------------------------------------------------------------------------------------------------
t0=$SECONDS
(cd "$ROOT/server" && uv run --quiet python -I "$ROOT/e2e/live/lib/web_live.py" \
  --project "$PROJECT" --url "$READER_URL" --out "$OUT" --suite "$SUITE") >"$OUT/browser.txt" 2>&1 || true
browser_s=$((SECONDS - t0))
grep -E '^(PASS|FAIL|SKIP) ' "$OUT/browser.txt" >>"$RESULTS" || true
[[ -s "$OUT/browser.txt" ]] || echo "FAIL browser: helper produced no output" >>"$RESULTS"

# --- Definition of Done (OPS-DOD FR-DOD-4, FR-DOD-10): inputs in out/results/, report.mjs last into docs/dod/ ---------
# live.log is this run's result lines; axe.json and timings.jsonl are the browser suite's (slice.live.ts). The server,
# web and [browser] suites run with their reporters inside dod-report.sh ($0; pytest's [db] cases use Docker);
# pytest-drill.xml is stage-1's drill run, written above.
for f in axe.json timings.jsonl; do
  if [[ -f "$OUT/$f" ]]; then cp "$OUT/$f" "$DOD/$f"; fi
done
# ledger.jsonl: this run's agent_spend settle rows (dod_ledger.py). The run calls no model, so it is normally empty;
# a row in it is spend made while the run ran. A `FAIL dod:` line fails the run (verdict) but maps no operation.
if [[ -z "$since" ]]; then
  echo "FAIL dod: the database clock for ledger.jsonl could not be read" >>"$RESULTS"
elif ! (cd "$ROOT/server" && "${LEDGER_PY[@]}" --since "$since" --out "$DOD/ledger.jsonl") 2>"$OUT/dod.ledger.txt"; then
  echo "FAIL dod: ledger.jsonl could not be written (see out/dod.ledger.txt)" >>"$RESULTS"
fi
cp "$RESULTS" "$DOD/live.log"
t0=$SECONDS
dod_rc=0
bash "$ROOT/e2e/live/dod-report.sh" --results "$DOD" --suites >"$OUT/dod.txt" 2>&1 || dod_rc=$?
dod_s=$((SECONDS - t0))

# --- Report -----------------------------------------------------------------------------------------------------------
pass=$(grep -c '^PASS ' "$RESULTS" || true)
fail=$(grep -c '^FAIL ' "$RESULTS" || true)
skip=$(grep -c '^SKIP ' "$RESULTS" || true)
verdict=PASS; ((fail == 0 && dod_rc == 0)) || verdict=FAIL
{
  echo "# Live verification — $verdict"
  echo
  echo "- When: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- Commit: $(git -C "$ROOT" rev-parse --short HEAD) ($(git -C "$ROOT" rev-parse --abbrev-ref HEAD))"
  echo "- Stack: project \`$PROJECT\` at $READER_URL"
  echo "- Totals: $pass passed, $fail failed, $skip skipped"
  echo "- Timings: stage-1 ${stage1_s}s, browser ${browser_s}s, Definition-of-Done suites and report ${dod_s}s"
  echo
  echo "| Result | Check |"
  echo "| --- | --- |"
  sed -E 's/^(PASS|FAIL|SKIP) (.*)$/| \1 | \2 |/' "$RESULTS"
  echo
  echo "## Definition of Done (docs/dod/INDEX.md; dod-report.sh exit $dod_rc)"
  echo
  # One `<status> <id> (<n> missing, <n> failed)` line per operation, the suites' FAIL lines and the exit line.
  grep -E '^(PASS|FAIL|MISSING|WAIVED|NA) |^dod: report' "$OUT/dod.txt" | sed 's/^/    /' \
    || echo "    dod-report.sh printed no result (see out/dod.txt)"
  echo
  echo "## Artifacts (in e2e/live/out/, not committed)"
  echo
  echo "- stage-1.log, browser.txt, playwright.log, playwright.json, axe.json, timings.jsonl, dod.txt"
  echo "- results/: the report.mjs inputs (live.log, pytest.xml, pytest-drill.xml, vitest.json, playwright.json, axe.json, timings.jsonl)"
  shots=("$OUT"/screenshots/*.png)
  [[ -e "${shots[0]}" ]] && echo "- screenshots/: ${shots[*]##*/}"
  echo "- trace.zip (cookie values redacted; open with: npx playwright show-trace e2e/live/out/trace.zip)"
  echo "- video/ (whole browser session), a11y.txt (axe: serious and critical issues, report-only)"
  echo
  echo "## Not automated"
  echo
  echo "- The owner's own passkey in Safari with Apple Passwords: reader bootstrap --config <reader.yaml>, then"
  echo "  https://localhost/api/me shows \"role\":\"owner\". Safari offers no virtual authenticator."
} >"$OUT/REPORT.md"

cat "$OUT/REPORT.md"
[[ "$verdict" == PASS ]]
