#!/usr/bin/env bash
# Offline test of install-btrfs.sh's SSH work: the optional root authorised key, the no-password sshd drop-in, and the
# host-key lines the installer prints at the end. Nothing touches a disk, a mount or this machine's /etc: the installer's
# own helpers are extracted and run against fixture directories in a temporary tree.
#
# The helpers are the installer's own code (`# BEGIN ssh and hostkey helpers` .. `# END ssh and hostkey helpers`), so this
# file proves what that code does rather than a copy of it.
#
# shellcheck disable=SC2329  # the installer's own primitives and the fixture builders are called through the sourced
# helpers and through variable-built names, which shellcheck cannot see
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL="$HERE/install-btrfs.sh"
PARSE="$HERE/../iso/dr-parse-hostkeys"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
fail=0
cases=0

bad() { echo "FAIL $*"; fail=1; }
ok_case() { cases=$((cases + 1)); }
assert_rc() { # assert_rc LABEL WANT_RC GOT_RC
  ok_case
  [ "$2" = "$3" ] || bad "$1: exit $3, want $2"
}

sed -n '/^# BEGIN ssh and hostkey helpers$/,/^# END ssh and hostkey helpers$/p' "$INSTALL" >"$WORK/ssh-helpers.sh"
ok_case
grep -Fq 'print_target_hostkeys() {' "$WORK/ssh-helpers.sh" \
  || bad "the extracted section does not carry print_target_hostkeys"
ok_case
grep -Fq 'valid_root_ssh_authorized_key() {' "$WORK/ssh-helpers.sh" \
  || bad "the extracted section does not carry the authorised-key rule"

# The installer's primitives, as the extracted helpers expect them. Ownership is recorded instead of performed (the
# lane's user cannot chown to root); everything else matches the installer's own `run`/`write_file`.
DRY=0
OWN_LOG=$WORK/own.log
: >"$OWN_LOG"
# shellcheck disable=SC2317  # called by the sourced helpers
die() { echo "install-btrfs: $*" >&2; exit 1; }
# shellcheck disable=SC2317
run() { echo "+ $*" >&2; [ "$DRY" = 1 ] || "$@"; }
# shellcheck disable=SC2317
write_file() { if [ "$DRY" = 1 ]; then cat; else cat >"$1"; fi; }
# shellcheck disable=SC2317
own_target() { printf '%s\n' "$*" >>"$OWN_LOG"; }
# shellcheck disable=SC1091  # extracted from the installer under test
source "$WORK/ssh-helpers.sh"

# --- the authorised-key rule: the installer's own, matching what dr-plan applies to ROOT_SSH_AUTHORIZED_KEY
KEY_ED=AAAAC3NzaC1lZDI1NTE5AAAAIexampleEdKeyBase64Pad=
KEY_RSA=AAAAB3NzaC1yc2EAAAADAQABAAABgQexampleRsaKey
accept_key() { ok_case; valid_root_ssh_authorized_key "$2" || bad "$1: refused '$2'"; }
refuse_key() { ok_case; valid_root_ssh_authorized_key "$2" && bad "$1: accepted '$2'"; }
accept_key ed25519          "ssh-ed25519 $KEY_ED"
accept_key ed25519-comment  "ssh-ed25519 $KEY_ED root@example-host"
accept_key ecdsa            "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYexampleEcdsaKey"
accept_key ecdsa-comment    "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYexampleEcdsaKey me@box:22"
accept_key rsa              "ssh-rsa $KEY_RSA"
accept_key rsa-comment      "ssh-rsa $KEY_RSA admin_1@host.example.org"
accept_key ecdsa-p384       "ecdsa-sha2-nistp384 AAAAE2VjZHNhLXNoYTItbmlzdHAzODQexampleEcdsa384Key"
accept_key ecdsa-p384-comment "ecdsa-sha2-nistp384 AAAAE2VjZHNhLXNoYTItbmlzdHAzODQexampleEcdsa384Key me@box:22"
# The operator's own key type. Real shape: 232 base64 characters (comment carries '@', '.' and '-').
NIST521_B64='AAAAE2VjZHNhLXNoYTItbmlzdHA1MjEAAAAIbmlzdHA1MjEAAACFBAC'
for ((i = 0; i < 43; i++)); do NIST521_B64+='AAAA'; done
NIST521_B64+='AAA=='
ok_case
[ "${#NIST521_B64}" = 232 ] || bad "fixture nistp521 base64 has ${#NIST521_B64} characters, want 232"
accept_key ecdsa-p521      "ecdsa-sha2-nistp521 $NIST521_B64"
accept_key ecdsa-p521-comment "ecdsa-sha2-nistp521 $NIST521_B64 operator@host.example.net-dot"
refuse_key empty            ""
refuse_key options          "command=\"/bin/true\" ssh-ed25519 $KEY_ED"
refuse_key quoted           "\"ssh-ed25519 $KEY_ED\""
refuse_key tab              "ssh-ed25519"$'\t'"$KEY_ED"
refuse_key type-only        "ssh-ed25519"
refuse_key dsa              "ssh-dss $KEY_ED"
refuse_key private-key      "-----BEGIN OPENSSH PRIVATE KEY-----"
refuse_key second-key       "ssh-ed25519 $KEY_ED ssh-rsa $KEY_RSA"
refuse_key trailing-space   "ssh-ed25519 $KEY_ED "
refuse_key two-comments     "ssh-ed25519 $KEY_ED root@a b@c"

