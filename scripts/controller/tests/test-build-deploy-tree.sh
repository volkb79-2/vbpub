#!/usr/bin/env bash
# shellcheck disable=SC2317,SC2329  # cleanup runs through the trap; verdict helpers via variables
# shellcheck disable=SC2016  # single-quoted strings STATE the resolver text; they must not expand
# build-deploy-tree.sh: the tree builds, VERIFIES, and REFUSES; and the layout it
# builds is one the deployed scripts can actually resolve.
#
# The deployment unit is the wheel AND this tree (`docs/design/agctl/
# PLAN-2026-12-PRODUCT.md` §4b, §5). A broken tree is not a broken test: it is a
# rollout that stages under /opt/mdt/controller and then finds its scripts cannot
# reach their own files, so every witness here judges the BUILT tree, never the
# builder's own claims.
set -uo pipefail
# The caller's ambient controller configuration is not this check's business:
# every check here builds its own temporary controller root, so an exported
# CONTROLLER_HOME / RUNS_DIR / LOGS_DIR / REPO / HOSTS_FILE must not decide where
# a check reads or writes. Relying on the caller ("run it with env -u") moved the
# same defect into the operator's shell, where it read as a product bug.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
# A version in the caller's environment would decide what the DEFAULT path writes,
# so the default-version witness below could not tell derivation from inheritance.
unset DEPLOY_VERSION
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
REAL_SCRIPT=${BUILD_DEPLOY_TREE_SCRIPT:-$SCRIPT_DIR/../build-deploy-tree.sh}
REPO_ROOT=$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/build-deploy-tree-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fails=0
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
# An `A && ok || bad` chain is not if-then-else (SC2015): a failing `ok` would run
# `bad` as well and report two verdicts for one fact. Real branches are used below,
# as in test-ctl-session-dir.sh.
ok()  { printf 'PASS %s\n' "$1"; }
bad() { printf 'FAIL %s\n' "$1"; fails=$((fails + 1)); }
verdict() {   # <condition-result 0|1> <name>
  if (( $1 == 0 )); then ok "$2"; else bad "$2"; fi
}

[[ -f $REAL_SCRIPT ]] || fail "no build-deploy-tree.sh at $REAL_SCRIPT"
BUILD() { bash "$REAL_SCRIPT" "$@"; }
# A staged COPY of the builder, so a witness can remove a required SOURCE and judge
# the refusal without touching the checkout: the real script reads files beside
# ITSELF, so removing the checkout's copy would judge a different tree than the one
# the test staged (and would break every later witness).
BUILD_STAGED() { bash "$ROOT/src/scripts/controller/build-deploy-tree.sh" "$@"; }

# A source tree to build from. It is a COPY of scripts/controller so a witness can
# remove a required file without touching the checkout, and it carries no tests/ or
# docs/ (the deployed set does not name them, so their absence there is not a
# missing SOURCE; the real checkout's own build is the check for those).
stage_source() {   # <git-root>
  local dir=$1 name
  mkdir -p -- "$dir/scripts/controller"
  cp -a -- "$REAL_SCRIPT" "$dir/scripts/controller/build-deploy-tree.sh"
  while IFS= read -r name; do
    mkdir -p -- "$dir/scripts/controller/$(dirname -- "$name")"
    cp -a -- "$SCRIPT_DIR/../$name" "$dir/scripts/controller/$name"
  done < <(BUILD --list)
  # The staged builder derives its reviewed inventory from git just like the real
  # checkout. Stage the copied payload, then leave later witness additions untracked.
  # The builder generates bin/controller-config.json from the checkout's agctl/src (stdlib-only
  # projection entry): the staged tree mirrors the repository layout so it resolves its own copy.
  mkdir -p -- "$dir/agctl"
  cp -a -- "$REPO_ROOT/agctl/src" "$dir/agctl/src"
  git -C "$dir" init -q
  git -C "$dir" add -A -- scripts/controller
}
SRC_COPY=$ROOT/src/scripts/controller
stage_source "$ROOT/src"

# --- 0. untracked payload candidates cannot enter the reviewed inventory -----------
# Regression witness: the review reproduction added this exact private-looking file;
# the former filesystem-discovery builder listed and copied it without notice.
printf 'do not deploy\n' > "$SRC_COPY/operator-secret.env"
if BUILD_STAGED --list >"$ROOT/untracked-list.out" 2>"$ROOT/untracked-list.err"; then
  bad '--list accepted an untracked operator-secret.env payload candidate'
