#!/usr/bin/env bash
# Offline test of iso/dr-parse-hostkeys: it turns the console host-key markers of an install into the pins stored beside
# a base image. One line of input becomes `<type> <base64>`; anything that cannot be pinned fails with nothing printed.
#
# The input is text (a serial log or the installer's stdout), so no disk, no guest and no mount is involved.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARSE="$HERE/dr-parse-hostkeys"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
fail=0
cases=0

bad() { echo "FAIL $*"; fail=1; }
ok_case() { cases=$((cases + 1)); }
header='DR-AUTOINSTALL-HOSTKEY'
ED_KEY='AAAAC3NzaC1lZDI1NTE5AAAAIexampleEdHostKey'
RSA_KEY='AAAAB3NzaC1yc2EAAAADAQABAAABgQexampleRsaHostKey'
ECDSA_KEY='AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYexampleEcdsaHostKey'
SHORT_KEY='AAAAC3NzaC1lZDI1NTE5AAAAIexampleShortHostKey'
# The journal console prefix a real ISO install writes in front of every line: the unit runs with
# StandardOutput=journal+console (iso/config-hook), so the serial log carries `[ <seconds>] dr-autoinstall[<pid>]: `.
STAMP='[ 1097.958299]'

parses() { # parses LABEL FILE WANT_LINES (one pin per line, no trailing separator: $(...) strips it)
  local label=$1 file=$2 want=$3 out rc
  out=$("$PARSE" "$file" 2>"$WORK/$label.err"); rc=$?
  ok_case
  [ "$rc" = 0 ] || bad "$label: rc=$rc, want 0 ($(tr '\n' ' ' <"$WORK/$label.err"))"
  ok_case
  [ "$out" = "$want" ] || bad "$label: output '$out', want '$want'"
}

fails() { # fails LABEL FILE NEEDLE_IN_DIAGNOSIS
  local label=$1 file=$2 needle=$3 out rc
  out=$("$PARSE" "$file" 2>"$WORK/$label.err"); rc=$?
  ok_case
  [ "$rc" != 0 ] || bad "$label: rc=0, want a refusal"
  ok_case
  [ -z "$out" ] || bad "$label: refused but printed '$out'"
  ok_case
  grep -qF "$needle" "$WORK/$label.err" || bad "$label: the refusal does not name the trouble: $(cat "$WORK/$label.err")"
}

# --- what the installer actually prints (iso/dr-parse-hostkeys: header <type> <base64>), with serial noise around it
{
  printf '%s\n' 'install-btrfs: + debootstrap --include=linux-image-amd64,grub-efi-amd64' \
    'install-btrfs: done. Shut the guest down and boot from /dev/vdb alone.'
  printf '%s %s %s\n' "$header" ssh-ed25519 "$ED_KEY"
  printf '%s %s %s\n' "$header" ssh-rsa "$RSA_KEY"
} >"$WORK/install.out"
parses installer-output "$WORK/install.out" "$(printf 'ssh-ed25519 %s\nssh-rsa %s' "$ED_KEY" "$RSA_KEY")"

# --- uniqueness, order of first appearance, and repeats of the same key
{
  printf '%s %s %s\n' "$header" ssh-ed25519 "$ED_KEY"
  printf '%s %s %s\n' "$header" ssh-rsa "$RSA_KEY"
  printf '%s %s %s\n' "$header" ssh-ed25519 "$ED_KEY"
  printf '%s %s %s\n' "$header" ecdsa-sha2-nistp256 "$ECDSA_KEY"
} >"$WORK/repeats.out"
parses repeated-lines "$WORK/repeats.out" \
  "$(printf 'ssh-ed25519 %s\nssh-rsa %s\necdsa-sha2-nistp256 %s' "$ED_KEY" "$RSA_KEY" "$ECDSA_KEY")"

# --- one trailing CR per line is ignored (a serial log may carry CRLF)
printf '%s %s %s\r\n%s %s %s\r\n' "$header" ssh-ed25519 "$ED_KEY" "$header" ssh-rsa "$RSA_KEY" >"$WORK/crlf.out"
parses crlf "$WORK/crlf.out" "$(printf 'ssh-ed25519 %s\nssh-rsa %s' "$ED_KEY" "$RSA_KEY")"

