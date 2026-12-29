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

Carriers, strongest first (the verb already applies this order): an explicit `--topic`,
`CTX_TOPIC`, a managed pane's `PI_CTL_NAME`, the session's own name when you know it
(`--session-name vbpub-<topic>`), then the topic RECORDED for this session id at
`.controller-state/sessions/<id>/topic`. A launcher's statement
always beats a stale record.

## 2. Decide which of the two situations you are in, and act

**EXISTING role** (its `STATE.md` is present, on whichever base the verb named): you are a
successor. Do not restate the role's history from your own memory and do not carry old prose
forward. Read the state that is already there:

```
scripts/controller/resume-read.sh <topic>
```

ONE call, and it prints every slice you need (STATE, plan, DECISIONS, the newest handover block,
the PRIME). Then check reality before believing any prose: `git -C
/workspaces/vbpub log --oneline -8 origin/main`, `git worktree list`, the project's own gate or lane
state. Only then decide the next unit of work.

**THEN the LAST SESSION'S PROSE, in a SECOND call — this is the "extract" step, and it exists so you
do not re-derive what the previous session already concluded:**

```
scripts/controller/ctl resume-prose <topic>
```

It serves roughly 3 KB of the previous session's OWN words — operator turns, the interview
questions and answers, and the summaries the harness wrote at each compaction — and NOTHING else.
It resolves the role's recorded session id itself (`.controller-state/sessions/index.tsv`), picks
claude-code or pi itself, and bounds the size. You never reach for a transcript path, and you never
pass `--preset readback`: `--budget-tokens` does NOT bound that preset (measured: 3,000 asked,
66,001 B served, because interview records render whole). The honest bound is `--prose-only`.

Why this is safe to rely on, measured 2026-12-24 on a real session:
- records are emitted WHOLE at every bound, down to 10 words; every render ends on a complete
  sentence, so nothing you read is cut mid-thought;
- the byte budget is SOFT and searched: it serves the largest whole-record set that fits, and if a
  single record cannot fit it OVER-SHOOTS and says so in its header rather than truncating;
- a role with no recorded id, no transcript, or an empty extract REFUSES and names which — an
  empty block is never passed off as "the last session had nothing to say".
- **EXPECT THE REFUSAL, and do not treat it as a defect in your role or an invitation to guess.**
  Measured 2026-12-24 across all 13 roles: only the roles with an entry in
  `.controller-state/sessions/index.tsv` (`main`, `assay`, `hostobs`, `rollback`, `cmru` and any
  session started after the index landed) can be served. A role whose last session PRE-DATES the
  index has no id, and no transcript named for it either, so no amount of searching recovers one
  (`core`'s own STATE names an id that resolves to no file at all — recording it would have been
  a fabrication). When you get that refusal: **skip the prose leg, say so in your first reply
  ("last-session prose unavailable: <role> has no recorded session id — read STATE only"), and
  continue from the files.** Never invent or adopt an id from prose to make the call succeed;
  CTL-194 records the class and the forward fix (a SessionStart hook that records the id instead
  of a retroactive guess).

What the prose is FOR: it is the material a persisted state file cannot carry — what the operator
SAID in their own words, what a compaction summary recorded that the state files then compressed
away, and the interview answers that shaped a decision. Use it to (1) recover the operator's
intent behind a rule the state records without its reason, (2) notice that the state files and
the transcript disagree — which is the finding this step exists to surface, and (3) resume
mid-thought on a unit the state recorded only as a status.

Read it as SUPPLEMENTARY to the state files, never as their replacement: the state files win on
decisions and current facts, and where the prose and the state disagree, the DISAGREEMENT IS THE
FINDING — report it rather than silently preferring one.

**NEW role** (no `STATE.md`, and the operator has confirmed it is a new project): create it in ONE
call, stating only what you know:

