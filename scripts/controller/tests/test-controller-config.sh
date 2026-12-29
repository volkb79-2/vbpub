#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared config loader is sourced by path, not followed
set -uo pipefail
# The controller's configuration is CENTRALISED: no entrypoint invents a default
# of its own. This check is the enforcement of that rule, and it exists because
# the rule failed silently before: `PI_CTL_THINKING` defaulted to `max` in
# pi-ctl-launch.sh and `high` in pi-impl.sh, and the first anyone noticed was a
# test disagreeing with the code.
#
# Its four jobs:
#   1. the loader's precedence is right (caller > host file > committed default);
#   2. every line/value that the assignment parser does not implement refuses
#      the load instead of disappearing from a partly read configuration;
#   3. the rule is not hollow: the entrypoints must NOT carry inline config
#      fallbacks, which is what this check reads from the files themselves;
#   4. the committed default set is itself valid and complete enough to launch.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
# The AMBIENT session configuration is likewise not this check's business. A pi
# implementer/reviewer session exports PI_CTL_*, PI_ROUTE, PI_THINKING and
# PI_TRANSPORT, so every committed default would read as CALLER-supplied and case
# 1 below would fail for a reason that has nothing to do with the loader
# (measured 2026-12-16 running this file by hand from such a session). Every case
# exports exactly what it means to test.
unset PI_CTL_PROVIDER PI_CTL_MODEL PI_CTL_THINKING PI_CTL_PIDNS PI_TRANSPORT
unset PI_ROUTE PI_MODEL PI_THINKING PI_SESSION_DIR PI_EXTRA_ARGS PI_RUN_MODE
unset RUN_GATE_PROFILE CONTROLLER_CONFIG_HOST_FILE
# Case 9e's earlier-line reference expands the KEY AS LOADED, so a controller
# session's ambient CONTROLLER_PROGRAM_DIR silently replaces the fixture's first
# line and fails a grammar case for the wrong reason. CONTROLLER_LIB_SCRIPT is
# deliberately NOT touched: it is the mutation seam this file is judged through.
unset CONTROLLER_PROGRAM_DIR
# The host configuration source default is `toml` since 2026-12-29: an ambient
# ~/.config/agctl/controller.toml must not decide what this suite measures. Every
# case below runs hermetic through hermetic_cfg (scratch HOME + XDG_CONFIG_HOME and
# explicit AGCTL_CONTROLLER_TOML/AGCTL_CONTROLLER_CONFIG_*), and the legacy-parser
# cases opt into AGCTL_CONTROLLER_CONFIG_LEGACY=1 explicitly.
unset AGCTL_CONTROLLER_CONFIG_SOURCE AGCTL_CONTROLLER_CONFIG_LEGACY AGCTL_CONTROLLER_TOML
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
LIB=${CONTROLLER_LIB_SCRIPT:-$CONTROLLER_DIR/lib.sh}
DEFAULTS=$CONTROLLER_DIR/.env.controller
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-config-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
# Hermetic host config for this suite: scratch HOME and XDG_CONFIG_HOME (so the
# developer host's real ~/.config/agctl/controller.toml is never read), and no
# explicit AGCTL_CONTROLLER_TOML unless a case supplies its own.
mkdir -p "$ROOT/xdg" "$ROOT/home"
export HOME="$ROOT/home" XDG_CONFIG_HOME="$ROOT/xdg"
unset AGCTL_CONTROLLER_CONFIG_SOURCE AGCTL_CONTROLLER_CONFIG_LEGACY AGCTL_CONTROLLER_TOML
# The committed value of a key, read from the file the loader reads. This is not
# the round trip it looks like: the EXPECTATION comes from the file, while the
# case reads the LOADED variable, so a default the loader drops or overwrites is
# still caught -- but a value estate policy legitimately changes does not turn a
# precedence case red (AGC-57).
committed() { awk -F= -v k="$1" '$1 == k { print substr($0, length(k) + 2); exit }' "$DEFAULTS"; }

[[ -r $LIB ]] || fail 'lib.sh is missing'
[[ -r $DEFAULTS ]] || fail '.env.controller (the committed default set) is missing'

expect_config_refusal() {
  # $1 label, $2 controller home, $3 required stderr text.
  local label=$1 home=$2 expected=$3 status=0 output=''
  output=$(
    set -u
    exec 2>&1
    # shellcheck source=/dev/null
    . "$LIB"
    CONTROLLER_HOME=$home
    controller_load_config
  ) || status=$?
  if (( status != 2 )); then
    echo "FAIL: $label returned $status, expected the loader's refusal (2): $output" >&2
    return 1
  fi
  [[ $output == *"$expected"* ]] || {
    echo "FAIL: $label did not name the uninterpretable line as '$expected': $output" >&2
    return 1
  }
}

