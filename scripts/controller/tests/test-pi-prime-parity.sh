#!/usr/bin/env bash
# Harness parity: pi and claude must start a controller from the SAME rules (operator 2026-12-24).
#
# THE DEFECT THIS PINS. `pi-ctl-launch.sh` and `h-pi-controller.sh` defaulted `PI_CTL_PRIME` to
# `.controller-state/PROGRAM-2026-11-24/PRIME-<role>.md`. A CLAUDE controller gets its rules from
# the SessionStart hook, which names `resume-read.sh <role>` as the first command -- it needs NO
# rules FILE and never read PROGRAM. So the two harnesses were getting DIFFERENT rules from
# DIFFERENT sources, the operator's "it should not matter if i resume a controller with pi or
# claude" was false, and `PROGRAM-2026-11-24/` could never be retired because one launcher
# refused without it (measured at the launcher's own missing-file gate).
#
# THE RULE NOW, in order: $PI_CTL_PRIME (explicit) -> <state>/<role>/PRIME.md (the role's OWN,
# which CTL-167 makes the winner) -> render from the generic template -> refuse naming what to do.
# NEVER a retired PROGRAM file.
#
# Why --print-command is the right seam: it exercises role/prime RESOLUTION completely (including
# the missing-file gate) and launches NOTHING -- no tmux, no pi, no lock, no pane. A test that
# actually launched would need tmux and a model route, and would be unrunnable in the lane.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
LAUNCH="$SCRIPT_DIR/../pi-ctl-launch.sh"
MIRROR="$SCRIPT_DIR/../h-pi-controller.sh"
fail() { echo "FAIL: $*" >&2; exit 1; }
TMP=$(mktemp -d "${TMPDIR:-/tmp}/test-pi-prime-parity.XXXXXX")
trap 'rm -rf -- "$TMP"' EXIT

# A minimal renderable role set. `state_root` is the seam the resolution reads.
STATE="$TMP/state"; mkdir -p "$STATE/withprime" "$STATE/without"
printf '# role prime for withprime\nOWN-PRIME-MARKER\n' > "$STATE/withprime/PRIME.md"
# PROGRAM-2026-11-24 is present ON PURPOSE and must never be chosen: a launcher that still
# prefers it would find this marker and the assertion below would catch it.
mkdir -p "$STATE/PROGRAM-2026-11-24"
printf 'STALE-PROGRAM-MARKER\n' > "$STATE/PROGRAM-2026-11-24/PRIME-withprime.md"
printf 'STALE-PROGRAM-MARKER\n' > "$STATE/PROGRAM-2026-11-24/PRIME-without.md"

# print_for <role>: the resolved launch command, with a stub pi binary and a route.
print_for() {
  local role=$1
  PI_CTL_BIN=/bin/true PI_CTL_PROVIDER=opendesign_github2 PI_CTL_MODEL=deepseek-v4.1-flash-eco \
  PI_CTL_STATE_ROOT="$STATE" PI_CTL_ROOT="$TMP/ctlroot" \
    bash "$LAUNCH" --print-command "$role" 2>&1
}

# 1. A role WITH its own PRIME.md resolves to THAT file, not to PROGRAM.
out=$(print_for withprime) || fail "print-command refused for a role with its own PRIME.md"
grep -qF "$STATE/withprime/PRIME.md" <<<"$out" || fail "the role's OWN PRIME.md must be chosen (got: $out)"
grep -qF 'STALE-PROGRAM-MARKER' <<<"$out" && fail "the retired PROGRAM prime must never be chosen"

# 2. NO launcher in the pair names PROGRAM-2026-11-24 as a DEFAULT any more. Asserted against the
#    SOURCE, because the resolution above could pass while a fallback still lurked.
for script in "$LAUNCH" "$MIRROR"; do
  grep -qE 'prime=\$\{PI_CTL_PRIME:-\$[^}]*PROGRAM-2026-11-24' "$script" \
    && fail "$(basename "$script"): the PROGRAM default is still the PI_CTL_PRIME fallback"
done

# 3. THE TWO LAUNCHERS MUST RESOLVE IDENTICALLY (the parity claim itself). A divergence here is
#    how one harness silently starts from different rules than the other.
extract_block() { sed -n '/HARNESS PARITY/,/must be an absolute path/p' "$1"; }
diff <(extract_block "$LAUNCH") <(extract_block "$MIRROR") >/dev/null \
  || fail "pi-ctl-launch.sh and h-pi-controller.sh resolve the prime DIFFERENTLY (parity broken)"

# 4. AN EXPLICIT PI_CTL_PRIME is honoured EXACTLY, whatever the role has. A caller that names a
#    file must not be second-guessed.
explicit="$TMP/explicit.md"; printf 'EXPLICIT-MARKER\n' > "$explicit"
out=$(PI_CTL_PRIME="$explicit" PI_CTL_BIN=/bin/true PI_CTL_PROVIDER=opendesign_github2 \
      PI_CTL_MODEL=deepseek-v4.1-flash-eco PI_CTL_STATE_ROOT="$STATE" PI_CTL_ROOT="$TMP/ctlroot" \
      bash "$LAUNCH" --print-command withprime 2>&1)
grep -qF "$explicit" <<<"$out" || fail "an explicit PI_CTL_PRIME must be honoured exactly (got: $out)"

# 5. A relative PI_CTL_PRIME is REFUSED (unchanged contract -- parity must not weaken a guard).
out=$(PI_CTL_PRIME='relative/PRIME.md' PI_CTL_BIN=/bin/true PI_CTL_PROVIDER=opendesign_github2 \
      PI_CTL_MODEL=deepseek-v4.1-flash-eco PI_CTL_STATE_ROOT="$STATE" PI_CTL_ROOT="$TMP/ctlroot" \
      bash "$LAUNCH" --print-command withprime 2>&1); rc=$?
[[ $rc -ne 0 ]] || fail "a relative PI_CTL_PRIME must be refused"
grep -qF 'absolute path' <<<"$out" || fail "the refusal must say PI_CTL_PRIME must be an absolute path (got: $out)"

echo "PASS pi prime parity (own PRIME wins | no PROGRAM default | both launchers identical | explicit | refusal)"
