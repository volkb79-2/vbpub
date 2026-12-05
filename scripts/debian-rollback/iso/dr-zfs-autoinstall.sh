#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's iso/*.sh glob is the gate.
# ZFSBootMenu entry point for the fixed ZFS ISO and the combined dispatcher with a pre-resolved install config.
set -euo pipefail
COMBINED_DISPATCH=0
if [ "${1:-}" = --combined-dispatch ]; then
  COMBINED_DISPATCH=1
  shift
else
  grep -qw 'dr.mode=auto' /proc/cmdline || exit 0
fi
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN=/run/dr-zfs
install -d -m 0700 "$RUN"
exec > >(tee -a /var/log/dr-zfs-autoinstall.log) 2>&1

ROOT_PASSWORD_FILE=''
die() { echo "dr-zfs-autoinstall: $*" >&2; exit 1; }
say() { echo "dr-zfs-autoinstall: $*"; }
marker() { echo "DR-ZFS-AUTOINSTALL-$*"; }
cleanup_root_password_file() {
  if [ -n "$ROOT_PASSWORD_FILE" ]; then
    rm -f -- "$ROOT_PASSWORD_FILE"
    ROOT_PASSWORD_FILE=''
  fi
}
trap cleanup_root_password_file EXIT
write_root_password_file() {
  ROOT_PASSWORD_FILE=$(mktemp "$RUN/root-password.XXXXXX") || die "could not allocate a private root-password file"
  chmod 0600 "$ROOT_PASSWORD_FILE"
  printf '%s\n' "$1" > "$ROOT_PASSWORD_FILE"
}
# shellcheck disable=SC2013
cmdline_param() { local p; for p in $(cat /proc/cmdline); do case "$p" in "$1="*) echo "${p#*=}"; return 0 ;; esac; done; return 1; }
finish() {
  local rc=$1 after
  cleanup_root_password_file
  after=$(cmdline_param dr.after || echo poweroff)
  marker "DONE rc=$rc"
  if [ "$rc" = 0 ]; then
    case "$after" in reboot) sync; systemctl reboot ;; poweroff) sync; systemctl poweroff ;; *) : ;; esac
  fi
  exit "$rc"
}
refuse() { marker "REFUSED $*"; say "REFUSED: $*; target was not installed"; finish 3; }
DISPATCH_CONFIG='' DISPATCH_CONFIG_DISK=''
if [ "$COMBINED_DISPATCH" = 1 ]; then
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --resolved-config) DISPATCH_CONFIG=${2:?}; shift 2 ;;
      --config-disk) DISPATCH_CONFIG_DISK=${2:?}; shift 2 ;;
      *) die "unknown combined-dispatch argument: $1" ;;
    esac
  done
  [ -f "$DISPATCH_CONFIG" ] && [ -r "$DISPATCH_CONFIG" ] \
    || die "combined dispatch needs a readable resolved install config"
  if [ -n "$DISPATCH_CONFIG_DISK" ]; then
    [[ "$DISPATCH_CONFIG_DISK" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] \
      || die "combined dispatch has an invalid config-disk name"
  fi
fi
filesystem_marker() {
  [ -f "$1" ] && [ "$(wc -l <"$1")" -eq 1 ] && [ "$(tr -d '\r\n' <"$1")" = zfs ] || return 1
  echo zfs
}
combined_filesystem_marker() {
  [ -f "$1" ] && { printf 'combined\n' | cmp -s - "$1" || printf 'combined\r\n' | cmp -s - "$1"; } || return 1
  echo combined
}
if [ "${1:-}" = _target-filesystem ]; then filesystem_marker "${2:?file}" || die "invalid filesystem marker"; exit 0; fi
if [ "$COMBINED_DISPATCH" = 1 ]; then
  filesystem=$(combined_filesystem_marker "$HERE/target-filesystem") \
    || refuse "combined dispatch requires exact target-filesystem=combined marker"
else
  filesystem=$(filesystem_marker "$HERE/target-filesystem") || refuse "ISO payload lacks exact target-filesystem=zfs marker"
fi
if [ "$COMBINED_DISPATCH" = 1 ]; then
  marker "START contract=combined selected=zfs"
else
  marker "START filesystem=$filesystem"
  say "The ZFS filesystem choice is fixed in the ISO payload."
fi

for ifc in /sys/class/net/*; do n=${ifc##*/}; [ "$n" = lo ] || ip link set "$n" up 2>/dev/null || true; done
dhcpcd -4 -w -t 60 >/dev/null 2>&1 || say "dhcpcd failed; APT will report network errors"
network_interface=$(ip -4 route show default 2>/dev/null | awk 'NR == 1 { for (i = 1; i < NF; i++) if ($i == "dev") { print $(i + 1); exit } }')
[[ "$network_interface" =~ ^[A-Za-z0-9][A-Za-z0-9_.:-]{0,14}$ ]] \
  || refuse "cannot identify a valid IPv4 default-route interface for the installed system"