# --- the key file: content, modes, ownership assertion
TARGET=$WORK/target
mkdir -p "$TARGET/etc/ssh/sshd_config.d" "$TARGET/root"
printf 'Include /etc/ssh/sshd_config.d/*.conf\n' >"$TARGET/etc/ssh/sshd_config"
: >"$OWN_LOG"
write_root_authorized_keys "$TARGET" "ssh-ed25519 $KEY_ED root@example-host"
assert_rc authorized-key-written 0 $?
ok_case
[ "$(cat "$TARGET/root/.ssh/authorized_keys")" = "ssh-ed25519 $KEY_ED root@example-host" ] \
  || bad "the authorised key file is not exactly the one key line"
ok_case
[ "$(wc -l <"$TARGET/root/.ssh/authorized_keys")" = 1 ] || bad "the authorised key file holds more than one line"
ok_case
[ "$(stat -c %a "$TARGET/root/.ssh")" = 700 ] || bad "root/.ssh mode is $(stat -c %a "$TARGET/root/.ssh"), want 700"
ok_case
[ "$(stat -c %a "$TARGET/root/.ssh/authorized_keys")" = 600 ] \
  || bad "authorized_keys mode is $(stat -c %a "$TARGET/root/.ssh/authorized_keys"), want 600"
ok_case
grep -Fqx "$TARGET/root/.ssh/authorized_keys" "$OWN_LOG" \
  || bad "the authorised key file is not asserted root:root"
# the directory itself is owned too: sshd refuses a .ssh its user does not own
ok_case
grep -Fqx "$TARGET/root/.ssh" "$OWN_LOG" \
  || bad "the /root/.ssh directory itself is not asserted root:root"

# --- the sshd drop-in: content and mode
write_sshd_no_password "$TARGET"
assert_rc drop-in-written 0 $?
DROPIN=$TARGET/etc/ssh/sshd_config.d/00-dr-no-password.conf
ok_case
[ "$(stat -c %a "$DROPIN")" = 644 ] || bad "the drop-in mode is $(stat -c %a "$DROPIN"), want 644"
ok_case
grep -qx 'PasswordAuthentication no' "$DROPIN" || bad "the drop-in lacks 'PasswordAuthentication no'"
ok_case
grep -qx 'KbdInteractiveAuthentication no' "$DROPIN" || bad "the drop-in lacks 'KbdInteractiveAuthentication no'"
ok_case
if grep -qE '^[[:space:]]*Match[[:space:]]' "$DROPIN"; then bad "the drop-in has a Match block"; fi
ok_case
if grep -qi 'PasswordAuthentication yes' "$DROPIN"; then bad "the drop-in turns password login on"; fi
ok_case
grep -q '00-' "$DROPIN" || bad "the drop-in does not say why its name starts with 00-"
ok_case
grep -qi 'sshd keeps the FIRST value' "$DROPIN" \
  || bad "the drop-in does not carry the reason its name must sort first"
