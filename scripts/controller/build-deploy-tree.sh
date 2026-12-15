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
#            A TARGET that exists and is not empty is REFUSED: a rollout must not
#            merge into a half-built tree.
#   VERSION  the string written to <target>/VERSION. Omitted: the DEPLOY_VERSION
#            environment variable; omitted: `git describe --always --dirty` of
#            this script's checkout.
#
#   --verify DIR   check DIR against DIR/MANIFEST.sha256 and exit non-zero, naming
#                  every file that is missing or modified, and every file present
#                  in DIR that the manifest does not cover.
#   --list         print the exact set this script deploys, one path per line,
#                  RELATIVE to this script's directory (i.e. to bin/ in the tree).
#   --excluded     print what is deliberately NOT deployed, and why.
#
# The tree built:
#   <target>/bin/<each deployed file at its repository-relative path>
#               (pi-ctl/..., pi-shims/..., hooks/ctx-hooks.py keep their subdirectory)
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
# (a required source file is missing, the target is not empty, the staged tree
# does not resolve its own references, or no version string could be produced).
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

# REQUIRED: files a deployed script opens BY PATH, plus the runtime files that are
# mode 100644 and would otherwise be indistinguishable from "the builder chose not
# to ship it". Every entry is measured, not guessed, and each names its consumer.
# Their presence is ASSERTED in the source, because the deploy set is otherwise
# derived from what exists: a runtime file deleted by accident would silently
# shrink the tree instead of refusing it (measured: that is exactly what happened
# to `pi-review-argv` before this list existed).
REQUIRED_FILES=(
  .env.controller                      # lib.sh:394 reads $lib_dir/.env.controller
  BRIEF-TEMPLATE.md                    # the brief template a controller pastes
  context-policy.json                  # ctx-hooks.py:204, pi-ctl/core.mjs:14, ctl-keepalive.sh:62
  continue-empty-completion.md         # h-pi-job.sh:878
  dev-profiles.toml                    # dev_profile.py:17
  finisher-generic.md                  # resume-usage-limited.sh:155
  implementer-prompt-rules.md          # h-pi-job.sh:890, h-claude-job.sh:109, h-codex-job.sh:104
  implementer-run-and-selfcheck-block.md  # linked by BRIEF-TEMPLATE.md:311-323
  implementer-successor-block.md       # linked by BRIEF-TEMPLATE.md:252
  implementer-yield-block.md           # h-pi-job.sh:903, h-codex-job.sh:120
  model-defaults.json                  # account-home.py:26, claude-window.sh:90
  opendesign-accounts.py               # h-pi-review.sh:268, h-pi-job.sh:1306 (mode 100644)
  pi-ctx-extension.js                  # h-pi-job.sh:908, pi-ctx.sh
  pi-ctx-note-extension.js             # h-pi-job.sh:850
  pi-pidns-bash                        # pi-ctl-launch.sh:254, h-pi-job.sh:1244
  pi-pidns-bash-worker.sh              # run by pi-pidns-bash (mode 100644)
  pi-pidns-extension.js                # pi-ctl-launch.sh:252, h-pi-job.sh:1245
  pi-resume-lib.sh                     # sourced by pi-new-resume.sh:29 (mode 100644)
  pi-review-argv                       # pi-review.sh, h-pi-review.sh, h-pi-job.sh:842
  pi-rpc-driver.py                     # h-pi-job.sh:1091, pi-run-ctl.sh:117 (mode 100644)
  resume-lib.sh                        # sourced by compact-resume.sh:42 (mode 100644)
  review-prompt-rules.md               # h-pi-job.sh:891, h-claude-job.sh:111, h-codex-job.sh:106
  rules.md                             # linked by BRIEF-TEMPLATE.md (house rules)
  series-review-prompt-rules.md        # h-pi-job.sh:892, h-claude-job.sh:114, h-codex-job.sh:109
)
# NOT DEPLOYED, by name. Everything else at the top level ships AS-IS, which is the
# safe direction: a tree carrying one file too many is harmless, and a tree MISSING
# one that a script opens by path is broken in a way the scripts report as a missing
# file rather than a bad deployment. That is the measured hazard REQUIRED_FILES
# exists for -- several runtime files are mode 100644 and are NOT executable
# (`resume-lib.sh`, `opendesign-accounts.py`, `pi-rpc-driver.py`,
# `pi-pidns-bash-worker.sh`, `pi-resume-lib.sh` are sourced or run through an
# interpreter), so "deploy what is optional" would silently omit them.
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

