#!/usr/bin/env bash
# Spike kernel-microvm (docs/research/learning-requirements-2026-12.md 3.3, R18; ADR-0042). Owner-run, one command:
#   bash spikes/kernel-microvm/run.sh --arms A        # first: the baseline alone, as a smoke test of the harness
#   bash spikes/kernel-microvm/run.sh                 # arms A, B, C; asks y/N before installing or starting a tool
#   bash spikes/kernel-microvm/run.sh --cleanup       # remove everything this spike created (images, VM), then exit
# Options: --arms A,B,C  --n 200 (round trips per start)  --starts 5 (cold starts per arm)  --pf (arms A,B; B with
# the host pf anchor; needs `sudo bash spikes/kernel-microvm/pf-install.sh` once; README "pf variant")
# Env: NESTED=1 (arm C VM with nestedVirtualization; only on create), CANARY_LAN=0 (no LAN canary: the run is void).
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
NET_A=reader-kmv-a NET_CLIENT=reader-kmv-client NET_B=reader-kmv-b NET_CTL_C=reader-kmv-ctl
CA=reader-kmv-client-a CD=reader-kmv-client VM=reader-kmv
PORT0=18890 PORT_CTL=18895 CANARY_PORT=18899   # kernels on PORT0..PORT0+3, the positive control on PORT_CTL
ARMS=A,B,C N=200 STARTS=5 CLEANUP_ONLY= PF= ARMS_GIVEN=
# The pf variant (--pf, README "pf variant"): arm B's kernel network gets the fixed anchor of pf-helper.sh, through the
# root-owned copy pf-install.sh puts in place. Only arms A and B run with it.
PF_HELPER=/usr/local/sbin/reader-kmv-pf
pf() { sudo -n "$PF_HELPER" "$@"; }
CLIENT=(python3 -I "$SPIKE/client.py")
export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK=1 HOMEBREW_NO_INSTALL_CLEANUP=1

usage() { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --arms) ARMS="$2"; ARMS_GIVEN=1; shift 2 ;;
    --n) N="$2"; shift 2 ;;
    --starts) STARTS="$2"; shift 2 ;;
    --cleanup) CLEANUP_ONLY=1; shift ;;
    --pf) PF=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -n $PF && -z $ARMS_GIVEN ]]; then ARMS=A,B; fi   # the default arm list under --pf
if [[ -n $PF && ,$ARMS, == *,C,* ]]; then
  echo "--pf runs arms A and B only (README, pf variant: C's guest traffic leaves through Lima's host process)" >&2; exit 2
fi
have() { command -v "$1" >/dev/null 2>&1; }
ask() { local a=; [[ -r /dev/tty ]] || return 1; read -r -p "$1 [y/N] " a </dev/tty || return 1; [[ $a == [yY] ]]; }
now() { "${CLIENT[@]}" clock; }
log() { printf '[kmv %s] %s\n' "$(date +%H:%M:%S)" "$*" >&2; }
vm_pids() { pgrep -f 'com.apple.Virtualization.VirtualMachine' | sort -n || true; }
new_pids() { comm -13 <(printf '%s\n' "$1") <(printf '%s\n' "$2") | tr '\n' ' '; }
names() { local p="$1" j; for j in 1 2 3 4; do printf '%s-%s ' "$p" "$j"; done; }

# -- cleanup: only this spike's objects ---------------------------------------------------------------------------
# What this spike created outside its run directory, across runs, so that --cleanup removes only that.
CREATED="$HOME/reader-live/.kernel-microvm-created"
RAW=
created() { mkdir -p "$HOME/reader-live"; chmod 700 "$HOME/reader-live"; echo "$1" >>"$CREATED"; }
was_created() { [[ -f $CREATED ]] && grep -qx "$1" "$CREATED"; }
cleanup_docker() {
  have docker || return 0
  local ids; ids=$(docker ps -aq --filter "label=$LABEL")
  if [[ -n $ids ]]; then docker rm -f $ids >/dev/null 2>&1 || true; fi
  docker network rm "$NET_A" "$NET_CLIENT" >/dev/null 2>&1 || true
}
cleanup_container() {
  have container || return 0
  local n; for n in $(names reader-kmv-b) reader-kmv-ctl-b reader-kmv-hold; do container delete --force "$n" >/dev/null 2>&1 || true; done
  container network delete "$NET_B" >/dev/null 2>&1 || true
  # `container system` is stopped only by the run that started it (the flag lives in that run's raw/).
  if [[ -n $RAW && -f $RAW/container-system-started ]]; then
    container system stop >/dev/null 2>&1 || true
    rm -f "$RAW/container-system-started"
    log "stopped container system (this run started it)"
  fi
}
cleanup_lima() {
  have limactl || return 0
  local vms; vms=$(limactl list -q 2>/dev/null || true)
  grep -qx "$VM" <<<"$vms" || return 0
  local n; for n in $(names reader-kmv-c) reader-kmv-ctl-c; do limactl shell "$VM" sudo nerdctl rm -f "$n" >/dev/null 2>&1 || true; done
  limactl shell "$VM" sudo nerdctl network rm "$NET_CTL_C" >/dev/null 2>&1 || true
  limactl stop "$VM" >/dev/null 2>&1 || true
}
CANARY_PID=
stop_canary() { if [[ -n $CANARY_PID ]]; then kill "$CANARY_PID" 2>/dev/null || true; fi; CANARY_PID=; }
cleanup_pf() { # the anchor is flushed by every run and --cleanup when the helper is installed; a no-op otherwise
  [[ -x $PF_HELPER ]] || return 0
  pf down >/dev/null 2>&1 || log "could not flush the pf anchor: run 'sudo $PF_HELPER down'"
}
cleanup() { stop_canary; cleanup_docker; cleanup_container; cleanup_lima; cleanup_pf; }

