#!/usr/bin/env bash
# Offline test of the re-install guard in dr-autoinstall (`dr-autoinstall _holds-system /dev/X`): exit 0 when a
# partition of the disk carries the btrfs label drroot. lsblk is replaced by a stub on PATH; nothing touches a disk.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
mkdir "$WORK/bin"
fail=0
# the stub prints the contents of $STUB_LABELS (one label per line, as `lsblk -nr -o LABEL DISK` would: the disk's own
# empty label line first, then its partitions) and records its arguments
cat >"$WORK/bin/lsblk" <<'EOF'
#!/bin/sh
echo "$@" >>"$STUB_ARGS"
cat "$STUB_LABELS"
EOF
chmod +x "$WORK/bin/lsblk"
export STUB_ARGS=$WORK/args STUB_LABELS=$WORK/labels
check() { # check LABEL WANT_RC  (labels come from STUB_LABELS)
  PATH="$WORK/bin:$PATH" "$HERE/dr-autoinstall" _holds-system /dev/vda >/dev/null 2>&1; local rc=$?
  [ "$rc" = "$2" ] || { echo "FAIL $1: want rc $2, got $rc"; fail=1; }
}

# The ISO marker is the sole source of target bootloader selection. Install
# config files do not override it; invalid or missing markers fail closed.
printf 'grub\n' >"$WORK/bootloader"
"$HERE/dr-autoinstall" _target-bootloader "$WORK/bootloader" >"$WORK/out" 2>/dev/null; rc=$?
[ "$rc" = 0 ] && [ "$(cat "$WORK/out")" = grub ] \
  || { echo "FAIL target-bootloader-grub: rc=$rc output=$(cat "$WORK/out" 2>/dev/null)"; fail=1; }
printf 'systemd-boot\n' >"$WORK/bootloader"
"$HERE/dr-autoinstall" _target-bootloader "$WORK/bootloader" >"$WORK/out" 2>/dev/null; rc=$?
[ "$rc" = 0 ] && [ "$(cat "$WORK/out")" = systemd-boot ] \
  || { echo "FAIL target-bootloader-systemd-boot: rc=$rc output=$(cat "$WORK/out" 2>/dev/null)"; fail=1; }
for bad_marker in missing malformed multiple; do
  case "$bad_marker" in
    missing) marker_file=$WORK/missing ;;
    malformed) marker_file=$WORK/bad; printf 'other\n' >"$marker_file" ;;
    multiple) marker_file=$WORK/multiple; printf 'grub\nsystemd-boot\n' >"$marker_file" ;;
  esac
  "$HERE/dr-autoinstall" _target-bootloader "$marker_file" >/dev/null 2>&1; rc=$?
  [ "$rc" != 0 ] || { echo "FAIL target-bootloader-$bad_marker-REFUSES"; fail=1; }
done

# The selected filesystem must have its installer and runtime payload staged. This helper is the same one the live
# dispatcher calls after dr-plan has resolved the config; a btrfs-only image cannot claim it can install zfs.
PAYLOAD=$WORK/payload
mkdir -p "$PAYLOAD/files/usr/local/sbin" "$PAYLOAD/files/usr/local/lib/dr-state/dr_state"
for executable in install-btrfs.sh dr-pick-disk; do
  printf '#!/bin/sh\nexit 0\n' >"$PAYLOAD/$executable"
  chmod +x "$PAYLOAD/$executable"
done
printf '#!/bin/sh\nexit 0\n' >"$PAYLOAD/files/usr/local/sbin/dr-state"
chmod +x "$PAYLOAD/files/usr/local/sbin/dr-state"
printf 'core fixture\n' >"$PAYLOAD/files/usr/local/lib/dr-state/dr_state/core.py"
"$HERE/dr-autoinstall" _installer-payload btrfs "$PAYLOAD" >"$WORK/payload-btrfs.out" 2>"$WORK/payload-btrfs.err"; rc=$?
[ "$rc" = 0 ] || { echo "FAIL installer-payload-btrfs: want rc 0, got $rc ($(cat "$WORK/payload-btrfs.err"))"; fail=1; }
"$HERE/dr-autoinstall" _installer-payload zfs "$PAYLOAD" >"$WORK/payload-zfs-missing.out" 2>"$WORK/payload-zfs-missing.err"; rc=$?
[ "$rc" = 1 ] || { echo "FAIL installer-payload-zfs-missing: want rc 1, got $rc"; fail=1; }
grep -Fq 'selected FILESYSTEM=zfs but ISO payload lacks executable /dr/dr-zfs-autoinstall.sh' "$WORK/payload-zfs-missing.err" \
  || { echo "FAIL installer-payload-zfs-missing: refusal does not name the missing ZFS entry point: $(cat "$WORK/payload-zfs-missing.err")"; fail=1; }
for executable in dr-zfs-autoinstall.sh install-zfs.sh zfs-root-mountpoint.sh zfs-network-config.sh; do
  printf '#!/bin/sh\nexit 0\n' >"$PAYLOAD/$executable"
  chmod +x "$PAYLOAD/$executable"
done
mkdir -p "$PAYLOAD/assets"
printf 'synthetic EFI\n' >"$PAYLOAD/assets/zfsbootmenu.efi"
printf 'synthetic manifest\n' >"$PAYLOAD/assets/zbm-artifact.manifest"
"$HERE/dr-autoinstall" _installer-payload zfs "$PAYLOAD" >"$WORK/payload-zfs.out" 2>"$WORK/payload-zfs.err"; rc=$?
[ "$rc" = 0 ] || { echo "FAIL installer-payload-zfs-complete: want rc 0, got $rc ($(cat "$WORK/payload-zfs.err"))"; fail=1; }
rm -f "$PAYLOAD/install-zfs.sh"
"$HERE/dr-autoinstall" _installer-payload zfs "$PAYLOAD" >"$WORK/payload-zfs-incomplete.out" 2>"$WORK/payload-zfs-incomplete.err"; rc=$?
[ "$rc" = 1 ] || { echo "FAIL installer-payload-zfs-incomplete: want rc 1, got $rc"; fail=1; }
grep -Fq 'selected FILESYSTEM=zfs but ISO payload lacks executable /dr/install-zfs.sh' "$WORK/payload-zfs-incomplete.err" \
  || { echo "FAIL installer-payload-zfs-incomplete: refusal does not name the missing installer: $(cat "$WORK/payload-zfs-incomplete.err")"; fail=1; }
# Tie the setting read and internal handoff to the tested payload guard. The resolved config file and CIDATA exclusion
# are forwarded to the existing ZFS entry point; no second hook is armed to race the btrfs path.
# shellcheck disable=SC2016  # each literal names a production dispatch statement
grep -Fq 'selected_filesystem=${S[FILESYSTEM]-}' "$HERE/dr-autoinstall" \
  || { echo "FAIL filesystem-dispatch-source: dr-autoinstall does not read FILESYSTEM from dr-plan settings"; fail=1; }
# shellcheck disable=SC2016
grep -Fq 'exec "$HERE/dr-zfs-autoinstall.sh" "${zfs_args[@]}"' "$HERE/dr-autoinstall" \
  || { echo "FAIL filesystem-dispatch-source: zfs does not exec through the existing ZFS entry point"; fail=1; }
# shellcheck disable=SC2016
grep -Fq 'CONFIG=$DISPATCH_CONFIG; CONFIG_DISK=$DISPATCH_CONFIG_DISK' "$HERE/dr-zfs-autoinstall.sh" \
  || { echo "FAIL filesystem-dispatch-config: the ZFS entry point does not use the already-resolved config and exclusion"; fail=1; }

# The ISO secure-boot marker, read from the payload DIRECTORY (`dr-autoinstall _secure-boot DIR`): a `yes` marker
# selects the signed shim/GRUB chain, an ABSENT marker selects the unsigned chain (every image built before this option
# existed carries none), and any other content is refused by name - never read as the unsigned chain, because that would
# install an unsigned system on a Secure-Boot-ON host while the operator asked for the signed one.
secure_case() { # secure_case LABEL WANT_RC [CONTENT]  (CONTENT __absent__ = no marker file at all)
  local label=$1 want_rc=$2 content=${3-__absent__} dir=$WORK/secure-$1 rc
  rm -rf "$dir"; mkdir -p "$dir"
  [ "$content" = __absent__ ] || printf '%s' "$content" >"$dir/secure-boot"
  "$HERE/dr-autoinstall" _secure-boot "$dir" >"$WORK/$label.out" 2>"$WORK/$label.err"; rc=$?
  [ "$rc" = "$want_rc" ] || { echo "FAIL secure-boot-$label: want rc $want_rc, got $rc ($(cat "$WORK/$label.err"))"; fail=1; }
}
secure_case yes 0 $'yes\n'
secure_case yes-crlf 0 $'yes\r\n'
secure_case absent 0
secure_case no 1 $'no\n'
secure_case true 1 $'true\n'
secure_case blank 1 $'\n'
secure_case empty 1 ''
secure_case double 1 $'yes\nyes\n'
secure_case yes-double-newline 1 $'yes\n\n'
secure_case yes-space 1 $'yes \n'
secure_case yesY 1 'yesY'
secure_case uppercase 1 'YEs'
secure_case_symlink() { # a marker symlink is present but is not a regular marker file
  local dir=$WORK/secure-symlink rc
  mkdir -p "$dir"
  printf 'yes\n' >"$dir/target"
  ln -s target "$dir/secure-boot"
  "$HERE/dr-autoinstall" _secure-boot "$dir" >"$WORK/symlink.out" 2>"$WORK/symlink.err"; rc=$?
  [ "$rc" = 1 ] || { echo "FAIL secure-boot-symlink: want rc 1, got $rc ($(cat "$WORK/symlink.err"))"; fail=1; }
}
secure_case_symlink
secure_case_dangling_symlink() { # a dangling marker symlink is present, not an absent unsigned marker
  local dir=$WORK/secure-dangling-symlink rc
  mkdir -p "$dir"
  ln -s missing-target "$dir/secure-boot"
  "$HERE/dr-autoinstall" _secure-boot "$dir" >"$WORK/dangling-symlink.out" 2>"$WORK/dangling-symlink.err"; rc=$?
  [ "$rc" = 1 ] || { echo "FAIL secure-boot-dangling-symlink: want rc 1, got $rc ($(cat "$WORK/dangling-symlink.err"))"; fail=1; }
}
secure_case_dangling_symlink
[ "$(cat "$WORK/yes.out")" = yes ] || { echo "FAIL secure-boot-yes: it did not print 'yes'"; fail=1; }
[ "$(cat "$WORK/yes-crlf.out")" = yes ] || { echo "FAIL secure-boot-yes-crlf: it did not print 'yes'"; fail=1; }
[ ! -s "$WORK/absent.out" ] || { echo "FAIL secure-boot-absent: an absent marker printed '$(cat "$WORK/absent.out")', want nothing"; fail=1; }
for n in no true blank empty double yes-double-newline yes-space yesY uppercase symlink dangling-symlink; do
  grep -q 'secure-boot marker' "$WORK/$n.err" \
    || { echo "FAIL secure-boot-$n: the refusal does not name the marker: $(cat "$WORK/$n.err")"; fail=1; }
done
# The marker the runner reads must come from the ISO payload directory and reach the installer's argv, and the run must
# say which chain it installs. Each is a source line grep (the value only exists at run time on the live medium).
# shellcheck disable=SC2016  # the searched text is the script's literal source line
grep -Fq 'secure_boot_from_dir "$HERE"' "$HERE/dr-autoinstall" \
  || { echo "FAIL secure-boot-read: dr-autoinstall does not read the marker from its payload directory"; fail=1; }
# shellcheck disable=SC2016  # the searched text is the script's literal source line
grep -Fq 'args+=(--secure-boot)' "$HERE/dr-autoinstall" \
  || { echo "FAIL secure-boot-argv: dr-autoinstall does not pass --secure-boot to install-btrfs.sh"; fail=1; }
# shellcheck disable=SC2016  # the searched text is the script's literal source line
grep -Fq 'marker "BOOT-CHAIN chain=$TARGET_BOOT_CHAIN"' "$HERE/dr-autoinstall" \
  || { echo "FAIL secure-boot-marker: dr-autoinstall prints no BOOT-CHAIN marker"; fail=1; }

