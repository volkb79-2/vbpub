# PLAN — controller scripts + agctl become ONE product

**Operator direction, verbatim (2026-12-15):**
> "the controller scripts should become a product too - ideally not be called from
> `scripts/controller` anymore but through our `agctl` - or a sibling cli to replace the
> controller scripts!"
> "move towards making controller scripts and agctl a single product."
> "we would need to aim at a deployment that covers everything needed, the repo should
> just become the sources of a product but which are not consumed live."

**Operator's chosen order for the units:** (1) agctl wheel + install, (2) this plan,
(3) ctlstat console.

## 0. What is true today (measured 2026-12-15, do not re-derive)

- `agctl` is **NOT installed** in the cockpit: `command -v agctl` exits 1, absent from
  `/opt/mdt/venv/bin`. Its packaging is real (`pyproject.toml`, `[project.scripts]`
  `agctl = "agctl.cli:main"`, ONE dependency `cli-extended>=0.8.0`).
- **The wheel BUILDS**: `python3 -m build --wheel` → `agctl-0.1.dev…-py3-none-any.whl`;
  `pip install --dry-run` into `/opt/mdt/venv` says "Would install", dependency satisfied.
- **There is NO internal package index.** Installs in this estate are LOCAL WHEEL FILES:
  `cmru-8.1.1`'s `direct_url.json` → `file:///tmp/cockpit-rollout.*/cmru-…whl`;
  `nyxloom-0.13.0`'s → `file:///tmp/mdt-inputs/pip/wheels/nyxloom-…whl`.
- **The cockpit venv reverts on container recreate** (memory
  `cockpit-tool-rollout-opt-mdt-venv`), so any rollout needs a re-apply step.
- `ctl` is **already structurally the entry point**: every verb is a pure pass-through
  (`run()`, `ctl:104`) to the script that implements it. The gap is that `ctl` is a
  *script in the tree* rather than a *shipped CLI*, not that the shape is wrong.
- What `scripts/controller` actually carries that a wheel must account for:
  `lib.sh` (config loading, the layering `test-ctl.sh` mirrors), the hooks
  (`hooks/ctx-hooks.py` + settings wiring), the tmux helpers
  (`compact-resume.sh`, `clear-resume.sh`, `pi-*` variants, `ctl-keepalive.sh`),
  the launch wrappers (`pi-impl.sh`, `h-pi-job.sh`, `h-codex-job.sh`,
  `h-claude-job.sh`, `claude-window.sh`, `codex-tmux.sh`), the review wrappers,
  `remote-gate.sh` + `scripts/netcup/runner/**`, `resume-read.sh`, and the tests.

## 1. The target and why it is worth it

**Target.** An operator runs `agctl …` (or a sibling `ctl` CLI) and gets today's
`scripts/controller` behaviour — launches, jobs, reviews, compaction, lanes, resume reads —
with the shell scripts as its implementation behind the CLI, not as its entry point.

**Why.** Today the entry point is a directory of shell scripts that only exist inside a
checkout. That is why a new cockpit needs the whole repo, why `agctl` "being a product" is
currently meaningless (it is not installed), and why an operator has to know that `-H`
precedes the verb. A shipped CLI is discoverable (`--help`), versioned, and installable.

**Non-goal.** Do not delete the scripts. They are the implementation, and the estate's
knowledge lives in them (trailing comments, witnesses, the CTL-… decisions). Moving the
*entry point* is the work; rewriting 20k lines of bash is not.

## 2. The seam, named

Two candidate shapes; pick ONE before writing code:

**A — `agctl` grows the verbs (preferred).** `agctl start`, `agctl job`, `agctl review`,
`agctl restart`, `agctl compact`, `agctl relaunch`, `agctl lane`, `agctl resume-read`.
Each is a python entry that resolves the same config `lib.sh` loads and `exec`s the
existing script. `ctl` becomes a thin deprecated alias. Precedent: `state`, `context`,
`sessions` already live here, and `state_cli.py`/`context/verbs.py` show the registry pattern.
**Cost:** agctl must reach `scripts/controller/**` at runtime → it needs a way to find the
script root, which is a real packaging question (§4).

