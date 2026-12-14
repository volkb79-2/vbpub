#!/usr/bin/env bash
# PoC installer: Debian 13 on btrfs with one writable subvolume per OS state.
# Run INSIDE a disposable guest (or the future installer ISO), never on a
# machine whose disk matters. It wipes the device you name.
#
#   install-btrfs.sh --device /dev/vdb --yes [--bootloader grub|systemd-boot]
#                    [--root-gib N] [--suite trixie] [--mirror URL] [--security-mirror URL]
#                    [--hostname NAME] [--root-password PW] [--root-password-hash HASH]
#                    [--root-password-first-boot] [--root-ssh-authorized-key KEY]... [--secure-boot] [--dry-run]
#
# Secure Boot: --secure-boot installs Debian's signed boot chain (shim as the first stage, its signed GRUB as the
# second) instead of a grub-mkimage image, and it works with --bootloader grub only: there is no signed systemd-boot
# chain here. Without the flag the installed chain is the unsigned GRUB image (recorded as `os` in
# /etc/dr-boot-chain, against `signed-shim` for this one).
#
# SSH: with --root-ssh-authorized-key (repeatable, one OpenSSH public key per occurrence) the keys are written in the
# order given to /root/.ssh/authorized_keys (0700 directory, 0600 file, root:root; an identical line only once). Every
# install writes /etc/ssh/sshd_config.d/00-dr-no-password.conf, so NO user can log in with a password.
#
# Root password: --root-password PW, --root-password-hash HASH, --root-password-first-boot, or none of them (root's
# password stays 'root'). --root-password-first-boot locks root's password and installs the one-shot unit that
# generates a 12-character password (A-Z0-9) at the first boot and shows it above the console login prompt; it is
# refused together with an explicit --root-password or --root-password-hash.
# At the end the target's host public keys are printed on stdout as `DR-AUTOINSTALL-HOSTKEY <type> <base64>` lines, so
# they can be pinned without first-contact trust (parse them with iso/dr-parse-hostkeys).
#
# Layout (flat, default subvolume stays the top level, id 5):
#   p1 ESP (vfat) at /boot/efi      p2 btrfs "drroot", ENDING at ROOT_GIB GiB (default 10)
#   the tail of the disk after ROOT_GIB stays UNPARTITIONED on purpose: debian-install-v2 grows the btrfs root
#   into it and carves the data and swap partitions there (ROOT_GIB is the root's END, not its size, so a disk of
#   at least ROOT_GIB GiB minus 1 GiB ESP minus 4 GiB of tail is what dr-plan accepts)
#   @os-000001-YYYYMMDD-HHMMSSZ-install  the initial OS state (root, /boot, /etc, /opt, ...)
#   @home @root @srv @www @log   outside the state (D18)
#   @docker @containers @postgresql @mysql @usr-local
# Kernels live inside each state. GRUB (the default) reads them directly from a
# static menu on the ESP (design guide F5). systemd-boot cannot read btrfs, so
# dr-state copies the newest bootable pair per state to a deduplicated ESP pool.
set -euo pipefail

DEVICE="" ; YES=0 ; DRY=0 ; BOOTLOADER=grub ; SECURE_BOOT=0
SUITE=trixie ; MIRROR=http://deb.debian.org/debian ; SECURITY_MIRROR=http://deb.debian.org/debian-security
HOSTNAME_=drpoc ; ROOTPW=root ; ROOTPW_HASH="" ; ROOTPW_FIRSTBOOT=0 ; ROOTPW_EXPLICIT=0
# ROOT_GIB: where the btrfs root partition ENDS, in whole GiB from the disk start (default 10). dr-plan validates it
# against the target disk and passes it as --root-gib; this script validates it again (it can also be run by hand, and
# the value decides a geometry that is written to a disk). Same bounds as dr-plan (iso/dr-plan ROOTGIB_MIN/TAIL).
# NOT pre-set to "": under `${ROOT_GIB+x}` semantics that would make an absent value look present-but-empty and turn the
# policy default into a refusal. "Unset" is the only encoding of "the caller gave no value".
ROOT_SSH_KEYS=()   # --root-ssh-authorized-key is repeatable: one validated key per occurrence, written in this order
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

die() { echo "install-btrfs: $*" >&2; exit 1; }
run() { echo "+ $*" >&2; [ "$DRY" = 1 ] || "$@"; }
# Ownership of everything this installer creates in the target is asserted here, not inherited from whoever ran the
# script: a pre-existing /root/.ssh or a drop-in from an earlier attempt must end up root:root, not a leftover uid.
own_target() { chown 0:0 "$@"; }

# BEGIN ssh and hostkey helpers
# One OpenSSH public key, in an install config (iso/dr-plan validates that file) or on this script's command line.
root_ssh_authorized_key_re='^(ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa) [A-Za-z0-9+/]+={0,3}( [A-Za-z0-9_.@:-]+)?$'
valid_root_ssh_authorized_key() { # valid_root_ssh_authorized_key VALUE -> nonzero when it is not exactly one public key
  local re=$root_ssh_authorized_key_re
  [[ $1 =~ $re ]]
}
write_root_authorized_keys() { # write_root_authorized_keys TARGET KEY... (in the order given, an identical line once)
  local target=$1 key
  local -A seen=()
  shift
  run mkdir -p "$target/root/.ssh"
  for key in "$@"; do
    [ -z "${seen[$key]+x}" ] || continue
    seen[$key]=1
    printf '%s\n' "$key"
  done | write_file "$target/root/.ssh/authorized_keys"
  run chmod 700 "$target/root/.ssh"
  run chmod 600 "$target/root/.ssh/authorized_keys"
  # both the directory and the file, as separate calls: a pre-existing /root/.ssh from an earlier attempt may belong
  # to another uid, and sshd refuses a .ssh directory its user does not own.
  run own_target "$target/root/.ssh"
  run own_target "$target/root/.ssh/authorized_keys"
}
sshd_no_password_file() { # sshd_no_password_file TARGET -> the drop-in this installer writes
  printf '%s/etc/ssh/sshd_config.d/00-dr-no-password.conf\n' "$1"
}
# sshd keeps the FIRST value it reads for a keyword. So the drop-in is only effective when the target's sshd_config
# includes sshd_config.d before any active PasswordAuthentication/KbdInteractiveAuthentication line; otherwise the
# install would report "no password login" while sshd kept reading a `yes` above it. Answer: ok | missing-include |
# shadowed KEYWORD | unreadable; rc 0 only for ok.
sshd_include_state() { # sshd_include_state SSHD_CONFIG
  local file=$1 line keyword value lineno=0
  [ -f "$file" ] && [ -r "$file" ] || { echo unreadable; return 2; }
  while IFS= read -r line || [ -n "$line" ]; do
    lineno=$((lineno + 1))
    line=${line%$'\r'}
    line=${line#"${line%%[![:space:]]*}"}
    case "$line" in ''|'#'*) continue ;; esac
    keyword=${line%%[[:space:]=]*}
    value=${line#"$keyword"}
    value=${value#=}
    value=${value#"${value%%[![:space:]]*}"}
    case "$keyword" in
      Include)
        # quoted pattern: a literal glob, not "any file whose name matches it"
        case "$value" in "/etc/ssh/sshd_config.d/*.conf") echo ok; return 0 ;; esac ;;
      PasswordAuthentication|KbdInteractiveAuthentication) echo "shadowed $keyword"; return 1 ;;
    esac
  done <"$file"
  echo missing-include; return 1
}
require_sshd_include() { # require_sshd_include SSHD_CONFIG (named failure, never a silent half-installed state)
  local state
  state=$(sshd_include_state "$1")
  case "$state" in
    ok) return 0 ;;
    shadowed*)
      die "$1 sets ${state#shadowed } before the 'Include /etc/ssh/sshd_config.d/*.conf' line, and sshd keeps the first value it reads: the no-password drop-in would not take effect; refusing instead of installing an SSH password login" ;;
    *) die "$1 has no active 'Include /etc/ssh/sshd_config.d/*.conf' line ($state): the no-password drop-in would not be read; refusing instead of installing an SSH password login" ;;
  esac
}
write_sshd_no_password() { # write_sshd_no_password TARGET -> the binding rule that no user logs in with a password
  local target=$1 dropin
  dropin=$(sshd_no_password_file "$target")
  run mkdir -p "$target/etc/ssh/sshd_config.d"
  # The name starts with 00- deliberately: sshd keeps the FIRST value it reads, so a drop-in that sorts later (the one
  # cloud-init writes, for example) cannot turn password login back on. PermitRootLogin is left at Debian's default.
  printf '%s\n' \
    '# written by install-btrfs.sh (debian-rollback): SSH password login is refused for every user.' \
    '# The name starts with 00- because sshd keeps the FIRST value it reads, so a drop-in that sorts later' \
    '# (cloud-init writes one) cannot turn password login back on. PermitRootLogin stays at Debian default.' \
    'PasswordAuthentication no' \
    'KbdInteractiveAuthentication no' | write_file "$dropin"
  run chmod 644 "$dropin"
  run own_target "$dropin"
}
install_ssh_files() { # install_ssh_files TARGET KEY... (no key, or only empty keys, = no key was asked for)
  local target=$1 key
  local -a keys=()
  shift
  # An empty value is what a caller's unset variable expands to; it is not a key, and it must not create /root/.ssh.
  for key in "$@"; do [ -z "$key" ] || keys+=("$key"); done
  if [ ${#keys[@]} -gt 0 ]; then
    write_root_authorized_keys "$target" "${keys[@]}"
  else
    # No key: the install still succeeds, and says plainly what is (not) possible afterwards.
    echo "install-btrfs: no root SSH key was given: SSH login is impossible until a key is added to /root/.ssh/authorized_keys"
  fi
  # Every install refuses SSH password login for every user, with or without a key.
  [ "$DRY" = 1 ] || require_sshd_include "$target/etc/ssh/sshd_config"
  write_sshd_no_password "$target"
}
# BEGIN hostkey helpers
# The same console marker dr-autoinstall uses (its marker() adds the DR-AUTOINSTALL- prefix), written here because the
# NoCloud seed path runs this script without dr-autoinstall.
marker() { echo "DR-AUTOINSTALL-$*"; }
print_target_hostkeys() { # print_target_hostkeys TARGET -> one DR-AUTOINSTALL-HOSTKEY line per host public key on stdout
  # Every key is checked before the first line is printed: a partially printed set would look like a complete one to
  # whoever pins it from the console. Nothing is printed unless the whole set is pinnable.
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
    type=${line%% *}
    b64=${line#* }
    b64=${b64%% *}   # the comment field is dropped
    [[ "$type $b64" =~ $pub_re ]] \
      || die "the target's host public key $pub is not one OpenSSH public key line (type '$type', no comment); refusing to print a line nobody could pin"
    line=$(marker "HOSTKEY $type $b64")
    [[ "$line" =~ $line_re ]] \
      || die "the marker line built from $pub does not match the host-key line rule: '$line'"
    lines+=("$line")
    [ "$type" != ssh-ed25519 ] || ed25519=1
  done
  [ "$ed25519" = 1 ] \
    || die "the target has no ed25519 host public key (expected $target/etc/ssh/ssh_host_ed25519_key.pub): the console cannot print a pinnable host key"
  for line in "${lines[@]}"; do printf '%s\n' "$line"; done
}
# END hostkey helpers
# END ssh and hostkey helpers

while [ $# -gt 0 ]; do
  case "$1" in
    --device) DEVICE=${2:?}; shift 2 ;;
    --yes) YES=1; shift ;;
    --suite) SUITE=${2:?}; shift 2 ;;
    --mirror) MIRROR=${2:?}; shift 2 ;;
    --security-mirror) SECURITY_MIRROR=${2:?}; shift 2 ;;
    --hostname) HOSTNAME_=${2:?}; shift 2 ;;
    --root-password) ROOTPW=${2:?}; ROOTPW_EXPLICIT=1; shift 2 ;;
    --root-password-hash) ROOTPW_HASH=${2:?}; ROOTPW_EXPLICIT=1; shift 2 ;;   # crypt(3) hash; replaces --root-password
    --root-password-first-boot) ROOTPW_FIRSTBOOT=1; shift ;;
    --root-ssh-authorized-key) ROOT_SSH_KEYS+=("${2:?}"); shift 2 ;;   # one OpenSSH public key for root; repeatable
    --root-gib) ROOT_GIB=${2-}; ROOT_GIB_SET=1; shift 2 ;;   # where the root partition ENDS (GiB); the tail stays unpartitioned. ${2-}: an empty value is a value this script refuses by name below, not an absent one
    --bootloader) BOOTLOADER=${2:?}; shift 2 ;;
    --secure-boot) SECURE_BOOT=1; shift ;;
    --dry-run) DRY=1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done