printf '\n\nEFI\ndrroot\n' >"$WORK/labels";   check "drroot-on-a-partition-is-detected" 0
# lsblk itself failing must NOT read as "clean": the guard fails closed (rc 0 = holds a system = the runner refuses)
cat >"$WORK/bin/lsblk-fail" <<'EOF'
#!/bin/sh
exit 1
EOF
chmod +x "$WORK/bin/lsblk-fail"
mkdir "$WORK/bin2"; cp "$WORK/bin/lsblk-fail" "$WORK/bin2/lsblk"
PATH="$WORK/bin2:$PATH" "$HERE/dr-autoinstall" _holds-system /dev/vda >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] || { echo "FAIL lsblk-failure-fails-closed: want rc 0, got $rc"; fail=1; }
printf '\nEFI\n' >"$WORK/labels";             check "no-drroot-is-clean" 1
printf '\n' >"$WORK/labels";                  check "blank-disk-is-clean" 1
printf '\ndrroot2\nmydrroot\n' >"$WORK/labels"; check "similar-labels-do-not-match" 1
printf '\nDRROOT\n' >"$WORK/labels";          check "label-match-is-exact-and-case-sensitive" 1
if ! { grep -q -- '-o LABEL' "$WORK/args" && grep -q '/dev/vda' "$WORK/args"; }; then
  echo "FAIL lsblk-called-for-the-target-with-LABEL"; fail=1
fi
# no -d: with it lsblk would not list the partition rows that carry the label, and the guard could never fire
if grep -qE -- '(^| )-[a-zA-Z]*d' "$WORK/args"; then echo "FAIL lsblk-must-not-be-called-with--d"; fail=1; fi
# The plan's settings block: a public key carries spaces and may end in base64 padding ('='), so the parse must split on
# the FIRST '=' and keep the value byte for byte. Extracted from the script under test rather than copied.
# shellcheck disable=SC2016  # the single-quoted sed ranges are literal source lines, never expansions
sed -n '/^declare -A S=()$/,/^done <<<"$PLAN"$/p' "$HERE/dr-autoinstall" >"$WORK/settings.sh"
if [ ! -s "$WORK/settings.sh" ] || ! grep -Fq 'ROOT_SSH_AUTHORIZED_KEY' "$WORK/settings.sh"; then
  echo "FAIL settings-block: the plan parsing block is missing or no longer carries ROOT_SSH_AUTHORIZED_KEY"; fail=1
else
  KEY='AAAAC3NzaC1lZDI1NTE5AAAAIexampleEdKeyBase64Pad='
  # shellcheck disable=SC2034  # read by the sourced block
  PLAN=$(printf 'DECISION=install\nTARGET=/dev/vda\nHOSTNAME=h1\nROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 %s root@example-host\n' "$KEY")
  # shellcheck disable=SC1091  # extracted from the script under test
  source "$WORK/settings.sh"
  [ "${S[ROOT_SSH_AUTHORIZED_KEY]:-}" = "ssh-ed25519 $KEY root@example-host" ] \
    || { echo "FAIL settings-key: dr-autoinstall kept '${S[ROOT_SSH_AUTHORIZED_KEY]:-}'"; fail=1; }
  [ "${S[HOSTNAME]:-}" = h1 ] || { echo "FAIL settings-hostname: dr-autoinstall kept '${S[HOSTNAME]:-}'"; fail=1; }
  # shellcheck disable=SC2016  # a literal crypt-shaped string, never an expansion
  printf 'DECISION=install\nTARGET=/dev/vda\nROOT_PASSWORD_HASH=$6$salt$hash\n' >"$WORK/plan2"
  # shellcheck disable=SC2034  # read by the sourced block
  PLAN=$(cat "$WORK/plan2")
  # shellcheck disable=SC1091  # extracted from the script under test
  source "$WORK/settings.sh"
  # shellcheck disable=SC2016  # the literal crypt-shaped string, never an expansion
  [ "${S[ROOT_PASSWORD_HASH]:-}" = '$6$salt$hash' ] \
    || { echo "FAIL settings-hash: a crypt hash lost a field: '${S[ROOT_PASSWORD_HASH]:-}'"; fail=1; }
fi
# the value is passed to the installer as one argument, still unquoted-expanded only at the call site
# shellcheck disable=SC2016  # the searched text is the script's literal source line
grep -Fq 'args+=(--root-ssh-authorized-key "${S[ROOT_SSH_AUTHORIZED_KEY]}")' "$HERE/dr-autoinstall" \
  || { echo "FAIL installer-argv: dr-autoinstall does not pass the key to install-btrfs.sh"; fail=1; }
# shellcheck disable=SC2016  # the searched text is the script's literal source line
grep -Fq 'args+=(--root-ssh-authorized-key "$baked_key")' "$HERE/dr-autoinstall" \
  || { echo "FAIL installer-argv-baked-keys: dr-autoinstall does not pass the baked keys to install-btrfs.sh"; fail=1; }

# --- the root-password selection: missing, invalid, or `fixed` without a usable hash must refuse before any disk write
modecase() { # modecase LABEL WANT_RC [MODE_FILE_CONTENT] [HASH_FILE_CONTENT]
  local label=$1 want_rc=$2 mode=${3-__absent__} hash=${4-__absent__} dir=$WORK/echo-$1 rc
  mkdir -p "$dir"
  [ "$mode" = __absent__ ] || printf '%s\n' "$mode" >"$dir/root-password-mode"
  [ "$hash" = __absent__ ] || printf '%s\n' "$hash" >"$dir/root-password-hash"
  "$HERE/dr-autoinstall" _root-password-mode "$dir" >"$WORK/$label.out" 2>"$WORK/$label.err"; rc=$?
  [ "$rc" = "$want_rc" ] || { echo "FAIL root-password-mode-$label: want rc $want_rc, got $rc ($(cat "$WORK/$label.err"))"; fail=1; }
}
# shellcheck disable=SC2016  # a literal crypt-shaped string, never an expansion
HASH='$6$drfirstboot$0123456789abcdefghijABCDEFGHIJ'
modecase 1 0 first-boot
modecase 2 0 fixed "$HASH"
modecase 3 1
modecase 4 1 manual
modecase 5 1 ''
modecase 6 1 fixed
modecase 7 1 fixed not-a-hash
modecase 8 1 fixed ''
[ "$(cat "$WORK/1.out")" = first-boot ] || { echo "FAIL root-password-mode-first-boot: it did not print 'first-boot'"; fail=1; }
[ "$(cat "$WORK/2.out")" = fixed ] || { echo "FAIL root-password-mode-fixed-with-hash: it did not print 'fixed'"; fail=1; }
for n in 3 4 5 6 7 8; do
  grep -q 'root-password selection' "$WORK/$n.err" \
    || { echo "FAIL root-password-mode-$n: the refusal does not name the selection: $(cat "$WORK/$n.err")"; fail=1; }
done
# The runner must refuse a missing selection by name, not install a system nobody can log in to.
# shellcheck disable=SC2016  # the searched text is the script's literal source line
grep -Fq 'ISO payload has no valid build-time root-password selection' "$HERE/dr-autoinstall" \
  || { echo "FAIL root-password-mode-refusal: the runner does not refuse a missing selection"; fail=1; }
# A `fixed` image whose hash file holds a 4-field hash (yescrypt: $y$param$salt$hash) must be accepted: build-iso.sh and
# dr-plan both allow {3,} fields, so refusing {3} here would build an image the runner rejects (before the wipe).
# shellcheck disable=SC2016  # a literal crypt-shaped string, never an expansion
FOUR_FIELD='$y$j9T$drfirstbootsalt$drfirstbootHashValue'
dir=$WORK/echo-four-field; mkdir -p "$dir"
printf 'fixed\n' >"$dir/root-password-mode"; printf '%s\n' "$FOUR_FIELD" >"$dir/root-password-hash"
"$HERE/dr-autoinstall" _root-password-mode "$dir" >"$WORK/4f.out" 2>"$WORK/4f.err"; rc=$?
[ "$rc" = 0 ] && [ "$(cat "$WORK/4f.out")" = fixed ] \
  || { echo "FAIL root-password-mode-four-field: rc=$rc, out '$(cat "$WORK/4f.out" 2>/dev/null)': a valid 4-field crypt hash was refused"; fail=1; }

# --- the installer argument lists, one precedence case each (extracted from the script under test)
# shellcheck disable=SC2016  # the single-quoted sed range is a literal source line
sed -n '/^# BEGIN root password and key arguments/,/^# END root password and key arguments/p' "$HERE/dr-autoinstall" \
  >"$WORK/pw-helpers.sh"
if [ ! -s "$WORK/pw-helpers.sh" ]; then
  echo "FAIL password-argv: the argument helpers are gone from dr-autoinstall"; fail=1
else
  # shellcheck disable=SC1091  # extracted from the script under test
  source "$WORK/pw-helpers.sh"
  # shellcheck disable=SC2016  # literal crypt-shaped strings, never expansions
  CFG_HASH='$6$cfgsalt$cfgHashValue'
  CFG_PW='config-secret'
  # shellcheck disable=SC2016  # literal crypt-shaped strings, never expansions
  ISO_HASH='$6$isosalt$isoHashValue'
  # a config hash wins over a config password and over the ISO's own hash
  got=$(password_args fixed "$CFG_HASH" "$CFG_PW" "$ISO_HASH" | tr '\n' ' ')
  [ "$got" = "--root-password-hash $CFG_HASH " ] && [ "$(password_source fixed "$CFG_HASH" "$CFG_PW")" = config ] \
    || { echo "FAIL password-argv-config-hash: got '$got'"; fail=1; }
  got=$(password_args first-boot "" "$CFG_PW" "" | tr '\n' ' ')
  [ "$got" = "--root-password $CFG_PW " ] && [ "$(password_source first-boot "" "$CFG_PW")" = config ] \
    || { echo "FAIL password-argv-config-password: got '$got'"; fail=1; }
  got=$(password_args fixed "" "" "$ISO_HASH" | tr '\n' ' ')
  [ "$got" = "--root-password-hash $ISO_HASH " ] && [ "$(password_source fixed "" "")" = fixed ] \
    || { echo "FAIL password-argv-baked-hash: got '$got'"; fail=1; }
  got=$(password_args first-boot "" "" "" | tr '\n' ' ')
  [ "$got" = "--root-password-first-boot " ] && [ "$(password_source first-boot "" "")" = first-boot ] \
    || { echo "FAIL password-argv-first-boot: got '$got'"; fail=1; }
  # exactly one password option, never two, even when an ISO hash and a config password both exist
  [ "$(password_args fixed "" "$CFG_PW" "$ISO_HASH" | grep -c '^--root-password')" = 1 ] \
    || { echo "FAIL password-argv-exactly-one-option"; fail=1; }
  # the baked keys are read in the order the ISO build wrote them, a trailing CR dropped, empty lines skipped
  printf 'ssh-ed25519 AAAAexampleBakedKey1 root@a\r\n\nssh-rsa AAAAB3exampleBakedKey2 root@b\n' >"$WORK/baked-keys"
  got=$(baked_key_lines "$WORK/baked-keys" | tr '\n' '|')
  [ "$got" = 'ssh-ed25519 AAAAexampleBakedKey1 root@a|ssh-rsa AAAAB3exampleBakedKey2 root@b|' ] \
    || { echo "FAIL baked-keys: got '$got'"; fail=1; }
  got=$(baked_key_lines "$WORK/no-such-key-file")
  [ -z "$got" ] || { echo "FAIL baked-keys-absent: got '$got'"; fail=1; }
fi

# --- the installer argv: the assembly EXECUTED, not grepped -------------------------------------------------------
# A grep for one line of source cannot notice a deleted `args+=("${pwargs[@]}")` or a broken baked-hash read: every case
# would stay green while each install silently got the installer's default. So the script's own assembly and helpers are
# sourced into a generated driver, run once per precedence case against a payload-directory fixture, with the runner's
# `refuse` replaced by a recorder. Nothing of the real runner executes and nothing touches a disk.
# shellcheck disable=SC2016  # the single-quoted sed range is a literal source line, never an expansion
sed -n '/^# BEGIN installer arguments/,/^# END installer arguments/p' "$HERE/dr-autoinstall" >"$WORK/installer-args.sh"
sed -n '/^secure_boot_from_dir() {/,/^}/p' "$HERE/dr-autoinstall" >"$WORK/secure-boot-helper.sh"
sed -n '/^TARGET_BOOT_CHAIN=os$/,/^marker "BOOT-CHAIN chain=/p' "$HERE/dr-autoinstall" \
  >"$WORK/secure-boot-selection.sh"
# shellcheck disable=SC2016  # searched strings are literal production source, not expansions
if [ ! -s "$WORK/installer-args.sh" ] || ! grep -Fq 'installer_args() {' "$WORK/installer-args.sh" \
  || [ ! -s "$WORK/secure-boot-helper.sh" ] \
  || ! grep -Fq 'secure_boot_from_dir "$HERE"' "$WORK/secure-boot-selection.sh" \
  || ! grep -Fq 'TARGET_BOOT_CHAIN=signed-shim' "$WORK/secure-boot-selection.sh"; then
  echo "FAIL installer-argv: the argument assembly block is gone from dr-autoinstall"; fail=1
