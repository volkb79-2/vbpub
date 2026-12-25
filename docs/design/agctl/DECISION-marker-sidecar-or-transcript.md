# DECISION 2026-12-10 (PROPOSED, never accepted) — markers reach the economics via a sidecar, not transcript injection

Status: **PROPOSED 2026-12-10 and never accepted; today's shipped code reads the OPPOSITE shape.**
Recorded 2026-12-25 from the old `agctl` controller state
(`.controller-state/agctl/DECISION-pi-marker-injection-20261210.md`, now archived) and reconciled
against the tree at `b3de7bbd9`. **Open product question for the owner: decide which shape is
authoritative and record it here.**

## The question

The compaction-economics engine measures phases bounded by the versioned marker vocabulary
(`AGCTL_STATE v1 orientation_read|ready|subtask_start id=…|semantic_boundary id=… next=…|preparing_handoff|handoff_complete`).
Who emits a marker, and where does it live?

## Options as put in 2026-12-10

- **A — sidecar events file (recommended then).** `agctl context mark --session … --tag …` appends a
  normalized `marker` event to `~/.agctl/sessions/<session-id>.events.jsonl`; the adapter merges
  transcript and sidecar events in seq order; a marker without a transcript is refused.
- **B — inject marker messages into the transcript.** An extension adds a user-role message
  `AGCTL_STATE v1 <tag>`. Rejected then because it spends context, pollutes the transcript the
  economics measures, and can fabricate a semantic claim.

## What the tree actually does today (measured at `b3de7bbd9`)

- **The reader is transcript-only (option B's location).** `agctl/src/agctl/context/transcript.py:19-24`
  defines the regexes over `AGCTL_STATE v1 …` lines; the Pi adapter accepts exact marker lines in
  **user** messages; `claude_session.py:183-188` accepts the same marker in user text and REFUSES a
  marker outside user text. Documented in `agctl/docs/CONTEXT-ECONOMICS.md:192-225`.
- **The sidecar writer `agctl context mark` DOES NOT EXIST** (`grep 'context mark' agctl/src/agctl/` = 0
  hits at `b3de7bbd9`), nor is any `~/.agctl/sessions/<id>.events.jsonl` sidecar reader in the
  context package (the only `*.events.jsonl` is the job event log, `agctl/src/agctl/jobs.py:50`).
- **Who emits markers today:** `agctl state emit` (state_cli.py; DEC-007) writes `STATE session=<id>
  phase=…` state records and is a caller-owned write, not a transcript marker. No hook or extension in
  `scripts/controller` emits an `AGCTL_STATE v1` line (grep over `scripts/controller`, `mdt-cockpit` = 0).

## What to decide

Either (1) implement the sidecar writer/reader and retire the transcript-marker reader, or (2) record
the 2026-12-10 proposal as REVOKED and treat the transcript marker (user text only) as the shipped
shape, naming who is expected to emit it (a skill? `agctl state emit`? the controller?). Pending that
ruling, `agctl/docs/CONTEXT-ECONOMICS.md` and the code disagree with the 2026-12-10 proposal, and no
marker producer exists for either shape.

## Open question left open in 2026-12-10 (not decided)

Whether a controller may mark a *foreign* session's boundary (role/host authority) — default then:
the writer's session id must match the transcript it marks.
