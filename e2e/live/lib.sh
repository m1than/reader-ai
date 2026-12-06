# shellcheck shell=bash
# Helpers for the live checks in e2e/live/stage-N.sh (docs/roadmap.md, "How every stage runs").
# Source it, call `check` per assertion, end with `summary`:
#
#   source "$(dirname "$0")/lib.sh"
#   check "api answers /health" curl -fsS "$READER_URL/health"
#   summary
#
# `check` runs the command, prints PASS or FAIL with the name, and keeps going; on FAIL it prints
# the last lines of the command's output. `summary` prints the totals and exits 1 if any check failed.
# Output never includes environment variables; checks must not echo secrets.

READER_URL="${READER_URL:-https://localhost}"
LIVE_PASS=0
LIVE_FAIL=0
LIVE_FAILED=()

check() {
  local name="$1"
  shift
  local out
  if out="$("$@" 2>&1)"; then
    printf '  \033[32mPASS\033[0m %s\n' "$name"
    LIVE_PASS=$((LIVE_PASS + 1))
  else
    printf '  \033[31mFAIL\033[0m %s\n' "$name"
    printf '%s\n' "$out" | tail -n 5 | sed 's/^/       /'
    LIVE_FAIL=$((LIVE_FAIL + 1))
    LIVE_FAILED+=("$name")
  fi
}

section() {
  printf '%s\n' "$1"
}

# A stage exit item with no code or no live step yet: counted as a FAIL, so a stage cannot pass with it open.
gap() {
  printf '  \033[31mFAIL\033[0m GAP %s\n' "$1"
  LIVE_FAIL=$((LIVE_FAIL + 1))
  LIVE_FAILED+=("GAP $1")
}

# Runs another live check script (stage-N.sh reuse) with its output in LOG, then folds its `PASS|FAIL|SKIP name`
# lines into this script's counters, prefixed with LABEL. Only those lines are echoed; the rest stays in LOG. A
# non-zero exit without a FAIL line is a FAIL of its own.
#   child LABEL LOG command...
child() {
  local label="$1" log="$2" rc=0 l failed=0
  shift 2
  "$@" </dev/null >"$log" 2>&1 || rc=$?
  while IFS= read -r l || [[ -n "$l" ]]; do
    case "$l" in
      PASS\ *) printf '  \033[32mPASS\033[0m %s: %s\n' "$label" "${l#PASS }"; LIVE_PASS=$((LIVE_PASS + 1)) ;;
      FAIL\ *) printf '  \033[31mFAIL\033[0m %s: %s\n' "$label" "${l#FAIL }"; LIVE_FAIL=$((LIVE_FAIL + 1))
               LIVE_FAILED+=("$label: ${l#FAIL }"); failed=1 ;;
      SKIP\ *) printf '  \033[33mSKIP\033[0m %s: %s\n' "$label" "${l#SKIP }" ;;
    esac
  # Only lib.sh's two-space check indent is removed: check's deeper-indented output tail is never folded.
  done < <(sed -E $'s/\x1b\\[[0-9;]*m//g; s/^  //' "$log")
  if ((rc != 0 && failed == 0)); then
    check "$label exited 0 (see $log)" false
  fi
  return 0
}

# Resolves DIR (its parent must exist) and refuses a path inside the repository ROOT; prints the absolute path.
#   OUT="$(out_dir "$OUT" "$ROOT")" || exit 2
out_dir() {
  local parent root dir
  parent="$(cd "$(dirname "$1")" 2>/dev/null && pwd -P)" || { echo "the parent of $1 must exist" >&2; return 1; }
  root="$(cd "$2" && pwd -P)"
  case "$parent/$(basename "$1")/" in
    "$root/"*) echo "$1 must be outside the repository" >&2; return 1 ;;
  esac
  mkdir -p "$parent/$(basename "$1")" 2>/dev/null || { echo "$1: cannot create the directory" >&2; return 1; }
  # again on the directory itself: a symlink may point inside
  dir="$(cd "$parent/$(basename "$1")" 2>/dev/null && pwd -P)" || { echo "$1: cannot enter the directory" >&2; return 1; }
  [[ -n "$dir" ]] || { echo "$1: no directory" >&2; return 1; }
  case "$dir/" in
    "$root/"*) echo "$1 must be outside the repository" >&2; return 1 ;;
  esac
  chmod 700 "$dir"
  printf '%s' "$dir"
}

# Installs the locked npm dependencies of DIR unless a complete install is there (npm writes
# node_modules/.package-lock.json last): the browser scripts resolve Playwright and axe from there, and a missing
# module is a Node crash, not a check (live check 2026-12-06, a fresh worktree). Run it through `check`, so a failed
# `npm ci` (offline) is a FAIL line with npm's last lines. Chromium itself is not installed here: it must already be
# in Playwright's cache (`npx playwright install chromium`).
#   check "web's npm dependencies installed" node_modules "$ROOT/web"
node_modules() {
  [[ -f "$1/node_modules/.package-lock.json" ]] || (cd "$1" && npm ci --no-audit --no-fund)
}

summary() {
  echo
  if ((LIVE_FAIL == 0)); then
    printf 'PASS: %d of %d checks\n' "$LIVE_PASS" "$LIVE_PASS"
    return 0
  fi
  printf 'FAIL: %d of %d checks failed\n' "$LIVE_FAIL" "$((LIVE_PASS + LIVE_FAIL))"
  printf '  - %s\n' "${LIVE_FAILED[@]}"
  exit 1
}
