#!/bin/bash
# One-time owner step for the kernel-microvm pf variant (asks for the sudo password once):
#   sudo bash spikes/kernel-microvm/pf-install.sh              install the helper and its sudoers rule
#   sudo bash spikes/kernel-microvm/pf-install.sh --uninstall  flush the anchor, remove both
# Installs pf-helper.sh as /usr/local/sbin/reader-kmv-pf (root:wheel 0755) and /etc/sudoers.d/reader-kmv-pf, which
# lets the invoking user run exactly that file as root without a password. The helper's rules are fixed in it; the
# caller can only load them, for one validated kernel network, into the anchor com.apple/250.reader-kmv.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "run with sudo: sudo bash $0" >&2; exit 1; }
USER_NAME="${SUDO_USER:-}"
[[ -n $USER_NAME && $USER_NAME != root ]] || { echo "run through sudo from your own account" >&2; exit 1; }
DEST=/usr/local/sbin/reader-kmv-pf
RULE=/etc/sudoers.d/reader-kmv-pf
SRC="$(cd "$(dirname "$0")" && pwd)/pf-helper.sh"

if [[ ${1:-} == --uninstall ]]; then
  if [[ -x $DEST ]]; then "$DEST" down || true; fi
  rm -f "$DEST" "$RULE"
  rmdir /usr/local/sbin 2>/dev/null || true   # only if empty
  echo "removed $DEST and $RULE"
  exit 0
fi

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
printf '%s ALL=(root) NOPASSWD: %s\n' "$USER_NAME" "$DEST" >"$tmp"
visudo -cf "$tmp" >/dev/null || { echo "the sudoers line did not validate; nothing installed" >&2; exit 1; }
install -d -o root -g wheel -m 755 /usr/local/sbin
install -o root -g wheel -m 755 "$SRC" "$DEST"
install -o root -g wheel -m 440 "$tmp" "$RULE"
echo "installed $DEST, sha256 $(shasum -a 256 "$DEST" | cut -d' ' -f1)"
if sudo -u "$USER_NAME" sudo -n "$DEST" show >/dev/null; then
  echo "ok: $USER_NAME can run $DEST without a password"
else
  echo "installed, but '$USER_NAME' cannot run 'sudo -n $DEST show' (check /etc/sudoers includes /etc/sudoers.d)" >&2
  exit 1
fi