else
  PAYLOAD=$WORK/payload
  mkdir -p "$PAYLOAD"
  printf 'ssh-ed25519 AAAAbakedKeyOne root@a\nssh-rsa AAAAbakedKeyTwo root@b\n' >"$PAYLOAD/root-authorized-keys"
  # shellcheck disable=SC2016  # a literal crypt-shaped string, never an expansion
  printf '%s\n' '$6$isosalt$isoHashValue' >"$PAYLOAD/root-password-hash"
  # The driver reads the marker in this payload directory, then takes MODE, SETTINGS (one KEY=VALUE per line) and
  # NOPW=empty|broken. `broken` replaces password_args with a helper that prints no option, the shape a removed or
  # broken helper would have.
  cat >"$WORK/argv-driver.sh" <<'DRIVER'
#!/usr/bin/env bash
set -uo pipefail
HERE=$1; PW=$2; IA=$3; SB=$4; CHAIN=$5; MODE=$6; SETTINGS=$7; BROKEN=${8:-}
target=/dev/vda
TARGET_BOOTLOADER=grub
ROOT_PASSWORD_MODE=$MODE
declare -A S=()
while IFS= read -r line; do
  [ -z "$line" ] || S[${line%%=*}]=${line#*=}
done <<<"$SETTINGS"
refuse() { printf 'REFUSED %s\n' "$*"; exit 1; }
marker() { :; }
# shellcheck disable=SC1090  # all sourced paths are given by the test
. "$SB"
. "$PW"
. "$IA"
. "$CHAIN"
if [ "$BROKEN" = broken ]; then password_args() { return 0; }; fi
installer_args
printf 'joined:%s\n' "${args[*]}"
DRIVER
  # run_argv MODE SETTINGS [broken] [marker-content] -> $WORK/argv.out; sets ARGV_RC
  run_argv() { # run_argv MODE SETTINGS [broken] [marker-content]
    local marker=${4-__absent__}
    rm -f "$PAYLOAD/secure-boot"
    [ "$marker" = __absent__ ] || printf '%s' "$marker" >"$PAYLOAD/secure-boot"
    ARGV_RC=0
    bash "$WORK/argv-driver.sh" "$PAYLOAD" "$WORK/pw-helpers.sh" "$WORK/installer-args.sh" \
      "$WORK/secure-boot-helper.sh" "$WORK/secure-boot-selection.sh" "$1" "$2" "${3:-}" \
      >"$WORK/argv.out" 2>"$WORK/argv.err" || ARGV_RC=$?
  }
  joined() { sed -n 's/^joined://p' "$WORK/argv.out"; }
  argv_is() { # argv_is LABEL MODE SETTINGS EXPECT_JOINED
    run_argv "$2" "$3"
    if [ "$ARGV_RC" != 0 ]; then
      echo "FAIL installer-argv-$1: refused (rc=$ARGV_RC): $(tr '\n' ' ' <"$WORK/argv.out")"; fail=1
      return
    fi
    [ "$(joined)" = "$4" ] \
      || { echo "FAIL installer-argv-$1: got '$(joined)', want '$4'"; fail=1; }
  }
  # shellcheck disable=SC2016  # literal crypt-shaped strings, never expansions
  CFG_HASH='$6$cfgsalt$cfgHashValue'
  CFG_PW='config-secret'
  # shellcheck disable=SC2016  # a literal crypt-shaped string, never an expansion
  ISO_HASH='$6$isosalt$isoHashValue'
  # the two keys staged in the payload fixture, as the argv words they must produce
  BAKED_ARGS='--root-ssh-authorized-key ssh-ed25519 AAAAbakedKeyOne root@a --root-ssh-authorized-key ssh-rsa AAAAbakedKeyTwo root@b'
  # 1. a config hash wins over the config password and over the ISO's baked hash, on a `fixed` image
  argv_is config-hash fixed "ROOT_PASSWORD_HASH=$CFG_HASH
ROOT_PASSWORD=$CFG_PW" \
    "--device /dev/vda --yes --bootloader grub $BAKED_ARGS --root-password-hash $CFG_HASH"
  # 2. a config password is passed through as the config's own value
  argv_is config-password first-boot "ROOT_PASSWORD=$CFG_PW
SUITE=trixie" \
    "--device /dev/vda --yes --bootloader grub --suite trixie $BAKED_ARGS --root-password $CFG_PW"
  # 3. no config password: the hash baked into a `fixed` image
  argv_is baked-hash fixed '' \
    "--device /dev/vda --yes --bootloader grub $BAKED_ARGS --root-password-hash $ISO_HASH"
  # 4. no config password and no baked hash: the first boot
  argv_is first-boot first-boot '' \
    "--device /dev/vda --yes --bootloader grub $BAKED_ARGS --root-password-first-boot"
  # 5. keys: every baked key first, then the config's key
  argv_is keys-then-config first-boot 'ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 AAAAconfigKey root@c' \
    "--device /dev/vda --yes --bootloader grub $BAKED_ARGS --root-ssh-authorized-key ssh-ed25519 AAAAconfigKey root@c --root-password-first-boot"
  # 6. every other setting is carried as its own option, in the declared order
  argv_is settings first-boot "HOSTNAME=h1
SUITE=trixie
MIRROR=https://mirror.example/debian
SECURITY_MIRROR=https://mirror.example/debian-security" \
    "--device /dev/vda --yes --bootloader grub --hostname h1 --suite trixie --mirror https://mirror.example/debian --security-mirror https://mirror.example/debian-security $BAKED_ARGS --root-password-first-boot"
  # 6b. the signed chain: the marker's decision reaches the installer as --secure-boot, right after the bootloader
  argv_chain_is() { # argv_chain_is LABEL MARKER_CONTENT MODE SETTINGS EXPECT_JOINED
    run_argv "$3" "$4" "" "$2"
    if [ "$ARGV_RC" != 0 ]; then
      echo "FAIL installer-argv-$1: refused (rc=$ARGV_RC): $(tr '\n' ' ' <"$WORK/argv.out")"; fail=1
      return
    fi
    [ "$(joined)" = "$5" ] \
      || { echo "FAIL installer-argv-$1: got '$(joined)', want '$5'"; fail=1; }
  }
  argv_chain_is secure-boot $'yes\n' first-boot '' \
    "--device /dev/vda --yes --bootloader grub --secure-boot $BAKED_ARGS --root-password-first-boot"
  # and the unsigned chain passes NO such option: an installed system must never be moved onto the signed chain by a
  # flag this build did not set
  argv_chain_is unsigned-chain-omits-flag __absent__ first-boot '' \
    "--device /dev/vda --yes --bootloader grub $BAKED_ARGS --root-password-first-boot"
  # 7. a first-boot install for another suite is REFUSED by name, before the installer (the only disk writer) runs
  run_argv first-boot 'SUITE=bookworm'
  if [ "$ARGV_RC" = 0 ] || ! grep -q '^REFUSED ' "$WORK/argv.out"; then
    echo "FAIL installer-argv-first-boot-bookworm: a first-boot install for bookworm was not refused (rc=$ARGV_RC, out '$(tr '\n' ' ' <"$WORK/argv.out")')"
    fail=1
  fi
  grep -q 'SUITE=bookworm' "$WORK/argv.out" \
    || { echo "FAIL installer-argv-first-boot-bookworm: the refusal does not name the suite: $(tr '\n' ' ' <"$WORK/argv.out")"; fail=1; }
  # and it refuses before the argv exists: no installer command line was assembled
  if grep -q '^joined:--device ' "$WORK/argv.out"; then
    echo "FAIL installer-argv-first-boot-bookworm: the argv was assembled although the install must be refused"; fail=1
  fi
  # the other password sources keep working with any suite
  argv_is fixed-bookworm fixed 'SUITE=bookworm' \
    "--device /dev/vda --yes --bootloader grub --suite bookworm $BAKED_ARGS --root-password-hash $ISO_HASH"
  argv_is config-password-bookworm first-boot "SUITE=bookworm
ROOT_PASSWORD=$CFG_PW" \
    "--device /dev/vda --yes --bootloader grub --suite bookworm $BAKED_ARGS --root-password $CFG_PW"
  # 9. ROOT_GIB reaches the installer as its own option, in the declared position (after the mirrors, before the keys):
  # dr-plan has already validated it against the target disk, so the runner passes the value through and never re-derives
  # the geometry. An absent setting adds no option at all, so the installer's own default (and its own bound check) applies.
  argv_is root-gib first-boot "HOSTNAME=h1
ROOT_GIB=12" \
    "--device /dev/vda --yes --bootloader grub --hostname h1 --root-gib 12 $BAKED_ARGS --root-password-first-boot"
  argv_is root-gib-absent first-boot 'HOSTNAME=h1' \
    "--device /dev/vda --yes --bootloader grub --hostname h1 $BAKED_ARGS --root-password-first-boot"
  # 8. an argv with no password option at all must refuse, whatever produced the empty list
  run_argv first-boot '' broken
  if [ "$ARGV_RC" = 0 ] || ! grep -q '^REFUSED ' "$WORK/argv.out"; then
    echo "FAIL installer-argv-no-password: an argv with no root-password option was accepted (rc=$ARGV_RC, out '$(tr '\n' ' ' <"$WORK/argv.out")')"
    fail=1
  fi
  grep -q 'no root-password option' "$WORK/argv.out" \
    || { echo "FAIL installer-argv-no-password: the refusal does not say what is missing: $(tr '\n' ' ' <"$WORK/argv.out")"; fail=1; }
fi
# --- the final "is the target mounted" check, EXECUTED, and its status read -------------------------------------------------
# `lsblk ... | grep -q .` under `set -uo pipefail` reads an UNREADABLE mount state as "nothing mounted" (the pipeline is
# non-zero because lsblk failed) and a HALF-WRITTEN one the same way (grep -q exits at its first match, the producer gets
# SIGPIPE, and pipefail reports that). Both readings pass the wipe target on to the installer. The check is extracted
# between its BEGIN/END comments and run in a driver with an lsblk stub on PATH, so the real decision runs.
# shellcheck disable=SC2016  # the single-quoted sed range is literal source lines, never expansions
sed -n '/^# BEGIN target mount check/,/^# END target mount check/p' "$HERE/dr-autoinstall" >"$WORK/mount-check.sh"
if [ ! -s "$WORK/mount-check.sh" ] || ! grep -Fq 'MOUNTPOINTS' "$WORK/mount-check.sh"; then
  echo "FAIL target-mount-check: the BEGIN/END block is gone from dr-autoinstall"; fail=1
else
  mkdir -p "$WORK/mount-bin"
  cat >"$WORK/mount-bin/lsblk" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$STUB_MOUNT_ARGS"
cat "$STUB_MOUNT_OUT" 2>/dev/null
exit "${STUB_MOUNT_RC:-0}"
EOF
  chmod +x "$WORK/mount-bin/lsblk"
  cat >"$WORK/mount-driver.sh" <<'DRIVER'
#!/usr/bin/env bash
set -uo pipefail
target=/dev/vda
say() { :; }
refuse() { printf 'REFUSED %s\n' "$*"; exit 3; }
# shellcheck disable=SC1091  # the block is extracted from the script under test
. "$1"
printf 'PAST THE CHECK\n'
DRIVER
  # run_mount OUT RC : runs the check, sets MOUNT_RC and MOUNT_OUT
  run_mount() {
    : >"$WORK/mount-args"
    STUB_MOUNT_ARGS=$WORK/mount-args STUB_MOUNT_OUT=$1 STUB_MOUNT_RC=$2 \
      PATH="$WORK/mount-bin:$PATH" bash "$WORK/mount-driver.sh" "$WORK/mount-check.sh" >"$WORK/mount.out" 2>&1
    MOUNT_RC=$?
    MOUNT_OUT=$(cat "$WORK/mount.out")
  }
  # mount_case LABEL OUT RC WANT_RC WANT_TEXT [FORBIDDEN_TEXT]
  mount_case() {
    run_mount "$2" "$3"
    [ "$MOUNT_RC" = "$4" ] \
      || { echo "FAIL target-mount-check-$1: want rc $4, got $MOUNT_RC ($MOUNT_OUT)"; fail=1; }
    printf '%s\n' "$MOUNT_OUT" | grep -Fq -- "$5" \
      || { echo "FAIL target-mount-check-$1: the outcome does not say '$5': $MOUNT_OUT"; fail=1; }
    if [ -n "${6:-}" ] && printf '%s\n' "$MOUNT_OUT" | grep -Fq -- "$6"; then
      echo "FAIL target-mount-check-$1: the outcome also says '$6', so the two states cannot be told apart: $MOUNT_OUT"
      fail=1
    fi
  }
  # The test must refuse unless "free" is POSITIVELY shown (review m1). A listing of one invalid UTF-8 byte (0xFF) is NOT
  # whitespace, so both sites must treat it as mounted / busy. Probe on a scratch file (1 byte 0xFF, en_US.UTF-8):
  # `[[ "$s" =~ [^[:space:]] ]]` returns 1 (no match) — the OLD form reads that as "not mounted" and passes the disk,
  # while the anchored `[[ "$s" =~ ^[[:space:]]*$ ]]` also returns 1 (no match) but its polarity makes that a REFUSAL.
  # That difference is what the fix pins, and the red run of this case shows both readings in one lane run.
  printf '\377\n' >"$WORK/one-odd-byte"
  mount_case odd-byte-listing-is-not-free "$WORK/one-odd-byte" 0 3 'has mounted partitions' 'cannot read the mount state'
  : >"$WORK/empty-listing"
  : >"$WORK/one-mount"
  printf '/mnt/dr-install\n' >"$WORK/one-mount"
  printf '\n\n\n/mnt/dr-install\n' >"$WORK/after-blanks"
  printf '[SWAP]\n' >"$WORK/swap"
  printf '\n\n\n' >"$WORK/blank-lines"
  # about 2 MB, far over any pipe buffer: the timing is not a race here
  { printf '/mnt/dr-install\n'; awk 'BEGIN { for (i = 0; i < 300000; ++i) print "/dev/loop" i }'; } >"$WORK/mount-huge"
  mount_case lsblk-fails "$WORK/empty-listing" 1 3 'cannot read the mount state' 'has mounted partitions'
  mount_case lsblk-fails-after-output "$WORK/one-mount" 1 3 'cannot read the mount state' 'has mounted partitions'
  mount_case listing-huge "$WORK/mount-huge" 0 3 'has mounted partitions' 'cannot read the mount state'
  mount_case mount-point-after-blank-lines "$WORK/after-blanks" 0 3 'has mounted partitions'
  mount_case swap "$WORK/swap" 0 3 'has mounted partitions'
  mount_case nothing-mounted "$WORK/blank-lines" 0 0 'PAST THE CHECK'
  # the listing must cover the whole disk: `-d` would print the disk alone and a mounted partition could never show
  [ "$(grep -cvx -F -- '-nr -o MOUNTPOINTS /dev/vda' "$WORK/mount-args")" = 0 ] \
    || { echo "FAIL target-mount-check-argv: the check ran '$(tr '\n' '|' <"$WORK/mount-args")', want '-nr -o MOUNTPOINTS /dev/vda'"; fail=1; }
fi

# --- the busy list: an unreadable mount state makes the disk busy, and the disk listing itself is checked ---------------
# make_plan() is extracted whole and run in a driver where resolve_target, say, marker and refuse are shell functions and
# findmnt, lsblk and dr-plan are stubs: the wipe decision is computed for real and nothing is read from the machine.
# shellcheck disable=SC2016  # the single-quoted sed range is literal source lines, never expansions
sed -n '/^make_plan() {$/,/^}$/p' "$HERE/dr-autoinstall" >"$WORK/make-plan.sh"
if [ ! -s "$WORK/make-plan.sh" ] || ! grep -Fq 'dr-plan' "$WORK/make-plan.sh"; then
  echo "FAIL busy-list: make_plan is gone from dr-autoinstall"; fail=1
else
  mkdir -p "$WORK/plan-bin" "$WORK/here-dr" "$WORK/run"
  cat >"$WORK/plan-bin/lsblk" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$STUB_ARGS"
case "$*" in
  '-dnr -o NAME,TYPE') cat "$STUB_DISK_LIST" 2>/dev/null; exit "${STUB_DISK_RC:-0}" ;;
  '-nr -o MOUNTPOINTS /dev/vda') cat "$STUB_VDA" 2>/dev/null; exit "${STUB_VDA_RC:-0}" ;;
  '-nr -o MOUNTPOINTS /dev/vdb') cat "$STUB_VDB" 2>/dev/null; exit "${STUB_VDB_RC:-0}" ;;
  *) exit 0 ;;
