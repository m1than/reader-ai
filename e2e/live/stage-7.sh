#!/usr/bin/env bash
# Stage-7 live check (docs/roadmap.md stage 7, "Knowledge base, export and MCP"; AGENTS.md loop step 7) against
# `reader up`: curl calls on the real routes of SRV-KB (reads and refusals), SRV-EXPORT (GET /api/export, its manifest and
# every sha256) and SRV-MCP (personal access tokens, a tools/call over HTTP /mcp with the 2026-07-28 headers, the scope
# and token refusals). Exit items with no code or no live step yet are printed as `FAIL GAP ...` (lib.sh `gap`).
#
#   bash e2e/live/stage-7.sh --config PATH --out DIR
#
# Zero credit: no route here calls a model (MCP `find` runs under the never_judge gate, as stage-6.sh requires).
# Writes, all owner-scoped and stated: two personal access tokens (revoked on exit, also on failure), one `propose`
# finding in the review queue (rejected again by this script), and the export archive in OUT/export. The re-import into
# a scratch instance and the stdio and `claude mcp add` forms are gap lines. --out must be outside the repository (the
# archive holds the owner's notes and book text). Output: one PASS/FAIL line per check, then `STAGE 7: PASS|FAIL`.
# Nothing here prints a secret, a token, the environment or the cookie.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# shellcheck source=e2e/live/lib.sh
source "$ROOT/e2e/live/lib.sh"
# shellcheck source=e2e/live/lib/owner_api.sh
source "$ROOT/e2e/live/lib/owner_api.sh"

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
CONFIG="$(cd "$(dirname "$CONFIG")" && pwd -P)/$(basename "$CONFIG")"
command -v reader >/dev/null || { [[ -x "$ROOT/server/.venv/bin/reader" ]] && export PATH="$ROOT/server/.venv/bin:$PATH"; }
for tool in reader docker jq curl openssl shasum uuidgen unzip; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
OUT="$(out_dir "$OUT" "$ROOT")" || exit 2
PROJECT="$(reader status --config "$CONFIG" --json 2>/dev/null | jq -r '.project // empty' 2>/dev/null || true)"
[[ -n "$PROJECT" ]] || { echo "no project: run reader up --config $CONFIG first" >&2; exit 2; }
POLICY="$ROOT/server/src/reader/search/policy/policy.json"
jq -e '.gate.mode == "never_judge" and ((.channels.owner.judge_first.gate.mode // "never_judge") == "never_judge")' \
  "$POLICY" >/dev/null || { echo "search policy has a judge gate on: a find may spend credit; not started" >&2; exit 2; }

READ_ID="" WRITE_ID="" READ_TOKEN="" WRITE_TOKEN=""
# cleanup: revokes this run's tokens (a second revoke changes nothing) and deletes the owner session row.
cleanup() {
  [[ -n "$SESSION_HASH" ]] || return 0
  local id
  for id in "$READ_ID" "$WRITE_ID"; do
    [[ -n "$id" ]] && api POST "/api/mcp/tokens/$id/revoke" >/dev/null 2>&1 || true
  done
  close_session
}
trap cleanup EXIT

section "Owner session (this run only)"
open_session || true
check "owner session row created for this run (deleted on exit)" \
  test "$(db "SELECT count(*) FROM sessions WHERE id_sha256 = decode('$SESSION_HASH', 'hex')")" = 1

section "Knowledge base (SRV-KB; reads and refusals, nothing written)"
check "sectors list (GET /api/kb/sectors, FR-KB-14 a)" expect 200 '(.sectors | type == "array")' GET /api/kb/sectors
check "an unknown sector is 404 sector_not_found (GET /api/kb/sector)" \
  expect_code 404 sector_not_found GET "/api/kb/sector?id=no-such-sector"
check "an unknown finding is 404 finding_not_found (GET /api/kb/findings/{id}, FR-KB-14 d)" \
  expect_code 404 finding_not_found GET "/api/kb/findings/$(lower_uuid)"
check "review queue has proposed, orphaned and their totals (GET /api/kb/review, FR-KB-14 f)" \
  expect 200 '(.proposed | type == "array") and (.orphaned | type == "array") and (.proposed_total | type == "number")
    and (.orphaned_total | type == "number")' GET /api/kb/review
check "a finding with an unknown kind is 400 finding_invalid, nothing written (POST /api/kb/findings)" \
  expect_code 400 finding_invalid POST /api/kb/findings '{"kind": "not-a-kind"}'
check "a link with an unknown type is 400 link_invalid, nothing written (POST /api/kb/links)" \
  expect_code 400 link_invalid POST /api/kb/links '{"type": "not-a-type"}'

section "Export (SRV-EXPORT; GET /api/export, the open archive)"
mkdir -p "$OUT/export"
ZIP="$OUT/export/kb.zip"
HDRS="$OUT/export/headers.txt"
rm -f "$ZIP" "$HDRS"   # never check an earlier run's archive
EXPORT_CODE="$(api_file GET /api/export "$ZIP" "$HDRS" || true)"