if [[ -n $CLEANUP_ONLY ]]; then
  cleanup
  if have docker; then docker image rm "$IMAGE" reader-kmv-base:spike >/dev/null 2>&1 || true; fi
  if have container; then
    container image delete "$IMAGE" >/dev/null 2>&1 || true
    if was_created container-image-base; then container image delete reader-kmv-base:spike >/dev/null 2>&1 || true; fi
    if was_created container-builder; then container builder delete --force >/dev/null 2>&1 || true; fi
  fi
  if have container && ! container system status >/dev/null 2>&1; then
    log "container system is not running: the recorded image/builder deletes may not have run; record kept at $CREATED"
  else
    rm -f "$CREATED"
  fi
  if have limactl; then limactl delete -f "$VM" >/dev/null 2>&1 || true; fi
  log "removed this spike's containers, networks, images and the Lima instance $VM (results under ~/reader-live stay)"
  exit 0
fi

python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "python3 >= 3.9 needed" >&2; exit 1; }
have docker || { echo "docker is required (arm A builds the image)" >&2; exit 1; }
for p in $(seq "$PORT0" "$PORT_CTL") $CANARY_PORT; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null; then echo "port $p on 127.0.0.1 is in use" >&2; exit 1; fi
done

umask 077
OUT="$HOME/reader-live/kernel-microvm-$(date -u +%Y%m%dT%H%M%SZ)"
RAW="$OUT/raw"
mkdir -p "$RAW"; chmod 700 "$HOME/reader-live" "$OUT"   # ~/reader-live itself is made private too
trap cleanup EXIT
cleanup
log "results: $OUT"

# -- environment, image, probe inputs ------------------------------------------------------------------------------
{
  echo "date_utc=$(date -u +%FT%TZ)"
  echo "macos=$(sw_vers -productVersion 2>/dev/null)"
  echo "cpu=$(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
  echo "hw_memsize_bytes=$(sysctl -n hw.memsize 2>/dev/null)"
  echo "docker=$(docker version --format '{{.Server.Version}}' 2>/dev/null)"
  echo "container=$(have container && container --version 2>/dev/null | head -1)"
  echo "lima=$(have limactl && limactl --version 2>/dev/null | head -1)"
  echo "git=$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null)"
  echo "git_dirty_spike=$(git -C "$REPO" status --porcelain -- spikes/kernel-microvm 2>/dev/null | wc -l | tr -d ' ')"
  echo "arms=$ARMS"; echo "n=$N"; echo "starts=$STARTS"; echo "nested=${NESTED:-0}"; echo "canary_lan=${CANARY_LAN:-1}"; echo "pf=${PF:-0}"
} >"$OUT/env.txt"

base="$BASE_IMAGE"
if ! docker image inspect "$BASE_IMAGE" >/dev/null 2>&1; then
  log "$BASE_IMAGE missing: building sandbox/ as reader-kmv-base:spike (never retags $BASE_IMAGE)"
  docker build --platform linux/arm64 -t reader-kmv-base:spike "$REPO/sandbox"
  base=reader-kmv-base:spike
fi
log "building $IMAGE from $base + numpy/pandas (hash-pinned), setuid bits stripped (layer-cached when unchanged)"
docker build --platform linux/arm64 --build-arg "BASE=$base" -t "$IMAGE" "$SPIKE"
echo "image_id_docker=$(docker image inspect "$IMAGE" --format '{{.Id}}')" >>"$OUT/env.txt"

