#!/usr/bin/env bash
# Offline test of the shipped first-boot password generator: the password it generates, the issue file agetty shows,
# the chpasswd call it makes, and what it does when a step fails. Together with the unit and the profile.d hook.
#
# Where the file lives: poc/install-btrfs.sh writes it, embedded as a heredoc, into the target's /usr/local/sbin. It is
# not a files/ payload member, because the files/ tree is the installed rollback runtime whose every member
# poc/dr-serial.py verifies and hot-patches. The installer's own output is what this file tests.
#
# Nothing here touches this machine's /etc, shadow or /run. The generator takes DR_FIRSTBOOT_ROOT as a path prefix (its
# own comment states that) and finds `chpasswd` on PATH, so this file runs the installer's real output as an
# unprivileged user against a temporary tree with a stubbed chpasswd that records what it was given.
set -uo pipefail
umask 022
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL=$HERE/install-btrfs.sh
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

# --- the installer's first-boot install, in a real (non-dry) run against a temporary target
# The installer's own functions are extracted and driven directly: a full install would need a disk, a mount and a
# chroot. `run`/`write_file` are the installer's primitives, lifted here as the other offline tests do.
DRY=0
# shellcheck disable=SC2329  # called by the sourced installer helpers, which shellcheck cannot see
run() { echo "+ $*" >&2; [ "$DRY" = 1 ] || "$@"; }
# shellcheck disable=SC2317,SC2329  # called by the sourced helpers
write_file() { if [ "$DRY" = 1 ]; then cat; else cat >"$1"; fi; }
# shellcheck disable=SC2317,SC2329  # called by the sourced helpers
chroot() { return 0; }   # systemctl enable inside the target: recorded, not run
sed -n '/^# BEGIN first-boot password helpers$/,/^# END first-boot password helpers$/p' "$INSTALL" >"$WORK/helpers.sh"
ok_case
grep -Fq 'install_first_boot_password() {' "$WORK/helpers.sh" \
  || bad "the installer no longer carries the first-boot install function"
ok_case
grep -Fq "FIRSTBOOT_SCRIPT=usr/local/sbin/dr-firstboot-password" "$WORK/helpers.sh" \
  || bad "the first-boot generator's target path changed"
# shellcheck disable=SC1091  # extracted from the installer under test
source "$WORK/helpers.sh"

TARGET=$WORK/target
mkdir -p "$TARGET"
install_first_boot_password "$TARGET" >"$WORK/firstboot-files.out" 2>"$WORK/firstboot-files.err"
assert_rc first-boot-installed 0 $?
SCRIPT=$TARGET/$FIRSTBOOT_SCRIPT
ok_case
[ -f "$SCRIPT" ] || bad "the installer wrote no first-boot generator to /$FIRSTBOOT_SCRIPT"
ok_case
[ -x "$SCRIPT" ] || bad "the installed generator is not executable; systemd cannot run it"
ok_case
[ "$(stat -c %a "$SCRIPT")" = 755 ] || bad "the installed generator mode is $(stat -c %a "$SCRIPT"), want 755"
ok_case
if sed 's/#.*//' "$SCRIPT" | grep -q 'set -x'; then bad "the generator uses set -x, which would trace the password"; fi
ok_case
[ "$(head -n 1 "$SCRIPT")" = '#!/bin/sh' ] \
  || bad "the generator does not start with a POSIX sh shebang: $(head -n 1 "$SCRIPT")"
ok_case
sh -n "$SCRIPT" || bad "the written generator does not parse as a POSIX sh script"
ok_case
[ "$(stat -c %a "$TARGET/$FIRSTBOOT_FLAG")" = 600 ] || bad "the first-boot flag mode is not 0600"
ok_case
[ -f "$TARGET/$FIRSTBOOT_UNIT" ] || bad "the installer wrote no first-boot unit"
ok_case
[ -f "$TARGET/$FIRSTBOOT_PROFILE" ] || bad "the installer wrote no profile.d hook"
ok_case
grep -q 'systemctl enable dr-firstboot-password.service' "$WORK/firstboot-files.err" \
  || bad "the installer does not enable the first-boot unit"
