#!/usr/bin/env bash
# V.kl-factcheck-route: the context-prefix build for bashir-2025, then the 30-question section-vs-route fact-check
# comparison (SRV-PIPELINE kl_route_revision owner_script; SRV-INGEST FR-INGEST-47). THE OWNER RUNS THIS SCRIPT,
# against `reader up` from this checkout; the agent never runs it.
#
#   bash e2e/live/factcheck-route.sh --out DIR --config READER_YAML [--project NAME] [--skip-prefixes]
#        [--prefixes-cap USD] [--compare-cap USD] [--dry-run]
#
# Spends Agent SDK credit. Every cap is printed before anything spends, and the script refuses above them:
#   (a) prefixes: `python -m reader.ingest.prefixes start --material bashir-2025 --spend-up-to <cap>` in the
#       worker container, on the `index` line; cap $5.75 (measured $4.79 + 20%, ADR-0039 B7). reader.yaml (--config,
#       the file the stack started with) must hold `budgets.index_usd_per_pack` <= the cap. A restart starts nothing.
#       Then the script waits until the prefixes and the vectors built over them are active (about 4 h + 30 min).
#   (b) comparison: 60 Sonnet fact_check calls (30 pairs), cap $9.00, enforced by stopping before a pair whose two
#       reserves would cross it; a run stopped before 30 pairs makes no B10 recommendation (`section` stays).
# Total $14.75, which must fit docs/progress.yaml budget.live_runs_usd - budget.spent_usd (printed).
# Outputs in DIR (outside the repository): prefixes.txt, rows.jsonl (ids, enums, counts, USD; no question, card or
# model text) and factcheck-route.json, which you may commit as e2e/live/results/<date>-factcheck-route.json.
# No secret is read, printed or passed: the worker already holds its own provider path.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
PREFIXES_MAX=5.75   # owner 2026-11-30 (owner decision 1): the prefix build's cap
COMPARE_MAX=9.00    # owner 2026-11-30 (owner decision 1): the comparison's cap, 60 calls
PREFIXES_CAP="$PREFIXES_MAX"
COMPARE_CAP="$COMPARE_MAX"
OUT=""
CONFIG=""
PROJECT=reader
SKIP=0
DRY=0
USAGE="usage: $0 --out DIR --config READER_YAML [--project NAME] [--skip-prefixes] [--prefixes-cap USD]
       [--compare-cap USD] [--dry-run]"
while (($#)); do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --config) CONFIG="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --skip-prefixes) SKIP=1; shift ;;
    --prefixes-cap) PREFIXES_CAP="$2"; shift 2 ;;
    --compare-cap) COMPARE_CAP="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done
[[ -n "$OUT" && -n "$CONFIG" ]] || { echo "$USAGE" >&2; exit 2; }
[[ -f "$CONFIG" ]] || { echo "$CONFIG: no such file" >&2; exit 2; }
for v in "$PREFIXES_CAP" "$COMPARE_CAP"; do
  [[ "$v" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]] || { echo "a cap must be a USD amount like 5.75" >&2; exit 2; }
done
parent="$(cd "$(dirname "$OUT")" 2>/dev/null && pwd -P)" || { echo "the parent of $OUT must exist" >&2; exit 2; }
OUT="$parent/$(basename "$OUT")"
case "$OUT/" in "$ROOT/"*) echo "$OUT must be outside the repository" >&2; exit 2 ;; esac

py() { (cd "$ROOT" && uv run --project server python -I "$@"); }
if ((SKIP)); then PREFIXES_CAP=0; fi

echo "factcheck-route: PAID RUN. Caps (printed before anything spends):"
echo "  (a) prefixes (index line):      \$$PREFIXES_CAP  (maximum \$$PREFIXES_MAX)"
echo "  (b) comparison (60 calls):      \$$COMPARE_CAP  (maximum \$$COMPARE_MAX)"
py - "$ROOT/docs/progress.yaml" "$CONFIG" "$PREFIXES_CAP" "$PREFIXES_MAX" "$COMPARE_CAP" "$COMPARE_MAX" "$SKIP" <<'PY' \
  || exit 3
import sys
from decimal import Decimal
from ruamel.yaml import YAML

progress, config, pcap, pmax, ccap, cmax, skip = sys.argv[1:]
pcap, pmax, ccap, cmax = (Decimal(v) for v in (pcap, pmax, ccap, cmax))
budget = YAML(typ="safe").load(open(progress, encoding="utf-8"))["budget"]
remaining = Decimal(str(budget["live_runs_usd"])) - Decimal(str(budget["spent_usd"]))
total = pcap + ccap
print(f"  total:                         ${total}  (remaining live budget ${remaining:.2f})")
if pcap > pmax or ccap > cmax:
    sys.exit("refused: a cap exceeds the owner's maximum; raising it is the owner's decision")
