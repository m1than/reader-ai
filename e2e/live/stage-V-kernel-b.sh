#!/usr/bin/env bash
# Live check of the kernel runtime B (ADR-0042 option B; OPS-SANDBOX FR-SANDBOX-11 [live], OPS-DEPLOY INV-DEPLOY-5
# [live], OPS-CLI FR-CLI-10/-13/-26/-27 on the owner's stack). Zero credit.
#
# Preconditions (owner): `sudo bash deploy/host/kernel-pf-install.sh` once; `container system start`; reader.yaml with
# `kernels: {runtime: apple-container}`; `reader up --config PATH` exited 0; the pilot lesson compiled (slice.sh).
#
#   bash e2e/live/stage-V-kernel-b.sh --config PATH --out DIR
#
# Checks: every kernel `served` in `reader status --json`; each kernel's two ports listen on 127.0.0.1 only; the
# helper's `show stack` reports pf Enabled, the main anchor and four rules per kernel; from a one-off container on
# kfwd-egress no forwarder's 8888 opens (ICC off); a cell `1 + 1` and a reset through the api (the browser path of
# slice.sh's `lesson` step, which measures cell.reset within 30 s). Output: PASS/FAIL lines, then
# `STAGE V-KERNEL-B: PASS|FAIL`. Nothing here prints a token, a secret or the environment.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
# shellcheck source=e2e/live/lib.sh
source "$ROOT/e2e/live/lib.sh"

CONFIG="" OUT=""
while (($#)); do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    *) echo "usage: $0 --config PATH --out DIR" >&2; exit 2 ;;
  esac
done
[[ -n "$CONFIG" && -f "$CONFIG" && -n "$OUT" ]] || { echo "usage: $0 --config PATH --out DIR" >&2; exit 2; }
for tool in reader docker jq lsof container; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
HELPER=/usr/local/sbin/reader-kernel-pf

STATUS="$(reader status --config "$CONFIG" --json 2>/dev/null || true)"
PROJECT="$(jq -r '.project // empty' <<<"$STATUS")"
[[ -n "$PROJECT" ]] || { echo "no project: run reader up first" >&2; exit 2; }

section "kernels"
all_served() { jq -e '(.kernels | length) >= 4 and all(.kernels[]; .state == "served")' <<<"$STATUS" >/dev/null; }
check "every kernel served (reader status)" all_served

loopback_only() {
  local port lines
  for port in $(container ls --all --format json | jq -r --arg p "$PROJECT" \
      '.[] | select(.configuration.labels["org.reader-ai.project"] == $p) | .configuration.publishedPorts[]?.hostPort'); do
    lines="$(lsof -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | awk 'NR > 1 {print $9}')"
    [[ -n "$lines" ]] || { echo "port $port: nothing listens"; return 1; }
    if grep -v -E '^127\.0\.0\.1:' <<<"$lines" >/dev/null; then echo "port $port: not loopback only"; return 1; fi
  done
}
check "kernel ports listen on 127.0.0.1 only" loopback_only

anchor_rules() {
  local shown served
  shown="$(sudo -n "$HELPER" show stack)"
  served="$(jq '.kernels | length' <<<"$STATUS")"
  grep -qx 'Status: Enabled' <<<"$shown" && grep -qx 'main-anchor: present' <<<"$shown" \
    && [[ "$(grep -c '^rule: ' <<<"$shown")" -eq $((4 * served)) ]]
}
check "pf anchor: Enabled, main anchor, four rules per kernel" anchor_rules

section "forwarders"
icc_off() { # INV-DEPLOY-5 [live]: a one-off probe on kfwd-egress cannot open another forwarder's 8888
  local net fwd addr
  net="$(docker network ls --format '{{.Name}}' | grep -x "${PROJECT}_kfwd-egress")"
  fwd="$(docker compose -p "$PROJECT" ps --format '{{.Name}}' | grep -- '-fwd-' | head -1)"
  addr="$(docker inspect -f "{{(index .NetworkSettings.Networks \"$net\").IPAddress}}" "$fwd")"
  [[ -n "$addr" ]] || return 1
  ! docker run --rm --network "$net" --entrypoint python3 reader-server:local -I -c \
    "import socket,sys; s=socket.create_connection(('$addr', 8888), timeout=3); sys.exit(0)" >/dev/null 2>&1
}
check "kfwd-egress: no forwarder-to-forwarder connection (ICC off)" icc_off

section "cell and reset through the api"
check "cell 1 + 1 and reset (slice.sh lesson step)" \
  bash "$ROOT/e2e/live/slice.sh" --config "$CONFIG" --out "$OUT" --steps lesson --no-ingest

summary && echo "STAGE V-KERNEL-B: PASS" || { echo "STAGE V-KERNEL-B: FAIL"; exit 1; }