esac
EOF
  chmod +x "$WORK/plan-bin/lsblk"
  cat >"$WORK/here-dr/dr-plan" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$STUB_PLAN_ARGS"
printf 'DECISION=install\nTARGET=/dev/vda\n'
EOF
  chmod +x "$WORK/here-dr/dr-plan"
  cat >"$WORK/plan-driver.sh" <<'DRIVER'
#!/usr/bin/env bash
set -uo pipefail
HERE=$1
RUN=$2
CONFIG=""
CONFIG_DISK=""
findmnt() { return 1; }
resolve_target() { :; }
say() { printf 'SAY %s\n' "$*"; }
marker() { printf 'MARKER %s\n' "$*"; }
refuse() { printf 'REFUSED %s\n' "$*"; exit 3; }
# shellcheck disable=SC1091  # the function is extracted from the script under test
. "$3"
make_plan
printf 'PLAN-DONE\n'
DRIVER
  # run_plan DISK_RC VDA_RC VDB_RC : runs make_plan, sets PLAN_RC and PLAN_OUT
  run_plan() {
    : >"$WORK/plan-args"; : >"$WORK/plan-lsblk-args"
    STUB_ARGS=$WORK/plan-lsblk-args STUB_PLAN_ARGS=$WORK/plan-args STUB_DISK_LIST=$WORK/disks \
      STUB_DISK_RC=$1 STUB_VDA=$WORK/mvda STUB_VDA_RC=$2 STUB_VDB=$WORK/mvdb STUB_VDB_RC=$3 \
      PATH="$WORK/plan-bin:$PATH" bash "$WORK/plan-driver.sh" "$WORK/here-dr" "$WORK/run" "$WORK/make-plan.sh" \
      >"$WORK/plan.out" 2>&1
    PLAN_RC=$?
    PLAN_OUT=$(cat "$WORK/plan.out")
  }
  plan_busy() { grep -o -- '--busy [^ ]*' "$WORK/plan-args" | sort | tr '\n' ' '; }
  # busy_case LABEL DISK_RC VDA_RC VDB_RC WANT_BUSY_ARGS
  busy_case() {
    run_plan "$2" "$3" "$4"
    [ "$PLAN_RC" = 0 ] || { echo "FAIL busy-list-$1: make_plan exited $PLAN_RC: $PLAN_OUT"; fail=1; }
    [ "$(plan_busy)" = "$5" ] \
      || { echo "FAIL busy-list-$1: dr-plan was called with busy '$(plan_busy)', want '$5': $PLAN_OUT"; fail=1; }
  }
  free_disks() { : >"$WORK/mvda"; : >"$WORK/mvdb"; }
  printf 'vda disk\nvdb disk\n' >"$WORK/disks"
  printf '\n/mnt/dr-target\n' >"$WORK/vda-mounted"
  printf '/mnt/dr-config\n' >"$WORK/vdb-mounted"
  # vdb's mount state cannot be read: lsblk fails, with no output at all
  free_disks; : >"$WORK/mvdb"
  busy_case vdb-mount-state-unreadable 0 0 1 '--busy vdb '
  printf '%s\n' "$PLAN_OUT" | grep -Fq 'cannot read the mount state of /dev/vdb' \
    || { echo "FAIL busy-list-vdb-mount-state-unreadable: the say line names neither the disk nor the reason: $PLAN_OUT"; fail=1; }
  # ... and fails AFTER printing a mount point: the check that matched must not read as "nothing mounted"
  free_disks; printf '/mnt/dr-config\n' >"$WORK/mvdb"
  busy_case vdb-mount-state-unreadable-after-output 0 0 1 '--busy vdb '
  # a mount state of one invalid UTF-8 byte: not whitespace, so the disk is in use (see the note at the mount cases)
  free_disks; printf '\377\n' >"$WORK/mvdb"
  busy_case vdb-odd-byte-listing-is-busy 0 0 0 '--busy vdb '

  free_disks; cp "$WORK/mount-huge" "$WORK/mvdb"
  busy_case vdb-mount-listing-huge 0 0 0 '--busy vdb '
  # one mounted partition: the reading this test pins ("mounted means busy")
  free_disks; cp "$WORK/vdb-mounted" "$WORK/mvdb"
  busy_case vdb-one-mounted-partition 0 0 0 '--busy vdb '
  # nothing mounted on vdb: the only case where it is not busy, and vda must never be counted either
  free_disks
  busy_case vdb-nothing-mounted 0 0 0 ''
  # both disks mounted: each disk's own listing decides for itself
  cp "$WORK/vda-mounted" "$WORK/mvda"; cp "$WORK/vdb-mounted" "$WORK/mvdb"
  busy_case both-disks-mounted 0 0 0 '--busy vda --busy vdb '
  # the disk listing itself fails: without it the busy list cannot be built at all, so the plan is refused
  free_disks
  run_plan 1 0 0
  if [ "$PLAN_RC" != 3 ]; then
    echo "FAIL busy-list-disk-listing-unreadable: want rc 3 (refuse), got $PLAN_RC: $PLAN_OUT"; fail=1
  fi
  printf '%s\n' "$PLAN_OUT" | grep -Fq 'cannot list the disks' \
    || { echo "FAIL busy-list-disk-listing-unreadable: the refusal does not say the disks could not be listed: $PLAN_OUT"; fail=1; }
  if [ -s "$WORK/plan-args" ]; then
    echo "FAIL busy-list-disk-listing-unreadable: dr-plan was called although no disk could be listed: $(cat "$WORK/plan-args")"; fail=1
  fi
fi

# --- the config medium: a medium that announces itself as the config medium is USED or the install is REFUSED --------
# The block is extracted between its BEGIN/END comments and run in a generated driver: the runner's `refuse` records and
# exits 3, `say`/`marker` record, RUN is a work directory, and lsblk, mount, umount and udevadm are stubs on PATH. A stick
# whose mount fails, or whose label is written `cidata`, used to be skipped silently and the ISO-embedded (or URL, or no)
# config was installed instead: the operator's settings were lost and another disk could be chosen.
# shellcheck disable=SC2016  # the single-quoted sed range is literal source lines, never expansions
sed -n '/^# BEGIN config medium/,/^# END config medium/p' "$HERE/dr-autoinstall" >"$WORK/config-medium.sh"
if [ ! -s "$WORK/config-medium.sh" ] || ! grep -Fq 'dr-install.conf' "$WORK/config-medium.sh"; then
  echo "FAIL config-medium: the BEGIN/END config medium block is gone from dr-autoinstall"; fail=1
else
  mkdir -p "$WORK/cm-bin"
  cat >"$WORK/cm-bin/lsblk" <<'EOF'
#!/bin/sh
printf 'lsblk %s\n' "$*" >>"$STUB_ARGS"
case "$*" in
  '-nrp -o NAME,LABEL') [ -z "${STUB_DEVLIST_FAIL:-}" ] || exit 1; cat "$STUB_DEVICES" 2>/dev/null; exit "${STUB_DEVLIST_RC:-0}" ;;
  '-dno TYPE'*) printf 'part\n'; exit 0 ;;
  '-no PKNAME'*) printf 'sdb\n'; exit 0 ;;
  *) exit 0 ;;
esac
EOF
  cat >"$WORK/cm-bin/mount" <<'EOF'
#!/bin/sh
printf 'mount %s\n' "$*" >>"$STUB_ARGS"
[ "${STUB_MOUNT_RC:-0}" = 0 ] || exit "$STUB_MOUNT_RC"
dest=""; for a in "$@"; do dest=$a; done
cp -R "$STUB_MEDIUM/." "$dest/"
EOF
  cat >"$WORK/cm-bin/umount" <<'EOF'
#!/bin/sh
printf 'umount %s\n' "$*" >>"$STUB_ARGS"
exit 0
EOF
  cat >"$WORK/cm-bin/udevadm" <<'EOF'
#!/bin/sh
printf 'udevadm %s\n' "$*" >>"$STUB_ARGS"
exit "${STUB_UDEVADM_RC:-0}"
EOF
  # stubs that FAIL, each in a directory of its own so the other cases keep the real tool: a filter that fails must
  # refuse, because a selection built from a failed filter could silently yield no medium (or the wrong one)
  for failing in awk sort; do
    mkdir -p "$WORK/cm-bin/fail-$failing"
    cat >"$WORK/cm-bin/fail-$failing/$failing" <<'EOF'
#!/bin/sh
printf 'FAILING-TOOL %s\n' "$*" >>"$STUB_ARGS"
exit 1
EOF
    chmod +x "$WORK/cm-bin/fail-$failing/$failing"
  done
  chmod +x "$WORK/cm-bin/lsblk" "$WORK/cm-bin/mount" "$WORK/cm-bin/umount" "$WORK/cm-bin/udevadm"
  # an `awk` that records its LC_ALL and then runs the real one (review R1): `sort` was pinned to LC_ALL=C, the label
  # COMPARISON is `awk`'s `tolower()`, so a locale that makes tolower("I") something else would skip an upper-case label
  REAL_AWK=$(command -v awk)
  mkdir -p "$WORK/cm-bin/lcall"
  cat >"$WORK/cm-bin/lcall/awk" <<'EOF'