[ -n "$DEVICE" ] || die "--device is required"
[ "$YES" = 1 ] || die "refusing to wipe $DEVICE without --yes"
case "$BOOTLOADER" in grub|systemd-boot) ;; *) die "--bootloader must be grub or systemd-boot" ;; esac
# Secure Boot can only be honoured with GRUB: this installer builds no signed systemd-boot chain, and a Secure Boot
# firmware starts nothing at the removable-media path unless Microsoft-signed shim is the first stage. Debian does ship
# a signed systemd-boot EFI (`systemd-boot-efi-amd64-signed`) -- it would be the input of a different chain this
# package does not build. Refusing here, before the disk is touched, keeps the choice a decision the caller makes,
# never a fallback this script picks.
[ "$SECURE_BOOT" = 0 ] \
  || [ "$BOOTLOADER" = grub ] \
  || die "--secure-boot needs --bootloader grub; this installer has no signed systemd-boot chain, so --secure-boot and --bootloader systemd-boot cannot both be honoured"
# the same rule dr-plan applies to ROOT_SSH_AUTHORIZED_KEY: this script can also be run by hand, so it validates itself.
# Each occurrence is validated on its own and the value is never echoed back (a key is credential-shaped).
  for key in "${ROOT_SSH_KEYS[@]}"; do
  valid_root_ssh_authorized_key "$key" \
    || die "--root-ssh-authorized-key is not exactly one OpenSSH public key (ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa, one base64 field, optional comment; no options, no quotes, not a private key)"
done
# --root-password-first-boot gives up control of root's password to the first boot, so an explicit password or hash in
# the same command would be silently overridden (or vice versa); refuse instead of choosing for the caller.
[ "$ROOTPW_FIRSTBOOT" = 0 ] \
  || [ "$ROOTPW_EXPLICIT" = 0 ] \
  || die "--root-password-first-boot is exclusive with --root-password and --root-password-hash: give one of them"
# The first-boot password is shown through /run/issue.d above the console login prompt, which agetty reads only from
# util-linux 2.41 (Debian trixie). On any other suite nothing would ever display the password the first boot sets, so the
# mode is refused here, before anything touches a disk, by name. A config password or --root-password(-hash) carries the
# password elsewhere and is allowed with any suite.
[ "$ROOTPW_FIRSTBOOT" = 0 ] || [ "$SUITE" = trixie ] \
  || die "--root-password-first-boot is only supported with --suite trixie: the first-boot password is shown through /run/issue.d above the console login prompt, and agetty reads that directory only from util-linux 2.41 (Debian trixie); SUITE=$SUITE would set a password nothing ever displays. Give --root-password or --root-password-hash instead"
if [ -d "$HERE/files" ]; then
  FILES_PAYLOAD=$HERE/files
elif [ -d "$HERE/../files" ]; then
  FILES_PAYLOAD=$HERE/../files
else
  die "the files/ payload is missing next to the installer or its parent directory"
fi
[ "$DRY" = 1 ] || [ -b "$DEVICE" ] || die "$DEVICE is not a block device"
[ -d /sys/firmware/efi ] || [ "$DRY" = 1 ] || die "not booted in UEFI mode (D4: UEFI only)"
if [ "$DRY" != 1 ]; then
  # Fail closed: every check must positively succeed before anything is wiped.
  DEVICE=$(readlink -f "$DEVICE") || die "cannot resolve $DEVICE"
  [ "$(lsblk -dno TYPE "$DEVICE")" = disk ] || die "$DEVICE is not a whole disk"
  mounts=$(lsblk -nro MOUNTPOINTS "$DEVICE") || die "lsblk failed on $DEVICE; refusing"
  [ -z "${mounts//[[:space:]]/}" ] || die "$DEVICE has mounted filesystems; refusing"
  swaps=$(swapon --noheadings --show=NAME) || die "swapon failed; refusing"
  case "$swaps" in *"$DEVICE"*) die "$DEVICE is in use as swap; refusing" ;; esac
  rootsrc=$(findmnt -no SOURCE /) || die "findmnt / failed; refusing"
  case "$rootsrc" in "$DEVICE"*) die "$DEVICE holds the running root; refusing" ;; esac
fi

# BEGIN root-gib geometry
# The geometry bounds, in one place: dr-plan (iso/dr-plan) declares the same numbers, and this script re-checks them because it
# can also be run by hand and the value it decides is written to a disk.
ROOT_GIB_DEFAULT=10 ; ROOT_GIB_MIN=8 ; ROOT_GIB_ESP_GIB=1 ; ROOT_GIB_TAIL_GIB=4
# Default is a policy choice (the operator's 2026-12-04 geometry: ESP + a small root, the tail left free), not a
# stand-in for a value that exists elsewhere: an explicit value is used or refused, never quietly replaced. `${X:-}`
# would fold a present-but-empty value into "absent" and install a geometry the caller never asked for, so presence is
# tracked separately (--root-gib, or ROOT_GIB in this script's environment) and emptiness is refused below by name.
if [ -n "${ROOT_GIB+x}" ]; then ROOT_GIB_SET=1; else ROOT_GIB_SET=0; fi
[ "$ROOT_GIB_SET" = 1 ] || ROOT_GIB=$ROOT_GIB_DEFAULT
# A whole number of GiB only: "10.5", "10G", "-2", "ten" and "" (an empty --root-gib) are all refused by name.
[[ "$ROOT_GIB" =~ ^[0-9]{1,4}$ ]] \
  || die "ROOT_GIB must be a whole number of GiB (${ROOT_GIB_MIN} GiB up to the device size minus $((ROOT_GIB_ESP_GIB + ROOT_GIB_TAIL_GIB)) GiB); got '$ROOT_GIB'"