# Deployed files that live in a SUBDIRECTORY, because a resolver names that path.
# Explicit rather than "the whole subdirectory": pi-ctl/ also holds `test-core.mjs`,
# which is a test and must not ship, and a blanket copy would carry it.
SUBDIR_FILES=(
  hooks/ctx-hooks.py                   # pi-ctl/core.mjs:318; policy at bin/context-policy.json
  pi-ctl/bridge.mjs                    # `node bridge.mjs watch|ack` (core.mjs:6 import chain)
  pi-ctl/core.mjs                      # imported by extension.mjs:2 and bridge.mjs:6
  pi-ctl/extension.mjs                 # pi-ctl-launch.sh:253
  pi-shims/killall                     # h-pi-job.sh:1187
  pi-shims/pgrep                       # h-pi-job.sh:1187
  pi-shims/pkill                       # h-pi-job.sh:1187
)

# The exact file a flattened `bin/` would break, asserted against the staged tree.
# Each row is <label> <path relative to bin/ that must exist>; the path is what the
# resolver in the label computes. A row here that cannot resolve makes the build
# refuse, so a future layout edit cannot publish a tree the scripts cannot use.
LAYOUT_REFS=(
  "pi-ctl-launch.sh:253 \$SCRIPT_DIR/pi-ctl/extension.mjs|bin/pi-ctl/extension.mjs"
  "h-pi-job.sh:1187 \$SCRIPT_DIR/pi-shims|bin/pi-shims"
  "pi-ctl/core.mjs:14 dirname()/../context-policy.json|bin/context-policy.json"
  "pi-ctl/core.mjs:318 ../hooks/ctx-hooks.py|bin/hooks/ctx-hooks.py"
  "hooks/ctx-hooks.py:204 parent.parent/context-policy.json|bin/context-policy.json"
  "lib.sh:394 \$lib_dir/.env.controller|bin/.env.controller"
)
# The shim set is a PATH, so its presence is not enough: the shim names are the
# interface (h-pi-job.sh:1188 iterates them and refuses the launch if one is absent).
LAYOUT_SHIMS=(pkill killall pgrep)

# --excluded prints the names above with their reasons, the three directories it
# never descends into, and the builder. The reasons live in the array comments and
# are NOT restated here: a second copy is a copy that drifts.
print_excluded() {
  local row
  printf 'Deliberately NOT deployed. Everything else at the top level ships as-is,\n'
  printf 'so a new entry point needs no edit here; --list shows the resulting set.\n\n'
  for row in "${EXCLUDED_ROWS[@]}"; do
    printf '  %s\n' "${row/$'\t'/ }"
  done
  printf '\n  %s   the builder itself: a build tool, never run from a deployed tree\n' "$SELF_NAME"
  printf '  docs/     the design record (272 KB); nothing deployed opens it\n'
  printf '  reports/  investigation notes (32 KB)\n'
  printf '  tests/    the gate'"'"'s input; they read the repo tree (PLAN §4b)\n'
  printf '\nA subdirectory is never copied whole: pi-ctl/ also holds test-core.mjs, and\n'
  printf 'that is a test. --list shows every deployed path.\n'
}

die() { echo "build-deploy-tree.sh: $*" >&2; exit 2; }

# The exact deploy set: sorted, relative to $SRC. Every top-level file and symlink
# is deployed unless EXCLUDED_ROWS names it or it is this builder, so a new script
# needs no edit here. A DELETION cannot be caught this way (the set is derived from
# what exists), which is why REQUIRED_FILES is asserted in refuse_missing.
# SUBDIR_FILES is listed first because a subdirectory is never copied whole.
deploy_set() {
  local name row skip
  for name in "${SUBDIR_FILES[@]}"; do printf '%s\n' "$name"; done
  while IFS= read -r name; do
    [[ $name == "$SELF_NAME" ]] && continue   # the builder is a build tool, not runtime input
    for row in "${EXCLUDED_ROWS[@]}"; do
      skip=${row%%$'\t'*}
      [[ $name == "$skip" ]] && continue 2
    done
    printf '%s\n' "$name"
  done < <(cd -- "$SRC" && find . -maxdepth 1 \( -type f -o -type l \) -print | sed 's#^\./##')
}

sorted_set() { deploy_set | LC_ALL=C sort -u; }

