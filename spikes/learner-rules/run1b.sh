#!/usr/bin/env bash
# Spike learner-rules part 1b: harness checks, then the pre-registered H-cap simulation. $0: no model call, no network.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
python3 -I "$here/check.py"
python3 -I "$here/run1b.py" "${1:-1000}"
