# Isolated release transactions

`cmru release` is intentionally safe to start from a busy developer checkout.
It does not build, tag, or publish from that checkout. By default it takes the
exact checked-out commit as its source; `--from-origin-main` explicitly selects
the fetched `origin/main` snapshot instead. All release work happens in a private
`cmru-release-<YYYYMMDD_HHMMSS>-<scope>-<workspace-id>` worktree (SPEC S-CLI.5b; flat,
so the branch name and its `.worktrees/` directory name are identical) — one
project **at a time**, each project's own cycle running to completion before
the next project starts (see "Transaction order" below).

## Operator contract

The default checked-out-commit source checks below apply when neither
`--from-origin-main` nor `--from-worktree` is given. `--from-origin-main` restores
the explicit fetched-snapshot behavior and remains the only source for which
`--allow-uncommitted` is valid. The alternate `cmru release --from-worktree` mode uses a clean named
non-main branch only when its same-named `origin/<branch>` is already at the
exact same commit. It does not update local or remote `main`, and retains the
generated origin candidate as a PR branch after publication. The release may
be public while that PR is still open or blocked; merge or fast-forward while
preserving the tagged SHA. See the [feature-worktree consumer flow](CONSUMERS.md#release-from-a-pushed-feature-worktree)
for the full invocation and credential instructions.

Use the ordinary entry point. It creates/overwrites `cmru.release.log`; do not
wrap it in `tee` yourself:

```bash
cmru release <project>
```

cmru obtains a local release lock and checks the caller's own checkout before it
creates the release worktree:

1. **Local-main divergence is advisory, never an upfront refusal.** A HEAD
   release includes commits that are ahead of `origin/main` and its release
   branch carries them. A `--from-origin-main` release deliberately omits those
   commits. Being behind is reported because merging the release back into a
   newer `origin/main` can conflict.
2. **No uncommitted change may touch a selected project's own path** for any
   project in this run's scope (`<name>`, or every orchestrated project
   otherwise), whether or not that project would otherwise show as
   "changed". A HEAD release tags a real commit, so the dirty-path check refuses
   rather than omitting the edits. `--allow-uncommitted` is valid only with
   `--from-origin-main`, where it knowingly leaves those edits out; it is
   refused with the default source, a feature-source release, and a resume.
   The check is skipped for `--dry-run`: a preview publishes nothing.

## Bootstrap when the release engine changes in the same wave

When an earlier tool release needs CMRU behavior that is present on the
merged `origin/main` but not in the currently released CMRU wheel (for
example, folding `[Unreleased]` notes under KI-78), bootstrap from the exact
merged commit before releasing that tool. Build CMRU from the committed
`cmru/` source with the declared wheel-builder workflow, install that wheel as
a non-editable package in the estate venv, and record the source commit and
wheel SHA-256 in the release log. Verify the active `cmru` launcher and its
distribution both resolve from the estate venv before starting releases. This
bootstrap wheel is a local release controller, not a published CMRU release.
An actual `cmru release` now refuses a source-tree or editable controller and
records the wheel and installed-file digests in both the launcher and
transaction logs.

Use the bootstrapped controller for dependent releases such as CGProfile and
Run-Gate. After Run-Gate is published, rebuild `tester-unified` from the exact
published Run-Gate wheel and run the CMRU release gate with that image before
releasing CMRU itself. This keeps the dependency order usable while ensuring
the CMRU release is judged with the public Run-Gate artifact. The gate hashes
the published wheel bytes, checks the installed wheel's recorded source digest,
and verifies the selected image's version and wheel-digest labels before each
lane, and re-inspects the image ID around every lane. It also exports the
inspected image ID as `RUN_GATE_TESTER_UNIFIED_IMAGE`; that pins a lane only
where its environment declares `image_env = "RUN_GATE_TESTER_UNIFIED_IMAGE"`.
At this candidate only CMRU's `cmru-mutation` environment does; the root
`tester-unified` declaration arrives with the Run-Gate wave (`cd673fecd`), and
until then the other lanes resolve the configured tag and a retag is detected
by the image-ID recheck rather than prevented. Never run the
bootstrap through an editable checkout: uncommitted files and whichever source
tree happens to be mounted are not release evidence.

### Releasing cmru itself

A CMRU release that follows a change to CMRU's own bootstrap check must use
the new engine. The previously installed engine can reject the merged
`docs/BOOTSTRAP-FROM-ZERO.md` because its embedded
`_BOOTSTRAP_RUN_GATE_VERSION_SEQUENCE` is older than the merge head's. A
`Bootstrap Run-Gate version` FAIL that says the documented derivation or literal
version does not match is therefore an engine-too-old signal: rebuild the
controller below from the merge head. Treat that differently from a real
failure such as an unreadable bootstrap document or an unrelated release
precondition.

For a self-release, this recipe replaces the estate-venv destination in the
paragraph above with a fresh venv. Start from the exact reviewed merge head
(the commit at `origin/main`), and build the wheel there with the governed
background slice:

```bash
git fetch origin main
test "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)"
: "${CGROUP_PARENT_DEV_BACKGROUND:?set the governed background build slice}"
export CGROUP_PARENT_DEV_BACKGROUND
(cd cmru && ./build-initial-standalone.sh)
. cmru/dist/bootstrap-artifacts.env
```

Install both exact artifacts into a fresh venv. The `#sha256=` fragments make
pip record the wheel digests in `direct_url.json`; the CMRU URL is deliberately
non-editable, which every `cmru release` controller now requires:

```bash
cmru_self_release_venv="$(mktemp -d)/venv"
python3 -m venv "$cmru_self_release_venv"
release_python="$cmru_self_release_venv/bin/python"
"$release_python" -m pip install --no-index --no-deps --force-reinstall \
  "cli-extended @ file://${BOOTSTRAP_CLI_EXTENDED_WHEEL}#sha256=${BOOTSTRAP_CLI_EXTENDED_WHEEL_SHA256}" \
  "cmru @ file://${BOOTSTRAP_CMRU_WHEEL}#sha256=${BOOTSTRAP_CMRU_WHEEL_SHA256}"
export PATH="$(dirname "$release_python"):$PATH"
```

