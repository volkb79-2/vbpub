#!/usr/bin/env bash
# build-deploy-tree.sh — build the DEPLOY half of the controller product.
#
# The deployment unit is the agctl wheel AND this tree (`docs/design/agctl/
# PLAN-2026-12-PRODUCT.md` §4, §4b, §5). It is staged at
# /opt/mdt/controller/<version>/ and `current` is a symlink to it, so a rollback is
# a symlink flip. This script BUILDS that directory; it never touches /opt/mdt.
#
# usage: build-deploy-tree.sh [TARGET] [VERSION]
#        build-deploy-tree.sh --verify DIR
#        build-deploy-tree.sh --list | --excluded
#
#   TARGET   where to build. Omitted (or empty): a fresh mktemp directory. That
#            directory, or TARGET as given, is printed as the LAST line on stdout.
#            A TARGET that exists and is not empty is REFUSED. The build stages
#            privately and atomically renames the complete tree over an empty target.
#   VERSION  the string written to <target>/VERSION. Omitted: the DEPLOY_VERSION
#            environment variable; omitted: `git describe --always --dirty` of
#            this script's checkout.
#
#   --verify DIR   check hashes and compare DIR/MANIFEST.sha256 to the independent
#                  tracked deploy inventory; missing, modified, and unexpected paths fail.
#   --list         print the tracked set this script deploys, one path per line,
#                  RELATIVE to this script's directory (i.e. to bin/ in the tree).
#   --excluded     print what is deliberately NOT deployed, and why.
#
# The tree built:
#   <target>/bin/<each deployed file at its repository-relative path>
#               (pi-ctl/..., pi-shims/..., hooks/ctx-hooks.py keep their subdirectory)
#   <target>/bin/controller-config.json  GENERATED projection of the wheel defaults for the
#                               deployed Node readers (a clean environment, no host file)
#   <target>/VERSION            the version string, one line
#   <target>/MANIFEST.sha256    one `sha256sum` line per deployed file, sorted,
#                               paths relative to <target>, so `sha256sum -c` runs
#                               from inside the tree and will not silently accept a
#                               copy under another root
#
# THE LAYOUT IS FORCED BY FIVE MEASURED RESOLVERS, and bin/ is flat ONLY where a
# script is addressed as `$SCRIPT_DIR/<name>`. Measured 2026-12-15:
#   pi-ctl-launch.sh:253    controller_extension=$SCRIPT_DIR/pi-ctl/extension.mjs
#   h-pi-job.sh:1187        pi_shims_dir=$SCRIPT_DIR/pi-shims
#   pi-ctl/core.mjs:14      dirname(<core.mjs>)/../context-policy.json      -> bin/
#   pi-ctl/core.mjs:318     new URL("../hooks/ctx-hooks.py", <core.mjs>)     -> bin/hooks/
#   hooks/ctx-hooks.py:204  Path(__file__).parent.parent/"context-policy.json" -> bin/
# so `hooks/ctx-hooks.py` reads its policy TWO levels up, not beside itself, and
# `core.mjs` reaches BACK into hooks/. Flattening those three into one directory
# breaks the deployed pi start path in three places; this script asserts each of
# the five resolves against the staged tree and refuses to publish a tree where
# any of them misses. (PLAN §4b's "the hook must not get a hooks/ subdir" was
# wrong for exactly this reason and is corrected there.)
# The split §4b DOES forbid is lib/lib.sh + a root-level .env.controller: lib.sh:394
# derives the defaults file from ITS OWN directory, and a miss there is one WARNING
# per deployed script rather than a refusal. So .env.controller ships beside lib.sh.
#
# EXIT CODES: 0 built (or verified); 1 verification failed; 2 usage error or refusal
# (no git inventory, an untracked payload candidate, a required source is missing,
# the target is not empty, layout resolution fails, or no version can be produced).
#
# THE TESTS ARE NOT DEPLOYED. `scripts/controller/tests/**` read the repo tree, run
# by path, and are the gate's input (PLAN §4b); they stay in the repo, as do docs/
# and reports/ (the design record, not runtime input). See --excluded.
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/../.." && pwd -P)
SRC=$SCRIPT_DIR
SELF_NAME=${BASH_SOURCE[0]##*/}

case ${1-} in -h|--help)
  sed -n '2,/^set -euo/{s/^# //;p}' "${BASH_SOURCE[0]}" | sed '$d'; exit 0 ;;
