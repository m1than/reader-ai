#!/bin/bash
# reader-kmv-pf: the only privileged step of the kernel-microvm pf variant. Installed root-owned as
# /usr/local/sbin/reader-kmv-pf by pf-install.sh, which lets the owner's user run it through sudo without a password.
# The rules are fixed here; callers pass only the kernel network's subnets and its bridge, which are validated.
#   reader-kmv-pf up <ipv4 /24> <ULA /64> <bridgeN>   load the anchor; take an enable reference on pf (pfctl -E)
#   reader-kmv-pf down                                flush the anchor; release the reference `up` took
#   reader-kmv-pf show                                pf status line and the anchor's rules with their counters
# The anchor com.apple/250.reader-kmv sits under the `anchor "com.apple/*"` that macOS's /etc/pf.conf already
# evaluates, so /etc/pf.conf is never edited.
set -euo pipefail
umask 077
PATH=/usr/bin:/bin:/usr/sbin:/sbin
ANCHOR=com.apple/250.reader-kmv
TOKEN=/var/run/reader-kmv-pf.token

die() { echo "reader-kmv-pf: $*" >&2; exit 2; }
octet='(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'

case "${1:-}" in
  up)
    [[ $# -eq 4 ]] || die "usage: up <ipv4 /24> <ULA /64> <bridgeN>"
    v4="$2" v6="$3" br="$4"
    # Exactly a private IPv4 /24 and a ULA /64, on a vmnet bridge that carries the /24's .1: the rules can never cover
    # more than the one kernel network, and never the LAN or another interface's network.
    [[ $v4 =~ ^(192\.168|10\.$octet|172\.(1[6-9]|2[0-9]|3[01]))\.$octet\.0/24$ ]] || die "not a private ipv4 /24: $v4"
    [[ $v6 =~ ^f[cd][0-9a-f]{2}(:[0-9a-f]{1,4}){3}::/64$ ]] || die "not a ULA /64: $v6"
    [[ $br =~ ^bridge[0-9]{1,3}$ ]] || die "not a bridge interface name: $br"
    gw="${v4%.0/24}.1"
    ifconfig "$br" 2>/dev/null | grep -q "inet $gw netmask 0xffffff00 " || die "$br does not carry $gw/24"
    for i in $(ifconfig -l); do
      [[ $i == "$br" ]] && continue
      if ifconfig "$i" 2>/dev/null | grep -q "inet ${v4%.0/24}\."; then die "$i also has an address in $v4"; fi
    done
    # Host-initiated IPv4 connections into the kernel network (the published kernel ports: apple/container's host-side
    # TCP forwarder) keep state, so their replies pass. Every other packet from the kernel network that enters the host
    # is dropped, whatever its destination: the network's IPv4 and ULA sources on any interface but loopback, and every
    # packet entering on the network's bridge, any source and family (link-local, 0.0.0.0, spoofed by guest root).
    pfctl -q -a "$ANCHOR" -f - <<EOF
pass out quick inet from any to $v4 keep state
block drop in quick on ! lo0 inet from $v4 to any
block drop in quick on ! lo0 inet6 from $v6 to any
block drop in quick on $br all
EOF
    # Always our own enable reference, so another holder releasing its reference cannot turn pf off mid-run.
    if [[ ! -s $TOKEN ]]; then
      tok=$(pfctl -E 2>&1 | sed -n 's/^Token : //p' || true)
      [[ $tok =~ ^[0-9]+$ ]] || { pfctl -q -a "$ANCHOR" -F all 2>/dev/null || true; die "pfctl -E returned no token"; }
      echo "$tok" >"$TOKEN"
    fi
    ;;
  down)
    [[ $# -eq 1 ]] || die "usage: down"
    pfctl -q -a "$ANCHOR" -F all 2>/dev/null || true
    if [[ -s $TOKEN ]]; then pfctl -X "$(cat "$TOKEN")" >/dev/null 2>&1 || true; fi
    rm -f "$TOKEN"
    ;;
  show)
    [[ $# -eq 1 ]] || die "usage: show"
    pfctl -s info 2>/dev/null | grep '^Status' || true
    pfctl -a "$ANCHOR" -v -s rules 2>/dev/null || true
    ;;
  *) die "usage: up <ipv4 /24> <ULA /64> <bridgeN> | down | show" ;;
esac