Verify the launcher, version, installed module path, and recorded digests before
running the release. `installed_release_controller_identity()` also re-hashes
the installed files:

```bash
command -v cmru
cmru --version
"$release_python" -c \
  'from cmru.release_controller import installed_release_controller_identity as i; import json; print(json.dumps(dict(i()), sort_keys=True))'
printf 'controller_commit=%s cmru_sha256=%s cli_extended_sha256=%s\n' \
  "$(git rev-parse HEAD)" "$BOOTSTRAP_CMRU_WHEEL_SHA256" \
  "$BOOTSTRAP_CLI_EXTENDED_WHEEL_SHA256"
```

Record the verified commit and digest facts in the release record. The release
command independently writes the controller identity to its launcher and
transaction logs. The standing release rule (KI-79/KI-159) has no version
window: any planned version is accepted by the gate, and R2 is owed
asynchronously on the latest release. Run from the foreground; never start
this release from a background Bash task. Disable resource profiling and trust
only the separately printed exit status, never output piped through a
formatter:

```bash
set +e
RUN_GATE_PROFILE=off cmru release cmru --set-version 7.2.5
release_rc=$?
set -e
printf 'EXIT=%s\n' "$release_rc"
```

If the release fails before publication, inspect the retained candidate named
by the failure and discard it through the supported lifecycle command
(`cmru abandon <candidate> --yes`) before starting a fresh attempt. Do not
reuse a source-tree controller or an editable install, and do not infer success
from log prose such as `PASS`; the separate `EXIT=` line is the outer status.

### Run-Gate compatibility bootstrap before CGProfile

The Run-Gate wave's root `run-gate.root.toml` declares `image_env` on
`tester-unified` (`cd673fecd`; not yet in this CMRU candidate), which is supported
by the Run-Gate source in this wave but is rejected by the previously published
Run-Gate wheel. A CGProfile-first release therefore needs a temporary local
Run-Gate bootstrap after the reviewed source commit has reached
`origin/main` and the CMRU bootstrap above is installed. This bootstrap is not
a publication; it only lets CGProfile's registered Run-Gate lanes use the
configuration declared by the same commit.

From a checkout at the exact reviewed `origin/main` commit:

```bash
git rev-parse HEAD
git rev-parse origin/main
cmru handler wheel-build --cwd run-gate-project
python3 tester-unified/run-gate-wheel-version.py run-gate-project/dist --json
tester-unified/build-image.sh \
  --wheel-dir run-gate-project/dist \
  --tag tester-unified:run-gate-bootstrap
docker image inspect --format '{{.Id}}' tester-unified:run-gate-bootstrap
```

That block builds the image from the Dockerfile's pinned default `cli-extended`
asset, so it is for an estate where that release exists with those bytes. With
no first-party release at all, follow
[`docs/BOOTSTRAP-FROM-ZERO.md`](../../docs/BOOTSTRAP-FROM-ZERO.md) steps 2 to 4
instead: they build the image from the exact just-built `cli-extended` wheel
and its SHA-256, then rebuild it from the published bytes after that release.

Install the one wheel identified by that output into the estate venv, verify
`run-gate --version`, and set `RUN_GATE_TESTER_UNIFIED_IMAGE` to the inspected
image ID for the CGProfile release. Record the source commit, wheel SHA-256,
and image ID in the release log. The image ID makes Run-Gate's lane selection
independent of later movement of the temporary tag. Release CGProfile with
`cmru release cgprofile --set-version 1.0.0`, then release Run-Gate as its
own project. Run-Gate's own CMRU release gate prepares and tests the exact wheel
it will publish; after publication, use that public wheel and a newly built
tester image for the CMRU release described above.

cmru then creates the release worktree and reports concise orchestration progress
to your terminal. Full project subprocess output is line-flushed into the root
audit log and transaction-local `<project>/logs/cmru/<step>.log` files; use
`--show-run-details` to stream raw child output to the terminal too. No credential
file is ever copied into (or read from) that worktree. The launcher resolves the
publisher credential on the host from your checkout (with `[github] token_source = "gh"`,
`gh auth token --hostname github.com`; with `"cmru"` the invocation environment
token, else the repository-root `cmru.secret.toml` merged with each selected project's
explicit overlay) and hands the resolved root and per-project tokens to the child over
a private inherited pipe: never argv, never a file. A resumed child (`--resume`) gets
its credential the same way. A child that received no handoff fails closed.

The re-execed child reads project configs from the isolated snapshot. A central
orchestration file in the snapshot already names project configs relative to
that checkout; an external central file maps them from the source Git root.
Either way, a selected project config must resolve inside the isolated worktree.

Inside the worktree, before touching any project, cmru also validates the release
*plan* itself against `origin` two ways a purely local `git tag --list` read cannot (SPEC
S12.2a): the local clone's chosen `<prefix>-v*` tag must resolve to the exact same commit
on `origin` under the exact same name (never a local-only tag, and never a same-named
local tag hand-made over an already-published one at a different commit), and `origin`
must not carry a newer matching tag this local clone never fetched (a stale local view
would otherwise derive a version that already exists and fail mid-release). Either always
aborts, naming the offending tag(s)/commit(s) and a remedy. Given a verified tag, cmru
then compares its commit against the snapshot commit (SPEC S12.2b): *equal* is the
ordinary state right after a completed release (nothing has landed anywhere since) and
is reported as an informative skip, never an error; only *ahead* — a tag pushed to a
commit not yet in this snapshot's history, almost always a previous release that tagged
and pushed but failed before promoting `origin/main` — aborts, because folding that into
an ordinary "unchanged" skip would make an empty release look successful.
`--allow-tag-ahead-of-head` downgrades only that "ahead" abort — for the deliberate case
(e.g. re-running before `origin/main` has caught up) — back to a normal skip
The old `--allow-tag-at-head` spelling was removed; there is no alias or compatibility window.
Any plan-time refusal here is a clean,
typed failure: no project's cycle has started yet, so cmru discards the just-created
worktree exactly like a success would, instead of retaining it the way a genuine
mid-release failure is retained for inspection.