else
  ok '--list refuses untracked operator-secret.env instead of silently filtering it'
fi
contains "$ROOT/untracked-list.err" 'operator-secret.env' 'the untracked candidate refusal did not name the file'
UNTRACKED_TARGET=$ROOT/untracked-tree
if BUILD_STAGED "$UNTRACKED_TARGET" witness-untracked >"$ROOT/untracked.out" 2>"$ROOT/untracked.err"; then
  bad 'the build accepted untracked operator-secret.env'
else
  ok 'the build refuses the reproduced untracked operator-secret.env'
fi
contains "$ROOT/untracked.err" 'operator-secret.env' 'the build refusal did not name the candidate'
[[ ! -e $UNTRACKED_TARGET ]] || bad 'an untracked-candidate refusal created a target'
rm -- "$SRC_COPY/operator-secret.env"

# A TRACKED file under a payload subdirectory deploys even when its NAME looks
# like generated output, AND a gitignored __pycache__ is not a candidate. Both
# halves are judged in the staged copy, because "we skipped it" and "we deployed
# it anyway" are different facts a single --list line cannot tell apart.
mkdir -p -- "$SRC_COPY/hooks/__pycache__"
printf 'do not deploy either\n' > "$SRC_COPY/hooks/pycache-notes.pyc"
printf 'bytecode\n' > "$SRC_COPY/hooks/__pycache__/ctx-hooks.cpython-314.pyc"
git -C "$ROOT/src" add -f -- scripts/controller/hooks/pycache-notes.pyc
if BUILD_STAGED --list >"$ROOT/generated-list.out" 2>"$ROOT/generated-list.err"; then
  ok '--list tolerates a gitignored __pycache__ beside a payload subdirectory'
else
  bad "--list refused a regenerable bytecode cache: $(cat "$ROOT/generated-list.err")"
fi
if grep -qxF -- 'hooks/pycache-notes.pyc' "$ROOT/generated-list.out"; then
  ok 'a TRACKED subdirectory file deploys even with a .pyc name'
else
  bad 'a tracked subdirectory file with a .pyc name was filtered out of the inventory'
fi
if grep -qxF -- 'hooks/__pycache__/ctx-hooks.cpython-314.pyc' "$ROOT/generated-list.out"; then
  bad 'an untracked __pycache__ bytecode file entered the inventory'
else
  ok 'an untracked __pycache__ bytecode file is not in the inventory'
fi
# A DOTTED CACHE DIRECTORY beside the payload is regenerable by SHAPE (measured on MAIN
# after a merge: `.pytest_cache/`, written by a pytest run in scripts/controller, stopped
# a clean build exactly as the bytecode cache had). A name list would always be one tool
# behind, so the rule is the shape: a dot-named component that git does not track.
mkdir -p -- "$SRC_COPY/.pytest_cache"
printf 'cache\n' > "$SRC_COPY/.pytest_cache/CACHEDIR.TAG"
if BUILD_STAGED --list >"$ROOT/dotcache-list.out" 2>"$ROOT/dotcache-list.err"; then
  ok '--list tolerates a gitignored dotted cache directory beside the payload'
else
  bad "--list refused a regenerable dotted cache: $(cat "$ROOT/dotcache-list.err")"
fi
if grep -qF -- '.pytest_cache' "$ROOT/dotcache-list.out"; then
  bad 'a dotted cache directory entered the inventory'
else
  ok 'a dotted cache directory is not in the inventory'
fi
# THE OTHER HALF, and the one that could break the product: a TRACKED dot-named file
# must still deploy. `.env.controller` IS that file -- lib.sh reads it beside itself,
# so filtering it would deploy the scripts without their defaults. It is already in
# the staged inventory (stage_source copies the full --list), so this reads the same
# list the dotted-cache witness just produced: the dot-shape rule must not reach a
# TRACKED path, and the ONLY thing that distinguishes the two is trackedness.
if grep -qxF -- '.env.controller' "$ROOT/dotcache-list.out"; then
  ok 'a TRACKED dot-named payload file still deploys (.env.controller)'