# 1. The committed default set alone decides every unset key -- and the assertion
#    is about WHICH LAYER SUPPLIED the value, never its literal. A literal here IS
#    a shipped default, and a shipped default legitimately moves: AGC-50 flipped
#    PI_TRANSPORT print -> rpc and this case went red asserting `print` while the
#    loader was correct. `agent_role_origin` prints the loader's own provenance
#    record (`CONTROLLER_CONFIG_DEFAULT_KEYS`): `default` means the committed file
#    applied that key, `unset` means no layer names it. A test that READS the
#    committed value and compares it proves nothing about precedence; this one
#    proves the layer that decided.
RESULT_LINE='THINKING=default MODEL=default PIDNS=default TRANSPORT=default ROUTE=default GATE_PROFILE=unset'
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h1
  mkdir -p "$CONTROLLER_HOME"
  controller_load_config
  got="THINKING=$(agent_role_origin PI_CTL_THINKING) MODEL=$(agent_role_origin PI_CTL_MODEL) PIDNS=$(agent_role_origin PI_CTL_PIDNS) TRANSPORT=$(agent_role_origin PI_TRANSPORT) ROUTE=$(agent_role_origin PI_ROUTE) GATE_PROFILE=$(agent_role_origin RUN_GATE_PROFILE)"
  [[ $got == "$RESULT_LINE" ]] || { echo "FAIL: the committed default set did not supply every unset key (origin per key, wanted '$RESULT_LINE', got '$got')" >&2; exit 1; }
  # Provenance alone would accept an assigned-but-empty default, which is a key
  # with no value: every key the set names must really be SET.
  for key in PI_CTL_THINKING PI_CTL_MODEL PI_CTL_PIDNS PI_TRANSPORT PI_ROUTE; do
    [[ -n ${!key-} ]] || { echo "FAIL: the committed default set supplied $key as an EMPTY value" >&2; exit 1; }
  done
) || fail 'the committed default set did not produce the expected values'

# 2. A caller's exported value beats the committed default -- the direction that
#    a plain `. file` with `set -a` would silently invert.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h2
  mkdir -p "$CONTROLLER_HOME"
  export PI_CTL_THINKING=caller-max
  controller_load_config
  [[ $PI_CTL_THINKING == caller-max ]] \
    || { echo "FAIL: the caller's PI_CTL_THINKING=caller-max was overwritten by the default ($PI_CTL_THINKING)" >&2; exit 1; }
) || fail 'a caller value did not beat the committed default'

# Cases 3 through 9e below exercise the LEGACY shell host-file grammar
# (`.env.controller.local` / `controller.local.env`). The default source is `toml`
# since 2026-12-29; the legacy parser stays covered through the documented rollback
# switch `AGCTL_CONTROLLER_CONFIG_LEGACY=1`, which these cases opt into explicitly.
# The default-source (toml) witnesses are appended after 9e, with the override unset.
export AGCTL_CONTROLLER_CONFIG_LEGACY=1

# 3. The HOST file beats the committed default (else the host override could
#    not change anything the default names) ...
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h3
  mkdir -p "$CONTROLLER_HOME"
  printf 'PI_CTL_MODEL=host-model\nPI_CTL_THINKING=host-high\n' > "$CONTROLLER_HOME/.env.controller.local"
  controller_load_config
  [[ $PI_CTL_MODEL == host-model ]] \
    || { echo "FAIL: the host file did not override the committed PI_CTL_MODEL ($PI_CTL_MODEL)" >&2; exit 1; }
  # ... and still loses to the caller, in the same load.
) || fail 'the host file did not override the committed default'

# 4. ... while the caller still beats the host file in that same load.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h4
  mkdir -p "$CONTROLLER_HOME"
  printf 'PI_CTL_THINKING=host-high\n' > "$CONTROLLER_HOME/.env.controller.local"
  export PI_CTL_THINKING=caller-max
  controller_load_config
  [[ $PI_CTL_THINKING == caller-max ]] \
    || { echo "FAIL: the host file beat the caller's exported value ($PI_CTL_THINKING)" >&2; exit 1; }
  [[ $PI_CTL_MODEL == "$(committed PI_CTL_MODEL)" ]] \
    || { echo "FAIL: the committed default was lost when the host file set one key ($PI_CTL_MODEL)" >&2; exit 1; }
) || fail 'the caller did not beat the host file, or the default was lost'

# 4b. A KEY THE CALLER ALREADY OWNS IS NEVER EXPANDED (CTL-119 / A9). The
#     loader used to `eval` every value and only THEN ask whether the caller's
#     environment already wins, so a host line for a caller-overridden key still
#     executed its command substitution while being discarded. `ctl-doctor.sh`
#     calls the same loader, so a read-only INSPECTION executed the host file's
#     commands. The marker file is the witness: it exists only if `$(...)` ran.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h4b
  mkdir -p "$CONTROLLER_HOME"
  marker=$ROOT/h4b-expanded
  rm -f -- "$marker"
  printf 'PI_CTL_THINKING=$( : > %s ; echo host-value )\n' "$marker" \
    > "$CONTROLLER_HOME/.env.controller.local"
  export PI_CTL_THINKING=caller-max
  controller_load_config
  [[ $PI_CTL_THINKING == caller-max ]] \
    || { echo "FAIL: the host file beat the caller's exported value ($PI_CTL_THINKING)" >&2; exit 1; }
  [[ ! -e $marker ]] \
    || { echo "FAIL: a discarded host line for a caller-owned key still had its command substitution executed ($marker)" >&2; exit 1; }
) || fail 'a caller-overridden host line was evaluated before its precedence was decided'

