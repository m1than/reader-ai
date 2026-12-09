#!/usr/bin/env bash
# Stage-6 live check (docs/roadmap.md stage 6, "Daily study loop"; AGENTS.md loop step 7) against `reader up`: curl
# calls on the real routes of SRV-RECALL (review reads, settings, one rating), SRV-LEARNER (reads, refusals, one session
# opened and ended), SRV-HABIT (intention, plan, tracker, metrics) and SRV-NOTIFY (settings and the test route while no
# channel is linked). Exit items with no code or no live step yet are printed as `FAIL GAP ...` (lib.sh `gap`).
#
#   bash e2e/live/stage-6.sh --config PATH --out DIR [--with-credit] [--with-study-write]
#
# Zero credit by default. --with-credit (opt-in, PAID): one tutor question on lesson 1 of the first course with lessons
# (POST /api/lessons/{id}/ask, SRV-TUTOR), capped at $0.30 per question (SRV-TUTOR QUESTION_CAP_USD); the script refuses
# to start when the search policy has a judge gate on, as stage-2.sh does. The question is asked on the newest revision
# of the lesson's history and its first notebook cell.
# --with-study-write (opt-in, owner data): one `recall_rating` event on the next due card of the first course, in a
# session this script opens and ends (the card leaves the due list, SRV-RECALL FR-RECALL-6). The rating is append-only
# learner data: it marks today as studied and counts a session for that course, so do not run it during the 7-day exit
# window. Without it, the recall-rating exit item is a GAP line.
# Always: the one-row owner session of this run (deleted on exit).
# No intention is set and no message is sent: the Telegram test route is called only while no channel is linked, where
# it answers 409 no_channel. The Telegram cue and the missed-day plan are gap lines (they need a linked chat and a DB write).
# The judge-gate guard reads the checkout's policy.json, so it holds only for a stack built from this checkout.
# --out must be outside the repository (the tutor answer holds book text). Output: one PASS/FAIL line per check, then
# `STAGE 6: PASS|FAIL`. Nothing here prints a secret, a token, the environment or the cookie.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# shellcheck source=e2e/live/lib.sh
source "$ROOT/e2e/live/lib.sh"
# shellcheck source=e2e/live/lib/owner_api.sh
source "$ROOT/e2e/live/lib/owner_api.sh"

