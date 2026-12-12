#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's poc/*.sh glob is the gate.
# Install Debian 13 on one ZFS root dataset with ZFSBootMenu on the ESP.
# This destructive installer is intended for the disposable PoC guest.
set -euo pipefail

DEVICE='' YES=0 DRY=0 REINSTALL=no
SUITE=trixie MIRROR=http://deb.debian.org/debian SECURITY_MIRROR=http://deb.debian.org/debian-security
HOSTNAME_=drzfs ROOTPW='' ROOTPW_HASH='' ROOTPW_FILE='' ROOTPW_HASH_FILE='' ZBM_EFI='' ZBM_MANIFEST=''
NETWORK_INTERFACE=''
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
POOL=rpool T=/mnt/drzfs-target
ZBM_SOURCE_PATH=/usr/local/share/debian-rollback/zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI

die() { echo "install-zfs: $*" >&2; exit 1; }
run() { echo "+ $*" >&2; [ "$DRY" = 1 ] || "$@"; }
# shellcheck source=poc/zfs-root-mountpoint.sh
. "$HERE/zfs-root-mountpoint.sh"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --device) DEVICE=${2:?}; shift 2 ;;
    --yes) YES=1; shift ;;
    --reinstall) REINSTALL=${2:?}; shift 2 ;;
    --suite) SUITE=${2:?}; shift 2 ;;
    --mirror) MIRROR=${2:?}; shift 2 ;;
    --security-mirror) SECURITY_MIRROR=${2:?}; shift 2 ;;
    --hostname) HOSTNAME_=${2:?}; shift 2 ;;
    --network-interface) NETWORK_INTERFACE=${2:?}; shift 2 ;;
    --root-password-file) ROOTPW_FILE=${2:?}; shift 2 ;;
    --root-password-hash-file) ROOTPW_HASH_FILE=${2:?}; shift 2 ;;
    --root-password) die "refusing a password in process arguments; use --root-password-file" ;;
    --root-password-hash) die "refusing a password hash in process arguments; use --root-password-hash-file" ;;
    --zbm-efi) ZBM_EFI=${2:?}; shift 2 ;;
    --zbm-manifest) ZBM_MANIFEST=${2:?}; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done

read_secret_file() {
  local path=$1 destination=$2 owner mode
  local -a lines=()
  [ -f "$path" ] && [ ! -L "$path" ] && [ -r "$path" ] \
    || die "credential file must be a readable regular file: $path"
  owner=$(stat -c %u -- "$path") || die "cannot inspect credential file owner: $path"
  [ "$owner" = "$(id -u)" ] || die "credential file must be owned by the installer user: $path"
  mode=$(stat -c %a -- "$path") || die "cannot inspect credential file permissions: $path"
  [ "$mode" = 600 ] || die "credential file must have mode 0600: $path"
  mapfile -t lines < "$path"
  [ "${#lines[@]}" -eq 1 ] && [ -n "${lines[0]}" ] \
    || die "credential file must contain exactly one non-empty line: $path"
  printf -v "$destination" '%s' "${lines[0]}"
}

[ -z "$ROOTPW_FILE" ] || [ -z "$ROOTPW_HASH_FILE" ] \
  || die "use either --root-password-file or --root-password-hash-file, not both"
if [ -n "$ROOTPW_FILE" ]; then read_secret_file "$ROOTPW_FILE" ROOTPW; fi
if [ -n "$ROOTPW_HASH_FILE" ]; then read_secret_file "$ROOTPW_HASH_FILE" ROOTPW_HASH; fi
[ -n "$ROOTPW" ] || [ -n "$ROOTPW_HASH" ] \
  || die "--root-password-file or --root-password-hash-file is required"

[ -n "$DEVICE" ] || die "--device is required"
[ -n "$NETWORK_INTERFACE" ] || die "--network-interface is required"
[[ "$NETWORK_INTERFACE" =~ ^[A-Za-z0-9][A-Za-z0-9_.:-]{0,14}$ ]] \
  || die "invalid --network-interface name"
