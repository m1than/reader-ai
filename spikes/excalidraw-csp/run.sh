#!/usr/bin/env bash
# Spike excalidraw-csp ($0, no model call, no network beyond 127.0.0.1 after `npm ci`, no `reader up`).
# Installs the pinned packages into this directory only, runs the diagram/v1 unit tests and the typecheck, builds the
# harness with Vite, then runs the pre-registered scenarios in Chromium (run.mts), which writes results/<ts>/.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
# Node 26 as the web app (web/package.json engines); run.mts relies on its type stripping.
if [ -x /opt/homebrew/opt/node@26/bin/node ]; then export PATH="/opt/homebrew/opt/node@26/bin:$PATH"; fi
node -v
npm ci --no-audit --no-fund
npx playwright install chromium
npx vitest run
npx tsc --noEmit -p .
rm -rf dist
npx vite build --logLevel warn
node run.mts