# 4c. INVERTED for REVIEW-2026-12-14 holistic A9. This block used to REQUIRE that a
#     host line's `$( : > marker ; echo host-model )` EXECUTED, and asserted the marker
#     file existed. That is precisely the defect A9 names: a read-only command
#     (`ctl-doctor.sh` -> `controller_init` -> this loader) RUNNING configuration text.
#     Measured 2026-12-18 before the fix: `ctl-doctor.sh` created the marker and still
#     printed "host override parses (assignments only)".
#     Now the substitution is REFUSED, so the loader must fail and the text must stay
#     INERT. The marker assertion is kept AND reversed: a marker that exists is the bug.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h4c
  mkdir -p "$CONTROLLER_HOME"
  marker=$ROOT/h4c-expanded
  rm -f -- "$marker"
  printf 'PI_CTL_MODEL=$( : > %s ; echo host-model )\n' "$marker" \
    > "$CONTROLLER_HOME/.env.controller.local"
  rc=0
  controller_load_config 2>"$ROOT/h4c.err" || rc=$?
  (( rc != 0 )) \
    || { echo "FAIL: a host line with command substitution was accepted; a read-only command would EXECUTE it" >&2; exit 1; }
  [[ ! -e $marker ]] \
    || { echo "FAIL: the refused host line STILL EXECUTED its command substitution ($marker)" >&2; exit 1; }
  # The refusal names the file, the line and the key -- and never the value (AGC-30 #9).
  grep -q 'command substitution' "$ROOT/h4c.err" \
    || { echo "FAIL: the refusal does not say it was a command substitution" >&2; exit 1; }
  grep -q 'PI_CTL_MODEL' "$ROOT/h4c.err" \
    || { echo "FAIL: the refusal does not name the key" >&2; exit 1; }
  ! grep -q 'host-model' "$ROOT/h4c.err" \
    || { echo "FAIL: the refusal echoed the VALUE into a read-only command's output" >&2; exit 1; }
) || fail 'a host line using command substitution was not refused'

# 4d. POSITIVE CONTROL -- the grammar must still accept what the estate actually
#     writes: a plain parameter reference. Without this, a loader that refused
#     EVERYTHING would pass 4c and look correct.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h4d
  mkdir -p "$CONTROLLER_HOME"
  printf 'PI_CTL_MODEL=${CONTROLLER_HOST}\n' > "$CONTROLLER_HOME/.env.controller.local"
  CONTROLLER_HOST=h4d-host
  controller_load_config
  [[ $PI_CTL_MODEL == h4d-host ]] \
    || { echo "FAIL: a plain parameter reference stopped expanding ($PI_CTL_MODEL)" >&2; exit 1; }
) || fail 'a host line using a plain parameter reference stopped being expanded'

# 5. An explicitly EMPTY caller value must NOT beat the host file (L8):
#    `PI_TRANSPORT=` has to still take controller.local.env's value, or a caller
#    could not clear-and-fall-back and an empty value would silently mean the
#    wrong transport. `[[ -v ]]` alone cannot see this, because it counts a
#    set-but-empty variable as a value.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h5
  mkdir -p "$CONTROLLER_HOME"
  printf 'PI_TRANSPORT=rpc\nPI_CTL_MODEL=host-model\n' > "$CONTROLLER_HOME/.env.controller.local"
  export PI_TRANSPORT=
  controller_load_config
  [[ $PI_TRANSPORT == rpc ]] \
    || { echo "FAIL: an explicitly EMPTY PI_TRANSPORT beat the host file's rpc ($PI_TRANSPORT)" >&2; exit 1; }
  [[ $PI_CTL_MODEL == host-model ]] \
    || { echo "FAIL: a set-but-empty key stopped the host file being read ($PI_CTL_MODEL)" >&2; exit 1; }
) || fail 'an explicitly empty caller value did not fall back to the host file'

# 5b. A value referencing another variable expands at load time, as the previous
#     `set -a` + `.` loader did. Every existing controller.local.env depends on
#     it (`PI_SESSION_DIR="$HOME/..."`), and a parser keeping `$HOME` literal
#     would silently change what those files mean.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h5b
  mkdir -p "$CONTROLLER_HOME"
  printf 'PI_SESSION_DIR="$HOME/.pi/agent/sessions"\n' > "$CONTROLLER_HOME/.env.controller.local"
  controller_load_config
  [[ $PI_SESSION_DIR == "$HOME/.pi/agent/sessions" && $PI_SESSION_DIR != *\$HOME* ]] \
    || { echo "FAIL: a configured value did not expand at load time ($PI_SESSION_DIR)" >&2; exit 1; }
) || fail 'a $VAR value in the host file was not expanded at load time'

