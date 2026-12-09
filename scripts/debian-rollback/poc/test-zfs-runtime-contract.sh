#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's poc/*.sh glob is the gate.
# This offline lane cannot mount ZFS, chroot a target, or install EFI; source text is the available witness that the
# installer and ISO entry point match the merged dr-state runtime's path and dataset contract.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALLER=$HERE/install-zfs.sh
AUTOINSTALL=$HERE/../iso/dr-zfs-autoinstall.sh
BUILDER=$HERE/../iso/build-zfs-iso.sh
HOOK=$HERE/../iso/zfs-config-hook.sh
RUNTIME=$HERE/../files/usr/local/lib/dr-state/dr_state
STORAGE=$RUNTIME/storage/zfs.py
PATHS=$RUNTIME/paths.py
CORE=$RUNTIME/core.py
ZBM=$RUNTIME/boot/zbm.py

fail() { echo "FAIL zfs runtime contract: $*" >&2; exit 1; }

# Read the runtime's path, pool, root dataset, and control-source requirements, then require the installer to build those.
grep -Fq '"/usr/local/share/debian-rollback/"' "$PATHS" \
  || fail "runtime no longer names the ZBM source directory"
grep -Fq '"zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI"' "$PATHS" \
  || fail "runtime no longer names the pinned ZBM source file"
grep -Fq 'source = self.paths.zbm_efi_source' "$ZBM" \
  || fail "ZbmBoot no longer reads its EFI source from Paths.zbm_efi_source"
# shellcheck disable=SC2016  # These grep patterns are installer source, not shell expansions.
grep -Fq 'ZBM_SOURCE_PATH=/usr/local/share/debian-rollback/zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI' "$INSTALLER" \
  || fail "installer source path differs from the runtime's versioned EFI path"
# shellcheck disable=SC2016  # These grep patterns are installer source, not shell expansions.
grep -Fq 'install -D -m 0444 "$ZBM_EFI" "$T$ZBM_SOURCE_PATH"' "$INSTALLER" \
  || fail "installer does not install its verified EFI at the runtime source path"

grep -Fq 'POOL = "rpool"' "$STORAGE" || fail "runtime pool is no longer rpool"
grep -Fq 'ROOT_DATASET = f"{POOL}/ROOT"' "$STORAGE" || fail "runtime root dataset is no longer rpool/ROOT"
grep -Fq 'source != f"{ZFS_POOL}/DR-META"' "$CORE" \
  || fail "runtime control check no longer requires source rpool/DR-META"
grep -Fq 'POOL=rpool T=/mnt/drzfs-target' "$INSTALLER" || fail "installer pool differs from the runtime pool"
# shellcheck disable=SC2016  # These grep patterns are installer source, not shell expansions.
grep -Fq 'run zfs create -o mountpoint=none -o canmount=off "$POOL/ROOT"' "$INSTALLER" \
  || fail "installer does not create rpool/ROOT"
# shellcheck disable=SC2016  # These grep patterns are installer source, not shell expansions.
grep -Fq 'run zfs create -o mountpoint=/var/lib/debian-rollback "$POOL/DR-META"' "$INSTALLER" \
  || fail "installer does not create rpool/DR-META at the runtime control path"
grep -Fq 'run zfs mount -a' "$INSTALLER" || fail "installer does not mount DR-META before dr-state writes"

# A property set on this BE's zfs-create command is local. ZBM requires local/received noauto and a local/received
# non-empty commandline without root=, so the text below checks the values the installer supplies against those rules.
grep -Fq 'run zfs create -o mountpoint=/ -o canmount=noauto' "$INSTALLER" \
  || fail "initial BE is not created with local mountpoint=/ and canmount=noauto"
commandline_line=$(grep -F 'org.zfsbootmenu:commandline=' "$INSTALLER") \
  || fail "initial BE has no ZFSBootMenu commandline property"
case "$commandline_line" in *root=*) fail "initial BE commandline includes root=" ;; esac
grep -Fq 'canmount_source not in _LOCAL_SOURCES' "$ZBM" \
  || fail "runtime no longer checks the source of canmount"