# A missing source is a REFUSAL before anything is created, so a failed build never
# leaves a partial tree for `current` to point at.
refuse_missing() {
  local name missing=()
  # The explicit required set FIRST, because the deploy set is derived from what
  # exists and cannot report a deletion.
  for name in "${REQUIRED_FILES[@]}" "${SUBDIR_FILES[@]}"; do
    [[ -e $SRC/$name || -L $SRC/$name ]] || missing+=("$name")
  done
  if (( ${#missing[@]} )); then
    printf 'REFUSED: required source file(s) missing from %s:\n' "$SRC" >&2
    printf '  %s\n' "${missing[@]}" >&2
    exit 2
  fi
  # A listing that produced nothing reads as a pass, because the loop above then
  # checks no row at all. The entry points every deployed controller needs are
  # named, so an empty or mis-rooted listing cannot be taken for a full deployment.
  for name in lib.sh ctl .env.controller context-policy.json hooks/ctx-hooks.py; do
    [[ -e $SRC/$name ]] || die "required entry point $SRC/$name is missing"
  done
  # The two files §4b's forbidden layout would separate must be siblings at the
  # source too, or the deployed tree inherits the break.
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

# verify_dir DIR — `sha256sum -c` inside DIR, then the other half: a file PRESENT
# but not listed. A truncated copy fails the first check; a stray or substituted
# file fails the second. Every failure is named.
verify_dir() {
  local dir=$1 rc=0 rel listed out
  local manifest=$1/MANIFEST.sha256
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
  listed=$(awk '{ print $2 }' "$manifest" | LC_ALL=C sort)
  while IFS= read -r rel; do
    [[ $rel == MANIFEST.sha256 || $rel == VERSION ]] && continue
    grep -qxF -- "$rel" <<<"$listed" || { echo "EXTRA: $rel is in $dir but not in MANIFEST.sha256" >&2; rc=1; }
  done < <(cd -- "$dir" && find . \( -type f -o -type l \) -print | sed 's#^\./##' | LC_ALL=C sort)
  [[ -f $dir/VERSION ]] || { echo "FAIL verify: $dir/VERSION is missing" >&2; rc=1; }
  if (( rc == 0 )); then
    echo "PASS verify: $dir matches MANIFEST.sha256 ($(wc -l < "$manifest") files)"
  else
    echo "FAIL verify: $dir does not match MANIFEST.sha256" >&2
  fi
  return "$rc"
}

# Failure cleanup: a tree built at a path this run CREATED is removed, so a refused
# build leaves nothing for `current` to point at. A pre-existing directory is never
# removed: main() only merges into one that is empty, and never claims to have
# created it.
BUILD_TARGET=
BUILD_TARGET_CREATED=0
remove_failed_target() {
  local rc=$?
  if (( rc != 0 )) && [[ $BUILD_TARGET_CREATED == 1 && -n $BUILD_TARGET ]]; then
    rm -rf -- "$BUILD_TARGET"
  fi
  return "$rc"
}

main() {
  local target=${1:-} version_arg=${2:-} rel ver
  refuse_missing
  ver=$(version_string "$version_arg")
  if [[ -z $target ]]; then
    target=$(mktemp -d "${TMPDIR:-/tmp}/agctl-deploy.XXXXXX")
    BUILD_TARGET_CREATED=1
  elif [[ -e $target ]]; then
    [[ -z $(ls -A -- "$target") ]] || die "target $target is not empty; refusing to merge a deployment into it"
  else
    BUILD_TARGET_CREATED=1
  fi
  BUILD_TARGET=$target
  trap remove_failed_target EXIT
  mkdir -p -- "$target/bin"
  while IFS= read -r rel; do
    mkdir -p -- "$target/bin/$(dirname -- "$rel")"
    # -a: a SAFE-ALIAS name is a symlink to its script (pi-impl.sh -> h-pi-job.sh),
    # so the deployed tree keeps that shape instead of becoming two copies.
    # `|| exit 2` is NOT decoration: under `set -e` a failing command inside the
    # loop body of a process substitution loop does not abort the enclosing
    # function (measured), so a swallowed `cp` failure would leave a partial tree.
    cp -a -- "$SRC/$rel" "$target/bin/$rel" \
      || die "cannot copy $SRC/$rel into $target/bin/$rel"
  done < <(sorted_set)
  printf '%s\n' "$ver" > "$target/VERSION"
  # The layout check runs BEFORE the manifest, so a tree the scripts cannot use is
  # never described as complete, and never published.
  resolve_layout "$target" || die "the tree staged at $target does not resolve its own references; nothing was published"
  # Manifest last, so it can only describe a tree that is already complete.
  # Limit, stated: sha256sum follows a symlink, so a link and a plain copy of the
  # same script carry the SAME digest; the manifest proves content, not link shape.
  (
    cd -- "$target" || exit 1
    while IFS= read -r rel; do sha256sum -- "bin/$rel"; done < <(sorted_set) | LC_ALL=C sort
  ) > "$target/MANIFEST.sha256"
  # Verify what was just built before declaring it good: a copy that lost a byte is
  # caught here, while the tree is still not the one `current` points at.
  verify_dir "$target" >/dev/null || die "the tree built at $target does not verify; nothing was published"
  echo "$target"
}

case ${1-} in
  --verify)
    [[ -n ${2-} ]] || die '--verify needs a directory'
    verify_dir "$2"
    exit $?
    ;;
  --list) sorted_set; exit 0 ;;
  --excluded) print_excluded; exit 0 ;;
  '') main ;;
  *) main "$@" ;;
esac
