#!/usr/bin/env bash
# V.kl-live: the knowledge-layer live check (ADR-0039; SRV-INGEST packs and manifest, SRV-SEARCH find/open, SRV-OBS
# FR-OBS-36) against `reader up` from this checkout, with the ingest watcher running:
#   upload -> one manifest entry; a BIP-32 question -> cards with locators; remove the material -> search no longer
#   sees it; restore -> the same cards; MLflow stopped -> search still answers; then e2e/live/obs.sh's checks, the
#   owner find's text-free span subtree included (--with-obs). First, read-only: the count of stored tutor citations
#   with a locator and no quote_sha256 (expected 0; SRV-TUTOR kl_citation_hash_check).
#
#   bash e2e/live/kl.sh --out DIR (--pdf PATH | --material ID) [--config READER_YAML] [--project NAME] [--cascade]
#        [--with-obs] [--with-eval --config READER_YAML --eval-set SET_YAML --eval-cap-usd USD
#         [--eval-profile mcp|tutor] [--reference-sufficiency SHARE]]
#
# Only the owner runs it: like obs.sh and upload.sh it uses the live library's `docker compose exec` helpers (psql for
# this run's session row, manifest counts and evaluation rows; Caddy's public root) and `docker compose stop/start
# mlflow`. The mode bit is not set in the repository: run it with `bash`.
# Zero credit by default: the shipped search policy's gate is `never_judge`, so no `find` calls a model; the check
# refuses to start under another gate. The only paid step is --with-eval (the Haiku evaluation, POST /api/obs/eval):
# its spend cap is printed before anything runs and must not exceed docs/progress.yaml `budget.live_runs_usd` minus
# `budget.spent_usd` (the remaining amount is printed); the server-side cap `budgets.eval_usd_per_run` is read from
# --config, which must be the reader.yaml the stack was started with, and must be set and not above the cap. B9's
# calls-per-answer target and its judged-path find p95 are reported deferred; sufficiency without
# --reference-sufficiency is a substituted absolute share (see e2e/live/lib/kl_live.py).
# --config also lets the find step compare the stack's policy_version with this checkout's and stop on a mismatch.
# --pdf is the material to upload (outside the repository; never committed); an already imported PDF or --material
# is reused. --cascade lets the remove step delete the courses that use the material; the restore brings them back
# (in its transaction, right after the material, FR-INGEST-31), so they are touched by the run too. Each run that removes and restores adds 2 manifest entries to the owner's history.
# Without --cascade a material in use skips remove and restore. MLflow is always started again. DIR must be outside
# the repository; OUT/kl-results.json holds numbers and ids only and is written even when a step fails.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
source "$ROOT/e2e/live/lib.sh"
OUT=""
PROJECT="reader"
OBS=0
EVAL_CAP=""
ARGS=()
USAGE="usage: $0 --out DIR (--pdf PATH | --material ID) [--project NAME] [--cascade] [--with-obs]
       [--with-eval --config READER_YAML --eval-set SET_YAML --eval-cap-usd USD [--eval-profile P]
        [--reference-sufficiency SHARE]]"
abs() { printf '%s/%s' "$(cd "$(dirname "$1")" && pwd -P)" "$(basename "$1")"; }
while (($#)); do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --project) PROJECT="$2"; ARGS+=(--project "$2"); shift 2 ;;
    --pdf) [[ -f "$2" ]] || { echo "$2: no such file" >&2; exit 2; }; ARGS+=(--pdf "$(abs "$2")"); shift 2 ;;
    --material) ARGS+=(--material "$2"); shift 2 ;;
    --cascade) ARGS+=(--cascade); shift ;;
    --with-obs) OBS=1; shift ;;
    --with-eval) ARGS+=(--with-eval); shift ;;
    --config) [[ -f "$2" ]] || { echo "$2: no such file" >&2; exit 2; }; ARGS+=(--config "$(abs "$2")"); shift 2 ;;
    --eval-set) [[ -f "$2" ]] || { echo "$2: no such file" >&2; exit 2; }; ARGS+=(--eval-set "$(abs "$2")"); shift 2 ;;
    --eval-cap-usd) EVAL_CAP="$2"; ARGS+=(--eval-cap-usd "$2"); shift 2 ;;
    --eval-profile) ARGS+=(--eval-profile "$2"); shift 2 ;;
    --reference-sufficiency) ARGS+=(--reference-sufficiency "$2"); shift 2 ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$OUT" ]] || { echo "$USAGE  (--out is required)" >&2; exit 2; }
parent="$(cd "$(dirname "$OUT")" 2>/dev/null && pwd -P)" || { echo "the parent of $OUT must exist" >&2; exit 2; }
OUT="$parent/$(basename "$OUT")"
case "$OUT/" in
  "$ROOT/"*) echo "$OUT must be outside the repository" >&2; exit 2 ;;
esac
mkdir -p "$OUT"

if [[ " ${ARGS[*]-} " == *" --with-eval "* ]]; then
  printf 'PAID STEP: the Haiku evaluation (POST /api/obs/eval) spends Agent SDK credit; spend cap %s USD.\n' \
    "${EVAL_CAP:-unset}"
  printf 'Checked first: cap <= budget.live_runs_usd - budget.spent_usd (docs/progress.yaml; remaining printed), and\n'
  printf 'reader.yaml budgets.eval_usd_per_run (--config, the file the stack started with) set and <= cap.\n\n'
fi

section "knowledge layers (V.kl-live)"
check "api answers /api/healthz" curl -fsSk "$READER_URL/api/healthz"
rc=0
(cd "$ROOT" && uv run --project server python -I e2e/live/lib/kl_live.py --out "$OUT" --url "$READER_URL" \
  ${ARGS[@]+"${ARGS[@]}"}) >"$OUT/kl.txt" 2>&1 || rc=$?
SKIPPED=()
while IFS= read -r l; do
  case "$l" in
    PASS\ *) printf '  \033[32mPASS\033[0m %s\n' "${l#PASS }"; LIVE_PASS=$((LIVE_PASS + 1)) ;;
    FAIL\ *) printf '  \033[31mFAIL\033[0m %s\n' "${l#FAIL }"; LIVE_FAIL=$((LIVE_FAIL + 1)); LIVE_FAILED+=("${l#FAIL }") ;;
    SKIP\ *) printf '  \033[33mSKIP\033[0m %s\n' "${l#SKIP }"; SKIPPED+=("${l#SKIP }") ;;
    INFO\ *) printf '  INFO %s\n' "${l#INFO }" ;;
  esac
done <"$OUT/kl.txt"
((rc == 0)) || [[ $LIVE_FAIL -gt 0 ]] || check "kl_live.py exited cleanly (see $OUT/kl.txt)" false
printf '\nSKIP: %d check(s) could not run on this stack (not counted as passes)\n' "${#SKIPPED[@]}"

if ((OBS)); then
  echo
  # obs.sh prints its own summary and exits 1 on a failure; this script's summary follows either way.
  obs_rc=0
  bash "$ROOT/e2e/live/obs.sh" --out "$OUT/obs" --project "$PROJECT" --no-browser || obs_rc=$?
  ((obs_rc == 0)) || check "obs.sh passed (FR-OBS-36's find subtree included)" false
fi
summary