grep -Fq 'commandline_source not in _LOCAL_SOURCES' "$ZBM" \
  || fail "runtime no longer checks the source of the ZBM commandline"
grep -Fq 'argument.startswith("root=")' "$ZBM" \
  || fail "runtime no longer rejects root= in the ZBM commandline"

# The runtime parses the compact timestamp then formats the canonical state name with a separated UTC time and Z.
grep -Fq 'datetime.strptime(stamp, "%Y%m%d%H%M%S")' "$CORE" \
  || fail "initialize-state no longer accepts the compact UTC timestamp"
grep -Fq 'expected = ids.make(1, created, "install")' "$CORE" \
  || fail "initialize-state no longer derives the canonical initial state name"
# shellcheck disable=SC2016  # This grep pattern is installer source, not a shell command substitution.
grep -Fq 'STATE_TIMESTAMP=$(date -u +%Y%m%d%H%M%S)' "$INSTALLER" \
  || fail "installer timestamp argument is not compact UTC"
grep -Fq "STATE_ID=\$(printf '@os-000001-%s-%sZ-install' \\" "$INSTALLER" \
  || fail "installer state name does not use the runtime's canonical UTC ID form"
# shellcheck disable=SC2016  # This grep pattern is installer source, not parameter expansion.
grep -Fq '"${STATE_TIMESTAMP:0:8}" "${STATE_TIMESTAMP:8:6}")' "$INSTALLER" \
  || fail "installer does not split the compact timestamp into the canonical state name"

install_line=$(grep -nF 'chroot_run /usr/local/sbin/dr-state install-zfsbootmenu' "$INSTALLER" | cut -d: -f1)
# shellcheck disable=SC2016  # These grep patterns are installer source, not shell expansions.
initialize_line=$(grep -nF 'chroot_run /usr/local/sbin/dr-state initialize-state "$STATE_ID" "$STATE_TIMESTAMP"' "$INSTALLER" | cut -d: -f1)
# shellcheck disable=SC2016  # These grep patterns are installer source, not shell expansions.
menu_line=$(grep -nF 'chroot_run /usr/local/sbin/dr-state gen-menu --default "$STATE_ID"' "$INSTALLER" | cut -d: -f1)
[ -n "$install_line" ] && [ -n "$initialize_line" ] && [ -n "$menu_line" ] \
  && [ "$install_line" -lt "$initialize_line" ] && [ "$initialize_line" -lt "$menu_line" ] \
  || fail "installer must call install-zfsbootmenu, initialize-state, then gen-menu --default"
if grep -Fq 'dr-zfs-state' "$INSTALLER"; then fail "installer still references the dropped state manager"; fi

# The separate artifact fixes ZFS in the marker; its entry point checks that marker and the Live hook only starts it in auto mode.
grep -Fq "grep -qw 'dr.mode=auto' /proc/cmdline || exit 0" "$AUTOINSTALL" \
  || fail "ZFS entry point does not gate on dr.mode=auto"
# shellcheck disable=SC2016  # This grep pattern is entry-point source, not parameter expansion.
grep -Fq 'filesystem_marker "$HERE/target-filesystem"' "$AUTOINSTALL" \
  || fail "ZFS entry point does not validate the artifact's filesystem marker"
if grep -Fq 'FILESYSTEM=' "$AUTOINSTALL"; then fail "ZFS entry point reads a FILESYSTEM config key"; fi
grep -Fq "printf 'zfs\\n' >\"\$STAGE/dr/target-filesystem\"" "$BUILDER" \
  || fail "builder does not fix the artifact target filesystem to zfs"
grep -Fq "grep -qw 'dr.mode=auto' /proc/cmdline || exit 0" "$HOOK" \
  || fail "Live hook does not gate on dr.mode=auto"
grep -Fq 'TimeoutStartSec=infinity' "$HOOK" || fail "Live service does not allow the long ZFS install to finish"

echo "test-zfs-runtime-contract: OK"