ok_case
grep -Fqx "$DROPIN" "$OWN_LOG" || bad "the drop-in is not asserted root:root"

# --- will the target's sshd_config read the drop-in at all? sshd keeps the FIRST value it reads.
include_state() { # include_state LABEL FILE WANT_STATE WANT_RC
  local label=$1 file=$2 want=$3 want_rc=$4 got rc
  got=$(sshd_include_state "$file"); rc=$?
  ok_case
  [ "$got" = "$want" ] || bad "$label: sshd_include_state said '$got', want '$want'"
  ok_case
  [ "$rc" = "$want_rc" ] || bad "$label: rc=$rc, want $want_rc"
}
# Debian 13's default shape: the Include near the top, its own settings below it.
printf '%s\n' \
  '# SSH server config, see sshd_config(5)' \
  'Include /etc/ssh/sshd_config.d/*.conf' \
  'PermitRootLogin prohibit-password' \
  'KbdInteractiveAuthentication no' \
  'UsePAM yes' \
  'PasswordAuthentication no' >"$WORK/debian-default.conf"
include_state debian-default-shape "$WORK/debian-default.conf" ok 0
printf '%s\n' 'PermitRootLogin prohibit-password' 'UsePAM yes' >"$WORK/no-include.conf"
include_state no-include-line "$WORK/no-include.conf" missing-include 1
printf '%s\n' '#Include /etc/ssh/sshd_config.d/*.conf' 'UsePAM yes' >"$WORK/commented-include.conf"
include_state commented-out-include "$WORK/commented-include.conf" missing-include 1
printf '%s\n' 'PasswordAuthentication yes' 'Include /etc/ssh/sshd_config.d/*.conf' >"$WORK/shadowed-password.conf"
include_state password-yes-above-include "$WORK/shadowed-password.conf" 'shadowed PasswordAuthentication' 1
printf '%s\n' 'KbdInteractiveAuthentication yes' 'Include /etc/ssh/sshd_config.d/*.conf' \
  >"$WORK/shadowed-kbd.conf"
include_state kbd-yes-above-include "$WORK/shadowed-kbd.conf" 'shadowed KbdInteractiveAuthentication' 1
# A named file instead of the glob is not the line the drop-in needs: sshd would read that file, not ours.
printf '%s\n' 'Include /etc/ssh/sshd_config.d/50-cloud-init.conf' 'UsePAM yes' >"$WORK/specific-include.conf"
include_state specific-include-is-not-the-glob "$WORK/specific-include.conf" missing-include 1

# require_sshd_include: ok passes, and every refusal is a NAMED failure that stops the install
( require_sshd_include "$WORK/debian-default.conf" ) >/dev/null 2>"$WORK/require-ok.err"
assert_rc require-debian-default-shape-passes 0 $?
for file in no-include commented-include shadowed-password; do
  ( require_sshd_include "$WORK/$file.conf" ) >/dev/null 2>"$WORK/require-$file.err"
  assert_rc "require-$file-REFUSES" 1 $?
  ok_case
  grep -q 'Include' "$WORK/require-$file.err" \
    || bad "the refusal for $file.conf does not name the missing/trailing Include: $(cat "$WORK/require-$file.err")"
  ok_case
  grep -qE 'PasswordAuthentication|refusing instead of installing an SSH password login' \
    "$WORK/require-$file.err" || bad "the refusal for $file.conf does not say why: $(cat "$WORK/require-$file.err")"
done

# --- the two install shapes: with a key and without one
install_ssh_files "$TARGET" "ssh-ed25519 $KEY_ED"
assert_rc install-with-key 0 $?
ok_case
[ -f "$TARGET/root/.ssh/authorized_keys" ] || bad "install_ssh_files did not write the key"
KEYLESS=$WORK/target-keyless
mkdir -p "$KEYLESS/etc/ssh"
printf 'Include /etc/ssh/sshd_config.d/*.conf\n' >"$KEYLESS/etc/ssh/sshd_config"
# dr-autoinstall passes NO key argument when neither the ISO nor the config has one, so that shape is what an install
# without a key really is. The empty-argument shape (a caller's empty variable) is exercised separately below.
install_ssh_files "$KEYLESS" >"$WORK/keyless.out" 2>&1
assert_rc install-without-key 0 $?
ok_case
if [ -e "$KEYLESS/root/.ssh" ]; then bad "an install without a key created /root/.ssh"; fi
ok_case
[ -f "$KEYLESS/etc/ssh/sshd_config.d/00-dr-no-password.conf" ] \
  || bad "an install without a key wrote no no-password drop-in"