DRY=1
# a dry run writes nothing: the same function with DRY=1 must not create files
TARGET_DRY=$WORK/target-dry
mkdir -p "$TARGET_DRY"
install_first_boot_password "$TARGET_DRY" >/dev/null 2>&1
ok_case
[ ! -e "$TARGET_DRY/$FIRSTBOOT_FLAG" ] || bad "a dry run wrote the first-boot flag"
ok_case
[ ! -e "$TARGET_DRY/$FIRSTBOOT_SCRIPT" ] || bad "a dry run wrote the first-boot generator"
DRY=0

# chpasswd stub: records the arguments it was given (the password must never be one) and the stdin it read.
mkdir -p "$WORK/bin"
cat >"$WORK/bin/chpasswd" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >"$STUB_ARGS"
cat >"$STUB_STDIN"
[ "${STUB_RC:-0}" = 0 ] || exit "${STUB_RC}"
EOF
chmod +x "$WORK/bin/chpasswd"
export STUB_ARGS=$WORK/chpasswd.args STUB_STDIN=$WORK/chpasswd.stdin

fresh_root() { # fresh_root NAME -> a temporary root with the first-boot flag, prints its path
  local root=$WORK/$1
  mkdir -p "$root/etc"
  printf 'set by install-btrfs.sh --root-password-first-boot\n' >"$root/etc/dr-firstboot-password.pending"
  chmod 600 "$root/etc/dr-firstboot-password.pending"
  printf '%s\n' "$root"
}

run_script() { # run_script ROOT [RC] -> $WORK/out, $WORK/err; sets SCRIPT_RC
  local root=$1 rc_env=${2:-0}
  : >"$STUB_ARGS"
  : >"$STUB_STDIN"
  SCRIPT_RC=0
  PATH="$WORK/bin:$PATH" STUB_RC=$rc_env DR_FIRSTBOOT_ROOT=$root "$SCRIPT" >"$WORK/out" 2>"$WORK/err" || SCRIPT_RC=$?
}

# --- the successful first boot
ROOT=$(fresh_root good)
run_script "$ROOT"
assert_rc first-boot 0 "$SCRIPT_RC"
ISSUE=$ROOT/run/issue.d/50-dr-root-password.issue
ok_case
[ -f "$ISSUE" ] || bad "the first boot wrote no issue file; agetty would show no password"
ok_case
[ "$(stat -c %a "$ISSUE")" = 600 ] || bad "the issue file mode is $(stat -c %a "$ISSUE"), want 600"
PASSWORD=$(sed -n 2p "$ISSUE")
ok_case
[ "${#PASSWORD}" = 12 ] || bad "the issue file's password line is ${#PASSWORD} characters, want 12: '$PASSWORD'"
ok_case
[[ "$PASSWORD" =~ ^[A-Z0-9]{12}$ ]] || bad "the password is not 12 characters from A-Z0-9: '$PASSWORD'"
ok_case
grep -q 'root password' "$ISSUE" || bad "the issue file does not say the line is the root password"
ok_case
[ "$(grep -c . "$ISSUE")" = 2 ] || bad "the issue file holds $(grep -c . "$ISSUE") lines, want a sentence and the password"
ok_case
[ "$(cat "$STUB_STDIN")" = "root:$PASSWORD" ] || bad "chpasswd was not given 'root:<the generated password>' on stdin"
ok_case
[ "$(cat "$STUB_ARGS")" = "" ] || bad "chpasswd received arguments ('$(cat "$STUB_ARGS")\'); the password must travel on stdin only"
ok_case
# The flag STAYS: until the first interactive root login, every boot must make and show a new password. Only the
# profile.d hook (tested below) removes the flag, together with the issue file.
[ -f "$ROOT/etc/dr-firstboot-password.pending" ] \
  || bad "a successful first boot removed the flag: a reboot before the first root login would then show no password and make none"
ok_case
if grep -qF -- "$PASSWORD" "$WORK/out" "$WORK/err"; then bad "the password reached stdout or stderr"; fi
ok_case
[ ! -s "$WORK/out" ] || bad "the first boot wrote to stdout: $(cat "$WORK/out")"
ok_case
[ "$(stat -c %a "$ROOT/run/issue.d")" = 755 ] \
  || bad "the issue directory mode is $(stat -c %a "$ROOT/run/issue.d"), want 755 (a 0700 directory does not show the password)"
