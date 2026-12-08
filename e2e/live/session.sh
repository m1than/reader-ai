#!/usr/bin/env bash
# @trace NFR-SESSION-2 INV-SESSION-5
# WEB-SESSION live check (NFR-SESSION-2 on the running stack; FR-SESSION-14, INV-SESSION-5). Precondition: `reader up
# --config PATH` and a healthy stack with a published lesson that has a lab (the pilot, after `slice.sh --steps compile`).
#
#   bash e2e/live/session.sh --config PATH --out DIR [--reset-owner-passkeys]
#
# It runs the `session` step of e2e/web/live/owner.slice.ts alone, through verify-all.sh --slice (the owner session with
# a CDP virtual passkey; the API calls need that session):
#   1. precondition on the chosen course (the home's, WEB-SESSION open point 2), driving nothing: `GET /api/habit/plan`
#      has `entry.kind` `resume` (no due card) and `GET /api/learner/routes` lists no route; otherwise it fails with the
#      named reason `precondition: due card` or `precondition: offered route` (exit 2);
#   2. `GET /api/habit/metrics` before, Resume and Run in the browser (the lab resume path; the recall path is not in the
#      live leg, since a fresh stack has no due card), `GET /api/habit/metrics` after;
#   3. expects the deltas `first_action.count` +1 and `first_action.within_nfr` +1 (the totals carry earlier entries).
# Numbers and ids only go to OUT/slice-results.json (`session`). OUT must be outside the repository. Spends nothing.
# Exit: 0 pass, 1 a check failed, 2 usage or a named precondition.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
USAGE="usage: $0 --config PATH --out DIR [--reset-owner-passkeys]"
CONFIG=""
OUT=""
RESET=()
while (($#)); do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --reset-owner-passkeys) RESET=(--reset-owner-passkeys); shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" ]] || { echo "$USAGE  (reader.yaml not found)" >&2; exit 2; }
[[ -n "$OUT" ]] || { echo "$USAGE  (--out is required)" >&2; exit 2; }
command -v jq >/dev/null || { echo "missing tool: jq" >&2; exit 2; }

rc=0
bash "$ROOT/e2e/live/verify-all.sh" --config "$CONFIG" --slice session --out "$OUT" ${RESET[@]+"${RESET[@]}"} || rc=$?

# The step records its precondition and its numbers before it asserts, so they are read even when it failed.
results="$OUT/slice-results.json"
if [[ -f "$results" ]]; then
  reason=$(jq -r '.session.precondition_failed // empty' "$results")
  if [[ -n "$reason" ]]; then
    echo "$reason" >&2
    exit 2
  fi
  jq -c '.session // empty' "$results"
fi
exit "$rc"
