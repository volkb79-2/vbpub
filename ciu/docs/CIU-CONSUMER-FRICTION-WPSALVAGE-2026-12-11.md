# CIU consumer input — friction from adopting ciu for a test fixture (2026-12-11)

**Consumer:** `wordpress-salvage` (`tests/wpfixture/`), a WordPress stack that a previous agent
had built as a plain `docker-compose` fixture and that the operator required to become a **ciu
project with hooks** for setup/initialisation. **Tool:** ciu 7.28.0, from
`/workspaces/vbpub` (workspace with an existing `ciu.env`). **Author experience:** no prior ciu
stack authoring; read the demos and the docs in one session, then converted the stack.

This is input for the ciu backlog (CIU-242..245), not a review of ciu's correctness. Everything
below is either a command output or a `file:line` read; nothing is inferred from memory.

## What was run (so the findings are reproducible)

```console
$ ciu up --dir nyxloom/ntfy --dry-run          # known-good stack, engine mode
$ ciu check --help; ciu down --help; ciu status --help; ciu clean --help
$ grep -rn "cgroup_parent\|DRY_RUN_SAFE\|expose_env\|validate_config" ciu/docs/*.md
$ sed -n '418,470p' ciu/src/ciu/hooks_runner.py
$ sed -n '1580,1605p' ciu/src/ciu/composefile.py
```

Read in full: `docs/CIU.md` §"Hook authoring [S9]", `docs/CONFIG.md` `[<root>.hooks]` + configfile/
hostdir tables, `docs/CONSUMERS.md` §14, `voice-screen-share/jitsi-server/` (defaults + hook +
compose template), `voice-screen-share/fluxer-server/` (pre_compose `env_file` pattern),
`nyxloom/ntfy/` (minimal subdirectory stack), `ciu/src/ciu/config_constants.py`.

## Findings, in order of time lost

### F1 — There is no per-stack reset; the only alternative is one the mandate forbids (MAJOR)
`ciu up --dir` and `ciu down --dir` are per-stack; `ciu clean` is project-wide (`ciu clean --help`
lists no `--dir`), and it removes ALL project containers, volumes, `vol-*` hostdirs and rendered
artefacts. In a shared workspace (`/workspaces/vbpub` runs pwmcp, nyxloom, cgprofile …) a fixture
that must be re-created from scratch therefore has **no supported way** to be reset alone: the
remaining options are `docker volume rm` / `compose down -v`, both named in the ciu MANDATE as
forbidden, or a Mode-B `ciu worktree create … --up` (correct, but heavy for a 3-container fixture).

Related asymmetry: `ciu status --dir` is refused ("`--dir` requires `--gate`"), so even *read-only*
per-stack inspection needs the gate spelling, while `up`/`down` accept `--dir` freely.

**Proposal:** `ciu clean --dir <path>` scoped and ownership-filtered exactly like `down --dir`
(or `down --dir --volumes`, explicitly per-stack); allow `status --dir` without `--gate`.

### F2 — `--dry-run` silently skips `post_compose` hooks, and the hook page a first-timer lands on does not say so (MODERATE)
`hooks_runner.run_hooks` (:422) documents: *"dry_run: For post_compose only, skip hooks unless their
source declares the literal opt-in `DRY_RUN_SAFE = True`. Unsafe hooks are not imported."* It is
documented in `CONSUMERS.md:1620,1634` and `SPEC.md:2223` — and absent from `CIU.md` §"Hook
authoring [S9]", the section found first when grepping for hooks. A first run of
`ciu up --dir … --dry-run` prints a clean render with no hook output; the natural reading is
"hooks are broken/skipped by a bug", not "correct, and opt-in".

### F3 — The hook contract is split in two, and the front door is the stub (MODERATE)
`CIU.md` §S9 gives the interface, three `ctx` members (`secret_file`, `wait_healthy`, `wait_tcp`)
and the two `persist` destinations. `CONSUMERS.md` §14 additionally documents `validate_config`
(S9.5) with a severity vocabulary (`ERROR` blocks, `WARN` is a note), check-time contracts
(`ctx.secret_file` raises `KeyError`, the waiters are `None`), the rest of `ctx`
(`stack_dir`, `repo_root`, `instance_id`, `network`, `selected_profiles`, `identity_unreadable`),
`DRY_RUN_SAFE`, and "imported exactly once per `ciu check`". `CIU.md` does not mention
`CONSUMERS.md` at all (`grep -n CONSUMERS docs/CIU.md` → no match).

