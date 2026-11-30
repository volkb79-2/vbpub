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
[ "$fail" = 0 ] && echo "test-dr-autoinstall-guard: OK"
exit "$fail"
