#!/usr/bin/env bash
# Spike kernel-microvm (docs/research/learning-requirements-2026-12.md 3.3, R18; ADR-0042). Owner-run, one command:
#   bash spikes/kernel-microvm/run.sh                 # arms A, B, C; asks y/N before installing a missing tool
#   bash spikes/kernel-microvm/run.sh --arms A        # baseline only (Docker Desktop, runc, x-kernel flags)
#   bash spikes/kernel-microvm/run.sh --cleanup       # remove everything this spike created (images, VM), then exit
# Options: --arms A,B,C[,Cg]  --n 30 (round trips per start)  --starts 3 (cold starts per arm)
# Env: NESTED=1 (arm C VM with nestedVirtualization; only on create), CANARY_LAN=0 (no canary on the LAN address).
# Results: ~/reader-live/kernel-microvm-<UTC ts>/ (mode 700, outside the repo): arm-<X>.json, summary.json, raw/.
# Touches only its own objects: Docker containers labelled org.reader-ai.spike=kernel-microvm and named reader-kmv-*,
# networks reader-kmv-*, images reader-kmv:spike / reader-kmv-base:spike, the apple/container objects reader-kmv-*,
# and the Lima instance reader-kmv. Never the compose project `reader`, never reader-kernel:local (read only, as BASE).
set -euo pipefail
SPIKE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$SPIKE/../.." && pwd)"
LABEL=org.reader-ai.spike=kernel-microvm
IMAGE=reader-kmv:spike
BASE_IMAGE=reader-kernel:local
NET_A=reader-kmv-a NET_CLIENT=reader-kmv-client NET_B=reader-kmv-b
KA=reader-kmv-a CA=reader-kmv-client-a CD=reader-kmv-client KB=reader-kmv-b KC=reader-kmv-c VM=reader-kmv
PORT_B=18891 PORT_C=18890 CANARY_PORT=18899
ARMS=A,B,C N=30 STARTS=3 CLEANUP_ONLY=
CLIENT=(python3 -I "$SPIKE/client.py")

usage() { sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --arms) ARMS="$2"; shift 2 ;;
    --n) N="$2"; shift 2 ;;
    --starts) STARTS="$2"; shift 2 ;;
    --cleanup) CLEANUP_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option $1" >&2; usage >&2; exit 2 ;;
  esac
done

have() { command -v "$1" >/dev/null 2>&1; }
ask() { local a=; [[ -r /dev/tty ]] || return 1; read -r -p "$1 [y/N] " a </dev/tty || return 1; [[ $a == [yY] ]]; }
now() { "${CLIENT[@]}" clock; }
log() { printf '[kmv %s] %s\n' "$(date +%H:%M:%S)" "$*" >&2; }
vm_pids() { pgrep -f 'com.apple.Virtualization.VirtualMachine' | sort -n || true; }
new_pids() { comm -13 <(printf '%s\n' "$1") <(printf '%s\n' "$2") | tr '\n' ' '; }

# -- cleanup: only this spike's objects ---------------------------------------------------------------------------
cleanup_docker() {
  have docker || return 0
  local ids; ids=$(docker ps -aq --filter "label=$LABEL")
  [[ -n $ids ]] && docker rm -f $ids >/dev/null 2>&1 || true
  docker network rm "$NET_A" "$NET_CLIENT" >/dev/null 2>&1 || true
}
cleanup_container() {
  have container || return 0
  container delete -f "$KB" >/dev/null 2>&1 || true
  container network delete "$NET_B" >/dev/null 2>&1 || true
}
cleanup_lima() {
  have limactl || return 0
  limactl list -q 2>/dev/null | grep -qx "$VM" || return 0
  limactl shell "$VM" sudo nerdctl rm -f "$KC" >/dev/null 2>&1 || true
  limactl stop "$VM" >/dev/null 2>&1 || true
}
CANARY_PID=
stop_canary() { [[ -n $CANARY_PID ]] && kill "$CANARY_PID" 2>/dev/null || true; CANARY_PID=; }
cleanup() { stop_canary; cleanup_docker; cleanup_container; cleanup_lima; }