# 5b2. A later value may reference a key assigned by an EARLIER line in the SAME
#      file. The cockpit's own host file derives CONTROLLER_RUNS_DIR from
#      CONTROLLER_PROGRAM_DIR, so assignment order is part of the grammar.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h5b2
  mkdir -p "$CONTROLLER_HOME"
  printf '%s\n' \
    'CONTROLLER_CONFIG_TEST_PROGRAM=/opt/controller' \
    'CONTROLLER_CONFIG_TEST_RUNS=$CONTROLLER_CONFIG_TEST_PROGRAM/runs' \
    > "$CONTROLLER_HOME/.env.controller.local"
  controller_load_config
  [[ $CONTROLLER_CONFIG_TEST_RUNS == /opt/controller/runs ]] \
    || { echo "FAIL: a later key did not see an earlier key in the same file ($CONTROLLER_CONFIG_TEST_RUNS)" >&2; exit 1; }
) || fail 'a value did not resolve an earlier key in the same configuration file'

# 5c. The LEGACY host-file name is still read (with a WARNING naming the move),
#     so an upgrade does not silently drop a host's overrides.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h5c
  mkdir -p "$CONTROLLER_HOME"
  printf 'PI_CTL_MODEL=legacy-model\n' > "$CONTROLLER_HOME/controller.local.env"
  controller_load_config 2>"$ROOT/h5c.stderr"
  [[ $PI_CTL_MODEL == legacy-model ]] \
    || { echo "FAIL: the legacy host file was not read ($PI_CTL_MODEL)" >&2; exit 1; }
  grep -q 'LEGACY host-file name' "$ROOT/h5c.stderr" \
    || { echo "FAIL: reading a legacy host file did not WARN" >&2; exit 1; }
) || fail 'the legacy host file was not read or did not warn'

# 5d. When BOTH names exist the NEW one wins and the legacy file is ignored
#     with a WARNING (never merged: two files with one key would be ambiguous).
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h5d
  mkdir -p "$CONTROLLER_HOME"
  printf 'PI_CTL_MODEL=legacy-model\n' > "$CONTROLLER_HOME/controller.local.env"
  printf 'PI_CTL_MODEL=new-model\n' > "$CONTROLLER_HOME/.env.controller.local"
  controller_load_config 2>"$ROOT/h5d.stderr"
  [[ $PI_CTL_MODEL == new-model ]] \
    || { echo "FAIL: the legacy file beat the new host file ($PI_CTL_MODEL)" >&2; exit 1; }
  grep -q 'ignoring the LEGACY host file' "$ROOT/h5d.stderr" \
    || { echo "FAIL: both host files present did not WARN about the ignored one" >&2; exit 1; }
) || fail 'the new host file did not win over the legacy one'

# 5e. An explicit CONTROLLER_CONFIG_HOST_FILE replaces the search entirely:
#     neither name under CONTROLLER_HOME is read.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h5e
  mkdir -p "$CONTROLLER_HOME"
  printf 'PI_CTL_MODEL=ignored-model\n' > "$CONTROLLER_HOME/.env.controller.local"
  printf 'PI_CTL_MODEL=explicit-model\n' > "$ROOT/h5e-explicit.env"
  CONTROLLER_CONFIG_HOST_FILE=$ROOT/h5e-explicit.env controller_load_config
  [[ $PI_CTL_MODEL == explicit-model ]] \
    || { echo "FAIL: CONTROLLER_CONFIG_HOST_FILE did not replace the search ($PI_CTL_MODEL)" >&2; exit 1; }
) || fail 'CONTROLLER_CONFIG_HOST_FILE did not replace the host-file search'

# 5f. The parser implements assignments and comments, not shell statements. A
#     command hidden in the host file must refuse the load rather than disappear:
#     a `set -u` failure under `:` is exactly the broken-file shape assay plants.
mkdir -p "$ROOT/h5f"
printf '%s\n' \
  'CONTROLLER_CONFIG_TEST_PROBE=keep' \
  ': "${CONTROLLER_CONFIG_TEST_MISSING:?the controller file needs an unset variable}"' \
  > "$ROOT/h5f/.env.controller.local"
expect_config_refusal \
  'unsupported shell construct' \
  "$ROOT/h5f" \
  "cannot interpret configuration line 2 of $ROOT/h5f/.env.controller.local: unsupported shell construct ':'" \
  || fail 'an unsupported shell construct was skipped instead of refused'

# 5g. An assignment the shell cannot parse is not a value to carry forward. The
#     old parser kept the raw text after a failed expansion, so defaults ran on.
mkdir -p "$ROOT/h5g"
printf '%s\n' 'CONTROLLER_CONFIG_TEST_BROKEN="unterminated' > "$ROOT/h5g/.env.controller.local"
expect_config_refusal \
  'unparseable assignment syntax' \
  "$ROOT/h5g" \
  "cannot interpret the value of CONTROLLER_CONFIG_TEST_BROKEN on configuration line 1 of $ROOT/h5g/.env.controller.local" \
  || fail 'an unparseable assignment value was retained instead of refused'

