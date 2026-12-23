---
name: controller-onboarding
description: A controller SESSION has just started (a fresh harness window, or a resumed one) and needs to know which role it is and what to do first. Derive the role from the estate in ONE call and act on it: resume from an existing role's state files, or create a genuinely new role's directory and state, or ASK the operator when the role cannot be derived. Use at the start of any controller session, when the operator says "start"/"continue" a project controller, or when a session is unsure what role it is. This is ONBOARDING for the normal layout; it does NOT migrate legacy state (a migration is a separate, deliberate step done by agents before onboarding).
---

# Controller onboarding / init

You start by WORKING OUT what this session is, then you say it back in one line, then you act. An
operator should be able to open a harness, start typing, and have everything else derived for them:
they should never need to know a script name, a state path, or which directory their role keeps.

## 1. Derive the role — ONE call, never a guess

```
scripts/controller/ctl session
```

It answers, from the estate, one of three things:

- **`role: <name> (from <carrier>)`** — the role is known. It also prints the exact file geometry
  the READER will use: which directory owns this role's `STATE.md` / `HANDOFF.md` / `DECISIONS.md`
  (a registered session directory wins over the role directory when it has a `STATE.md`), where the
  `plan.yaml` is (always the role directory), whether a `PRIME.md` exists, and which role record
  this session id carries.
- **`UNCONFIGURED: no role carrier`** — nothing on disk says which role this is, and it lists the
  candidate roles. **Now you ASK the operator**, in one short question: which role is this session,
  or is it a new project? Do NOT pick one from the list. Every defect this tooling has shipped in
  the "which role am I" area came from a guess that sent a session to another role's files.
- **A candidate list alone is never an answer.** An unknown session name is not a role.

Carriers, strongest first (the verb already applies this order): an explicit `--role`, `CTX_ROLE`,
a managed pane's `PI_CTL_NAME`, the session's own name when you know it (`--session-name
vbpub-<role>`), then the role RECORDED for this session id at
`.controller-state/sessions/<id>/role`. A launcher's statement always beats a stale record.

## 2. Decide which of the two situations you are in, and act

**EXISTING role** (its `STATE.md` is present, on whichever base the verb named): you are a
successor. Do not restate the role's history from your own memory and do not carry old prose
forward. Read the state that is already there:

```
scripts/controller/resume-read.sh <role>
```

ONE call, and it prints every slice you need (STATE, plan, DECISIONS, the newest handover block,
the PRIME, the estate headings). Then check reality before believing any prose: `git -C
/workspaces/vbpub log --oneline -8 origin/main`, `git worktree list`, the project's own gate or lane
state. Only then decide the next unit of work.

**NEW role** (no `STATE.md`, and the operator has confirmed it is a new project): create it in ONE
call, stating only what you know:

```
ctl session --role <name> --session "$CLAUDE_CODE_SESSION_ID" --apply --owns '<path>' [--owns '<path>' ...]
```

`--apply` creates the STATE from the shipped skeleton, renders the role's `PRIME.md` from the
GENERIC template (never an inherited prime), and records the role for this session id so every
later compaction resolves here. It is idempotent: an existing STATE is kept, an existing prime is
kept, and an existing record that already matches is left alone. A record that names a DIFFERENT
role is refused — that means this session id already belongs to another role, and moving a live
controller's persistence is not something a tool does silently.

Then fill in the new `STATE.md`: what this role is for, what it owns and what it does not, and the
first coherent result plus the evidence that will show it is done. A primer with no stated scope is
generic on purpose, not complete.

## 2b. Recover what the state files compressed away — the last session's own prose

`STATE.md` and the handover block are the AUTHORITY, but they are lossy on purpose: they compress a
whole session into a few kilobyte. What they drop is exactly what a successor flounders on — what
was mid-flight when the session stopped, why a decision was made, and what was tried and abandoned.
`nyxloom-harness extract` recovers a few KB of that prose. Read it AFTER the state files, as a
supplement: **the state files win wherever they disagree**, because they were written deliberately
and the prose was not.

Find the last session's transcript, then extract a bounded slice:

| harness | transcript | format |
|---|---|---|
| Claude Code | `~/.claude/projects/<project-slug>/<session-id>.jsonl` | `--format claude-code` |
| pi | id in `$HOME/controller/pi-ctl/sessions/<role>.session`, file `~/.pi/agent/sessions/*_<id>.jsonl` | `--format pi` |
| Codex | `~/.codex/sessions/**/rollout-*-<thread-id>.jsonl` | `--format codex` |

```
nyxloom-harness extract --format claude-code --prose-only --max-words 600 --max-checkpoints 4 \
  ~/.claude/projects/<project-slug>/<session-id>.jsonl
```

Measured 2026-12-23 on the live binary: that form yields **~4–8 KB** for all three formats and is
the only bounded one. Do NOT reach for the unbounded variants — `--successor-brief` emitted **1.8 MB**
and `--preset readback` **87 KB** on the same transcripts. `--budget-tokens` belongs to
`--preset readback` and will be refused with any other form.

Two limits worth knowing before you blame the transcript: `--successor-brief` and
`--preset readback` **refuse codex** ("does not support 'codex' yet"), while the plain prose form
above reads codex fine — so a codex session is recoverable, just not by the presets.

**Fold what still matters into ONE handover block** with `ctl handoff --block-file` — never paste
the extract wholesale, and never let it overwrite a state file. Its job is to tell you why the
persisted state reads as it does, not to become new state.

## 3. Say what you concluded, then proceed

Open with two lines — the role, and whether you resumed or created it — then start work. That
statement is what lets the operator correct you immediately, and it is cheap. Never open by
restating a plan you inferred; a prime and a STATE that disagree are usually a stale prime, and the
estate's own files are the authority.

## Rules that bind regardless of role

- **No controller is above you.** If a `main` role exists it is a peer with different tasks, not a
  superior: message it as a peer, never as a report.
- **The reader decides where the files are, and `ctl session` prints that decision.** Do not invent
  a path: if you are about to write `STATE.md`, `HANDOFF.md`, `DECISIONS.md` or `plan.yaml`, write
  where the verb said, because that is where `resume-read.sh` and `ctl compact` will read and write.
- **Never hand-edit persistence files.** `ctl compact` writes handover + state + prompt in one call;
  `ctl handoff --block-file` prepends one block; `ctl decisions archive <ID>` rotates one entry.
  A hand rewrite (`>{ }`, `tail -n +2`) has already chopped blocks and half-written handovers.
- **Caps are advisory.** Move content out with a verb, never shave bytes by hand.
- **"Pushed" is never a status word.** Quote `git ls-remote origin refs/heads/main` and `git
  merge-base --is-ancestor <sha> origin/main`.
- **Never `git stash`** in the shared checkout. Keep the tree clean and stage only your own files.

## This skill is onboarding only — not migration

If the estate still has legacy layout (state at the state root, a `PROGRAM-*/PRIME-<role>.md` a role
is still reading, a session directory whose bytes are older than the role directory's), that is a
MIGRATION, and it is done deliberately by separate agents BEFORE a successor is onboarded — not
improvised inside a fresh session. If you find yourself facing legacy state you cannot reconcile,
stop and report it to the operator rather than rewriting it: a half-migration is worse than a
clearly-stated gap.
