# shellcheck shell=bash
# Owner-session helpers for the curl live checks (e2e/live/stage-6.sh, stage-7.sh). Source it after lib.sh. Set PROJECT
# (the compose project of `reader up`) and READER_URL first, then call open_session; end the script with
#   trap close_session EXIT
#   source "$ROOT/e2e/live/lib/owner_api.sh"
#   PROJECT=...; open_session || true
#   check "owner session row created" test "$(db "SELECT count(*) FROM sessions WHERE id_sha256 = decode('$SESSION_HASH', 'hex')")" = 1
# One owner session row is created by its id hash (plan_live.py's session_sql, kl_live.py's owner session) and deleted
# on exit. The cookie lives in this shell's variables and reaches curl through a config on a file descriptor, never on
# a command line. Nothing here prints a token, the cookie or the environment.

COOKIE_NAME="__Host-reader_session"   # SRV-AUTH's session cookie
SESSION=""
SESSION_HASH=""

# db SQL: one statement on the stack's postgres (the owner's compose project), output on stdout.
db() { docker compose -p "$PROJECT" exec -T postgres psql -U postgres -d postgres -v ON_ERROR_STOP=1 -At -c "$1"; }

# open_session: the owner's session, valid 60 minutes, created only by its id hash.
open_session() {
  SESSION="$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n')"
  SESSION_HASH="$(printf '%s' "$SESSION" | shasum -a 256 | cut -d' ' -f1)"
  db "INSERT INTO sessions (id_sha256, owner_id, expires_at) SELECT decode('$SESSION_HASH', 'hex'), id, now() + interval '60 minutes' FROM users WHERE role = 'owner';" >/dev/null
}

# close_session: deletes this run's session row by its hash (a trap on EXIT).
close_session() {
  [[ -n "$SESSION_HASH" ]] || return 0
  db "DELETE FROM sessions WHERE id_sha256 = decode('$SESSION_HASH', 'hex');" >/dev/null 2>&1 \
    || echo "this run's owner session row was not deleted; it expires in 60 minutes" >&2
}

# api METHOD PATH [JSON]: one request with the owner session and the Origin header (SRV-AUTH FR-AUTH-12). The output
# is the body, then a last line with the HTTP status (see code_of and body_of).
api() {
  local -a args=(-sS -k -X "$1" -H "Origin: $READER_URL" -w '\n%{http_code}')
  if [[ -n "${3-}" ]]; then args+=(-H 'Content-Type: application/json' --data-binary "$3"); fi
  curl "${args[@]}" -K <(printf 'cookie = "%s=%s"\n' "$COOKIE_NAME" "$SESSION") "$READER_URL$2"
}

# api_file METHOD PATH FILE HEADERS: a GET whose body goes to FILE and whose headers to HEADERS; prints the status.
api_file() {
  curl -sS -k -X "$1" -H "Origin: $READER_URL" -o "$3" -D "$4" -w '%{http_code}' \
    -K <(printf 'cookie = "%s=%s"\n' "$COOKIE_NAME" "$SESSION") "$READER_URL$2"
}

code_of() { tail -n1 <<<"$1"; }
body_of() { sed '$d' <<<"$1"; }

# expect WANT FILTER METHOD PATH [JSON]: the request answers WANT; with a non-empty FILTER the body must pass it (jq -e).
expect() {
  local want="$1" filter="$2" r
  shift 2
  r="$(api "$@" || true)"
  if [[ "$(code_of "$r")" != "$want" ]]; then
    echo "answered $(code_of "$r"), want $want"
    return 1
  fi
  [[ -z "$filter" ]] || body_of "$r" | jq -e "$filter" >/dev/null
}

# expect_code WANT CODE METHOD PATH [JSON]: the request answers WANT and its body names CODE (the spec's error code).
expect_code() {
  local want="$1" code="$2" r
  shift 2
  r="$(api "$@" || true)"
  if [[ "$(code_of "$r")" != "$want" ]]; then
    echo "answered $(code_of "$r"), want $want"
    return 1
  fi
  grep -q "$code" <<<"$r"
}

# lower_uuid: a random lowercase canonical uuid (version 4, never version 5).
lower_uuid() { uuidgen | tr '[:upper:]' '[:lower:]'; }

# course_with_lessons: the id of the first active course that holds lessons (GET /api/courses, SRV-LESSON FR-LESSON-21).
course_with_lessons() {
  body_of "$(api GET /api/courses || true)" | jq -r '[.courses[]? | select(.lesson_count > 0)][0].course_id // empty' 2>/dev/null || true
}