else
  bad '.env.controller was filtered out of the inventory by the generated-shape rule'
fi
rm -rf -- "$SRC_COPY/.pytest_cache"

# The tolerance is SHAPE-scoped, not directory-scoped: a stray file under the SAME
# subdirectory is still refused. Without this, "skip __pycache__" could drift into
# "skip anything under hooks/" and quietly narrow the inventory.
printf 'do not deploy three\n' > "$SRC_COPY/hooks/operator-secret.env"
if BUILD_STAGED --list >"$ROOT/subdir-untracked.out" 2>"$ROOT/subdir-untracked.err"; then
  bad '--list accepted an untracked non-generated file under a payload subdirectory'
else
  ok '--list refuses an untracked non-generated file under a payload subdirectory'
fi
contains "$ROOT/subdir-untracked.err" 'hooks/operator-secret.env' 'the subdirectory refusal named no candidate'
rm -- "$SRC_COPY/hooks/operator-secret.env"
rm -rf -- "$SRC_COPY/hooks/__pycache__"
rm -- "$SRC_COPY/hooks/pycache-notes.pyc"
git -C "$ROOT/src" rm -q --cached -- scripts/controller/hooks/pycache-notes.pyc

# --- 1. a fresh build verifies -------------------------------------------------------
TREE1=$ROOT/tree1
if BUILD "$TREE1" witness-1 2>"$ROOT/tree1.err" >/dev/null; then
  ok 'the tree builds into a named target'
else
  bad "the build refused a clean target: $(cat "$ROOT/tree1.err")"
fi
if [[ -f $TREE1/VERSION && -f $TREE1/MANIFEST.sha256 ]]; then
  ok 'a built tree carries VERSION and MANIFEST.sha256'
else
  bad 'a built tree carries no VERSION/MANIFEST.sha256'
fi
if BUILD --verify "$TREE1" >"$ROOT/verify1.out" 2>&1; then
  ok '--verify PASSES on a fresh build'
  contains "$ROOT/verify1.out" 'PASS verify:' '--verify did not report its own pass'
else
  bad "--verify refused a fresh build: $(cat "$ROOT/verify1.out")"
fi
# The version witness: an explicit VERSION is written verbatim, and the DEFAULT
# path derives one from git rather than shipping an empty file. Both are checked,
# because "VERSION exists" is satisfied by an empty file.
if [[ $(cat "$TREE1/VERSION") != witness-1 ]]; then
  bad "VERSION is not the version given: $(cat "$TREE1/VERSION")"
else
  ok 'an explicit VERSION is written verbatim'
fi
expected_default=$(git --no-optional-locks -C "$REPO_ROOT" describe --always --dirty)
TREEDEF=$ROOT/tree-default
if BUILD "$TREEDEF" >"$ROOT/default.out" 2>"$ROOT/default.err"; then
  default_version=$(cat "$TREEDEF/VERSION")
  if [[ -n $default_version && $default_version == "$expected_default" ]]; then
    ok 'an omitted version is derived from git, not left empty'
  else
    bad "the default version is '${default_version}', not git's '${expected_default}'"
  fi
else
  bad "the build failed with no explicit version: $(cat "$ROOT/default.err")"
fi
# The target is printed last, so a caller can capture it without parsing a diff.
if [[ $(tail -1 "$ROOT/default.out") == "$TREEDEF" ]]; then
  ok 'a built target is printed as the last line'
else
  bad "the last line is not the target: $(tail -1 "$ROOT/default.out")"
fi

# --- 2. one changed byte FAILS verification, and the file is NAMED --------------------
# A fresh tree per witness: a witness that repairs the tree it just damaged can pass
# because of the repair, not because of the check under test.
TREE2=$ROOT/tree2
BUILD "$TREE2" witness-2 >/dev/null 2>&1 || fail 'a fresh tree was needed for witness 2 and the build failed'
printf 'x' >> "$TREE2/bin/rules.md"
if BUILD --verify "$TREE2" >"$ROOT/verify2.out" 2>&1; then
  bad '--verify PASSED a tree with a modified file'
else
  ok '--verify FAILS when one deployed file is modified by a byte'
fi
contains "$ROOT/verify2.out" 'bin/rules.md' 'the modified file was not named'
contains "$ROOT/verify2.out" 'FAILED' 'the modification was not reported as a failure'

