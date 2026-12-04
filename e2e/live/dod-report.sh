#!/usr/bin/env bash
# The Definition-of-Done report of one run (OPS-DOD FR-DOD-4, FR-DOD-5, FR-DOD-10).
#
#   bash e2e/live/dod-report.sh --results DIR [--suites] [--out DIR]
#
# --suites   first runs, with the reporters report.mjs reads, the server suite (pytest JUnit XML, junit_family=xunit1 →
#            DIR/pytest.xml), the web unit suite (Vitest JSON → DIR/vitest.json) and the [browser] suite of
#            e2e/web/**/*.spec.ts against web/test-server (Playwright JSON → DIR/playwright.json). Each suite's console
#            output goes to DIR/suite-<name>.txt. pytest's [db] cases need Docker (testcontainers); the opt-in suites
#            (ingest_host, registry, READER_LIVE) run only when their environment switches are set by the caller.
# --out      where INDEX.md and report.json go (default docs/dod/, committed with the final PR).
#
# The other inputs in DIR come from their producers and are read as they are: live.log (verify-all.sh), axe.json and
# timings.jsonl (e2e/web/live/slice.live.ts), ledger.jsonl and more timings (e2e/live/lib/dod_*.py). A missing file
# means absent evidence (MISSING), never FAIL. Runs no model and starts no stack: $0.
#
# Prints report.mjs's line per operation and exits with its code: 0 no FAIL and no enforced operation MISSING, 1 a
# FAIL, 2 invalid input, 3 an enforced operation MISSING. A suite that exits non-zero without a report-level FAIL
# exits 1 too (its failing cases may trace no mapped item).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
USAGE="usage: $0 --results DIR [--suites] [--out DIR]"
RESULTS=""
SUITES=0
OUT="$ROOT/docs/dod"
while (($#)); do
  case "$1" in
    --results) (($# >= 2)) || { echo "$USAGE" >&2; exit 2; }; RESULTS="$2"; shift 2 ;;
    --suites) SUITES=1; shift ;;
    --out) (($# >= 2)) || { echo "$USAGE" >&2; exit 2; }; OUT="$2"; shift 2 ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$RESULTS" && -n "$OUT" ]] || { echo "$USAGE" >&2; exit 2; }
mkdir -p "$RESULTS"
RESULTS="$(cd "$RESULTS" && pwd)"
NODE26=/opt/homebrew/opt/node@26/bin
[[ -d "$NODE26" ]] && export PATH="$NODE26:$PATH"

suite_fail=0
run_suite() { # name, directory, command...
  local name="$1" dir="$2" rc=0
  shift 2
  echo "dod: running the $name suite (output: $RESULTS/suite-$name.txt)"
  (cd "$dir" && "$@") >"$RESULTS/suite-$name.txt" 2>&1 || rc=$?
  if ((rc != 0)); then
    echo "FAIL dod: the $name suite exited $rc"
    suite_fail=1
  fi
}

if ((SUITES)); then
  # Never report an earlier run's results as this run's.
  rm -f "$RESULTS/pytest.xml" "$RESULTS/vitest.json" "$RESULTS/playwright.json"
  # READER_LIVE is unset for the suite so its paid live modules never run here ($0); P3's paid INV-AGENT-1 case
  # is run on purpose, outside this script.
  run_suite pytest "$ROOT/server" env -u READER_LIVE -u READER_LIVE_COMPILE uv run pytest -q -p no:cacheprovider -o junit_family=xunit1 \
    --junitxml="$RESULTS/pytest.xml"
  [[ -d "$ROOT/web/node_modules" ]] || (cd "$ROOT/web" && npm ci --no-audit --no-fund --silent)
  run_suite vitest "$ROOT/web" npm test -- --reporter=json --outputFile="$RESULTS/vitest.json"
  # The [browser] specs need the built app and Storybook (web/playwright.config.ts). The JSON reporter writes to
  # PLAYWRIGHT_JSON_OUTPUT_FILE, set for this command only.
  run_suite browser "$ROOT/web" env PLAYWRIGHT_JSON_OUTPUT_FILE="$RESULTS/playwright.json" \
    bash -c 'npm run build && npm run build-storybook && npm run e2e -- --reporter=json'
fi

[[ -d "$ROOT/tools/node_modules" ]] || npm ci --prefix "$ROOT/tools" --silent
commit="$(git -C "$ROOT" rev-parse --short HEAD)"
rc=0
node "$ROOT/tools/dod/report.mjs" --index "$ROOT/spec/fixtures/OPS-DOD/operations.yaml" --results "$RESULTS" \
  --commit "$commit" --out "$OUT" || rc=$?
echo "dod: report.mjs exited $rc (INDEX.md and report.json in $OUT)"
((rc == 0 && suite_fail)) && rc=1
exit "$rc"