# 5h. A syntactically valid assignment can still fail while its value expands.
#     `set -u` and `${VAR:?message}` must refuse like the sourced reader did,
#     with the key and file location attached by the parser.
mkdir -p "$ROOT/h5h"
printf '%s\n' \
  'CONTROLLER_CONFIG_TEST_EXPANSION=${CONTROLLER_CONFIG_TEST_MISSING:?still unset}' \
  > "$ROOT/h5h/.env.controller.local"
expect_config_refusal \
  'failed assignment expansion' \
  "$ROOT/h5h" \
  "cannot interpret the value of CONTROLLER_CONFIG_TEST_EXPANSION on configuration line 1 of $ROOT/h5h/.env.controller.local" \
  || fail 'a failed assignment expansion was retained instead of refused'

# 5i. ANSI-C quoting is shell syntax this parser supports: a newline is a legal
#     path byte, and the value must survive without shifting the next key.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h5i
  mkdir -p "$CONTROLLER_HOME"
  printf '%s\n' "CONTROLLER_CONFIG_TEST_NEWLINE=\$'one\\ntwo\\n'" \
    > "$CONTROLLER_HOME/.env.controller.local"
  controller_load_config
  [[ ${CONTROLLER_CONFIG_TEST_NEWLINE-} == $'one\ntwo\n' ]] \
    || { echo "FAIL: ANSI-C newline value was not interpreted exactly (${CONTROLLER_CONFIG_TEST_NEWLINE-})" >&2; exit 1; }
) || fail 'an ANSI-C quoted newline value, including a trailing newline, was not interpreted exactly'

# 5j. Adjacent ANSI-C words are valid shell but more than the parser implements.
#     They must refuse rather than enter the opaque expansion path.
mkdir -p "$ROOT/h5j"
printf '%s\n' "CONTROLLER_CONFIG_TEST_CONCATENATED=\$'one'\$'two'" \
  > "$ROOT/h5j/.env.controller.local"
expect_config_refusal \
  'concatenated ANSI-C words' \
  "$ROOT/h5j" \
  "cannot interpret the value of CONTROLLER_CONFIG_TEST_CONCATENATED on configuration line 1 of $ROOT/h5j/.env.controller.local" \
  || fail 'concatenated ANSI-C words entered the expansion path'

# 5k. The loader RETURNS its refusal status; it must not kill a caller that
#     wants to capture the diagnostic and choose its own report shape.
mkdir -p "$ROOT/h5k"
printf '%s\n' 'not-an-assignment' > "$ROOT/h5k/.env.controller.local"
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h5k
  status=0
  controller_load_config || status=$?
  [[ $status == 2 ]] || { echo "FAIL: captured loader status was $status, expected 2" >&2; exit 1; }
  printf 'caller-continued\n' > "$ROOT/h5k/captured"
) || fail 'the loader terminated its caller instead of returning status 2'
[[ -e $ROOT/h5k/captured ]] || fail 'the caller could not continue after capturing the loader refusal'

# 5l. A real controller entrypoint still terminates on that return status and
#     passes the loader's diagnostic through unchanged. These two shapes cover
#     controller_init (`ctl-status.sh`) and a configuration-only read
#     (`resume-read.sh`).
mkdir -p "$ROOT/h5l" "$ROOT/h5l-home"
printf '%s\n' 'not-an-assignment' > "$ROOT/h5l/.env.controller.local"
for entrypoint in ctl-status.sh resume-read.sh; do
  status=0
  output=$(HOME=$ROOT/h5l-home CONTROLLER_HOME=$ROOT/h5l bash "$CONTROLLER_DIR/$entrypoint" 2>&1) || status=$?
  [[ $status == 2 ]] || { echo "FAIL: $entrypoint returned $status after a loader refusal, expected 2: $output" >&2; exit 1; }
  [[ $output == *"cannot interpret configuration line 1 of $ROOT/h5l/.env.controller.local: unsupported shell construct 'not-an-assignment'"* ]] \
    || { echo "FAIL: $entrypoint did not surface the loader's diagnostic: $output" >&2; exit 1; }
done

# 5m. The documents that teach operators how to use the file must not tell them
#     to source it. A source executes the stray line the parser now refuses; the
#     supported form is to ask controller_init/controller_load_config for a value.
grep -qF 'PARSED by' "$DEFAULTS" \
  || fail '.env.controller does not state that it is parsed rather than sourced'
env_source_re='^[[:space:]]*(source|\.)[[:space:]]+[^#]*(\.env\.controller(\.local)?|controller\.local\.env)'
#     The check is the property, not a remembered list: a document nobody listed
#     (another project's runbook) would otherwise teach the shape forever while
#     every listed file passes. `git grep` over the tracked markdown is the whole
#     tree, so a new recipe can go red without being remembered first.
repo_root=$(cd "$CONTROLLER_DIR/../.." && pwd)
offender=$(git -C "$repo_root" grep -nE "$env_source_re" -- '*.md' 2>/dev/null | head -n 1 || true)
[[ -z $offender ]] || fail "'$offender' still shows a live controller-config source recipe"
#     And the five files this rule was first written against must still exist: a
#     tree-wide grep cannot notice that one of them was renamed away.
for doc in \
  "$CONTROLLER_DIR/README.md" \
  "$CONTROLLER_DIR/docs/CONSUMERS.md" \
  "$CONTROLLER_DIR/docs/DESIGN-GUIDE.md" \
  "$CONTROLLER_DIR/../netcup/runner/README.md" \
  "$CONTROLLER_DIR/../../AGENTS.md"; do
  [[ -f $doc ]] || fail "controller-config doc vanished: $doc"
