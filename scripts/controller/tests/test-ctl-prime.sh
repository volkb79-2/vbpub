#!/usr/bin/env bash
# shellcheck disable=SC2016  # Every match string below is passed to `grep -F` as a LITERAL; the
# backticks are the PRIME's own Markdown (`- \`assay/\``, \`ctl compact\`), not shell to expand.
# Escaping them would make the assertion search for a string the file does not contain, i.e. a
# test that can never fail. The suite's shellcheck gate is what caught every other finding in this
# file, so this is a narrow, reasoned exception rather than a blanket disable.
# Tests for `ctl prime` (CTL-167): render a role's prime from the GENERIC template.
#
# THE DEFECT THIS PREVENTS. Before this verb a role's prime was whatever someone had written
# years earlier. Seven live roles read their PRIME from the dead main-era `PROGRAM-2026-11-24/
# PRIME-<role>.md`, and those named a "main controller" that has not existed since 2026-11-24 plus
# plan files and a decision log the reader no longer opens. The operator's rule (2026-12-23): a
# prime should be GENERIC -- "we just add the part which project and folders this controller acts
# on" -- so a successor starts from the invariant contract, never from stale programme prose.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-prime-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

STATE=$ROOT/state
mkdir -p "$STATE"
prime() { bash "$CONTROLLER_DIR/ctl" prime "$@" --state-dir "$STATE" --repo-root "$ROOT/repo" 2>&1; }
mkdir -p "$ROOT/repo/scripts/controller"; cp -- "$CONTROLLER_DIR/ctl" "$ROOT/repo/scripts/controller/ctl"

# --- 1. a fresh role gets the GENERIC contract, and NOT the stale programme prose ---------------
out=$(prime assay --owns assay/) || fail "ctl prime failed: $out"
FILE=$STATE/assay/PRIME.md
[[ -f $FILE ]] || fail 'ctl prime did not write PRIME.md'
# The INVARIANTS every role shares -- these are what "generic" means.
contains "$FILE" 'No controller is above you' 'the prime states there is no controller above the role'
contains "$FILE" 'No controller is above you' 'the prime no longer appoints a superior'
contains "$FILE" 'Persistence contract (the same for EVERY role' 'the prime carries the shared persistence contract'
contains "$FILE" '.controller-state/assay/plan.yaml' 'the persistence table names the role own plan path'
contains "$FILE" 'git merge-base --is-ancestor' 'the prime carries the evidence rule for "pushed"'
contains "$FILE" 'ctl compact --self' 'the prime names the compaction verb in its --self form'
# ... and the paths the role SUPPLIED.
contains "$FILE" '- `assay/`' 'the --owns paths are rendered'
contains "$FILE" '.controller-state/assay/' 'the state path is the role, not a hard-coded one'

# --- 2. NO STALE PROGRAMME PROSE -----------------------------------------------------------------
# Each of these shapes was IN one or more of the seven old primes, where it told a successor to
# MESSAGE or OBTAIN something from a role that no longer exists, or to read a file no tool opens.
# The assertion is on the HARMFUL SHAPE, not on the bare words: a generic prime must be free to
# TELL a successor there is no main controller (that negation is the fix), so forbidding the
# phrase outright would forbid the correction itself. `templates/controller-prime.md` carries
# exactly one such negation, and it is the one below.
for stale in 'Reach it with SendMessage' 'owns the merge queue' 'PLAN-' 'operator-decisions' 'PROGRAM-2026-11-24' 'vbpub-main-controller'; do
  not_contains "$FILE" "$stale" "the generic prime carries no stale programme reference: $stale"
done
# THE PAYOFF, asserted positively: the successor is TOLD there is nothing above it.
contains "$FILE" 'There is no "main controller" to message' 'the prime states the absence, which is the correction'
# The sentence wraps across lines, so assert each half rather than a concatenation that a re-wrap
# would break -- and BOTH halves are required, so deleting the clarification cannot pass.
contains "$FILE" 'messaged' 'the prime says how a main is reached'
grep -q 'as a PEER' "$FILE" || fail 'a main, if present, is a peer and never a superior'
grep -q 'Do not ask it for approval' "$FILE" || fail 'the prime forbids seeking approval from a main'

