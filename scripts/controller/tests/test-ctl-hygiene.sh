#!/usr/bin/env bash
# Tests for ctl-hygiene.sh. Every tree is a fake one under a temporary root; "today" is pinned, so no result depends on the
# clock, the host or the real controller state.
set -uo pipefail
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
HYG=${CTL_HYGIENE_SCRIPT:-$SCRIPT_DIR/../ctl-hygiene.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-hygiene-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
TODAY=2026-11-24

new_tree() {
  # $1 name; sets T, M (memory dir), S (state dir), R (a git repository holding the tracked backlogs)
  T=$ROOT/$1; M=$T/memory; S=$T/state; R=$T/repo
  mkdir -p "$M" "$S/handovers" "$R" "$T/home"
  git -C "$R" -c init.defaultBranch=main init -q || fail 'git init'
}
hyg() {
  # hyg; sets RC, the report is $ROOT/out, stderr $ROOT/err
  env -i HOME="$T/home" PATH="$PATH" HYGIENE_MEMORY_DIR="$M" HYGIENE_STATE_DIR="$S" HYGIENE_REPO="$R" HYGIENE_TODAY="$TODAY" \
    bash "$HYG" > "$ROOT/out" 2> "$ROOT/err"
  RC=$?
  [[ $RC == 0 ]] || { cat "$ROOT/out" "$ROOT/err" >&2; fail "ctl-hygiene.sh must always exit 0, got $RC"; }
  [[ ! -s $ROOT/err ]] || { cat "$ROOT/err" >&2; fail 'ctl-hygiene.sh wrote to stderr'; }
}
has() { grep -qE -- "^HYGIENE $1" "$ROOT/out" || { cat "$ROOT/out" >&2; fail "$2 (missing /$1/)"; }; }
lacks() { ! grep -qE -- "^HYGIENE $1" "$ROOT/out" || { cat "$ROOT/out" >&2; fail "$2 (unexpected /$1/)"; }; }
silent() { [[ ! -s $ROOT/out ]] || { cat "$ROOT/out" >&2; fail "$1: wanted no findings"; }; }

# n_bytes N: N ASCII bytes ending in a newline (one line).
n_bytes() { printf '%*s' "$(( $1 - 1 ))" '' | tr ' ' a; printf '\n'; }
# n_lines N: N short lines.
n_lines() { local i; for (( i = 1; i <= $1; i++ )); do printf 'line %s\n' "$i"; done; }
# authority_cap <SLICE> <ROLE> <DECISIONS:0|1>: the EFFECTIVE cap `ctl-compact.py` computes (AGC-71/T1).
# The checker must ask the ONE authority, not re-derive a literal: a literal here is exactly the
# drift D3 records (a 9,000 B constant against a 4,000 B cap).
authority_cap() {
  python3 -I - "$SCRIPT_DIR/../ctl-compact.py" "$SCRIPT_DIR/../.env.controller" "$1" "$2" "$3" <<'PY'
import importlib.util
import pathlib
import sys

compact_path, defaults, name, role, decisions = sys.argv[1:6]
spec = importlib.util.spec_from_file_location("ctl_compact_hygiene_probe", compact_path)
module = importlib.util.module_from_spec(spec)
sys.modules["ctl_compact_hygiene_probe"] = module
spec.loader.exec_module(module)
config = module.read_geometry_config(pathlib.Path(defaults))
print(module.effective_cap(name, role, decisions == "1", config))
PY
}

# --- a quiet tree and a missing tree are both silent
new_tree quiet
{ n_lines 3; printf -- '- [x](x.md) fine, 2026-11-24 TEMPORARY\n'; } > "$M/MEMORY.md"; : > "$M/x.md"
mkdir -p "$S/main"; printf 'x\n' > "$S/main/STATE.md"
printf '## RESUME HERE #1\n## RESUME HERE #2\n' > "$S/main/HANDOFF.md"
hyg; silent 'a tree inside every threshold'
new_tree missing; rmdir "$M" "$S/handovers"
hyg; silent 'absent files are skipped'

# --- M1 size and lines, at the threshold and one above
new_tree m1
n_bytes 12288 > "$M/MEMORY.md"; hyg; lacks 'M1' '12288 B is at the threshold'
n_bytes 12289 > "$M/MEMORY.md"; hyg; has "M1 $M/MEMORY.md: 12289 B \\(threshold 12288 B WARN\\)" '12289 B is one above'
n_lines 70 > "$M/MEMORY.md"; hyg; lacks 'M1' '70 lines is at the threshold'
n_lines 71 > "$M/MEMORY.md"; hyg; has "M1 $M/MEMORY.md: 71 lines \\(threshold 70 lines WARN\\)" '71 lines is one above'
n_lines 150 > "$M/MEMORY.md"; hyg; has 'M1 .*: 150 lines \(threshold 70 lines WARN\)' '150 lines is still only a WARN'; lacks 'M1 .*ALERT' '150 lines is no ALERT'
n_lines 151 > "$M/MEMORY.md"; hyg; has 'M1 .*: 151 lines \(threshold 150 lines ALERT' '151 lines is an ALERT'; lacks 'M1 .*70 lines WARN' 'an ALERT replaces the WARN line count'
printf 'one\ntwo' > "$M/MEMORY.md"; hyg; silent 'a last line without a newline counts as a line, not as a finding'

# --- M2 stale marker: 3 days is fine, 4 is not; undated; each keyword; first date wins; other casing and a future date are quiet
new_tree m2
cat > "$M/MEMORY.md" <<'MD'
- IN PROGRESS 2026-11-21 three days old
- IN PROGRESS 2026-11-20 four days old
- CURRENT 2026-11-05 old
- TEMPORARY until 2026-11-01 old, then 2026-11-24 fresh
- TEMPORARY with no date at all
- Current state heading in a normal casing 2026-01-01
- IN PROGRESS 2026-12-30 in the future
- CURRENT 2026-13-31 not a calendar date
MD
hyg
lacks 'M2 .*:1:' 'exactly 3 days old is not stale'
has "M2 $M/MEMORY.md:2: 2026-11-20 is 4 days old \\(threshold 3 days\\)" '4 days old is stale'
has "M2 $M/MEMORY.md:3: 2026-11-05 is 19 days old" 'CURRENT marker'
has "M2 $M/MEMORY.md:4: 2026-11-01 is 23 days old" 'the FIRST date on the line decides'
has "M2 $M/MEMORY.md:5: undated marker line" 'a marker line with no date is reported as undated'
lacks 'M2 .*:6:' 'a line in another casing is not a marker'
lacks 'M2 .*:7:' 'a future date is not stale'
has "M2 $M/MEMORY.md:8: undated marker line" 'an impossible date is undated, not a crash'

# --- M3 dead link
new_tree m3
printf -- '- [ok](here.md) [gone](gone.md) [site](https://example.invalid/page.md) [sub](dir/x.md)\n' > "$M/MEMORY.md"; : > "$M/here.md"
hyg
has "M3 $M/MEMORY.md:1: dead link gone.md" 'a missing target is reported'
lacks 'M3 .*here.md' 'an existing target is fine'
[[ $(grep -c '^HYGIENE M3' "$ROOT/out") == 1 ]] || { cat "$ROOT/out" >&2; fail 'only the bare-name .md target is checked'; }

# --- H1 blocks: 2 is fine, 3 is not; UPDATE blocks (edge) count and their (#N ...) lines do not; every file in the list
new_tree h1
blocks() { local i; for (( i = 1; i <= $1; i++ )); do printf '## RESUME HERE #%s (2026-11-24)\nbody (#%s later)\n' "$i" "$i"; done; }
mkdir -p "$S/main"; printf 'x\n' > "$S/main/STATE.md"
blocks 2 > "$S/main/HANDOFF.md"; hyg; lacks 'H1' 'two blocks are at the threshold'
blocks 3 > "$S/main/HANDOFF.md"; hyg
has "H1 state/main/HANDOFF.md: 3 blocks \\(threshold 2; archive the older ones to state/archive/main-$TODAY/\\)" 'three blocks in main handoff (CTL-163: it lives beside its STATE.md)'
mkdir -p "$S/platform" "$S/edge" "$S/assay" "$S/core" "$S/hostobs" "$S/rollback" "$S/freshrole"
blocks 2 > "$S/platform/HANDOFF.md"; printf '## UPDATE 2026-11-24 a\n(#1 x)\n## UPDATE 2026-11-24 b\n(#2 x)\n## UPDATE 2026-11-24 c\n' > "$S/edge/HANDOVER.md"
blocks 5 > "$S/assay/HANDOFF.md"
printf '## RESUME HERE\nno number\n## RESUME HERE #1\n## UPDATE x\n' > "$S/core/STATE.md"
blocks 3 > "$S/hostobs/STATE.md"; blocks 4 > "$S/platform/STATE.md"; blocks 3 > "$S/rollback/STATE.md"; blocks 3 > "$S/edge/STATE.md"; blocks 3 > "$S/assay/STATE.md"; blocks 3 > "$S/freshrole/STATE.md"
hyg
lacks 'H1 state/platform/HANDOFF.md' 'platform handoff with two blocks'
has 'H1 state/edge/HANDOVER.md: 3 blocks \(threshold 2; archive the older ones to state/archive/edge-' 'three UPDATE blocks in edge/HANDOVER.md'
has 'H1 state/assay/HANDOFF.md: 5 blocks' 'assay handoff'
lacks 'H1 state/core/STATE.md' 'a RESUME HERE line with no #N does not start a block'
for f in hostobs/STATE.md platform/STATE.md rollback/STATE.md edge/STATE.md assay/STATE.md freshrole/STATE.md; do has "H1 state/$f: " "STATE file $f"; done

# --- H2 size
new_tree h2
mkdir -p "$S/main"; printf 'x\n' > "$S/main/STATE.md"
n_bytes 24576 > "$S/main/HANDOFF.md"; hyg; lacks 'H2' '24576 B is at the threshold'
n_bytes 24577 > "$S/main/HANDOFF.md"; hyg; has 'H2 state/main/HANDOFF.md: 24577 B \(threshold 24576 B under manual maintenance, not a read cap\)' '24577 B is one above'
n_bytes 24577 > "$S/stray.md"; rm "$S/main/HANDOFF.md"; hyg; silent 'only the listed files are measured'

# --- S1 stale successor
new_tree s1
mkdir -p "$S/platform" "$S/assay"
: > "$S/platform/STATE.md"; : > "$S/handovers/vbpub-platform-successor.md"
touch -d @1700000000 "$S/handovers/vbpub-platform-successor.md"; touch -d @$((1700000000 + 86400)) "$S/platform/STATE.md"
hyg; lacks 'S1' 'a successor exactly 24 h behind STATE.md is at the threshold'
touch -d @$((1700000000 + 86401)) "$S/platform/STATE.md"
hyg; has 'S1 state/handovers/vbpub-platform-successor.md: 24.0 h older than state/platform/STATE.md \(threshold 24 h\)' '24 h plus 1 s is stale'
touch -d @$((1700000000 + 3 * 86400)) "$S/platform/STATE.md"; touch -d @$((1700000000 + 3 * 86400)) "$S/handovers/vbpub-platform-successor.md"
hyg; lacks 'S1' 'a refreshed successor is quiet'
: > "$S/handovers/vbpub-assay-successor.md"; hyg
has 'S1 state/handovers/vbpub-assay-successor.md: not-a-programme-controller' \
  'a successor with no STATE.md is not a registered project role'
mkdir -p "$S/freshrole"; : > "$S/freshrole/STATE.md"
: > "$S/handovers/vbpub-freshrole-successor.md"
touch -d @1700000000 "$S/handovers/vbpub-freshrole-successor.md"; touch -d @$((1700000000 + 86401)) "$S/freshrole/STATE.md"
mkdir -p "$ROOT/outside-role"; : > "$ROOT/outside-role/STATE.md"
ln -s "$ROOT/outside-role" "$S/linked-role"
: > "$S/handovers/vbpub-linked-role-successor.md"
: > "$S/handovers/vbpub-03-successor.md"; : > "$S/handovers/notes.md"; mkdir "$S/handovers/sub"
hyg
has 'S1 state/handovers/vbpub-freshrole-successor.md: 24.0 h older than state/freshrole/STATE.md' \
  'a new STATE.md-derived role is accepted by the successor scan'
has 'S1 state/handovers/vbpub-linked-role-successor.md: not-a-programme-controller' \
  'a symlinked role directory does not register an outside STATE.md for hygiene'
lacks 'S1 .*24.0 h older than state/linked-role/STATE.md' 'the symlinked STATE.md is not used as a successor baseline'
has 'S1 state/handovers/vbpub-03-successor.md: not-a-programme-controller' 'a numbered successor is not a programme controller'
has 'S1 state/handovers/notes.md: not-a-programme-controller' 'any other file is reported'
# The fixed count below sees the findings THIS tree produces. It runs before the CTL-163(2) cases
# that follow, because those add two findings of their own.
[[ $(grep -c '^HYGIENE S1' "$ROOT/out") == 5 ]] || { cat "$ROOT/out" >&2; fail 'the findings should include the unregistered symlink successor'; }
# CTL-163 item 2: `main` is a programme controller when it HAS a STATE.md, like any role.
# `controller_roles` used to skip it by name and `role_roots` prepended it by hand, so the same
# exception lived in two functions. The witness is an ASSERTION ABOUT A successor, not about the
# list: a main with a STATE.md makes `vbpub-main-successor.md` a programme file, and one without
# leaves it "not a programme controller" (the negative half, first).
: > "$S/handovers/vbpub-main-successor.md"
hyg
has 'S1 state/handovers/vbpub-main-successor.md: not-a-programme-controller' \
  'CTL-163(2): a main directory WITHOUT a STATE.md registers no programme controller'
mkdir -p "$S/main"; : > "$S/main/STATE.md"
touch -d @1700000000 "$S/handovers/vbpub-main-successor.md"; touch -d @$((1700000000 + 86401)) "$S/main/STATE.md"
hyg
has 'S1 state/handovers/vbpub-main-successor.md: 24.0 h older than state/main/STATE.md' \
  'CTL-163(2): a main WITH a STATE.md is scanned as a programme controller, same rule as every role'
lacks 'S1 state/handovers/vbpub-main-successor.md: not-a-programme-controller' \
  'CTL-163(2): a main with a STATE.md is never reported as unregistered'

# --- B1 closed backlog. entry <heading> <status line or ''> <total bytes>: an entry of exactly that size.
entry() {
  local LC_ALL=C body pad   # byte lengths, whatever the locale
  body=$1$'\n'
  [[ -z $2 ]] || body+=$2$'\n'
  pad=$(( $3 - ${#body} - 1 ))
  (( pad >= 0 )) || fail "entry too small for its text: $1"
  printf '%s' "$body"; printf '%*s' "$pad" '' | tr ' ' x; printf '\n'
}
track() { git -C "$R" add -- "$1" || fail "git add $1"; }
new_tree b1
mkdir -p "$R/tool"; BL=tool/KNOWN_ISSUES_TODO_BACKLOG.md
{ entry '## CTL-01 — closed' 'Status: DONE' 300; entry '## CTL-02 — open' 'Status: OPEN' 700; } > "$R/$BL"; track "$BL"
hyg; lacks 'B1' '30% closed is at the threshold'
{ entry '## CTL-01 — closed' 'Status: DONE' 301; entry '## CTL-02 — open' 'Status: OPEN' 699; } > "$R/$BL"
hyg; has "B1 $BL: 30% of 1000 B in 1 closed of 2 entries \\(threshold 30%\\)" '30.1% closed is one byte above'
# every closed word, in the Status shapes of the real backlogs; the first Status line decides; no Status line is open
{ i=0; for s in DONE FIXED CLOSED RESOLVED IMPLEMENTED SUPERSEDED WONTFIX; do i=$((i + 1)); entry "## CTL-$i — x" "**Status:** $s by CTL-37 (2026-11-24)" 100; done
  entry '## CTL-20 — first status wins' $'Status: OPEN\nStatus: FIXED' 600; entry '## CTL-21 — no status line' '' 600; } > "$R/$BL"
hyg; has "B1 $BL: 36% of 1900 B in 7 closed of 9 entries" 'all seven closed words count, an OPEN-first and a Status-less entry do not'
{ entry '## CTL-01 — a' '**Status: FIXED (v1)**' 100; entry '## CTL-02 — b' '**Status:** **WONTFIX**' 100; entry '## CTL-03 — c' '  Status OPEN' 100; entry '## CTL-04 — d' 'Status: SUPERSEDED-BY-X' 100; } > "$R/$BL"
hyg; has "B1 $BL: 50% of 400 B in 2 closed of 4 entries" 'bold Status shapes close; a colon-less OPEN and a value that is not exactly a closed word stay open'
# an entry runs to the next entry heading: sub-headings and a table row inside it are not entries
{ entry '## CTL-01 — closed' 'Status: DONE' 300; printf '### Why this\ntext\n## Open items at a glance (audited 2026-09-23)\n  - {id: B119, title: "x", type: feature}\n'; entry '## CTL-02 — open' '' 100; } > "$R/$BL"
hyg; has "B1 $BL: .* in 1 closed of 2 entries" 'sub-headings without an ID stay inside the entry they follow'
# a file that is not tracked, or not a backlog name, is not looked at
new_tree b1-untracked; mkdir -p "$R/tool"
entry '## CTL-01 — closed' 'Status: DONE' 300 > "$R/tool/KNOWN_ISSUES_TODO_BACKLOG.md"
entry '## CTL-01 — closed' 'Status: DONE' 300 > "$R/tool/NOTES.md"; track tool/NOTES.md
hyg; silent 'an untracked backlog and a tracked non-backlog are skipped'

# --- B1, R2-4: the heading shapes of the real assay and iobench backlogs
new_tree b1-real; mkdir -p "$R/assay/nyxloom-trove" "$R/libraries/iobench"
{ printf '# Assay backlog\n\n## Open items at a glance (audited 2026-09-23)\n\n  - {id: B119, title: "B110 P9: mutation evidence", type: feature, component: mutation}\n\n'
  entry '## B001 — a SQL/DDL adapter, and why PostgreSQL projects are the cheapest place to prove R2/R3' '**Status: DONE (v2.1.0, 2026-08-18) — merge ccf9ca55 "wave 3 -- P34/B001 source-oriented SQL/DDL adapter", on main.**' 2000
  printf '### Assay-owner disposition — authoritative over the original proposal below\n\n'
  entry '## B002 — still being carved' '**Status:** **CARVED and REVIEWED, wave 3, 2026-08-18 — implementation in' 1000; } > "$R/assay/nyxloom-trove/4-backlog.md"
{ entry '## IOB-BL-40 — 2026-11-08 fill-rate figures are invalid (FIXED, IB-FILL)' '' 1000
  entry '## IOB-BL-41 — Live acceptance of the IBX raw-partition safety boundary' '' 500; } > "$R/libraries/iobench/KNOWN_ISSUES_TODO_BACKLOG.md"
track assay/nyxloom-trove/4-backlog.md; track libraries/iobench/KNOWN_ISSUES_TODO_BACKLOG.md
hyg
has 'B1 assay/nyxloom-trove/4-backlog.md: [0-9]+% of [0-9]+ B in 1 closed of 2 entries' 'a B001-style heading is an entry (the old pattern saw none)'
has 'B1 libraries/iobench/KNOWN_ISSUES_TODO_BACKLOG.md: 66% of 1500 B in 1 closed of 2 entries' 'a status word in the heading parentheses closes an IOB-BL-style entry'
# a heading with no digit in its ID is not an entry; a heading with an ID and only a lowercase parenthesis is not closed
new_tree b1-ids; mkdir -p "$R/t"
{ entry '## README — what this is' 'Status: DONE' 500; entry '## CIU-9 — open (see fixed notes)' '' 500; entry '## CTL-5 — DONE claim was premature' 'Status: OPEN' 500; } > "$R/t/KNOWN_ISSUES_TODO_BACKLOG.md"; track t/KNOWN_ISSUES_TODO_BACKLOG.md
hyg; silent 'only an ID with a digit makes an entry; only a closed word INSIDE the heading parentheses closes one'
# a file with Status lines and no parsable entry is reported as unparsed; one with neither is silent
new_tree b1-unparsed; mkdir -p "$R/u" "$R/v"
printf '## Intro\nStatus: OPEN\nStatus: DONE\n' > "$R/u/KNOWN_ISSUES_TODO_BACKLOG.md"; printf '## Intro\nnothing\n' > "$R/v/KNOWN_ISSUES_TODO_BACKLOG.md"
track u/KNOWN_ISSUES_TODO_BACKLOG.md; track v/KNOWN_ISSUES_TODO_BACKLOG.md
hyg
has 'B1 u/KNOWN_ISSUES_TODO_BACKLOG.md: unparsed: 0 entries but 2 Status lines' 'unparsed file'
lacks 'B1 v/' 'a file with no entries and no Status lines is silent'
# no git repository at all: B1 is skipped, the other rules still run
new_tree b1-norepo; rm -rf "$R"; n_lines 71 > "$M/MEMORY.md"
hyg; has 'M1' 'M1 still runs without a repository'; lacks 'B1' 'B1 needs a repository'

# --- F5: a failing rule group becomes an `error` finding and the later groups still run; a bad date does not stop anything
new_tree rule-errors; n_lines 71 > "$M/MEMORY.md"; mkdir -p "$S/main"; printf 'x\n' > "$S/main/STATE.md"; blocks 3 > "$S/main/HANDOFF.md"
TODAY=not-a-date hyg
has 'error HYGIENE_TODAY: ValueError' 'a bad HYGIENE_TODAY is reported'; has 'M1 ' 'the rules still run after a bad date'; has 'H1 ' 'every rule group still runs'
if [[ $(id -u) != 0 ]]; then   # root reads a mode-000 directory anyway
  chmod 000 "$S/handovers"; hyg; chmod 755 "$S/handovers"
  has 'error S1: PermissionError \(threshold no exception\)' 'an unreadable handovers directory is an error finding'
  has 'H1 ' 'the groups before it ran'; lacks 'error B1' 'the group after it ran'
fi

# --- F1: every production default (state dir of the MAIN checkout from a linked worktree, memory dir under HOME)
new_tree defaults
git -C "$R" -c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -q --allow-empty -m x || fail 'git commit'
git -C "$R" worktree add -q --detach "$T/wt" || fail 'git worktree add'
mkdir -p "$R/.controller-state" "$R/.controller-state/main" "$T/home/.claude/projects/-workspaces-vbpub/memory"
printf 'x\n' > "$R/.controller-state/main/STATE.md"
blocks 3 > "$R/.controller-state/main/HANDOFF.md"; n_lines 71 > "$T/home/.claude/projects/-workspaces-vbpub/memory/MEMORY.md"
env -i HOME="$T/home" PATH="$PATH" HYGIENE_REPO="$T/wt" HYGIENE_TODAY="$TODAY" bash "$HYG" > "$ROOT/out" 2> "$ROOT/err"
has 'H1 .controller-state/main/HANDOFF.md: 3 blocks' 'run from a linked worktree it reads the main checkout state'
has "M1 $T/home/.claude/projects/-workspaces-vbpub/memory/MEMORY.md: 71 lines" 'the memory directory defaults to the one under HOME'

# --- D1, D2, D3: decisions outlive state (DECISION-decisions-vs-state-20261214.md)
# An entry is `## <ID> <title>` (an id like DEC-001: letters, a hyphen, digits), a `status:` line
# and an `implemented-in:` line. The D rules report over-share and staleness; they never move anything.
new_tree decisions; mkdir -p "$S/agctl"; : > "$S/agctl/STATE.md"
# D1's threshold is the READER's EFFECTIVE cap, not a literal and not the DECLARED value: a topic
# with a DECISIONS.md spends the 4,000 B decision share, so every other cap is SCALED down
# (measured 2026-12-18: DECISION_FILE 4,000 -> 3,500). A file reported fine at 4,000 was already
# being cut by every successor read -- the defect D1 exists to catch, one level deeper than before.
read_cap=$(awk -F= '$1 == "RESUME_READ_CAP_DECISION_FILE" { print $2; exit }' "$SCRIPT_DIR/../.env.controller")
[[ $read_cap =~ ^[0-9]+$ ]] || fail "RESUME_READ_CAP_DECISION_FILE is not a number: $read_cap"
eff_cap=$(authority_cap decision_file agctl 1)
[[ $eff_cap =~ ^[0-9]+$ ]] || fail "ctl-compact.py did not answer an effective decision cap: $eff_cap"
(( eff_cap < read_cap )) || fail "the effective decision cap ($eff_cap) is not below the declared one ($read_cap): scaling is broken"
# The exact boundary of the EFFECTIVE cap: at cap is quiet, one byte over is a finding. The entry
# header counts, so the padding is chosen to make the WHOLE file land on the number.
dec_head=$'## DEC-001 — still binding, no date\nstatus: binding\n'
dec_head_bytes=$(printf '%s' "$dec_head" | wc -c | tr -d '[:space:]')
# D1: a live decision file past its share budget, all entries still binding and undated.
{ printf '%s' "$dec_head"; n_bytes $((eff_cap - dec_head_bytes + 1)); } > "$S/agctl/DECISIONS.md"
hyg
has 'D1 state/agctl/DECISIONS.md: [0-9]+ B live decisions' \
  'a live decision file past its share budget (the effective reader cap, not a literal)'
# ... and at the EFFECTIVE cap is quiet: the threshold is the READ CUT after scaling.
{ printf '%s' "$dec_head"; n_bytes $((eff_cap - dec_head_bytes)); } > "$S/agctl/DECISIONS.md"
hyg; lacks 'D1 ' 'a decision file at its effective (scaled) cap is quiet'
{ printf '%s' "$dec_head"; n_bytes $((read_cap + 2000)); } > "$S/agctl/DECISIONS.md"
hyg
has 'D2 state/agctl/DECISIONS.md#DEC-001: still binding, no date' 'an undated binding entry is a question'
# AGC-60: D1's message names the DISPOSITION and the VERB, and the two causes are different work.
# An entry that retired ITSELF can be rotated whole by the tool; an entry that is only OLD cannot be
# rotated at all, because age is never a removal reason (DEC-001 §3.2) -- it may need folding into a
# tracked doc, or nothing. A single message naming DECISIONS-archive.md for both told a controller
# nothing about why the entry was over, and nothing in the tree read the file it named.
{ printf '## DEC-001 — still binding\nstatus: binding\n2026-11-01\n'
  printf '## DEC-002 — implemented in the reader\nstatus: binding\nimplemented-in: scripts/controller/ctl\n'
  n_bytes $((read_cap + 1000)); } > "$S/agctl/DECISIONS.md"
hyg
# D1 now states the SERVED share as well as the size (AGC-71/T3): an entry past the effective cap is
# not merely "large", a measured slice of it is unreachable by every successor read. The clause sits
# between the size and the threshold in the tool's own wording, so the assertion matches it rather
# than pretending the older "live decisions (threshold" shape still exists.
has "D1 state/agctl/DECISIONS.md: [0-9]+ B live decisions; .* NOT served \\(threshold [0-9]+ B, effective .* cap for this role; retire-class entries present \\(DEC-002\\): 'ctl decisions archive <ID>" \
  'a retired entry names the verb and the id it can rotate'
lacks 'D1 .*age is never a reason' 'a retired entry is not described as merely old'
# ... and D1 REPORTS that entry without acting on it: no archive appears and the file keeps its bytes.
before_dec=$(cksum < "$S/agctl/DECISIONS.md")
hyg
has 'D1 .*retire-class entries present \(DEC-002\)' 'D1 reports the retired entry it may not rotate'
[[ $(cksum < "$S/agctl/DECISIONS.md") == "$before_dec" ]] || fail 'D1 changed the decision file it reports'
[[ ! -e $S/agctl/DECISIONS-archive.md ]] || fail 'D1 created the archive: the notifier must stay report-only'
{ printf '## DEC-001 — still old and still binding\nstatus: binding\n2026-11-01\n'; n_bytes $((read_cap + 1000)); } > "$S/agctl/DECISIONS.md"
hyg
has 'D1 .*age is never a reason' 'an entry that is only old is told age is never a reason'
has "D1 .*'ctl decisions' reports which" 'the old-only message still names the verb, as the report'
lacks "D1 .*ctl decisions archive <ID>" 'no retired entry: the message does not offer a rotation'
# D2 happy path: an implemented-in path and an old entry that is NOT still binding are both quiet.
{ printf '## DEC-002 — implemented\nstatus: binding\nimplemented-in: scripts/controller/ctl\n'
  printf '## DEC-003 — revoked long ago\nstatus: revoked\n2020-01-01\n'; } > "$S/agctl/DECISIONS.md"
hyg; lacks 'D1 ' 'a small decision file is quiet'; lacks 'D2 ' 'implemented and revoked entries are quiet'
# D2 stale: a still-binding, dated, old entry is reported with its age.
{ printf '## DEC-004 — old but still binding\nstatus: binding\n2020-01-01\n'; } > "$S/agctl/DECISIONS.md"
hyg; has 'D2 state/agctl/DECISIONS.md#DEC-004: still binding, first dated 2020-01-01 \(' 'an old binding entry is a question, never a removal'
# D3: a STATE section that declares itself a decision, with no entry in the decision file.
printf '## Decisions (binding)\n- never push without a lane\n' > "$S/agctl/STATE.md"
hyg; has 'D3 state/agctl/STATE.md:1: decision section with no decision-file entry' 'a decision section that is not in the file'
# D3 quiet: the same section, now citing an entry that exists in the decision file.
printf '## Decisions (binding)\n- DEC-004: never push without a lane\n' > "$S/agctl/STATE.md"
hyg; lacks 'D3 ' 'a section citing a decision entry is a pointer, not a record'
# D3 quiet: ordinary prose that merely uses "never"/"must not" is not a decision section.
printf '## 2026-12-14 incident\n- the probe never returned; we must not use that socket\n' > "$S/agctl/STATE.md"
hyg; lacks 'D3 ' 'a heading that does not declare a decision is quiet, whatever the body says'
# D3 quiet (HA-48, 2026-12-29): a long boundary heading that merely MENTIONS the decision word in
# its prose is not a decision section -- the old DECLARES regex matched it anywhere on the line,
# which named 7 of 9 live harness-audit event sections as decision sections. The rule is
# ctl-compact.DECISION_HEADING (authority) so the warning and D3 cannot drift.
printf '## 2026-12-29T05:23Z — #146 boundary: STATE fold kept all sections (rotate refused: #130 declares a binding decision)\n' > "$S/agctl/STATE.md"
hyg; lacks 'D3 ' 'a boundary heading that mentions a decision word is not a decision section'
printf '## 2026-12-29T04:10Z — #133 boundary: all agents merged+pushed; DECISIONS folded 5 seq 91\n' > "$S/agctl/STATE.md"
hyg; lacks 'D3 ' 'a boundary heading mentioning DECISIONS mid-line is not a decision section'
# D3 still fires on the real leading-name and parenthetical forms.
printf '## BINDING deployment rule\n- keep signed images only\n' > "$S/agctl/STATE.md"
hyg; has 'D3 state/agctl/STATE.md:1: decision section with no decision-file entry' 'a BINDING-named heading still declares a decision'
printf '## Boundary (DECIDED, U1 accepted)\n- choice recorded\n' > "$S/agctl/STATE.md"
hyg; has 'D3 state/agctl/STATE.md:1: decision section with no decision-file entry' 'a parenthetical DECIDED still declares a decision'
# D3/D1 quiet for a topic with no DECISIONS.md and no decision section, but D-rules still see the main dir.
rm -f "$S/agctl/DECISIONS.md"; printf '## 2026-12-14 events only\n' > "$S/agctl/STATE.md"
hyg; lacks 'D1 ' 'no decision file, nothing to report'; lacks 'D2 ' 'no decision file, nothing to report'

# --- the script changes nothing it reads
new_tree readonly; mkdir -p "$S/platform" "$S/main"; printf 'x\n' > "$S/main/STATE.md"
n_lines 80 > "$M/MEMORY.md"; blocks 5 > "$S/main/HANDOFF.md"; blocks 3 > "$S/platform/STATE.md"; : > "$S/handovers/x.md"
before=$(find "$M" "$S" -printf '%p %T@ %s\n' | sort)
hyg
[[ -s $ROOT/out ]] || fail 'the read-only fixture must produce findings'
[[ $(find "$M" "$S" -printf '%p %T@ %s\n' | sort) == "$before" ]] || fail 'ctl-hygiene.sh must not change, move or create anything it reads'

# --- the READ GEOMETRY of the files a successor's read SLICES (AGC-71/T3, D2/D3) -----------------
# Before AGC-71 this checker named plan.yaml ZERO times and compared STATE.md against a 24,576 B
# literal that is not a read cap at all (13,000 B passed while the reader's share was 13,125, and a
# 40 kB HANDOFF was red while the reader only ever takes its newest block). The P rules speak the
# READER's vocabulary instead: the bytes, the EFFECTIVE cap, and the share a successor receives.
new_tree readgeom
mkdir -p "$S/agctl"; : > "$S/agctl/STATE.md"
# P1: plan.yaml is REPORTED (it was mentioned zero times before this). CTL-163: main's plan is
# <state>/main/plan.yaml, the SAME place every role's plan lives -- `<state>/../plan.yaml` is gone.
mkdir -p "$S/main"; printf 'x\n' > "$S/main/STATE.md"
n_bytes 2000 > "$S/main/plan.yaml"
hyg; has 'P1 state/main/plan\.yaml: .*plan.yaml > effective cap 1500 B.*NOT served' \
  'a main plan past its read cap is reported'
# ... and inside its cap it says NOTHING (the notifier is quiet when all is well).
n_bytes 1200 > "$S/main/plan.yaml"
hyg; lacks 'P1' 'a main plan inside its cap is silent'
# A topic WITH a DECISIONS.md spends the decision share, so its own plan cap SCALES below its
# declared value. A 1,500 B plan is then INSIDE its declared cap and OUTSIDE the effective one -- the
# silent case this pair witnesses. CTL-190 retired two PROGRAM slices and the effective plan cap rose
# 1,312 -> 1,438, so the LITERAL is gone: the number is derived from the one authority, and what is
# pinned is the RELATIONSHIP the arms need (scaled, with the declared 1,500 strictly above it) rather
# than a byte count that moves for reasons unrelated to this defect.
plan_declared=$(awk -F= '$1 == "RESUME_READ_CAP_PLAN" { print $2; exit }' "$SCRIPT_DIR/../.env.controller")
plan_effective=$(authority_cap plan agctl 1)
[[ $plan_declared =~ ^[0-9]+$ && $plan_effective =~ ^[0-9]+$ ]] \
  || fail "the plan caps are not numbers: declared=$plan_declared effective=$plan_effective"
(( plan_declared > plan_effective )) \
  || fail "the effective plan cap ($plan_effective) is not below its declared cap ($plan_declared): the arm below cannot discriminate"
printf '## DEC-001 - a rule\nstatus: binding\n' > "$S/agctl/DECISIONS.md"
n_bytes 1500 > "$S/agctl/plan.yaml"
hyg; has 'P1 state/agctl/plan\.yaml: .*INSIDE its declared 1500 B cap.*NOT served' \
  'a plan inside its declared cap but outside the effective one is named'
# P2: STATE.md against the cap the reader applies (main has no STATE slice, so no main finding).
# The SCOPE is the assertion, not the number: the numbers move whenever STATE and BLOCK are
# re-split (they are ONE budget), so a literal here fails for a reason that is not this defect.
# CTL-190 moved them again (STATE 12,250 -> 13,424), and a fixed 12,500 B file fell INSIDE the new
# cap -- the over-arm went silent and the under-arm would have passed for the wrong reason. Both
# sizes are derived from the authority now, so the pair keeps straddling the cap it is about.
state_effective=$(authority_cap state agctl 1)
[[ $state_effective =~ ^[0-9]+$ ]] || fail "the effective state cap is not a number: $state_effective"
n_bytes $((state_effective + 1000)) > "$S/agctl/STATE.md"
hyg; has 'P2 state/agctl/STATE\.md: .*> effective cap [0-9]+ B' \
  'STATE is measured against the EFFECTIVE cap, not a 24,576 B literal'
n_bytes $((state_effective - 1000)) > "$S/agctl/STATE.md"
hyg; lacks 'P2' 'a STATE inside its effective cap is silent'
# P3: the NEWEST HANDOFF block, never the whole file. Same derivation, same reason.
block_effective=$(authority_cap block agctl 1)
[[ $block_effective =~ ^[0-9]+$ ]] || fail "the effective block cap is not a number: $block_effective"
# JUST OVER the effective cap, derived: the old literal (3,600 B) sat inside the raised 3,835 B cap
# and stopped discriminating, so the size must move with the cap or the arm goes quiet on a defect.
{ printf '## RESUME HERE #1\n'; n_bytes $((block_effective + 50)); } > "$S/agctl/HANDOFF.md"
hyg; has 'P3 state/agctl/HANDOFF\.md: .*newest RESUME HERE #1 block.*> effective cap [0-9]+ B' \
  'the newest HANDOFF block (effective), never the whole file (declared), is measured'
# THE WHOLE FILE IS NEVER THE SUBJECT (AGC-71): an OLD block far over the cap, with a SMALL newest
# block, is silent. A checker that measured the file instead of the newest block would report here.
{ printf '## RESUME HERE #0 (old)\n'; n_bytes $((block_effective * 2)); \
  printf '## RESUME HERE #1 (newest)\n'; n_bytes 400; } > "$S/agctl/HANDOFF.md"
hyg; lacks 'P3' 'P3 measures the NEWEST block, never the whole file (an old oversized block is silent)'
# ... and a newest block comfortably inside its own cap is silent as well.
{ printf '## RESUME HERE #1\n'; n_bytes $((block_effective - 500)); } > "$S/agctl/HANDOFF.md"
hyg; lacks 'P3' 'a HANDOFF block inside its cap is silent'
# CTL-163 (operator decision 2026-12-23): main's decisions are its OWN, at `<state>/main/DECISIONS.md`;
# the estate-wide root `operator-decisions.md` is frozen (`DECISIONS-FROZEN-ARCHIVE.md`), not live.
# D1 does NOT threshold either yet, and the reason is a FACT: main's read still takes the OLD slice
# lineup (no `decision_file` slice), so no effective cap exists to compare against. The checker asks
# the authority for that (`authority.slice_lineup`), so the day main's read shape becomes a topic's
# D1 measures this file with no edit here. This assertion pins the CURRENT truth, with the frozen
# archive and the old root file both silent, so the pair cannot pass by measuring a file nobody reads.
mkdir -p "$S/main"; printf 'x\n' > "$S/main/STATE.md"
n_bytes 9000 > "$S/main/DECISIONS.md"
n_bytes 9000 > "$S/DECISIONS-FROZEN-ARCHIVE.md"
hyg; lacks 'D1 state/main/DECISIONS\.md' 'main own decisions: no cap while main keeps the old read shape'
lacks 'D1 state/DECISIONS-FROZEN-ARCHIVE\.md' 'the frozen archive is NEVER thresholded'

# --- T4: hygiene resolves the SAME file the reader prints (AGC-71/D4) ------------------------------
# The measured defect: hygiene reported `.controller-state/cmru/STATE.md` at 144,558 B while
# resume-read.sh printed the registered session's 14,565 B STATE.md. Two tools naming one path and
# reading two files. The session index is the one rule both now resolve through.
new_tree sessionrow
mkdir -p "$S/cmru" "$S/sessions/sess-cmru"
printf 'cmru\tsess-cmru\n' > "$S/sessions/index.tsv"
n_bytes 200 > "$S/cmru/STATE.md"                 # central: frozen durable history, not what is read
n_bytes 20000 > "$S/sessions/sess-cmru/STATE.md" # session: what every successor actually receives
hyg
has 'P2 state/sessions/sess-cmru/STATE\.md: .*> effective cap [0-9]+ B' \
  'hygiene measures the session STATE the reader prints'
lacks 'P2 state/cmru/STATE\.md' 'hygiene does not report the central STATE nobody reads'
# AND THE SAME PATH: compare the path of hygiene's finding with the path the reader prints.
resume_out=$ROOT/resume-out
env RESUME_READ_STATE="$S" RESUME_READ_REPO="$R" bash "$SCRIPT_DIR/../resume-read.sh" cmru \
  > "$resume_out" 2> "$ROOT/resume-err" \
  || fail 'resume-read.sh refused a role its own STATE.md registers'
# THE FACT, NOT A FROZEN SPELLING. The header is `[STATE]` for a file within its cap and
# `[STATE -- served the NEWEST end (head/tail), omitted ... B]` once it is over one (CTL-156 made
# the header DIRECTIONAL). This fixture's session STATE is 20,000 B, so it is always the second
# form; the assertion pinned the first and went stale the day CTL-156 shipped (it did not fail then,
# because a small file still matched). What the test is FOR is that hygiene and the reader name ONE
# file, so it asserts the PATH and any `[STATE...]` marker.
grep -qE "^== $S/sessions/sess-cmru/STATE\.md \[STATE( -- [^]]*)?\]" "$resume_out" \
  || fail 'resume-read.sh did not print the session STATE (hygiene and the reader must name ONE file)'
hyg_path=$(grep -E '^HYGIENE P2 ' "$ROOT/out" | head -1 | sed -E 's/^HYGIENE P2 ([^:]*): .*/\1/')
[[ -n $hyg_path ]] || fail 'hygiene named no P2 path to compare against the reader'
[[ $S/${hyg_path#state/} == "$S/sessions/sess-cmru/STATE.md" ]] \
  || fail "hygiene ($hyg_path) and the reader ($S/sessions/sess-cmru/STATE.md) name different files"

echo 'PASS ctl-hygiene'