done

# 6. The rule itself, read from the entrypoints: an inline `:-literal` default for
#    a CONFIG key is the defect this file exists to prevent. TWO forms are correct
#    and must NOT be flagged:
#      ${KEY:?message}  -- a loud refusal when config is missing (good)
#      ${KEY:-some-literal}   -- a default invented in code (flagged)
#      ${KEY:-$other_var}     -- a value DERIVED from a per-route table (not flagged)
#    so the predicate is specifically `KEY:-<literal>` where the literal does not
#    begin with `$`. Deriving `CODEX_MODEL` from the selected route's own table is
#    policy that belongs to that route, not a second place to configure it.
# `gate-run.sh` is EXCLUDED from this rule on purpose: it owns RUN_GATE_PROFILE
# and resolves it itself. Moving it here would export `off` into every child of
# every controller command, which chain-run.sh's own test refuses
# (`profile=UNSET` must reach a lane when nobody set it). The rule below is
# therefore about keys whose ONLY source may be the config files.
for entrypoint in pi-ctl-launch.sh pi-ctl-pane.sh pi-impl.sh codex-impl.sh pi-review.sh; do
  src=$CONTROLLER_DIR/$entrypoint
  [[ -r $src ]] || fail "$entrypoint is missing"
  offenders=$(grep -nE '^[^#]*\$\{(PI_CTL_(MODEL|PROVIDER|THINKING|PIDNS)|PI_THINKING|PI_MODEL|PI_ROUTE|PI_TRANSPORT|RUN_GATE_PROFILE|CODEX_EFFORT|CODEX_MODEL):?-[^}\$]' "$src" \
    | grep -vE '^\s*[0-9]+:#' || true)
  [[ -z $offenders ]] || fail "$entrypoint still invents an inline config default: $offenders"
done

# 7. The schema keys
#    `${VAR:?}`, so a missing key is a loud refusal rather than a silent literal.
for required in PI_CTL_PROVIDER PI_CTL_MODEL PI_CTL_THINKING PI_CTL_PIDNS PI_TRANSPORT; do
  grep -qE "^${required}=" "$DEFAULTS" || fail "the committed default set does not declare $required"
done

# 8. bwrap is OFF by default (operator directive 2026-12-05). This is checked by
#    VALUE, not by the presence of a key: a default that flipped back to `on`
#    would be a silent change to the sandbox boundary of every controller role.
grep -qxF 'PI_CTL_PIDNS=off' "$DEFAULTS" \
  || fail 'the committed default set does not set PI_CTL_PIDNS=off (bwrap must default off)'

# 9. AGC-30 finding 9 — the three shapes the loader got wrong, each measured on
#    the pre-fix code. `ctl-doctor.sh` calls this same loader, so every one of
#    these is a property a READ-ONLY command depends on.
#
# 9a. A single-quoted value is LITERAL. Pre-fix, `A='x-$HOME'` yielded
#     `x-/home/...`: the quotes were stripped here and the shell then re-decided
#     them under `eval`, so the file's author's quoting was discarded.
mkdir -p "$ROOT/h9a"
printf "%s\n" "CONTROLLER_CONFIG_TEST_LITERAL='kept-\$HOME-as-text'" > "$ROOT/h9a/.env.controller.local"
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h9a
  controller_load_config
  [[ $CONTROLLER_CONFIG_TEST_LITERAL == 'kept-$HOME-as-text' ]] \
    || { echo "FAIL: a single-quoted value was expanded instead of kept literal ($CONTROLLER_CONFIG_TEST_LITERAL)" >&2; exit 1; }
) || fail 'a single-quoted value did not keep its literal text'

# 9b. A FAILING substitution is refused, not carried. Pre-fix the value was
#     passed as an ARGUMENT to `printf`, so the status tested was the `printf`'s:
#     `A=$(echo x; exit 7)` set A=x and returned 0.
mkdir -p "$ROOT/h9b"
printf '%s\n' 'CONTROLLER_CONFIG_TEST_FAILING=$(echo carried; exit 7)' > "$ROOT/h9b/.env.controller.local"
# A9: the substitution is now refused BEFORE it is ever run, so its own exit
# status cannot matter -- which is a stronger guarantee than the old "a failing
# substitution is refused" and it is the one A9 asks for.
expect_config_refusal \
  'failed assignment expansion' \
  "$ROOT/h9b" \
  "uses command substitution (\$(...))" \
  || fail 'a command substitution inside a value was retained instead of refused'