**B — `ctl` becomes its own wheel.** Ship `scripts/controller` as a console-script package
(`pyctl`), leaving agctl as a library. **Cost:** two products again, which contradicts the
operator's "single product" line. Keep as fallback only.

**Recommendation: A.** It matches the existing registry pattern and the operator's words.

## 3. Which verbs move first, and in what order

Move the ones that are **already pure reads** first, because they cannot break a live session:

| wave | verbs | why first |
|---|---|---|
| 1 | `state`, `status`, `sessions`, `lane status/logs` | read-only; already in agctl or trivially adapted; lanes report, they do not act |
| 2 | `resume-read`, `compact` | the restart path; `ctl compact` is already ONE atomic verb — a natural wheel verb |
| 3 | `start`, `job`, `review`, `restart` | these LAUNCH; each needs its route/account resolution proven through the CLI before the script path is retired |
| 4 | `remote-gate` run/collect | the heaviest; keep the script as the implementation and only add a verb that execs it |

**Rule for every wave:** the new verb is added *alongside* the script, gated, and only then
is the script path described as deprecated. Never the reverse. This is the same
"scripts consume agctl incrementally" agreement as §5 below.

## 4. What the wheel must carry — SETTLED BY THE OPERATOR: deploy the scripts too

**Operator, verbatim (2026-12-15):**
> "we should deploy the scripts somewhere as well in parallel with the wheel so we get a
> defined state deployed."

This resolves the rooted-wrapper problem without waiting for a packaging decision: **the
deployment unit is the wheel AND a deployed scripts tree, shipped together and versioned
together.** The CLI resolves its script root to the DEPLOYED path, never to a checkout. A
cockpit then holds a *defined state* — one wheel version plus one scripts version — rather
than whatever the checkout happens to contain at that moment. That is exactly the operator's
"repo becomes sources, not consumed live."

**The deployed layout (proposed; the paths are a decision to confirm):**

```
/opt/mdt/controller/<version>/
    bin/            the scripts, executable as today (resume-read.sh, ctl, ctl-*.sh, …)
    hooks/          ctx-hooks.py and the hook wiring it needs
    lib/            lib.sh and the sourced helpers
    VERSION         the same version string the wheel carries
    MANIFEST.sha256 every deployed file, so a tree is verifiable and a partial copy is detectable
/opt/mdt/controller/current -> <version>/     (one symlink, the only mutable thing)
```