# --- 2b. a file that is PRESENT but NOT LISTED also fails ----------------------------
# The other half of "a partial copy is detectable": a truncated tree fails the hash
# check, a tree with an EXTRA or substituted file passes it.
TREE2B=$ROOT/tree2b
BUILD "$TREE2B" witness-2b >/dev/null 2>&1 || fail 'a fresh tree was needed for witness 2b and the build failed'
printf '#!/usr/bin/env bash\nexit 0\n' > "$TREE2B/bin/not-a-deployed-file"
if BUILD --verify "$TREE2B" >"$ROOT/verify2b.out" 2>&1; then
  bad '--verify PASSED a tree holding a file the manifest does not cover'
else
  ok '--verify FAILS on a file the manifest does not list'
fi
contains "$ROOT/verify2b.out" 'not-a-deployed-file' 'the unlisted file was not named'

# --- 2c. pruning both payload and manifest cannot shrink expected inventory ----------
# Regression witness: the old verifier accepted this exact paired deletion because
# it compared only the remaining manifest rows to the remaining tree.
TREE2C=$ROOT/tree2c
BUILD "$TREE2C" witness-2c >/dev/null 2>&1 || fail 'a fresh tree was needed for witness 2c and the build failed'
rm -- "$TREE2C/bin/rules.md"
awk '$2 != "bin/rules.md"' "$TREE2C/MANIFEST.sha256" > "$ROOT/manifest-pruned"
mv -- "$ROOT/manifest-pruned" "$TREE2C/MANIFEST.sha256"
if BUILD --verify "$TREE2C" >"$ROOT/verify2c.out" 2>&1; then
  bad '--verify PASSED after bin/rules.md and its manifest row were both removed'
else
  ok '--verify FAILS when a payload file and its manifest row are pruned together'
fi
contains "$ROOT/verify2c.out" 'bin/rules.md' 'the paired-prune failure did not name the expected file'

# --- 3. a DELETED file fails verification, and is NAMED ------------------------------
TREE3=$ROOT/tree3
BUILD "$TREE3" witness-3 >/dev/null 2>&1 || fail 'a fresh tree was needed for witness 3 and the build failed'
rm -- "$TREE3/bin/ctl-status.sh"
if BUILD --verify "$TREE3" >"$ROOT/verify3.out" 2>&1; then
  bad '--verify PASSED a tree with a deleted file'
else
  ok '--verify FAILS when a deployed file is deleted'
fi
contains "$ROOT/verify3.out" 'bin/ctl-status.sh' 'the deleted file was not named'

# --- 4. a missing SOURCE refuses, and leaves NO partial tree ------------------------
# A witness for "no partial tree" must assert the TARGET does not exist afterwards:
# checking only the exit code accepts a build that died after writing half a bin/.
rm -- "$SRC_COPY/resume-lib.sh"
REFUSED_TARGET=$ROOT/refused-tree
if BUILD_STAGED "$REFUSED_TARGET" witness-4 >"$ROOT/refuse.out" 2>"$ROOT/refuse.err"; then
  bad 'the build succeeded with a required source file removed'
else
  ok 'a missing required source file makes the build REFUSE'
fi
contains "$ROOT/refuse.err" 'resume-lib.sh' 'the refusal did not name the missing file'
if [[ ! -e $REFUSED_TARGET ]]; then
  ok 'a refused build leaves no partial tree'
else
  bad "a refused build left a tree at $REFUSED_TARGET"
fi
# Restore the source BEFORE the next refusal, or that one refuses for the file
# removed above instead of for the target it is meant to judge, and its message
# assertion would pass only because the two refusals happen to share a word.
cp -a -- "$SCRIPT_DIR/../resume-lib.sh" "$SRC_COPY/resume-lib.sh"
# --- 4b. a runtime dependency is derived even after it leaves the Git inventory ----
# Regression witness: account-home.py was omitted from the former hand-maintained
# REQUIRED_FILES list. Remove it from both the staged source and index; callers still
# name it, so deriving dependencies from the deployable source must refuse the build.
rm -- "$SRC_COPY/account-home.py"
git -C "$ROOT/src" rm --cached -q -- scripts/controller/account-home.py
RUNTIME_MISSING_TARGET=$ROOT/runtime-missing-tree
if BUILD_STAGED "$RUNTIME_MISSING_TARGET" witness-runtime-missing >"$ROOT/runtime-missing.out" 2>"$ROOT/runtime-missing.err"; then
  bad 'the build succeeded after runtime-referenced account-home.py was removed from source and index'
