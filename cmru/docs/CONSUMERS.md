# Consuming cmru — making your product releasable

This is the **HOW** for adopting cmru. The **WHAT** is [`../README.md`](../README.md); the
normative **WHY** is [`SPEC.md`](SPEC.md) (the `S-…` clause IDs cited below). If you are not
sure cmru is even the right tool for an artifact, read the border question first:
[`../../docs/ciu-vs-cmru.md`](../../docs/ciu-vs-cmru.md) — *is this artifact published for
external consumption? yes → cmru; no → ciu.*

cmru versions, tags, builds, and publishes **independently-versioned products that share one
GitHub Releases page**. You make a product releasable by giving it a portable `cmru.toml` and
one entry in the nearest CMRU root's `cmru.orchestration.toml`. cmru owns the generic source mechanics
(isolated worktrees, generated history, tags); your project owns every release *phase* command
explicitly.

Before selecting a release verb, a consumer can inspect the installed build
with this pasteable probe:

    cmru --version

It prints one `cmru <version>` line on stdout and exits 0. The equivalent native
verb is `cmru version`. Help from `cmru`,
including nested verbs, begins with the generated CMRU identity. CMRU
configuration diagnostics put that identity on line 1; shared
`cli-extended` usage/refusal diagnostics put the actionable error first and
then show relevant generated help, which begins with the same identity. Use
`--help` or `cmru help <verb>`; CMRU's shared grammar deliberately does not add
a separate short `-h` spelling.
`python3 -m cmru.handlers` is a bootstrap-only library adapter (the first-wheel
build), not a separately versioned operator entrypoint, so it is outside this
top-level identity surface. Project steps use `cmru handler <verb>`.

### Building the first wheel from source

For a checkout with no published `cli-extended` or CMRU release, build both
wheels from this repository, then install them yourself (the script only builds
and prints commands; no `cmru` command exists until you run them). Run from the
repository root, with `ESTATE_PYTHON` naming the Python that will own `cmru`:

```bash
SETUPTOOLS_SCM_PRETEND_VERSION_FOR_CMRU=0.0.0+bootstrap.source \
  CMRU_BOOTSTRAP_CLI_EXTENDED=source ./cmru/build-initial-standalone.sh
. cmru/dist/bootstrap-artifacts.env
"${ESTATE_PYTHON:?set ESTATE_PYTHON to the Python that will own the cmru command}" \
  -m pip install --no-index --no-deps --force-reinstall \
  "$BOOTSTRAP_CLI_EXTENDED_WHEEL" "$BOOTSTRAP_CMRU_WHEEL"
export PATH="$(dirname "$ESTATE_PYTHON"):$PATH"
cmru --version
```

The bootstrap refuses, before any Docker command, when a file that goes into the wheel differs
from `HEAD`: tracked edits, untracked files, or Git-ignored files that would still be packaged,
under `cmru/pyproject.toml`, `cmru/src`, `libraries/worktree/src` and, in source mode, the
`cli-extended` library. It lists up to twenty paths; commit, stash or remove them and rerun (an
unreadable Git state also refuses). Other dirt in the checkout does not block it.

The source mode is explicit, creates a `+bootstrap.source` library wheel at
CMRU's declared dependency floor, and never activates as a fallback. The
temporary CMRU version is pinned whether or not the checkout has a CMRU tag, so
the controller can never be mistaken for a release. The script verifies
the wheel-builder image label and rebuilds its configured tag FROM the local
`tester-base` tag (itself built first, from public upstream inputs, when absent) if the image is
absent or belongs to another build. Before
any Docker/Buildx work it verifies, on the Docker host and for the exact slice it
then passes to Docker, that the build slice and the gates slice
(`CMRU_TESTER_CGROUP_PARENT`, declared from `$CGROUP_PARENT_DEV_GATES`) are real
loaded units; a typo'd, unloaded or unprobeable slice refuses and nothing is
launched. It records the exact wheel paths and digests it built in
`cmru/dist/bootstrap-artifacts.env`, which the block above sources.
The [zero-release procedure](../../docs/BOOTSTRAP-FROM-ZERO.md) covers the
tester image and project release order after this bootstrap.

---

## Git version for local tag inspection

Release and cleanup workflows that inspect local tags require Git 2.43 or newer. Before using
those verbs, check the Git executable in the environment that runs CMRU:

```bash
git --version
# Require git version 2.43.0 or later.
```