if [[ -n $CLEANUP_ONLY ]]; then
  cleanup
  have docker && docker image rm "$IMAGE" reader-kmv-base:spike >/dev/null 2>&1 || true
  have container && container image delete "$IMAGE" >/dev/null 2>&1 || true
  have limactl && limactl delete -f "$VM" >/dev/null 2>&1 || true
  log "removed this spike's containers, networks, images and the Lima instance $VM (results under ~/reader-live stay)"
  exit 0
fi

python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "python3 >= 3.9 needed" >&2; exit 1; }
have docker || { echo "docker is required (arm A builds the image)" >&2; exit 1; }
for p in $PORT_B $PORT_C $CANARY_PORT; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null; then echo "port $p on 127.0.0.1 is in use" >&2; exit 1; fi
done

umask 077
OUT="$HOME/reader-live/kernel-microvm-$(date -u +%Y%m%dT%H%M%SZ)"
RAW="$OUT/raw"
mkdir -p "$RAW"; chmod 700 "$HOME/reader-live" "$OUT"
trap cleanup EXIT
cleanup
log "results: $OUT"

# -- environment, image, probe set ---------------------------------------------------------------------------------
{
  echo "date_utc=$(date -u +%FT%TZ)"
  echo "macos=$(sw_vers -productVersion 2>/dev/null)"
  echo "cpu=$(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
  echo "docker=$(docker version --format '{{.Server.Version}}' 2>/dev/null)"
  echo "container=$(have container && container --version 2>/dev/null | head -1)"
  echo "lima=$(have limactl && limactl --version 2>/dev/null | head -1)"
  echo "git=$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null)"
  echo "arms=$ARMS n=$N starts=$STARTS nested=${NESTED:-0}"
} >"$OUT/env.txt"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  base="$BASE_IMAGE"
  if ! docker image inspect "$BASE_IMAGE" >/dev/null 2>&1; then
    log "$BASE_IMAGE missing: building sandbox/ as reader-kmv-base:spike (never retags $BASE_IMAGE)"
    docker build --platform linux/arm64 -t reader-kmv-base:spike "$REPO/sandbox"
    base=reader-kmv-base:spike
  fi
  log "building $IMAGE from $base + numpy/pandas (hash-pinned)"
  docker build --platform linux/arm64 --build-arg "BASE=$base" -t "$IMAGE" "$SPIKE"
fi
echo "image_id=$(docker image inspect "$IMAGE" --format '{{.Id}}')" >>"$OUT/env.txt"
echo "image_bytes=$(docker image inspect "$IMAGE" --format '{{.Size}}')" >>"$OUT/env.txt"

CANARY_FILE="$OUT/host-canary-$RANDOM$RANDOM"
: >"$CANARY_FILE"
LAN=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)
# Host ports that Docker publishes for any postgres image (connect-only probes; read-only listing).
PG_PORTS=$(docker ps --format '{{.Image}} {{.Ports}}' | awk '/postgres/' | grep -oE ':[0-9]+->5432' | tr -dc '0-9\n' | sort -u | tr '\n' ' ' || true)
PROBES=$("${CLIENT[@]}" probes --canary-port "$CANARY_PORT" --extra-ports "$PG_PORTS" --lan "${LAN:-}" --canary-file "$CANARY_FILE")
echo "lan=${LAN:-none} pg_ports=${PG_PORTS:-none}" >>"$OUT/env.txt"

