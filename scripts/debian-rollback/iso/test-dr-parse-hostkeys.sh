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

[ "$fail" = 0 ] && echo "test-dr-parse-hostkeys: OK ($cases cases)"
exit "$fail"
