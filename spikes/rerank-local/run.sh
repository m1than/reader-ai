#!/usr/bin/env bash
# Spike rerank-local (RESULT.md). THE OWNER RUNS THIS SCRIPT against the running stack (`reader up` from this
# checkout, the prefixes overlay active). Zero credit: never_judge, no judge wired, no Anthropic call.
#
#   bash spikes/rerank-local/run.sh --out DIR [--project NAME] [--cpu-sample N] [--dry-run]
#
# 1. refuses unless the checkout's policy.json gate is never_judge; score.py --self-test; fetches the pinned
#    reranker once from Hugging Face if it is not cached (a public model download; no book data is sent);
# 2. ledger-before.json; dump_driver.py inside `worker` writes the candidates AND the book's rows and prefixes
#    to DIR/private/dump.jsonl (mode 0600 in a 0700 directory, deleted when this script exits, whatever the
#    outcome); ledger-after.json;
# 3. rerank.py on the host: MPS (fp16) over all 130 questions, then CPU with 4 threads (the Docker VM's CPU
#    count, ADR-0028's embed service) over the first N questions (default 3), for latency only;
# 4. score.py writes DIR/summary.json (ids, counts, bytes, seconds, p-values) and prints it.
# DIR must be outside the repository. Exit 0 only when the run is valid.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
OUT=""
PROJECT=reader
CPU_SAMPLE=3
DRY=0
USAGE="usage: $0 --out DIR [--project NAME] [--cpu-sample N] [--dry-run]"
while (($#)); do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --cpu-sample) CPU_SAMPLE="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$OUT" ]] || { echo "$USAGE  (--out is required)" >&2; exit 2; }
parent="$(cd "$(dirname "$OUT")" 2>/dev/null && pwd -P)" || { echo "the parent of $OUT must exist" >&2; exit 2; }
OUT="$parent/$(basename "$OUT")"
case "$OUT/" in "$REPO/"*) echo "$OUT must be outside the repository" >&2; exit 2 ;; esac

py() { (cd "$REPO" && uv run --quiet --project server python -I "$@"); }
rr() {
  (cd "$REPO" && uv run --quiet --no-project --python 3.13 --with sentence-transformers==6.3.0 \
    --with torch==2.15.0 python -I "$@")
}
gate="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["gate"]["mode"])' \
  "$REPO/server/src/reader/search/policy/policy.json")"
[[ "$gate" == never_judge ]] || { echo "refused: the search policy's gate is $gate, not never_judge" >&2; exit 3; }
py spikes/rerank-local/score.py --self-test >/dev/null
rr -c 'import sys; sys.path.insert(0, sys.argv[1]); import rerank, huggingface_hub as h
h.snapshot_download(rerank.MODEL, revision=rerank.REVISION,
                    allow_patterns=["*.json", "*.safetensors", "sentencepiece.bpe.model"])' "$HERE" >/dev/null
echo "rerank-local: zero credit; 130 candidate dumps in the worker, reranked on this Mac; output $OUT" >&2
((DRY)) && { echo '{"dry_run": true}'; exit 0; }

dc() { docker compose -p "$PROJECT" "$@"; }
[[ -n "$(dc ps -q worker)" ]] || { echo "refused: the stack '$PROJECT' is not running (reader up)" >&2; exit 3; }
mkdir -p "$OUT"
umask 077
mkdir -p "$OUT/private"
trap 'rm -rf "$OUT/private"' EXIT
py spikes/prefix-find/http_find.py --questions-json > "$OUT/questions.json"
py spikes/prefix-find/http_find.py --ledger "$OUT/ledger-before.json" --project "$PROJECT"
dc exec -T worker python -c "$(cat "$HERE/dump_driver.py")" < "$OUT/questions.json" > "$OUT/private/dump.jsonl"
py spikes/prefix-find/http_find.py --ledger "$OUT/ledger-after.json" --project "$PROJECT"
rr spikes/rerank-local/rerank.py "$OUT/private/dump.jsonl" "$OUT" --questions "$OUT/questions.json" --device mps
rr spikes/rerank-local/rerank.py "$OUT/private/dump.jsonl" "$OUT" --questions "$OUT/questions.json" \
  --device cpu --threads 4 --limit "$CPU_SAMPLE"
py spikes/rerank-local/score.py "$OUT/private/dump.jsonl" "$OUT"
valid="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["valid"])' "$OUT/summary.json")"
[[ "$valid" == True ]] || { echo "rerank-local: the run is NOT valid (see checks in $OUT/summary.json)" >&2; exit 1; }