# --- base64 padding ('=') is part of the key, not a separator
printf '%s %s %s=\n' "$header" ssh-ed25519 "$ED_KEY" >"$WORK/padded.out"
parses padded-key "$WORK/padded.out" "ssh-ed25519 $ED_KEY="

# --- the line a real ISO install writes: one journal console prefix in front of the bare marker line. The serial log
# around it is the install's own other output, and each line ends with CR (5 VM installs, 3 markers each, 2026-11-30).
{
  printf '%s\r\n' 'install-btrfs: + debootstrap --include=linux-image-amd64,grub-efi-amd64'
  printf '%s\r\n' "[  25.101010] systemd[1]: Started dr-autoinstall.service - debian-rollback unattended install."
  printf '%s dr-autoinstall[1408]: %s %s %s\r\n' '[ 1097.958299]' "$header" ssh-ed25519 "$ED_KEY"
  printf '%s dr-autoinstall[1408]: %s %s %s\r\n' '[ 1098.120001]' "$header" ssh-rsa "$RSA_KEY"
  printf '%s dr-autoinstall[1408]: %s %s %s\r\n' '[ 1098.240002]' "$header" ecdsa-sha2-nistp256 "$ECDSA_KEY"
  printf '%s\r\n' '[ 1099.300003] dr-autoinstall[1408]: DR-AUTOINSTALL-DONE rc=0'
} >"$WORK/serial-log.out"
parses serial-log-shaped "$WORK/serial-log.out" \
  "$(printf 'ssh-ed25519 %s\nssh-rsa %s\necdsa-sha2-nistp256 %s' "$ED_KEY" "$RSA_KEY" "$ECDSA_KEY")"

# --- the stamp's width is the kernel's, not ours: padded and never-padded both count
printf '%s dr-autoinstall[77]: %s %s %s\n' '[    7.123456]' "$header" ssh-ed25519 "$ED_KEY" >"$WORK/padded-stamp.out"
parses padded-stamp "$WORK/padded-stamp.out" "ssh-ed25519 $ED_KEY"
printf '%s %s %s\n%s dr-autoinstall[77]: %s %s %s\n' "$header" ssh-ed25519 "$ED_KEY" '[123456.000001]' "$header" ssh-rsa "$RSA_KEY" \
  >"$WORK/unpadded-stamp.out"
parses unpadded-stamp "$WORK/unpadded-stamp.out" "$(printf 'ssh-ed25519 %s\nssh-rsa %s' "$ED_KEY" "$RSA_KEY")"

# --- bare and prefixed forms of the same line are the same pin, printed once
printf '%s %s %s\n%s dr-autoinstall[1408]: %s %s %s\n' "$header" ssh-ed25519 "$ED_KEY" "$STAMP" "$header" ssh-ed25519 "$ED_KEY" \
  >"$WORK/mixed-forms.out"
parses mixed-bare-and-prefixed "$WORK/mixed-forms.out" "ssh-ed25519 $ED_KEY"

# --- a prefixed line through stdin as well
ok_case
out=$({ printf 'noise before\n'; printf '%s dr-autoinstall[1408]: %s %s %s\n' "$STAMP" "$header" ssh-ed25519 "$ED_KEY"; } | "$PARSE" -); rc=$?
[ "$rc" = 0 ] && [ "$out" = "ssh-ed25519 $ED_KEY" ] || bad "stdin-prefixed: rc=$rc output='$out'"

# --- stdin, so a pipe works
ok_case
out=$({ printf 'noise before\n'; printf '%s %s %s\n' "$header" ssh-ed25519 "$ED_KEY"; } | "$PARSE" -); rc=$?
[ "$rc" = 0 ] && [ "$out" = "ssh-ed25519 $ED_KEY" ] || bad "stdin: rc=$rc output='$out'"

# --- refusals
only_rsa() { printf '%s %s %s\n' "$header" ssh-rsa "$RSA_KEY"; }
only_rsa >"$WORK/no-ed25519.out"
fails no-ed25519 "$WORK/no-ed25519.out" 'no ssh-ed25519'
printf '%s\n' 'install-btrfs: done. Shut the guest down and boot from /dev/vdb alone.' >"$WORK/no-marker.out"
fails no-marker-line-at-all "$WORK/no-marker.out" 'no ssh-ed25519'
printf '%s %s %s\n%s %s %s\n' "$header" ssh-ed25519 "$ED_KEY" "$header" ssh-ed25519 "$SHORT_KEY" \
  >"$WORK/two-ed25519-keys.out"
