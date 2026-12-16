#!/usr/bin/env bash
set -uo pipefail
# resume-read.sh against a FAKE tree (state directory, programme directory, git repository): exact
# slices per role, caps with a visible truncation marker, MISSING headers, the successor-newer rule,
# exit 2 for an unknown role, and that nothing is written. No real controller state is read.
while IFS= read -r name; do unset "$name"; done < <(compgen -v | grep -E '^RESUME_READ_' | grep -vx RESUME_READ_SCRIPT)
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
SCRIPT=${RESUME_READ_SCRIPT:-$SCRIPT_DIR/../resume-read.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-resume-read-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

STATE=$ROOT/state
PROG=$STATE/PROGRAM-2026-11-24
mkdir -p "$PROG" "$STATE/platform" "$STATE/core" "$STATE/handovers" "$ROOT/repo"

# --- fixtures -----------------------------------------------------------------------------------
printf 'PRIME-MAIN-MARKER\nrules of the main controller\n' > "$PROG/PRIME-main-controller.md"
printf 'PRIME-PLATFORM-MARKER\n' > "$PROG/PRIME-platform.md"
printf 'PRIME-CORE-MARKER\n' > "$PROG/PRIME-core.md"
cat > "$STATE/HANDOFF.md" <<'MD'
# Handoff
## RESUME HERE #1 (old)
OLD-BLOCK-MARKER
(#1 09:00Z) OLD-UPDATE-MARKER
(#2 08:00Z) UPDATE-BEFORE-BLOCK
## RESUME HERE #2 (2026-11-24T10:00Z, main controller)
FIRST ACTION: NEW-BLOCK-FIRST-ACTION
BODY-LINE-TWO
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
  for n in $(seq 1 60); do printf 'S8-LINE-%d\n' "$n"; done
  printf '## 9. After\nNINE-MARKER\n'
} > "$PROG/PROGRAM.md"
printf '## A first\nA-BODY\n## B second\nB-BODY\n## C third\nC-BODY\n## D fourth\nD-BODY\n' > "$STATE/operator-decisions.md"
printf 'STATE-PLATFORM-MARKER\n' > "$STATE/platform/STATE.md"
printf 'STATE-CORE-MARKER\n' > "$STATE/core/STATE.md"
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

# --- 1. main: exact slices ------------------------------------------------------------------------
rr main
[[ $RC == 0 ]] || fail "main exited $RC"
O=$ROOT/out
contains "$O" "== $PROG/PRIME-main-controller.md [PRIME] (" 'the PRIME slice has its header'
contains "$O" 'PRIME-MAIN-MARKER' 'the PRIME file is printed'
contains "$O" "== $STATE/HANDOFF.md [newest RESUME HERE #2 block, lines 6-9] (" 'the newest block header names the number and lines'
contains "$O" 'NEW-BLOCK-FIRST-ACTION' 'the newest block is printed'
contains "$O" 'BODY-LINE-TWO' 'the whole newest block is printed'
contains "$O" 'UPDATE-INSIDE-BLOCK' 'an update line inside the block stays in the block'
not_contains "$O" 'OLD-BLOCK-MARKER' 'an older block is not printed'
not_contains "$O" 'LATER-SECTION-MARKER' 'the block stops at the next ## section'
contains "$O" "[update lines (#2 ...)]" 'the update lines have their own header'
contains "$O" 'UPDATE-AFTER-BLOCK' 'an update line after the block is printed'
contains "$O" 'UPDATE-BEFORE-BLOCK' 'an update line before the block is printed'
not_contains "$O" 'OLD-UPDATE-MARKER' 'an update line of another number is not printed'
not_contains "$O" 'NOT-MINE-NUMBER-TWENTY' '(#20 is not (#2'
not_contains "$O" 'OTHER-NUMBER-UPDATE' '(#3 is not (#2'
[[ $(grep -c 'UPDATE-INSIDE-BLOCK' "$O") == 1 ]] || fail 'an update line inside the block was printed twice'
contains "$O" 'S8-LINE-60' 'section 8 tail: the last line'
contains "$O" 'S8-LINE-21' 'section 8 tail: the 40th line from the end'
not_contains "$O" 'S8-LINE-20' 'section 8 tail: only 40 lines'
not_contains "$O" 'NINE-MARKER' 'section 8 ends at section 9'
contains "$O" '[section 8, last 40 lines]' 'the section 8 slice has its header'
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
bad=$(grep '^== ' "$O" | grep -vE '^== .+ \[.+\] (\([0-9]+ B, cap [0-9]+ B\)|MISSING|SKIPPED.*|none) ==$' || true)
[[ -z $bad ]] || fail "a header does not match the documented shape: $bad"
[[ -s $ROOT/err ]] && fail "main wrote to stderr: $(cat "$ROOT/err")"

# --- 2. topic roles --------------------------------------------------------------------------------
rr platform
[[ $RC == 0 ]] || fail "platform exited $RC"
contains "$O" 'STATE-PLATFORM-MARKER' 'platform: STATE.md'
contains "$O" 'PLAT-NEW-BLOCK' 'platform: the newest RESUME block of its HANDOFF.md'
not_contains "$O" 'PLAT-OLD-BLOCK' 'platform: an older RESUME block is not printed'
contains "$O" 'PLAT-UPDATE-LINE' 'platform: its update lines'
contains "$O" 'SUCCESSOR-PLATFORM-MARKER' 'platform: a successor handover newer than STATE.md is printed'
contains "$O" 'PRIME-PLATFORM-MARKER' 'platform: PRIME-platform.md'
contains "$O" '## 1. Binding' 'platform: PROGRAM.md section 1 heading'
contains "$O" '## 3. Topics' 'platform: PROGRAM.md section 3 heading'
not_contains "$O" 'ONE-BODY' 'platform: headings only, no section body'
not_contains "$O" '## 4. Sub-controllers' 'platform: section 4 is not a heading slice'
not_contains "$O" '## 0. Why' 'platform: section 0 is not a heading slice'
contains "$O" 'S8-LINE-60' 'platform: the section 8 tail'
not_contains "$O" 'S8-LINE-20' 'platform: only 40 lines of section 8'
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
contains "$O" 'S8-LINE-60' 'a registered role still reads the rest after missing files'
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
contains "$O" 'S8-LINE-60' 'project role: the rest of the read still happens'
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
for slice in 'PRIME' 'newest RESUME HERE block' 'section 8 tail' "last 3 sections"; do
  grep -qE "\[$slice.*\] MISSING ==" "$O" || fail "main: no MISSING header for $slice"
done
contains "$O" 'commit-subject-10' 'main: the git slice is still printed when the state files are missing'
# a handover file without any RESUME block is MISSING, not an error
printf 'no block here\n' > "$EMPTY/HANDOFF.md"
env RESUME_READ_STATE="$EMPTY" RESUME_READ_REPO="$ROOT/repo" bash "$SCRIPT" main > "$O" 2> "$ROOT/err"
contains "$O" "no '## RESUME HERE #N' heading)] MISSING ==" 'a HANDOFF.md without a RESUME block says so'

# --- 4. caps and the truncation marker --------------------------------------------------------------
{ printf 'HEADPART-'; printf 'x%.0s' $(seq 1 150); printf '_TAILPART\n'; } > "$PROG/PRIME-main-controller.md"
size=$(wc -c < "$PROG/PRIME-main-controller.md" | tr -d ' ')
rr main RESUME_READ_CAP_PRIME=50
contains "$O" "[PRIME] ($size B, cap 50 B) ==" 'the header carries the real size and the cap'
contains "$O" 'HEADPART' 'a head slice keeps its start'
not_contains "$O" 'TAILPART' 'a head slice is cut at the cap'
contains "$O" "[... TRUNCATED: $((size - 50)) B omitted after the first 50 B (cap)" 'the cut is marked visibly'
rr main RESUME_READ_CAP_SECTION8=60
contains "$O" 'S8-LINE-60' 'a tail slice keeps its newest end'
not_contains "$O" 'S8-LINE-21' 'a tail slice is cut at the cap'
contains "$O" 'TRUNCATED: the first' 'the tail cut is marked visibly'
rr main RESUME_READ_CAP_BLOCK=40 RESUME_READ_CAP_UPDATES=30
contains "$O" "RESUME HERE #2 block" 'a capped block keeps its header'
contains "$O" 'TRUNCATED' 'a capped block is marked'
rr main RESUME_READ_CAP_PRIME=100000
[[ $(grep -c 'TAILPART' "$O") == 1 ]] || fail 'a slice under its cap is not printed whole'
# The caps are CONFIGURATION, so a host sets them in controller.local.env instead
# of exporting them: this read loads the layered config (it used to read literals
# inline). Without the load the cap stayed 3000 and the slice was not cut at 50.
mkdir -p "$ROOT/host"
printf 'RESUME_READ_CAP_PRIME=50\n' > "$ROOT/host/controller.local.env"
rr main CONTROLLER_HOME="$ROOT/host"
contains "$O" "[PRIME] ($size B, cap 50 B) ==" 'a cap from controller.local.env is applied'
not_contains "$O" 'TAILPART' 'the host-configured cap cuts the slice'

# --- 5. programme directory override, exit 2, read-only ----------------------------------------------
mkdir -p "$STATE/PROGRAM-OTHER"
printf 'OTHER-PRIME\n' > "$STATE/PROGRAM-OTHER/PRIME-main-controller.md"
before=$(tree_sum)   # no fixture changes from here on: everything below must leave the trees as they are
rr main RESUME_READ_PROGRAM=PROGRAM-OTHER
contains "$O" 'OTHER-PRIME' 'RESUME_READ_PROGRAM selects the programme directory'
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
# default caps of every role must sum within RESUME_READ_TOTAL (26500 B) and a real read must stay
# under it. The numbers are read from the committed default set (`.env.controller`), which is the
# one place a default may live since the config sweep; a copy here would drift silently.
defaults() { # defaults <SLICE>...: the committed default of each cap
  local name
  for name in "$@"; do
    awk -F= -v n="RESUME_READ_$name" '$1 == n { print $2; exit }' "$CONTROLLER_DIR/.env.controller"
  done
}
caps_main="$(defaults CAP_PRIME CAP_BLOCK CAP_UPDATES CAP_SECTION8 CAP_DECISIONS CAP_GIT)"
# A topic's slices are the seven below PLUS the DECISIONS slice when the file exists, so the
# widest shape has to count it: leaving it out let a cap that is printed on every read of a
# tree with DECISIONS.md (the common case) go unmeasured here.
caps_topic="$(defaults CAP_STATE CAP_BLOCK CAP_UPDATES CAP_SUCCESSOR CAP_PRIME CAP_HEADINGS CAP_SECTION8 CAP_DECISION_FILE)"
caps_plain="$(defaults CAP_STATE CAP_SUCCESSOR CAP_PRIME CAP_HEADINGS CAP_SECTION8 CAP_DECISION_FILE)"
TOTAL=$(defaults TOTAL)
CAP_STATE_WANTED=$(defaults CAP_STATE)
[[ $TOTAL =~ ^[0-9]+$ ]] || fail "RESUME_READ_TOTAL is not a number: $TOTAL"
(( TOTAL > 0 )) || fail "RESUME_READ_TOTAL is not positive: $TOTAL"
(( TOTAL <= 27000 )) || fail "the output budget must stay under the 30,000-character inline limit: $TOTAL"
# (the three role shapes: main, the widest topic, and the plain topic without a HANDOFF slice)
# The invariant is the one the runtime promises: what a role PRINTS fits the budget. A shape
# whose written caps exceed it is legal and is scaled proportionally by fit_caps (the widest
# topic shape does exactly that when a DECISIONS.md is present: the operator's 15000 B STATE
# cap plus a 4000 B decision slice cannot both fit 26500). Asserting the raw sum instead made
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
[[ ${bytes//[[:space:]]/} -le 26000 ]] || fail "the main read is $bytes B, over the output budget"
{ printf '## Now\n'; printf 'state-line-%s-aaaaaaaaaaaaaaaa\n' $(seq 1 1200); } > "$STATE/platform/STATE.md"
rr platform
[[ $RC == 0 ]] || fail 'platform failed on a large STATE.md'
bytes=$(wc -c < "$O")
[[ ${bytes//[[:space:]]/} -le 26000 ]] || fail "the platform read is $bytes B, over the output budget"
# the one-line STATE.md warning: it names the real size and the cap the owner has to fit
[[ $(grep -c 'WARN STATE.md is' "$O") == 1 ]] || fail 'an oversized STATE.md does not get exactly one WARN line'
grep -E '^WARN STATE\.md is [0-9]+ B, cap [0-9]+ B: shorten it' "$O" > /dev/null \
  || fail "the STATE.md WARN line does not carry the size, the cap and the instruction: $(grep 'WARN STATE' "$O")"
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

echo 'PASS resume-read: slices per role, caps, MISSING, successor-newer rule, exit 2, read-only'