else
  ok 'removing runtime-referenced account-home.py makes the build REFUSE'
fi
contains "$ROOT/runtime-missing.err" 'account-home.py' 'the runtime dependency refusal did not name account-home.py'
[[ ! -e $RUNTIME_MISSING_TARGET ]] || bad 'a missing runtime dependency created a target'
cp -a -- "$SCRIPT_DIR/../account-home.py" "$SRC_COPY/account-home.py"
git -C "$ROOT/src" add -- scripts/controller/account-home.py
# --- 4c. the SAME derivation under the OTHER spelling: a Python path join -----------
# The deploy fix-verification review found the hole one level down: `account-home.py`
# opens `model-defaults.json` through `os.path.join(os.path.dirname(os.path.abspath(
# __file__)), "model-defaults.json")`, which no shell-side scan can see. account-home.py
# is still in the deploy set here, so the derivation must require its Python sibling --
# otherwise a tree could ship the caller without the file it opens.
rm -- "$SRC_COPY/model-defaults.json"
git -C "$ROOT/src" rm --cached -q -- scripts/controller/model-defaults.json
SIBLING_MISSING_TARGET=$ROOT/sibling-missing-tree
if BUILD_STAGED "$SIBLING_MISSING_TARGET" witness-sibling-missing >"$ROOT/sibling-missing.out" 2>"$ROOT/sibling-missing.err"; then
  bad 'the build succeeded after the Python-sibling model-defaults.json was removed from source and index'
else
  ok 'removing the Python-sibling model-defaults.json makes the build REFUSE'
fi
contains "$ROOT/sibling-missing.err" 'model-defaults.json' 'the sibling-dependency refusal did not name model-defaults.json'
[[ ! -e $SIBLING_MISSING_TARGET ]] || bad 'a missing Python sibling created a target'
cp -a -- "$SCRIPT_DIR/../model-defaults.json" "$SRC_COPY/model-defaults.json"
git -C "$ROOT/src" add -- scripts/controller/model-defaults.json
# A target that already holds something is refused too: a rollout must not merge a
# new tree into a half-built one.
mkdir -p -- "$ROOT/occupied"
printf 'stale\n' > "$ROOT/occupied/something"
if BUILD_STAGED "$ROOT/occupied" witness-4 >/dev/null 2>"$ROOT/occupied.err"; then
  bad 'the build wrote into a non-empty target'
else
  ok 'a non-empty target is refused'
fi
contains "$ROOT/occupied.err" 'not empty' 'the non-empty refusal was not explained'
[[ $(cat "$ROOT/occupied/something") == stale ]] || bad 'the refusal overwrote the target it refused'
# A LATE failure — after bin/ is populated — must also leave nothing behind. The
# pre-flight refusal above cannot show this: it exits before any file is written,
# so a build that dies mid-copy would still leave a partial tree and this witness
# (removed once, in review, for exactly that reason) would not notice. A staged
# builder whose manifest step is broken is a late failure that is easy to induce.
LATE_SRC=$ROOT/late-src/scripts/controller
mkdir -p -- "$LATE_SRC" "$ROOT/late-src/agctl"
cp -a -- "$REAL_SCRIPT" "$LATE_SRC/build-deploy-tree.sh"
while IFS= read -r rel; do
  mkdir -p -- "$LATE_SRC/$(dirname -- "$rel")"
  cp -a -- "$SCRIPT_DIR/../$rel" "$LATE_SRC/$rel"
done < <(BUILD --list)
cp -a -- "$REPO_ROOT/agctl/src" "$ROOT/late-src/agctl/src"
git -C "$ROOT/late-src" init -q
git -C "$ROOT/late-src" add -A -- scripts/controller
# Break the manifest step so the build fails AFTER the copy loop has run.
python3 - "$LATE_SRC/build-deploy-tree.sh" <<'PY'
import sys
path = sys.argv[1]
text = open(path).read()
needle = '    while IFS= read -r rel; do sha256sum -- "bin/$rel"; done < <(sorted_set; generated_set) | LC_ALL=C sort'
assert needle in text, "the late-failure witness no longer matches the manifest step it breaks"
text = text.replace(needle,
                    '    false  # a deliberate late failure, after the copy loop')