Consequence measured here: the only reason `validate_config` existed in the hook I wrote is that
`jitsi-server/hooks/post_compose_users.py` defines it; a demo-less author following CIU.md simply
cannot discover it.

### F4 — No walkthrough for "I already have a docker-compose.yml" (MODERATE)
The minimum source set had to be reconstructed from `src/ciu/config_constants.py`
(`ciu.defaults.toml.j2` required; `ciu.toml.j2` optional sparse override; `ciu.compose.yml.j2`
renders compose), and the source-vs-generated distinction from a comment in
`nyxloom/ntfy/ciu.defaults.toml.j2` ("the sibling docker-compose.yml is the pre-rendered copy").
Four more things a converter needs are not in one place:

1. **Placement.** The `[GOVERNANCE] … cgroup_parent=dev-background.slice; mem_limit=2g` line in
   `ciu up --dry-run` was the single fact that dissolved a previous hard blocker. Where `cgroup_parent`
   comes from is documented only in adversarial-review/decision-coverage files; `CONFIG.md`,
   `CIU.md` and `SPEC.md` never tell a stack author "governance owns placement; **never** declare
   `cgroup_parent` in your template". The only in-repo statement is a comment in
   `fluxer-server/ciu.compose.yml.j2`. A first-time author who needs placement will re-invent a
   guard (exactly what happened: the first fixture agent built an in-container slice probe, which
   cannot work from a devcontainer, and failed closed).
2. **Loopback ports.** Every demo is ingress/Traefik with no host ports; nothing says a plain
   `ports:` entry in the template is the right shape for a local dev/test stack.
3. **Generated artefacts in-tree.** `mattermost-server/` in this repo is a stack dir containing
   only a rendered `ciu.toml` plus `[mattermost.hooks] post_compose = ["hooks/post_compose_provision.py"]`,
   while `hooks/` holds only `__pycache__` — the dir cannot be deployed, yet it looks canonical.
   Nothing states "a stack dir is source-only: defaults+template(+override); rendered `ciu.toml` /
   `ciu.compose.yml` are outputs".
4. **`deploy` in templates.** `CONFIG.md:608` documents `deploy.project_name`, but not when `deploy`
   is undefined (the `{% if deploy is defined %}` guard is copied from demos, unexplained).

