#!/usr/bin/env bash
# Stage-7 live check (docs/roadmap.md stage 7, "Knowledge base, export and MCP"; AGENTS.md loop step 7) against
# `reader up`: curl calls on the real routes of SRV-KB (reads and refusals), SRV-EXPORT (GET /api/export, its manifest and
# every sha256) and SRV-MCP (personal access tokens, a tools/call over HTTP /mcp and a tools/list over stdio, both with
# the 2026-07-28 envelope, the scope and token refusals). Exit items with no code or no live step yet are printed as
# `FAIL GAP ...` (lib.sh `gap`).
#
#   bash e2e/live/stage-7.sh --config PATH --out DIR
#
# Zero credit: no route here calls a model (MCP `find` runs under the never_judge gate, as stage-6.sh requires).
# Writes, all owner-scoped and stated: two personal access tokens (revoked on exit, also on failure), one `propose`
# finding in the review queue, and the export archive in OUT/export. The probe finding is rejected again by this script,
# which leaves a permanent rejected conclusion row; that row can appear in exports. The MCP checks need the `mcp`
# service, which `reader up` always starts (its compose profile is always chosen, FR-CLI-5); the precheck says so.
# The re-import into a scratch instance and the `claude mcp add` form are gap lines. The judge-gate guard reads the
# checkout's policy.json, so it holds only for a stack built from this checkout. --out must be outside the repository
# (the archive holds the owner's notes and book text). Output: one PASS/FAIL line per check, then `STAGE 7: PASS|FAIL`.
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
# The guard reads the checkout's policy.json: it holds for a stack built from this checkout only.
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

# issue_token LABEL SCOPES_JSON: prints "id<TAB>token" of a new personal access token (SRV-MCP FR-MCP-3, 201).
issue_token() {
  local r
  r="$(api POST /api/mcp/tokens "$(jq -cn --arg l "$1" --argjson s "$2" '{label: $l, scopes: $s}')" || true)"
  [[ "$(code_of "$r")" == 201 ]] || { echo "issue answered $(code_of "$r"), want 201" >&2; return 1; }
  body_of "$r" | jq -r '[.id, .token] | @tsv'
}

# Issued right after the session opens: POST /api/mcp/tokens is recent_session (a session under 600 s old).
section "Personal access tokens (SRV-MCP FR-MCP-1, FR-MCP-3)"
READ_PAIR="$(issue_token "stage-7 live read" '["kb:read"]' || true)"
WRITE_PAIR="$(issue_token "stage-7 live write" '["kb:read", "kb:write"]' || true)"
READ_ID="$(cut -f1 <<<"$READ_PAIR")"
READ_TOKEN="$(cut -f2 <<<"$READ_PAIR")"
WRITE_ID="$(cut -f1 <<<"$WRITE_PAIR")"
WRITE_TOKEN="$(cut -f2 <<<"$WRITE_PAIR")"
check "a kb:read token is issued (POST /api/mcp/tokens, 201)" test -n "$READ_TOKEN"
check "a kb:read and kb:write token is issued (POST /api/mcp/tokens, 201)" test -n "$WRITE_TOKEN"

section "Knowledge base (SRV-KB; reads and refusals, nothing written)"
check "sectors list (GET /api/kb/sectors, FR-KB-14 a)" expect 200 '(.sectors | type == "array")' GET /api/kb/sectors
check "an unknown sector is 404 sector_not_found (GET /api/kb/sector)" \
  expect_code 404 sector_not_found GET "/api/kb/sector?id=no-such-sector"
check "an unknown finding is 404 finding_not_found (GET /api/kb/findings/{id}, FR-KB-14 d)" \
  expect_code 404 finding_not_found GET "/api/kb/findings/$(lower_uuid)"
check "review queue has proposed, orphaned and their totals (GET /api/kb/review, FR-KB-14 f)" \
  expect 200 '(.proposed | type == "array") and (.orphaned | type == "array") and (.proposed_total | type == "number")
    and (.orphaned_total | type == "number")' GET /api/kb/review
# Full key sets, so the refusal is the kind (resp. type) and not a missing key: shape_ok and the link type check
# refuse both before any database write.
check "a finding with an unknown kind is 400 finding_invalid, nothing written (POST /api/kb/findings)" \
  expect_code 400 finding_invalid POST /api/kb/findings \
  "$(jq -cn '{kind: "not-a-kind", body: "stage-7 live check probe", citations: ["spn:stage-7-probe"], sectors: ["stage-7-probe"]}')"
check "a link with an unknown type is 400 link_invalid, nothing written (POST /api/kb/links)" \
  expect_code 400 link_invalid POST /api/kb/links \
  "$(jq -cn --arg a "fnd:$(lower_uuid)" --arg b "fnd:$(lower_uuid)" '{type: "not-a-type", from: $a, to: $b}')"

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