ok_case
grep -q 'SSH login is impossible until a key is added' "$WORK/keyless.out" \
  || bad "an install without a key does not say SSH login is impossible: $(cat "$WORK/keyless.out")"
# an empty argument (the shape a caller's empty variable takes in an unquoted-free expansion) must behave the same
KEYLESS_EMPTY=$WORK/target-keyless-empty
mkdir -p "$KEYLESS_EMPTY/etc/ssh" "$KEYLESS_EMPTY/root"
printf 'Include /etc/ssh/sshd_config.d/*.conf\n' >"$KEYLESS_EMPTY/etc/ssh/sshd_config"
install_ssh_files "$KEYLESS_EMPTY" "" >"$WORK/keyless-empty.out" 2>&1
assert_rc install-with-an-empty-key-argument 0 $?
ok_case
if [ -e "$KEYLESS_EMPTY/root/.ssh" ]; then bad "an empty key argument created /root/.ssh"; fi
ok_case
grep -q 'SSH login is impossible until a key is added' "$WORK/keyless-empty.out" \
  || bad "an empty key argument does not say SSH login is impossible: $(cat "$WORK/keyless-empty.out")"

# --- the host-key lines
HOSTKEY_RE='DR-AUTOINSTALL-HOSTKEY (ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa) [A-Za-z0-9+/]+=*'
ED_PUB='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIexampleEdHostKey root@drpoc'
RSA_PUB='ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQexampleRsaHostKey root@drpoc'
ECDSA_PUB='ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYexampleEcdsaHostKey root@drpoc'

ssh_fixture() { # ssh_fixture DIR -> the target's /etc/ssh as openssh-server's postinst leaves it, plus decoys
  local dir=$1
  mkdir -p "$dir/etc/ssh/sub.d/deeper"
  printf '%s\n' "$ED_PUB" >"$dir/etc/ssh/ssh_host_ed25519_key.pub"
  printf '%s\n' "$RSA_PUB" >"$dir/etc/ssh/ssh_host_rsa_key.pub"
  printf '%s\n' "$ECDSA_PUB" >"$dir/etc/ssh/ssh_host_ecdsa_key.pub"
  # private keys: their content must never reach the output
  printf '%s\n' '-----BEGIN OPENSSH PRIVATE KEY-----' 'b3BlbnNzaC1rZXktdjEAAAAABG5vbmU' \
    '-----END OPENSSH PRIVATE KEY-----' >"$dir/etc/ssh/ssh_host_ed25519_key"
  # shellcheck disable=SC2016  # a literal crypt-shaped string, never an expansion
  printf '%s\n' '-----BEGIN OPENSSH PRIVATE KEY-----' '$y$j9T$salt$hash' \
    '-----END OPENSSH PRIVATE KEY-----' >"$dir/etc/ssh/ssh_host_rsa_key"
  # decoys: a backup next to the real key, a wrong type suffix, a non-key file, and a nested copy
  printf '%s\n' "$ED_PUB" >"$dir/etc/ssh/ssh_host_ed25519_key.pub.bak"
  printf '%s\n' "$RSA_PUB" >"$dir/etc/ssh/ssh_host_dsa.pub"
  printf '%s\n' 'not a key at all' >"$dir/etc/ssh/README"
  printf '%s\n' "$ED_PUB" >"$dir/etc/ssh/sub.d/ssh_host_ed25519_key.pub"
}

GOODT=$WORK/target-good
ssh_fixture "$GOODT"
print_target_hostkeys "$GOODT" >"$WORK/good.out" 2>"$WORK/good.err"
assert_rc print-normal-target 0 $?
ok_case
[ "$(wc -l <"$WORK/good.out")" = 3 ] \
  || bad "printed $(wc -l <"$WORK/good.out") key lines, want 3: $(cat "$WORK/good.out")"