open(path, "w").write(text)
PY
LATE_TARGET=$ROOT/late-tree
mkdir -p -- "$LATE_TARGET"  # reproduce the review's pre-existing EMPTY target
if bash "$LATE_SRC/build-deploy-tree.sh" "$LATE_TARGET" late-fail >/dev/null 2>"$ROOT/late.err"; then
  bad 'a build with a broken manifest step reported success'
else
  ok 'a build that fails after the copy loop exits non-zero'
fi
if [[ -d $LATE_TARGET && -z $(find "$LATE_TARGET" -mindepth 1 -print -quit) ]]; then
  ok 'a LATE failure leaves the pre-existing target empty, with no partial tree'
else
  bad "a late failure left a partial tree at $LATE_TARGET ($(find "$LATE_TARGET" -type f 2>/dev/null | wc -l) files)"
fi

# --- 5. every claimed file is deployed, and nothing from tests/ is -------------------
# The claim is --list, plus the two files a tree carries beside bin/. Asking the
# BUILDER what it deploys is the only way to judge the set it actually copies.
BUILD --list > "$ROOT/claimed.txt" || fail '--list failed'
claimed=0
while IFS= read -r rel; do
  claimed=$((claimed + 1))
  [[ -e $TREE1/bin/$rel ]] || bad "the script claims to deploy $rel but bin/ has no such file"
done < "$ROOT/claimed.txt"
(( claimed > 0 )) || fail '--list printed nothing'
ok "all $claimed claimed file(s) are present in the built bin/"
# The tests are the gate's input, not a deployment (PLAN §4b): they read the repo
# tree and a deployed copy would be a second, stale set.
leaked=$(cd -- "$TREE1" && find . \( -name 'test-*.sh' -o -name 'test_*.py' -o -name 'test-*.mjs' \
  -o -name 'test-*.py' -o -name 'mutate-sources.py' -o -name 'mutation-runner.sh' \) -print)
if [[ -z $leaked ]]; then
  ok 'nothing from tests/ is deployed'
else
  bad "test files leaked into the tree: $leaked"
fi
if [[ ! -d $TREE1/bin/tests ]]; then
  ok 'the tree carries no bin/tests directory'
else
  bad 'bin/tests was deployed'
fi
if [[ ! -d $TREE1/bin/docs && ! -d $TREE1/bin/reports ]]; then
  ok 'neither docs/ nor reports/ is deployed'
else
  bad 'the design record or reports were deployed'
fi

# --- 6. MANIFEST.sha256 covers EVERY file except itself and VERSION -----------------
# Derived from the tree on disk, not from --list: a file the builder copied but
# forgot to hash would otherwise be invisible to both.
tree_files=$(cd -- "$TREE1" && find . \( -type f -o -type l \) -print \
  | sed 's#^\./##' | grep -vxF -e MANIFEST.sha256 -e VERSION | LC_ALL=C sort)
manifest_files=$(awk '{ print $2 }' "$TREE1/MANIFEST.sha256" | LC_ALL=C sort)
if [[ $tree_files == "$manifest_files" ]]; then
  ok 'MANIFEST.sha256 covers every file in the tree except itself and VERSION'
else
  bad "the manifest and the tree disagree: $(diff <(printf '%s\n' "$tree_files") <(printf '%s\n' "$manifest_files") | head -5)"
fi
# The manifest must be VERIFIABLE FROM ANYWHERE, i.e. its paths are relative to the
# tree. Absolute paths would pass above and fail `sha256sum -c` from a copy.
if grep -q ' /' <<<"$manifest_files" || grep -q '^\./' <<<"$manifest_files"; then
  bad 'a manifest path is absolute or carries a leading ./'
else
  ok 'every manifest path is relative to the tree'
fi
if (cd -- "$ROOT" && cp -a "$TREE1" relocated && bash "$REAL_SCRIPT" --verify relocated >/dev/null 2>&1); then
  ok 'a tree verifies after being copied to another root'
else
  bad 'a copied tree did not verify, so the manifest paths are not portable'