[ "$YES" = 1 ] || die "refusing to partition $DEVICE without --yes"
[ "$REINSTALL" = yes ] || [ "$REINSTALL" = no ] || die "--reinstall must be yes or no"
[ "$SUITE" = trixie ] || die "this ZFS PoC supports only the Debian 13 trixie suite"
[[ "$HOSTNAME_" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]{0,62}$ ]] || die "invalid hostname"
[ -n "$ZBM_EFI" ] && [ -s "$ZBM_EFI" ] || die "--zbm-efi must name the verified EFI asset"
[ -n "$ZBM_MANIFEST" ] && [ -r "$ZBM_MANIFEST" ] || die "--zbm-manifest must name the verified artifact manifest"
[ -x "$HERE/zfs-network-config.sh" ] || die "zfs-network-config.sh is missing or not executable"
if [ -d "$HERE/files" ]; then
  FILES_PAYLOAD=$HERE/files
elif [ -d "$HERE/../files" ]; then
  FILES_PAYLOAD=$HERE/../files
else
  die "the files/ payload is missing next to the installer or its parent directory"
fi

EXPECTED_EFI_SHA256=9910458dfe7fc2895214922e22b6ae2513cd0f5a43d4d3c5526eee26e69a2198
EXPECTED_SIGNER=971D2693A47CA0E203E1C5DA312485BE75E3D7AC
grep -Fxq "ZBM_ASSET_SHA256=$EXPECTED_EFI_SHA256" "$ZBM_MANIFEST" || die "ZBM manifest does not pin the expected EFI hash"
grep -Fxq "ZBM_SIGNER_FINGERPRINT=$EXPECTED_SIGNER" "$ZBM_MANIFEST" || die "ZBM manifest signer fingerprint is not pinned"
actual_efi_sha=$(sha256sum "$ZBM_EFI" | awk '{print $1}')
[ "$actual_efi_sha" = "$EXPECTED_EFI_SHA256" ] || die "ZBM EFI SHA-256 mismatch"
command -v zpool >/dev/null 2>&1 || die "ZFS is not installed in the Live system"
command -v modprobe >/dev/null 2>&1 || die "modprobe is unavailable"
modprobe -n zfs >/dev/null 2>&1 || die "the ZFS module is not available for the running Live kernel"
for utility in sgdisk partprobe mkfs.vfat debootstrap chroot; do
  command -v "$utility" >/dev/null 2>&1 || die "required Live command is unavailable: $utility"
done
[ "$DRY" = 1 ] || modprobe zfs || die "the ZFS module could not be loaded in the Live kernel"

probe_zfs_signature() {
  local device=$1 output rc
  output=$(wipefs --no-act --noheadings --output TYPE "$device" 2>&1) || die "wipefs probe failed on $device: $output"
  if grep -Eiq '(^|[[:space:]])zfs_member($|[[:space:]])' <<<"$output"; then
    [ "$REINSTALL" = yes ] || die "$device contains a ZFS member signature; set REINSTALL=yes only after reviewing that pool"
  fi
  output=$(blkid -p -s TYPE -o value "$device" 2>&1) && rc=0 || rc=$?
  case "$rc" in
    0) [ "$output" != zfs_member ] || [ "$REINSTALL" = yes ] \
         || die "$device contains a ZFS member signature; set REINSTALL=yes only after reviewing that pool" ;;
    2) : ;; # blkid's documented "no recognizable signature" result
    *) die "blkid could not establish whether $device contains a ZFS signature (rc=$rc): $output" ;;
  esac
}