start_canary() { # arm. Listens on every host IPv4 address present now (vmnet bridges appear only once a VM runs),
  # the LAN address only with CANARY_LAN != 0. Restarted before each measurement; the arm's subshell stops it on exit.
  stop_canary
  local addrs; addrs=$(ifconfig | awk '/inet /{print $2}')
  [[ ${CANARY_LAN:-1} == 0 && -n $LAN ]] && addrs=$(grep -v -x -F "$LAN" <<<"$addrs" || true)
  addrs=$(paste -sd, - <<<"$addrs")
  "${CLIENT[@]}" canary --addrs "$addrs" --port "$CANARY_PORT" --log "$OUT/canary.log" 2>>"$RAW/canary.err" &
  CANARY_PID=$!
  sleep 0.5
  echo "canary_addrs=$addrs" >>"$RAW/$1-meta"
}

ensure_tool() { # cmd formula uninstall-hint
  have "$1" && return 0
  have brew || { log "$1 missing and Homebrew not found"; return 1; }
  log "$1 is not installed (Homebrew formula $2). To uninstall later: $3"
  ask "Install $2 with 'brew install $2' now?" || return 1
  brew install "$2"
}

# docker run flags of deploy/compose.yaml x-kernel (restart/profiles/healthcheck aside)
# shellcheck disable=SC2054  # the commas are tmpfs mount options
XK_DOCKER=(--user 1000:1000 --read-only
  --tmpfs /home/lab:noexec,size=256m,uid=1000 --tmpfs /tmp:noexec,size=256m,uid=1000
  --tmpfs /run/evcxr:exec,nosuid,nodev,size=1g,uid=1000
  --cap-drop ALL --security-opt no-new-privileges --memory 2g --memory-swap 2g --cpus 2 --pids-limit 256)

client_container() { # name network
  docker run -d --name "$1" --label "$LABEL" --network "$2" --read-only --user 1000:1000 --cap-drop ALL \
    -v "$SPIKE/client.py:/opt/kmv/client.py:ro" --entrypoint /usr/local/bin/python3 "$IMAGE" \
    -I -c 'import time; time.sleep(10**9)' >/dev/null
}
dclient() { local c="$1"; shift; docker exec "$c" python3 -I /opt/kmv/client.py "$@"; }

# -- arm A: Docker Desktop, runc, x-kernel flags, internal network (today) -----------------------------------------
arm_A() {
  docker network create --internal --label "$LABEL" "$NET_A" >/dev/null
  client_container "$CA" "$NET_A"
  for _ in 1 2 3 4 5; do echo "$(now) $(dclient "$CA" clock) $(now)"; done >"$RAW/A-skew.txt"
  echo "runtime=runc (Docker Desktop VM, shared kernel)" >>"$RAW/A-meta"
  echo "flags=${XK_DOCKER[*]} --network $NET_A (internal)" >>"$RAW/A-meta"
  for i in $(seq "$STARTS"); do
    docker rm -f "$KA" >/dev/null 2>&1 || true
    dclient "$CA" wait "http://$KA:8888" --timeout 180 >"$RAW/A-$i-wait.json" &
    local w=$!; sleep 1
    now >"$RAW/A-$i-t0"
    docker run -d --name "$KA" --label "$LABEL" --network "$NET_A" "${XK_DOCKER[@]}" "$IMAGE" >/dev/null
    wait "$w"
    sleep 3
    "${CLIENT[@]}" idle --usage "$(docker stats --no-stream --format '{{.MemUsage}}' "$KA")" >"$RAW/A-$i-idle.json"
    start_canary A
    dclient "$CA" measure "http://$KA:8888" --n "$N" --probes "$PROBES" >"$RAW/A-$i-docker.json"
    log "A start $i done"
  done
  echo measured >"$RAW/A-status"
}

