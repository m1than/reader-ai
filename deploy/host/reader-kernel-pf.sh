#!/bin/bash
# reader-kernel-pf: the only privileged step of the kernel runtime B (ADR-0042 Egress; OPS-CLI FR-CLI-27).
# Installed root-owned as /usr/local/sbin/reader-kernel-pf by deploy/host/kernel-pf-install.sh, which lets the
# owner's user run it through `sudo -n` without a password. The rules are fixed here; callers pass only each kernel
# network's subnets and its bridge, which are validated (the spike's helper, spikes/kernel-microvm/pf-helper.sh,
# generalised to several entries and two anchors).
#   reader-kernel-pf apply <stack|test> [<ipv4 /24>,<ULA /64>,<bridgeN>]...   0 to 8 entries, one atomic load
#   reader-kernel-pf down <stack|test>                                         flush; release this anchor's reference
#   reader-kernel-pf show <stack|test>                                         fixed lines (below)
# Both anchors sit under the `anchor "com.apple/*"` that macOS's main ruleset already evaluates; this helper
# never edits /etc/pf.conf.
# `show` prints, in this order: `Status: <Enabled|Disabled>`, `main-anchor: <present|absent>` (whether the main
# ruleset holds anchor "com.apple/*"), then one `rule: <rule>` line per rule of the anchor, as pfctl prints it.
# Exit 2: invalid arguments (nothing changed); every check runs before any pf call, the syntax checks before any
# system call at all.
set -euo pipefail
umask 077
PATH=/usr/bin:/bin:/usr/sbin:/sbin
MAX_ENTRIES=8

die() { echo "reader-kernel-pf: $*" >&2; exit 2; }
usage() { die "usage: apply <stack|test> [<ipv4 /24>,<ULA /64>,<bridgeN>]... | down <stack|test> | show <stack|test>"; }
octet='(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'

anchor_of() {
  case "$1" in
    stack) echo "com.apple/250.reader-kernels" ;;
    test) echo "com.apple/251.reader-kernels-test" ;;
    *) die "unknown anchor '$1': stack or test" ;;
  esac
}

cmd="${1:-}"
case "$cmd" in
  apply) [[ $# -ge 2 ]] || usage ;;
  down | show) [[ $# -eq 2 ]] || usage ;;
  *) usage ;;
esac
ANCHOR=$(anchor_of "$2")
TOKEN="/var/run/reader-kernel-pf.$2.token"

if [[ $cmd == apply ]]; then
  shift 2
  [[ $# -le $MAX_ENTRIES ]] || die "at most $MAX_ENTRIES entries, got $#"
  v4s=() v6s=() brs=()
  # Syntax and distinctness first, with no system call: exactly a private IPv4 /24, a ULA /64 and a vmnet bridge
  # name per entry, so the rules can never cover the LAN or another interface's network.
  for entry in "$@"; do
    IFS=, read -r v4 v6 br extra <<<"$entry"
    [[ -n ${br:-} && -z ${extra:-} && $entry == "$v4,$v6,$br" ]] || die "an entry is <ipv4 /24>,<ULA /64>,<bridgeN>"
    [[ $v4 =~ ^(192\.168|10\.$octet|172\.(1[6-9]|2[0-9]|3[01]))\.$octet\.0/24$ ]] || die "not a private ipv4 /24: $v4"
    [[ $v6 =~ ^f[cd][0-9a-f]{2}(:[0-9a-f]{1,4}){3}::/64$ ]] || die "not a ULA /64: $v6"
    [[ $br =~ ^bridge[0-9]{1,3}$ ]] || die "not a bridge interface name: $br"
    for seen in "${v4s[@]+"${v4s[@]}"}"; do [[ $seen != "$v4" ]] || die "duplicate /24: $v4"; done
    for seen in "${brs[@]+"${brs[@]}"}"; do [[ $seen != "$br" ]] || die "duplicate bridge: $br"; done
    v4s+=("$v4") v6s+=("$v6") brs+=("$br")
  done
  # Then, per entry, as the spike's helper: the bridge carries the /24's .1, and no other interface has an address
  # in the /24.
  rules=""
  for i in "${!v4s[@]}"; do
    v4="${v4s[$i]}" v6="${v6s[$i]}" br="${brs[$i]}"
    gw="${v4%.0/24}.1"
    ifconfig "$br" 2>/dev/null | grep -q "inet $gw netmask 0xffffff00 " || die "$br does not carry $gw/24"
    for itf in $(ifconfig -l); do
      [[ $itf == "$br" ]] && continue
      if ifconfig "$itf" 2>/dev/null | grep -q "inet ${v4%.0/24}\."; then die "$itf also has an address in $v4"; fi
    done
    # Host-initiated IPv4 connections into the kernel network (the published kernel ports) keep state, so their
    # replies pass. Every other packet from the kernel network that enters the host is dropped, whatever its
    # destination: its IPv4 and ULA sources on any interface but loopback, and every packet entering on its bridge
    # (any source and family: link-local, 0.0.0.0, spoofed by guest root). Traffic between kernel networks enters
    # on the sender's bridge and is dropped by the sender's entry.
    rules+="pass out quick inet from any to $v4 keep state
block drop in quick on ! lo0 inet from $v4 to any
block drop in quick on ! lo0 inet6 from $v6 to any
block drop in quick on $br all
"
  done
  # One load replaces the anchor's whole ruleset atomically; on failure the previous rules stay.
  printf '%s' "$rules" | pfctl -q -a "$ANCHOR" -f - || die "pfctl refused the ruleset"
  if [[ ${#v4s[@]} -gt 0 ]]; then
    # Our own enable reference, so another holder releasing its reference cannot turn pf off. A kept token made
    # stale by a forced disable (`pfctl -d`) is replaced; the old one stays unreleased in pf's table, which is
    # harmless: a reference only keeps pf enabled.
    status=$(pfctl -s info 2>/dev/null | awk '/^Status:/ {print $2; exit}')
    if [[ ! -s $TOKEN || $status != Enabled ]]; then
      tok=$(pfctl -E 2>&1 | sed -n 's/^Token : //p' || true)
      [[ $tok =~ ^[0-9]+$ ]] || die "pfctl -E returned no token"
      echo "$tok" >"$TOKEN"
    fi
  fi
elif [[ $cmd == down ]]; then
  pfctl -q -a "$ANCHOR" -F all 2>/dev/null || true
  if [[ -s $TOKEN ]]; then pfctl -X "$(cat "$TOKEN")" >/dev/null 2>&1 || true; fi
  rm -f "$TOKEN"
else
  status=$(pfctl -s info 2>/dev/null | awk '/^Status:/ {print $2; exit}')
  echo "Status: ${status:-Unknown}"
  main=$(pfctl -s rules 2>/dev/null || true)   # captured first: an early grep exit must not SIGPIPE pfctl
  if grep -qF 'anchor "com.apple/*"' <<<"$main"; then
    echo "main-anchor: present"
  else
    echo "main-anchor: absent"
  fi
  pfctl -a "$ANCHOR" -s rules 2>/dev/null | sed 's/^/rule: /' || true
fi
