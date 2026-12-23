#!/usr/bin/env bash
# AGC-76: the SET witness. Every `tests/test-*.sh` on disk must be either INVOKED by
# `tests/run-suite.sh` or named in a documented EXCLUSION list with a reason.
#
# Why a property and not a list of files: the suite's invocation sequence and the directory's
# file set are two independent literals, and nothing compared them. Three witnesses were found
# unwired on 2026-12-18 (`test-claude-window.sh` until 2026-12-16, `test-codex-steer.sh`,
# `test-ctl-new.sh`), each passing when run by hand and executed by NOTHING -- so each printed a
# PASS line into a void. Fixing those three by hand leaves the fourth to be added silently; this
# asserts the SET, so the next added test either gets wired or gets a reason on the record.
#
# It reads the tree, not a fixture: the subject IS the real run-suite.sh and the real tests dir.
# AGC-76's own lesson applied -- the seam is the file the lane actually runs.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
SUITE=$SCRIPT_DIR/run-suite.sh
fail() { echo "FAIL: $*" >&2; exit 1; }

[[ -r $SUITE ]] || fail "run-suite.sh is not readable: $SUITE"

# Documented exclusions: a test legitimately not in the suite. Each MUST carry a reason, and the
# reason is the point -- "it was never wired" is not one. Keep this list tiny and justified.
EXCLUDED=()
# Example form, deliberately not used today:
#   EXCLUDED+=(test-foo.sh:needs a real Docker daemon, the lane container has none)

is_excluded() {
  local name=$1 entry
  for entry in "${EXCLUDED[@]+"${EXCLUDED[@]}"}"; do
    [[ ${entry%%:*} == "$name" ]] && { printf '%s' "${entry#*:}"; return 0; }
  done
  return 1
}

# A test is INVOKED when run-suite.sh names its file. Matching the basename is deliberate: the
# suite may reach it by any path form, and a commented-out line does NOT count, so lines whose
# first non-space character is `#` are stripped before matching.
# BOTH EXTENSIONS. The witness was written for `.sh` only, so a pytest file (`test-ctl-compact.py`,
# `test-ctl-state-edit.py`, ...) could sit on disk with NO lane running it and this check would say
# "0 unwired" -- a green witness over the wrong population. Measured 2026-12-23: I added
# `test-ctl-state-edit.py` to the suite and this still reported 48 files.
mapfile -t invoked < <(sed -e '/^\s*#/d' "$SUITE" | grep -oE 'test-[a-z0-9-]+\.(sh|py)' | sort -u)

unwired=0 excluded_count=0 checked=0
for path in "$SCRIPT_DIR"/test-*.sh "$SCRIPT_DIR"/test-*.py; do
  name=${path##*/}
  [[ $name == test-suite-coverage.sh ]] && continue   # this witness does not run itself
  checked=$((checked + 1))
  if printf '%s\n' "${invoked[@]}" | grep -qx -- "$name"; then
    continue
  fi
  if reason=$(is_excluded "$name"); then
    excluded_count=$((excluded_count + 1))
    echo "ok (documented exclusion): $name -- $reason"
    continue
  fi
  echo "FAIL: $name is on disk, passes when run by hand, and NO lane runs it (no exclusion reason)" >&2
  unwired=$((unwired + 1))
done

(( checked > 0 )) || fail "no tests/test-*.sh files found under $SCRIPT_DIR -- the subject is wrong"

# A test the suite names but that does not exist is the mirror-image defect: a stale line means the
# lane is shorter than it looks. Scope it to names that are LOCAL to this directory: the suite also
# runs tests from other projects (`$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh`), so a
# missing local file is only a defect when no local file of that name was ever expected here.
for name in "${invoked[@]}"; do
  [[ -e $SCRIPT_DIR/$name ]] && continue
  # If the suite reaches that name by ANY other prefix (e.g. `$REPO_ROOT/scripts/netcup/...`), it
  # is a file belonging to another project, not a missing local test.
  other=$(sed -e '/^\s*#/d' "$SUITE" | grep -E -- "$name\b" | grep -vF -- "\$SCRIPT_DIR/$name" | head -1)
  [[ -n $other ]] || fail "run-suite.sh invokes $name, which exists neither here nor by another path"
done

(( unwired == 0 )) || fail "$unwired test(s) are executed by nothing: wire them into run-suite.sh or add a documented exclusion reason"

echo "PASS suite-coverage: $checked test file(s) accounted for, $excluded_count documented exclusion(s), 0 unwired"