fi

# --- 6b. --excluded names the three directories and the builder, and runs at all ----
# It was a dangling variable (`$EXCLUDED_NOTE`) under `set -u`, so the mode aborted
# instead of printing: a mode no test calls is a mode nobody has run.
if BUILD --excluded >"$ROOT/excluded.out" 2>&1; then
  ok '--excluded exits 0'
else
  bad "--excluded failed: $(cat "$ROOT/excluded.out")"
fi
for needle in 'docs/' 'reports/' 'tests/' 'build-deploy-tree.sh' 'run-gate.toml'; do
  contains "$ROOT/excluded.out" "$needle" "--excluded does not name $needle"
done
ok '--excluded names the excluded directories, the builder and the gate config'

# --- 7. THE LAYOUT IS ONE THE FIVE RESOLVERS CAN REACH ------------------------------
# Measured 2026-12-15 (PLAN §4b, corrected): these five references only resolve under
# a bin/ that keeps pi-ctl/, pi-shims/ and hooks/ as SUBDIRECTORIES and carries the
# generated controller-config.json projection at the bin/ level. The witness RUNS each
# resolver rather than asserting a path string, because a string can agree with a
# builder that is wrong.
verify_ref() {   # <name> <test-command...>
  local name=$1; shift
  if "$@" >/dev/null 2>&1; then ok "$name"; else bad "$name"; fi
}
verify_ref 'pi-ctl-launch.sh:253 resolves "$SCRIPT_DIR/pi-ctl/extension.mjs"' \
  test -f "$TREE1/bin/pi-ctl/extension.mjs"
verify_ref 'h-pi-job.sh:1187 resolves "$SCRIPT_DIR/pi-shims" with the three shims' \
  bash -c 'for s in pkill killall pgrep; do [[ -x $1/pi-shims/$s ]] || exit 1; done' _ "$TREE1/bin"
if [[ -f $TREE1/bin/controller-config-projection.mjs && -f $TREE1/bin/controller-config.json ]]; then
  ok 'the deployed tree carries controller-config-projection.mjs and the generated controller-config.json'
else
  bad 'the deployed tree is missing controller-config-projection.mjs or bin/controller-config.json'