fails one-type-two-keys "$WORK/two-ed25519-keys.out" 'ssh-ed25519 appears with two different keys'
# A cut-short line (the console dropped its tail) must not be pinned. A cut that keeps the type but loses the key field
# is refused by the line rule; a cut inside the base64 is indistinguishable from a second key of the same type and is
# refused by the one-type-two-keys rule below.
printf '%s %s %s\n%s %s\n' "$header" ssh-ed25519 "$ED_KEY" "$header" ssh-ed25519 >"$WORK/cut-short.out"
fails cut-short-line "$WORK/cut-short.out" 'does not match the line rule'
printf '%s %s %s\n%s %s %s\n' "$header" ssh-ed25519 "$ED_KEY" "$header" ssh-ed25519 "${ED_KEY:0:24}" \
  >"$WORK/truncated-base64.out"
fails truncated-base64-is-a-second-key "$WORK/truncated-base64.out" 'appears with two different keys'
# Kernel text appended to the marker (interleaved output on the console) must not be pinned either.
printf '%s %s %s\n%s %s %s [12345.678] br0: link up\n' "$header" ssh-ed25519 "$ED_KEY" "$header" ssh-rsa "$RSA_KEY" \
  >"$WORK/kernel-text.out"
fails kernel-text-appended "$WORK/kernel-text.out" 'does not match the line rule'
# Leading text on the same line, and the marker prefix alone.
printf 'kernel: %s %s %s\n' "$header" ssh-ed25519 "$ED_KEY" >"$WORK/leading-text.out"
fails text-before-the-line "$WORK/leading-text.out" 'does not match the line rule'
printf '%s\n' "$header" >"$WORK/header-only.out"
fails header-without-a-key "$WORK/header-only.out" 'does not match the line rule'
# The comment field the installer drops must not appear in a pin; a comment here means the line is not ours.
printf '%s %s %s root@drpoc\n' "$header" ssh-ed25519 "$ED_KEY" >"$WORK/with-comment.out"
fails comment-on-a-marker-line "$WORK/with-comment.out" 'does not match the line rule'
# A key type the installer never prints cannot be a pin.
printf '%s ssh-dss %s\n' "$header" "$ED_KEY" >"$WORK/wrong-type.out"
fails unknown-key-type "$WORK/wrong-type.out" 'does not match the line rule'
# Nothing at all is also "no ssh-ed25519 line".
: >"$WORK/empty.out"
fails empty-input "$WORK/empty.out" 'no ssh-ed25519'

# --- the journal console prefix is the ONLY text a marker line may carry, and it must be exactly the prefix the
# installer's unit produces: any other identifier, a doubled prefix, a missing stamp or pid, or text in front of or
# behind the line is refused. Each file below holds one good ed25519 line, so the offending line is the only trouble.
good_ed() { printf '%s %s %s\n' "$header" ssh-ed25519 "$ED_KEY"; }
{
  good_ed
  printf '[ %s] systemd[1]: %s %s %s\n' '1097.958299' "$header" ssh-ed25519 "$SHORT_KEY"
} >"$WORK/other-identifier.out"
fails other-identifier "$WORK/other-identifier.out" 'does not match the line rule'
{
  good_ed
  printf '%s dr-autoinstall-x[12]: %s %s %s\n' "$STAMP" "$header" ssh-ed25519 "$SHORT_KEY"
} >"$WORK/other-identifier-similar.out"
fails other-identifier-lookalike "$WORK/other-identifier-similar.out" 'does not match the line rule'
{
  good_ed
  printf '%s dr-autoinstall[1408]: %s %s %s [12345.678] br0: link up\n' "$STAMP" "$header" ssh-ed25519 "$SHORT_KEY"
} >"$WORK/prefixed-kernel-text.out"
fails kernel-text-after-prefixed-line "$WORK/prefixed-kernel-text.out" 'does not match the line rule'
{
  good_ed
  printf '%s dr-autoinstall[1408]: %s dr-autoinstall[1408]: %s %s %s\n' "$STAMP" "$STAMP" "$header" ssh-ed25519 "$SHORT_KEY"
} >"$WORK/double-prefix.out"
fails prefix-twice "$WORK/double-prefix.out" 'does not match the line rule'
{
  good_ed
  printf 'dr-autoinstall[1408]: %s %s %s\n' "$header" ssh-ed25519 "$SHORT_KEY"
} >"$WORK/identifier-without-stamp.out"
fails identifier-without-stamp "$WORK/identifier-without-stamp.out" 'does not match the line rule'
{
  good_ed
  printf '%s %s %s %s\n' "$STAMP" "$header" ssh-ed25519 "$SHORT_KEY"
} >"$WORK/stamp-without-identifier.out"
fails stamp-without-identifier "$WORK/stamp-without-identifier.out" 'does not match the line rule'
{
  good_ed
  printf 'kernel: %s dr-autoinstall[1408]: %s %s %s\n' "$STAMP" "$header" ssh-ed25519 "$SHORT_KEY"
} >"$WORK/text-before-prefix.out"
fails text-before-prefix "$WORK/text-before-prefix.out" 'does not match the line rule'
{
  good_ed
  printf 'dr-autoinstall: %s %s %s\n' "$header" ssh-ed25519 "$SHORT_KEY"
} >"$WORK/identifier-without-pid.out"
fails identifier-without-pid "$WORK/identifier-without-pid.out" 'does not match the line rule'
# Two different ed25519 keys are two keys whichever form each arrived in.
printf '%s dr-autoinstall[1408]: %s %s %s\n%s %s %s\n' "$STAMP" "$header" ssh-ed25519 "$ED_KEY" \
  "$header" ssh-ed25519 "$SHORT_KEY" >"$WORK/two-ed25519-prefixed-and-bare.out"