# 9c. A substitution that FAILS SILENTLY must be refused, and the refusal must not
#     repeat whatever it printed. Pre-fix this shape was carried rather than
#     refused: the key was assigned EMPTY and the load returned 0 (measured
#     2026-15), so a host file could quietly configure a key to nothing.
#     Correction to the review's text: the loader did NOT print the diagnostic
#     twice -- it swallowed the failure entirely. The assertion is therefore
#     "refused, and the substituted command's own output appears once at most".
mkdir -p "$ROOT/h9c"
printf '%s\n' 'CONTROLLER_CONFIG_TEST_LEAK=$(echo LEAK-MARKER-9C >&2; false)' > "$ROOT/h9c/.env.controller.local"
(
  set -u
  exec 2>&1
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h9c
  controller_load_config
) > "$ROOT/h9c-out" 2>&1 || true
# The substitution ITSELF writes the marker once (unavoidable: it is a command the
# file asked to run). The LOADER must add no second copy.
# A9: the substitution is refused before it runs, so its OWN stderr marker must
# appear ZERO times -- even better than the old "at most once", because the command
# is never executed by a read-only command's loader.
leaks=$(grep -c 'LEAK-MARKER-9C' "$ROOT/h9c-out" || true)
(( leaks == 0 )) \
  || fail "the loader EXECUTED a refused substitution ($leaks copies of its marker in $ROOT/h9c-out)"
grep -q 'uses command substitution' "$ROOT/h9c-out" \
  || fail 'a silently-failing substitution was carried instead of refused'

# 9d. The grammar is DEFINED: a shell construct outside a substitution is
#     refused by name rather than executed. `A=x; rm -rf y` under the old loader
#     was `eval`'d as a two-command list.
mkdir -p "$ROOT/h9d"
printf '%s\n' 'CONTROLLER_CONFIG_TEST_LIST=one; touch /tmp/agc30-9d-should-not-exist' > "$ROOT/h9d/.env.controller.local"
expect_config_refusal \
  'uses a command list' \
  "$ROOT/h9d" \
  "the value of CONTROLLER_CONFIG_TEST_LIST on configuration line 1 of $ROOT/h9d/.env.controller.local uses a command list" \
  || fail 'a value carrying a `;` command list was evaluated instead of refused'
[[ ! -e /tmp/agc30-9d-should-not-exist ]] || fail 'a refused value still ran its second command'

# 9e. The grammar must NOT be so narrow that real host files stop loading -- so the
#     test uses the shape the estate ACTUALLY writes. This block used to also require
#     command substitution, on the claim that it was one of "both real shapes this
#     estate uses". MEASURED 2026-12-18: that claim was FALSE. The committed default
#     (`.env.controller`, 387 lines) carries ZERO substitutions and the one real host
#     override (`$CONTROLLER_HOME/.env.controller.local`, 45 lines) carries ZERO. The
#     only shape in use is a parameter reference to an earlier key, which is what this
#     now pins -- and the substitution that was asserted here is refused in 4c.
mkdir -p "$ROOT/h9e"
printf '%s\n' \
  'CONTROLLER_PROGRAM_DIR=/tmp/program' \
  'CONTROLLER_LOGS_DIR=$CONTROLLER_PROGRAM_DIR/logs' \
  > "$ROOT/h9e/.env.controller.local"
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h9e
  controller_load_config
  [[ $CONTROLLER_LOGS_DIR == /tmp/program/logs ]] \
    || { echo "FAIL: a parameter reference to an earlier key stopped expanding ($CONTROLLER_LOGS_DIR)" >&2; exit 1; }
) || fail 'the defined grammar refused the shape real host files use'

# 10. The DEFAULT source is `toml` since 2026-12-29 (canary steps 1-5 passed;
#     legacy is the rollback). These witnesses run with no override exported and
#     with the hermetic HOME/XDG_CONFIG_HOME set at the top of this file, so the
#     developer host's ~/.config/agctl/controller.toml is never consulted.
unset AGCTL_CONTROLLER_CONFIG_LEGACY AGCTL_CONTROLLER_CONFIG_SOURCE AGCTL_CONTROLLER_TOML

# 10a. With nothing set, controller_config_source prints `toml` -- and the same
#      through the host TOML (explicit AGCTL_CONTROLLER_TOML or the XPATH home).
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  [[ $(controller_config_source) == toml ]] \
    || { echo "FAIL: the default configuration source is not toml (got '$(controller_config_source)')" >&2; exit 1; }
  mkdir -p "$ROOT/host10"
  printf 'schema_version = 1\n' > "$ROOT/host10/controller.toml"
  AGCTL_CONTROLLER_TOML=$ROOT/host10/controller.toml
  [[ $(controller_config_source) == toml ]] \
    || { echo 'FAIL: an explicit AGCTL_CONTROLLER_TOML did not select the toml source' >&2; exit 1; }
  # The explicit empty value falls back to the default (toml), like the other
  # config-loading rules (an empty caller value means "use the configured value").
  AGCTL_CONTROLLER_CONFIG_SOURCE=
  [[ $(controller_config_source) == toml ]] \
    || { echo 'FAIL: an explicitly empty AGCTL_CONTROLLER_CONFIG_SOURCE did not fall back to toml' >&2; exit 1; }
) || fail 'the default configuration source is not toml'