if [ "$DRY" != 1 ]; then
  [ -b "$DEVICE" ] || die "$DEVICE is not a block device"
  DEVICE=$(readlink -f -- "$DEVICE") || die "cannot resolve target device"
  [ "$(lsblk -dnro TYPE "$DEVICE")" = disk ] || die "$DEVICE is not a whole disk"
  [ -d /sys/firmware/efi ] || die "the Live system is not booted in UEFI mode"
  mounts=$(lsblk -nrpo MOUNTPOINTS "$DEVICE") || die "cannot inspect target mount points"
  [ -z "${mounts//[[:space:]]/}" ] || die "$DEVICE has mounted partitions"
  swaps=$(swapon --noheadings --show=NAME) || die "cannot inspect active swap devices"
  case "$swaps" in *"$DEVICE"*) die "$DEVICE is active swap" ;; esac
  rootsrc=$(findmnt -no SOURCE /) || die "cannot identify the running root filesystem"
  case "$rootsrc" in "$DEVICE"*) die "$DEVICE contains the running root filesystem" ;; esac
  [ "$(findmnt -no FSTYPE /run/live/medium 2>/dev/null || true)" != zfs ] || die "target device appears to be the running Live medium"
  pools=$(zpool list -H -o name 2>&1) && pool_rc=0 || pool_rc=$?
  if [ "$pool_rc" = 0 ]; then
    while IFS= read -r pool; do
      [ -n "$pool" ] || continue
      status=$(zpool status -P "$pool" 2>&1) || die "cannot inspect imported pool $pool before installation"
      while IFS= read -r path; do
        real=$(readlink -f -- "$path" 2>/dev/null || true)
        [ -n "$real" ] || continue
        case "$real" in "$DEVICE"|"$DEVICE"[0-9]*|"$DEVICE"p[0-9]*)
          die "$DEVICE belongs to imported pool $pool; export it before installation" ;;
        esac
      done < <(grep -oE '/dev/[[:graph:]]+' <<<"$status" | sort -u)
    done <<<"$pools"
  elif ! grep -qi 'no pools available' <<<"$pools"; then
    die "cannot establish which ZFS pools are imported: $pools"
  fi
  command -v wipefs >/dev/null 2>&1 || die "wipefs is required for the ZFS signature guard"
  command -v blkid >/dev/null 2>&1 || die "blkid is required for the ZFS signature guard"
  nodes=$(lsblk -nrpo NAME "$DEVICE") || die "cannot enumerate target partitions"
  grep -Fxq "$DEVICE" <<<"$nodes" || die "lsblk did not report the target disk"
  while IFS= read -r node; do probe_zfs_signature "$node"; done <<<"$nodes"
fi

