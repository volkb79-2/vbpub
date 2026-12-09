#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's poc/*.sh glob is the gate.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALLER=$HERE/install-zfs.sh
fail() { echo "FAIL: $*" >&2; exit 1; }

debootstrap_include=$(grep -F -- '--include=' "$INSTALLER")
[[ "$debootstrap_include" != *linux-image-amd64* ]] \
  || fail "debootstrap must not leave an older kernel before target APT is refreshed"
[[ "$debootstrap_include" != *linux-headers-amd64* ]] \
  || fail "debootstrap must not install headers for a kernel outside the refreshed target package set"

update_line=$(grep -nF "chroot \"\$T\" apt-get update -qq" "$INSTALLER" | cut -d: -f1)
kernel_install_line=$(grep -nF 'linux-image-amd64 linux-headers-amd64 dkms zfs-dkms zfsutils-linux zfs-initramfs dosfstools' "$INSTALLER" | cut -d: -f1)
[[ -n "$update_line" && -n "$kernel_install_line" && "$update_line" -lt "$kernel_install_line" ]] \
  || fail "install the target kernel, matching headers, and ZFS packages together after refreshing target APT"

echo "test-zfs-kernel-install-order: OK"