if total > remaining:
    sys.exit("refused: the caps exceed budget.live_runs_usd - budget.spent_usd")
if skip != "1":
    cfg = YAML(typ="safe").load(open(config, encoding="utf-8"))
    index = (cfg.get("budgets") or {}).get("index_usd_per_pack")
    if index is None:
        sys.exit("refused: reader.yaml budgets.index_usd_per_pack is not set (no prefix build would start)")
    if Decimal(str(index)) > pcap:
        sys.exit(f"refused: reader.yaml budgets.index_usd_per_pack {index} exceeds the prefixes cap {pcap}")
    if "ingest.context_prefix" not in (cfg.get("tasks") or {}):
        sys.exit("refused: reader.yaml has no tasks.ingest.context_prefix")
PY
((DRY)) && { echo "dry run: nothing started"; exit 0; }

dc() { docker compose -p "$PROJECT" "$@"; }
[[ -n "$(dc ps -q worker)" ]] || { echo "refused: the stack '$PROJECT' is not running (reader up)" >&2; exit 3; }
mkdir -p "$OUT"

status_line() {  # the newest prefixes overlay's status line, or nothing when the poll fails (retried)
  dc exec -T worker python -I -m reader.ingest.prefixes status --material bashir-2025 2>/dev/null | tail -n 1 || true
}

if ((SKIP == 0)); then
  echo "(a) starting the prefix build (cap \$$PREFIXES_CAP)"
  dc exec -T worker python -I -m reader.ingest.prefixes start --material bashir-2025 --spend-up-to "$PREFIXES_CAP" \
    | tee "$OUT/prefixes.txt"
  grep -Eq '"outcome":"(begun|building|sealed|active)"' "$OUT/prefixes.txt" \
    || { echo "the prefix build did not start (see the outcome above)" >&2; exit 1; }
  echo "(a) waiting until the prefixes and their vectors are active (status every 5 minutes, at most 10 hours)"
  active=0
  misses=0
  for _ in $(seq 1 120); do
    line="$(status_line)"
    echo "  $(date -u +%H:%M:%S) ${line:-status unavailable (retrying)}" | tee -a "$OUT/prefixes.txt"
    if [[ -z "$line" ]]; then misses=$((misses + 1)); else misses=0; fi
    ((misses < 6)) || { echo "status unavailable for 30 minutes: is the stack up?" >&2; exit 1; }
    if [[ "$line" == *'"active":true'* ]]; then active=1; break; fi
    if [[ "$line" == *'"stopped":"'* || "$line" == *'"job":"dead"'* || "$line" == *'"job":"none"'* ]]; then
      echo "the prefix build stopped (see the line above): fix the cause, then run the command's resume" >&2
      exit 1
    fi
    sleep 300
  done
  ((active)) || { echo "the prefixes did not become active within 10 hours" >&2; exit 1; }
fi

# Always (also with --skip-prefixes): the comparison measures the prefixed index only, so it refuses without it.
line="$(status_line)"
[[ "$line" == *'"active":true'* ]] \
  || { echo "refused: the prefixes of bashir-2025 are not active (${line:-no status}); the comparison needs them" >&2
       exit 3; }
overlay="$(py -c 'import json,sys; print(json.loads(sys.argv[1])["overlay"])' "$line")"

echo "(b) the comparison (cap \$$COMPARE_CAP; prefixes overlay $overlay active)"
py "$ROOT/e2e/live/lib/factcheck_live.py" prepare "$ROOT/spec/fixtures/eval/pilot-eval-v1.yaml" \
  "$ROOT/pilot/bashir/course.yaml" \
  | dc exec -T -e CAP_USD="$COMPARE_CAP" worker python -I -c "$(cat "$ROOT/e2e/live/lib/factcheck_live.py")" run \
  | sed -n 's/^FC //p' > "$OUT/rows.jsonl"
py "$ROOT/e2e/live/lib/factcheck_live.py" analyze "$OUT/rows.jsonl" --prefixes-overlay "$overlay" \
  | tee "$OUT/factcheck-route.json"
spent="$(py -c 'import json,sys; print(json.load(open(sys.argv[1]))["spent_usd"])' "$OUT/factcheck-route.json")"
echo "budget.ledger row: - { task: V.kl-factcheck-route, usd: $spent (comparison; add the prefix build's ledger sum),"\
  "date: $(date -u +%F), funding: live_runs_usd, what: \"e2e/live/factcheck-route.sh\" }"