for spec in "ssh-ed25519:AAAAC3NzaC1lZDI1NTE5AAAAIexampleEdHostKey" \
            "ssh-rsa:AAAAB3NzaC1yc2EAAAADAQABAAABgQexampleRsaHostKey" \
            "ecdsa-sha2-nistp256:AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYexampleEcdsaHostKey"; do
  ok_case
  grep -qx "DR-AUTOINSTALL-HOSTKEY ${spec%%:*} ${spec#*:}" "$WORK/good.out" \
    || bad "no DR-AUTOINSTALL-HOSTKEY line for the installed ${spec%%:*} key"
done
ok_case
if grep -qF 'PRIVATE KEY' "$WORK/good.out"; then bad "a private key reached the printed output"; fi
ok_case
# shellcheck disable=SC2016  # the literal hash prefixes are what is searched for
if grep -qE '\$y\$|\$6\$' "$WORK/good.out"; then bad "a password hash reached the printed output"; fi
ok_case
if grep -qF 'root@drpoc' "$WORK/good.out"; then bad "the key comment reached the printed output"; fi
ok_case
if grep -qF '.bak' "$WORK/good.out"; then bad "a decoy file was printed as a host key"; fi
ok_case
if grep -q 'ssh_host_dsa' "$WORK/good.out"; then bad "a decoy file was printed as a host key"; fi
ok_case
[ "$(grep -c 'AAAAC3NzaC1lZDI1NTE5AAAAIexampleEdHostKey' "$WORK/good.out")" = 1 ] \
  || bad "the same ed25519 key was printed more than once"
ok_case
while IFS= read -r line; do
  [[ "$line" =~ ^$HOSTKEY_RE$ ]] || bad "printed line does not match the host-key rule: '$line'"
done <"$WORK/good.out"

# round trip: the installer's own output is the parser's input
"$PARSE" "$WORK/good.out" >"$WORK/good.pins" 2>"$WORK/good.parse.err"
assert_rc parse-installer-output 0 $?
ok_case
[ "$(wc -l <"$WORK/good.pins")" = 3 ] || bad "the parser lost a host key: $(cat "$WORK/good.pins")"
ok_case
sed -n 1p "$WORK/good.out" | sed 's/^DR-AUTOINSTALL-HOSTKEY //' >"$WORK/good.first"
head -n 1 "$WORK/good.pins" | cmp -s - "$WORK/good.first" \
  || bad "the parser's first pin is not the first printed key"

fail_case() { # fail_case LABEL FIXTURE_BUILDER NEEDLE
  local label=$1 builder=$2 needle=$3 dir=$WORK/target-$1 rc
  mkdir -p "$dir"
  "$builder" "$dir"
  ( print_target_hostkeys "$dir" ) >"$WORK/$label.out" 2>"$WORK/$label.err"
  rc=$?
  ok_case
  [ "$rc" != 0 ] || bad "$label: print_target_hostkeys succeeded, want a named failure"
  ok_case
  grep -qF "$needle" "$WORK/$label.err" || bad "$label: the failure does not name '$needle': $(cat "$WORK/$label.err")"
  ok_case
  [ ! -s "$WORK/$label.out" ] || bad "$label: key lines were printed although the set is not pinnable"
}

no_ed25519() { mkdir -p "$1/etc/ssh"; printf '%s\n' "$RSA_PUB" >"$1/etc/ssh/ssh_host_rsa_key.pub"; }
malformed_pub() {
  ssh_fixture "$1"
  printf '%s\n' 'ssh-ed25519 notbase64!! comment' >"$1/etc/ssh/ssh_host_ed25519_key.pub"
}
empty_pub() { ssh_fixture "$1"; : >"$1/etc/ssh/ssh_host_ecdsa_key.pub"; }
symlinked_pub() {
  ssh_fixture "$1"
  mkdir -p "$WORK/link-source"
  printf '%s\n' "$ECDSA_PUB" >"$WORK/link-source/host.pub"
  rm -f "$1/etc/ssh/ssh_host_ecdsa_key.pub"
  ln -s "$WORK/link-source/host.pub" "$1/etc/ssh/ssh_host_ecdsa_key.pub"
}
private_only() { mkdir -p "$1/etc/ssh"; printf '%s\n' '-----BEGIN OPENSSH PRIVATE KEY-----' \
  >"$1/etc/ssh/ssh_host_ed25519_key"; }