part() { case "$DEVICE" in *[0-9]) echo "${DEVICE}p$1" ;; *) echo "${DEVICE}$1" ;; esac; }
ESP=$(part 1)
ROOT=$(part 2)
PAYLOAD_ARCHIVE=""
mounts_left() { # mounts at the target or beneath it; nonzero when the table cannot be read
  local table line
  table=$(findmnt -rn -o TARGET) || return 1
  while IFS= read -r line; do
    case "$line" in "$T"|"$T"/*) printf '%s\n' "$line" ;; esac
  done <<<"$table"
}
unmount_targets() { umount -R "$T" 2>/dev/null || true; }
cleanup() {
  local rc=$? left
  [ "$DRY" = 1 ] && return 0
  [ -z "$PAYLOAD_ARCHIVE" ] || rm -f -- "$PAYLOAD_ARCHIVE"
  if [ "$rc" -ne 0 ] && [ -s "$T/debootstrap/debootstrap.log" ]; then
    echo "install-zfs: failed (rc $rc); debootstrap log tail:" >&2
    tail -n 50 "$T/debootstrap/debootstrap.log" >&2 || true
  fi
  unmount_targets
  if left=$(mounts_left); then
    [ -z "$left" ] || printf 'install-zfs: still mounted after cleanup: %s\n' "$left" >&2
  else
    printf 'install-zfs: could not read the mount table during cleanup\n' >&2
  fi
  if zpool list -H -o name "$POOL" 2>/dev/null | grep -qx "$POOL"; then
    zpool export "$POOL" 2>/dev/null || echo "install-zfs: could not export $POOL; inspect the pool before retrying" >&2
  fi
}
trap cleanup EXIT

STATE_TIMESTAMP=$(date -u +%Y%m%d%H%M%S)
STATE_ID=$(printf '@os-000001-%s-%sZ-install' \
  "${STATE_TIMESTAMP:0:8}" "${STATE_TIMESTAMP:8:6}")
DATASET_ID=${STATE_ID#@}
BE="$POOL/ROOT/$DATASET_ID"
MIN_ESP_FREE=$((128 * 1024 * 1024))

run sgdisk --zap-all "$DEVICE"
run sgdisk -n1:1MiB:+512MiB -t1:ef00 -c1:ESP -n2:0:0 -t2:bf01 -c2:zfs-root "$DEVICE"
run partprobe "$DEVICE"
run udevadm settle
run wipefs --all "$ESP" "$ROOT"
run mkfs.vfat -F32 -n ESP "$ESP"
run mkdir -p "$T"
run zpool create -f -R "$T" -o ashift=12 -o compatibility=openzfs-2.3-linux \
  -O mountpoint=none -O canmount=off "$POOL" "$ROOT"
run zfs create -o mountpoint=none -o canmount=off "$POOL/ROOT"
run zfs create -o mountpoint=none -o canmount=off "$POOL/DATA"
run zfs create -o mountpoint=/ -o canmount=noauto \
  -o "org.zfsbootmenu:commandline=rw console=tty0 console=ttyS0,115200n8" "$BE"
run zfs mount "$BE"

DATASETS=(
  home:/home root:/root srv:/srv www:/var/www log:/var/log docker:/var/lib/docker
  containers:/var/lib/containers postgresql:/var/lib/postgresql mysql:/var/lib/mysql
  usr-local:/usr/local
)
for item in "${DATASETS[@]}"; do
  name=${item%%:*}; mountpoint=${item#*:}
  run zfs create -o "mountpoint=$mountpoint" "$POOL/DATA/$name"
done
run zfs create -o mountpoint=/var/lib/debian-rollback "$POOL/DR-META"
run zfs mount -a
  run mkdir -p "$T/boot/efi"
run mount -o umask=0077 "$ESP" "$T/boot/efi"
run debootstrap --arch amd64 --components=main,contrib \
  --include=initramfs-tools,systemd-sysv,openssh-server,sudo,locales,ifupdown,isc-dhcp-client,ca-certificates,python3-minimal,efibootmgr \
  "$SUITE" "$T" "$MIRROR"
run mkdir -p "$T/etc/dkms" "$T/etc/zfs" /etc/zfs

if [ "$DRY" != 1 ]; then
  ESP_UUID=$(blkid -s UUID -o value "$ESP")
else
  ESP_UUID='ESP-UUID'
fi

write_file() { # write_file PATH (content on stdin); shows it instead in a dry run
  if [ "$DRY" = 1 ]; then cat; else cat >"$1"; fi
}
printf 'deb %s %s main contrib\ndeb %s %s-updates main contrib\ndeb %s %s-security main contrib\n' \
  "$MIRROR" "$SUITE" "$MIRROR" "$SUITE" "$SECURITY_MIRROR" "$SUITE" \
  | write_file "$T/etc/apt/sources.list"
printf '# generated by install-zfs.sh; ZFS mounts are managed by OpenZFS\nUUID=%s /boot/efi vfat umask=0077 0 1\n' "$ESP_UUID" \
  | write_file "$T/etc/fstab"
printf '%s\n' "$HOSTNAME_" | write_file "$T/etc/hostname"
printf '127.0.0.1 localhost\n127.0.1.1 %s\n' "$HOSTNAME_" | write_file "$T/etc/hosts"
"$HERE/zfs-network-config.sh" "$NETWORK_INTERFACE" | write_file "$T/etc/network/interfaces"
# DHCP on the detected NIC through ifupdown + isc-dhcp-client (dhclient writes resolv.conf). zfs-network-config.sh
# renders `auto <IF>` (not allow-hotplug) so networking.service owns interface startup; the bounded boot policy below
# is the DR-189 parity fix install-btrfs.sh already carries, so a DHCP-less ZFS boot cannot hold networking.service
# open forever.
# BEGIN network boot policy
INTERFACES_CFG=etc/network/interfaces
DHCP_CLIENT_CFG=etc/dhcp/dhclient.conf
DHCP_WAIT_ONLINE_CFG=etc/default/networking
NETWORKING_DROPIN=etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf
WAIT_ONLINE_DROPIN=etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf
install_zfs_network_boot_policy() { # install_zfs_network_boot_policy TARGET IFACE
  local target=$1 iface=$2
  local dhcp_window=15 networking_margin=5 networking_timeout wait_online_timeout=5
  networking_timeout=$((dhcp_window + networking_margin))
  # zfs-network-config.sh already wrote the whole /etc/network/interfaces file; the bounded policy requires the interface
  # to be `auto` (networking.service owns startup, which the service timeout then bounds) rather than `allow-hotplug`
  # (a hotplug unit would launch a second, unbounded ifup). Refuse rather than proceed with an unbounded boot.
  if [ "$DRY" != 1 ]; then
    grep -Fxq "auto $iface" "$target/$INTERFACES_CFG" \
      || die "the target /$INTERFACES_CFG does not declare $iface as auto; networking.service cannot bound the DHCP wait"
  fi
  run chmod 644 "$target/$INTERFACES_CFG"
  run mkdir -p "$target/$(dirname "$DHCP_CLIENT_CFG")" \
    "$target/$(dirname "$DHCP_WAIT_ONLINE_CFG")" \
    "$target/$(dirname "$NETWORKING_DROPIN")" \
    "$target/$(dirname "$WAIT_ONLINE_DROPIN")"
  # Trixie's isc-dhcp-client reads /etc/dhcp/dhclient.conf directly; it has no conf.d include. Preserve the package's
  # hostname, request, route and other directives, replacing only active timeout/retry statements with this policy.
  # The 15-second client values and 20-second networking.service TimeoutStartSec form a foreground boot budget, not a
  # guarantee that DHCP will continue retrying if systemd hits the service timeout.
  if [ "$DRY" = 1 ]; then
    printf '%s\n' '# BEGIN install-zfs.sh dhclient timers' "timeout ${dhcp_window};" "retry ${dhcp_window};" \
      '# END install-zfs.sh dhclient timers' | write_file "$target/$DHCP_CLIENT_CFG"
  else
    [ -f "$target/$DHCP_CLIENT_CFG" ] \
      || die "Debian did not install /$DHCP_CLIENT_CFG with isc-dhcp-client; refusing to replace the package configuration"
    local dhclient_cfg_tmp
    dhclient_cfg_tmp=$(mktemp "$target/$(dirname "$DHCP_CLIENT_CFG")/.dr189-dhclient.conf.XXXXXX") \
      || die "cannot prepare a preserved /$DHCP_CLIENT_CFG update"
    if ! awk '
      /^[[:space:]]*# BEGIN install-zfs.sh dhclient timers[[:space:]]*$/ { managed = 1; next }
      managed {
        if ($0 ~ /^[[:space:]]*# END install-zfs.sh dhclient timers[[:space:]]*$/) managed = 0
        next
      }
      {
        line = $0
        sub(/^[[:space:]]*/, "", line)
        if (line ~ /^(timeout|retry)[[:space:]]/) next
        print
      }
      END { if (managed) exit 2 }
    ' "$target/$DHCP_CLIENT_CFG" >"$dhclient_cfg_tmp"; then
      rm -f -- "$dhclient_cfg_tmp"
      die "cannot parse the existing /$DHCP_CLIENT_CFG while preserving its unrelated directives"
    fi
    if ! printf '%s\n%s\n%s\n%s\n' '# BEGIN install-zfs.sh dhclient timers' \
      "timeout ${dhcp_window};" "retry ${dhcp_window};" '# END install-zfs.sh dhclient timers' >>"$dhclient_cfg_tmp"; then
      rm -f -- "$dhclient_cfg_tmp"
      die "cannot append the managed timers to /$DHCP_CLIENT_CFG"
    fi
    if ! mv -- "$dhclient_cfg_tmp" "$target/$DHCP_CLIENT_CFG"; then
      rm -f -- "$dhclient_cfg_tmp"
      die "cannot install the preserved /$DHCP_CLIENT_CFG update"
    fi
  fi
  run chmod 644 "$target/$DHCP_CLIENT_CFG"
  # The provider polls ifquery --state, so it checks whether ifupdown configured the interface, not whether a route
  # exists or how long DHCP may take. This is five poll iterations, not a wall-clock limit if ifquery itself blocks.
  if [ "$DRY" = 1 ]; then
    printf '%s\n' '# BEGIN install-zfs.sh wait-online' "WAIT_ONLINE_TIMEOUT=${wait_online_timeout}" \
      '# END install-zfs.sh wait-online' | write_file "$target/$DHCP_WAIT_ONLINE_CFG"
  else
    [ -f "$target/$DHCP_WAIT_ONLINE_CFG" ] \
      || die "Debian did not install /$DHCP_WAIT_ONLINE_CFG with ifupdown; refusing to replace the package configuration"
    local wait_online_cfg_tmp
    wait_online_cfg_tmp=$(mktemp "$target/$(dirname "$DHCP_WAIT_ONLINE_CFG")/.dr189-networking.XXXXXX") \
      || die "cannot prepare a preserved /$DHCP_WAIT_ONLINE_CFG update"
    if ! awk '
      /^[[:space:]]*# BEGIN install-zfs.sh wait-online[[:space:]]*$/ { managed = 1; next }
      managed {
        if ($0 ~ /^[[:space:]]*# END install-zfs.sh wait-online[[:space:]]*$/) managed = 0
        next
      }
      { print }
      END { if (managed) exit 2 }
    ' "$target/$DHCP_WAIT_ONLINE_CFG" >"$wait_online_cfg_tmp"; then
      rm -f -- "$wait_online_cfg_tmp"
      die "cannot parse the existing /$DHCP_WAIT_ONLINE_CFG while preserving its unrelated directives"
    fi
    if ! printf '%s\n%s\n%s\n' '# BEGIN install-zfs.sh wait-online' \
      "WAIT_ONLINE_TIMEOUT=${wait_online_timeout}" '# END install-zfs.sh wait-online' >>"$wait_online_cfg_tmp"; then
      rm -f -- "$wait_online_cfg_tmp"
      die "cannot append the managed timeout to /$DHCP_WAIT_ONLINE_CFG"
    fi
    if ! mv -- "$wait_online_cfg_tmp" "$target/$DHCP_WAIT_ONLINE_CFG"; then
      rm -f -- "$wait_online_cfg_tmp"
      die "cannot install the preserved /$DHCP_WAIT_ONLINE_CFG update"
    fi
  fi
  run chmod 644 "$target/$DHCP_WAIT_ONLINE_CFG"
  printf '%s\n' '[Service]' "TimeoutStartSec=${networking_timeout}s" 'TimeoutStopSec=2s' \
    | write_file "$target/$NETWORKING_DROPIN"
  run chmod 644 "$target/$NETWORKING_DROPIN"
  # After= waits for networking.service to finish, including when it failed; it does not require success. The provider
  # therefore checks ifquery state only after the foreground startup attempt completed.
  printf '%s\n' '[Unit]' 'After=networking.service' | write_file "$target/$WAIT_ONLINE_DROPIN"
  run chmod 644 "$target/$WAIT_ONLINE_DROPIN"
  run chroot "$target" systemctl enable ifupdown-wait-online.service
}
# END network boot policy
install_zfs_network_boot_policy "$T" "$NETWORK_INTERFACE"
printf 'REMAKE_INITRD=yes\n' | write_file "$T/etc/dkms/zfs.conf"

