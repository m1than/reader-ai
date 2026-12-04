#!/usr/bin/env bash
# Spike learner-rules: harness checks, then the pre-registered simulation. $0: no model call, no network.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
python3 -I "$here/check.py"
python3 -I "$here/run.py" "${1:-1000}"