#!/bin/sh
printf 'awk LC_ALL=%s\n' "${LC_ALL-unset}" >>"$STUB_ARGS"
exec "$STUB_REAL_AWK" "$@"
EOF
  chmod +x "$WORK/cm-bin/lcall/awk"
  cat >"$WORK/config-driver.sh" <<'DRIVER'
#!/usr/bin/env bash
set -uo pipefail
RUN=$1
say() { printf 'SAY %s\n' "$*" >>$STUB_ARGS; }
marker() { printf 'MARKER %s\n' "$*" >>$STUB_ARGS; }
refuse() { printf 'REFUSED %s\n' "$*" >>$STUB_ARGS; printf 'REFUSED %s\n' "$*"; exit 3; }
# shellcheck disable=SC1091  # the block is extracted from the script under test
. "$2"
printf 'CONFIG=%s\nCONFIG_SRC=%s\nCONFIG_DISK=%s\n' "$CONFIG" "$CONFIG_SRC" "$CONFIG_DISK"
DRIVER
  # a medium holding dr-install.conf, and one holding only user-data
  MEDIUM_DEFAULT=$WORK/medium-conf; mkdir -p "$MEDIUM_DEFAULT"
  printf 'TARGET_DISK=/dev/sda\nHOSTNAME=from-the-stick\n' >"$MEDIUM_DEFAULT/dr-install.conf"
  MEDIUM_NOCONF=$WORK/medium-noconf; mkdir -p "$MEDIUM_NOCONF"
  printf 'instance-id: iid\n' >"$MEDIUM_NOCONF/user-data"
  # run_config LABEL DEVLIST_RC MOUNT_RC MEDIUM : sets CM_RC, CM_OUT, CM_LOG
  run_config() {
    : >"$WORK/cm.log"
    rm -rf "$WORK/cm-run"; mkdir -p "$WORK/cm-run"
    STUB_ARGS=$WORK/cm.log STUB_DEVICES=$WORK/cm.devices STUB_DEVLIST_RC=$2 STUB_MOUNT_RC=$3 STUB_MEDIUM=$4 \
      STUB_DEVLIST_FAIL='' STUB_UDEVADM_RC=0 \
      PATH="$WORK/cm-bin:$PATH" bash "$WORK/config-driver.sh" "$WORK/cm-run" "$WORK/config-medium.sh" >"$WORK/cm.out" 2>&1
    CM_RC=$?
    CM_OUT=$(cat "$WORK/cm.out")
    CM_LOG=$(cat "$WORK/cm.log")
  }
  # run_devlist DEVLIST_FILE MOUNT_RC MEDIUM [FAILING_TOOL]: the same run with an explicit `lsblk -nrp -o NAME,LABEL`
  # fixture, and optionally with a stub that fails (awk or sort) in front of the real one.
  run_devlist() {
    : >"$WORK/cm.log"
    rm -rf "$WORK/cm-run"; mkdir -p "$WORK/cm-run"
    STUB_ARGS=$WORK/cm.log STUB_DEVICES=$1 STUB_DEVLIST_RC=0 STUB_MOUNT_RC=$2 STUB_MEDIUM=$3 \
      STUB_DEVLIST_FAIL='' STUB_UDEVADM_RC=0 \
      PATH="$WORK/cm-bin${4:+:$WORK/cm-bin/fail-$4}:$PATH" bash "$WORK/config-driver.sh" "$WORK/cm-run" "$WORK/config-medium.sh" \
      >"$WORK/cm.out" 2>&1
    CM_RC=$?
    CM_OUT=$(cat "$WORK/cm.out")
    CM_LOG=$(cat "$WORK/cm.log")
  }
  # run_settle UDEVADM_RC DEVLIST_RC DEVLIST_FAIL: the settle and listing failure paths (the device fixture is case 1's)
  run_settle() {
    : >"$WORK/cm.log"
    rm -rf "$WORK/cm-run"; mkdir -p "$WORK/cm-run"
    STUB_ARGS=$WORK/cm.log STUB_DEVICES=$WORK/cm.devices STUB_DEVLIST_RC=$2 STUB_MOUNT_RC=0 STUB_MEDIUM=$MEDIUM_DEFAULT \
      STUB_DEVLIST_FAIL=$3 STUB_UDEVADM_RC=$1 \
      PATH="$WORK/cm-bin:$PATH" bash "$WORK/config-driver.sh" "$WORK/cm-run" "$WORK/config-medium.sh" >"$WORK/cm.out" 2>&1
    CM_RC=$?
    CM_OUT=$(cat "$WORK/cm.out")
    CM_LOG=$(cat "$WORK/cm.log")
  }
  # run_lcall DEVLIST_FILE MEDIUM : the same run with an `awk` that records its LC_ALL, under a NON-C locale, so a
  # selection that inherits the caller's locale shows it
  run_lcall() {
    : >"$WORK/cm.log"
    rm -rf "$WORK/cm-run"; mkdir -p "$WORK/cm-run"
    LC_ALL=C.UTF-8 STUB_ARGS="$WORK/cm.log" STUB_DEVICES=$1 STUB_DEVLIST_RC=0 STUB_MOUNT_RC=0 STUB_MEDIUM=$2 \
      STUB_DEVLIST_FAIL='' STUB_UDEVADM_RC=0 STUB_REAL_AWK="$REAL_AWK" \
      PATH="$WORK/cm-bin:$WORK/cm-bin/lcall:$PATH" bash "$WORK/config-driver.sh" "$WORK/cm-run" "$WORK/config-medium.sh" \
      >"$WORK/cm.out" 2>&1
    CM_RC=$?
    CM_OUT=$(cat "$WORK/cm.out")
    CM_LOG=$(cat "$WORK/cm.log")
  }
  # cm_case LABEL WANT_RC WANT_TEXT [FORBIDDEN_TEXT]   (the device list and mount state are set by the caller)
  cm_case() {
    [ "$CM_RC" = "$2" ] || { echo "FAIL config-medium-$1: want rc $2, got $CM_RC ($CM_OUT)"; fail=1; }
    printf '%s\n' "$CM_OUT" | grep -Fq -- "$3" \
      || { echo "FAIL config-medium-$1: the outcome does not say '$3': $CM_OUT"; fail=1; }
    if [ -n "${4:-}" ] && printf '%s\n' "$CM_OUT" | grep -Fq -- "$4"; then
      echo "FAIL config-medium-$1: the outcome also says '$4': $CM_OUT"; fail=1
    fi
  }
  # 1. label CIDATA, the medium mounts and holds dr-install.conf: the config is the stick's own bytes
  printf '/dev/sdb\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices"
  run_config x 0 0 "$MEDIUM_DEFAULT"
  cm_case labelled-medium-is-used 0 'CONFIG_SRC=cidata:/dev/sdb1'
  [ -f "$WORK/cm-run/config" ] || { echo "FAIL config-medium-labelled-medium-is-used: no $WORK/cm-run/config was written"; fail=1; }
  if ! cmp -s "$MEDIUM_DEFAULT/dr-install.conf" "$WORK/cm-run/config"; then
    echo "FAIL config-medium-labelled-medium-is-used: the copied config is not the medium's own bytes"; fail=1
  fi
  printf '%s\n' "$CM_OUT" | grep -qx "CONFIG=$WORK/cm-run/config" \
    || { echo "FAIL config-medium-labelled-medium-is-used: CONFIG is not $WORK/cm-run/config: $CM_OUT"; fail=1; }
  printf '%s\n' "$CM_OUT" | grep -qx 'CONFIG_DISK=sdb' \
    || { echo "FAIL config-medium-labelled-medium-is-used: CONFIG_DISK is not sdb: $CM_OUT"; fail=1; }
  # 2. the label counts in ANY letter case: `cidata` and `CiData` are the same config medium
  for variant in cidata CiData; do
    printf '/dev/sdb\n/dev/sdb1 %s\n' "$variant" >"$WORK/cm.devices"
    run_config "$variant" 0 0 "$MEDIUM_DEFAULT"
    cm_case "labelled-medium-$variant-is-used" 0 'CONFIG_SRC=cidata:/dev/sdb1'
    [ -f "$WORK/cm-run/config" ] \
      || { echo "FAIL config-medium-labelled-medium-$variant-is-used: no config was copied from the $variant medium"; fail=1; }
  done
  # 3. a medium labelled like the config medium that cannot be mounted REFUSES (no fallback, no silent skip)
  printf '/dev/sdb\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices"
  run_config x 0 32 "$MEDIUM_DEFAULT"
  cm_case mounted-medium-cannot-mount-REFUSES 3 'cannot mount the CIDATA medium /dev/sdb1' 'CONFIG_SRC=iso-embedded'
  printf '%s\n' "$CM_LOG" | grep -Fq 'mount -o ro /dev/sdb1' \
    || { echo "FAIL config-medium-mounted-medium-cannot-mount-REFUSES: the medium was never mounted: $CM_LOG"; fail=1; }
  # 4. a mounted medium without a top-level dr-install.conf REFUSES; a directory of that name is not the file either
  run_config x 0 0 "$MEDIUM_NOCONF"
  cm_case mounted-medium-without-config-REFUSES 3 'has no top-level dr-install.conf' 'CONFIG_SRC=iso-embedded'
  MEDIUM_DIRCONF=$WORK/medium-dirconf; mkdir -p "$MEDIUM_DIRCONF/dr-install.conf"
  run_config x 0 0 "$MEDIUM_DIRCONF"
  cm_case mounted-medium-config-is-a-directory-REFUSES 3 'has no top-level dr-install.conf'
  # 5. no medium announces itself: no refusal, no config, and mount is never called for a disk that is not one
  for devices in '/dev/sda\n/dev/sdb\n' '/dev/sda\n/dev/sdb1 CIDATA2\n' '/dev/sda\n/dev/sdb1 xcidata\n'; do
    printf '%s' "$devices" >"$WORK/cm.devices"
    run_config x 0 0 "$MEDIUM_DEFAULT"
    cm_case no-medium-is-not-refused 0 'CONFIG='
    printf '%s\n' "$CM_OUT" | grep -qx 'CONFIG_SRC=none' \
      || { echo "FAIL config-medium-no-medium-is-not-refused: CONFIG_SRC is not none: $CM_OUT"; fail=1; }
    if printf '%s\n' "$CM_LOG" | grep -Fq 'mount '; then
      echo "FAIL config-medium-no-medium-is-not-refused: mount was called although no medium is labelled cidata: $CM_LOG"; fail=1
    fi
  done
  # 6. the listing itself fails: the medium cannot be told apart from a target, so nothing is installed
  printf '/dev/sda\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices"
  run_config x 1 0 "$MEDIUM_DEFAULT"
  cm_case device-listing-fails-REFUSES 3 'cannot list block devices'
  # 7. TWO config media are REFUSED before any mount (review X2). The old rule took the first by device name, so an old
  # disk labelled cidata could beat the operator's stick and its config could name another disk. The fixture lists the
  # later name (sdc1) FIRST and writes one label in lower case, so "first as listed" and "upper-case only" are caught too.
  printf '/dev/sdc1 cidata\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices"
  run_config x 0 0 "$MEDIUM_DEFAULT"
  cm_case two-media-REFUSES 3 'more than one CIDATA medium'
  for dev in /dev/sdb1 /dev/sdc1; do
    printf '%s\n' "$CM_OUT" | grep -Fq -- "$dev" \
      || { echo "FAIL config-medium-two-media-REFUSES: the refusal does not name $dev: $CM_OUT"; fail=1; }
  done
  printf '%s\n' "$CM_OUT" | grep -Fq 'Leave exactly one' \
    || { echo "FAIL config-medium-two-media-REFUSES: the refusal does not say to leave exactly one medium: $CM_OUT"; fail=1; }
  if printf '%s\n' "$CM_LOG" | grep -Fq 'mount '; then
    echo "FAIL config-medium-two-media-REFUSES: a medium was mounted although the selection was ambiguous: $CM_LOG"; fail=1
  fi
  # 8. ONE device listed TWICE (lsblk prints a node under each of its parents) is still ONE medium: the names are
  # deduplicated, so the several-media rule does not fire on a single stick
  printf '/dev/sdb\n/dev/sdb1 CIDATA\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices-twice"
  run_devlist "$WORK/cm.devices-twice" 0 "$MEDIUM_DEFAULT"
  cm_case one-device-listed-twice-is-used 0 'CONFIG_SRC=cidata:/dev/sdb1'
  # 9. a label padded with blanks COUNTS (review X4): `lsblk -r` writes a leading or trailing blank as the four
  # characters \x20 and a tab as \x09, so the label reaches the filter as `\x20cidata` / `CIDATA\x20`, not as an
  # inner blank. An inner blank (`CI DATA`) is NOT padding and is not the medium (case 10).
  n=0
  for padded in 'CIDATA\x20' '\x20cidata' '\x09CIDATA\x09'; do
    n=$((n + 1))
    printf '/dev/sdb\n/dev/sdb1 %s\n' "$padded" >"$WORK/cm.devices-padded"
    run_devlist "$WORK/cm.devices-padded" 0 "$MEDIUM_DEFAULT"
    cm_case "blank-padded-label-$n-is-used" 0 'CONFIG_SRC=cidata:/dev/sdb1'
  done
  # 10. an INNER blank is not padding: `CI DATA` is not the config medium (and nothing else is)
  printf '/dev/sdb\n/dev/sdb1 CI\\x20DATA\n' >"$WORK/cm.devices-inner"
  run_devlist "$WORK/cm.devices-inner" 0 "$MEDIUM_DEFAULT"
  cm_case inner-blank-is-not-the-medium 0 'CONFIG_SRC=none'
  if printf '%s\n' "$CM_LOG" | grep -Fq 'mount '; then
    echo "FAIL config-medium-inner-blank-is-not-the-medium: a medium was mounted for the label CI DATA: $CM_LOG"; fail=1
  fi
  # 11. a filter that FAILS refuses (review n2): a selection built from a failed `awk` or `sort` is empty, so the
  # operator's medium would be skipped with no refusal at all
  for failing in awk sort; do
    printf '/dev/sdb\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices"
    run_devlist "$WORK/cm.devices" 0 "$MEDIUM_DEFAULT" "$failing"
    cm_case "selection-$failing-fails-REFUSES" 3 'cannot select the config medium'
    grep -Fq 'FAILING-TOOL' "$WORK/cm.log" \
      || { echo "FAIL config-medium-selection-$failing-fails-REFUSES: the failing $failing was never called, so this case proves nothing: $CM_LOG"; fail=1; }
  done
  # 12. every refusal AFTER a successful mount unmounts the medium first (review n1): a rerun with the same stick would
  # otherwise mount the same device on the same directory again (EBUSY) and the console would say "cannot mount" after
  # the operator had just added the missing file
  printf '/dev/sdb\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices"
  run_config x 0 0 "$MEDIUM_NOCONF"
  # The refusal names BOTH causes a seed-only medium can have now: one stick may carry the installer's config AND
  # cloud-init's seed (L2), so a medium labelled cidata without dr-install.conf is either an operator's stick that lost its
  # config or a cloud-init-only seed attached to the wrong stage. It must not read as "put the install config there".
  cm_case no-config-medium-REFUSES 3 'has no top-level dr-install.conf (a cloud-init-only seed is not an install config)'
  # 12b. ONE medium carrying BOTH is the product's shape (L2): the install config and cloud-init's NoCloud seed live on
  # the same stick, so a medium holding all three files still installs from its dr-install.conf and its seed is never
  # read, copied or unmounted away. A refusal here would make the shipped one-stick flow impossible.
  MEDIUM_BOTH=$WORK/medium-both; mkdir -p "$MEDIUM_BOTH"
  printf 'TARGET_DISK=/dev/sda\nHOSTNAME=one-stick\n' >"$MEDIUM_BOTH/dr-install.conf"
  printf '#cloud-config\nruncmd:\n  - [ true ]\n' >"$MEDIUM_BOTH/user-data"
  printf 'instance-id: one-stick\n' >"$MEDIUM_BOTH/meta-data"
  run_config x 0 0 "$MEDIUM_BOTH"
  cm_case config-and-seed-on-one-medium-INSTALLS 0 'CONFIG_SRC=cidata:/dev/sdb1' 'has no dr-install.conf'
  [ -f "$WORK/cm-run/config" ] || { echo "FAIL config-medium-config-and-seed-on-one-medium-INSTALLS: no config was copied"; fail=1; }
  cmp -s "$MEDIUM_BOTH/dr-install.conf" "$WORK/cm-run/config" \
    || { echo "FAIL config-medium-config-and-seed-on-one-medium-INSTALLS: the copied config is not the medium's own dr-install.conf"; fail=1; }
  # the seed is not this script's business: it neither copies it nor copies it over the config
  [ ! -e "$WORK/cm-run/user-data" ] && [ ! -e "$WORK/cm-run/meta-data" ] \
    || { echo "FAIL config-medium-config-and-seed-on-one-medium-INSTALLS: dr-autoinstall copied the seed files into $WORK/cm-run"; fail=1; }
  printf '%s\n' "$CM_LOG" | grep -Fq 'umount ' \
    || { echo "FAIL config-medium-no-config-medium-unmounts-first: the medium was left mounted: $CM_LOG"; fail=1; }
  # 13. `udevadm settle` is BOUNDED and its failure is NOT a refusal: it only waits for pending udev events, so a
  # failing settle can leave a stick out of the ONE listing, and that is what the line says (nothing is hidden)
  printf '/dev/sdb\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices"
  run_settle 1 0 ''
  cm_case settle-failure-is-not-refused 0 'CONFIG_SRC=cidata:/dev/sdb1'
  printf '%s\n' "$CM_LOG" | grep -Fq 'SAY udevadm settle failed' \
    || { echo "FAIL config-medium-settle-failure-is-not-refused: a failing settle said nothing: $CM_LOG"; fail=1; }
  printf '%s\n' "$CM_LOG" | grep -Fq 'udevadm settle --timeout=30' \
    || { echo "FAIL config-medium-settle-call-is-bounded: the settle call carries no --timeout=30: $CM_LOG"; fail=1; }
  # 14. (numbering continues below) the settle runs BEFORE the single label listing
  # A stick that appears AFTER that listing is not seen at all (DR-174): the installer makes the plan again minutes
  # later and does not look for media then, so `udevadm settle` is a best effort, not a guarantee.
  run_config x 0 0 "$MEDIUM_DEFAULT"
  settle=$(grep -n 'udevadm settle' "$WORK/cm.log" | head -n1 | cut -d: -f1)
  listing=$(grep -n 'lsblk -nrp -o NAME,LABEL' "$WORK/cm.log" | head -n1 | cut -d: -f1)
  if [ -z "$settle" ] || [ -z "$listing" ] || [ "$settle" -ge "$listing" ]; then
    echo "FAIL config-medium-udevadm-settle-before-listing: settle at line '$settle', listing at '$listing': $CM_LOG"; fail=1
  fi
  # 15. the label comparison runs under LC_ALL=C (review R1): only `sort` had it, while `awk` does the tolower()
  # comparison, so the caller's locale decided whether an upper-case label is the medium at all
  printf '/dev/sdb\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices"
  run_lcall "$WORK/cm.devices" "$MEDIUM_DEFAULT"
  cm_case label-comparison-runs-under-LC_ALL_C 0 'CONFIG_SRC=cidata:/dev/sdb1'
  grep -Fxq 'awk LC_ALL=C' "$WORK/cm.log" \
    || { echo "FAIL config-medium-label-comparison-runs-under-LC_ALL_C: awk did not run under LC_ALL=C: $CM_LOG"; fail=1; }
  # 16. the two-media refusal must also cover ONE stick labelled on the disk AND on its partition (a hybrid image,
  # review R6): there is nothing to "remove", the stick itself has to be rewritten. A hybrid medium cannot be mounted
  # either way, so the refusal must come before any mount and name what to do.
  printf '/dev/sdb CIDATA\n/dev/sdb1 CIDATA\n' >"$WORK/cm.devices-hybrid"
  run_devlist "$WORK/cm.devices-hybrid" 0 "$MEDIUM_DEFAULT"
  cm_case hybrid-stick-counts-as-two-and-says-rewrite 3 'more than one CIDATA medium'
  cm_case hybrid-stick-counts-as-two-and-says-rewrite 3 'Leave exactly one device labelled CIDATA'
  cm_case hybrid-stick-counts-as-two-and-says-rewrite 3 'rewrite that stick without the second label'
  if printf '%s\n' "$CM_LOG" | grep -Fq 'mount '; then
    echo "FAIL config-medium-hybrid-stick-counts-as-two-and-says-rewrite: a hybrid medium was mounted although it counts as two: $CM_LOG"; fail=1
  fi