```
ctl session --topic <name> --session "$CLAUDE_CODE_SESSION_ID" --apply --owns '<path>' [--owns '<path>' ...]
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

## 2b. Recover what the state files compressed away — AND RECONCILE IT

`STATE.md` and the handover block are lossy on purpose: they compress a whole session into a few
kilobyte. What they drop is exactly what a successor flounders on — what was mid-flight when the
session stopped, why a decision was made, and what was tried and abandoned. `nyxloom-harness extract`
recovers a few KB of that prose.

**WHY IT IS READ: to DETECT INCONSISTENCIES.** Do not treat the prose as commentary on state you
already trust. Treat it as a SECOND INDEPENDENT ACCOUNT of the same session, and your job is to
compare them. **There is no "the state files win".** Where the two disagree, one of them is WRONG,
and finding out which is the point of reading both:

- prose says X is done and state says X is in flight (or the reverse);
- prose says a decision was made that state never recorded;
- state carries a rule the prose shows was superseded, or a path the prose shows was moved;
- prose names a committed sha, a gate verdict or a lane the state omits entirely.

Such a disagreement is a **controller/persistence defect, not an editorial style** — the state files
are the thing a successor acts on, so a wrong one misdirects it. **Triage it, do not paper over it:**
resolve it from the evidence the prose cites (a commit, a gate verdict, a run receipt), then write
the RESOLVED fact into the state with the verb that owns it, and say which of the two was wrong.
Never "merge" the two accounts by picking the more recent-sounding sentence.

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
and `--preset readback` **87 KB**; re-measured 2026-12-24 on a 29 MB session, a BARE
`--preset readback` emitted **196 KB** (46 KB even with `--budget-tokens 6000`). `--budget-tokens` belongs to
`--preset readback` and will be refused with any other form.

Limit worth knowing before you blame the transcript (measured 2026-12-23, and CORRECTED once after
an independent review): the plain prose form above reads **all three** formats. What refuses codex
is a WIDE set of option flags — `--successor-brief`, `--preset review`, `--preset ledger`,
`--preset readback`, `--tool-calls`, `--agent-comms`, `--strip-cd-prefix`. Only `--preset watch`,
`--stop-state` and `--show-tool-calls` accept codex. (The gate is in `nyxloom/src/nyxloom/cli.py` +
`session_extract/presets.py`, not in agctl.) So a codex session IS recoverable — with the bounded
prose form above, and nothing else.

**Fold what you CONCLUDED into ONE handover block** with `ctl handoff --block-file` — never paste
the extract wholesale, and never let it overwrite a state file. The block carries (1) the
RECONCILIATION: which facts you checked, which of the two accounts was wrong, and what you resolved
it to; and (2) what still matters from the prose. It must not restate the extract.

## 3. Say what you concluded, then proceed

Open with two lines — the role, and whether you resumed or created it — then start work. That
statement is what lets the operator correct you immediately, and it is cheap. Never open by
restating a plan you inferred; a prime and a STATE that disagree are a DEFECT to reconcile (§2b),
not two opinions to arbitrate.

## Rules that bind regardless of role

- **No controller is above you.** If a `main` role exists it is a peer with different tasks, not a
  superior: message it as a peer, never as a report.
- **The reader decides where the files are, and `ctl session` prints that decision.** Do not invent
  a path: if you are about to write `STATE.md`, `HANDOFF.md`, `DECISIONS.md` or `plan.yaml`, write
  where the verb said, because that is where `resume-read.sh` and `ctl compact` will read and write.
- **A disagreement between any two persistence files is a DEFECT, never a "winner".** State vs
  handover, prime vs STATE, plan vs STATE, or state vs the extract — reconcile it from evidence and
  fix the wrong one. Choosing the newer-sounding side is the defect this estate keeps re-shipping.
- **Never hand-edit persistence files.** `ctl compact` writes handover + state + prompt in one call;
  `ctl handoff --block-file` prepends one block; `ctl decisions archive <ID>` rotates one entry;
  `ctl decisions fold <ID> --rule-file PATH` shrinks one fold-candidate entry to your rule plus a
  pointer (exact original text archived). A hand rewrite (`>{ }`, `tail -n +2`) has already chopped
  blocks and half-written handovers.
- **`ctl state prune` is DESTRUCTIVE and must never be run mechanically.** It removes whole sections
  the caller names; since CTL-133 it **appends the removed text to `STATE-archive.md` in the same
  atomic apply** (archive written first), so a deliberate removal stays recoverable — but it still
  never CHOOSES a victim, and it cannot update a line or add a section. Use it ONLY as an explicit
  override after YOU have decided section by section which content to prune, archive, relocate or
  keep — and read the `--plan` receipt before applying it. High-level information is not housekeeping:
  no automatic or bulk "get under the cap" pass is acceptable.
- **Fixing a stale FACT in place: `ctl state edit` (SHIPPED).** A single wrong line — an authority
  naming a dead controller, a path that no longer exists — is corrected with
  `ctl state edit --topic <yours> --plan` then `--apply <id>`. Operations: `--remove <sel>`,
  `--pointer <sel> <text>`, `--replace <sel> <file>`, `--update <sel> <match> <file>`,
  **`--update-preamble <match> <file>`** (the role/authority line lives BEFORE the first `## `,
  where no section selector reaches), `--append <after|eof> <file>`, `--insert-before <sel> <file>`.
  Content comes by FILE and the receipt is a DELTA, so a rewrite costs you no output tokens for the
  text itself. Mechanics that matter in practice:
  - **`--apply` REPLACES `--plan`** (they are mutually exclusive): re-run the same command with
    `--apply <id>` in place of `--plan`.
  - **`--update` is repeatable ACROSS sections, not within one**: a section may carry ONE edit per
    apply (overlap is refused as ambiguous), so two stale lines in one section need two applies.
  - **A plan id does not expire**: it binds the file bytes and your operations, never the clock
    (CTL-178), so `--plan` at 09:00:59 and `--apply` at 09:01:00 agree. It refuses only when the
    file or the archive genuinely moved.
  - Use `--topic` rather than `--state-dir`: it resolves the base through the reader's own rule, so
    you edit the file your successor will read.