# MCP_META: the 2026-07-28 per-request envelope in params._meta (SRV-MCP FR-MCP-6), built as
# server/tests/mcp/test_http_db.py builds it; the server refuses a request without it (INVALID_PARAMS).
MCP_META='{"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}, "io.modelcontextprotocol/clientInfo": {"name": "reader-live-check", "version": "0"}}'

# mcp_container: the id of the running `mcp` service of the stack (SRV-MCP FR-MCP-7); empty when it is not running.
mcp_container() { docker compose -p "$PROJECT" ps -q --status running mcp 2>/dev/null; }

# mcp_call TOKEN NAME ARGS_JSON: one tools/call over HTTP /mcp with the 2026-07-28 headers (SRV-MCP FR-MCP-6). The
# output is the body, then the status line. The token reaches curl through a config on a file descriptor.
mcp_call() {
  local body
  body="$(jq -cn --arg n "$2" --argjson a "$3" --argjson m "$MCP_META" \
    '{jsonrpc: "2.0", id: 1, method: "tools/call", params: {name: $n, arguments: $a, _meta: $m}}')"
  curl -sS -k -X POST "$READER_URL/mcp" \
    -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
    -H 'MCP-Protocol-Version: 2026-07-28' -H 'Mcp-Method: tools/call' -H "Mcp-Name: $2" \
    -w '\n%{http_code}' --data-binary "$body" \
    -K <(printf 'header = "Authorization: Bearer %s"\n' "$1")
}

# mcp_stdio_tools: tools/list over stdio (SRV-MCP FR-MCP-7): `docker exec -i` into the mcp service, the read token in
# the environment of docker and never on a command line. It runs before the read token is revoked.
mcp_stdio_tools() {
  local ctr out req
  ctr="$(mcp_container)"
  [[ -n "$ctr" && -n "$READ_TOKEN" ]] || return 1
  req="$(jq -cn --argjson m "$MCP_META" '{jsonrpc: "2.0", id: 1, method: "tools/list", params: {_meta: $m}}')"
  # stdin is held open for a fixed 20 s (not until the answer arrives): closing it at once cancels the call
  # (CONNECTION_CLOSED). The answer is the first line; the pipe then closes.
  out="$(export READER_MCP_TOKEN="$READ_TOKEN"
    { printf '%s\n' "$req"; sleep 20; } \
      | docker exec -i -e READER_MCP_TOKEN "$ctr" reader-server --role mcp --stdio | head -n 1)" || return 1
  jq -e -s 'map(select(.id == 1)) | .[0].result.tools | any(.name == "find")' <<<"$out" >/dev/null
}

section "MCP (SRV-MCP; tools/call over HTTP /mcp, tools/list over stdio)"
check "the mcp service is running (compose profile mcp)" test -n "$(mcp_container)"

mcp_anonymous_refused() {   # no Authorization: 401, the WWW-Authenticate prefix, and no resource_metadata (FR-MCP-6)
  local h
  h="$(curl -sS -k -o /dev/null -D - -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
    -H 'MCP-Protocol-Version: 2026-07-28' --data-binary '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}' "$READER_URL/mcp")"
  grep -q '^HTTP/[0-9.]* 401' <<<"$h" && grep -qi '^www-authenticate: Bearer error="invalid_token"' <<<"$h" \
    && ! grep -qi 'resource_metadata' <<<"$h"
}
check "POST /mcp without a token is 401 invalid_token with no resource_metadata (SRV-MCP FR-MCP-6)" mcp_anonymous_refused

FIND_QUERY="Что такое BIP-32 и как устроены иерархические детерминированные кошельки?"
T0="$(date +%s)"
FIND_RAW="$(mcp_call "$READ_TOKEN" find "$(jq -cn --arg q "$FIND_QUERY" '{query: $q}')" || true)"
printf '  INFO MCP find round trip: %s s (record for stage 9)\n' "$(($(date +%s) - T0))"
FIND_CODE="$(code_of "$FIND_RAW")"
FIND_BODY="$(body_of "$FIND_RAW")"
printf '  INFO MCP find degraded=%s judge_skip=%s cards=%s\n' \
  "$(jq -r '.result.structuredContent.degraded // "n/a"' <<<"$FIND_BODY" 2>/dev/null || echo n/a)" \
  "$(jq -r '.result.structuredContent.judge_skip // "n/a"' <<<"$FIND_BODY" 2>/dev/null || echo n/a)" \
  "$(jq -r '.result.structuredContent.cards | length' <<<"$FIND_BODY" 2>/dev/null || echo n/a)"
# brain_map with the same token: the sources' licenses (SRV-MCP FR-MCP-5 a), so a card can be judged against INV-MCP-1 (a).
MAP_RAW="$(mcp_call "$READ_TOKEN" brain_map '{}' || true)"
MAP_BODY="$(body_of "$MAP_RAW")"
# MAP_LICENSES: {"<sha>": "<license>"} of every active pack; SHAREABLE_COUNT: the sources whose license is not personal-use.
MAP_LICENSES="$(jq -c '[.result.structuredContent.sources[]? | {key: (.id | ltrimstr("src:")), value: .license}] | from_entries' \
  <<<"$MAP_BODY" 2>/dev/null || echo '{}')"