CONFIG='' CONFIG_DISK='' CONFIG_SRC=none
if [ "$COMBINED_DISPATCH" = 1 ]; then
  CONFIG=$DISPATCH_CONFIG; CONFIG_DISK=$DISPATCH_CONFIG_DISK; CONFIG_SRC=combined-resolved
else
  device_labels=$(lsblk -nrp -o NAME,LABEL) || refuse "cannot inspect block devices for CIDATA"
  cidata=$(awk '$2 == "CIDATA" {print $1}' <<<"$device_labels" | sort | sed -n '1p')
  if [ -n "$cidata" ]; then
    mkdir -p "$RUN/cidata"
    mount -o ro "$cidata" "$RUN/cidata" || refuse "CIDATA medium $cidata cannot be mounted"
    if [ -f "$RUN/cidata/dr-install.conf" ]; then
      kind=$(lsblk -dno TYPE "$cidata" 2>/dev/null) || kind=
      case "$kind" in part) CONFIG_DISK=$(lsblk -no PKNAME "$cidata" | head -n1) ;; disk|rom) CONFIG_DISK=${cidata#/dev/} ;; esac
      [ -n "$CONFIG_DISK" ] || refuse "cannot identify the disk that contains CIDATA"
      cp "$RUN/cidata/dr-install.conf" "$RUN/config" || refuse "cannot copy CIDATA config"
      CONFIG=$RUN/config; CONFIG_SRC="cidata:$cidata"
    fi
    umount "$RUN/cidata" || refuse "cannot unmount CIDATA"
  fi
  if [ -z "$CONFIG" ] && [ -f "$HERE/dr-install.conf" ]; then CONFIG=$HERE/dr-install.conf; CONFIG_SRC=iso-embedded; fi
fi
marker "CONFIG source=$CONFIG_SRC"
CONFIG_ORIG=$CONFIG

resolve_config_target() {
  local spec real
  CONFIG=$CONFIG_ORIG
  [ -n "$CONFIG" ] || return 0
  spec=$(sed -n 's/^TARGET_DISK=//p' "$CONFIG" | tr -d '\r' | head -n1)
  case "$spec" in
    /dev/disk/by-*)
      [[ "$spec" =~ ^/dev/disk/by-[a-z]+/[A-Za-z0-9_.:@+=-]+$ ]] || refuse "invalid TARGET_DISK path '$spec'"
      real=$(readlink -f -- "$spec" 2>/dev/null || true)
      [ -b "$real" ] || refuse "TARGET_DISK $spec does not resolve to a block device"
      sed "0,/^TARGET_DISK=/s|^TARGET_DISK=.*|TARGET_DISK=$real|" "$CONFIG_ORIG" >"$RUN/config.resolved"
      CONFIG=$RUN/config.resolved
      ;;
  esac
}

