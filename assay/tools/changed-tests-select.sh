#!/usr/bin/env bash
# changed-tests-select.sh — print the test FILES a branch adds or changes.
#
#   bash assay/tools/changed-tests-select.sh <repo-top> <base>
#
# One path per line, relative to <repo-top>/assay (`assay/` dropped, so a caller
# that `cd`s into assay can hand every line straight to pytest), sorted and
# de-duplicated: every file added or changed between the merge base of <base>
# and HEAD (<base>...HEAD) whose basename matches `test_*.py` and which lives
# under
# `assay/tests/`, `assay/gate/tests/` or `assay/analysis/tests/`, excluding
# `assay/tests/fixtures/` (fixture files are test INPUT, not tests).
# Deletions are never listed, and a rename appears under its new path only
# (`--no-renames --diff-filter=d`).
#
# EXIT STATUS. 0 with the list (possibly empty: nothing added or changed, which
# is the legitimate "no test file to run" answer). 2 for a usage error. Any git
# failure — unknown base, no merge base, not a repository — exits 1 and prints
# NO list: a failure must never be readable as an empty selection. That is why
# the git calls below are captured into variables and their own status is
# checked, never hidden inside a pipeline or a `<(...)` process substitution
# (whose readers all report their own status instead).
#
# READ-ONLY: this script writes nothing, and it does not depend on the caller's
# git configuration for path quoting (`-c core.quotePath=false`: a non-ASCII
# path is printed as itself, not as an octal-escaped "\303\251" that the caller
# would then hand to pytest as a filename that does not exist).

set -euo pipefail

usage() {
  printf '%s\n' "usage: changed-tests-select.sh <repo-top> <base>" >&2
  exit 2
}

if [ "$#" -ne 2 ] || [ -z "${1:-}" ] || [ -z "${2:-}" ]; then
  usage
fi

repo_top=$1
base=$2

fail() {
  printf 'changed-tests-select: %s\n' "$1" >&2
  exit 1
}

# <base>...HEAD means "from the merge base", not "from <base>" in either
# direction: a commit that landed on the base branch AFTER the fork is not this
# branch's change, and must not drag its test files into the selection.
if ! merge_base=$(git -C "$repo_top" -c core.quotePath=false \
    merge-base "$base" HEAD 2>/dev/null); then
  fail "git merge-base '$base' HEAD failed in '$repo_top' (unknown base, unrelated history, or not a repository)"
fi
if [ -z "$merge_base" ]; then
  fail "git merge-base '$base' HEAD printed no merge base"
fi

# The pathspec list is a coarse filter, the case patterns below are the rule.
if ! changed=$(git -C "$repo_top" -c core.quotePath=false diff \
    --name-only --no-renames --diff-filter=d "$merge_base" HEAD -- \
    assay/tests assay/gate/tests assay/analysis/tests 2>/dev/null); then
  fail "git diff '$merge_base' HEAD failed in '$repo_top'"
fi

files=()
while IFS= read -r path; do
  [ -n "$path" ] || continue
  case "$path" in
    assay/tests/fixtures/*) continue ;;
  esac
  case "${path##*/}" in
    test_*.py) ;;
    *) continue ;;
  esac
  case "$path" in
    assay/tests/*|assay/gate/tests/*|assay/analysis/tests/*) ;;
    *) continue ;;
  esac
  files+=("${path#assay/}")
done <<<"$changed"

if [ "${#files[@]}" -eq 0 ]; then
  exit 0
fi

printf '%s\n' "${files[@]}" | LC_ALL=C sort -u