# 10b. The rollback override forces `legacy` regardless of AGCTL_CONTROLLER_CONFIG_SOURCE.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  AGCTL_CONTROLLER_CONFIG_SOURCE=toml AGCTL_CONTROLLER_CONFIG_LEGACY=1
  [[ $(controller_config_source) == legacy ]] \
    || { echo 'FAIL: AGCTL_CONTROLLER_CONFIG_LEGACY=1 did not force legacy' >&2; exit 1; }
  unset AGCTL_CONTROLLER_CONFIG_LEGACY
  AGCTL_CONTROLLER_CONFIG_SOURCE=legacy
  [[ $(controller_config_source) == legacy ]] \
    || { echo 'FAIL: AGCTL_CONTROLLER_CONFIG_SOURCE=legacy did not select legacy' >&2; exit 1; }
) || fail 'the rollback switch did not force legacy'

# 10c. An UNKNOWN source value is still a refusal (return 2), never a silent choice.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  AGCTL_CONTROLLER_CONFIG_SOURCE=bogus
  status=0
  controller_config_source >/dev/null 2>&1 || status=$?
  [[ $status == 2 ]] || { echo "FAIL: an unknown source value returned $status, expected 2" >&2; exit 1; }
) || fail 'an unknown configuration source value was accepted'

# 10d. A legacy-only host (only $CONTROLLER_HOME/.env.controller.local, no TOML)
#      is REFUSED in the default toml mode with status 2, naming the old path and
#      the rollback switch: the two formats are never merged or guessed.
mkdir -p "$ROOT/h10d"
printf 'PI_CTL_MODEL=legacy-model\n' > "$ROOT/h10d/.env.controller.local"
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h10d
  status=0
  output=$(controller_load_config 2>&1) || status=$?
  [[ $status == 2 ]] || { echo "FAIL: a legacy-only host in toml mode returned $status, expected 2: $output" >&2; exit 1; }
  [[ $output == *"$ROOT/h10d/.env.controller.local"* ]] \
    || { echo "FAIL: the legacy-only refusal did not name the old path: $output" >&2; exit 1; }
  [[ $output == *'AGCTL_CONTROLLER_CONFIG_LEGACY=1'* ]] \
    || { echo "FAIL: the legacy-only refusal did not name the rollback switch: $output" >&2; exit 1; }
) || fail 'a legacy-only host was not refused in the default toml mode'

# 10e. A host TOML SHADOWS a legacy host file with a WARNING naming both, and the
#      TOML value wins (the two files are never merged). The warning is on stderr.
mkdir -p "$ROOT/h10e"
printf 'schema_version = 1\n\n[messaging]\nsend_from = "toml-host"\n' > "$ROOT/h10e/controller.toml"
printf 'PI_CTL_SEND_FROM=legacy-host\n' > "$ROOT/h10e/.env.controller.local"
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h10e
  export AGCTL_CONTROLLER_TOML=$ROOT/h10e/controller.toml
  controller_load_config 2>"$ROOT/h10e.stderr"
  [[ $PI_CTL_SEND_FROM == toml-host ]] \
    || { echo "FAIL: the host TOML did not beat the legacy host file or was not read ($PI_CTL_SEND_FROM)" >&2; exit 1; }
  grep -qF "$ROOT/h10e/controller.toml SHADOWS the legacy host file $ROOT/h10e/.env.controller.local" "$ROOT/h10e.stderr" \
    || { echo "FAIL: a host TOML over a legacy host file did not WARN naming both: $(cat "$ROOT/h10e.stderr")" >&2; exit 1; }
) || fail 'a host TOML over a legacy host file did not shadow it with a WARNING'

# 10f. The projection supplies the committed defaults through the typed snapshot
#      even with no host file: a key classed as a derivation (not a TOML setting)
#      still comes from the committed .env.controller fallback, and the setting
#      keys come from the wheel defaults.
(
  set -u
  # shellcheck source=/dev/null
  . "$LIB"
  CONTROLLER_HOME=$ROOT/h10f
  mkdir -p "$CONTROLLER_HOME"
  controller_load_config
  [[ -n ${PI_CTL_THINKING-} && -n ${PI_TRANSPORT-} ]] \
    || { echo 'FAIL: the toml projection did not supply the committed default settings' >&2; exit 1; }
  [[ $PI_TRANSPORT == "$(committed PI_TRANSPORT)" ]] \
    || { echo "FAIL: the toml projection PI_TRANSPORT ($PI_TRANSPORT) differs from the committed default ($(committed PI_TRANSPORT))" >&2; exit 1; }
) || fail 'the toml projection did not supply the committed defaults without a host file'

echo 'PASS controller-config: committed defaults, caller>host>default precedence, uninterpretable lines and values refused, no inline config in the entrypoints, bwrap off by default, literal single quotes, failing substitutions refused and not repeated, a defined expansion grammar, default source toml with legacy rollback and legacy-only refusal, host TOML shadows legacy'