make_plan() {
  local medium disk name rc
  local -a excluded=() busy=()
  resolve_config_target
  medium=$(findmnt -no SOURCE /run/live/medium 2>/dev/null || true)
  if [ -n "$medium" ]; then
    disk=$(lsblk -no PKNAME "$medium" 2>/dev/null | head -n1); [ -n "$disk" ] || disk=${medium#/dev/}
    excluded+=(--exclude "$disk")
  fi
  [ -z "$CONFIG_DISK" ] || excluded+=(--exclude "$CONFIG_DISK")
  for name in $(lsblk -dnr -o NAME,TYPE | awk '$2 == "disk" {print $1}'); do
    lsblk -nr -o MOUNTPOINTS "/dev/$name" 2>/dev/null | grep -q . && busy+=(--busy "$name") || true
  done
  lsblk -dnbP -o NAME,TYPE,ROTA,RM,SIZE,TRAN >"$RUN/lsblk" || refuse "lsblk failed"
  lsblk -nbP -o NAME,TYPE,ROTA,RM,SIZE,TRAN,PKNAME >"$RUN/lsblk-full" || refuse "full lsblk listing failed"
  if [ -n "$CONFIG" ]; then cfg=(--config "$CONFIG"); else cfg=(--no-config); fi
  PLAN=$("$HERE/dr-plan" --lsblk "$RUN/lsblk" --lsblk-full "$RUN/lsblk-full" "${cfg[@]}" "${excluded[@]}" "${busy[@]}") && rc=0 || rc=$?
  [ "$rc" = 0 ] || refuse "dr-plan refused; see the planner error above"
  decision=$(sed -n 's/^DECISION=//p' <<<"$PLAN")
  target=$(sed -n 's/^TARGET=//p' <<<"$PLAN")
  [[ "$target" =~ ^/dev/[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || refuse "dr-plan returned a malformed target"
  identity=$(lsblk -dnbo SIZE,SERIAL,WWN,MODEL "$target" 2>/dev/null | tr -s ' ') || refuse "cannot record target identity"
}

probe_zfs_node() {
  local node=$1 wipe_out type rc
  command -v wipefs >/dev/null 2>&1 || refuse "wipefs is unavailable; cannot prove $node is clear"
  command -v blkid >/dev/null 2>&1 || refuse "blkid is unavailable; cannot prove $node is clear"
  wipe_out=$(wipefs --no-act --noheadings --output TYPE "$node" 2>&1) || refuse "wipefs failed on $node: $wipe_out"
  type=$(blkid -p -s TYPE -o value "$node" 2>&1) && rc=0 || rc=$?
  [ "$rc" = 0 ] || [ "$rc" = 2 ] || refuse "blkid cannot establish signatures on $node (rc=$rc): $type"
  if grep -Eiq '(^|[[:space:]])zfs_member($|[[:space:]])' <<<"$wipe_out" || [ "$type" = zfs_member ]; then
    [ "$REINSTALL" = yes ] || refuse "$node has a ZFS member signature; set REINSTALL=yes only after reviewing the pool"
  fi
}

guard_zfs_disk() {
  local nodes node real path status rc
  local -a nodes_real=()
  nodes=$(lsblk -nrpo NAME "$target") || refuse "cannot enumerate target partitions"
  grep -Fxq "$target" <<<"$nodes" || refuse "lsblk did not report the selected target"
  while IFS= read -r node; do
    nodes_real+=("$(readlink -f -- "$node" 2>/dev/null || printf '%s' "$node")")
    probe_zfs_node "$node"
  done <<<"$nodes"
  if command -v zpool >/dev/null 2>&1; then
    status=$(zpool status -P 2>&1) && rc=0 || rc=$?
    if [ "$rc" = 0 ]; then
      while IFS= read -r path; do
        real=$(readlink -f -- "$path" 2>/dev/null || true)
        for node in "${nodes_real[@]}"; do
          [ -n "$real" ] && [ "$real" = "$node" ] && refuse "$target belongs to an imported pool; export it before continuing"
        done
      done < <(grep -oE '/dev/[[:graph:]]+' <<<"$status" | sort -u)
    elif ! grep -qi 'no pools available' <<<"$status"; then
      refuse "zpool status failed during the target safety check: $status"
    fi
  fi
}

make_plan
marker "PLAN decision=$decision target=$target"
declare -A S=()
while IFS='=' read -r key value; do
  case "$key" in HOSTNAME|SUITE|MIRROR|SECURITY_MIRROR|ROOT_PASSWORD|ROOT_PASSWORD_HASH|REINSTALL) S[$key]=$value ;; esac
done <<<"$PLAN"
[ "${S[SUITE]:-trixie}" = trixie ] || refuse "ZFS PoC supports only SUITE=trixie"
REINSTALL=${S[REINSTALL]:-no}
guard_zfs_disk

if [ "$decision" = confirm ]; then
  limit=$(cmdline_param dr.confirm-timeout || echo 120)
  marker "CONFIRM target=$target"
  printf '\nNo install config was found. ERASE ALL DATA on %s? Type exactly "ERASE %s" within %s s: ' "$target" "${target#/dev/}" "$limit" >/dev/console
  answer=; read -r -t "$limit" answer </dev/console || true
  [ "$answer" = "ERASE ${target#/dev/}" ] || refuse "confirmation not received for $target"
elif [ "$decision" != install ]; then
  refuse "unexpected planner decision '$decision'"
fi

enable_live_contrib() {
  local file tmp changed=0
  shopt -s nullglob
  local files=(/etc/apt/sources.list /etc/apt/sources.list.d/*.sources)
  shopt -u nullglob
  for file in "${files[@]}"; do
    [ -f "$file" ] || continue
    tmp=$RUN/apt-sources.tmp
    if [[ "$file" == *.sources ]]; then
      awk 'BEGIN{IGNORECASE=1;n=0} /^[[:space:]]*Components:[[:space:]]*/ {n++; if ($0 !~ /(^|[[:space:]])contrib([[:space:]]|$)/) $0=$0 " contrib"} {print} END{if(n==0)exit 2}' "$file" >"$tmp" || continue
    else
      awk 'BEGIN{IGNORECASE=1;n=0} /^[[:space:]]*deb(-src)?[[:space:]]/ {n++; if ($0 !~ /(^|[[:space:]])contrib([[:space:]]|$)/) $0=$0 " contrib"} {print} END{if(n==0)exit 2}' "$file" >"$tmp" || continue
    fi
    cat "$tmp" >"$file" || refuse "cannot update APT sources file $file"
    changed=1
  done
  [ "$changed" = 1 ] || refuse "no Debian source file could be updated to enable contrib"
}

marker "LIVE-ZFS-PREFLIGHT kernel=$(uname -r)"
enable_live_contrib
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq || refuse "Live APT update failed"
live_kernel=$(uname -r)
apt-cache show "linux-headers-$live_kernel" >/dev/null 2>&1 || refuse "matching headers for Live kernel $live_kernel are unavailable; target was not written"
apt-get install -y -qq --no-install-recommends "linux-headers-$live_kernel" dkms zfs-dkms zfsutils-linux gdisk parted dosfstools debootstrap >"$RUN/live-zfs-packages.log" 2>&1 \
  || { tail -n 60 "$RUN/live-zfs-packages.log" >&2; refuse "ZFS could not be built for the running Live kernel; target was not written"; }
modprobe zfs || refuse "the ZFS module did not load for Live kernel $live_kernel; target was not written"
zfs version >/dev/null 2>&1 || refuse "ZFS userland is missing after Live preflight"

first_target=$target first_identity=$identity
make_plan
[ "$target" = "$first_target" ] && [ "$identity" = "$first_identity" ] || refuse "the target changed during Live package setup"
guard_zfs_disk
[ -b "$target" ] || refuse "$target is no longer a block device"
[ "$(lsblk -dnro TYPE "$target")" = disk ] || refuse "$target is not a whole disk"
! lsblk -nr -o MOUNTPOINTS "$target" | grep -q . || refuse "$target has a mounted partition"
marker "TARGET-CONFIRMED $target"

args=(--device "$target" --yes --reinstall "$REINSTALL" --suite trixie \
  --mirror "${S[MIRROR]:-http://deb.debian.org/debian}" \
  --security-mirror "${S[SECURITY_MIRROR]:-http://deb.debian.org/debian-security}" \
  --hostname "${S[HOSTNAME]:-drzfs}" --network-interface "$network_interface" \
  --zbm-efi "$HERE/assets/zfsbootmenu.efi" \
  --zbm-manifest "$HERE/assets/zbm-artifact.manifest")
if [ -n "${S[ROOT_PASSWORD_HASH]:-}" ]; then
  write_root_password_file "${S[ROOT_PASSWORD_HASH]}"
  args+=(--root-password-hash-file "$ROOT_PASSWORD_FILE")
elif [ -n "${S[ROOT_PASSWORD]:-}" ]; then
  write_root_password_file "${S[ROOT_PASSWORD]}"
  args+=(--root-password-file "$ROOT_PASSWORD_FILE")
elif [ "$COMBINED_DISPATCH" = 1 ] && [ "$(cat "$HERE/root-password-mode" 2>/dev/null || true)" = fixed ]; then
  baked_hash=$(cat "$HERE/root-password-hash") || refuse "cannot read the combined ISO's fixed root-password hash"
  write_root_password_file "$baked_hash"
  args+=(--root-password-hash-file "$ROOT_PASSWORD_FILE")
else
  generated_password=$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 16)
  [ -n "$generated_password" ] || refuse "could not generate a root password"
  printf '\nGenerated root password for the installed system: %s\n\n' "$generated_password" > /dev/tty0 \
    || refuse "cannot display a generated root password on the local console; set ROOT_PASSWORD or ROOT_PASSWORD_HASH"
  marker "ROOT-PASSWORD-GENERATED"
  write_root_password_file "$generated_password"
  generated_password=''
  args+=(--root-password-file "$ROOT_PASSWORD_FILE")
fi
marker "INSTALL target=$target"
if "$HERE/install-zfs.sh" "${args[@]}"; then rc=0; else rc=$?; fi
say "install-zfs.sh exit $rc"
finish "$rc"