### F5 — `expose_env` prose teaches the wrong mechanism (MODERATE)
`CIU.md:390-400` calls it "opt-in escape hatch for images with no `*_FILE` support", which reads as
"the value becomes a container environment variable". The code injects it into the **environment the
compose process runs with**: `composefile.py:1594` `+ { spec.expose_env: <value> }`, with :1545-1570
validating that a `${VAR}` referenced by the template has a backing `expose_env` secret. So the
template must still interpolate `${VAR}`; nothing is injected into a container automatically, and a
root-level secret does not "target" a service at all. Neither sentence is in the docs, so a consumer
cannot tell (a) whether interpolation is required or (b) which service receives it. Here it ended in
the `env_file` pattern (fluxer's `pre_compose` hook) — a workable choice made by ambiguity.

### F6 — `expose_env` sample vs. demos disagree on where secrets are declared (MINOR)
`CIU.md` shows `expose_env` on a *root-level* secret; `mattermost-server/ciu.toml` does the same;
`jitsi-server` uses per-service `consumed_by = "hook"` plus root-level `expose_env`. With F5's gap,
the reader cannot tell whether the placement is load-bearing.

## What was good (recorded so it is not lost in the fixes)

- `ciu check --json` stages + `ciu resolve` are exactly the "validate without deploying" surface a
  converter needs; `--dry-run` rendering a real template caught issues before any container started.
- `--dir` engine mode worked **first try** on an existing subdirectory stack (`nyxloom/ntfy`), which
  is the strongest argument for using that path for fixtures.
- The jitsi hook is the de-facto hook documentation, and a good one: module docstring rationale,
  honest "RESIDUAL EXPOSURE", stdin-only password, explicit idempotency argument, `validate_config`.
  It is doing work the reference docs do not.
- The `[GOVERNANCE]` line in dry-run output is an excellent design: it states placement, memory and
  swap in one line before anything runs.

## Suggested documentation shape (what would have made this smooth)

1. One page: **"Adopt an existing compose stack"** — 5 steps: create `ciu.defaults.toml.j2` +
   `ciu.compose.yml.j2` (source-only; delete/replace compose.yaml), `ciu check --dir`, `ciu up --dir
   --dry-run` (read the GOVERNANCE line), `ciu up --dir --healthcheck`, `ciu down --dir`. Include a
   complete 3-service example (a web app + DB + one-shot init via a hook), and the two facts this
   conversion needed: placement is governance-owned, and loopback `ports:` are normal.
2. **Hooks**: one page with the full contract (merge F3/F2 into it): points and ordering, every
   `ctx` member, `validate_config` + severities, `DRY_RUN_SAFE`, idempotency expectation, persistence
   destinations, and the rule that a hook may call `docker run`/`docker exec` when ciu has no verb
   for the operation (with the mattermost rationale as the model).
3. A generated-vs-source table per stack dir, and the `expose_env` correction (F5).

## Addendum (same day, after running the stack for real)

### F7 — CIU root discovery is undocumented and fails after work has begun (HIGH for adoption)
`ciu up --dir <path>` resolves the root by walking up from the STACK directory, not from the
invoking cwd, and an ancestor must contain `ciu.global.defaults.toml.j2`. `/workspaces/vbpub` is
NOT a root (only project dirs are; `nyxloom/ciu.global.defaults.toml.j2` states "roots are islands
— nothing inherits"), so a stack inside a newly added project fails at step 1:

```
$ ciu up --dir wordpress-salvage/tests/wpfixture --dry-run     # from /workspaces/vbpub
[STEP 1/17] Loading workspace environment...
[ERROR] [no-ciu-root] no CIU root above /workspaces/vbpub/wordpress-salvage/tests/wpfixture;
expected ciu.global.defaults.toml.j2. Use --root-folder PATH for an explicit root.
```

Neither `CONFIG.md`, `CIU.md`, `SPEC.md` nor the ciu skill says that a stack needs a root FILE above
it, or that `--dir` ignores the cwd. The error text is good; the discovery order is the problem —
a consumer creates the stack, runs the documented verb, and learns the rule from a refusal.
**Wanted:** one sentence in the adoption docs ("a stack must sit under a ciu root: the nearest
ancestor holding `ciu.global.defaults.toml.j2`; `--dir`/`--root-folder` do not change that") and,
idiot-proofing, the `no-ciu-root` message naming the nearest ancestor that HAS such a file, if any.

### F8 — A new root needs `ciu env generate` first, and nothing says so (MODERATE)
After adding the root file, the next refusal is:

```
[ERROR] [S3.1c] /workspaces/vbpub/wordpress-salvage/ciu.env is missing. Read-only bootstrap will
not invent workspace facts; run `ciu env generate` explicitly ...
```

Correct fail-closed behaviour, but the adoption page (F4) has no "generate the env, then `eval
"$(ciu env print)"` in every shell" step. Worse, `ciu env generate` also creates the project's
docker network and connects the devcontainer to it, i.e. a documented-nowhere side effect that
belongs in the walkthrough.

### F9 — `up --dir` admits an unselected stack that `down --dir` then refuses (HIGH, behavioural)
With `[deploy.profiles.default] stacks = []` (a project whose stack is meant to be started
explicitly), `ciu up --dir tests/wpfixture --dry-run` renders and starts the stack, but teardown
with the same spelling is refused:

```
$ ciu down --dir tests/wpfixture
[ERROR] [S18] --stack 'tests/wpfixture' is not in the current deploy selection;
use a selected repo-relative stack path or pass --profile for an optional stack
```

The stack was running and could not be stopped by the verb that started it. Adding it to the default
profile fixed the teardown, which means the selection rule is load-bearing for `down` but was not
enforced for `up`. Filed as CIU-246.

### F10 — `ciu check --dir` does not exist (LOW, docs)
The skill and the adoption checklist suggest validating before deploying; `ciu check` has no
`--dir` (`--help` lists only `--profile`), so per-stack preflight is `ciu up --dir … --dry-run`.
An agent told to run `ciu check --dir` (by a brief written from the docs) got a parse error. Say
which verb validates ONE stack.

### F2 correction (evidence check before filing)
The skip IS visible: `[INFO] [S9.2] --dry-run skipped post_compose hook <path>; declare
DRY_RUN_SAFE = True to opt in`. So the gap is only that `CIU.md` never mentions `DRY_RUN_SAFE`,
not that the skip is silent. CIU-243 has been corrected accordingly.

### F11 — "env is legacy, generated on the fly" does not hold for a `--dir` bootstrap in 7.28.0
Recorded against the operator's stated direction (env is legacy; facts come from the generated
instance table / a runtime-start command; hooks should take a config dict, not env strings).

Measured on `wordpress-salvage` (standalone root, one stack, ZERO hostdirs, named volumes only):

1. With `ciu.env` moved away, `ciu up --dir tests/wpfixture --dry-run` refuses:
   `[ERROR] [S3.1c] .../ciu.env is missing. Read-only bootstrap will not invent workspace facts;
   run ciu env generate explicitly or use a runtime-start command that can derive them.`
2. `eval "$(ciu env print)"` with that file absent exports EMPTY values
   (`INSTANCE_ID=`, `DOCKER_NETWORK_INTERNAL=`, `CONTAINER_UID=`), so "derive on the fly" has no
   source in this checkout even though `ciu.instance.generated.toml` holds
   `instance_id = "0me3jp"` and `network = "wordpress-salvage-cmqemn-0me3jp-network"`.
3. Removing `[deploy.env.shared]` (there are no hostdirs to own) refuses:
   `[ERROR] Missing required deploy.env.shared values for hostdir ownership. Ensure CONTAINER_UID
   and DOCKER_GID are set via ciu.env.` — i.e. the table is mandatory even when nothing needs it.
4. Keeping the legacy `ciu.env` (generated once, gitignored) plus `[deploy.env.shared]` renders,
   with `[GOVERNANCE] cgroup_parent=dev-background.slice; mem_limit=2g` as expected.

So the currently *working* configuration is the one the direction calls legacy. Either the
runtime-start path needs documenting (which verb derives facts without the file, and from what),
or `[deploy.env.shared]` should be required only when a hostdir is declared. Until then the docs
should say plainly: "a new root needs `ciu env generate` once (gitignore `ciu.env` +
`ciu.instance.generated.toml`)" — and consumers should keep all *data* (ports, titles, seed
revisions) in the config dict, which is what this fixture's hook does (only secrets come from
`ctx.secret_file`, only image-required env vars from `expose_env`).

### F12 — A new nested CIU root cannot be used from an existing worktree
Reproduction (wordpress-salvage committed on branch `wpsalvage-fixture`, worktree
`.worktrees/wpsalvage-fixture`, ciu 7.28.0):

```
$ cd .worktrees/wpsalvage-fixture/wordpress-salvage
$ ciu env generate                       # writes ciu.env + the instance table for THIS instance
$ ciu up --dir tests/wpfixture --dry-run
[ERROR] [S16] nested CIU root .../wordpress-salvage has 0 committed runtime entries; expected exactly one
$ ciu up --dir tests/wpfixture --root-folder /abs/wordpress-salvage --dry-run
[ERROR] [S16] nested CIU root ... has 0 committed runtime entries; expected exactly one
```

`_committed_root_entries` (cii worktree.py ~5857-5961) builds the root set from the
**committed** tree at the record's fork point and persists it in the shared workspace record, so a
root created ON A BRANCH after the worktree was made is invisible to every checkout, and
`--root-folder` does not bypass the check. `ciu worktree ensure` re-runs the enumeration but from
the same committed base, so it does not help either.

Consequence for a consumer: the `ciu`-managed stack of a NEW project cannot be brought up from the
branch/worktree the project is being developed in — the root marker has to land on the shared
trunk first, or the worktree has to be created from a base that already contains it.

**Wanted.** Either enumerate the roots from the *judged* worktree's own HEAD (not only the shared
base) when the selected root is inside it, or name the remedy in the refusal
("create the worktree with `--base <branch containing this root>`, or land the root on the trunk").
Filed as CIU-247.