export_headers() {
  [[ "$EXPORT_CODE" == 200 ]] && grep -qi '^content-type: application/zip' "$HDRS" \
    && grep -qi '^cache-control: no-store' "$HDRS" \
    && grep -qi '^content-disposition: attachment; filename="reader-export-' "$HDRS"
}
manifest_ok() {
  unzip -p "$ZIP" manifest.json \
    | jq -e '.format == "reader-ai-export" and .version == 1 and (.counts | type == "object") and (.files | type == "object")' >/dev/null
}
# Every member listed in manifest.json has the listed sha256 (paths are not printed: they hold the owner's titles).
manifest_hashes_match() {
  local sha path got n=0 bad=0 listed
  while IFS=$'\t' read -r sha path; do
    n=$((n + 1))
    got="$(unzip -p "$ZIP" "$path" | shasum -a 256 | cut -d' ' -f1)"
    if [[ "$got" != "$sha" ]]; then
      bad=$((bad + 1))
      echo "sha256 differs for member $n"
    fi
  done < <(unzip -p "$ZIP" manifest.json | jq -r '.files | to_entries[] | [.value.sha256, .key] | @tsv')
  listed="$(unzip -Z1 "$ZIP" | wc -l | tr -d ' ')"
  if ((listed != n + 1)); then
    echo "the archive holds $listed members; the manifest lists $n plus manifest.json"
    return 1
  fi
  ((bad == 0 && n > 0))
}
check "GET /api/export answers 200 as a zip attachment, no-store (SRV-EXPORT FR-EXPORT-1)" export_headers
check "the archive passes unzip -t (FR-EXPORT-2)" unzip -tq "$ZIP"
check "manifest.json has format reader-ai-export, version 1 (FR-EXPORT-6)" manifest_ok
check "every sha256 in manifest.json matches its member, and no member is unlisted (FR-EXPORT-7)" manifest_hashes_match
gap "re-import into a scratch instance and count comparison (SRV-EXPORT FR-EXPORT-13: \`python -m reader.export import\` in an api container of a migrated, empty instance with the owner's handle); no script builds that instance yet"

# mcp_call TOKEN NAME ARGS_JSON: one tools/call over HTTP /mcp with the 2026-07-28 headers (SRV-MCP FR-MCP-6). The
# output is the body, then the status line. The token reaches curl through a config on a file descriptor.
mcp_call() {
  local body
  body="$(jq -cn --arg n "$2" --argjson a "$3" '{jsonrpc: "2.0", id: 1, method: "tools/call", params: {name: $n, arguments: $a}}')"
  curl -sS -k -X POST "$READER_URL/mcp" \
    -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
    -H 'MCP-Protocol-Version: 2026-07-28' -H 'Mcp-Method: tools/call' -H "Mcp-Name: $2" \
    -w '\n%{http_code}' --data-binary "$body" \
    -K <(printf 'header = "Authorization: Bearer %s"\n' "$1")
}

# issue_token LABEL SCOPES_JSON: prints "id<TAB>token" of a new personal access token (SRV-MCP FR-MCP-3, 201).
issue_token() {
  local r
  r="$(api POST /api/mcp/tokens "$(jq -cn --arg l "$1" --argjson s "$2" '{label: $l, scopes: $s}')" || true)"
  [[ "$(code_of "$r")" == 201 ]] || { echo "issue answered $(code_of "$r"), want 201" >&2; return 1; }
  body_of "$r" | jq -r '[.id, .token] | @tsv'
}

section "Personal access tokens (SRV-MCP FR-MCP-1, FR-MCP-3)"
READ_PAIR="$(issue_token "stage-7 live read" '["kb:read"]' || true)"
WRITE_PAIR="$(issue_token "stage-7 live write" '["kb:read", "kb:write"]' || true)"
READ_ID="$(cut -f1 <<<"$READ_PAIR")"
READ_TOKEN="$(cut -f2 <<<"$READ_PAIR")"
WRITE_ID="$(cut -f1 <<<"$WRITE_PAIR")"
WRITE_TOKEN="$(cut -f2 <<<"$WRITE_PAIR")"
check "a kb:read token is issued (POST /api/mcp/tokens, 201)" test -n "$READ_TOKEN"
check "a kb:read and kb:write token is issued (POST /api/mcp/tokens, 201)" test -n "$WRITE_TOKEN"

mcp_anonymous_refused() {   # no Authorization: 401, the WWW-Authenticate prefix, and no resource_metadata (FR-MCP-6)
  local h
  h="$(curl -sS -k -o /dev/null -D - -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
    -H 'MCP-Protocol-Version: 2026-07-28' --data-binary '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}' "$READER_URL/mcp")"
  grep -q '^HTTP/[0-9.]* 401' <<<"$h" && grep -qi '^www-authenticate: Bearer error="invalid_token"' <<<"$h" \
    && ! grep -qi 'resource_metadata' <<<"$h"
}
check "POST /mcp without a token is 401 invalid_token with no resource_metadata (SRV-MCP FR-MCP-6)" mcp_anonymous_refused