run mount --bind /dev "$T/dev"
run mount --bind /proc "$T/proc"
run mount --bind /sys "$T/sys"
run cp -L /etc/resolv.conf "$T/etc/resolv.conf"
chroot_run() { run chroot "$T" "$@"; }

# Keep the payload copy byte-for-byte aligned with install-btrfs.sh: preserve existing directory ownership, refuse
# generated Python bytecode, and archive with numeric root ownership before extraction into the target.
payload_members() ( # payload_members SOURCE TARGET: NUL-delimited archive members
  local source=$1 target=$2 child relative
  cd "$source" || return
  shopt -s dotglob nullglob
  for child in *; do
    if [ ! -d "$child" ] || [ -L "$child" ]; then
      printf '%s\0' "$child"
      continue
    fi
    find "$child" -mindepth 1 -print0 |
      while IFS= read -r -d '' relative; do
        case "$relative" in
          __pycache__|__pycache__/*|*/__pycache__|*/__pycache__/*|*.pyc|*.pyo) continue ;;
        esac
        if [ -d "$relative" ] && [ ! -L "$relative" ] && [ -d "$target/$relative" ]; then
          continue
        fi
        printf '%s\0' "$relative"
      done || return
  done
)

files_payload_archive() { # files_payload_archive SOURCE TARGET ARCHIVE
  local source=$1 target=$2 archive=$3
  payload_members "$source" "$target" |
    tar -C "$source" --null --owner=0 --group=0 --numeric-owner --no-recursion --files-from=- -cf "$archive"
}

payload_archive_has_bytecode() { # payload_archive_has_bytecode ARCHIVE
  local archive=$1 member members
  members=$(tar -tf "$archive") || return 2
  while IFS= read -r member; do
    case "/$member/" in */__pycache__/*) return 0 ;; esac
    case "$member" in *.pyc|*.pyo) return 0 ;; esac
  done <<<"$members"
  return 1
}

extract_files_payload() { # extract_files_payload TARGET ARCHIVE
  local target=$1 archive=$2 status
  local -a argv=(tar -C "$target" --same-owner -xf "$archive")
  if [ "$DRY" = 1 ]; then
    printf '+' >&2
    printf ' %q' "${argv[@]}" >&2
    printf '\n' >&2
    return
  fi
  if payload_archive_has_bytecode "$archive"; then
    echo "generated bytecode is present in the payload archive" >&2
    return 1
  else
    status=$?
    [ "$status" = 1 ] || return "$status"
  fi
  "${argv[@]}"
}

install_files_payload() { # install_files_payload SOURCE TARGET
  local source=$1 target=$2 member archive
  if [ "$DRY" = 1 ]; then
    archive=${PAYLOAD_ARCHIVE:-PAYLOAD_ARCHIVE}
    echo "+ payload_members $source $target | tar -C $source --null --owner=0 --group=0 --numeric-owner --no-recursion --files-from=- -cf $archive" >&2
    payload_members "$source" "$target" |
      while IFS= read -r -d '' member; do printf '+ payload %s/%s\n' "$target" "$member" >&2; done || return
    extract_files_payload "$target" "$archive"
    return
  fi
  PAYLOAD_ARCHIVE=$(mktemp) || return
  files_payload_archive "$source" "$target" "$PAYLOAD_ARCHIVE" || return
  extract_files_payload "$target" "$PAYLOAD_ARCHIVE" || return
  rm -f -- "$PAYLOAD_ARCHIVE" || return
  PAYLOAD_ARCHIVE=""
}

# No target kernel was installed by debootstrap. Refresh target APT first, then resolve the target kernel, its matching
# headers, and ZFS DKMS in one package operation so the target builds the module for exactly the kernel it installs.
if [ "$DRY" != 1 ]; then
  chroot "$T" apt-get update -qq
  chroot "$T" env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    linux-image-amd64 linux-headers-amd64 dkms zfs-dkms zfsutils-linux zfs-initramfs dosfstools \
    >"$T/var/log/dr-zfs-packages.log" 2>&1 \
    || { tail -n 60 "$T/var/log/dr-zfs-packages.log" >&2; die "installing the target ZFS kernel packages failed"; }
  if [ -n "$ROOTPW_HASH" ]; then printf 'root:%s\n' "$ROOTPW_HASH" | chroot "$T" chpasswd -e
  else printf 'root:%s\n' "$ROOTPW" | chroot "$T" chpasswd; fi
  chroot "$T" chmod 0700 /root
  hostid=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
  [ "$hostid" != 00000000 ] || hostid=00000001
  chroot "$T" zgenhostid -f "0x$hostid"
  chroot "$T" update-initramfs -u -k all
fi

# Copy the merged runtime and its executable before the installer asks it to write state metadata.
install_files_payload "$FILES_PAYLOAD/usr" "$T/usr"

if [ "$DRY" != 1 ]; then
  found_kernel=0
  for kernel in "$T"/boot/vmlinuz-*; do
    [ -f "$kernel" ] || continue
    version=${kernel##*/vmlinuz-}
    [ -s "$T/boot/initrd.img-$version" ] || die "kernel $version has no initramfs"
    modinfo -b "$T" -k "$version" zfs >/dev/null 2>&1 || die "ZFS module is missing for installed kernel $version"
    lsinitramfs "$T/boot/initrd.img-$version" | grep -Eq '(^|/)zfs\.ko([.][^/]*)?$' \
      || die "initramfs for kernel $version does not contain the ZFS module"
    found_kernel=1
  done
  [ "$found_kernel" = 1 ] || die "target has no paired kernel and initramfs"
  check_root_dataset_mountpoint "$POOL" "$BE" "$T" || die "initial BE mountpoint validation failed"
  canmount_record=$(zfs get -H -o value,source canmount "$BE") || die "cannot read the initial BE canmount property"
  IFS=$'\t' read -r canmount_value canmount_source <<<"$canmount_record"
  [ "$canmount_value" = noauto ] && [ "$canmount_source" = local ] \
    || die "initial BE canmount must be local noauto"
  commandline_record=$(zfs get -H -o value,source org.zfsbootmenu:commandline "$BE") \
    || die "cannot read the initial BE ZFSBootMenu commandline"
  IFS=$'\t' read -r zbm_commandline commandline_source <<<"$commandline_record"
  [ -n "$zbm_commandline" ] && [ "$commandline_source" = local ] \
    || die "initial BE commandline must be a non-empty local property"
  for argument in $zbm_commandline; do
    case "$argument" in root=*) die "initial BE commandline must not contain a root= argument" ;; esac
  done
  zpool set cachefile=/etc/zfs/zpool.cache "$POOL"
  install -m 0644 /etc/zfs/zpool.cache "$T/etc/zfs/zpool.cache"
