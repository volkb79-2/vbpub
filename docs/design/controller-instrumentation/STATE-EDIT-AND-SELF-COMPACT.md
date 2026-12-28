# STATE editing, rotation and self-compaction — the mechanism (design, 2026-12-23)

Status: **PARTS 1-2, THE WARMING HALF OF 3 AND ITEM 4 BUILT** (2026-12-23/24). Build order agreed
with the operator 2026-12-23:

| # | piece | state |
|---|---|---|
| 1 | `ctl state edit` — the op surface (unblocks the migration's repointing gap) | **SHIPPED** `f88ec52c5`, `0f95b16f5` |
| 2 | `ctl state rotate` — fresh STATE + archive + backup | **SHIPPED** `08a8fc8ec` |
| 3a | `ctl hop-off` — STOP warming a session whose context is cheap | **SHIPPED** `d0761ff4e` (CTL-179) |
| 3b | self-compact **on idle** — fold via edit/rotate, record the receipt, then stop warming | **OPEN** — 3a is its last mechanical piece |
| 4 | self-compact **with pane** — the pane handshake, `/compact`, resume prompt | **SHIPPED** `ctl compact --self` (CTL-181). The pane-less refusal is its own exit 3, AFTER the fold, naming what landed |

Both SHIPPED verbs were proven in PRODUCTION before this doc was updated: the `core`, `edge` and
`platform` controllers repointed their own STATE with `ctl state edit --role`, and their corrections
(edge STATE:3's whole role line, platform's dead `main` socket, core's false "only main merges") are
now the live text with the old text in each role's `STATE-archive.md`.

Why item 1 first: the other three *call* it, and it is the one that closes the measured
REPOINTING gap (no verb can rewrite STATE in place, so stale authority lines could only be
fixed by a role's next full compaction).

## The problem this replaces

Two verbs touch STATE today and both are wrong for high-level controller work:

- **`ctl state prune`** removes caller-selected WHOLE sections. Since CTL-133 it archives what it
  removes, but it can only *delete* or *delete-and-leave-a-one-line-pointer*. It cannot update a
  sentence inside a section, insert a section, or append a decision. Its own docstring is honest
  about this ("this verb never chooses sections"), and the operator's rule is stronger than that:
  prune is **forbidden** as a default action, because a mechanical rule over high-level
  information is how a controller destroys the thing it was supposed to curate.
- **`ctl compact`** writes a WHOLE new STATE and needs a live Claude pane. That is a *rotation*,
  not an edit, and it is unavailable to anything without a pane (a migration agent, a hook, a
  sub-controller in a worktree).

The gap in one sentence: **a controller could only delete sections or replace the entire file,
never change a fact.**

## The one mechanism

`ctl state edit` takes a LIST of typed operations, resolves every one against the real bytes,
and applies them as a single atomic multi-file write.

```
ctl state edit --state-dir <dir> --role <role> --plan           # free: hash + per-op status
ctl state edit ... --apply <plan-id>                            # the only writing form
```

### Operations (all section-granular; each resolved, each refused if ambiguous)

| op | spelling | effect |
|---|---|---|
| remove | `--remove <selector>` | delete a whole section, append its text to `STATE-archive.md` |
| replace section | `--replace <selector> <FILE>` | substitute a whole section body with the file's text |
| **update a line** | `--update <selector> <MATCH> <FILE>` | replace the LINES matching `<MATCH>` inside that section (the repointing case); ONE op per section per plan |
| **update the preamble** | `--update-preamble <MATCH> <FILE>` | the same, for the text ABOVE the first `## ` -- no section selector can reach it |
| append | `--append <content-file> --after <selector>` (or `--after eof`) | insert a new section after a named one |
| insert | `--append <after|eof> <FILE>` / `--insert-before <selector> <FILE>` | insert a named section |
| pointer | `--pointer <selector> <text>` | the existing prune behaviour: empty the section, leave one pointer line |

Selectors are exactly prune's: `heading-ts:UTC`, `superseded-by:VALUE`, `marker-prefix:TEXT`,
`exact-file:PATH`. **A later op CANNOT target a section this plan creates**: every selector is
resolved against the file's CURRENT bytes, before any insert exists (measured -- the claim above was
false when this doc was first written, and a reviewer found it).

**Content comes by FILE, not argv** — deliberately. A controller writing a section to a file is
bytes it was going to write anyway; re-emitting them on a command line doubles the output. The
receipt prints only the delta summary, never the resulting text:

```
before: 12243 B, 9 sections    after: 13110 B, 10 sections
+ insert  "## 2026-12-23T21:15Z — repointed to the live role dir"   +912 B
~ update  "## 2026-12-23T20:40Z — authority" (1 of 3 lines)          -48 B +93 B
- remove  "## 2026-12-14T09:12Z — CTL-170 superseded"               -1876 B  (archived)
archive: STATE-archive.md — 41,209 B (1 section appended)
plan: sha256:…
```

### A disagreement is a DEFECT, not a winner — inherited from prune

Every refusal prune makes stays, because the mechanism is the same:

- a section matching more than once is **ambiguous** and refused (never "the first one");
- overlapping selectors are refused;
- the newest section and any section holding the only live copy of a binding decision need an
  explicit `--pointer` (a removal that would lose a decision must say where it went);
- the rotation pointer line is never removable without an explicit replacement;
- removed text is appended to `STATE-archive.md` in the SAME apply, **archive written first**, so
  a failure can never leave text deleted-and-unarchived (CTL-133).

### Staleness: verified on disk, cheap in practice (the operator's exclusivity point, reconciled)

**The target topology is ONE controller per role, each owning its project paths exclusively, with
its state files per role.** That is the design norm, and under it the controller IS the exclusive
writer — so the plan does NOT need to ship a diff back for approval. It ships a **hash and a
per-op status**, and `--apply <plan-id>` re-reads and refuses if anything moved since `--plan`.

The hash is cheap insurance, not a substitute for that norm. It catches the cases that are not the
norm but do occur:

- a `--plan` at 10:00 and an `--apply` at 10:05 with the controller's OWN tool writing between them
  (a dispatched agent calling `ctl handoff`, or a compaction it authorised);
- a peer session that shares a checkout and touches the same role's state before the norm is
  enforced (the current estate is mid-migration and this DOES happen — `rollback` runs beside a
  peer session today);
- a peer push landing a TRACKED doc the edit was reasoning about, which changes what "correct"
  means even though no state file moved.

It does NOT require the controller to reproduce the file in its output — the whole point. The
refusal exists so a stale plan FAILS LOUDLY rather than silently writing a fact resolved against
bytes that have since changed.

## Rotation (`ctl state rotate`)

Not every compaction should yield a fresh STATE (the operator's correction). Rotation is the
*rare, heavy* case and is a SEPARATE verb:

```
ctl state rotate --state-dir <dir> --role <role> --keep <selector> [--first <selector>] --plan | --apply <id>
```

Effect: keep the named sections verbatim in a fresh STATE (in a chosen order), move everything
else to `STATE-archive.md` under a dated header, write a timestamped backup of the prior STATE,
and emit the rotation pointer line that `prune` already understands. It is the file half of
`ctl compact` with **no pane, no `/compact`, no prompt** — which is what makes it usable from a
migration agent, a hook, or a controller in its own turn. Previous rotation-pointer lines (both this
verb's wording and `ctl compact`'s, which sit above the first `## ` section) are REPLACEABLE, not
preamble: they are stripped before the preamble is carried, so the new pointer is the only one in the
live file and a file damaged by earlier stacking recovers in one rotation (Step 7F).

`ctl compact` keeps its current meaning (the pane-driven harness compaction) and gains a
`--self` path that runs `rotate` first and then, ONLY if a pane exists, does the handshake.

## Self-compaction, the two forms

### On idle — build this third, it needs no pane

Trigger: the controller has finished a unit of work and is going idle. Sequence:

1. `ctl state edit` / `ctl state rotate` to fold the state (the controller decides what moves,
   what is superseded, what is archived — never a mechanical rule).
2. Write the receipt into STATE so a successor sees what happened and when.

**The session survives going idle** — it is a live window and a file on disk, and the operator
types into it at whatever context it holds. What expires is the **1 h prompt cache**, so the next
turn pays one cold cache-miss read of whatever context the session is carrying.

**Keepalive and idle-compaction are NOT alternatives — they are a SEQUENCE, and that ordering is
the mechanism** (operator correction 2026-12-23; an earlier draft of this doc wrongly called them
mutually exclusive). The mechanical part cannot know whether a session is *finished* or only
*stopped* — the operator may well want to continue it later. So:

1. Keep the cache warm for a bounded window (e.g. ~5 keepalive ticks), which is cheap relative to a
   cold re-read and preserves the option to continue at full context.
2. When the window expires with no work, idle-compact — but ONLY if context is large enough to be
   worth it (e.g. > 100k). A 40k session has nothing to gain; the fold+rotate would be churn.
3. After compacting, STOP arming keepalives: the context is now small, so a lapsed cache costs
   little, and further keepalive requests would regrow what was just trimmed.

The distinction that matters: the keepalive keeps a LARGE context usable; compaction makes it
CHEAP. Do the cheap one only once the expensive one has been given up on.

**Step 3 is BUILT: `ctl hop-off` (CTL-179).** It writes the anchor-scoped abort marker that
`ctl-keepalive.sh` already honours, so the watcher skips this session until the session's next
assistant record moves the anchor — i.e. warming resumes by itself on the operator's next turn, and
`--stop` resumes it immediately. The lifetime is deliberate: the tool cannot know whether a session
is finished or only stopped, so it stops ONE idle stretch rather than the warming.

Two facts a caller should know, both measured on the watcher's own source:

- **The marker holds EPOCH SECONDS.** The watcher's `analyze` converts the record's ISO timestamp;
  a marker holding the ISO text is *silently inert* — the receipt would say warming stopped while it
  continued (CTL-180a, a defect in this tool's own first version).
- **Coverage is the session's NAME, not its id.** `2bd3b531-…` is the id of the session named
  `vbpub-main-controller`, and the watcher compares the NAME against `KEEPALIVE_NAMES` while the
  marker is keyed by the id. So `ctl hop-off` asks the live session record (CTL-180b).

What is LEFT of item 3 is only the decision half: the controller choosing what to fold and calling
`ctl state edit`/`rotate` before `ctl hop-off`. That is deliberately not automated — the operator's
rule is that no mechanical pass chooses what high-level state survives.

Its **size trigger** already exists in the watcher: past `KEEPALIVE_CTX_MAX` it refuses to ping and
logs `context <n> >= <max>: compact instead`. Measured on the live estate: the `rollback` session's
last pressure reading was `at: 100842`, right at the operator's ~100k line.

### With a pane — BUILT (`ctl compact --self`)

```
ctl compact --self --keep <selector> [--first <selector>] --pane "$TMUX_PANE" ... (the rest unchanged)
```

One verb, one failure vocabulary. Sequence, each step gated on the previous succeeding:

0. **VALIDATE** — parse and check the payload (all required sections, content checks, optional
   `=== DECISIONS ===` ids, helper existence) BEFORE any write. A bad payload refuses here and
   leaves the tree byte-identical (2026-12-25).
1. **FOLD** — `ctl state rotate` (atomic: backup → archive → STATE), through the verb's own
   PLAN/APPLY pair, keeping only `--keep` and archiving the rest. `--pane` is read from
   `TMUX_PANE` when the caller does not name one. **This runs after validation and needs no pane**
   — it is the half a pane-less session can still have, and that session is exactly the one whose
   successor has no pane to lean on. `--no-resume` skips steps 2–3 below.
2. **The pane gate** — no pane ⇒ **exit 3**, AFTER the fold, with a message that names what LANDED
   and what was NOT written. It is deliberately not `preflight`'s shape check ("`''` is not a tmux
   pane id" is true and useless) and not argparse's "the following arguments are required"; the
   pane is now a verb-established precondition, so the refusal is the product.
3. Preflight (idle, a Claude Code pane, clear input line), persist the block/section/guidance/prompt,
   launch the detached helper, which types `/compact` and then the resume prompt.

**Where the fold sits (corrected 2026-12-25: VALIDATE BEFORE FOLD).** The payload is parsed and
validated (`--spec` sections, the required bodies, the content checks, any optional `=== DECISIONS ===`
ids, and the helper's existence unless `--no-resume`) BEFORE the fold writes a byte. A BAD PAYLOAD
WITH `--self` therefore **refuses (exit 2) first and leaves STATE/HANDOFF byte-identical** — no
backup, no archive, no rotation, no claim, no `Popen`. (It previously folded first and then refused;
that was lossless but not one transaction.) On the no-pane path **no handover block-number is spent,
no resume prompt is written, and the helper is never launched** — a refusal that spends a block
number makes the caller's retry fail. **`--no-resume`** runs the same fold (with `--self`),
validation and writes — HANDOFF block, STATE section, guidance/prompt files, optional DECISIONS
archive, receipt — but launches NO helper and types NOTHING, needs no `--pane` (pane gate and
preflight skipped), and the receipt carries `launch: null`, `helper: null`, `no_resume: true`.
`=== DECISIONS ===` (optional, one id per line) archives retired decision entries through
`ctl-decisions.py`'s own plan/apply, all-or-nothing under the same claim.

**`--archive` is threaded through the fold** (`ctl state rotate --archive`, added for this). Without
it the rotation would use its sibling default `STATE-archive.md` while the append used the caller's
`--archive` target, so one run would split its history across two files and the pointer line in the
live file would name the archive holding only half of it. That is the disagreement class this whole
design exists to remove, and it had exactly one seam left.

## What this closes

| gap | closed by |
|---|---|
| REPOINTING — no verb rewrites STATE in place | `ctl state edit --update` / `--update-preamble` |
| "not every compaction yields a fresh STATE" | `rotate` is separate from `edit`; edit never rotates |
| no self-compaction without a pane | `rotate` needs no pane; `--self` folds first, then refuses audibly (exit 3) naming what landed |
| compaction only from a live pane, mid-turn impossible | `--self` with a pane, plus the on-idle form for between turns |
| a mechanical rule over high-level info | the controller supplies every op; the verb never chooses |

## Answered by building (all three were answered "recommended", and shipped)

1. **Selector for an in-section line.** `--update`/`--update-preamble` require EXACTLY ONE matching
   line and REFUSE on 0 or >1 — the same ambiguity rule as sections. Following one agent's finding,
   the help now also says a section takes ONE edit per plan, so two stale lines in one section need
   two applies.
2. **`rotate`'s ordering.** Source order by default, `--first <selector>` to hoist. A defensive
   `sorted()` in that path silently destroyed the hoist once (measured); the comment forbidding it
   is now part of the code, not just the commit.
3. **On-idle trigger.** Explicit verbs, not a hook that decides. `ctl hop-off` is the mechanical act;
   WHICH content to fold stays the controller's call.

## Still open

- **Self-compact ON IDLE (item 3b).** Its mechanical pieces are all shipped (`ctl state edit`,
  `rotate`, `hop-off`) and `--self` covers the pane path; what is deliberately NOT automated is the
  DECISION — which content to fold. A hook can REMIND a controller to fold and then hop off (it
  cannot decide what leaves).
- **Who calls `ctl hop-off` automatically — ANSWERED as far as it may be (CTL-185).** Nothing CALLS
  it, and that is the correct end state: whether a session is finished or merely parked is the
  controller's call, so the hook REMINDS and runs no verb. The reminder rides the SessionStart text
  a resumed controller always reads, and fires on the ONE event that makes a context cheap — a
  `source: "compact"` start. Its coverage answer is ASKED of the verb (`ctl hop-off --dry-run`,
  which writes nothing), never restated, so the hook cannot drift from the watcher's NAME rule.
  Two arms matter and both are witnessed: a refusal is SILENCE (an unwarmed session has nothing to
  stop, and 6 of 6 live panes are unwarmed), and a marker already at the anchor says "warming is
  already off" rather than proposing work already done. Four mutants, each dying on its own arm.

## Non-goals

- Not a replacement for `ctl compact`'s pane-driven harness compaction.
- Not a diff/patch engine — no line-level hunk application outside a named section.
- No automatic selection of victims: the verb never decides what to remove. That is the operator's
  rule and the reason `prune` is forbidden as a default.

## CTL-182 — what a FRESH REVIEW found in the shipped verbs (all FIXED 2026-12-24)

The review was run exactly as the operator asked: a fresh session, the operator's own words as the
intent to check against, read-only. It found **eight defects, one CRITICAL**, and the critical one
had been shipped and proven "in production" by three controllers.

1. **CRITICAL — `ctl state rotate` silently deleted the PREAMBLE (CTL-182 F1).** `section_spans`
   starts at the first `## `, so the title and the `Updated:` / `Role:` / `Plan:` authority
   paragraph are in neither the kept set nor the dropped set. The verb wrote `pointer + kept` as the
   live file and `archive + header + dropped` as the archive — so on every real role STATE the
   highest-value bytes went to NEITHER, surviving only in the timestamped backup, while the live
   pointer line claimed the exact text was archived. Measured on edge's real 582 B preamble. `--self`
   folds through this verb, so it inherited it. **Fix:** the preamble now SURVIVES verbatim by
   default; `--drop-preamble` ARCHIVES it. There is no third option.
2. **MAJOR — the append half voided the fold's promise (F2).** `append_state_section` re-ran its own
   cap rotation with no knowledge of `--keep`, and because it removes a PREFIX of older sections
   while `--first` hoists the forward section to the FRONT, it archived the very section `--first`
   protects. **Fix:** `--self` passes `rotate=False`; the fold already rotated, so the append reports
   size (advisory) and does not rotate again.
3. **MAJOR — the retry the refusal recommends was impossible (F3).** The no-pane message says "a
   later run WITH a pane can finish the persistence half"; the identical retry was refused AT THE
   FOLD ("every section is in --keep"). **Fix:** a fold whose keep-set already is the whole file is a
   recorded `no_op` (a PLAN FACT, not an exception), which `--self` honours; the standalone verb
   still refuses an `--apply` that would do nothing.
4. **MAJOR — post-fold refusals claimed "nothing was written" (F4).** True before the fold, FALSE
   after it. **Fix:** the helper-missing refusal is built from the `fold` object, like
   `no_pane_message` already was.
5. **MODERATE — the backup filename collided within one minute (F5).** `now_utc()` is minute
   resolution and `write_atomic` replaces, so two rotations in one minute destroyed the first's
   recovery copy — the same clock-dependence CTL-178 removed from the plan id, still present in the
   FILENAME. **Fix:** the name gains a counter until it is free.
6. **MODERATE — `--update-preamble` twice in one plan (F6)** is refused as overlapping, and the
   help did not say so. Documented here; still one preamble op per plan.
7. **NIT — `hop-off --stop --dry-run` reported `"removed": true`** while the marker stayed on disk.
   **FIXED (`f3e83e6a3`+1, CTL-183):** `removed` now names an act the call PERFORMED; `would_remove`
   carries the intention, so a dry run says what a real run would do without claiming it happened.
   Witnessed in both arms (a dry run over a present marker reports `removed: false` + `would_remove:
   true` and leaves the file; one over an unmarked session reports both `false`), plus an end-to-end
   step against the watcher's own seams. Each arm has its own mutant, and each dies on its own arm —
   a field that is always `true` is not a report.
8. **NIT — two `--first` selectors yield `[2nd, 1st]`** (each hoist climbs above the previous).

**The lesson this round adds to the estate's own record:** a witness whose FIXTURE does not have the
defect's shape is green on the bug. F2's first two fixtures were `rotated: 0` — the append's rotation
never fired — so the mutant SURVIVED and the witness certified the defect. The shape required is
(narrow): the forward section must be the OLDEST kept one, BIG, with a BIG newest section, or no prefix
brings the file under the cap. Mutation-proving the witness is what surfaced it, not reading it.