fail_case missing-ed25519 no_ed25519 'no ed25519 host public key'
fail_case malformed-pub malformed_pub 'not one OpenSSH public key'
fail_case empty-pub empty_pub 'does not hold an OpenSSH public key line'
fail_case symlinked-pub symlinked_pub 'symbolic link'
fail_case private-key-only private_only 'no ed25519 host public key'

# --- the key list: every occurrence of --root-ssh-authorized-key is written, in the order given, an identical line once
KEY_RSA_PUB="ssh-rsa $KEY_RSA admin_1@host.example.org"
MULTI=$WORK/target-multi
mkdir -p "$MULTI/etc/ssh" "$MULTI/root"
printf 'Include /etc/ssh/sshd_config.d/*.conf\n' >"$MULTI/etc/ssh/sshd_config"
: >"$OWN_LOG"
write_root_authorized_keys "$MULTI" "ssh-ed25519 $KEY_ED root@example-host" "$KEY_RSA_PUB" "ssh-ed25519 $KEY_ED root@example-host"
assert_rc authorized-keys-written-in-order 0 $?
ok_case
[ "$(cat "$MULTI/root/.ssh/authorized_keys")" = "$(printf '%s\n%s\n' "ssh-ed25519 $KEY_ED root@example-host" "$KEY_RSA_PUB")" ] \
  || bad "the authorised key file is not the given keys in the given order with the duplicate dropped: $(cat "$MULTI/root/.ssh/authorized_keys")"
ok_case
[ "$(wc -l <"$MULTI/root/.ssh/authorized_keys")" = 2 ] \
  || bad "an identical key line was written more than once: $(cat "$MULTI/root/.ssh/authorized_keys")"
ok_case
[ "$(stat -c %a "$MULTI/root/.ssh/authorized_keys")" = 600 ] \
  || bad "a multi-key authorized_keys mode is $(stat -c %a "$MULTI/root/.ssh/authorized_keys"), want 600"
ok_case
grep -Fqx "$MULTI/root/.ssh/authorized_keys" "$OWN_LOG" || bad "a multi-key authorized_keys is not asserted root:root"
# a duplicate that is NOT adjacent is still dropped, and a key differing only in its comment is a different line
NOADJ=$WORK/target-noadj
mkdir -p "$NOADJ/etc/ssh" "$NOADJ/root"
printf 'Include /etc/ssh/sshd_config.d/*.conf\n' >"$NOADJ/etc/ssh/sshd_config"
write_root_authorized_keys "$NOADJ" "ssh-ed25519 $KEY_ED a@b" "$KEY_RSA_PUB" "ssh-ed25519 $KEY_ED a@b" "ssh-ed25519 $KEY_ED c@d"
ok_case
[ "$(wc -l <"$NOADJ/root/.ssh/authorized_keys")" = 3 ] \
  || bad "a non-adjacent duplicate or a comment-only difference was not handled: $(cat "$NOADJ/root/.ssh/authorized_keys")"
ok_case
[ "$(sed -n 1p "$NOADJ/root/.ssh/authorized_keys")" = "ssh-ed25519 $KEY_ED a@b" ] || bad "the first key is not the first one given"
ok_case
[ "$(sed -n 2p "$NOADJ/root/.ssh/authorized_keys")" = "$KEY_RSA_PUB" ] || bad "the second key is not the second one given"
ok_case
[ "$(sed -n 3p "$NOADJ/root/.ssh/authorized_keys")" = "ssh-ed25519 $KEY_ED c@d" ] || bad "the third key is not the third one given"

# --- the installer's call sites
ok_case
# shellcheck disable=SC2016  # the searched text is the installer's literal source line
grep -Fq 'DRY" != 1 ]; then print_target_hostkeys "$T"; fi' "$INSTALL" \
  || bad "the installer does not gate print_target_hostkeys on a non-dry run"