- **`ctl state rotate` (SHIPPED) is the OTHER, rare verb**, not a default: it writes a FRESH STATE
  holding only the sections you NAME (`--keep`, `--first` to hoist), archives the rest and writes a
  timestamped backup first. Use it when the file's SHAPE is wrong for the work ahead, not to fix a
  sentence.
- **`ctl compact --self` (SHIPPED) is the gated self-compaction you were hand-assembling.** It adds a
  FOLD as step one — `ctl state rotate` keeping only `--keep` — and only then does the pane handshake
  (preflight → `/compact` → resume prompt) exactly as before. `--pane` is read from `TMUX_PANE`.
  **With no pane it REFUSES (exit 3) AFTER the fold**, and the message is the point: it names what is
  ON DISK (the rotated STATE, the archive, the backup) and what was NOT written (the new block, the
  section, the guidance, the resume prompt), then the successor path that needs no pane
  (`resume-read.sh <topic>` plus `ctl resume-prose <topic>`, the same bounded-prose verb step 2 uses,
  so there is ONE recipe and not a second raw `extract` invocation to keep in sync). **The ONE
  place raw `nyxloom-harness extract` is still the answer** is a role with NO recorded session id
  (CTL-194): the verb cannot resolve it, so if you can NAME a transcript yourself, serve it
  directly — `nyxloom-harness extract <session-id-or-path> --prose-only --max-words 600` — and
  never pass `--preset readback` (its `--budget-tokens` does not bound). If you cannot name one,
  skip the prose leg as step 2 says; do not guess.
  Read that refusal as "the fold half is done", never as "compaction failed". Two facts worth knowing: the payload is validated BEFORE the fold (a BAD payload refuses first and leaves STATE/HANDOFF byte-identical, with no fold at all); and it threads your `--archive` into the rotation, so one run writes ONE history. On that no-pane path no block-number is spent, so your retry is clean. `--no-resume` runs the same fold and writes without launching the helper or typing anything (no pane needed); the `controller-self-compact` skill is the one-call procedure.
- **`ctl hop-off` stops the cache-warmth watcher warming YOUR session**, which is the third step
  after a compaction: warm a bounded window while you may still continue at full context, compact,
  then stop warming — a small context made warming a cost with nothing left to buy. It is
  anchor-scoped, so warming resumes by itself on your session's next turn; `--stop` resumes it
  immediately. Call it after you compact and before you park. Coverage is decided by the session's
  NAME (the watcher's rule), so a session that is not one of its warmed roles gets a refusal that
  names the list rather than a receipt for nothing.
- **Neither verb ever chooses an edit.** No operation ⇒ a refusal; there is no tidy-up mode, no
  automatic under-cap pass, and the decision of what is superseded, what moves and what is remembered
  is YOURS. That is the operator's rule, and the reason `prune` is forbidden as a default.
- **Where your persistence LIVES depends on your role.** A role with a registered session dir
  (`sessions/index.tsv`) keeps STATE/HANDOFF/DECISIONS **there**, and its `<role>/` directory is
  frozen history. Your PRIME's "Persistence contract" table names the right base (CTL-176 fills it
  from the reader's own rule) — believe the table over any instinct that says `<role>/STATE.md`.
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
