# AGENTS.md — vbpub agent instructions (cross-tool)

Read by every agent CLI (codex, opencode, Claude Code, and — via its prompt —
Reasonix). Repo-wide rules; each project adds its own specifics under its
`nyxloom-trove/` (see below).

## Canonical doctrine ships with nyxloom (`nyxloom/reference/`)
nyxloom's cross-project doctrine lives **with the product**, never copied into a
trove: `reference/AUTHORING.md` (handoff contract), `reference/STANDARD.md`
(trove spec), `reference/DOCTRINE.md` (operational lessons — gates, evidence,
review, merge discipline). Project-specific additions or overrides live in the
**same-named sibling** in that project's `nyxloom-trove/`. Read canonical first,
then the sibling: it may refine or define project-scoped exceptions to particular
rules, but it does not replace the canonical document as a whole. Everything
below is *this repo's* delta on top of that doctrine.

## Conventions

Every Python dependency manifest carries a use-case suffix; there is no bare `requirements.txt`. Name each set `requirements-<use-case>.txt` in lowercase kebab-case (for example `requirements-runtime.txt` for a project's general runtime set, `requirements-test.txt`, `requirements-docs.txt`, `requirements-wizard.txt`); never the suffix form `<use-case>-requirements.txt`. Update every consumer when a manifest is renamed. Existing tools migrate in separate, tool-scoped changes; the `assay/` manifests change with assay's next release.

**Working on nyxloom itself?** Also read **`nyxloom/nyxloom-trove/DOCTRINE.md`**
(its project delta: structlog reserved-key traps, and `build_dispatch`'s hard
argv budget) and `nyxloom/nyxloom-trove/STANDING.md` (the current wave's frozen
files). A hand-started CLI agent gets only this file — a nyxloomd-dispatched one
gets the set injected — so check `ls nyxloom/nyxloom-trove/*.md` yourself.

## Directory conventions and VM files (estate-wide)

**The single source for the shared paths below is `cowtree.toml` in the repo root** (names `iso`, `vm-images`, `vm-lab`,
`downloads`; for each: the plain location, the optional CoW location below `$MDT_COW_ROOT/<repo-name>/`, and the compression).
Ownership: cowtree owns the schema, the resolver and provisioning (`libraries/cowtree/SPEC.md` "Repo paths", "Ownership"); the
repository owns the entries as data (one table per declaring consumer, with an owner comment); the host owns the CoW area and
the mode (`MDT_COW_ROOT`, `COWTREE_MODE`), which are never written in the file. Consumers ask the resolver by entry name and do
not know the file. The table shows the plain locations it declares.

| Path | Holds | Notes |
|---|---|---|
| `<project>/artifacts/` | build and run outputs | gitignored (`**/artifacts/`); may be a CoW subvolume |
| `<project>/vm-lab/` (name `vm-lab`) | the project's VMs: per-VM disks, runs, OVMF vars, serial logs, ssh | per project, per checkout; a compressed CoW subvolume on CoW hosts; contents ignored by its committed placeholder `.gitignore` |
| `<repo root>/downloads/iso/` (name `iso`) | ISOs | gitignored; `.sha256` next to each file; not compressed |
| `<repo root>/downloads/vm-images/` (name `vm-images`) | shared qemu base images (cloud images, installed golden disks), raw preferred on btrfs | gitignored; `.sha256` next to each file; read-only after creation; shared by every project of the repo |
| `<repo root>/downloads/` (name `downloads`, other) | other large immutable inputs | gitignored; `.sha256` next to each file |
| `.worktrees/` | git worktrees | inside the checkout; gitignored |
| `logs/`, `evidence/` | run logs, gate and test evidence | gitignored (`**/logs/`, `**/evidence/`); unclassified, removed with the worktree |
| `.assay/`, `vol-*` | assay resume state; docker bind-mount host dirs | gitignored; protected state: `ciu worktree rm` and branch pruning need an exact-branch consent flag to discard them |
| `.run-gate/`, `.cmru/` | tool state (lane history, gate handoff) | gitignored; regenerable |

- Placeholder rule: a conventional directory that holds only ignored content is a committed placeholder: a `README.md` (what it holds, owner, regenerable) plus a `.gitignore` (`*`, `!.gitignore`, `!README.md`), added with `git add -f` where a root rule such as `**/artifacts/` ignores it. `<project>/vm-lab/` has no root ignore rule (the top-level `vm-lab/` directory is the VM tool's source and must stay tracked), so its placeholder `.gitignore` is the only thing that keeps VM disks out of `git status`: commit the placeholder before the first VM is created there.
- Repo conventions, no per-user settings: each project keeps its VM files in `<project dir>/vm-lab/` (per-VM `<vm-name>/` directories, with `runs/<run>/` and `ssh/` beside them), and large shared inputs in `<repo root>/downloads/`: ISOs (with their `.sha256`) in `downloads/iso/`, qemu base images in `downloads/vm-images/`. All are gitignored contents inside committed placeholder directories, so the folders exist after a fresh clone.
- VM disks: prefer **raw** images on btrfs. A VM's disk is a reflink copy of a base image from `downloads/vm-images/` (`cp --reflink=always`, instant and space-shared when the resolved `vm-images` and `vm-lab` paths are on the same btrfs filesystem, which they are in cow mode), so one base serves every project. A VM without a base image installs into its own raw disk in `<project>/vm-lab/<vm>/`; promote it to `downloads/vm-images/` only when other VMs should start from it. Without a shared btrfs `cp --reflink=always` fails; the tool must then say so and fall back to a full copy only when the caller asks. `qcow2` stays for images fetched as qcow2 and for portability.
- Scripts and tests take every shared path from the resolver (entry names declared in `cowtree.toml`; `libraries/cowtree/repo-path NAME [--project DIR]` from shell, `cowtree.repo_paths` from Python) and never hardcode `downloads/` or `vm-lab/`. The host owns the only environment inputs, `MDT_COW_ROOT` (the CoW area) and `COWTREE_MODE` (`auto` or `off`); with `MDT_COW_ROOT` unset or empty, or when the CoW folder does not exist, the resolver falls back to the plain repo path (a set `MDT_COW_ROOT` that is not an existing directory or not on btrfs is an error, exit 3, not a fallback). The checkout stays on ext4; selected folders are btrfs subvolumes under `$MDT_COW_ROOT/<repo-name>/` (`<repo-name>` is the `repo` key of the file; one set per user and per repo), and `repo-path NAME --provision` creates one. An explicit path argument is fine; a wrapper that forwards or bind-mounts these folders must honour or refuse it, never silently ignore it. A declared CoW location that exists as a plain directory is an error; run `cowtree survey --repo-paths --project DIR --json` to see hazards before provisioning.
- Worktrees: `ciu worktree` will clone the declared gitignored paths from main on CoW hosts (a separate declaration in the shared `libraries/cowtree` schema, COW-BL-01; planned, not yet built; it does not use `cowtree.toml`). On plain hosts a worktree gets empty folders and scripts print one INFO line. Anything a worktree should keep must be copied to main. A worktree shares the main checkout's CoW folders (the `repo` key of `cowtree.toml` names them, not the directory), while its plain fallback stays inside the worktree.
- Each VM has exactly one owning project. Another project may reference that VM by explicit path but must not keep a copy or its own state for it.
- Warning: `git clean -x` (or `-xdf`) deletes every ignored `artifacts/` directory and every `vm-lab/` directory, including all VM disks, and `downloads/`. Never run it in a checkout that holds VM files.
- Relaxed fsync is the default for disposable VM run disks (`cache=unsafe`); durable only where a test judges storage durability, and for installed-base images while they are being built (cowtree COW-BL-05). A host crash may corrupt an unsafe run disk; killing QEMU does not, because the host page cache survives it.
- Compression: `<project>/vm-lab/` is compressed (`zstd`) because storage is scarce; `downloads/iso/` is not. The concerns about random guest writes into compressed extents stay recorded in `mdt-cockpit/docs/BTRFS-COW-OPTIONS.md` 4.6 until a benchmark settles them.
- Path standard status (COW-BL-11 in `libraries/cowtree/BACKLOG.md` holds the table): the resolver, the `vm-lab/` project, truenas/tnt, truenas/unchained, the debian-install-v2 harness and the other consumers are on it (RP-01, RP-01b, RP-02, RP-03, RP-04, RP-06 merged; RP-05 was folded into RP-04). RP-02's release registration, the vmscreen floor and the wheels are done (vm-lab VML-BL-01..03; vbpub@beea8b8a2, vbpub@caf11e2c6, vbpub@8aa68be60). Still open: the QEMU image has never been built (VML-BL-06), vm-lab has no first release yet (VML-BL-03), and RP-07 (design only; its image-distribution part is VML-BL-10).

## Writing a handoff / dispatch prompt — honor AUTHORING.md
When you are asked to **start an agent for a task**, or to **write a prompt or a
handoff package**, first read and follow
**`nyxloom/reference/AUTHORING.md`** (the handoff-authoring guide). A handoff
is only as good as its contract: a strong detailed contract, an explicit
"Context to read first" (name the exact files/sections — the token lever),
oracles that assert the *behavioral* contract (not hollow tests), a real gate,
and a **mechanical BLOCKED escape hatch** (escalation is trigger-based, not
"reflect on your expertise"). Product calls become `D-<NNN>` decisions, not
BLOCKED. The guide's frontmatter section makes the handoff nyxloom-compatible
(schema-validated by `nyxloom lint`).

## Model routing is the caller's responsibility

When a task requires a particular model or reasoning effort, the caller must
select that route in the invocation and verify it from the invocation or saved
session metadata. Never require a Codex agent to verify or attest its own model
or effort: it cannot reliably inspect authoritative route metadata, and a
self-verification requirement can incorrectly force the task to BLOCKED. The
caller records the route evidence and corrects or relaunches a mismatched
invocation before assigning repository work; an agent's self-report is not the
route evidence.

For programmatic Codex invocations in this environment, repository work MUST
be launched through the controller wrapper with the route selected by name.
Use `scripts/controller/codex-impl.sh` with `CODEX_ROUTE=luna`,
`CODEX_ROUTE=deepseek-volker`, or `CODEX_ROUTE=deepseek-github2`; reviews use
`scripts/controller/codex-review.sh`, or `scripts/controller/pi-review.sh` for a
pi review on the other Open Design account. The wrapper owns the profile-home and
shared-session details. Do not export a Codex home by hand. Ordinary tasks use
GPT-6-Luna at xhigh when that is the operator's route; programmatic reviews and
plans use GPT-6-Sol with the configured route pair (currently `gpt-6.2-sol`/`medium`;
operator ruling 2026-12-29: OpenAI models scale with effort, but cost rises with it, so
effort follows task complexity — `xhigh` is a per-launch special-case override when directed).

| Route | Launch | Model / effort | Remaining limits |
|---|---|---|---|
| `luna` | `CODEX_ROUTE=luna scripts/controller/codex-impl.sh <worktree> <brief> <run>` | `CODEX_MODEL_LUNA` in `.env.controller` (currently `gpt-6-luna`) / `xhigh` | `scripts/controller/ctl-limits.sh --route luna` |
| `deepseek-volker` | `CODEX_ROUTE=deepseek-volker scripts/controller/codex-impl.sh <worktree> <brief> <run>` | `deepseek-v4.1-flash-eco-1214` / `high` | `scripts/controller/ctl-limits.sh --route deepseek-volker` |
| `deepseek-github2` | `CODEX_ROUTE=deepseek-github2 scripts/controller/codex-impl.sh <worktree> <brief> <run>` | `deepseek-v4.1-flash-eco-1214` / `high` | `scripts/controller/ctl-limits.sh --route deepseek-github2` |
| `sol/review` | `scripts/controller/codex-review.sh <worktree> <brief> <run>` | `CODEX_REVIEW_MODEL` in `.env.controller` (currently `gpt-6.2-sol`) / `CODEX_REVIEW_EFFORT` in `.env.controller` (currently `medium`; `xhigh` is a per-launch override via `CODEX_REVIEW_EFFORT` in the caller env) | `scripts/controller/ctl-limits.sh --route sol` |

`ctl-limits.sh` is read-only and informational: a run proceeds until the
provider's limit actually hits, and the controller chooses the route.

```bash
printf '%s' "$PROMPT" |
  codex exec -m gpt-6.2-sol \
    -c 'model_reasoning_effort="medium"' \
    -
```

The direct form above is only for ad-hoc Codex work outside repository work,
using the operator's active profile settings.
### Claude sessions

For Claude CLI work, do not pass `--permission-mode plan`: it enters a
planning interaction and may return asking what to work on instead of
performing the assigned task. Never pass `--no-session-persistence`; keep
sessions resumable and retain their session IDs. Before a follow-up, inspect
`claude agents --json`: if the session is still running, use `claude attach
<id>` and continue that conversation; `claude --resume` on a running
background session starts a copy. Resume a stopped session by its full
`sessionId`. Reuse the same session for follow-ups on the same task or review
scope to preserve context and avoid repeating orientation. Start a separate
persistent session for independent blind reviews or when the task or review
target materially changes.

**Long-running agent polling.** For Claude or other agent work expected to run
longer than a minute, do not poll every few seconds. Wait at least 90 seconds
before the first status check. If the tool supports waiting for completion or
input, use that; otherwise check about every five minutes. Check sooner only
when a concrete deadline, interruption, or required user input makes it useful.

When stdin carries the prompt, pass `-` as the prompt argument and do not also
pass a positional prompt. Codex appends piped stdin to a positional prompt as a
`<stdin>` block; some versions can also wait on inherited non-TTY stdin when a
positional prompt is used. Explicit stdin keeps the invocation predictable in
Python, Node, CI, and shell callers.

### Nested Codex reviews in this devcontainer

**Never start a nested Codex review with `--sandbox read-only` in this
devcontainer.** Its bwrap startup has repeatedly failed before any repository
command runs, with `bwrap: Can't mount proc on /proc: Operation not permitted`.
Do not use that invocation as a probe or wait for it to fail before switching
approaches.

For a strictly read-only review, use `--sandbox danger-full-access` on the first
invocation only when the outer runtime is already authorized for full
filesystem access. The review prompt must explicitly forbid edits, commits,
tests, and gates. Use `--ephemeral`, write the final response outside the
checkout, and record `git rev-parse HEAD` and `git status --short` before and
after to bind the findings to one revision and confirm no files changed. If the
outer runtime is not authorized for full access, run the review in an approved
runner whose read-only sandbox starts; do not try the known failing nested
read-only sandbox first.

Example, from the review worktree:

```bash
git rev-parse HEAD
git status --short
printf '%s' "$PROMPT" |
  codex exec -m gpt-6.2-sol \
    -c 'model_reasoning_effort="medium"' \
    --sandbox danger-full-access --ephemeral \
    -C "$PWD" -o /tmp/codex-review.md -
git rev-parse HEAD
git status --short
```

## Reviews: who reviews, how, and what a review must contain (operator, 2026-10-31)

- **Self-review comes FIRST, for every code change, by whoever makes it (operator, 2026-12-14).**
  Before anything is called done — by an implementer job, by a controller, by an interactive session
  a human drove, in any harness (pi, codex, claude, opencode, or a bare `CLAUDE_OD_ACCOUNT=… claude-od`
  started by hand) — read `git diff <base>..HEAD` AS A WHOLE and answer, per hunk: does it do what the
  task asked and nothing else; can the new code be reached at all; does each new test fail when its
  behaviour is reverted (if you cannot see how, the test is not a witness); does the message or doc
  string say exactly what the code does; did you leave a name, path or symbol a test or doc mentions
  that does not exist; what did you touch that you did not intend to. Fix what that turns up, commit
  it, and run the lane again on the fixed head. This is NOT the independent review below and does not
  replace it: a DONE that skipped it is not DONE.
  **Where it lives mechanically:** `scripts/controller/implementer-prompt-rules.md` carries the text
  and the three JOB wrappers append it at launch (`h-pi-job.sh`, `h-codex-job.sh`, `h-claude-job.sh`).
  Interactive sessions and the `ctl compact` resume prompt get NO appended paragraph, so for those
  this policy section IS the instruction — the human driving one asks for it, and a resumed
  controller applies it to whatever it commits. A launcher that cannot carry the paragraph is
  AGC-14's open remainder; the policy does not depend on it.

- **Reviewer routing.** Reviews of merged work go to the responsible Opus
  session for the tool (one session per topic/tool, reused with
  `SendMessage` for follow-ups, never a fresh reviewer per round) or, when the
  operator names it, to reasonix. Before any release, the delta since the
  tool's last release goes through that same Opus session.
- **Series review for controller packages (operator, 2026-11-30).** This
  supersedes the older routing for packages delivered by a controller within
  one series (the named batch of related packages): implementers run and
  self-check their own work, there are no per-step reviews, and each series
  gets ONE final review before its hand-over to the main controller -- a fresh
  Sonnet agent, read-only, bound to a head, with blocking findings re-checked
  by the same reviewer. That reviewer changes nothing: the fixes in the next
  bullet describe other reviews, not this series review. It does not change the
  pre-release review in the bullet above, which concerns releases, not
  hand-overs. Stated in `scripts/controller/BRIEF-TEMPLATE.md` 9h-9i.
- **A review is more than a defect list.** The reviewer may fix low-hanging
  fruit and obvious improvements directly (on the tool's branch, never on
  `main`), AND must critique the chosen design: say plainly when a simpler or
  more robust alternative exists, spell it out, and say what it would change.
  A review that only lists defects of an unquestioned design is incomplete.
- **Reasonix + DeepSeek.** The official DeepSeek API (reasonix model
  `deepseek-flash-max` / `deepseek-flash`) is used only during OFF-PEAK hours:
  its off-peak rates are half of the peak rates. Peak hours are 01:00-04:00
  and 06:00-10:00 UTC, Monday through Friday, excluding Chinese public
  holidays; do not start DeepSeek-API work in those windows. The OpenRouter
  route (`openrouter-deepseek-v4.1-flash-1017/...`) is a separate, credit
  limited path; when its credits are out, do not retry it in a loop.
- **Reasonix workspace trust.** `reasonix run` refuses shell commands and
  edits in a folder with no recorded trust decision and no approver. Trust is
  recorded per workspace path (`reasonix trust --dir PATH --yes`, stored in
  `~/.reasonix/project-grants.json`) and its OS sandbox limits writes to that
  folder plus `[sandbox] allow_write`. Review runs use a trusted tree (the
  worktrees directory) and a read-only brief; the finer-grained controls are
  `[permissions]` (`deny`/`ask`/`allow` rules such as `Bash(git push*)`) and
  `[sandbox]` in `~/.reasonix/config.toml`.

## Development, release and rigor workflow (operator-agreed, estate-wide)

**Release gate.** A release needs R0 (baseline), R1 (unit and coverage at the project's floor), R3 (canary
rejection) and an independent review of the exact commit. R2 mutation does not block a release: a release
notes "R2 pending" and the campaign runs afterwards.

**R2 runs asynchronously, on the latest release only.** When a host slot frees, the next R2 campaign starts
on the newest released version of a tool. Older releases that never received R2 are never retro-run. There
is no cap on unsettled releases: keep developing and releasing.

**Survivors.** A surviving mutant gets a root-cause analysis first. The usual outcome is a fix plus a new
release; the previous release is withdrawn only when the cause shows a defect that is unsafe to leave
published.

**Bugs are folded in, not parked.** Bugs found while developing are fixed in the same wave and released
with it; release only versions without known open defects in the touched code.

**Compute use.** The only reasons to stop adding work are pressure (`some avg10` above 25 for
memory or IO) and heavy swapping. CPU overcommit is by design, not a refusal signal. Keep every host
busy with useful work: the planned ceiling is about one single-threaded job more than the core count,
because lane work also waits on IO. Never run more parallel jobs than the host can serve, and never
exceed the per-lane limits in `dev-gates.slice`. Test hosts (`r1002`, `v1001`) take the long campaigns;
protected hosts are never used.

**Rigor evidence.** What a release guarantees is recorded in the repository per release (levels completed,
tool and config versions, candidate counts, killed and surviving mutants with their waivers) together with a
host-independent resource summary per lane (distributions of runtime and memory, normalised by a published
reference benchmark score, never by host name). Assay and Run-Gate produce the data; the release tool only
attaches it. Raw campaign data stays outside the repository.

## Tests never depend on host load or speed; limits are host-owned (MANDATORY, estate-wide, operator 2026-11-04)

**A test result must not depend on host load, timing or performance.** Real conditions are arbitrary; the
test hosts (`r1002`, `v1001`) are fresh modern Debian with Docker, so "it only fails on that host" is never an
explanation. A failure that appears under load, on one host, or "sometimes" is a defect of the test or the
tool: find the ROOT CAUSE (race, SIGPIPE under `pipefail`, fixed sleep or timeout, ordering, shared state,
unbounded wait) and fix it; reruns and "inconclusive" labels are not a resolution. The only exception is a test
that is genuinely about a hardware or kernel property; it carries an in-repo comment and a backlog id stating
why it must deviate, and what it checks instead of speed.

**Resource limits belong to the host, not to repository files.** In-repo lane files may state what a lane
needs (an estimate or hint); they never encode the limits of the machine they happen to run on. Hosts are
planned for overcommit by design (zswap, swap): the hot working set is far below the nominal maximum. Hosts
configure KSM through tmpfiles. KSM merges only memory from processes that opt
in with `prctl(PR_SET_MEMORY_MERGE)` or `madvise(MADV_MERGEABLE)`. CIU ships an
opt-in shim in `ciu/src/ciu/ksm.py` and `ciu/src/ciu/data/ksm-optin.c` (named
`ksm-optin-universal.c` in its source header). Run-Gate 25.6.0 (RG-273) opts
ephemeral lane containers into the image-advertised shim by default; tester-base
(TB-17) builds and labels that shim. Use lane `ksm = false` or
`RUN_GATE_KSM=0` to opt out. Run-Gate 25.6.0 is released, and tester-base and
tester-unified were rebuilt and deployed on 2026-11-12 with the KSM label;
controller smoke confirmed the preload. No host lane-level `ksm_merge_any` or
`pages_sharing` smoke has been recorded. Runner-script synchronization and
the selected `run_gate_bins` profile check are tracked by Netcup NC-53.
Measurements before opt-in found zero lane contribution to `pages_sharing`; an
opted-in Python workload shared only about 1 MiB from roughly 390 MiB anonymous
memory and showed negative KSM `general_profit`. The ksmd advisor CPU cap and
sleep interval are host settings owned by
debian-install-v2 through `KSM_TMPFILES`. Do not count KSM toward lane
overcommit capacity.
`dev.slice`/`dev-gates.slice` memory ceilings come from host policy
(`HOST_ROLE`, about RAM plus swap minus a small host reserve on test hosts), and parallelism is sized to
the host's CPU and memory pressure, not to a per-lane constant. When a tool needs a limit, it asks the host
policy. Pressure (PSI) and heavy swapping are the signals that bound work.

## Configuration is centralised and externalised — no default lives in code (MANDATORY, estate-wide, operator 2026-12-05)

> **A default written inline in a script is not configuration. It is an
> undocumented decision, invisible to the next script, ungreppable as policy,
> and impossible to review in one place.**

Configuration for a tool's own scripts lives in **ONE committed, versioned file**,
and a host overrides it beside that file (never committed). For the controller kit
those are `scripts/controller/.env.controller` (the shipped default, which IS
estate policy, so a change to it is a reviewable change) and
`$CONTROLLER_HOME/.env.controller.local` (host-owned; the legacy `controller.local.env` is read for one release with a WARNING). Precedence, and it is
tested: **caller environment > host file > committed default**, and an
explicitly *empty* caller value falls back to the file (`VAR=` must be able to
mean "use the configured value").

Rules that follow, each of which was a real defect:

- **No script invents a default for a config key.** `KEY=${KEY:-literal}` is the
  anti-pattern; `KEY=${KEY:?message}` (a loud refusal) and `KEY=${KEY:-$derived}`
  (a DERIVATION) are fine. A check reads the entrypoints and fails on the former.
- **Do not flatten a value its owner derives.** `CODEX_MODEL`, `CODEX_EFFORT` and
  `CODEX_AUTO_CONTINUE` are per-ROUTE in `codex-impl.sh`; a flat value in the
  shared file overrode DeepSeek's intended two auto-resumes with zero. Same for
  `RUN_GATE_PROFILE` (owned by `gate-run.sh`, and `chain-run.sh` must pass its
  environment through untouched) and `CONTROLLER_REMOTE_GATE_HOSTS` (owned by the
  host table, which `ctl-doctor` validates it against). A shared default here is
  a default standing in for a fact that exists elsewhere.
- **Do not split one setting across several scripts.** The evidence: thinking
  effort defaulted to `max` in `pi-ctl-launch.sh` and `high` in `pi-impl.sh`, and
  nobody noticed until a test disagreed with the code. One key, one source.
- **A hardened boundary is a config value, not a code decision.** `PI_CTL_PIDNS`
  (the bwrap sandbox around a model-facing shell: the controller pane and, since
  CTL-109, the implementer path) defaults to **`off`** and is switchable; a typo
  in its value refuses the launch rather than silently choosing a boundary. The
  pi-ctl monitor path keeps its own wrapper until the operator decides whether it
  joins the switch.

Incident behind this: the operator's directive *"this is a config setting — never
hard code in code ... ALL config needs to be externalized and centralized"*, after
the `max`/`high` divergence was found spread over several scripts.

### Defaults and fallbacks are hazards (MANDATORY, estate-wide)

> **A default is legitimate only when it is a policy choice that is correct in
> the absence of information. It is a hazard the moment it substitutes for a
> fact that exists somewhere else.**

The test: *if this default is wrong, does anything fail loudly?* If not, it is
not a safety net — it is a silent wrong answer with a fallback's reputation.
Prefer, in order: **DERIVE** what has a derivation, **READ** what has a source,
**FAIL** otherwise. Never invent.

| # | Anti-pattern | Shape |
|---|---|---|
| 1 | **Shadowing default** | a literal standing in for a value that has an authoritative source |
| 2 | **Silent-invention default** | the *consumer* invents on absence instead of refusing (Docker creating a missing bind source as an empty dir) |
| 3 | **Masked default** | a wrong default rendered harmless by later code — **invisible to testing**, because every context you would observe it in runs the masking step; it surfaces only where that step is skipped |

Corollaries: a required host path gets Compose's `${VAR:?msg}`, never
`${VAR:-fallback}`; an error message that prescribes a fix must prescribe a
*correct* one (read the value rather than demanding the operator type it); and
never validate a namespace-translated path with a local filesystem call — an
`is_file()` on a container→host translation asks the wrong kernel.

Incidents behind this: ciu CIU-14 (missing bind source phantom-mounted an empty
dir), CIU-15 (its own fix stat'd the daemon's path, which no devcontainer can
resolve, turning a fail-open into an unconditional fail-closed), and dstdns
`b9257cea` (a guard whose printed remedy set the container path where the host
path was required — the test-runner then mounted an empty directory over the
repo for ~16h without erroring). Long-form: `nyxloom/reference/LESSONS.md`.

## The gate is never the devcontainer (cockpit doctrine)
The devcontainer is a **cockpit** (inspect + drive). The gating suite runs in a
dedicated container, never here. For the vbpub family that is
**`tester-unified`** (see `tester-unified/`); it must give the run-uid a full
identity (passwd+group+HOME+XDG). "Green in the devcontainer venv" is not a ship
signal.
`tester-unified` builds FROM `tester-base` (`tester-base/`: python:3.14-trixie
plus docker client, minisign and shellcheck), not from the MDT cockpit image.
Estate-wide checks (the real release graph, Run-Gate lane budgets) live in
**`estate-lint/`** (lane `suite`), not in any one project's lane: each tool judges
only its own rules (P-core-12, KI-194). A change that edits only a `run-gate.toml`
or `assay.toml` also runs `estate-lint/suite`.

**Do not execute tests from the devcontainer cockpit.** This includes pytest,
Hypothesis, unittest, project test scripts, and focused test selections. Run
tests through the project's registered `run-gate <lane>` so the declared
`tester-unified` image, dependencies, identity, and resource limits define the
environment. If a behavior has no registered lane, add or use a supported
tester-unified lane before executing it. The cockpit may inspect files, run
static analysis that does not execute tests, and drive the registered gate.
Installing pytest or Hypothesis in the cockpit venv does not make a test run a
valid gate and must not be used as a fallback.

**How to drive that gate from here, and the rest of the agent-infrastructure
facts, are in [`docs/AGENT-INFRA-FACTS.md`](docs/AGENT-INFRA-FACTS.md)** — the
exact `remote-gate.sh` command, how to choose a lane, which intermediate reds are
normal (`UNCOVERED_LINES` on a code-before-tests commit, `COMMAND_FAILED` on a
deliberately red-first one), why `pi-run-ctl.sh steer` refuses a `print`-transport
run, what a YIELD looks like before you treat it as a failure, **§1a's five
proxies that get mistaken for the truth (a container's `Up` clock, assay's progress
heartbeat, a remote run's frozen `heartbeat`, a lane summary line, a `head -N`
listing) and the rule behind them — a LABEL or a NAME is not a BEHAVIOUR, so find
the claim in the layer that OWNS it before repeating it**, and — for the
session itself — **which of the three context numbers is actually yours**: the provider's
328k window (auto-compact is disabled, so no harness `autoCompactWindow` is set or read), the
200k/250k/300k pressure ladder that does *not* read it, and the pi yield thresholds. Read it
before your first tool call in a gate or a pi-run role: it exists so an agent
does not spend its first twenty calls deriving them.

When installing a locally built wheel for inspection, use the estate venv:
`/opt/mdt/venv/bin/python -m pip install ...` (the image's primary venv, group
`mdt` writable; what it receives lives in the container's writable layer and is
gone after the container is recreated, the durable way is the image wheel list
`mdt-cockpit/pip/wheels.list`). `/home/vscode/.local` is
not the wheel installation environment. Any test of that wheel still runs
through a registered tester-unified gate.

**Never restart or rebuild a cockpit while an agent or user is working in it.**
This includes restarting the current task's own devcontainer: doing so kills
its active shell, tools, and unsaved session state. Before any host or service
change that could restart a cockpit, identify the exact target and coordinate
with its current owner; proceed only after they have finished or explicitly
arranged a safe handoff. If ownership or activity is unclear, do not restart
it. Prefer a targeted repair that leaves the cockpit process alone, then
verify the result without disrupting its session.

## Host-side Python environment

MDT puts `/opt/mdt/venv/bin` ahead of system Python on the cockpit
`PATH`, so bare `python3` and `pip` use the estate venv for host-side commands
and `bare-host` controllers. `VIRTUAL_ENV` only indicates shell activation;
check the selected interpreter with `command -v python3` when it matters. Gates
still use their declared environment; `tester-unified` uses
`/opt/tester-venv/bin/python`.

On a cockpit whose `PATH` does not already put the venv first, activate the
estate venv before running host-side Python commands or a `bare-host` gate
controller:

```bash
. /opt/mdt/venv/bin/activate
command -v python3   # must resolve inside /opt/mdt/venv/bin
```

An activated venv changes `PATH`; it does not change the interpreter a parent
process is already running. A child launched as `python3` resolves that name
from its inherited `PATH`, so a CMRU launcher running from the venv can still
start a `run-gate.toml` child with `/usr/local/bin/python3` if the venv is not
active or is later in `PATH`. Use the venv interpreter for host-side commands
whose dependencies are installed there. If the child command names
`/usr/local/bin/python3` explicitly, activation cannot redirect it; change the
command to use the declared environment's interpreter.

Python's `-I` flag does not prevent a venv interpreter from loading that venv's
installed packages. It does ignore `PYTHONPATH` and user-site packages, so an
isolated child must use the venv interpreter itself when it needs packages
installed in `/opt/mdt/venv` (such as `cli-extended`).

This applies to host-side orchestration and `bare-host` steps only. Test suites
still run in their declared gate container; `tester-unified` uses
`/opt/tester-venv/bin/python`, not the devcontainer's estate venv.

## Host cgroup placement for spawned containers
This host runs real production workloads (game servers, edge/site infra)
alongside dev/test/build work, so any container you or a tool starts must be
placed on the host, never left at Docker's unconfined default. The
devcontainer names both tiers as environment variables (injected by
`devcontainer.json`'s `containerEnv`) — read one of these, never hardcode a
slice name:

- `$CGROUP_PARENT_DEV_INTERACTIVE` — this devcontainer's own tier (already
  applied via `runArgs`; you don't need to pass this yourself).
- `$CGROUP_PARENT_DEV_BACKGROUND` — the shared tier for a long-running dev
  stack. `ciu`'s governance mechanism
  (`ciu/src/ciu/governance.py`) resolves this for those stacks. Gate tests
  that start a long-running stack receive this value separately from their
  own gate placement.
- `$CGROUP_PARENT_DEV_GATES` (RG-55 D-19/D-24, 2026-09-12) — the admission
  capacity object for gate/lane containers and placed lane leaves
  `rg-<token>` specifically, a SIBLING of `$CGROUP_PARENT_DEV_BACKGROUND`'s
  tier rather than a child of it; see `mdt-cockpit/
  host-setup/README.md` "dev-gates: why". Gate spawners resolve this
  variable: `run-gate`, cmru's `tester-gate`, assay's gate driver,
  tester-unified, srdm's gate scripts, and the debian-install-v2 VM runner.
  `$CGROUP_PARENT_DEV_BACKGROUND` remains the explicit tier for long-running
  application stacks and is forwarded separately where a gate test starts
  one.

**No hardcoded fallbacks.** If neither variable nor an explicit override is
set where a resolver REQUIRES one, that is a configuration error — refuse to
launch (or let the tool's own preflight refuse), never fall through to
Docker's unconfined default next to production. A typo'd or nonexistent slice name fails **open** (systemd
silently auto-creates an unlimited transient slice), so any code that accepts
a slice name should verify it's actually a loaded unit first
(`systemctl show <slice> --property=LoadState`) rather than trust it blindly.

## Manual tester-unified fallback runs — the four traps (estate-wide)

**For any project with a root `run-gate.toml`, install the released Run-Gate
wheel and use `run-gate <lane>` from that project directory — the mechanics
are tested code (`run-gate-project/SPEC.md`), not doctrine prose.** Copied
scripts and consumer symlinks are retired; `run-gate --version` reports the
installed wheel's SemVer identity. Use the project's owning workflow (such as
`cmru run` or nyxloomd) when it supplies additional setup. The manual recipe
below is only a fallback for projects without a registered lane or for a
narrowly-scoped live acceptance probe that the registered lane cannot express;
it is not a substitute for registered gate evidence. Adopted estate-wide
2026-08-22 (ciu, cmru, assay, nyxloom, topos, pwmcp,
shared-ramdisk-depot-manager, plesk-mailbox-create,
mdt-cockpit); projects without an executable test
surface declare no lane by decision, recorded in the adoption commit.

Gates are normally launched by nyxloomd or `cmru tester-gate`, which handle all
of this. A HAND-ROLLED `docker run` of `tester-unified:local` (e.g. a controller
reproducing a trove gate at review) needs ALL four, or it fails in misleading
ways (first measured at the ciu checkpoint-A review, 2026-08-19 — record:
`ciu/nyxloom-trove/reports/checkpoint-A-review-2026-08-19.md`):

1. **Pass `-e CGROUP_PARENT_DEV_GATES=$CGROUP_PARENT_DEV_GATES`** —
   gate placement and governance tests read it ambiently (S15.2 by design) and fail without it;
   the failures look like product bugs, not a missing variable. If the gate
   starts a long-running application stack, also pass
   `-e CGROUP_PARENT_DEV_BACKGROUND=$CGROUP_PARENT_DEV_BACKGROUND` so that
   nested stack governance receives its separate tier fact.
2. **Dual-mount the repo** at BOTH its physical host path and its devcontainer
   path (`-v /home/.../vbpub:/home/.../vbpub -v /home/.../vbpub:/workspaces/vbpub`):
   a git WORKTREE's `.git` gitfile records the path of whichever namespace
   created it, so a single mount breaks `git` with `not a git repository: (null)`.
3. **`git config --global safe.directory '*'`** inside the container (uid
   mismatch between the mount's owner and the container user).
4. **Detached form** — `docker run -d` → `docker wait` → `docker logs`, with
   `--cgroup-parent="$CGROUP_PARENT_DEV_GATES"` (see the cgroup section above; the
   attached form can forge exit codes over a lying transport — LESSONS L18).

Related, from the same review wave: an argv **pinned against a fake docker
proves construction, not acceptance** — any NEW `docker` argv shape needs one
live acceptance probe (a `--` placed after `docker exec`'s CONTAINER positional
is executed AS the in-container command: exit 127).

**Every assay lane resumes and reports progress (operator directive
2026-09-02; run-gate `R-38`, RG-33).** `assay run` is always invoked with
`--resume --progress .assay/progress-<lane>.jsonl` — run-gate appends them to
every `kind = "assay"` lane, and a gate that calls `assay run` directly (assay's
own) passes them itself. Both are no-ops on an R0/R1 lane; on a mutation lane
they are what lets a budget-capped retry continue instead of restarting from
mutant #1. Resume state and the progress stream live under the git-ignored
`.assay/`, never in the judged tree. For consumers outside this monorepo, use
the latest released Assay version available and verify it satisfies the
consumer's current declared judge floor and passes its current preflight
(including run-gate R-38's resume/progress requirements and any required
`--state-dir` support). If it does not, resolve the availability or
compatibility mismatch; do not silently fall back to an older release. Do not
infer today's minimum from historical version numbers in old instructions or
reports. For in-repo consumers, use the source-backed installation rule below;
it takes precedence over released-wheel selection for this same-repository
boundary.

## Consuming assay from inside vbpub (estate-wide, 2026-08-27)

A project living in this monorepo (cmru, ciu, anything under `scripts/`)
does NOT pin a versioned `assay-*.pyz` copy — that drifted silently in
practice (two consumers stuck on 2.3.0 while 2.4.2 had already shipped).
Install from the worktree's own bind-mounted `assay/` at lane-run time
instead (`pip install -e {worktree}/assay`, zero third-party deps, no
caching needed) — see `assay/docs/INTERNAL-CONSUMERS.md` for the mechanism
and the tradeoff it deliberately accepts (no staged rollout within one
worktree's history) versus why that's the right call for a same-repo,
same-review-discipline dependency. Pinning stays correct for a consumer
OUTSIDE this repo (`assay/docs/CONSUMERS.md`) — the two docs are for two
different trust boundaries, not two options for the same one.

## Stacked branches (operator 2026-12-09)

**A unit of work branches from the base that makes its landing coherent, not from `main` by
reflex.** The decision test is **dependency, not chronology**: *does this unit need the parent's
changes to build, run or be tested?*

- **Dependent work** → base on the **parent's current tip**. U1 stays in its worktree taking
  fixes; the next Ux is cut from U1's tip and the fixes are integrated DOWN into it.
- **Independent work** (different paths, no shared API) → base on current `main`. Stacking there
  buys a dependency nobody needs and makes the child hostage to the parent's restacks — but see
  the landing constraint below: a ONE-release invariant can force the stack anyway.

**When is the parent "good enough" to base a child on?** When its **first independent review has
returned without blocking findings** — design settled, only local fixes left. Not before review
(the design still moves under the child). Not after the full gate (that serialises every child
behind the parent's whole gate run, which is the wall time stacking exists to reclaim).

**Restack** = integrate the parent's new fixes into the child (`git merge <parent-tip>` in the
child worktree). **Never a rebase**: a rebase rewrites the child's commits and forces a fresh
review of work already reviewed. A merge keeps both histories and each unit's boundary visible.

**Gate economy.** A verdict binds to ONE commit, so **every restack invalidates the child's
verdict**. Do not gate a child eagerly; gate it when its restack window closes for that release,
then read the verdict keyed on that head. Docs-only commits touch no judged path (`tests/`,
`src/<pkg>/`) and cannot invalidate a verdict; a commit under a judged path always does.

**Landing.** When several units ship as ONE release, they land as **a single `--no-ff` merge of
the verified tip** — the invariant is *the tree that lands is the tree that was gated*. Units
released separately are gated at their own heads and landed in order.

**Risk accepted knowingly.** A child inherits the parent's design risk: if the parent's approach
is later rejected, the child's work is partly invalid. Stack only when the dependency is real,
not as a generic speed move.

## Worktree protocol
Use isolated Git worktrees for parallel implementation. In vbpub, the default
is `.worktrees/<branch>`, based on the task's declared base — current `main`
for independent work, or the parent's tip for dependent work (see *Stacked
branches* above). When a task needs a CIU-managed identity or a CIU/gate-visible checkout,
use the supported `ciu worktree create` or `adopt` flow and read
`ciu/docs/CONSUMERS.md` first. CIU treats its generated identity record and live
Git path/branch as one contract: inspect with `ciu worktree inspect`, and do not
move, rename, or hand-edit a managed checkout/record to make them agree. Do not
leave a managed checkout detached or on a branch different from its record. A
temporary detach required by an exact-tree test is permitted, but restore the
recorded branch before invoking any CIU lifecycle command. CIU deliberately
refuses a record/Git mismatch rather than silently repairing it; preserve the
checkout and ask for direction before changing its identity.
Merge serially onto the task's integration branch (normally `main`) with
`--no-ff`; expect minor overlap reconciliation. Keep packages small +
non-overlapping to parallelize. Each worktree has its own index, so
`git add`/`commit` there is private and safe.

## Use supported project workflows
When a project CLI owns a workflow such as release, cleanup, publication,
worktree lifecycle, or gate execution, read its consumer guide and use its
supported verb end to end. Do not replace a missing product capability with a
hand-built shell, API, Docker, or credential shim. If a required product-owned
step is not supported, treat that as a product gap: extend and review the
workflow, then use its supported verb. Source control remains Git's job under
the worktree protocol above: create and review commits, merge the reviewed
branch, and push the integration branch as needed. For CMRU-owned lifecycle
actions, use `cmru release`, `cmru publish`, `cmru cleanup`, and `cmru abandon`;
do not reproduce those actions with direct GitHub API calls or manual remote
tag/branch mutations. Manual commands also remain appropriate for bounded
read-only inspection and live acceptance probes the registered workflow cannot
express.

## Committing from the shared `main` checkout
The main checkout (`/workspaces/vbpub`) is shared: another agent's serial merge
may `git add`/commit at any moment, so its index is not yours to trust. A plain
`git add <paths> && git commit` can capture whatever a concurrent `git add`
staged — observed live: a wings commit that swept in another agent's `cmru/`
files under the wrong message. When committing from here (not from an isolated
worktree), **scope to explicit paths and bypass the shared index**:

    git commit --only -F msg.txt -- <your paths>     # commits only these paths

then verify: `git show --stat HEAD --name-only | sed 's#/.*##' | sort -u` lists
only your dirs. Do **not** `reset`/`rebase`/`--amend` to repair a contaminated
commit — HEAD may have already moved under concurrent commits; leave the bad one
buried and land a correct new commit instead. (Inside a private worktree none of
this applies — commit normally.)

**Never `git stash push`/`pop` in the shared checkout either (measured 2026-12-05).**
It looks scoped and is not. `git stash push -- <pathspec>` stashes whatever that
pathspec matches, including another agent's uncommitted work and *not* only your
own, and a bare `git stash pop` takes the NEWEST entry — which in this repo may be
weeks old. Both happened in one step: a push that captured nothing of mine, followed
by a pop that replayed a two-month-old stash over a live checkout and conflicted.
The owner could not have told the resurrected work from their own. To answer "is
this failure pre-existing?", read `git show HEAD:<file>` or run the test in a
throwaway worktree; if applying is genuinely needed, use `git stash apply <ref>`
with an explicit ref, never bare `pop`, and only in a private worktree.

## User-facing docs are part of the change, not a follow-up (MANDATORY, estate-wide)

> **A capability is not shipped when its code is green. It is shipped when a
> human who does not know it exists can find it, understand why it works that
> way, and adopt it — before the merge, not after.**

Three documents, one job each. Do not blur them; they were already drifting
when this rule was written.

| document | its one job | failure if skipped |
|---|---|---|
| **README** | **WHAT** the product does — the user-facing feature surface | a reader is told the opposite of what the tool does |
| **DESIGN-GUIDE** (`docs/`) | **WHY** it does it that way — choices, rejected alternatives, reasoning | the next agent re-argues a settled question, or reopens a rejected option |
| **CONSUMERS.md** (`docs/`) | **HOW** to adopt it — worked examples and real use cases | an adopter follows the guide and gets a refusal with no hint why |

A README feature **links** to its DESIGN-GUIDE section rather than re-arguing
the rationale there; CONSUMERS.md shows something an adopter could **paste**,
not a description of one.

**The obligation:** any work item that adds, removes or changes a user-facing
capability, a public config key, a closed vocabulary value, or a compatibility
fact is **INCOMPLETE until all three are in sync**, and that sync lands in the
work, not in a later tidy-up commit. State it in the work item's own file list
so it cannot be forgotten silently.

**Make it a test, not an intention** — "we will remember to update the docs" is
precisely the check that cannot fail, which is this estate's most expensive
recurring defect. Each of these must be able to go red:

1. **every config example in all three documents parses with the SHIPPED
   loader**, and declares the current schema version;
2. **every value of every closed public vocabulary a consumer must type**
   appears in at least one of the three, so a capability cannot ship
   undocumented;
3. **every cross-document anchor resolves.**

Incident behind this: assay wave 1. The plan survived a carve, three failed
review rounds, a full recarve and an independent adversarial review — and all
of them missed that the README's headline bullet said "changed-line coverage,
**not** whole-project coverage" while the wave was shipping exactly the
whole-target mode that denies, and that `docs/CONSUMERS.md` was named in **no
work item at all** while its adoption steps had gone stale against a now-
mandatory config table. Both had the same cause: trove documents get touched
every day by the process, and the documents facing a human adopter get touched
only when somebody remembers. Recorded as assay `decisions.md` **A-270**.

## Carving for a project — where the specifics live
Project-specific constraints a carve/review agent must honor (schema policy,
gate command, stack/mutex rules, product invariants) live in that project's
`nyxloom-trove/nyxloom.toml` (`[gates.*]`, `[refs]`) and, when distilled, that
project's own `AGENTS.md`. Read `nyxloom/reference/STANDARD.md` (the canonical
layout spec), any `nyxloom-trove/STANDARD.md` sibling the project adds, and its
`[refs]` docs before carving for it. Do NOT rely on the
historical `legacy-workflow-origin/` docs — their live rules are already in
nyxloom (schema/lint/review) and this file.

## A check is only as strong as what it actually compares (MANDATORY, estate-wide)

> **A check's message states a conclusion. The code states a comparison. When
> the comparison is narrower than the message, the tool does not merely fail to
> catch something — it issues a false certification, which is worse than having
> no check at all.**

The habit that finds these, and it is cheap: **for every status your code can
report, list the distinct real-world conditions that collapse into it.** Then
check both directions — that the benign condition is not reported as the
alarming one, and that the alarming one is not reported as benign.

| # | Anti-pattern | Shape |
|---|---|---|
| 1 | **Name for object** | verifying that an identifier *exists* remotely while claiming the *thing* is verified |
| 2 | **Absence for emptiness** | folding "could not reach it" into "there is nothing there" |
| 3 | **Type for behaviour** | asserting an exception's *type* where two different causes raise the same type |
| 4 | **Superset refusal** | a refusal whose condition also matches an ordinary, legitimate state |

Corollaries. A refusal that blocks work must have its **legitimate state
constructed before it ships** — a gate that cries wolf on a healthy estate gets
switched off, and then it protects nothing. Any status meaning "I could not
determine this" must be reachable *only* from genuine indeterminacy, never as a
fallback for a failed comparison. And when you fix such a check, re-read its
message: it was usually already claiming the stronger thing.

Incidents behind this, all four found in one cmru change set and all four the
same shape: a tag-**name** presence check whose message asserted a verified
release baseline (a local tag reusing a published name at a different commit
certified a false baseline and silently dropped real work); `prefix + "-v"`
doubling reported as *"no release exists yet"*; **HTTP 404 on a release list
folded into "nothing published yet"**, so an inaccessible or renamed repository
would have stopped being checked forever, fail-open; and an abort on "tag at *or
ahead of* the snapshot" that fired on the ordinary just-released state while
advising `git tag -d` on a real release tag. Detail: `cmru/docs/CONTRIBUTING.md`
§5 and `cmru/KNOWN_ISSUES_TODO_BACKLOG.md` KI-12.

## Read the exit status from the job, never from the wrapper (MANDATORY, estate-wide)

> **A compound, piped, or backgrounded invocation reports *its own* status. If
> you did not capture the status of the thing you care about, you do not know
> it — and the number you are looking at will usually be `0`.**

* Never `cmd | tail` (or `| head`, `| tee`) and then read `$?` — that is the
  pager's status. `set -o pipefail` or `${PIPESTATUS[@]}` if you must pipe.
* A backgrounded job's completion notice reports the *wrapper*. Append your own
  marker and read that:

  ```bash
  <long running thing> > /tmp/x.log 2>&1
  echo "EXIT=$?" >> /tmp/x.log
  grep EXIT /tmp/x.log
  ```

Incidents behind this: a gate run that **failed** was reported as "exit code 0"
because the reported status belonged to the compound command; `ciu provenance`'s
real exit status (2) was read as 0 through a `| head`, which put a wrong
conclusion into a design document; and two cmru mutation-campaign runs that
executed **zero mutants** were both announced as "exit code 0" while their logs
said `MUTATION_EXIT=1`.

## Long-running controllers: plan, handoff and compaction recovery (operator-agreed, 2026-11-12)

Applies to a long-running controller or orchestrator: one agent that coordinates
jobs, hosts or other agents across hours and context compactions. Short-lived
implementers, reviewers and host agents do not keep a plan; they report to the
controller. Durable facts (decisions, designs, evidence) still go into the repo
([Persist reusable work in the repository](#persist-reusable-work-in-the-repository));
the files below are WORKING STATE, not the record.

The session-kind, pressure and readback rules below are the operator's decisions of
2026-11-14/15. They separate the two session kinds we run, because the same pressure
signal means different things in each: an interactive session cannot terminate itself,
a spawned one must. The harness facts are the ctlstat measurements of 2026-11-14 (X6:
2026-11-15) recorded in `docs/design/ctlstat/EXPERIMENT-compaction-steering-2026-11.md` and
`docs/design/ctlstat/EXPERIMENT-compaction-hooks.md`; read them for the evidence and the
verdict tables, and do not restate any behaviour they do not record.

### Interactive controller session (a person sits in it)

Nobody outside compacts or restarts this session, so it never waits for an outside
compaction: it **restarts itself** through the ONE call `ctl compact --spec` on its own tmux
pane (operator 2026-11-24), from the ladder below; the verb writes the handover, the STATE
section, the guidance and the resume prompt and launches `compact-resume.sh` DETACHED itself
(AGC-46: the four separate writes were the defect). Auto-compaction by the harness remains the
other route, and the recovery setup is what both rely on: `plan.yaml`, `.controller-state/`,
its readbacks in the repo, plus the hooks that print the read order after a compaction (and
drop the forced-yield grace count: `PreCompact` and `SessionStart` both do, and the fill
scan stops at the `compact_boundary`).

It does not stand still in anticipation of a compaction — neither an automatic one nor the
operator's `/compact`. Below 200k a pressure note is a "persist at the next semantic boundary
and CONTINUE" note. From 200k the ladder below asks it to reach a voluntary stop for
compaction at a good compaction point and to hand it to `ctl compact --spec` as ONE call: 200k
INFORM, 250k URGE. From 300k the yield is FORCED: 15 more tool calls pass, then `pre-tool-use`
DENIES every call except the handover (writes under the state directory, `plan.yaml`, the hook's
`scratchpad_dir`; reads of the state dir, `plan.yaml` and `scripts/controller/`; the
`controller-handover` skill), that ONE `ctl compact` call, and one bare launch of the checkout's
own `compact-resume.sh` (the FALLBACK, where the verb cannot run). The Stop hook is the
mechanical backstop at the same 300k: when a top-level controller's turn ends there it returns
`{"decision":"block","reason":...}` naming the ONE `ctl compact --self … --spec -` call (once
per fill band; suppressed while `stop_hook_active` is true).
The deny reason carries a copy-paste template; the guidance and prompt files go under the
state directory. (This rule exists because a controller read "stop at a semantic boundary" as
an instruction to stand still until the operator compacted, and lost hours in which work was
ready to run; and because a hook that only *suggests* a stop can be ignored past 300k.)

The forced yield applies to every top-level session of the checkout, not only to
controllers: a reviewer or "2-3 sessions per tool" session that is not a controller must
export `CTX_HOOK_ROLE=agent` with the swapped settings, or it is denied at 300k like a
controller.

Before it ends a turn it keeps one monitor armed over every running job, so a job cannot
finish or fail unnoticed while the session sits idle.

### Successor restart of an interactive session (`compact-resume.sh`, `clear-resume.sh`)

**pi parity (2026-12-09).** A pi session in a tmux pane is restarted by `pi-compact-resume.sh`
`<pane-id> <guidance-file> <prompt-file> <log>` and `pi-new-resume.sh` `<pane-id> <prompt-file>
<log>`, the pi counterparts of the two helpers: same arguments, same exit codes, same detached
launch, same per-pane lock. pi has no `/clear`, so its clean-slate verb is `/new` (a fresh session;
the previous one stays resumable by id), and a bare pi session has no `SessionStart` hook, so the
compaction receipt is the footer percentage drop (`NN.N%/NNNk (auto)`, measured 94.6% -> 19.7%)
rather than a changed receipt file. Pane logic and test seams: `pi-resume-lib.sh`; the markers were
measured on pi 1.8.0.

**pi honours `/compact <text>` (verified 2026-12-13).** The text after `/compact ` is passed as
`customInstructions` to the summariser and appended to the compaction prompt as `Additional focus: …`
(`modes/interactive/interactive-mode.js` `handleCompactCommand`, `core/compaction/compaction.js`), so
guidance works in pi exactly as it does in Claude Code and needs no separate mechanism. pi has no
smart-compaction endpoint of its own: it summarises with the session's own model, so the quality of the
surviving summary tracks that model, and a long session compacted by a small one benefits more from a
short, explicit guidance file than a narrative one. What does NOT survive is any state that was never in
the conversation: write what the successor needs into the prompt file and assume only that typed text
carries over.

**pi drops literal newlines (2026-12-13, measured in a scratch pane).** A LF byte (0x0a) typed into the
pi editor is discarded: it neither submits nor inserts a newline (`Insert newline` is shift+enter or
ctrl+j, which arrive as CSI-u sequences, not 0x0a; Enter/CR is the only submit). Multi-line text sent
with `send_text` therefore arrives fused into one line. Both pi helpers flatten guidance and prompt
through `pi_send_text` before typing: blank-line runs become ` | `, single breaks a space, control bytes
become spaces. Do not send a prompt file with `send_text` directly, and do not rely on indentation or
line structure in guidance - it is a one-line message. The Claude helpers are unaffected (their TUI
inserts pasted newlines).

An interactive Claude Code session in a tmux pane can be restarted without the operator's
click. Both helpers wait until the pane is idle (no busy marker for 3 checks, max 30 min), act,
then type the prompt file's text and Enter. Exit codes are in each script header
(0: prompt sent; 2: bad arguments or no pane, nothing sent; 3: never idle;
compact only, 4: compaction unfinished; 5: the input line never emptied, or
the pane stayed busy before the second send; 6: a `tmux send-keys` call failed;
7: per-pane lock timeout; compact only, 8: no changed compaction receipt for
the expected session was confirmed, so the resume prompt was not sent).
Compact sends `/compact ` separately, then guidance and prompt text in
UTF-8-safe chunks of at most 400 characters. Receipt confirmation defaults
to a 120-second window (60 polls at 2 seconds). The expected session id comes
from `COMPACT_RESUME_SESSION_ID`, or from `CLAUDE_CODE_SESSION_ID` when the
caller's `TMUX_PANE` is the resolved target pane. Without a known id, any
changed receipt for that pane is accepted, so another session sharing the
pane can confirm it. Before EVERY typed send both
helpers wait until the pane is idle AND the input row (the last line starting
with `❯`) is empty, so nothing is typed over text someone has in the input line.

- **Default is the ONE-call verb** `scripts/controller/ctl compact --pane <pane> --state-dir <dir>
  --guidance <name> --prompt <name> --spec -` (skill §3a): it preflights the pane, writes every
  element, checks it and launches this helper DETACHED, so an auto-compaction between two tool
  calls cannot leave it half-written. **The helper's own contract, for the FALLBACK where the verb
  cannot run:** `/compact` via `scripts/controller/compact-resume.sh <pane-id> <guidance-file>
  <prompt-file> <log>`. Guidance is OPTIONAL and a BARE `/compact` is the normal path (AGC-39):
  pass an empty guidance argument and the helper sends `/compact` with nothing after it. Only
  pass a guidance file when you genuinely need to compress context INTO the compaction, keep it
  to pointers (the handover path and the in-flight list), and remember it is a SECOND payload —
  the handover file is what carries the content. A nonempty guidance path that does not exist is
  refused (exit 2); an empty one is honoured. The resume prompt is still REQUIRED. The helper
  waits for the compaction to finish, then
  types the resume prompt after a changed receipt from the session's `SessionStart(compact)` hook.
  The pane's session must run this checkout's hook; if it is missing or points at another
  checkout, the compaction may complete but no receipt arrives and the helper exits 8 without
  sending the resume prompt. The context is kept as a summary and background work (subagents,
  Monitors, background shells, codex runs) survives. Measured 2026-11-24: 442k -> ~60k in ~46 s.
- **Clean slate: `/clear` via `scripts/controller/clear-resume.sh <pane-id> <prompt-file> <log>`.**
  Use it when the summary itself is untrustworthy or a different role takes the pane. Background
  work dies with the session. Proven 5 times on 2026-11-24 (nonce/canary test, then the assay,
  rollback, platform and edge successors).
- **Both:** the session writes its handover file FIRST (`controller-handover` skill; the
  PreCompact hook text is capped at 10,000 characters, so the file carries the content) and a
  resume prompt that points at it and its read-first list.
- **The agent's side of a compact (controller-driven):** (a) the agent chooses a clean
  boundary (nothing half-edited); (b) it writes its handover/STATE first; (c) it replies
  "ready for compact" and ends its turn; (d) the controller launches `compact-resume.sh` for its
  pane DETACHED (`setsid nohup ... >log 2>&1 &`, never a foreground or `run_in_background` Bash
  call: the tool timeout is 2-10 min, the helper may wait up to 90 min, possibly between
  `/compact` and the resume prompt) with an EMPTY guidance argument by default (bare `/compact`;
  add a guidance file only if you need to compress pointers into the summary, and then keep only
  the handover pointer and the in-flight list: subagents
  and runs with their report paths, open hand-overs) and a resume prompt (read the handover's
  newest block, check each in-flight run's report, continue, report back). A sub-controller
  reporting "at boundary, ready for successor" for a `/clear` restart is handled the same way.
- **Self-compaction:** the same, except the session launches the helper itself on its own pane,
  DETACHED (`setsid nohup scripts/controller/compact-resume.sh "$TMUX_PANE" ""
  <prompt-file> <log> >/dev/null 2>&1 &` for the normal bare compaction -- the second argument
  empty, never Bash `run_in_background`, which dies with the
  session), then ends its turn; the helper acts once it has ended.
- **Limits:** the footer markers (`esc to interrupt`, `Compacting`, `ctx ?`, the input-row `❯`; one copy in
  `scripts/controller/resume-lib.sh`) are tied to Claude Code 2.1.331 and must be re-measured
  after an upgrade. Whether a cross-session message arriving in the gap between the restart and
  the prompt survives is untested, so a successor asks its peers to resend anything sent around
  the restart. Future verb: `agctl successor <pane> <prompt-file> [--clear]`
  (`docs/design/agctl/DESIGN.md` section 6a).

### Spawned or non-interactive session (subagent, Codex/opencode/pi job, worker)

Nobody sits in it and nobody applies a recovery read order for it, so it **self-terminates**
instead of continuing into a compaction: from 200k on, at the next semantic boundary, it
writes a forward-oriented continuation brief to a durable file, commits it and returns.
The controller then chooses one of two continuations:

- **compact it externally and resume the same session** with a readback attached, or
- **start a fresh successor seeded with that brief** (design of a successor brief: nyxloom
  LESSONS L23).

It resumes rather than replaces when the cache is warm, the context is reasonably sized
and the full session context is valuable for the continuation — for example review round
n+1 after the fixes came back, where the reviewer's own reading of the diff is the asset;
an external compaction is then the worse choice.

A spawned session never keeps working past 200k at a boundary. The 200k mark is the point
from which the note tells it to stop, not a target to reach.

**Pi implementers are the exception: the wrapper states their yield rule.** A
`deepseek-pi` implementer launched through `scripts/controller/pi-impl.sh` follows the
E-021 yield block that wrapper appends to every implementer prompt (the shipped
thresholds are the typed `context.worker.soft_tokens` 220000 and
`context.worker.hard_tokens` 252000 in `agctl/src/agctl/controller.defaults.toml`,
overridden per launch with `E021_SOFT`/`E021_HARD`; the `context-policy.json` that used to hold
them is RETIRED, Step 7C C1; a launcher's
own rendering wins, so read the block it appended rather than these numbers), not the
200k sentence above: it yields at
a subtask boundary from the soft threshold, and writes the priming brief the block
defines. Review mode carries no block and keeps its own rules. How a controller briefs
the run, reads the YIELD line and starts a successor is in
`scripts/controller/BRIEF-TEMPLATE.md` section 9.

### Context pressure ladder

A note, not a checkpoint: it arrives with a tool result, so it costs no extra model
roundtrip. The delivery channel measured in the hooks experiment (E3) is a Claude Code
`PostToolUse` hook appending `additionalContext`; the same kind of note has to be delivered
some other way on a harness that has no such channel. The ladder is a rule about wording
and cadence.

- **From 100k on**: a note every 50k tokens of context.
- **Below 200k** (controller): the wording prefers finishing the current unit of work, persisting
  state at semantic boundaries and planning a voluntary stop for compaction from 200k on.
- **From 200k on**: the wording differs by role (below).

The hook (`scripts/controller/hooks/ctx-hooks.py`) sends one wording per role (an Agent-tool
subagent has `agent_id` in the hook input, and `CTX_HOOK_ROLE=agent|controller` overrides the
detection for a spawned top-level session). The thresholds are named values, no ceiling and no
`autoCompactWindow` enters them (operator 2026-11-24; the 500k/650k tiers are gone): controller
`CTX_INFORM_AT` 200k, `CTX_URGE_AT` 250k, `CTX_FORCE_AT` 300k with `CTX_FORCE_GRACE` 15 tool calls
(`controller.force_grace_calls`, raised 2026-12-25, DEC-015);
agent `CTX_SOFT_AGENT` 200k:

- **Controller / interactive session**: at 200k INFORM: reach a voluntary stop for compaction at
  the next semantic boundary (a good compaction point): draft the handover (controller-handover
  skill), sync the plan, hand all four elements to `ctl compact --spec` in ONE call (see
  "Successor restart" above) and end the turn. At 250k the same reminder, with a stronger
  urge. At 300k the yield is FORCED: after a grace of `CTX_FORCE_GRACE` (15) more tool calls a
  PreToolUse hook DENIES every tool call except the handover itself (Write/Edit of a file under
  `.controller-state/`, `plan.yaml`, Read under the state dir and `scripts/controller/`, the
  `controller-handover` skill, ONE `ctl compact` call, and a Bash call that is only the launch of
  `compact-resume.sh`/`clear-resume.sh` as the FALLBACK), until the context is below 300k again.
  Auto-compaction is DISABLED in every harness config (DEC-015), so the ladder is the only stop;
  a Stop hook `decision:block` at >= 300k is the mechanical backstop at the end of a turn (once
  per fill band; a session that ignores the ladder reaches the provider's context error at the
  328k window).
  The deny message prints that ONE-call template. The
  controller decides how its agents are guided.
- **Agent session**: marker only below its soft threshold. From it, follow the dispatch brief's
  context rule if it has one; otherwise decide at the next semantic boundary: a small remainder is
  finished and reported; a large one ends the session with a report that is the handoff (done and
  verified, half-known, the exact next step, facts that exist only in the conversation). The
  controller decides who continues.

Both roles are told to weigh the same three things, not to count tokens: the remaining effort, what
already lives in tools and files versus only in conversation prose, and how well the work resumes
from a prose-only readback.

Measure the fill from the session's OWN transcript. Inside an Agent-tool subagent the
hook input's `transcript_path` is the PARENT session's file (its own is
`<parent dir>/<session_id>/subagents/agent-<agent_id>.jsonl`); reading the parent's size
once produced a false "past 200k" note that made a subagent stop early (live-session
observations 1-2 in `EXPERIMENT-compaction-steering-2026-11.md`).

A **semantic boundary** is a point where a unit of work is finished, its outcome is
durably recorded and nothing is half-edited. It is **not** necessarily a commit or a green
gate — either of those is one way to reach such a point, not the definition.

No tool-call count appears anywhere in this rule: call counts are an artifact of tool
granularity, and the earlier ARM/CUT rule built on them is retired. Which boundaries real
sessions actually reach has not been measured yet (a later study).

### Readback after a compaction or resume

A readback is built from the session transcript before a compaction, or on resume after
one. Its content depends on the session kind (operator refinement of 2026-11-15):

- **Controller session** (about 30k tokens in total): **the most recent prose** (about 10k
  tokens) **plus the delta since the previous readback's marker**. It does NOT carry the
  original goal prompt: a controller's anchor is its plan file, and its goal shifts over
  time, so the first prompt would mislead.
- **Spawned or targeted session**: **the original goal prompt** (what the work is for, in
  the words it began with) **plus the most recent prose** (about 10k tokens) **plus the
  delta since the previous marker**.

The controller chooses the sizes. Prose between the original prompt and the recent prose
may be lost on purpose, and a readback never duplicates an earlier one (that is what the
marker is for). `plan.yaml`, the operator decision log (verbatim turns and interview
answers) and the `HANDOFF.md` resume section are read FIRST and are not part of the
readback budget.

Mechanics on a harness with the hooks: the `PreCompact` hook builds the readback file
(its stdout also reaches the summarizer: E2, X2), and the `SessionStart[compact]` output,
which lands after the summary and the kept messages (X2), points to that file; the session
ingests it as its FIRST action. For a spawned session the controller compacts externally,
the resume prompt carries the same pointer.

Build it with:

```
nyxloom-harness extract <session.jsonl> --preset readback --budget-tokens N --since <marker of the previous read-back>
                                    [--goal-prompt | --goal-file GOAL.md]   # spawned/targeted sessions only
```

`N` is the controller's choice (the window and the amount of agent communication decide);
the recent-prose tail is `--tail-prose-tokens` (10000 by the preset), and the anchor is the
opt-in flag, exactly because a controller session must not inherit its first prompt as a
goal.
The preset includes agent prompts and results and never drops operator turns or interview
answers. The `readback` preset exists for Claude Code transcripts only; a controller on
another harness uses `extract` with `--profile all --agent-comms full` and its own budget
until [NL-65](nyxloom/nyxloom-trove/backlog/NL-65-readback-weights-older-agent-comms.md)
extends it. This supersedes the older character-budget builder
(`scripts/controller/build-readback.py`) for the operator-mandated recipe; the builder
remains for Codex run finals.

Per-harness situations (interactive, headless, opencode, pi, Codex) with what builds a readback, what makes a session ingest it, whether each row is tested, and the command lines: [docs/design/ctlstat/HARNESS-COMPACTION-CHECKLIST.md](docs/design/ctlstat/HARNESS-COMPACTION-CHECKLIST.md).

The recovery hook after a compaction (`SessionStart`) prints ONE first command,
`scripts/controller/resume-read.sh <role>` (the role name: any of the derived project
controllers, or `main` when one exists). It prints, in one tool call and each slice under a header
with its size and cap, exactly what a restarted session needs and nothing else: for ANY role its
own `PRIME.md` (`$state/<role>/PRIME.md`, else the configured `$state/$PROGRAM/PRIME-<role>.md` as
the fallback) and its own `<role>/plan.yaml`; for `main` additionally the newest `RESUME HERE #N`
block of its `HANDOFF.md` with its `(#N ...)` update lines, the last 3 sections of its
`DECISIONS.md`/frozen archive, `git log --oneline -8 origin/main` and the worktree count; for a
topic its `STATE.md`, its `DECISIONS.md` when present, — **decided by the FILE, not a list** — the
newest RESUME block of its `HANDOFF.md` whenever that file has one, and its successor handover only
when newer than `STATE.md`. It is read-only and offline; a missing file is a `MISSING` header, not a
failure. **No role is served any slice of `PROGRAM-*/PROGRAM.md`** (CTL-190): the single-controller
era's `## 1-3.` headings and its section 8 log are preserved verbatim at
`docs/design/controller-instrumentation/PROGRAM-2026-11-24-FROZEN.md`, but they are history, not any
role's orientation — a controller's world-view is its own prime, plan, state, handover and decisions. The hook then prints the handover's
`FIRST ACTION` and `READ FIRST` lines (main controller only) and the session's own readback
`readback-<session_id>-N.md` (read IN FULL after the slices; the state is in
`.controller-state/hooks/readback-state-<session_id>.json`; the newest 3 readbacks per session
stay). After the compaction, check reality before acting (job status, `git worktree list`,
host campaigns) and re-arm the watches.

### Harness support matrix (measured 2026-11-14; X6 measured 2026-11-15; UNTESTED stated per row)

| Harness (version measured) | Steered compaction and resume | UNTESTED |
|---|---|---|
| Claude Code (2.1.319 in E1-E6, 2.1.325 in X1/X2) | the interactive steering channel is hooks: `PreCompact` stdout reaches the summarizer, so a handover file becomes part of the compaction instructions, and `SessionStart[compact]` output lands after the summary and the kept messages, so the recovery read order is republished into a compacted context (both measured headless in X2, one observation each; the experiment doc still lists the live interactive observation as pending); headless: `claude -p --resume <id> "/compact <instr>"` per message, and one long-lived `-p --input-format stream-json` process where `/compact` is a stream message (E1, E2, X1, X2) | auto-compaction inside the stream-json process; whether a non-zero `PreCompact` exit blocks compaction; whether an external process can compact a RUNNING interactive session; `claude --bg` (E6 refuses to start without an interactive trust acceptance) |
| opencode 2.2.6 | `POST /api/session/:id/compact` compacts with a real model and streams the SSE compaction events; the endpoint has no instruction field, so steering is the plugin `compaction` hook plus a handover file (X4, `POC-opencode.md`) | the `compaction` config block with a real model; `opencode run` as a compaction trigger |
| pi 1.5.0 | rpc `compact` with `customInstructions` obeyed by a real model; `session_before_compact` fires for auto (`threshold`) and manual compactions and can read a handover file, and in supply mode returns that handover as the summary with zero model calls (X5) | the json-mode (`-p`) compaction event |
| Codex 0.167.0 | `exec resume <thread_id>` works (3 resumes in X3). Triggers: the app-server `thread/compact/start` works 4 of 4 (returns `{}` before the work ends; wait for the `contextCompaction` item pair; the summary is not in any event, only in the rollout file) and the TUI `/compact` works (tmux); `exec resume <id> "/compact"` does NOT compact (the text is sent as a plain prompt), so it is not a trigger (X6). Steering: `thread/compact/start` has no instruction field and the default summary is not steered by instructions, but the config key `compact_prompt` steers it, at launch (`-c`) and per thread on `thread/resume` (X6). Compaction keeps the user messages verbatim and drops the assistant messages (X6). A spawned Codex session may equally continue as a successor seeded with its brief | the AUTOMATIC threshold compaction (X3: no event under four `model_auto_compact_token_limit` settings; `..._scope=total` untried); that a per-thread `compact_prompt` persists into later automatic compactions (X6); `thread/goal/set` and a goal as a brief carrier across compaction (X6); retention of very long user messages; TUI and app-server combined on one thread |

An interactive controller is steered by hooks where its harness has them, and is
otherwise left to the harness's own compaction, with the recovery files as what it can rely
on. A spawned session never depends on being compacted: it self-terminates with a brief,
and the controller chooses compaction-resume or successor.

### Controller working state (`plan.yaml`, `.controller-state/`)

This is the recovery setup an interactive session relies on (above), and the reason a
readback is worth building at all.

- **One owner.** The controller owns a **gitignored `plan.yaml` at the repo root**
  and a gitignored `.controller-state/` directory. Every other agent talks to the
  controller (messages, reports) and never edits them. A second controller in the
  same repository keeps its own checkout and its own state files.
- **`plan.yaml`** is the controller's work plan: one item per track with `id`,
  `title`, `state` (`planned|running|awaiting-review|fix-round|mergeable|merged|released|blocked|parked|decision|done`),
  `owner` (route, agent or host), `depends_on` and `next`. Running jobs and agents are
  DERIVED from the run directory, not listed. Edit it with a script or patch that fails
  loudly, and verify every edit (a string replacement that matched nothing has
  silently kept a stale state more than once).
- **`.controller-state/`** holds `sessions/index.tsv` (role → its own session directory) and each
  session's append-only `HANDOFF.md`; the central `HANDOFF.md` is FROZEN pre-migration lineage. New
  ticks go to the role's session HANDOFF (append-only ticks with real `date -u`
  timestamps and, before a compaction, a `RESUME HERE #n` section: standing rules, what
  is merged, in flight, hosts, next priorities, lessons), `operator-decisions.md`
  (EVERY operator turn and interview answer, VERBATIM) and `readback-<session_id>-N.md`.
- **Read-back recipe:** built per [Readback after a compaction or resume](#readback-after-a-compaction-or-resume).
- **Plan consistency** is checked by a validator in the controller kit
  (`scripts/controller`, planned: parses `plan.yaml`, checks schema and states, flags items
  whose branch, run or report no longer exists). It must run as part of the status and
  watch scripts the controller already runs, so the controller reads exceptions only and
  does not pay an extra call per tick. Until it exists, verify each edit by hand.
- **Known limits of the extract.** Not all prose is equal: older agent communication
  should weigh less than recent decisions (open: NL-65).
- **State placement.** The controller's working state (`plan.yaml`, `.controller-state/`) is
  the one exception to the kit rule "keep state outside the checkout"
  (`scripts/controller/docs/DESIGN-GUIDE.md`): run records, queue state, host facts,
  credentials and evidence archives still live under `CONTROLLER_HOME`.

### Pi sub-controller harness (`scripts/controller/pi-ctl/`)

Launch a long-running pi sub-controller with `scripts/controller/pi-ctl-launch.sh <role>`.
The launcher starts tmux session `vbpub-<role>`, keeps one pi session id per role, and
refuses a matching live lock or tmux session. Use `--fresh` to choose a new session id;
use `--print-command` to inspect the resolved launch without starting anything. The
launch uses explicit extensions with `--no-extensions` and `--no-approve`; it does not
write project `.pi/settings.json` or wait for a trust dialog. Pi's `--no-approve` ignores
trust-gated project-local resources, while the explicitly named extensions still load.

Every component of the configured `PI_CTL_ROOT` path is checked as written before
normalization; any symlink component is refused, including a final symlink followed by
`/` or a symlink before `..`. This applies to system-owned components too. If one is a
symlink, choose an absolute physical path with no symlink components. The parent-directory
swap race after checking is BY DESIGN: it requires a hostile process with the same user
identity, which already has read and write access to the state root. This check is not a
tamper boundary against that user.

The pane requires util-linux `flock` and holds the kernel lock on the persistent
`locks/<role>.lock` file for the full pi process lifetime. The file is never unlinked or
replaced; the kernel releases the lock when pi exits or crashes. Symlink and non-regular
lock paths are refused. Before creating state, the extension checks its inherited file
descriptor against this role's lock path and inode and requires an exclusive flock record
in `/proc/self/fdinfo/<fd>`. A hand-started pi without the pane descriptor is refused.
`--print-command` shows the lock path and requirement without starting anything. The
registered suite checks that tester-unified provides `flock`.

Use the pi-ctl `start_job` tool to launch `codex-impl.sh`, `pi-impl.sh`, or
`pi-review.sh` in a worktree under the repository's `.worktrees/` directory.
Codex implementation jobs run inside `pi-pidns-bash`; pi launchers start
directly because nesting that wrapper fails, and `pi-impl.sh` puts its agent's
bash calls inside the wrapper itself. Pi implementer jobs must be started with
`start_job`, not from a bash tool call or under `start_monitor`. Codex and pi
implementer jobs have no `start_job` lifetime cap or stop tool. `pi-review`
keeps its own review budget: `PI_REVIEW_MAX_SECONDS` (default 7200) and the
`PI_REVIEW_MAX_STREAM_BYTES` stream-size limit (default 268435456 bytes); it
stops its review when either limit is exceeded. Watch for the `pi-ctl-job` end notice, or use
`scripts/controller/job-check.sh '<run>' '<worktree>' '<route>' [ '<report>' ]`
after a restart or when you need the recorded result. `start_job` prints this
complete shell-quoted command; the route is the launcher's effective route, and
the optional report argument is included when supplied.
`.env.controller.local` is parsed by `controller_init`/`controller_load_config`,
never sourced, but route precedence is launcher-specific. `codex-impl.sh` loads
it before route selection, but the loader never overwrites a caller value: a host file's
`CODEX_ROUTE` supplies the route only when the caller set none, so an inherited or `start_job`
route (set by the caller) wins. `pi-impl.sh` restores
nonempty caller values for `PI_ROUTE`, `PI_MODEL`, `PI_THINKING`, and
`PI_SESSION_DIR`; for `PI_EXTRA_ARGS` and `PI_RUN_MODE`, any caller-set value,
including empty, wins. Otherwise those pi fields can come from the local file.
`pi-review.sh` passes its account-derived `PI_ROUTE` to `pi-impl.sh` and sets
review mode with empty extra args, so those explicit values win. Other local
configuration values remain available unless a launcher pins them later.

```bash
scripts/controller/pi-ctl-launch.sh hostobs
PI_CTL_PROVIDER=opendesign_github2 scripts/controller/pi-ctl-launch.sh hostobs
scripts/controller/pi-ctl-launch.sh --fresh hostobs
scripts/controller/pi-ctl-launch.sh --print-command hostobs
```

The defaults are provider `opendesign_volker`, model `deepseek-v4.1-flash-eco-1214`, thinking
`max`, and the repository root as the working directory. Set `PI_CTL_PROVIDER` to
`opendesign_github2` to switch accounts; the pane sources `$HOME/.env.ai` and exports
only the matching `OPENDESIGN_API_KEY_*` key. `PI_CTL_MODEL`, `PI_CTL_THINKING`,
`PI_CTL_CWD`, `PI_CTL_SESSION_DIR`, `PI_CTL_ROOT`, and `PI_CTL_PRIME` override the
corresponding defaults. Keep `PI_CTL_ROOT` outside every checkout; it defaults to
`$HOME/controller/pi-ctl`. State directories are mode 0700 and state files mode 0600.

The extension polls `inbox/<role>/` once per second. A peer message is renamed into a
processing claim before injection and carries a stable id. Since pi's `sendMessage()`
returns `void` and pi persists a custom message only when a running turn consumes it, a
claim keeps its id and is never injected twice into the same session runtime: the
duplicate bug seen in the 2026-11-28 smoke was the extension retrying a message pi had
already accepted. The claim stays on disk until pi's persisted `custom_message` entry
shows the same custom type and id, or until a fresh session runtime (`startup`, `resume`,
`new`, `fork`) proves the old agent-level queue is gone and re-delivers it exactly once;
a `/reload` keeps the live agent, so it re-delivers nothing. Only a synchronous refusal
(pi did not accept the message) counts as a failed attempt, and only those attempts
produce the durable report to main. Wake-ups follow the same rule.

At each `agent_end`, the extension logs the count and queues one line when any
claimed inbox messages are not yet found in pi's persisted entries. It does not start
a turn, and the claim is never re-injected into the same live runtime because
pi may still hold it or may have dropped it during abort. Polling also reports a
queued id missing from persisted entries after two idle/no-pending observations at
least 30 seconds apart; the claim stays on disk for a fresh runtime. Restarting
the session replays the durable claim. Unobservable abort-drop uncertainty while
busy remains tracked in CTL-71.

At `session_start`, the extension arms one-time role context for the first model
turn: a persistent context message with a bounded `PI_CTL_PRIME` excerpt and the
first prompt, which may be typed input, a peer message or a wake-up. It adds
that message before the model runs, without starting a turn, and saves the
original goal in the session log so compaction and restart can recover it. A
persisted marker prevents repeating the role context on resume.

`send_message` writes atomically to `inbox/<to>/`; use `to=main` to reach the Claude main
controller. A shell outside pi uses `scripts/controller/pi-ctl-send.sh <role> <text|->`, which
writes the same envelope atomically, prints the message id, and refuses an invalid name, an
empty or oversized body, and a state root that is relative, inside the checkout or has a
symlink in any component through `inbox/<role>` (sender `main` by default,
`PI_CTL_SEND_FROM`/`--from` to change it). It checks before directory creation and again
before publication; a check-then-use filesystem swap remains a known race. Main uses the tested bridge, which replays claims after restart, prints a fixed
peer-message/not-operator-approval header and retains each claim until the explicit id ack:

```bash
# Start this in the main controller's monitor, from the repository root.
node scripts/controller/pi-ctl/bridge.mjs watch
# Later, from a main shell after recording the message id:
node scripts/controller/pi-ctl/bridge.mjs ack "$message_id"
```

Run `watch` in the main controller's monitor. Copy the id from the fixed header into
`message_id`, record the message in main's own state, then run the one `ack` command above.
A successful print is the delivery: the watch process records the claim it handed over and
never prints it again, however long the ack takes. A restarted `watch` replays every
unacknowledged claim once, and reports one once if it was printed but still unacknowledged
after a real timeout (default 30 minutes, `PI_CTL_BRIDGE_ACK_TIMEOUT_SECONDS` from 1 to
604800 seconds). The timeout is measured from the first print of any process, so a restart
cannot postpone it; only `ack` ends a claim, and a report never deletes one.

Inbox bodies are capped at 16 KiB and sends at 64 KiB by default. The send and inbound
limits default to 10 messages per peer per hour; `PI_CTL_SEND_LIMIT`,
`PI_CTL_INBOUND_LIMIT`, and `PI_CTL_LOOP_WINDOW_SECONDS` adjust them. Excess inbound
messages stay queued with one notice per rate window. There is no automatic reply. Wake-ups
persist across restarts, fire once, and allow 10 seconds through 24 hours with at most 32
pending. Monitors run only through `pi-pidns-bash`; `start_monitor` waits for an
in-namespace readiness marker before reporting success. They allow up to four watchers for
at most one hour each, cap lines at 2 KiB, and batch/rate-limit output. Monitor processes
are not persisted; a restart reports which ones ended and asks the controller to re-arm
needed watchers. Stop affects only a child process started by that extension.

Self-compaction starts only from `agent_end` at the controller force line (`context.controller.force_tokens`,
300,000 in `controller.defaults.toml`; DEC-015; `PI_CTL_COMPACT_AT` overrides per run), not
at `context.controller.compact_at_tokens` (150k), which is the keepalive watcher's idle-compact gate
(`ctl-keepalive.sh`). At the same force line pi-ctl's `tool_call` guard lets
`force_grace_calls` (15) tool calls pass, then blocks every call except the handover path
(one bare `ctl compact ...` of this checkout, a read under the state dir or a
controller-handover skill file, write/edit of the role's HANDOFF.md/STATE.md); ending
the turn is not a tool call and is never blocked. Its
instructions preserve the original goal, in-flight identifiers and up to 8 KiB of the
role's `PI_CTL_PRIME` file; after completion the session runs
`scripts/controller/resume-read.sh <role>`. Pi's automatic compaction hook accepts a
`CompactionResult`, so the extension supplies a readback summary through that supported
result instead of returning unsupported custom instructions. A compaction that fails or
leaves context above the threshold backs off; after three failures the controller writes a
stable-id notice to `inbox/main/`. The launcher only saves a new session id after the pi
extension signals successful `session_start`; a failed pane leaves the previous resumable id
intact. The event log records lifecycle facts and token counts, never message bodies or
environment values.
The controller suite covers the harness with a fake pi API; live provider and TUI behavior
still need an operator smoke run after account access is available.

Every command behind `pi-pidns-bash` -- the model-facing bash tool, `!`/`!!` user
commands and monitors started by the extension -- loses every `OPENDESIGN_API_KEY*`
variable: `pi-pidns-bash-worker.sh` unsets them by prefix before `bwrap` starts, and the
extension's monitor environment drops the same names. Pi itself keeps its key. A shell
that reads `$HOME/.env.ai` explicitly can still recover one; that is the documented
limit, and no repository code needs the variable in a tool shell.

The installed pi 1.6.0 bash tool starts its shell with only standard input, output and
error in the Node `stdio` array (`dist/core/tools/bash.js:75-79`). Node 26 treats
unspecified child descriptors 3 and above as `ignore` ([child-process stdio
documentation](https://nodejs.org/api/child_process.html#optionsstdio)). The monitor
spawn explicitly sets the controller lock descriptor to `ignore` in an extended stdio
array, so neither a tool shell nor a monitor launched through `pi-pidns-bash` can keep
the lock after pi exits.

## Persist reusable work in the repository

Outside the repo is scratch: anything reusable, cited, or decided lives in the
repo. See [`scripts/controller/README.md`](scripts/controller/README.md) for
the controller operating procedure and local configuration boundary.

## When you hit an infra or setup gap, fix it and record it in the project's own docs (MANDATORY, estate-wide, operator 2026-12-05)

> **An infra stumble that leaves only a one-off command, a temporary flag, or a
> note buried in `.controller-state/` will cost the next agent the same
> investigation. The durable home is the subproject's OWN canonical doc.**

This binds every agent, tool, controller and implementer — not just product
capabilities (that is the section above). Any time you hit, or answer, one of:

- **a setup/infra gap** — a missing package, firmware, credential, mount, tool
  flag, or an environment assumption nothing documents;
- **"how was this done before?"** — a question about prior method whose answer
  lives only in someone's head, a scratch note, or a chat log;

do two things in the SAME work item, before it is done:

1. **Fix the canonical project doc** (the subproject's `README.md`, `docs/`,
   `CHANGES.md`/backlog — whichever a future reader of *that project* would open)
   with the fact needed to make the work efficient next time. Verify the fact
   against the real files, not from memory or a plausible-looking source.
2. **If a hazard is still reachable from code**, file it in THAT subproject's
   own backlog for a coded run. Never a local workaround, never a silent-failure
   left for a human to remember. (Controllers do not hand-edit engine code —
   the doc/backlog fix is the controller's, the code fix is a dispatched run;
   see [Worktree protocol](#worktree-protocol) and the sub-controller rule.)

A scratch/operator-state note is a POINTER, never the sole record. The name of
the game is: the next agent opens the project, finds the fact where they look
for that project's truth, and does not re-derive it.

Incident behind this: the vm-lab run needed a Secure Boot guest, but the
`vm-lab` README documented only the plain OVMF pair, so a guest meant to prove a
signed chain could silently run non-SB and prove nothing; the fact (which
firmware pair is SB-capable, and how to verify the VARS carries the Microsoft
keys) lived nowhere a reader would look. Recorded 2026-12-05: docs fixed in
`vm-lab/README.md` + `CHANGES.md`, the still-reachable `start` hazard filed as
`VML-BL-33`.
