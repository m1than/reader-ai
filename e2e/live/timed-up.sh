#!/usr/bin/env bash
# stack.up latency for the Definition-of-Done report (OPS-DOD FR-DOD-10: "one timed `reader up`, outside
# verify-all.sh, which starts nothing").
#
#   reader down --config PATH                          # first, so the time is a real start
#   bash e2e/live/timed-up.sh --config PATH --results DIR
#
# Runs `reader up --config PATH` once and, when it exits 0, appends {"ms": N, "operation": "stack.up", "run": "up-…"}
# to DIR/timings.jsonl (wall time of the whole command, ms). Prints only the duration and the exit code, never
# reader's own output (kept in DIR/timed-up.txt, which stays out of the repository). Refuses to time a stack that is
# already up: that would measure a no-op. Spends nothing; deletes nothing.
set -euo pipefail

USAGE="usage: $0 --config PATH --results DIR"
CONFIG=""
RESULTS=""
while (($#)); do
  case "$1" in
    --config) (($# >= 2)) || { echo "$USAGE" >&2; exit 2; }; CONFIG="$2"; shift 2 ;;
    --results) (($# >= 2)) || { echo "$USAGE" >&2; exit 2; }; RESULTS="$2"; shift 2 ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" && -n "$RESULTS" ]] || { echo "$USAGE" >&2; exit 2; }
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
command -v reader >/dev/null || { [[ -x "$ROOT/server/.venv/bin/reader" ]] && export PATH="$ROOT/server/.venv/bin:$PATH"; }
for tool in reader jq node; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
mkdir -p "$RESULTS"
# Timed only from a known-stopped stack. `reader status` exits non-zero for a stack that is down or unhealthy,
# so its JSON, not its exit code, decides; no JSON at all is not taken as "down".
status_json="$(reader status --config "$CONFIG" --json 2>/dev/null || true)"
jq -e '.services | type == "array"' <<<"$status_json" >/dev/null 2>&1 \
  || { echo "reader status gave no services list; cannot tell whether the stack is down" >&2; exit 2; }
if jq -e '[.services[]? | select(.state == "running")] | length > 0' <<<"$status_json" >/dev/null 2>&1; then
  echo "the stack is already running; run reader down --config $CONFIG first" >&2
  exit 2
fi
ms_now() { node -e 'process.stdout.write(String(Date.now()))'; }
t0="$(ms_now)"
rc=0
reader up --config "$CONFIG" </dev/null >"$RESULTS/timed-up.txt" 2>&1 || rc=$?
ms=$(($(ms_now) - t0))
echo "reader up exited $rc after $ms ms"
((rc == 0)) || exit 1
printf '{"ms": %d, "operation": "stack.up", "run": "up-%d"}\n' "$ms" "$t0" >>"$RESULTS/timings.jsonl"
