<!-- Evidence scrub 2026-11-10: environment-specific host identities, addresses, controller paths, and key material were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
# cmru — Configurable Multi Release Utility

One release CLI for a **central registry of independently-versioned products** that share a
**single** GitHub Releases page. cmru gives each product its own `<prefix><semver>` tag line and a monorepo-safe per-product "latest" (GitHub's repo-global *Latest* badge can only point at one release; cmru's resolver fixes that).

> **The repository-wide `releases/latest` / "Latest" badge is meaningless here — don't link it.**
> GitHub assigns that badge to the newest non-draft, non-prerelease release of ANY product in this
> repository, and it can only be moved, never cleared (measured 2026-12-10: `make_latest: false` is
> ignored; only `true` on another release moves it). It therefore names a different product after
> almost every release. For "the current release of product X", use the per-product pointer cmru
> publishes (`<prefix>-latest` release with `latest.json`) or cmru's own `<prefix>-v*` resolver —
> never `releases/latest`. Precisely because of this, cmru does not publish releases as
> prerelease/draft: those would disappear from the installer's own resolver.

cmru is **just the orchestrator**: it owns the generic git/host mechanics (tags, commits, GitHub Releases, ghcr pruning, the `latest.json` pointer) and calls each project's own `build`/`push`/`clean` step commands for the artifact-specific work. No project logic is hardcoded in cmru.

Retained design record:
[CHANGES.md release-friction analysis](docs/ANALYSIS-CHANGES-FRICTION-2026-11-08.md).

## Install

cmru depends on the **`cli-extended`** wheel (`cli-extended>=0.8.0`, the shared CLI
contract layer). It is published to GitHub Releases only, never PyPI: the bare name is
unclaimed there, so a plain `pip install cmru` or `pip install -e .` would query the
index for it. Install it first, from the release, verified by the sha256 in
`cli-extended-latest/latest.json`, then install cmru offline:

```bash
# 1. the released cli-extended wheel (url + sha256 come from the pointer; never an index)
python3 -m pip install --no-index --no-deps ./cli_extended-<version>-py3-none-any.whl
# 2. cmru from a built wheel or the checkout: no index, no dependency resolution
python3 -m pip install --no-index --no-deps ./cmru-<version>-py3-none-any.whl
python3 -m pip install --no-index --no-deps -e .      # developer checkout; provides `cmru`
# or in one command, resolving the dependency from a local wheelhouse only:
python3 -m pip install --no-index --find-links ./wheelhouse ./cmru-<version>-py3-none-any.whl
```

The guided `cmru init` wizard asks its questions with the optional `questionary` prompt
driver, which is the `interactive` extra: install the wheel file with the extra
(`python3 -m pip install --no-index --find-links ./wheelhouse './cmru-<version>-py3-none-any.whl[interactive]'`;
the wheelhouse must then also hold `questionary` and its dependencies). Name the wheel
file rather than `cmru[interactive]`: pip records the wheel's provenance
(`direct_url.json`) only for a direct requirement, and a real `cmru release` refuses a
controller installed without it. Neither cmru nor
cli-extended is on a package index, so `cmru[interactive]` always needs `--find-links`
pointing at the release assets (or the GitHub release URL) that carry both wheels. A run whose options
already carry every fact needs no terminal and no extra.

A `get.py` bundle that declares `[[project.installer.wheels]]` for cli-extended installs
it first, hash-locked, with `--no-index --find-links` (`cmru installer render`; the order is enforced
by the generated installer, not by the declaration order). The `tester-unified` image
installs the released wheel by sha256 before cmru, and gate lanes use that installed
wheel, never a `libraries/cli-extended/src` source root.