USAGE="usage: $0 --config PATH --out DIR [--with-credit] [--with-study-write]"
CONFIG="" OUT=""
CREDIT=0 STUDY_WRITE=0
while (($#)); do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --with-credit) CREDIT=1; shift ;;
    --with-study-write) STUDY_WRITE=1; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" && -n "$OUT" ]] || { echo "$USAGE" >&2; exit 2; }
CONFIG="$(cd "$(dirname "$CONFIG")" && pwd -P)/$(basename "$CONFIG")"
command -v reader >/dev/null || { [[ -x "$ROOT/server/.venv/bin/reader" ]] && export PATH="$ROOT/server/.venv/bin:$PATH"; }
for tool in reader docker jq curl openssl shasum uuidgen; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
OUT="$(out_dir "$OUT" "$ROOT")" || exit 2
PROJECT="$(reader status --config "$CONFIG" --json 2>/dev/null | jq -r '.project // empty' 2>/dev/null || true)"
[[ -n "$PROJECT" ]] || { echo "no project: run reader up --config $CONFIG first" >&2; exit 2; }
# obs.sh's owner `find` and the tutor's retrieval are free only while no judge gate is on: refuse to start otherwise.
POLICY="$ROOT/server/src/reader/search/policy/policy.json"
jq -e '.gate.mode == "never_judge" and ((.channels.owner.judge_first.gate.mode // "never_judge") == "never_judge")' \
  "$POLICY" >/dev/null || { echo "search policy has a judge gate on: a find may spend credit; not started" >&2; exit 2; }
if ((CREDIT)); then
  echo "PAID STEP: one tutor question on L01 (SRV-TUTOR, cap \$0.30 per question)."
fi
if ((STUDY_WRITE)); then
  echo "STUDY WRITE: one recall rating on the first course counts as a study day for it. Not in the 7-day exit window."
fi

trap close_session EXIT
section "Owner session (this run only)"
open_session || true
check "owner session row created for this run (deleted on exit)" \
  test "$(db "SELECT count(*) FROM sessions WHERE id_sha256 = decode('$SESSION_HASH', 'hex')")" = 1
COURSE="$(course_with_lessons)"
check "a course with lessons is listed (GET /api/courses)" test -n "$COURSE"

# tutor_question LESSON REVISION CELL: POST the question on that revision and cell (SRV-TUTOR cell_id, revision) and poll
# its row until it leaves `queued`; prints the row's JSON.
TUTOR_QUESTION="Что такое BIP-32 и как устроены иерархические детерминированные кошельки?"
tutor_question() {
  local lesson="$1" revision="$2" cell="$3" r qid row state i
  r="$(api POST "/api/lessons/$lesson/ask" \
    "$(jq -cn --arg q "$TUTOR_QUESTION" --arg v "$revision" --arg c "$cell" '{question: $q, revision: $v, cell_id: $c}')" || true)"
  [[ "$(code_of "$r")" == 202 ]] || { echo "ask answered $(code_of "$r"), want 202" >&2; return 1; }
  qid="$(body_of "$r" | jq -r '.question_id')"
  row="{}"
  for ((i = 0; i < 60; i++)); do
    row="$(body_of "$(api GET "/api/lessons/$lesson/questions/$qid" || true)")"
    state="$(jq -r '.state // ""' <<<"$row" 2>/dev/null || echo "")"
    [[ "$state" == queued ]] || break
    sleep 5
  done
  printf '%s\n' "$row"
}

# recall_reschedules: a rating on the next due card, through a lesson session this run opens and ends (SRV-LEARNER
# FR-LEARNER-3, SRV-RECALL FR-RECALL-6). NEXT_CARD is set by the main body.
recall_reschedules() {
  local lesson cell sid eid r day due status=0
  lesson="$(jq -r '.lesson_id' <<<"$NEXT_CARD")"
  cell="$(jq -r '.cell_id' <<<"$NEXT_CARD")"
  sid="$(lower_uuid)"
  eid="$(lower_uuid)"
  expect 201 '' POST /api/learner/sessions "$(jq -cn --arg s "$sid" --arg l "$lesson" '{session_id: $s, lesson_id: $l}')" \
    || status=1
  if ((status == 0)); then
    expect 200 '.results[0].status == "inserted"' POST /api/learner/events \
      "$(jq -cn --arg i "$eid" --arg s "$sid" --arg c "$cell" \
        '{events: [{id: $i, kind: "recall_rating", session_id: $s, cell_id: $c, rating: "good"}]}')" || status=1
  fi
  r="$(api GET "/api/recall/cards?course_id=$COURSE" || true)"
  day="$(body_of "$r" | jq -r '.day // ""' 2>/dev/null || echo "")"
  due="$(body_of "$r" | jq -r --arg l "$lesson" --arg c "$cell" \
    '[.cards[]? | select(.lesson_id == $l and .cell_id == $c)][0].due // ""' 2>/dev/null || echo "")"
  api POST "/api/learner/sessions/$sid/end" '{}' >/dev/null 2>&1 || true
  ((status == 0)) || return 1
  if [[ -z "$due" || -z "$day" || ! "$due" > "$day" ]]; then
    echo "card due $due, today $day: not rescheduled"
    return 1
  fi
}

section "Recall (SRV-RECALL; reads, settings, a review rating)"
check "due list has the review shape (GET /api/recall/due, FR-RECALL-6)" \
  expect 200 '(.due_count | type == "number") and (.retention_percent | type == "number") and (.cards | type == "array")' \
  GET "/api/recall/due?course_id=$COURSE"
check "next card answers with a card or null (GET /api/recall/next, FR-RECALL-6)" \
  expect 200 'has("card")' GET "/api/recall/next?course_id=$COURSE"
check "card list has the counts and cards (GET /api/recall/cards, FR-RECALL-6)" \
  expect 200 '(.rated_count | type == "number") and (.new_count | type == "number") and (.cards | type == "array")' \
  GET "/api/recall/cards?course_id=$COURSE"
check "settings are 90 while still the default (GET /api/recall/settings, FR-RECALL-5)" \
  expect 200 '(.is_default | type == "boolean") and (.retention_percent | type == "number")
    and ((.is_default and .retention_percent == 90) or (.is_default | not))' \
  GET "/api/recall/settings?course_id=$COURSE"
check "a course_id that is not a uuid is 400 course_invalid" \
  expect_code 400 course_invalid GET "/api/recall/due?course_id=not-a-uuid"

NEXT_CARD="$(body_of "$(api GET "/api/recall/next?course_id=$COURSE" || true)" | jq -c '.card // empty' 2>/dev/null || true)"
if ((STUDY_WRITE)); then
  if [[ -n "$NEXT_CARD" ]]; then
    check "a recall rating moves the card to a later due day (SRV-LEARNER events, FR-RECALL-6)" recall_reschedules
  else
    gap "a recall rating moves a card (no card is due today in this course; rate one on a later day)"
  fi
else
  gap "a recall rating moves a card (SRV-LEARNER events, FR-RECALL-6; a study write: run with --with-study-write)"
fi

section "Learner (SRV-LEARNER; reads and refusals; writes nothing beyond the session above)"
check "concept state of the course (GET /api/learner/state)" \
  expect 200 'has("concepts") and has("rules_version")' GET "/api/learner/state?course_id=$COURSE"
check "learner routes of the course (GET /api/learner/routes)" \
  expect 200 '(.routes | type == "array")' GET "/api/learner/routes?course_id=$COURSE"
check "diagnoses of the course (GET /api/learner/diagnoses)" \
  expect 200 '(.diagnoses | type == "array")' GET "/api/learner/diagnoses?course_id=$COURSE"
check "an empty event post is refused 400 too_many_events (POST /api/learner/events)" \
  expect_code 400 too_many_events POST /api/learner/events '{"events": []}'
check "an event of a kind the client may not post is refused per item, event_invalid" \
  expect 200 '.results[0].status == "refused" and .results[0].code == "event_invalid"' POST /api/learner/events \
  "$(jq -cn --arg i "$(lower_uuid)" --arg s "$(lower_uuid)" '{events: [{id: $i, kind: "serve", session_id: $s}]}')"
check "ending an unknown session is 404 session_unknown (POST /api/learner/sessions/{id}/end)" \
  expect_code 404 session_unknown POST "/api/learner/sessions/$(lower_uuid)/end" '{}'

section "Habit (SRV-HABIT; reads, the missed-day rule)"
check "intention and prefill (GET /api/habit/intention, FR-HABIT-2)" \
  expect 200 'has("intention") and has("prefill")' GET "/api/habit/intention?course_id=$COURSE"
check "plan is two_minute exactly when yesterday was missed; entry is recall or resume (GET /api/habit/plan, FR-HABIT-4)" \
  expect 200 '((.plan == "two_minute") == .missed_yesterday) and (.plan == "normal" or .plan == "two_minute")
    and (.entry.kind == "recall" or .entry.kind == "resume")' GET "/api/habit/plan?course_id=$COURSE"
check "tracker lists the 7 days ending today (GET /api/habit/tracker, FR-HABIT-4)" \
  expect 200 '(.days | length) == 7' GET "/api/habit/tracker?course_id=$COURSE&days=7"
check "tracker days 0 is 400 days_invalid" \
  expect_code 400 days_invalid GET "/api/habit/tracker?course_id=$COURSE&days=0"
check "metrics have the cue, first-action and recall blocks (GET /api/habit/metrics, FR-HABIT-7)" \
  expect 200 'has("days_studied") and (.cue | has("sessions")) and (.first_action | has("count")) and (.recall | has("accuracy"))' \
  GET "/api/habit/metrics?course_id=$COURSE"
printf '  INFO first actions within the friction NFR so far: %s (the Playwright check records the rest)\n' \
  "$(body_of "$(api GET "/api/habit/metrics?course_id=$COURSE" || true)" | jq -r '.first_action.within_nfr' 2>/dev/null || echo unknown)"

section "Notifications (SRV-NOTIFY; settings and the test route)"
check "settings list the declared channels and the four event kinds (GET /api/notifications, FR-NOTIFY-13)" \
  expect 200 '(.channels | type == "array") and (.event_kinds | length) == 4 and ((.event_kinds | index("notify.test")) == null)' \
  GET /api/notifications
LINKED="$(body_of "$(api GET /api/notifications || true)" \
  | jq -r '[.channels[]? | select(.channel == "telegram" and .linked == true)] | length' 2>/dev/null || echo 1)"
if [[ "$LINKED" == 0 ]]; then
  check "test notification with no linked channel is 409 no_channel (POST /api/notifications/test, FR-NOTIFY-12)" \
    expect_code 409 no_channel POST /api/notifications/test
else
  printf '  SKIP test notification (a Telegram chat is linked, so the route would send a real message; SRV-NOTIFY has no fake channel)\n'
fi

section "Tutor (SRV-TUTOR; PAID, --with-credit only)"
if ((CREDIT)); then
  # GET /api/lessons ignores course_id: the course is filtered here (LESSON_ROW: course_id, ordinal, lesson_id)
  LESSON="$(body_of "$(api GET /api/lessons || true)" \
    | jq -r --arg c "$COURSE" '[.lessons[]? | select(.course_id == $c and .ordinal == 1)][0].lesson_id // empty' \
      2>/dev/null || true)"
  check "lesson 1 of the first course is listed (GET /api/lessons, filtered by course_id)" test -n "$LESSON"
  REVISION="" CELL=""
  if [[ -n "$LESSON" ]]; then
    # the lesson's newest revision and its first notebook cell with an id (SRV-TUTOR cell_id must be one of its cells)
    REVISION="$(body_of "$(api GET "/api/lessons/$LESSON" || true)" | jq -r '.revisions[0].sha256 // empty' 2>/dev/null || true)"
    if [[ -n "$REVISION" ]]; then
      CELL="$(body_of "$(api GET "/api/lessons/$LESSON/revisions/$REVISION" || true)" \
        | jq -r '[.cells[]? | select((.id | type) == "string")][0].id // empty' 2>/dev/null || true)"
    fi
  fi
  have_revision_cell() { [[ -n "$REVISION" && -n "$CELL" ]]; }
  check "lesson 1 has a revision with a notebook cell (GET /api/lessons/{id}, .../revisions/{sha256})" have_revision_cell
  if have_revision_cell; then
    ROW="$(tutor_question "$LESSON" "$REVISION" "$CELL" || true)"
    printf '%s\n' "$ROW" >"$OUT/tutor-question.json"   # the answer holds book text: kept outside the repository
    check "the L01 question is answered (SRV-TUTOR FR-TUTOR-2)" test "$(jq -r '.state // ""' <<<"$ROW")" = answered
    check "the answer is grounded (SRV-TUTOR FR-TUTOR-3)" jq -e '.grounded == true and (.answer.blocks | length) > 0' <<<"$ROW"
    check "the question spent within the \$0.30 cap (SRV-TUTOR QUESTION_CAP_USD)" jq -e '((.usage.usd // 0) | tonumber) <= 0.30' <<<"$ROW"
  fi
else
  printf '  SKIP tutor question on L01 (paid; run with --with-credit)\n'
fi

section "Not automated here (gap lines; exit items of stage 6)"
gap "friction NFR: from opening the app to the first study action in at most 2 interactions and 10 s on the live stack: this script has no live leg (--with-study-write does not add one); WEB-SESSION NFR-SESSION-2's live leg is e2e/live/session.sh, run on its own, which drives the lab path and writes a habit entry; the stub-API form runs in e2e/web/session/friction.spec.ts"
gap "a missed day: started_on in the past, the next plan is two_minute and Telegram sends the cue: needs a DB write and sends a real Telegram message, owner-run only (the rule is VEC-HABIT-1 offline)"

if ((LIVE_FAIL == 0)); then echo "STAGE 6: PASS"; else echo "STAGE 6: FAIL"; fi
summary