An older Git cannot distinguish a missing local tag from a failed ref lookup. For a real release
that includes tagged projects, CMRU checks support before creating its candidate or starting a
project gate. If selected projects span independent repositories, CMRU reads each selected
project's tag policy from its selected source snapshot and checks all tagged repositories
before starting any family release; each family launcher verifies the selected source again and
refuses if it moved, ensuring it uses the checked commit. If that happens, rerun the release so the full set of
families is preflighted again. Cleanup checks support while preparing the preview, before any
planned action is applied. See the
[design rationale](DESIGN-GUIDE.md#local-tag-inspection-requires-git-243).

## 1. The two files

A product is releasable when two files exist. Nothing is auto-discovered beyond them.

**`<project>/cmru.toml`** — travels with the product; its complete release/build/test/publish
contract. In an orchestrated estate, repository and registry facts live in the central file
below. Secrets never live here. Minimal wheel example (see
[`../../cmru.project.sample.toml`](../../cmru.project.sample.toml) for the annotated original):

```toml
schema_version = 1

[runtime]
kind = "none" # use "ciu" only when the project owns declared CIU roots

[runner]
no_progress_timeout_seconds = 1800 # optional; finite, greater than 0, and no off value

[project]
id = "example-wheel"
description = "Example wheel project"
prefix = "example-wheel-v"        # the tag prefix cmru owns; SemVer follows it
artifacts = ["wheel"]             # an output INVENTORY, not a behaviour switch
template_revision = 5

[project.version]
strategy = "scm"
bump = "conventional"             # version derived from Conventional Commits since the last tag

[project.release]
git_tag = true
build_step = "build"
artifact_dirs = ["dist"]

[versions]
age_window_days = 21 # project policy for its local copy of pypi.requests

[versions.discovery]
scope = "shipped" # this is the default; set to "all" to include test/build groups
pypi_extras = []   # list only Python extras this product ships

[versions.targets."pypi.requests"]
mode = "single"
constraint = ">=2.31.0,<3.0.0"

[versions.targets."pypi.requests".pypi]
name = "requests"
registry = "https://pypi.org"

# Optional: age-check a non-SemVer image tag; rolling selections record its registry digest.
[versions.targets."oci.node"]
mode = "single"
constraint = "*"

[versions.targets."oci.node".oci]
image = "docker.io/library/node"
tag = "26-slim"
selection = "rolling"

# For a SemVer target's `.oci` table (with `tag = "v{version}"`), digest
# recording defaults to true. To opt that target out, add these fields there;
# do not use this exception for rolling selection:
# digest = false
# reason = "Upstream does not publish digest records."

# Go module target example for a project with a Go helper or submodule.
[versions.targets."go.golang.org.x.text"]
mode = "single"
constraint = ">=0.20.0,<1.0.0"

[versions.targets."go.golang.org.x.text".go]
module = "golang.org/x/text"
proxy = "https://proxy.golang.org"

# Add only outputs the release gate actually writes; these are retained separately
# from publishable artifacts and bound to the gated commit.
# evidence_paths = ["coverage.json"]
# record_step = "record"   # optional: see "Rigor record step" below

# Every phase is project-owned and explicit. The gate always runs through tester-unified.
[steps.run-tests]
quiet = true
commands = [
  { label = "gate", argv = ["cmru", "tester-gate", "--cwd", ".", "--", "/opt/tester-venv/bin/python", "-m", "pytest", "tests", "-q"], cwd = "." },
]

[steps.build]
quiet = true
commands = [
  { label = "build wheel", argv = ["cmru", "handler", "wheel-build", "--cwd", "."], cwd = "." },
]

[steps.push]
quiet = true
commands = [
  { label = "publish wheel", argv = ["cmru", "handler", "wheel-publish", "--prefix", "example-wheel", "--cwd", ".", "--notes-env", "EXAMPLE_RELEASE_NOTES"], cwd = "." },
]
```

Project steps call handlers as `cmru handler <verb> ...`, never
`python3 -m cmru.handlers`: inside a release transaction `cmru` resolves to the
launcher bound to the running cmru (its own library roots), while the module form
resolves cmru from whatever interpreter and `PYTHONPATH` the step inherits.
`cmru standards` flags the module form in project steps.

The runtime declaration is mandatory and closed. Paste `kind = "none"` for a
self-contained project step; use `kind = "ciu"` when the step deliberately
uses CIU's isolated workspace/runtime adapter. CMRU passes
`CMRU_WORKSPACE_ID`, `CMRU_WORKSPACE_PATH`, and `CMRU_SOURCE_GIT_ROOT` to the
step, so its evidence can name the candidate that produced it. It never
guesses from a `docker` command.

**`<cmru-root>/cmru.orchestration.toml`** — central coordination; project commands remain in
project files. The nearest file found while walking ancestors establishes the CMRU root and may
serve several repositories below it. Each entry points at a portable project-local
`cmru.toml` (see [`../../cmru.orchestration.sample.toml`](../../cmru.orchestration.sample.toml)):

```toml
schema_version = 1

[github]
owner = "your-github-owner"
repo = "your-repository"
owner_type = "user"
token_source = "gh"

[targets]
host = "github"
registry = ["ghcr.io"]

[orchestration]
project_order    = ["example-wheel"]
default_steps    = ["run-tests", "build", "push"]
execution_mode   = "project-first"

[orchestration.project.example-wheel]
config = "example-wheel/cmru.toml"
depends_on = []

[cleanup]
release_tag_prefixes = ["*"]
keep_release_tags = ["example-wheel-latest"]
ghcr_packages = ["*"]
ghcr_delete_packages = []

[versions]
age_window_days = 14

[versions.discovery]
scope = "shipped"

[versions.targets."pypi.requests"]
mode = "single"
constraint = ">=2.31.0,<3.0.0"

[versions.targets."pypi.requests".pypi]
name = "requests"
registry = "https://pypi.org"
```

The two snippets above are a complete loadable pair: save the project snippet as
`example-wheel/cmru.toml` and the central snippet as `cmru.orchestration.toml`, then run
`cmru standards`. For a standalone project that has no central file, use the annotated
[`cmru.project.sample.toml`](../../cmru.project.sample.toml), which keeps its own
`[github]` and `[targets]` facts.

A **resolve-only** config needs neither table: to run `cmru versions preview|resolve|adopt`
against a project, omit both `[github]` and `[targets]` from its `cmru.toml` (or from the
`cmru.orchestration.toml` that selects it) and keep `[versions]`. Any other verb then exits 2
naming the missing table.

The `cmru installer render` command uses the template bundled inside the installed wheel, so an
adopter can render an installer from any working directory after installing CMRU, and
`cmru installer check` proves the committed file has not drifted from the template and config:

```sh
cmru installer render example-wheel --config /path/to/cmru.orchestration.toml --output ./get.py
cmru installer check  example-wheel --config /path/to/cmru.orchestration.toml --installer ./get.py
```

`check` renders in memory and compares byte-for-byte: exit 0 when identical, otherwise exit 1
with one `[ERROR]` line naming the file and a unified-diff summary capped at 40 lines. The
former `cmru get-py` is a deprecated alias of `render` (one `[WARN]` line on stderr; removal in
cmru 7.0). `cmru --help` lists top-level CMRU commands, while
`cmru help installer` or `cmru installer render --help` prints the exact delegated grammar.

### Installer extensions (project-owned `get.py` commands)

The rendered `get.py` is the generic transactional installer
(`install`/`update`/`status`/`rollback`) and nothing else. A project that needs its own
command declares it as a fragment and lists it in its `cmru.toml`:

```text
[project.installer]
extensions = ["installer/mycmd.py"]   # project-relative, .py, no "..", must exist at render time
```

`cmru installer render` inlines each fragment verbatim at the template's `# @@EXTENSIONS@@` marker, in
declared order, between `# --- extension: <path> sha256=<digest> ---` and
`# --- end extension: <path> ---` lines. The result is still ONE file, byte-identical across
renders. A fragment must:

- parse, and import only the standard library (it brings its own `import` lines);
- define top-level names that collide with neither the template nor another fragment;
- use only the template names listed in the rendered file's `EXTENSION_API` tuple
  (`EXIT_CONFIG`, `EXIT_FAIL`, `EXIT_PREREQ`, `_EXTENSIONS`, `_c`, `_current_version`,
  `_root_dir`, `do_install`, `fatal`, `hr`, `info`, `ok`, `warn`);
- register with a top-level `_EXTENSIONS.append(register)`, where
  `register(subparsers) -> {command: handler}` adds its parser(s) and `handler(args, token)`
  runs the command. A command name that duplicates a core or another extension's command exits 2.

These render-time checks (which also refuse star imports, `global`/`nonlocal` of a template
name, and module-scope rebinding of template names, and which read annotations) are a
contract/lint guard over repo-owned fragments, **not a security boundary**: `globals()`,
`getattr` and `exec` remain possible, so fragments must be reviewed like any other code.

`EXTENSION_API` is a **stability contract**: changing or removing a name in it requires
updating every in-repo fragment in the same change (today: ciu's `ciu/installer/enroll.py`).
Re-render and commit the project's `get.py` after editing a fragment; ciu's
`TestRenderedInstaller` byte-identity test guards the committed file against drift.
Host enrollment (`get.py enroll`, a root-run `authorized_keys` writer) is ciu's fragment, so a
project that renders `get.py` without `extensions` gets no enrollment code.

## Authoring an installer for your project

The rendered `get.py` is a fail-closed, transactional installer you ship as a release asset
(normative contract: SPEC S6.1-S6.17). To give your project one:

1. **Configure** `[project.installer]` in the project's `cmru.toml` (all paths are relative to
   the release root; `asset_suffix` is always `.tar.xz`):

   ```text
   [project.myproj.installer]
   install_dir_system = "/opt/myproj"        # absolute, normalised, >= 2 components (not /opt); user scope uses install_dir_user
   install_dir_user   = "myproj"
   asset_suffix       = ".tar.xz"
   entrypoint         = "scripts/adapter.py" # optional project adapter (bootstrap/apply/rollback)
   launchers          = ["myproj"]           # optional: <root>/bin/myproj -> current venv
   # manifest_pubkey  = "<56-char minisign public key>"   # optional: require signed releases

   [[project.myproj.installer.wheels]]       # optional: wheels installed offline into a venv
   path         = "vendor/myproj-*.whl"
   distribution = "myproj"
   ```

2. **Publish a bundle** per release, next to its checksum. The release assets are
   `<tag>.tar.xz` (`<tag>-<variant>.tar.xz` for variants), `<tag>.tar.xz.sha256`
   (`<64 hex>  <name>`) and `get.py`. The name is NOT yours to choose: `get.py` requests exactly
   `<tag><asset_suffix>` (for tag `myproj-v1.2.3` and `asset_suffix = ".tar.xz"`:
   `myproj-v1.2.3.tar.xz`, the same as `cmru.release.bundle_asset_name("myproj", "1.2.3",
   ".tar.xz")`), and `cmru.release.publish_versioned` publishes your file under the name you
   built it with. A project that builds its bundle with `bundle.toml` therefore writes the
   `v` in:

   ```toml
   schema_version = 1

   [archive]
   name_template = "myproj-v{version}.tar.xz"   # NOT "myproj-{version}.tar.xz"
   ```

   `tests/test_installer_asset_names.py` reads every in-repo project that declares
   `[project.installer] asset_suffix` and fails when its `bundle.toml` `name_template` or
   `tarball-publish --glob` does not produce that name (a project that publishes no bundle yet,
   ciu, is listed with its backlog id, CIU-99). A release published under another name
   (pwmcp up to `1.64.0-r2` shipped `pwmcp-<version>.tar.xz`) is NOT installable by `get.py`: it
   requests exactly `<tag><asset_suffix>`, and a 404 is a refusal that names the requested asset
   (operator decision 2026-10-21, PWMCP-08: no discovery of other asset names; such releases are
   left as they are). Consumers pin a release published under the contract name.

   The tarball has exactly ONE top-level directory that holds
   `manifest.json` (and `manifest.json.minisig` when signed), the wheels under their globbed
   paths, and the project files. The manifest is JSON with `schema_version: 1`, `tag`/`version`
   if present equal to the release tag, one `{"sha256": ..., "wheel": ..., "size": ...}` entry
   per configured wheel distribution (key = distribution name), and a `files` map
   `{relpath: {"sha256": ..., "size": ..., "mode": ...}}` that MUST cover the `entrypoint` and
   EVERY other regular file in the bundle: the installer refuses a bundle with a member that is
   not listed there (wheels are hashed through their distribution entry instead), and a
   symlink or hardlink only when its target is a listed file. A project whose release is a
   plain tarball writes that manifest with `cmru handler bundle-manifest --name NAME
   --tag TAG --root <staged top-level dir>` as the last step before `tar`, or lets
   `cmru handler bundle-build` write it as part of the bundle;
   `cmru.manifest.build_manifest(..., bundle_root=DIR)` embeds the same `files` map for
   wheel-based bundles. A bad tree (symlink, special file,
   missing root) or an invalid `--tag` is a one-line `[ERROR]` and a non-zero exit (1 for the
   tree, 2 for the tag), never a traceback. Manifest `files` keys must be normalised relative
   paths: `../x`, `..`, `/abs`, `a//b`, `./a`, NUL and backslash are refused.
3. **Render and commit** `cmru installer render myproj --config cmru.toml --output get.py`;
   guard it against drift with `cmru installer check myproj --config cmru.toml --installer get.py`.
4. **Users** run the installer. It runs as root, so lead with the verified, chained form: a
   private temp directory (no predictable `get.py` in the current directory), HTTPS only, and a
   checksum that must pass before anything runs (`&&` stops the chain on any failure). Take
   `<sha256-of-get.py>` from a source you already trust (your own release notes or controller):
   cmru does not publish a checksum for `get.py`.

   ```sh
   d=$(mktemp -d) && cd "$d" && curl -fsSLo get.py --proto '=https' https://github.com/<owner>/<repo>/releases/download/<tag>/get.py && echo "<sha256-of-get.py>  get.py" | sha256sum -c - && sudo python3 get.py install --version <tag>
   ```

   The pipe form is **unverified**: nothing checks the script before root runs it, and
   `curl -f ... | sudo python3 -` exits 0 on a 404 (empty input is an empty program), so a
   failed download looks like a successful install. Use it only for a throwaway host. Stdin
   carries the script, so a token for a private repo comes from `--github-token-file` or
   `GITHUB_TOKEN`, never `--github-token-stdin`:

   ```sh
   curl -fsSL https://github.com/<owner>/<repo>/releases/download/<tag>/get.py \
     | sudo python3 - install --version <tag>
   ```

   Then `python3 get.py update [--version TAG]`, `status` and `rollback [--version TAG]`.
   `--version` installs exactly that tag; without it the highest release is resolved. Before the
   first update after a migration from the old layout there is no rollback target (`rollback`
   says so, exit 1).
5. **Security properties.** Fail-closed on any verification error (exit 1, nothing changed);
   SHA-256 sidecar checked before extraction; HTTPS only with an allowlisted host on every
   redirect hop and the token never forwarded across a redirect; wheels installed offline with
   `--require-hashes` into a per-release venv; a crash never leaves a half-built release live.
   Crash recovery: each transaction starts by deleting leftover `.incomplete` release
   directories, EXCEPT on a pre-W1 (legacy-layout) install, where that prune is skipped and the
   old releases survive until the new release is live (a failed migration leaves the legacy
   previous release in place).
   **Signing is optional but absolute once enabled:** with `manifest_pubkey` the installer needs
   `minisign`, verifies `manifest.json.minisig` with the pinned key, and requires the signed
   trusted comment to be exactly

   ```text
   project=<name> tag=<tag> manifest_sha256=<sha256 of manifest.json>
   ```

   (replay protection: it binds the signature to this tag and these manifest bytes). Sign with
   `cmru.manifest.build_trusted_comment(project=, tag=, manifest_path=)` and
   `cmru.delegated.minisign_sign(...)` from a project-owned release step; `cmru release` does not
   sign automatically yet (SPEC S6.15).

### Choosing the install root, installing as another user, moving an instance

`install_dir_system` is the default root of a `--scope system` install, not a constraint:
`--root PATH` (absolute) selects any root for `install`, `update`, `status` and `rollback`
(normative: SPEC S6.2, S6.4). With `--root` and no `--scope`, the scope is derived from the
effective uid: `system` for root, `user` otherwise. Without `--root`, `--scope` defaults to
`system` (a non-root `get.py install` must pass `--scope user` or `--root`). An explicit
`--scope` wins.

```sh
# default system root (/opt/myproj here)
sudo python3 get.py install --scope system --version <tag>
# any root; run as root => derived scope system
sudo python3 get.py install --root /srv/myproj-instance-site --version <tag>
# later maintenance names the same root
sudo /srv/myproj-instance-site/bin/myproj-installer update --root /srv/myproj-instance-site
sudo /srv/myproj-instance-site/bin/myproj-installer status --root /srv/myproj-instance-site
```

**Install as another user.** Run `get.py` AS that user instead of installing as root and
chowning afterwards: `get.py` attributes ownership and scope from the effective uid, and a
root install at a user's path would leave root-owned files and system-scope units. Create
the root owned by that user, then run the installer and every later `update`/`status`/
`rollback` as that user with the same `--root`:

```sh
sudo install -d -o myproj -g myproj -m 0755 /srv/myproj-instance-site
sudo -u myproj python3 get.py install --root /srv/myproj-instance-site --version <tag>
sudo -u myproj /srv/myproj-instance-site/bin/myproj-installer update --root /srv/myproj-instance-site
```

That non-root install derives `--scope user` and needs no root; `--scope user` may also be
passed explicitly by any uid, while `--scope system` still requires root (exit 3).

**Move an installed instance.** Rename the root, then run one mutating verb at the new
root as the instance's owner user: root for a system-scope instance, the installing user
for a user-scope instance (no `sudo` for a user-scope instance). `status --root NEW` is
read-only and repairs nothing. The move itself may need root if the parent directory is not
writable by the owner.

```sh
mv /srv/myproj-instance-site /srv/myproj-instance-site2
# system-scope instance (root-owned): run as root
sudo /srv/myproj-instance-site2/bin/myproj-installer status --root /srv/myproj-instance-site2
sudo /srv/myproj-instance-site2/bin/myproj-installer update --root /srv/myproj-instance-site2
# or: sudo /srv/myproj-instance-site2/bin/myproj-installer rollback --root /srv/myproj-instance-site2
# user-scope instance (owned by the installing user): run as that user, no sudo
sudo -u myproj /srv/myproj-instance-site2/bin/myproj-installer update --root /srv/myproj-instance-site2
```

What survives the move without a transaction: `state.json`, `current`, the relative
`bin/<cmd>` symlinks, the self-locating `stable_dir` stubs, and `current/venv/bin/python`
(a symlink). What needs the transaction: the release venv's console-script shebangs and
`activate*`/`pyvenv.cfg` still name OLD (so `bin/<cmd>` and the stub that execs it fail
until repaired), and an adapter-written launcher/systemd unit still bakes OLD. The
`update` transaction rewrites the old venv prefix in every kept release (no network, no
rebuild) and, on the same-tag path, always runs the adapter's `apply` (idempotent by
contract, so a retry after a failed apply completes the repair); `rollback` repairs the kept
venvs before invoking the adapter's `rollback` so its launcher and units name NEW.
A stack whose identity is path-derived (ciu's `INSTANCE_ID`) is a NEW instance at NEW: follow
its project guide, e.g. nginx-mariadb's `docs/INSTALL.md` section 9.

### Stable stack folder, stubs, self-copy and wizard questions

Four optional `[project.installer]` features (normative: SPEC S6.18-S6.21) for a project that
installs a *stack*, such as a ciu stack pinned to a ciu wheel, rather than a single tool.

**The problem they solve.** The release layout is `<root>/releases/<ver>/`, so a tool that
derives its identity from its PHYSICAL path (ciu hashes the stack path into its INSTANCE_ID,
and keeps data and secrets under that identity) would see a NEW path, hence a new instance,
on every update. `stable_dir` gives the stack one path that never changes:

```text
[project.myproj.installer]
install_dir_system = "/opt/myproj"
install_dir_user   = "myproj"
launchers          = ["ciu"]            # <root>/bin/ciu -> ../current/venv/bin/ciu
stable_dir         = "stack"            # <root>/stack/ mirrors the ACTIVE release's files
stub_launchers     = ["ciu"]            # <root>/stack/ciu: sh stub exec'ing the pinned ciu

[[project.myproj.installer.questions]]
id      = "public_host"
prompt  = "Public host name"
type    = "string"
default = "localhost"
[[project.myproj.installer.questions]]
id      = "tier"
prompt  = "Size"
type    = "choice"
choices = ["small", "large"]
```

- **`stable_dir`.** After every install, update and rollback, `<root>/stack/` is synced to the
  active release's manifest `files` (wheels and `preserve` paths excluded), with the manifest's
  modes, atomically per file. Files the previous release shipped and the new one does not are
  deleted (and directories that leaves empty); nothing else is ever touched, so `.ciu/`,
  `vol-*`, rendered `ciu.*` files and `ciu.env` survive. The synced set is recorded in
  `<root>/stack/.cmru-installer-sync.json`. Run the stack from `<root>/stack/`: its path, and
  with it the ciu instance, is the same for every release.
- **Local-modification guard.** A synced file edited on the host (sha256 differs from the
  record), or, on a first install, a pre-existing file with other content, makes the run exit 2
  listing up to 20 paths, before the adapter runs and with `current` unchanged. Put host edits in
  a `preserve` path or accept the replacement with `--overwrite-local`, which first copies each
  modified file to `<root>/shared/overwritten/<UTC timestamp>/<relpath>`. A failed sync undoes
  itself and restores the previous `current`. `status` shows the stable dir, the synced tag and
  the count of locally modified files.
- **`stub_launchers`.** Requires `stable_dir`; each name must be in `launchers` or be a console
  script of a configured wheel. `<root>/stack/ciu` is a 0755 `#!/bin/sh` stub that execs
  `<root>/current/venv/bin/ciu`, so `cd <root>/stack && ./ciu up` always runs the pinned ciu.
  Stubs are in the sync record (`"stub": true`): editing one is a local modification and removing
  one from the config deletes it.
- **Self-copy.** After a successful install or update the installer keeps a copy of itself at
  `<root>/bin/<project>-installer` (0755). `<root>/bin/<project>-installer update|status|rollback`
  is the in-place maintenance path. When the installer was piped into `python3 -` there is no
  file to copy: it warns, and you download `get.py` and run that file instead.
- **Wizard questions.** `install` and `update` ask each `[[project.installer.questions]]`
  (`id`, `prompt`, `type` = `string|bool|choice|int`, optional `default`, `choices` for `choice`,
  `required` default true); `update` asks only what has no stored answer. Answers live in
  `<root>/shared/answers.toml` (0600) and their path reaches the adapter/entrypoint and any
  extension as the environment variable `CMRU_INSTALLER_ANSWERS` (read it; it is not an
  `EXTENSION_API` name). On a terminal the installer prompts (default shown, invalid input
  re-prompts). `--unattended [--answers FILE]` never prompts: values come from the flat TOML
  FILE, then stored answers, then defaults; a required question with none exits 2 listing every
  missing id, and an unknown id in FILE exits 2. Without a terminal and without `--unattended`
  the installer exits 2 before changing anything (no silent defaults; `curl ... | python3 -`
  therefore needs `--unattended`).

## Using the wheel and component interfaces

Install the approved CMRU wheel into the Python environment that will execute
your project steps. The wheel installs the three console scripts and includes
the CMRU modules, registered `cli-extended` grammar, and shared `worktree`
library. This lets a consumer use CMRU functionality without copying its
implementation into the project:

```sh
python3 -m venv .venv-cmru
.venv-cmru/bin/python -m pip install /path/to/approved-cmru-wheel.whl
.venv-cmru/bin/cmru --version
.venv-cmru/bin/cmru --help
```

Use installed console scripts for operator workflows. `python -m cmru.handlers`
is the bootstrap-only component CLI (the first-wheel build runs before an
installed `cmru` exists); project contracts use `cmru handler <verb>` instead.
`cmru.bundle` and `cmru.runner` are library modules; they do not expose module
commands. The `cmru.cli` module alias is retired. Use `cmru run --step NAME` for
direct single-step CLI work, and use the documented Python functions to compose
bundle or runner behavior:

```sh
# Preview one configured project step without running it.
.venv-cmru/bin/cmru run --config ./cmru.toml --step build --dry-run

# Show the inputs to a declared wheel handler without launching its build.
.venv-cmru/bin/python -m cmru.handlers wheel-build --cwd . --dry-run
```

`cmru run --step` reads the same project configuration and step declaration used
by CMRU orchestration; it does not define a second step format. The bundle
library reads its dedicated bundle TOML. Its loader rejects unknown keys and
wrong TOML value types at each table boundary; see S9.4a in the spec.

### Python entrypoints

Call `prepare_project_environment` before calculating a command or image
reference that depends on the project's configured registry or repository
identity. It reads the same nearest CMRU configuration as `run_step` and does
not run the declared step.

```python
from pathlib import Path

from cmru.bundle import run_bundle
from cmru.runner import prepare_project_environment, run_step

# Prepare configured registry and repository identity before computing refs.
prepare_project_environment(Path("cmru.toml"))

# run_step executes configured work and may remove declared clean
# directories and runs the step commands; run_bundle removes dist_dir first.
# Use cmru run --step NAME --dry-run when you need to inspect project step effects.
run_step(Path("cmru.toml"), "build")
archive = run_bundle(Path("bundle.toml"))
```

Prefer the declared project-step commands or these documented entrypoints over
copying CMRU implementation code. Do not import private helpers as an API. For
operator commands, use the installed `cmru` script. The bundle module is a library, and the runner module's supported CLI
is `cmru run --step NAME`.

### Per-interpreter bundles (`bundle-build`)

A project that publishes one tarball per interpreter (`[[project.variants]]`, `tarball-publish --variant`)
builds them with `bundle.toml` plus the `bundle-build` handler instead of its own script
(KI-126; see the [design rationale](DESIGN-GUIDE.md#bundle-variants-use-one-declared-build-path-ki-126)).
The variant list stays in `cmru.toml`; each variant's `build_arg` is the interpreter
version (`"3.11"` or the `PYTHON_VERSION=3.11` form naf already declares) handed to pip.
`[archive]` and `[copy]` are required; `[vendor]`, `[stage]`, `[exec]`, and
`[manifest]` are optional.

```bundle-toml
[archive]
name_template = "myproj-v{version}-{variant}.tar.xz"   # {variant} is mandatory when variants are built
version_env = "MYPROJ_VERSION"
format = "xztar"
keep = ["src/app-defaults.env", "certifi/cacert.pem"] # exact bundle-relative paths
# keep_tree = true                       # default false; keep bundle and wheel trees only if needed

[vendor]                                  # pip download --only-binary=:all: for the variant's ABI
requirements = ["requirements-runtime.txt"]
platforms = ["manylinux2014_x86_64"]
dest = "vendor"                           # inside the bundle

[stage]                                   # one command, after vendor, before the manifest
argv = ["python", "scripts/seed_db.py", "{bundle_dir}", "{python_version}"]

[exec]                                    # runs vendor + stage in the project's runner; cmru keeps the rest
prefix = ["docker", "exec", "-w", "{root}", "{container}"]
[exec.env]                                # token -> NAME of the environment variable (no container name in the file)
root = "MYPROJ_RUNNER_ROOT"
container = "MYPROJ_RUNNER_CONTAINER"

[manifest]                                # written LAST, so it lists vendored and staged files
name = "manifest.json"
```

```sh
cmru handler bundle-build --bundle-config bundle.toml \
    --cmru-config cmru.toml --name myproj          # --variant all (default) or one declared name
```

Rules worth knowing: the archive for variant `py311` is `myproj-v1.2.3-py311.tar.xz`, the name
`tarball-publish --variant` expects; the build order is clean, wheel, copy, vendor, stage, manifest, archive;
a failing vendor or stage command exits 1 and writes no archive; with `[exec].prefix` the runner must see the
same tree at `{root}` (paths are passed project-root-relative) and the stage command runs from `{root}`,
otherwise from the staged bundle directory; `[wheel].find_links` makes the vendor step `--no-index`.
`bundle_dir` and `client_dir` must resolve to distinct, non-overlapping subdirectories of `dist_dir`.
CMRU rejects a path that resolves to `dist_dir`, its parent, or outside it before any output cleanup,
and rechecks containment before removing either staging tree. `dist_dir` itself must resolve to a
strict descendant of `project_root` (a value such as `"."`, `".."`, an outside absolute path or a
symlink that leaves the project is refused at parse time) and is rechecked before every removal,
because a legacy no-variant build removes it whole.
If `MYPROJ_VERSION` is set, it names the archive version. When it is unset,
`bundle-build` derives the planned release version (or the latest tag when the
project is unchanged) from CMRU and adds `.devN+g<short-hash>` from Git, so the
artifact remains tied to a commit and is not an immutable release version. The
manifest tag uses the same canonical `<prefix>-v<version>` spelling as
`cmru release`, including when the configured
prefix already ends in `-v`.

`[archive].keep` is an exact list of paths in the final bundle tree. It allows
suffix-filtered files such as a runtime `.env` catalog or a public CA `.pem`
only at those paths; it does not accept globs, absolute paths, or traversal.
For `copy.dirs = ["a/b"]`, the output starts at `b/`; `copy.files` entries are
flattened to the source basename. Suffix rules apply to regular files, so a
directory named `certs.pem/` is traversed and its files remain eligible.
CMRU emits one WARN per skipped copied path per build. If stage leaves an
unlisted suffix-class file (`.toml`, `.env`, `.pem`, `.crt`, `.key`, `.p12`,
`.pfx`, or `.log`), the build fails and names it. Suffix matching is currently
case-sensitive, and secret-class names outside the exclusion list are eligible
(KI-167). The
name exclusions (`.git`, `.ciu`, `ciu.env`, `minisign.key`, cache directories,
`node_modules`) and `.pyc` are never keepable and stay out of both archive and
manifest. Included source symlinks and stage-created symlinks are refused.
This includes client packaging metadata: put the exact path, such as
`client/pyproject.toml`, in `keep` when the bundle needs it; `.toml` has no
implicit exception.
Vendored `.whl` files are unaffected by the suffix rules. After the archive
and any configured manifest succeed, both `bundle_dir` and the wheel output
`client_dir` are removed; set `keep_tree = true` when a later step needs them.
Failures after staging starts retain both trees for diagnosis. An unkept
protected-suffix file that caused validation to fail therefore remains in the
staged tree on disk, though it is not packaged. With a manifest, CMRU compares
archive-eligible path membership immediately before archiving and fails if paths were added or
removed since manifest creation. A concurrent writer can still alter a path or
file content after that check; keep the bundle root private until the build ends.
From Python:
`run_bundle(Path("bundle.toml"), variant=<VariantConfig>, manifest_project=..., manifest_tag=..., runner=<optional recorder>)`.
`run_bundle` also accepts `version_fallback` for callers that derive the same
development version outside the handler. Archive, manifest, and copy all use
the same filtering policy; a successful manifest therefore describes the files
the archive includes.

### Vendored providers and the bundle manifest signal (KI-249)

If a project's bundle fetches a first-party provider's wheel at build time without an exact
pin (for example, wp-aio vendoring the newest `ciu` wheel), declare the provider in that
project's `cmru.toml`:

```text
[[project.vendored]]
project = "ciu"          # first-party project whose releases are vendored
distribution = "ciu"     # wheel distribution name inside the bundle
```

`bundle-build` reads the staged `*.whl` filenames (normalising `-`/`_`/case) and records the
unique version per declared provider in the bundle's `manifest.json` as a top-level map
`"vendored": {"ciu": "7.30.0"}`. The key is omitted when nothing is declared; a missing wheel
or two different versions for one declared distribution refuses the build. This only happens
when the bundle config declares `[manifest].name` — without that table no manifest is written
and nothing records the vendored versions.

On the next release plan, a project whose own paths have no commits since its last tag but
whose recorded vendored version is older than the provider's newest published release is
INCLUDED instead of skipped and prints
`[INFO] Vendored provider moved: <project> (vendored <provider> <old> -> <new> since <last-tag>)`.
If the recorded version still equals the provider's newest release the plan prints nothing and
skips exactly as before. The probe needs the previous release's bundle manifest on GitHub; any
probe failure (offline host, missing release/asset/manifest, unknown provider, malformed data)
is advisory and falls back to the ordinary unchanged decision. Older manifests without the
`vendored` map are read through the `files` map's wheel filename.

Two prerequisites make the signal effective, both currently silent when missing: the estate
root must declare `[github]`, and the declaring project's `cmru.toml` must configure
`[project.installer]` `asset_suffix` and `manifest_name` (needed to locate and read the previous
release's bundle manifest); the build side additionally needs `[manifest].name` in the bundle
config. A targeted `cmru release <consumer>` uses the full orchestration project facts, so the
provider does not have to be in the selected release scope. The probe also runs during read-only
`cmru status` / `cmru changelog` previews and can issue up to three sequential GitHub requests per
declared provider (release list, release-by-tag, asset download) plus one request per additional
100 releases listed, each with a 10-second timeout;
an unreachable network can therefore add tens of seconds per provider to a preview, always
advisory.

A real `wheel-build` handler invocation requires a Git worktree and a configured
`CMRU_WHEEL_BUILDER_IMAGE`. It reads an explicit environment value first, then derives
the value from the nearest enclosing orchestration config or standalone project config;
it refuses if neither source declares one. The dry-run example only displays accepted
inputs. See the wheel-build contract in [the CMRU spec](SPEC.md) and the
[configuration resolution design](DESIGN-GUIDE.md#direct-wheel-build-uses-the-declared-image).
Before it launches the builder, `wheel-build` verifies on the Docker host that its slice
(`CMRU_DOCKER_CGROUP_PARENT`, else `$CGROUP_PARENT_DEV_BACKGROUND`) is an installed unit. It
needs `CMRU_TESTER_CGROUP_PROBE_IMAGE` (digest-pinned, present locally) and
`CMRU_TESTER_CGROUP_PARENT`, which a registered project already inherits from
`cmru.orchestration.toml`:

```sh
export CGROUP_PARENT_DEV_BACKGROUND=dev-background.slice CGROUP_PARENT_DEV_GATES=dev-gates.slice
cmru handler wheel-build --cwd run-gate-project   # a typo'd slice name exits 3 and starts nothing
```

`cmru publish --from-checkout` additionally requires the local `<prefix>-v<version>` tag to
match origin's tag (`git ls-remote` agrees with `git rev-parse <tag>^{commit}`); after an
accidental `git tag -f`, run `git tag -d <tag> && git fetch --tags --force origin`.
The bundle contract guarantees normalized deterministic output for `xztar`;
other supported archive formats use the platform archive writer.

The CMRU wheel also bundles `worktree`, the shared stable API for generic Git
workspace identity, records, leases, and lifecycle operations. It is an
internal dependency embedded in the CMRU wheel, not a separately released
package. Projects that need these primitives can use them without parsing Git
porcelain or rebuilding generic checkout lifecycle logic; CMRU itself retains
release and transaction policy. Follow the separate
[worktree consumer guide](../../libraries/worktree/CONSUMERS.md) for its
pasteable examples and complete contract.

A project command that invokes `cmru` uses the runtime launcher created for the
transaction. CMRU prepends it to the project command's `PATH`, protects the
binding from project environment overrides, and verifies that it reports the
same CMRU version as the transaction before launching the command. A mismatched
runtime fails before the project command starts; see KI-11 in the
[known-issues backlog](../KNOWN_ISSUES_TODO_BACKLOG.md).

## Running configured steps and previewing cleanup

`cmru run` uses the selected project's configured `default_steps` when no step
flags are supplied. In the example above that includes `push`, so preview the
resolved plan before running the default set:

```sh
cmru run example-wheel --dry-run
cmru run example-wheel --step build --dry-run
```

The first command previews configured defaults; the second previews only the
explicit `build` step. `--dry-run` prints selected projects, command argv and
working directories, declared cleanup, and unresolved dynamic-environment
helpers without starting project commands. To apply the configured defaults,
run `cmru run example-wheel` after reviewing the preview.

Step execution has a finite inactivity bound. The optional `[runner]` example above sets a
project-wide value; an optional `steps.<name>.no_progress_timeout_seconds` on the command's
step wins. If neither is declared, every step resolves to 1800 seconds. Values at either level
must be numeric, not boolean, finite, and greater than zero. Unknown `[runner]` keys and invalid
values are refused with exit 2, and watchdog failure diagnostics name the exact source key that
won. Both keys are optional: an existing revision-5 `cmru.toml` still loads and passes
`cmru standards` without adding them.

A step can also declare `progress_paths = [".assay/progress-release-gate.jsonl"]`
inside `[steps.<name>]`: a list of non-empty strings, with relative paths
resolved against the command's `cwd`. Growth (size or mtime) of any declared
path counts as progress for the same inactivity bound, so a child that is silent
on stdout but alive is not killed. There is no timer fallback: if the declared
file does not grow, the bound still fires. Bad shapes are refused with exit 2.

A command ends when its own child exits. If a descendant keeps the inherited output pipe open,
CMRU drains for two seconds, prints one `[WARN] ...` on stdout, writes one `[cmru] ...` to the
step log, keeps the child's exit code, and never mirrors the warning into the aggregate log. A
live but silent command is terminated with its process group when the resolved no-progress bound
expires; the diagnostic shows the winning source key and the pre-signal tree. SIGINT, SIGTERM
and SIGHUP take the same whole-group reaping path.

Streamed step output decodes malformed bytes as U+FFFD and never changes a completed child's
status (D-179). Captured probes stay strict: calling
`cmru.process_run.run_process(..., capture=True, stdin=...)` delegates to
`cli_extended.procio.run_capture`, gets a group-reaping timeout and bounded drain, and accepts
only `stdin=None` or `subprocess.DEVNULL`.

Every `cmru cleanup` mode also displays its pending actions and asks before it
changes local or remote state. `--yes` accepts the plan shown by that same
invocation. Use `--dry-run` to inspect actions without applying them:

```sh
cmru cleanup --remove-assets 30d --dry-run
cmru cleanup --remove-assets 30d --yes
cmru cleanup example-wheel --delete-build-output <commit-date>_<commit> --dry-run
cmru cleanup example-wheel --delete-build-output <commit-date>_<commit> --yes
```

The preview freezes the action list. After confirmation CMRU applies the captured release IDs,
package IDs, tags, and local record/worktree identities; it does not discover new targets. For
each Git tag it also captures the exact local and remote object IDs. A tag created after the
preview or moved to another object is left for a later preview. For age-based cleanup, the cutoff
is computed once, so an asset that becomes old while the prompt is open remains for a later
preview.

**The two selection modes use different grammars (KI-105).** They are not interchangeable:

| | `cleanup --policy` | `cleanup --remove-assets AGE` |
|---|---|---|
| Scope | per selected project (a project target is accepted) | estate-wide (a project target is refused) |
| Release selection | every `<prefix>-v*` Release and tag of the project | every Release matching `[cleanup] release_tag_prefixes` (`"*"` means all) |
| Kept | `<prefix>-latest`, `keep_release_tags`, and, only when `[cleanup] max_age_days` is set, Releases published within that window | `keep_release_tags` and anything newer than the `AGE` given on the command line |
| Age | `max_age_days` from the config (no age filter at all when the key is unset) | the CLI `AGE` only; `max_age_days` is ignored |

Tag-only refs (a versioned tag with no Release) have no publication time, so `--policy` deletes them regardless of the age
window. Treat `max_age_days` as a `--policy` setting and always preview with `--dry-run`; the preview lists exactly what the
mode selected.

If configured cleanup runs `steps.clean`, CMRU commits only paths that become dirty during that
step. Files already dirty when the confirmed plan starts are left out of that commit so cleanup
does not sweep caller edits into its generated commit. It commits generated files even when the
cleanup policy selected no release tags for deletion.
The parsed `steps.clean` contributes only its resolved no-progress timeout and source to cleanup
(D-178). Cleanup keeps its historical quiet output, command/cwd, `repo_root/logs`, project and
protected environment, and does not activate ordinary step login, `env_command`, required
environment, clean directories or other controls.

The project example also declares a Go module target. Its project needs a module file such as:

```go
module example.com/example-wheel

go 1.22
```

The Go resolver reads `.info` commit times from the module proxy and warns that this timestamp
is the upstream VCS commit time rather than the proxy publication time. The warning also appears
when this evidence causes an age-window refusal. Rolling OCI checks ignore
Docker attestation descriptors marked `vnd.docker.reference.type = "attestation-manifest"`,
then require usable age evidence for every runnable platform in the image index.

`cmru.toml` is one grammar for every verb (`S-CLI`/`S2`, KI-03/KI-05). Unknown fields, a
committed `[github].token`, retired central `[projects]`/`[registry]` tables, or an omitted
required field are **rejected with exit 2**, not ignored. Validate before you rely on anything:

```
cmru standards        # conformance of every declared project's contract
```

## Using a supply-chain age window

The pair above declares one shared `pypi.requests` target with a 14-day root age window and a
project-local copy with a 21-day window. Shared target state is written to
`cmru.orchestration.toml`; the project's resolved state is written to its `cmru.toml`. The
project-local window applies because that project redeclares the target. A project-level
`age_window_days` by itself does not change shared root targets.

A release timestamp exactly at the age cutoff is eligible; a timestamp later
than the cutoff is too new. This boundary rule also applies to literal rolling
OCI tags.

The window is per target, and `0` means "no minimum age". A target's own value wins over the
project's, which wins over the root default. Use `0` for an artifact this estate publishes
itself, and leave external tools on the inherited window. This project mixes both, and stays a
plain fragment here (not a `toml` example) because it is an excerpt of a larger file:

```
[versions]
age_window_days = 21              # external tools in this project settle for 21 days

[versions.targets."npm.left-pad"]   # external dependency: keeps the inherited 21-day window
mode = "single"
constraint = "^1.3.0"

[versions.targets."npm.left-pad".npm]
name = "left-pad"
registry = "https://registry.npmjs.org"

[versions.targets."oci.own-base"]  # this estate's own published image: adopt it at release
mode = "single"
constraint = "*"
age_window_days = 0               # no minimum age; the digest is still recorded

[versions.targets."oci.own-base".oci]
image = "ghcr.io/example/example-base"
selection = "rolling"
tag = "trixie-latest"
```

A freshly published `oci.own-base` resolves immediately and records its digest, so `preview` still
reports a moved tag. The external `npm.left-pad` target keeps the project's 21 days, and raising
`age_window_days` for one target never lowers the window for another. `age_window_days = 0` on
`[versions]` itself is refused (exit 2): a project-wide `0` would exempt every external target in
that project. The resolve report's `AGE WINDOW` column and `preview --json`'s `age_window_days` show
the window each target actually used, so the `0` above is visible in review. See
[the design guide](DESIGN-GUIDE.md#the-window-covers-external-tools-not-our-own-releases) for why
the window covers external tools and not this estate's own releases.

A refused target is one message, not a bare fact: it states the cutoff, when the rejected
candidate becomes eligible (`eligible from <timestamp> (<n> days remaining)`), and the remedies
CMRU will honour — a literal versioned tag that is age-eligible now, SemVer selection with the
exact `tag` template and its measured match count (offered only when that count is at or below
the OCI match ceiling; above it the message says a SemVer target would be refused and prints the
measured count), the target's own `age_window_days` including `0`, and the fact that an exact
`version` + `reason` override is not supported for rolling selection while it is for SemVer
selection; where it is supported the remedy names the future `expires` date it needs. This holds
for an exact override that is too new and has no `expires` date too: it is refused as an
age-window refusal, so it names the declared version's publication time, the cutoff, its
eligibility and the same remedy list instead of a bare "bypasses the window". The published remedies are the ones the shipped tool accepts, so following the message
does not run into a second refusal. When the match count cannot be measured the message prints no
count and says the listing could not be read, rather than recommending SemVer selection on a
number it never obtained; a registry rate limit is a different answer — the listing exists and
the run was refused by the registry, so it reports exit 5 and tells you to rerun after the window
instead of claiming the listing was unreadable.

**A newer upstream line is a nudge, not a refusal.** If an OCI target's constraint is a
lower+upper range (such as `>=8.5.0,<9.0.0-0`) and the registry listing shows a newer stable
version outside it, `cmru versions preview` and `cmru versions resolve` print an INFO line on
stderr naming that version and the declared constraint; the resolved version and exit status do
not change. A newer in-constraint version still inside the age window is reported as
`visible, not yet eligible` with its `eligible from` date. A target reports at most one note, for
the newest such stable version: when the listing offers both an age-ineligible in-constraint
version and an out-of-constraint newer stable version, the newer of the two wins and the other is
not named. `--quiet` suppresses the console line, while `preview --json` still carries the
per-target `newer_line` object when present (`version`, `constraint`, `status`, and
`eligible_from` when age-ineligible), omits the key for a target with no note, and committed
`resolved` records do not store it.
Constraints without a lower+upper range (`*`, exact `==`, a `<=`-only ceiling) emit no note.

**A record has an age of its own.** A consumer that checks a pin against the record's `resolved_at`
compares two historical values, so the check passes forever once it passed once. `cmru versions
preview` therefore judges the record too: one whose `resolved_at` is older than **28 days** (twice
the default window, `RECORD_MAX_AGE_DAYS`) is reported `STALE` with the exact
`cmru versions resolve --config FILE --target ID` that refreshes it, and `preview` exits 4. This
verdict judges the record, not the target's window, so a target with `age_window_days = 0` gets it
as well — the window decides which versions are eligible, the record's age decides whether anyone
has verified the pin lately. `preview --json` carries `recorded_at`, `stale_record` and
`refresh_record` per target; a pin test should use that verdict rather than re-derive one.

An age-window refusal exits **4** (`REFUSED`), not 2: nothing in your declaration is invalid and
nothing was written, so a rerun after the window succeeds — which is what tells a CI consumer to
wait rather than to fix a config. Two refusals keep exit 2 because waiting does not fix them: a
source that publishes no candidate satisfying the `constraint` at all, and an aligned target whose
sources share no version at all. Treat 4 as "retry later", 5 as "retry after the registry's
rate-limit window", and 2 as "a declaration has to change".

One `versions resolve` does not stop at the first blocker (`versions preview` shares that sweep).
It resolves every selected target, then prints one report listing each blocker it found, in
declaration order, as `<owner>/<target>: ` followed by that target's own refusal — its cutoff,
its `eligible from` stamp and its remedies — so a second too-young target no longer costs you a
second run. A single blocker prints exactly as it did before. A registry that could not be read,
or a rate limit, still stops the run immediately with exit 3 or 5 instead of being collected, so
a partial report never displaces the retry answer. When every blocker in the report is an
age-window refusal the exit is 4; as soon as one of them is something waiting will not fix, the
exit is 2 — the same rule as a single target, taken over the whole report. A rejected sweep still
writes no `cmru.toml`, no lock or constraint output; the targets it did resolve are kept only in
the resume cache under `$XDG_CACHE_HOME` and reused by the next run.

For `cmru versions adopt`, package names and ranges come from the project's declared discovery
scope. `scope = "shipped"` is the default: it includes `requirements.in`, Python
`project.dependencies`, the Python extras listed in the project's `pypi_extras`, npm
`dependencies`/`optionalDependencies`/`peerDependencies`, and Go `go.mod` requirements. Add
project-relative `.in` or `.txt` paths to `requirements_files` when a shipped install uses a
different requirements manifest. Project-specific manifest paths and extra lists belong in the
project's `cmru.toml`; the root may set only the shared `scope` default.

To include test and build declarations too, set `scope = "all"` in that project's
`[versions.discovery]`. This also reads all Python optional extras and PEP 735 dependency groups,
`build-system.requires`, conventional root `requirements*.in`/`requirements*.txt` files and
files below `requirements/`, and npm `devDependencies`. Go module requirements are included in
both scopes because `go.mod` does not distinguish runtime and test-only modules reliably. `all`
means all supported declarations in these manifests; it does not cover apt packages, GitHub
release assets, dynamic installer scripts, or image tags that cannot be represented by CMRU's
version grammar. Unsupported syntax is still reported by `adopt`.

For example, `example-wheel/requirements.in` can contain:

```requirements
requests>=2.31.0,<3.0.0
```

Then preview and apply the explicit refresh:

```bash
cmru versions adopt all --dry-run
cmru versions adopt all
cmru versions resolve all --dry-run
cmru versions resolve all
cmru versions preview all --json
```

`adopt` derives targets from the selected requirements files, `pyproject.toml` dependencies,
`package.json` dependency tables, and `go.mod` require entries. Go entries marked `// indirect`
are included because they are explicit module graph requirements too. CMRU reports manifest
entries whose syntax, shape, or source cannot be resolved (including Python environment markers)
instead of silently treating them as managed. OCI image targets are declared explicitly; by
default an OCI `tag` template contains exactly one `{version}` placeholder and keeps any suffix
or prefix literal (for example, `v{version}-alpine`). `selection = "semver"` is the default.
For rolling or codename tags, use `selection = "rolling"` with the literal tag. Rolling selection requires `constraint = "*"` and
a single OCI source; CMRU records the registry manifest digest and reports a refresh when that
digest changes. SemVer selection remains the default.

Source tables use the closed family values `.pypi`, `.npm`, `.go`, and `.oci`. PyPI/npm tables
use `name` and `registry`; Go tables use `module` and `proxy`; OCI tables use a fully-qualified
`image` and `tag` template. Use `mode = "single"` for one source or `mode = "aligned"` for a
version shared by multiple sources. The constraint is a comma-separated SemVer-compatible range
(`>=`, `>`, `<=`, `<`, `==`, `!=`, `^`, `~`, `~=`, or `*`). Exact `version` overrides require a
`reason`; an override newer than the age cutoff also requires a future `expires` date. An override
that is too new and carries no `expires` date is refused with the same cutoff-eligibility-remedy
message as any other age-window refusal.

### An upper bound admits prereleases unless you write `<X.0.0-0`

CMRU's SemVer subset has **no prerelease exclusion**: a prerelease sorts *below* its own
release, and the direction matters: an UPPER bound `<X` therefore
matches `X.0.0-alpha…`, while a LOWER bound `>=X` does not (measured: `3.8.0-alpha` satisfies
`<3.8.0` but not `>=3.8.0`; `>=3.7.0` rejects `3.7.0-alpha`). Writing `<3.8.0` therefore does
**not** mean "the 3.7 line" — `3.8.0-windowsservercore-ltsc2025` satisfies
`>=3.7.0,<3.8.0` and, being a 3.8.0 tuple, outranks every real `3.7.x`. Where the OCI `tag`
template fixes a suffix outside `{version}` (`v{version}-noble`), Docker Hub's multi-arch
variant tags (`-nanoserver-ltsc2022`, `-windowsservercore-*`, `-alpine`) cannot match at all;
with a `{version}`-only template such as `v{version}`, `{version}` captures the whole
hyphenated tag and the variant becomes a candidate.

This was measured, not hypothesised: `tls-edge`'s `oci.traefik` was declared
`>=3.7.0,<3.8.0` on `v{version}` and resolved to `v3.8.0-windowsservercore-ltsc2025` — a
WINDOWS image, deployed as if it were a Linux proxy. `>=3.7.0,<3.8.0-0` selects `v3.7.20`.

```
# upper bound that EXCLUDES prereleases: `<X.0.0-0` (a 4th field of 0 sorts below
# every prerelease of X.0.0, and above every release below it)
[versions.targets."oci.traefik"]
mode = "single"
constraint = ">=3.7.0,<3.8.0-0"

[versions.targets."oci.traefik".oci]
image = "docker.io/library/traefik"
tag = "v{version}"
```

Use `<X.0.0-0` for every OCI upper bound to exclude prereleases and variants of the ceiling
version `X`. It does not exclude prereleases or variants of intermediate versions inside the
range. Only the upper bound needs it: a `>=` lower bound written without a suffix already
starts at the release itself and excludes prereleases below it (measured: `>=3.7.0` rejects
`3.7.0-alpha`), so adding `-0` to a lower bound would widen the range rather than narrow it.

**What `-0` does and does not cover.** It removes the prereleases and variant tags *of the
version named in the bound* — the `X.0.0` the ceiling is written on. It does **not** filter a
prerelease or variant of an INTERMEDIATE version inside the range: `26.15.0-rc.1` satisfies
`>=26.0.0,<27.0.0-0` (measured), and its sort key outranks the stable `26.14.0`. A constraint
can therefore never mean "stable releases only" across the whole range. P4's planned
`allow = stable|rc|any` release-kind filter is the fix; until then, the residual is bounded
in practice because Docker Hub publishes variants only for versions that already have a
plain tag. Measured on `library/node` (120 `-slim` matches, 84 with suffixes) and
`library/traefik`, **no** admitted prerelease or variant carried a higher
`(major, minor, patch)` than the newest plain stable. Treat `<X.0.0-0` as a ceiling guard, and
review the chosen tag whenever the stack's release cadence changes.

PyPI is unaffected. PEP 440 prereleases (`17.0.0b1`, `2.0.0rc2`) carry no hyphen, so they are
not SemVer prereleases at all — CMRU cannot parse them as versions, they never match a
constraint, and legacy PyPI upper bounds such as `<27` and `<4` were verified to select no
prerelease. Leave them alone.

One deliberate non-application: a constraint whose lower bound is this estate's own `-r<N>`
release spelling (`>=1.61.0-r6,<2.0.0` for `oci.pwmcp` in `topos` and `nyxloom`) reads
correctly as documented and is left as written — a project that owns the image and publishes
its own tags has no Docker Hub variant list to protect against.

For a private source, add either `token_env` or the pair `username_env` and `password_env` to that
source table. These values name environment variables; the credentials themselves stay outside
the config. Registry and Go proxy URLs must use HTTPS and must not include credentials, a query, or a
fragment. CMRU exits 3 when a named variable is unset or empty. `cmru versions adopt` uses the
public default registries and does not infer private credentials.

Release timestamp evidence depends on the source. PyPI uses release-file upload time; npm uses
the registry's per-version time. Go uses module proxy `.info` `Time`, which represents the VCS
commit time rather than proxy publication time; CMRU prints a warning whenever it uses this
evidence. OCI uses registry HTTP `Last-Modified` when available; otherwise it uses the
publisher-supplied `org.opencontainers.image.created` manifest annotation or image-config
`created` time. CMRU warns when it uses this fallback and records the chosen timestamp and its
`age_source` with each result so the source of age evidence is reviewable. If a fresh fallback
timestamp causes an age-window refusal, that refusal includes the same warning. An image-created
time is not registry publication time. Missing or malformed timestamps fail closed.

Registry clients follow HTTPS redirects, including redirects to signed blob storage. They retain
`Authorization` only when the redirect stays on the same HTTPS origin (same scheme, host, and
port). CMRU strips it when the origin changes and refuses HTTP downgrades or redirect URLs with
embedded credentials or fragments. If a redirected host requires credentials, configure that
host's canonical HTTPS endpoint in the source table.

`resolve` writes a dated `constraints/constraints-YYYYMMDD.txt` plus the stable
`constraints/constraints.txt` for PyPI targets in Python projects; set `PIP_CONSTRAINT` or pass
`-c` to consume it. npm targets update direct package versions, overrides, and the lockfile with
scripts disabled. When an override or looser per-target cutoff needs a package-specific age
exception, npm 11.5.0 or newer is required. Go targets update `go.mod`/`go.sum`; in active Go
workspace mode, the Go tool may also update `go.work`/`go.work.sum`. CMRU snapshots those files
before `go get` and restores them if a later writer fails. For pseudo-versions, CMRU checks a
version named by the target constraint and uses the proxy's `@latest` fallback when no listed
version matches. If the proxy reports different commit times for the same version through `.info`
and `@latest`, CMRU refuses the result. OCI targets
write a dated and stable JSON record at `versions/oci-images-YYYYMMDD.json` and
`versions/oci-images.json`; each record has
`schema_version`, `generated_by`, `resolved_at`, and a `targets` mapping containing image, chosen
version/tag, timestamp, evidence source, and override reason. SemVer OCI entries include their
digest by default; opted-out entries show `record_digest = false` and the opt-out reason.
Existing built-in constraints and OCI outputs are overwritten only when they carry CMRU's generated marker.

Target selection and request budget. Repeat `--target ID` to resolve the union of those target IDs within the selected
projects; for example, `cmru versions resolve nyxloom --target oci.node-agent --request-budget 50`. `--request-budget N`
must be a positive integer and caps every registry HTTP hop, including retries, redirects, and mirror requests. It cannot
be combined with `--dry-run`; if exhausted, resolve exits 5 and saves its resume progress when writable so the same
command can continue from the saved targets.
A narrowed resolve preserves unselected entries in existing OCI output records and updates the record-wide
`resolved_at` timestamp.
If a narrowed selection would regenerate a project's shared constraints files from only some of the PyPI targets that
feed them, resolve refuses before updating project files and names the omitted target IDs; those files cannot be safely
regenerated from a subset.

Registry request economy (OCI). A single-source OCI target lists the tags (Docker Hub does not meter `tags/list`),
filters them by template and constraint, sorts newest-first and fetches manifests only until the first tag at or
older than the age cutoff, so a target costs the index plus per-platform manifests of the few newest candidates instead
of every matching tag. Aligned (multi-source) targets still scan every matching tag. Docker Hub meters manifest GETs:
100 per 3600 s anonymous per IP, 200 authenticated (`username_env`/`password_env`); a 21-target project can still need
more than one window. A registry HTTP 429 with a `Retry-After` of at most 60 s is retried (3 times); a terminal 429
normally stops the run with **exit 5** and a message naming the limit headers. The exception is an uncredentialed Docker
Hub manifest read: after a terminal 429 or an unreachable primary, CMRU may read the manifest from `mirror.gcr.io`,
warns once per failure reason, and accepts it only when the mirror's `sha256` `docker-content-digest` header matches the
SHA-256 of the raw response bytes. The Hub bearer token from an anonymous challenge is not sent to the mirror.
Configured `token_env` or `username_env`/`password_env` sources, tag listings, and non-Hub registries do not use this
fallback; a mirror request failure or missing, invalid, or mismatched digest still stops the resolve. The retry bound is
per request (3 retries of at most 60 s each, so at most 180 s for one request), not per run: there is no cumulative
sleep budget.
`cmru versions resolve` and `adopt` edit `cmru.toml` as text: only the `resolved` values and the target tables they
create change, and every comment, blank line, multi-line value and key order stays byte-identical. When a target is
written in a shape they cannot edit as text they refuse before writing and name the edit to make by hand. cmru does not
rewrite `package.json` to get past the manifest refusal: if several `constraint = "*"` npm targets resolve past what the
committed manifest pins, one run lists all of them with the exact `package.json` change; apply it, then rerun.
`cmru versions resolve` saves every target it finished to
`$XDG_CACHE_HOME/cmru/versions-resume-<hash>.json` (default `~/.cache`; outside the repository), and the same command
rerun after the window reuses those targets (unchanged declaration, same age window, saved within 24 h) and resolves only
the rest; a completed full resolve deletes the file, while a narrowed resolve removes only entries for targets it
resolved and keeps progress for unselected targets. Rolling-tag targets and overrides whose `expires` falls within
the 24 h window are never saved or reused (re-resolved every run), and `--dry-run` never writes the file. `versions preview`
never reads it.

Optional Jinja2 outputs let a project render another format from the same resolution. Each
`versions.outputs.<id>` table has `template`, `path`, and `dated_path`; both output paths are
relative to the project, and `dated_path` contains `{date}`. The template receives `resolved_at`
and a `targets` mapping with each selected result plus unselected targets available from stored
`resolved` state or the prior OCI record. Each target has version, override/reason/expiry, owner,
cutoff, and per-source version, timestamp, evidence source, and OCI tag. A narrowed resolve refuses
with the missing target ID and selection when a template indexes a target absent from both sources.
These explicitly configured files are replaced on resolve. Install CMRU with the
`versions-templates` extra to use this feature.

For Python targets, CMRU runs `uv pip compile` with the selected direct packages pinned and the
target cutoff supplied as `--exclude-newer`; project-specific cutoffs use uv's per-package age
option. Consume these committed constraints as native inputs rather than editing them by hand.

Resolved state and native artifacts do not change during `cmru build`, `cmru release`, or a gate.
Review and commit the `resolve` diff as an ordinary source change before relying on the update.

### Pinning a wheel published on a GitHub Release (and checking the image against it)

A tool this estate publishes as a wheel lives on a *versioned* GitHub Release, not on an index.
Declare it with the `.github-release` source kind. `release_tag` and `asset` are `{version}`
templates; `internal = true` derives the zero age window (ours is adopted at its release, KI-229);
`label` is OPTIONAL and names the image label a build of it writes, which is what the drift
check reads; a wheel no image installs simply omits it, and `cmru versions drift` then reports
that target `SKIPPED` rather than pretending to have checked it.
`cmru versions resolve <project> --target github-release.cli-extended` then fills the `resolved`
tables shown, which are what the build and the drift check read:

```toml
schema_version = 1

[versions.targets."github-release.cli-extended"]
mode = "single"
constraint = ">=0.8.0,<0.9.0"

[versions.targets."github-release.cli-extended".github-release]
repository = "volkb79-2/vbpub"
release_tag = "cli-extended-v{version}"
asset = "cli_extended-{version}-py3-none-any.whl"
internal = true
label = "org.vbpub.cli-extended.wheel-sha256"

[versions.targets."github-release.cli-extended".resolved]
version = "0.8.1"
resolved_at = "2026-12-22T15:17:55Z"
age_cutoff = "2026-12-22T15:17:55Z"
age_window_days = 0
internal = true
resolved_regime = "released"

[versions.targets."github-release.cli-extended".resolved.sources.github-release]
version = "0.8.1"
released_at = "2026-12-18T20:44:10Z"
age_source = "github-release-published-at"
tag = "cli-extended-v0.8.1"
asset = "cli_extended-0.8.1-py3-none-any.whl"
url = "https://github.com/volkb79-2/vbpub/releases/download/cli-extended-v0.8.1/cli_extended-0.8.1-py3-none-any.whl"
sha256 = "47ee68abf26ba418dde8122db9a87dc1ed1a3e318128c27b75de903f6b51353f"
```

The `sha256` is the digest of the wheel bytes the resolve downloaded; the release's `.sha256`
sidecar (and, when GitHub publishes one, its own asset digest) must agree with those bytes or the
resolve refuses. The release's `latest.json` pointer is never read: it shares the channel that
serves the bytes, so it cannot vouch for them.

Consume the record rather than the Dockerfile. `tester-unified/build-image.sh` passes the record's
`url` and `sha256` as `CLI_EXTENDED_WHEEL_URL` / `CLI_EXTENDED_WHEEL_SHA256` in `pinned` mode (the
default), so **a plain rebuild picks up a newly resolved release with no Dockerfile edit**. The
Dockerfile ARGs stay as the fallback pin for a checkout with no record, and as the fallback LABEL
source. What is *not* automatic: a newer release reaches an image only after someone runs
`cmru versions resolve` and commits the record.

Check what a built or deployed image actually installed, and fail on drift instead of warning:

```
cmru versions drift <project> --image ghcr.io/volkb79-2/tester-unified:latest
MATCH tester-unified/github-release.cli-extended: ... records org.vbpub.cli-extended.wheel-sha256 = 47ee68ab… (0.8.1)
```

It runs one `docker image inspect`, compares that label with the record, and exits `4` with both
values when they disagree (an image whose label is missing is a mismatch, not a pass). An image the
daemon cannot find, or a `docker` that is not on `PATH`, exits `3` — "I could not look" is never
reported as "nothing is wrong". A run that finds no checkable target (no `label`, or no `resolved`
record) refuses instead of exiting 0, so an empty check cannot read as a clean one. Refresh the
record with `cmru versions resolve` when the IMAGE is right and the record is stale; rebuild when
the record is right and the image is old.

---

## 2. The gate environment — the one thing that trips up first-timers

Your `tester-gate` step needs container/resource inputs that are **not usually set in your
project's own `cmru.toml [env]`**. The estate supplies them once, for every project, in
`cmru.orchestration.toml` under **`[orchestration.defaults.env]`** (a project's own `[env]`
overrides a value only where it has a genuinely different requirement). The required set:

| variable | meaning |
|---|---|
| `CMRU_TESTER_UNIFIED_IMAGE` | the tester-unified gate container image (default `tester-unified:local`; the environment wins, so export it inline for ONE release to use a side-tagged image; it selects the tester-gate steps' image only; run-gate lanes use `RUN_GATE_TESTER_UNIFIED_IMAGE`) |
| `CMRU_TESTER_MEMORY` | gate container memory ceiling (no default — refuses unbounded) |
| `CMRU_TESTER_MEMORY_SWAP` | combined mem+swap total (Docker semantics) |
| `CMRU_TESTER_CPUS` | finite decimal CPU ceiling of at least `0.00001`; smaller values would remove Docker's per-container bound |
| `CMRU_TESTER_PIDS_LIMIT` | positive integer `--pids-limit` for the gate container (no default; without it the ceiling is the host's systemd `DefaultTasksMax`, shared with production) |
| `CMRU_TESTER_CGROUP_PROBE_IMAGE` | host-systemd slice probe image; runs privileged with host PID, so it must be digest-pinned (`repo@sha256:<64 hex>`) and present locally (`--pull=never`) |
| `CMRU_TESTER_CGROUP_PARENT` | required host gates slice (`${CGROUP_PARENT_DEV_GATES}`) |
| `CMRU_TESTER_DIND_IMAGE` | **only** with `--enable-docker` (nested Docker daemon); privileged, so digest-pinned and local like the probe image (`--pull=never`; the release dry-run's `DinD sidecar image` row verifies it) |
| `CMRU_TESTER_DIND_MEMORY`, `CMRU_TESTER_DIND_CPUS`, `CMRU_TESTER_DIND_PIDS_LIMIT` | **only** with `--enable-docker`: the sidecar's own memory / CPU / pids limits |
| `CMRU_WHEEL_BUILDER_IMAGE` | resolved by `wheel-build` from an explicit environment value or the selected CMRU config |

**Refreshing a digest pin (KI-60).** `CMRU_TESTER_CGROUP_PROBE_IMAGE` and `CMRU_TESTER_DIND_IMAGE` are started with
`--pull=never`, so a pin names an image that must already be on the host, and nothing warns when the pin ages (base-image
security updates). The release dry-run now verifies both pins are local (`Cgroup probe image` for a release that includes cmru and, for any
released project with an `--enable-docker` step, `DinD sidecar image`) and refuses with the `docker pull <digest>` remedy. Refresh deliberately, at least
when the base image publishes a security update and always before a release that relies on the probe or the sidecar:

1. Choose the new tag, and apply the estate freshness rule: adopt it only when it is at least 14 days past its release.
2. Pull it on the gate host: `docker pull <repo>:<tag>`.
3. Read the digest the daemon recorded: `docker image inspect --format '{{index .RepoDigests 0}}' <repo>:<tag>` gives
   `<repo>@sha256:<64 hex>`.
4. Replace the pin in the project's `cmru.toml` (and the estate `cmru.orchestration.toml`) with that exact string, and record the
   date and the source tag in a comment next to it, because the pin itself carries neither.
5. Verify with `cmru standards` and one `tester-gate` run; the old image can then be removed by exact name.

`cmru standards` does not yet warn about an old pin; the date comment in step 4 is the only record until it does.

These reach the step through `cmru release`. **`cmru standards` checks this exact set** against
your declared config statically, and at runtime `tester-gate` validates the same set up front
(SPEC `S2.6a`, KI-17): if anything is missing it aborts **once, naming every missing variable
together**, before any container spins up — and the message names
`cmru.orchestration.toml`, not your project's `cmru.toml`. (In terse messages the estate writes
this env block as "`[env]`" for short; the literal table in the orchestration file is
`[orchestration.defaults.env]`.)
The CPU setting must be a finite decimal of at least `0.00001`; CMRU passes it through Docker's
`--cpus` option and checks the value before privileged host slice/IO probes. It does not also
set `--cpu-period`, because Docker rejects those two CPU controls together. Smaller positive
values, zero, non-finite values, and values Docker cannot represent are refused instead of
being rounded to an absent CPU limit.
`--memory`, `--memory-swap`, `--cpus` and `--pids-limit` bound the tester workload. With
`--enable-docker`, the DinD sidecar is also placed under `CMRU_TESTER_CGROUP_PARENT` and has its
own required `--dind-memory`/`--dind-cpus`/`--dind-pids-limit` (decided 2026-10-05).

The gate workload and the DinD sidecar run under `--init`, every container has an exact name
(`cmru-tester-<uuid8>`, `cmru-probe-<uuid8>`, `cmru-tester-dind-<12 hex>`), and SIGTERM/SIGHUP
stop and remove them by that name. After your command exits, cmru reads the container's own
`pids.events` and `memory.events` (copied by an in-container wrapper to
`.cmru/tester-gate-events-<uuid>.txt` in your worktree, removed afterwards): a missing file, a
non-zero `pids.events max` or a non-zero `memory.events oom_kill` makes the step exit **3**
(infrastructure failure, naming the counter) even if your command exited 0. A malformed
events file is the same failure. Otherwise your command's own exit status is returned unchanged.
`.cmru/` is git-ignored in vbpub; add it to your project's ignore file if the gate runs against a
worktree you also diff.

Two consequences to know about:
- **`oom_kill > 0` anywhere in the gate's cgroup fails the step with exit 3, even when the
  command exited 0.** That includes tests that provoke an OOM kill on purpose; run such tests
  outside `tester-gate` (or in a child with its own limit) rather than expecting a pass.
- **uid requirement.** The wrapper runs as the image's user (uid 1003 in `tester-unified`) and
  must be able to create `.cmru/tester-gate-events-<uuid>.txt` in your mounted worktree. If the
  host user that owns the worktree and the image uid do not match so that the directory is not
  writable, the file is never written and every gate ends exit 3 with "events file is missing";
  fix the ownership (the launcher creates `.cmru/` as the invoking host user) rather than
  ignoring the failure.

### Reproducing a gate step by hand

When a release goes red, you copy the failing step's `argv` and run it directly. Export the
orchestration env block first — the preflight will tell you the complete list in one shot if you
forget, but it is faster to set it before the first try:

```sh
export CMRU_TESTER_UNIFIED_IMAGE=tester-unified:local \
       CMRU_TESTER_MEMORY=3g CMRU_TESTER_MEMORY_SWAP=16g CMRU_TESTER_CPUS=1.5 \
       CMRU_TESTER_PIDS_LIMIT=4096 \
       CMRU_TESTER_CGROUP_PROBE_IMAGE="$(docker image inspect --format '{{index .RepoDigests 0}}' debian:trixie-slim)" \
       CMRU_TESTER_CGROUP_PARENT="${CGROUP_PARENT_DEV_GATES:?CGROUP_PARENT_DEV_GATES is required}"
# then run the step's argv
```

To inspect the constructed command without launching containers, add `--dry-run` to the
copied `tester-gate` argv. The preview also shows the DinD startup command when that option
is enabled. It skips the privileged host slice and IO checks, so a dry-run is not evidence
that the host will accept the configured cgroup parent or device limits; the actual run
performs those checks before starting the gate. Every probe, sidecar, and gate container is
placed under `CMRU_TESTER_CGROUP_PARENT`.

### The CMRU R0-R3 gate

For the vbpub CMRU checkout, from `cmru/` use the installed Run-Gate CLI
rather than a cockpit pytest command:

```sh
run-gate --list
run-gate release-preconditions  # changelog preflight and release-start preconditions
run-gate survivor-regressions   # s1 regression oracles and the whole-target Assay target inventory
run-gate gate
```

The survivor lane runs in `tester-unified` and has no release side effects. The
dry-run image check requires the selected tester image's Run-Gate identity to
report a non-empty version and a valid wheel SHA-256; an omitted field is a
failed precondition, not a value to supply as a local fallback. If it fails,
inspect the selected image identity and rebuild it from the declared
`tester-unified` definition with the Run-Gate wheel named by the CMRU preflight.

The CMRU aggregate requires a stable Run-Gate wheel at SemVer `24.0.0` or later.
`run-gate --version` reports its SemVer; the CMRU gate verifies that it matches
the installed wheel metadata and refuses development, local-suffix, or older builds
before any CMRU sub-lane starts. It also requires a non-editable wheel install,
resolves and hashes the published Run-Gate wheel for that installed version,
checks that the installed executable module bytes match the wheel, and verifies
that the installed wheel's `direct_url.json` digest and configured
`tester-unified` image's version and wheel-digest labels match those exact
bytes. The installed version need not be the newest published version as
long as it meets the declared minimum. The gate rechecks the
image ID and labels around every lane, and pins each lane to that image ID. The
snapshot manifest records the CLI,
installed wheel, published wheel, and tester image identities; resume refuses
if any of them changed.

The native-R2 `mutation` lane requests contract-2 event evidence from
`cgprofile`. The `installed-wheel`, `installed-wheel-live`, `ref-probe`, and
`assay` lanes declare 2 GiB memory and an
8192-process ceiling but do not collect event evidence; KI-77 tracks adding
working observation to those command lanes. The CMRU release step currently
runs `run-gate release-gate`, which runs R0/R1 (full line and branch coverage), R3
(canary) and every other non-mutation lane, skips the long mutation
lane and records that R2 is owed in `.assay/mutation-postponed-cmru.json` under
KI-79. This is the standing release rule (operator decision 2026-11-18; KI-79, KI-159): a
release needs R1, R3 and an independent review for hollow tests and defects (the review is a
hand-off requirement of the release controller, not enforced by CMRU), and R2 runs
asynchronously. No release version is refused for its number, so there is no version window to
move per minor. Every release through this lane is without an R2 pass. The full-source R2
campaign is owed asynchronously at T3 on the latest release (ledger KI-141); use the T3 command
shown below, `run-gate --base cmru-v6.1.0 r2` when that remains the selected base. That release
therefore has no mutation event evidence. Read its result from
`cmru/.assay/release-gate-snapshot.json`: `"state": "provisional"` with a `deferred_lanes`
entry for `mutation` (never `"passed"`), for example
`jq '{state, deferred_lanes: [.deferred_lanes[] | {lane, tracking_id, follow_up_lane}]}'`.
The later mutation campaign needs a branch created at the published release tag (so the exact tagged source is judged), the CGProfile host observer deployed and reachable, and the D-4 capacity evidence the Run-Gate follow-up lane requires (defined by the Run-Gate RG-55 program, not by CMRU). The recorded `follow_up_lane` is
`assay-first-release-r2` for every release, first or not; the full `gate` lane
remains runnable for a tag-based R2 but is no longer the recorded follow-up. If cleanup fails after the lanes pass, the gate exits non-zero and
leaves `"state": "failed"` with an empty `deferred_lanes` and no marker; an invocation refused
before a new gate starts leaves the previous run's marker and manifest untouched.

Before dispatching a new CMRU release, CMRU resolves the wheel-builder and
digest-pinned cgroup-probe images with the same resolver used by the build
handlers, using the environment that the build step will receive. In a release,
the effective image value declared by the selected source config wins when its
key is present and not `None`, including an empty string; an absent or `None`
value falls back to the caller's environment snapshot. The runner applies those
declared values before invoking the handler. A direct handler invocation uses
the opposite order: its process environment wins, then the enclosing config.
An empty effective image value fails preflight. The cgroup probe uses `--pull=never`,
so it must already be local; if missing, preflight exits 4 with the exact
`docker pull <ref>` remedy. Separately, for every project in the release scope
(cmru or not; not on `--resume`) whose own config has a `[steps.*]` command passing
`--enable-docker`, a `DinD sidecar image` row checks `CMRU_TESTER_DIND_IMAGE` the same
way (`--pull=never`, never pulled by preflight; no row for a project without the flag).
The wheel-builder and probe rows still run only for a release that includes cmru (KI-183).
The wheel-builder's Docker run uses Docker's default
pull-if-missing behavior. For an actual release, preflight pulls and verifies a
builder image that is not local, with a 600-second timeout and a refusal if
that pull times out; for a dry-run, it reports `SKIPPED` because it does not
pull and cannot verify registry availability. These checks happen
before a candidate worktree, tag, or gate starts, and still run with
`--skip-gates` because the wheel-build step needs both images. If Docker is
unavailable, an actual release fails preflight; a dry-run may report the image
checks as `SKIPPED`. Run the dry-run with the same version flags you intend to
release:

```sh
cmru release cmru --minor --dry-run
```

With gates enabled, preflight compares no planned version with a waiver window (the standing
release rule has none), inspects the selected tester image's
Run-Gate version, downloads the published Run-Gate wheel from GitHub to compare
its digest (so preflight needs network access), and requires
`docs/BOOTSTRAP-FROM-ZERO.md` to name the latest stable Run-Gate version in
`run-gate-project/CHANGES.md`. The dry-run reports these checks in its preview;
an actual release refuses a failure before dispatch. When all checks pass, the
existing preview gains one `Release gate preconditions: PASS` line. If Docker
is unavailable, an image row says `SKIPPED` and the dry-run continues; that row
does not certify the image. A failure prints its remedy and exits 4 before a
worktree is created. For an image mismatch, rebuild the selected image with the exact published
Run-Gate wheel named in the remedy. For a stale bootstrap guide, update every
Run-Gate version in the guide to the version recorded by the Run-Gate changelog.
The [design guide](DESIGN-GUIDE.md#release-dry-run-checks-gate-preconditions)
explains how these checks share the gate's own rules.

For a CMRU repository with no published stable `cmru-vX.Y.Z` tag, the
protected `release-gate` release workflow first verifies that origin was
successfully queried and found empty. It then runs the ordinary whole-target
`assay` lane, exactly as for a tagged release. The marker identifies
`run-gate assay-first-release-r2` as the pending mutation campaign. Run it
against the released source commit after the
first tag exists:

```sh
cd cmru
run-gate assay-first-release-r2
```

This follow-up uses a literal whole-source target list, so it requires no
previous CMRU tag. An inaccessible origin is an error, never an empty release history.
The whole-source R2 follow-up is described in
the [first-release design](DESIGN-GUIDE.md#first-release-has-no-historical-diff-baseline).

The `assay` lane installs Assay from the selected worktree, snapshots the
repository with the three declared Topos fixture omissions, and judges R0
(full tests), R1 (100% line and branch coverage over every executable CMRU
production module), and R3 (import-break canary). R1 uses `whole_target`, the
same explicit source inventory as `cmru-r0-r1` and the whole-source R2 lane,
so it has no release-tag base. The `gate` lane supplies R2 through its separate
changed-source mutation campaign, based on a published `cmru-v*` tag in the
candidate's full ancestry;
the registered `gate` lane queries every CMRU release tag on origin through
CMRU's credential-scoped Git transport, then passes token-free tag and commit
facts to the `cmru-mutation` tester environment as
`CMRU_ASSAY_BASELINE_FACTS`.
The mutation lane checks those facts against its HEAD. An R2 base is a
published release tag in HEAD's ancestry; the explicit R2 path can use an
older R2-covered tag even when a newer release is already published. On a
tagged-HEAD rerun, every release tag at HEAD is excluded from ancestry checks.
The checker verifies every local CMRU release tag at HEAD against its exact
origin commit, including older tag names that point to the same commit. A
missing tag or mismatch fails the gate. Run the registered
`run-gate gate` lane to prepare fresh origin facts immediately before
mutation. When that source diff is empty,
it records a skipped result bound to the candidate HEAD instead of claiming
mutants ran. If rerun at a release-tagged HEAD, the checker excludes every
local CMRU release tag at HEAD and selects the highest-version published tag
from its full ancestry for the existing aggregate release flow. There is no
elapsed-time limit on the known-good control or any candidate. The control
has a fixed 600-second no-output window; after a successful control, each
candidate uses
`min(600, max(420, 2 * control_longest_output_gap_upper_bound))` seconds. The
measured gap upper bound includes the 30-second sampling resolution. The floor
is the suite's longest declared silent subprocess timeout, 300 seconds
(`cmru/tests/test_release_end_to_end_real_git.py:212`), plus a 120-second
margin. A control gap bound above 480 seconds leaves no such margin under the
cap: the run is INCONCLUSIVE (exit 2), judges nothing and leaves an existing
evidence file untouched. Full memory PSI
pressure (`full avg10 > 5`) pauses the silence clock under the Run-Gate RG-320
pattern; credit is capped by the lesser of 1800 seconds or the remaining
allowance under the 780-second effective silence bound. Polling and process
cleanup add at most 40 seconds, below the R2 lane's 900-second
`stall_timeout`. A child that keeps printing is unbounded by elapsed time. A
failed candidate stops after its first failing test (`--maxfail=1`). Mutation outcomes are in
`.assay/mutation-cmru.json` for a whole-campaign run; an r2 shard writes its own
`.assay/mutation-cmru-shardKofN.json` and `.assay/progress-mutation-cmru-shardKofN.jsonl`
(the append-only progress stream reports progress, not resumable results). Resume reuses killed outcomes only
when the tests, copied fixture closure, Assay source and silence policy exactly
match the campaign. A reused kill keeps the silence window of the run that judged
it (it must be one the policy derives); every other recorded outcome must carry
the file's own candidate bounds. A control ended for silence writes
`status: inconclusive`, `baseline_exit_code: 124`, and
`baseline_termination: no-output`, with no candidate judgment; the tool exits
2 and Run-Gate reports `ERROR`. A candidate ended for silence has its own
`outcome: timeout` bucket and makes its shard and any merge fail; it is never
counted as killed or survived.
Any test or fixture change also requires a new campaign. Resume also requires a
clean Assay source tree and unchanged code under every package root declared by
Assay's `pyproject.toml` (including `analysis/src/` when present). Passing
full-suite runs still execute every test. CMRU compares package history in
Assay's own Git worktree, so `--repo-root` and `--assay-source` may name
different linked worktrees safely. Malformed package metadata, unsupported
external data-file mappings, and ignored files under package roots refuse
closed; only generated bytecode caches and editable-install metadata are
ignored. Every Assay
invocation resumes and writes `.assay/progress-cmru.jsonl`; its verdict is
`.assay/verdict-cmru.json`.

If the Assay lane fails, CMRU prints failing test names from fresh Assay
verdict tails. It does not read a separate `junit-coverage.xml` report.

**Run the T1 R0/R1 check.** The `r0-r1` sequence runs the release-start
preconditions first, then the R0/R1 Assay lane with the same whole-target
inventory and 100% line-and-branch floor as the main lane:

```sh
cd cmru
run-gate r0-r1
```

**Run the T3 R2 campaign.** Use the persistent per-commit checkout managed by
the T3 controller. It verifies the bundled CMRU release tags against origin,
then selects the newest tag with an R2 PASS, or `cmru-v6.1.0` when there is no
R2 PASS row. Pass that base explicitly:

```sh
cd cmru
run-gate --base cmru-v6.1.0 r2
```

The lane builds token-free baseline facts from local tags and verifies the
selected base is reachable from HEAD. Resume by rerunning the same command with
the same base; its progress and evidence are in
`.assay/progress-mutation-cmru.jsonl` and `.assay/mutation-cmru.json` without
`--shard`, or in `.assay/progress-mutation-cmru-shardKofN.jsonl` and
`.assay/mutation-cmru-shardKofN.json` for `--shard K/N`.
When T3 invokes the lane through `remote-gate`, Run-Gate receives the base's
full commit ID; the lane accepts it only if a bundled published tag points to
that exact commit.
Run it at any commit, including a merge HEAD: both R2 tools pass
`delegated=True` to Assay's `git.resolve_base`. The baseline checker includes
the result of `git.base_resolution_mode` in its refusal detail when the
effective base differs; it does not report the mode on a passing path. The
mutation campaign does not call that helper or report the mode. This is a
call-site keyword, not a lane setting. The delegated resolution gives
`merge-base(selected tag, HEAD)` — the tag itself, since the tag is proven to
be in HEAD's ancestry — so a merge is judged against the selected release tag
like any other HEAD. The lane refuses if the effective base is not the selected
base tag.
Local tags alone do not prove publication, so do not run this outside the T3
controller-managed checkout while [KI-151](../KNOWN_ISSUES_TODO_BACKLOG.md#ki-151---the-t3-r2-lane-treats-bundled-local-cmru-tags-as-published)
remains open. The existing aggregate `gate` retains its own R2 lane until the
controller rehearsal confirms bundled tags and budget-exit resume behavior.

**Starting the `mutation` lane outside a release.** The lane has
`required_env = ["CMRU_ASSAY_BASELINE_FACTS"]` and refuses without it
("host-prepared origin facts are missing"); only the registered `gate` lane
prepares it, from an authenticated `git ls-remote`. For a standalone R2
campaign on a host without publisher credentials (measured 2026-11-05: the
host-compute session could not start it), do exactly this in the checkout to be
judged, which must be clean, at the intended commit, with the origin tags
fetched (`git fetch origin 'refs/tags/cmru-v*:refs/tags/cmru-v*'`):

1. Select the latest published `cmru-v*` tag in HEAD's ancestry for this
   aggregate-lane compatibility path:
   `BASE=$(git tag --list 'cmru-v*' --merged HEAD --sort=-v:refname | head -1)`.
2. `export CMRU_ASSAY_BASELINE_FACTS="$(python3 -I cmru/tools/local_baseline_facts.py --base "$BASE")"`
   builds the identical fact document from local tags (no origin access).
3. `run-gate --worktree <checkout> mutation` (`--resume` is built in; rerun the
   same command to continue). Verdict: `cmru/.assay/mutation-cmru.json`.

The helper is for out-of-release campaigns only; a release always uses the
authenticated query, and trusts origin, not local tags.
Each mutant command starts in its own process group while CMRU acts as a Linux
child subreaper. On timeout or normal exit, CMRU removes and reaps descendants
before resource counters are sampled or another mutant starts, including
helpers that call `setsid()` or double-fork. A normal leader exit with leftover
descendants is recorded as `crashed`; the campaign continues after cleanup,
but this attempt cannot count as killed or survived. A candidate ended by
output silence has `outcome: timeout` in its own bucket and fails its shard and
any merge. A control ended by silence writes inconclusive evidence, exits 2,
and maps to Run-Gate `ERROR`, with no candidate judgment. Cgroup resource
events remain separate from kills. The evidence file uses schema 8 and records
`candidate_isolation = "process-tree/1"`, per-run process-tree proof, the
silence policy, control output-gap measurement, and candidate idle bounds; it
also preserves configured resource-limit changes as advisories alongside
cgroup event evidence. Resume reuses a kill only when that proof, campaign
identity, silence policy and bounds, and clean resource counters are present.
Older evidence schemas are refused.
The record names `assay_distribution_version` as package metadata and
`assay_source_commit` as the exact source identity. CMRU checks Assay source
cleanliness with a sanitized Git process before import, binds the import to a
declared package root, and repeats cleanliness and both HEAD checks after the
baseline control. Package roots may be sibling directories inside Assay's Git
worktree, including a named `package-dir` mapping; roots outside that worktree
and symlinked components are refused. The editable-install preflight checks
these roots before pip runs. Ignored untracked source or test files and Git
index entries marked assume-unchanged or skip-worktree refuse the campaign.
Known generated bytecode, pytest and Hypothesis caches, coverage outputs, and
editable-install metadata are allowed. Unsupported layouts such as `py-modules` and unsupported external
data-file mappings refuse closed; configured package roots cannot contain
symlink components or entries.
Before installing Assay editable, the mutation lane runs
`tools/check_assay_source.py`. It rejects uncommitted or ignored files anywhere
in the Assay checkout that could affect package building; only declared
runtime state, bytecode/pytest/Hypothesis caches, and coverage outputs are
excluded. The mutation lane then
copies tracked CMRU inputs once into a private frozen template. The known-good
control and each mutant run in a fresh copy of that same template, so later
edits to the live checkout cannot silently change the tests or shared-library
fixtures during a long campaign. Run-Gate state, Assay state, and coverage
outputs are excluded from the frozen inputs. Candidate Python bytecode uses a
private cache directory, isolated from cached bytecode in the checkout.
The disposable controls include the Topos and nyxloom CMRU manifests consumed
by CMRU's estate-adoption test, so the full suite remains runnable in each
baseline and mutant copy.
`gate` relies on Assay's whole-target R1 judgment for total coverage. It starts
with the KI-26 installed-wheel acceptance lane, which builds the wheel,
installs it into a fresh isolated venv, and invokes `cmru installer render` outside the
source checkout. (The former real-enrollment lane moved to ciu with `get.py
enroll`; see "Installer extensions" below.)
When the mutation baseline control fails, its Assay verdict tail and lane log
identify the failure before any campaign evidence is accepted.

Release worktrees never contain a credential file: the launcher hands the resolved
token to its transaction child over a private pipe (see the
[credential handoff](DESIGN-GUIDE.md#keeping-release-credentials-out-of-gate-containers)).
The aggregate release gate requires a linked worktree with no tracked changes.
It creates an attached sidecar worktree at that exact commit and runs each
registered lane from the sidecar, so the caller's checkout is never mounted.
Ignored files, nested virtual environments, and secrets created in the caller
after snapshot creation stay outside the tester view. A live host-only canary
proves this from inside the `installed-wheel-live` tester lane (a fresh manifest
bound to that very snapshot; a stale `running` manifest left by a killed gate does
not count). The gate judges only code bound to the claimed commit: it refuses an
untracked or ignored helper, a symlink, or a tracked helper edited since HEAD
under the directories it imports from, before any lane starts. Run `git status`
and commit your change first; a refusal names the files. It watches the protected
Git refs it owns, and its `ref-probe` lane proves that detector from inside the
real container. New refs and fast-forward moves of `main` are allowed; moving or
deleting an existing release tag, or rewriting `main` non-fast-forward, fails the
gate. Unrelated existing branch refs are not checked because the common Git
directory remains writable.

CMRU refuses a tracked `cmru.secret.toml` and any configured Git filter before
creating the snapshot. It validates lane output, retains only Run-Gate state
and named evidence, restores the exact commit between lanes, and copies only
that evidence back to the caller. The sidecar stays attached for resume and is
removed with its release candidate. The host uses CMRU's scoped Git auth to
prepare origin facts for mutation; those facts contain tag names and commit
IDs, not credentials. Nested runner calls have publisher-token and
extra-mount variables removed. See the
[gate credential design](DESIGN-GUIDE.md#keeping-release-credentials-out-of-gate-containers).
Run-Gate's Assay closeout files are retained beside the verdict when produced:
`.assay/campaign-cmru.exit`, `.assay/campaign-cmru.json`,
`.assay/campaign-cmru.txt` and `.assay/campaign-cmru.err`. No other Assay lane's
closeout basename is retained.
The JSON and text files are the analysis reports; the exit file records both
analysis statuses, and the error file records diagnostics or a skipped
closeout.
Running an individual tester component lane bypasses this boundary and should
use a secret-free checkout. `run-gate installed-wheel` stays runnable that
way; `installed-wheel-live` is the aggregate gate's own variant and refuses unless
it runs inside that gate's fresh snapshot manifest. During each lane CMRU also
refuses changes to existing release tags or a non-fast-forward change to `main`;
new refs and unrelated branch refs are not checked because Run-Gate keeps the
common Git directory writable.

### Running the release gate from a host whose `python3` is not the estate environment

`run-gate gate` and `run-gate release-gate` start a host-side controller
(`python3 -I -B cmru/tools/run_release_gate.py`) that needs CMRU's declared dependencies
(`cli-extended`). What you do:

1. Install the released `cmru` wheel and its dependencies into the estate Python
   environment, offline, as the CMRU README's Install section describes (for example
   `pip install --no-index --find-links <wheelhouse> cmru`), and put that environment's
   `bin` directory on `PATH` so `command -v cmru` finds it. Do not install into the system
   interpreter just to satisfy the gate, and do not copy `cli_extended` into a checkout.
2. Run the registered lane as usual from the project directory:

   ```sh
   cd cmru
   run-gate release-gate
   ```

3. If the host's `python3` is not that environment, the controller says so and continues. It
   switches when it cannot import a declared dependency **or** imports one whose installed
   version does not satisfy the declared requirement (for example `has cli-extended 0.2.0
   installed, which does not satisfy cli-extended>=0.8.0`):
   `cmru-release-gate: /usr/local/bin/python3 cannot import cli_extended; running the
   controller under the installed CMRU environment's interpreter <venv>/bin/python
   (named by the installed cmru launcher <venv>/bin/cmru)`. Nothing else changes; the lanes
   are still `tester-unified` containers started through `run-gate`.

   When the gate is started by `cmru release` (its `run-tests` step), you do nothing:
   CMRU reports its own interpreter to the step (`CMRU_INTERNAL_PYTHON`, shown as
   `provided by the CMRU release runtime`), because the `cmru` first on `PATH` inside a
   release is CMRU's temporary shell wrapper, which names no environment. Never export that
   variable yourself; it is honoured only inside the release workflow and ignored in a shell.

It stops (exit 1, before any lane, with `cmru-release-gate:` and the same remedy) when there
is no `cmru` on `PATH`, when it is not a Python console script (for example a shell wrapper
in a manual run), when that
environment lacks a declared dependency or carries one below the declared floor (reinstall
the wheel with its dependencies; the message names the installed version), or when
the declaration in `pyproject.toml` cannot be read. Check which environment would be used
with `head -1 "$(command -v cmru)"`. See the
[design note](DESIGN-GUIDE.md#the-bare-host-gate-controller-runs-in-the-installed-cmru-environment-ki-81)
for why it works this way.

### Retained gate snapshots

Every gated commit leaves one attached `cmru-gate-*` worktree and branch beside its
source checkout, so a failed or interrupted gate can resume. Inspect and clean them
with the supported verb, never with `git worktree remove`:

```bash
cmru gate-snapshots                        # list: removable / retained / stale-record, with the reason
cmru gate-snapshots --remove --dry-run     # preview exactly what would be removed
cmru gate-snapshots --remove               # remove the snapshots whose source moved on; drop stale records
cmru gate-snapshots --remove --include-current   # also the resumable one for the current HEAD
```

A `stale-record` is a record whose snapshot directory is gone AND whose worktree Git no longer registers (nor lists its branch anywhere, so a path only invisible from this mount namespace is never called stale); `--remove` drops just the record, its derived Assay state and a leftover branch that still points at the recorded commit. Two lookalike states stay `retained`, each with its own reason: the directory is gone but Git still registers it (`git worktree prune` after confirming), and the directory exists but Git does not register it (inspect it).

It keeps a snapshot whose gate is still running, whose lease holder lives in another
PID namespace and cannot be proven dead from where you are (run the verb where the gate
ran), or whose source checkout merely cannot be seen from this namespace while Git still
registers it. Repeating it is safe; each removal is re-judged from fresh facts.

### Release bodies and curated notes

The GitHub Release body for a tagged release is the generated install block followed by
your changelog's exact section for that version. What you do:

1. Keep `[project.release] changelog` at its default (`CHANGES.md`) or point it at a
   project-relative file; `changelog = false` opts out and publishes the generated body
   alone.
2. Put the curated notes (Added, Fixed, Migration, ...) in the version's own section,
   which CMRU creates as `## [X.Y.Z] - YYYY-MM-DD` with a `<!-- cmru: generated -->`
   marker and a `<!-- cmru: source-end=<40-hex> -->` cursor:

   ```text
   ## [2.0.0] - 2026-10-13
   <!-- cmru: generated -->
   <!-- cmru: source-end=0123456789abcdef0123456789abcdef01234567 -->

   ### Added
   - Your note, in your words.

   ### Migration
   1. Replace `old` with `new`.
   ```

3. Check it before you release: `cmru release <name> --dry-run` prints the complete body
   between `----- begin release body -----` and `----- end release body -----`; for a wheel
   or tarball the artifact file name and SHA256 are the only placeholders (an image-only
   release has none, see below). The real publisher builds the body with the same function.

You do not hand-create the history scaffold for a project's first release. CMRU creates
the canonical `## [Unreleased]` heading, `<!-- cmru: release history -->` marker, and
first generated section. The minimal author-owned shape is:

```markdown
## [Unreleased]

### Migration
- Move pending reader-facing guidance here.

<!-- cmru: release history -->
```

Write notes only under that exact `## [Unreleased]` heading and above the marker. Never
put notes under a dated generated section, never add a `## [X.Y.Z] - UNRELEASED` draft,
and never hand-edit a dated section without following the cursor rule below. Duplicate
or noncanonical `[Unreleased]` headings and duplicate markers refuse.

New generated history omits commits with more than one parent, regardless of subject;
a one-parent commit titled `Merge ...` remains included. CMRU does not mass-rewrite older
sections. If `cmru release` refuses because the planned tag already exists, advance the
project's own release coordinate (the files that derive its version); do not try to repair
`CHANGES.md` and do not retag a released version.

A missing, undated, duplicated, empty or wrong-version section refuses before the gate,
tag or upload with a message naming the file and the sections it did find. Do not edit a
generated section by hand without moving its cursor: if project commits land after
`source-end`, CMRU must regenerate the section and refuses (exit 4, listing the lines
it would drop) rather than lose your notes. Set `source-end` to the full SHA of the final
commit that changed the project (excluding the changelog) in the same commit as the edit,
and a current section is kept byte-identical. If the section's version is already
tagged, its comparison starts at the preceding release tag and a refusal never tells
you to advance `source-end`; remove the hand-written line or advance the release
coordinate instead. The publish step must run through
`cmru release` / `cmru publish`, which pass the protected `CMRU_RELEASE_NOTES_SOURCE`
declaration; a handler started by hand without it refuses and prints the two values it
accepts (`changelog:<project-relative path>` or `none`).

**Pending notes and migration guidance: write them under `## [Unreleased]` (KI-78).**
Whatever is under `## [Unreleased]` in the project's configured changelog (`CHANGES.md` by
default; any `release.changelog` path works) is folded into the generated dated version
section in every tagged release candidate before the gate and tag:

```markdown
## [Unreleased]

### Migration
1. Run `tool migrate --yes` before upgrading; it rewrites `tool.toml`.
```

`cmru release <name> --dry-run` previews the body with those notes inside the dated section
when a CMRU GitHub Release-body handler will publish it. For `--no-build`, and for an image
push without `oci-image-release`, it previews the tagged changelog section instead; no
GitHub Release body is published. In every case the release candidate commits the folded section before the gate,
and its tag carries those notes. The candidate reaches `main` only after a successful publish
and promotion. A failed gate, build, publish or promotion leaves the source branch's
notes under `[Unreleased]`. This removes the need to park notes outside the changelog
(KI-58). HTML comments under `[Unreleased]` stay there and are not published; to show a
marker such as `<!-- cmru: generated -->` in a note, quote it in backticks or a code fence,
and it moves with the note verbatim. An unclosed `<!--` inside `[Unreleased]` refuses the release
before any change, because the text after it would otherwise vanish from both the changelog and
the release body. CMRU also reads direct `cmru publish --from-checkout` release notes from the
matching local release tag, never from later mutable changelog edits.

**Carrying forward notes that were parked outside a changelog (KI-58).** Notes that were
already removed from `## [Unreleased]` can either be put back under `[Unreleased]` (above)
or, to review them as part of the history, moved into the pending version's section in ONE
commit on `main` before releasing:
author `## [X.Y.Z] - <date>` with the generated marker, `source-end` set as above, and the
parked entries under their `### Added/Changed/Fixed/Documentation` groups; leave
`[Unreleased]` empty. Pin the version with `--set-version X.Y.Z` if the planner could
choose another. Then run `cmru release <name> --dry-run` from the pushed `main` and check
that the body ends with exactly those entries and that nothing refuses. A project whose
publish step is an image push without `oci-image-release` has no GitHub Release body; its
notes are still present in the tagged changelog.

#### Image-only releases: publish the body with `oci-image-release`

A project whose immutable artifact is an OCI image that its own build step pushes (nothing
is uploaded to GitHub) gets a GitHub Release body when its `push` step runs
`oci-image-release` AFTER the image push. Paste the command into the step that already
pushes the image:

```toml
schema_version = 1

# Excerpt of the project's cmru.toml; the rest is as in the example at the top of this guide.
[steps.push]
quiet = true
commands = [
  { label = "push image", argv = ["cmru", "handler", "oci-image-push", "--cwd", ".", "--bake-file", "docker-bake.hcl", "--bake-target", "release"], cwd = "." },
  { label = "release notes", argv = ["cmru", "handler", "oci-image-release", "--prefix", "example-image", "--image", "ghcr.io/your-owner/example-image", "--cwd", "."], cwd = "." },
]
```

What it does and requires:

- It must be the **last command** of the `push` step, after the command that pushes the
  image, because it publishes externally visible metadata. Pass `--cwd .` with `cwd = "."`
  as above: `--cwd` is resolved from the command's own `cwd` and must land on the project
  root (the directory of the project's `cmru.toml`, which holds the changelog). Use only
  relative paths; an absolute one would bake one candidate's location into a file every
  candidate shares and is refused.
- **Checked before anything happens.** For every selected project, CMRU validates the
  command before any `prepare` step (including the `external:`-version `prepare` that a dry
  run executes), gate, tag or image push, and `cmru release --dry-run` runs the same check
  and refuses identically (the changelog is left untouched). It refuses: a missing, duplicate, empty or unknown option (the only
  options are `--prefix`, `--image` and `--cwd`, each exactly once, `--flag value` or
  `--flag=value`); a `--prefix` other than the project's release prefix without `-v`; an
  `--image` with a tag or digest or not shaped `<registry>/<repository>` with an **explicit
  registry** (first component contains a `.` or `:port`, or is `localhost`: `ghcr.io/you/app`,
  `myhost:5000/app`, `localhost/app`; `registry/team` is refused because Docker would pull it
  from Docker Hub, so write `docker.io/team/app` for Docker Hub); a `--cwd` that is
  not the project root; any command after it in the push step (for example an image push
  listed after it); a project with `release.git_tag = false`; a push step that sets
  `bake_set_prefix`/`bake_set_vars` or `no_cache_env`, which make the runner append
  arguments to every command in the step; and another CMRU release-body handler in the same
  step.
- The image tag is the release version, taken from the protected `CMRU_RELEASE_TAG`
  (`example-image-v1.4.0` becomes `ghcr.io/your-owner/example-image:1.4.0`). Run it only
  through `cmru release`, which supplies `CMRU_RELEASE_TAG`, `CMRU_RELEASE_COMMIT` and
  `CMRU_RELEASE_NOTES_SOURCE`; started by hand it refuses and names the missing value. Do
  not export them.
- The body opens with the exact coordinate and its pull command, then carries the tagged
  changelog section (the same notes the tag holds):

  ```text
  **Image:** `ghcr.io/your-owner/example-image:1.4.0`

  Pull: `docker pull ghcr.io/your-owner/example-image:1.4.0`

  ## [1.4.0] - 2026-10-15
  ...
  ```

  There is no artifact name or SHA256. `cmru release <name> --dry-run` prints this very
  body, complete and without placeholders.
- It writes release metadata only. It does not build or push the image (the step before it
  does), it never uploads, deletes or replaces an asset (sole exception: the rigor record
  `<prefix>-v<V>-rigor.json` and its `.sha256` when a record step ran, see "Rigor record step"), and a retry simply rewrites the
  body of the same release. It requires the release tag to be on the remote at exactly the
  candidate commit (`cmru release` pushes it first) and refuses, before changing anything,
  if the tag is absent or points elsewhere or if an existing release targets another commit.
  For an existing release it re-fetches the release and re-checks its ID, tag, commit target
  and the remote tag target immediately before it edits the body, and sends nothing if any of
  them changed.
- **What it cannot prevent.** GitHub cannot make the tag check atomic with creating or
  editing a release, so a tag or release change that happens in that instant is detected only
  by the read-back after the write. After every create or update the release is read back and
  must carry the same ID and tag and **exactly the intended body**, and the tag must still be
  at the release commit (and any full-SHA `target_commitish` must be that commit); the handler
  succeeds only then. If the read-back differs (a replaced release, an overwritten body, a moved
  tag or target), is missing or malformed, or cannot be reached, the error says the release
  **was written**, that nothing was rolled back, and to inspect the release and the tag before
  retrying; the release may exist with the new, or someone else's, body. A create reads its release
  by ID with a finite number of retries for "not yet visible". **An HTTP error, a transport
  failure, or a malformed success response after the POST/PATCH was sent is treated as possibly
  applied:** the handler never resends, reads the release back, returns success only if the exact
  ID, tag, body and target are verified, and otherwise reports `has an UNKNOWN outcome ... MAY OR MAY
  NOT have been written and nothing was rolled back`. Inspect the release and the tag (for example
  `gh release view <tag>` and `git ls-remote origin refs/tags/<tag>`) before any retry. The validation above stops bad configuration from
  reaching a release; it does not make publication atomic, and it does not undo an image
  that was already pushed if a later step fails.
- The push step may hold only one body handler. Combining `oci-image-release` with
  `wheel-publish`, `tarball-publish` or a second `oci-image-release` is refused before the
  release starts, because the later handler would overwrite the earlier body.
- `--no-build` still publishes nothing (no image, no body); its dry run previews the changelog
  section. A push step that only pushes the image keeps the notes in the tagged changelog and
  has no GitHub Release body.

#### Retry a tagged OCI release body

If an image push succeeded but the configured `oci-image-release` command failed, retry only
the GitHub Release metadata from a clean checkout at the exact release tag:

```sh
cmru publish example-image --from-checkout \
  --release-tag example-image-v1.4.0 \
  --secret-file /absolute/path/to/main/cmru.secret.toml
```

`--secret-file` names the ignored root `cmru.secret.toml`, which normally lives only in the main
checkout, not in a linked or retained worktree. A relative path is resolved from the directory you
invoke `cmru` in, so `./cmru.secret.toml` from a retained worktree names a file that does not exist
there and CMRU refuses it. Pass the main checkout's absolute path, or omit the option when
`GITHUB_PUSH_PAT`/`GITHUB_TOKEN` is set for the invocation or the current checkout has its own root
secret.

CMRU verifies that the explicit local tag peels to `HEAD` and that origin has the same tag at
the same commit, then runs only the project's validated final `oci-image-release` command.
It does not rebuild or push the OCI image. Use this dry run to inspect the tagged handler
command and local identity; it does not query origin:

```sh
cmru publish example-image --from-checkout \
  --release-tag example-image-v1.4.0 \
  --secret-file /absolute/path/to/main/cmru.secret.toml --dry-run
```

The retry reads
the changelog from the tagged commit, so later working-tree text is not published. See the
[design rationale](DESIGN-GUIDE.md#retrying-a-tagged-oci-release-body-runs-only-the-metadata-handler).

Why it works this way: see the
[design note](DESIGN-GUIDE.md#image-only-releases-get-a-body-through-oci-image-release-ki-78).

---

## 3. The release flow, and what an isolated transaction is

```
cmru status                       # what would release, and at what version bump
cmru release <name>     # one source-first transaction from the checked-out commit
cmru release <name> --from-origin-main  # explicit fetched-origin snapshot instead
cmru release                      # changed projects, one transaction per Git family (S-CLI.5a)
```

### Scoping Conventional Commits in a multi-project release

When `version.strategy = "conventional"`, a recognized project scope localizes that commit's
feature or breaking bump. For example, `feat(assay)!: change verdict format` requests an Assay
major bump if the commit also changes Run-Gate. Use a configured project name or alias as the
scope. An unscoped breaking subject keeps its existing effect on all changed projects. An
unknown scope also keeps the historical path-based effect, so a typo cannot hide a breaking
change. `cmru status`, release tags, generated changelog headings, and release notes all use the
same configured project-scope registry. Check the plan with `cmru status`; use
`cmru release <project> --set-version <version>`
when the release requires an explicit version. See the [scope-bump design](DESIGN-GUIDE.md#known-project-scopes-localize-version-bumps).

An actual release requires the `cmru` command to come from a non-editable CMRU
wheel. Install the exact wheel built from the committed release-controller
source, then invoke the ordinary release verb:

```sh
python -m pip install --force-reinstall /path/to/cmru-<version>-py3-none-any.whl
cmru --version
cmru release <project>
```

`cmru release --dry-run` remains available from a source checkout. A real
release refuses editable or source-tree execution and records the controller
version, wheel digest, and installed-file digest in `cmru.release.log` and the
transaction log. The [release-transaction guide](RELEASE-TRANSACTIONS.md#bootstrap-when-the-release-engine-changes-in-the-same-wave)
shows how to build that bootstrap wheel when the release engine itself changed.

Declare where the credential comes from in the committed `[github]` table (mandatory, KI-94):

```toml
schema_version = 1

[github]
owner = "acme"
repo = "estate"
owner_type = "user"
token_source = "gh"      # or "cmru"
```

`"gh"` takes the token of the user's `gh auth login` (`gh auth token --hostname github.com`):
no secret file and no `--secret-file` in any worktree. For GHCR work run
`gh auth refresh -h github.com -s read:packages,write:packages,delete:packages` once (`delete:packages` is for `cmru cleanup`). `"cmru"` keeps today's
behaviour: for an HTTPS GitHub `origin`, keep the repository credential in the ignored
CMRU-root secret file (or `GITHUB_PUSH_PAT`/`GITHUB_TOKEN`):

```toml
# <cmru-root>/cmru.secret.toml
schema_version = 1

[github]
token = "replace-with-your-GitHub-token"
```

Do not put `GITHUB_PUSH_PAT`, `GITHUB_TOKEN`, or `CMRU_GIT_AUTH_TOKEN` in project,
orchestration, or step `[env]` tables. CMRU reserves these names so declared values cannot
replace the credential selected for publication and Git transport. Set a token in the invoking
environment or in the ignored secret file above.

When a release starts from a linked worktree that has no root secret, CMRU may report the
corresponding `cmru.secret.toml` path in one unambiguous `main` worktree. It checks the path
exists but never reads that other file automatically. To opt in, repeat the same release with
`--secret-file /absolute/path/to/main/cmru.secret.toml`; the environment token still wins, and
the parent passes the resolved credential to the transaction child through its private pipe.
When path inference is unavailable or ambiguous, supply `--secret-file PATH` yourself or set
`GITHUB_PUSH_PAT`/`GITHUB_TOKEN` for that invocation.
If a feature-source dry run cannot inspect or fetch the private origin branch, the same
main-worktree secret advice is included when CMRU can identify the file.

When `origin` matches the configured `[github] owner/repo`, CMRU uses the resolved repository
token (this root value unless an invocation environment variable overrides it) for its own Git
fetches and pushes. Publisher API calls use the resolved project token, which falls back to this
root token unless that project has an override. CMRU does not put the token in the URL,
arguments, or persistent Git config. Project-local publisher overrides are not passed to CMRU's
Git operations. For credential-bearing Git calls, CMRU disables local Git hooks because they
inherit the token-bearing process environment; the registered release gates remain the release
checks. Local hook-capable operations such as commit, revert, and rebase still run configured
hooks, with `GITHUB_PUSH_PAT`, `GITHUB_TOKEN`, and `CMRU_GIT_AUTH_TOKEN` removed from the Git
child environment. SSH and other-host remotes keep their configured Git authentication. If no
repository token resolves, Git's configured helpers and SSH authentication remain in effect.
The local ancestry probes used by `cmru abandon` also remove publisher token variables from
the Git child environment. Secret files
written before `schema_version` was introduced remain readable. See the [transport
rationale](DESIGN-GUIDE.md#git-transport-authentication).

CMRU resolves the selected project's release config from the transaction's
isolated source snapshot. A central orchestration file inside that snapshot
already points to snapshot paths; an external central file maps its registered
project paths from the source Git root. If an in-repository orchestration change
moved a project config since your caller checkout, CMRU reads its policy from the
path recorded in the snapshot; the project secret overlay is read from your caller
checkout on the host and handed to the child, never copied into the snapshot.
Project config symlinks may point within the Git family; the resolved target
must keep the `cmru.toml` filename accepted by the config loader. CMRU preserves
the selected repository link path when it checks the snapshot and when it
starts the transaction child, so a caller checkout still pointing at an older
symlink target cannot override the committed target. A selected `--config` link
may use another basename when its tracked target is named `cmru.toml` or
`cmru.orchestration.toml`; the target name determines the config kind.

`cmru release` never publishes from your working tree (`S-CLI.5`). By default it releases the
exact checked-out commit and creates a temporary worktree there, named (`S-CLI.5b`, KI-16,
ciu-aligned). `--from-origin-main` explicitly fetches and releases `origin/main` instead. Local
`main` divergence is reported but never refuses the release (KI-238): commits ahead are normal
HEAD release input and the release branch carries them, while being behind warns that the
post-release merge may conflict:

```
.worktrees/cmru-release-<YYYYMMDD_HHMMSS>-<scope>-<workspace-id>
       e.g. .worktrees/cmru-release-20260819_143022-assay-abc123
```

An unscoped many-project run uses the same command and recovery path:

```bash
cmru release
cmru release --resume .worktrees/cmru-release-20261215_081234-40-projects-1a2b3c4d5e6f-abc123
```

The second line illustrates the bounded `<N>-projects-<short-hash>` name printed for a retained
candidate; use the actual path from the failed run. Resume and cleanup read the full project
selection from the transaction scope record, so the directory name need not list every project.

Uncommitted changes under a selected project's path refuse a real HEAD release: the tag must name
a committed source state. `--allow-uncommitted` is meaningful only with explicit
`--from-origin-main`, where it knowingly omits those edits from the fetched snapshot. It is
refused with the default HEAD source, feature-source release, and resume.

Before selecting changed projects, CMRU must successfully read their Git history. If a tag,
pathspec, or repository state makes `git log` fail, the release plan stops with Git's diagnostic
instead of treating the project as unchanged.

Flat, chronologically sortable, and **the branch name is byte-for-byte the directory name** —
the same 1:1 scheme ciu uses. A successful release removes the worktree; a **failure retains
it** for diagnosis and prints its exact path. The origin release branch is retained after both
success and failure because it carries the tagged commit. CMRU
records the allocator's canonical identity input so the visible six-character token and the
structured workspace context remain the same fact across resume and cleanup.
The default HEAD and explicit origin-main modes publish from the exact gated candidate SHA and
only then promote it to `origin/main`; if a
concurrent update rejects that final promotion, CMRU merges `origin/main` into the candidate when
the project's own paths are untouched (bounded retries), otherwise it stops. It never rebases the
candidate or creates a source revert. A build failure after the tag push rolls the tag back (the
candidate stays resumable); once publishing began the tag is kept. Inspect the retained candidate and resolve the external publication explicitly
before abandoning it. List and clean retained ones:

If publication succeeded but promotion did not, the run exits non-zero with the published
artifacts, release branch, tagged SHA, and worktree preserved; `origin/main` and local `main`
remain unchanged. Merge the release branch into `main` with a fast-forward or `--no-ff` merge
that preserves the tagged SHA, then run `cmru abandon <release-branch>`.

```
cmru worktrees                                   # every retained failed build/release worktree
cmru abandon <ABSOLUTE-PATH> --yes
cmru abandon --dry-run                           # show all retained release candidates, no writes
cmru abandon cmru-release-20260924_120000-example-a1b2c3 --dry-run
cmru abandon cmru-release-20260924_120000-example-a1b2c3 --yes
cmru abandon cmru-release-20260924_120000-example-a1b2c3 \
  --config /path/to/cmru.orchestration.toml
```

### Release from a pushed feature worktree

The `--from-worktree` flow (KI-82) has shipped since cmru 6.2.0; an older installed CMRU
does not list it in `cmru release --help`. It supports one Git family per release and requires a
clean worktree on a named non-main branch. CMRU fetches that exact `origin/<branch>` and refuses
unless its tip equals local `HEAD`; commit and push all intended work to the same-named remote
branch first. The release can be ahead of or diverged from both local and remote `main`. A
detached `HEAD`, `main` itself, `--allow-uncommitted` and `--ahead-check-ref` (or its old `--ref`
spelling) are refused in this mode: the source is exactly the clean checked-out commit, and
local `main` is never compared or moved.

```sh
# From the clean feature/foo worktree, after pushing its current commit:
git push origin HEAD:refs/heads/feature/foo
cmru release ciu --from-worktree \
  --secret-file /absolute/path/to/main/cmru.secret.toml
```

Omit `--secret-file` when credentials are available in the environment, the selected worktree's
secret, or SSH/Git configuration. If CMRU reports an inferred main-tree secret path, pass that
exact path explicitly only when you intend to use it. CMRU does not push the source
`feature/foo` branch. It creates a separate generated branch, such as
`cmru-release-<timestamp>-ciu-<workspace-id>`, and pushes that exact name to origin as its
durable candidate. CMRU creates that branch only when the origin name is unused. During resume,
if the candidate ref has moved or is no longer an ancestor of the local candidate, CMRU refuses
the update and retains the transaction; inspect and reconcile the branch without a force push.

To retry a retained pre-tag feature-source candidate, run the `resume:` command CMRU printed,
from the same Git family:

```sh
cmru release --resume /path/to/repo/.worktrees/<candidate-worktree>
```

CMRU reads the feature-source identity recorded with the candidate and re-applies
`--from-worktree` itself, so a resumed candidate is never promoted to `main`. A feature-source
resume refuses `--allow-uncommitted` and `--ahead-check-ref`; `--from-worktree --resume` naming a
non-feature candidate is refused; and a candidate that has already published every
selected project is refused, because the next step is merging its PR and running `cmru abandon`.

After successful publication, CMRU retains the local candidate worktree and both candidate
refs. Open a PR from the generated candidate branch to `main`, then merge it with a fast-forward
or merge commit so the tagged commit remains in `main`'s ancestry. The release may be public
while that PR is open or blocked; squash and rebase do not preserve the released commit ID.
After the merge, run `cmru abandon <candidate-branch> --dry-run` from a checkout with the
credentials needed for origin access (normally the main checkout, where the root secret lives),
then pass `--yes` to retire the local transaction and any remaining candidate ref. `abandon` has no `--secret-file`
(only `release` and `publish` accept it);
for retirement from another worktree, use the main checkout or set the Git credential environment
for that invocation. Retirement preserves release tags and public assets. If the host already
deleted the PR head after merge, the same command can retire the local transaction: CMRU verifies
that the exact final candidate commit is an ancestor of fetched `origin/main` and rechecks that
fact after confirmation. An absent branch without that ancestry proof is withheld. An unmerged
published candidate is deliberately withheld from abandonment.
See the [design rationale](DESIGN-GUIDE.md#release-from-an-origin-backed-feature-worktree-ki-82)
for why publication before PR merge is accepted and why squash/rebase integration is unsupported.

### Drain release evidence from a rel worktree

An outer release worktree is removable. `cmru release --drain-root PATH` moves successful-release
logs, declared artifacts, and declared gate evidence directly to a durable directory while
preserving CMRU's immutable IDs and `release.json` / `evidence.json` manifests. Create the root
once outside every checkout, then use its resolved physical path:

```sh
drain_root=/srv/release-evidence/vbpub
mkdir -p -- "$drain_root"

# Run from the removable release worktree.
cmru release ciu \
  --drain-root "$drain_root" \
  --secret-file /absolute/path/to/main/cmru.secret.toml
```

The destination layout is
`$drain_root/<project>/logs/cmru-release/<immutable-id>/`,
`$drain_root/<project>/artifacts/<immutable-id>/`, and
`$drain_root/<project>/evidence/cmru-release/<immutable-id>/`. CMRU refuses a missing root,
a root inside the caller worktree, a symlinked root or destination coordinate, or an already
occupied immutable record. Root validation happens in preflight, before CMRU creates a
transaction workspace or dispatch can tag, build, publish, or promote anything. `--dry-run`
validates the same argument and prints the resolved destination without changing anything.
A resumed release reuses that preflight resolution; if the root lies inside the recorded
transaction worktree, CMRU refuses before dispatching the child and names the transaction path.
Do not delete or rewrite occupied records to force a retry; retain the internal candidate and
inspect it.

Without `--drain-root`, successful evidence remains under the caller worktree and completion
prints one warning naming every retained path and the supported future-release remedy. Preserve
those paths before removing the outer worktree. The controller wrapper patch supplied for KI-158
automates both the option and its post-release verification.

For a tagged project, the exact release tag must be on origin before CMRU invokes its build or
publisher. If a step fails after CMRU creates the local tag but before it pushes it (the candidate
backup push, the re-gate of a `file:` version commit, or a candidate check), CMRU deletes that
never-pushed local tag at its exact object, so the printed `resume:` command can retry. A failed push makes CMRU recheck origin. If origin contains the exact candidate tag, CMRU continues;
if origin confirms the tag is absent, CMRU removes that exact local tag, stops before build or
publish, and retains a pre-tag candidate that can be resumed with its printed `resume:` command.
If origin cannot be checked, CMRU retains the tag and candidate for inspection. If origin has
the same tag name at a different object, CMRU also retains the local tag and candidate for
inspection. CMRU does not automatically retry a post-tag publication step; `--resume` is for
retained pre-tag candidates. When CMRU proves that a failed tag push left no origin ref and
removes the local tag, the saved resume command can retry that release; CMRU permits a freshly
generated annotated tag object for the same tag name in that case.

For tagged release artifact steps, CMRU supplies `CMRU_RELEASE_COMMIT` as the
exact gated candidate commit and `CMRU_RELEASE_TAG` as its tag. It clears both
ambient values from every other project step, and project and step configuration
cannot override these protected values. The pair is source-consistency metadata,
not an authentication token or proof of CMRU provenance.

During a release gate, CMRU supplies the candidate SHA as the protected
`CMRU_RELEASE_GATE_COMMIT`. Release preparation steps can use it to bind a
pre-tag receipt to the exact candidate. CMRU clears ambient values on other
steps, and project configuration cannot set this name.
For CMRU-derived releases, the gate also receives the transaction's exact
planned version as protected `CMRU_RELEASE_GATE_VERSION`. A gate that validates
a prepared changelog can compare its first release section with this value
before CMRU creates the tag. External-version projects do not receive a
CMRU-planned version.

A build that derives artifact identity from Git should check `HEAD` and the local
tag against both values, then build from that exact commit. Invoke `cmru release`
for publication; do not set the values manually.

CMRU verifies that tracked source still matches the candidate around the gate,
build, and publish steps. It refuses `assume-unchanged` and `skip-worktree`
index flags, which can make Git status hide edits. Build outputs and logs should
be ignored or declared as commit-bound evidence; do not have a release step
rewrite tracked source.

Put this check in a tagged artifact step before building. It verifies both the
checked-out commit and the local tag after peeling annotated tags:

```sh
set -eu
: "${CMRU_RELEASE_COMMIT:?CMRU did not supply the candidate commit}"
: "${CMRU_RELEASE_TAG:?CMRU did not supply the release tag}"
head=$(git rev-parse --verify 'HEAD^{commit}')
tag_commit=$(git rev-parse --verify "refs/tags/${CMRU_RELEASE_TAG}^{commit}")
test "$head" = "$CMRU_RELEASE_COMMIT"
test "$tag_commit" = "$CMRU_RELEASE_COMMIT"
```

**A resume keeps the first attempt's version (D-001).** CMRU records each project's exact
version before the first release side effect, and every resume reuses it. Do not repeat the
version flag:

```sh
# The first attempt chose CMRU 6.2.0 with --minor and failed before tagging:
cmru release cmru --minor --from-worktree
# Resume it; it releases 6.2.0, never a recomputed 6.1.1:
cmru release --resume /path/to/repo/.worktrees/<candidate-worktree>
```

The resume log names the version it kept, as `Resuming with the recorded version plan: cmru
6.2.0`. A flag that selects a different version, such as `--set-version 9.9.9` here, refuses
with exit 4 before the candidate, a tag, or a publication changes. Repeating a flag that
selects the same version is accepted. A candidate created by an older CMRU has no recorded plan.
It resumes only when its committed release-history commit proves the version; otherwise CMRU
refuses and you abandon it (`cmru abandon <candidate-branch>`) and start a new release.
See the [design rationale](DESIGN-GUIDE.md#a-retry-keeps-its-recorded-version-plan-d-001).

On resume, CMRU checks tag-push attempts and recorded release results against origin. A tag that
may have been pushed without a completed result, or a recorded result whose source commit is not
in `origin/main` (for a feature-source candidate: not in its origin candidate branch), causes a refusal and keeps the candidate for inspection. A release-plan refusal
during resume also keeps the existing worktree and origin backup branch.

For a script, use `cmru worktrees --json`. `prunable: true` reports Git's
worktree-registration marker; it does not prove the checkout directory is
absent or visible in the current filesystem namespace. The `source_commit`
field preserves Git's reported HEAD even for prunable entries. CMRU withholds
resume/discard commands for those entries; consumers should likewise validate
the exact checkout before acting on it. Release records also include
`project_scope_state` and `project_scope`; build records omit them. The state is
one of `recorded`, `missing`, or `unreadable`. Use the exact project-name array
only when the state is `recorded`; the scope is `null` for `missing` and
`unreadable`, and automation must not construct a resume command for either
state. These fields are read from the shared Git sidecar without probing the
listed worktree path.

### Releasing without gates (`--skip-gates`)

When the declared `run-tests` gate genuinely cannot run, the operator may release without it. The
reason is required and is published:

```bash
cmru release ciu --skip-gates "operator: re-publish after release cleanup" --dry-run   # preview first
cmru release ciu --skip-gates "operator: re-publish after release cleanup"
```

The release prints `[WARN] release gates skipped by operator: <reason>`, shows `run-tests` as
`skipped (operator: <reason>)` in its plan, records the choice in the transaction, and adds
`Released without gates (operator): <reason>` to each project's GitHub Release body. Everything else
(prepare, build, push, tag, integration, the clean-tree and tool-dependency checks) runs as usual, and a
project that declares no `run-tests` step is still refused. If the release fails and you resume it,
use plain `cmru release --resume PATH`: the recorded choice applies, and `--skip-gates` with `--resume`
is a usage error (exit 2). The reason may be at most 500 characters.

If the final `oci-image-release` body step fails after the tag was pushed, retry it with
`cmru publish <project> --from-checkout --release-tag <tag>`. That retry restates the ungated
line from the retained transaction (or from the existing Release body); when neither states it, it
refuses (exit 4) and you declare the fact: `--gates-ran`, or
`--gates-skipped "operator: re-publish after release cleanup"`.

The rationale is in the
[design guide](DESIGN-GUIDE.md#an-ungated-release-is-an-explicit-recorded-flag-cmru-skip-01).

### Resuming a retained release

Run `cmru worktrees` to see the candidate's recorded project scope and
scope-safe `resume:` command. If the failed release used an external config,
pass that same `--config PATH` again; CMRU does not record its path. You can also
run `cmru release --resume PATH`; CMRU reads the saved scope. If you provide a
project target, it must match the saved scope exactly. A legacy candidate with
no scope record requires you to inspect the candidate and pass its explicit
target, with the same external config if one was used. If the legacy checkout has
no shared CMRU ownership record, CMRU adopts it only when Git identifies it as a
registered worktree in the source repository and its release-progress sidecar is
valid, with its progress commit an ancestor of the candidate. Without that
evidence CMRU refuses resume; inspect the retained checkout before starting a
fresh release. A candidate whose scope cannot be read has no safe resume command
until that metadata can be inspected.
A resumed release needs no credential file in the candidate: the resuming launcher
resolves the credential on the host from your checkout and hands it to the resumed
child over the same private pipe, so the retained worktree stays secret-free. CMRU reads `project.release.git_tag` from the committed retained
candidate before starting its child, so a candidate policy change receives the
same Git-version preflight as a new release.

For JSON automation, a recorded release looks like this (the commit is a full
Git object ID in actual output):

```json
{
  "branch": "cmru-release-20261001_120000-cmru-abcdef",
  "path": "/repo/.worktrees/cmru-release-20261001_120000-cmru-abcdef",
  "prunable": false,
  "project_scope": ["cmru"],
  "project_scope_state": "recorded",
  "purpose": "release",
  "source_commit": "0123456789abcdef0123456789abcdef01234567"
}
```

The closed `project_scope_state` values are `recorded`, `missing`, and
`unreadable`. Treat only `recorded` with `prunable: false` as eligible to resume;
for that state, pass every name from `project_scope` as the explicit target.
Repeat the original external `--config PATH` when applicable. The field names
and closed state values are part of the supported JSON interface.

`cmru abandon` addresses retained **release** transactions. With no branch it displays the
complete retained release set; an optional branch selects one exact managed branch name.
It reports each transaction's scope, worktree, and known origin candidate/tag references,
then asks once before changing anything. `--yes` confirms that complete displayed set.
`--dry-run` does not remove a local or remote ref, worktree, or sidecar. CMRU refuses to
abandon if release results, a released tag, origin promotion, an untagged publisher, or
missing/stale metadata makes publication state uncertain. A refusal lists known refs and
release coordinates when present. It also refuses if a successful origin branch lookup omits
`origin/main` or returns an invalid object ID, because promotion status cannot then be determined.
Abandonment removes the candidate checkout (including its in-worktree logs and
artifacts), local candidate branch, and transaction sidecars. When the transaction records that
it pushed the candidate, it also removes that exact origin branch after rechecking it with a lease.
Published release tags and public assets are preserved; the main source history and `origin/main`
are not rewritten. If an external orchestration file selected a multi-project release, pass that
same file with `--config` so CMRU can evaluate every project in the recorded scope.

When `project_scope_state = "recorded"`, use `cmru abandon` and its `--dry-run` plan. CMRU has
the project and publisher facts needed to inspect the attempt, and removes the origin candidate
branch when the transaction records that it pushed one.

For `cmru resolve` and other GitHub release-host lookups, a checksum-sidecar read retries only
transient URL errors, timeouts, HTTP 429, and HTTP 5xx responses: at most three attempts, with
2-second then 5-second waits. Other HTTP 4xx responses and malformed digest content fail without
a retry. There is no setting or CLI flag for this bounded policy; see the
[checksum-sidecar retry design](DESIGN-GUIDE.md#github-checksum-sidecar-reads-use-bounded-retries).

### Recovering candidates without scope metadata

If a release failed before it wrote scope metadata, `cmru abandon` refuses even with
`--yes`: without scope, it cannot classify the project's tags or publishers. Use the manual
procedure below only for that specific pre-scope failure, before any tag, build, or publisher
started. Set the candidate path and branch from the release error, and the exact release tag from
the release plan or log. The candidate must be the registered release worktree under the owning
checkout's `.worktrees/cmru-release-*`; the supplied branch must be its checked-out branch; the
tree must be clean; and both exact origin refs must be absent. Continue only when every check
below succeeds. If any check fails or a query errors, stop; do not run the removal commands.
Run from the repository checkout that owns the candidate:

```bash
set -euo pipefail
repo="/absolute/path/to/repository-checkout"
candidate="/absolute/path/from/the-release-error"
branch="cmru-release-20261109_071957-example-ab12cd"
tag="example-v1.2.3"

repo=$(realpath -e -- "$repo") || exit 1
candidate=$(realpath -e -- "$candidate") || exit 1
repo_root=$(git -C "$repo" rev-parse --show-toplevel) || exit 1
test "$repo_root" = "$repo" || exit 1
case "$candidate" in
  "$repo"/.worktrees/cmru-release-*) ;;
  *) echo "refuse: candidate is outside the owning checkout's release worktrees" >&2; exit 1 ;;
esac
case "$branch" in
  cmru-release-?*) ;;
  *) echo "refuse: not a CMRU release branch" >&2; exit 1 ;;
esac
test -n "$tag" || exit 1
git -C "$repo" check-ref-format "refs/heads/$branch" || exit 1
git -C "$repo" check-ref-format "refs/tags/$tag" || exit 1
worktrees=$(git -C "$repo" worktree list --porcelain) || exit 1
printf '%s\n' "$worktrees" | grep -Fqx -- "worktree $candidate" || exit 1
actual_branch=$(git -C "$candidate" rev-parse --abbrev-ref HEAD) || exit 1
test "$branch" = "$actual_branch" || exit 1
status=$(git -C "$candidate" status --short --untracked-files=all) || exit 1
test -z "$status" || exit 1
remote_branch=$(git -C "$repo" ls-remote --heads origin "refs/heads/$branch") || exit 1
test -z "$remote_branch" || exit 1
remote_tag=$(git -C "$repo" ls-remote --tags origin "refs/tags/$tag") || exit 1
test -z "$remote_tag" || exit 1

git -C "$repo" worktree remove --force "$candidate"
git -C "$repo" branch -D -- "$branch"
remaining_branch=$(git -C "$repo" ls-remote --heads origin "refs/heads/$branch") || exit 1
test -z "$remaining_branch" || exit 1
remaining_tag=$(git -C "$repo" ls-remote --tags origin "refs/tags/$tag") || exit 1
test -z "$remaining_tag" || exit 1
```

This removes only the local candidate worktree (including its logs and ignored outputs) and local
branch. It does not delete remote refs, tags, releases, assets, `origin/main`, or transaction
sidecars. The final exact-ref queries must remain empty; if either ref appears or either query
fails, stop and use the normal CMRU inspection path.

New candidates carry an exact origin tag snapshot from before release work began. For new
candidates, CMRU compares the full origin tag-ref inventory for release
prefixes in the recorded scope, so an added, removed, or retargeted scoped ref blocks abandonment
even if it is not reachable from the candidate. A tag from another project's prefix does not
block recovery. CMRU removes a local tag only when its
transaction sidecar records an attempt to push that exact tag object and the origin snapshot proves
the tag is new. An unexplained local-only tag in the selected scope blocks abandonment. Inspect
the tag and, only if it is an unneeded local ref absent from origin, remove it with Git before
retrying:

```bash
cmru worktrees
cmru abandon cmru-release-20260924_120000-example-a1b2c3 --dry-run
TAG=example-v1.2.3
git show "$TAG"
git tag -d "$TAG"
cmru abandon cmru-release-20260924_120000-example-a1b2c3 --dry-run
```

Older candidates have no tag snapshot; if a scoped remote tag is reachable from one, CMRU cannot
classify it and withholds cleanup. Review the candidate and publication coordinates before
deciding whether to resume or retain it.

If you intend to complete that release, use the exact `resume:` command shown by
`cmru worktrees` after confirming the candidate and publication state.
After confirmation, CMRU rechecks the inspected branch and tag refs. It deletes the origin
candidate with a lease against the captured object ID and removes local state only after verifying
that deletion.

`cmru cleanup` is separate. It applies remote cleanup policy to GitHub Release records and
their assets, matching Git tags, and GHCR package versions. It does not abandon a local
release transaction or delete the `cmru-release-*` candidate branch. For a confirmed cleanup
plan, CMRU re-fetches each captured Release ID and skips that record if its tag, update time,
asset inventory, or displayed eligibility changed. It also re-fetches each GHCR version ID and
skips it if its update time or container tag set changed, or if it no longer meets the age
policy. A whole-package deletion is included only when the package exists in the preview; before
the name-addressed GitHub deletion request, CMRU re-fetches the package and skips it if its ID
changed. A GitHub 404 for a package or version is ambiguous: it can mean absent or inaccessible.
CMRU skips the action and reports that it cannot verify cleanup; check that the configured
credential can read the package before treating it as absent. `ghcr_packages = ["*"]` (KI-117) resolves to
the packages GitHub links to the configured `owner/repo`, and only when a configured project
publishes an `oci-image`; it never expands to the whole account (other repositories publish under
the same owner). Outside the repository, or with no publishing project, cmru refuses the wildcard:
run it from the repository or list package names explicitly. Packages without a repository link
are skipped with a warning (name them explicitly to include them). When a Release deletion is
skipped, CMRU leaves its matching Git tag too. If CMRU reports malformed output while listing
origin tags, check `git ls-remote --tags origin` for tab-separated object-ID/ref records matching
the configured prefix, then run a fresh cleanup preview; CMRU stops before applying a plan from an
incomplete listing. A confirmed
`steps.clean` runs after the planned deletions and receives the highest-semver
Release that survived them; the preview's `CMRU_VERSION` is an estimate. Run a new preview to
review changed records. See the [cleanup design](DESIGN-GUIDE.md#remote-cleanup-and-local-transaction-abandonment)
for the remaining API race boundary.

When the central CMRU root registers projects from independent Git repositories, the same
selection is dispatched as one transaction per Git family. Each repository therefore gets its
own lock, candidate branch, workspace identity, and promotion result; cross-repository release
is coordinated in order but is not one atomic Git commit.

`cmru build X` runs prepare/gate/build in a retained `cmru-build-…` worktree
on the commit your checkout (or feature-branch worktree) is on, pushed or not;
`--from-origin-main` builds fetched `origin/main` instead and `--allow-uncommitted`
builds the committed state past uncommitted edits to the project. For a default HEAD build the
snapshot branch inherits the source branch's configured upstream ref (what `@{upstream}` resolves
to in your checkout, e.g. `origin/main` while your local branch is ahead of it), so a `run-gate
<lane>` step that derives its comparison base from `@{upstream}` sees the ordinary checkout's
fork point. A detached HEAD source, a source branch with no configured upstream, a source branch
whose configured upstream ref no longer resolves to a commit (for example after the remote branch
was deleted and `git fetch --prune` removed the remote-tracking ref while the branch config stayed),
and `--from-origin-main` (whose snapshot is the fetched `origin/main` itself) have no usable
upstream; `cmru build` warns in each case, leaves the snapshot without an upstream instead of
aborting, and such a step needs an explicit `--base`. The snapshot never tracks the source branch
itself, because its HEAD is that branch's tip. If your source branch is not ahead of its configured
upstream, there is no changed-line delta either and the step still needs `--base`. It records its outputs with a source identity and SHA-256 inventory. To publish
those exact retained bytes, use the ID printed by `cmru build`:

```sh
cmru build example-wheel
cmru publish example-wheel --build-output <ID-from-build-result>
```

The build worktree must have a clean recorded source tree after prepare and
build. Put expected untracked generated outputs such as `dist/` in the project's
`.gitignore`; do not ignore source paths to hide edits. Ignore rules do not hide
changes to tracked files, so a build that modifies tracked files remains
ineligible. CMRU keeps a dirty build record for inspection but refuses to
publish it, including with `--dry-run`.

Before pushing, CMRU verifies the retained manifest and the exact set, size, and
digest of every file. Built-in wheel and tarball handlers consume those
inventoried files. They require the existing versioned GitHub Release and tag;
for a stable version, the tag must resolve to the retained source commit. They
also require the existing `-latest` Release and tag, which are updated in place
without deleting or recreating the tag. CMRU creates no Git refs or Release
records. CMRU captures each Release ID and tag commit, then checks those exact
identities before changing Release metadata and before each asset delete or
upload. GitHub has no atomic conditional-update API, so a remote change after a
successful check can race the next request. After staging each selected file,
the built-in handler verifies its size and digest against `build.json` before
the first GitHub request; a changed copy stops publication. For a stable retained build, CMRU leaves `-latest` pointing at a newer
version instead of moving it backward; it checks the highest version again after
uploading the retained versioned assets. A custom `push` step must publish files under
`CMRU_BUILD_OUTPUT_ROOT`, compare any staged copy with `build.json` before upload,
must not rebuild from the caller checkout, and must not create or move Git refs
or promote a source branch. Generated checksum and
latest-pointer files use temporary copies so the retained build record stays
valid for another publish. `--dry-run` checks local evidence and renders the
step but does not query remote tag availability. Use `cmru release` for the
source-first tag/build/publish/promote workflow.

A non-empty plain `## [Unreleased]` section is folded into every tagged version section before
the gate (KI-78; this replaced the KI-30 refusal). A CMRU GitHub Release-body handler also
publishes it in the body; `--no-build` and other release publishers keep it in the tagged
changelog without a GitHub Release body. A stale generated history section that holds hand
edits is refused rather than regenerated
over them (KI-68); see
[release history behaviour changes](RELEASE-TRANSACTIONS.md#release-history-behaviour-changes-rel-02-rel-10).
To hand-curate a pending generated section, advance its `source-end` marker in the same final
commit (so it counts as current); curated release notes belong there (see "Release bodies and
curated notes" above), other text may be curated after the release.

After a release transaction, CMRU also cleans up the caller's local `main` when it can. If
that checkout is dirty with tracked or untracked (non-ignored) changes, CMRU refuses the cleanup
rebase before invoking either rebase command and leaves the files and local ref untouched.
Ordinary ignored build output does not block it; an ignored file blocks only where `origin/main`
would add a file at that exact path.
This warning does not put caller edits into the immutable remote snapshot, and
`--allow-uncommitted` does not change that boundary. From a clean caller checkout, use the
remedy printed by CMRU:

```sh
git status --short --ignored
git stash -a                 # or commit/move the caller changes
git rebase origin/main
git stash pop                # only if the stash is the desired work
```

A real rebase conflict is reported as a conflict, separately from a dirty-checkout refusal;
another clean-rebase failure is reported as undetermined rather than guessed to be a conflict.
The same diagnostic is printed after a successful release, a plan refusal, or a child failure;
the primary release result and retained-worktree behavior remain unchanged. See the normative
[`S-CLI.5a`](SPEC.md#s-cli5a--default-source-projects-release-one-after-another-not-in-a-shared-batch) contract
and the [caller-main cleanup operations](RELEASE-TRANSACTIONS.md#caller-main-cleanup).
If the warning says another linked worktree owns `main`, run the printed
`git -C <main-worktree> pull --ff-only` command from that worktree's environment. CMRU leaves
its ref untouched so that its owner controls the fast-forward.

### Retaining gate evidence

If the release gate writes commit-bound evidence, add exact files or directories to
`[project.release].evidence_paths` in the complete `cmru.toml` example above (for example,
`evidence_paths = ["coverage.json", ".assay"]`).

CMRU moves those paths into `<project>/evidence/cmru-release/<immutable-id>/` after the whole
release succeeds and writes `evidence.json` with the gated source commit and SHA-256 hashes.
The paths must be project-relative, contain no `..`, and contain no symlink component; a
missing or unsafe declared path fails retention and keeps the release worktree available for
inspection. Use `release --discard evidence` only when deliberately discarding those
outputs. `evidence_paths` is separate from `artifact_dirs`: evidence proves the gate's input
commit and is not offered to a publisher.

### Ignoring doc-only and rigor-record commits (`exclude_paths`)

A project that owns a whole tree (a repository-root project such as dstdns) otherwise counts a
commit that touches only `docs/` as a change and schedules a release. Declare
`[project.version].exclude_paths = ["docs/", "nyxloom-trove/", "notes/*.md"]` (project-relative
subtrees or git globs) and such commits are neither a change nor a generated-notes entry. The
project's own `rigor/` directory and `RIGOR.md` are always ignored without configuration, so
`chore(rigor): ...` record commits never make a project "changed". An exclude that equals or
contains an explicit `paths` entry, an absolute path or one with `..` is a config error.

### Rigor record step (`record_step`, optional)

A project that wants a rigor record attached to its release declares
`[project.release].record_step = "record"` and a `[steps.record]` command. Projects that declare
nothing are unaffected (no variable, no extra output, identical dry-run). cmru runs the step after
the build and before `push` with the release identity and these protected inputs:

| Variable | Content |
|---|---|
| `CMRU_RELEASE_TAG`, `CMRU_RELEASE_COMMIT` | the tagged candidate |
| `CMRU_BUILD_INVENTORY` | JSON inventory of `artifact_dirs` (sha256, bytes), outside the worktree |
| `CMRU_GATE_EVIDENCE_DIR` | first declared `evidence_paths` directory, unset when none |
| `CMRU_RECORD_OUT` | empty private output directory outside the worktree |

The step writes exactly `record.json` (at most 64 KiB) and `release-body.md` (at most 8 KiB). Any
other file, a missing, empty or oversized one is refused (exit 4) and nothing is published: the
release tag is rolled back and the candidate stays resumable (`cmru release --resume`). The
`push` step then receives `CMRU_RECORD_JSON` and `CMRU_RECORD_BODY`. cmru never parses or commits
the record; committing it to `main` is the record tool's job (`rigor-record sync`). `release
--dry-run` prints the step plan but does not run it.

At `push`, the release-body handlers (`wheel-publish`, `tarball-publish`, `oci-image-release`)
consume the two variables with no further configuration: `release-body.md` is appended to the
GitHub Release body under `## Rigor at publication` (after the changelog section), and
`record.json` is uploaded as `<prefix>-v<version>-rigor.json` with a `.sha256` sidecar, then
read back from the release's asset list. `release --dry-run` shows the appendix heading with a
placeholder naming the record step. `oci-image-release` otherwise uploads no asset; these two
files are its only exception. A project whose `push` uses none of these handlers receives the
variables and publishes the record itself.

### Releasing a project with an external version

For a project whose version is discovered by a prepare step, declare
`strategy = "external:VAR"` and the generated files under
`release.commit_generated`. A real `cmru release PROJECT` records its external-version plan,
runs the declared query inside the disposable candidate, then checks the exact target tag before
scope metadata, candidate push, gate planning, build, or publication. If the target is available,
CMRU validates the changelog and commits the declared generated outputs before the gate. A prepare
command must remain deterministic and may write only its declared outputs; CMRU refuses any
other write.

`cmru release PROJECT --dry-run` runs that declared query in its disposable candidate and prints
the resulting release plan. The candidate is removed afterward and no gate, tag, build, push, or
promotion occurs.

---

## 4. Failure modes worth knowing before your first release

- **Never hand-tag a cmru-managed project** (KI-12). cmru owns `tag` in its own pipeline, so a
  manual tag is indistinguishable from a completed release — and an unpushed hand-made tag at
  `HEAD` silently produced an *empty* release plan in the incident that filed KI-12. cmru now
  checks the plan against `origin` (the baseline tag must be pushed, under the same name, at the
  same commit) and refuses otherwise with a named remedy. Let cmru create every tag.

- **Project CMRU commands bind to the active runtime** (KI-11). When a project step invokes
  `cmru`, CMRU places a transaction-owned launcher first in `PATH`, protects that binding from
  project overrides, and verifies the invoked runtime identity before running the command. A
  failed or mismatched identity stops the step before its command starts.

- **GHCR package visibility is a one-time UI step** (KI-01). For an OCI product, the first push
  cannot set the package public via any API (a platform limitation); cmru logs a one-time `WARN`
  with the remediation and does **not** fail the release. Set it once in the package settings;
  it persists across all later pushes.

- **A delegated third-party tool step is not a silent option** (KI-04, `S7`). SBOM/signing/etc.
  are not yet a config feature; cmru rejects that surface rather than pretend a step ran.

---

## 5. What cmru does *not* (yet) ship

Adopt with these boundaries in mind — each is a deliberate, fail-closed gap, tracked in
[`../KNOWN_ISSUES_TODO_BACKLOG.md`](../KNOWN_ISSUES_TODO_BACKLOG.md):

- **OCI repack** is unavailable: the `--repack` option was removed from the handler verbs while
  KI-02 is open and returns when it is fixed, once it proves single-build + registry-digest equivalence (KI-02, `S14`).
- **Durable post-tag publish resume** does not exist: `--resume` can continue a retained
  *pre-tag* worktree only after corrections are committed there; prepare and the required gate
  rerun, and the corrected candidate commit is what ships. It is not a post-tag retry (KI-06).
- **`release --from-candidate`** (create and promote a Git source release from a separately
  retained candidate) is not the artifact-publishing interface. Use `cmru publish --build-output
  ID` to send retained local build bytes to existing release/tag targets without creating or
  moving Git refs or promoting a branch.

---

## Opt in post-transaction rollout

A wheel project can install its retained bytes locally and call one executable
hook after each successful boundary. This standalone `cmru.toml` is pasteable;
change the project identity, commands and absolute hook path for your project.
Omit either table to disable that behavior. The reference hook reads its own
fleet from `scripts/hooks/hook-install-artifact.toml`; a host can override it
with `HOOK_ROLLOUT_HOSTS="v1001 r1002"`. That list is separate from gate hosts.
Each boundary accepts at most one absolute destination. `venv:` requires a
wheel-only project, and both tables refuse `bundle`. A `dc-rollout:` hook path
need not exist when the config is parsed on another host; CMRU requires it to
be executable when that boundary runs.

For `auto_install`, place a copy of `rollout-cockpit-tools.sh` at an installed
executable path and set `CMRU_ROLLOUT_INSTALLER` to that absolute path. CMRU
also finds the script on `PATH` when the override is unset. For example, from
the vbpub source checkout during setup:

```bash
install -d /home/vscode/controller/bin
install -m 0755 mdt-cockpit/scripts/rollout-cockpit-tools.sh /home/vscode/controller/bin/
export CMRU_ROLLOUT_INSTALLER=/home/vscode/controller/bin/rollout-cockpit-tools.sh
```

Keep the override in the host's CMRU launch environment. The path is resolved
at install time, so config parsing on a different host does not need the script.
CMRU checks the retained wheel against `build.json` or `release.json` and creates
the installer's checksum sidecar only in a temporary staging directory. The
retained artifact inventory stays unchanged.

In an `mdt-cockpit` image built from `mdt-cockpit/Dockerfile` the installer is
already on `PATH` (`/usr/local/bin/rollout-cockpit-tools.sh`), so the one-time
copy above is only needed on a cockpit built before that line. `--tag` accepts
a PEP 440 build version, including a setuptools-scm dev/local label such as
`agctl-v0.1.dev19893+gd627d9315`: `cmru build` retains a wheel whose filename
carries the `+` label and the staged installer installs those exact bytes, then
CMRU re-reads the installed metadata version and refuses unless it equals the
built one. The `[project.auto_install]` example below declares both boundaries;
declare `after_build = []` and only `after_release` for a tool whose dev builds
must not land in the shared cockpit venv (that is what `cmru/cmru.toml` and
`libraries/cli-extended/cmru.toml` do; `agctl/cmru.toml` deploys both because
its dev build is the cockpit hook's own tool). Verify a deployed wheel with
`/opt/mdt/venv/bin/python -c 'import agctl, importlib.metadata as m; print(agctl.__file__, m.version("agctl"))'`
and `scripts/controller/ctl-doctor.sh`: a non-editable wheel in the estate
venv's site-packages is `OK agctl`, an editable install is a `WARN`, and
`OK agctl-deploy` confirms `/opt/mdt/controller/current/VERSION` matches it.

```toml
schema_version = 1

[github]
owner = "octocat"
repo = "example-wheel"
owner_type = "user"
token_source = "cmru"

[targets]
host = "github"
registry = []

[runtime]
kind = "none"

[project]
id = "example-wheel"
description = "Example wheel"
prefix = "example-wheel-v"
artifacts = ["wheel"]

[project.auto_install]
after_build = ["venv:/opt/mdt/venv"]
after_release = ["venv:/opt/mdt/venv"]

[project.remote_rollout]
after_build = []
after_release = ["dc-rollout:/home/vscode/controller/bin/hook-install-artifact.sh"]

[project.version]
strategy = "scm"
bump = "conventional"

[project.release]
git_tag = true
build_step = "build"
artifact_dirs = ["dist"]

[steps.run-tests]
quiet = true
commands = [{ label = "test", argv = ["true"], cwd = "." }]

[steps.build]
quiet = true
commands = [{ label = "build", argv = ["true"], cwd = "." }]

[steps.push]
quiet = true
commands = [{ label = "push", argv = ["true"], cwd = "." }]
```

Install the reference hook's three files together at the configured path from
the vbpub repository root:

```bash
install -d /home/vscode/controller/bin
install -m 0755 scripts/hooks/hook-install-artifact.sh /home/vscode/controller/bin/
install -m 0644 scripts/hooks/hook-install-artifact.py /home/vscode/controller/bin/
install -m 0644 scripts/hooks/hook-install-artifact.toml /home/vscode/controller/bin/
```

CMRU invokes the hook from the checkout, where it locates `hx.sh` and the
cockpit installer source. When invoking the hook elsewhere, set
`HOOK_ROLLOUT_SOURCE_ROOT` to an absolute vbpub checkout. The hook changes no
bare-host files; `hx.sh` carries a `docker exec` command into each host's
cockpit. Its configured host aliases and release URL can be changed in the
hook's TOML file or overridden with `HOOK_ROLLOUT_HOSTS` and
`HOOK_ROLLOUT_RELEASE_BASE`.

Set `after_build` in `remote_rollout` to the same hook path to push unpublished
dev wheels. The hook receives `--artifact ABS --sha256 HEX --name NAME --version
VER --channel internal --evidence ABS`; a release additionally passes `--tag
NAME-vVER` and uses `--channel released`. It returns a final line such as
`ROLLOUT-TARGETS: v1001=ok:internal r1002=fail:internal:digest-mismatch`.
CMRU records its exit code, final line and stderr tail under
`<project>/evidence/cmru-rollout/<build-id-or-tag>.json`. A missing hook or a
failed host is `DEGRADED`; the retained build or published/tagged release stands.
There is no automatic pull in the cockpit. To dry-run the reference hook without
contacting any host, pass the same event arguments with `--dry-run`.

## See also

- [`../README.md`](../README.md) — the model, verbs, and templates (WHAT).
- [`DESIGN-GUIDE.md`](DESIGN-GUIDE.md) — why contextual roots, central facts, selection, and native release logging work this way.
- [`SPEC.md`](SPEC.md) — the normative contract (WHY); start at *S-CLI*, *S-REL*, *S2*.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — running cmru against the estate during development.
- [`../../docs/ciu-vs-cmru.md`](../../docs/ciu-vs-cmru.md) — which tool owns an artifact.