CMRU's local tag inspection requires Git 2.43 or newer. Check `git --version`
before running release or cleanup workflows. A multi-repository release reads
tag policy from each family's selected source snapshot and checks all tagged
repositories before dispatching any family, then passes those exact commits to
the family launchers. The launchers verify that source again and refuse if it
moved after preflight: HEAD and feature-source modes re-read the exact commit,
while `--from-origin-main` fetches `origin/main` again. A resumed
release checks the committed candidate's tag policy before running its child;
when an in-repository orchestration change moves a project config, its secret
overlay is still read from the caller's checkout and handed to the child over a
private pipe, never copied into the snapshot. Project config symlinks resolve within that
snapshot from the selected repository path, even if the caller's checkout still
points at an older target, and their targets must retain the `cmru.toml` filename.
The selected `--config` link may use another basename when its tracked target is
named `cmru.toml` or `cmru.orchestration.toml`; CMRU resolves the target from the
snapshot before it chooses the config kind.
CMRU refuses to resume when a tag push may have landed without a completed release
record or when a recorded release has not reached `origin/main`; it keeps that
candidate for inspection. The reason is in the
[local tag inspection design](docs/DESIGN-GUIDE.md#local-tag-inspection-requires-git-243).
The [consumer guide](docs/CONSUMERS.md#git-version-for-local-tag-inspection)
shows the prerequisite check.

The wheel installs the single `cmru` entrypoint (the `cmru-agent` and `cmru-controller`
companions were retired on 2026-10-05). It uses CMRU's registered CLI grammar; `cmru --help` lists
root verbs, and `cmru help <verb>` (or `<verb> --help`) shows that verb's exact
options. The old release-scoped `--abandon` switch is removed; use
`cmru abandon [BRANCH]` for a retained release transaction.

The installed `cmru` executable is portable: run it from a project directory,
repository, or CMRU root, or pass `--config /path/to/cmru.toml`. Without an
explicit path it searches ancestors to the filesystem root for the nearest
`cmru.orchestration.toml`; that file establishes the CMRU root and may serve
several repositories below it. A nested orchestration file starts a new root.

To build CMRU itself before any CMRU wheel is installed, use the supported
fresh-checkout bootstrap script. It imports handlers from `src`; the wheel bytes
are built in the dedicated `wheel-builder` image, so the host does not need the
`build` package. The image is built FROM the local `tester-base` tag (the script builds
it from public upstream inputs when absent), so no published vbpub image is needed. The handlers also need `cli_extended`,
so the script normally obtains the released wheel, verifies its sha256, and
unpacks it into a private temporary directory on `PYTHONPATH` (nothing is
installed into `$CMRU_BOOTSTRAP_PYTHON`). For a zero-release estate, explicitly
set `CMRU_BOOTSTRAP_CLI_EXTENDED=source`; the script builds the library from
this checkout at CMRU's declared floor with a `+bootstrap.source` suffix. Also
supply an explicit temporary CMRU version with
`SETUPTOOLS_SCM_PRETEND_VERSION_FOR_CMRU` (required when the checkout has no
`cmru-v*` tag; the zero-release guide pins it either way). It never falls back
from a missing release automatically. The offline form is
`CMRU_BOOTSTRAP_CLI_EXTENDED_WHEEL` plus
`CMRU_BOOTSTRAP_CLI_EXTENDED_SHA256`. A digest mismatch stops the bootstrap
before anything is built:

```bash
cd "$(git rev-parse --show-toplevel)"
SETUPTOOLS_SCM_PRETEND_VERSION_FOR_CMRU=0.0.0+bootstrap.source \
  CMRU_BOOTSTRAP_CLI_EXTENDED=source ./cmru/build-initial-standalone.sh
. cmru/dist/bootstrap-artifacts.env
"${ESTATE_PYTHON:?set ESTATE_PYTHON to the Python that will own the cmru command}" \
  -m pip install --no-index --no-deps --force-reinstall \
  "$BOOTSTRAP_CLI_EXTENDED_WHEEL" "$BOOTSTRAP_CMRU_WHEEL"
export PATH="$(dirname "$ESTATE_PYTHON"):$PATH"
cmru --version
```

The script builds only committed bytes: the wheel builder mounts the live working tree while
the script claims HEAD's identity (its version and `SOURCE_DATE_EPOCH`), and this wheel becomes
the controller of later releases. Before any Docker command, the host probe included, it
refuses when a tracked file, an untracked file, or a Git-ignored file that would still be
packaged differs from HEAD under `cmru/pyproject.toml`, `cmru/src` and `libraries/worktree/src`
(and, in source mode, the `cli-extended` library it builds); an unreadable Git state is a
refusal too. Commit, stash or remove the listed paths and rerun.

The image is defined by [`wheel-builder/Dockerfile`](../wheel-builder/Dockerfile).
The bootstrap script checks its `org.vbpub.wheel-builder.kind` label and
rebuilds the configured image tag from that Dockerfile when the tag is missing
or points to a different image; an MDT devcontainer tag cannot silently stand
in for the source-built wheel builder. Before any Docker/Buildx work it proves
on the Docker host, for the exact slice it then passes to Docker, that the build
slice and the gates slice (`CMRU_TESTER_CGROUP_PARENT`, from
`$CGROUP_PARENT_DEV_GATES`) are loaded units, and refuses a typo'd, unloaded,
missing or unprobeable one; `cmru handler wheel-build` makes the same proof
before every build. The script writes
`cmru/dist/bootstrap-artifacts.env`: the exact paths and SHA-256 digests of the
CMRU and `cli-extended` wheels it built, and installs nothing. The block above
installs exactly those wheels (`cli-extended` first) into the Python environment
you choose and puts it on `PATH`; no `cmru` command exists until you do.
For the complete zero-release sequence and dependency order, see
[`docs/BOOTSTRAP-FROM-ZERO.md`](../docs/BOOTSTRAP-FROM-ZERO.md).
The script also prints the install commands using those recorded paths.
After installing the two wheels, all subsequent builds use the `cmru` console
script.

The wheel installs the operator command `cmru`. It also carries the bootstrap-only `python -m cmru.handlers`
alias (it runs the same `cmru handler` builder; project steps and the templates always use
`cmru handler <verb>`, and `python -m cmru.handlers` exists only for the fresh-checkout bootstrap above),
the `cmru.bundle` and `cmru.runner` Python libraries, the `worktree` library they use, and its
agent skill as package data (`cmru/skills/cmru-cli`); install it with `cmru skills install`
(`cmru skills check` verifies it, `cmru doctor` reports the whole environment; there is no
`.claude/skills` source tree). The `cli-extended` library is NOT inside
the wheel: it is the declared dependency above. Use installed console scripts
for operator commands; the retired module CLI aliases for bundle, runner, and
the operator scripts refuse and direct callers to the supported interface. See the
[design rationale](docs/DESIGN-GUIDE.md#one-declared-cli-grammar) and the
[consumer adoption guide](docs/CONSUMERS.md#using-the-wheel-and-component-interfaces).

## The model: declared outputs and explicit behavior

Each project declares its released output vocabulary in `artifacts = [...]` (`wheel`,
`oci-image`, `tarball`, or `bundle`). That is a machine-readable inventory for release
history and retained artifacts—not a profile that injects build, Docker, or publishing
behavior. Every action is an explicit project step.

`[project.version].strategy` determines version discovery. `[project.release].git_tag`
separately states whether CMRU mints and pushes an annotated Git tag. `build_step` names
the step which makes retained outputs. `commit_generated` lists the only mechanical tracked
outputs CMRU may commit before its gate. This permits a GitHub wheel release, an image-only
registry publication, or a combined image+bundle release without hidden behavior.

Every project also declares its runtime owner explicitly:

In `[runtime]`, set `kind = "none"` or `kind = "ciu"`. `none`
means the project command owns any one-shot tooling it starts. `ciu`
means the project step may use the isolated workspace's CIU adapter and must
declare the CIU roots it needs. CMRU never infers this from Docker or Compose
commands and refuses a missing or unknown value. The workspace identity is
passed to steps as `CMRU_WORKSPACE_ID`, together with the workspace path and
source Git root, so runtime evidence can be tied to the exact candidate.
When a project step invokes `cmru`, CMRU supplies a temporary launcher bound to
the same runtime that started the transaction, puts it first in `PATH`, and
verifies its identity before the step starts. Project environment setup cannot
silently redirect nested CMRU commands to another installed wheel.
The rationale is in the [runtime-bound project command design](docs/DESIGN-GUIDE.md#project-commands-use-the-transactions-cmru-runtime),
and the complete config pair is in [CONSUMERS.md](docs/CONSUMERS.md#1-the-two-files).

Wheel projects may opt into installation after a successful retained build or
published release with `[project.auto_install]`, and may invoke one remote push
hook with `[project.remote_rollout]`. Both are project-local and disabled when
absent. CMRU verifies the retained wheel and passes one event to the hook; the
hook selects its own hosts. A remote failure is reported as `DEGRADED` while a
published release and tag stand. Cockpits do not update themselves: a human
invokes the rollout or configures this hook. Local installation resolves
`rollout-cockpit-tools.sh` from `CMRU_ROLLOUT_INSTALLER` (absolute executable
path) or `PATH`; an installed CMRU wheel does not assume a source checkout. See the
[rollout design](docs/DESIGN-GUIDE.md#post-transaction-rollout-is-a-project-decision)
and the [adoption example](docs/CONSUMERS.md#opt-in-post-transaction-rollout).

## Verbs

```bash
cmru status                       # preview changed projects + next versions (read-only)
cmru release                      # isolated: prepare → gate → tag → build → publish → promote
cmru release --from-origin-main   # release fetched origin/main instead of the checked-out commit
cmru release --dry-run            # preview release plan and known gate preconditions
cmru release --resolve-versions   # explicitly refresh selected version pins in the transaction
cmru release --allow-dev-versions # explicitly accept and print internal dev-build pins
cmru release ciu                  # one project
cmru changelog assay --backfill-tag assay-v0.1.0  # catalog a pre-history release
cmru standards                    # strict config + project-framework conformance
cmru standards pwmcp --update     # safely update CMRU-owned revision markers
cmru build   <name>               # isolated local build of the checked-out commit; retains logs/artifacts, then removes worktree
cmru build   <name> --from-origin-main  # build fetched origin/main instead of HEAD
cmru worktrees                    # list retained failed build/release worktrees
cmru gate-snapshots               # list retained release-gate snapshots (read-only)
cmru gate-snapshots --remove --dry-run  # preview removing the ones proven unneeded
cmru gate-snapshots --remove      # remove them (and drop stale records); a live or unprovable gate is never touched
cmru gate-snapshots --remove --include-current  # also the resumable one at its source commit
cmru abandon --dry-run            # inspect exact retained release candidates, no writes
cmru abandon <branch> --yes       # abandon exactly the named verified candidate
cmru abandon <branch> --config /path/to/cmru.orchestration.toml
cmru dependencies                 # show + preflight the project dependency graph
cmru dependencies --write         # refresh its generated root-TOML comment block
cmru run ciu --dry-run            # preview selected/default steps and commands
cmru tool-deps                    # verify declared tool dependencies: integrity/authenticity/freshness
cmru tool-deps --allow-stale-tool-deps   # proceed despite a stale (behind-latest) pin
cmru tool-deps --refresh <provider-project>  # deliberate external/copy artifact re-vendor + pin/hash update
cmru versions adopt [all|P[,P...]] [--dry-run]   # derive registry targets from manifests
cmru versions resolve [all|P[,P...]] [--target ID ...] [--request-budget N] [--dry-run] # resolve eligible versions and write native artifacts
cmru versions preview [all|P[,P...]] [--json]    # fresh state: declines, and stale records (exit 4)
cmru versions drift [all|P[,P...]] --image REF   # image label vs committed pin (exit 4 on drift)
cmru publish <name> --from-checkout    # explicit: caller-worktree push step
cmru publish <name> --build-output ID  # publish exact retained build bytes
cmru resolve <name>               # resolve the current "latest" (version/tag/url/sha256)
cmru cleanup --remove-assets 30d --dry-run  # preview age-based remote cleanup
cmru cleanup --remove-assets 30d --yes      # apply the reviewed cleanup actions
cmru cleanup ciu --delete-unmanaged-release-tag ciu-wheel-latest --dry-run
cmru cleanup ciu --delete-unmanaged-release-tag ciu-wheel-latest --yes
cmru cleanup ciu --delete-build-output <commit-date>_<commit> --dry-run
cmru abandon /absolute/path/reported/by/cmru --yes   # discard a retained failed build worktree
cmru version                      # print the CMRU version
cmru --version                    # estate-wide top-level compatibility spelling
cmru installer render ciu --config cmru.orchestration.toml --output ciu-get.py  # render from installed wheel
cmru installer check ciu --config cmru.orchestration.toml --installer ciu-get.py  # exit 1 if the committed file drifted
cmru --help                       # generated verb catalog; use `cmru help <verb>` for options
```

The GitHub resolver reads the selected release's `.sha256` sidecar with bounded retries for
transient network errors, timeouts, HTTP 429, and HTTP 5xx responses. It stops immediately on
other HTTP 4xx responses or invalid digest content; see the
[checksum-sidecar retry design](docs/DESIGN-GUIDE.md#github-checksum-sidecar-reads-use-bounded-retries).

### Conventional Commit scopes in multi-project commits

With `version.strategy = "conventional"`, a scope matching a configured project name or
alias limits that commit's feature or breaking bump to the matching project. For example,
`feat(assay)!: change verdict format` requests a major bump for Assay when the same commit
also touches Run-Gate. An unscoped breaking subject still affects every changed project.
Unknown scopes keep the historical path-based behavior so a typo or new scope cannot silently
downgrade a breaking change. Status, release tags, generated changelog headings, and release notes
use the same configured project-scope registry. See the [scope-bump design](docs/DESIGN-GUIDE.md#known-project-scopes-localize-version-bumps)
and [consumer example](docs/CONSUMERS.md#scoping-conventional-commits-in-a-multi-project-release).

These are representative operator workflows. The complete registered grammar,
including nested handler verbs, the supported
handlers module adapter, every option, and the required semantic review table, is maintained
in the [canonical CLI spec](docs/SPEC.md#s-cli9-canonical-cli-grammar-and-semantic-audit).

`cleanup` applies the configured remote asset policy: GitHub Release records and their
assets, release tags covered by that policy, and GHCR package versions. `--policy` selects
EVERY `<prefix>-v*` Release and tag of a project except `<prefix>-latest`, `keep_release_tags`
and, only when `[cleanup] max_age_days` is set, Releases published within that window. `--remove-assets AGE`
is a different grammar: estate-wide, selected by `release_tag_prefixes` and the command-line `AGE`, and it
ignores `max_age_days` (see the table in [CONSUMERS](docs/CONSUMERS.md#running-configured-steps-and-previewing-cleanup)). Run it
only while no `cmru release` is in flight on the estate: `cleanup` takes no release lock
(KI-101) and would treat a tag a release just pushed, whose Release does not exist yet, as a
stale tag. Every mutating cleanup
mode first displays pending actions and asks for confirmation; `--yes` accepts that displayed
set, and `--dry-run` stops after the preview. CMRU applies the captured target IDs and names
after confirmation instead of rediscovering targets, so an asset that appears or ages into the
policy while the prompt is open is not added without a new preview. For each Git tag, it also
captures the exact local and remote object IDs and deletes only refs that still point to those
objects when confirmation is applied. A tag created after the preview or retargeted meanwhile
is left for a later preview. CMRU refuses a successful remote tag listing that contains malformed
records, invalid Git refs, or tags outside the requested prefix, so an incomplete listing cannot
silently omit a tag from the cleanup plan. Inspect origin access and rerun the preview after
correcting the Git response. Before deleting a GitHub Release
record, CMRU re-fetches its
captured Release ID and skips it if the tag, update time, asset inventory, or displayed eligibility
changed. Before deleting a GHCR version, CMRU re-fetches its exact ID and skips it if its update
time or container tag set changed, or it no longer qualifies. If CMRU skips a Release, it also
keeps that Release's Git tag. Whole-package deletion is planned only for a package CMRU can read
during the preview; CMRU re-fetches its ID before deletion and skips if that ID changed. A GitHub
404 for a package or version means it may be absent or inaccessible, so CMRU reports that it
cannot verify cleanup and does not certify absence. The `ghcr_packages = ["*"]` selector (KI-117) resolves
only to packages GitHub links to the configured repository (and only when a project publishes an
`oci-image`); it never expands to the whole account, and cmru refuses it outside the repository
(pass explicit package names instead). The GitHub whole-package delete endpoint is name-addressed, so this identity recheck
is immediately before the request rather than an atomic compare-and-delete. A declared `steps.clean` and its
generated-file commit are included in the same plan. The preview's `CMRU_VERSION` is an estimate;
after confirmation, the clean step receives the highest-semver Release that actually survived
the applied actions. If the step changes files, CMRU
commits them even when no release tag was deleted, staging only paths that became dirty during
the step; paths already dirty when the confirmed plan starts remain outside it. Cleanup does not
remove a retained local release transaction or its `cmru-release-*` candidate
branch. `abandon` is
that separate lifecycle operation: it shows the exact scope, worktree, and remote candidate
ref before confirmation, rejects evidence of publication or promotion, and keeps its refusal
closed when transaction metadata or origin state is unclear, including when a successful
origin lookup omits `origin/main` or reports a malformed ref. `--dry-run` performs no
branch, worktree, sidecar, or remote mutation. New release transactions record the exact
origin tag set before release work starts. Abandonment refuses selected-scope origin tag refs
added, removed, or retargeted during the attempt, including refs whose tags point at the original
snapshot commit. The check compares
the full tag-ref inventory for release prefixes in the recorded project scope, so an added,
removed, or retargeted scoped ref blocks abandonment even if it is not reachable from the candidate;
other projects' prefixes do not. After
confirmation, CMRU rechecks the inspected branch and tag refs and deletes the candidate with
an exact `--force-with-lease`. The tag comparison covers only prefixes for projects in the
recorded scope. CMRU removes a local release tag during abandonment only when its sidecar proves
that the candidate attempted to push that exact object and the origin snapshot proves it is new.
An unexplained local-only tag in a selected project's namespace blocks abandonment; inspect it
and, if it is an unneeded local ref absent from origin, remove it with `git tag -d TAG` before
retrying. An older retained candidate without a tag snapshot is withheld when a scoped remote tag
reachable from it cannot be classified as pre-existing. See the [cleanup and abandonment design](docs/DESIGN-GUIDE.md#remote-cleanup-and-local-transaction-abandonment).
If the release used an external orchestration file to define a multi-project scope,
pass that same file with `cmru abandon --config PATH` so CMRU can inspect the complete
release policy before deciding whether abandonment is safe.

When the transaction scope is recorded, use `cmru abandon`: it rechecks and removes the origin
candidate branch when the transaction recorded that push. For a failure before scope metadata
exists, `cmru abandon` refuses and the only supported manual cleanup is the guarded
[pre-scope recovery procedure](docs/CONSUMERS.md#recovering-candidates-without-scope-metadata).

`cmru worktrees` includes retained paths recorded by Git even when they are not
reachable through the current bind mount. Its `prunable` field reports Git's
registration marker, not filesystem visibility; the listing preserves the
reported commit and withholds actions for marked entries. Every offered action
still validates the exact checkout before changing Git state. See the
[Git-family design note](docs/DESIGN-GUIDE.md#git-family-is-separate-from-cmru-root).

For a retained release, `cmru worktrees` also shows the recorded project scope
and a scope-safe resume command. `cmru release --resume PATH` derives that saved
scope when one is available; an explicit target must match it. A resume also keeps
the exact version the first attempt recorded: a release started with `--minor` or
`--set-version X` resumes as that same version without repeating the flag, and a
flag that would pick another version is refused before anything changes (see the
[version-plan design](docs/DESIGN-GUIDE.md#a-retry-keeps-its-recorded-version-plan-d-001)). Pass the same
`--config PATH` again if the failed release used an external config; the path is
not recorded in the transaction. Older candidates without scope metadata require
an explicit target after inspection. For scripts, release rows in
`cmru worktrees --json` expose `project_scope` and `project_scope_state`:
`project_scope_state` is exactly `recorded`, `missing`, or `unreadable`, and
`project_scope` is the recorded project-name array only in the `recorded` state
(otherwise `null`). Build rows omit both fields. See the
[release recovery design](docs/DESIGN-GUIDE.md#release-resume-keeps-its-recorded-scope)
and [consumer steps](docs/CONSUMERS.md#resuming-a-retained-release) for the JSON
handling rules.

A legacy release worktree without a shared CMRU ownership record is adopted only when its
registered Git worktree, release branch, shared Git family, and valid release-progress commit
in the candidate history all agree. CMRU writes the ownership record before
starting the resumed child; a branch name or child environment alone never
authorizes an in-place transaction.

## Supply-chain age-windowed versions

`cmru versions` selects registry releases older than the configured age window (14 days by
default) for `.pypi`, `.npm`, `.go`, `.oci`, and `.github-release` targets. A `.github-release`
target resolves a WHEEL published on a versioned GitHub Release: the release tag carries the
version, `asset` names the wheel, and the digest is read from the `.sha256` sidecar published
beside it -- never from that release's `latest.json` pointer. Its record carries the asset name,
its URL and the sha256 of the bytes the resolve downloaded and verified. OCI targets use `selection = "semver"`
by default; set `.oci.selection = "rolling"` to age-check a literal rolling tag such as
`26-slim` or `bookworm-slim`. Rolling-tag records include the registry manifest digest, and
`preview` detects a digest change even when the tag is unchanged. `adopt` derives package targets from
project manifests using the configurable discovery scope: shipped dependencies by default,
including explicitly selected Python extras, or all supported manifest groups when opted in.
Adoption writes target declarations only. `resolve` assigns `resolved_regime` when it records a
selected version: `released` by default, or `dev-build` with `--dev-build`. Legacy records without
the field stay unclassified.
`resolve` is the explicit write step for resolved state and native lock or
constraint outputs; `preview` queries registries and reports the current recorded and eligible
versions without writing. A release timestamp exactly at the age cutoff is eligible; only later
timestamps are refused. Go `.info` times are VCS commit times, and OCI image-created timestamps
are publisher supplied; CMRU calls both out in warnings and the report. For multi-platform OCI
indexes, known Docker attestation manifests are excluded from runtime age calculation. Go targets
also check a constrained pseudo-version and use
the proxy's `@latest` fallback when no listed version matches. An OCI target may declare
`.oci.internal = true` when the estate publishes that image. This defaults its target age window to
zero; an explicit target `age_window_days` still wins. CMRU never infers internal status from an
image name. A resolve inside a Go workspace can
update `go.work` and `go.work.sum` along with module files; inconsistent Go timestamps fail closed.
These commands do not run as part of
build, release, gate, or a schedule. An age-window refusal (a target whose only candidates are
newer than its cutoff) exits `4` — refused by policy, nothing written — while a declaration that
no registry answer can satisfy exits `2`. A refused `resolve` reports every target it could not
resolve in one run rather than stopping at the first, and reports `4` only when all of those are
age-window refusals (a declaration problem among them keeps `2`). Read
[the design guide](docs/DESIGN-GUIDE.md#supply-chain-age-windowed-version-determination) for the
scope policy and timestamp choices, and use the
[consumer examples](docs/CONSUMERS.md#using-a-supply-chain-age-window)
to configure targets and consume the generated artifacts, and
[the wheel-pin example](docs/CONSUMERS.md#pinning-a-wheel-published-on-a-github-release-and-checking-the-image-against-it)
for a release-asset target. `cmru versions drift --image REF` compares a built image's recorded
label with the committed record and exits `4` when they disagree; it is read-only and runs one
`docker image inspect`. Registry HTTPS redirects are followed
without forwarding credentials to a different origin; see the guides for the credential behavior.

Both version spellings print exactly one `cmru <version>` identity line to
stdout and exit 0 without diagnostics on stderr. At every parser depth,
`--help`, usage, missing-argument, unknown-argument, and other configuration
diagnostics begin with the CMRU headline as line 1. Normal command output is
unchanged. The compatibility rationale is in the
[design guide](docs/DESIGN-GUIDE.md#top-level-version-compatibility).

`cmru release --skip-gates REASON` releases **without running the `run-tests` gate**, as an explicit,
recorded operator decision: the reason is required, shown as a `[WARN]` and in the plan and `--dry-run`,
recorded in the transaction, and published as `Released without gates (operator): REASON` in each GitHub
Release body. It skips nothing else, never excuses a project that declares no gate, and is refused with
`--resume` (a resume uses the recorded choice); the post-tag body retry `cmru publish --release-tag` restates it from evidence or refuses until you declare `--gates-ran`/`--gates-skipped`; see the
[design guide](docs/DESIGN-GUIDE.md#an-ungated-release-is-an-explicit-recorded-flag-cmru-skip-01).

`release` detects changed projects, runs their explicit prepare/gate/tag/build/push/promote
contract in dependency order, and retains a failed transaction for diagnosis. It publishes
from the exact gated candidate commit and supplies its SHA to each gate as the protected
`CMRU_RELEASE_GATE_COMMIT`. For a CMRU-derived release plan, it also supplies the exact
planned version as protected `CMRU_RELEASE_GATE_VERSION`; external-version projects have no
CMRU-planned version. Both values are cleared on ordinary steps and cannot be set by project
environment configuration. Around each gate, artifact build, and publish step, CMRU checks
tracked file bytes and modes against that commit and refuses index flags that can hide edits;
ignored logs and build outputs remain allowed. It then promotes that same commit to `origin/main`
in default HEAD and explicit origin-main modes; feature-source mode skips promotion.
If main
advanced during the gate, CMRU merges `origin/main` into the candidate (up to three attempts, never
a rebase or force-push) unless the new commits touched the project's own paths or conflict; see
[promotion](docs/RELEASE-TRANSACTIONS.md#promotion-when-originmain-advanced-rel-04). A build
failure after the tag push rolls that tag back so `--resume` works; once publishing began the tag
is kept and the message prints exact recovery
([post-publication recovery](docs/RELEASE-TRANSACTIONS.md#post-publication-recovery)).
The exact release tag must be on `origin` before CMRU starts the build or publisher. After a
failed push, CMRU checks origin: if the tag is absent, it removes that exact local tag and retains
an untagged candidate that can be resumed; if origin confirms the exact candidate tag, it
continues; when origin cannot be checked, it retains the tag and candidate for inspection.
A same-name origin tag pointing to another object is a conflict, so CMRU retains the local
tag and candidate for inspection instead of treating that state as absence.
A promotion that cannot merge `origin/main` safely fails closed and leaves the candidate
branch/worktree for diagnosis; CMRU never rebases a candidate after building its public artifact. Resume retries only a
pre-tag candidate; a release-plan refusal during resume also retains the existing candidate
and its origin backup branch. See
[KI-06](KNOWN_ISSUES_TODO_BACKLOG.md#ki-06--durable-post-tag-publication-resume--open-scoped-deliberately).
If publication succeeded but promotion did not, the process exits non-zero after preserving the
published artifacts, the origin release branch and its tagged commit, and the retained worktree;
`origin/main` and local `main` remain at their prior tips. Merge the release branch into `main`
(fast-forward or `--no-ff`, preserving the tagged SHA), then run
`cmru abandon <release-branch>`.
No credential file is ever copied into a release worktree, new or retained: when resuming,
CMRU resolves the credential on the host and hands it to the resumed child over a private pipe.
Release planning refuses when Git cannot read a project's history; it does not
treat a failed history query as an unchanged project. See the
[versioning design](docs/DESIGN-GUIDE.md#release-history-errors-refuse-the-plan).
`build` creates an isolated, commit-addressed local output record. To publish those exact bytes,
use the ID printed by `cmru build` with `cmru publish <project> --build-output ID`. CMRU
revalidates the manifest and every artifact digest before invoking that project's declared
`push` step. Built-in wheel and tarball handlers consume the retained files and rehash every
staged upload against `build.json` before contacting GitHub; a changed copy is refused. A custom
publisher must read `CMRU_BUILD_OUTPUT_ROOT`, compare any staged copy with `build.json` before
uploading it, and must not create or move Git refs when this option is used.
Publication is refused if prepare or build left any tracked or untracked source-tree changes in
the retained record; ignore expected untracked generated output paths such as `dist/` in the
project's `.gitignore`, without hiding source paths. Ignore rules do not hide modified tracked
files.
Built-in publishers require the existing versioned release/tag to identify the recorded source
commit and require the existing `-latest` release/tag; they update release assets in place and
create no Git refs or release records. They capture each existing Release ID and tag commit, then
recheck both before updating metadata and before each asset deletion or upload. GitHub offers no
atomic compare-and-update endpoint, so a remote change after a successful recheck can still race
the next API call. Generated sidecars and `latest.json` use temporary copies, so the retained
inventory remains reusable. A retained stable build older than the highest current
version can refresh its versioned assets, but CMRU leaves `-latest` on the newer release. CMRU
checks again before writing the pointer in case a newer release appeared during the upload. This
does not promote a source branch. `release`
remains the source-first tag/build/publish/promote workflow. See the [KI-10 decision](KNOWN_ISSUES_TODO_BACKLOG.md#ki-10--publish-retained-build-output-by-id--shipped).
After the transaction, CMRU reports whether caller `main` was synchronized. A dirty caller
checkout (tracked or untracked changes; ordinary ignored files only matter when `origin/main`
would overwrite one) is left untouched before any rebase attempt,
including when an explicit origin-main release used `--allow-uncommitted`; see the [caller-main cleanup guidance](docs/RELEASE-TRANSACTIONS.md#caller-main-cleanup)
and normative [S-CLI.5a](docs/SPEC.md#s-cli5a--default-source-projects-release-one-after-another-not-in-a-shared-batch).
When another linked worktree owns local `main`, CMRU leaves it untouched and prints its path
with `git -C <main-worktree> pull --ff-only` as the owner-scoped fast-forward command.

`cleanup --delete-unmanaged-release-tag TAG` is deliberately narrow migration maintenance:
it selects one project, accepts only that project's namespace, displays the exact GitHub
Release, then asks for confirmation unless `--yes` was supplied. It leaves the Git tag
untouched. It cannot
be mistaken for policy cleanup of normal immutable `<project>-v<semver>` releases.

## Logging and live diagnostics

Use the native release command directly—no wrapper or `2>&1 | tee ...` is required:

```bash
cmru release assay
```

It overwrites the root `cmru.release.log` with the complete release transcript. (`cmru status`
is read-only: it never touches that log, and it does not take `--log-append`/`--show-run-details`.)
The terminal stays readable: CMRU reports command labels, duration, known test-framework
success evidence, and concise failure excerpts. Detailed subprocess output is line-flushed to
the audit log and the transaction-local project files such as
`assay/logs/cmru/run-tests.log`. A successful release retains those project logs, declared
artifact directories, and explicitly declared gate evidence by default before removing the
worktree: logs move to `assay/logs/cmru-release/<immutable-tag>/`, declared directories move
into `assay/artifacts/<immutable-tag>/` with the existing hash inventory in `release.json`, and
gate evidence moves into `assay/evidence/cmru-release/<immutable-tag>/` with an `evidence.json`
source-commit/hash manifest. Pass `release --discard logs`, `--discard artifacts`, or
`--discard evidence` (repeatable) to opt out of each half.

```bash
cmru release mdt-cockpit --show-run-details
cmru release assay --log-append
cmru release assay --log-prefix-time-short
```

`--show-run-details` also streams raw Docker/test output to the terminal. `--log-append`
preserves the prior root and per-step logs, adding an exact `---` divider before the new run.
CMRU sets `PYTHONUNBUFFERED=1` for Python child processes and flushes every received line;
non-Python tools must still flush their own output. `--log-prefix-time-short` adds
`HH:MM:SS` before CMRU's existing severity prefix. INFO/WARN/ERROR are colour-coded only on
an interactive terminal; `cmru.release.log` and pipes remain plain ANSI-free text.

Each command is supervised for its whole process group. The step ends when its own child exits,
not when every descendant has closed the inherited output pipe. A descendant that still holds
the pipe after the two-second drain produces one `[WARN] ...` on stdout and one `[cmru] ...`
entry in that step's log; it is named but never killed. A silent command becomes a step failure
at its no-progress bound, with the winning configuration key and the pre-signal process tree
printed in the diagnostic. Streamed bytes are diagnostic text: malformed UTF-8 is written as U+FFFD
without changing the child's exit status. Captured probes use strict text decoding.

## Project framework and templates

Each project owns one complete `cmru.toml` contract: identity, versioning, release artifacts,
environment, and every runner step. That file is portable to a fresh repository root. A
monorepo's nearest `cmru.orchestration.toml` contains central GitHub/target facts,
selection, order/dependencies, cleanup, and no project commands. It establishes the CMRU root.
`template_revision = 5` lets
`cmru standards` identify stale adoption without inventing project behavior. Ready-to-copy
examples are [`templates/cmru.toml.tmpl`](templates/cmru.toml.tmpl) and
[`templates/cmru.orchestration.toml.tmpl`](templates/cmru.orchestration.toml.tmpl).

`cmru standards --update` changes only those CMRU-owned markers. It never rewrites a project’s
build/publish commands; a remaining warning is a real policy decision to review.
Runner controls live in the project’s `[steps.<name>]` table, require explicit `quiet`, and
require `quiet = true` for the normal summary-only transcript; use `--show-run-details` when
live subprocess output is required. They reject unknown keys. Put project-only data beneath `[project_metadata]` so a misspelled
execution setting fails before it can alter a release. `cmru.build.toml`, shell sourcing, and
configuration aliases are retired; there is no compatibility parser.

The optional top-level `[runner]` table currently owns one control:
`no_progress_timeout_seconds`. Its default is the finite 1800 seconds and there is no off value.
The optional key of the same name on a step wins; otherwise the project value applies. Both
values must be numeric, not boolean, finite, and greater than zero, and unknown `[runner]` keys
are refused with exit 2. The timeout is an inactivity bound, not a maximum runtime. Its failure
diagnostic names the exact source key that won. An optional
`steps.<name>.progress_paths` is a list of non-empty path strings whose file
size or mtime growth also counts as progress; relative paths resolve against
that command's `cwd`. This lets a step whose child is silent on stdout (for
example a release gate forwarding its nested lane's progress) stay alive on
real work, while a file that never grows leaves the timeout unchanged. Invalid
values are refused with exit 2. A project may omit both levels:
revision 5 remains unchanged, and `cmru standards` remains valid for existing projects.
`steps.clean` receives only this resolved timeout and source through the cleanup-specific
contract; cleanup's quiet output, environment, command/cwd mapping and `logs` root do not change.

The stock `tester-gate` command additionally requires an explicit tester image, memory,
combined memory/swap, CPU ceiling, process ceiling (`CMRU_TESTER_PIDS_LIMIT`, passed as
`--pids-limit`), host-systemd probe image, and the host gates slice
(`CMRU_TESTER_CGROUP_PARENT`, normally `${CGROUP_PARENT_DEV_GATES}`) in `[env]`. A gate that
uses `--enable-docker` must also declare its nested-Docker image and that sidecar's own limits
(`CMRU_TESTER_DIND_MEMORY`, `CMRU_TESTER_DIND_CPUS`, `CMRU_TESTER_DIND_PIDS_LIMIT`). The probe
and DinD images run privileged, so they must be `@sha256:`-pinned and already present locally:
they are started with `--pull=never`. The stock `wheel-build`
handler resolves the wheel-builder image from its explicit environment or the nearest
enclosing CMRU configuration, and it proves its `CMRU_DOCKER_CGROUP_PARENT` /
`$CGROUP_PARENT_DEV_BACKGROUND` slice is a real host systemd unit (`LoadState=loaded` with a
non-empty `FragmentPath`, probed on the Docker host through the same pinned probe image used by
`tester-gate`, placed in `CMRU_TESTER_CGROUP_PARENT`) before it starts any build container; a
typo'd slice, an absent probe input, or an unavailable probe refuses with exit 3 and starts
nothing. `publish --from-checkout` refuses a release-prose source unless the local
`<prefix>-v<version>` tag points at the same commit as origin's tag of that name. To retry
an OCI release body after the image is already published, pass `--release-tag TAG`; this
runs only the configured metadata handler. See the [retry contract](docs/DESIGN-GUIDE.md#retrying-a-tagged-oci-release-body-runs-only-the-metadata-handler)
and its [consumer example](docs/CONSUMERS.md#retry-a-tagged-oci-release-body).
Before it probes the build slice, `wheel-build` verifies the probe's own placement
(`CMRU_TESTER_CGROUP_PARENT`) with `tester-gate`'s self-check, so a typo'd gates tier is
reported (naming that variable) rather than silently hosting every probe. These are release inputs, not CMRU defaults; pin immutable
digests in a production contract. Direct calls from a registered project resolve the
central orchestration environment even when they run outside a release step. See the
[configuration resolution design](docs/DESIGN-GUIDE.md#direct-wheel-build-uses-the-declared-image).
The CPU ceiling must be a finite decimal Docker can enforce (at least `0.00001` CPUs). CMRU
uses Docker's `--cpus` limit and refuses values below that bound before host probes. Docker
rejects `--cpus` and `--cpu-period` together, so CMRU does not set a separate CPU period.
See the [tester-gate CPU ceiling rationale](docs/DESIGN-GUIDE.md#tester-gate-workload-cpu-ceiling).
The workload and the DinD sidecar run under `--init` and, with the CPU, memory and pids
inputs, are bounded separately (the sidecar by its own `CMRU_TESTER_DIND_*` values). After the
command exits, cmru reads the container's own `pids.events`/`memory.events` (written by an
in-container wrapper to `.cmru/tester-gate-events-<uuid>.txt` in the worktree): a non-zero
`pids.events max` or `memory.events oom_kill`, or a missing/malformed file, makes the step exit
3 even if the command exited 0 (this includes tests that provoke an OOM kill on purpose). The
image's uid must be able to write `.cmru/` in the mounted worktree; a host/image uid mismatch
shows up as a missing events file. See [the tester-gate
contract](docs/SPEC.md#s26a--tester-gate-environment-preflight-ki-17).

`cmru tester-gate --dry-run` prints the exact workload Docker command and, when
`--enable-docker` is selected, the DinD startup command. It starts no container and skips
host slice and IO-support checks because those checks use temporary privileged containers.
The output names this limitation. Actual runs perform the checks before starting the gate;
the checks, DinD sidecar, and workload all use the configured gates cgroup parent. See
[the tester-gate contract](docs/SPEC.md#s26a--tester-gate-environment-preflight-ki-17).

## Release history is automatic

Every CMRU-managed project gets a project-local `CHANGES.md` by default. No project
script, config opt-in, or pre-created file is required. During `cmru release`, CMRU
derives the project-scoped git range, writes one marked entry, commits it with any
declared mechanical inputs, and runs the release gate against that commit. A tagged
release is headed by its pending version; an image-only release is headed
by the source revision it describes and advances a persisted source cursor. Generated
history and other declared mechanical outputs are excluded from the next source range.
If an image's private `prepare` step changed declared provenance but has no new source
commit, CMRU records a metadata-only history entry for that real new image; a clean
retained resume adds nothing.

For a project that has never had a release section, CMRU also creates the canonical
`## [Unreleased]` heading and `<!-- cmru: release history -->` marker with the first
generated entry. Write pending notes only under that exact `[Unreleased]` heading and
above the marker; never edit a dated generated section or add a draft dated heading.
CMRU still refuses duplicate or ambiguous structure and a document that already has
release history but no marker.

Generated history omits commits with more than one parent, regardless of subject; a
one-parent commit titled `Merge ...` remains included. Existing dated sections are not
mass-rewritten. The hand-edit guard identifies historical merge lines by commit parent
count. For an already-tagged section it compares against the nearest preceding release
tag so CMRU's own generated lines are not misreported as hand edits. `cmru release` also
refuses an already-tagged target before changelog work, names the existing tag, and tells
the operator to advance the project's release coordinate. CMRU-derived versions are
checked before prepare; an `external:VAR` version is checked after its prepare step creates
`cmru.vars`, before candidate push, gate, build, or publication. See
[why the history rules are deterministic and fail-closed](docs/DESIGN-GUIDE.md#release-history-is-deterministic-conservative-and-never-a-place-to-hide-notes).

Use `[project.release] changelog = "docs/CHANGES.md"` only to choose another
project-relative filename. `changelog = false` is the deliberate, reviewable opt-out.
Never add the usual `CHANGES.md` opt-in just to enable the feature—it is already on.

For a release that was published before this default existed, use the migration helper:

```bash
cmru changelog assay --backfill-tag assay-v0.1.0
git diff -- assay/CHANGES.md
git commit --only -m "docs(assay): backfill v0.1.0 release history" -- assay/CHANGES.md
```

It does not move the immutable tag. The resulting entry is visibly marked
`backfilled-after-release`; all future entries are source-first and carried by their
release tag.

### The GitHub Release body carries the version's curated notes

A GitHub Release published by a CMRU handler (`wheel-publish`, `tarball-publish`,
`oci-image-release`) is the
generated install/artifact block (artifact name, SHA256, verification and
resolve-latest instructions; for an image, its pull coordinate instead) followed by the **exact `## [X.Y.Z] - YYYY-MM-DD`
section of the project's changelog for the version being released**, verbatim. Pending
`## [Unreleased]` entries, including migration notes, are folded into that dated section
in the disposable release candidate before its gate and tag (HTML comments there stay in
`[Unreleased]`; a comment quoted in inline or fenced code is note text and moves with it). The publisher reads the
section from the exact tagged commit, so the tag and release body carry the same notes.
Every tagged release carries the notes in its changelog; `--no-build` never creates a
GitHub Release body. An **image-only release** (the project's own step pushes an OCI
image and uploads nothing to GitHub) publishes a body when its `push` step runs
`cmru handler oci-image-release --prefix <prefix> --image <registry/repository> --cwd <dir>`
after the image push: the body opens with the exact `<registry/repository>:<version>`
coordinate and its `docker pull` command (the version comes from the protected release
tag; there is no artifact name or SHA256), then carries the same tagged changelog
section. `--image` must name an **explicit registry**: its first component has a `.` or a
`:port`, or is `localhost` (`ghcr.io/owner/name`, `myhost:5000/app`, `localhost/app`).
`registry/team` or `myorg/app` is refused, because Docker would read the first word as a
Docker Hub namespace and `docker pull` would fetch a different image than the one released
(spell Docker Hub as `docker.io/<namespace>/<name>`). The handler writes release metadata only: it never builds or pushes an image
and never changes an uploaded asset, so a retry only refreshes the body. Because it
publishes externally visible metadata it must be the **last command** of the push step,
after the image push. **Before any side effect** (any `prepare` step, gate, tag or image
push) CMRU validates the configured command for every project it will ship: exactly one
`--prefix` (the project's release prefix without `-v`), `--image` (a repository with no
tag or digest) and `--cwd` (relative, resolving to the project root that holds the
changelog), nothing else, no command after it, and no other release-body handler in the
same step. `cmru release --dry-run` runs the same validator and refuses identically.
The check runs for every selected project before a dry run executes any `external:`
version `prepare` step, so a malformed handler cannot cause a write first.
Those checks prevent a bad configuration from reaching the release; they do **not** make
publication atomic. Before it writes, the handler re-verifies the release (ID, tag and
commit target) and the remote tag and refuses with no change if any differs. GitHub cannot
make that check atomic with creating or editing a release, so after EVERY write (create or
update) the release is read back and must carry the same ID, the same tag, **exactly the
intended body**, and the remote tag must still resolve to the release commit. If the
read-back differs, is missing or malformed, or cannot be reached, the handler reports that
the release **was written and not rolled back**, and the run does not count as published:
inspect the release and the tag before a retry. The read-back is by release ID (a create
reads the ID its response returned, an update the captured ID), retried a finite number of
times because GitHub may not serve a just-created release at once (not yet visible is a
different finding from the tag now belonging to another release), and it also checks that a
full-SHA `target_commitish` is the release commit. Once a POST or PATCH has been sent, an HTTP
error, a transport failure, or a malformed success body or record is **never** a clean
refusal: the write may have landed, so the handler reads the release back (by tag when a create
returned no usable ID), succeeds only if the exact ID, tag, body and target are verified, and
otherwise reports an **unknown outcome, not rolled back**, to be inspected before any retry. It
never resends the POST or PATCH. An image push without the handler still has the notes in its tagged
changelog but no GitHub Release body. The candidate reaches `main` only after a
successful publish and promotion; gate, build, publish, and promotion failures leave the
source branch's `[Unreleased]` unchanged. A dry run prints
the complete body between `----- begin release body -----` and `----- end release body -----`
and restores the changelog bytes. If no GitHub Release body will be published, the dry run
prints the candidate's tagged changelog section instead. This works for every configured
changelog path, and those paths remain
excluded from change detection. A project that opted out (`changelog = false`) gets the
generated body alone. A changelog without exactly one dated, non-empty section for that
version **refuses before the gate, tag or upload** instead of publishing a body without
notes. `cmru release --dry-run` uses the same builder as the publisher; for a wheel or
tarball only the artifact file name and SHA256, which exist only after the build, appear
as marked placeholders, and an `oci-image-release` preview is the complete body with no
placeholder at all.
A `--notes-env` text (`wheel-publish`, `tarball-publish`) only replaces the opening line
and cannot bypass the changelog section. See
[why](docs/DESIGN-GUIDE.md#release-bodies-carry-the-versions-curated-notes) and the
[adoption recipe](docs/CONSUMERS.md#release-bodies-and-curated-notes); for images, see
[why `oci-image-release`](docs/DESIGN-GUIDE.md#image-only-releases-get-a-body-through-oci-image-release-ki-78)
and its [adoption recipe](docs/CONSUMERS.md#image-only-releases-publish-the-body-with-oci-image-release).

## Reproducibility & the commit model

## Isolated release transactions

Run `cmru release` from your ordinary checkout—even if unrelated work is in progress.
An actual release must be launched from CMRU's installed non-editable wheel. CMRU
refuses a source-tree or editable controller and records the wheel and installed-file
digests in the release log; see the
[controller design](docs/DESIGN-GUIDE.md#release-uses-a-wheel-bound-controller) and
[bootstrap instructions](docs/RELEASE-TRANSACTIONS.md#bootstrap-when-the-release-engine-changes-in-the-same-wave).
By default cmru releases the exact checked-out commit and creates a temporary
`cmru-release-<YYYYMMDD_HHMMSS>-<scope>-<workspace-id>` worktree there. `--from-origin-main`
instead fetches and releases the `origin/main` snapshot. In either mode it reports, but never
refuses, local-main divergence: commits ahead of `origin/main` are included by a HEAD release and
will be carried by the release branch; being behind can make the post-release merge conflict. The
worktree name is chronologically sortable and flat, so the `.worktrees/` directory name is
byte-for-byte the branch name (true 1:1, matching ciu's `<prefix>-<YYYYMMDD_HHMMSS>-<feature>`
naming). The shared allocator derives a six-character lower-case base-36 identity from an explicit
canonical allocation path recorded in the shared workspace record (the final visible basename
contains that identity, so hashing the basename itself would be circular) and refuses collisions
while naming both paths. Worktrees retained under the
older nested `cmru/release/…` naming are still recognised. The selected source is recorded in the
transaction so resume cannot switch modes. This matters because setuptools-scm sees the
whole Git worktree: a harmless edit in another project can otherwise make a wheel dirty.

For a many-project scope too long for a filesystem name, the `<scope>` field becomes
`<N>-projects-<short-hash>` (KI-240); the full selected project list stays in the transaction
scope record used by resume and cleanup. Ordinary short scopes keep their readable names.
The release child reads registered project configs from this isolated snapshot; when the central
orchestration file is external, CMRU maps its project paths from the source Git root into the
snapshot.

Release reads the committed version records at that snapshot and never refreshes them implicitly.
Pass `--resolve-versions` to run `cmru versions resolve` once inside the new transaction and
commit its generated inputs before preparation and build. The refresh is refused with `--resume`;
`--from-worktree` still requires the source branch and fetched `origin/<branch>` to name the same
commit. A dry run performs resolver reads without writing the candidate.
The selected config must be tracked inside the candidate; resolve external CMRU config before
launching release so the refresh stays in the committed transaction.
An internal target whose committed record says `resolved_regime = "dev-build"` is refused and
named with the remedies `cmru versions resolve` or `--resolve-versions`. Use
`--allow-dev-versions` to accept the exception; CMRU prints each target, its regime and the
reason, and leaves the record unchanged. External dev-build records remain protected by the
age window and need no override.

cmru rejects every uncommitted change under a selected project's path: a HEAD release tags a real
commit and cannot silently omit it. Other caller paths do not affect the isolated snapshot.
`--from-origin-main` keeps the historical omission behavior and requires
`--allow-uncommitted` before project edits are knowingly left out. It is a usage refusal with the
default HEAD source, feature-source release, and resume. Local `main` being ahead is advisory,
never an upfront release refusal. Before touching any
project, cmru also checks the release plan itself against `origin` in two ways a purely local
read cannot: a project's latest tag must actually be published there under the SAME name AND
pointing at the SAME commit (never a local-only or same-named-but-different-object hand-made
tag), and `origin` must not carry a newer matching tag this local clone never fetched — either
always aborts with a named remedy. If a verified tag's commit is exactly the snapshot commit,
that's the ordinary state right after a completed release: cmru reports it and moves on, never
an error. Only a tag strictly *ahead* of the snapshot — pushed, but not yet in this snapshot's
history, almost always a half-completed prior release — aborts with a named remedy
(`--allow-tag-ahead-of-head` downgrades only that one deliberately). Any such plan-time refusal is a clean, typed failure that discards the
just-created worktree — never retains it, since no project's cycle ever started. In the
transaction worktree, cmru runs each changed project's required `run-tests` gate, then
promotes `origin/main` from the validated branch after the artifact step (README promotion note above).
If another writer advanced remote main, it is merged into the candidate when the project's own
paths are untouched; otherwise the final promotion fails closed after the artifact step. A
failure keeps the branch/worktree for diagnosis; success removes the local worktree after
optional evidence retention. The origin release branch is retained on success because it carries
the tagged commit, and the operator retires it with `cmru abandon` after the branch's merge state
is resolved.

Successful-release logs, declared `artifact_dirs`, and declared gate `evidence_paths` are
retained by default. Pass `--drain-root PATH` to move those validated coordinates directly to
an existing durable directory outside the caller worktree, preserving their immutable IDs and
`release.json` / `evidence.json` inventories. This is required in practice for releases driven
from a removable `rel-*` worktree. CMRU resolves and validates the root before dispatch,
workspace creation, tagging, building, publishing, or promotion; `--dry-run` performs the same
validation and prints the resolved destination without changing anything. A resumed release
reuses that preflight resolution and refuses a root inside its recorded transaction before
dispatching the child. CMRU refuses an absent drain root, one inside the caller worktree, a
symlinked root or destination, or an already occupied immutable coordinate. Without
`--drain-root`, a successful release keeps the existing local retention and prints one warning
naming every retained path plus this exact future-release remedy before reporting success. See the
[consumer recipe](docs/CONSUMERS.md#drain-release-evidence-from-a-rel-worktree) and the
[transaction contract](docs/RELEASE-TRANSACTIONS.md#successful-output-retention).

When selected products live in independent Git repositories, CMRU runs one isolated transaction
per Git family. Each repository gets its own lock, branch, workspace identity, and promotion
result; the coordinated release is ordered but cannot be one atomic cross-repository commit.

Since 6.2.0 (KI-82), `cmru release --from-worktree` is available for a clean, named non-main
branch already pushed to the same-named `origin/<branch>` at the exact same commit. It allows
that branch to diverge from local `main` and `origin/main`; CMRU does not push the source branch,
update either main, or synchronize local main. This mode currently supports one Git family per
release. It retains the generated CMRU candidate branch locally and on origin after publication
as the PR branch. A release may be public while its PR is open or blocked. Merge or fast-forward
the candidate so the tagged commit remains in `main`'s ancestry; squash and rebase change the
released commit identity. After that merge, run `cmru abandon <candidate> --dry-run` from a
checkout with release credentials (normally the main checkout) to preview safe retirement while
preserving public tags and assets. A failed pre-tag feature-source attempt retries with its
printed `cmru release --resume <candidate>` command; CMRU re-applies the recorded source mode
itself and refuses a candidate that has already published every project. See the [feature-worktree
design](docs/DESIGN-GUIDE.md#release-from-an-origin-backed-feature-worktree-ki-82) and
[consumer example](docs/CONSUMERS.md#release-from-a-pushed-feature-worktree).

If hosting automatically deletes the PR branch after merge, `cmru abandon` can still retire its
local transaction after verifying the exact published candidate commit is in `origin/main` and
rechecking the release tags. Branch absence alone never authorizes retirement.

```sh
cmru release ciu --from-worktree
cmru release ciu --from-worktree --secret-file /absolute/path/to/main/cmru.secret.toml
```

The explicit `--secret-file PATH` opts in to reading another worktree's root credential file.
When CMRU can identify the main worktree and file unambiguously, it may print the path as advice;
it never reads that file without the option. This capability shipped in cmru 6.2.0; with
`[github] token_source = "gh"` (KI-94) no secret file or `--secret-file` is needed at all.

`cmru build` uses the same transaction mechanics but stops before source release actions. It
builds the commit the invoking checkout or worktree is on (`HEAD`, pushed or not; KI-95). The
record's `build.json` notes `source_mode` (`head`|`origin-main`), and `publish --build-output`
refuses (exit 4) a `head` build whose commit is not in a freshly fetched `origin/main`. A HEAD build
warns about dirty tracked files outside the selected project directories. `--from-origin-main` builds the fetched
`origin/main` snapshot instead, with the ahead/behind checks. Uncommitted edits to the selected
projects are refused; `--allow-uncommitted` builds the committed state without them. On success it copies project logs to
`<project>/logs/<commit-date>_<full-commit>/` and declared artifact directories to
`<project>/artifacts/<commit-date>_<full-commit>/`, writes `build.json` with a SHA-256
inventory, then removes the worktree. These gitignored records can be consumed locally or sent
through `cmru publish --build-output ID` after CMRU rechecks their manifest and bytes. That
publication requires existing GitHub Release/tag targets; a stable version tag must resolve to
the build's recorded source commit. CMRU updates release assets without creating or moving Git
refs or promoting a source branch. It does not change the retained record while generating
publication metadata.
If the build or retention fails, CMRU keeps the exact
`cmru-build-<YYYYMMDD_HHMMSS>-<scope>-<workspace-id>` worktree and prints its
path. Run `cmru worktrees` to discover retained build/release worktrees, then use
`cmru abandon <absolute-path> --yes` only after inspection. An existing output
coordinate is never overwritten; remove it explicitly with
`cmru cleanup <name> --delete-build-output <id> --yes` before rebuilding that source.

`steps.prepare` is for deterministic source preparation, such as resolving an upstream
version. It may change only paths declared in `release.commit_generated`; cmru commits those
mechanical outputs before the gate. Use `version.strategy = "external:VAR"` when prepare
writes a derived version into `<project>/cmru.vars`: cmru reads it and owns the annotated tag.
A real release runs this selected preparation inside the disposable candidate before checking
the exact target tag; if the target is available, the normal preparation phase commits declared
outputs before the gate. During `release --dry-run`, CMRU runs only this declared external-version
preparation inside the disposable candidate first, so the preview includes the version the real
run would use. It performs no gate, tag, build, push, or promotion, and never writes the caller
checkout. See the [release-order rationale](docs/DESIGN-GUIDE.md#external-version-preparation-and-tag-preflight).
Never use a build or publish step to make an unreviewed source commit.
See [the release-transaction guide](docs/RELEASE-TRANSACTIONS.md) for recovery,
project-author requirements, and the current gate-adoption audit.

## Nested wheel projects

`cmru dependencies` holds a project's root `pyproject.toml` to its declared
`depends_on` list: a first-party requirement without the matching edge fails the
preflight. When the wheel lives below the project root, list that file in
`cmru.toml` so it is held to the same rule, for example
`wheel_pyprojects = ["client/pyproject.toml"]` under `[project]`. The refusal names the
consumer, the provider and the nested file.

## Tool dependencies

A project's OWN tests/tooling may consume a first-party artifact released by ANOTHER
project in the same estate. Internal vbpub consumers such as cmru use the selected
worktree's `assay/` source directly from their run-gate lane, so they need no
`[[project.tool_dependencies]]` entry and cannot silently drift behind the source
being reviewed. A genuinely external or copied consumer may still vendor an
immutable artifact and declare it below.

`[[project.tool_dependencies]]` in `cmru.toml` makes that edge explicit; the
[consumer config example](docs/CONSUMERS.md#1-the-two-files) shows a complete loadable
project and orchestration pair.

`cmru dependencies` reports it as a third edge kind (`tool`, alongside `declared` and
`artifact`) but — deliberately, and permanently — never validates it against
`project_order`: routing it through that same check would make cmru→assay a cycle
against assay→cmru and refuse to load a config that is not actually broken.

`cmru tool-deps` runs three DISTINCT checks per declared dependency, never conflated in
either code or their messages:

* **Integrity** — do the vendored bytes match the recorded `sha256`? Local only, no
  network, always resolvable.
* **Authenticity** — does that hash equal the digest of the PUBLISHED release asset, for
  that project and exact pinned version? A file named `assay-1.0.0.pyz` is not thereby
  assay 1.0.0 — the published bytes are downloaded and hashed; the filename only picks
  which asset to fetch, never evidence of authenticity by itself.
* **Freshness** — is the pin the HIGHEST released version for that project? The staleness
  check, independent of authenticity: a pin can be authentic and simultaneously stale.

A stale or mismatched tool dependency is an **error by default** — both for `cmru
tool-deps` and inside `cmru release`'s own preflight (same phase as the tag-verification
preflight, before any project's cycle starts; scoped to only the projects this run
actually releases; runs identically for `--dry-run`). `--allow-stale-tool-deps` overrides
staleness only — there is no override for an integrity or authenticity failure. A fresh
clone with nothing released yet, or an unreachable network, is reported as a THIRD,
explicit `unresolved` outcome — never as a pass, and never as a failure. `cmru tool-deps
--refresh assay` re-vendors from the latest published release and rewrites the pin + hash
deliberately; nothing here ever refreshes automatically.

Two easy-to-miss traps this check is measured against: a repository with genuinely **zero**
releases returns HTTP 200 with an empty list (bootstrap, `unresolved`); a repository that
is missing/private/misspelled returns 404 on that *same* listing call, and a 404 there is
never read as bootstrap — it is a network/inaccessible outcome instead, so an estate that
loses access to a repo can't silently and permanently stop being checked. And because
resolving a dependency's provider (its tag prefix) needs the whole estate, `cmru tool-deps`
requires `cmru.orchestration.toml` whenever the selected project(s) declare one — a plain
`--config <project>/cmru.toml` invocation refuses cleanly with that explanation rather than
reporting a perfectly authentic pin as an authenticity failure it has no way to check.

**This verification never runs during `pytest`/`cmru tester-gate`.** That is not a
performance shortcut — it is the entire reason a pinned artifact is vendored instead of
fetched: the test suite stays hermetic, reproducible, and bootstrappable from a bare
clone with no network at all. See [SPEC.md S15](docs/SPEC.md#s15--tool-dependencies-declaration--verification)
for the full contract.

## Config & secrets

| file | committed? | purpose |
|---|---|---|
| `<project>/cmru.toml` | yes | complete portable project contract — **no secrets** |
| `cmru.orchestration.toml` | yes | nearest CMRU root: central facts, ordering/dependencies/cleanup |
| `cmru.secret.toml` | no (gitignored) | repository credential document (`schema_version = 1`, `[github].token`) |
| `<project>/cmru.secret.toml` | no (gitignored) | optional same-shaped project override, deep-merged over the root secret |
| `cmru.vars` | no (gitignored) | `KEY=VALUE` build vars a step emits for later steps |

**Token source (KI-94, mandatory):** the committed `[github]` table must set
`token_source = "gh"` or `"cmru"`. `"gh"` uses `gh auth token --hostname github.com` (no secret
file, works in every worktree without `--secret-file`; `gh auth login`, and for GHCR
`gh auth refresh -h github.com -s read:packages,write:packages,delete:packages`). `"cmru"` uses the resolution
below. A missing or invalid value exits 2; `token_source` is not valid inside `cmru.secret.toml`.

**Token resolution for `token_source = "cmru"` (S2.4):** `$GITHUB_PUSH_PAT` → `$GITHUB_TOKEN` → deep merge the
selected CMRU-root `cmru.secret.toml` with the selected project's optional
`cmru.secret.toml` (the project `[github].token` wins). A committed `cmru.toml` token
is rejected. `GITHUB_PUSH_PAT`, `GITHUB_TOKEN`, and `CMRU_GIT_AUTH_TOKEN` are reserved and
cannot be set by project, orchestration, or step `[env]` tables. Supply publisher credentials
through the invoking environment or an ignored `cmru.secret.toml`. Never commit a token.

For tagged release artifact steps, CMRU supplies `CMRU_RELEASE_COMMIT` as the
exact gated candidate commit and `CMRU_RELEASE_TAG` as its tag. It clears both
ambient values from every other project step, and project and step configuration
cannot override these protected values. The pair is source-consistency metadata,
not an authentication token or proof of CMRU provenance.

See the [design guide section on tagged artifact identity](docs/DESIGN-GUIDE.md#tagged-artifact-identity-binds-builds-to-cmrus-candidate)
for the rationale.

A project that builds or publishes an artifact from Git must validate
both values against its checkout and build from that commit. Use `cmru release`
for publication; do not export or hand-write the values.

The resolved repository token also authenticates CMRU-owned GitHub HTTPS operations
(`cmru build`, `cmru release`, `cmru cleanup`, and `cmru abandon`) when `origin`
matches the configured `[github] owner` and `repo`. CMRU scopes it to the Git
process; it is not embedded in the remote URL, command arguments, or Git config.
SSH and other-host remotes keep their configured authentication, and a project
secret override remains specific to that project's publisher. CMRU disables local Git hooks
for credential-bearing Git calls because hooks inherit the Git process environment and could
reuse the repository token against another remote; the registered release gates remain the
release checks. Local hook-capable operations such as commit, revert, and rebase still run
configured hooks, with publisher token environment variables removed from Git and its hooks.
The local ancestry probes used by `cmru abandon` also remove those variables from the Git
child environment.
If no repository token resolves, Git's configured helpers and SSH authentication remain in
effect. See the [pasteable
secret file example](docs/CONSUMERS.md#3-the-release-flow-and-what-an-isolated-transaction-is)
and [Git transport design](docs/DESIGN-GUIDE.md#git-transport-authentication).

**Why `cmru.vars` is gitignored (and not a missing "starting point"):** it is a *generated scratchpad* — a build step writes computed values (e.g. pwmcp's playwright-driven version) for a *later* step in the **same** run to read. The committed starting point is git tags + `VERSION` files + `cmru.toml`; `cmru status`/`release` read those and never read `cmru.vars`. A fresh clone regenerates it on the next build. Committing it would turn a derived cache into an authoritative-looking input that drifts from the tags — the opposite of reproducible.

## Reusable project-step commands

CMRU exposes reusable components so a project can use its artifact and step
implementations without copying their logic. Install the approved CMRU wheel
into the interpreter that runs the project step, then choose the interface that
fits the work:

| Need | Interface | Role |
|---|---|---|
| Release, inspect, or maintain a product | `cmru` and its registered verbs | Canonical operator workflow |
| Register/build/publish an artifact handler from a project step | `cmru handler <verb> …` | Project-step adapter (bound launcher inside a release transaction); `python -m cmru.handlers` is bootstrap-only, used by the fresh-checkout wheel bootstrap |
| Preview or reproduce one declared step | `cmru run --step NAME …` | Direct single-step diagnostic using the project's normal `cmru.toml` |
| Render a project's standalone `get.py`, or check the committed one for drift | `cmru installer render` / `cmru installer check` | Installer generator; `cmru get-py` is a deprecated alias of `render` (removal in a later major release) |
| Prepare project settings or compose step/bundle behavior in Python | `cmru.runner.prepare_project_environment`, `cmru.runner.run_step`, or `cmru.bundle.run_bundle` | Supported library entrypoints; see the [design rationale](docs/DESIGN-GUIDE.md#consumer-side-environment-preparation) and [worked example](docs/CONSUMERS.md#python-entrypoints) |
| Build the per-interpreter (variant) bundle archives: vendored wheels, stage step, manifest, archive | `cmru handler bundle-build --bundle-config bundle.toml --cmru-config cmru.toml --name NAME [--variant NAME\|all]` | Variants come from `[[project.variants]]` (`build_arg` = interpreter version); `[archive].keep` names exact bundle-relative exceptions to suffix filters and `[archive].keep_tree` opts into retaining the staged bundle and wheel trees; optional `[vendor]`, `[stage]`, `[exec]`, `[manifest]` tables in `bundle.toml` (SPEC S9.4a); [design rationale](docs/DESIGN-GUIDE.md#bundle-variants-use-one-declared-build-path-ki-126); [consumer guide](docs/CONSUMERS.md#per-interpreter-bundles-bundle-build) |
| Manage generic Git worktree lifecycles | `worktree` package in the CMRU wheel | Stable shared API, versioned with the CMRU wheel; see the [worktree consumer guide](../libraries/worktree/CONSUMERS.md) |

`cmru.bundle` builds an archive from its dedicated bundle TOML configuration;
the deterministic format is `xztar` as specified in S9. It is a Python library,
not a module CLI or top-level `cmru bundle` verb. A project that needs the
reusable operation imports `run_bundle`; a root verb should be added only when a
concrete operator workflow needs one. `cmru run --step NAME` is the single-step CLI.
`bundle-build` derives a development version from CMRU's project version plan
when the configured version variable is absent; the `.devN+g<commit>` form is
not a publishable release. Its one hard-exclude policy filters copy, archive,
and manifest membership. Suffix rules apply to regular files; a directory name
ending in `.pem` or another suffix does not hide the files beneath it. Projects
can keep a suffix-filtered runtime file only by naming its exact bundle-relative
path in `[archive].keep`; unlisted matching files left by a stage command fail
the build, and each skipped copied path gets one WARN per build. Name exclusions
and `.pyc` remain unkeepable. Suffix matching is currently case-sensitive, and
secret-class names outside the exclusion list are eligible (KI-167). A
successful build removes both the staged bundle tree and the wheel output tree
by default;
set `[archive].keep_tree = true` to retain both. Failures after staging starts
retain both trees for diagnosis, including any unkept protected-suffix file left
in the staged tree; that file is not packaged, but remains on disk until the
failed output is removed. `dist_dir` must resolve to a strict descendant of
`project_root`, and `bundle_dir` and `client_dir` must resolve to distinct,
non-overlapping subdirectories of `dist_dir`; invalid or changed paths are
refused before CMRU removes staging data.
Client metadata such as `client/pyproject.toml` needs its exact path in
`[archive].keep`; `.toml` files have no implicit exception. If the bundle-relative
path is `pyproject.toml`, put `keep = ["pyproject.toml"]` under `[archive]`.
When a manifest is configured, the builder rechecks archive-eligible path
membership against the manifest immediately before archiving. This catches
files added or removed after manifest creation. An external writer can still
change paths or file contents after the recheck and before archive reading, so
keep the bundle root private to the build until it completes.
The standalone generated `get.py` remains intentionally independent and uses
`argparse` because adopters run it without a CMRU installation. It is the generic
installer only: a fail-closed, transactional `install`/`update`/`status`/`rollback` that
verifies the SHA-256 sidecar, the manifest (and, when the project pins a `manifest_pubkey`, its
minisign signature) and every wheel hash, builds each release in its own
`releases/<tag>-<digest>/` directory with its own venv (offline, `--require-hashes`), swaps
`current` atomically and keeps the previous release for `rollback`. It downloads exactly
`<tag><asset_suffix>`; a producer must publish that name (checked for every installer project),
and for releases published under another name it falls back, bounded and sidecar-verified, to the
release's single bundle asset ([why](docs/DESIGN-GUIDE.md#the-bundle-asset-name-is-one-contract-and-producers-conform-to-it-ki-89--pwmcp-07))
(SPEC S6.3-S6.17, and the
[authoring guide](docs/CONSUMERS.md#authoring-an-installer-for-your-project) in CONSUMERS).
A project adds its own commands with `[project.installer] extensions =
["<relpath>.py"]` fragments that `cmru installer render` inlines verbatim (sha256-banner wrapped, one file,
deterministic) after render-time checks. The names a fragment may use are the rendered file's
`EXTENSION_API` tuple, a stability contract: changing or removing a name requires updating every
in-repo fragment in the same change (see "Installer extensions" in
[docs/CONSUMERS.md](docs/CONSUMERS.md#installer-extensions-project-owned-getpy-commands) and
SPEC S6.14). Four more installer features (SPEC S6.18-S6.21; CONSUMERS "Stable stack folder,
stubs, self-copy and wizard questions"): `stable_dir` keeps `<root>/<dir>/` in step with the
active release (for tools whose identity derives from their physical path), `stub_launchers`
puts `exec <root>/current/venv/bin/<cmd>` stubs in it, the installer keeps a copy of itself at
`<root>/bin/<project>-installer`, and `[[project.installer.questions]]` adds an
install/update wizard whose answers land in `<root>/shared/answers.toml`. Host enrollment
(`get.py enroll`) is ciu's fragment, not cmru's. The
[consumer guide](docs/CONSUMERS.md#using-the-wheel-and-component-interfaces)
shows installation and invocation examples.

The OCI helper has an explicit normal Buildx bake load/push command. Its `--repack` option was
removed while KI-02 is open (it only ever failed) and returns when KI-02 is fixed; use a
project-owned, tested flow such as MDT's for real OCI repacking.

## Differentiators

1. **N products, one Releases page** via per-product `prefix` (`ciu-v…`, `pwmcp-v…`).
2. **Per-product "latest"** — `cmru resolve` returns the highest-semver release for a prefix; `<prefix>-latest` holds a thin `latest.json` pointer, not a duplicated asset.
3. **Explicit publication contracts** — wheels, OCI images, bundles and tarballs use one
   strict runner grammar, while each project owns its artifact-specific commands.
4. **Per-interpreter variants** (S-REL.6) — a `bundle`/`tarball` may declare `[[project.variants]]` so one tag publishes one asset per variant (`<tag>-<variant><suffix>`); the generated `get.py` installer selects one explicitly with `--variant NAME`. Zero declared variants keeps the single-asset path unchanged.

## cmru vs ciu

cmru is the **outer loop** (build-to-release: version + publish across products). Its sibling **ciu** is the **inner loop** (build-to-run: build local images and run a stack on this host). They overlap only in that both can trigger a docker build — over the *same* `docker-bake.hcl`, for different ends (ciu `--load`s + runs; cmru pushes). Full map, incl. the border question: [`../docs/ciu-vs-cmru.md`](../docs/ciu-vs-cmru.md).

## Adopting cmru for your own product

Making a product releasable by cmru — a portable `cmru.toml`, the orchestration `[env]` a
`tester-gate` step needs, wiring a project into the estate, and the failure modes worth knowing
before your first release — is covered step by step in **[`docs/CONSUMERS.md`](docs/CONSUMERS.md)**.

## More

- Adopting cmru (the HOW): [`docs/CONSUMERS.md`](docs/CONSUMERS.md).
- Design rationale (the WHY): [`docs/DESIGN-GUIDE.md`](docs/DESIGN-GUIDE.md).
- Full contract & rationale: [`docs/SPEC.md`](docs/SPEC.md) — start at *S-CLI* and *S-REL*.
- Monorepo tooling overview: [`../docs/RELEASE-TOOLING.md`](../docs/RELEASE-TOOLING.md).
- Release-modes design/plan: [`../docs/plan-cmru-release-modes.md`](../docs/plan-cmru-release-modes.md).

## Testing

The installed `run-gate` wheel is the canonical test entrypoint. From the
`cmru/` directory, `run-gate --list` discovers the declared lanes and
`run-gate gate` runs the aggregate; definitions live in `run-gate.toml`. The
focused `run-gate release-preconditions` lane covers the changelog preflight,
the dry-run's waiver, image-identity, and bootstrap-version checks. The focused
`run-gate survivor-regressions` lane covers the s1 survivor oracles and keeps
the whole-target Assay inventories for `cmru`, `cmru-r0-r1`, and the whole-source
`cmru-first-release-r2` lane aligned with executable source modules; see the
[inventory design](docs/DESIGN-GUIDE.md#whole-target-assay-inventories-list-executable-modules). The
aggregate requires a stable Run-Gate wheel at SemVer `24.0.0` or later;
development and local build suffixes are rejected. Its preflight
checks that `run-gate --version` agrees with the installed wheel's SemVer,
requires a non-editable wheel installation, resolves and hashes the published
Run-Gate wheel for that installed version, and verifies that both the installed
wheel's executable module bytes and the configured `tester-unified` image
labels match that exact artifact. It checks the image ID and wheel labels again
around each lane, then pins each lane to
that inspected image ID. The manifest records those identities. See the
[gate design](docs/DESIGN-GUIDE.md#aggregate-gate-binds-its-source-and-judge).
The
`assay` lane declares R0/R1/R3: the full suite, 100% line+branch coverage
over every executable CMRU production module, and an import-break canary. Its
whole-target R1 does not depend on an R1 base tag. The release `gate` adds R2
through a separate changed-source mutation campaign based on a published
`cmru-v*` tag in the candidate's full ancestry.
When Assay fails, the controller names failing tests from fresh Assay verdict
tails; it does not depend on the retired JUnit coverage artifact.
The standalone T3 `r2` lane takes its base explicitly and builds baseline facts
from release tags bundled in the persistent controller checkout. The
controller verifies those tags against origin before the lane runs; see the
[T3 base design](docs/DESIGN-GUIDE.md#whole-target-assay-and-explicit-r2-bases)
and [KI-151](KNOWN_ISSUES_TODO_BACKLOG.md#ki-151---the-t3-r2-lane-treats-bundled-local-cmru-tags-as-published).
It accepts the tag or the exact commit ID that `remote-gate` resolves from that
tag. For example, use `run-gate --base cmru-v6.1.0 r2` when that is the
controller-selected R2 floor tag.
The standalone `r2` lane has no total wall budget and no elapsed-time limit for
a child.
CMRU samples child output growth at most every 30 seconds and prints a
still-running line only after output has grown. A child that keeps printing is
unbounded by the tool. Silence ends a child within its measured idle window;
memory-pressure credit follows Run-Gate RG-320 and is capped so the effective
window, polling, and process cleanup take at most 820 seconds, below the
15-minute `stall_timeout`. The same silence bound protects the aggregate
`[lanes.mutation]` lane, which retains its separate 7-hour total budget.

The lane accepts Assay-style zero-based shards over the ordered candidate list.
For example, run `run-gate --base cmru-v6.1.0 r2 -- --shard 0/3` for shard zero;
the other shards use `1/3` and `2/3`. A shard writes the full candidate
manifest and only its assigned outcomes to its own
`.assay/mutation-cmru-shardKofN.json` (progress in
`.assay/progress-mutation-cmru-shardKofN.jsonl`), marked `scope: shard` and
`status: partial`; two shards in one checkout no longer overwrite each other.
A run without `--shard` keeps the whole-campaign names
`.assay/mutation-cmru.json` and `.assay/progress-mutation-cmru.jsonl`. Only the
merge check can write `scope: whole` evidence after it validates all complete
shard files have identical HEAD, base, and manifest. See the [R2 runbook](docs/CONTRIBUTING.md#split-collect-resume-and-merge-the-t3-r2-lane)
for remote collection, resume, and merge commands.
The `r0-r1` lane is CMRU's T1 mapping: it runs `release-preconditions` first,
then Assay R0/R1 with the same whole-target source inventory and 100% line and
branch floor. See the [T1 lane design](docs/DESIGN-GUIDE.md#cmru-t1-r0-r1-lane).
The R2 campaign's known-good control and mutant runs use a tracked fixture that
includes test inputs read during module import, even when the test module will
later be skipped. See the [fixture design](docs/DESIGN-GUIDE.md#mutation-fixture-includes-import-time-inputs).
For a new CMRU release, the launcher checks the configured wheel-builder and
cgroup-probe images on the Docker host before dispatch, candidate worktree,
tag, or gate setup. Image selection uses the same resolver as the build
handlers, with precedence matching the caller. During a release, the effective
`[env]` value in the selected source config wins when its key is present and
not `None` (including an empty string); an absent or `None` value falls back to
the caller's environment snapshot. The release runner applies those same
declared values before invoking handlers. For a direct handler invocation, the
process environment wins and the enclosing config is the fallback. An empty
effective image value fails preflight. The wheel-builder's Docker run
pulls a missing image by default, so an actual release preflight pulls and
verifies a builder image that is not local, with a 600-second timeout; a timed
out pull refuses before release dispatch. A dry-run does not pull it and
reports that pullability is unverified. The cgroup probe uses `--pull=never`,
so its image must already be local; a missing probe reports the exact
`docker pull <ref>` remedy. Separately, for every project in the release scope
(cmru or not; not on `--resume`) whose own config has a step passing
`--enable-docker`, a `DinD sidecar image` row applies the same `--pull=never`
rule to `CMRU_TESTER_DIND_IMAGE` (never pulled; no row for a project without
such a step), so a missing sidecar image refuses at the dry-run instead of
minutes into the gate. The wheel-builder and probe rows still run only for a
release that includes cmru (KI-183). The image checks also run for `--skip-gates`, because the
wheel-build step still uses those images. `cmru release --dry-run` reports the
same preflight checks; with gates enabled, an actual release and its dry-run
also check the selected tester image's Run-Gate version and wheel digest, and
zero-release guide version. No planned version is checked against a waiver window.
During an actual release, a missing Docker CLI or daemon fails preflight; a
dry-run may report image inspection as `SKIPPED` only when Docker is positively
unavailable. The image identity check requires a non-empty Run-Gate version
and a valid wheel SHA-256; an incomplete identity response fails closed rather
than inventing an `unknown` value.
See the [dry-run precondition design](docs/DESIGN-GUIDE.md#release-dry-run-checks-gate-preconditions).
The native-R2 `mutation` lane requests contract-2 `cgprofile` resource-event
observation. Other tester lanes declare memory and PID ceilings but do not yet
collect event evidence; [KI-77](KNOWN_ISSUES_TODO_BACKLOG.md#ki-77--the-release-gate-lacks-container-resource-event-evidence-on-non-mutation-lanes-and-cannot-confine-every-shared-git-ref)
tracks that gap. The CMRU release step currently selects
`release-gate`: it runs the ref, installed-wheel, and Assay R0/R1 (full line and
branch coverage) and R3 (canary) checks, then records that R2 is owed under KI-79.
This is the standing release rule (operator decision 2026-11-18, KI-79 and KI-159):
a release needs R1, R3 and an independent review for hollow tests and defects, and R2
mutation runs asynchronously. The review is a hand-off requirement of the release
controller, not something CMRU enforces. No release version is refused for its number and no
version window needs moving per minor. A release through this lane records no mutation event
evidence; R2 is owed on the latest release at all times and is run through T3 (the command is
`run-gate --base cmru-v6.1.0 r2` when that is the selected base; ledger: KI-141). The
full `gate` lane remains available for the mutation campaign.
Both are `bare-host` lanes (the controller starts lane containers itself), so they need
the estate Python environment that holds the installed `cmru` wheel and its declared
`cli-extended` dependency, with that environment's `bin` directory on `PATH`. The
controller finds it itself: if the host `python3` cannot import a declared dependency, **or
imports one whose installed distribution version does not satisfy CMRU's declared requirement**
(a host with `cli-extended` 0.2.0 against `cli-extended>=0.8.0`), it re-starts itself once
under the CMRU environment's interpreter and says so on stderr. That interpreter is probed
for the installed version first; one below the floor is refused before the controller or any
worktree code runs. Inside
`cmru release` that interpreter is the one running CMRU (CMRU reports it to the step as the
protected `CMRU_INTERNAL_PYTHON`; the `cmru` on `PATH` there is CMRU's own shell wrapper and
names no environment); for a manual `run-gate` it is the one named by the installed `cmru`
console script. If neither exists, or that environment also lacks the dependency, it stops
with exit 1 and the remedy (install the released wheel, fix `PATH`).
The test lanes themselves still run only in `tester-unified`. See
[why](docs/DESIGN-GUIDE.md#the-bare-host-gate-controller-runs-in-the-installed-cmru-environment-ki-81)
and the [operating steps](docs/CONSUMERS.md#running-the-release-gate-from-a-host-whose-python3-is-not-the-estate-environment).
A provisional gate still exits 0, but it is reported and recorded as **provisional**, never
as a full pass: after every required non-mutation lane and source-snapshot check succeeded, the
retained snapshot manifest (`cmru/.assay/release-gate-snapshot.json`, schema 4) has
`state: "provisional"` and a `deferred_lanes` entry naming the `mutation` lane, its reason,
tracking id, follow-up lane and prerequisites, and the marker
`.assay/mutation-postponed-cmru.json` says `result: "provisional"`. A failed lane or snapshot check
leaves neither record, and a full `gate` records `state: "passed"` with an empty
`deferred_lanes` and removes any stale marker. The recorded follow-up lane is
`assay-first-release-r2` for every release, first or not: the native whole-target lane is the one
surviving R2 path (KI-199).
Success is decided only after cleanup: if removing the planted canary or releasing the
snapshot fails after every lane passed, the gate exits non-zero, the marker is removed and the
manifest says `failed`. An invocation refused before a new gate starts (for example an
unauthorized tracking id) leaves the previous run's evidence untouched. The follow-up needs
a branch created at the published release tag (so the exact tagged source is judged), the CGProfile host observer deployed and reachable, and the D-4 capacity evidence the Run-Gate follow-up lane requires (defined by the Run-Gate RG-55 program, not by CMRU).
If origin has no published stable CMRU tag, the same protected provisional
release workflow runs the ordinary `assay` lane, because `_plan_gate` selects no
special lane for a first release; the gate records that whole-source R2 is still
due and names `run-gate assay-first-release-r2` as its follow-up; a failed or
inaccessible origin query is an error, never an empty release history.
See the [first-release design](docs/DESIGN-GUIDE.md#first-release-has-no-historical-diff-baseline)
and [release steps](docs/CONSUMERS.md#the-cmru-r0-r3-gate).
The registered `gate` lane queries every CMRU release tag on origin through
CMRU's credential-scoped Git transport, then forwards only token-free tag and
commit facts to the `cmru-mutation` tester environment as
`CMRU_ASSAY_BASELINE_FACTS`. Its aggregate mutation path defaults to the
highest-version published ancestor. The standalone T3 `r2` lane instead takes
the controller-selected explicit base and verifies that it is a published
release tag in HEAD's full ancestry with the same local and published commit.
On a tagged-HEAD aggregate rerun, every release tag at HEAD is excluded from
the ancestry check. A missing tag or mismatch fails the gate. Run the
registered `gate` lane so it prepares fresh origin facts immediately before
mutation.
Each mutation test command runs in a fresh process group while CMRU's host
process acts as a Linux child subreaper. A silent child is ended through the
existing process-tree cleanup before resource counters are sampled or another
candidate starts, including descendants that call `setsid()` or double-fork.
A candidate ended for silence is recorded as `outcome: timeout` in its own
bucket; it is neither killed nor survived, and its shard and any merge fail.
A control ended for silence records `status: inconclusive`,
`baseline_exit_code: 124`, and `baseline_termination: no-output`, with no
candidate judgment; the tool exits 2 and Run-Gate reports `ERROR`, so retry it
instead of treating it as a pass. A normal leader exit with remaining
descendants is recorded as `crashed`; CMRU cleans them up and continues
without calling the mutant killed or survived. Cgroup resource events also
remain separate from kills. Resume accepts a killed result only when its
process-tree proof says the leader exited and no descendants outlived it. See the
[mutation-isolation design](docs/DESIGN-GUIDE.md#mutation-process-tree-isolation)
and [consumer evidence contract](docs/CONSUMERS.md#the-cmru-r0-r3-gate).
Evidence schema 8 records the silence policy, measured control output-gap
bound, and per-candidate idle bounds, as well as
`assay_distribution_version` as package metadata and
`assay_source_commit` as the exact implementation identity. CMRU verifies Assay
source cleanliness with an independent Git process before importing it, and
refuses package layouts it cannot bind safely. Before an editable Assay install,
the registered CMRU lanes check the full Assay checkout for uncommitted build
inputs. CMRU then assembles one fixture from tracked files and reuses copies of
that frozen snapshot for the baseline and every candidate. Run-Gate/Assay state
and coverage outputs are not copied; untracked source or test files and Git
index entries marked assume-unchanged or skip-worktree refuse the campaign.
Python bytecode is directed to private temporary caches so stale `.pyc` files
cannot change which source the controller or a candidate executes.
The checker verifies every local CMRU release tag at HEAD against its exact
origin commit, including older tag names that point to the same commit.
Both of CMRU's R2 tools pass `delegated=True` to Assay's `git.resolve_base`
(B552); on a merge HEAD that is what makes the answer the requested comparison
instead of the first parent. The baseline checker includes the result of
`git.base_resolution_mode` in its refusal detail when the effective base
differs; it does not report the mode on a passing path. The mutation campaign
does not call that helper or report the mode. This call-site keyword means
comparison is `merge-base(selected tag, HEAD)` — the tag itself, because the
tag is proven to be in HEAD's ancestry. A merge HEAD is therefore judged
against the selected tag like any other, covering the merged-in parent's
changes too; an undeligated resolution would mutate only the merge's own
changes, and the checker refuses any effective base that is not the tag.
Host enrollment (`get.py enroll`) and its real-system container lane belong to ciu now;
cmru's gate has no enrollment lane (see "Installer extensions" under `cmru installer render`).
Before tester-unified starts, the aggregate gate creates a dedicated attached
Git worktree at the caller's exact commit and runs each lane there. The caller's
checkout is never mounted; files created there after snapshot creation,
including ignored publisher secrets, stay outside the tester view. A live
host-only canary verifies that boundary from inside the `installed-wheel-live`
lane, and only a fresh manifest bound to that very snapshot satisfies it (a
`running` manifest left by a killed gate does not).
The gate also judges only code bound to the claimed commit: before it imports or
runs any helper it refuses an untracked or ignored module, a symlink, or a
tracked helper edited, replaced or deleted since HEAD under every directory it
puts on `sys.path`.
CMRU refuses a tracked publisher-secret file or configured Git filter, validates
the snapshot after every lane, and copies back only named gate evidence and
Run-Gate resume state. It watches the protected Git refs only this gate owns
(the snapshot branch, the source branch and the `refs/cmru-gate/<id>/`
namespace) and a live `ref-probe` lane proves from inside the real container
that a write to one is detected; unrelated commits, tags and fetches by other
agents never fail the gate. It strips publisher-token and extra-mount variables
from nested runner calls and prepares token-free origin facts on the host for
mutation. The aggregate release gate requires a linked Git worktree with no
tracked changes; it retains the attached snapshot for safe resume and removes
it when the release candidate is cleaned up, or on demand with
`cmru gate-snapshots --remove` (a live lease, a holder in another PID namespace
that cannot be proven dead, or a source path that is merely unobservable keeps
the snapshot). See the
[gate credential design](docs/DESIGN-GUIDE.md#keeping-release-credentials-out-of-gate-containers).
An individual tester component lane bypasses this boundary and should use a
secret-free checkout; `installed-wheel` stays runnable that way, while
`installed-wheel-live` is the aggregate gate's own variant.
For the aggregate mutation path on a release-tagged HEAD, the checker excludes
every local CMRU release tag at HEAD and selects the highest-version published
tag in its full ancestry. An empty source diff records a skip bound to the
candidate HEAD. The
selected worktree's Assay source is installed at lane time.
See the [Assay baseline design](docs/DESIGN-GUIDE.md#whole-target-assay-and-explicit-r2-bases).
Mutation runs stop each failing candidate at its first failed test
(`--maxfail=1`). The known-good control has a 600-second no-output window.
For a completed control, each candidate's window is
`min(600, max(420, 2 * control_longest_output_gap_upper_bound))` seconds; the
gap upper bound includes the 30-second sampling resolution. The 420-second floor
is the longest silent subprocess timeout the tracked test suite declares, 300
seconds (`cmru/tests/test_release_end_to_end_real_git.py:212`, held by a test),
plus a 120-second margin, so a mutant that hangs there reaches the test's own
timeout. A control gap bound above 480 seconds leaves less than that margin under
the 600-second cap: the run is then INCONCLUSIVE (exit 2), judges no candidate
and leaves an existing evidence file untouched. Campaign logs of runs
`rgw-r2-20261126T195900-v1001` and its sibling shard measured control wall times
of 1684 and 1794 seconds and candidate wall times up to 1855 seconds, but did not
record output gaps; those observations support removing elapsed limits, not
estimating quiet gaps. The control's bound is therefore a
600-second policy choice. During full memory PSI pressure (avg10 above 5),
credited silence uses the Run-Gate RG-320 pattern and is capped by the lesser
of 1800 seconds or the remaining allowance under the 780-second effective
silence bound. The per-child effective silence bound is at most 780 seconds;
30-second polling and the
10-second process-tree cleanup window make the maximum 820 seconds, below the
900-second Run-Gate stall timeout. A child that keeps printing has no elapsed
limit and can continue indefinitely. Resume reuses killed outcomes from
the campaign's evidence file (`.assay/mutation-cmru-shardKofN.json` for a shard,
`.assay/mutation-cmru.json` without `--shard`) only while the suite, copied
fixture closure, silence policy are unchanged; a reused kill keeps the window
it was judged under. Resume also requires the
selected Assay source tree to be clean
and unchanged across every packaged source root declared in its `pyproject.toml`.
A package root may be a sibling library directory inside the same Git worktree,
including a named `package-dir` mapping; roots outside that worktree or any
symlinked component are refused. CMRU checks these roots before editable
installation, campaign import, and resume. See the
[mutation source binding design](docs/DESIGN-GUIDE.md#mutation-process-tree-isolation).
Changing any shipped Assay package requires a fresh campaign. The append-only
progress stream (`.assay/progress-mutation-cmru-shardKofN.jsonl` for a shard,
`.assay/progress-mutation-cmru.jsonl` without `--shard`) reports progress; it
is not the resumable result record. CMRU compares source history from Assay's own Git
worktree, including when the selected Assay source is in a linked worktree. It
refuses unsupported package-source mappings and ignored files under package
roots, except generated bytecode, pytest and Hypothesis caches, coverage
outputs, and editable-install metadata. Any test
or fixture change requires a new campaign. A
successful full-suite run still executes all tests. Remote `remote-gate` runs
must collect `cmru/.assay` with `--collect-store` on every shard to retain the
resumable shard evidence JSON alongside progress; the generic artifact bundle
includes the progress JSONL but not this result JSON. Run-Gate's campaign closeout files
`.assay/campaign-cmru.exit`,
`.assay/campaign-cmru.json`, `.assay/campaign-cmru.txt` and
`.assay/campaign-cmru.err`. No other Assay lane's closeout basename is retained.
See [`../run-gate-project/CONSUMERS.md`](../run-gate-project/CONSUMERS.md).
