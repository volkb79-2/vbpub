# STATE editing, rotation and self-compaction — the mechanism (design, 2026-12-23)

Status: **DESIGN. Nothing built.** Build order agreed with the operator 2026-12-23:

1. `ctl state edit` — the op surface (unblocks the migration's repointing gap)
2. `ctl state rotate` — fresh STATE + archive + backup
3. self-compact **on idle** — the fold/rotate half, no pane, no resume prompt
4. self-compact **with pane** — the pane handshake, `/compact`, resume prompt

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

The controller IS the exclusive writer of its own role's STATE within a turn — so the plan does
NOT need to ship a diff back for approval. It ships a **hash and a per-op status**, and
`--apply <plan-id>` re-reads and refuses if anything moved since `--plan`. That costs one read
and one hash, catches:

- a `--plan` at 10:00 and an `--apply` at 10:05 with a write between them;
- a second writer for the same role (`rollback` is LIVE beside its peer session; a dispatched
  agent writes via `ctl handoff` while its controller edits);
- a peer push that landed a tracked doc the edit was reasoning about.

It does NOT require the controller to reproduce the file in its output — the whole point.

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
3. **Do NOT arm a cache-warmth keepalive.** This is the correction that matters: the keepalive
   exists to keep a LARGE context warm, and its own requests grow context, so arming it after a
   deliberate downsize defeats the downsize. Let the prompt cache lapse; resume cheap.

**The session survives going idle — it is a live window, a file on disk, and the operator types
into it at whatever context it holds.** What expires is the 1 h prompt cache, so the next turn
pays ONE cold cache-miss read. Compacting to ~40k before parking is exactly what makes that one
cold read small instead of enormous. (An earlier draft of this doc said the session "resumes
cold"; that conflated a lapsed cache with a dead session, and the operator was right to query it.)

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

## Open questions for the operator

1. **Selector for an in-section line.** `--match <text>` is a substring match; should it be
   required to match EXACTLY ONE line (refuse on 0 or >1) — the same ambiguity rule as sections?
   Recommended: yes.
2. **`rotate`'s section ordering.** Keep source order, or let the controller name the order? The
   operator's "prepare live state files for the tasks ahead" suggests the controller should be
   able to put the forward-relevant sections first. Recommended: source order by default,
   `--first <selector>` to hoist.
3. **On-idle trigger.** A hook that fires when the controller has been idle N minutes, or an
   explicit `ctl compact --on-idle` the controller calls before parking? Recommended: explicit
   verb first (a hook cannot decide what to fold), with the hook only *reminding*.

## Non-goals

- Not a replacement for `ctl compact`'s pane-driven harness compaction.
- Not a diff/patch engine — no line-level hunk application outside a named section.
- No automatic selection of victims: the verb never decides what to remove. That is the operator's
  rule and the reason `prune` is forbidden as a default.