fi

# --- the typed confirmation can be answered where it is asked -----------------------------------------------
# The UNATTENDED entry asks on /dev/console, which the kernel makes the LAST `console=` of its boot line, and
# serial-getty@ttyS0 reads that same line: a VM run (docs/RESULTS-VM-ISO-2026-12-01.md) showed the login prompt echoing
# part of the answer, the installer refusing after 120 s and nothing being erased. For that entry the installer stops
# that console's getty for the duration of the question, in every outcome, and only when the unit the hook started marks
# itself. A run by hand is different: it asks on the terminal it was started from and refuses when it has none. Observed
# in the 2026-12-01 guest run: the command under `sudo`, from a serial login, ran on /dev/pts/0 while the installer read
# the serial console, and the answer was not received (R3b/R3d of docs/RESULTS-VM-CONFIRM-2026-12-01.md, nothing
# written); that `sudo`'s relay took the typed line is INFERRED, not observed, and only that one way of starting a hand
# run was tried, on the code before this change. The block is extracted and run in a driver whose systemctl and stty are
# stubs on PATH; the console and the terminal are regular files, so the answer is their FIRST line and the question is
# appended after it.
# the console, the caller's terminal and the kernel's console list are PLAIN assignments in the script, not
# `${VAR:-default}` values read from the environment or the kernel command line: a stick that edits the cmdline must
# not move the question, and a hand run must not be able to point it at the console
for pin in 'CONFIRM_CONSOLE=/dev/console' 'CONFIRM_TTY=/dev/tty' 'CONSOLE_ACTIVE=/sys/class/tty/console/active'; do
  grep -Fxq "$pin" "$HERE/dr-autoinstall" \
    || { echo "FAIL typed-confirmation-plain-assignments: iso/dr-autoinstall carries no plain $pin line"; fail=1; }
  # the plain line must be the ONLY assignment of that name: `${VAR:-default}` or an earlier override would move it
  [ "$(grep -c "^${pin%%=*}=" "$HERE/dr-autoinstall")" = 1 ] \
    || { echo "FAIL typed-confirmation-plain-assignments: ${pin%%=*} is assigned more than once in iso/dr-autoinstall"; fail=1; }
done
# the unit marks itself, exactly once: a later Environment= line would replace the marker the block above reads
[ "$(grep -c '^Environment=' "$HERE/config-hook")" = 1 ] \
  || { echo "FAIL typed-confirmation-unit-marker: iso/config-hook does not carry exactly one Environment= line"; fail=1; }
grep -Fxq 'Environment=DR_AUTOINSTALL_UNIT=1' "$HERE/config-hook" \
  || { echo "FAIL typed-confirmation-unit-marker: iso/config-hook has no whole-line Environment=DR_AUTOINSTALL_UNIT=1"; fail=1; }
# shellcheck disable=SC2016  # the single-quoted sed range is literal source lines, never expansions
sed -n '/^# BEGIN typed confirmation/,/^# END typed confirmation/p' "$HERE/dr-autoinstall" >"$WORK/typed-confirm.sh"
if [ ! -s "$WORK/typed-confirm.sh" ] || ! grep -Fq 'ERASE' "$WORK/typed-confirm.sh"; then
  echo "FAIL typed-confirmation: the BEGIN/END typed confirmation block is gone from dr-autoinstall"; fail=1
else
  mkdir -p "$WORK/tc-bin"
  # the systemctl stub records whether the question is already in the console file when it is called: the ORDER of the
  # mask and the two restores is read from that, not from the shape of the code
  cat >"$WORK/tc-bin/systemctl" <<'EOF'
#!/bin/sh
if grep -Fq 'ERASE ALL DATA' "$STUB_CONSOLE" 2>/dev/null; then p=1; else p=0; fi
printf 'systemctl %s prompt=%s\n' "$*" "$p" >>"$STUB_ARGS"
case "$*" in
  'mask --runtime --now'*) exit "${STUB_MASK_RC:-0}" ;;
  'unmask --runtime'*) exit "${STUB_UNMASK_RC:-0}" ;;
  'start --no-block'*) exit "${STUB_START_RC:-0}" ;;
esac
exit 0
EOF
  cat >"$WORK/tc-bin/stty" <<'EOF'
#!/bin/sh
printf 'stty %s\n' "$*" >>"$STUB_ARGS"
exit "${STUB_STTY_RC:-0}"
EOF
  chmod +x "$WORK/tc-bin/systemctl" "$WORK/tc-bin/stty"
  cat >"$WORK/tc-driver.sh" <<'DRIVER'
