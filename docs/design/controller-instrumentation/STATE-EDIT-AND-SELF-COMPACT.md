# STATE editing, rotation and self-compaction — the mechanism (design, 2026-12-23)

Status: **PARTS 1-2 AND THE WARMING HALF OF 3 BUILT** (2026-12-23/24). Build order agreed with the
operator 2026-12-23:

| # | piece | state |
|---|---|---|
| 1 | `ctl state edit` — the op surface (unblocks the migration's repointing gap) | **SHIPPED** `f88ec52c5`, `0f95b16f5` |
| 2 | `ctl state rotate` — fresh STATE + archive + backup | **SHIPPED** `08a8fc8ec` |
| 3a | `ctl hop-off` — STOP warming a session whose context is cheap | **SHIPPED** `d0761ff4e` (CTL-179) |
| 3b | self-compact **on idle** — fold via edit/rotate, record the receipt, then stop warming | **OPEN** — 3a is its last mechanical piece |
| 4 | self-compact **with pane** — the pane handshake, `/compact`, resume prompt | **OPEN** |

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
| replace section | `--replace <selector> --content-file <path>` | substitute a whole section body with the file's text |
| **update a line** | `--subsection <selector> --match <text> --content-file <path>` | replace the LINES matching `--match` inside that section (the repointing case) |
| append | `--append <content-file> --after <selector>` (or `--after eof`) | insert a new section after a named one |
| insert | `--insert-before <selector> --content-file <path>` | insert before a named section |
| pointer | `--pointer <selector> <text>` | the existing prune behaviour: empty the section, leave one pointer line |

Selectors are exactly prune's: `heading-ts:UTC`, `superseded-by:VALUE`, `marker-prefix:TEXT`,
`exact-file:PATH`. An `--append`'s new section is identified by its own first heading, so a
later op can target it in the same plan.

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
ctl state rotate --state-dir <dir> --role <role> --sections <file> --plan | --apply <id>
```

Effect: keep the named sections verbatim in a fresh STATE (in a chosen order), move everything
else to `STATE-archive.md` under a dated header, write a timestamped backup of the prior STATE,
and emit the rotation pointer line that `prune` already understands. It is the file half of
`ctl compact` with **no pane, no `/compact`, no prompt** — which is what makes it usable from a
migration agent, a hook, or a controller in its own turn.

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

### With a pane — build last, it is the heaviest

```
ctl compact --self --pane "$TMUX_PANE" --role <role> ...
```

Sequence, each step gated on the previous succeeding:

1. `ctl state rotate` (atomic across STATE/archive/backup) — if this fails, STOP, nothing typed.
2. Preflight the pane (idle, a Claude Code pane, clear input line — the existing `preflight`).
3. Type `/compact` at the pane, wait/monitor for completion (the existing helper + its receipt).
4. On confirmation, write a MINIMAL resume prompt pointing at the state files + the bounded
   `nyxloom-harness extract` of the last few KB of prose, and hand it to the
   `controller-handover` / resume skill rather than inlining it.

**No pane ⇒ refuse, and SAY SO.** With no `TMUX_PANE` (or a non-tmux harness) the tool must exit
with a clear message — "persistence compaction is complete; the harness-side `/compact` needs a
tmux pane and this session has none; the successor path is `resume-read.sh <role>` + extract" —
rather than doing half and reporting success. A hook can TELL the session this is unavailable; it
cannot type for it. That is a documented limit of the tool set, and the tool's job is to make it
audible, not silent.

## What this closes

| gap | closed by |
|---|---|
| REPOINTING — no verb rewrites STATE in place | `ctl state edit --subsection` |
| "not every compaction yields a fresh STATE" | `rotate` is separate from `edit`; edit never rotates |
| no self-compaction without a pane | `rotate` needs no pane; `--self` refuses audibly when it does |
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

- **Self-compact WITH a pane (item 4).** The heavy path: `ctl state rotate` → preflight → `/compact`
  → minimal resume prompt, refusing AUDIBLY when `TMUX_PANE` is unset. The refusal wording is
  designed above and the pieces all exist; what is missing is the verb that gates them in order.
- **Who calls `ctl hop-off` automatically.** Today a controller calls it at the end of a unit of
  work. A hook could REMIND (it cannot decide what to fold), but nothing yet reminds.

## Non-goals

- Not a replacement for `ctl compact`'s pane-driven harness compaction.
- Not a diff/patch engine — no line-level hunk application outside a named section.
- No automatic selection of victims: the verb never decides what to remove. That is the operator's
  rule and the reason `prune` is forbidden as a default.