`AGCTL_SCRIPT_ROOT` (or the CLI's own resolution) points at `/opt/mdt/controller/current/bin`.
The one remaining freedom — where `current` points — is what makes a rollback a symlink
flip instead of a rebuild.

**What this must NOT assume, measured today:**
- The scripts assume a checkout in places: `.env.controller` at the repo root, `lib.sh`'s
  config layering, and tests that read the repo tree. **Each script's path assumptions must
  be inventoried before the deploy tree is declared complete** — this is the real work in
  this unit, not the copy.
- The cockpit venv reverts on container recreate, and so will `/opt/mdt/controller`; the
  deploy procedure needs its re-apply step, like the wheel.
- `scripts/netcup/runner/**` (the gate runners) run on HOSTS, not in the cockpit, so they
  are a SEPARATE deploy target with its own lifecycle. Do not fold them into the cockpit tree
  and then wonder why a lane cannot find its runner.

### 4b. THE PATH INVENTORY (measured 2026-12-15), and why the §4 layout is WRONG as written

**The §4 layout splits `lib.sh` from `.env.controller`, and that is a hard break.** Measured:
`lib.sh:393` derives the defaults file from **its own location**:
`lib_dir=$(dirname "${BASH_SOURCE[0]}"); defaults_file=$lib_dir/.env.controller`, and a missing
defaults file is not tolerated silently — it is a WARNING and the caller continues on inline
fallbacks. So §4's `lib/lib.sh` + a root-level `.env.controller` would make **every deployed
script quietly run on steam** while printing one warning. The defaults file must sit
**beside `lib.sh`**, wherever that is.

Second break in the same place: **52 scripts do `. "$SCRIPT_DIR/lib.sh"`**, and ~20 more
resolve siblings by `$SCRIPT_DIR` (measured counts below). The deploy tree may not separate
files that are looked up by "beside me" unless that `$SCRIPT_DIR` expression is changed in all
52 — which is the rewrite §1's non-goal forbids. **The layout must preserve one flat directory
of scripts, because that is the assumption the scripts actually make.**

Sibling references by `$SCRIPT_DIR` (count of files naming each): `lib.sh` **41**,
`opendesign-accounts.py` **35**, `review-prompt-rules.md` **7**, `series-review-prompt-rules.md`
**7**, `codex-impl.sh` **6**, `implementer-prompt-rules.md` **5**, `pi-rpc-driver.py` **4**,
`pi-pidns-extension.js` **4**, `pi-ctx-note-extension.js` **4**, `implementer-yield-block.md`
**4**, `context-policy.json` **4**, `account-home.py` **3**, `pi-impl.sh` **3**, `pi-live.py`
**2**, `pi-ctx-extension.js` **2**, `pi-ctl-pane.sh` **2**, `ctl-limits.sh` **2**,
`continue-empty-completion.md` **2**, plus singletons (`route-resolve.sh`, `route-relaunch.sh`,
`resume-lib.sh`, `pi-resume-lib.sh`, `remote-gate.sh`, `pi-ctl-launch.sh`, `hx.sh`,
`opencode-impl.sh`). Prompt rule files and `.js` extensions are **data and executables alike**,
in one directory, addressed only by "beside this script".

**Repo-root assumptions: 6 files, and 4 of them already honour an override.** Measured:

| file | derivation | override |
|---|---|---|
| `resume-read.sh:58` | `REPO=${RESUME_READ_REPO:-$(cd "$SCRIPT_DIR/../.." && pwd -P)}` | **YES** |
| `ctl-hygiene.sh:21` | `repo=${HYGIENE_REPO:-$(cd "$SCRIPT_DIR/../.." && pwd -P)}` | **YES** |
| `pi-ctl-launch.sh:165` | `REPO_ROOT=${PI_CTL_REPO_ROOT:-$(cd "$SCRIPT_DIR/../.." && pwd -P)}` | **YES** |
| `h-pi-controller.sh:165` | `REPO_ROOT=${PI_CTL_REPO_ROOT:-…}` (same shape) | **YES** |
| `ctl-session-dir.sh:17` | `REPO=$(cd "$SCRIPT_DIR/../.." && pwd -P)` | **NO** |
| `skills-sync.sh:22` | `REPO_ROOT=$(cd "$SCRIPT_DIR/../.." && pwd -P)` | **NO** |

So the deploy work on this axis is small and already half-designed: the four that can be
redirected are pointed at the STATE ROOT at deploy time, and the two that cannot gain the same
`${VAR:-…}` shape as their four siblings. **None of these is a repo path for the scripts' own
files** — they are the *state* location (`.controller-state`, the memory/decisions dir, skill
sources), which is a legitimate runtime input and not a packaging dependency.

**The corrected layout (this REPLACES §4's tree):**

```
/opt/mdt/controller/<version>/
    bin/           scripts, prompt-rule .md, .js extensions, lib.sh + .env.controller,
                   context-policy.json -- ALL flat at this level, addressed as "beside me"
      pi-ctl/      extension.mjs, core.mjs, bridge.mjs   ($SCRIPT_DIR/pi-ctl/)
      pi-shims/    pkill, killall, pgrep                 ($SCRIPT_DIR/pi-shims/)
      hooks/       ctx-hooks.py                          (../hooks/ from pi-ctl/, and
                                                          parent.parent/ for context-policy.json)
    VERSION        the same version string the wheel carries
    MANIFEST.sha256  every deployed file, so a partial copy is detectable and the flip is verified
/opt/mdt/controller/current -> <version>/
```

**CORRECTED 2026-12-15 (this paragraph previously said the hook must NOT get a `hooks/` subdir —
that was WRONG, and the resolver measurement is why).** `hooks/ctx-hooks.py:204` reads
`Path(__file__).resolve().parent.parent / "context-policy.json"`, so its policy is TWO levels
up; a flat `bin/ctx-hooks.py` would look for it one level too high and refuse every hook call.
`pi-ctl/core.mjs:318` also hard-codes `new URL("../hooks/ctx-hooks.py", …)` relative to its own
location, so `core.mjs` reaches BACK into `hooks/`. Both are satisfied, and ONLY satisfied, by
shipping the hook at `bin/hooks/ctx-hooks.py` with the policy at `bin/context-policy.json`
(which is also what `core.mjs:14`'s `dirname()/../context-policy.json` requires). Flat `bin/`
holds everything a script addresses as `$SCRIPT_DIR/<name>`; `pi-ctl/` and `pi-shims/` stay
subdirectories because `pi-ctl-launch.sh:253` and `h-pi-job.sh:1187` name those paths. Every one
of these five references is asserted against the staged tree by `build-deploy-tree.sh`, which
refuses to publish a tree where any of them misses — see `tests/test-build-deploy-tree.sh`.

**State root ≠ install root, and this is the axis the plan did not name.** On the cockpit the
STATE dir (`.controller-state`, `~/controller` runs, the memory dir) stays a checkout/home
path — it is not deployed, because it IS the operator's live data. So `REPO_ROOT`, `REPO` and
`CONTROLLER_HOME` are configured, never inferred, in the deployed world.

**The tests are the other half, and they are NOT deployable.** `scripts/controller/tests/**`
read the repo tree, run by path, and are the gate's input. They stay in the repo; the deploy
tree carries no tests. That is correct and must be said, or a later session will "helpfully"
copy them and then wonder whose they are.

**Net effect on §5's procedure:** step 3 runs `scripts/controller/build-deploy-tree.sh
/opt/mdt/controller/<version>/`, which stages `bin/` (flat for everything "beside me", the
three subdirectories named above for everything a resolver addresses by path) plus `VERSION`
and `MANIFEST.sha256`, asserts the five resolvers against the staged tree, and verifies the
manifest before the flip. Two steps are added there: (3a) set `RESUME_READ_REPO`,
`HYGIENE_REPO`, `PI_CTL_REPO_ROOT` to the STATE root, and (3b) make `ctl-session-dir.sh` and
`skills-sync.sh` accept the same variables (a small change in the repo, before any deploy).

## 4a. CONFIG: defaults DEPLOY with the wheel, values live in `~/.config/agctl/` — DECIDED

**Operator, verbatim (2026-12-15), second round — this is the decision:**
> "`.env.controller` as the defaults get deployed with the product wheel deploy next to the
> wheel - get replaced with a new deploy, owned by the product maintainer. the override is
> `.env.controller.local` goes to `~/.config/agctl/` with any live/override config of agctl,
> because later on all config will be in `~/.config/agctl/` only, the `.env.controller.local`
> will go away eventually - migrated into python toml for agctl."

**The rule, and it is the same rule as §4 stated from the other side:**

> **DEFAULTS travel with the artifact and are replaced by a rollout. VALUES live in the
> persisted home and are never touched by a rollout.**

That is why the deploy carrying `.env.controller` is CORRECT and not a wipe: the file holds
estate policy, the maintainer owns it, and replacing it on a deploy is the intended lifecycle.
What must never sit in the deploy tree is a credential, a host list or an operator setting —
those are the override file's job, and the override file lives under `~/.config/agctl/`.

**The three layers, restated with their final homes:**

| layer | today | after the deploy |
|---|---|---|
| committed defaults | `scripts/controller/.env.controller` (repo) | **ships beside the wheel**, replaced per rollout, maintainer-owned |
| host overrides | `~/controller/.env.controller.local` (measured live, 3714 B, 0600) | **`~/.config/agctl/`** |
| agctl's own config | `~/controller/agctl.toml` (absent today; `config.py:382` reads `home/agctl.toml`) | **`~/.config/agctl/`** |

**Precedence is unchanged and already implemented** (`lib.sh:374-400`): defaults → override file
→ the caller's real environment, which always wins.

**The stated end state — record it so a later session does not treat `.env.controller.local` as
permanent:** everything converges into ONE `~/.config/agctl/` TOML. The shell-sourced
`.env.controller.local` is transitional and retires when its values are migrated into agctl's
python config. So `~/.config/agctl/` being "named after a python tool" is not the misfit it
looks like today: it is the destination, and the shell file is the thing in transit.

**Migration requirement while both exist:** read `~/.config/agctl/` first, fall back to the
legacy `~/controller/` paths, and WARN on every legacy hit — so a rollout that forgot to copy a
value is visible rather than quietly right on this cockpit and wrong on the next.

**Rejected, now for a stated reason:** shipping the scripts as wheel package data. It couples
every script edit to a wheel rebuild and puts executables inside a python package where the
hook wiring cannot address them by path; the parallel deploy keeps each artifact's version
visible and lets `current` be flipped independently.

**Consequence for waves (§3):** a wave is retired only when BOTH artifacts are deployed and
that controller has used the CLI for a session. A wheel without a scripts tree is not a
deployment.

## 5. Deployment — the unit is the bundle, not the wheel

Agreed with the operator: the wheel alone does not help. The deployment unit is
**wheel + deployed scripts tree + hook wiring + settings**, documented as ONE procedure:

1. build the wheel from a gated head (`python3 -m build --wheel`).
2. install into `/opt/mdt/venv` from a **local wheel file** (the measured estate mechanism;
   there is no index), recording the sha256 like `cmru/dist/latest.json`.
3. **stage the scripts tree at `/opt/mdt/controller/<version>/`** with a `MANIFEST.sha256`,
   then flip `current` (§4). VERIFY the manifest before the flip, so a partial copy is caught
   while the old tree is still live.
4. apply hook wiring (`hooks/ctx-hooks.py` path in `.claude/settings.local.json`) and the
   settings files — these must name the DEPLOYED path, not a checkout path.
4a. **install the operator's config into the PERSISTED home** (§4a) and verify the reader
   reports which file it used; a value still being read from a legacy repo root is a rollout
   that did not finish, and must say so.
5. **re-apply after container recreate** — the venv AND `/opt/mdt/controller` revert; this
   is a known trap, so the procedure must include it rather than rely on memory.
6. verify with `agctl --help`, one real verb, and `agctl state list` against the live cockpit;
   then verify the CLI resolves its script root to `current` and NOT to a checkout.

**Rollback is the flip:** point `current` back at the previous `<version>/`. That is why the
symlink is the only mutable thing in the layout.

## 6. Daemon — not yet, and here is the condition

Every agctl verb today is a **one-shot read** of files on disk. Nothing holds state between
calls. A daemon is justified only when a consumer needs **push** (watch a run dir, notice a
lane settling, emit a state change). The controller polls, and polling is adequate.

**Write this down as the trigger so a future session does not build one on vibes:** build a
daemon when a consumer must react to an event faster than a poll interval it cannot tolerate.

## 7. What "consumed live" means during the transition

The operator wants the repo to stop being consumed live. It cannot happen in one step
because `remote-gate.sh` is what every lane verdict comes from. So:

- **During the transition both work.** The scripts keep running; the CLI is added beside them.
- **A wave is retired only after** its verbs are lane-verified through the CLI AND one real
  controller has used them for a session.
- **The end state** is: cockpit runs installed tools; the repo is where the tools are built
  and gated. Record which is which when that point arrives, not before.

## 8. Open questions for the operator

1. Shape A (agctl grows the verbs) or B (a sibling `ctl` wheel)? Recommendation: A.
2. **The deployed scripts tree's path and versioning** (§4): is `/opt/mdt/controller/<version>`
   with a `current` symlink the right shape, and is the version string the wheel's version or
   its own? Recommendation: one shared version; the symlink is the rollback.
3. Does the cockpit keep a checkout at all in the end, or is it purely deployed? **Settled in
   direction by the operator's "deploy the scripts as well", but the END state — no checkout
   whatsoever, or a checkout kept only for building/gating — is still open.**
4. ~~Config home~~ — **DECIDED (§4a):** defaults deploy beside the wheel; values live in
   `~/.config/agctl/`; `.env.controller.local` is transitional and converges into agctl's TOML.