esac

# NOT DEPLOYED, by name. The deploy inventory comes from git ls-files, not the
# working directory: an untracked credential or scratch file is never payload.
# New top-level entries are refused until tracked, rather than silently filtered;
# that puts the review step before deployment and prevents a local secret from
# being copied merely because it sits beside the scripts.
# One row per excluded file: `<name>\t<reason>`, so --excluded and the filter below
# read the SAME list. A second hand-maintained copy of this would drift.
EXCLUDED_ROWS=(
  $'.gitignore\t                       repo metadata; not runtime input'
  $'.env.controller.local.example\t    a template for the STATE home\'s override (§4a)'
  $'.env.controller.local\t            host overrides are never committed, never deployed'
  $'controller.local.env\t             the legacy spelling of the same host override'
  $'hosts.local.json\t                 a host table is operator data, not product data'
  $'README.md\t                        repo documentation (134 KB); no deployed script opens it'
  $'CHANGES.md\t                       repo history (124 KB)'
  $'KNOWN_ISSUES_TODO_BACKLOG.md\t     the repo backlog (269 KB); ctl-hygiene reads the STATE checkout\'s'
  $'run-gate.toml\t                    the GATE\'s lane declaration: read by run-gate in the repo'
  $'hosts.local.json.example\t         an operator seed for the STATE home (ctl-doctor.sh:164)'
  $'remote-gate-weights.tsv.example\t  an operator seed for the STATE home (remote-gate.sh:173)'
  $'backlog-burn-generic.md\t          prompt text named only by README/CHANGES; opened by nothing'
  $'sonnet-continuation-preamble.md\t  the same: named by README.md:1061, opened by nothing'
  $'finisher-audit.md\t                named by nothing at all (measured: 0 references)'
)

# Layout files that must ship even if accidentally removed from the Git index.
# Tracked files under payload subdirectories also deploy, except the test below.
SUBDIR_FILES=(
  hooks/ctx-hooks.py                   # pi-ctl/core.mjs:318; policy at bin/context-policy.json
  pi-ctl/bridge.mjs                    # `node bridge.mjs watch|ack` (core.mjs:6 import chain)
  pi-ctl/core.mjs                      # imported by extension.mjs:2 and bridge.mjs:6
  pi-ctl/extension.mjs                 # pi-ctl-launch.sh:253
  pi-shims/killall                     # h-pi-job.sh:1187
  pi-shims/pgrep                       # h-pi-job.sh:1187
  pi-shims/pkill                       # h-pi-job.sh:1187
)
# The only tracked file under a deployable subdirectory that is deliberately not
# deployed. New untracked payload files elsewhere are refused, not silently dropped.
SUBDIR_EXCLUDED_FILES=(pi-ctl/test-core.mjs pi-ctl/test-controller-config-diff.mjs)
NON_DEPLOYED_DIRS=(docs reports tests .run-gate __pycache__)

# The exact file a flattened `bin/` would break, asserted against the staged tree.
# Each row is <label> <path relative to bin/ that must exist>; the path is what the
# resolver in the label computes. A row here that cannot resolve makes the build
# refuse, so a future layout edit cannot publish a tree the scripts cannot use.
LAYOUT_REFS=(
  "pi-ctl-launch.sh:253 \$SCRIPT_DIR/pi-ctl/extension.mjs|bin/pi-ctl/extension.mjs"
  "h-pi-job.sh:1187 \$SCRIPT_DIR/pi-shims|bin/pi-shims"
  "pi-ctl/core.mjs ../controller-config-projection.mjs|bin/controller-config-projection.mjs"
  "pi-ctx-note-extension.js ./controller-config-projection.mjs|bin/controller-config-projection.mjs"
  "controller-config-projection.mjs deployed fallback controller-config.json|bin/controller-config.json"
  "pi-ctl/core.mjs:318 ../hooks/ctx-hooks.py|bin/hooks/ctx-hooks.py"
  "hooks/ctx-hooks.py parent.parent/context-policy.json|bin/context-policy.json"
  "lib.sh:394 \$lib_dir/.env.controller|bin/.env.controller"
)
# Files GENERATED into bin/ by the build (not in the git inventory). They are written into
# the stage before the manifest, hashed and listed there like every deployed file, and added
# to --verify's expected set so pruning one fails verification. Their generation is
# deterministic from the shipped wheel defaults: the environment is CLEANED (HOME/XDG point
# at an empty scratch dir, no explicit host file), so no host value can be baked in.
GENERATED_FILES=(controller-config.json)
# The shim set is a PATH, so its presence is not enough: the shim names are the
# interface (h-pi-job.sh:1188 iterates them and refuses the launch if one is absent).
LAYOUT_SHIMS=(pkill killall pgrep)

