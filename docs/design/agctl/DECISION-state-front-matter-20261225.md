# DECISION — STATE/DECISIONS ordering is DECLARED in the file (front-matter), DB rejected for now

**Date:** 2026-12-25 · **Owner:** vbpub-agctl · **Trigger:** operator interview item 8 (CTL-223 design
report by the deepseek+sol design agent; operator ruled on the next day's return).

## Status

Binding (format + reader/writer enforcement). Migration of the live role files is the second half of
the same ruling and is tracked in the harness-audit plan (DEC-018).

## Operator wording (verbatim)

> 8. OK the DB is not accepted for now. proceed with the frontmatter. when all done, migrate all state
> files for all controllers (`nginx-mariadb-cx` is only live other claude, ignore for now - you can
> message it to agree on migration time , have it restart with new instrciutions afterwards).

The question that produced it was the CTL-223 structural one: STATE ordering was INFERRED from heading
dates; a mixed file fools the reader (`scripts/controller/resume-read.sh` `state_body_direction`), and
two writers also assume "newest = last" (`ctl-compact.py` rotation prefix; `ctl-state-edit.py`
`newest_start = sections[-1]`). The design report measured 13 live role STATE files: 5 `tail`
(chronological append), 5 `head` (newest-first), 3 `standing` (standing block + log); `assay/STATE.md`
is `head` with ZERO dated headings (served by "no dated headings" fallback). It also measured a LIVE
data-loss bug: `append_state_section`'s rotation moves the preamble (everything above the first `## `)
into the archive and the real `agctl` file's preamble was destroyed (not in the archive either).

## The decision

### 1. The format: one front-matter block at the top of `STATE.md`

```
# ── STATE front-matter (written by ctl; do not edit) ───────────────
# state-order: ascending          # newest section is the LAST one in the file
# state-seq: 12                   # highest seq assigned so far
# state-layout: log               # log | flat | standing+log
# ────────────────────────────────────────────────────────────────────
```

- `state-order: ascending | descending` — the ONLY two values. `ascending` = newest is the LAST
  section in the file (what `ctl compact` appends); `descending` = newest is the FIRST.
- `state-seq: <int>` — monotonic; the highest seq assigned so far; bumped on each write. Per-section
  marker already exists: ` — seq N` appended to the `## ` heading by `ctl-compact.py`
  `stamp_state_seq`/`highest_state_seq`.
- `state-layout: log | flat | standing+log` — **advisory only**: the reader uses it to NAME the file
  in its WARN, never to decide the slice (the `standing` direction still comes from the standing-block
  detection, which outranks any declaration — CTL-223 F3b precedence).
- `DECISIONS.md` carries the same block with ONE key: `decisions-order: descending` (every live file
  is newest-first; the reader today serves a head slice with no direction logic).
- The block is the tool's: no content verb (`--update-preamble`, `--replace`, `--remove`) may edit a
  front-matter line. It must be the first bytes of the file and fit in the first 2 KB.
- Files that do NOT change: `HANDOFF.md` (already `## RESUME HERE #N` monotonic; writer refuses holes,
  reader takes max N), `plan.yaml` (structured), `PRIME.md`, `STATE-archive.md` (append-only, never
  sliced).

### 2. Who writes / who reads

Writers re-emit the block from the ordering the file declares, on every path that rewrites the file:
`ctl-compact.py` `append_state_section` (re-emit + rotate by declared order + carve the preamble out
of the removed prefix exactly as `ctl-state-rotate.py` already does), `ctl-state-rotate.py`,
`ctl-state-edit.py`, `ctl-state-prune.py`, `ctl-persistence.py` (`move_state_section`), `ctl-new.py`
(skeleton via `agctl/src/agctl/templates/controller-state.md`).

**DECISIONS.md (CTL-233):** the writer is `ctl decisions declare --state-dir DIR [--order
descending|ascending] [--remove-front-matter]`. The block is added at offset 0 by the STATE layout
(`render_decisions_front_matter` + one blank line + body), re-declaring rewrites only the
`decisions-order` line, `--remove-front-matter` rolls it back byte-exactly, and `ctl decisions
archive` keeps a present block as the file's first bytes with the pointer below it (the archive
never receives block bytes). `ctl state edit` stays STATE-only.

