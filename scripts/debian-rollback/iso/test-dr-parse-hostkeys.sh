#!/usr/bin/env bash
# Offline test of iso/dr-parse-hostkeys: it turns the console host-key markers of an install into the pins stored beside
# a base image. One line of input becomes `<type> <base64>`; anything that cannot be pinned fails with nothing printed.
# It also pins the builder stdio contract that determines whether the NoCloud path has a second, journal-prefixed copy.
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
# The journal console prefix a real ISO install writes in front of every installer line: the unit runs with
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
# A cut line (the console dropped its tail) must not be pinned. A cut that loses the key field is refused by the line
# rule. A cut INSIDE the base64 of a type that appears once is not detected here: it simply becomes that type's pin, and
# the length/type check of the blob that would catch it is DR-158.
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
# installer's unit produces: another identifier (or one that only looks alike), a doubled prefix, text in front of it,
# a missing stamp or pid, a stamp without its fraction, another character instead of the dot, a non-numeric stamp or pid,
# or a second space after `]` or after `:` is refused.
# Each file below holds one good ed25519 line and one offending `ssh-rsa` line with RSA_KEY, so a parser that wrongly
# accepted the offending line would exit 0 with two pins, and every assertion of that case would fail. That is why the
# offending line may not be a second ed25519 key: a widening that accepts it would still be refused by the
# one-type-two-keys rule and only the diagnosis text would differ.
good_ed() { printf '%s %s %s\n' "$header" ssh-ed25519 "$ED_KEY"; }
{
  good_ed
  printf '[ %s] systemd[1]: %s ssh-rsa %s\n' '1097.958299' "$header" "$RSA_KEY"
} >"$WORK/other-identifier.out"
fails other-identifier "$WORK/other-identifier.out" 'does not match the line rule'
{
  good_ed
  printf '[ %s] cloud-init[4242]: %s ssh-rsa %s\n' '1097.958299' "$header" "$RSA_KEY"
} >"$WORK/cloud-init-identifier.out"
fails cloud-init-identifier "$WORK/cloud-init-identifier.out" 'does not match the line rule'
{
  good_ed
  printf '%s dr-autoinstall-x[12]: %s ssh-rsa %s\n' "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/other-identifier-similar.out"
fails other-identifier-lookalike "$WORK/other-identifier-similar.out" 'does not match the line rule'
{
  good_ed
  printf '%s dr-autoinstall[1408]: %s ssh-rsa %s [12345.678] br0: link up\n' "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/prefixed-kernel-text.out"
fails kernel-text-after-prefixed-line "$WORK/prefixed-kernel-text.out" 'does not match the line rule'
{
  good_ed
  printf '%s dr-autoinstall[1408]: %s dr-autoinstall[1408]: %s ssh-rsa %s\n' "$STAMP" "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/double-prefix.out"
fails prefix-twice "$WORK/double-prefix.out" 'does not match the line rule'
{
  good_ed
  printf 'dr-autoinstall[1408]: %s ssh-rsa %s\n' "$header" "$RSA_KEY"
} >"$WORK/identifier-without-stamp.out"
fails identifier-without-stamp "$WORK/identifier-without-stamp.out" 'does not match the line rule'
{
  good_ed
  printf '%s %s ssh-rsa %s\n' "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/stamp-without-identifier.out"
fails stamp-without-identifier "$WORK/stamp-without-identifier.out" 'does not match the line rule'
{
  good_ed
  printf 'kernel: %s dr-autoinstall[1408]: %s ssh-rsa %s\n' "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/text-before-prefix.out"
fails text-before-prefix "$WORK/text-before-prefix.out" 'does not match the line rule'
# The stamp here is intact and the pid is the only thing missing: no other fault may be able to explain the refusal.
{
  good_ed
  printf '%s dr-autoinstall: %s ssh-rsa %s\n' "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/identifier-without-pid.out"
fails identifier-without-pid "$WORK/identifier-without-pid.out" 'does not match the line rule'
# "Exactly" needs pinning too: each of these has one fault only, in the prefix itself.
{
  good_ed
  printf '[ 1097] dr-autoinstall[1408]: %s ssh-rsa %s\n' "$header" "$RSA_KEY"
} >"$WORK/stamp-without-fraction.out"
fails stamp-without-fraction "$WORK/stamp-without-fraction.out" 'does not match the line rule'
{
  good_ed
  printf '[ 1097,958299] dr-autoinstall[1408]: %s ssh-rsa %s\n' "$header" "$RSA_KEY"
} >"$WORK/stamp-comma-instead-of-dot.out"
fails stamp-with-a-comma-instead-of-the-dot "$WORK/stamp-comma-instead-of-dot.out" 'does not match the line rule'
{
  good_ed
  printf '[ ten.958299] dr-autoinstall[1408]: %s ssh-rsa %s\n' "$header" "$RSA_KEY"
} >"$WORK/non-numeric-stamp.out"
fails non-numeric-stamp "$WORK/non-numeric-stamp.out" 'does not match the line rule'
{
  good_ed
  printf '%s dr-autoinstall[proc]: %s ssh-rsa %s\n' "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/non-numeric-pid.out"
fails non-numeric-pid "$WORK/non-numeric-pid.out" 'does not match the line rule'
{
  good_ed
  printf '%s  dr-autoinstall[1408]: %s ssh-rsa %s\n' "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/two-spaces-after-stamp.out"
fails two-spaces-after-the-stamp "$WORK/two-spaces-after-stamp.out" 'does not match the line rule'
{
  good_ed
  printf '%s dr-autoinstall[1408]:  %s ssh-rsa %s\n' "$STAMP" "$header" "$RSA_KEY"
} >"$WORK/two-spaces-after-colon.out"
fails two-spaces-after-the-colon "$WORK/two-spaces-after-colon.out" 'does not match the line rule'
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

# --- the unit and the parser are one contract: the prefix the parser accepts is the prefix dr-autoinstall's unit
# writes. journal+console sends every installer line to the serial log through journald, which prepends
# `[ <seconds>] <identifier>[<pid>]: `. Three unit settings shape that: ExecStart (its basename is the identifier
# journald writes when SyslogIdentifier is unset), StandardOutput (journal+console is what puts the journal copy on
# the console) and SyslogIdentifier (it replaces the basename). The checks below pin exactly those three: the ExecStart
# line and the StandardOutput= line as whole lines (`grep -Fxq`, so a commented-out copy does not satisfy them), exactly
# one active StandardOutput= line, and no SyslogIdentifier= line at all.
HOOK=$HERE/config-hook
ok_case
grep -Fxq 'ExecStart=/opt/dr/dr-autoinstall' "$HOOK" \
  || bad "iso/config-hook has no ExecStart=/opt/dr/dr-autoinstall as a whole line, so the identifier in the parser's prefix is not this unit's basename"
ok_case
grep -Fxq 'StandardOutput=journal+console' "$HOOK" \
  || bad "iso/config-hook has no StandardOutput=journal+console as a whole line, so the serial prefix the parser accepts is not what the unit writes"
ok_case
[ "$(grep -c '^StandardOutput=' "$HOOK")" = 1 ] \
  || bad "iso/config-hook does not have exactly one StandardOutput= line ($(grep -c '^StandardOutput=' "$HOOK")), and a later line would override the one above"
ok_case
! grep -Fq 'SyslogIdentifier=' "$HOOK" \
  || bad "iso/config-hook sets SyslogIdentifier=, which replaces the basename the parser's prefix carries"

# --- the NoCloud builder is a different stdio path, not another accepted identifier. build-seed.sh stages user-data
# unchanged; after the fix its builder script sends stdout/stderr through tee, which writes one bare serial copy and one
# log copy and discards its inherited stdout. The exact-line check is the regression witness: it fails on the pre-fix line.
TEST_HERE=$HERE
DR159_STAGE=$WORK/dr159-seed
(
  # shellcheck disable=SC1091  # the source is resolved from this test's own location
  source "$TEST_HERE/../poc/build-seed.sh"
  stage_seed "$DR159_STAGE" grub "$TEST_HERE/../files" >"$WORK/dr159-stage.out" 2>"$WORK/dr159-stage.err"
)
rc=$?
ok_case
[ "$rc" = 0 ] || bad "DR-159 seed staging failed with rc=$rc: $(tr '\n' ' ' <"$WORK/dr159-stage.err")"
ok_case
if [ ! -f "$DR159_STAGE/user-data" ]; then
  bad "DR-159 build-seed.sh staged no user-data"
else
  ok_case
  cmp -s "$TEST_HERE/../poc/seed/user-data" "$DR159_STAGE/user-data" \
    || bad "DR-159 build-seed.sh does not stage user-data unchanged"
  builder_script=$WORK/dr159-build.sh
  awk '
    /^  - path: \/usr\/local\/sbin\/dr-build\.sh$/ { found=1; next }
    found && /^    content: \|$/ { content=1; next }
    content {
      if (substr($0, 1, 6) != "      ") exit
      print substr($0, 7)
    }
  ' "$DR159_STAGE/user-data" >"$builder_script"
  ok_case
  [ -s "$builder_script" ] || bad "DR-159 user-data has no embedded builder script"
  ok_case
  bash -n "$builder_script" || bad "DR-159 embedded builder script is not valid bash"
  exec_line='exec > >(tee /dev/ttyS0 /var/log/dr-build.log >/dev/null) 2>&1'
  old_exec_line='exec > >(tee /dev/ttyS0 /var/log/dr-build.log) 2>&1'
  ok_case
  [ "$(grep -Fxc -- "$exec_line" "$builder_script")" = 1 ] \
    || bad "DR-159 rendered builder does not give tee exactly one serial/log pair while discarding its inherited stdout"
  ok_case
  [ "$(grep -Fxc -- "$old_exec_line" "$builder_script")" = 0 ] \
    || bad "DR-159 rendered builder still contains the pre-fix line that forwarded tee's inherited stdout"
  ok_case
  grep -Fq 'tee_pid=$!' "$builder_script" \
    || bad "DR-159 builder does not capture the trace writer's process ID"
  ok_case
  grep -Fq 'trap finish_build_trace EXIT' "$builder_script" \
    || bad "DR-159 builder does not wait for the trace writer and fold its status into the build result"
  ok_case
  [ "$(grep -Fxc -- 'trap finish_build_trace EXIT' "$builder_script")" = 1 ] \
    || bad "DR-159 builder does not install exactly one trace finalizer"
  ok_case
  [ "$(grep -Fxc -- "trap 'finish_build_signal TERM 15' TERM" "$builder_script")" = 1 ] \
    || bad "DR-159 builder does not route SIGTERM through the trace finalizer"
  ok_case
  [ "$(grep -Fxc -- "trap 'finish_build_signal INT 2' INT" "$builder_script")" = 1 ] \
    || bad "DR-159 builder does not route SIGINT through the trace finalizer"
  ok_case
  [ "$(grep -Fxc -- "trap 'finish_build_signal HUP 1' HUP" "$builder_script")" = 1 ] \
    || bad "DR-159 builder does not route SIGHUP through the trace finalizer"

  trace_helper=$WORK/dr159-trace-helpers.sh
  : >"$trace_helper"
  for trace_function in tee finish_build_signal finish_build_trace; do
    awk -v signature="$trace_function() {" '
      $0 == signature { copy=1 }
      copy { print }
      copy && /^}$/ { exit }
    ' "$builder_script" >>"$trace_helper"
  done
  ok_case
  [ -s "$trace_helper" ] || bad "DR-159 builder has no trace helper functions to exercise"
  ok_case
  grep -Fq 'trace_drain_limit=5' "$builder_script" \
    || bad "DR-159 builder does not state a five-second trace-drain bound"
  ok_case
  grep -Fq 'trace_kill_grace=1' "$builder_script" \
    || bad "DR-159 builder does not state a one-second exact-writer kill grace"
  trace_drain_limit=$(awk -F= '$1 == "trace_drain_limit" { print $2; exit }' "$builder_script")
  trace_kill_grace=$(awk -F= '$1 == "trace_kill_grace" { print $2; exit }' "$builder_script")
  ok_case
  if [[ $trace_drain_limit =~ ^[1-9][0-9]*$ && $trace_kill_grace =~ ^[1-9][0-9]*$ ]]; then
    trace_runner_timeout=$((trace_drain_limit + 2 * trace_kill_grace + 5))
  else
    bad "DR-159 trace bounds are not positive integer seconds: drain='$trace_drain_limit' kill='$trace_kill_grace'"
    trace_drain_limit=5
    trace_kill_grace=1
    trace_runner_timeout=12
  fi

  write_trace_runner() { # write_trace_runner LABEL SERIAL LOG BODY-TYPE
    local label=$1 serial_path=$2 log_path=$3 body_type=$4 runner runner_state
    runner=$WORK/dr159-trace-$label.sh
    runner_state=$WORK/dr159-trace-$label-
    mkdir -p "$runner_state"
    mkfifo "$runner_state/writer-pid" "$runner_state/writer-status"
    case "$serial_path" in
      "$WORK/dr159-blocked-serial"*)
        [ -p "$serial_path" ] || mkfifo "$serial_path"
        ;;
    esac
    {
      printf '%s\n' '#!/usr/bin/env bash'
      printf 'source %q\n' "$trace_helper"
      printf 'trace_drain_limit=%q trace_kill_grace=%q trace_report_log=%q\n' \
        "$trace_drain_limit" "$trace_kill_grace" "$log_path"
      printf 'trace_pid_fifo=%q trace_status_fifo=%q\n' \
        "$runner_state/writer-pid" "$runner_state/writer-status"
      # shellcheck disable=SC2016  # these expressions expand in the generated runner
      printf '%s\n' \
        'exec 8<>"$trace_pid_fifo" 9<>"$trace_status_fifo"' \
        'rm -f "$trace_pid_fifo" "$trace_status_fifo"' \
        'rmdir "${trace_pid_fifo%/*}"' \
        'build_signal=' \
        'build_signal_status=0'
      printf 'exec > >(tee %q %q >/dev/null) 2>&1\n' "$serial_path" "$log_path"
      printf '%s\n' \
        'tee_pid=$!' \
        'trap finish_build_trace EXIT' \
        "trap 'finish_build_signal TERM 15' TERM" \
        "trap 'finish_build_signal INT 2' INT" \
        "trap 'finish_build_signal HUP 1' HUP" \
        'echo DR159-TRACE-PROBE'
      case "$body_type" in
        success) printf '%s\n' 'exit 0' ;;
        exit-7) printf '%s\n' 'exit 7' ;;
        set-e) printf '%s\n' 'set -e' 'false' ;;
        signal) printf '%s\n' "kill -TERM \"\$BASHPID\"" ;;
        *) bad "internal test error: unknown trace body $body_type" ;;
      esac
    } >"$runner"
  }

  run_trace_case() { # run_trace_case LABEL SERIAL LOG BODY-TYPE WANT-STATUS WANT-DRAIN
    local label=$1 serial_path=$2 log_path=$3 body_type=$4 want_status=$5 want_drain=$6
    local runner out err rc expected_signal=none
    runner=$WORK/dr159-trace-$label.sh
    out=$WORK/dr159-trace-$label.out
    err=$WORK/dr159-trace-$label.err
    [ "$body_type" != signal ] || expected_signal=TERM
    write_trace_runner "$label" "$serial_path" "$log_path" "$body_type"
    timeout --kill-after="${trace_kill_grace}s" "${trace_runner_timeout}s" \
      bash "$runner" >"$out" 2>"$err"
    rc=$?
    ok_case
    [ "$rc" = "$want_status" ] || bad "$label: rc=$rc, want $want_status ($(tr '\n' ' ' <"$err"))"
    case "$serial_path" in
      /dev/full) ;;
      "$WORK/dr159-blocked-serial"*) ;;
      *)
        ok_case
        grep -Fqx DR159-TRACE-PROBE "$serial_path" || bad "$label: the serial destination did not receive the marker"
        ;;
    esac
    case "$log_path" in
      /dev/full) ;;
      *)
        ok_case
        case "$want_drain" in
          complete)
            grep -Fqx DR159-TRACE-PROBE "$log_path" || bad "$label: the build log did not receive the marker"
            ;;
          incomplete)
            ! grep -Fqx DR159-TRACE-PROBE "$log_path" \
              || bad "$label: a blocked writer nevertheless reported draining the probe"
            ;;
        esac
        ok_case
        if [ "$want_drain" = incomplete ]; then
          grep -Fq "signal=$expected_signal drain=incomplete" "$log_path" \
            || bad "$label: finalizer did not record the explicit incomplete-drain result"
          if [ "$body_type" = signal ]; then
            grep -Eq 'DR-BUILD-TRACE signal=TERM drain=incomplete trace_rc=(137|143)$' "$log_path" \
              || bad "$label: finalizer did not record the reaped writer status after exact shutdown"
          else
            grep -Eq 'DR-BUILD-TRACE signal=none drain=incomplete trace_rc=(137|143)$' "$log_path" \
              || bad "$label: finalizer did not record the reaped writer status after exact shutdown"
          fi
        else
          grep -Fq 'DR-BUILD-TRACE signal=' "$log_path" \
            || bad "$label: finalizer did not write its completion result to the log"
          grep -Fq 'drain=complete' "$log_path" \
            || bad "$label: a completed writer was not recorded as drain=complete"
        fi
        ;;
    esac
  }

  run_trace_case writable "$WORK/dr159-serial" "$WORK/dr159-log" success 0 complete
  run_trace_case serial-unwritable /dev/full "$WORK/dr159-log-serial-fail" success 1 complete
  run_trace_case log-unwritable "$WORK/dr159-serial-log-fail" /dev/full success 1 complete
  run_trace_case both-unwritable /dev/full /dev/full success 1 complete
  run_trace_case build-exit-7 "$WORK/dr159-serial-exit-7" "$WORK/dr159-log-exit-7" exit-7 7 complete
  run_trace_case set-e-failure "$WORK/dr159-serial-set-e" "$WORK/dr159-log-set-e" set-e 1 complete
  run_trace_case signal-writable "$WORK/dr159-serial-signal" "$WORK/dr159-log-signal" signal 143 complete
  run_trace_case ordinary-blocked-writer "$WORK/dr159-blocked-serial-ordinary" "$WORK/dr159-log-blocked-ordinary" success 1 incomplete
  run_trace_case signal-blocked-writer "$WORK/dr159-blocked-serial-signal" "$WORK/dr159-log-blocked-signal" signal 143 incomplete
fi

[ "$fail" = 0 ] && echo "test-dr-parse-hostkeys: OK ($cases cases)"
exit "$fail"