#!/usr/bin/env bash
set -uo pipefail
CONFIRM_CONSOLE=$1
CONSOLE_ACTIVE=$2
CONFIRM_TTY=$3
target=/dev/vda
decision=confirm
cmdline_param() { return 1; }   # no dr.confirm-timeout: the built-in 120 s default applies
say() { printf 'SAY %s\n' "$*" >>"$STUB_ARGS"; }
marker() { printf 'MARKER %s\n' "$*" >>"$STUB_ARGS"; }
refuse() { printf 'REFUSED %s\n' "$*" >>"$STUB_ARGS"; printf 'REFUSED %s\n' "$*"; exit 3; }
# shellcheck disable=SC1091  # the block is extracted from the script under test
. "$4"
printf 'CONFIRMED\n'
DRIVER
  TC_CONSOLE=$WORK/tc-console
  TC_TTY=$WORK/tc-tty
  TC_ACTIVE=$WORK/tc-active
  # a terminal path that cannot be opened: /dev/tty exists as a node even without a controlling terminal, and the OPEN is
  # what fails; a path whose directory does not exist fails it the same way and creates nothing
  TC_NONE=$WORK/tc-no-such-dir/tty
  TC_SCRATCH=$WORK/tc-scratch-tty
  printf 'tty0 ttyS0\n' >"$TC_ACTIVE"
  # tc_exec ACTIVE_FILE TTY_PATH [UNIT] : runs the extracted block with the console and terminal files as they are NOW;
  # sets TC_RC, TC_OUT, TC_LOG. Without a UNIT argument the variable is REMOVED from the environment, which is what a hand
  # run looks like (`0`, `yes` and any other value reach the same hand-run path).
  tc_exec() {
    : >"$WORK/tc.log"
    local unit=${3-unset} extra=()
    [ "$unit" = unset ] || extra=("DR_AUTOINSTALL_UNIT=$unit")
    env -u DR_AUTOINSTALL_UNIT "${extra[@]}" STUB_ARGS="$WORK/tc.log" STUB_CONSOLE="$TC_CONSOLE" \
      STUB_MASK_RC="${STUB_MASK_RC:-0}" STUB_STTY_RC=0 STUB_UNMASK_RC="${STUB_UNMASK_RC:-0}" \
      STUB_START_RC="${STUB_START_RC:-0}" PATH="$WORK/tc-bin:$PATH" \
      bash "$WORK/tc-driver.sh" "$TC_CONSOLE" "$1" "$2" "$WORK/typed-confirm.sh" >"$WORK/tc.out" 2>&1
    TC_RC=$?
    TC_OUT=$(cat "$WORK/tc.out")
    TC_LOG=$(cat "$WORK/tc.log")
  }
  # tc_run ANSWER ACTIVE_FILE [UNIT] : the unattended entry. The answer is the console file's first line (an empty
  # argument writes an empty line: the operator pressed Enter and typed nothing); the terminal path is one nothing can
  # create (its directory does not exist), and a unit path that opened it would only fail, so case 11 gives the unit path
  # an existing terminal file with its own content and asserts it is unchanged.
  tc_run() {
    printf '%s\n' "$1" >"$TC_CONSOLE"
    tc_exec "$2" "$TC_NONE" "${3-unset}"
  }
  # tc_hand TTY_ANSWER CONSOLE_ANSWER [UNIT] : a run by hand. The answer goes to the terminal file and the prompt is
  # appended to it; the console file keeps its own text, and the tests put a DIFFERENT answer there, so a fallback to the
  # console changes the result. The console-list path has no file behind it, so a hand run
  # that read the kernel's console list anyway warns about it and fails tc_no_getty.
  tc_hand() {
    printf '%s\n' "$1" >"$TC_TTY"
    printf '%s\n' "$2" >"$TC_CONSOLE"
    tc_exec "$WORK/tc-no-such-active" "$TC_TTY" "${3-unset}"
  }
  # tc_no_getty LABEL : a hand run calls neither systemctl nor stty, and does not read the kernel's console list at all
  tc_no_getty() {
    if grep -Fq 'systemctl' "$WORK/tc.log" || grep -Fq 'stty' "$WORK/tc.log"; then
      echo "FAIL typed-confirmation-$1: a hand run called systemctl or stty: $TC_LOG"; fail=1
    fi
    if grep -Fq 'console list' "$WORK/tc.log"; then
      echo "FAIL typed-confirmation-$1: a hand run read the kernel's console list: $TC_LOG"; fail=1
    fi
  }
  # tc_tty_prompt LABEL : the question was written to the terminal file, and the console file was left alone
  tc_tty_prompt() {
    grep -Fq 'No install config was found. ERASE ALL DATA on /dev/vda' "$TC_TTY" \
      || { echo "FAIL typed-confirmation-$1: the question is not in the terminal file: $(cat "$TC_TTY" 2>/dev/null)"; fail=1; }
    grep -Fq 'ERASE ALL DATA' "$TC_CONSOLE" \
      && { echo "FAIL typed-confirmation-$1: the question was written to the console file: $(cat "$TC_CONSOLE")"; fail=1; }
  }
  # tc_case LABEL WANT_RC WANT_TEXT [FORBIDDEN_TEXT]
  tc_case() {
    [ "$TC_RC" = "$2" ] || { echo "FAIL typed-confirmation-$1: want rc $2, got $TC_RC ($TC_OUT)"; fail=1; }
    printf '%s\n' "$TC_OUT" | grep -Fq -- "$3" \
      || { echo "FAIL typed-confirmation-$1: the outcome does not say '$3': $TC_OUT"; fail=1; }
    if [ -n "${4:-}" ] && printf '%s\n' "$TC_OUT" | grep -Fq -- "$4"; then
      echo "FAIL typed-confirmation-$1: the outcome also says '$4': $TC_OUT"; fail=1
    fi
  }
  # tc_order LABEL UNIT : masked BEFORE the question, unmask and then start AFTER it, in that order
  tc_order() {
    local label=$1 unit=$2 mask unmask start maskline line call
    mask=$(grep -n -F "systemctl mask --runtime --now $unit" "$WORK/tc.log" | head -n1 | cut -d: -f1)
    unmask=$(grep -n -F "systemctl unmask --runtime $unit" "$WORK/tc.log" | head -n1 | cut -d: -f1)
    start=$(grep -n -F "systemctl start --no-block $unit" "$WORK/tc.log" | head -n1 | cut -d: -f1)
    if [ -z "$mask" ] || [ -z "$unmask" ] || [ -z "$start" ]; then
      echo "FAIL typed-confirmation-$label: mask/unmask/start of $unit is incomplete (mask='$mask' unmask='$unmask' start='$start'): $TC_LOG"; fail=1
      return
    fi
    [ "$mask" -lt "$unmask" ] && [ "$unmask" -lt "$start" ] \
      || { echo "FAIL typed-confirmation-$label: order is mask=$mask unmask=$unmask start=$start, want mask before unmask before start: $TC_LOG"; fail=1; }
    maskline=$(grep -F "systemctl mask --runtime --now $unit" "$WORK/tc.log") || maskline=""
    case "$maskline" in
      *'prompt=0'*) : ;;
      *) echo "FAIL typed-confirmation-$label: the question was already written when $unit was masked: $TC_LOG"; fail=1 ;;
    esac
    for call in 'unmask --runtime' 'start --no-block'; do
      line=$(grep -F "systemctl $call $unit" "$WORK/tc.log") || line=""
      case "$line" in
        *'prompt=1'*) : ;;
        *) echo "FAIL typed-confirmation-$label: '$call $unit' ran before the question was written: $TC_LOG"; fail=1 ;;
      esac
    done
  }
  # tc_source_order : the ORDER of those lines in the extracted block itself. The systemctl stub above cannot tell a
  # restore moved from after the `read` to between the prompt and the `read`: the question is already written in both
  # places, so every prompt= assertion stays green. That move IS the original defect of the 2026-12-01 guest run: the
  # getty is back while the answer waits, so it reads the answer instead of the installer.
  tc_source_order() {
    local mask stty prompt read unmask start
    mask=$(grep -n -F 'systemctl mask --runtime --now' "$WORK/typed-confirm.sh" | head -n1 | cut -d: -f1)
    stty=$(grep -n -F 'stty sane <' "$WORK/typed-confirm.sh" | head -n1 | cut -d: -f1)
    prompt=$(grep -n -F 'No install config was found. ERASE ALL DATA' "$WORK/typed-confirm.sh" | head -n1 | cut -d: -f1)
    read=$(grep -n -F 'read -r -t' "$WORK/typed-confirm.sh" | head -n1 | cut -d: -f1)
    unmask=$(grep -n -F 'systemctl unmask --runtime' "$WORK/typed-confirm.sh" | head -n1 | cut -d: -f1)
    start=$(grep -n -F 'systemctl start --no-block' "$WORK/typed-confirm.sh" | head -n1 | cut -d: -f1)
    if [ -z "$mask" ] || [ -z "$stty" ] || [ -z "$prompt" ] || [ -z "$read" ] || [ -z "$unmask" ] || [ -z "$start" ]; then
      echo "FAIL typed-confirmation-source-order: mask/stty/prompt/read/restore lines are incomplete (mask='$mask' stty='$stty' prompt='$prompt' read='$read' unmask='$unmask' start='$start')"; fail=1
      return
    fi
    [ "$mask" -lt "$stty" ] && [ "$stty" -lt "$prompt" ] \
      || { echo "FAIL typed-confirmation-stty-after-the-mask-before-the-prompt: mask=$mask stty=$stty prompt=$prompt: the line is normalised outside the masked window"; fail=1; }
    [ "$read" -lt "$unmask" ] && [ "$read" -lt "$start" ] \
      || { echo "FAIL typed-confirmation-read-before-the-restore: read=$read unmask=$unmask start=$start: the getty is back while the answer is still being read"; fail=1; }
  }
  tc_source_order
  # 1. the right answer is accepted, and the console's getty is out only for the duration of the question
  tc_run 'ERASE vda' "$TC_ACTIVE" 1
  tc_case right-answer-is-accepted 0 'CONFIRMED'
  tc_order right-answer-is-accepted serial-getty@ttyS0.service
  grep -Fq 'stty sane' "$WORK/tc.log" \
    || { echo "FAIL typed-confirmation-right-answer-is-accepted: stty sane was not run on the console: $TC_LOG"; fail=1; }
  # 2. a wrong answer and nothing typed are both refused, and the console is put back in both cases
  tc_run 'ERASE vdb' "$TC_ACTIVE" 1
  tc_case wrong-answer-REFUSES 3 'no confirmation typed for /dev/vda'
  tc_order wrong-answer-REFUSES serial-getty@ttyS0.service
  tc_run '' "$TC_ACTIVE" 1
  tc_case nothing-typed-REFUSES 3 'no confirmation typed for /dev/vda'
  tc_order nothing-typed-REFUSES serial-getty@ttyS0.service
  # 3. WHICH getty: the console is the LAST word of the kernel's console list, not the first and not always ttyS0
  for entry in 'ttyS1|serial-getty@ttyS1.service' 'hvc0|serial-getty@hvc0.service' 'tty0|getty@tty1.service' \
               'tty0 ttyS0|serial-getty@ttyS0.service'; do
    names=${entry%%|*}; unit=${entry#*|}
    printf '%s\n' "$names" >"$TC_ACTIVE"
    tc_run 'ERASE vda' "$TC_ACTIVE" 1
    tc_case "getty-unit-$names" 0 'CONFIRMED'
    tc_order "getty-unit-$names" "$unit"
  done
  printf 'tty0 ttyS0\n' >"$TC_ACTIVE"
  # 4. RUN BY HAND (no Environment=DR_AUTOINSTALL_UNIT=1): the question goes to the terminal the installer was started
  # from and the answer is read there, so the console file's own (different) answer is never read; no systemctl and no
  # stty call at all, because stopping the console's getty would end the very login session the operator typed in
  tc_hand 'ERASE vda' 'ERASE vdb'
  tc_case hand-run-asks-on-the-terminal 0 'CONFIRMED' 'REFUSED'
  tc_no_getty hand-run-asks-on-the-terminal
  tc_tty_prompt hand-run-asks-on-the-terminal
  [ "$(cat "$TC_CONSOLE")" = 'ERASE vdb' ] \
    || { echo "FAIL typed-confirmation-hand-run-asks-on-the-terminal: the console file changed: $(cat "$TC_CONSOLE")"; fail=1; }
  # 4b. a hand run with a WRONG answer, and one with NOTHING typed, are both refused. The console file holds the RIGHT
  # answer in both, so a script that falls back to the console after a wrong terminal answer, or that accepts any answer
  # on a hand run, passes neither case: the wipe is refused whatever the terminal answered.
  tc_hand 'ERASE vdb' 'ERASE vda'
  tc_case hand-run-wrong-answer-REFUSES 3 'no confirmation typed for /dev/vda' 'CONFIRMED'
  tc_no_getty hand-run-wrong-answer-REFUSES
  tc_tty_prompt hand-run-wrong-answer-REFUSES
  tc_hand '' 'ERASE vda'
  tc_case hand-run-nothing-typed-REFUSES 3 'no confirmation typed for /dev/vda' 'CONFIRMED'
  tc_no_getty hand-run-nothing-typed-REFUSES
  tc_tty_prompt hand-run-nothing-typed-REFUSES
  # 5. a mask that FAILS is reported and never changes the decision: stty still runs, the right answer is accepted
  STUB_MASK_RC=1
  tc_run 'ERASE vda' "$TC_ACTIVE" 1
  STUB_MASK_RC=0
  tc_case failing-mask-is-reported-and-accepted 0 'CONFIRMED'
  grep -Fq 'SAY could not stop the getty serial-getty@ttyS0.service' "$WORK/tc.log" \
    || { echo "FAIL typed-confirmation-failing-mask-is-reported-and-accepted: a failing mask said nothing: $TC_LOG"; fail=1; }
  grep -Fq 'stty sane' "$WORK/tc.log" \
    || { echo "FAIL typed-confirmation-failing-mask-is-reported-and-accepted: stty sane did not run although the mask was attempted: $TC_LOG"; fail=1; }
  # 6. a console list that cannot be read (missing or empty): a SAY line, no getty touched, the question is still asked
  : >"$WORK/tc-empty-active"
  for active in "$WORK/tc-no-active" "$WORK/tc-empty-active"; do
    tc_run 'ERASE vda' "$active" 1
    tc_case "unreadable-console-list-$active" 0 'CONFIRMED'
    grep -Fq 'SAY cannot read the console list' "$WORK/tc.log" \
      || { echo "FAIL typed-confirmation-unreadable-console-list-$active: no SAY line warns about the console list: $TC_LOG"; fail=1; }
    if grep -Fq 'systemctl' "$WORK/tc.log" || grep -Fq 'stty' "$WORK/tc.log"; then
      echo "FAIL typed-confirmation-unreadable-console-list-$active: a getty was touched although its name is unknown: $TC_LOG"; fail=1
    fi
  done
  # 7. a failing unmask or start is reported with a SAY line and never changes the decision: the restore runs before the
  # answer is judged, so the right answer is still accepted and a wrong one is still refused (both, not one)
  STUB_UNMASK_RC=1
  tc_run 'ERASE vda' "$TC_ACTIVE" 1
  STUB_UNMASK_RC=0
  tc_case failing-unmask-is-reported-and-accepted 0 'CONFIRMED'
  tc_order failing-unmask-is-reported-and-accepted serial-getty@ttyS0.service
  grep -Fq 'SAY could not unmask the getty serial-getty@ttyS0.service' "$WORK/tc.log" \
    || { echo "FAIL typed-confirmation-failing-unmask-is-reported-and-accepted: a failing unmask said nothing: $TC_LOG"; fail=1; }
  STUB_START_RC=1
  tc_run 'ERASE vda' "$TC_ACTIVE" 1
  tc_case failing-start-is-reported-and-accepted 0 'CONFIRMED'
  grep -Fq 'SAY could not start the getty serial-getty@ttyS0.service again' "$WORK/tc.log" \
    || { echo "FAIL typed-confirmation-failing-start-is-reported-and-accepted: a failing start said nothing: $TC_LOG"; fail=1; }
  tc_run 'ERASE vdb' "$TC_ACTIVE" 1
  STUB_START_RC=0
  tc_case failing-start-does-not-change-the-decision 3 'no confirmation typed for /dev/vda'
  # 8. a failing unmask does not change the decision in the OTHER direction either: with a wrong answer the install is
  # still refused, and the SAY line appears (case 7 covers the accepted right answer)
  STUB_UNMASK_RC=1
  tc_run 'ERASE vdb' "$TC_ACTIVE" 1
  STUB_UNMASK_RC=0
  tc_case failing-unmask-with-a-wrong-answer-REFUSES 3 'no confirmation typed for /dev/vda' 'CONFIRMED'
  grep -Fq 'SAY could not unmask the getty serial-getty@ttyS0.service' "$WORK/tc.log" \
    || { echo "FAIL typed-confirmation-failing-unmask-with-a-wrong-answer-REFUSES: a failing unmask said nothing: $TC_LOG"; fail=1; }
  # 9. a hand run with NO terminal at all (a service, ssh without a tty) is refused BEFORE any question, and there is no
  # fallback to the console: the console file holds the RIGHT answer and stays untouched
  printf 'ERASE vda\n' >"$TC_CONSOLE"
  : >"$TC_TTY"
  tc_exec "$TC_ACTIVE" "$TC_NONE"
  tc_case hand-run-without-a-terminal-REFUSES 3 'no terminal to ask on /dev/vda' 'CONFIRMED'
  tc_case hand-run-without-a-terminal-REFUSES 3 'run the installer from a terminal'
  grep -Fq 'ERASE ALL DATA' "$WORK/tc.out" \
    && { echo "FAIL typed-confirmation-hand-run-without-a-terminal-REFUSES: the question was written although there is no terminal: $TC_OUT"; fail=1; }
  [ "$(cat "$TC_CONSOLE")" = 'ERASE vda' ] \
    || { echo "FAIL typed-confirmation-hand-run-without-a-terminal-REFUSES: the console file changed: $(cat "$TC_CONSOLE")"; fail=1; }
  # 9b. a terminal path that EXISTS but cannot be opened: a directory, for which `-r` and `-w` both hold. Only the OPEN
  # fails, so a hand path that tested readability with `[ -r ] && [ -w ]` instead of opening it goes on, fails to write
  # the question (the redirect target is a directory) and refuses with the wrong message (the read fails, so it still
  # writes no disk)
  printf 'ERASE vda\n' >"$TC_CONSOLE"
  mkdir -p "$WORK/tc-dir"
  tc_exec "$TC_ACTIVE" "$WORK/tc-dir"
  tc_case hand-run-unopenable-terminal-REFUSES 3 'no terminal to ask on /dev/vda' 'CONFIRMED'
  [ "$(cat "$TC_CONSOLE")" = 'ERASE vda' ] \
    || { echo "FAIL typed-confirmation-hand-run-unopenable-terminal-REFUSES: the console file changed: $(cat "$TC_CONSOLE")"; fail=1; }
  # 10. `DR_AUTOINSTALL_UNIT` is exactly `1` or nothing: `0`, `yes` and any other value are a HAND RUN (the marker is
  # the unit's, not a general on/off switch), so they ask on the terminal and touch no getty
  for unit in 0 yes; do
    tc_hand 'ERASE vda' 'ERASE vdb' "$unit"
    tc_case "marker-$unit-is-a-hand-run" 0 'CONFIRMED' 'REFUSED'
    tc_no_getty "marker-$unit-is-a-hand-run"
    tc_tty_prompt "marker-$unit-is-a-hand-run"
  done
  # 11. the unattended entry never touches the terminal path: it is given an existing terminal file with its own content
  # and must leave it byte for byte as it was, which a unit path that writes the prompt or the answer there cannot do
  printf 'scratch terminal line\n' >"$TC_SCRATCH"
  cp "$TC_SCRATCH" "$WORK/tc-scratch-want"
  printf 'ERASE vda\n' >"$TC_CONSOLE"
  tc_exec "$TC_ACTIVE" "$TC_SCRATCH" 1
  tc_case unit-run-does-not-touch-the-terminal 0 'CONFIRMED'
  cmp -s "$TC_SCRATCH" "$WORK/tc-scratch-want" \
    || { echo "FAIL typed-confirmation-unit-run-does-not-touch-the-terminal: the unit path changed the terminal file: $(cat "$TC_SCRATCH")"; fail=1; }
fi

# --- resolve_target: an UNWRITABLE resolved-config write must refuse (B2) -------------------------------------------------
# `sed ... >"$RUN/config.resolved"` threw the write's status away: an empty or cut result drops TARGET_DISK, and the plan
# then falls back to the only-disk rule. resolve_target is extracted whole and run in a driver; $RUN/config.resolved is
# pre-made as a DIRECTORY so the redirection fails (the shape of a tmpfs write failure), and the `[ -b "$real" ]` test is
# rewritten to `[ -e "$real" ]` (the lane has no block device) with readlink stubbed. Exactly one source line of the
# extracted copy may change, and that line is asserted.
# shellcheck disable=SC2016  # the sed program is a literal source line, never an expansion
sed -n '/^resolve_target() {$/,/^}$/p' "$HERE/dr-autoinstall" >"$WORK/resolve-target.sh"
if [ ! -s "$WORK/resolve-target.sh" ] || ! grep -Fq 'config.resolved' "$WORK/resolve-target.sh"; then
  echo "FAIL resolve-target-write: resolve_target is gone from dr-autoinstall"; fail=1
else
  # shellcheck disable=SC2016  # a literal source line of the extracted copy, never an expansion
  sed -i 's@\[ -b "$real" \]@[ -e "$real" ]@' "$WORK/resolve-target.sh"
  # shellcheck disable=SC2016  # the two searched texts are literal source lines, never expansions
  if [ "$(grep -c -- '-e "$real"' "$WORK/resolve-target.sh")" != 1 ] || grep -Fq -- '-b "$real"' "$WORK/resolve-target.sh"; then
    echo "FAIL resolve-target-write-control: the extraction rewrote more or less than the one block-device test"; fail=1
  fi
  mkdir -p "$WORK/rt-bin"
  cat >"$WORK/rt-bin/readlink" <<'EOF'
#!/bin/sh
printf '%s\n' "$STUB_REAL"
EOF
  chmod +x "$WORK/rt-bin/readlink"
  cat >"$WORK/rt-driver.sh" <<'DRIVER'
#!/usr/bin/env bash
set -uo pipefail
RUN=$1
CONFIG=$2
CONFIG_ORIG=$2
say() { :; }
marker() { :; }
refuse() { printf 'REFUSED %s\n' "$*"; exit 3; }
# shellcheck disable=SC1091  # the function is extracted from the script under test
. "$3"
resolve_target
printf 'CONFIG=%s\n' "$CONFIG"
DRIVER
  mkdir -p "$WORK/rt-run"
  printf 'TARGET_DISK=/dev/disk/by-id/usb-stick-0:0\nHOSTNAME=h1\n' >"$WORK/rt.conf"
  : >"$WORK/rt-device"   # so `[ -e ... ]` is true without a block device
  PATH="$WORK/rt-bin:$PATH" STUB_REAL=$WORK/rt-device bash "$WORK/rt-driver.sh" "$WORK/rt-run" "$WORK/rt.conf" \
    "$WORK/resolve-target.sh" >"$WORK/rt.out" 2>&1
  RT_RC=$?
  # the positive control: with a writable $RUN the resolved config exists and CONFIG points at it
  if [ "$RT_RC" != 0 ] || ! grep -qx "CONFIG=$WORK/rt-run/config.resolved" "$WORK/rt.out" \
     || ! grep -qx "TARGET_DISK=$WORK/rt-device" "$WORK/rt-run/config.resolved"; then
    echo "FAIL resolve-target-write-control: the writable control run failed (rc=$RT_RC, out '$(tr '\n' ' ' <"$WORK/rt.out"))', so the unwritable case below proves nothing"; fail=1
  fi
  mkdir -p "$WORK/rt-run-dir"; rm -rf "$WORK/rt-run-dir/config.resolved"
  mkdir -p "$WORK/rt-run-dir/config.resolved"   # the write target is a directory: the redirection fails
  PATH="$WORK/rt-bin:$PATH" STUB_REAL=$WORK/rt-device bash "$WORK/rt-driver.sh" "$WORK/rt-run-dir" "$WORK/rt.conf" \
    "$WORK/resolve-target.sh" >"$WORK/rt-dir.out" 2>&1
  RT_DIR_RC=$?
  if [ "$RT_DIR_RC" != 3 ]; then
    echo "FAIL resolve-target-write-unwritable-REFUSES: want rc 3, got $RT_DIR_RC ($(tr '\n' ' ' <"$WORK/rt-dir.out")): the config.TARGET_DISK was silently dropped"; fail=1
  fi
  grep -q 'cannot write the resolved config' "$WORK/rt-dir.out" \
    || { echo "FAIL resolve-target-write-unwritable-REFUSES: the refusal does not say 'cannot write the resolved config': $(tr '\n' ' ' <"$WORK/rt-dir.out")"; fail=1; }
fi

# The generated-password plaintext and its marker must not come back (DR-146).
if grep -q 'ROOT-PASSWORD-GENERATED' "$HERE/dr-autoinstall"; then
  echo "FAIL dr-146: dr-autoinstall still prints the generated root password"; fail=1
fi
if grep -q 'ROOT-PASSWORD-GENERATED' "$HERE/../poc/install-btrfs.sh" 2>/dev/null; then
  echo "FAIL dr-146: install-btrfs.sh still prints a generated root password"; fail=1
fi
# shellcheck disable=SC2016  # the searched text is the script's literal source line
grep -Fq 'marker "ROOT-PASSWORD source=$(password_source' "$HERE/dr-autoinstall" \
  || { echo "FAIL dr-146: the source-only marker is missing"; fail=1; }
[ "$fail" = 0 ] && echo "test-dr-autoinstall-guard: OK"
exit "$fail"