# --excluded prints the names above, the non-deployable directories, and the
# builder. File reasons live in EXCLUDED_ROWS and are not restated here.
print_excluded() {
  local row
  printf 'Deliberately NOT deployed. The deploy set is the tracked inventory, less these entries.\n'
  printf 'Untracked payload candidates are refused; --list shows the tracked set.\n\n'
  for row in "${EXCLUDED_ROWS[@]}"; do
    printf '  %s\n' "${row/$'\t'/ }"
  done
  printf '\n  %s   the builder itself: a build tool, never run from a deployed tree\n' "$SELF_NAME"
  printf '  docs/     the design record (272 KB); nothing deployed opens it\n'
  printf '  reports/  investigation notes (32 KB)\n'
  printf '  tests/    the gate'"'"'s input; they read the repo tree (PLAN §4b)\n'
  printf '  .run-gate/    regenerable tool state\n'
  printf '  __pycache__/   generated Python cache\n'
  printf '\nA subdirectory is never copied whole: pi-ctl/ also holds test-core.mjs and\n'
  printf 'test-controller-config-diff.mjs, and both are tests. --list shows every deployed\n'
  printf 'path. bin/controller-config.json is not in --list: the build GENERATES it from the\n'
  printf 'wheel defaults in a clean environment (GENERATED_FILES).\n'
}

die() { echo "build-deploy-tree.sh: $*" >&2; exit 2; }

assert_git_checkout() {
  git --no-optional-locks -C "$REPO_ROOT" rev-parse --show-toplevel >/dev/null 2>&1 \
    || die "a git checkout is required to derive the reviewed deploy inventory at $REPO_ROOT"
}

is_excluded_top_level() {
  local candidate=$1 row excluded
  [[ $candidate == "$SELF_NAME" ]] && return 0
  for row in "${EXCLUDED_ROWS[@]}"; do
    excluded=${row%%$'\t'*}
    [[ $candidate == "$excluded" ]] && return 0
  done
  return 1
}

is_excluded_subdir_path() {
  local candidate=$1 root=${1%%/*} item
  for item in "${NON_DEPLOYED_DIRS[@]}"; do
    [[ $root == "$item" ]] && return 0
  done
  for item in "${SUBDIR_EXCLUDED_FILES[@]}"; do
    [[ $candidate == "$item" ]] && return 0
  done
  return 1
}

# REGENERABLE state, recognised by SHAPE rather than by a fixed directory list.
# A NON_DEPLOYED_DIRS entry is anchored at the payload root, so it cannot catch
# `hooks/__pycache__/`, and hooks/ctx-hooks.py is RUN by the hooks it installs:
# importing it writes a .pyc there. Measured: that bytecode cache failed the
# untracked-candidate refusal on a clean build, which is the one case where an
# outright refusal is wrong -- the file is neither reviewed payload nor a fresh
# credential. A tracked file always deploys whatever its name looks like, so a
# genuine new script can never be filtered away here.
#
# DOTTED CACHE DIRECTORIES BY SHAPE, not by name. A list of known caches is a list
# that is always one tool behind: measured on MAIN after a merge, `.pytest_cache/`
# (written by a pytest run in scripts/controller) stopped a clean build the same way
# the bytecode cache had. Every tool that caches beside its inputs names the
# directory something starting with a dot and gitignores it, so the shape is the
# rule: a dot-named component that git IGNORES is regenerable. A dot-named path that
# is TRACKED still deploys (`.env.controller` must), because the check is applied only
# to paths the inventory does not already contain.
is_generated_path() {
  local candidate=$1 component
  case ${candidate##*/} in *.pyc|*.pyo) return 0 ;; esac
  local IFS=/
  read -r -a components <<< "$candidate"
  unset IFS
  for component in "${components[@]}"; do
    [[ $component == __pycache__ ]] && return 0
    # A DOT-named PATH COMPONENT is a tool's cache directory, never payload: these
    # scripts deploy flat into bin/, so a dotted component in a nested path is state.
    [[ ${component:0:1} == . && $component != .env.controller ]] && return 0
  done
  return 1
}