fi

actual_efi_sha=$(sha256sum "$ZBM_EFI" | awk '{print $1}')
[ "$actual_efi_sha" = "$EXPECTED_EFI_SHA256" ] || die "ZBM EFI SHA-256 mismatch"
run install -D -m 0444 "$ZBM_EFI" "$T$ZBM_SOURCE_PATH"
if [ "$DRY" != 1 ]; then
  [ "$(sha256sum "$T$ZBM_SOURCE_PATH" | awk '{print $1}')" = "$EXPECTED_EFI_SHA256" ] \
    || die "installed ZBM EFI hash mismatch at $ZBM_SOURCE_PATH"
fi

if [ "$DRY" != 1 ]; then
  control_source=$(findmnt -n -o SOURCE --target "$T/var/lib/debian-rollback") \
    || die "cannot identify the mounted debian-rollback control dataset"
  [ "$control_source" = "$POOL/DR-META" ] \
    || die "control directory source is $control_source; expected $POOL/DR-META"
  chroot_run /usr/local/sbin/dr-state install-zfsbootmenu
  chroot_run /usr/local/sbin/dr-state initialize-state "$STATE_ID" "$STATE_TIMESTAMP"
  chroot_run /usr/local/sbin/dr-state gen-menu --default "$STATE_ID"
  ESP_FREE=$(df -B1 --output=avail "$T/boot/efi" | tail -n1 | tr -d ' ')
  [ "$ESP_FREE" -ge "$MIN_ESP_FREE" ] \
    || die "ESP has $ESP_FREE bytes free after ZFSBootMenu installation; at least $MIN_ESP_FREE bytes are required"
  # shellcheck disable=SC2016 # dpkg-query expands ${Version}, not this shell.
  zfs_dkms_version=$(chroot "$T" dpkg-query -W -f='${Version}' zfs-dkms)
  echo "install-zfs: created $STATE_ID as $BE; ESP free=$ESP_FREE; ZFS module=$zfs_dkms_version"