# --- 3. an EXISTING prime is never overwritten (a customised prime beats a generic one) ---------
cp "$FILE" "$ROOT/before"
rc=0; out=$(prime assay --owns elsewhere/) || rc=$?
[[ $rc == 2 ]] || fail "ctl prime overwrote an existing prime (exit $rc)"
contains <(printf '%s' "$out") 'already exists' 'the refusal says the prime already exists'
cmp -s "$ROOT/before" "$FILE" || fail 'the existing prime was changed despite the refusal'
# --force IS the deliberate path, and it says so.
out=$(prime assay --owns elsewhere/ --force) || fail "--force was refused: $out"
contains "$FILE" '- `elsewhere/`' '--force replaced the prime'

# --- 4. an unfilled placeholder is REPORTED, not shipped silently --------------------------------
# Without --owns the template keeps its "fill this in" note. A prime that names no paths is
# generic ON PURPOSE, and the verb must SAY so rather than returning a plausible-looking file.
out=$(prime ciu) || fail "ctl prime without --owns failed: $out"
CIU=$STATE/ciu/PRIME.md
contains "$CIU" 'FILL THIS IN PER ROLE' 'without --owns the file still carries its placeholder note'
contains <(printf '%s' "$out") 'still carries a placeholder' 'the verb reports the unfilled placeholder'

# --- 5. a substitution that does not match is a REFUSAL, not a quiet pass ------------------------
# MEASURED while building this verb: replacing {{PROJECT}} BEFORE the structural edits made the
# --owns search find nothing, and the file shipped with the placeholder inside while the exit was
# 0. That class ("a substitution naming the wrong string ships a plausible file") is what this
# case pins by behaviour, not by internals: --owns must ACTUALLY appear.
out=$(prime newrole --owns 'only/this/') || fail "ctl prime failed: $out"
NEW=$STATE/newrole/PRIME.md
contains "$NEW" '- `only/this/`' '--owns actually replaced the project line'
not_contains "$NEW" 'FILL THIS IN PER ROLE' 'a replaced placeholder leaves no instruction behind'

# --- 6. a bad role name is refused before any path is touched -----------------------------------
rc=0; out=$(prime '../escape' --owns x/) || rc=$?
[[ $rc == 2 ]] || fail "a traversal-shaped role name was accepted (exit $rc)"
[[ ! -e $STATE/../escape/PRIME.md ]] || fail 'the traversal role created a directory'

# --- 7. --dry-run writes NOTHING but prints the SAME text ---------------------------------------
rm -f "$STATE/dry/PRIME.md"; mkdir -p "$STATE/dry"
out=$(prime dry --owns dry/ --dry-run) || fail "--dry-run failed: $out"
[[ ! -e $STATE/dry/PRIME.md ]] || fail '--dry-run wrote a file'
contains <(printf '%s' "$out") 'No controller is above you' '--dry-run printed the rendered prime'

# --- 8. A ROLE'S OWN PRIME MUST WIN over the stale shared one -----------------------------------
# THIS IS THE REASON THE VERB MATTERS. `resume-read.sh` used to test
# `[[ -r $shared || ! -e $local ]]`, so the SHARED `PROGRAM-*/PRIME-<role>.md` won whenever it
# existed and a role's own `PRIME.md` was only a fallback. MEASURED: writing a corrected prime
# beside a role's state did NOT change what that role read -- the stale main-era file still won,
# which defeats the entire point of rendering a fresh one. So the generated file is not merely
# written here; the READER is exercised and must PRINT it.
PREC=$ROOT/prec
mkdir -p "$PREC/assay" "$PREC/PROGRAM-2026-11-24"
printf '## 2026-12-23 -- assay\n' > "$PREC/assay/STATE.md"
printf 'STALE-SHARED-PRIME-MARKER\n' > "$PREC/PROGRAM-2026-11-24/PRIME-assay.md"
bash "$CONTROLLER_DIR/ctl" prime assay --state-dir "$PREC" --owns assay/ >/dev/null 2>&1 \
  || fail 'ctl prime failed for the precedence fixture'