fails two-ed25519-keys-mixed-forms "$WORK/two-ed25519-prefixed-and-bare.out" 'ssh-ed25519 appears with two different keys'

# --- usage errors, and a named refusal for an unreadable file
"$PARSE" >/dev/null 2>"$WORK/usage.err"; rc=$?
ok_case
[ "$rc" = 2 ] || bad "no argument: rc=$rc, want 2"
ok_case
grep -qF 'usage: dr-parse-hostkeys FILE' "$WORK/usage.err" || bad "no argument: the usage line is missing"
"$PARSE" "$WORK/does-not-exist" >"$WORK/missing.out" 2>"$WORK/missing.err"; rc=$?
ok_case
[ "$rc" = 1 ] || bad "missing file: rc=$rc, want 1"
ok_case
[ ! -s "$WORK/missing.out" ] || bad "missing file: output was printed"
ok_case
grep -qF 'not a readable regular file' "$WORK/missing.err" || bad "missing file: the refusal does not name it"

# --- the installer and the parser are one contract: the line rule the installer builds its markers from, and the
# prefix that must be dr-autoinstall's marker prefix
INSTALL=$HERE/../poc/install-btrfs.sh
ok_case
grep -Fq "marker \"HOSTKEY \$type \$b64\"" "$INSTALL" \
  || bad "the installer no longer builds its host-key line through marker(), so the prefix can drift from dr-autoinstall's"
ok_case
grep -Fq 'DR-AUTOINSTALL-$*' "$INSTALL" \
  || bad "the installer's marker prefix is no longer DR-AUTOINSTALL-"

# --- the unit and the parser are one contract: the prefix the parser accepts is the prefix dr-autoinstall's unit writes.
# journal+console sends every installer line to the serial log through journald, which prepends `[ <seconds>]
# <SyslogIdentifier>[<pid>]: `; a different StandardOutput, or a SyslogIdentifier= line, changes that prefix and would
# make the parser refuse the real log (or accept a shape nothing writes).
HOOK=$HERE/config-hook
ok_case
grep -Fq 'ExecStart=/opt/dr/dr-autoinstall' "$HOOK" \
  || bad "iso/config-hook no longer starts /opt/dr/dr-autoinstall, so the parser's prefix was written for another unit"
ok_case
grep -Fq 'StandardOutput=journal+console' "$HOOK" \
  || bad "iso/config-hook no longer sets StandardOutput=journal+console, so the serial prefix the parser accepts is not what the unit writes"
ok_case
! grep -Fq 'SyslogIdentifier=' "$HOOK" \
  || bad "iso/config-hook sets SyslogIdentifier=, which changes the console prefix the parser accepts"

[ "$fail" = 0 ] && echo "test-dr-parse-hostkeys: OK ($cases cases)"
exit "$fail"
