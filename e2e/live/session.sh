#!/usr/bin/env bash
# @trace NFR-SESSION-2 INV-SESSION-5
# WEB-SESSION live check (skeleton, V.web-session, Red). Runs against `reader up`; drives the lab resume path only.
# blocked: V.web-session-friction (ADR-0010 thresholds await the owner). Until the owner decides, this script exits 2
# with the named reason and drives nothing.
set -euo pipefail

BASE="${READER_BASE:-http://127.0.0.1:8080}"
COURSE="${SESSION_COURSE_ID:?set SESSION_COURSE_ID to the chosen course}"

# 1. Precondition: the home's step is resume (no due card, no offered route), else fail with the named reason.
plan_kind=$(curl -fsS "$BASE/api/habit/plan?course_id=$COURSE" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["entry"]["kind"])')
if [ "$plan_kind" != "resume" ]; then
  echo "precondition: due card" >&2
  exit 2
fi
routes=$(curl -fsS "$BASE/api/learner/routes?course_id=$COURSE" | python3 -I -c 'import json,sys; print(len(json.load(sys.stdin)["routes"]))')
if [ "$routes" != "0" ]; then
  echo "precondition: offered route" >&2
  exit 2
fi

# 2. Metrics before the run (only the deltas are compared).
before=$(curl -fsS "$BASE/api/habit/metrics?course_id=$COURSE")
echo "metrics before: $before"

# 3. Drive the lab resume path in a browser (Playwright, e2e/live). Not written yet: blocked on the owner's decision.
echo "blocked: V.web-session-friction (ADR-0010 thresholds await the owner)" >&2
exit 2

# 4. After the run: expect first_action.count +1 and first_action.within_nfr +1 against $before.