ok_case
# After a successful first boot the issue file and the first-boot flag are the only files under the temporary root: had
# the password gone into any other file, this count would be higher.
[ "$(find "$ROOT" -type f | wc -l)" = 2 ] \
  || bad "the first boot left $(find "$ROOT" -type f | tr '\n' ' ') under the root; the issue file and the flag are the only files it may write"

# --- a chpasswd failure: the flag stays (the next boot tries again), nothing is shown on the console
ROOT=$(fresh_root chpasswd-fails)
run_script "$ROOT" 1
ok_case
[ "$SCRIPT_RC" != 0 ] || bad "a failing chpasswd was reported as success"
ok_case
[ -f "$ROOT/etc/dr-firstboot-password.pending" ] || bad "a failed first boot removed the flag, so the next boot would not retry"
ok_case
[ ! -e "$ROOT/run/issue.d/50-dr-root-password.issue" ] || bad "a failed first boot left the issue file behind, so a password nobody set would be shown"
ok_case
grep -q 'chpasswd failed' "$WORK/err" || bad "the failure does not name chpasswd: $(cat "$WORK/err")"
ok_case
PW=$(sed -n 's|^root:||p' "$STUB_STDIN")
[ -n "$PW" ] || bad "the failing path gave chpasswd no password to prove the absence of"
ok_case
if grep -qF -- "$PW" "$WORK/out" "$WORK/err"; then bad "the password reached stdout or stderr on the failing path"; fi

# --- no flag: nothing is generated, nothing is shown
ROOT=$WORK/no-flag
mkdir -p "$ROOT/etc"
run_script "$ROOT"
ok_case
[ "$SCRIPT_RC" != 0 ] || bad "a run without the first-boot flag reported success"
ok_case
[ ! -e "$ROOT/run/issue.d/50-dr-root-password.issue" ] || bad "a run without the flag wrote an issue file"
ok_case
[ ! -s "$STUB_STDIN" ] || bad "chpasswd ran although there was no first-boot flag"
ok_case
grep -q 'flag' "$WORK/err" || bad "the refusal does not name the missing flag: $(cat "$WORK/err")"

# --- the suite rule and the unit/profile.d hook of the installer's real first-boot output --------------------------
# A first-boot install for another suite is refused by name, in a dry run too, before anything touches a disk (review
# M2: only trixie's agetty shows /run/issue.d). A config password or a hash keeps any suite working.
INSTALL=$HERE/install-btrfs.sh
for suite in bookworm forky; do
  rc=0
  "$INSTALL" --dry-run --yes --device /dev/dr-not-used --root-password-first-boot --suite "$suite" \
    >"$WORK/suite-$suite.out" 2>"$WORK/suite-$suite.err" || rc=$?
  ok_case
  [ "$rc" != 0 ] || bad "first-boot-suite-$suite: a first-boot dry run for --suite $suite was accepted"
  ok_case
  grep -q -- "SUITE=$suite" "$WORK/suite-$suite.err" \
    || bad "first-boot-suite-$suite: the refusal does not name the suite: $(tr '\n' ' ' <"$WORK/suite-$suite.err")"
  ok_case
  grep -q 'trixie' "$WORK/suite-$suite.err" || bad "first-boot-suite-$suite: the refusal does not name trixie as the supported suite"
  ok_case
  [ "$(grep -c 'install-btrfs: ' "$WORK/suite-$suite.out" 2>/dev/null || true)" = 0 ] \
    || bad "first-boot-suite-$suite: the refusal still printed install steps, so the check ran too late"
done
for hash in 'r00t' ''; do
  # a plaintext password and a crypt hash each keep any suite working (the password mode is not the first boot)
  if [ -n "$hash" ]; then
    rc=0; "$INSTALL" --dry-run --yes --device /dev/dr-not-used --root-password "$hash" --suite bookworm \
      >"$WORK/explicit.out" 2>"$WORK/explicit.err" || rc=$?
  else
    # shellcheck disable=SC2016  # a literal crypt-shaped string, never an expansion
    HASH_CRYPT='$6$salt$hash'; rc=0; "$INSTALL" --dry-run --yes --device /dev/dr-not-used --root-password-hash "$HASH_CRYPT" --suite bookworm \
      >"$WORK/explicit.out" 2>"$WORK/explicit.err" || rc=$?
  fi
  ok_case
  [ "$rc" = 0 ] || bad "explicit-password-any-suite ($hash): refused ($(tr '\n' ' ' <"$WORK/explicit.err"))"
