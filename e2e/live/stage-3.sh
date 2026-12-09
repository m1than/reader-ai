#!/usr/bin/env bash
# Stage-3 live check (docs/roadmap.md stage 3, "Ingestion and search"; AGENTS.md loop step 7) against `reader up`
# with the ingest watcher running. Thin: it reuses e2e/live/slice.sh's zero-credit steps (import of the Bashir PDF
# through reader-ingest, embed, the questions-v2 search bench) and e2e/live/upload.sh (browser upload, cancel, size
# limits), then checks the stage's exit numbers in slice.sh's results. Exit items with no code or no live step yet are
# printed as `FAIL GAP ...` (lib.sh `gap`); the mapping is in docs/progress.yaml (V.stage-closure, S3.*).
#
#   bash e2e/live/stage-3.sh --config PATH --out DIR [--no-ingest]
#
# Spends nothing: conversion is local (Docling on the host), embedding local (bge-m3), search makes no model call.
# --no-ingest skips reader-ingest (the pilot is already imported; then no ingestion time is measured).
# --out must be outside the repository (slice.sh's and upload.sh's screenshots show book text). Output: one PASS/FAIL
# line per check, then `STAGE 3: PASS|FAIL`. Nothing here prints a secret, a token, the environment or book text.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# shellcheck source=e2e/live/lib.sh
source "$ROOT/e2e/live/lib.sh"
# shellcheck source=e2e/live/lib/owner_api.sh
source "$ROOT/e2e/live/lib/owner_api.sh"

USAGE="usage: $0 --config PATH --out DIR [--no-ingest]"
CONFIG="" OUT=""
SLICE_ARGS=()
while (($#)); do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --no-ingest) SLICE_ARGS+=(--no-ingest); shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" && -n "$OUT" ]] || { echo "$USAGE" >&2; exit 2; }
CONFIG="$(cd "$(dirname "$CONFIG")" && pwd -P)/$(basename "$CONFIG")"
command -v reader >/dev/null || { [[ -x "$ROOT/server/.venv/bin/reader" ]] && export PATH="$ROOT/server/.venv/bin:$PATH"; }
for tool in reader jq curl uv docker openssl shasum; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
OUT="$(out_dir "$OUT" "$ROOT")" || exit 2
PROJECT="$(reader status --config "$CONFIG" --json 2>/dev/null | jq -r '.project // empty' 2>/dev/null || true)"
[[ -n "$PROJECT" ]] || { echo "no project: run reader up --config $CONFIG first" >&2; exit 2; }

section "Ingestion and search (SRV-INGEST, SRV-SEARCH; e2e/live/slice.sh steps import,embed,bench)"
RES="$OUT/slice/slice-results.json"
rm -f "$RES"   # never check an earlier run's numbers
child slice "$OUT/slice.log" bash "$ROOT/e2e/live/slice.sh" --config "$CONFIG" --out "$OUT/slice" \
  --steps import,embed,bench ${SLICE_ARGS[@]+"${SLICE_ARGS[@]}"}
# Roadmap stage 3 / SRV-INGEST VEC: the Bashir outline has 494 bookmarks.
check "outline: 494 bookmarks (GET /api/materials outline_count)" jq -e '.import.outline_count == 494' "$RES"
# Roadmap: known questions return hits inside their expected pages. The bench asks all 40 v2 questions with their gold
# pages through POST /api/search (FR-SEARCH-8: the query never in a URL). The approved spec's bound, SRV-SEARCH NFR-SEARCH-1: at least 27 of the 40 v2 questions hit at 10. The roadmap's
# recall@10 >= 0.8 is on the 30-question v1 set, which the spec keeps as the dev set; which set ADR-0007's 0.8 trigger
# means is an owner question (SRV-SEARCH header), so the v2 recall is printed against 0.8, not gated.
check "search: NFR-SEARCH-1, hits at 10 >= 27 of 40 on questions-v2" \
  jq -e '.bench.questions == 40 and .bench.hits_at_10 >= 27' "$RES"
printf '  INFO recall@10 on questions-v2: %s (ADR-0007 revisit trigger below 0.8)\n' \
  "$(jq -r '.bench.recall_at_10 // "n/a"' "$RES" 2>/dev/null || echo n/a)"
ingest_time() {   # slice.sh removes ingest.json before each run, so a file here is this run's
  if jq -e '.converted == true and .exit == 0' "$OUT/slice/ingest.json" >/dev/null 2>&1; then
    printf '  INFO ingestion of the full PDF: %s s host wall (OUT/slice/ingest.json; record it for stage 9)\n' \
      "$(jq '.wall_s' "$OUT/slice/ingest.json")"
  else
    printf '  SKIP ingestion time of the full PDF (no conversion in this run: already ingested or --no-ingest)\n'
  fi
}
ingest_time

# The roadmap's "SSE shows progress to material.ingested" is `ingest.upload_state` (SRV-INGEST FR-INGEST-52), which ends at
# `received`; no `material.ingested` kind exists (phase C 2026-12-09). The head of the owner's events (FR-EVENTS-44:
# max(pos) over the owner's events, 0 when none) is read from the database before the upload child runs, and the stream
# is replayed from that head after it, so only this run's upload events count, with no upload of its own here.
EVENTS_HEAD="$(db "SELECT COALESCE(max(pos), 0) FROM events WHERE owner_id = (SELECT id FROM users WHERE role = 'owner')" 2>/dev/null || true)"
[[ "$EVENTS_HEAD" =~ ^[0-9]+$ ]] || EVENTS_HEAD=""
trap close_session EXIT
sse_get() {   # sse_get SECONDS FILE LAST_EVENT_ID; curl exits 28 at --max-time: the normal end of a stream
  rm -f "$2"   # a failed curl writes no file: never read an earlier run's
  curl -sS -k -N --max-time "$1" -H "Last-Event-ID: $3" -o "$2" \
    -K <(printf 'cookie = "%s=%s"\n' "$COOKIE_NAME" "$SESSION") "$READER_URL/api/events" 2>/dev/null || true
}

section "Upload (SRV-INGEST uploads, WEB-IMPORT; e2e/live/upload.sh)"
child upload "$OUT/upload.log" bash "$ROOT/e2e/live/upload.sh" --config "$CONFIG" --out "$OUT/upload" --project "$PROJECT"

section "Ingestion progress over SSE (SRV-EVENTS FR-EVENTS-44, SRV-INGEST FR-INGEST-52)"
open_session || true
sse_upload_progress() {
  local file="$OUT/sse-upload-state.txt"
  [[ -n "$EVENTS_HEAD" ]] || { echo "no events head read before the upload"; return 1; }
  sse_get 6 "$file" "$EVENTS_HEAD"
  grep -q '^event: ingest.upload_state$' "$file" && grep -q '"state":"received"' "$file"
}
check "SSE replays this run's ingest.upload_state events up to state received (GET /api/events after the head)" sse_upload_progress

if ((LIVE_FAIL == 0)); then echo "STAGE 3: PASS"; else echo "STAGE 3: FAIL"; fi
summary