SHAREABLE_COUNT="$(jq -r '[.[] | select(. != "personal-use")] | length' <<<"$MAP_LICENSES" 2>/dev/null || echo 0)"
# The find answer is well formed (FR-MCP-5 b) and holds no L1 span card of a personal-use source (SRV-SEARCH
# FR-SEARCH-30; SRV-MCP INV-MCP-1 a). Personal-use material alone legitimately answers `cards: []` (phase C 2026-12-09).
mcp_find_ok() {
  [[ "$FIND_CODE" == 200 ]] && jq -e --argjson lic "$MAP_LICENSES" '
    .result.isError != true and (.result.structuredContent.cards | type == "array")
    and ([.result.structuredContent.cards[] | .id | select(startswith("spn:"))
          | split(":")[1] | select(($lic[.] // "personal-use") == "personal-use")] | length == 0)' \
    <<<"$FIND_BODY" >/dev/null
}
check "tools/call find with a kb:read token answers 200, cards an array, no span card of a personal-use source (FR-MCP-5 b, INV-MCP-1 a)" mcp_find_ok
mcp_find_span_ok() {   # the positive half: a span card of a shareable source
  [[ "$FIND_CODE" == 200 ]] && jq -e '[.result.structuredContent.cards[]?.id | select(startswith("spn:"))] | length > 0' \
    <<<"$FIND_BODY" >/dev/null
}
if ((SHAREABLE_COUNT > 0)); then
  check "tools/call find answers a span card of a shareable source (FR-MCP-5 b)" mcp_find_span_ok
else
  gap "tools/call find answers a span card: needs shareable material (FR-SEARCH-30: personal-use L1 is never served on mcp)"
fi
# The citation for propose comes from the owner channel (a free POST /api/search, no judge): SRV-KB's create_finding
# accepts any span of the owner's active packs whatever its license, and the proposal is rejected again below.
CITE="$(body_of "$(api POST /api/search "$(jq -cn --arg q "$FIND_QUERY" '{q: $q, k: 1}')" || true)" \
  | jq -r '[.results[]?.span_id | select(startswith("spn:"))][0] // empty' 2>/dev/null || true)"
SECTOR="$(body_of "$(api GET /api/kb/sectors || true)" | jq -r '.sectors[0].id // empty' 2>/dev/null || true)"

mcp_read_propose_refused() {   # scope is checked before the arguments, so the refusal comes whatever they are (FR-MCP-4)
  local raw
  raw="$(mcp_call "$READ_TOKEN" propose '{"kind": "conclusion", "body": "stage-7 live check probe", "citations": [], "sectors": []}' || true)"
  [[ "$(code_of "$raw")" == 200 ]] && jq -e '.result.isError == true and (.result.content[0].text | fromjson | .error == "scope_insufficient")' \
    <<<"$(body_of "$raw")" >/dev/null
}
check "propose with a kb:read token is refused scope_insufficient, nothing written (FR-MCP-4)" mcp_read_propose_refused
check "stdio: tools/list over docker exec lists find, with the read token before it is revoked (SRV-MCP FR-MCP-7)" \
  mcp_stdio_tools

FINDING=""
if [[ -n "$CITE" && -n "$SECTOR" ]]; then
  PROPOSED_RAW="$(mcp_call "$WRITE_TOKEN" propose \
    "$(jq -cn --arg c "$CITE" --arg s "$SECTOR" '{kind: "conclusion", body: "stage-7 live check probe", citations: [$c], sectors: [$s]}')" || true)"
  PROPOSED_ID="$(body_of "$PROPOSED_RAW" | jq -r '.result.structuredContent.id // empty' 2>/dev/null || true)"
  check "propose with kb:write answers fnd:<uuid> with status proposed (FR-MCP-5 d)" \
    jq -e '.result.structuredContent.status == "proposed" and (.result.structuredContent.id | startswith("fnd:"))' \
    <<<"$(body_of "$PROPOSED_RAW")"
  FINDING="${PROPOSED_ID#fnd:}"
  check "the proposed finding reads back with status proposed (GET /api/kb/findings/{id}, FR-KB-14 d)" \
    expect 200 '.status == "proposed"' GET "/api/kb/findings/$FINDING"
  check "the probe finding is rejected again (POST /api/kb/findings/{id}/reject, cleanup)" \
    expect 200 '' POST "/api/kb/findings/$FINDING/reject"
else
  if [[ -z "$SECTOR" ]]; then
    gap "propose with kb:write: needs a sector in the taxonomy (GET /api/kb/sectors is empty; a sector is created by accepting a finding, a write)"
  else
    gap "propose with kb:write: needs a span to cite (the owner channel's POST /api/search returned none)"
  fi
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

if ((LIVE_FAIL == 0)); then echo "STAGE 7: PASS"; else echo "STAGE 7: FAIL"; fi
summary