done
INSTALL_RC=0
"$INSTALL" --dry-run --yes --device /dev/dr-not-used --root-password-first-boot \
  >"$WORK/install.out" 2>"$WORK/install.err" || INSTALL_RC=$?
assert_rc installer-dry-run 0 "$INSTALL_RC"
ok_case
# The trace is what the cases below read, so a refused or failed run must say why here instead of turning every case
# below into a "lacks" report about an empty file.
[ "$INSTALL_RC" = 0 ] || bad "the installer's first-boot dry run failed; its last stderr lines: $(tail -n 5 "$WORK/install.err")"
UNIT=$WORK/install.out
unit_has() { ok_case; grep -Fqx -- "$2" "$UNIT" || bad "the first-boot unit lacks '$2' ($1)"; }
unit_has condition 'ConditionPathExists=/etc/dr-firstboot-password.pending'
unit_has wants 'Wants=getty-pre.target'
unit_has before 'Before=getty-pre.target'
unit_has oneshot 'Type=oneshot'
unit_has exec 'ExecStart=/usr/local/sbin/dr-firstboot-password'
unit_has wanted_by 'WantedBy=multi-user.target'
ok_case
grep -Fq 'This is the root password' "$SCRIPT" \
  || bad "the issue file's sentence (which the unit's prompt must state) is gone from the script"

# --- the profile.d hook: the REAL file the installer writes, sourced as /etc/profile sources every profile.d/*.sh
# /etc/profile runs `. $i` for each /etc/profile.d/*.sh, so the hook is SOURCED by every login shell and shares that
# shell's variables. A top-level `exit` or `return` in it would end the login shell of every user, not only root's, and
# a name it assigns is left behind in the caller (an exported one even reaches its children). So the file sourced here
# is the one the installer WROTE under $TARGET/$FIRSTBOOT_PROFILE - not a tail of the dry-run trace, which also carries
# the installer's own messages - and it is sourced with ROOT, ISSUE and FLAG already set (ISSUE exported) and `id`
# stubbed, for uid 0 and uid 1000, interactive and not: the sourcing shell must continue, the caller's three names must
# come out unchanged, and no `_dr_` name of the hook may survive.
PROFILE=$TARGET/$FIRSTBOOT_PROFILE
ok_case
[ -f "$PROFILE" ] || bad "the installer wrote no profile.d hook at /$FIRSTBOOT_PROFILE for the test to source"
ok_case
grep -Fq 'run/issue.d/50-dr-root-password.issue' "$PROFILE" \
  || bad "the profile.d hook the installer writes does not name the issue file"
ok_case
sh -n "$PROFILE" || bad "the written profile.d hook does not parse as a POSIX sh script"
if command -v shellcheck >/dev/null 2>&1; then
  ok_case
  shellcheck -s sh "$PROFILE" || bad "the written profile.d hook fails shellcheck (the lane lints the installer, not this text)"
