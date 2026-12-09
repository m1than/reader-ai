#!/usr/bin/env bash
# Stage-4 live check (docs/roadmap.md stage 4, "Lessons and practice", 4a and 4b; AGENTS.md loop step 7) against
# `reader up`. Thin: it reuses verify-all.sh's learner browser suite (e2e/live/lib/web_live.py with
# e2e/web/live/slice.live.ts: the fixture lesson F01 loaded for the learner `live-check`, rendered, its Nakamoto lab
# run, the sandbox egress and secrets probes, CSP) without verify-all's stage-1, drill and Definition-of-Done parts.
# Exit items with no code or no live step yet are printed as `FAIL GAP ...` (lib.sh `gap`); the mapping is in
# docs/progress.yaml (V.stage-closure, S4.*).
#
#   bash e2e/live/stage-4.sh --config PATH --out DIR
#
# Spends nothing. Precondition as verify-all.sh: the owner's reader.yaml declares the learner `live-check`; like
# verify-all.sh this resets only that learner (credentials, sessions) and loads F01 into its account; web_live.py
# issues its bootstrap link inside the api container and hands it to Playwright through the environment only, then
# scans every artifact for it. --out must be outside the repository. Output: one PASS/FAIL line per check, then
# `STAGE 4: PASS|FAIL`. Nothing here prints a secret, a token or the environment.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# shellcheck source=e2e/live/lib.sh
source "$ROOT/e2e/live/lib.sh"

USAGE="usage: $0 --config PATH --out DIR"
CONFIG="" OUT=""
while (($#)); do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" && -n "$OUT" ]] || { echo "$USAGE" >&2; exit 2; }
command -v reader >/dev/null || { [[ -x "$ROOT/server/.venv/bin/reader" ]] && export PATH="$ROOT/server/.venv/bin:$PATH"; }
for tool in reader jq curl uv; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
NODE26=/opt/homebrew/opt/node@26/bin
[[ -d "$NODE26" ]] && export PATH="$NODE26:$PATH"
node -e 'process.exit(Number(process.versions.node.split(".")[0]) === 26 ? 0 : 1)' \
  || { echo "Node 26 is required (brew install node@26)" >&2; exit 2; }
OUT="$(out_dir "$OUT" "$ROOT")" || exit 2
STATUS="$(reader status --config "$CONFIG" --json 2>/dev/null || true)"
PROJECT="$(jq -r '.project // empty' <<<"$STATUS" 2>/dev/null || true)"
[[ -n "$PROJECT" ]] || { echo "no project: run reader up --config $CONFIG first" >&2; exit 2; }

section "Kernels (OPS-SANDBOX, SRV-KERNEL)"
# Runtime B (ADR-0042, apple-container) lists kernels under .kernels; the Docker runtime lists kernel-* services.
kernels_healthy() {
  jq -e 'if has("kernels") then (.kernels | length) >= 1 and all(.kernels[]; .state == "served")
         else [.services[] | select(.name | startswith("kernel-"))] as $k
              | ($k | length) >= 1 and all($k[]; .state == "running" and .health == "healthy") end' <<<"$STATUS"
}
check "every kernel of profile kernels served or healthy (reader status)" kernels_healthy

section "Lesson, notebook and sandbox in the browser (SRV-LESSON, WEB-NOTEBOOK, WEB-RENDER; learner suite)"
SUITE="$ROOT/e2e/web/live"
[[ -d "$SUITE/node_modules" ]] || (cd "$SUITE" && npm ci --no-audit --no-fund --silent)
learner_suite() {   # verify-all.sh's browser step, unchanged
  (cd "$ROOT/server" && uv run --quiet python -I "$ROOT/e2e/live/lib/web_live.py" \
    --project "$PROJECT" --url "$READER_URL" --out "$OUT/browser" --suite "$SUITE")
}
mkdir -p "$OUT/browser"
# The log stays inside web_live.py's out directory, the scope of its artifact scan, as in verify-all.sh.
child browser "$OUT/browser/browser.txt" learner_suite

section "Storybook (WEB-UI)"
storybook_served() { local body; body="$(curl -fsSk "$READER_URL/storybook/")" && grep -qi 'storybook' <<<"$body"; }
check "/storybook answers 200 with Storybook (WEB-UI FR-UI-36)" storybook_served
# OPS-DEPLOY FR-DEPLOY-7: Storybook pages carry its own CSP (scripts by hash, same-origin framing), every other path
# the app CSP (frame-ancestors 'none').
csp_of() { curl -fsSk -o /dev/null -D - "$READER_URL$1" | tr -d '\r' | grep -i '^content-security-policy:'; }
storybook_csp() {
  local sb app
  sb="$(csp_of /storybook/)" && app="$(csp_of /)" \
    && grep -q "script-src 'self' 'sha256-" <<<"$sb" && grep -q "frame-ancestors 'self'" <<<"$sb" \
    && ! grep -q "script-src[^;]*unsafe" <<<"$sb" \
    && grep -q "frame-ancestors 'none'" <<<"$app" && ! grep -q "sha256-" <<<"$app"
}
check "/storybook/ carries the Storybook CSP and / the app CSP (OPS-DEPLOY FR-DEPLOY-7)" storybook_csp

cat <<'EOF'

Owner steps (manual, stage-4 exit): open the fixture lesson F01, run a lab and write a note; the Calm design gate in
Storybook (docs/roadmap.md stage 4b).
EOF
if ((LIVE_FAIL == 0)); then echo "STAGE 4: PASS"; else echo "STAGE 4: FAIL"; fi
summary
