#!/bin/bash
# One-time owner step for the kernel runtime B (ADR-0042 Egress; OPS-CLI FR-CLI-27). Asks for the sudo password once:
#   sudo bash deploy/host/kernel-pf-install.sh              install the helper and its sudoers rule
#   sudo bash deploy/host/kernel-pf-install.sh --uninstall  flush both anchors, remove both files
# Installs deploy/host/reader-kernel-pf.sh as /usr/local/sbin/reader-kernel-pf (root:wheel 0755) and
# /etc/sudoers.d/reader-kernel-pf (0440, validated by `visudo -cf` first), which lets the invoking user run exactly
# that file as root without a password. The helper's rules are fixed in it; callers can only load them for validated
# kernel networks into com.apple/250.reader-kernels (stack) or com.apple/251.reader-kernels-test (test).
# A path-based sudoers rule under a user-writable directory is a root escalation, so the script refuses unless
# /usr/local, /usr/local/sbin and /etc/sudoers.d are owned by root and not group- or other-writable.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "run with sudo: sudo bash $0" >&2; exit 1; }
USER_NAME="${SUDO_USER:-}"
[[ -n $USER_NAME && $USER_NAME != root ]] || { echo "run through sudo from your own account" >&2; exit 1; }
DEST=/usr/local/sbin/reader-kernel-pf
RULE=/etc/sudoers.d/reader-kernel-pf
SRC="$(cd "$(dirname "$0")" && pwd)/reader-kernel-pf.sh"

if [[ ${1:-} == --uninstall ]]; then
  if [[ -x $DEST ]]; then
    "$DEST" down stack || true
    "$DEST" down test || true
  fi
  rm -f "$DEST" "$RULE"
  echo "removed $DEST and $RULE"
  exit 0
fi
[[ $# -eq 0 ]] || { echo "usage: sudo bash $0 [--uninstall]" >&2; exit 1; }

safe_dir() { # <dir>: exists, owned by uid 0, not group- or other-writable
  local owner mode
  [[ -d $1 && ! -L $1 ]] || return 1
  owner=$(stat -f %u "$1") mode=$(stat -f %Lp "$1")
  [[ $owner == 0 ]] && (( (8#$mode & 8#022) == 0 ))
}

for dir in /usr/local /etc/sudoers.d; do
  safe_dir "$dir" || { echo "$dir must be owned by root and not group- or other-writable; nothing installed" >&2; exit 1; }
done
# /usr/local/sbin is created only when absent (under the checked /usr/local); an existing one is checked, never re-owned.
[[ -e /usr/local/sbin ]] || install -d -o root -g wheel -m 755 /usr/local/sbin
safe_dir /usr/local/sbin \
  || { echo "/usr/local/sbin must be owned by root and not group- or other-writable; nothing installed" >&2; exit 1; }

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
printf '%s ALL=(root) NOPASSWD: %s\n' "$USER_NAME" "$DEST" >"$tmp"
visudo -cf "$tmp" >/dev/null || { echo "the sudoers line did not validate; nothing installed" >&2; exit 1; }
install -o root -g wheel -m 755 "$SRC" "$DEST"
install -o root -g wheel -m 440 "$tmp" "$RULE"
echo "installed $DEST, sha256 $(shasum -a 256 "$DEST" | cut -d' ' -f1)"
if sudo -u "$USER_NAME" sudo -n "$DEST" show stack >/dev/null; then
  echo "ok: $USER_NAME can run $DEST without a password"
else
  echo "installed, but '$USER_NAME' cannot run 'sudo -n $DEST show stack' (check that /etc/sudoers includes /etc/sudoers.d)" >&2
  exit 1
fi