**STATE layout (CTL-234):** `ctl state edit --declare-layout log|flat|standing+log` sets the
advisory `state-layout` line (alone to correct an existing block, beside `--declare-order` when the
block is added; the same value on an existing block is refused as nothing to do).

Readers: `resume-read.sh` `state_body_direction` → a `state_order()` that reads the first 2 KB and
returns `ascending|descending` + `declared|inferred`; the four date heuristics become the fallback
only. `state_slice` keys its `tail`/`head` branches off the declared value and its WARN gains
`(declared: state-order ascending)` vs `(INFERRED from heading dates: …)`. `whole_file` for
`DECISIONS.md` reads `decisions-order`.

### 3. Invariants a verb ENFORCES (refusals, not reader guesses)

1. A verb never writes a STATE without a front-matter block; a missing one is added losslessly at
   offset 0 and reported.
2. `state-order` not one of the two values is refused at the verb (and the reader refuses the slice,
   below).
3. `state-seq` is monotonic: the new section's `seq` must be `state-seq + 1`; a lower/repeated seq is
   refused (the analogue of `prepend_handover_block`'s `#N == highest+1` refusal).
4. Rotation follows the DECLARED order: `newest` is the declared newest section, never `starts[-1]`.
   **Minimal option adopted pending a ruling:** `ctl compact` REFUSES to rotate a `descending` STATE
   (it may still append; the cap is advisory) and points to `ctl state rotate` — zero behaviour change
   for ascending roles, honest refusal for descending ones. The preamble carve-out is fixed
   unconditionally (a live data-loss bug of the CTL-182 class).
5. A mixed file (non-monotonic heading seqs in file order) is refused at the next verb contact, naming
   the offending seqs.
6. `ctl-state-edit.py`'s "never remove the newest section" guard takes "newest" from the declared
   order, not `sections[-1]`.

### 4. Reader behaviour on a violation (never silent, never guessing)

| file state | reader |
|---|---|
| block present, valid | serve by the declared order; WARN says `declared: state-order ascending` |
| block present, `state-order` invalid | REFUSE the slice (`[STATE] INVALID-ORDER` + the two valid values + the offending line), serve neither end |
| block present, heading seqs non-monotonic | serve the declared end AND name the violation in the WARN with the affected headings (serve-and-name) |
| no block (hand-authored) | today's date heuristics run unchanged; the WARN gains `(direction INFERRED from heading dates, not declared)` |

### 5. Migration

Per role, via `ctl state edit --plan` with `--declare-order ascending|descending` (the tool REFUSES
to apply without the caller's declaration because choosing the order is a judgement); add
`--declare-layout log|flat|standing+log` where the role's STATE is standing-shaped (CTL-234).
Lossless offset-0 insertion, no content byte changes, no automatic sweep. Rollback is
`--remove-front-matter`. DECISIONS.md files are migrated the same way by their own verb:
`ctl decisions declare --state-dir DIR --order ascending|descending` (rollback
`--remove-front-matter`; re-declare rewrites only the `decisions-order` line). The 13 live roles are
migrated by the harness-audit controller after the verbs ship; `nginx-mariadb-cx` is messaged to
agree a time and restarts with the new instructions.

### 6. Rejected alternatives

- **DB (SQLite) now** — rejected by the operator; keep as the escape hatch if a third ordering bug
  lands. The block is O(1) to read and gives a future migration a machine column.
- `state-order` only in `ctl` config — config and file drift silently.
- Separate `.state-order` sidecar — two non-atomic files (AGC-37 class); not carried by backup/git.
- Ordered TOC block listing every heading — second copy that drifts.
- Header-only `newest: head|end` without seq — leaves no monotonic counter; mixed files undetectable.
- Reader refusing files without a block — would refuse 12 of 13 live roles on day one.
- "Just document 'author one direction'" — already rejected; failed in practice (3 styles live).

## Witnesses the implementation must ship (R1–R9 of the design report)

R1 declared-order rotation / descending rotation refusal; R2 `state-seq` equals the max heading `seq`
read back from the same file; R3 preamble survives rotation in live; R4 invalid `state-order` refused
by the reader (serves neither end); R5 non-monotonic seqs named in the WARN; R6 the 13 real role STATE
files serve identical bytes as before for the un-marked case (parity fixture); R7 oldest-first
DECISIONS over cap serves the NEWEST entries; R8 `ctl state edit` newest guard honours descending;
R9 the block stays first bytes after `ctl state rotate --first … --drop-preamble`.