readout=$(env RESUME_READ_STATE="$PREC" RESUME_READ_REPO="$ROOT/repo" \
  RESUME_READ_PROGRAM=PROGRAM-2026-11-24 RESUME_READ_TOTAL=28000 \
  RESUME_READ_CAP_PRIME=3000 RESUME_READ_CAP_PLAN=1500 RESUME_READ_CAP_BLOCK=4000 \
  RESUME_READ_CAP_BLOCK_EXTRA=1100 RESUME_READ_CAP_UPDATES=1200 \
  RESUME_READ_CAP_DECISIONS=4000 RESUME_READ_CAP_GIT=1500 RESUME_READ_CAP_STATE=14000 \
  RESUME_READ_CAP_SUCCESSOR=1500 RESUME_READ_CAP_DECISION_FILE=4000 \
  bash "$CONTROLLER_DIR/resume-read.sh" assay 2>&1) || fail 'resume-read refused the precedence fixture'
case $readout in
  *"$PREC/assay/PRIME.md"*'[PRIME]'*) : ;;
  *) fail "the role's OWN prime did not win: $(grep -E '^== .*PRIME' <<<"$readout")" ;;
esac
[[ $readout != *STALE-SHARED-PRIME-MARKER* ]] || fail "the READER still served the stale shared prime's body"
# CONTROL: a role with NO local prime still reads the shared one, so the fix cannot be "stop
# printing the shared file at all".
mkdir -p "$PREC/unprimed"
printf '## 2026-12-23 -- unprimed\n' > "$PREC/unprimed/STATE.md"
printf 'SHARED-FALLBACK-MARKER\n' > "$PREC/PROGRAM-2026-11-24/PRIME-unprimed.md"
readout=$(env RESUME_READ_STATE="$PREC" RESUME_READ_REPO="$ROOT/repo" \
  RESUME_READ_PROGRAM=PROGRAM-2026-11-24 RESUME_READ_TOTAL=28000 \
  RESUME_READ_CAP_PRIME=3000 RESUME_READ_CAP_PLAN=1500 RESUME_READ_CAP_BLOCK=4000 \
  RESUME_READ_CAP_BLOCK_EXTRA=1100 RESUME_READ_CAP_UPDATES=1200 \
  RESUME_READ_CAP_DECISIONS=4000 RESUME_READ_CAP_GIT=1500 RESUME_READ_CAP_STATE=14000 \
  RESUME_READ_CAP_SUCCESSOR=1500 RESUME_READ_CAP_DECISION_FILE=4000 \
  bash "$CONTROLLER_DIR/resume-read.sh" unprimed 2>&1) || fail 'resume-read refused the unprimed fixture'
# INVERTED DELIBERATELY (2026-12-24, PROGRAM retirement). This was the CONTROL arm proving the fix
# could not be "stop printing the shared file at all". The shared fallback is now RETIRED with the
# directory it lived in, so the control becomes: an unprimed role must be TOLD where its prime
# belongs and must NOT be served a programme-era one. The marker file still EXISTS above, so the
# absence assertion is a real one about a real file -- not the CTL-183 vacuous-marker trap.
[[ $readout != *SHARED-FALLBACK-MARKER* ]] || fail 'PROGRAM-2026-11-24 is retired: an unprimed role must not read its shared prime'
[[ $readout == *"$PREC/unprimed/PRIME.md [PRIME] MISSING =="* ]] \
  || fail "an unprimed role must be told where its prime belongs: $(grep -E '^== .*PRIME' <<<"$readout")"

# --- 9. A GUESSED PATH IS NEVER SHIPPED: the owned list is the CALLER's statement only ------------
# MEASURED 2026-12-23 (CTL-171): the template hard-coded `docs/design/{{PROJECT}}/`, and for seven
# of the thirteen roles that directory DOES NOT EXIST (core, edge, platform, assay, ciu, truenas,
# wp-aio and harness-audit all rendered it; none of those dirs is on disk). The verb's own help
# promises it "never invents paths", so a successor was handed a write path it cannot use by the
# verb that promised the opposite.
#
# THE FIRST VERSION OF THIS WITNESS WAS HALF DECORATION, and a review measured it: the
# "stated => kept" arm asserted `out == *docs/design/guess/*`, but the caller's OWN `--owns` line
# contains that string, so the assertion passed even against a mutant that ALWAYS dropped the
# template line. An assertion satisfiable by an unrelated line is not a witness. It now counts
# the occurrences, which only the real behaviour can produce: stated TWICE (caller's line + the
# template's), unstated zero, and never a third invented copy.
mkdir -p "$STATE/guess"
owned_count() { grep -oF -- 'docs/design/guess/' <<<"$1" | wc -l | tr -d ' '; }
# The real fresh-role default: NO --owns at all. This is what `ctl session --apply` does when the
# operator states no paths, so the invented path must not appear even here.
out=$(prime guess --dry-run) || fail "the no-owns render failed: $out"
[[ $(owned_count "$out") == 0 ]] || fail 'ctl prime INVENTED docs/design/<role>/ when --owns was never given'
out=$(prime guess --owns guess/ --dry-run) || fail "the unstated-path render failed: $out"
[[ $(owned_count "$out") == 0 ]] || fail 'ctl prime INVENTED an owned path the caller never stated'
out=$(prime guess --owns guess/ --owns docs/design/guess/ --dry-run) \
  || fail "the stated-path render failed: $out"
