#!/usr/bin/env bash
# shellcheck disable=SC2317  # helpers are invoked through variable assignments and the trap
# shellcheck disable=SC2329
# The session-directory contract's CONTAINMENT half (AGC-30 finding 8).
#
# The defect: the check used to compare TEXTUAL prefixes, so `../` parents and symlinks
# spelling the right prefix passed it and `mkdir -p` then wrote outside the session root.
# Every case here asserts on the RESOLVED path, because that is what gets created.
#
# The script is exercised in a THROWAWAY repo (a copy of the script under a fake repo
# root), so a case can never touch the real `.controller-state/sessions/`.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
UNDER_TEST=${CTL_SESSION_DIR_SCRIPT:-$SCRIPT_DIR/../ctl-session-dir.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-session-dir-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fails=0

# A fake repo: <root>/repo/scripts/controller/ctl-session-dir.sh, so REPO resolves to
# <root>/repo and the session root is <root>/repo/.controller-state/sessions.
FAKE=$ROOT/repo
mkdir -p -- "$FAKE/scripts/controller" "$FAKE/.controller-state/sessions"
cp -- "$UNDER_TEST" "$FAKE/scripts/controller/ctl-session-dir.sh"
chmod +x "$FAKE/scripts/controller/ctl-session-dir.sh"
sd=$FAKE/scripts/controller/ctl-session-dir.sh

ok()   { printf 'PASS %s\n' "$1"; }
bad()  { printf 'FAIL %s\n' "$1"; fails=$((fails + 1)); }

expect_ok() {  # <name> <expected-dir> <args...>
  local name=$1 expected=$2; shift 2
  local out
  if out=$("$sd" "$@" 2>&1) && [[ $out == "$expected" ]]; then
    ok "$name"
  else
    bad "$name (got: $(printf '%s' "$out" | tr '\n' ' '))"
  fi
}

expect_refused() {  # <name> <message-fragment> <args...>
  local name=$1 fragment=$2; shift 2
  local out rc=0
  out=$("$sd" "$@" 2>&1) || rc=$?
  if (( rc == 2 )) && [[ $out == *"$fragment"* ]]; then
    ok "$name"
  else
    bad "$name (rc=$rc, got: $(printf '%s' "$out" | tr '\n' ' '))"
  fi
}

# --- the ordinary case still works -------------------------------------------------
expect_ok 'a plain id resolves under the session root' \
  "$FAKE/.controller-state/sessions/plain" core --id plain
[[ -d $FAKE/.controller-state/sessions/plain/compact ]] \
  || bad 'the standard subdirs are created'

# --- the defect: textual prefix, real escape ---------------------------------------
expect_refused 'a PARENT component is refused, not just measured textually' \
  'is NOT under' core --id '../../escape'
[[ -d $ROOT/escape ]] && bad 'the parent-component escape actually created a directory'
rm -rf -- "$ROOT/escape"

CTL_SESSION_DIR="$FAKE/.controller-state/sessions/../../escape-env" \
  expect_refused 'CTL_SESSION_DIR with a parent component is refused too' \
    'is NOT under' core

# --- symlinks, both shapes ----------------------------------------------------------
# (a) a symlink whose target EXISTS and is outside the root: resolvable, and the
#     resolution is what makes the escape visible.
mkdir -p -- "$ROOT/outside"
ln -sfn "$ROOT/outside" "$FAKE/.controller-state/sessions/link-out"
expect_refused 'a SYMLINK to an outside directory is refused by its RESOLVED path' \
  'is NOT under' core --id link-out
# (b) a symlink whose target does NOT exist: `realpath -e` cannot resolve it, and it
#     must be refused BY NAME rather than fall through to a confusing mkdir.
ln -sfn "$ROOT/dangling-target" "$FAKE/.controller-state/sessions/link-dangling"
expect_refused 'a DANGLING symlink is refused rather than resolved as a plain name' \
  'is a SYMLINK' core --id link-dangling
[[ -d $FAKE/.controller-state/sessions/link-dangling ]] \
  && bad 'a dangling symlink was turned into a real directory'
rm -f -- "$FAKE/.controller-state/sessions/link-out" "$FAKE/.controller-state/sessions/link-dangling"

# --- names that are not plain directory names ---------------------------------------
expect_refused 'an id containing a slash is refused' \
  'not a plain directory name' core --id 'a/b'
# `..` RESOLVES (its parent exists), so the containment rule catches it first and
# names the resolved path -- a more useful message than "not a plain name", and the
# one an operator can act on.
expect_refused 'an id of .. is refused by its RESOLVED parent' \
  'is NOT under' core --id '..'
CTL_SESSION_DIR='relative/path' \
  expect_refused 'a relative CTL_SESSION_DIR is refused' \
    'must be absolute' core
expect_refused 'a role name with a slash is refused' \
  'plain role name is required' 'a/b'

# --- an EMPTY directory name cannot be built ---------------------------------------
expect_refused 'an empty --id is refused at the flag' '--id needs a value' core --id ''

# --- print-export reports the RESOLVED directory, not the caller's spelling ---------
out=$(cd "$ROOT" && CTL_SESSION_DIR="$FAKE/.controller-state/sessions/./norm" "$sd" core --print-export 2>&1)
if [[ $out == "export CTL_SESSION_DIR=$FAKE/.controller-state/sessions/norm"* ]]; then
  ok 'print-export emits the RESOLVED path'
else
  bad "print-export emitted the caller's spelling: $out"
fi

# --- a FRESH checkout has no sessions root yet (fixed 2026-12-18) -------------------
# `realpath -e` fails on a directory that does not exist, and this script's own `mkdir -p`
# is what creates it. The old parent resolution therefore refused the honest FIRST session
# of a fresh checkout -- the exact case a new controller hits -- while the escape cases
# still refused. Measured before the fix: the plain-id case below printed
# "cannot resolve the session dir ... a parent component does not exist".
FRESH=$ROOT/fresh
mkdir -p -- "$FRESH/scripts/controller"
cp -- "$UNDER_TEST" "$FRESH/scripts/controller/ctl-session-dir.sh"
chmod +x "$FRESH/scripts/controller/ctl-session-dir.sh"
out=$("$FRESH/scripts/controller/ctl-session-dir.sh" core --id first 2>&1)
if [[ $out == "$FRESH/.controller-state/sessions/first" && -d $FRESH/.controller-state/sessions/first/compact ]]; then
  ok 'a fresh checkout with NO sessions root resolves its first session'
else
  bad "a fresh checkout could not resolve its first session (got: $(printf '%s' "$out" | tr '\n' ' '))"
fi
# and the escape is still caught when the root does not exist either, which is the case
# the textual test used to wave through
rc=0
out=$("$FRESH/scripts/controller/ctl-session-dir.sh" core --id '../../fresh-escape' 2>&1) || rc=$?
if (( rc == 2 )) && [[ $out == *'is NOT under'* ]] && [[ ! -d $FRESH/fresh-escape ]]; then
  ok 'a parent-component escape is refused even with no sessions root'
else
  bad "a fresh-checkout escape was not refused (rc=$rc, got: $out)"
fi

# --- a SYMLINKED sessions ROOT accepts an honest child ------------------------------
# The root and the child must be measured the same way: comparing a RESOLVED child
# against an UNRESOLVED root refused every session under a benign symlinked root. Both
# sides are `realpath -m` now, so an honest child passes and lands under the REAL root.
SYM=$ROOT/symroot
mkdir -p -- "$SYM/real" "$SYM/repo/scripts/controller" "$SYM/repo/.controller-state"
cp -- "$UNDER_TEST" "$SYM/repo/scripts/controller/ctl-session-dir.sh"
chmod +x "$SYM/repo/scripts/controller/ctl-session-dir.sh"
ln -sfn "$SYM/real" "$SYM/repo/.controller-state/sessions"
out=$("$SYM/repo/scripts/controller/ctl-session-dir.sh" core --id honest 2>&1)
if [[ $out == "$SYM/real/honest" && -d $SYM/real/honest/compact ]]; then
  ok 'a symlinked sessions root accepts an honest child and creates it at the RESOLVED root'
else
  bad "a symlinked sessions root refused or misplaced an honest child (got: $(printf '%s' "$out" | tr '\n' ' '))"
fi
# ... while a `../` escape THROUGH that symlink is still refused, naming the real root
rc=0
out=$("$SYM/repo/scripts/controller/ctl-session-dir.sh" core --id '../../sym-escape' 2>&1) || rc=$?
if (( rc == 2 )) && [[ $out == *'is NOT under'* && $out == *"$SYM/real"* ]]; then
  ok 'an escape through the symlinked root is refused against the RESOLVED root'
else
  bad "an escape through the symlinked root was not refused against the resolved root (rc=$rc, got: $out)"
fi

# --- the STATE root override is deployed-only ---------------------------------------
# Regression witness: before the guard, an ambient override redirected a checkout run
# silently. The refusal names both the requested and checkout-derived roots.
OTHER=$ROOT/state-root
mkdir -p -- "$OTHER/.controller-state/sessions"
rc=0
out=$(CTL_SESSION_REPO=$OTHER "$sd" core --id ovr 2>&1) || rc=$?
if (( rc == 2 )) && [[ $out == *'REFUSED'* && $out == *"$OTHER"* && $out == *"$FAKE"* ]]; then
  ok 'a checkout run refuses CTL_SESSION_REPO and names both roots'
else
  bad "a checkout run did not refuse and identify both CTL_SESSION_REPO roots (rc=$rc, got: $out)"
fi
[[ ! -d $OTHER/.controller-state/sessions/ovr ]] || bad 'the refused checkout override created state under the ambient root'

# A deployed copy has sibling release markers and may intentionally point state back
# to the checkout; this is the supported consumer path, not a bypass used by tests.
DEPLOYED_VERSION=$ROOT/deployed/version
mkdir -p -- "$DEPLOYED_VERSION/bin"
printf 'test-version\n' > "$DEPLOYED_VERSION/VERSION"
printf 'test-manifest\n' > "$DEPLOYED_VERSION/MANIFEST.sha256"
cp -- "$UNDER_TEST" "$DEPLOYED_VERSION/bin/ctl-session-dir.sh"
deployed_sd=$DEPLOYED_VERSION/bin/ctl-session-dir.sh
out=$(CTL_SESSION_REPO=$OTHER "$deployed_sd" core --id ovr 2>&1)
if [[ $out == "$OTHER/.controller-state/sessions/ovr" ]]; then
  ok 'a deployed bin honors CTL_SESSION_REPO for checkout state'
else
  bad "the deployed CTL_SESSION_REPO was not honoured (got: $out)"
fi
if [[ -d $OTHER/.controller-state/sessions/ovr && ! -d $FAKE/.controller-state/sessions/ovr ]]; then
  ok 'the deployed override creates state under the named root'
else
  bad 'the deployed override did not move where the session directory is created'
fi

# --- CTL-163 item 1: this verb is the WRITER of the topic record the hook READS ---------
# `resolve_plan_role()` resolves a session's topic from the RECORDED `<sessions>/<session_id>/topic`
# when no env carrier is set -- the measured case on all 6 live panes. The hook's SessionStart note
# and its docstring both promise `ctl-session-dir.sh <topic>` writes that record, so a script that
# only created dirs made the documented recovery a lie: a controller could run the advertised
# command and still resolve NO topic at the next compaction.
#
# The record must be reachable by the id the HOOK asks for, so the DEFAULT id is the harness's
# `CLAUDE_CODE_SESSION_ID`. This case pins BOTH halves: the default id, and the file content.
REC=$ROOT/record
mkdir -p -- "$REC/scripts/controller"
cp -- "$UNDER_TEST" "$REC/scripts/controller/ctl-session-dir.sh"
chmod +x "$REC/scripts/controller/ctl-session-dir.sh"
out=$(CTL_SESSION_ID='' CLAUDE_CODE_SESSION_ID='9dc103db-e2e-4b7f-8c1a-000000000001' \
  "$REC/scripts/controller/ctl-session-dir.sh" harness-audit 2>&1) || bad 'a harness session id was refused'
if [[ $out == "$REC/.controller-state/sessions/9dc103db-e2e-4b7f-8c1a-000000000001" ]]; then
  ok 'the default id is the harness CLAUDE_CODE_SESSION_ID (the id the hook asks for)'
else
  bad "the default id is not the harness session id (got: $out)"
fi
recfile=$REC/.controller-state/sessions/9dc103db-e2e-4b7f-8c1a-000000000001/topic
if [[ -f $recfile && $(cat -- "$recfile") == harness-audit ]]; then
  ok 'the topic record is written at <sessions>/<session_id>/topic'
else
  bad "the topic record was not written/reachable at the harness session id (expected $recfile = harness-audit)"
fi
# A rerun must not churn the record (a session may call this repeatedly), and the mtime proves it.
before=$(stat -c %Y -- "$recfile")
CTL_SESSION_ID='' CLAUDE_CODE_SESSION_ID='9dc103db-e2e-4b7f-8c1a-000000000001' \
  "$REC/scripts/controller/ctl-session-dir.sh" harness-audit >/dev/null 2>&1
[[ $(stat -c %Y -- "$recfile") == "$before" ]] || bad 'a rerun rewrote an unchanged topic record'
# TOPIC-ONLY (2026-12-28): the writer creates ONLY `topic`; it never writes a legacy `role` file.
if [[ ! -e $REC/.controller-state/sessions/9dc103db-e2e-4b7f-8c1a-000000000001/role ]]; then
  ok 'the writer records ONLY topic (no legacy role marker is created)'
else
  bad 'ctl-session-dir.sh still wrote a legacy role marker'
fi
# A role the hook would SKIP (its ROLE_NAME_RE refuses a path) must not be written as though it
# were recorded: a record the reader refuses is worse than none, because it looks like one.
"$REC/scripts/controller/ctl-session-dir.sh" '..escape' --id pathrole >/dev/null 2>&1
[[ ! -e $REC/.controller-state/sessions/pathrole/topic ]] \
  || bad 'a role name the hook would refuse was recorded anyway'

# --- CTL-227: a fresh session directory is REGISTERED in sessions/index.tsv at creation -----
# Without this writer `ctl compact --self` resolved write_base to the ROLE dir for every new
# session (BC079DDF had a role marker but no row; row 6 still named the previous session).
# ONE ROW PER ROLE, NEWEST WINS: the new row replaces the old one and the reader's previous base
# (role dir when no row holds STATE) is seeded into the new dir, so the new session OWNS it.
REG=$ROOT/index
mkdir -p -- "$REG/scripts/controller" "$REG/.controller-state/alpha" "$REG/.controller-state/sessions"
cp -- "$UNDER_TEST" "$REG/scripts/controller/ctl-session-dir.sh"
chmod +x "$REG/scripts/controller/ctl-session-dir.sh"
printf 'ROLE-STATE-ALPHA\n' > "$REG/.controller-state/alpha/STATE.md"
printf '## RESUME HERE #3\nROLE-HANDOFF-ALPHA\n' > "$REG/.controller-state/alpha/HANDOFF.md"
printf 'beta\totherdir\n' > "$REG/.controller-state/sessions/index.tsv"
sid_dir=$("$REG/scripts/controller/ctl-session-dir.sh" alpha --id sid1 2>&1)
idx=$REG/.controller-state/sessions/index.tsv
if [[ -f $idx ]] && grep -qxF $'alpha\tsid1' "$idx" && grep -qxF $'beta\totherdir' "$idx"; then
  ok 'the session-index row is written at creation (role<TAB>leaf), other rows kept'
else
  bad "the session-index row was not written or clobbered another role: $(cat "$idx" 2>&1)"
fi
if [[ -f $sid_dir/STATE.md && -f $sid_dir/HANDOFF.md ]]; then
  ok 'the previous base STATE/HANDOFF are seeded into the new session dir'
else
  bad 'the new session dir was not seeded with the previous base STATE/HANDOFF'
fi
before_idx=$(cat "$idx")
"$REG/scripts/controller/ctl-session-dir.sh" alpha --id sid1 >/dev/null 2>&1
if [[ $(cat "$idx") == "$before_idx" ]]; then
  ok 'a repeated call for the same leaf is idempotent'
else
  bad 'a repeated call rewrote the index'
fi
"$REG/scripts/controller/ctl-session-dir.sh" alpha --id sid2 >/dev/null 2>&1
rows_alpha=$(grep -c $'^alpha\t' "$idx")
if [[ $rows_alpha == 1 ]] && grep -qxF $'alpha\tsid2' "$idx"; then
  ok 'ONE row per role: a new session replaces the old row (newest wins)'
else
  bad "the index kept old rows or missed the new one (alpha rows=$rows_alpha): $(cat "$idx")"
fi
if [[ -f $REG/.controller-state/sessions/sid2/STATE.md ]]; then
  ok 'the replacement session is seeded from the session the reader served before'
else
  bad 'the replacement session was not seeded from the previous registered session'
fi
# A dir created OUTSIDE the sessions root (deeper or elsewhere) is not registered.
deep=$REG/.controller-state/sessions/nested/alpha
out=$(CTL_SESSION_DIR="$deep" "$REG/scripts/controller/ctl-session-dir.sh" alpha 2>/dev/null) || true
if grep -q $'alpha\tnested' "$idx"; then
  bad 'a non-direct-child session dir was registered'
else
  ok 'a nested session dir is NOT registered (direct-child rule only)'
fi

# --- the real checkout is never touched ---------------------------------------------
# An `A && ok || bad` chain is not if-then-else (SC2015): use a real branch, because
# here the two outcomes are the two VERDICTS and running both would be nonsense.
leaked=$(find /workspaces/vbpub/.controller-state/sessions -maxdepth 1 \
  \( -name 'esc*' -o -name 'evil*' \) 2>/dev/null)
if [[ -z $leaked ]]; then
  ok 'no probe directory leaked into the real session root'
else
  bad "a probe directory leaked into the real session root: $leaked"
fi

printf '\n%s\n' "$( (( fails == 0 )) && echo 'test-ctl-session-dir: ALL PASS' || echo "test-ctl-session-dir: $fails FAILED" )"
exit $(( fails > 0 ? 1 : 0 ))