ok_case
# shellcheck disable=SC2016  # the searched text is the installer's literal source line
grep -Fq 'install_ssh_files "$T" "${ROOT_SSH_KEYS[@]}"' "$INSTALL" \
  || bad "the installer does not install the SSH files at the target root"
ok_case
# shellcheck disable=SC2016  # the searched text is the installer's literal source line
grep -Fq 'ROOT_SSH_KEYS+=("${2:?}")' "$INSTALL" \
  || bad "the installer does not accumulate --root-ssh-authorized-key"
ok_case
grep -Fq -- "-name 'ssh_host_*_key.pub'" "$INSTALL" \
  || bad "the host-key helper no longer reads only ssh_host_*_key.pub"
DRY=1
install_ssh_files "$WORK/target-dry" "ssh-ed25519 $KEY_ED" >"$WORK/dry.out" 2>&1
assert_rc install-ssh-files-dry-run 0 $?
DRY=0
ok_case
if grep -q 'DR-AUTOINSTALL-HOSTKEY' "$WORK/dry.out"; then bad "a dry run printed a host-key line"; fi

# --- the shipped option loop, end to end in a dry run (no disk, no mount, no chroot)
"$INSTALL" --dry-run --yes --device /dev/dr-not-used \
  --root-ssh-authorized-key "ssh-ed25519 $KEY_ED root@example-host" >"$WORK/dry-key.out" 2>"$WORK/dry-key.err"
assert_rc dry-run-with-key 0 $?
ok_case
grep -Fq '+ mkdir -p /mnt/drtarget/root/.ssh' "$WORK/dry-key.err" \
  || bad "a dry run with a key does not report creating /root/.ssh"
ok_case
grep -Fq '+ chmod 600 /mnt/drtarget/root/.ssh/authorized_keys' "$WORK/dry-key.err" \
  || bad "a dry run with a key does not report the 0600 key file"
ok_case
grep -Fq '+ chmod 644 /mnt/drtarget/etc/ssh/sshd_config.d/00-dr-no-password.conf' "$WORK/dry-key.err" \
  || bad "a dry run with a key does not report the no-password drop-in"
ok_case
if grep -q 'no root SSH key was given' "$WORK/dry-key.err"; then bad "a dry run with a key says no key was given"; fi
# The keyless line is the installer's own stdout (the stream a console marker travels on), so read both streams.
"$INSTALL" --dry-run --yes --device /dev/dr-not-used >"$WORK/dry-nokey.out" 2>"$WORK/dry-nokey.err"
assert_rc dry-run-without-key 0 $?
ok_case
grep -Fq 'no root SSH key was given: SSH login is impossible until a key is added' "$WORK/dry-nokey.out" \
  || bad "a dry run without a key does not say SSH login is impossible"
ok_case
# the sentence states the path, so the trace is what answers whether anything was created
if grep -qF 'mkdir -p /mnt/drtarget/root/.ssh' "$WORK/dry-nokey.err"; then
  bad "an install without a key creates /root/.ssh"
fi
ok_case
grep -Fq '+ chmod 644 /mnt/drtarget/etc/ssh/sshd_config.d/00-dr-no-password.conf' "$WORK/dry-nokey.err" \
  || bad "an install without a key writes no no-password drop-in"
# a value the rule refuses is refused by the shipped option loop, by name, without echoing it
"$INSTALL" --dry-run --yes --device /dev/dr-not-used \
  --root-ssh-authorized-key 'command="x" ssh-ed25519 AAAA' >"$WORK/dry-bad.out" 2>"$WORK/dry-bad.err"
assert_rc dry-run-refuses-a-bad-key 1 $?
ok_case
grep -qF -- '--root-ssh-authorized-key is not exactly one OpenSSH public key' "$WORK/dry-bad.err" \
  || bad "the installer's refusal does not name the option: $(cat "$WORK/dry-bad.err")"
ok_case
if grep -qF 'command=' "$WORK/dry-bad.err"; then bad "the installer's refusal echoed the value"; fi

[ "$fail" = 0 ] && echo "test-install-btrfs-ssh: OK ($cases cases)"
exit "$fail"