fi
# The deployed tree has NO agctl/src to spawn: the Node reader must fall back to the GENERATED
# bin/controller-config.json and read a value from it. Run node against the tree, with a clean
# environment (no AGCTL_SRC / AGCTL_CONTROLLER_CONFIG_JSON / host TOML) so the deployed path is the
# one exercised.
deployed_doc=$(env -u AGCTL_SRC -u AGCTL_CONTROLLER_CONFIG_JSON -u AGCTL_CONTROLLER_TOML \
  HOME="$ROOT/empty-home" XDG_CONFIG_HOME="$ROOT/empty-home/xdg" node --input-type=module -e '
import { pathToFileURL } from "node:url";
const mod = await import(pathToFileURL(process.argv[1]).href);
const { doc, origin } = mod.controllerConfigProjection();
process.stdout.write(JSON.stringify({ schema: doc.schema, version: doc.schema_version, force: doc.fields["context.controller.force_tokens"].value, origin }));' \
  "$TREE1/bin/controller-config-projection.mjs" 2>"$ROOT/deployed-node.err")
if [[ -n $deployed_doc ]]; then
  ok 'a deployed Node reader falls back to bin/controller-config.json and reads a value from it'
else
  bad "a deployed Node reader could not read bin/controller-config.json: $(cat "$ROOT/deployed-node.err")"
fi
# The generated file is the WHEEL-DEFAULT projection (clean environment), byte-identical to a fresh
# clean-env projection from the checkout's agctl/src: a host value baked in at build time would differ.
clean_projection=$(mktemp "${TMPDIR:-/tmp}/clean-projection.XXXXXX")
if env -i HOME="$ROOT/empty-home" XDG_CONFIG_HOME="$ROOT/empty-home/xdg" PATH="/usr/bin:/bin" \
    python3 -I -c 'import sys
sys.path.insert(0, sys.argv[1])
from agctl.controller_config_main import main
raise SystemExit(main([], sys.stdout))' "$REPO_ROOT/agctl/src" > "$clean_projection" 2>"$ROOT/clean-projection.err"; then
  if cmp -s "$clean_projection" "$TREE1/bin/controller-config.json"; then
    ok 'bin/controller-config.json is the clean-environment wheel-default projection'
  else
    bad 'bin/controller-config.json differs from a clean-environment projection of the wheel defaults'
  fi
else
  bad "the clean-environment projection probe failed: $(cat "$ROOT/clean-projection.err")"
fi
rm -f -- "$clean_projection"
# And --verify, which compares the manifest to the tracked inventory, must FAIL if the generated
# file is pruned from both the tree and the manifest: it belongs to the expected set.
TREE2D=$ROOT/tree2d
BUILD "$TREE2D" witness-2d >/dev/null 2>&1 || fail 'a fresh tree was needed for witness 2d and the build failed'
rm -- "$TREE2D/bin/controller-config.json"
awk '$2 != "bin/controller-config.json"' "$TREE2D/MANIFEST.sha256" > "$ROOT/manifest-pruned-config"
mv -- "$ROOT/manifest-pruned-config" "$TREE2D/MANIFEST.sha256"
if BUILD --verify "$TREE2D" >"$ROOT/verify2d.out" 2>&1; then
  bad '--verify PASSED after the generated bin/controller-config.json and its manifest row were removed'
else
  ok '--verify FAILS when the generated bin/controller-config.json is pruned with its manifest row'
fi
contains "$ROOT/verify2d.out" 'bin/controller-config.json' 'the generated-file prune failure did not name bin/controller-config.json'
if node -e 'const p=require("path"),fs=require("fs");
  const hook=p.resolve(p.dirname(process.argv[1]),"../hooks/ctx-hooks.py");
  process.exit(fs.existsSync(hook)?0:1)' "$TREE1/bin/pi-ctl/core.mjs" 2>/dev/null; then
  ok 'pi-ctl/core.mjs:318 resolves ../hooks/ctx-hooks.py'
else
  bad 'pi-ctl/core.mjs:318 cannot reach bin/hooks/ctx-hooks.py'
fi
# The hook loads its typed controller configuration at import time through the
# snapshot (no JSON policy file), so running it from the deployed tree is the only
# proof it starts at that depth (bin/hooks/). The deployed tree carries no agctl/src
# beside it; a deployed host supplies the agctl wheel in its venv, and the gate names
# the checkout's source through AGCTL_SRC the same way.
if AGCTL_SRC="$REPO_ROOT/agctl/src" python3 "$TREE1/bin/hooks/ctx-hooks.py" --help >/dev/null 2>"$ROOT/hook.err"; then
  ok 'hooks/ctx-hooks.py starts from the deployed tree with the typed controller configuration'
else
  bad "hooks/ctx-hooks.py could not start from the deployed tree: $(cat "$ROOT/hook.err")"
fi
# lib.sh derives the defaults file from ITS OWN directory: a miss is a WARNING, not a
# refusal (lib.sh:394), so this must be asserted on the message, not the exit code.
if HOME=$ROOT/libhome AGCTL_SRC="$REPO_ROOT/agctl/src" bash -c '. "$1/lib.sh"; controller_init' _ "$TREE1/bin" \
     >"$ROOT/lib.out" 2>"$ROOT/lib.err"; then :; else bad 'lib.sh could not be sourced from the deployed bin/'; fi
if grep -q 'committed default set is missing' "$ROOT/lib.err"; then
  bad 'lib.sh did not find .env.controller beside itself (it ran on steam)'
else
  ok 'lib.sh finds .env.controller beside itself'
fi
# The SAFE-ALIAS names are symlinks to their script, and the deployed tree must keep
# that shape: a copy would be two files that can drift apart.
alias_ok=1
[[ -L $TREE1/bin/pi-impl.sh ]] || alias_ok=0
[[ $(readlink "$TREE1/bin/pi-impl.sh") == h-pi-job.sh ]] || alias_ok=0
verdict "$(( alias_ok == 1 ? 0 : 1 ))" 'pi-impl.sh stays a symlink to h-pi-job.sh'

printf '\n%s\n' "$( (( fails == 0 )) && echo 'test-build-deploy-tree: ALL PASS' || echo "test-build-deploy-tree: $fails FAILED" )"
exit $(( fails > 0 ? 1 : 0 ))