At the same point in the plan — for exactly the projects this run will actually
release — cmru also verifies every declared `[[project.tool_dependencies]]` (SPEC
S15): a first-party artifact a project's own tests consume that was vendored, rather
than release-ordered, specifically to avoid a dependency cycle. Internal vbpub
Assay consumption is source-backed and has no S15 declaration; this check applies
to an explicitly declared external/copy artifact. Integrity (do the
vendored bytes match the recorded hash?), authenticity (does that hash match the
PUBLISHED release asset's bytes — never just the filename or version string?), and
freshness (is the pin the highest published version?) are three distinct checks; a
stale or mismatched pin refuses the release the same way a bad tag state does
(`--allow-stale-tool-deps` overrides staleness only — never an integrity or
authenticity failure). A fresh clone with nothing published yet, or an unreachable
network, is its own explicit "unresolved" outcome, never a pass and never a failure.
This check makes zero network calls when nothing in this run declares a tool
dependency, or when nothing changed. See `cmru tool-deps` for the standalone verb.

`--skip-gates REASON` (CMRU-SKIP-01) is part of the transaction: the child records `{skipped, reason}`
beside the version plan before any side effect, a `--resume` uses that record (the flag is refused with
`--resume`), and only the execution of `run-tests` is skipped; the source-consistency checks around the
gate still run.

Every project this plan skips (equal, ahead-and-allowed, or the ordinary "behind" case) prints
its own `[INFO] Unchanged, skipping: <name> (…)` line naming the exact baseline tag and reason —
never a bare list of names (SPEC S12.2e); see the worked example below. After a dry run has
performed any selected external-version prepare in its disposable candidate, this computation
runs exactly once before the preview branch, so a preview and a real run report
identical plan/baseline/reason diagnostics — a dry run only adds the `[DRY] Would …` prefix on
what a real run instead performs for real (SPEC S-CLI.5c).

The re-execed child inherits the parent transaction lock; it does not try to
acquire a second lock against its own release.

Failure retains the worktree and prints its path and branch. A **pre-tag** failure
can be inspected and corrected on that branch. A failed **build** after the tag was pushed
(REL-05) rolls the freshly pushed tag back automatically, locally and on `origin`, each
deletion pinned to the exact object cmru pushed, and records an absence proof, so the
candidate is resumable exactly like a pre-tag failure and the message prints the
`--resume` command. If the rollback itself cannot be verified, the tag is kept and the
exact manual commands are printed. A failure once the **publish** (`push`) step has begun
never touches the tag; see [Post-publication recovery](#post-publication-recovery). Commit the fixes there before
resuming; CMRU refuses a dirty candidate so the final tag and artifacts cannot
silently omit the correction. Resume reruns prepare and the required gate against
the corrected branch tip, then ships that candidate commit:

```bash
cmru release <project> --resume /path/reported/by/cmru
```

The resume keeps the exact version the first attempt chose (D-001). Before its first side
effect, a new transaction records each project's resolved version in
`<token>.version-plan.json` beside its other transaction records, bound to the transaction
branch and base commit. A run started with `--minor` or `--set-version X` therefore resumes as
that same version without repeating the flag. A flag that would select a different version
refuses with exit 4 before the candidate, a tag, or a publication changes. A candidate created
before this record existed resumes only when its committed release-history commit proves the
version (one new dated changelog section since the base); otherwise CMRU refuses and the
candidate must be abandoned and released anew.

### Successful-output retention

Do not copy generated files back into the caller's dirty checkout. On a clean retention pass,
the transaction removes the ephemeral branch/worktree, but retains
its project logs, declared artifacts, and declared gate evidence by default first: logs move into
`<project>/logs/cmru-release/<immutable-id>/`, explicitly declared artifact directories move
into `<project>/artifacts/<immutable-id>/` with the existing `release.json` SHA-256 inventory,
and `evidence_paths` move into `<project>/evidence/cmru-release/<immutable-id>/` with an
`evidence.json` source-commit/hash inventory. If one or more declared evidence paths is missing,
the other available logs, artifacts, and evidence paths are still retained and the manifest
records the missing declarations under `missing_paths`. The invocation then exits 6 with the
distinct `SUCCEEDED-WITH-DEGRADED-EVIDENCE` outcome. Its message leads with publication and
promotion success, names each missing path, lists the retained destinations, and says the retained
set is incomplete. A clean all-present retention pass exits 0 with no additional output or record
fields. A degraded pass retains the candidate worktree for inspection. Pass `release --discard logs`,
`--discard artifacts`, and/or `--discard evidence` to opt out of each
half. A project that declares no `project.release.artifact_dirs` or no
`project.release.evidence_paths` simply has nothing to retain for that half and is skipped,
not an error. Evidence declarations name only project-relative files/directories produced by
the release gate; escaping or symlinked paths fail retention, while an absent declaration
degrades only the evidence outcome.

The destination base above is the caller worktree unless `release --drain-root PATH` supplies
an explicit durable directory. The drain root must already exist and resolve outside the caller
worktree and CMRU's internal transaction worktree. It must contain no symlinked destination
coordinate or occupied immutable record. CMRU resolves and validates it once in launcher
preflight, before family dispatch and transaction-workspace creation, then carries that exact
path through the successful-release retention step. `--dry-run` runs the same validation and
reports the resolved destination without changing anything. Resume reuses the preflight result;
it does not resolve a relative path again after the working directory could have changed, and it
refuses a destination inside the recorded transaction before dispatching the child. CMRU moves
the validated logs, artifacts, and evidence directly to the same
`<project>/logs...`, `<project>/artifacts...`, and `<project>/evidence...` coordinates below
that root, so the internal transaction and caller worktree contain no second mutable copy.
Each project's drain-root destination is checked before that project's first output move, and
any refusal happens before worktree cleanup; the internal candidate remains available for
inspection. Post-transaction rollout consumes that retained destination when configured;
`--drain-root` continues to choose the same durable retention root. This is the
required path for a release driven from a removable `rel-*` worktree.

If no drain root is configured, a successful release still keeps the caller-local coordinates,
then prints one prominent completion warning naming every retained path and stating that
removing the caller worktree deletes them. The warning names the supported future-release
remedy: `cmru release --drain-root <absolute-existing-directory-outside-the-caller-worktree>`
with the same release arguments. See the
[consumer workflow](CONSUMERS.md#drain-release-evidence-from-a-rel-worktree).

### Caller-main cleanup

After a successful release, a plan refusal, or a child failure, cmru attempts the same
caller-main cleanup; the primary release result is not replaced by a cleanup warning. If the
caller is currently on `main`, cmru fetches `origin/main` and checks the caller worktree before
attempting a fast-forward. Any tracked or untracked (non-ignored) change makes cleanup return
false before any merge update is attempted. Ordinary ignored build output (REL-13) does
not block the sync; an ignored file blocks it only when `origin/main` would create a tracked
file at that exact path, because a checkout would silently overwrite it (the warning then says
so; move the file away or `git stash -a`). The dirty files
and local `main` ref stay exactly where they were, and the terminal reports that the caller
checkout is dirty and gives the remedy to commit or stash all changes, then rerun cleanup
from the clean checkout.
A clean current `main` that is strictly behind is advanced with
`git merge --ff-only origin/main`: there is no merge commit and no rebase or rebase hook.
If local `main` has commits of its own, including when it has diverged, cmru refuses before
mutation and leaves the ref untouched. The warning names the exact `ahead`/`behind` counts,
says that cmru will not rewrite the caller's history, and gives the exact remedies:
`git push origin main` for commits intended for the remote, or `git rebase origin/main`
for the operator's own local work to replay. A non-zero fast-forward result is reported with
Git's refusal output; the command has no content-conflict path.
A failed `git fetch` during this best-effort sync (REL-06) is likewise only a warning with the
fetch-and-fast-forward recovery advice: it never turns a completed release into a failure, and on a failed
release the retained-candidate path is printed before the sync is attempted.

`--allow-uncommitted` applies only to the preflight that keeps caller edits out of the immutable
remote release snapshot. It does not authorize cleanup to merge, stash, or otherwise consume
those edits. When `main` is not checked out, the existing
safe behavior remains: a clean checkout may fast-forward its local `main`, while a diverged
local `main` is left untouched rather than force-moved. A false cleanup result is reported on
the success, plan-refusal, and child-failure paths, so no path claims that the caller was synced.
When another linked worktree owns `main`, CMRU leaves that checkout and ref untouched and prints
the owner's path with `git -C <main-worktree> pull --ff-only`. Run that command in the main
worktree's environment to fast-forward it. If Git's worktree inventory is unreadable, ambiguous,
or marks the owner prunable, inspect `git worktree list --porcelain` and resolve that condition
before synchronizing.

`cmru build` uses the same transaction mechanics but stops before source release actions. Its
source is the commit the invoking checkout or worktree is on (`git rev-parse HEAD`, pushed or
not; KI-95), with no fetch and no ahead check; `--from-origin-main` selects the fetched
`origin/main` snapshot (with those checks) instead, and `--allow-uncommitted` builds the committed
state when the selected projects have uncommitted edits (otherwise they are refused). A successful
build copies logs into `<project>/logs/<commit-date>_<full-commit>/` and declared artifact
directories into `<project>/artifacts/<commit-date>_<full-commit>/`, writes a `build.json`
SHA-256 inventory, then removes its
`cmru-build-<YYYYMMDD_HHMMSS>-<scope>-<workspace-id>` worktree. `cmru publish --build-output ID`
revalidates the record and publishes those exact retained bytes through the declared push step;
it refuses any record with tracked or untracked source-tree changes, including during dry-run. A
project must ignore expected untracked generated build outputs while leaving source paths visible
to Git; ignore rules do not hide modified tracked files.
It does not rebuild, create Release records/Git refs, or promote a source branch. Built-in
publishers require existing versioned and `<prefix>-latest` Release/tag targets, verify that a
stable version tag points at the recorded source commit, and update assets in place. Generated
sidecars and `latest.json` use temporary copies, so the retained record stays valid. A custom
publisher must consume files beneath `CMRU_BUILD_OUTPUT_ROOT` and must not create or move Git
refs. A build or retention failure keeps that
worktree and prints its path; `cmru worktrees` discovers it and
`cmru abandon <absolute-path> --yes` removes it after inspection. Rebuilding the
same commit requires explicit deletion of the existing output record with
`cmru cleanup <name> --delete-build-output <id> --yes`.

> **Current recovery limit:** a post-tag publication failure is not an automatic retry.
> Preserve the worktree, the stable logs, and generated provenance; do not assume a plain
> resume will publish an existing tag (`--resume` refuses it). See
> [Post-publication recovery](#post-publication-recovery). The deliberately scoped follow-up is
> [KI-06](../KNOWN_ISSUES_TODO_BACKLOG.md#ki-06--durable-post-tag-publication-resume--open-scoped-deliberately).

## Transaction order

For a new CMRU release, the launcher first inspects the selected CMRU
configuration's wheel-builder and digest-pinned cgroup-probe images on the
Docker host. A missing image is reported with its configured reference and
`docker pull <ref>` remedy before dispatch, candidate worktree, tag, or gate
setup. The same check applies when gates are skipped because the wheel-build
step still needs both images. A dry-run may report image checks as `SKIPPED`
when Docker is unavailable; an actual release fails closed in that condition.

Every changed project releases **one after another** — its own prepare, gate,
tag, build, publish, and promote all finish before the next project's cycle
begins. This is what lets a later project resolve an earlier project's
brand-new release within the *same* `cmru release` run (an OCI image project
like `mdt-cockpit` picking up a wheel project's
just-published version, for example) instead of always trailing one run behind.

```text
caller checkout
    │  lock + reject dirty release-path edits + report (never refuse) main divergence
    │  select checked-out HEAD, fetched origin/main, or the verified feature branch
    │  record the source mode and exact immutable base
    ▼
cmru-release-<YYYYMMDD_HHMMSS>-<scope>-<workspace-id> worktree, one project at a time (project_order, changed only):
    ┌─────────────────────────────────────────────────────────────────────┐
    │  optional prepare → generate CHANGES.md → commit declared outputs  │
    │  required tester-unified gate (again if versioning adds a commit)  │
    │  refresh durable candidate branch                                  │
    │  explicit tag (if versioned) → build → publish/push                │
    │  push this exact candidate to origin/main; if main advanced, merge  │
    │    origin/main INTO the candidate (bounded, never force/rebase)    │
    │  checkpoint: record this project's HEAD as the last full success   │
    └─────────────────────────────────────────────────────────────────────┘
    → repeat for the next project, or stop and report on failure
    ▼
every changed project's immutable public artifact, each linked to its own
source commit
```

There is no in-place release mode. A local lock prevents two releases on one
clone; each project's final push integrates the exact source commit
that produced its public artifact. The durable candidate branch is refreshed
before publication and retained after complete success as the branch carrying
the tagged commit. It is also retained if final promotion fails. Publication for
a project therefore does not silently turn into a different source commit
through an automatic rebase.

### Promotion when `origin/main` advanced (REL-04)

The gate can take a long time, so `origin/main` may move while it runs. The promotion push
is then rejected as a non-fast-forward. Because the candidate is already built and published,
cmru never rebases it and never force-pushes. Instead it:

1. fetches `origin/main`;
2. reports the released project's paths that the new `origin/main` commits changed since the
   merge-base, without treating that normal concurrent-project work as a refusal;
3. merges `origin/main` into the candidate with a `--no-ff` merge commit titled
   `Merge origin/main into release candidate <tag>`, and pushes again.

The report also states that the release tag points at the candidate commit. Promotion records
the release metadata on main; main's newer project commits do not change the content that was
gated, tagged, built, and published.

This is retried at most three times, in case main keeps moving. Authentication, hook and
network failures are not a lost race and fail immediately without merging. Promotion stops
with a non-zero error (tag and published state kept; origin release branch and candidate
worktree retained; `origin/main` and local `main` unchanged) when:

- the merge conflicts or otherwise fails (the merge is aborted, the candidate is left unchanged);
- `origin/main` kept advancing for all three attempts.

The error names the exact release branch, tagged commit, and recovery: merge that release branch
into `main` with a fast-forward or `--no-ff` merge, preserving the tagged SHA, then retire it with
`cmru abandon <release-branch>`. This is explicitly a post-publication recovery path; CMRU does
not rewrite `origin/main`, undo the public artifact, or delete the retained evidence.

### Release history behaviour changes (REL-02, REL-10)

- **A non-empty plain `## [Unreleased]` section is folded into every tagged candidate before
  the gate and tag (KI-78).** For a CMRU GitHub Release-body handler, the text is appended
  verbatim inside the generated dated version section, then the exact tagged section is used
  in the GitHub Release body (`--dry-run` prints that same body). The release tag and body
  therefore describe the same notes. `--no-build`, and an image push without
  `oci-image-release`, still carry the notes in the tagged changelog but publish no GitHub
  Release body (see "Image-only release bodies" below). Failed gates,
  builds, publishes, and promotions leave source `main`'s `[Unreleased]` unchanged. No
  post-publish changelog commit is needed. The project's configured
  changelog path remains excluded from change detection. This replaces the KI-30 refusal;
  a comment-only body is still just an empty section.
- **Regenerating a stale generated section refuses over hand edits inside it (KI-68).** When
  project commits landed after a generated section's `source-end` cursor (for example on
  `--resume` of a candidate that was prepared earlier), the section is rebuilt in place from
  the project commit range, and a hand edit inside it makes that rebuild refuse (below); keep
  hand-written prose outside `<!-- cmru: generated -->` sections. A current section stays byte-identical. cmru's
  own `file:` version-bump commit (`chore: bump <prefix> to <version>`) is not project work
  and never makes a section stale, so a resumed `file:` release re-tags the same commit.
  **Hand-curating a pending generated section** (text inside it, such as a summary block or a
  reworded entry) is only safe if the SAME final commit also advances that section's
  `<!-- cmru: source-end=<sha> -->` marker to the project's current head, so cmru sees the section
  as current and keeps it byte-identical. Otherwise any project commit landing after the old
  `source-end` makes cmru need to regenerate the section from commit subjects. It used to drop
  the edit silently (seen in run-gate 23.10.0, whose release lost hand-curated text that two of
  its tests pin); since KI-68 it **refuses** instead (exit 4, before any gate or tag), listing
  up to 20 lines the generator would not produce, with no override flag. Curated release
  notes (KI-75) live in that section, so advancing `source-end` in the same commit is how they
  survive. Text that is not release notes can still be curated AFTER the release (a
  post-release commit, keeping the markers intact).

### Image-only release bodies (`oci-image-release`, KI-78)

For a project whose artifact is an OCI image pushed by its own `push` commands, the
GitHub Release body is published by `cmru handler oci-image-release --prefix <prefix>
--image <registry/repository> --cwd <dir>`, which must be the LAST command of the same
`push` step, after the image push. It runs at the ordinary publication point of the order
above, so its preconditions are facts CMRU has already established by then.

**Checked before any side effect.** At the very start of the release child, before a dry
run's `external:`-version `prepare` step, the plan, the tool-dependency check, any gate, any
tag or any image push, CMRU validates the configured command of EVERY selected project
with one function (`_validated_oci_release_image`); `cmru release --dry-run` calls it too
and refuses identically, leaving the changelog bytes unchanged, and each project's
preparation repeats it before running its `prepare` step. An invalid command is a typed
refusal (exit 4) that marks the plan refused, so no candidate is retained. It refuses a
malformed, duplicate, missing or unexpected `--prefix`/`--image`/`--cwd`; a prefix other
than the project's release prefix without `-v`; an `--image` with a tag or digest; a
`--cwd` that, resolved from the command's declared `cwd` against the project root derived
from the candidate, is not the project root holding the changelog (an absolute path is
refused); any command after it in the push step; an untagged project; a push step whose
`bake_set_*`/`no_cache_env` appends runner arguments; and another body handler in the
step. These checks keep a bad configuration out of a release. They do not make the
publication atomic.

At the handler, the remaining preconditions are:

1. The release tag is already on `origin` at the gated candidate commit (the explicit tag
   step pushed it before build and publish), and the protected `CMRU_RELEASE_TAG`,
   `CMRU_RELEASE_COMMIT` and `CMRU_RELEASE_NOTES_SOURCE` are set for the step. The handler
   derives the image tag from `CMRU_RELEASE_TAG` and reads the changelog section from
   `CMRU_RELEASE_COMMIT`, never the working tree.
2. Before any release mutation it checks that the remote tag exists and equals that
   commit, and that an existing release is for that tag and does not target another commit.
   Any absent, malformed or mismatched value refuses; it never creates, moves or deletes a
   Git ref. A missing Release is created under that tag and commit; an existing one has
   only its name and body rewritten, after it is re-fetched and its exact release ID, tag
   identity, commit target and remote tag target are verified again immediately before the
   PATCH (a change there sends nothing and refuses). No asset is listed, deleted or
   uploaded. After EVERY write (create or update) it reads the release and the remote tag
   back: the release must have the returned positive ID, the exact tag and a body equal to
   the intended body, and the tag must still be at the release commit. GitHub offers no
   conditional update and cannot make the tag check atomic with a create, so a difference,
   a missing or malformed read-back, or an unreachable one is reported as `was written, but
   ...` / `WAS WRITTEN, but reading it back ... failed`: the release may stay in place with
   the new (or someone else's) body, nothing is rolled back, the run is not reported as
   published, and it must be inspected before any retry. The read-back is by release ID with a
   finite number of retries after a create (not yet visible is not "replaced"), also checks a
   full-SHA `target_commitish`, and after any POST/PATCH that was sent an HTTP error, a transport
   failure or a malformed success body or record is read back rather than treated as a refusal:
   success only when the exact ID, tag, body and target verify, otherwise `has an UNKNOWN outcome`,
   nothing resent, nothing rolled back, inspect the release and the tag before any retry.
3. It is publication: once the `push` step has begun, a failure follows
   [Post-publication recovery](#post-publication-recovery) and never rolls the tag back.
   The handler itself is idempotent: running it again for the same tag and commit only
   rewrites the body of the same release and leaves every asset alone.

The step cannot also hold `wheel-publish`, `tarball-publish` or a second
`oci-image-release` (the later body would overwrite the earlier one); that is refused by
the same up-front validation, before any side effect. `--no-build` runs no `push` step, so
it creates no body (its configuration is still validated).

### Post-publication recovery

Once the publish (`push`) step has begun, cmru does not roll the tag back: public artifacts
may already exist. The failure message prints the tag, its object id and these commands, to
run from the source checkout:

```sh
git push --force-with-lease=refs/tags/<tag>:<object-id> origin :refs/tags/<tag>
git tag -d <tag>
cmru abandon <candidate-branch> --yes
```

then start a fresh release. Assets already published under the tag are removed with
`cmru cleanup`. `--resume` refuses a candidate whose release tag survived.

### Failure and retained candidate

If project *N* fails, cmru stops — it does not attempt project *N+1* onward.
The failed project's candidate is never promoted: promotion is the final step,
after its tag/build/publish work. `origin/main` therefore remains at the last
fully completed project, while the candidate branch and worktree retain the exact
source SHA, logs, and any generated release output. cmru does not push a source
revert commit and does not rebase the candidate after publication. If an artifact
was already published when promotion could not be completed (see the merge-promote stop
conditions above), the
artifact and candidate branch are retained as an explicit post-publication state
for operator resolution; the release engine does not claim that source history
can undo an external publication.

In every case the worktree/branch is retained for inspection. `--resume` works only when
no release tag was left behind (a pre-tag failure, or a build failure whose tag was rolled
back); after publication began, abandon and re-release.

A failed **`--dry-run`** of a NEW candidate is the one exception (KI-91): its child stops
before the candidate push, so nothing exists outside the local worktree, and the error it
printed is all there is to inspect. The worktree, branch and sidecars are discarded and the
run says so ("Release dry run failed ... were discarded"). A dry run of a `--resume`d
candidate leaves that existing candidate in place, and a candidate with a pushed backup
branch or a recorded result is never treated as a dry run's.
Use the separate local transaction command after reviewing its exact plan:

```sh
cmru abandon --dry-run
cmru abandon cmru-release-20260924_120000-example-a1b2c3 --dry-run
cmru abandon cmru-release-20260924_120000-example-a1b2c3 --yes
```

The branch argument is an exact managed branch name. Without it, CMRU displays
the complete retained release set and `--yes` confirms exactly that set. The
command refuses any transaction with publication/promotion evidence or
uncertain metadata and never removes a public Release, tag, or GHCR version.
It removes the candidate worktree and its in-worktree logs/artifacts as well as
the private candidate ref and sidecars. Run `cmru cleanup --dry-run` separately
to inspect configured remote asset pruning; `cleanup` does not remove retained
release worktrees. Precondition for any mutating `cleanup --policy`: no `cmru release`
in flight on the estate. `cleanup` takes no release lock (KI-101), and a release pushes
its tag before the publish step creates the Release, so `--policy` would select that
brand-new tag as a tag without a Release.

An early failure can happen before the release scope sidecar is written. In that
state `cmru abandon` must refuse because it cannot classify the candidate's tag
namespace or publisher policy; `--yes` does not supply that missing evidence.
When scope is recorded, use `cmru abandon --dry-run` and its reviewed plan; it
removes the origin candidate branch when the transaction records that it pushed
one. For the narrowly scoped pre-scope case, use the [manual cleanup checks and
recipe](CONSUMERS.md#recovering-candidates-without-scope-metadata) only when the
release log confirms no tag, build, or publisher started, the registered
candidate path is under the owning checkout's `.worktrees/cmru-release-*`, its
checked-out branch matches the supplied branch, the tree is clean, and the exact
origin candidate branch and attempt tag queries both succeed with no output.

A changed release tag does not automatically mean this candidate published. The plan prints the candidate head, its `origin/main` reachability, every origin tag at that head, and changed tag names. An unreachable, untagged head is retirable when every changed tag still exists elsewhere, so a successful retry's new tag cannot strand the failed attempt. CMRU still withholds a reachable or tagged head, a disappeared tag, or an indeterminate check, prints exact verification and manual-retirement commands, and rechecks the evidence before mutating. Published tags and assets are never deleted.

### Retiring an origin-only candidate (KI-35)

A candidate branch can outlive its worktree: the transaction succeeded (or was removed with
raw Git) and only the `cmru-release-*` ref on origin and orphan sidecars under the shared Git
directory's `cmru-release-scopes/` remain. Pass its exact name to `cmru abandon`:

```sh
cmru abandon cmru-release-20260917_004929-all-2d088b95 --dry-run
cmru abandon cmru-release-20260917_004929-all-2d088b95 --yes
```

When no local worktree matches, `abandon` looks the branch up on origin and **retires it only
if every commit on it is already on `origin/main`**, so the delete cannot lose source. The
delete is a lease (`--force-with-lease=<ref>:<oid>`) read back from origin, then the
transaction's sidecars are removed. `origin/main`, release tags and published assets are never
touched. A candidate holding commits that `origin/main` lacks is withheld (exit 4) with the
`git log` command to inspect them and the manual `git push origin --delete` that would remove
it. A candidate whose tip is not available locally is reported with the `git fetch` to run.
A local branch of the same name must be removed first. For a retained worktree whose
published or ambiguous state `abandon` refuses, the supported path is: confirm the release
(tag or image) exists, remove the worktree and local branch with `git worktree remove` and
`git branch -D`, then retire the
remaining origin ref with this command.

**Orphan sidecars.** When the same name has no worktree, no local branch and no origin
branch but files `<token>.*` remain under `cmru-release-scopes/` (a candidate removed by
hand, or by an older cmru that did not know every sidecar name: the 7.0.0 release left
`.untagged-publish.json` files this way), `cmru abandon <branch>` lists them with their
recorded scope, results, started untagged publications and tag push attempts. They are the
only remaining record of what that transaction published, so publication evidence withholds
(exit 4; `--dry-run` prints `Withheld (orphan transaction sidecars)` with the reason) exactly
as on every other abandon path: a recorded result, an untagged publication marked started, a
tag push attempt without a confirmed-absent record, a record that cannot be read, or, for a
scope naming an untagged or unknown project (or no readable scope), a MISSING
untagged-publication record (a transaction older than KI-98). The manual exit for a withheld
set is to confirm the published tags/Releases exist (or are unneeded), then remove the files
by hand. Without evidence, confirmation removes exactly those files; nothing else is touched,
and a sidecar name it does not know is reported, never deleted. The 7.0.0 leftovers
(`{"started": []}` records with no scope) are retirable.

A `cmru-gate-*` name is a release-gate snapshot, not a transaction: `abandon` refuses it
(exit 2) and points at `cmru gate-snapshots` / `cmru gate-snapshots --remove`.

A failed feature-source (`--from-worktree`) candidate is abandonable again (KI-86): the
source record is compared with the transaction's recorded base commit, not with the
worktree's current HEAD, which moves with the first prepare commit.

### Worked example: releasing ciu, nyxloom, and mdt-cockpit together

The former image project retired on 2026-11-05; this example uses its successor.

Suppose only these three have real changes this run (`project_order` puts
`ciu` and `nyxloom` — both wheel projects — ahead of the OCI image project
`mdt-cockpit`, which resolves their wheels at build time).

**Happy path**

```
[INFO] Release plan: 3/7 project(s) changed — releasing in order: ciu, nyxloom, mdt-cockpit
[INFO] Unchanged, skipping: cmru (no commits under cmru/ since cmru-v2.0.0 @ 1a2b3c4d)
[INFO] Unchanged, skipping: pwmcp (no commits under pwmcp/ since pwmcp-v1.4.2 @ 2b3c4d5e)
[INFO] Unchanged, skipping: tls-edge (no commits under tls-edge/ since tls-edge-v0.3.1 @ 3c4d5e6f)
[INFO] Unchanged, skipping: topos (no commits under topos/ since topos-v0.9.0 @ 4d5e6f70)

=== ciu: releasing ===
[INFO] ciu: running required release gate
[INFO] ciu: ciu-v4.8.1 → ciu-v4.9.0 (minor)
[INFO] Tagged: ciu-v4.9.0
[INFO] Pushing tags to origin: ciu-v4.9.0
[INFO] Building + publishing ciu (ciu-v4.9.0)   # wheel built + GitHub Release ciu-v4.9.0 published
[INFO] ciu: promoted release candidate to origin/main  # exact <sha A>

=== nyxloom: releasing ===
[INFO] nyxloom: running required release gate
[INFO] nyxloom: nyxloom-v0.1.0 → nyxloom-v0.2.0 (minor)
[INFO] Tagged: nyxloom-v0.2.0
[INFO] Building + publishing nyxloom (nyxloom-v0.2.0)   # wheel + 2 OCI images published
[INFO] nyxloom: promoted release candidate to origin/main  # exact <sha B>

=== mdt-cockpit: releasing ===
[INFO] mdt-cockpit: preparing release inputs   # build-push.py --build:
                                                                     #   resolves ciu-v4.9.0 / nyxloom-v0.2.0
                                                                     #   LIVE — they're already published
[INFO] mdt-cockpit: committed prepared release inputs   # package-manifests-versioned/ diff
[INFO] mdt-cockpit: running required release gate
[INFO] Building + pushing mdt-cockpit (oci-image — registry, no tag)   # image pushed to ghcr
[INFO] mdt-cockpit: promoted release candidate to origin/main  # exact <sha C>

[INFO] Released: ciu (ciu-v4.9.0), nyxloom (nyxloom-v0.2.0), mdt-cockpit (image)
```

End state: `origin/main` is at `<sha C>`; `ciu-v4.9.0` and `nyxloom-v0.2.0` are
real GitHub Releases with wheels attached; the mdt-cockpit image on GHCR was built
against those exact wheel versions. The `cmru-release-<YYYYMMDD_HHMMSS>-<scope>-<workspace-id>`
worktree is removed and the origin release branch is retained at `<sha C>`; your local `main`
is synced when possible. The retained branch is the durable record carrying the tagged commits;
merge it when necessary and retire it with `cmru abandon <branch>` after publication evidence is
preserved. A run that never pushed one (a dry run, "nothing to release", or a refused plan)
prints nothing about a branch (SPEC S-CLI.5d).

**Partial failure — before that project's own promotion**

nyxloom's gate fails. ciu already fully succeeded (checkpoint at `<sha A>`);
nyxloom's gate runs *before* its promote, so nothing new was ever pushed for
it:

```
=== nyxloom: releasing ===
[INFO] nyxloom: running required release gate
[ERROR] ... test failure ...
[ERROR] Release candidate was not promoted; origin/main was left at the last
        fully completed project. The durable candidate branch was retained.
```

`origin/main` is still exactly at ciu's checkpoint (nyxloom's gate ran
before its own promotion, so nothing new was integrated for it). There is
nothing to revert. `ciu-v4.9.0` stands. mdt is never attempted. Fix nyxloom's
test, then re-run: ciu shows unchanged (already tagged) and is skipped;
nyxloom and mdt are attempted again.

**Publication succeeds but final promotion cannot complete**

If `origin/main` merely advanced during the gate, promotion merges it into the candidate and
succeeds (REL-04), including when concurrent work touched the project's paths; the latter is
reported with the candidate-tag fact. The case below is the one that stops: the merge conflicted
or otherwise failed, or `origin/main` kept moving.
mdt-cockpit's `prepare` succeeds, its image is built and pushed, but the final candidate
promotion stops:

```
=== mdt-cockpit: releasing ===
[INFO] mdt-cockpit: committed prepared release inputs
[INFO] Building + pushing mdt-cockpit (oci-image — registry, no tag)
[INFO] ... ghcr push succeeded ...
[ERROR] mdt-cockpit: release artifacts are published, but origin/main was NOT advanced. The
        release branch origin/cmru-release-20260818_195012-all-abc123 carries tagged commit
        <sha C>. Local main was left untouched. Recovery: merge that branch into main
        (fast-forward or --no-ff, preserving the tagged SHA), then run
        `cmru abandon cmru-release-20260818_195012-all-abc123`.
[ERROR] The published release was retained at
        .../cmru-release-20260818_195012-all-abc123 on branch
        cmru-release-20260818_195012-all-abc123; do not repeat the release.
```

`origin/main` remains at `<sha B>` (nyxloom's completed commit); `ciu-v4.9.0`
and `nyxloom-v0.2.0` are untouched, and the mdt candidate remains on the durable
branch at `<sha C>`. The artifact is intentionally retained for operator
resolution together with the release branch and worktree. Follow the printed
merge-then-abandon recovery; do not repeat the release. After recovery, a fresh run may skip
already released projects.

**Full abort — the first project fails before promotion**

If ciu's own gate had failed instead, `origin/main` never moved and the durable
candidate branch contains the prepared candidate for inspection. No revert is
needed because no failed candidate was promoted.

## Project author contract

Every releasable project must declare a meaningful `steps.run-tests` command.
It must invoke the project’s real gate in `tester-unified`, not the developer
container. Set `CMRU_TESTER_UNIFIED_IMAGE` explicitly in the estate's
`[orchestration.defaults.env]` (or in the project's `[env]` when it owns a
different requirement), then use
`cmru tester-gate --cwd <project> -- <command>` in the command
declaration: it resolves the cockpit bind mount to Docker's host-visible path,
mounts only the isolated release worktree at `/worktree`, and executes without
a shell. cmru refuses to tag or publish a changed project with no such step.

Use `steps.prepare` only for mechanical, deterministic release input changes.
List every tracked output in `release.commit_generated`; cmru rejects an
undeclared write. A prepare step that derives a version writes it to
`<project>/cmru.vars`, and the project declares `version.strategy =
"external:VAR"`. cmru then creates the annotated tag after the prepared source
is gated and integrated. The source-first release transaction creates its tag
explicitly before publication. The retained-build publication path only updates
existing Release/tag targets and refuses a missing target.

OCI projects must not push while gathering generated provenance. Build privately
first, commit/promote declared provenance, then run the separate registry push.

CMRU also generates `CHANGES.md` for every project unless it explicitly configures
`release.changelog = false`. It writes the history after `steps.prepare`, before the
gate, and commits it with the declared mechanical outputs. Do not list the default
history file in `commit_generated`; it is already an allowed generated output. Tagged
releases carry a version heading. No-tag image flows carry a source-revision
heading and resume from the source cursor recorded in the prior generated entry.

**Known sharp edge (build-all-projects-after-another):** the clean-tree guards
above (`release_cmd`'s dirty-tree check, `commit_generated`'s undeclared-write
check) are repo-wide, not scoped to the current project. Since projects now
build sequentially in the same worktree, a build/push step that leaves behind
any stray non-`.gitignore`d file *anywhere* in the repo will be blamed on
whichever project runs next, with a confusing "working tree is dirty" error
pointing at files that project never touched. Not currently triggered — every
existing step's output already lands under an ignored path (`build/`,
`logs/`, etc.) — but keep any new step's outputs ignored or declared, since
nothing currently enforces per-project scoping here.

## vbpub gate adoption

The following release gates are now declared through `cmru tester-gate`:

| Project | Current state | Required follow-up |
|---|---|---|
| ciu | Full pytest coverage floor | `run-ciu-tests.py` |
| cmru | Contract-2 resource observation on the native-R2 `mutation` and `assay-first-release-r2` lanes only (other lanes declare memory/PID limits without event evidence, KI-77); every candidate uses the standing release rule's R2 deferral (KI-79/KI-159, operator decision 2026-11-18; no version window) | `run-gate gate` for full R2; `run-gate release-gate` records the owed R2 only |
| nyxloom | Full unit/contract suite | `pytest tests -q` |
| MDT | Source-first release-flow and OCI-staging contracts | focused `unittest` modules |
| pwmcp | Resolver and builder contracts | `pytest tests -q` |
| tls-edge | Hermetic standalone render and config validation | `render_standalone.py --check --defaults-only` |

The release engine still rejects any future project with no gate before remote
main, tags, or public artifacts change: a missing gate is not a passing gate.
