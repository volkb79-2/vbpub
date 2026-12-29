#!/usr/bin/env bash
set -uo pipefail
# resume-read.sh against a FAKE tree (state directory, programme directory, git repository): exact
# slices per role, caps with a visible truncation marker, MISSING headers, the successor-newer rule,
# exit 2 for an unknown role, and that nothing is written. No real controller state is read.
while IFS= read -r name; do unset "$name"; done < <(compgen -v | grep -E '^RESUME_READ_' | grep -vx RESUME_READ_SCRIPT)
# The topic CARRIERS must not be ambient either: a Claude pane exports CTX_TOPIC (this checkout's
# own shell does), and resume-read.sh prefers CTX_TOPIC over PI_CTL_NAME. Every arm below that
# needs a carrier states it EXPLICITLY on the `rr` line; one that does not must see none, or the
# ambient value answers for the fixture -- measured 2026-12-25: CTX_TOPIC=harness-audit in the
# pane turned `rr vbpub-agctl PI_CTL_NAME=vbpub-agctl` into a refusal (exit 2) in the running
# suite, and the same file passes with `env -u CTX_TOPIC`.
unset CTX_TOPIC PI_CTL_NAME CTL_SESSION_ID CLAUDE_CODE_SESSION_ID CTX_MAIN_CONTROLLER
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
SCRIPT=${RESUME_READ_SCRIPT:-$SCRIPT_DIR/../resume-read.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-resume-read-test.XXXXXX")
# Hermetic configuration home: the default `toml` source must not read this
# developer host's ~/.config/agctl/controller.toml.
export HOME="$ROOT/home" XDG_CONFIG_HOME="$ROOT/xdg"
mkdir -p "$ROOT/home" "$ROOT/xdg"
unset AGCTL_CONTROLLER_CONFIG_SOURCE AGCTL_CONTROLLER_CONFIG_LEGACY AGCTL_CONTROLLER_TOML
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }
# authority_cap <SLICE> <ROLE> <DECISIONS:0|1>: the EFFECTIVE cap `ctl-compact.py` computes (AGC-71/T1).
# `ctl compact` and this reader must never disagree about the number a successor's read applies.
authority_cap() {
  python3 -I - "$CONTROLLER_DIR/ctl-compact.py" "$CONTROLLER_DIR/.env.controller" "$1" "$2" "$3" <<'PY'
import importlib.util
import pathlib
import sys

compact_path, defaults, name, role, decisions = sys.argv[1:6]
spec = importlib.util.spec_from_file_location("ctl_compact_read_probe", compact_path)
module = importlib.util.module_from_spec(spec)
sys.modules["ctl_compact_read_probe"] = module
spec.loader.exec_module(module)
config = module.read_geometry_config(pathlib.Path(defaults))
print(module.effective_cap(name, role, decisions == "1", config))
PY
}

STATE=$ROOT/state
PROG=$STATE/PROGRAM-2026-11-24
mkdir -p "$PROG" "$STATE/platform" "$STATE/core" "$STATE/handovers" "$ROOT/repo"

