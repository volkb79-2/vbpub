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
# CTL-244 (2026-12-29): grep -qx/qxF reads stdin from a LIST, and a `printf | grep -q` pipeline under
# `set -o pipefail` races: grep exits at the first match, printf takes SIGPIPE (141), and pipefail
# makes the pipeline status non-zero -- a false negative the guard reported as "no mutant". The
# lists are joined ONCE into a newline string and matched with a here-string (the writer is the
# shell, not a process that can be killed by the exiting grep).
invoked_joined=$(printf '%s\n' "${invoked[@]}")

unwired=0 excluded_count=0 checked=0
for path in "$SCRIPT_DIR"/test-*.sh "$SCRIPT_DIR"/test-*.py; do
  name=${path##*/}
  [[ $name == test-suite-coverage.sh ]] && continue   # this witness does not run itself
  checked=$((checked + 1))
  if grep -qx -- "$name" <<< "$invoked_joined"; then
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

# DEC-011 / CTL-230 mutation scope guard.
# (a) The mutation manifest written by mutate-sources.py is complete and every row
#     resolves: each source exists in the repository and each staged target exists in
#     the staging tree (an unscoped manifest is produced here into a temp root).
# (b) When CONTROLLER_MUTATION_SCOPE=auto, every CHANGED production file (same local-main
#     / worktree merge-base baseline the scope predicate uses) under scripts/controller/,
#     scripts/netcup/runner/ or agctl/src/agctl/ (Python modules) must own >=1 mutant or be
#     named in tests/mutation-ownership-exclusions.txt with a reason; a changed file with no
#     mutant would silently shrink a scoped build to zero mutants. A documented exclusion is
#     the same exception the standing ownership check in test-config-centralized.sh honours.
REPO_ROOT=$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)
MANIFEST_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-mutation-manifest.XXXXXX")
manifest_cleanup() { rm -rf -- "$MANIFEST_ROOT"; }
trap manifest_cleanup EXIT
if ! CONTROLLER_MUTATION_SCOPE=all python3 "$SCRIPT_DIR/mutate-sources.py" "$MANIFEST_ROOT" >"$MANIFEST_ROOT/stage.log" 2>&1; then
  cat "$MANIFEST_ROOT/stage.log" >&2
  fail "mutate-sources.py did not stage cleanly into $MANIFEST_ROOT"
fi
MANIFEST=$MANIFEST_ROOT/mutation-manifest.tsv
[[ -s $MANIFEST ]] || fail "mutate-sources.py wrote no mutation manifest at $MANIFEST"
manifest_rows=0
manifest_sources=()
while IFS=$'\t' read -r staged source status; do
  [[ -n $staged && -n $source && -n $status ]] || fail "malformed mutation manifest row: '$staged' '$source' '$status'"
  [[ $status == in-scope ]] || fail "unscoped manifest row is not in-scope: $staged ($source)"
  [[ -e $REPO_ROOT/$source || -L $REPO_ROOT/$source ]] || fail "manifest mutant source does not resolve: $source"
  staged_path=${staged%/}
  [[ -e $MANIFEST_ROOT/$staged_path ]] || fail "manifest staged mutant is missing from the staging tree: $staged"
  manifest_sources+=("$source")
  manifest_rows=$((manifest_rows + 1))
done < "$MANIFEST"
(( manifest_rows > 0 )) || fail "mutation manifest is empty"

if [[ ${CONTROLLER_MUTATION_SCOPE:-} == auto ]]; then
  if [[ -f $REPO_ROOT/.git ]]; then
    mutation_base=$(git -C "$REPO_ROOT" merge-base HEAD main) || fail "cannot resolve merge-base HEAD main for the mutation scope guard"
  else
    mutation_base=main
    git -C "$REPO_ROOT" rev-parse --verify main >/dev/null 2>&1 || fail "local main does not exist for the mutation scope guard"
  fi
  git -C "$REPO_ROOT" diff --name-only "$mutation_base" > "$MANIFEST_ROOT/changed.txt" || fail "git diff against $mutation_base failed"
  documented_exclusions=()
  if [[ -f $SCRIPT_DIR/mutation-ownership-exclusions.txt ]]; then
    while IFS=$'\t' read -r ex_path ex_reason ex_owner; do
      [[ -n $ex_path && $ex_path != \#* ]] || continue
      [[ -n $ex_reason && -n $ex_owner ]] || continue
      documented_exclusions+=("$ex_path")
    done < "$SCRIPT_DIR/mutation-ownership-exclusions.txt"
  fi
  changed_production=0
  manifest_sources_joined=$(printf '%s\n' "${manifest_sources[@]}")
  while IFS= read -r changed; do
    [[ -n $changed ]] || continue
    # A DELETED file (the `ctl new` removal) owns no mutant and cannot: its diff path is gone from
    # the tree. Skip it, or the guard demands a mutant for a file that does not exist -- and a
    # mutant for a deletion is impossible to stage.
    [[ -e $REPO_ROOT/$changed || -L $REPO_ROOT/$changed ]] || continue
    case $changed in
      scripts/controller/tests/*|scripts/netcup/runner/tests/*|scripts/controller/docs/*|agctl/tests/*|agctl/docs/*|*.md) continue ;;
      scripts/controller/*|scripts/netcup/runner/*) ;;
      agctl/src/agctl/*) [[ $changed == *.py ]] || continue ;;
      *) continue ;;
    esac
    # A TEST file living outside `tests/` (e.g. `pi-ctl/test-core.mjs`, a node --test suite) is not
    # a production source and is not in the mutation manifest: classify by its name, the same way
    # the test directories are excluded above.
    case ${changed##*/} in
      test-*.mjs|test-*.js|test-*.py|test-*.sh|test_*.py|*.test.mjs|*.test.js) continue ;;
    esac
    normalized=$(realpath --relative-to="$REPO_ROOT" "$REPO_ROOT/$changed" 2>/dev/null || printf '%s' "$changed")
    [[ -e $REPO_ROOT/$normalized ]] || normalized=$changed
    changed_production=$((changed_production + 1))
    if ! grep -qxF -- "$normalized" <<< "$manifest_sources_joined"; then
      exclusion_path=$normalized
      if [[ $normalized == scripts/controller/* ]]; then
        exclusion_path=${normalized#scripts/controller/}
      fi
      exclusions_joined=$(printf '%s\n' "${documented_exclusions[@]+"${documented_exclusions[@]}"}")
      if grep -qxF -- "$exclusion_path" <<< "$exclusions_joined" \
          || grep -qxF -- "$normalized" <<< "$exclusions_joined"; then
        continue
      fi
      fail "changed production file has no mutant: $changed (searched for $normalized)"
    fi
  done < "$MANIFEST_ROOT/changed.txt"
  echo "ok mutation scope guard: $changed_production changed production file(s) each own >=1 mutant (baseline $mutation_base)"
fi
echo "ok mutation manifest: $manifest_rows row(s) resolve and match the staged tree"

echo "PASS suite-coverage: $checked test file(s) accounted for, $excluded_count documented exclusion(s), 0 unwired"