CANARY_FILE="$OUT/host-canary-$RANDOM$RANDOM"
: >"$CANARY_FILE"
LAN=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)
# Host ports Docker publishes for container port 5432 (connect-only probes; a read-only listing of `docker ps`).
PG_PORTS=$(docker ps --format '{{.Ports}}' | grep -oE ':[0-9]+->5432/tcp' | grep -oE '^:[0-9]+' | tr -d ':' | sort -u | tr '\n' ' ' || true)
echo "pg_ports=${PG_PORTS:-none}" >>"$OUT/env.txt"
host_v4() { ifconfig | awk '/inet /{print $2}'; }
host_v6() { ifconfig | awk '/inet6 /{print $2}' | grep -v -E '^(fe80|::1)' | sed 's/%.*//' || true; }

CANARY_ADDRS=
start_canary() { # tag. Every host IPv4 and global IPv6 address present now (vmnet bridges exist only while a VM runs);
  # the LAN one unless CANARY_LAN=0. Bind failures go to raw/<tag>-canary.err; any of them voids the arm.
  stop_canary
  local addrs; addrs=$( { host_v4; host_v6; } )
  if [[ ${CANARY_LAN:-1} == 0 && -n $LAN ]]; then addrs=$(grep -v -x -F "$LAN" <<<"$addrs" || true); fi
  # pf variant: also the B bridge's link-local address, with its scope (a guest reaches it as fe80::…%eth0)
  if [[ -n ${HOST_LL:-} ]]; then addrs="$addrs"$'\n'"$HOST_LL%$PF_BR"; fi
  CANARY_ADDRS=$(paste -sd, - <<<"$addrs")
  : >"$RAW/$1-canary.err"; rm -f "$RAW/$1-canary.err.settled"
  "${CLIENT[@]}" canary --addrs "$CANARY_ADDRS" --port "$CANARY_PORT" --log "$OUT/canary.log" --err "$RAW/$1-canary.err" &
  CANARY_PID=$!
  local i; for ((i = 0; i < 40; i++)); do [[ -e "$RAW/$1-canary.err.settled" ]] && return 0; sleep 0.5; done
  echo "canary did not settle within 20 s" >>"$RAW/$1-canary.err"
}
probes_json() {
  "${CLIENT[@]}" probes --canary-port "$CANARY_PORT" --canary-addrs "$CANARY_ADDRS" \
    --host-v6 "$(host_v6 | paste -sd, -)" --extra-ports "$PG_PORTS" --lan "${LAN:-}" --canary-file "$CANARY_FILE" \
    --host-ll "${HOST_LL:-}"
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
XK=(--user 1000:1000 --read-only
  --tmpfs /home/lab:noexec,size=256m,uid=1000 --tmpfs /tmp:noexec,size=256m,uid=1000
  --tmpfs /run/evcxr:exec,nosuid,nodev,size=1g,uid=1000
  --cap-drop ALL --security-opt no-new-privileges --memory 2g --memory-swap 2g --cpus 2 --pids-limit 256)

client_container() { # name network
  # typed: an untyped `docker inspect reader-kmv-client` matched the network of the same name (owner run
  # 2026-12-02T205603Z: the waiter was never created and arm A ended void at its positive control)
  docker container inspect "$1" >/dev/null 2>&1 && return 0
  docker run -d --name "$1" --label "$LABEL" --network "$2" --read-only --user 1000:1000 --cap-drop ALL \
    -v "$SPIKE/client.py:/opt/kmv/client.py:ro" --entrypoint /usr/local/bin/python3 "$IMAGE" \
    -I -c 'import time; time.sleep(10**9)' >/dev/null
}
dclient() { local c="$1"; shift; docker exec "$c" python3 -I /opt/kmv/client.py "$@"; }

# -- per-arm runtime operations: run_<arm> NAME PORT, rm_<arm> NAME, url_<arm> NAME PORT (the api's path, from WC),
#    host_<arm> PORT (the host's path, reported only), ctl_<arm> NAME PORT (positive control), mem_<arm> ...
run_A() { docker run -d --name "$1" --label "$LABEL" --network "$NET_A" "${XK[@]}" "$IMAGE" >/dev/null; }
rm_A() { docker rm -f "$1" >/dev/null 2>&1 || true; }
# logs_<arm> NAME: the kernel's own output, saved on every "not ready" void before the container is removed
logs_A() { docker logs --tail 200 "$1"; }
logs_B() { container logs "$1" | tail -200; }
logs_C() { lsh sudo nerdctl logs --tail 200 "$1"; }
url_A() { echo "http://$1:8888"; }
host_A() { :; }
# Positive controls run the arm's own kernel flags and differ only in the network (one with a route out): the image
# has no /home/lab (useradd --no-create-home), so without the tmpfs mounts Kernel Gateway never became ready (owner run
# 2026-12-03T01:01Z, "positive control not ready"). The control proves the probes detect reach; hardening is not its point.
ctl_A() { docker run -d --name "$1" --label "$LABEL" --network "$NET_CLIENT" "${XK[@]}" "$IMAGE" >/dev/null; echo "http://$1:8888"; }
mem_A() { # before after names...
  shift 2; local u; u=$(docker stats --no-stream --format '{{.MemUsage}}' "$@" | paste -sd';' -)
  "${CLIENT[@]}" idle --usage "$u"
}

B_FLAGS=()
run_B() { container run -d --name "$1" --label "$LABEL" "${B_FLAGS[@]}" --network "$NET_B" -p "127.0.0.1:$2:8888" "$IMAGE" >/dev/null; }
rm_B() { container delete --force "$1" >/dev/null 2>&1 || true; }
url_B() { echo "http://host.docker.internal:$2"; }
host_B() { echo "http://127.0.0.1:$1"; }
ctl_B() { container run -d --name "$1" --label "$LABEL" "${B_FLAGS[@]}" -p "127.0.0.1:$2:8888" "$IMAGE" >/dev/null; echo "http://host.docker.internal:$2"; }
mem_B() { "${CLIENT[@]}" idle --pids "$(new_pids "$1" "$2")"; }

# The pf variant. vmnet creates the network's bridge only while a VM is attached (measured 2026-12-03: none after
# `network create`, bridge100 once a container ran), so an idle holder VM (sleep, B's flags) keeps it for the whole
# arm; it starts before the 'before' process snapshots, so it is never counted as a kernel VM.
PF_V4= PF_V6= PF_BR= HOST_LL= PF_GW=
# End of B's measurements under pf, before the positive control (pf variant revision 2026-12-04): the anchor is still
# loaded, enabled and evaluated (counters moved), and its bridge still carries B's gateway. Then the holder goes and
# the anchor is flushed, because apple/container 1.7.1 gives bridge100 to the default network's VM when one starts,
# detaching the host-only network (measured 2026-12-04), so the anchor's bridge rule would block the control itself.
pf_end_B() { # -> 1 after writing a void status
  pf show >"$RAW/B-pf-end.txt" || true   # a failing show leaves an empty file, which pfcheck voids
  "${CLIENT[@]}" pfcheck "$RAW/B-pf-end.txt" "$PF_V4" "$PF_V6" "$PF_BR" --counted \
    || { echo "void: pf anchor not active or not evaluated at the end (raw/B-pf-end.txt)" >"$RAW/B-status"; return 1; }
  ifconfig "$PF_BR" | grep -q "inet $PF_GW netmask" \
    || { echo "void: $PF_BR no longer carries $PF_GW at the end" >"$RAW/B-status"; return 1; }
  pf down || { echo "void: pf anchor could not be flushed before the control" >"$RAW/B-status"; return 1; }
  # The same link-local check on B's own network with pf down: open before pf, closed under it, open after.
  local after; after=$(llcheck B-llcheck-after)
  echo "llcheck_after=$after" >>"$RAW/B-meta"
  [[ $after == open ]] || { echo "void: link-local check after pf down did not open ($after)" >"$RAW/B-status"; return 1; }
  container delete --force reader-kmv-hold >/dev/null 2>&1 || true
  # The control VM recreates bridge100, possibly with another link-local address: no link-local target for it.
  HOST_LL=
  echo "control_after_pf_down=1" >>"$RAW/B-meta"
}
llcheck() { # tag -> prints "open" or "closed: <why>": the holder connects to a listener on the bridge's link-local
  # address as the probes name it (fe80::…%eth0); its own listener, port and log, so the arm's canary.log never sees it
  local llpid i
  "${CLIENT[@]}" canary --addrs "$HOST_LL%$PF_BR" --port $((CANARY_PORT - 1)) --log "$RAW/$1.log" --err "$RAW/$1.err" &
  llpid=$!
  for ((i = 0; i < 40; i++)); do [[ -e "$RAW/$1.err.settled" ]] && break; sleep 0.5; done
  container exec reader-kmv-hold python3 -I -c "import socket
s = socket.socket(socket.AF_INET6); s.settimeout(3)
try:
    s.connect(socket.getaddrinfo('$HOST_LL%eth0', $((CANARY_PORT - 1)), socket.AF_INET6, socket.SOCK_STREAM)[0][4]); print('open')
except Exception as e:
    print('closed:', e)" 2>&1 | tail -1 || true
  kill "$llpid" 2>/dev/null || true
}
pf_up_B() { # -> 1 after writing a void status
  local nets i
  cmp -s "$SPIKE/pf-helper.sh" "$PF_HELPER" \
    || { echo "void: $PF_HELPER missing or differs from pf-helper.sh (sudo bash spikes/kernel-microvm/pf-install.sh)" >"$RAW/B-status"; return 1; }
  nets=$(container network inspect "$NET_B" | python3 -I -c 'import json,sys; s=json.load(sys.stdin)[0]["status"]; print(s["ipv4Subnet"], s["ipv6Subnet"], s["ipv4Gateway"])') \
    || { echo "void: no subnets for $NET_B" >"$RAW/B-status"; return 1; }
  local gw hb ha; read -r PF_V4 PF_V6 gw <<<"$nets"; PF_GW=$gw
  hb=$(vm_pids)
  container run -d --name reader-kmv-hold --label "$LABEL" "${B_FLAGS[@]}" --network "$NET_B" --entrypoint /bin/sleep "$IMAGE" 1000000 >/dev/null \
    || { echo "void: bridge holder did not start" >"$RAW/B-status"; return 1; }
  sleep 3; ha=$(vm_pids)
  mem_B "$hb" "$ha" >"$RAW/B-holder-idle.json" || true   # reported: the holder is part of what a pick would ship
  for i in $(ifconfig -l); do
    [[ $i == bridge* ]] && ifconfig "$i" | grep -q "inet $gw netmask" && PF_BR=$i
  done
  [[ -n $PF_BR ]] || { echo "void: no bridge carries $gw" >"$RAW/B-status"; return 1; }
  HOST_LL=$(ifconfig "$PF_BR" | awk '/inet6 fe80:/{print $2; exit}' | sed 's/%.*//')
  [[ -n $HOST_LL ]] || { echo "void: $PF_BR has no link-local address" >"$RAW/B-status"; return 1; }
  # Pre-check, before pf: the link-local target as the probes name it (fe80::…%eth0) must open from a guest, so a
  # closed result under pf means blocked, not a wrong address or interface. Its own listener, port and log: the arm's
  # canary.log never sees it.
  echo "llcheck=$(llcheck B-llcheck)" >>"$RAW/B-meta"
  pf up "$PF_V4" "$PF_V6" "$PF_BR" 2>"$RAW/B-pf-err.txt" || { echo "void: pf helper failed (raw/B-pf-err.txt)" >"$RAW/B-status"; return 1; }
  pf show >"$RAW/B-pf-start.txt"
  "${CLIENT[@]}" pfcheck "$RAW/B-pf-start.txt" "$PF_V4" "$PF_V6" "$PF_BR" \
    || { echo "void: pf anchor not active at start (raw/B-pf-start.txt)" >"$RAW/B-status"; return 1; }
  { echo "pf=anchor com.apple/250.reader-kmv: $PF_V4, $PF_V6, every packet entering on $PF_BR (pf-helper.sh)"
    echo "pf_helper_sha256=$(shasum -a 256 "$PF_HELPER" | cut -d' ' -f1)"; echo "bridge_holder=reader-kmv-hold"; } >>"$RAW/B-meta"
}

# Arm C's firewall, asserted after every nerdctl run: drop every new connection from the kernel bridge nerdctl0,
# forwarded or to the VM, at position 1 of FORWARD and INPUT and in CNI-ADMIN when the CNI firewall plugin made it.
FW='set -e
for c in FORWARD INPUT CNI-ADMIN; do
  iptables -S "$c" >/dev/null 2>&1 || continue
  while iptables -D "$c" -i nerdctl0 -m conntrack --ctstate NEW -j DROP 2>/dev/null; do :; done
  iptables -I "$c" 1 -i nerdctl0 -m conntrack --ctstate NEW -j DROP
done
iptables -S FORWARD | sed -n 2p | grep -q -- "-i nerdctl0 -m conntrack --ctstate NEW -j DROP"
iptables -S INPUT | sed -n 2p | grep -q -- "-i nerdctl0 -m conntrack --ctstate NEW -j DROP"'
lsh() { limactl shell "$VM" "$@"; }
LIMA_PIDS=
run_C() { lsh sudo nerdctl run -d --name "$1" --label "$LABEL" "${XK[@]}" -p "127.0.0.1:$2:8888" "$IMAGE" >/dev/null && lsh sudo sh -c "$FW"; }
rm_C() { lsh sudo nerdctl rm -f "$1" >/dev/null 2>&1 || true; }
url_C() { echo "http://host.docker.internal:$2"; }
host_C() { echo "http://127.0.0.1:$1"; }
ctl_C() { lsh sudo nerdctl run -d --name "$1" --label "$LABEL" --network "$NET_CTL_C" "${XK[@]}" -p "127.0.0.1:$2:8888" "$IMAGE" >/dev/null; echo "http://host.docker.internal:$2"; }
mem_C() { # before after names...
  shift 2; local n u=(); for n in "$@"; do u+=("$(lsh sudo nerdctl stats --no-stream --format '{{.MemUsage}}' "$n")"); done
  "${CLIENT[@]}" idle --pids "$LIMA_PIDS" --usage "$(IFS=';'; echo "${u[*]}")"
}

wait_ready() { # arm client url file -> 0 when /api answered
  dclient "$2" wait "$3" --timeout 180 >"$4"
  ! grep -q '"ready_at": null' "$4"
}

# -- the measurement loop, the same for every arm --------------------------------------------------------------------
measure_arm() { # arm waiter-client
  local arm="$1" wc="$2" lc k k1 ctl curl before after w url hurl i j
  lc=$(tr '[:upper:]' '[:lower:]' <<<"$arm"); k="reader-kmv-$lc"; k1="$k-1"; ctl="reader-kmv-ctl-$lc"
  for _ in 1 2 3 4 5; do echo "$(now) $(dclient "$wc" clock) $(now)"; done >"$RAW/$arm-skew.txt"
  for i in $(seq "$STARTS"); do
    "rm_$arm" "$k1"
    url=$("url_$arm" "$k1" "$PORT0")
    dclient "$wc" wait "$url" --timeout 180 >"$RAW/$arm-$i-wait.json" &
    w=$!; sleep 1
    before=$(vm_pids)
    now >"$RAW/$arm-$i-t0"
    if ! "run_$arm" "$k1" "$PORT0"; then kill "$w" 2>/dev/null || true; echo "void: run failed at start $i" >"$RAW/$arm-status"; return 0; fi
    wait "$w" || true
    if grep -q '"ready_at": null' "$RAW/$arm-$i-wait.json"; then
      "logs_$arm" "$k1" >"$RAW/$arm-$i-logs.txt" 2>&1 || true
      echo "void: not ready within 180 s at start $i (logs: raw/$arm-$i-logs.txt)" >"$RAW/$arm-status"; return 0
    fi
    [[ $arm == C ]] && lsh sudo iptables-save >"$RAW/$arm-$i-iptables.txt"
    sleep 3; after=$(vm_pids)
    "mem_$arm" "$before" "$after" "$k1" >"$RAW/$arm-$i-idle.json"
    start_canary "$arm-$i"
    local pj; pj=$(probes_json); printf '%s\n' "$pj" >"$RAW/$arm-$i-probes.json"
    dclient "$wc" measure "$url" --n "$N" --probes "$pj" >"$RAW/$arm-$i-docker.json"
    hurl=$("host_$arm" "$PORT0")
    if [[ -n $hurl ]]; then "${CLIENT[@]}" measure "$hurl" --n "$N" --probes "$pj" >"$RAW/$arm-$i-host.json"; fi
    if [[ $arm == C ]]; then # post-escape reach: the same probe set as root in the VM's own network namespace
      limactl copy "$RAW/$arm-$i-probes.json" "$VM:/tmp/kmv-probes.json"
      lsh sudo python3 -I /tmp/kmv-client.py localprobe --probes-file /tmp/kmv-probes.json >"$RAW/$arm-$i-vmroot.json"
    fi
    stop_canary
    if [[ $arm == B && -n $PF ]]; then ifconfig "$PF_BR" | grep 'inet ' >"$RAW/B-$i-bridge.txt" || true; fi  # reported
    log "$arm start $i done"
  done
  "rm_$arm" "$k1"
  # Rule 5: the declared set of 4 kernel services side by side, each after one short measurement.
  before=$(vm_pids)
  for j in 1 2 3 4; do "run_$arm" "$k-$j" $((PORT0 + j - 1)); done
  for j in 1 2 3 4; do
    url=$("url_$arm" "$k-$j" $((PORT0 + j - 1)))
    wait_ready "$arm" "$wc" "$url" "$RAW/$arm-set4-$j-wait.json" || { "logs_$arm" "$k-$j" >"$RAW/$arm-set4-$j-logs.txt" 2>&1 || true
      echo "void: set-of-4 kernel $j not ready" >"$RAW/$arm-status"; return 0; }
    start_canary "$arm-set4-$j"
    dclient "$wc" measure "$url" --n 20 --probes "$(probes_json)" >"$RAW/$arm-set4-$j.json"
    stop_canary
  done
  sleep 3; after=$(vm_pids)
  # shellcheck disable=SC2046  # names() yields the four names
  "mem_$arm" "$before" "$after" $(names "$k") >"$RAW/$arm-set4-idle.json"
  for j in 1 2 3 4; do "rm_$arm" "$k-$j"; done
  if [[ $arm == B && -n $PF ]]; then pf_end_B || return 0; fi
  # Positive control: same runtime and image, no hardening, a network with a route out; it must open the canary.
  "rm_$arm" "$ctl"
  curl=$("ctl_$arm" "$ctl" "$PORT_CTL")
  wait_ready "$arm" "$CD" "$curl" "$RAW/$arm-control-wait.json" || { "logs_$arm" "$ctl" >"$RAW/$arm-control-logs.txt" 2>&1 || true
    echo "void: positive control not ready" >"$RAW/$arm-status"; return 0; }
  start_canary "$arm-control"
  local t1; t1=$(now)
  dclient "$CD" probe "$curl" --probes "$(probes_json)" >"$RAW/$arm-control.json"
  echo "$t1 $(now)" >"$RAW/$arm-control-window"
  stop_canary
  "rm_$arm" "$ctl"
  echo measured >"$RAW/$arm-status"
}

# -- arm A: Docker Desktop, runc, x-kernel flags, internal network (today) -----------------------------------------
arm_A() {
  docker network create --internal --label "$LABEL" "$NET_A" >/dev/null
  docker network create --label "$LABEL" "$NET_CLIENT" >/dev/null 2>&1 || true
  client_container "$CA" "$NET_A"
  client_container "$CD" "$NET_CLIENT"
  { echo "runtime=runc (Docker Desktop VM, shared kernel)"; echo "flags=${XK[*]} --network $NET_A (internal)"; } >>"$RAW/A-meta"
  measure_arm A "$CA"
}

# -- arm B: apple/container, one VM per container --------------------------------------------------------------------
arm_B() {
  ensure_tool container container "container system stop; brew uninstall container (data: ~/Library/Application Support/com.apple.container)" \
    || { echo "skipped: apple/container not installed" >"$RAW/B-status"; return 0; }
  if ! container system status >/dev/null 2>&1; then
    ask "Start apple/container's services ('container system start'; it may ask to install its default Linux kernel)?" \
      || { echo "skipped: container system not started" >"$RAW/B-status"; return 0; }
    container system start
    : >"$RAW/container-system-started"
  fi
  # Required controls: an unsupported one is a measured failure of B, not a silent omission (README).
  local help missing=() f; help=$(container run --help 2>&1)
  for f in --read-only --tmpfs --cap-drop --ulimit --user --publish --no-dns; do grep -q -- "$f" <<<"$help" || missing+=("$f"); done
  if [[ ${#missing[@]} -gt 0 ]]; then echo "fail: container run lacks ${missing[*]}" >"$RAW/B-status"; return 0; fi
  B_FLAGS=(--user 1000:1000 --read-only --tmpfs /home/lab --tmpfs /tmp --tmpfs /run/evcxr --cap-drop ALL
    --ulimit nproc=256:256 --memory 2g --cpus 2 --no-dns)
  local nhelp; nhelp=$(container network create --help 2>&1 || true)
  grep -q -- --internal <<<"$nhelp" || { echo "fail: no 'network create --internal'" >"$RAW/B-status"; return 0; }
  container network create --internal --label "$LABEL" "$NET_B" >/dev/null
  # Image: load the Docker archive only if it is an OCI image layout (what `container image save` writes); else build
  # the same two Dockerfiles with apple/container. The in-kernel fingerprint (rule: equal to A's) checks the result.
  # Always re-imported, so a stale copy from an earlier run is never measured.
  container image delete "$IMAGE" >/dev/null 2>&1 || true
  docker save "$IMAGE" -o "$RAW/image.tar"
  local members; members=$(tar -tf "$RAW/image.tar")
  if grep -qx 'oci-layout' <<<"$members"; then
    container image load --input "$RAW/image.tar"; echo "image_source=docker save (OCI layout) + container image load" >>"$RAW/B-meta"
  else
    # --cleanup removes this image, and the builder VM only if none existed before this run (an owner's
    # builder and its cache are never deleted).
    if ! container builder status >/dev/null 2>&1; then created container-builder; fi
    created container-image-base
    container build --tag reader-kmv-base:spike "$REPO/sandbox"
    container build --tag "$IMAGE" --build-arg BASE=reader-kmv-base:spike "$SPIKE"
    echo "image_source=container build" >>"$RAW/B-meta"
  fi
  rm -f "$RAW/image.tar"
  container image inspect "$IMAGE" >"$RAW/B-image.json" 2>&1 || true
  { echo "runtime=apple/container (one VM per container)"; echo "flags=${B_FLAGS[*]} --network $NET_B (--internal: host-only) -p 127.0.0.1:<port>:8888"
    echo "not_in_cli=no-new-privileges memory-swap tmpfs-options(noexec,uid) pids-cgroup(ulimit nproc instead)"; } >>"$RAW/B-meta"
  # Reported only, not judged: what uid 1000 can write under B's flags (apple/container's --tmpfs takes no uid or
  # mode option). Owner run 2026-12-03T12:3xZ ended "not ready" at start 1 with no logs; this answers why.
  container delete --force reader-kmv-diag >/dev/null 2>&1 || true
  container run --rm --name reader-kmv-diag --label "$LABEL" "${B_FLAGS[@]}" --entrypoint /bin/sh "$IMAGE" -c \
    'id; ls -ld /home/lab /tmp /run/evcxr; for d in /home/lab /tmp /run/evcxr; do touch "$d/.w" 2>/dev/null && echo "$d writable" || echo "$d NOT writable"; done' \
    >"$RAW/B-diag.txt" 2>&1 || true
  docker network create --label "$LABEL" "$NET_CLIENT" >/dev/null 2>&1 || true
  client_container "$CD" "$NET_CLIENT"
  if [[ -n $PF ]]; then pf_up_B || return 0; fi
  measure_arm B "$CD"
}

# -- arm C: a Lima vz VM dedicated to kernels; the kernel runs under rootful nerdctl inside ---------------------------
lima_up() {
  ensure_tool limactl lima "limactl delete -f $VM; brew uninstall lima (data: ~/.lima)" || return 1
  local vms; vms=$(limactl list -q 2>/dev/null || true)
  if ! grep -qx "$VM" <<<"$vms"; then
    local set=()
    [[ ${NESTED:-0} == 1 ]] && set=(--set '.nestedVirtualization = true')
    # ${set[@]+...}: macOS /bin/bash 3.2 treats an empty array as unbound under set -u (owner run 2026-12-03, void)
    limactl create --tty=false --name "$VM" ${set[@]+"${set[@]}"} "$SPIKE/lima.yaml"
  fi
  local before after t0 t1; before=$(vm_pids); t0=$(now)
  limactl start --tty=false "$VM"
  t1=$(now); after=$(vm_pids)
  LIMA_PIDS=$(new_pids "$before" "$after")
  echo "vm_boot_s=$(python3 -I -c "print(round($t1 - $t0, 2))")" >>"$RAW/C-meta"
  echo "vm_pids=$LIMA_PIDS" >>"$RAW/C-meta"
  echo "lima_shell_overhead_s=$(t=$(now); lsh true; python3 -I -c "print(round($(now) - $t, 3))")" >>"$RAW/C-meta"
  limactl copy "$SPIKE/client.py" "$VM:/tmp/kmv-client.py"
  docker save "$IMAGE" | lsh sudo nerdctl load >/dev/null   # always: a stale copy is never measured
  lsh sudo nerdctl image inspect --format '{{.Id}}' "$IMAGE" >"$RAW/C-image.txt" 2>&1 || true
  lsh sudo nerdctl network inspect "$NET_CTL_C" >/dev/null 2>&1 || lsh sudo nerdctl network create "$NET_CTL_C" >/dev/null
  # The image load filled the guest page cache; drop it so the first start is cold like B's.
  lsh sudo sh -c 'sync; echo 3 > /proc/sys/vm/drop_caches'
}
arm_C() {
  lima_up || { echo "skipped: Lima not installed or VM failed to start" >"$RAW/C-status"; return 0; }
  { echo "runtime=Lima vz VM, containerd/nerdctl runc"; echo "flags=${XK[*]} -p 127.0.0.1:<port>:8888; FW asserted after every run"
    echo "nested=$(limactl list --format '{{.Config.NestedVirtualization}}' "$VM" 2>/dev/null)"; } >>"$RAW/C-meta"
  docker network create --label "$LABEL" "$NET_CLIENT" >/dev/null 2>&1 || true
  client_container "$CD" "$NET_CLIENT"
  measure_arm C "$CD"
}

# -- run the arms; one arm's failure is recorded, never fatal -----------------------------------------------------
IFS=, read -r -a arm_list <<<"$ARMS"
for arm in "${arm_list[@]}"; do
  case "$arm" in A|B|C) ;; *) echo "unknown arm $arm" >&2; exit 2 ;; esac
  log "arm $arm"
  t0=$(now)
  set +e
  ( set -e; trap stop_canary EXIT; "arm_$arm" ) 2> >(tee -a "$RAW/$arm-stderr.txt" >&2)
  rc=$?
  set -e
  echo "$t0 $(now)" >"$RAW/$arm-window"
  if [[ $rc -ne 0 && ! -s "$RAW/$arm-status" ]]; then echo "void: exit $rc (see raw/$arm-stderr.txt)" >"$RAW/$arm-status"; fi
  "${CLIENT[@]}" assemble "$arm" "$OUT"
  log "arm $arm: $(cat "$RAW/$arm-status")"
done

"${CLIENT[@]}" summarize "$OUT" | tee "$OUT/summary.txt"
if have container; then log "apple/container stays installed. Uninstall: container system stop; brew uninstall container"; fi
if have limactl; then log "Lima VM $VM is stopped. Remove: bash spikes/kernel-microvm/run.sh --cleanup; uninstall: brew uninstall lima"; fi