fi
# `id` is the only external command the decision depends on: it is stubbed, so no case depends on who runs the test.
mkdir -p "$WORK/hook-bin"
cat >"$WORK/hook-bin/id" <<'EOF'
#!/bin/sh
printf '%s\n' "${STUB_UID:?}"
EOF
chmod +x "$WORK/hook-bin/id"
# What a login shell does with the hook: the caller already holds ROOT, ISSUE (exported) and FLAG, sources the hook, and
# reports what survived - in this shell and in a child process (an exported name the hook overwrote would show there).
# The hook's path travels in PROFILE_TO_SOURCE so that the shell that sources it is still the `-c` one below.
cat >"$WORK/hook-run.sh" <<'EOF'
#!/bin/sh
ROOT=/mnt/notreal/root
ISSUE=/mnt/notreal/area-marker
FLAG=/mnt/notreal/flag
export ISSUE
. "$PROFILE_TO_SOURCE"
printf 'AFTER ROOT=[%s] ISSUE=[%s] FLAG=[%s]\n' "$ROOT" "$ISSUE" "$FLAG"
printf 'DR_NAMES=%s\n' "$(set | grep -c '^_dr_' || true)"
sh -c 'printf "CHILD ISSUE=[%s] ROOT=[%s]\n" "$ISSUE" "${ROOT:-}"'
echo STILL_HERE
EOF
# hook_case NAME UID yes|no EXPECT_ISSUE EXPECT_FLAG [NO_ISSUE_FILE]
hook_case() {
  local label=$1 uid=$2 interactive=$3 want_issue=$4 want_flag=$5 absent=${6:-} root out flag issue
  root=$WORK/hook-$label
  flag=$root/etc/dr-firstboot-password.pending
  issue=$root/run/issue.d/50-dr-root-password.issue
  rm -rf "$root"; mkdir -p "$root/etc" "$root/run/issue.d"
  printf 'flag\n' >"$flag"
  [ -n "$absent" ] || printf 'password\n' >"$issue"
  if [ "$interactive" = yes ]; then
    out=$(PATH="$WORK/hook-bin:$PATH" STUB_UID=$uid DR_FIRSTBOOT_ROOT=$root PROFILE_TO_SOURCE=$PROFILE \
      sh -i -c '. "$1"' sh "$WORK/hook-run.sh" 2>/dev/null)
  else
    out=$(PATH="$WORK/hook-bin:$PATH" STUB_UID=$uid DR_FIRSTBOOT_ROOT=$root PROFILE_TO_SOURCE=$PROFILE \
      sh -c '. "$1"' sh "$WORK/hook-run.sh" 2>/dev/null)
  fi
  ok_case
  [ "$(printf '%s\n' "$out" | tail -n 1)" = STILL_HERE ] \
    || bad "profile-hook-$label: the sourcing shell did not continue (last line '$(printf '%s\n' "$out" | tail -n 1)'); a sourced file must not exit or return"
  ok_case
  printf '%s\n' "$out" | grep -Fqx 'AFTER ROOT=[/mnt/notreal/root] ISSUE=[/mnt/notreal/area-marker] FLAG=[/mnt/notreal/flag]' \
    || bad "profile-hook-$label: sourcing the hook changed the caller's own ROOT/ISSUE/FLAG ('$(printf '%s\n' "$out" | grep -F 'AFTER ' | head -n 1)')"
  ok_case
  printf '%s\n' "$out" | grep -Fqx 'DR_NAMES=0' \
    || bad "profile-hook-$label: the hook left its own _dr_ variables behind ('$(printf '%s\n' "$out" | grep -F 'DR_NAMES=' | head -n 1)')"
  ok_case
  printf '%s\n' "$out" | grep -Fqx 'CHILD ISSUE=[/mnt/notreal/area-marker] ROOT=[]' \
    || bad "profile-hook-$label: the hook changed what a child process inherits ('$(printf '%s\n' "$out" | grep -F 'CHILD ' | head -n 1)')"
  ok_case
  [ "$([ -e "$issue" ] && echo present || echo gone)" = "$want_issue" ] \
    || bad "profile-hook-$label: the issue file is $( [ -e "$issue" ] && echo present || echo gone), want $want_issue"
  ok_case
  [ "$([ -e "$flag" ] && echo present || echo gone)" = "$want_flag" ] \
    || bad "profile-hook-$label: the first-boot flag is $( [ -e "$flag" ] && echo present || echo gone), want $want_flag"
}
# the interactive root login that saw the password: issue file AND flag are removed, so the next boot keeps the password
hook_case root-interactive 0 yes gone gone
# every other shell leaves everything in place and continues
hook_case root-noninteractive 0 no present present
hook_case user-interactive 1000 yes present present
hook_case user-noninteractive 1000 no present present
# no issue file: nothing was shown, so nothing is removed and the flag stays (a boot without a shown password is not
# a first root login)
hook_case root-no-issue 0 yes gone present absent
if [ "$fail" = 0 ]; then echo "test-firstboot-password: OK ($cases cases)"; fi
exit "$fail"