section "MCP (SRV-MCP; tools/call over HTTP /mcp)"
FIND_QUERY="Что такое BIP-32 и как устроены иерархические детерминированные кошельки?"
T0="$(date +%s)"
FIND_RAW="$(mcp_call "$READ_TOKEN" find "$(jq -cn --arg q "$FIND_QUERY" '{query: $q}')" || true)"
printf '  INFO MCP find round trip: %s s (record for stage 9)\n' "$(($(date +%s) - T0))"
FIND_CODE="$(code_of "$FIND_RAW")"
FIND_BODY="$(body_of "$FIND_RAW")"
mcp_find_ok() {
  [[ "$FIND_CODE" == 200 ]] && jq -e '.result.isError != true and (.result.structuredContent.cards | type == "array")' \
    <<<"$FIND_BODY" >/dev/null
}
check "tools/call find with a kb:read token answers cards (FR-MCP-5 b)" mcp_find_ok
CITE="$(jq -r '[.result.structuredContent.cards[]?.id | select(startswith("spn:"))][0] // empty' <<<"$FIND_BODY" 2>/dev/null || true)"
SECTOR="$(body_of "$(api GET /api/kb/sectors || true)" | jq -r '.sectors[0].id // empty' 2>/dev/null || true)"

mcp_read_propose_refused() {   # scope is checked before the arguments, so the refusal comes whatever they are (FR-MCP-4)
  local raw
  raw="$(mcp_call "$READ_TOKEN" propose '{"kind": "conclusion", "body": "stage-7 live check probe", "citations": [], "sectors": []}' || true)"
  [[ "$(code_of "$raw")" == 200 ]] && jq -e '.result.isError == true and (.result.content[0].text | fromjson | .error == "scope_insufficient")' \
    <<<"$(body_of "$raw")" >/dev/null
}
check "propose with a kb:read token is refused scope_insufficient, nothing written (FR-MCP-4)" mcp_read_propose_refused

FINDING=""
if [[ -n "$CITE" && -n "$SECTOR" ]]; then
  PROPOSED_RAW="$(mcp_call "$WRITE_TOKEN" propose \
    "$(jq -cn --arg c "$CITE" --arg s "$SECTOR" '{kind: "conclusion", body: "stage-7 live check probe", citations: [$c], sectors: [$s]}')" || true)"
  PROPOSED_ID="$(body_of "$PROPOSED_RAW" | jq -r '.result.structuredContent.id // empty' 2>/dev/null || true)"
  check "propose with kb:write answers fnd:<uuid> with status proposed (FR-MCP-5 d)" \
    jq -e '.result.structuredContent.status == "proposed" and (.result.structuredContent.id | startswith("fnd:"))' \
    <<<"$(body_of "$PROPOSED_RAW")"
  FINDING="${PROPOSED_ID#fnd:}"
  in_review_queue() { [[ -n "$FINDING" ]] && body_of "$(api GET /api/kb/review || true)" | grep -q "$FINDING"; }
  check "the proposed finding is in the review queue (GET /api/kb/review, SRV-KB FR-KB-14 f)" in_review_queue
  check "the probe finding is rejected again (POST /api/kb/findings/{id}/reject, cleanup)" \
    expect 200 '' POST "/api/kb/findings/$FINDING/reject"
else
  printf '  SKIP propose with kb:write (the find returned no span to cite, or the taxonomy has no sector)\n'
fi

check "the read token is revoked (POST /api/mcp/tokens/{id}/revoke, 200)" expect 200 '' POST "/api/mcp/tokens/$READ_ID/revoke"
check "the write token is revoked (POST /api/mcp/tokens/{id}/revoke, 200)" expect 200 '' POST "/api/mcp/tokens/$WRITE_ID/revoke"
mcp_revoked_refused() {   # a revoked token is refused on the next request: 401 (FR-MCP-2)
  local raw
  [[ -n "$1" ]] || return 1   # a token that was never issued proves nothing
  raw="$(mcp_call "$1" find '{"query": "revoked"}' || true)"
  [[ "$(code_of "$raw")" == 401 ]]
}
check "a revoked read token is refused on /mcp with 401 (FR-MCP-2)" mcp_revoked_refused "$READ_TOKEN"
check "a revoked write token is refused on /mcp with 401 (FR-MCP-2)" mcp_revoked_refused "$WRITE_TOKEN"

section "Not automated here (gap lines; exit items of stage 7)"
gap "claude mcp add --transport http reader https://localhost/mcp (registers the token in Claude Code on the owner's Mac; the client side is not run here)"
gap "MCP over stdio: reader-server --role mcp --stdio with READER_MCP_TOKEN answers tools/list and a call (a local process; not run here)"

if ((LIVE_FAIL == 0)); then echo "STAGE 7: PASS"; else echo "STAGE 7: FAIL"; fi
summary