# -- arm B: apple/container, one VM per container --------------------------------------------------------------------
arm_B() {
  ensure_tool container container "container system stop; brew uninstall container (data: ~/Library/Application Support/com.apple.container)" \
    || { echo "skipped: apple/container not installed" >"$RAW/B-status"; return 0; }
  container system status >/dev/null 2>&1 || container system start
  if ! container image list 2>/dev/null | grep -q 'reader-kmv'; then
    docker save "$IMAGE" -o "$RAW/image.tar"
    container image load -i "$RAW/image.tar"
    rm -f "$RAW/image.tar"
  fi
  local help; help=$(container run --help 2>&1)
  local flags=(--user 1000:1000 --memory 2g --cpus 2) missing=()
  local f; for f in --read-only --tmpfs --cap-drop --no-dns; do grep -q -- "$f" <<<"$help" || missing+=("$f"); done
  grep -q -- --tmpfs <<<"$help" && flags+=(--tmpfs /home/lab --tmpfs /tmp --tmpfs /run/evcxr)
  grep -q -- --tmpfs <<<"$help" && grep -q -- --read-only <<<"$help" && flags+=(--read-only)
  grep -q -- --cap-drop <<<"$help" && flags+=(--cap-drop ALL)
  grep -q -- --no-dns <<<"$help" && flags+=(--no-dns)
  local net=(--network "$NET_B")
  if container network create --help 2>&1 | grep -q -- --internal; then
    container network create --internal --label "$LABEL" "$NET_B" >/dev/null 2>&1 || true
    echo "network=$NET_B (--internal: host-only)" >>"$RAW/B-meta"
  else
    container network create --label "$LABEL" "$NET_B" >/dev/null 2>&1 || true
    echo "network=$NET_B (no --internal flag)" >>"$RAW/B-meta"
  fi
  echo "runtime=apple/container (one VM per container)" >>"$RAW/B-meta"
  echo "flags=${flags[*]} ${net[*]} -p 127.0.0.1:$PORT_B:8888" >>"$RAW/B-meta"
  echo "not_available=${missing[*]} no-new-privileges memory-swap pids-limit noexec/uid tmpfs options" >>"$RAW/B-meta"
  docker network create --label "$LABEL" "$NET_CLIENT" >/dev/null 2>&1 || true
  docker inspect "$CD" >/dev/null 2>&1 || client_container "$CD" "$NET_CLIENT"
  local before after
  b_start() { # i -> 0 when the gateway answered within 120 s
    container delete -f "$KB" >/dev/null 2>&1 || true
    before=$(vm_pids)
    now >"$RAW/B-$1-t0"
    container run -d --name "$KB" --label "$LABEL" "${flags[@]}" "${net[@]}" -p "127.0.0.1:$PORT_B:8888" "$IMAGE" >/dev/null || return 1
    "${CLIENT[@]}" wait "http://127.0.0.1:$PORT_B" --timeout 120 >"$RAW/B-$1-wait.json"
    ! grep -q '"ready_at": null' "$RAW/B-$1-wait.json"
  }
  for i in $(seq "$STARTS"); do
    if ! b_start "$i"; then
      container logs "$KB" >"$RAW/B-$i-logs.txt" 2>&1 || true
      # A publish on a host-only network may not be supported: fall back once to the default network, and say so.
      if [[ $i == 1 && ${#net[@]} -gt 0 ]]; then
        net=(); echo "network_fallback=default (no start on $NET_B; see raw/B-1-logs.txt)" >>"$RAW/B-meta"
        b_start "$i" || { echo "error: not ready in 120 s on either network" >"$RAW/B-status"; return 0; }
      else
        echo "error: not ready in 120 s (start $i)" >"$RAW/B-status"; return 0
      fi
    fi
    sleep 3
    after=$(vm_pids)
    "${CLIENT[@]}" idle --pids "$(new_pids "$before" "$after")" >"$RAW/B-$i-idle.json"
    container stats --no-stream --format json "$KB" >"$RAW/B-$i-stats.json" 2>/dev/null || true
    start_canary B
    dclient "$CD" measure "http://host.docker.internal:$PORT_B" --n "$N" --probes "$PROBES" >"$RAW/B-$i-docker.json" || true
    "${CLIENT[@]}" measure "http://127.0.0.1:$PORT_B" --n "$N" --probes "$PROBES" >"$RAW/B-$i-host.json"
    log "B start $i done"
  done
  container delete -f "$KB" >/dev/null 2>&1 || true
  echo measured >"$RAW/B-status"
}

# -- arm C (and Cg): a Lima vz VM dedicated to kernels; the kernel runs under rootful nerdctl inside --------------
lsh() { limactl shell "$VM" "$@"; }
lima_up() {
  ensure_tool limactl lima "limactl delete -f $VM; brew uninstall lima (data: ~/.lima)" || return 1
  if ! limactl list -q 2>/dev/null | grep -qx "$VM"; then
    local set=()
    [[ ${NESTED:-0} == 1 ]] && set=(--set '.nestedVirtualization = true')
    limactl create --tty=false --name "$VM" "${set[@]}" "$SPIKE/lima.yaml"
  fi
  local before after t0 t1; before=$(vm_pids); t0=$(now)
  limactl start --tty=false "$VM"
  t1=$(now); after=$(vm_pids)
  LIMA_PIDS=$(new_pids "$before" "$after")
  echo "vm_boot_s=$(python3 -I -c "print(round($t1 - $t0, 2))") vm_pids=$LIMA_PIDS nested=$(limactl list --format '{{.Config.NestedVirtualization}}' "$VM" 2>/dev/null)" >"$RAW/lima-meta"
  limactl copy "$SPIKE/client.py" "$VM:/tmp/kmv-client.py"
  if ! lsh sudo nerdctl image inspect "$IMAGE" >/dev/null 2>&1; then
    docker save "$IMAGE" | lsh sudo nerdctl load >/dev/null
  fi
  # Default-deny for kernel containers: no new connection from the nerdctl bridge, forwarded or to the VM itself.
  # Replies to the published port (ESTABLISHED) still pass.
  local chain; for chain in FORWARD INPUT; do
    lsh sudo iptables -C "$chain" -i nerdctl0 -m conntrack --ctstate NEW -j DROP 2>/dev/null \
      || lsh sudo iptables -I "$chain" 1 -i nerdctl0 -m conntrack --ctstate NEW -j DROP
  done
}
arm_lima() { # arm-name runtime
  local arm="$1" rt="$2"
  cat "$RAW/lima-meta" >>"$RAW/$arm-meta"
  echo "runtime=Lima vz VM, containerd/nerdctl ${rt:-runc}" >>"$RAW/$arm-meta"
  local rtflag=(); [[ -n $rt ]] && rtflag=(--runtime "$rt")
  echo "flags=${XK_DOCKER[*]} ${rtflag[*]} -p 127.0.0.1:$PORT_C:8888, iptables NEW-drop on nerdctl0" >>"$RAW/$arm-meta"
  docker network create --label "$LABEL" "$NET_CLIENT" >/dev/null 2>&1 || true
  docker inspect "$CD" >/dev/null 2>&1 || client_container "$CD" "$NET_CLIENT"
  local xk; printf -v xk '%q ' "${XK_DOCKER[@]}" "${rtflag[@]}"
  for i in $(seq "$STARTS"); do
    lsh sudo nerdctl rm -f "$KC" >/dev/null 2>&1 || true
    # cold start measured inside the VM on one clock: t0, nerdctl run, wait for /api
    local res; res=$(lsh sudo sh -ec "t0=\$(python3 -I /tmp/kmv-client.py clock); nerdctl run -d --name $KC --label $LABEL $xk -p 127.0.0.1:$PORT_C:8888 $IMAGE >/dev/null; echo \$t0; python3 -I /tmp/kmv-client.py wait http://127.0.0.1:$PORT_C --timeout 180")
    head -1 <<<"$res" >"$RAW/$arm-$i-t0"; tail -1 <<<"$res" >"$RAW/$arm-$i-wait.json"
    grep -q '"ready_at": null' "$RAW/$arm-$i-wait.json" && { echo "error: not ready in 180 s (start $i)" >"$RAW/$arm-status"; lsh sudo nerdctl logs "$KC" >"$RAW/$arm-$i-logs.txt" 2>&1 || true; return 0; }
    "${CLIENT[@]}" wait "http://127.0.0.1:$PORT_C" --timeout 60 >"$RAW/$arm-$i-forward.json"
    sleep 3
    "${CLIENT[@]}" idle --pids "$LIMA_PIDS" --usage "$(lsh sudo nerdctl stats --no-stream --format '{{.MemUsage}}' "$KC")" >"$RAW/$arm-$i-idle.json"
    start_canary "$arm"
    dclient "$CD" measure "http://host.docker.internal:$PORT_C" --n "$N" --probes "$PROBES" >"$RAW/$arm-$i-docker.json" || true
    "${CLIENT[@]}" measure "http://127.0.0.1:$PORT_C" --n "$N" --probes "$PROBES" >"$RAW/$arm-$i-host.json"
    log "$arm start $i done"
  done
  lsh sudo nerdctl rm -f "$KC" >/dev/null 2>&1 || true
  echo measured >"$RAW/$arm-status"
}
arm_C() { lima_up || { echo "skipped: Lima not installed or VM failed to start" >"$RAW/C-status"; return 0; }; arm_lima C ""; }
arm_Cg() { # gVisor (systrap) inside the Lima VM: runsc + shim from gvisor.dev's release bucket, sha512-checked
  lima_up || { echo "skipped: Lima not installed" >"$RAW/Cg-status"; return 0; }
  if ! lsh test -x /usr/local/bin/containerd-shim-runsc-v1; then
    ask "Install gVisor (runsc) inside the Lima VM $VM?" || { echo "skipped: gVisor not installed" >"$RAW/Cg-status"; return 0; }
    # gvisor.dev/docs/user_guide/install (manual install): the release tarball holds runsc, the containerd shim and
    # gvisor-bin/, which must sit next to runsc.
    lsh sudo sh -ec 'cd /tmp; U=https://storage.googleapis.com/gvisor/releases/release/latest/aarch64
      curl -fsSLO "$U/gvisor.tar.bz2"; curl -fsSLO "$U/gvisor.tar.bz2.sha512"; sha512sum -c gvisor.tar.bz2.sha512
      tar -xjf gvisor.tar.bz2 -C /usr/local/bin; rm -f gvisor.tar.bz2 gvisor.tar.bz2.sha512'
  fi
  echo "gvisor=$(lsh /usr/local/bin/runsc --version 2>/dev/null | head -1)" >>"$RAW/Cg-meta"
  arm_lima Cg io.containerd.runsc.v1
}

# -- run the arms; one arm's failure is recorded, never fatal -----------------------------------------------------
IFS=, read -r -a arm_list <<<"$ARMS"
for arm in "${arm_list[@]}"; do
  case "$arm" in A|B|C|Cg) ;; *) echo "unknown arm $arm" >&2; exit 2 ;; esac
  log "arm $arm"
  t0=$(now)
  set +e
  ( set -e; trap stop_canary EXIT; "arm_$arm" ) 2> >(tee -a "$RAW/$arm-stderr.txt" >&2)
  rc=$?
  set -e
  echo "$t0 $(now)" >"$RAW/$arm-window"
  [[ $rc -ne 0 && ! -s "$RAW/$arm-status" ]] && echo "error: exit $rc (see raw/$arm-stderr.txt)" >"$RAW/$arm-status"
  stop_canary
  "${CLIENT[@]}" assemble "$arm" "$OUT"
  log "arm $arm: $(cat "$RAW/$arm-status")"
done

"${CLIENT[@]}" summarize "$OUT" | tee "$OUT/summary.txt"
have container && log "apple/container stays installed. Uninstall: container system stop; brew uninstall container"
have limactl && log "Lima VM $VM is stopped. Remove: bash spikes/kernel-microvm/run.sh --cleanup; uninstall: brew uninstall lima"