# Refuse additions that the reviewed git inventory would otherwise hide. This
# intentionally does not filter-and-continue: a file that might be payload gets
# an actionable failure before --list or a build can claim a smaller tree.
refuse_untracked_candidates() {
  local candidate rel name
  assert_git_checkout
  while IFS= read -r candidate; do
    name=${candidate##*/}
    is_excluded_top_level "$name" && continue
    if ! git --no-optional-locks -C "$REPO_ROOT" ls-files --error-unmatch -- \
         ":(literal)scripts/controller/$name" >/dev/null 2>&1; then
      die "untracked deploy candidate $SRC/$name; review and git add it, or add an explicit exclusion"
    fi
  done < <(find "$SRC" -maxdepth 1 \( -type f -o -type l \) -print)

  # Any untracked nested file outside declared non-deployable state/docs/test
  # directories is a candidate too. Tracked nested payload is discovered by Git;
  # only explicitly excluded test files are omitted.
  while IFS= read -r candidate; do
    rel=${candidate#"$SRC"/}
    is_excluded_subdir_path "$rel" && continue
    if ! git --no-optional-locks -C "$REPO_ROOT" ls-files --error-unmatch -- \
         ":(literal)scripts/controller/$rel" >/dev/null 2>&1; then
      # An untracked file with the SHAPE of regenerable state is not a payload
      # candidate; the generator writes it beside the sources it imports.
      if is_generated_path "$rel"; then continue; fi
      die "untracked deploy candidate $SRC/$rel; review and git add it, or add an explicit exclusion"
    fi
  done < <(find "$SRC" -mindepth 2 \( -type f -o -type l \) -print)
}

# The exact deploy set is the tracked inventory less named exclusions and
# non-deployable state/docs/test directories, plus layout-critical files. Git's
# index retains a deleted path, so source deletion cannot silently shrink it.
deploy_set() {
  local path name
  for name in "${SUBDIR_FILES[@]}"; do printf '%s\n' "$name"; done
  while IFS= read -r path; do
    name=${path#scripts/controller/}
    if [[ $name == */* ]]; then
      is_excluded_subdir_path "$name" && continue
    else
      is_excluded_top_level "$name" && continue
    fi
    printf '%s\n' "$name"
  done < <(git --no-optional-locks -C "$REPO_ROOT" ls-files -- scripts/controller)
}

sorted_set() { deploy_set | LC_ALL=C sort -u; }

# The generated files, one per line, relative to bin/.
generated_set() { local name; for name in "${GENERATED_FILES[@]}"; do printf '%s\n' "$name"; done; }

# generate_controller_config STAGE_BIN AGCTL_SRC — write bin/controller-config.json from a CLEAN
# environment snapshot of the wheel defaults using the checkout's stdlib-only projection entry.
generate_controller_config() {
  local bin=$1 agctl_src=$2 scratch
  [[ -f $agctl_src/agctl/controller_config_main.py ]] \
    || die "cannot generate controller-config.json: agctl/src not found at $agctl_src (set AGCTL_SRC)"
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/agctl-config-gen.XXXXXX")
  (
    env -i HOME="$scratch" XDG_CONFIG_HOME="$scratch/xdg" PATH="/usr/bin:/bin" \
      python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from agctl.controller_config_main import main
raise SystemExit(main([], sys.stdout))' "$agctl_src" > "$bin/controller-config.json"
  ) || { rm -rf -- "$scratch"; die "the controller projection refused while generating bin/controller-config.json"; }
  rm -rf -- "$scratch"
}

# Derive file dependencies from deployable source text, rather than maintain a
# second hand-written REQUIRED_FILES list. Literal SCRIPT_DIR/SELF_DIR paths cover
# shell and interpreter-launched helpers; directory references are left to the
# explicit layout rules, and parent traversals are checkout/state roots.
#
# TWO SPELLINGS, because the payload runs under two languages. Measured in the
# deploy fix-verification review: `account-home.py` opens `model-defaults.json`
# with `os.path.dirname(os.path.abspath(__file__))` joined to a literal name, and
# a shell-only scan is blind to it. That is the SAME omission REQUIRED_FILES had
# (`account-home.py` itself), one level down -- a derivation that reads only one
# language's idiom has just moved the hole. The Python rule is anchored on the
# dirname(abspath(__file__)) idiom rather than on any string near it, so a call
# that merely MENTIONS a filename in prose is still not a dependency.
runtime_required_files() {
  # SC2016: the SINGLE quotes are the point, not an accident. This is a Python program, so every
  # `$` inside it is Python syntax or a literal regex anchor, and double quotes would let bash
  # expand them -- and a shell expansion here silently rewrites the patterns being matched.
  # shellcheck disable=SC2016
  sorted_set | python3 -c '
import pathlib, posixpath, re, sys
src = pathlib.Path(sys.argv[1])
shell_reference = re.compile(
    r"(?:\$\{?(?:SCRIPT_DIR|SELF_DIR)\}?|(?:SCRIPT_DIR|SELF_DIR))/([A-Za-z0-9_./-]+)")
# A FILE NAME, not any quoted word near __file__: the anchor is the JOIN. Measured: `__file__` +
# "any quoted string" matched PROSE and shell fragments (`.controller-state`, `claude`) and refused
# a build that was correct. So it requires the path-join call, then a quoted name carrying a FILE
# EXTENSION -- `model-defaults.json` and `dev-profiles.toml` are what this exists for.
# NOTE the \x27: this block is a SINGLE-QUOTED python3 -c string, so a literal apostrophe would
# close it early and turn the rest of the scanner into shell. Measured -- bash -n refused it.
python_sibling = re.compile(
    r"(?:dirname|join)\([^;]*?__file__[^;]*?[^\"\x27]*"
    r"[\"\x27]((?:[A-Za-z0-9_./-]+)(?:\.json|\.toml|\.py|\.sh|\.txt|\.md|\.mjs|\.js))[\"\x27]")
required = set()
for line in sys.stdin:
    rel = line.rstrip("\n")
    path = src / rel
    if not path.is_file():
        continue
    text = path.read_bytes().decode("utf-8", errors="ignore")
    for pattern in (shell_reference, python_sibling):
        for match in pattern.finditer(text):
            target = posixpath.normpath(match.group(1))
            if target in (".", "..") or target.startswith("../"):
                continue
            if (src / target).is_dir():
                continue
            required.add(target)
for target in sorted(required):
    print(target)
' "$SRC"
}

# REQUIRED_FILES is refreshed from runtime references and checked alongside every
# tracked deploy path. Thus removing a referenced file from both the worktree and
# the Git index still refuses while its caller remains in the deploy set.
refuse_missing() {
  local name required missing_runtime=() missing_tracked=()
  local -a REQUIRED_FILES=()
  assert_git_checkout
  required=$(runtime_required_files) || die 'cannot derive runtime file dependencies from the tracked deploy set'
  while IFS= read -r name; do
    [[ -n $name ]] && REQUIRED_FILES+=("$name")
  done <<< "$required"
  for name in "${REQUIRED_FILES[@]}"; do
    [[ -e $SRC/$name || -L $SRC/$name ]] || missing_runtime+=("$name")
  done
  while IFS= read -r name; do
    [[ -e $SRC/$name || -L $SRC/$name ]] || missing_tracked+=("$name")
  done < <(sorted_set)
  if (( ${#missing_runtime[@]} )); then
    printf 'REFUSED: runtime-referenced source file(s) missing from %s:\n' "$SRC" >&2
    printf '  %s\n' "${missing_runtime[@]}" >&2
    exit 2
  fi
  if (( ${#missing_tracked[@]} )); then
    printf 'REFUSED: tracked deploy source file(s) missing from %s:\n' "$SRC" >&2
    printf '  %s\n' "${missing_tracked[@]}" >&2
    exit 2
  fi
  for name in lib.sh ctl .env.controller context-policy.json hooks/ctx-hooks.py; do
    [[ -e $SRC/$name ]] || die "required entry point $SRC/$name is missing"
  done
  [[ -f $SRC/.env.controller ]] || die "required defaults file $SRC/.env.controller is missing"
}

# resolve_layout DIR — every resolver in LAYOUT_REFS, computed against DIR/bin.
# Prints one PASS line per reference; names every miss and returns 1.
resolve_layout() {
  local dir=$1 row label rel shim rc=0
  local bn=$1/bin
  for row in "${LAYOUT_REFS[@]}"; do
    label=${row%%|*}; rel=${row#*|}
    if [[ -e $bn/${rel#bin/} ]]; then
      printf 'PASS layout: %s -> %s\n' "$label" "${rel#bin/}"
    else
      printf 'FAIL layout: %s -> bin/%s is MISSING\n' "$label" "${rel#bin/}" >&2
      rc=1
    fi
  done
  for shim in "${LAYOUT_SHIMS[@]}"; do
    if [[ -x $bn/pi-shims/$shim ]]; then
      printf 'PASS layout: pi-shims/%s is executable\n' "$shim"
    else
      printf 'FAIL layout: pi-shims/%s is missing or not executable\n' "$shim" >&2
      rc=1
    fi
  done
  return "$rc"
}

version_string() {   # $1 = the second positional argument, may be empty
  if [[ -n $1 ]]; then printf '%s\n' "$1"; return 0; fi
  if [[ -n ${DEPLOY_VERSION:-} ]]; then printf '%s\n' "$DEPLOY_VERSION"; return 0; fi
  # --no-optional-locks: this worktree shares the main .git with every other
  # worktree, so a read must never take the index lock.
  git --no-optional-locks -C "$REPO_ROOT" describe --always --dirty 2>/dev/null \
    || die "cannot derive a version: not a git checkout; pass VERSION or set DEPLOY_VERSION"
}

# verify_dir DIR — check hashes and compare the manifest to the independent
# tracked deploy inventory. The manifest cannot define its own expected contents:
# pruning both a payload and its row must still fail. A present-but-unlisted file
# also fails, and each missing, modified, or unexpected path is named.
verify_dir() {
  local dir=$1 rc=0 rel listed expected out
  local manifest=$1/MANIFEST.sha256
  assert_git_checkout
  if [[ ! -f $manifest ]]; then
    echo "FAIL verify: $dir/MANIFEST.sha256 is missing" >&2
    return 1
  fi
  if out=$(cd -- "$dir" && sha256sum -c --strict -- MANIFEST.sha256 2>&1); then
    printf '%s\n' "$out"
  else
    printf '%s\n' "$out" >&2
    rc=1
  fi
  expected=$({ sorted_set; runtime_required_files; generated_set; } | LC_ALL=C sort -u | sed 's#^#bin/#') \
    || { echo 'FAIL verify: cannot derive the tracked runtime inventory' >&2; return 1; }
  listed=$(awk '{ print $2 }' "$manifest" | LC_ALL=C sort)
  while IFS= read -r rel; do
    [[ -n $rel ]] || continue
    grep -qxF -- "$rel" <<<"$listed" || {
      echo "MISSING FROM MANIFEST: $rel is required by the tracked deploy inventory" >&2
      rc=1
    }
  done <<< "$expected"
  while IFS= read -r rel; do
    [[ -n $rel ]] || continue
    grep -qxF -- "$rel" <<<"$expected" || {
      echo "UNEXPECTED MANIFEST ENTRY: $rel is not in the tracked deploy inventory" >&2
      rc=1
    }
  done <<< "$listed"
  while IFS= read -r rel; do
    [[ $rel == MANIFEST.sha256 || $rel == VERSION ]] && continue
    grep -qxF -- "$rel" <<<"$listed" || { echo "EXTRA: $rel is in $dir but not in MANIFEST.sha256" >&2; rc=1; }
  done < <(cd -- "$dir" && find . \( -type f -o -type l \) -print | sed 's#^\./##' | LC_ALL=C sort)
  [[ -f $dir/VERSION ]] || { echo "FAIL verify: $dir/VERSION is missing" >&2; rc=1; }
  if (( rc == 0 )); then
    echo "PASS verify: $dir matches the tracked deploy inventory and MANIFEST.sha256 ($(wc -l < "$manifest") files)"
  else
    echo "FAIL verify: $dir does not match the tracked deploy inventory and MANIFEST.sha256" >&2
  fi
  return "$rc"
}

# All bytes go into a private sibling stage. The target is only changed by the
# final same-filesystem rename, so failures leave an absent or empty target rather
# than a partially published tree. A pre-existing empty target is never populated
# in place and is preserved if staging fails.
BUILD_TARGET=
BUILD_STAGE=
BUILD_TARGET_CREATED=0
cleanup_failed_build() {
  local rc=$?
  if (( rc != 0 )); then
    [[ -n $BUILD_STAGE && -d $BUILD_STAGE ]] && rm -rf -- "$BUILD_STAGE"
    if [[ $BUILD_TARGET_CREATED == 1 && -n $BUILD_TARGET && -d $BUILD_TARGET ]]; then
      rmdir -- "$BUILD_TARGET" 2>/dev/null || :
    fi
  fi
  return "$rc"
}

main() {
  local target=${1:-} version_arg=${2:-} rel ver target_parent target_name
  refuse_untracked_candidates
  refuse_missing
  ver=$(version_string "$version_arg")
  if [[ -z $target ]]; then
    target=$(mktemp -d "${TMPDIR:-/tmp}/agctl-deploy.XXXXXX")
    BUILD_TARGET_CREATED=1
  elif [[ -e $target || -L $target ]]; then
    [[ -d $target && ! -L $target ]] || die "target $target is not a real directory; refusing to replace it"
    [[ -z $(ls -A -- "$target") ]] || die "target $target is not empty; refusing to merge a deployment into it"
  else
    BUILD_TARGET_CREATED=1
  fi
  BUILD_TARGET=$target
  trap cleanup_failed_build EXIT
  target_parent=$(dirname -- "$target")
  target_name=$(basename -- "$target")
  mkdir -p -- "$target_parent"
  if [[ ! -e $target && ! -L $target ]]; then
    mkdir -- "$target" || die "cannot reserve empty target $target"
  fi
  BUILD_STAGE=$(mktemp -d -- "$target_parent/.${target_name}.stage.XXXXXX")
  mkdir -p -- "$BUILD_STAGE/bin"
  while IFS= read -r rel; do
    mkdir -p -- "$BUILD_STAGE/bin/$(dirname -- "$rel")"
    # -a: a SAFE-ALIAS name is a symlink to its script (pi-impl.sh -> h-pi-job.sh),
    # so the deployed tree keeps that shape instead of becoming two copies.
    # `|| exit 2` is NOT decoration: under `set -e` a failing command inside the
    # loop body of a process substitution loop does not abort the enclosing
    # function (measured), so a swallowed `cp` failure would leave a partial tree.
    cp -a -- "$SRC/$rel" "$BUILD_STAGE/bin/$rel" \
      || die "cannot copy $SRC/$rel into $BUILD_STAGE/bin/$rel"
  done < <(sorted_set)
  # The deployed Node readers have no agctl/src to spawn, so their projection of the WHEEL
  # defaults is generated here from a clean environment (no host value can leak into it).
  generate_controller_config "$BUILD_STAGE/bin" "${AGCTL_SRC:-$REPO_ROOT/agctl/src}"
  printf '%s\n' "$ver" > "$BUILD_STAGE/VERSION"
  # The layout check runs BEFORE the manifest, so an unusable staged tree is never
  # described as complete and never published.
  resolve_layout "$BUILD_STAGE" || die "the tree staged at $BUILD_STAGE does not resolve its own references; nothing was published"
  # Manifest last. sha256sum follows symlinks, so it proves content, not link shape.
  (
    cd -- "$BUILD_STAGE" || exit 1
    while IFS= read -r rel; do sha256sum -- "bin/$rel"; done < <(sorted_set; generated_set) | LC_ALL=C sort
  ) > "$BUILD_STAGE/MANIFEST.sha256"
  verify_dir "$BUILD_STAGE" >/dev/null \
    || die "the tree staged at $BUILD_STAGE does not verify; nothing was published"
  chmod --reference="$target" "$BUILD_STAGE" \
    || die "cannot preserve target directory mode while publishing to $target"
  # Stage and target share a parent, so rename is atomic. Replacing an existing
  # empty directory is one rename too; no payload byte is ever written there early.
  mv -T -- "$BUILD_STAGE" "$target" \
    || die "cannot atomically publish the completed tree at $target"
  BUILD_STAGE=
  BUILD_TARGET_CREATED=0
  echo "$target"
}

case ${1-} in
  --verify)
    [[ -n ${2-} ]] || die '--verify needs a directory'
    verify_dir "$2"
    exit $?
    ;;
  --list)
    refuse_untracked_candidates
    refuse_missing
    sorted_set
    exit 0
    ;;
  --excluded) print_excluded; exit 0 ;;
  '') main ;;
  *) main "$@" ;;
esac