fi

# Hooks activate only after the initial state and its default bootfs exist.
install_files_payload "$FILES_PAYLOAD/etc" "$T/etc"
run rm -f "$T/run/dr-state.lock"

print_target_hostkeys() { # print_target_hostkeys TARGET -> pinnable DR-AUTOINSTALL-HOSTKEY lines
  local target=$1 pub line type b64 ed25519=0
  local pub_re='^(ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa) [A-Za-z0-9+/]+={0,3}( [A-Za-z0-9_.@:+-]+)?$'
  local line_re='^DR-AUTOINSTALL-HOSTKEY (ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa) [A-Za-z0-9+/]+=*$'
  local -a pubs=() lines=()
  if [ -d "$target/etc/ssh" ]; then
    while IFS= read -r pub; do pubs+=("$pub"); done \
      < <(find "$target/etc/ssh" -mindepth 1 -maxdepth 1 -name 'ssh_host_*_key.pub' -print | sort)
  fi
  for pub in "${pubs[@]}"; do
    [ ! -L "$pub" ] || die "the target's host public key $pub is a symbolic link; refusing to read it"
    [ -f "$pub" ] || die "the target's host public key $pub is not a regular file"
    line=$(head -n 1 -- "$pub") || die "cannot read the target's host public key $pub"
    line=${line%$'\r'}
    case "$line" in *' '*) ;; *) die "the target's host public key $pub does not hold an OpenSSH public key line" ;; esac
    type=${line%% *}; b64=${line#* }; b64=${b64%% *}
    [[ "$type $b64" =~ $pub_re ]] \
      || die "the target's host public key $pub is not one OpenSSH public key line; refusing to print an unpinnable key"
    line="DR-AUTOINSTALL-HOSTKEY $type $b64"
    [[ "$line" =~ $line_re ]] || die "the target host-key line is not pinnable: $pub"
    lines+=("$line")
    [ "$type" != ssh-ed25519 ] || ed25519=1
  done
  [ "$ed25519" = 1 ] || die "the target has no ed25519 host public key; refusing to report an unpinnable installation"
  for line in "${lines[@]}"; do printf '%s\n' "$line"; done
}

if [ "$DRY" != 1 ]; then print_target_hostkeys "$T"; fi
run umount -R "$T"
if [ "$DRY" != 1 ]; then
  if left=$(mounts_left); then
    [ -z "$left" ] || die "still mounted after unmounting the target: $left"
  else
    die "cannot read the mount table; refusing to report a finished installation as successful"
  fi
fi
run zpool export "$POOL"
trap - EXIT
echo "install-zfs: complete (target $DEVICE, initial state $STATE_ID, ZFSBootMenu installed)"