# ONCE when stated: the caller's own line, and NOT a second copy from the template. Both an
# always-invent mutant (2) and an always-drop-the-caller's-line mutant (0) fail this.
[[ $(owned_count "$out") == 1 ]] \
  || fail "a stated design path must appear exactly once (the caller's own line), saw $(owned_count "$out")"
# The template's guessed line carried this comment and nothing else does, so its ABSENCE is the
# direct proof that the template no longer contributes an owned path at all -- regardless of how a
# caller spells its own --owns.
[[ $out != *'<!-- design docs, investigations, DECISION-*.md -->'* ]] \
  || fail 'the template still contributes its guessed design-docs line'
# EACH OWNED PATH MUST SIT ON ITS OWN LINE (CTL-174). Counting occurrences cannot see a FUSED line:
# the first form replaced `{{OWNED_PATHS}}\n` with text that had no newline, so the caller's last
# line ran into the `.controller-state/...` line and rendered
#   - `tls-edge/`- `.controller-state/edge/` <!-- your own state; git-ignored -->
# which is one broken path to any reader AND passed a pure occurrence count. This asserts that every
# `- \`...\`` line in the block is a single owned path and that the state line starts a line.
block=$(sed -n '/^## Where you act/,/^Out of scope/p' <<<"$out")
[[ $(grep -c '^- `guess/`- `' <<<"$block") == 0 ]] \
  || fail "ctl prime FUSED two owned paths onto one line: $(grep '^- `guess/`- `' <<<"$block")"
grep -qxF -- '- `.controller-state/guess/` <!-- your own state; git-ignored -->' <<<"$block" \
  || fail "the state line is not on its own line after the owned paths; block is: $block"

# CTL-176: THE PERSISTENCE TABLE MUST NAME THE BASE THE READER SERVES. A registered session dir
# owns STATE/HANDOFF/DECISIONS, and the role directory is frozen history -- so a prime hard-coding
# `.controller-state/<role>/STATE.md` names a file the reader never opens. Reported by the hostobs
# migration agent, whose session dir holds all three.
mkdir -p "$STATE/sessions/abc" && printf 'hostobs\tabc\n' > "$STATE/sessions/index.tsv"
printf '## 2026-12-23\n' > "$STATE/sessions/abc/STATE.md"
out=$(prime hostobs --dry-run) || fail "the persistence-table render failed: $out"
# The base renders ABSOLUTE when the state root sits outside the checkout (the test's own case) and
# relative inside it, so the assertion binds to the SUFFIX, which is the fact: the reader serves
# `sessions/<dir>/`, never `<role>/`.
[[ $out == *'sessions/abc/STATE.md'* ]] \
  || fail "the persistence table did NOT name the registered session dir the reader serves: $out"
# Narrowed to the TABLE ROW. The template also carries an UNCONDITIONAL fallback sentence ("read
# `.controller-state/<role>/STATE.md` by hand") that is correct as a fallback and is not the table.
row=$(grep '^| `' <<<"$out" | grep 'STATE.md' || true)
[[ $row != *state/hostobs/STATE.md* ]] \
  || fail "the persistence table still names the ROLE directory, which the reader never serves: $row"
# control: a role with NO session row still gets its own directory
out=$(prime guess --dry-run) || fail "the no-session control render failed: $out"
[[ $out == *state/guess/STATE.md* ]] \
  || fail 'a role with no session row lost its own-directory persistence table'

echo 'PASS ctl-prime: generic contract, no stale prose, no overwrite, placeholder reported, substitution verified, bad name refused, dry-run writes nothing, own prime beats the shared one, no invented path'