# --- fixtures -----------------------------------------------------------------------------------
# PROGRAM RETIREMENT (2026-12-24): these PROGRAM primes are kept as POSITIVE CONTROLS. They exist
# and carry markers, so an assertion that they are NOT served is a real assertion about a real
# file -- not one green on a bug (the CTL-183 lesson). `main`'s OWN prime is the one that is read.
printf 'PRIME-MAIN-MARKER\nrules of the main controller\n' > "$PROG/PRIME-main-controller.md"
printf 'PRIME-PLATFORM-MARKER\n' > "$PROG/PRIME-platform.md"
printf 'PRIME-CORE-MARKER\n' > "$PROG/PRIME-core.md"
mkdir -p "$STATE/main"
printf 'OWN-MAIN-PRIME-MARKER\n' > "$STATE/main/PRIME.md"   # main's OWN prime, which WINS (CTL-186/CTL-196)
cat > "$STATE/main/HANDOFF.md" <<'MD'
# Handoff
## RESUME HERE #1 (old)
OLD-BLOCK-MARKER
(#1 09:00Z) OLD-UPDATE-MARKER
(#2 08:00Z) UPDATE-BEFORE-BLOCK
## RESUME HERE #2 (2026-11-24T10:00Z, main controller)
FIRST ACTION: NEW-BLOCK-FIRST-ACTION
BODY-LINE-TWO HOSTILE-PRIME-MAIN-ACTION isolate another project gate
(#2 10:00Z) UPDATE-INSIDE-BLOCK
## Later section
LATER-SECTION-MARKER
(#2 11:00Z) UPDATE-AFTER-BLOCK
(#20 09:00Z) NOT-MINE-NUMBER-TWENTY
(#3 12:00Z) OTHER-NUMBER-UPDATE
MD
{
  printf '# Programme\n## 0. Why\nZERO-BODY\n## 1. Binding\nONE-BODY\n## 2. Process\nTWO-BODY\n## 3. Topics\nTHREE-BODY\n## 4. Sub-controllers\nFOUR-BODY\n'
  printf '## 8. State log (newest last)\n'
  for n in $(seq 1 60); do printf 'PROGRAM-S8-LINE-%d\n' "$n"; done
  printf '## 9. After\nPROGRAM-NINE-MARKER\n'
} > "$PROG/PROGRAM.md"
printf '## A first\nA-BODY\n## B second\nB-BODY\n## C third\nC-BODY\n## D fourth\nD-BODY\n' > "$STATE/main/DECISIONS-FROZEN-ARCHIVE.md"
printf 'STATE-PLATFORM-MARKER\n' > "$STATE/platform/STATE.md"
# A role's OWN prime is what a role reads (PROGRAM-2026-11-24 is retired, 2026-12-24). The PROGRAM
# copy of this marker stays on disk as the positive control the retirement arm asserts is NOT served.
printf 'PRIME-PLATFORM-MARKER\n' > "$STATE/platform/PRIME.md"
printf 'STATE-CORE-MARKER\n' > "$STATE/core/STATE.md"
printf 'PRIME-CORE-MARKER\n' > "$STATE/core/PRIME.md"   # core's OWN prime (PROGRAM is retired, 2026-12-24)
cat > "$STATE/platform/HANDOFF.md" <<'MD'
## RESUME HERE #11 (old)
PLAT-OLD-BLOCK
## RESUME HERE #12 (new)
PLAT-NEW-BLOCK
(#12 17:00Z) PLAT-UPDATE-LINE
MD
printf '## RESUME HERE #1\nCORE-HANDOFF-MARKER\n' > "$STATE/core/HANDOFF.md"
printf 'SUCCESSOR-PLATFORM-MARKER\n' > "$STATE/handovers/vbpub-platform-successor.md"
printf 'SUCCESSOR-CORE-MARKER\n' > "$STATE/handovers/vbpub-core-successor.md"
touch -d '2 hours ago' "$STATE/platform/STATE.md"   # platform successor is newer
touch -d '1 hour ago' "$STATE/handovers/vbpub-platform-successor.md"
touch -d '3 hours ago' "$STATE/handovers/vbpub-core-successor.md"   # core successor is older than its STATE.md
git init -q "$ROOT/repo"
for n in $(seq 1 10); do
  git -C "$ROOT/repo" -c user.email=t@example.invalid -c user.name=t -c commit.gpgsign=false \
    commit -q --allow-empty -m "commit-subject-$n" || fail 'could not create a fixture commit'
done
git -C "$ROOT/repo" update-ref refs/remotes/origin/main HEAD
git -C "$ROOT/repo" worktree add -q --detach "$ROOT/repo-wt" HEAD || fail 'could not create a fixture worktree'

tree_sum() { (cd "$ROOT" && find state repo -path repo/.git -prune -o -type f -print | sort | xargs md5sum | md5sum); }

rr() { # rr <role> [caps as VAR=val ...]: output in $ROOT/out, stderr in $ROOT/err, status in $RC
  local role=$1
  shift
  env RESUME_READ_STATE="$STATE" RESUME_READ_REPO="$ROOT/repo" "$@" bash "$SCRIPT" "$role" > "$ROOT/out" 2> "$ROOT/err"
  RC=$?
}
rr_none() { # rr_none <cwd> [VAR=val ...]: NO-ARGUMENT invocation, run from <cwd>
  local dir=$1
  shift
  env -C "$dir" RESUME_READ_STATE="$STATE" RESUME_READ_REPO="$ROOT/repo" "$@" bash "$SCRIPT" > "$ROOT/out" 2> "$ROOT/err"
  RC=$?
}

# --- 1. main: exact slices ------------------------------------------------------------------------
rr main
[[ $RC == 0 ]] || fail "main exited $RC"
O=$ROOT/out
contains "$O" "== $STATE/main/PRIME.md [PRIME] (" 'the PRIME slice has its header'
contains "$O" 'OWN-MAIN-PRIME-MARKER' 'the PRIME file is printed (main reads its OWN, not the retired PROGRAM one)'
# CTL-189: the header still names the number; the LINE RANGE is no longer pinned here, because
# the boundary changed deliberately (`## FIRST ACTION` / `## READ FIRST` are block content now,
# so a block written with those dividers is served whole instead of as its first 4 lines).
# What the range must do is reach the block's REAL end -- asserted STRUCTURALLY at 1a below
# (it must stop at `## Later section`, which is the next block's neighbour), never by a
# recorded line number that is anchored to this fixture's current byte layout.
contains "$O" "== $STATE/main/HANDOFF.md [newest RESUME HERE #2 block, lines " 'the newest block header names the number and lines'
contains "$O" 'NEW-BLOCK-FIRST-ACTION' 'the newest block is printed'
contains "$O" 'BODY-LINE-TWO' 'the whole newest block is printed'
contains "$O" 'UPDATE-INSIDE-BLOCK' 'an update line inside the block stays in the block'
not_contains "$O" 'OLD-BLOCK-MARKER' 'an older block is not printed'

# --- 1a. CTL-189: a block's END is the next RESUME heading or the next LEVEL-1 heading ------------
# The defect: `resume_block` ended the block at ANY `^## ` line. `FIRST ACTION:` and `READ FIRST:`
# are the two labels a handover MUST carry (the controller-handover skill), and a controller that
# writes them as section headings -- `## FIRST ACTION` -- had its own 4,308 B block on this estate
# served as 295 B, with NO warning, because the heading that INTRODUCES the first action was read
# as the block's end. These arms FAIL against the old `^## ` predicate:
#   (a) a level-2 divider inside a block is CONTENT: everything after it must be served;
#   (b) the next `## RESUME HERE #N` still ends it (no bleed from a following block);
#   (c) the next LEVEL-1 `# ` still ends it -- `ciu`'s block is closed by the `ctl compact`
#       archive marker line, and a level-2-only terminator would swallow that marker.
CTL189=$ROOT/state-ctl189
mkdir -p "$CTL189/main"
cat > "$CTL189/main/HANDOFF.md" <<'MD'
## RESUME HERE #1 (CTL-189 fixture)
## FIRST ACTION -- the divider style the defect truncated
DO-THE-THING-CTL189
## READ FIRST, in order
READ-FIRST-CTL189-ONE
## IN FLIGHT AT THIS BOUNDARY
IN-FLIGHT-CTL189
## RESUME HERE #0 (an OLDER block that must NOT bleed upward)
OLDER-BLOCK-CTL189-MARKER
MD
env RESUME_READ_STATE="$CTL189" RESUME_READ_REPO="$ROOT/repo" bash "$SCRIPT" main > "$ROOT/ctl189.out" 2>&1 \
  || fail 'the CTL-189 fixture exited non-zero'
contains "$ROOT/ctl189.out" 'DO-THE-THING-CTL189' 'CTL-189 (a): the FIRST ACTION body after a ## divider is served'
contains "$ROOT/ctl189.out" 'READ-FIRST-CTL189-ONE' 'CTL-189 (a): a ## READ FIRST list is served as block content'
contains "$ROOT/ctl189.out" 'IN-FLIGHT-CTL189' 'CTL-189 (a): a later ## section of the SAME block is served'
not_contains "$ROOT/ctl189.out" 'OLDER-BLOCK-CTL189-MARKER' 'CTL-189 (b): the next RESUME heading still ends the block'

# CTL-189 (c): a LEVEL-1 `# ` heading ends the block. Without this arm a level-2-only fix passes
# (a) and (b) and still swallows the archive-marker line that legitimately closes `ciu`'s block.
CTL189B=$ROOT/state-ctl189b
mkdir -p "$CTL189B/debian-rollback"
# A role is REAL only while its STATE.md is readable -- the reader refuses a typo'd name exactly
# this way, so the fixture states the role before it can be read.
printf 'STATE-DEB-ROLLBACK-MARKER\n' > "$CTL189B/debian-rollback/STATE.md"
cat > "$CTL189B/debian-rollback/HANDOFF.md" <<'MD'
## RESUME HERE #1 (CTL-189 level-1 arm)
RLB-BLOCK-BODY-CTL189
# Sections above this line were rotated to STATE-archive.md by ctl compact at 2026-01-01T00:00Z
RLB-AFTER-MARKER-CTL189
MD
env RESUME_READ_STATE="$CTL189B" RESUME_READ_REPO="$ROOT/repo" bash "$SCRIPT" debian-rollback > "$ROOT/ctl189b.out" 2>&1 \
  || fail 'the CTL-189 level-1 fixture exited non-zero'
contains "$ROOT/ctl189b.out" 'RLB-BLOCK-BODY-CTL189' 'CTL-189 (c): the block body before a # marker is served'
not_contains "$ROOT/ctl189b.out" 'RLB-AFTER-MARKER-CTL189' 'CTL-189 (c): a LEVEL-1 # heading ends the block'

# --- 1b. CTL-186: `main` READS ITS OWN PRIME, and the shared one is the FALLBACK --------------------
# CTL-167 gave every PROJECT role "a role's own PRIME.md WINS"; `read_main` went straight at the
# programme directory and never looked beside main's STATE, so `main/PRIME.md` could not take effect
# (measured: both files present -> the shared file served, the own file served 0 times). Both arms
# are asserted here on purpose: a fix that merely PREFERS the own file, without keeping the shared
# fallback, would break a `main` that has not been primed yet -- and a fix that hardcodes the own
# path would pass the first arm alone.
mkdir -p "$STATE/main"
printf 'PRIME-MAIN-OWN-MARKER\n' > "$STATE/main/PRIME.md"
rr main
[[ $RC == 0 ]] || fail "main exited $RC after the own prime was written"
contains "$O" "== $STATE/main/PRIME.md [PRIME] (" 'CTL-186: main reads its OWN PRIME.md'
contains "$O" 'PRIME-MAIN-OWN-MARKER' 'CTL-186: main own prime text is printed'
# The negative half MUST fail against the buggy form: `contains` is `grep -qF` (LITERAL), so
# asserting the absence of the marker's TEXT (`PRIME-MAIN-MARKER`) is what fails if the reader
# serves the shared file. (This line first said 'PRIME-MAIN-MARKER\n', which no substring grep can
# ever match -- a witness green on the bug, the CTL-183 lesson again.)
not_contains "$O" 'PRIME-MAIN-MARKER' 'CTL-186: the shared prime is not what main reads when its own exists'
# ... and the RETIREMENT arm: with the own file gone there is NO programme fallback any more.
# This arm used to assert the OPPOSITE (that the shared programme prime is served again) and it
# is INVERTED DELIBERATELY: `PROGRAM-2026-11-24/` is retired (operator 2026-12-24: "retired only
# after every reader has a verified alternative"), because keeping it as a LIVE read target is
# what told a role its rules lived in a single-controller-era file. A role with no prime is now
# told WHERE one would live -- and how to make one -- instead of being handed a retired one.
rm -f "$STATE/main/PRIME.md"
rr main
[[ $RC == 0 ]] || fail "main exited $RC after the own prime was removed"
contains "$O" "== $STATE/main/PRIME.md [PRIME] MISSING ==" 'a missing prime is reported at the path where one belongs'
# A witness with a POSITIVE CONTROL (the CTL-183 lesson: a marker no substring grep can match is
# green on the bug). `$PROG/PRIME-main-controller.md` exists and carries PRIME-MAIN-MARKER in this
# fixture, so "it is not served" is a real assertion about a real file.
not_contains "$O" 'PRIME-MAIN-MARKER' 'PROGRAM-2026-11-24 is retired: its prime is never served, even with no alternative'

# --- 1c. CTL-187: an EXPORTED session dir that is not MAIN's must never supply main's rules -------
# CTL-186 first took `session_dir main` on trust, and that function returns CTL_SESSION_DIR
# UNCONDITIONALLY (before the index) while the pi launchers export it on EVERY pane. REPRODUCED: a
# `rollback`-shaped session dir's PRIME.md was served as main's rules. A directory belongs to main
# only when `sessions/index.tsv` says so, and this arm is the one that fails without that rule.
mkdir -p "$STATE/sessions/foreign"
printf 'FOREIGN-ROLE-PRIME\n' > "$STATE/sessions/foreign/PRIME.md"
printf 'PRIME-MAIN-OWN-2\n' > "$STATE/main/PRIME.md"
CTL_SESSION_DIR="$STATE/sessions/foreign" rr main
contains "$O" 'PRIME-MAIN-OWN-2' 'CTL-187: a foreign exported session dir does not shadow main own prime'
not_contains "$O" 'FOREIGN-ROLE-PRIME' 'CTL-187: another role PRIME is never served as main rules'
# ... and the PARITY arm (CTL-188): a session dir does NOT own the prime even when the INDEX
# registers it for main. That is what `read_topic` does for twelve roles -- `<state>/<topic>/PRIME.md`
# then `$state/$PROGRAM/PRIME-<topic>.md`, never a session dir -- so matching it for main is the
# fix, not a regression. (An earlier version of this file asserted the OPPOSITE; the measurement
# overturned it, and a test that pins a wrong rule is worse than none.)
printf 'main\tforeign\n' > "$STATE/sessions/index.tsv"
printf 'REGISTERED-MAIN-PRIME\n' > "$STATE/sessions/foreign/PRIME.md"
CTL_SESSION_DIR='' rr main
contains "$O" 'PRIME-MAIN-OWN-2' 'CTL-188: a registered session dir does NOT own main prime (project-role parity)'
not_contains "$O" 'REGISTERED-MAIN-PRIME' 'CTL-188: the registered session prime is not served as main rules'
rm -f "$STATE/sessions/index.tsv"
# Leave no fixture behind: a later section pins main's PRIME header by SIZE, and an own prime that
# this block created would change the file it measures (measured: it failed the cap assertion).
rm -rf -- "$STATE/sessions/foreign"
rm -f "$STATE/main/PRIME.md"
not_contains "$O" 'LATER-SECTION-MARKER' 'the block stops at the next ## section'
contains "$O" "[update lines (#2 ...)]" 'the update lines have their own header'
contains "$O" 'UPDATE-AFTER-BLOCK' 'an update line after the block is printed'
contains "$O" 'UPDATE-BEFORE-BLOCK' 'an update line before the block is printed'
not_contains "$O" 'OLD-UPDATE-MARKER' 'an update line of another number is not printed'
not_contains "$O" 'NOT-MINE-NUMBER-TWENTY' '(#20 is not (#2'
not_contains "$O" 'OTHER-NUMBER-UPDATE' '(#3 is not (#2'
[[ $(grep -c 'UPDATE-INSIDE-BLOCK' "$O") == 1 ]] || fail 'an update line inside the block was printed twice'
# CTL-190: `PROGRAM.md` IS NO LONGER SERVED TO ANY ROLE -- none of its slices. The fixture above still
# CONTAINS a real `## 1-3.` block and a 60-line `## 8.` tail, so these assertions fail the moment a
# program slice comes back: the absence is witnessed against a file that would satisfy it, not against
# a tree that has nothing to print. (The markers were renamed PROGRAM-* so a future fixture cannot
# satisfy this accidentally.) MEASURED before this change: main printed the section 8 tail and a
# topic printed BOTH the `## 1-3.` headings and the tail.
not_contains "$O" 'PROGRAM-S8-LINE-60' 'CTL-190: the section 8 tail is not served (it was)'
not_contains "$O" 'PROGRAM-S8-LINE-21' 'CTL-190: no section 8 tail at all, not a partial one'
not_contains "$O" 'PROGRAM-NINE-MARKER' 'CTL-190: section 8 does not run past its heading'
not_contains "$O" 'section 8' 'CTL-190: no section 8 slice header is printed'
not_contains "$O" 'section 1-3 headings' 'CTL-190: no section 1-3 headings slice header is printed'
contains "$O" 'B-BODY' 'operator-decisions: the 3rd section from the end'
contains "$O" 'D-BODY' 'operator-decisions: the last section'
not_contains "$O" 'A-BODY' 'operator-decisions: only the last 3 sections'
contains "$O" '[git log --oneline -8 origin/main]' 'the git slice has its header'
contains "$O" 'commit-subject-10' 'git log: the newest commit'
contains "$O" 'commit-subject-3' 'git log: the 8th commit'
not_contains "$O" 'commit-subject-2' 'git log: only 8 commits'
python3 - "$O" <<'PY' || fail 'the worktree count slice is not 2'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
assert re.search(r"\[worktree count \(git worktree list\)\] \(\d+ B, cap 16 B\) ==\n2\n", text), text[-300:]
PY
not_contains "$O" 'STATE-PLATFORM-MARKER' 'main does not print a sub-controller state'
# every header has the documented shape
# every header the reader prints, including the plan slice's `none`/`unreadable`/`unavailable`
# kinds, has the shape its own header comment documents (a slice word instead of the size when
# nothing could be printed).
bad=$(grep '^== ' "$O" | grep -vE '^== .+ \[.+\] (\([0-9]+ B, cap [0-9]+ B\)|MISSING|SKIPPED.*|none|unreadable|unavailable) ==$' || true)
[[ -z $bad ]] || fail "a header does not match the documented shape: $bad"
[[ -s $ROOT/err ]] && fail "main wrote to stderr: $(cat "$ROOT/err")"

# --- 2. topic roles --------------------------------------------------------------------------------
# CTL-219: the STATE slice takes the SAME ownership-gated predicate as the HANDOVER slice
# (read_topic's `base`). MEASURED 2026-12-25 on live `cmru`: `read_topic` used export-blind
# `session_dir` for the STATE base, so a pi pane exporting an UNREGISTERED dir died to the role dir
# instead of the registered row -- the SAME role served 144,558 B on a pi pane and 7,836 B on a
# claude pane. Own fixtures only; cleared before section 2's assertions.
mkdir -p "$STATE/sessions/core-reg" "$STATE/sessions/rogue"
printf '## reg\nREGISTERED-CORE-STATE\n' > "$STATE/sessions/core-reg/STATE.md"
printf '## rogue\nROGUE-EXPORT-STATE\n' > "$STATE/sessions/rogue/STATE.md"
printf 'core\tcore-reg\n' > "$STATE/sessions/index.tsv"
# (a) no export: the registered row is served.
rr core
contains "$O" 'REGISTERED-CORE-STATE' 'CTL-219: a role with a registered STATE row is served it'
# (b) an UNREGISTERED export carrying its own STATE.md is REFUSED (the CTL-219 defect).
CTL_SESSION_DIR="$STATE/sessions/rogue" rr core
contains "$O" 'REGISTERED-CORE-STATE' 'CTL-219: an unregistered export does not shadow the registered row'
not_contains "$O" 'ROGUE-EXPORT-STATE' 'CTL-219: an unregistered export STATE is never served (ownership by registration)'
# (c) a REGISTERED export IS served (the gate admits the role's own row, not just the index).
CTL_SESSION_DIR="$STATE/sessions/core-reg" rr core
contains "$O" 'REGISTERED-CORE-STATE' 'CTL-219: a REGISTERED export is served (its own row is admitted)'
rm -rf -- "$STATE/sessions/core-reg" "$STATE/sessions/rogue"
rm -f "$STATE/sessions/index.tsv"

rr platform
[[ $RC == 0 ]] || fail "platform exited $RC"
contains "$O" 'STATE-PLATFORM-MARKER' 'platform: STATE.md'
contains "$O" 'PLAT-NEW-BLOCK' 'platform: the newest RESUME block of its HANDOFF.md'
not_contains "$O" 'PLAT-OLD-BLOCK' 'platform: an older RESUME block is not printed'
contains "$O" 'PLAT-UPDATE-LINE' 'platform: its update lines'
contains "$O" 'SUCCESSOR-PLATFORM-MARKER' 'platform: a successor handover newer than STATE.md is printed'
contains "$O" 'PRIME-PLATFORM-MARKER' 'platform: PRIME-platform.md'
# CTL-190: a TOPIC prints no PROGRAM slice either. These are the same fixture lines the old
# assertions REQUIRED (`## 1. Binding`, `## 3. Topics`, the S8 tail), now asserted ABSENT -- so this
# arm fails if either slice returns, and it cannot pass on a tree that simply lacks a PROGRAM.md.
not_contains "$O" '## 1. Binding' 'CTL-190: platform: no PROGRAM section 1 heading'
not_contains "$O" '## 3. Topics' 'CTL-190: platform: no PROGRAM section 3 heading'
not_contains "$O" 'ONE-BODY' 'platform: never a section BODY (it was headings-only; now neither)'
not_contains "$O" 'PROGRAM-S8-LINE-60' 'CTL-190: platform: no section 8 tail'
not_contains "$O" 'PROGRAM-S8-LINE-20' 'CTL-190: platform: not even a truncated section 8 tail'
not_contains "$O" 'PRIME-MAIN-MARKER' 'platform does not print the main PRIME'
not_contains "$O" 'D-BODY' 'platform does not print operator-decisions.md'
rr core
contains "$O" 'STATE-CORE-MARKER' 'core: STATE.md'
contains "$O" 'CORE-HANDOFF-MARKER' 'core: a HANDOFF.md with a RESUME block is printed (the file decides, not a list)'
not_contains "$O" 'SUCCESSOR-CORE-MARKER' 'core: a successor older than STATE.md is not printed'
contains "$O" 'vbpub-core-successor.md [successor handover] SKIPPED (not newer than STATE.md)' 'core: the skipped successor says so'
contains "$O" 'PRIME-CORE-MARKER' 'core: PRIME-core.md'
# AGC-34 REVERSED this contract. A role now exists ONLY while its STATE.md is readable
# (`project_role`), so a name with no files is a TYPO, not a role with empty slices: it
# must REFUSE and name the file to create. The old assertions here required exit 0 plus
# a MISSING header for every slice -- i.e. they required the literal-list behaviour the
# backlog entry calls the maintenance defect. Inverted, not deleted, so the retired
# contract cannot come back silently.
rr assay
[[ $RC == 2 ]] || fail "assay with no files exited $RC (a role with no STATE.md must refuse)"
contains "$ROOT/err" "'assay' is not a readable role. To START one, write .controller-state/assay/STATE.md" \
  'a role with no STATE.md refuses and names the file that would register it'
contains "$ROOT/err" 'A new controller needs no repo edit and no list entry' \
  'the refusal says a new role needs no list entry (the whole point of AGC-34)'
[[ ! -s $ROOT/out ]] || fail 'a refused role wrote output'
# The SAME name works once its STATE.md exists: the predicate is on disk, not on a list.
mkdir -p "$STATE/assay"
printf 'STATE-ASSAY-MARKER\n' > "$STATE/assay/STATE.md"
rr assay
[[ $RC == 0 ]] || fail "assay with a STATE.md exited $RC"
contains "$O" 'STATE-ASSAY-MARKER' 'assay: a role works as soon as its STATE.md exists'
contains "$O" "$STATE/assay/HANDOFF.md [newest RESUME HERE block] MISSING ==" \
  'a registered role still names its MISSING handoff rather than dying'
# CTL-190 retired the section 8 tail that used to witness this arm, so the witness moves to the
# slice that now comes LAST in a topic read: the PRIME. A role whose handover is missing still reads
# through to its final slice. PROGRAM RETIREMENT (2026-12-24) MOVED that path: there is no shared
# fallback any more, so the MISSING header now names the role's OWN prime -- the place where one
# would live -- instead of a retired programme directory. (The marker must be one ASSAY actually
# prints; reusing a platform fixture marker here is exactly how an assertion passes vacuously.)
contains "$O" "$STATE/assay/PRIME.md [PRIME] MISSING ==" 'a registered role still reads the rest after missing files'
rm -rf "$STATE/assay"
# A successor with no STATE.md at all is NOT a role either: the successor file cannot
# conjure a controller that has no state.
printf 'SUCCESSOR-EDGE-MARKER\n' > "$STATE/handovers/vbpub-edge-successor.md"
rr edge
[[ $RC == 2 ]] || fail "edge with only a successor file exited $RC (a successor cannot register a role)"
contains "$ROOT/err" "'edge' is not a readable role" 'a successor file alone does not make a role real'
rm -f -- "$STATE/handovers/vbpub-edge-successor.md"

# --- 2b. a PROJECT sub-controller role (CTL-105) -----------------------------------------------
# Derived, not enumerated: the role names a state directory with a STATE.md, and a
# managed pane's PI_CTL_NAME (vbpub-<project>) supplies the suffix. A project keeps
# its PRIME beside its own STATE.md instead of copying it into the programme dir.
mkdir -p "$STATE/agctl"
printf 'STATE-PROJECT-MARKER\n' > "$STATE/agctl/STATE.md"
printf 'PRIME-PROJECT-MARKER\n' > "$STATE/agctl/PRIME.md"
# (a) PI_CTL_NAME derives the role
rr vbpub-agctl PI_CTL_NAME=vbpub-agctl
[[ $RC == 0 ]] || fail "project role vbpub-agctl exited $RC, not 0"
contains "$O" 'STATE-PROJECT-MARKER' 'project role: its STATE.md is printed'
contains "$O" 'PRIME-PROJECT-MARKER' 'project role: a PRIME beside the STATE.md is printed'
contains "$O" 'PRIME-PROJECT-MARKER' 'project role: the rest of the read still happens'
# (b) the bare directory name works without PI_CTL_NAME
rr agctl
[[ $RC == 0 ]] || fail "project role agctl (no PI_CTL_NAME) exited $RC, not 0"
contains "$O" 'STATE-PROJECT-MARKER' 'project role: the directory name resolves without PI_CTL_NAME'
# (c) a role naming a directory with NO STATE.md is still refused: the derivation
#     requires real state, so it cannot turn a typo into a silent empty read
mkdir -p "$STATE/nostate"
rr nostate
[[ $RC == 2 ]] || fail "a directory without STATE.md exited $RC, not 2"
contains "$ROOT/err" 'usage:' 'a directory without STATE.md prints the usage'
# (c2) AND IT SAYS HOW TO FIX ITSELF. Measured 2026-12-15: the operator made the
#      directory for a new project, ran the read, and got only the usage line -- so
#      the one piece still missing (the STATE.md) was not stated anywhere he looked.
#      A refusal that names no remedy sends the reader back to the recipe that failed.
contains "$ROOT/err" 'write .controller-state/nostate/STATE.md' \
  'a refused role NAMES the file to create, not just that it is unreadable'
contains "$ROOT/err" 'makes the role real' \
  'and says WHY that file is the prerequisite, so it is not mistaken for boilerplate'
# (c3) AGC-36: `CTX_TOPIC` is the HARNESS-NEUTRAL carrier and must work where PI_CTL_NAME does.
#      Measured before the fix: a Claude pane launched as `--name vbpub-wp-aio` exports CTX_TOPIC
#      (claude-window.sh) and NO PI_CTL_NAME, and the read exited 2 telling the controller to
#      create a directory that will never exist. The hook already read CTX_TOPIC FIRST
#      (ctx-hooks.py resolve_plan_role); only this script was pi-only.
rr vbpub-agctl CTX_TOPIC=vbpub-agctl
[[ $RC == 0 ]] || fail "a CTX_TOPIC-derived project role exited $RC, not 0"
contains "$O" 'STATE-PROJECT-MARKER' 'AGC-36: CTX_TOPIC derives the role exactly as PI_CTL_NAME did'
# NEGATIVE half: the alias must stay READ, not be replaced. A pi pane still carries PI_CTL_NAME,
# and a fix that only taught CTX_TOPIC would silently break every pi pane in the estate.
rr vbpub-agctl PI_CTL_NAME=vbpub-agctl
[[ $RC == 0 ]] || fail "the PI_CTL_NAME alias no longer resolves after the CTX_TOPIC fix"
contains "$O" 'STATE-PROJECT-MARKER' 'AGC-36: PI_CTL_NAME remains a working alias'
# And the removed legacy carrier CTX_ROLE has NO effect (topic-only rename, 2026-12-28): with only
# CTX_ROLE set and no other carrier the derivation finds no topic and refuses like an unknown role.
rr vbpub-agctl CTX_ROLE=vbpub-agctl
[[ $RC == 2 ]] || fail "a legacy CTX_ROLE carrier still resolved (exit $RC, expected 2)"
# And a CTX_TOPIC naming a directory with no STATE.md is refused, so the new carrier is
# subject to the SAME guard as the old one and cannot become a fail-open path.
rr vbpub-nostate CTX_TOPIC=vbpub-nostate
[[ $RC == 2 ]] || fail "CTX_TOPIC deriving a directory without STATE.md exited $RC, not 2"
# (d) PI_CTL_NAME that does not match the requested role is not consulted
rr other PI_CTL_NAME=vbpub-agctl
[[ $RC == 2 ]] || fail "a mismatched PI_CTL_NAME exited $RC, not 2"
# (e) THE guard: PI_CTL_NAME matching, but the derived directory has no STATE.md.
#     Without this the suffix alone would satisfy the derivation and a managed pane
#     naming a project with no state would get a silent EMPTY read (exit 0) instead
#     of a refusal -- the fail-open shape this estate treats as a hazard.
rr vbpub-nostate PI_CTL_NAME=vbpub-nostate
[[ $RC == 2 ]] || fail "PI_CTL_NAME deriving a directory without STATE.md exited $RC, not 2"
contains "$ROOT/err" 'usage:' 'a derived role without STATE.md prints the usage'
# An empty vbpub- suffix must not resolve the state root itself as a project role.
printf 'STATE-ROOT-MARKER\n' > "$STATE/STATE.md"
rr vbpub- PI_CTL_NAME=vbpub-
[[ $RC == 2 ]] || fail "an empty PI_CTL_NAME suffix exited $RC, not 2"
contains "$ROOT/err" 'usage:' 'an empty alias suffix is refused'
contains "$ROOT/err" 'write .controller-state/vbpub-/STATE.md' 'the empty alias diagnostic names its suggested STATE.md path'
rm -- "$STATE/STATE.md"
# -r alone accepts directories, and -f follows symlinks. Registration requires a readable
# regular file itself, not a directory or a link whose target may be outside the state tree.
mkdir -p "$STATE/not-a-file/STATE.md"
rr not-a-file
[[ $RC == 2 ]] || fail "a directory named STATE.md exited $RC, not 2"
[[ ! -s $ROOT/out ]] || fail 'a directory named STATE.md emitted an empty role read'
contains "$ROOT/err" 'write .controller-state/not-a-file/STATE.md' 'the directory refusal names the suggested STATE.md path'
mkdir -p "$STATE/outside-link"
printf 'STATE-OUTSIDE-MARKER\n' > "$ROOT/outside-state.md"
ln -s "$ROOT/outside-state.md" "$STATE/outside-link/STATE.md"
rr outside-link
[[ $RC == 2 ]] || fail "a symlink STATE.md pointing outside the state tree exited $RC, not 2"
[[ ! -s $ROOT/out ]] || fail 'a symlink STATE.md was read as a role'
contains "$ROOT/err" 'write .controller-state/outside-link/STATE.md' 'the STATE.md symlink refusal names the suggested path'
# A symlinked role directory must not make its outside regular STATE.md a registered role.
mkdir -p "$ROOT/outside-role"
printf 'STATE-OUTSIDE-DIRECTORY-MARKER\n' > "$ROOT/outside-role/STATE.md"
ln -s "$ROOT/outside-role" "$STATE/linked-role"
rr linked-role
[[ $RC == 2 ]] || fail "a symlinked role directory exited $RC, not 2"
[[ ! -s $ROOT/out ]] || fail 'a symlinked role directory was read as a role'
contains "$ROOT/err" 'write .controller-state/linked-role/STATE.md' 'the symlinked directory refusal names the suggested STATE.md path'
not_contains "$ROOT/err" '|linked-role|' 'a symlinked role directory is not advertised'
rr vbpub-linked-role PI_CTL_NAME=vbpub-linked-role
[[ $RC == 2 ]] || fail "a managed alias to a symlinked role directory exited $RC, not 2"
[[ ! -s $ROOT/out ]] || fail 'a managed alias read a symlinked role directory'
mkdir -p "$STATE/nostate"
rm -rf -- "$STATE/agctl" "$STATE/nostate" "$STATE/not-a-file" "$STATE/outside-link" "$STATE/linked-role"
rm -rf -- "$ROOT/outside-state.md" "$ROOT/outside-role"

# --- 2d. the PLAN slice (AGC-43): a role reads ITS OWN plan, never main's ----------------------
# The defect this section witnesses: NO read printed a plan file at all (a write-only anchor), and
# the plan path had no derivation -- so a project controller following the handover skill's bare
# `plan.yaml` wrote MAIN's plan. The hostile fixture is the exact failure a peer controller hit:
# the main plan carries a marker that must never appear in a project role's read.
mkdir -p "$STATE/planrole"
printf 'STATE-PLANROLE-MARKER\n' > "$STATE/planrole/STATE.md"
printf 'updated: 2026-12-16\nrole: planrole\nPLAN-ROLE-ONLY\n' > "$STATE/planrole/plan.yaml"
printf 'updated: 2026-12-16\nrole: main\nPLAN-HOSTILE-MAIN\n' > "$ROOT/plan.yaml"
mkdir -p "$STATE/main"
printf 'updated: 2026-12-16\nrole: main\nPLAN-MAIN-OWN\n' > "$STATE/main/plan.yaml"
rr planrole
[[ $RC == 0 ]] || fail "the planrole read exited $RC, not 0"
contains "$O" "$STATE/planrole/plan.yaml [PLAN (the plan this role owns)]" \
  'a project role: the plan slice names the DERIVED project path (<state>/<role>/plan.yaml)'
contains "$O" 'PLAN-ROLE-ONLY' 'a project role reads its OWN plan'
not_contains "$O" 'PLAN-MAIN-OWN' "a project role never reads main's plan.yaml (the AGC-43 incident)"
not_contains "$O" 'PLAN-HOSTILE-MAIN' "a project role never reads the out-of-tree root plan.yaml"
rr main
[[ $RC == 0 ]] || fail "the main read exited $RC, not 0"
contains "$O" "$STATE/main/plan.yaml [PLAN (the plan this role owns)]" \
  "main reads its own plan, beside its own STATE.md (<state>/main/plan.yaml) -- it is a role like any other"
contains "$O" 'PLAN-MAIN-OWN' 'main reads the plan it owns'
not_contains "$O" 'PLAN-ROLE-ONLY' "main does not print a project role's plan"
# ABSENT is a NAMED line, not silence, and the rest of the read still happens (the plan is
# git-ignored state: a role that has not written one yet is normal).
rm -- "$STATE/planrole/plan.yaml"
rr planrole
[[ $RC == 0 ]] || fail "a role with no plan file exited $RC (an absent plan must not fail the read)"
contains "$O" "plan: none at $STATE/planrole/plan.yaml" 'an absent plan is named, with its path'
contains "$O" 'STATE-PLANROLE-MARKER' 'the rest of the read still happens when the plan is absent'
contains "$O" 'STATE-PLANROLE-MARKER' 'the rest of the read still happens when the plan is absent'
not_contains "$O" 'PLAN-HOSTILE-MAIN' "an absent plan never falls back to main's plan"
# A file that EXISTS but cannot be read is neither "none" nor a silent empty slice. Skipped for
# uid 0, where chmod 000 is still readable and the fixture would prove nothing.
printf 'updated: 2026-12-16\nrole: planrole\nPLAN-UNREADABLE\n' > "$STATE/planrole/plan.yaml"
if [[ $(id -u) != 0 ]]; then
  chmod 000 "$STATE/planrole/plan.yaml"
  rr planrole
  [[ $RC == 0 ]] || fail "an unreadable plan file exited $RC, not 0"
  contains "$O" "plan: unreadable at $STATE/planrole/plan.yaml" 'an unreadable plan says it is unreadable'
  not_contains "$O" 'PLAN-UNREADABLE' 'an unreadable plan file is not printed as text'
  chmod 644 "$STATE/planrole/plan.yaml"
fi
# The DERIVATION lives in the hook; a reader that cannot run it says so by name instead of
# inventing a path (a guessed `plan.yaml` is how a role reads main's plan).
mkdir -p "$ROOT/flat"
cp -- "$SCRIPT" "$ROOT/flat/resume-read.sh"
cp -- "$CONTROLLER_DIR/lib.sh" "$CONTROLLER_DIR/.env.controller" "$ROOT/flat/"
# The flat tree has no agctl/src beside it; the toml source reads it through AGCTL_SRC.
env RESUME_READ_STATE="$STATE" RESUME_READ_REPO="$ROOT/repo" AGCTL_SRC="$CONTROLLER_DIR/../../agctl/src" bash "$ROOT/flat/resume-read.sh" main \
  > "$O" 2> "$ROOT/err" || fail 'a read whose plan derivation cannot run did not exit 0'
contains "$O" 'plan: unavailable for role main' 'a read that cannot derive the plan path says so'
not_contains "$O" '[PLAN (the plan this role owns)]' 'it prints no plan slice it could not locate'
rm -rf -- "$ROOT/flat"
rm -rf -- "$STATE/planrole" "$ROOT/plan.yaml"

# --- 2e. the ONE derivation, cross-checked between the two languages ------------------------------
# resume-read.sh (bash) and ctx-hooks.py (python) must name the SAME file: the reader prints the
# plan the forced-yield allow-list lets this role write. This is the cross-language witness: for
# every role shape (main, a project role, and a role derived from PI_CTL_NAME) the hook's
# `plan-path` output must be the path the reader's header names.
planpath() { # planpath [role] [VAR=val ...]: the hook's derived path on stdout
  local role=${1-}
  shift
  env "$@" python3 "$CONTROLLER_DIR/hooks/ctx-hooks.py" plan-path "$role" --state-dir "$STATE" </dev/null
}
[[ $(planpath main) == "$STATE/main/plan.yaml" ]] \
  || fail "the hook derives main's plan somewhere other than <state>/main/plan.yaml (it is a role like every other): $(planpath main)"
mkdir -p "$STATE/xcheck"
printf 'STATE-XCHECK-MARKER\n' > "$STATE/xcheck/STATE.md"
printf 'XCHECK-PLAN\n' > "$STATE/xcheck/plan.yaml"
[[ $(planpath xcheck) == "$STATE/xcheck/plan.yaml" ]] \
  || fail "the hook does not derive a project role's plan beside its STATE.md: $(planpath xcheck)"
[[ $(planpath '' CTX_TOPIC=xcheck) == "$STATE/xcheck/plan.yaml" ]] \
  || fail 'CTX_TOPIC does not reach the derivation'
# The removed legacy carrier CTX_ROLE must NOT reach the derivation any more.
nopath=$(planpath '' CTX_ROLE=xcheck 2>&1) && fail "a legacy CTX_ROLE still produced a plan path: $nopath"
[[ $(planpath '' PI_CTL_NAME=vbpub-xcheck) == "$STATE/xcheck/plan.yaml" ]] \
  || fail 'a managed pane PI_CTL_NAME alias does not reach the derivation'
# CTL-163 item 1 INVERTS this assertion, deliberately. It used to demand that a carrier-less
# session "falls back to main", which is the guess CTL-161 caught in production: an unconfigured
# pane silently became the main controller and was handed main's frozen handover as its own. The
# contract now is that no role is INVENTED -- the verb refuses and SAYS what is missing, so a caller
# learns the fact instead of receiving another role's path.
nopath=$(planpath 2>&1) && fail "a session with no role carrier still produced a plan path: $nopath"
case $nopath in
  *"no role carrier"*|*"no topic carrier"*) : ;;
  *) fail "the refusal does not name the missing role carrier: $nopath" ;;
esac
case $nopath in
  *plan.yaml*) fail "the refusal leaked a plan path for a role nobody named: $nopath" ;;
  *) : ;;
esac
# THE POSITIVE CONTROL: a role that IS named still resolves, so the refusal above is about the
# absent carrier and not about the derivation being broken.
[[ $(planpath main) == "$STATE/main/plan.yaml" ]] \
  || fail 'CTL-163(1) control: a NAMED role main must still resolve'
[[ $(planpath '' PI_CTL_NAME=vbpub-main-controller) == "$STATE/main/plan.yaml" ]] \
  || fail 'the main controller long name does not resolve to main'
rr xcheck
contains "$O" "$STATE/xcheck/plan.yaml [PLAN (the plan this role owns)]" \
  'the reader prints the path the hook derived (one derivation, two languages)'
rm -rf -- "$STATE/xcheck"

# --- 2c. a role created only by its STATE.md is immediately readable and advertised -------------
mkdir -p "$STATE/freshrole"
printf 'STATE-FRESHROLE-MARKER\n' > "$STATE/freshrole/STATE.md"
rr freshrole
[[ $RC == 0 ]] || fail "fresh role with only STATE.md exited $RC, not 0"
contains "$O" 'STATE-FRESHROLE-MARKER' 'a never-before-seen role is derived from its STATE.md alone'
rr unlisted-role
[[ $RC == 2 ]] || fail "unlisted role probe exited $RC, not 2"
usage_line=$(grep '^usage:' "$ROOT/err") || fail 'unknown-role refusal has no usage line'
advertised=${usage_line#*<}; advertised=${advertised%>}
[[ "|$advertised|" == *'|freshrole|'* ]] || fail 'usage omitted the newly created on-disk role'
IFS='|' read -r -a advertised_roles <<< "$advertised"
for advertised_role in "${advertised_roles[@]}"; do
  rr "$advertised_role"
  [[ $RC == 0 ]] || fail "usage advertised '$advertised_role', but the reader refused it (exit $RC)"
done
rm -- "$STATE/freshrole/STATE.md"
rr freshrole
[[ $RC == 2 ]] || fail "a role after deleting its STATE.md exited $RC, not 2"
contains "$ROOT/err" 'write .controller-state/freshrole/STATE.md' 'deleting STATE.md makes the role refuse with its remedy'
not_contains "$ROOT/err" '|freshrole|' 'a role without STATE.md is no longer advertised'
rmdir "$STATE/freshrole"

# --- 2c. a NEWEST-FIRST handover (the highest #N wins, not the last line) -------------------------
# platform appends (oldest first); a project trove may prepend. "#N is newest" is the
# block's own claim, so the read must follow the number, not the line order.
mkdir -p "$STATE/revorder"
printf 'STATE-REVORDER-MARKER\n' > "$STATE/revorder/STATE.md"
cat > "$STATE/revorder/HANDOFF.md" <<'MD'
## RESUME HERE #7 (newest, listed FIRST)
REV-NEWEST-BLOCK
(#7 12:00Z) REV-NEWEST-UPDATE
## RESUME HERE #6 (older, listed after)
REV-OLDER-BLOCK
MD
rr revorder PI_CTL_NAME=vbpub-revorder
[[ $RC == 0 ]] || fail "newest-first project role exited $RC, not 0"
contains "$O" 'newest RESUME HERE #7 block' 'a newest-first handover: the highest number is called newest'
contains "$O" 'REV-NEWEST-BLOCK' 'a newest-first handover: the NEWEST block is printed'
not_contains "$O" 'REV-OLDER-BLOCK' 'a newest-first handover: the older block is not printed'
rm -rf -- "$STATE/revorder"

# --- 3. missing everything --------------------------------------------------------------------------
EMPTY=$ROOT/empty-state
mkdir -p "$EMPTY"
env RESUME_READ_STATE="$EMPTY" RESUME_READ_REPO="$ROOT/repo" bash "$SCRIPT" main > "$O" 2> "$ROOT/err" \
  || fail 'main with no state files did not exit 0'
# CTL-190 removed `section 8 tail` from main's shape: it is no longer a slice, so it must print
# NEITHER a MISSING header NOR anything else. The absent-PROGRAM case is therefore not a MISSING
# line any more -- it is silence, which the arm below asserts separately.
for slice in 'PRIME' 'newest RESUME HERE block' "last 3 sections"; do
  grep -qE "\[$slice.*\] MISSING ==" "$O" || fail "main: no MISSING header for $slice"
done
not_contains "$O" 'section 8' 'CTL-190: main prints no section 8 slice, so none can be MISSING'
contains "$O" 'commit-subject-10' 'main: the git slice is still printed when the state files are missing'
# a handover file without any RESUME block is MISSING, not an error
mkdir -p "$EMPTY/main"; printf 'no block here\n' > "$EMPTY/main/HANDOFF.md"
env RESUME_READ_STATE="$EMPTY" RESUME_READ_REPO="$ROOT/repo" bash "$SCRIPT" main > "$O" 2> "$ROOT/err"
contains "$O" "no '## RESUME HERE #N' heading)] MISSING ==" 'a HANDOFF.md without a RESUME block says so'
# CTL-221: an `RESUME_HANDOFF_DIR` naming a dir with NO `HANDOFF.md` must FALL THROUGH to the role's
# own handover, not be served blindly as a MISSING header. claude (ctx-hooks.py:791), pi (core.mjs:
# 2076) and the writer (ctl-compact.handoff_base) all SKIP a non-file override; only the reader served
# it unconditionally. MEASURED: `RESUME_HANDOFF_DIR=/tmp/empty` + a role with a real HANDOFF served
# `/tmp/empty/HANDOFF.md` -> MISSING, while all three other consumers named the real file.
emptyover=$(mktemp -d)
rr core RESUME_HANDOFF_DIR="$emptyover"
contains "$O" "$STATE/core/HANDOFF.md" 'CTL-221: an override with no HANDOFF.md falls through to the role handover'
not_contains "$O" "$emptyover/HANDOFF.md" 'CTL-221: an override dir with no HANDOFF.md is not served as MISSING'
# ... and an override that DOES hold a HANDOFF.md is still served (the override is not disabled).
mkdir -p "$emptyover"; printf '## RESUME HERE #3\nOVERRIDE-HANDOVER-MARKER\n' > "$emptyover/HANDOFF.md"
rr core RESUME_HANDOFF_DIR="$emptyover"
contains "$O" 'OVERRIDE-HANDOVER-MARKER' 'CTL-221: an override holding a HANDOFF.md IS served'
rm -rf -- "$emptyover"

# --- 4. caps and the truncation marker --------------------------------------------------------------
{ printf 'HEADPART-'; printf 'x%.0s' $(seq 1 150); printf '_TAILPART\n'; } > "$STATE/main/PRIME.md"
size=$(wc -c < "$STATE/main/PRIME.md" | tr -d ' ')
rr main RESUME_READ_CAP_PRIME=50
contains "$O" "[PRIME] ($size B, cap 50 B) ==" 'the header carries the real size and the cap'
contains "$O" 'HEADPART' 'a head slice keeps its start'
not_contains "$O" 'TAILPART' 'a head slice is cut at the cap'
contains "$O" "[... TRUNCATED: $((size - 50)) B omitted after the first 50 B (cap)" 'the cut is marked visibly'

# --- 4b. AGC-71/D5: a truncated HEAD slice announces the loss at the TOP, too -------------------------
# The bottom marker alone is honest only to a reader who reaches it; a slice's first screen is what
# a skimming successor uses. Measured case: a 16,746 B plan.yaml under a 1,312 B cap showed ONLY the
# front matter (updated:/role:/main_head:), and everything operative began below a cut that looked
# like a complete document. So the notice is a HEADER line (it must not eat the cap), and it NAMES
# what is not shown instead of only counting bytes.
PLAN_CAP=200
{ printf 'PLAN-START-'; printf 'y%.0s' $(seq 1 $((PLAN_CAP - 11 - 16))); printf 'CAP-END-SENTINEL'; printf '\ngoal: OPERATIVE-BELOW-CUT\nBODY-SECRET-BELOW-CUT\n'; } > "$STATE/main/plan.yaml"
rr main RESUME_READ_CAP_PLAN=$PLAN_CAP
notice_line=$(grep -n -m1 -F "TRUNCATED: only the first $PLAN_CAP B" "$O" | cut -d: -f1)
content_line=$(grep -n -m1 -F 'PLAN-START-' "$O" | cut -d: -f1)
[[ -n $notice_line && -n $content_line ]] || fail 'the top truncation notice or the plan content is missing'
(( notice_line < content_line )) || fail 'the truncation notice did not appear above the first content byte'
contains "$O" 'the rest of this file is NOT shown' 'the top notice says WHAT is not shown, not only how many bytes'
contains "$O" 'omitted below: "goal: OPERATIVE-BELOW-CUT"' 'the top notice names an operative key that sits below the cut'
# The notice is a HEADER: the slice still delivers its FULL cap of CONTENT. The sentinel ends at the
# cap'th byte by construction, so it must print; the body after it must not.
contains "$O" 'CAP-END-SENTINEL' 'the top notice consumed the cap: the 200th content byte was lost'
not_contains "$O" 'BODY-SECRET-BELOW-CUT' 'content past the cap leaked below the cut'
contains "$O" 'B omitted after the first 200 B (cap)' 'the bottom marker stays for a reader who reaches it'
# A slice WITHIN its cap is byte-identical to today: header, then the whole text, NO notice.
rr main RESUME_READ_CAP_PLAN=100000 RESUME_READ_TOTAL=0
not_contains "$O" 'TRUNCATED' 'a slice within its cap grew a notice'
contains "$O" 'PLAN-START-' 'a within-cap slice keeps its start'
contains "$O" 'BODY-SECRET-BELOW-CUT' 'a within-cap slice is printed whole'

# The TAIL direction must stay witnessed after CTL-190 removed section 8 (the slice that used to
# carry it here). The update lines are the reader's remaining tail slice: a small cap must keep the
# NEWEST line and cut the oldest, which a head slice would do the other way round.
rr main RESUME_READ_CAP_BLOCK=40 RESUME_READ_CAP_UPDATES=40
contains "$O" 'UPDATE-AFTER-BLOCK' 'a tail slice keeps its newest end'
contains "$O" 'TRUNCATED: the first' 'the tail cut is marked visibly (naming the BYTES it dropped)'
rr main RESUME_READ_CAP_BLOCK=40 RESUME_READ_CAP_UPDATES=30
not_contains "$O" 'UPDATE-BEFORE-BLOCK' 'a tail slice drops the OLDEST lines, not the newest'
rr main RESUME_READ_CAP_BLOCK=40 RESUME_READ_CAP_UPDATES=30
contains "$O" "RESUME HERE #2 block" 'a capped block keeps its header'
contains "$O" 'TRUNCATED' 'a capped block is marked'
# --- BOTH WAYS (operator 2026-12-18): the handover block may be read FULLER on request ------------
# The declared cap keeps its value and stays in `fit_caps`; a SIBLING knob (`CAP_BLOCK_EXTRA`) is
# deliberately NOT in `fit_caps`, so it can never grow any role's default read. It is printed only
# when the caller also sets `RESUME_READ_BLOCK_EXTRA=1`. The fixture is truncated by SHRINKING the
# cap, not by growing the file: the existing fixture block then overflows for real, which is what
# makes this a witness rather than a skip. (The first attempt at this witness grew the fixture and
# broke the `lines 6-9` header assertion at :103 -- CTL-143.)
rr main RESUME_READ_CAP_BLOCK=40 RESUME_READ_CAP_UPDATES=30
cp -- "$O" "$ROOT/extra-off"
not_contains "$O" '[... EXTRA' 'the opt-in tail is printed WITHOUT the opt-in flag'
not_contains "$O" 'BODY-LINE-TWO' 'the capped block is cut exactly where the cap says'
# the knob ALONE is inert: setting it without the flag is byte-identical to the default read
rr main RESUME_READ_CAP_BLOCK=40 RESUME_READ_CAP_UPDATES=30 RESUME_READ_CAP_BLOCK_EXTRA=400
cmp -s "$O" "$ROOT/extra-off" || fail 'an EXTRA knob with no opt-in flag changed the default read'
# the opt-in prints the bytes the cap cut, and the DECLARED cap it was judged against still shows
rr main RESUME_READ_CAP_BLOCK=40 RESUME_READ_CAP_UPDATES=30 RESUME_READ_BLOCK_EXTRA=1 RESUME_READ_CAP_BLOCK_EXTRA=400
contains "$O" 'cap 40 B' 'the opt-in read still states the declared cap'
contains "$O" 'BODY-LINE-TWO' 'the opt-in prints the tail the cap cut'
contains "$O" '[... EXTRA ended: at most 400 B beyond the 40 B cap ...]' 'the opt-in states its own bound'
contains "$O" 'TRUNCATED' 'the opt-in keeps the truncation notice, so the cut is still visible'
not_contains "$O" 'LATER-SECTION-MARKER' 'the opt-in stops at the block, never at the file'
# the tail is BOUNDED by the sibling knob, not by whatever the file happens to hold
rr main RESUME_READ_CAP_BLOCK=40 RESUME_READ_CAP_UPDATES=30 RESUME_READ_BLOCK_EXTRA=1 RESUME_READ_CAP_BLOCK_EXTRA=30
contains "$O" '[... EXTRA (opt-in)' 'a small bound still prints the extra markers'
not_contains "$O" 'BODY-LINE-TWO' 'the extra tail is cut at the sibling knob, not at the file end'
# a slice that does NOT overflow gains no extra: the flag is eligible per-SLICE, and a condition on
# the slice LABEL would never fire (the label is text, not a kind -- measured defect)
rr main RESUME_READ_CAP_BLOCK=100000 RESUME_READ_BLOCK_EXTRA=1 RESUME_READ_CAP_BLOCK_EXTRA=400 RESUME_READ_TOTAL=0
not_contains "$O" '[... EXTRA' 'a within-cap block grows no opt-in tail'
rr main RESUME_READ_CAP_PRIME=100000
[[ $(grep -c 'TAILPART' "$O") == 1 ]] || fail 'a slice under its cap is not printed whole'
# The caps are CONFIGURATION, so a host sets them in controller.local.env instead
# of exporting them: this read loads the layered config (it used to read literals
# inline). Without the load the cap stayed 3000 and the slice was not cut at 50.
mkdir -p "$ROOT/host"
printf 'RESUME_READ_CAP_PRIME=50\n' > "$ROOT/host/controller.local.env"
# controller.local.env is the LEGACY host-file name: the host fixture runs the
# documented legacy rollback loader; the default toml source would refuse it.
rr main AGCTL_CONTROLLER_CONFIG_LEGACY=1 CONTROLLER_HOME="$ROOT/host"
contains "$O" "[PRIME] ($size B, cap 50 B) ==" 'a cap from controller.local.env is applied'
not_contains "$O" 'TAILPART' 'the host-configured cap cuts the slice'

# --- 5. programme directory override, exit 2, read-only ----------------------------------------------
# --- 4c. AGC-71/T1: the cap `ctl compact` reports is the cap this reader PRINTS ----------------------
# The receipt used to report the DECLARED cap (an 11,618 B STATE "within" 15,000 B) while this reader
# printed that same file at 13,125 B. ONE arithmetic, two callers; here they are held against one
# another on a role that HAS a DECISIONS.md (the scaling case), and on one that does not.
printf '## DEC-001 - a rule\nstatus: binding\n' > "$STATE/platform/DECISIONS.md"
rr platform
printed=$(grep -m1 -oE '\[STATE\] \([0-9]+ B, cap [0-9]+ B\)' "$O" | grep -oE 'cap [0-9]+ B' | grep -oE '[0-9]+')
expected=$(authority_cap state platform 1)
[[ -n $printed && $printed == "$expected" ]] \
  || fail "ctl compact's effective STATE cap ($expected) is not the cap the reader printed ($printed)"
# Without a DECISIONS.md the decision share is not spent and nothing scales: the fix is not "always
# print the smaller number".
rm -f "$STATE/platform/DECISIONS.md"
rr platform
printed=$(grep -m1 -oE '\[STATE\] \([0-9]+ B, cap [0-9]+ B\)' "$O" | grep -oE 'cap [0-9]+ B' | grep -oE '[0-9]+')
expected=$(authority_cap state platform 0)
state_declared=$(awk -F= '$1 == "RESUME_READ_CAP_STATE" { print $2; exit }' "$CONTROLLER_DIR/.env.controller")
# The committed default, not a literal: STATE and BLOCK are one budget (the plain topic shape sums
# to exactly the total so nothing scales), so raising BLOCK lowers STATE and a pinned number here
# would fail for a reason that is not the defect this check exists for.
[[ $printed == "$expected" && $printed == "$state_declared" ]] \
  || fail "an absent DECISIONS.md must not scale the STATE cap: printed=$printed expected=$expected declared=$state_declared"

# --- 5. no programme directory override any more; exit 2, read-only -----------------------------------
# INVERTED DELIBERATELY (2026-12-24): `RESUME_READ_PROGRAM` selected a directory whose PRIME-<role>.md
# was a live FALLBACK for every role. PROGRAM-2026-11-24 is retired, so the variable can no longer
# change what a role reads -- a caller that sets it must not get a different prime. The fixture keeps
# a PROGRAM-OTHER dir with its own marker as the POSITIVE CONTROL: if the reader still consulted it,
# 'OTHER-PRIME' would appear, so this assertion is not vacuous.
mkdir -p "$STATE/PROGRAM-OTHER"
printf 'OTHER-PRIME\n' > "$STATE/PROGRAM-OTHER/PRIME-main-controller.md"
printf 'PRIME-MAIN-MARKER\nrules of the main controller\n' > "$STATE/main/PRIME.md"
before=$(tree_sum)   # no fixture changes from here on: everything below must leave the trees as they are
rr main RESUME_READ_PROGRAM=PROGRAM-OTHER
not_contains "$O" 'OTHER-PRIME' 'PROGRAM-2026-11-24 is retired: RESUME_READ_PROGRAM no longer selects the prime a role reads'
contains "$O" 'PRIME-MAIN-MARKER' 'main still reads its OWN prime whatever programme directory is named'
for role in '' bogus Main platform/../core ../x 'platform core' 'core assay'; do
  env RESUME_READ_STATE="$STATE" RESUME_READ_REPO="$ROOT/repo" bash "$SCRIPT" ${role:+"$role"} > "$O" 2> "$ROOT/err"
  rc=$?
  [[ $rc == 2 ]] || fail "role '$role' exited $rc, not 2"
  [[ ! -s $O ]] || fail "role '$role' printed on stdout"
  contains "$ROOT/err" 'usage:' "role '$role' prints the usage"
done
[[ $(tree_sum) == "$before" ]] || fail 'resume-read.sh changed a file of the state or the repository'
! grep -qE '\b(curl|wget|ssh|nc|git +(fetch|pull|push))\b' "$SCRIPT" || fail 'resume-read.sh must stay offline'

# --- 6. the output budget (M3): the Bash tool persists anything above about 30,000 characters, so the
# default caps of every role must sum within RESUME_READ_TOTAL (28000 B) and a real read must stay
# under it. The numbers are read from the committed default set (`.env.controller`), which is the
# one place a default may live since the config sweep; a copy here would drift silently.
defaults() { # defaults <SLICE>...: the committed default of each cap
  local name
  for name in "$@"; do
    awk -F= -v n="RESUME_READ_$name" '$1 == n { print $2; exit }' "$CONTROLLER_DIR/.env.controller"
  done
}
caps_main="$(defaults CAP_PRIME CAP_PLAN CAP_BLOCK CAP_UPDATES CAP_DECISIONS CAP_GIT)"
# A topic's slices are the six below PLUS the DECISIONS slice when the file exists, so the
# widest shape has to count it: leaving it out let a cap that is printed on every read of a
# tree with DECISIONS.md (the common case) go unmeasured here.
caps_topic="$(defaults CAP_STATE CAP_PLAN CAP_BLOCK CAP_UPDATES CAP_SUCCESSOR CAP_PRIME CAP_DECISION_FILE)"
caps_plain="$(defaults CAP_STATE CAP_PLAN CAP_SUCCESSOR CAP_PRIME CAP_DECISION_FILE)"
TOTAL=$(defaults TOTAL)
CAP_STATE_WANTED=$(defaults CAP_STATE)
[[ $TOTAL =~ ^[0-9]+$ ]] || fail "RESUME_READ_TOTAL is not a number: $TOTAL"
(( TOTAL > 0 )) || fail "RESUME_READ_TOTAL is not positive: $TOTAL"
# The budget is the widest shape that prints WITHOUT scaling (the plain topic) plus the headers and
# truncation markers of a fully truncated read: one is ~150 B, measured 745 B over the 8 slices of
# the main read (2026-12-16), so 1,500 B is a safe allowance and TOTAL + that stays under the Bash
# tool's ~30,000-character inline limit. After CTL-190 the plain topic sums to 25,200 against a
# 28,000 total, i.e. it now sits 2,800 B UNDER the budget rather than exactly on it -- which is why
# nothing below may assume the shape is scaled.
(( TOTAL <= 28500 )) || fail "the output budget plus the ~1,500 B of headers/markers must stay under the 30,000-character inline limit: $TOTAL"
(( TOTAL >= 1500 )) || fail "the output budget must leave room for the headers: $TOTAL"
# (the three role shapes: main, the widest topic, and the plain topic without a HANDOFF slice)
# The invariant is the one the runtime promises: what a role PRINTS fits the budget. A shape
# whose written caps exceed it is legal and is scaled proportionally by fit_caps (the widest
# topic shape does exactly that when a DECISIONS.md is present: the operator's 15000 B STATE
# cap plus a 4000 B decision slice cannot both fit 28000). Asserting the raw sum instead made
# this guard assert something the tool never promised, and a cap that was scaled away on
# every read went unnoticed. So: apply the same arithmetic, then bound the result.
budget_check() { # budget_check <role> <caps>
  local caps=$2 sum scale=0 scaled total
  sum=$(awk '{ total += $1 } END { print total + 0 }' <<< "$caps")
  [[ $sum =~ ^[0-9]+$ ]] || fail "the $1 default caps are not numbers: $caps"
  (( sum > TOTAL )) && scale=$((sum - TOTAL))
  scaled=$(awk -v s="$sum" -v k="$scale" '{ printf "%d\n", $1 - ($1 * k + s - 1) / s }' <<< "$caps")
  total=$(awk '{ total += $1 } END { print total + 0 }' <<< "$scaled")
  (( total <= TOTAL )) || fail "the $1 default caps do not fit the $TOTAL B budget even after scaling: $total from $caps"
}
budget_check main "$caps_main"
budget_check topic "$caps_topic"
budget_check plain "$caps_plain"
# The regression this shape now guards: a slice that is NOT printed must not consume budget.
# On a topic tree with no DECISIONS.md the STATE cap has to arrive at its configured value, not
# at a share of it (it used to arrive at 13032 of 15000, and the oversize WARN compares against
# the scaled cap, so the cut was invisible).
mkdir -p "$STATE/platform"
{ printf '## Now\n'; printf 'no-decision-slice-%s\n' $(seq 1 700); } > "$STATE/platform/STATE.md"
rm -f "$STATE/platform/DECISIONS.md"
rr platform
contains "$O" "cap ${CAP_STATE_WANTED} B) ==" 'an absent DECISIONS.md does not shrink the STATE cap'
{ printf '## Now\n'; printf 'with-decision-slice-%s\n' $(seq 1 700); } > "$STATE/platform/STATE.md"
printf '## DEC-001 — the rule\nstatus: binding\n\nthe slice is printed\n' > "$STATE/platform/DECISIONS.md"
rr platform
not_contains "$O" "cap ${CAP_STATE_WANTED} B) ==" 'a present DECISIONS.md shares the budget (STATE is scaled below its cap)'
# The PLAN cap is a slice every role prints, so it is counted on every read. The witness that it
# IS counted: on this scaled shape its own cap arrives BELOW its written value. A cap left out of
# the fit_caps sum would arrive as written -- the regression that let a slice steal from STATE
# silently (CAP_PLAN is new, so this is the assertion that binds it into the arithmetic).
CAP_PLAN_WANTED=$(defaults CAP_PLAN)
[[ -n $CAP_PLAN_WANTED && $CAP_PLAN_WANTED != 0 ]] || fail 'RESUME_READ_CAP_PLAN is missing from the committed defaults'
# A plan file MUST exist here: an absent plan prints `none` with no cap text, and a witness checked
# against a header that carries no cap is VACUOUS (it would pass with the cap removed from the sum).
printf 'updated: 2026-12-16\nrole: platform\nPLAN-PLATFORM-MARKER\n' > "$STATE/platform/plan.yaml"
rr platform
contains "$O" "$STATE/platform/plan.yaml [PLAN (the plan this role owns)] (" \
  'the plan slice of a scaled shape carries its size and cap (the witness below needs both)'
not_contains "$O" "cap ${CAP_PLAN_WANTED} B) ==" 'the PLAN cap is counted in the fit_caps sum (it is scaled below its cap)'
rr main
contains "$O" "cap ${CAP_PLAN_WANTED} B) ==" 'main prints the PLAN cap as written (its shape fits the budget)'
# a budget below the requested caps scales them down (proportionally, in whole bytes)
rr main RESUME_READ_TOTAL=100 RESUME_READ_CAP_PRIME=1000
premain=$(grep -E '^== .*\[PRIME\] ' "$O" | sed -n -E 's/.*cap ([0-9]+) B\) ==$/\1/p')
[[ -n $premain ]] || fail 'no PRIME cap header in the scaled read'
(( premain <= 100 )) || fail "RESUME_READ_TOTAL did not scale the PRIME cap: $premain > 100"
# RESUME_READ_TOTAL=0 keeps the caps as written (no scaling)
rr main RESUME_READ_TOTAL=0 RESUME_READ_CAP_PRIME=50
contains "$O" 'cap 50 B' 'RESUME_READ_TOTAL=0 disables the scaling'
# a full read with the defaults stays under the budget, for main and for the widest topic role
rr main
[[ $RC == 0 ]] || fail 'main failed'
bytes=$(wc -c < "$O")
[[ ${bytes//[[:space:]]/} -le $((TOTAL + 1500)) ]] || fail "the main read is $bytes B, over the output budget ($TOTAL B) plus its headers"
{ printf '## Now\n'; printf 'state-line-%s-aaaaaaaaaaaaaaaa\n' $(seq 1 1200); } > "$STATE/platform/STATE.md"
rr platform
[[ $RC == 0 ]] || fail 'platform failed on a large STATE.md'
bytes=$(wc -c < "$O")
# This fixture truncates five of the platform slices at their caps, so it is the near-worst case the
# header/marker allowance above is measured against.
[[ ${bytes//[[:space:]]/} -le $((TOTAL + 1500)) ]] || fail "the platform read is $bytes B, over the output budget ($TOTAL B) plus its headers"
# ── THE OPT-IN READ IS ALSO A READ, and it must fit the SAME budget (CTL-148/S3) ─────────────
# `RESUME_READ_CAP_BLOCK_EXTRA` is applied AFTER `fit_caps`, so it is the one allowance in this
# reader that is not scaled -- and NOTHING measured a read with it on. Measured 2026-12-18: the
# widest topic read reaches 29,100 content bytes before the ~1,500 B of headers and markers, which
# is inside the tool's ~30,000 limit by only ~400 B. A future cap change could spend that margin
# silently, so the flag now has its own bound rather than an argument about it.
rr platform
cp -- "$O" "$ROOT/optin-off"
# The flag must actually PRINT a tail, which needs the block CUT -- and the BOUND can only bite when
# every other slice is at its cap too. An earlier version of this witness asserted the bound against
# `platform`'s tiny fixture and MUTATING the shipped EXTRA to 9000 still PASSED: nothing was cut, so
# the tail never printed and the read never approached the limit. This fixture saturates every slice.
{ printf '## RESUME HERE #13 (opt-in fixture)\n'; printf 'OPT-IN-BLOCK-%s\n' $(seq 1 900); } \
  > "$STATE/platform/HANDOFF.md"
python3 -I - "$STATE/platform/STATE.md" "$STATE/platform/DECISIONS.md" \
  "$STATE/platform/plan.yaml" "$PROG/PROGRAM.md" "$STATE/handovers/vbpub-platform-successor.md" <<'PY'
import sys, pathlib
state, decisions, plan, program, successor = (pathlib.Path(arg) for arg in sys.argv[1:6])
state.write_text('## Now\n' + ''.join(f'sl-{i}-' + 'a' * 40 + '\n' for i in range(2000)))
decisions.write_text('## DEC-001\nstatus: binding\n\n' + 'D' * 8000 + '\n')
plan.write_text('updated: x\nrole: platform\n' + ''.join(f'pk-{i}: v\n' for i in range(900)))
program.write_text('## 1. a\n## 2. b\n## 3. c\n' + ''.join(f'p8-{i}\n' for i in range(2000)))
successor.write_text('S' * 4000 + '\n')
PY
rr platform RESUME_READ_BLOCK_EXTRA=1
[[ $RC == 0 ]] || fail "an opt-in read failed: $RC"
contains "$O" '[... EXTRA (opt-in)' 'the widest opt-in read actually exercises the tail'
bytes=$(wc -c < "$O")
# MEASURED at this exact shape 2026-12-18: 28,286 B with the shipped 1,100 B EXTRA, and 30,770 B
# with a 9,000 B one -- which is over the tool's ~30,000 limit. So this bound distinguishes a
# reasonable EXTRA from one that silently breaks the single-output contract.
[[ ${bytes//[[:space:]]/} -le $((TOTAL + 1500)) ]] || fail "the WIDEST opt-in read is $bytes B, over the output budget ($TOTAL B) plus its headers"
bytes=$(wc -c < "$O")
[[ ${bytes//[[:space:]]/} -le $((TOTAL + 1500)) ]] || fail "the OPT-IN read is $bytes B, over the output budget ($TOTAL B) plus its headers -- the EXTRA allowance is not free"
# The tail prints ONLY where the block was actually cut (the both-ways witnesses at :488-500 prove
# that direction). Here the point is the BOUND: the widest read must still fit the budget with the
# flag ON, which nothing measured before.
# The STATE header now names the END it served and what it omitted (CTL-156), so the token is
# `[STATE ...]` rather than the bare `[STATE]`. The assertion follows the header's real shape; the
# bare form it used to match would also pass on the old head slice, so matching it proved little.
grep -qE '\[STATE' "$O" || fail 'the opt-in read still prints its STATE slice'
# UNDO THE SATURATION. The DECISIONS-absence assertions further down run on this same role, and a
# DECISIONS.md left here would make them report a slice that is present by FIXTURE, not by defect.
rm -f "$STATE/platform/DECISIONS.md"
# PROGRAM.md must be RESTORED, not merely left saturated: the next assertions require its
# `## 8.` heading (a section-8 slice with no heading reports MISSING, which read as a DECISIONS
# defect -- that misdiagnosis is why this restore is explicit rather than assumed).
{
  printf '# Programme\n## 0. Why\nZERO-BODY\n## 1. Binding\nONE-BODY\n## 2. Process\nTWO-BODY\n## 3. Topics\nTHREE-BODY\n## 4. Sub-controllers\nFOUR-BODY\n'
  printf '## 8. State log (newest last)\n'
  for n in $(seq 1 60); do printf 'PROGRAM-S8-LINE-%d\n' "$n"; done
  printf '## 9. After\nPROGRAM-NINE-MARKER\n'
} > "$PROG/PROGRAM.md"
# the one-line STATE.md warning: it names the real size, the cap, and -- since CTL-156 -- a
# JUDGEMENT rather than the mechanical edit this line used to demand ("shorten it to what the next
# session needs"). That instruction was the operator's explicit rejection: a byte count cannot
# decide content. The assertion follows the doctrine, not the old wording.
[[ $(grep -c 'WARN STATE.md is' "$O") == 1 ]] || fail 'an oversized STATE.md does not get exactly one WARN line'
grep -E '^WARN STATE\.md is [0-9]+ B, cap [0-9]+ B' "$O" > /dev/null \
  || fail "the STATE.md WARN line does not carry the real size and cap: $(grep 'WARN STATE' "$O")"
grep -q 'CONTROLLER judgement' "$O" \
  || fail "the STATE.md warning must name the relief as JUDGEMENT, not prescribe a cut: $(grep 'WARN STATE' "$O")"
{ printf 'short\n'; } > "$STATE/platform/STATE.md"
rr platform
not_contains "$O" 'WARN STATE.md is' 'a STATE.md under its cap is not warned about'

# A DECISIONS.md, when it exists, is read as its own slice; when absent, it prints nothing and does
# not become a MISSING line (a topic that keeps its decisions in STATE is normal, not broken).
printf '## DEC-001 — the rule\nstatus: binding\n\nnever push without a lane\n' > "$STATE/platform/DECISIONS.md"
rr platform
contains "$O" 'DECISIONS (binding; valid until revoked or changed)' 'a DECISIONS.md gets its own labelled slice'
contains "$O" 'never push without a lane' 'the decision text reaches the successor'
rm -f "$STATE/platform/DECISIONS.md"
rr platform
not_contains "$O" 'DECISIONS' 'an absent DECISIONS.md prints no slice'
not_contains "$O" 'MISSING' 'an absent DECISIONS.md is not a MISSING slice'

# ── AGC-41 item 2: `--prime <role>` is for a controller that has NEVER been handed over ──────
# The failure it exists to prevent was measured 2026-12-16: a fresh project controller was handed
# the MAIN controller's FIRST ACTION and told to do another project's gate work. So the witness has
# TWO halves -- the NEGATIVE (no other project's material appears) and the POSITIVE (the missing
# files ARE named). On its own, either half can pass for the wrong reason: a verb that printed
# nothing would pass every negative, and one that printed main's handover would pass a positive
# that only checked for the word 'MISSING'.
mkdir -p "$STATE/brand-new"
rr_prime() { RESUME_READ_STATE="$STATE" RESUME_READ_REPO="$ROOT/repo" "$SCRIPT" --prime "$1" > "$O" 2>&1; RC=$?; }
rr_prime brand-new
[[ $RC == 0 ]] || fail "--prime exited $RC on a role with no state: $(cat "$O")"
# POSITIVE: the three things a new controller must be told are missing, named.
contains "$O" 'MISSING  brand-new/STATE.md' 'the absent STATE.md is NAMED as missing'
contains "$O" 'MISSING  brand-new/plan.yaml' 'the absent plan is NAMED as missing'
contains "$O" 'MISSING  brand-new/HANDOFF.md' 'the never-written handover is NAMED as missing'
contains "$O" 'WHERE YOUR STATE GOES' 'the state directory contract is stated'
contains "$O" 'DOCTRINE POINTERS' 'the doctrine pointers are given'
contains "$O" 'WORKFLOW LOOP' 'the workflow loop is given'
# NEGATIVE: never another project's material. main's handover carries a hostile first action in
# this fixture, and the role slice must not reach it.
not_contains "$O" 'HOSTILE-PRIME-MAIN-ACTION' '--prime does not print MAIN first action' "$O"
not_contains "$O" 'PRIME-main-controller' '--prime does not print the main PRIME file' "$O"
# The path must be the ROLE's, not the literal argument: measured defect -- a combined `local`
# declaration produced `<state>/--prime/PROMPT.md` because bash expands every word before assigning.
contains "$O" "$STATE/brand-new/PROMPT.md" 'the PROMPT.md pointer is the ROLE path, not the literal --prime'
# An EXISTING role reports PRESENT rather than claiming everything is missing.
rr_prime platform
contains "$O" 'PRESENT  platform/STATE.md' 'an existing role STATE.md is reported PRESENT'
not_contains "$O" 'MISSING  platform/STATE.md' 'an existing role STATE.md is not called missing'
# CTL-163 item 2: `main` IS a prime case — it is a controller like every other (operator
# 2026-12-23), so a `main` with no STATE.md must be able to HEAR that it has none. This used to
# require exit 2 ("main already has a handover"). Inverted deliberately; `read_prime` never prints
# a PRIME or a handover's CONTENT, so naming the role cannot substitute another's material.
rr_prime main
[[ $RC == 0 ]] || fail "--prime main exited $RC, expected 0: $(head -3 "$O")"
contains "$O" 'MISSING  main/STATE.md' '--prime main reports the missing STATE.md it would create'
not_contains "$O" 'HOSTILE-PRIME-MAIN-ACTION' '--prime main substitutes no other role material'
# A name that is not a plain role is still rejected BEFORE any path is resolved.
rr_prime '../etc'
[[ $RC == 2 ]] || fail '--prime accepted a traversal-shaped role name'


# --- CTL-156: WHICH END of STATE.md the reader serves ------------------------------------------------
# THE DEFECT: `ctl compact`'s `append_state_section` writes the NEWEST section at the END, while this
# reader served STATE as a HEAD slice — so over cap a successor got the OLDEST entries and lost the
# newest, which is exactly where the goal and the next action live. Reproduced in a 7-section fixture:
# served SECTION 1-5, omitted 6-7.
#
# A BLIND TAIL SLICE IS NOT THE FIX, which is why direction must be DERIVED rather than chosen here.
# Two authoring styles live in this estate: `ctl compact` writes newest-LAST, but a hand-curated STATE
# legitimately keeps a standing `## GOAL STATUS` block at the TOP with its log below, and a tail slice
# would cut exactly that block. Neither fixture may be served by the other's rule.
#
# THE VACUOUS FORM THIS AVOIDS: `contains "$O" 'SECTION' 'some sections appear'` passes on today's
# defect. Each assertion names the section it REQUIRES and the ones the notice must call OUT.

ctl156_chrono() {
  local dir=$STATE/ctl156c
  mkdir -p "$dir"
  local n body
  for n in 1 2 3 4 5 6 7; do
    body=$(printf 'section-%d filler text of moderate length, repeated to fill the cap. ' "$n" | awk '{for(i=0;i<14;i++) printf "%s", $0}')
    { printf '## 2026-12-%02dT10:00Z — SECTION-%02d MARCHING-%02d\n\n%s\n\n' "$n" "$n" "$n" "$body"; } >> "$dir/STATE.md"
  done
  printf 'PRIME KEEP\n' > "$dir/PRIME.md"
  # SIZE THE CAP TO THE FIXTURE (never a literal): the file is measured, and the cap admits roughly
  # the newest two sections -- so a HEAD slice loses the newest FIVE, and the direction defect is
  # unmissable while a correct tail slice keeps the goal.
  local bytes; bytes=$(wc -c < "$dir/STATE.md")
  CHRONO_CAP=$(( bytes / 3 ))
}
ctl156_chrono
rr ctl156c RESUME_READ_CAP_STATE="$CHRONO_CAP"
[[ $RC == 0 ]] || fail "ctl156c exited $RC"
O=$ROOT/out
contains "$O" 'SECTION-07 MARCHING-07' 'CTL-156 chronological: the NEWEST section must be SERVED'
contains "$O" 'SECTION-06 MARCHING-06' 'CTL-156 chronological: the second-newest must be SERVED'
# The OLDEST must be CUT from the BODY while still being NAMED in the notice -- two facts about one
# string, so the assertions must be scoped or they contradict each other (measured: the first draft
# asserted both on the bare marker and failed on the notice's own honest mention of it).
# The CUT is proved by the BODY: the oldest section's own body text must not be served.
not_contains "$O" 'section-1 filler text' 'CTL-156 chronological: the OLDEST section BODY must be cut'
not_contains "$O" 'MARCHING-01\n' 'CTL-156 chronological: the OLDEST section must not be SERVED as body'
# The notice must NAME what it dropped: a successor told "old sections omitted" can decide to open the
# file; one told nothing cannot know there is anything to open.
contains "$O" 'MARCHING-01' 'CTL-156 chronological: the omission notice must NAME the cut OLDEST section'
# And it must SAY which end it served — that is the operator's "inform how to treat it". The
# assertion is on the HEADER's own sentence, because a looser match on "NEWEST" also passes when the
# word appears in the omitted-heading list (measured: the mutant that stopped naming the end survived
# a `served the NEWEST end` grep that the WARN line above also satisfied).
grep -qF 'STATE -- served the NEWEST end (tail)' "$O" \
  || fail "CTL-156 chronological: the slice header must STATE which end it served: $(grep -m1 'STATE\ --' "$O")"

# fixture 2: HAND-CURATED, standing block at the TOP with a log below. A tail slice would cut the
# standing block, which is the whole reason a direction cannot be hard-coded.
ctl156_standing() {
  local dir=$STATE/ctl156s
  mkdir -p "$dir"
  {
    printf '## GOAL STATUS\n\nSTANDING-GOAL goal is alive and must survive any truncation\n\n'
    printf '## OPEN OPERATOR DECISIONS\n\nSTANDING-DECISION do not shave bytes by hand\n\n'
    local n body
    for n in 1 2 3 4 5 6 7; do
      body=$(printf 'log-%d entry text of moderate length, repeated to fill the cap. ' "$n" | awk '{for(i=0;i<14;i++) printf "%s", $0}')
      printf '## 2026-12-%02dT10:00Z — LOG ENTRY %02d\n\n%s\n\n' "$n" "$n" "$body"
    done
  } > "$dir/STATE.md"
  printf 'PRIME KEEP\n' > "$dir/PRIME.md"
  local bytes; bytes=$(wc -c < "$dir/STATE.md")
  STANDING_CAP=$(( bytes / 3 ))
}
ctl156_standing
rr ctl156s RESUME_READ_CAP_STATE="$STANDING_CAP"
[[ $RC == 0 ]] || fail "ctl156s exited $RC"
O=$ROOT/out
contains "$O" 'STANDING-GOAL' 'CTL-156 hand-curated: a standing ## GOAL STATUS block at the TOP must be SERVED'
contains "$O" 'STANDING-DECISION' 'CTL-156 hand-curated: the second standing block is served too (both fit the header share)'
# The log entry that a TAIL-only slice would keep anyway, so this pairs with the standing assertion:
# the two together state "both ends are served", which neither a head nor a tail slice can say.
contains "$O" 'LOG ENTRY 07' 'CTL-156 hand-curated: the NEWEST log entry must be SERVED too'
# And a MIDDLE log entry must be the part that is cut -- that is what makes this fixture prove the
# standing-block carve-out rather than a lucky fit.
not_contains "$O" 'log-4 entry text' 'CTL-156 hand-curated: a middle log entry is the text that is omitted'
# THE POINT OF THE SECOND FIXTURE: the standing block survives even though a TAIL slice would have
# cut it. An implementation that just flips `emit` to tail mode passes fixture 1 and FAILS here.
grep -qE 'served ((the )?NEWEST end|the standing header)' "$O" \
  || fail 'CTL-156 hand-curated: the slice must STATE which end it served'

# fixture 3: NEWEST-FIRST authoring — the top IS the newest. `ctl compact` writes newest-LAST, but
# `prepend_handover_block` and several hand-curated logs write newest-FIRST, and the direction is
# derived from the FILE so both must work. Without this fixture the `first > last` branch has no
# witness at all (measured: mutating it to a no-op left the suite GREEN).
ctl156_newest_first() {
  local dir=$STATE/ctl156f
  mkdir -p "$dir"
  local n body
  for n in 7 6 5 4 3 2 1; do
    body=$(printf 'nf-%d entry text of moderate length, repeated to fill the cap. ' "$n" | awk '{for(i=0;i<14;i++) printf "%s", $0}')
    printf '## 2026-12-%02dT10:00Z — NF ENTRY %02d\n\n%s\n\n' "$n" "$n" "$body" >> "$dir/STATE.md"
  done
  printf 'PRIME KEEP\n' > "$dir/PRIME.md"
  local bytes; bytes=$(wc -c < "$dir/STATE.md")
  NEWEST_FIRST_CAP=$(( bytes / 3 ))
}
ctl156_newest_first
rr ctl156f RESUME_READ_CAP_STATE="$NEWEST_FIRST_CAP"
[[ $RC == 0 ]] || fail "ctl156f exited $RC"
O=$ROOT/out
contains "$O" 'NF ENTRY 07' 'CTL-156 newest-first: the newest entry at the TOP must be SERVED'
not_contains "$O" 'nf-1 entry text' 'CTL-156 newest-first: the OLDEST at the END is the part that is cut'
# The head branch must NAME the omitted tail's headings, the mirror of the tail branch's notice.
contains "$O" 'NF ENTRY 01' 'head-branch omission notice names the cut heading'
grep -qF 'STATE -- served the NEWEST end (head)' "$O" \
  || fail 'CTL-156 newest-first: the header must say the NEWEST end is the TOP'

# fixture 4: SAME-DATE sections (CTL-222). A controller compacts several times in ONE day, so every
# `## ` heading can carry the SAME date; `ctl compact` APPENDS the newest. The direction heuristic
# compared the DATE only, so equal dates fell through to `head` and a compaction's OWN section was
# dropped from the successor's read -- MEASURED on this role's STATE.md 2026-12-25 (every heading
# `2026-12-25`, the just-appended section in the omitted end). The fix: two-or-more sections with
# equal stamps serve the END (the writer's append convention). This arm fails on the old `head`.
ctl222_same_date() {
  local d=$STATE/ctl222 sd=$STATE/ctl222/STATE.md
  mkdir -p "$d"
  {
    # The MARKER sits at the END of each body so a TAIL slice (which keeps the last N bytes) still
    # contains it; a marker at the section START would fall outside the tail window.
    printf '## 2026-12-25 #A\n\n'
    printf 'a%.0s' $(seq 1 3000); printf ' OLDEST-BODY-END\n\n'
    printf '## 2026-12-25 #B\n\n'
    printf 'b%.0s' $(seq 1 3000); printf ' SAME-DATE-NEWEST-BODY-END\n'
  } > "$sd"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  bytes=$(wc -c < "$sd")
  SAME_DATE_CAP=$(( bytes / 2 - 50 ))
}
ctl222_same_date
rr ctl222 RESUME_READ_CAP_STATE="$SAME_DATE_CAP"
[[ $RC == 0 ]] || fail "ctl222 exited $RC"
O=$ROOT/out
contains "$O" 'SAME-DATE-NEWEST-BODY-END' 'CTL-222 same-date: the NEWEST (appended) section must be SERVED'
not_contains "$O" 'OLDEST-BODY-END' 'CTL-222 same-date: the OLDEST body is the part that is cut'
grep -qF 'STATE -- served the NEWEST end (tail)' "$O" \
  || fail "CTL-222 same-date: equal-stamp sections must serve the NEWEST end, not the head: $(grep -m1 'STATE --' "$O")"

# CTL-223: A DECLARED ORDER BEATS THE DATE HEURISTIC. The fixture is the case that MADE the heuristic
# fail: every heading carries the SAME date (so the date comparison cannot choose), but the sections
# declare monotonic `seq` markers in ascending file order -- exactly what `ctl compact` now writes.
# A file whose seq markers DESCEND is a legitimately newest-first authored file, and the reader must
# serve its HEAD. Neither case may be answered by the date, because the dates are identical.
ctl223_seq() {
  local d=$STATE/ctl223 sd=$STATE/ctl223/STATE.md
  mkdir -p "$d"
  {
    # Marker at the BODY END again: a tail slice keeps the last N bytes, so a start-of-section
    # marker would fall outside the window and the assertion would pass for the wrong reason.
    printf '## 2026-12-25 same date, no tie-break available seq 1\n\n'
    printf 'a%.0s' $(seq 1 3000); printf ' SEQ-ONE-OLDEST-BODY-END\n\n'
    printf '## 2026-12-25 same date, no tie-break available seq 2\n\n'
    printf 'b%.0s' $(seq 1 3000); printf ' SEQ-TWO-NEWEST-BODY-END\n'
  } > "$sd"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  bytes=$(wc -c < "$sd")
  SEQ_CAP=$(( bytes / 2 - 50 ))
}
ctl223_seq
rr ctl223 RESUME_READ_CAP_STATE="$SEQ_CAP"
[[ $RC == 0 ]] || fail "ctl223 exited $RC"
O=$ROOT/out
# The date is IDENTICAL on both headings, so this assertion can only pass by reading the seq.
contains "$O" 'SEQ-TWO-NEWEST-BODY-END' 'CTL-223 declared ascending seq: the NEWEST section must be SERVED'
not_contains "$O" 'SEQ-ONE-OLDEST-BODY-END' 'CTL-223 declared ascending seq: the OLDEST body is the part cut'
grep -qF 'STATE -- served the NEWEST end (tail)' "$O" \
  || fail "CTL-223: an ascending declared seq must serve the NEWEST end: $(grep -m1 'STATE --' "$O")"

# ...AND A DESCENDING DECLARATION SERVES THE HEAD, same identical dates. A reader that ignored the
# direction and served the tail (or kept the date heuristic, which sees ties and also chooses tail)
# would serve the OLDEST section here, so this arm fails on either regression.
ctl223_desc() {
  local d=$STATE/ctl223d sd=$STATE/ctl223d/STATE.md
  mkdir -p "$d"
  {
    # HEAD slice keeps the FIRST N bytes, so here the marker must sit near the section START --
    # the mirror of the ascending fixture, where a TAIL slice needed it at the END.
    printf '## 2026-12-25 newest-first by declaration seq 2\n\nDESC-TWO-NEWEST-TOP-MARKER\n\n'
    printf 'c%.0s' $(seq 1 3000); printf '\n\n'
    printf '## 2026-12-25 newest-first by declaration seq 1\n\nDESC-ONE-OLDEST-MARKER\n\n'
    printf 'd%.0s' $(seq 1 3000); printf '\n'
  } > "$sd"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  bytes=$(wc -c < "$sd")
  DESC_CAP=$(( bytes / 2 - 50 ))
}
ctl223_desc
rr ctl223d RESUME_READ_CAP_STATE="$DESC_CAP"
[[ $RC == 0 ]] || fail "ctl223d exited $RC"
O=$ROOT/out
contains "$O" 'DESC-TWO-NEWEST-TOP-MARKER' 'CTL-223 declared descending seq: the newest (TOP) section must be SERVED'
not_contains "$O" 'DESC-ONE-OLDEST-MARKER' 'CTL-223 declared descending seq: the oldest body is the part cut'
grep -qF 'STATE -- served the NEWEST end (head)' "$O" \
  || fail "CTL-223: a descending declared seq must serve the HEAD: $(grep -m1 'STATE --' "$O")"

# CTL-223: A SINGLE MARKER CANNOT DECLARE AN ORDER, so it must fall through to the date heuristics.
# Every other non-standing marker fixture carries two markers, and every single-marker fixture is
# standing (answered before the marker branch), so `seq_count >= 2` had no arm isolating it: dropping
# the threshold to `>= 1` made the one-element loop trivially "ascending" and served `tail` for a
# newest-FIRST file. This arm is non-standing (all headings dated, dates DESCEND, none undated), has
# exactly ONE ` seq N` heading, and the date heuristic must still answer `head`.
ctl223_single_marker_non_standing() {
  local d=$STATE/ctl223single sd=$STATE/ctl223single/STATE.md
  mkdir -p "$d"
  {
    printf '## 2026-12-25 newest-first by declaration seq 2\n\nSINGLE-DESC-NEWEST-TOP-MARKER\n\n'
    printf 'c%.0s' $(seq 1 3000); printf '\n\n'
    printf '## 2026-12-24 older section without a marker\n\nSINGLE-DESC-OLDEST-BOTTOM-MARKER\n\n'
    printf 'd%.0s' $(seq 1 3000); printf '\n'
  } > "$sd"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  bytes=$(wc -c < "$sd")
  SINGLE_DESC_CAP=$(( bytes / 2 - 50 ))
}
ctl223_single_marker_non_standing
rr ctl223single RESUME_READ_CAP_STATE="$SINGLE_DESC_CAP"
[[ $RC == 0 ]] || fail "ctl223single exited $RC"
O=$ROOT/out
contains "$O" 'SINGLE-DESC-NEWEST-TOP-MARKER' 'CTL-223 single marker: the dated newest-FIRST file must still serve its HEAD'
not_contains "$O" 'SINGLE-DESC-OLDEST-BOTTOM-MARKER' 'CTL-223 single marker: the oldest section is the part cut'
grep -qF 'STATE -- served the NEWEST end (head)' "$O" \
  || fail "CTL-223 single marker: one seq marker cannot declare an order; dates must answer head: $(grep -m1 'STATE --' "$O")"

# AND THE HAND-CURATED FALLBACK IS UNCHANGED: the CTL-156/CTL-222 fixtures above carry NO seq marker,
# so they exercised the date heuristics throughout this file and would have failed had the marker
# became mandatory. That is the deliberate split -- declared where declared, inferred otherwise.

# CTL-223 F3 (fresh review 2026-12-25): ONE MARKER MUST NOT FLIP A HAND-CURATED FILE.
#
# `/compact` stamps ONE section per run. Before this fix a single marker made the ascending test
# trivially true -- no comparison ever ran, so any file that had been compacted once answered
# `tail`, bypassing the date heuristics entirely and cutting the standing GOAL block off a
# hand-curated file (measured on live text: core/rollback/wp-aio `standing -> tail`, ciu/edge/
# platform/truenas `head -> tail`). This arm takes the CTL-156 standing fixture and appends EXACTLY
# ONE seq-stamped section, the way a single `/compact` would -- a count of one, not the ascending
# pair the arms above deliberately use. With the fix the reader falls through to the date heuristics
# and serves `standing`; without it, `tail`, and the two `contains` assertions below go red together.
ctl223_single_marker() {
  local dir=$STATE/ctl223one
  mkdir -p "$dir"
  {
    printf '## GOAL STATUS\n\nSINGLE-MARKER-STANDING-GOAL must survive one compact\n\n'
    local n body
    for n in 1 2 3 4 5; do
      body=$(printf 'log-%d entry text of moderate length, repeated to fill the cap. ' "$n" | awk '{for(i=0;i<14;i++) printf "%s", $0}')
      # EXACTLY ONE of these headings carries a marker -- the `n == 3` one -- so the fixture has a
      # seq_count of 1, which is the whole point: it must NOT be read as a direction.
      local mark=""; (( n == 3 )) && mark=" seq 7"
      printf '## 2026-12-%02dT10:00Z — LOG ENTRY %02d%s\n\n%s\n\n' "$n" "$n" "$mark" "$body"
    done
  } > "$dir/STATE.md"
  printf 'PRIME KEEP\n' > "$dir/PRIME.md"
  bytes=$(wc -c < "$dir/STATE.md")
  SINGLE_CAP=$(( bytes / 3 ))
}
ctl223_single_marker
rr ctl223one RESUME_READ_CAP_STATE="$SINGLE_CAP"
[[ $RC == 0 ]] || fail "ctl223one exited $RC"
O=$ROOT/out
contains "$O" 'SINGLE-MARKER-STANDING-GOAL' 'CTL-223 F3: a hand-curated state with markers must still serve its standing block'
grep -qE 'served ((the )?NEWEST end \(|the standing header)' "$O" \
  || fail "CTL-223 F3: the slice must state which end it served: $(grep -m1 'STATE --' "$O")"
not_contains "$O" 'served the NEWEST end (tail)' 'CTL-223 F3: a single marker must NOT flip a standing file to tail'

# CTL-223 F3, THE SECOND HALF -- and it is why the FIRST half's `seq_count >= 2` threshold was NOT
# enough. `/compact` stamps ONE section per run, so a `>= 2` guard only DEFERS the loss: after the
# SECOND compaction the markers ascend, the marker branch fires, and the file flips to `tail`
# again -- dropping the same standing block, now with no threshold left to save it. MEASURED on live
# text before this fix: `core`, `rollback`, `wp-aio` all read `standing -> tail` at two markers. The
# root cause is PRECEDENCE, not a count: a standing block is the file stating its own shape, and the
# `standing` direction serves BOTH ends, so it is correct for an ascending log, a descending one and
# a same-date one alike. It must therefore be decided BEFORE the marker is consulted. This arm is
# the second compaction: TWO ascending markers, and the standing block must still be served.
ctl223_single_marker_two_passes() {
  local dir=$STATE/ctl223two
  mkdir -p "$dir"
  {
    printf '## GOAL STATUS\n\nTWO-MARKER-STANDING-GOAL must survive a second compaction\n\n'
    local n body
    for n in 1 2 3 4 5; do
      body=$(printf 'log-%d entry text of moderate length, repeated to fill the cap. ' "$n" | awk '{for(i=0;i<14;i++) printf "%s", $0}')
      local mark=""; (( n == 4 )) && mark=" seq 8"; (( n == 5 )) && mark=" seq 9"
      printf '## 2026-12-%02dT10:00Z — LOG ENTRY %02d%s\n\n%s\n\n' "$n" "$n" "$mark" "$body"
    done
  } > "$dir/STATE.md"
  printf 'PRIME KEEP\n' > "$dir/PRIME.md"
  bytes=$(wc -c < "$dir/STATE.md")
  TWO_CAP=$(( bytes / 3 ))
}
ctl223_single_marker_two_passes
rr ctl223two RESUME_READ_CAP_STATE="$TWO_CAP"
[[ $RC == 0 ]] || fail "ctl223two exited $RC"
O=$ROOT/out
contains "$O" 'TWO-MARKER-STANDING-GOAL' 'CTL-223 F3b: TWO ascending markers must still serve the standing block (precedence, not a count)'
contains "$O" 'LOG ENTRY 05' 'CTL-223 F3b: the newest log end is served too -- standing serves BOTH ends'
grep -qF 'served the standing' "$O" \
  || fail "CTL-223 F3b: a standing file with markers must be served standing, not tail: $(grep -m1 'STATE --' "$O")"

# B2 (fresh review 2026-12-25): THE SAME FILE **WITHOUT ANY DATED HEADING**. Before the fix the
# standing gate opened with `if [[ -n $first && -n $last ]]`, i.e. it only looked for a standing
# block when a `## ` heading carried a date. `edge`, `platform`, `truenas`, `ciu` (and formerly
# `assay`) have ZERO dated headings, so `standing` stayed 0 and after the SECOND compaction the
# reader answered `tail` -- cutting the head off. On `truenas` the lost text was literally
# `## GOAL STATUS: CLEARED by the operator ~19:12Z ...` — an operator directive. Their `head` was a
# date-fallback ACCIDENT. This arm is identical to the one above except the headings carry no date,
# so the date heuristic cannot rescue it and only the shape rule can.
ctl223_undated_standing_two_passes() {
  local dir=$STATE/ctl223undated
  mkdir -p "$dir"
  {
    printf '## GOAL STATUS: CLEARED by the operator ~19:12Z\n\nUNDATED-STANDING-GOAL must survive\n\n'
    local n body
    for n in 1 2 3 4 5; do
      body=$(printf 'log-%d entry text of moderate length, repeated to fill the cap. ' "$n" | awk '{for(i=0;i<14;i++) printf "%s", $0}')
      local mark=""; (( n == 4 )) && mark=" seq 8"; (( n == 5 )) && mark=" seq 9"
      printf '## LOG ENTRY %02d (no date anywhere in this file)%s\n\n%s\n\n' "$n" "$mark" "$body"
    done
  } > "$dir/STATE.md"
  printf 'PRIME KEEP\n' > "$dir/PRIME.md"
  bytes=$(wc -c < "$dir/STATE.md")
  UNDATED_CAP=$(( bytes / 3 ))
  echo "undated fixture headings_with_date=$(grep '^## ' "$dir/STATE.md" | grep -cE '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]')"
}
ctl223_undated_standing_two_passes
rr ctl223undated RESUME_READ_CAP_STATE="$UNDATED_CAP"
[[ $RC == 0 ]] || fail "ctl223undated exited $RC"
O=$ROOT/out
contains "$O" 'UNDATED-STANDING-GOAL' 'B2: an UNDATED standing block must survive two markers (the date gate must not be a precondition)'
grep -qF 'served the standing' "$O" \
  || fail "B2: an undated file with markers must be served standing, not tail: $(grep -m1 'STATE --' "$O")"

# --- DEC-018: DECLARED-ORDER front-matter ---------------------------------------------------------
BLOCK_ASC() { # $1=seq: the STATE front-matter block as ctl writes it
  printf '# ── STATE front-matter (written by ctl; do not edit) ───────────────\n'
  printf '# state-order: ascending          # newest section is the LAST one in the file\n'
  printf '# state-seq: %s                    # highest seq assigned so far\n' "$1"
  printf '# state-layout: log               # log | flat | standing+log\n'
  printf '# ────────────────────────────────────────────────────────────────────\n\n'
}
BLOCK_DESC() {
  printf '# ── STATE front-matter (written by ctl; do not edit) ───────────────\n'
  printf '# state-order: descending         # newest section is the FIRST one in the file\n'
  printf '# state-seq: %s                    # highest seq assigned so far\n' "$1"
  printf '# state-layout: log               # log | flat | standing+log\n'
  printf '# ────────────────────────────────────────────────────────────────────\n\n'
}

# R4: INVALID state-order -> the slice REFUSES, serves NEITHER end. The headings carry dates that
# DESCEND (the inferred answer would be head), so a reader that fell back to the heuristic would
# serve the top and be caught.
ctl223_invalid_order() {
  local d=$STATE/ctl223inv sd=$STATE/ctl223inv/STATE.md
  mkdir -p "$d"
  {
    printf '# ── STATE front-matter (written by ctl; do not edit) ───────────────\n'
    printf '# state-order: sideways            # not one of the two valid values\n'
    printf '# state-seq: 2                     # highest seq assigned so far\n'
    printf '# ────────────────────────────────────────────────────────────────────\n\n'
    printf '## 2026-12-25 — TOP-SIDE-INVALID-SERVE\n\nTOP-END-BODY\n\n'
    printf 'x%.0s' $(seq 1 3000); printf '\n\n'
    printf '## 2026-12-24 — BOTTOM-SIDE-INVALID-SERVE\n\nBOTTOM-END-BODY\n\n'
    printf 'y%.0s' $(seq 1 3000); printf '\n'
  } > "$sd"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  bytes=$(wc -c < "$sd"); INVALID_CAP=$(( bytes / 2 - 50 ))
}
ctl223_invalid_order
rr ctl223inv RESUME_READ_CAP_STATE="$INVALID_CAP"
[[ $RC == 0 ]] || fail "ctl223inv exited $RC"
O=$ROOT/out
contains "$O" '[STATE] INVALID-ORDER' 'R4: an invalid declared state-order must REFUSE the slice'
contains "$O" 'state-order: sideways' 'R4: the refusal names the offending line'
contains "$O" 'ascending (newest section LAST), descending (newest section FIRST)' 'R4: the refusal names both valid values'
not_contains "$O" 'TOP-END-BODY' 'R4: an invalid state-order serves NEITHER end (top served)'
not_contains "$O" 'BOTTOM-END-BODY' 'R4: an invalid state-order serves NEITHER end (bottom served)'

# R5: DECLARED order with NON-MONOTONIC seqs -> serve the declared end AND name the offending seqs.
# The declared order is ascending (so the END -- seq 8 -- is served); the top section carries seq 12,
# the middle seq 11: 12 then 11 then 8 breaks ascending, and the WARN must name 11 and 8.
ctl223_nonmonotonic() {
  local d=$STATE/ctl223mono sd=$STATE/ctl223mono/STATE.md
  mkdir -p "$d"
  {
    BLOCK_ASC 12
    printf '## 2026-12-25 newest-by-seq-but-at-top seq 12\n\nMONO-SEQ12-AT-TOP-BODY\n\n'
    printf 'a%.0s' $(seq 1 2500); printf '\n\n'
    printf '## 2026-12-25 middle seq 11\n\nmiddle body\n\n'
    printf 'b%.0s' $(seq 1 2500); printf '\n\n'
    printf '## 2026-12-24 old seq 8\n\nMONO-SEQ8-DECLARED-END-BODY\n'
    printf 'c%.0s' $(seq 1 2500); printf '\n'
  } > "$sd"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  bytes=$(wc -c < "$sd"); MONO_CAP=$(( bytes / 2 - 50 ))
}
ctl223_nonmonotonic
rr ctl223mono RESUME_READ_CAP_STATE="$MONO_CAP"
[[ $RC == 0 ]] || fail "ctl223mono exited $RC"
O=$ROOT/out
contains "$O" 'MONO-SEQ8-DECLARED-END-BODY' 'R5: declared ascending end is still served'
not_contains "$O" 'MONO-SEQ12-AT-TOP-BODY' 'R5: declared ascending serves the END, not the top'
grep -qF 'seq violation: non-monotonic heading seq(s) 11,8' "$O" \
  || fail "R5: the WARN must NAME the violating seqs: $(grep -m1 'WARN STATE' "$O")"
grep -qF '(declared: state-order ascending' "$O" \
  || fail "R5: the WARN says the order is declared: $(grep -m1 'WARN STATE' "$O")"

# DECLARED ascending over cap: serve the tail; WARN says declared, NOT inferred.
ctl223_declared_asc() {
  local d=$STATE/ctl223dasc sd=$STATE/ctl223dasc/STATE.md
  mkdir -p "$d"
  {
    BLOCK_ASC 2
    printf '## 2026-12-25 oldest-declared-first seq 1\n\nOLD-DECL-BODY\n\n'
    printf 'd%.0s' $(seq 1 2500); printf '\n\n'
    printf '## 2026-12-25 newest-declared-last seq 2\n\nNEW-DECL-BODY\n\n'
    printf 'e%.0s' $(seq 1 2500); printf '\n'
  } > "$sd"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  bytes=$(wc -c < "$sd"); DASC_CAP=$(( bytes / 2 - 50 ))
}
ctl223_declared_asc
rr ctl223dasc RESUME_READ_CAP_STATE="$DASC_CAP"
[[ $RC -eq 0 ]] || fail "ctl223dasc exited $RC"
contains "$ROOT/out" 'NEW-DECL-BODY' 'declared ascending serves the newest (LAST) section'
grep -qF '(declared: state-order ascending; state-layout: log)' "$ROOT/out" \
  || fail "declared ascending WARN carries the declared clause: $(grep -m1 'WARN STATE' "$ROOT/out")"

# DECLARED descending over cap (identical dates would otherwise make the reader serve tail): head.
ctl223_declared_desc() {
  local d=$STATE/ctl223ddesc sd=$STATE/ctl223ddesc/STATE.md
  mkdir -p "$d"
  {
    BLOCK_DESC 2
    printf '## 2026-12-25 newest-declared-first seq 2\n\nNEW-DESC-TOP-BODY\n\n'
    printf 'f%.0s' $(seq 1 2500); printf '\n\n'
    printf '## 2026-12-25 oldest-declared-last seq 1\n\nOLD-DESC-BOTTOM-BODY\n\n'
    printf 'g%.0s' $(seq 1 2500); printf '\n'
  } > "$sd"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  bytes=$(wc -c < "$sd"); DDESC_CAP=$(( bytes / 2 - 50 ))
}
ctl223_declared_desc
rr ctl223ddesc RESUME_READ_CAP_STATE="$DDESC_CAP"
[[ $RC -eq 0 ]] || fail "ctl223ddesc exited $RC"
contains "$ROOT/out" 'NEW-DESC-TOP-BODY' 'declared descending serves the newest (FIRST) section despite equal dates'
not_contains "$ROOT/out" 'OLD-DESC-BOTTOM-BODY' 'declared descending does not serve the oldest (bottom)'
grep -qF '(declared: state-order descending' "$ROOT/out" \
  || fail "declared descending WARN carries the declared clause: $(grep -m1 'WARN STATE' "$ROOT/out")"

# No block -> today's behaviour + the WARN admits INFERRED (the un-marked parity case).
rr ctl222 RESUME_READ_CAP_STATE="$SAME_DATE_CAP"
grep -qF '(direction INFERRED from heading dates, not declared)' "$ROOT/out" \
  || fail "un-marked file WARN must admit the direction is INFERRED: $(grep -m1 'WARN STATE' "$ROOT/out")"

# R7: OLDEST-FIRST DECISIONS over cap serves the NEWEST entries when it declares ascending;
# a blockless oldest-first file is unchanged (head; no direction logic without a declaration).
ctl223_decisions() {
  local d=$STATE/ctl223dec sd=$STATE/ctl223dec
  mkdir -p "$d"
  printf 'PRIME KEEP\n' > "$d/PRIME.md"
  cp -- "$STATE/ctl222/STATE.md" "$d/STATE.md"
  {
    printf '# ── DECISIONS front-matter (written by ctl; do not edit) ───────────────\n'
    printf '# decisions-order: ascending       # newest decision is the LAST one in the file\n'
    printf '# ────────────────────────────────────────────────────────────────────\n\n'
    local n
    for n in 1 2 3 4 5 6 7 8; do
      printf '## DEC-00%d - rule number %d\n\nstatus: binding\n\n' "$n" "$n"
      printf 'dec-%d body text repeated to make the file exceed the cap. ' "$n" | awk '{for(i=0;i<8;i++) printf "%s", $0}'
      printf '\n\n'
    done
  } > "$sd/DECISIONS.md"
  bytes=$(wc -c < "$sd/DECISIONS.md"); DEC_CAP=$(( bytes / 2 - 50 ))
}
ctl223_decisions
rr ctl223dec RESUME_READ_CAP_DECISION_FILE="$DEC_CAP" RESUME_READ_CAP_STATE=$(( $(wc -c < "$STATE/ctl223dec/STATE.md") + 100 ))
contains "$ROOT/out" 'DEC-008 - rule number 8' 'R7: oldest-first DECISIONS declaring ascending serves the NEWEST entries'
not_contains "$ROOT/out" 'DEC-001 - rule number 1' 'R7: the OLDEST decision is the part omitted'

# Invalid decisions-order refuses the DECISIONS slice too.
{
  printf '# ── DECISIONS front-matter (written by ctl; do not edit) ───────────────\n'
  printf '# decisions-order: sideways        # invalid\n'
  printf '# ────────────────────────────────────────────────────────────────────\n\n'
  printf '## DEC-001 - rule\n\nbody\n'
} > "$STATE/ctl223dec/DECISIONS.md"
rr ctl223dec RESUME_READ_CAP_DECISION_FILE="$DEC_CAP" RESUME_READ_CAP_STATE=$(( $(wc -c < "$STATE/ctl223dec/STATE.md") + 100 ))
contains "$ROOT/out" '[DECISIONS] INVALID-ORDER' 'an invalid decisions-order refuses the DECISIONS slice'
not_contains "$ROOT/out" 'DEC-001 - rule' 'an invalid decisions-order serves neither end'

# CTL-233 END-TO-END: a block written by the REAL verb (`ctl decisions declare --order`) is served.
# The file is oldest-first over cap (so the declared-ascending tail path fires); `declare` adds the
# block, and the reader must take the DECLARED order rather than the blockless head slice.
if command -v python3 >/dev/null 2>&1; then
  ctl233_dir=$STATE/ctl233declare
  mkdir -p "$ctl233_dir"
  printf 'PRIME KEEP\n' > "$ctl233_dir/PRIME.md"
  cp -- "$STATE/ctl222/STATE.md" "$ctl233_dir/STATE.md"
  {
    printf '# Decisions (oldest first)\n\n'
    for n in 1 2 3 4 5 6 7 8; do
      printf '## DEC-00%d - rule number %d\n\nstatus: binding\n\n' "$n" "$n"
      printf 'decl-%d body text repeated to make the file exceed the cap. ' "$n" | awk '{for(i=0;i<8;i++) printf "%s", $0}'
      printf '\n\n'
    done
  } > "$ctl233_dir/DECISIONS.md"
  python3 -I "$CONTROLLER_DIR/ctl-decisions.py" declare --state-dir "$ctl233_dir" \
    --order ascending --defaults "$CONTROLLER_DIR/.env.controller" >/dev/null \
    || fail 'CTL-233: ctl decisions declare exited non-zero'
  first_line=$(head -n 1 "$ctl233_dir/DECISIONS.md")
  [[ $first_line == "# ── DECISIONS front-matter (written by ctl; do not edit) "* ]] \
    || fail "CTL-233: the declared block is not the first line: $first_line"
  bytes=$(wc -c < "$ctl233_dir/DECISIONS.md"); DECL_DEC_CAP=$(( bytes / 2 - 50 ))
  rr ctl233declare RESUME_READ_CAP_DECISION_FILE="$DECL_DEC_CAP" RESUME_READ_CAP_STATE=$(( $(wc -c < "$STATE/ctl233declare/STATE.md") + 100 ))
  contains "$ROOT/out" 'DEC-008 - rule number 8' 'CTL-233: a declare-written ascending DECISIONS serves the NEWEST entries'
  not_contains "$ROOT/out" 'DEC-001 - rule number 1' 'CTL-233: the OLDEST decision is the part omitted'
  contains "$ROOT/out" 'DECISIONS (declared: decisions-order ascending; newest at the END)' \
    'CTL-233: the reader names the declared order'
  # rollback: --remove-front-matter restores the blockless file (head slice again, no declared line)
  python3 -I "$CONTROLLER_DIR/ctl-decisions.py" declare --state-dir "$ctl233_dir" \
    --remove-front-matter --defaults "$CONTROLLER_DIR/.env.controller" >/dev/null \
    || fail 'CTL-233: ctl decisions declare --remove-front-matter exited non-zero'
  rr ctl233declare RESUME_READ_CAP_DECISION_FILE="$DECL_DEC_CAP" RESUME_READ_CAP_STATE=$(( $(wc -c < "$STATE/ctl233declare/STATE.md") + 100 ))
  contains "$ROOT/out" 'DEC-001 - rule number 1' 'CTL-233: after rollback the blockless head slice is back'
fi

# R6 PARITY: the un-marked role STATE files serve identical bytes for the un-dated case. This is a
# FIXTURE with the real files' SHAPES (no block, mixed: a blockless dated file must serve exactly
# what the date heuristic served before); asserted on a known-good body marker, with a positive
# control in each end so a wrong end is caught.
rm -f "$STATE/ctl223dec/DECISIONS.md"
rr ctl156c RESUME_READ_CAP_STATE="$CHRONO_CAP"
contains "$ROOT/out" 'SECTION-07 MARCHING-07' 'R6 parity: un-marked chronological serves its newest'
grep -qF 'the file is CHRONOLOGICAL (newest at the END)' "$ROOT/out" \
  || fail 'R6 parity: un-marked chronological keeps today sentence'

# --- NO-ARGUMENT topic derivation (2026-12-27 operator request) --------------------------------
# `resume-read.sh` with NO argument must work in a harness terminal: the topic comes from the env
# carriers the hook reads, else the session's RECORDED `<state>/sessions/<session-id>/topic`
# marker keyed by CTRL_SESSION_ID/CLAUDE_CODE_SESSION_ID, else a working directory
# inside a topic directory. An explicit argument never falls back; an unknown derived name refuses
# like an unknown argument. Own fixtures, distinct from every earlier arm's.
mkdir -p "$STATE/noarg-a" "$STATE/noarg-b"
printf 'STATE-NOARG-A-MARKER\n' > "$STATE/noarg-a/STATE.md"
printf 'PRIME-NOARG-A\n' > "$STATE/noarg-a/PRIME.md"
printf 'STATE-NOARG-B-MARKER\n' > "$STATE/noarg-b/STATE.md"
printf 'PRIME-NOARG-B\n' > "$STATE/noarg-b/PRIME.md"
mkdir -p "$STATE/sessions/sid-noarg-topic" "$STATE/sessions/sid-noarg-legacy" \
  "$STATE/sessions/sid-noarg-both" "$STATE/sessions/sid-noarg-main" "$STATE/sessions/sid-noarg-bad" \
  "$STATE/sessions/sid-noarg-ctl"
printf 'noarg-a\n' > "$STATE/sessions/sid-noarg-topic/topic"
printf 'noarg-b\n' > "$STATE/sessions/sid-noarg-legacy/role"
printf 'noarg-a\n' > "$STATE/sessions/sid-noarg-both/topic"
printf 'noarg-b\n' > "$STATE/sessions/sid-noarg-both/role"
printf 'main\n' > "$STATE/sessions/sid-noarg-main/topic"
printf '../escape\n' > "$STATE/sessions/sid-noarg-bad/topic"
printf 'noarg-b\n' > "$STATE/sessions/sid-noarg-ctl/topic"
noarg_before=$(tree_sum)

# (1) no argument + a `topic` marker for CLAUDE_CODE_SESSION_ID resolves and reads the topic.
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-topic
[[ $RC == 0 ]] || fail "no-arg with a topic marker exited $RC (expected 0): $(cat "$ROOT/err")"
contains "$O" 'STATE-NOARG-A-MARKER' 'no-arg: the recorded topic marker selects the topic'
contains "$O" 'PRIME-NOARG-A' 'no-arg: the topic PRIME slice is printed too'
# (2) a LEGACY `role` marker is IGNORED (topic-only rename, 2026-12-28): with no `topic` marker
# the derivation finds nothing and prints the usage, exit 2 -- it never resolves the old marker.
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-legacy
[[ $RC == 2 ]] || fail "no-arg with only a legacy role marker exited $RC (expected 2): $(cat "$ROOT/err")"
not_contains "$O" 'STATE-NOARG-B-MARKER' 'no-arg: a legacy role marker must not select a topic'
contains "$ROOT/err" 'usage:' 'no-arg with only a legacy role marker prints the usage'
# (3) with both markers present the `topic` marker is used (the legacy `role` marker is ignored).
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-both
[[ $RC == 0 ]] || fail "no-arg with both markers exited $RC (expected 0)"
contains "$O" 'STATE-NOARG-A-MARKER' 'no-arg: the topic marker wins when both exist'
not_contains "$O" 'STATE-NOARG-B-MARKER' 'no-arg: the legacy role marker is not consulted when topic exists'
# (4) CTL_SESSION_ID is consulted when CLAUDE_CODE_SESSION_ID is absent.
rr_none "$ROOT/repo" CTL_SESSION_ID=sid-noarg-ctl
[[ $RC == 0 ]] || fail "no-arg with CTL_SESSION_ID exited $RC (expected 0): $(cat "$ROOT/err")"
contains "$O" 'STATE-NOARG-B-MARKER' 'no-arg: CTL_SESSION_ID keys the session record too'
# (5) a recorded `main` resolves the main read.
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-main
[[ $RC == 0 ]] || fail "no-arg with a main marker exited $RC (expected 0): $(cat "$ROOT/err")"
contains "$O" 'commit-subject-10' 'no-arg: a recorded main marker serves the main read'
# (6) no session id and no marker -> usage, exit 2 (never a guess).
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-missing
[[ $RC == 2 ]] || fail "no-arg with no marker exited $RC (expected 2)"
contains "$ROOT/err" 'usage:' 'no-arg with no marker prints the usage'
[[ ! -s $O ]] || fail 'no-arg with no marker wrote output'
# (7) a malformed marker is skipped, not repaired -> usage, exit 2.
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-bad
[[ $RC == 2 ]] || fail "no-arg with a malformed marker exited $RC (expected 2)"
[[ ! -s $O ]] || fail 'a malformed marker produced output'
# (8) an env carrier BEATS the recorded marker, and the removed legacy CTX_ROLE carrier has no
# effect at all (topic-only rename, 2026-12-28).
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-topic CTX_TOPIC=noarg-b
[[ $RC == 0 ]] || fail "no-arg with a CTX_TOPIC carrier exited $RC (expected 0)"
contains "$O" 'STATE-NOARG-B-MARKER' 'no-arg: a CTX_TOPIC carrier beats the recorded marker'
not_contains "$O" 'STATE-NOARG-A-MARKER' 'no-arg: the recorded topic marker loses to CTX_TOPIC'
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-topic CTX_TOPIC=noarg-b CTX_ROLE=noarg-a
[[ $RC == 0 ]] || fail "no-arg with CTX_TOPIC+CTX_ROLE exited $RC (expected 0)"
contains "$O" 'STATE-NOARG-B-MARKER' 'no-arg: CTX_TOPIC beats a legacy CTX_ROLE (which is ignored)'
rr_none "$ROOT/repo" CLAUDE_CODE_SESSION_ID=sid-noarg-topic CTX_ROLE=noarg-b
[[ $RC == 0 ]] || fail "no-arg with only a legacy CTX_ROLE exited $RC (expected 0 via the record)"
contains "$O" 'STATE-NOARG-A-MARKER' 'no-arg: a legacy CTX_ROLE carrier has NO effect (the record decides)'
not_contains "$O" 'STATE-NOARG-B-MARKER' 'no-arg: CTX_ROLE no longer overrides the recorded topic'
# (9) a working directory INSIDE a topic directory names the topic with no env at all.
rr_none "$STATE/noarg-b"
[[ $RC == 0 ]] || fail "no-arg from inside a topic directory exited $RC (expected 0): $(cat "$ROOT/err")"
contains "$O" 'STATE-NOARG-B-MARKER' 'no-arg from inside a topic directory derives that topic'
# (10) an EXPLICIT argument always wins, and an unknown explicit argument never falls back.
rr noarg-b CLAUDE_CODE_SESSION_ID=sid-noarg-topic
[[ $RC == 0 ]] || fail "explicit arg with a conflicting marker exited $RC (expected 0)"
contains "$O" 'STATE-NOARG-B-MARKER' 'explicit arg: the positional topic wins over the recorded marker'
not_contains "$O" 'STATE-NOARG-A-MARKER' 'explicit arg: the recorded marker is not used'
rr bogus-name CLAUDE_CODE_SESSION_ID=sid-noarg-topic
[[ $RC == 2 ]] || fail "unknown explicit arg with a valid marker exited $RC (expected 2)"
contains "$ROOT/err" 'usage:' 'unknown explicit arg still refuses (no fallback to the marker)'
# (11) read-only: the no-arg paths wrote nothing to the fixture tree.
[[ $(tree_sum) == "$noarg_before" ]] || fail 'no-arg derivation changed a file of the state or the repository'

echo 'PASS resume-read: slices per role, caps, MISSING, successor-newer rule, exit 2, read-only, --prime, CTL-223 declared seq order, no-arg topic derivation'