ROOT_GIB=$((10#$ROOT_GIB))   # 10# : a leading zero is not an octal prefix, so 010 is ten and not eight
[ "$ROOT_GIB" -ge "$ROOT_GIB_MIN" ] \
  || die "ROOT_GIB=$ROOT_GIB is below the minimum of $ROOT_GIB_MIN GiB: the btrfs root holds the base system and one OS state before debian-install-v2 grows it"
# The device-dependent bound. The size is READ from the device (never assumed from a model name or a listing), and a
# read that fails is a refusal: a geometry whose bounds could not be checked must not be written to a disk.
if [ "$DRY" != 1 ]; then
  dev_bytes=$(blockdev --getsize64 "$DEVICE") \
    || die "cannot read the size of $DEVICE (blockdev --getsize64 failed); refusing to write a geometry whose bounds are unknown"
  [[ "$dev_bytes" =~ ^[0-9]+$ ]] \
    || die "blockdev returned an unreadable size for $DEVICE ('$dev_bytes'); refusing"
  dev_gib=$((dev_bytes / 1073741824))
  max_gib=$((dev_gib - ROOT_GIB_ESP_GIB - ROOT_GIB_TAIL_GIB))
  [ "$max_gib" -ge "$ROOT_GIB_MIN" ] \
    || die "ROOT_GIB needs a target of at least $((ROOT_GIB_MIN + ROOT_GIB_ESP_GIB + ROOT_GIB_TAIL_GIB)) GiB ($ROOT_GIB_ESP_GIB GiB ESP + at least $ROOT_GIB_MIN GiB root + $ROOT_GIB_TAIL_GIB GiB free tail for debian-install-v2); $DEVICE is $dev_gib GiB"
  [ "$ROOT_GIB" -le "$max_gib" ] \
    || die "ROOT_GIB=$ROOT_GIB is above the maximum of $max_gib GiB on $DEVICE ($dev_gib GiB, minus $ROOT_GIB_ESP_GIB GiB ESP, minus $ROOT_GIB_TAIL_GIB GiB free tail for debian-install-v2); it is refused, never shrunk"
else
  # A dry run has no disk to read; say so instead of implying the default was checked against one.
  echo "install-btrfs: dry run: ROOT_GIB=$ROOT_GIB is not checked against a device size" >&2
fi

part() { case "$DEVICE" in *[0-9]) echo "${DEVICE}p$1" ;; *) echo "${DEVICE}$1" ;; esac; }
ESP=$(part 1) ; ROOT=$(part 2)
T=/mnt/drtarget ; TOP=/mnt/drtop
PAYLOAD_ARCHIVE=""
# BEGIN unmount helpers
mounts_left() { # mount points that are $TOP or lie beneath $T, one per line; nonzero when the table cannot be read
  local table line
  # "No match" is an empty answer to a successful question. A mount table that could not be read is a different
  # fact, so the read is checked first and a failure returns nonzero: no caller may report a finished install as
  # verified when nothing was actually looked at.
  table=$(findmnt -rn -o TARGET) || return 1
  while IFS= read -r line; do
    case "$line" in
      "$TOP"|"$TOP"/*|"$T"|"$T"/*) printf '%s\n' "$line" ;;
    esac
  done <<<"$table"
}
unmount_targets() { # unmount the target and the top level; the caller decides what a leftover means
  umount -R "$T" 2>/dev/null || true
  umount "$TOP" 2>/dev/null || true
}
# END unmount helpers
cleanup() { # a failed run must not leave the target mounted (the next run's guard would refuse)
  local rc=$? left
  [ "$DRY" = 1 ] && return 0
  [ -z "$PAYLOAD_ARCHIVE" ] || rm -f -- "$PAYLOAD_ARCHIVE"
  if [ "$rc" != 0 ] && [ -s "$T/debootstrap/debootstrap.log" ]; then
    echo "install-btrfs: failed (rc $rc); tail of debootstrap.log:" >&2
    tail -n 60 "$T/debootstrap/debootstrap.log" >&2 || true
  fi
  unmount_targets
  if left=$(mounts_left); then
    [ -z "$left" ] || printf 'install-btrfs: still mounted after cleanup: %s\n' "$left" >&2
  else
    printf 'install-btrfs: could not read the mount table; the unmount could not be verified\n' >&2
  fi
}
trap cleanup EXIT
DATA_SUBVOLS="@home:/home @root:/root @srv:/srv @www:/var/www @log:/var/log @docker:/var/lib/docker @containers:/var/lib/containers @postgresql:/var/lib/postgresql @mysql:/var/lib/mysql @usr-local:/usr/local"
# the database and container directories must not be copy-on-write
NOCOW="@docker @containers @postgresql @mysql"

# The root partition's END, as GPT's inclusive last sector: exactly ROOT_GIB GiB from the disk start, aligned DOWN
# to the 1 MiB boundary sgdisk aligns the ESP's start to (a whole GiB is always on that boundary, so this is a no-op
# today and keeps the rule honest if the unit ever changes). The START stays "0" (sgdisk's first aligned free sector):
# nothing about this install may move the root's start.
SECTORS_PER_MIB=2048                       # 2048 x 512 B = 1 MiB
SECTORS_PER_GIB=$((1024 * SECTORS_PER_MIB)) # 2097152 x 512 B = 1 GiB
root_end_offset=$((ROOT_GIB * SECTORS_PER_GIB))
root_end_offset=$((root_end_offset / SECTORS_PER_MIB * SECTORS_PER_MIB))   # align down to 1 MiB
ROOT_END_SECTOR=$((root_end_offset - 1))   # the inclusive last sector of p2

run sgdisk --zap-all "$DEVICE"
# p2 ends at ROOT_END_SECTOR and NOTHING is written after it: the tail (ROOT_END_SECTOR+1 .. disk end) stays free
# for debian-install-v2, which grows this root into it and carves the data and swap partitions there. An older form
# `-n2:0:0` (end of disk) left the installer no tail to work with.
run sgdisk -n1:0:+512M -t1:ef00 -c1:ESP -n2:0:"$ROOT_END_SECTOR" -t2:8300 -c2:drroot "$DEVICE"
# END root-gib geometry
run partprobe "$DEVICE"
run udevadm settle
run mkfs.vfat -F32 -n ESP "$ESP"
run mkfs.btrfs -f -L drroot "$ROOT"

run mkdir -p "$TOP" "$T"
run mount "$ROOT" "$TOP"
# The initial state ID records when its Btrfs subvolume is created, not when disk partitioning starts.
STATE_TIMESTAMP=$(date -u +%Y%m%d%H%M%S)
STATE=$(printf '@os-000001-%s-%sZ-install' \
  "${STATE_TIMESTAMP:0:8}" "${STATE_TIMESTAMP:8:6}")
run btrfs subvolume create "$TOP/$STATE"
for sv in $DATA_SUBVOLS; do
  name=${sv%%:*}
  run btrfs subvolume create "$TOP/$name"
  case " $NOCOW " in *" $name "*) run chattr +C "$TOP/$name" ;; esac
done

run mount -o "subvol=$STATE" "$ROOT" "$T"
for sv in $DATA_SUBVOLS; do
  name=${sv%%:*} ; path=${sv##*:}
  run mkdir -p "$T$path"
  run mount -o "subvol=$name" "$ROOT" "$T$path"
done
run mkdir -p "$T/boot/efi" "$T/.top"
run mount -o umask=0077 "$ESP" "$T/boot/efi"

# Disable systemd's stock BLS writer before debootstrap configures systemd-boot and the kernel. Its package
# postinst can call kernel-install during debootstrap, before the dr-state hooks are installed below.
if [ "$BOOTLOADER" = systemd-boot ]; then
  run mkdir -p "$T/etc/kernel/install.d"
  run ln -s /dev/null "$T/etc/kernel/install.d/90-loaderentry.install"
fi

BOOT_PACKAGES=grub-efi-amd64
# bootctl is Debian's `systemd-boot-tools` package, not `systemd`: the booted system needs it for `set-default`/
# `boot-once`/`gen-menu`, and this install needs it for `install-systemd-boot`.
[ "$BOOTLOADER" = systemd-boot ] && BOOT_PACKAGES=systemd-boot,systemd-boot-efi,systemd-boot-tools
# Secure Boot: Debian's signed first stage is shim (`shim-signed`, which ships /usr/lib/shim/shimx64.efi.signed) and
# its signed second stage is `grub-efi-amd64-signed` (/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed). The
# unsigned `grub-efi-amd64` is NOT installed on this chain: it is what grub-mkimage would come from, and this chain
# copies the two signed bytes dr-state finds on the target instead. This is a second list, never a replacement for
# the unsigned one above.
if [ "$SECURE_BOOT" = 1 ]; then BOOT_PACKAGES=grub-efi-amd64-signed,shim-signed; fi
# python3-cffi-backend is named explicitly because cloud-init -> python3-oauthlib -> python3-cryptography needs the python3-cffi-backend-api-min and python3-cffi-backend-api-max virtual packages, which only the real package provides; debootstrap does not reliably choose a real package reached only through a virtual Provides: (same reason dbus is spelled out).
run debootstrap --include=linux-image-amd64,"$BOOT_PACKAGES",btrfs-progs,initramfs-tools,systemd-sysv,dbus,dbus-user-session,libpam-systemd,python3,python3-cffi-backend,openssh-server,cloud-init,sudo,locales,ifupdown,isc-dhcp-client,dosfstools,ca-certificates "$SUITE" "$T" "$MIRROR"
# cloud-init is in the list for one reason: the provider/host-owner runs debian-install-v2 afterwards, from its own
# repository, the way a netcup image is installed and then v2 is started (PLAN-2026-12-04-layout §0 answer 7). v2 needs
# /usr/bin/cloud-init (`cloud-init clean` at the end of stage2, `_cloud_init_cleanup`) and delivers its own work as this
# system's first-boot seed. cloud-initramfs-growroot is deliberately NOT included: the root partition's size is decided
# here and later by v2 (`_configure_root_cap_boot_guards` writes its own 99-debian-install-v2-root-cap.cfg on a capped
# root), never by a hook that grows the root on a boot.
# dbus, dbus-user-session and libpam-systemd are named explicitly: an installed system without them leaves
# systemd-logind inactive ("skipped, no trigger condition checks were met"), so an ACPI power-button press does
# nothing. debootstrap does not reliably choose among alternative dependencies, so the D-Bus side is spelled out.

# BEGIN target tool helpers
# The two bytes Debian signs, on the target: shim's first stage and the GRUB it hands over to. dr-state's signed
# branch copies exactly these, so their paths are named here and in the completeness refusal as the same two facts.
SIGNED_SHIM_SOURCE=/usr/lib/shim/shimx64.efi.signed
SIGNED_GRUB_SOURCE=/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed
target_has() { # target_has PROGRAM -> 0 when the target installs it in one of PATH's directories
  local program=$1 dir
  for dir in usr/local/sbin usr/local/bin usr/sbin usr/bin sbin bin; do
    [ -x "$T/$dir/$program" ] && return 0
  done
  return 1
}
target_tools_for() { # target_tools_for BOOTLOADER SECURE_BOOT -> every program dr-state runs for that backend
  case "$1" in
    # The signed chain runs no grub-mkimage: dr-state copies the two signed stages, and grub-editenv still writes the
    # environment. The unsigned chain builds its image and needs grub-mkimage.
    grub) if [ "${2:-0}" = 0 ]; then echo "grub-mkimage grub-editenv"; else echo "grub-editenv"; fi ;;
    systemd-boot) echo "bootctl" ;;
    *) return 1 ;;
  esac
}
# END target tool helpers

if [ "$DRY" != 1 ]; then
  # Fail with the missing program named, before dr-state reports an exec failure from inside the chroot.
  for tool in $(target_tools_for "$BOOTLOADER" "$SECURE_BOOT"); do
    target_has "$tool" \
      || die "the target has no $tool after debootstrap; the $BOOTLOADER bootloader cannot be installed or refreshed"
  done
  # The signed chain copies these two files, so a missing one is named here and not left to a chroot copy failure.
  if [ "$SECURE_BOOT" = 1 ]; then
    for signed_file in $SIGNED_SHIM_SOURCE $SIGNED_GRUB_SOURCE; do
      [ -f "$T$signed_file" ] \
        || die "the target has no $signed_file after debootstrap; the signed Secure Boot chain cannot be installed without it"
    done
  fi
fi

if [ "$BOOTLOADER" = systemd-boot ] && [ "$DRY" != 1 ]; then
  bls_override="$T/etc/kernel/install.d/90-loaderentry.install"
  [ -L "$bls_override" ] && [ "$(readlink "$bls_override")" = /dev/null ] \
    || die "the systemd-boot BLS writer override did not survive debootstrap"
fi

if [ "$DRY" != 1 ]; then
  RUUID=$(blkid -s UUID -o value "$ROOT")
  EUUID=$(blkid -s UUID -o value "$ESP")
else
  RUUID="ROOT-UUID" ; EUUID="ESP-UUID"
fi

# one option set for every mount of the filesystem: btrfs keeps mount options per superblock.
#
# user_subvol_rm_allowed (IC-M1b): btrfs applies it per SUPERBLOCK, so declaring it on any one
# mount of this filesystem is enough -- the CoW mount inherits it, and so does every bind mount
# under it. It is what lets an unprivileged user delete a subvolume it created, which the CoW
# consumers (vm-lab snapshots, per-user roots) require; without it a non-root `btrfs subvolume
# delete` returns EPERM and every snapshot teardown has to escalate to root.
# See mdt-cockpit/docs/BTRFS-COW.md ("filesystem-wide option ... the container's bind mount
# inherits it") and host-setup/scripts/mdt-cow-selfcheck.sh, whose behavioural oracle is exactly
# "a non-root user deletes a subvolume it created".
OPTS=defaults,noatime,compress=zstd:1,user_subvol_rm_allowed
fstab=$(
  echo "# generated by install-btrfs.sh; root is chosen by the boot menu (rootflags=subvol=)"
  echo "UUID=$RUUID / btrfs $OPTS 0 0"
  for sv in $DATA_SUBVOLS; do
    name=${sv%%:*} ; path=${sv##*:}
    echo "UUID=$RUUID $path btrfs $OPTS,subvol=$name 0 0"
  done
  echo "UUID=$RUUID /.top btrfs $OPTS,subvolid=5 0 0"
  echo "UUID=$EUUID /boot/efi vfat umask=0077 0 1"
)
write_file() { # write_file PATH (content on stdin); shows it instead in a dry run
  if [ "$DRY" = 1 ]; then cat; else cat >"$1"; fi
}
echo "$fstab" | write_file "$T/etc/fstab"
echo "$HOSTNAME_" | write_file "$T/etc/hostname"
printf '127.0.0.1 localhost\n127.0.1.1 %s\n' "$HOSTNAME_" | write_file "$T/etc/hosts"
# security and point-release updates: debootstrap configures only the base suite, so a fresh install would miss
# kernel and security updates (found in run 2: the target had kernel 6.12.107 while the mirror offered newer ones)
printf 'deb %s %s-updates main\ndeb %s %s-security main\n' "$MIRROR" "$SUITE" "$SECURITY_MIRROR" "$SUITE" \
  | write_file "$T/etc/apt/sources.list.d/dr-updates.list"
# DHCP on the first NIC through ifupdown + isc-dhcp-client (dhclient writes resolv.conf). The menu passes
# net.ifnames=0 so the NIC is always eth0. `auto` makes networking.service own interface startup rather than launching
# a second ifup from a hotplug unit. Cloud-init user-data remains enabled, but ifupdown owns network configuration.
# (systemd-resolved failed to configure inside the debootstrap chroot in run 2a, see RESULTS; networkd/resolved is the
# better product answer and stays an open item.)
# BEGIN network boot policy
DHCP_INTERFACES=etc/network/interfaces.d/eth0
DHCP_CLIENT_CFG=etc/dhcp/dhclient.conf
DHCP_WAIT_ONLINE_CFG=etc/default/networking
NETWORKING_DROPIN=etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf
WAIT_ONLINE_DROPIN=etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf
install_network_boot_policy() { # install_network_boot_policy TARGET
  local target=$1
  local dhcp_window=15 networking_margin=5 networking_timeout wait_online_timeout=5
  networking_timeout=$((dhcp_window + networking_margin))
  run mkdir -p "$target/$(dirname "$DHCP_INTERFACES")" "$target/$(dirname "$DHCP_CLIENT_CFG")" \
    "$target/$(dirname "$DHCP_WAIT_ONLINE_CFG")" \
    "$target/$(dirname "$NETWORKING_DROPIN")" \
    "$target/$(dirname "$WAIT_ONLINE_DROPIN")"
  printf 'auto eth0\niface eth0 inet dhcp\n' | write_file "$target/$DHCP_INTERFACES"
  run chmod 644 "$target/$DHCP_INTERFACES"
  run own_target "$target/$DHCP_INTERFACES"
  # Trixie's isc-dhcp-client reads /etc/dhcp/dhclient.conf directly; it has no conf.d include. Preserve the package's
  # hostname, request, route and other directives, replacing only active timeout/retry statements with this policy.
  # The 15-second client values and 20-second networking.service TimeoutStartSec form a foreground boot budget, not a
  # guarantee that DHCP will continue retrying if systemd hits the service timeout.
  if [ "$DRY" = 1 ]; then
    printf '%s\n' '# BEGIN install-btrfs.sh dhclient timers' "timeout ${dhcp_window};" "retry ${dhcp_window};" \
      '# END install-btrfs.sh dhclient timers' | write_file "$target/$DHCP_CLIENT_CFG"
  else
    [ -f "$target/$DHCP_CLIENT_CFG" ] \
      || die "Debian did not install /$DHCP_CLIENT_CFG with isc-dhcp-client; refusing to replace the package configuration"
    local dhclient_cfg_tmp
    dhclient_cfg_tmp=$(mktemp "$target/$(dirname "$DHCP_CLIENT_CFG")/.dr189-dhclient.conf.XXXXXX") \
      || die "cannot prepare a preserved /$DHCP_CLIENT_CFG update"
    if ! awk '
      /^[[:space:]]*# BEGIN install-btrfs.sh dhclient timers[[:space:]]*$/ { managed = 1; next }
      managed {
        if ($0 ~ /^[[:space:]]*# END install-btrfs.sh dhclient timers[[:space:]]*$/) managed = 0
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
    if ! printf '%s\n%s\n%s\n%s\n' '# BEGIN install-btrfs.sh dhclient timers' \
      "timeout ${dhcp_window};" "retry ${dhcp_window};" '# END install-btrfs.sh dhclient timers' >>"$dhclient_cfg_tmp"; then
      rm -f -- "$dhclient_cfg_tmp"
      die "cannot append the managed timers to /$DHCP_CLIENT_CFG"
    fi
    if ! mv -- "$dhclient_cfg_tmp" "$target/$DHCP_CLIENT_CFG"; then
      rm -f -- "$dhclient_cfg_tmp"
      die "cannot install the preserved /$DHCP_CLIENT_CFG update"
    fi
  fi
  run chmod 644 "$target/$DHCP_CLIENT_CFG"
  run own_target "$target/$DHCP_CLIENT_CFG"
  # The provider polls ifquery --state, so it checks whether ifupdown configured the interface, not whether a route
  # exists or how long DHCP may take. This is five poll iterations, not a wall-clock limit if ifquery itself blocks.
  if [ "$DRY" = 1 ]; then
    printf '%s\n' '# BEGIN install-btrfs.sh wait-online' "WAIT_ONLINE_TIMEOUT=${wait_online_timeout}" \
      '# END install-btrfs.sh wait-online' | write_file "$target/$DHCP_WAIT_ONLINE_CFG"
  else
    [ -f "$target/$DHCP_WAIT_ONLINE_CFG" ] \
      || die "Debian did not install /$DHCP_WAIT_ONLINE_CFG with ifupdown; refusing to replace the package configuration"
    local wait_online_cfg_tmp
    wait_online_cfg_tmp=$(mktemp "$target/$(dirname "$DHCP_WAIT_ONLINE_CFG")/.dr189-networking.XXXXXX") \
      || die "cannot prepare a preserved /$DHCP_WAIT_ONLINE_CFG update"
    if ! awk '
      /^[[:space:]]*# BEGIN install-btrfs.sh wait-online[[:space:]]*$/ { managed = 1; next }
      managed {
        if ($0 ~ /^[[:space:]]*# END install-btrfs.sh wait-online[[:space:]]*$/) managed = 0
        next
      }
      { print }
      END { if (managed) exit 2 }
    ' "$target/$DHCP_WAIT_ONLINE_CFG" >"$wait_online_cfg_tmp"; then
      rm -f -- "$wait_online_cfg_tmp"
      die "cannot parse the existing /$DHCP_WAIT_ONLINE_CFG while preserving its unrelated directives"
    fi
    if ! printf '%s\n%s\n%s\n' '# BEGIN install-btrfs.sh wait-online' \
      "WAIT_ONLINE_TIMEOUT=${wait_online_timeout}" '# END install-btrfs.sh wait-online' >>"$wait_online_cfg_tmp"; then
      rm -f -- "$wait_online_cfg_tmp"
      die "cannot append the managed timeout to /$DHCP_WAIT_ONLINE_CFG"
    fi
    if ! mv -- "$wait_online_cfg_tmp" "$target/$DHCP_WAIT_ONLINE_CFG"; then
      rm -f -- "$wait_online_cfg_tmp"
      die "cannot install the preserved /$DHCP_WAIT_ONLINE_CFG update"
    fi
  fi
  run chmod 644 "$target/$DHCP_WAIT_ONLINE_CFG"
  run own_target "$target/$DHCP_WAIT_ONLINE_CFG"
  printf '%s\n' '[Service]' "TimeoutStartSec=${networking_timeout}s" 'TimeoutStopSec=2s' \
    | write_file "$target/$NETWORKING_DROPIN"
  run chmod 644 "$target/$NETWORKING_DROPIN"
  run own_target "$target/$NETWORKING_DROPIN"
  # After= waits for networking.service to finish, including when it failed; it does not require success. The provider
  # therefore checks ifquery state only after the foreground startup attempt completed.
  printf '%s\n' '[Unit]' 'After=networking.service' | write_file "$target/$WAIT_ONLINE_DROPIN"
  run chmod 644 "$target/$WAIT_ONLINE_DROPIN"
  run own_target "$target/$WAIT_ONLINE_DROPIN"
  run chroot "$target" systemctl enable ifupdown-wait-online.service
}
# END network boot policy
install_network_boot_policy "$T"

# Which boot chain this target carries, recorded once at install time so a reader (and a later operator) never has to
# infer it from what happens to be in /usr/lib after an upgrade. `signed-shim` is the Secure Boot chain (shim +
# signed GRUB), `os` the unsigned grub-mkimage image this installer has always written.
if [ "$SECURE_BOOT" = 1 ]; then BOOT_CHAIN=signed-shim; else BOOT_CHAIN=os; fi
echo "$BOOT_CHAIN" | write_file "$T/etc/dr-boot-chain"
run chmod 644 "$T/etc/dr-boot-chain"
# The signed GRUB image carries /EFI/debian as its embedded prefix, so the firmware chain reads
# EFI/debian/grub.cfg and nothing the installer alone could put there would run: that stub is what hands over to the
# menu dr-state owns and regenerates (EFI/dr/grub.cfg). Written here, where the ESP UUID is a known fact, and only on
# this chain: an unsigned image needs no stub. The search names the ESP by UUID, never by label (two disks on one host
# can both carry the installer's label) and never by partition number.
if [ "$SECURE_BOOT" = 1 ]; then
  run mkdir -p "$T/boot/efi/EFI/debian"
  printf 'search --no-floppy --fs-uuid --set=root %s\nconfigfile /EFI/dr/grub.cfg\n' "$EUUID" \
    | write_file "$T/boot/efi/EFI/debian/grub.cfg"
  run chmod 644 "$T/boot/efi/EFI/debian/grub.cfg"
fi

# BEGIN payload-copy helpers
payload_members() ( # payload_members SOURCE TARGET: NUL-delimited archive members
  local source=$1 target=$2 child relative
  cd "$source" || return
  shopt -s dotglob nullglob
  for child in *; do
    if [ ! -d "$child" ] || [ -L "$child" ]; then
      printf '%s\0' "$child"
      continue
    fi
    # Do not archive existing destination directories: tar may change their owner or mode. Descendants still get
    # copied, so /usr/local itself and Debian's pre-existing 2775 root:staff directory stay untouched.
    find "$child" -mindepth 1 -print0 |
      while IFS= read -r -d '' relative; do
        case "$relative" in
          __pycache__|__pycache__/*|*/__pycache__|*/__pycache__/*|*.pyc|*.pyo)
            continue
            ;;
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
    case "/$member/" in
      */__pycache__/*) return 0 ;;
    esac
    case "$member" in
      *.pyc|*.pyo) return 0 ;;
    esac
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
      while IFS= read -r -d '' member; do
        printf '+ payload %s/%s\n' "$target" "$member" >&2
      done || return
    extract_files_payload "$target" "$archive"
    return
  fi

  PAYLOAD_ARCHIVE=$(mktemp) || return
  files_payload_archive "$source" "$target" "$PAYLOAD_ARCHIVE" || return
  extract_files_payload "$target" "$PAYLOAD_ARCHIVE" || return
  rm -f -- "$PAYLOAD_ARCHIVE" || return
  PAYLOAD_ARCHIVE=""
}
# END payload-copy helpers

install_files_payload "$FILES_PAYLOAD/usr" "$T/usr"
run mount --bind /dev "$T/dev"
run mount --bind /proc "$T/proc"
run mount --bind /sys "$T/sys"
run mount --bind /sys/firmware/efi/efivars "$T/sys/firmware/efi/efivars" || true

chroot_run() { run chroot "$T" "$@"; }
# BEGIN first-boot password helpers
# Only --root-password-first-boot installs these; in every other mode root's password is set here as before.
FIRSTBOOT_FLAG=etc/dr-firstboot-password.pending
FIRSTBOOT_SCRIPT=usr/local/sbin/dr-firstboot-password
FIRSTBOOT_UNIT=etc/systemd/system/dr-firstboot-password.service
FIRSTBOOT_PROFILE=etc/profile.d/dr-firstboot-password.sh
# root's password hash for "no password at all": nothing can be typed, the first boot sets it. `!` is what shadow
# reads as "locked" for every PAM password check, so no console or SSH login can authenticate until then.
FIRSTBOOT_LOCKED_HASH='!'
install_first_boot_password() { # install_first_boot_password TARGET
  local target=$1
  # The flag, the generated password's only output channel and the shadow entry all live in the installed state (or in
  # /run), so a rollback to a state from before the first boot makes the next boot generate a new password. The flag is
  # removed by the first interactive root login (see the profile.d hook below), not by the generator: until that login
  # every boot makes and shows a new password, so a reboot before the login cannot leave a machine with no way in.
  run mkdir -p "$target/$(dirname "$FIRSTBOOT_FLAG")" "$target/$(dirname "$FIRSTBOOT_SCRIPT")" \
    "$target/$(dirname "$FIRSTBOOT_UNIT")" "$target/$(dirname "$FIRSTBOOT_PROFILE")"
  printf '%s\n' "# written by install-btrfs.sh (debian-rollback): the first boot sets the root password and shows it." \
    '# The flag is removed by the first INTERACTIVE ROOT login (/etc/profile.d/dr-firstboot-password.sh), not by the' \
    '# generator, so until that login every boot makes and shows a new password. The flag lives in the root state, so' \
    '# a rollback to a state from before the first root login generates a new password on the next boot.' \
    'Set by install-btrfs.sh --root-password-first-boot.' | write_file "$target/$FIRSTBOOT_FLAG"
  run chmod 600 "$target/$FIRSTBOOT_FLAG"
  # The generator ships INSIDE this installer rather than as a files/ payload member: the files/ tree is the installed
  # runtime payload whose every member the acceptance driver (poc/dr-serial.py) verifies, and a console-side helper
  # does not belong in it. One place holds the bytes, and this function writes them verbatim.
  if [ "$DRY" = 1 ]; then
    echo "+ write the first-boot generator to $target/$FIRSTBOOT_SCRIPT (embedded in install-btrfs.sh)" >&2
    echo "+ chmod 755 $target/$FIRSTBOOT_SCRIPT" >&2
  else
    cat >"$target/$FIRSTBOOT_SCRIPT" <<'DR_FIRSTBOOT_SCRIPT_HEREDOC'
#!/bin/sh
# dr-firstboot-password: give root a password on the first boot of a system installed with
# `install-btrfs.sh --root-password-first-boot`, and show it once above the console login prompt.
#
# The installer leaves root's password locked ('!') and writes the flag /etc/dr-firstboot-password.pending. Its unit
# dr-firstboot-password.service (oneshot, before getty-pre.target) runs this script, which generates 12 characters from
# A-Z0-9, writes them to /run/issue.d/50-dr-root-password.issue (0600; agetty prints every *.issue file there above the
# login prompt), and sets the password with chpasswd on STDIN. Any failure removes the issue file, KEEPS the flag and
# exits non-zero, so the next boot tries again. The password never reaches stdout, stderr, the journal, an argument list
# or another file; this script does not use `set -x`.
#
# The flag is NOT removed here. Until the first interactive root login (the profile.d hook removes the flag and the issue
# file) every boot makes and shows a NEW password, so a reboot or a power cut before that login can never leave a
# machine with no password to read. One consequence: the password above the login prompt belongs to the boot that
# printed it, and a further boot replaces it - including one that was set another way (`ssh -t root@host passwd`,
# `chpasswd`, automation), which is why an operator logs in interactively first.
#
# The flag and the shadow entry both live in the root state, so a rollback to a state from before the first root login
# makes the next boot generate a new password. Until the first boot has set one, only a baked SSH key gets in: root's
# password is locked, so the console prompts but nothing typed there authenticates yet.
#
# Offline test hook: DR_FIRSTBOOT_ROOT prefixes every path this script reads or writes (its flag and /run/issue.d), and
# `chpasswd` is looked up on PATH, so a test runs this file as an unprivileged user against a temporary tree with a
# stubbed chpasswd and never touches this machine's /etc, shadow or /run. Unset (the default) means the running system.
set -u   # not -e: every step is checked, because a failure must undo what was already written
umask 077

ROOT=${DR_FIRSTBOOT_ROOT:-}
FLAG=$ROOT/etc/dr-firstboot-password.pending
ISSUE_DIR=$ROOT/run/issue.d
ISSUE=$ISSUE_DIR/50-dr-root-password.issue

fail() { # fail MESSAGE: show nothing on the console, leave the flag for the next boot, exit non-zero
  rm -f -- "$ISSUE" 2>/dev/null || true
  echo "dr-firstboot-password: $*" >&2
  exit 1
}

[ -f "$FLAG" ] || fail "the first-boot flag $FLAG is missing; nothing to do (root's password stays locked)"

# 12 characters from A-Z0-9 out of /dev/urandom. `head` closes the pipe early, which ends the generator with SIGPIPE;
# the length is verified instead of trusting that.
password=$( (head -c 4096 /dev/urandom || true) | tr -dc 'A-Z0-9' | head -c 12) || true
[ "${#password}" = 12 ] || fail "cannot generate a 12-character password from /dev/urandom (got ${#password} characters)"

command -v chpasswd >/dev/null 2>&1 || fail "chpasswd is not installed; root's password stays locked"

mkdir -p -- "$ISSUE_DIR" || fail "cannot create $ISSUE_DIR"
# agetty reads the directory, so it must be traversable: the umask would make it 0700, and a directory agetty cannot
# enter is one it cannot read.
chmod 755 -- "$ISSUE_DIR" || fail "cannot set 0755 on $ISSUE_DIR"
# Written before the password is set: agetty prints it above the login prompt of the next console, and a failure below
# removes it again. umask 077 makes it 0600 from creation; the chmod states that the mode is intended, not inherited.
printf '%s\n%s\n' \
  'This is the root password of the installed system (generated on the first boot):' \
  "$password" >"$ISSUE" || fail "cannot write $ISSUE"
chmod 600 -- "$ISSUE" || fail "cannot set 0600 on $ISSUE"

# The password travels on STDIN only: chpasswd is the one consumer, and it is never an argument, a log line or a file.
printf 'root:%s\n' "$password" | chpasswd || fail "chpasswd failed; the password was not set"

# The issue file and the flag stay: agetty shows the password until the first interactive root login (the profile.d
# hook removes both), and the flag keeps the generator repeating on every boot until that login.
exit 0
DR_FIRSTBOOT_SCRIPT_HEREDOC
    chmod 755 "$target/$FIRSTBOOT_SCRIPT" || return 1
  fi
  printf '%s\n' \
    '[Unit]' \
    'Description=debian-rollback: generate the root password on the first boot and show it on the console' \
    'ConditionPathExists=/'"$FIRSTBOOT_FLAG" \
    'Wants=getty-pre.target' \
    'Before=getty-pre.target' \
    '' \
    '[Service]' \
    'Type=oneshot' \
    'ExecStart=/'"$FIRSTBOOT_SCRIPT" \
    '' \
    '[Install]' \
    'WantedBy=multi-user.target' | write_file "$target/$FIRSTBOOT_UNIT"
  run chmod 644 "$target/$FIRSTBOOT_UNIT"
  # POSIX sh and SOURCED: /etc/profile runs `. $i` for every /etc/profile.d/*.sh, so this file must never call `exit`
  # (nor `return`) at top level: that would end the login shell of every user, root's and everyone else's. It shares the
  # login shell's variables, so it must not leave any behind either: every name it uses is `_dr_`-prefixed and unset
  # before it ends, and the three paths are built inline from DR_FIRSTBOOT_ROOT instead of from variables. A plain
  # ROOT/ISSUE/FLAG would be handed to every script that sources /etc/profile, and an exported ROOT would reach its
  # children. It acts only in an INTERACTIVE ROOT shell and only when the issue file exists, and then removes the issue
  # file and the flag, so the password stops being advertised and the next boot keeps the password it already set.
  # DR_FIRSTBOOT_ROOT is the same offline test hook the generator carries: `${DR_FIRSTBOOT_ROOT:-}` is safe under
  # `set -u`, and a test sources this file against a temporary tree instead of this machine's /etc and /run. Unset (the
  # default, every installed system) means the real paths.
  # shellcheck disable=SC2016  # the single-quoted lines are the profile.d file's literal text, never expansions here
  printf '%s\n' \
    '#!/bin/sh' \
    '# written by install-btrfs.sh (debian-rollback): the first interactive root login removes the shown root password.' \
    '# This file is SOURCED by /etc/profile, so it must never exit or return: it would end every user'\''s login shell.' \
    '# It must not change the sourcing shell either: every name it uses is _dr_-prefixed and unset at the end.' \
    '_dr_issue="${DR_FIRSTBOOT_ROOT:-}/run/issue.d/50-dr-root-password.issue"' \
    '_dr_flag="${DR_FIRSTBOOT_ROOT:-}/etc/dr-firstboot-password.pending"' \
    'if [ "$(id -u)" = 0 ] && [ -f "$_dr_issue" ]; then' \
    '  case $- in *i*) rm -f -- "$_dr_issue" "$_dr_flag" 2>/dev/null || true ;; esac' \
    'fi' \
    'unset _dr_issue _dr_flag' | write_file "$target/$FIRSTBOOT_PROFILE"
  run chmod 644 "$target/$FIRSTBOOT_PROFILE"
  run chroot "$target" systemctl enable dr-firstboot-password.service
}
# END first-boot password helpers
# BEGIN cloud-init identity
# cloud-init is installed in the target for a LATER debian-install-v2 run, and it still runs on EVERY boot of this system
# - including the first one, with no seed attached. So DR-154's four values are written here instead of being left at
# cloud-init's defaults, and the datasources are narrowed to the one a USB stick can serve.
CLOUD_CFG=etc/cloud/cloud.cfg.d/99-dr.cfg
CLOUD_INIT_NETWORK_DROPIN=etc/systemd/system/cloud-init-network.service.d/10-dr-network-timeout.conf
CLOUD_REPORT_SCRIPT=usr/local/sbin/dr-cloud-init-seed-report
CLOUD_REPORT_UNIT=etc/systemd/system/dr-cloud-init-seed-report.service
install_cloud_init_identity() { # install_cloud_init_identity TARGET
  local target=$1
  run mkdir -p "$target/etc/cloud/cloud.cfg.d" "$target/$(dirname "$CLOUD_REPORT_SCRIPT")" \
    "$target/$(dirname "$CLOUD_REPORT_UNIT")" "$target/$(dirname "$CLOUD_INIT_NETWORK_DROPIN")"
  # Why each value is what it is. A value left out here is cloud-init's default, and that default is the defect DR-154
  # exists to prevent:
  #   ssh_deletekeys: false  the host public keys were printed at the end of this install and pinned beside the image
  #                          (DR-AUTOINSTALL-HOSTKEY, DR-147). cloud-init's default (true) regenerates them on the first
  #                          boot, which makes every pin stale and a recorded host unverifiable.
  #   ssh_pwauth: false      no user logs in with a password over SSH. The installer also writes
  #                          /etc/ssh/sshd_config.d/00-dr-no-password.conf, which sorts FIRST and sshd keeps the first
  #                          value it reads (DR-150), so the installer's rule wins either way; these two now AGREE.
  #   disable_root: true     root is reachable by the baked key(s) and the console, not by SSH.
  #   system_info.default_user  Debian's OWN packaged cloud.cfg already carries this block: `name: debian`,
  #                          `lock_passwd: True`, `shell: /bin/bash`, the nine `groups` Debian names, `gecos: Debian` and
  #                          `sudo: ["ALL=(ALL) NOPASSWD:ALL"]`. The three values written below RESTATE it rather than
  #                          inherit it (a file in cloud.cfg.d is merged ahead of cloud.cfg, so this file's block wins), and
  #                          they are pinned for three reasons: the account is named 'debian' (the distro's own naming);
  #                          its password is locked (the SOLE producer of a password is the first-boot generator, DR-154);
  #                          and its shell is bash, because /etc/profile.d/dr-firstboot-password.sh is sourced by
  #                          /etc/profile in every login shell and no user may be handed a shell the installed login files
  #                          could break.
  #                          THIS BLOCK SETS THESE THREE KEYS AND NOTHING ELSE, which poc/test-install-btrfs-cloud-init.sh
  #                          asserts by counting them, so a fourth key cannot be added silently. Debian's own two values
  #                          therefore survive unchanged: the gecos `Debian` (the distro's naming, not a foreign one) and
  #                          the sudo rule `ALL=(ALL) NOPASSWD:ALL`.
  #                          cloud-init's write_sudo_rules builds each line as '<the account being created> <rule>' and
  #                          writes /etc/sudoers.d/90-cloud-init-users. The account being created here is Debian's own
  #                          'debian' (the name above), so the source reading is that the rule names 'debian'; but that
  #                          file has never been read on a booted target, so which account a passwordless sudo grants is
  #                          UNPROVEN (DR-183, parked for that one observation). The rule itself is settled: this install
  #                          adheres to Debian's cloud-image defaults, so no `sudo: false` and no rule of ours is added.
  #                          Read the file there (and `sudo -l -U debian`) before changing either default.
  #   datasource_list        NoCloud is a LABEL on a local medium, so the datasource search never asks a metadata service
  #                          over the network; `None` last ends the search after it, so a seedless boot records "no
  #                          datasource" instead of walking to EC2/OpenStack with their timeouts. `bootcmd` is the
  #                          cloud-init-local stage (`cloud-init-local.service`, before network-pre.target). The
  #                          cloud-init's network configuration is disabled because this image configures eth0 through
  #                          ifupdown; it does not disable datasource discovery or user-data. ifupdown's
  #                          network-online provider is enabled, and cloud-init-network.service receives its own finite
  #                          fallback timeout. Local NoCloud steps can run offline; a network-dependent seed step must
  #                          implement its own readiness and retry contract rather than assuming an IPv4 lease.
  #   growpart/resize_rootfs  the root's size is this installer's and later debian-install-v2's decision. v2 writes its
  #                          own stricter 99-debian-install-v2-root-cap.cfg on a capped root; these two keys agree.
  #   manual_cache_clean     after v2's stage2 runs `cloud-init clean` the cache is gone; a medium still attached is a
  #                          LOCAL medium and is read again on a plain reboot without rediscovery.
  write_file "$target/$CLOUD_CFG" <<'DR_CLOUD_CFG_HEREDOC'
# written by install-btrfs.sh (debian-rollback): the cloud-init identity contract of the installed system.
#
# debian-install-v2 - or any other customScript the provider/host-owner starts - arrives as this system's FIRST-BOOT
# seed, from a NoCloud medium labelled CIDATA. cloud-init is installed and runs on every boot even when no seed is
# attached: with no seed it does nothing, records that it found no datasource, and dr-cloud-init-seed-report prints
# one console line saying so (a missing stick can then be told from a slow boot). The image itself contains nothing
# of debian-install-v2: no template, no branch, no repository URL.
#
# The four identity values belong to this file and are NOT cloud-init defaults; leaving one out is the defect DR-154
# exists to prevent:
#   ssh_deletekeys: false  keeps the host keys this install printed and DR-AUTOINSTALL-HOSTKEY pinned (DR-147)
#   ssh_pwauth: false      agrees with /etc/ssh/sshd_config.d/00-dr-no-password.conf, which sorts first (DR-150)
#   disable_root: true     root is reachable by the baked key(s) and the console, not by SSH password login
#   system_info.default_user  a named account, locked password, bash login shell (see install-btrfs.sh for why)
ssh_deletekeys: false
ssh_pwauth: false
disable_root: true
system_info:
  default_user:
    name: debian
    lock_passwd: true
    shell: /bin/bash
# NoCloud is a LABEL on a local medium: no metadata service is searched over the network, and None last stops the search
# and records the miss. `bootcmd` is the cloud-init-local stage (`cloud-init-local.service`, before network-pre.target).
# Cloud-init leaves interface configuration to ifupdown; datasource discovery and seed user-data remain enabled. The
# enabled ifupdown network-online provider checks the configured interface after networking.service, and
# cloud-init-network.service has a finite fallback
# timeout. A seed's config stage and runcmd stay in the pipeline.
datasource_list: [ NoCloud, None ]
# Network configuration belongs to ifupdown (auto eth0 plus isc-dhcp-client), not cloud-init's fallback activator.
network: {config: disabled}
# The root partition is sized by this installer and later by debian-install-v2, never grown on a boot.
growpart: {mode: off}
resize_rootfs: false
# A medium that is still attached after `cloud-init clean` is local and needs no rediscovery to be read again.
manual_cache_clean: true
DR_CLOUD_CFG_HEREDOC
  run chmod 644 "$target/$CLOUD_CFG"
  run own_target "$target/$CLOUD_CFG"
  # network-online.target still gates cloud-config.service. The networking.service cap is 20 seconds; after it
  # completes, the five-iteration ifupdown provider poll and the 12-second cloud-init-network.service start timer can
  # overlap. The nominal foreground boot budget on these paths is about 20 + max(5,12) = 32 seconds, before other boot
  # work. After= waits for completion, not success. The cloud-init-network timer starts only when that unit starts and
  # can interrupt seed processing if it expires; it does not administratively disable cloud-init.
  printf '%s\n' '[Service]' 'TimeoutStartSec=12s' 'TimeoutStopSec=2s' \
    | write_file "$target/$CLOUD_INIT_NETWORK_DROPIN"
  run chmod 644 "$target/$CLOUD_INIT_NETWORK_DROPIN"
  run own_target "$target/$CLOUD_INIT_NETWORK_DROPIN"
  # This one-shot reports the datasource decision after cloud-init-local publishes it. A seedless boot may not run that
  # producer at all; the report still starts and emits a truthful "no result published" line rather than staying silent.
  write_file "$target/$CLOUD_REPORT_SCRIPT" <<'DR_CLOUD_REPORT_HEREDOC'
#!/bin/sh
# dr-cloud-init-seed-report: print ONE line saying what cloud-init did with this boot's seed, or that it found none.
#
# The installed system carries cloud-init and boots with no seed attached: cloud-init exits 0, records that no
# datasource was found, and does nothing else. An operator who forgot the stick after the install must be able to read
# that here instead of waiting at a bare prompt, and a slow boot must not read as a missing stick. Three states:
#   * cloud-id names a datasource: it was used, and the seed's own output is the interesting one;
#   * cloud-id says none (or is empty): cloud-init searched and found no seed;
#   * no result file at all: cloud-init-local did not publish a datasource decision. This can happen when the
#     seedless-boot generator omits that producer; it is not reported as a successful datasource search.
#
# The report is ordered after cloud-init-local.service, the stage that publishes cloud-id, and is wanted by
# multi-user.target. It has no cloud-final dependency: cloud-final runs after multi-user.target and may contain a long
# runcmd, so ordering on it would hold the prompt back and create a cycle.
#
# Offline test hook: DR_CLOUD_INIT_ROOT prefixes every path this script reads (the shape the first-boot generator's
# DR_FIRSTBOOT_ROOT has), so a test runs it against a temporary tree. Unset (every installed system) means the running
# system. This script touches nothing under /etc: root's password and its first-boot flag belong to
# /usr/local/sbin/dr-firstboot-password alone (DR-154) and are never read, set or removed here.
set -u

ROOT=${DR_CLOUD_INIT_ROOT:-}
CLOUD_ID=$ROOT/run/cloud-init/cloud-id

if [ -f "$CLOUD_ID" ]; then
  cloud_id=$(tr -d '\040\011\012\015' <"$CLOUD_ID" 2>/dev/null) || cloud_id=""
  if [ -n "$cloud_id" ] && [ "$cloud_id" != none ]; then
    echo "dr-cloud-init: cloud-init used the datasource '$cloud_id'"
    exit 0
  fi
  echo "dr-cloud-init: no seed found (cloud-init searched and recorded no datasource); attach a NoCloud medium labelled CIDATA and reboot to run the first-boot seed"
  exit 0
fi

echo "dr-cloud-init: cloud-init-local did not publish a datasource decision for this boot; no seed result is available, check 'cloud-init status --long'"
exit 0
DR_CLOUD_REPORT_HEREDOC
  run chmod 755 "$target/$CLOUD_REPORT_SCRIPT" \
    || die "cannot make /$CLOUD_REPORT_SCRIPT executable in the target"
  run own_target "$target/$CLOUD_REPORT_SCRIPT"
  printf '%s\n' \
    '[Unit]' \
    'Description=debian-rollback: report in one console line what cloud-init did with this boot' \
    'After=cloud-init-local.service' \
    '' \
    '[Service]' \
    'Type=oneshot' \
    'StandardOutput=journal+console' \
    'StandardError=journal+console' \
    "ExecStart=/$CLOUD_REPORT_SCRIPT" \
    '' \
    '[Install]' \
    'WantedBy=multi-user.target' | write_file "$target/$CLOUD_REPORT_UNIT"
  run chmod 644 "$target/$CLOUD_REPORT_UNIT"
  run own_target "$target/$CLOUD_REPORT_UNIT"
  run chroot "$target" systemctl enable dr-cloud-init-seed-report.service
}
# END cloud-init identity
# One code path for a real run and a dry run: `run`/`write_file` print instead of acting when DRY=1, so the dry run
# still shows what an install would write and the test sees the same trace as a real one.
[ "$ROOTPW_FIRSTBOOT" = 0 ] || install_first_boot_password "$T"
install_cloud_init_identity "$T"
if [ "$DRY" != 1 ]; then
  if [ "$ROOTPW_FIRSTBOOT" = 1 ]; then
    echo "root:$FIRSTBOOT_LOCKED_HASH" | chroot "$T" chpasswd -e   # locked until the first boot
  elif [ -n "$ROOTPW_HASH" ]; then echo "root:$ROOTPW_HASH" | chroot "$T" chpasswd -e; else echo "root:$ROOTPW" | chroot "$T" chpasswd; fi
fi
run chmod 700 "$T/root"
# The root SSH keys (when any were given) and the no-password drop-in, in the data subvolume mounted at the target's
# /root. Both are installed before any chroot work, so they travel with a completed install.
install_ssh_files "$T" "${ROOT_SSH_KEYS[@]}"
chroot_run update-initramfs -u -k all
if [ "$BOOTLOADER" = grub ]; then
  chroot_run /usr/local/sbin/dr-state install-grub
else
  # Do not depend on writable EFI variables while installing. The state-carrying config and the ESP marker both
  # select systemd-boot; dr-state fails loudly if they later disagree.
  chroot_run /usr/local/sbin/dr-state install-systemd-boot
  # Debian's systemd-boot kernel hooks call kernel-install, which creates an extra machine-id BLS entry and kernel
  # copy outside dr-state's per-state ESP layout. The earlier BLS writer override suppresses that output; divert the
  # package hooks too, and let zz-dr-state own kernel updates.
  # Keep diverted files outside the run-parts directories: --lsbsysinit accepts the usual .distrib suffix.
  chroot_run mkdir -p /etc/kernel/dr-disabled
  for d in postinst.d postrm.d; do
    hook="/etc/kernel/$d/zz-systemd-boot"
    target="/etc/kernel/dr-disabled/${d%.d}-zz-systemd-boot"
    chroot_run dpkg-divert --local --add --rename --divert "$target" "$hook"
  done
fi
chroot_run /usr/local/sbin/dr-state initialize-state "$STATE" "$STATE_TIMESTAMP"
chroot_run /usr/local/sbin/dr-state gen-menu --default "$STATE"

# The BLS writer override is installed before debootstrap. Still refuse to finish if any package hook bypassed it and
# left an unowned entry that could point at the top-level subvolume.
if [ "$BOOTLOADER" = systemd-boot ] && [ "$DRY" != 1 ]; then
  BLS_ENTRY_DIR="$T/boot/efi/loader/entries"
  if [ -d "$BLS_ENTRY_DIR" ]; then
    while IFS= read -r -d '' bls_entry; do
      [ -f "$bls_entry" ] && [ ! -L "$bls_entry" ] \
        || die "unexpected non-regular systemd-boot entry $bls_entry; refusing to finish the installation"
      [ "$(head -n 1 "$bls_entry" | tr -d '\r')" = '# generated by dr-state sdboot; do not edit' ] \
        || die "unowned systemd-boot entry $bls_entry remains after debootstrap; refusing to finish the installation"
    done < <(find "$BLS_ENTRY_DIR" -mindepth 1 -maxdepth 1 -name '*.conf' -print0)
  fi
fi

# Hooks activate only after the initial state and default menu exist. apt snapshots before every dpkg run and
# refreshes the menu afterwards; kernel hooks refresh it after installs and removals. DR_STATE=none skips the snapshot.
install_files_payload "$FILES_PAYLOAD/etc" "$T/etc"

run rm -f "$T/run/dr-state.lock"   # the lock file must not be carried into the state (and its snapshots)
# The target's host public keys are read from the mounted target, so this comes after every install step succeeded and
# before the final unmount. A dry run has no target and prints no key line.
if [ "$DRY" != 1 ]; then print_target_hostkeys "$T"; fi
if [ "$DRY" = 1 ]; then
  run umount -R "$T"
  run umount "$TOP"
else
  # A finished install must leave nothing mounted: a leftover would trip the next run's guard, and the
  # target disk is about to be booted alone.
  unmount_targets
  if left=$(mounts_left); then
    [ -z "$left" ] || die "still mounted after unmounting the target: $left"
  else
    die "cannot read the mount table; refusing to report a finished install as successful"
  fi
fi
trap - EXIT
echo "install-btrfs: done. Shut the guest down and boot from $DEVICE alone."
