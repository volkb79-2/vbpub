# CIU

CIU renders and runs Docker Compose stacks from layered templates, with secrets,
host-aware paths, and multi-stack orchestration built in. It ships **one**
console entrypoint, **`ciu`**, a flat verb dispatcher:

- identity and evidence: `ciu --version` (also `ciu version`), `ciu provenance [--json]`
- **Cross-profile secret producers are declarable** (`produced_by`, S13.6): an ASK_VAULT directive names the profile whose deployment provisions its Vault path, so a partial selection refuses upfront naming producer + path + remedies instead of failing mid-deploy with only the path.
- **Honest provenance for mixed fleets** (`[deploy.provenance] vendor_images`, S17.5): declare third-party image references; running pins report `vendor-pinned`, drifted pins report `mismatch`, and `verified-match` becomes reachable on all-vendor deployments (provenance JSON at schema_version 2).
- **Guided repo scaffolding** (`ciu init`, S19): generates a validated global defaults template, gitignore entries, and optional stack skeletons — templates ship inside the wheel, existing files are never overwritten. `--hooks NAME1,NAME2` (S19.1) additionally copies shipped, revision-stamped hook templates into every scaffolded stack.
- read-only service data: `ciu resolve [--profile P ...] [--stack S] [--service X] [--live] --json` reports identities from rendered config, including an explicitly selected optional profile, and `ciu exec [--profile P ...] <stack>[:<service>] -- ARGV...` runs exact argv in one already-running service. Interactive terminal use gets a TTY automatically. `ciu profiles` also lists without persisting rendered config.
- **One-shot service commands**: `ciu run [--detach --json] [--events-fd N|--events-file PATH] <stack>[:<service>] -- ARGV...` runs exact argv in a fresh container using the rendered service's user, mounts, secrets, network and cgroup settings. See [why it owns this lifecycle](docs/DESIGN-GUIDE.md#why-ciu-run-uses-a-fresh-one-shot-service-container) and the [copyable consumer guide](docs/CONSUMERS.md#23-run-one-command-in-a-fresh-rendered-service-ciu-141).
- dry-run hooks: `ciu up --dry-run` skips `post_compose` hooks unless the hook module has the literal `DRY_RUN_SAFE = True` declaration; skipped modules are not imported. See [the hook guide](docs/CONSUMERS.md#14-preflight-a-config-change-without-deploying-ciu-check-s134a--s95) and [the design rationale](docs/DESIGN-GUIDE.md#why-reporting-and-dry-run-paths-do-not-run-live-hooks).
- **Hook authoring contract in one place** (CIU-243): [CIU.md §Hook authoring](docs/CIU.md#hook-authoring-s9) now states the full contract a consumer hook must satisfy — every `ctx` member, the optional check-time `validate_config` (S9.5, with its `ERROR`/`WARN` routing), `DRY_RUN_SAFE` and what `--dry-run` skips, declaration order and idempotency, and the "a hook may use `docker run` where CIU has no verb" rule — and links the check-time detail in [CONSUMERS §14](docs/CONSUMERS.md#14-preflight-a-config-change-without-deploying-ciu-check-s134a--s95) instead of contradicting it.
- **An OFFLINE lane, and a guide for adopting an existing compose stack** (CIU-248, CIU-244): a root that only renders and validates declares `offline = true` in its own committed `ciu.global.defaults.toml.j2` `[ciu]` table, and then `ciu env generate` + `ciu check` + `ciu render` run with no Docker socket, no `docker` group and no `DOCKER_GID` — no network created, no TLS probe, and the gid written as the placeholder `offline` that a container-starting verb refuses (regenerate on the host lane with the explicit `ciu env generate --online`). `ciu up --dry-run` now creates nothing. Converting an existing `docker-compose.yml` is a walkthrough: [ADOPT-EXISTING-STACK.md](docs/ADOPT-EXISTING-STACK.md). Why it is a root property and not an ambient variable: [DESIGN-GUIDE](docs/DESIGN-GUIDE.md#why-the-offline-declaration-is-a-root-property-ciu-248); pasteable commands: [CONSUMERS §28](docs/CONSUMERS.md#28-convert-an-existing-compose-stack-and-run-an-offline-lane-ciu-244-ciu-248).
- worktree resource isolation: project-built image tags include the linked checkout's instance id; pulled images and the primary tag stay unchanged. A build refuses if its final tag is named by the primary's rendered image map, and a linked checkout without a resolvable CIU identity refuses an unscoped Bake unless `--allow-shared-tag` is supplied. Before `up`, an explicit container name already owned by another or unknown checkout is refused. Configure the v7 shared-tag escape hatch only for consumers that need it. See [why these guards are separate](docs/DESIGN-GUIDE.md#why-worktree-images-and-explicit-container-names-have-separate-guards-ciu-117-and-ciu-104) and [the worktree adoption example](docs/CONSUMERS.md#26-isolate-worktree-image-tags-and-check-explicit-container-names-ciu-117-ciu-104).
- managed instances: `ciu worktree create|adopt|ensure|rm|list|inspect|up|exec|lease|branches|reap` — `create` allocates one Git workspace and prepares every committed CIU root inside it; invoke follow-on worktree verbs from the same selected CIU root (or pass it with `--root-folder`) so CIU looks up that root's record. `create`, `adopt`, and an absent-worktree `ensure` accept `--profile P1,P2` to store the initial service-profile selection in the selected root's instance overlay. A requested base ref is snapshotted to one commit before allocation and that same commit is validated and checked out. `create --up` also starts profiles declared in `[ciu.worktree].up` in one deploy invocation, preserving the checkout if startup fails. Initial overlay requests are validated before allocation and checkpointed in a durable schema-v5 record; the marker clears when allocation first reaches `ready`, so a later interrupted root repair cannot replay the original overlay over operator edits or deletion (CIU-135; see the [design rationale](docs/DESIGN-GUIDE.md#workspace-and-root-identity) and [consumer example](docs/CONSUMERS.md#2-create-a-managed-workspace)). `ensure` refuses ignored overlay options and mismatched explicit base/directory constraints. Both `ensure` and managed `up` verify a present network by Docker object id or CIU owner label; an indeterminate Docker permission error refuses instead of being treated as absence. Failed allocation verification is reported as `runtime-verification-failed`; `runtime-collision` is reserved for proven identity or ownership conflicts. Legacy unlabelled networks require a one-time `--adopt-existing-network` claim before an object id is saved. A checkout whose first reset may have run but was not checkpointed is preserved for operator recovery. [The profiles run together so cross-profile preflights see the full selection](docs/DESIGN-GUIDE.md#why-worktree-startup-is-one-declared-combined-deploy). Markerless Git families remain valid record-only worktrees with no fabricated CIU runtime. `worktree up --all` starts the full default deploy set. Root-specific profile work remains an ordinary stack command from that root. `branches` surveys mergedness, tracked/untracked changes, and ignored state; `-y` prunes only clean merged unmanaged checkouts without protected ignored state. `rm` verifies markerless cleanup against the target CIU root and its resource labels, refuses dirty changes without `--discard-changes BRANCH`, and keeps an unmerged branch by default. `.assay/` and any path component named `vol-*` are protected ignored state; a protected descendant is found even when Git reports only its ignored parent, and an incomplete bounded scan treats the group as protected. Pass the exact `--discard-protected-state BRANCH` to remove it. Fully inspected logs, artifacts, evidence, and other ignored paths are disclosed as unclassified and removed. `--force` can leave resources behind when cleanup identity cannot be verified. A deregistered leftover is adopted only after an identity-scoped `ciu clean` proves its dead instance's Docker resources are removable: CIU cleans by the instance id recorded in the exact shared workspace record, releases that record's lease only after the clean succeeded, and refuses — leaving the checkout on disk — when nothing can name the instance or the clean fails (`--dry-run` predicts the clean or the refusal) (CIU-183). See the [removal rationale](docs/DESIGN-GUIDE.md#why-worktree-removal-preserves-refs-and-reports-ignored-state-ciu-151153154) and [consumer examples](docs/CONSUMERS.md#5-remove-and-read-the-removal-document). `reap` is the same survey-then-act shape for DOCKER resources — it sorts every resource group into seven closed categories and on `-y` destroys exactly the four that a record, a lease or a `ciu.instance` label proves are disposable, never the unattributable or ambiguous ones (which no flag can select), and disposes of a surviving checkout by running `ciu clean` there rather than by a bare docker removal
- worktree removal reports: `rm --json` schema 2 separates ignored entries left for checkout deletion (`discarded_state`) from entries `ciu clean` already removed (`removed_by_clean`). It reports why each protected entry needs consent (`name`, `descendant`, `walk-capped`, or `unreadable`); one 100,000-entry walk budget covers the whole checkout. A protected-to-lower-class change during cleanup is accepted, while new or growing protected state still refuses.
- permission-specific worktree retry: after Git confirms `EACCES`/`EPERM`, `--root-escalation BRANCH` authorizes the S6.5 helper for validated failed descendants under that exact checkout. Without consent, JSON provides a retry command backed by durable cleanup and Git identity evidence, including when Git already dropped its registration. Before helper dispatch CIU re-derives the host checkout path from mount information and requires an exact match with the shared record; inside the helper, parent and target device/inode identities must still match. The bind excludes submounts, and the helper refuses if its mount table reports a mount below the checkout parent. This retry requires Docker CLI and Engine 25.0.0 or newer. Deferred resume walks the leftover checkout with a fixed entry limit and refuses entries newer than the saved checkpoint. It accepts a nested `.assay` or `vol-*` component under an ignored parent only when the checkpoint recorded that parent as protected with reason `descendant`; name-only, size-capped, unreadable, and non-protected entries do not authorize additional nested names. The walk repeats immediately before local deletion. This consent is separate from `--discard-protected-state BRANCH`; `--force` does not grant root access. Failed retries keep the full remaining-path list in JSON and cap the diagnostic at 20 paths plus the total. See the [removal rationale](docs/DESIGN-GUIDE.md#why-worktree-removal-preserves-refs-and-reports-ignored-state-ciu-151153154) and [consumer examples](docs/CONSUMERS.md#5-remove-and-read-the-removal-document).
- managed startup verification: direct native and shipped `ciu up` from a managed worktree verify its saved identity and live Docker network before network setup, after network creation, and immediately before Compose starts. Explicit `ciu env generate` also verifies ownership before creating or attaching a network. If the local CIU record is missing but the shared workspace record proves the checkout is managed, direct startup refuses; `ciu worktree ensure NAME` restores the record from its durable snapshot. The final check is point-in-time because Compose resolves networks by name and Docker offers no atomic handoff from CIU's inspection to Compose's later lookup. Unproven replacements and unreadable CIU-root sibling records fail with `runtime-verification-failed`; `runtime-collision` means a duplicate identity or proven foreign owner. For worktree verbs, `--root-folder` must name the exact selected CIU root or the Git-family root; when the family root is selected, the invocation directory chooses the nearest nested CIU root. See [the design rationale](docs/DESIGN-GUIDE.md#workspace-and-root-identity) and [consumer guidance](docs/CONSUMERS.md#2-create-a-managed-workspace).
- **One registered CLI** (7.20, BREAKING surface; `docs/CLI-SURFACE-DECISIONS-20261104.md`): every verb, option and constraint is declared once with `libraries/cli-extended`, so help, `--json`, `--yes`, `--dry-run`, `--traceback`, exact option spellings and the reviewed surface (`docs/cli-surface.json`, SPEC S10.8) derive from it. No short options (`-y` is `--yes`, `-d` is `--dir`), no prefix abbreviations. `ciu doctor` checks the environment; `ciu skills install` installs the agent skills this wheel ships (run it after every upgrade); `ciu <group> --help` lists a group (`env`, `show`, `governance`, `secrets`, `host`, `worktree`, `schema`, `skills`). The shipped skills are **checked against this surface** (CIU-219, SPEC S10.9): a documented flag that the registry does not accept, or a documented verb that does not exist, fails the suite, and so does a registered verb the skills never mention.
- machine interfaces: `ciu schema capabilities [--json]` — a versioned, closed capability allowlist
- single stack: `ciu up --dir <stack>` accepts the shared `--deploy` and `--healthcheck` actions (`--healthcheck` gates that stack after it starts); `ciu down --dir <stack>` stops only that stack's running Compose project ([why](docs/DESIGN-GUIDE.md#stop-one-stack-without-stopping-its-neighbors)); also `ciu render` and `ciu dev <stack>`
- multi-stack / multi-host: `ciu up`, `ciu down`, `ciu clean`, `ciu status --gate` (by host profile)
- failure explanation: `ciu diagnose [--project NAME] [--json]` (read-only)
- per-stack status: `ciu status [--profile NAME] [--json]` — compose project, containers, health (read-only)

(The former separate `ciu-deploy` script is withdrawn — its actions are now
verbs.) The canonical feature list and CLI surface is **[docs/FEATURES.md](docs/FEATURES.md)**;
normative behaviour is defined in [docs/SPEC.md](docs/SPEC.md); the task guides
under [docs/](docs/README.md) are the place to start.

The top-level `ciu --version` option is supported for estate-wide CLI
compatibility and prints `ciu <version>` on stdout before exiting 0.
`ciu version` remains the equivalent verb. The rationale is in
[the design guide](docs/DESIGN-GUIDE.md#top-level-version-compatibility).
See [CHANGES.md](CHANGES.md) for the historical release record and the change
list generated for each future release.

## Workspace identity and nested roots

CIU selects the nearest committed `ciu.global.defaults.toml.j2` above the
invocation directory (or `--dir`). Use `--root-folder PATH` when an explicit
containing root is required; CIU never uses ambient `REPO_ROOT` to choose a
root. `ciu worktree create` scans the selected base commit with `git ls-tree`,
so ignored or uncommitted `ciu.global.instance.toml.j2` overlays cannot create
an accidental runtime root.

The global defaults file marks a CIU root; `ciu.defaults.toml.j2` marks a
native stack inside it. A root that has global defaults but no stack is valid:
`ciu clean` prints `[INFO] global-only root: nothing to clean` and exits 0;
`ciu clean --vanilla` there still removes the workspace identity network and
the generated reset files.
For multi-root worktrees, removal uses `ciu clean --dry-run` to plan every
sibling and the selected root before its first cleanup; `--dry-run` reports the
same root-plan blockers. See the
[design rationale](docs/DESIGN-GUIDE.md#global-only-roots-and-stack-cleanup)
and [removal example](docs/CONSUMERS.md#5-remove-and-read-the-removal-document).

The shared workspace identity is a six-character lower-case base-36 value
derived from the physical checkout path. A nested CIU root receives its own
path-derived identity; generated facts are written to the exact, versioned
`<ciu-root>/ciu.instance.generated.toml` record. Runtime names include both
identities when they differ, which keeps same-named stacks under two roots
isolated. The rationale and collision/namespace rules are in
[docs/DESIGN-GUIDE.md#workspace-and-root-identity](docs/DESIGN-GUIDE.md#workspace-and-root-identity);
copyable commands and config are in [docs/CONSUMERS.md](docs/CONSUMERS.md).
When an older generated identity format is read, CIU migrates it only after
checking that no Docker resource still carries the old identity; if resources
remain, `ciu clean --identity <old-id>` removes only resources labeled for that
identity. An interrupted `worktree adopt` resume also compares HEAD with the
recorded target and refuses if the checkout moved, preserving newer commits.
`ciu worktree create` reports `ready` only after every CIU root committed at
the allocated checkout's exact commit has generated facts and a matching entry
in the shared workspace record. Initial overlay options are validated before
allocation and saved with the exact rendered payload; `ensure` replays that
payload only for an interrupted first setup, and refuses conflicting files
instead of replacing them. New v4 records distinguish created worktrees from
adopted worktrees so only adoption may reuse a pre-existing runtime network;
older records retain an unknown origin when migrated.
Once ready, the overlay remains operator-editable. While
those roots are being prepared,
inspection reports `allocating`; a recoverable failure reports
`recovery-required`, and `ciu worktree ensure NAME` retries it. If CIU cannot
prove the checkout's exact commit, it keeps the allocation non-ready rather
than guessing which roots to prepare. See the
[readiness rationale](docs/DESIGN-GUIDE.md#workspace-and-root-identity) and
[worktree example](docs/CONSUMERS.md#2-create-a-managed-workspace).

When a worktree's Git root is only an aggregate for nested CIU roots, its
`ready` family record has no runtime identity of its own (`runtime` contains
two nulls); each discovered CIU root is initialized separately. The record
reader distinguishes that shape from a malformed CIU-root record using the
exact root marker: only a genuinely absent marker path permits null/null.
The marker must resolve to a regular file; a directory, dangling symlink, or
unreadable marker is refused, as are partial identities.
`ready` is written only after every committed root at the allocated checkout's
recorded allocation commit has readable generated facts and its root entry is
recorded in the shared workspace metadata. Until then inspection reports
`allocating`; a recoverable preparation failure reports `recovery-required`. The
`ciu worktree ensure` command retries incomplete preparation and checks older
ready records for the same evidence before returning them. A partial checkout with a saved fork point resumes against that exact
commit while preserving later commits. If a no-fork-point checkout moved from
its provable target, `ensure` refuses and preserves it; it never hard-resets an
existing worktree during resume. An older `ready` record that cannot be
verified is demoted to `recovery-required` before refusal.
See the [aggregate-record rationale](docs/DESIGN-GUIDE.md#aggregate-family-records-and-runtime-identity)
and [consumer example](docs/CONSUMERS.md#2-create-a-managed-workspace).

> **ciu builds-and-runs; cmru releases.** ciu is the **inner loop** (build local images,
> run the stack on this host); its sibling **cmru** is the **outer loop** (version + publish
> products). For the full role/overlap map and the border question, see
> [../docs/ciu-vs-cmru.md](../docs/ciu-vs-cmru.md).

## Working with the rest of vbpub

- **cmru** owns versioning, the isolated release gate, publication, and release
  history generation. CIU owns the stack behavior that is being released; do
  not hand-tag CIU releases.
- **nyxloom** can put parallel implementation tasks in CIU worktrees. Each
  worktree receives a durable logical identity, exact CIU-root translation,
  local sparse override, Compose network, volumes, and optional
  shared-infrastructure setup; CIU's primary-worktree capacity
  policy protects the host when those tasks run concurrently.
- **assay** can consume `ciu provenance --json` before a live evidence lane to
  record the checked artifact identity.
- **mdt-cockpit** provides the real host systemd slices
  that governance uses. CIU verifies a configured slice rather than silently
  letting Docker create an unbounded transient one.

CIU governance does not add per-container RAM, swap, reservation, CPU, IOPS,
or bandwidth caps by default. Set keys such as `mem_limit`, `mem_reservation`,
`read_iops`, and `write_iops` in a stack's
`[<root>.governance]` table or the global `[governance]` table only when the
project wants those limits; service-authored Compose keys remain authoritative.
The explicit controls include `mem_limit`, `mem_swap_limit`,
`mem_reservation`, `cpus`, `read_iops`, `write_iops`, `read_bps`, and
`write_bps`.
The host's parent-slice limits continue to apply independently. See the
[pasteable consumer example](docs/CONSUMERS.md#configure-ciu-resource-limits)
and the [design rationale](docs/DESIGN-GUIDE.md#governance-resource-limits).
Fresh `ciu init` scaffolds the complete `[governance]` table with
`enabled = false` and every cap unset, so operators can review and configure
the options in their generated config.

## Two ways to ship a stack

A project maintainer can offer **both** deploy paths from the same repository,
side by side:

| Path | File the admin runs | What it gives |
|---|---|---|
| **Plain compose** | a hand-written, committed `docker-compose.yml` | works with `docker compose up` — or `ciu up --dir <stack> --shipped` to add env/network/preflight |
| **CIU-managed** | `ciu.compose.yml.j2` → rendered `ciu.compose.yml` | secrets, configfiles, hostdirs, host-aware paths, orchestration |

CIU renders its compose to **`ciu.compose.yml`** (gitignored), so it never
touches a hand-written `docker-compose.yml`. An admin who has never heard of CIU
can still `docker compose up` the committed file; the CIU path is additive.

`ciu up --dir <stack> --shipped` runs the pre-shipped `docker-compose.yml` *through* CIU — loading
the workspace identity, ensuring/attaching the workspace network, and running the DooD
reachability preflight first — so even the "plain" path gains consistent
machine-identity env interpolation and network wiring that bare `docker compose`
lacks (see [docs/CIU.md](docs/CIU.md)). A shipped stack deployed without
`deploy.project_name`/`environment_tag` runs under the **workspace-identity
compose project** (`repo_name-instance_id-stack`, derived from this
checkout's own generated identity facts) — unique per checkout, and the exact name `ciu clean`
enumerates, so a config-less stack still tears down to zero objects (S8.7/S6.4a).

## Why CIU over a plain `docker-compose.yml`

1. **Real secrets, never in the file.** Seven directives (Vault read, generate-to-Vault, generate-local, ask-external, ask-file, ephemeral, ask-host; S4.2) resolve secrets, write them as `0440` files, and mount them at `/run/secrets/<name>`. Three layers guarantee values never reach the YAML or logs: stringify-guards (S4.21), a post-render plaintext scan (S4.22), and redacted `--print-context` (S4.23).
2. **Secure-by-default first run.** `GEN_LOCAL`/`GEN_TO_VAULT` mint a strong random secret on first run and reuse it forever — the file *is* the state, idempotent (S4.11). Clone, run, get unique credentials; no default-password footgun.
3. **One template adapts to every host.** Compose and app-config files are Jinja2-rendered against layered TOML + machine facts (UID/GID, docker group, network name, physical paths, FQDN/TLS) **and the deployment selection** (`ciu.selected_profiles` / `ciu.deployed_stacks`, S3.12) so a stack can derive "is upstream X deployed" instead of hardcoding it. Admins tune TOML overrides (S3.3), not the maintainer's compose. Every render uses Jinja's `StrictUndefined` (S3.2): a mistyped or missing reference at any depth — `{{ deploy.environment_tg }}` where you meant `environment_tag` — fails the render naming the bad reference, instead of silently producing a wrong compose/config file (e.g. a container misnamed `dstdns--postgres`).
4. **DooD / path correctness for free.** CIU computes physical bind paths so a stack runs identically in a devcontainer, native host, and CI (S1.9). A hand-written `./vol-data` mount silently breaks under docker-outside-of-docker. Every compose invocation also passes `--project-directory <repo root>` (S8.1a) so a stack's `build.context`/`dockerfile` resolve repo-root-relative — a deliberate exception to CIU's usual stack-dir-relative convention (hostdirs, secrets, configfile paths), made because a Dockerfile `COPY` of a repo-shared asset needs the repo root, not the compose file's own directory (`docker compose`'s default). `ciu dev` (S5a) shares the same repo-root-relative `build.context`/`dockerfile` convention (CIU-79) — it runs a plain `docker build` with no `--project-directory` equivalent, so CIU resolves `context` itself before invoking it.
5. **Hostdir provisioning & ownership.** Pre-creates volume dirs with correct owner/mode, can seed initial content, and fixes ownership via a helper container even when the operator isn't root (S6.3/S6.5/S6.6) — no chown-init-container boilerplate. Fixed-UID images (postgres 999) just work.
6. **Multi-stack / multi-host orchestration.** `ciu up` runs stacks in numeric phase order, gates on health (`starting` ≠ healthy, S7.7), and supports host profiles with `topology_overrides` for cross-host addressing (S7.4/S7.5a).
7. **Fail-fast before anything starts.** A static validation catalog (S11) and a typed exit-code contract (S10.3) catch errors pre-launch; a vault-backed stack aborts if no token resolves (S7.6). **`ciu up` runs `ciu check`'s full static pipeline itself, by default** (S13.4c) — before STEP 1, before any hostdir, secret or container exists — and refuses on any ERROR-severity finding, including one from a stack's own `validate_config` hook. You no longer have to remember to run `ciu check` first. `--skip-check` is the break-glass escape and announces itself. A hook finding can now be a `("WARN", "…")` pair instead of a bare error string (S9.5): WARN findings are printed and do **not** block, so "worth knowing" and "must block" are finally different things.
8. **Readable live diagnostics without corrupting logs.** Add `--log-prefix-time-short` to
   any CIU invocation for `HH:MM:SS [INFO]`/`[WARN]`/`[ERROR]` output. Severity is coloured
   on an interactive terminal only; redirected logs stay plain text.
8. **App config as mounted files, with composite secrets.** Configfile mounts (S5) render a full app config — including DSNs that embed credentials via `secret()` (S5.4) — and mount it read-only, replacing sprawling `APP__*` env blocks.
9. **Declarative bootstrap hooks + clean lifecycle.** Three structured hook points (S9) handle things like "unseal Vault, persist its minted root token into the stack's secret store with `persist:'secret'` (S9.4a), hand it to later stacks" — non-secret facts go to `[state]`, credentials never do (S3.4a). **The defaults can also lock hook NAMES** (`[<root>.required_hooks]`, S9.1a): `ciu check` refuses a merged config that dropped one of them, while a site override still appends by restating the list ([why](docs/DESIGN-GUIDE.md#why-the-defaults-lock-hook-names-ciu-226)). `ciu up --dir <stack> --reset` tears down one stack's containers, volumes, and rendered outputs (S6.4); `ciu clean` does the same for a profile selection — and removes the identity-scoped networks too (S6.4a), keeping nothing silently: a main-workspace clean names its deliberate keep, an instance clean leaves zero objects behind or fails. If Compose teardown fails, CIU preserves host directories and rendered config unless an exact project-label inspection succeeds and finds no remaining containers.

## When *not* to use `ciu`

- Trivial stacks with no secrets — CIU's model is overhead to learn.
- Environments that need a literal `docker-compose.yml` for other tooling (Swarm, k8s importers, CI that expects that exact filename) — ship one and offer `--shipped`.
- Operators who want to read exactly what runs with no generator in the loop.

## File hierarchy (starter)

Per stack directory, three categories of file coexist. Only the first is
committed; the rest are machine-generated and gitignored.

```
my-stack/
  ciu.defaults.toml.j2     # COMMITTED  — stack config template (the stack marker)
  ciu.toml.j2              # COMMITTED  — OPTIONAL sparse override (S3.1a); NOT auto-created
  ciu.compose.yml.j2       # COMMITTED  — compose template
  config.toml.j2           # COMMITTED  — optional app configfile template (S5)
  docker-compose.yml       # COMMITTED  — OPTIONAL hand-written compose (--shipped path)

  ciu.toml                 # gitignored — rendered stack config (keeps [state])
  ciu.compose.yml          # gitignored — rendered compose (what CIU runs)

  .ciu/                    # gitignored — machine-owned, do NOT edit:
    ciu.compose.overlay.yml  #   secrets + configfile mounts (S4.17)
    secrets/<name>           #   materialized secret files (0440)
    rendered/<svc>/<cfg>     #   rendered configfiles
    lock                     #   per-stack run lock
```

At the repo root: `ciu.global.defaults.toml.j2` (committed, the root marker),
`ciu.global.toml.j2` (committed, OPTIONAL sparse override — not auto-created),
`ciu.global.instance.toml.j2` (gitignored sparse per-checkout override, yours
to edit after any initial managed-lifecycle selection — CIU does not rewrite
it after the worktree becomes ready), `ciu.instance.generated.toml` (gitignored,
CIU-owned identity facts, rewritten in full by every `ciu env generate`), the
rendered `ciu.global.toml` (gitignored), `ciu.env` (gitignored **legacy
write-only** machine-identity export — see below), and, for managed linked
checkouts, `ciu.worktree-instance.json` (gitignored durable
identity/lifecycle state).

The shared family record at `<git-common-dir>/.workspace-instances/` owns the
generic Git lifecycle and lease; the CIU record remains the compatibility-facing
view for CIU root preparation and its existing JSON contract.

**Where instance identity lives (7.7.0, BREAKING).** `ciu env generate` writes
its six identity facts — `repo_name`, `instance_id`, `network`,
`physical_repo_root`, `repo_root`, `public_fqdn` — into
`ciu.instance.generated.toml`'s `[ciu.instance.generated]` table, and that
table is now the **only** record CIU itself reads them from. `ciu.env` is
still written, with the identical key set, so a shell can `source` it; no
identity fact is read back from it. Every verb also **seeds those six
variables into its own environment from the table, overwriting whatever your
shell exported** — that is what stops a sibling checkout's sourced `ciu.env`
from steering this one, and it means `ciu env generate` (or the table itself),
not an `export`, is how identity changes. The machine facts are also written
to the versioned `[ciu.instance.machine]` table; `ciu.env` carries their
shell-export spelling (`CONTAINER_UID`, `DOCKER_GID`, `ENV_TYPE`,
`PUBLIC_TLS_*`, …) for consumers that explicitly source it. If you have
tooling that PARSES `ciu.env` (rather than sourcing
it), see
[docs/CONSUMERS.md §11b](docs/CONSUMERS.md) for the migration, and
[docs/SPEC.md S3.1c](docs/SPEC.md) for why the source of truth moved.

Automation surfaces are versioned and closed: `ciu worktree
inspect|list|rm --json` (and the lifecycle verbs with `--json`) emit one
`schema_version: 1` document with a closed `operation`/`status` vocabulary and
freshly derived Git facts — never inferred from a name or stale record —
`ciu worktree up` starts one selected instance under its own identity; a
committed `[ciu.worktree].up` profile list is started as one combined deploy,
and `ciu worktree create NAME --up` combines creation and startup,
`ciu worktree exec LOGICAL [--target ALIAS] -- ARGV...` runs exact argv
(no shell) in that root or inside its declared already-running container
target (S16.7). `ciu schema capabilities --json` lists the shipped machine
contracts. See [docs/DESIGN-GUIDE.md](docs/DESIGN-GUIDE.md) (why) and
[docs/CONSUMERS.md](docs/CONSUMERS.md) (how).

A repo can also cap how many managed worktree instances run at once via
`[ciu.worktree].max_concurrent_instances` (default: unlimited, no cap) —
see [docs/CONFIG.md](docs/CONFIG.md) for the config table and
[docs/CONSUMERS.md](docs/CONSUMERS.md) for a worked example of setting and
verifying it.

The rule of thumb: a `.j2` suffix means *template* (input); strip it to get the
*rendered* output. Everything under `.ciu/` and every rendered output is
gitignored; copy the ready-made rules from [`.gitignored.ciu`](.gitignored.ciu).
Full reference: [docs/CONFIG.md](docs/CONFIG.md#file-roles-and-layering-s31s33).

## Quick start

```bash
pip install -e .                 # install (see docs/README.md for build/wheel)
ciu env generate --root-folder <repo>           # detect machine facts → identity table + ciu.env (S2.8)
eval "$(ciu env print)"                          # export them into THIS shell (S3.1c)
ciu up --dir <repo>/<stack>                      # render + run one stack
ciu up --profile <host-profile>                  # orchestrate many
ciu up --layout <name>                           # push a named host→bundles plan (S7.5c)
ciu show layouts                                 # list declared [deploy.layouts.<name>] (--json too)
ciu secrets host <host> --materialize            # pre-Vault local secrets per host (S14.3a)
```

`ciu --help` and `ciu <verb> --help` list the public commands and their options.

## Render a named operational mode (`ciu up --mode`, CIU-249)

A stack often has more than one operational state: a **one-time install**, a
**repeatable reconfigure**, and ordinary steady state. A *mode* names which
files a stack renders for one of those states. You declare the modes in your
root's own global config under `[deploy]` (`default_mode` and
`[deploy.modes.<name>]` with `compose_templates`, `env_overrides` and a
`repeat` precondition), put the named compose templates in the stack's
directory, and select one on either `ciu up` path:

```bash
ciu up                              # the declared default_mode
ciu up --mode init                  # the init file set, via the profile path
ciu up --dir applications/app --mode init   # same mode, single-stack path
```

The mode's templates merge over the base render as real Compose overlays; a
bare `ciu up` in a root that declares no modes is byte-identical to before.
**Your stack's mode is a lifecycle fact, not a flag:** ciu records in
`<stack>/.ciu/mode-record.json` which mode last SUCCEEDED, `ciu up --mode init`
**refuses** (exit 2, naming the completed mode and `ciu down` as the remedy)
once that `repeat = "refuse"` mode has completed, and a mode CHANGE removes the
containers the new render no longer selects — within this checkout's ownership.
`clean` stays the volume backstop, in any mode.
Paste-able declaration, worked example and the exact
`-f` chain: [docs/CONSUMERS.md §29](docs/CONSUMERS.md#29-render-a-named-operational-mode--ciu-up---mode-name-ciu-249);
why it is spelled this way: [docs/DESIGN-GUIDE.md](docs/DESIGN-GUIDE.md#why-a-mode-is-which-files-get-rendered-and-not-a-compose-profile-ciu-249).

## Optional extras

The base install above covers everything `ciu` does out of the box. Three
extras add a runtime dependency each, only for the specific feature that
needs it; without `schema` or `registry` installed, that feature fails
loudly at the point of use with this same `pip install` remedy — nothing
else is affected. `ssh` is different by design (S14.5): its feature has a
working default (the subprocess `ssh`/`rsync` transport), so without the
extra it degrades silently to that default rather than failing — see the
`ssh` row below. This table is an upfront index so you can decide proactively instead of
discovering each extra reactively, one at a time (see `docs/CONFIG.md` and
`docs/CONSUMERS.md` for the full per-feature documentation of each). Version
floors are pinned once, in [`pyproject.toml`](pyproject.toml)'s
`[project.optional-dependencies]` — the source of truth; not repeated here so
this table cannot drift out of sync with it.

| Extra | Install | Package | Unlocks |
|---|---|---|---|
| `ssh` | `pip install 'ciu[ssh]'` | `paramiko` | The optional paramiko transport for `ciu ssh` / `ciu up --host` (`CIU_SSH_TRANSPORT=paramiko`, S14.5) — the default subprocess `ssh`/`rsync` transport needs no extra install. |
| `schema` | `pip install 'ciu[schema]'` | `jsonschema` | JSON Schema validation of a `[<root>.<service>.configfile.<name>]` block's optional `schema = "..."` key, on the up/dev render path (S5.7). |
| `registry` | `pip install 'ciu[registry]'` | `pydantic` | `ciu check`'s stage 7 validation of `[registry.postgresql].database` and `[registry.consul].token_vault_path` (S13.4b). |

The dev-only `test` extra (pytest, Hypothesis property tests, and the same
jsonschema/pydantic pins, for CIU's own test suite) is not listed here — it
exists for CIU's own contributors, not for consumers.

## Release: portable CMRU project contract

[`cmru.toml`](cmru.toml) travels with CIU. It declares CIU's identity, SemVer policy,
automatic `CHANGES.md`, tester-unified gate, explicit wheel build command, and explicit
wheel publication command. CMRU owns the isolated release transaction; CIU owns the commands
and consumer behavior. `artifacts = ["wheel"]` records the released output—it does not select
hidden behavior (see [`../docs/ciu-vs-cmru.md`](../docs/ciu-vs-cmru.md)).

```bash
cmru release ciu     # gate → tag → explicit build → explicit publish
cmru build   ciu     # retained worktree: gate + wheel build, no publish
cmru resolve ciu     # resolve the current latest (version / url / sha256)
```

The release gate runs the full suite in `tester-unified`, then runs the
registered `enroll` lane inside `tester-unified` with CMRU's isolated
`--enable-docker` sidecar. CMRU verifies the host gates slice before starting
the sidecar and gate container; the host Docker socket is never mounted into
the suite.
The nested fixtures are bounded inside the sidecar, and the lane refuses
when the required isolated-Docker endpoint is missing. CMRU invokes the
installed Run-Gate CLI (`run-gate enroll`) inside the tester container. Before
each gate command, CIU checks that both installed Run-Gate module files and
the console-entry-point targets match the selected checkout; a stale tester
image fails with the exact rebuild command. This preflight checks the files and
entry-point mapping that determine this lane's behavior, not every wheel metadata
field.
Run-Gate's `mode = "host"` is a general capability; each consumer chooses
whether it fits its policy. The MDT cockpit policy requires the cockpit to drive gates
while a stable test environment hosts the suite; see the
[MDT testing design](../mdt-cockpit/docs/DESIGN-GUIDE.md#two-environments-two-claims).
This nested lane opts out of Run-Gate resource profiling because its
Docker view cannot inspect the outer tester container's host cgroup; CMRU still
applies host placement and CPU/memory caps. See
[CONSUMERS §12](docs/CONSUMERS.md#12-the-implementation-gate-assay-backed-s18)
for the command and prerequisites, and the
[design rationale](docs/DESIGN-GUIDE.md#why-enrollment-runs-in-the-isolated-gate)
for the VM boundary. This CIU enrollment lane currently requires CMRU's DinD
endpoint, so an external VM is not a drop-in runner for it. An old unmanaged
GitHub Release is CMRU maintenance, not CIU behavior: inspect first with
`cmru cleanup ciu --delete-unmanaged-release-tag ciu-wheel-latest --dry-run`,
then repeat with `--yes` to delete that Release while deliberately retaining its Git tag.

The release step runs the project's **registered gate lane**, `run-gate ciu-gate`
(`run-gate.toml` `[lanes.ciu-gate]`, environment `tester-unified`, R0+R1+R3), at
**100% total line and branch coverage** (`--cov-fail-under=100`). `run-ciu-tests.py`
runs the same suite with the same pytest argv for a local or manual full run (CIU-56
keeps every test file on one xdist worker); the release gate no longer goes through a
cmru verb (CIU-225). The devcontainer is only the cockpit; a local venv result is not
a release signal.

### The implementation gate is Assay-backed

The gate runs CIU's suite inside `tester-unified` and is **judged by Assay
from the selected vbpub worktree**. run-gate installs `assay/` into the lane
environment at run time with no dependency resolution; no consumer-owned
zipapp or fixed version is copied. The lane
(`assay.toml`) executes the full suite under pytest-cov (whole-source 100%
line+branch) inside Assay's isolated snapshot. The lane declares the complete
R0-R3 ladder: changed-line coverage from `base..HEAD` (R1), native Python
mutation with active liveness, a derived per-candidate bound and fail-fast
candidate execution (R2), and an import-break canary (R3), all bound to the
same verdict. Liveness ends an idle stall only; the per-candidate bound
(`budget_per_candidate = "auto"`, derived from the run's own baseline) ends a
candidate that keeps working. If no more than the derived bound remains in the
lane, its deadline can end the lane as `BUDGET_EXCEEDED`/`LANE_TIMEOUT` and
leave that attempt unclassified; see [SPEC S18.2](docs/SPEC.md#s18--implementation-gate-assay-backed).
`--maxfail=1` stops a
failing mutant at its first failing test; green runs still execute the full
suite.
The
verdict is retained at `.assay/verdict-ciu.json` (gitignored) as review
evidence. The gate resolves the container slice ONLY from
`$CGROUP_PARENT_DEV_GATES` (no literal, no fallback), verifies the named
slice is `LoadState=loaded` before `docker run` (fail-closed), and its final
status is the Assay job's own exit status. See [SPEC S18](docs/SPEC.md#s18--implementation-gate-assay-backed) and
[CONSUMERS §10](docs/CONSUMERS.md#12-the-implementation-gate-assay-backed-s18).

### Release scheme

The explicit wheel-publish command routes through the shared `cmru` release host
(`cmru/src/cmru/release.py`), which enforces a uniform scheme across the monorepo:

- **Dev build** (`5.0.1.dev8+gabcdef`): moves the thin `ciu-latest` pointer
  only — no per-commit tag spam.
- **Clean tagged release** (`5.0.0`): creates an immutable `ciu-v5.0.0` release
  carrying the wheel, a `.whl.sha256` sidecar, and the SHA256 digest in the
  release notes; then refreshes the thin `ciu-latest` redirect (`latest.json`
  only — no heavy asset duplication).

**Consumer contract** ("latest ciu wheel"):

- Source of truth: highest-semver `ciu-v*` release; `.whl` asset is the wheel;
  `.whl.sha256` sibling asset is the verifiable checksum.
- `ciu-latest` holds only a `latest.json` manifest pointing at the versioned
  release — a stable discovery URL, not a duplicate of the artifact.

### Installing a released wheel

```bash
# Latest release (resolve highest ciu-v* tag)
pip install https://github.com/<owner>/<repo>/releases/download/ciu-v<version>/ciu-<version>-py3-none-any.whl

# Pin a specific version
pip install https://github.com/<owner>/<repo>/releases/download/ciu-v<version>/ciu-<version>-py3-none-any.whl

# Verify checksum after download
curl -LO https://github.com/<owner>/<repo>/releases/download/ciu-v<version>/ciu-<version>-py3-none-any.whl
curl -LO https://github.com/<owner>/<repo>/releases/download/ciu-v<version>/ciu-<version>-py3-none-any.whl.sha256
sha256sum -c ciu-<version>-py3-none-any.whl.sha256
```

Use `cmru resolve ciu` (or `cmru.handlers wheel-validate --prefix ciu`) to
resolve the current latest version and print the download + checksum URLs
programmatically:

```bash
cmru resolve ciu
```

### Cutting a new release (SemVer)

```bash
# From a clean, pushed main checkout:
cmru release ciu
```

CMRU derives the SemVer increment from CIU's project-scoped conventional
commits, creates the annotated `ciu-vX.Y.Z` tag, and commits the generated
`CHANGES.md` entry before running CIU's isolated gate. It then publishes the
wheel, its checksum sidecar, the immutable release, and the `ciu-latest`
redirect. Do not create or push a CIU release tag by hand.


## Requirements

- Python 3.11+
- A target repo with CIU templates (at minimum `ciu.global.defaults.toml.j2`)
- Docker Engine + Docker Compose v2

## Documentation

- [docs/README.md](docs/README.md) — index, build/install, running tests, demo repo
- [docs/SPEC.md](docs/SPEC.md) — the normative contract (`S-xx` IDs)
- [CHANGES.md](CHANGES.md) — release-by-release history
- [docs/CONFIG.md](docs/CONFIG.md) — config files, layering, secret directives
- [docs/CIU.md](docs/CIU.md) — single-stack guide (`ciu`)
- [docs/CIU-DEPLOY.md](docs/CIU-DEPLOY.md) — orchestration guide (`ciu up` and related verbs)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — module map for contributors
- [docs/MIGRATION-V2.md](docs/MIGRATION-V2.md) — migrating a project onto CIU v2

## Market comparison

CIU lives in the "PaaS over Compose on one (or a few) hosts" category. Mature
alternatives overlap with individual pillars:

| CIU pillar | Mature equivalent(s) | Notes |
|---|---|---|
| Jinja2 → compose rendering | Docker-Compose-Templer, jinja-compose, gomplate, Ansible | Multiple drop-in tools do this. |
| Layered defaults/override deep-merge | Compose native `-f` merge, `include`, `extends`, profiles, `${VAR}` | Modern Compose covers much of this. |
| Secret directives (`ASK_VAULT:`, `GEN_*`) | vals (`ref+vault://`), gomplate Vault, Vault Agent, SOPS | `vals` is the canonical inline-reference tool. |
| Pre/post hooks | Compose lifecycle hooks, Kamal hooks, Ansible, Taskfile/Make | Standard. |
| Multi-stack phased orchestration + health + registry auth | Kamal, Coolify, Dokploy, CapRover, Swarm, Nomad | Battle-tested incumbents. |
| Workspace identity autodetect (`[ciu.instance.generated]`, exported as `ciu.env`) | direnv, Compose `env_file`, `.env` conventions | Standard. |
| Define once, target compose + k8s + cloud | Score (CNCF, score-compose) | The standard portable-workload abstraction. |

CIU's edge is the *combination*, tuned for the devcontainer/DooD workflow with
secrets-as-files and dual shipping out of the box.

## Manual install from wheel 

```bash
WHEEL_URL="https://github.com/volkb79-2/vbpub/releases/download/ciu-v<version>/ciu-<version>-py3-none-any.whl"

# this install to e.g. /home/vscode/.local/bin/ 
python3 -m pip install --user --upgrade "$WHEEL_URL"

# in the mdt devcontainer the install lands in /opt/mdt/venv/bin/ (the image's primary venv)
python3 -m pip install --upgrade "$WHEEL_URL"

hash -r

command -v ciu
ciu version
python3 -m pip show ciu

# For dstdns test execution:

cd /workspaces/dstdns
eval "$(ciu env print)"     # or the legacy `source ciu.env` (deprecated, 7.7.0)

printf '%s\n' "$REPO_ROOT" "$PHYSICAL_REPO_ROOT"
ciu version

```

## Testing

The registered release test entrypoint is `cmru run ciu --step run-tests`;
CMRU launches the declared lanes through the installed Run-Gate CLI in
`tester-unified`. `run-gate --list` discovers the lanes from the project
directory; definitions live in `run-gate.toml`. See
[`../run-gate-project/CONSUMERS.md`](../run-gate-project/CONSUMERS.md).
For a direct lane run, use `run-gate <lane>` from the installed wheel
environment; there is no checkout-relative script dependency. Lane `ciu-gate`
is the release gate (R0/R1/R3); lane `ciu` is the asynchronous R2 mutation
campaign (latest release only) and declares `resource_observer = "cgprofile"`
and `resources.pids` in `run-gate.toml`, because every native R2 candidate is
judged against observed candidate resource-limit counters; `liveness = true`
is a separate declaration and reads its own procfs sources. Run-Gate's
host mode runs in the environment invoking the CLI, including a cockpit when
that is the consumer's choice. A stable, declared test environment gives
repeatable dependencies and resource boundaries; MDT's cockpit policy
requires it for MDT gates. See the
[MDT testing design](../mdt-cockpit/docs/DESIGN-GUIDE.md#two-environments-two-claims),
[`../run-gate-project/CONSUMERS.md`](../run-gate-project/CONSUMERS.md), and the
[enrollment gate design](docs/DESIGN-GUIDE.md#why-enrollment-runs-in-the-isolated-gate).

### CLI diagnostics

`ciu --version` is the one-line identity probe: it prints `ciu <version>` to
stdout, exits 0, and writes nothing to stderr. At every parser depth,
`--help`, usage, missing-argument, unknown-argument, and other configuration
diagnostics start with `CIU <version> — Container Infrastructure Utility` as
line 1, before usage text. Normal command output is unchanged. The value is
read from CIU's existing generated or package version source.
