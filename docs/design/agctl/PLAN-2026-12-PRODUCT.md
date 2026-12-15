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

## 4. What the wheel must carry — the open packaging question

A wheel that shells out to `$REPO/scripts/controller/foo.sh` is not a product; it is a
rooted wrapper. Three options, and this is the decision this plan does NOT take alone:

1. **Ship the scripts as package data** (`agctl/scripts/…`) so the wheel is self-contained.
   Then "the repo is sources, the wheel is the product" becomes literally true.
   Risk: the scripts assume a checkout (`.env.controller`, `lib.sh` layering, tests that read
   the repo). Verify each script's path assumptions before committing to it.
2. **Require an installed script root** (a documented `AGCTL_SCRIPT_ROOT`, defaulting to a
   checkout). Honest, zero churn, but the wheel is not usable without a checkout — which
   defeats the operator's "repo not consumed live" goal.
3. **Split**: ship the LIBRARY verbs (state, context, sessions, lane reads) self-contained,
   and keep launches dependent on a checkout. Incremental and safe, but two deployment modes.

**Recommendation:** (3) now, towards (1). Prove (1) script by script as each wave lands; do
not promise it in one move.

## 5. Deployment — the unit is the bundle, not the wheel

Agreed with the operator: the wheel alone does not help. The deployment unit is
**wheel + scripts + hook wiring + settings**, documented as one procedure:

1. build the wheel from a gated head (`python3 -m build --wheel`).
2. install into `/opt/mdt/venv` from a **local wheel file** (the measured estate mechanism;
   there is no index), recording the sha256 like `cmru/dist/latest.json`.
3. apply hook wiring (`hooks/ctx-hooks.py` path in `.claude/settings.local.json`) and the
   settings files.
4. **re-apply after container recreate** — the venv reverts; this is a known trap, so the
   procedure must include it rather than rely on memory.
5. verify with an `agctl --help` and one real verb, then a `agctl state list` against the
   live cockpit.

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
2. Packaging (§4): library-first (3) towards self-contained (1)? Recommendation: yes.
3. Does the cockpit keep a checkout at all in the end, or is it purely installed? This decides
   whether §4 option 1 is mandatory or optional.
