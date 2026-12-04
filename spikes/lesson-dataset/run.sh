#!/usr/bin/env bash
# Spike lesson-dataset: build the private lesson dataset from the owner's running stack (README.md). Spends nothing.
#
#   bash spikes/lesson-dataset/run.sh [--project NAME] [--course ID] [--no-tutor] [--selftest]
#
# Writes ~/reader-live/datasets/lessons-<UTC ts>/ (mode 0700, files 0600), outside the repository. Prints counts and
# the directory's path only. READER_URL (default https://localhost, e2e/live/lib.sh) selects the stack's address.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
READER_URL="${READER_URL:-https://localhost}"
BASE="$HOME/reader-live/datasets"
OUT="$BASE/lessons-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BASE"
chmod 700 "$BASE"
mkdir "$OUT"
chmod 700 "$OUT"
cd "$ROOT"
uv run --quiet --project server python -I spikes/lesson-dataset/build.py --out "$OUT" --url "$READER_URL" "$@"
echo "dataset $OUT"
