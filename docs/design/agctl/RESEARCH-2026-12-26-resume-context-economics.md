# RESEARCH 2026-12-26 — resume context economics after a self-compaction (measured, lossless)

Status: research record, operator-directed 2026-12-26 (nginx-mariadb-cx controller session,
Claude Code 2.1.358, model `deepseek-v4.1-flash-eco-1214`). No code change in this record.
Backlog item: `AGC-90`. Related: `docs/design/agctl/RESEARCH-2026-12-26-subagent-context-lifecycle.md`
(AGC-88), `docs/design/agctl/DECISION-2026-12-PRODUCT-SHAPE.md` §4e/§4f/§4g,
`docs/design/agctl/DECISION-marker-sidecar-or-transcript.md`,
`scripts/controller/hooks/ctx-hooks.py`, `scripts/controller/resume-read.sh`,
`scripts/controller/ctl-handoff.py`, `scripts/controller/ctl-persistence.py`,
`scripts/controller/ctl-hygiene.sh`, `scripts/controller/context-policy.json`.

Operator prompt (verbatim, 2026-12-26 11:43Z): *"so after a fresh resume you are already at 114k?
analyze what you got input/ had to read. how much of it is/was really useful? we need to consider if
our resume is not working as efficiently as intended. did you write state markers for later analysis
as agctl should intruct and use?"* — and at 12:06Z: *"save this as lossless detalied analysis in a
doc, put a pointer in agctl backlog so it can be revisited later. if reading state back is mostly
useless or stale, this is *your* problem as you did not clean up correctly before compact. the
backlog should contain your ideas for solutions as wel, but there is not simple 'just fix' for all
of this. either way we also need to revisit contents of agents.md and skills, what is relevant and if
we can compress content more into key points, principles, less prose."*

Everything here was measured from the session's own transcript
`~/.claude/projects/-workspaces-vbpub--worktrees-tls-edge-nginx-mariadb/3b9a3f96-1ebc-4786-a422-2a03ff3b45fa.jsonl`
(hereafter `T`), from the state files on disk, and from `ctl-hygiene.sh` / `ctl-persistence --help`
output — no number is estimated except where marked `~`.

## 1. The number: `[ctx 114k]` after a fresh resume

The `[11:40Z ctx 114k]` line is the ctx-hooks `Stop` hook note = `fill` = prompt tokens of the last
request before the Stop: usage `input_tokens 1,118 + cache_read_input_tokens 113,664 = 114,782`
(T line 12696, 11:40:02Z).

### 1.1 Progression after the compaction boundary (T line 12588, 2026-12-26T11:39:12Z)

| request (first line with a usage) | time | fresh | cache_read | total |
|---|---|---|---|---|
| 12642 — the resumed turn's own first request (summary + hook + attachments, no tool result yet) | 11:39:34 | 58,459 | 15,744 | **74,203** |
| 12671 — after the first two tool calls: `Read(HANDOFF.md)` + `Bash(resume-read.sh nginx-mariadb-cx)` | 11:39:43 | 30,734 | 74,112 | **104,846** |
| 12691 — after second Bash (job-status + done/report + mtimes) | 11:39:51 | 8,845 | 104,832 | **113,677** |
| 12696 — after third Bash (monitor tail + git/paths) | 11:40:02 | 1,118 | 113,664 | **114,782** |

So the jump "already 114k after one reality pass" decomposes as **74.2k before my first tool call**
+ **~30.6k of two reads** + **~10k of three small Bash calls + thinking**. Earlier compactions of
this session had already shown the same floor — the first `message.usage` row after each
`compact_boundary` line:

| boundary (T line, time) | first usage line | input | cache_read | total |
|---|---|---|---|---|
| 1707, 12-25T19:24Z | 1756 | 38,732 | 0 | 38,732 |
| 3001, 12-25T20:09Z | 3050 | 53,189 | 10,240 | 63,429 |
| 4954, 12-25T21:08Z | 5017 | 54,818 | 10,240 | 65,058 |
| 6636, 12-25T22:27Z | 6688 | 64,072 | 13,312 | 77,384 |
| 7817, 12-25T23:11Z | 7869 | 55,292 | 12,288 | 67,580 |
| 8564, 12-26T00:52Z | 8628 | 54,043 | 13,440 | 67,483 |
| 10218, 12-26T10:01Z | 10273 | 57,464 | 15,488 | 72,952 |
| 11320, 12-26T10:23Z | 11373 | 60,905 | 14,336 | 75,241 |
| 12588, 12-26T11:39Z | 12642 | 58,459 | 15,744 | 74,203 |

The floor grows with session age because the estate-level context (AGENTS.md, memory, skill
listings) and re-injected skills are re-sent; the base is stable at ~67–77k tokens.

## 2. Attribution of the 114.8k

Bytes→tokens use the readback estimator `chars/4` (the repository's own estimator); usage rows are
the provider's actual counts. Percentages of 114,782.

### A. Harness-injected base, present in the first request — 74.2k tokens (65 %)

Attachment entries at T 12589–12629 (11:39:12–11:39:26Z):

| attachment / component | raw size | ~tok (B/4) | content | useful for "is the job done?" |
|---|---|---|---|---|
| `instructions` files: AGENTS.md (96,321 B), CLAUDE.md (4,819 B), MEMORY.md (19,297 B) | 120,437 B (attachment 123,472 B with JSON) | 30.1k | re-sent by the harness every session/resume | almost none; AGENTS.md alone 24.1k |
| `invoked_skills` re-injection: cmru-cli 15,429 B, controller-handover 20,000 B, controller-self-compact 3,516 B | 38,945 B | 9.7k | the three skills invoked EARLIER in this session were re-injected because of the compaction ("were invoked EARLIER in this session, before the conversation was compacted") | none of the three was needed in the first turn |
| `skill_listing` (all available skills, descriptions) | 24,810 B | 6.2k | one-line listing of every skill | none |
| compaction summary ("This session is being continued…") | 27,212 B | 6.8k | summary written by the compact | partially; heavily overlapping the new HANDOFF block |
| SessionStart hook (`CONTROLLER RESUME` text, T 12606) | 7,311 B | 1.8k | role pointer + first command + slice headers + first-action lines | yes (pointers) but partly a copy of HANDOFF #9 FIRST ACTION/HEADLINE (the hook prints the block's FIRST ACTION and READ FIRST lines) |
| `agent_listing_delta` 6,458 B + `deferred_tools_delta` 2,502 B | 8,960 B | 2.2k | tool/agent lists | none |
| system prompt + tool schemas + residual to the measured 74,203 | — | ~17.3k | fixed harness cost | not needed |

### B. What the resumed turn fetched in its first stop — ~31.6k tokens (28 %)

| read / command | bytes | ~tok | useful? |
|---|---|---|---|
| `Read(HANDOFF.md)` **in full** (T 12644, tool_result 81,024 B; file 80,381 B + wrapper) | 80.4 KB | **20.1k** | only the newest block #9 (7,630 B = 1.9k) was needed; blocks #1–#8 (72,751 B = 18.2k) are superseded history. **18.2k wasted** |
| `resume-read.sh nginx-mariadb-cx` (T 12657, 19,522 B): HANDOFF block served again (7.6 KB), STATE slice 16,441 B file capped at 13,424 B (2,188 B front-matter/pointers + standing sections 12,985 B; middle 3,017 B omitted), HANDOFF HTML slice note, DECISIONS tail 18,442 B omitted / only last 3,835 B served | 19.5 KB | 4.9k | block part duplicate of what I had just read (1.9k wasted); STATE standing sections were the 2026-12-25 initial stack-build state (stale — see §4); DECISIONS tail was current (operators turns 11:25Z/11:32Z + DEC-025) and useful (the tail 3,835 B contained them); the reader's WARN headers were useful |
| `Readback readback-…-8.md` (T 12675, 27,711 B; file 26,467 B) | 26.5 KB | 6.6k | prose part 8,050 B (2.0k tok) useful; delta 17,961 B (4.5k tok) = 110 tool-call intent lines (8,937 B, 2.2k tok, redundant with STATE/HANDOFF) + 9 junk lines `AGENT-OUT: Bash launch …` / `brief: (brief path not found)` (379 B, from the readback extractor matching injected AGENT-OUT text) + 174 other lines (8,619 B) mostly already in HANDOFF/STATE. **~2.3k wasted** |
| 3 Bash reality-pass calls (T 12693: 1,961 B; T 12719: 823 B; T 12720: 1,630 B results) | 4.4 KB | 1.1k | the job-status line and done/report existence checks — needed (~0.1k) |
| thinking blocks + tool_use args of that turn | — | ~5–8k | |

### C. "Really useful" at that moment

Newest HANDOFF block #9 (1.9k) + readback prose (2.0k) + useful delta part (~2k) + hook pointers
(1.8k) + job-status output (~0.1k) ≈ **5–8k of 114.8k (~5 %)**.

The harness base (65 %) is estate design context (AGENTS.md, memory, skills) — not *this step's*
context. Whether it must be 24.1k AGENTS.md + 9.7k re-injected skills + 6.2k skill listing is the
compression question of §6.

## 3. State markers (`AGCTL_STATE v1`) — none exist, and none can be written today

- **None were written, by me or by any session.** This transcript: 15 raw line hits of the string
  `AGCTL_STATE v1`; **0** lines in user text matching the vocabulary
  (`orientation_read|ready|subtask_start|semantic_boundary|preparing_handoff|handoff_complete|continue`).
  Estate-wide scan of 571 Claude transcripts under `~/.claude/projects/`: **0** user-text markers
  (`marker_tag`/vocabulary regex; the hits are quotations inside tool results and docs).
- **The channel is user text only**: `agctl/src/agctl/context/claude_session.py:183-188`
  (`_refuse_marker_outside_user`) raises on any `AGCTL_STATE` line found in an assistant message,
  thinking block, tool_result or attachment; `:415-435` accept only exact `AGCTL_STATE v1 …` lines
  in `message.role == "user"` text blocks. So:
  - an agent cannot emit one by replying (assistant text is refused);
  - a hook's `additionalContext` output arrives as an `attachment` (refused);
  - an AGENTS.md / skill instruction's text is inside an attachment too.
- **No producer verb exists**: `agctl context mark` does not exist
  (`docs/design/agctl/DECISION-marker-sidecar-or-transcript.md` says so: "no marker producer exists
  for either shape"); `agctl state emit` (state_cli.py) writes a different record
  (`STATE session=<id> phase=…`, not `AGCTL_STATE`); `grep AGCTL_STATE scripts/controller = 0` hits;
  ctx-hooks mentions it 0 times.
- **No controller-facing doc teaches them**: `agctl/docs/CONTROLLER-PRIMER.md`, the controller-handover
  and controller-self-compact `SKILL.md`, `resume-read.sh`, the SessionStart hook and `ctx-hooks.py`
  contain no AGCTL_STATE mention. Only `agctl/docs/CONTEXT-ECONOMICS.md` (lines ~192–240),
  `DESIGN-GUIDE.md`, `CONSUMERS.md`, `docs/design/agctl/DECISION-marker-sidecar-or-transcript.md`
  (PROPOSED 2026-12-10, never accepted) and `DECISION-2026-12-PRODUCT-SHAPE.md` §4f/§4g describe
  the vocabulary.
- **Consequence for measurement**: `agctl context lifetime` emits lifetimes closed only by
  `in_place_compaction` (from `compactMetadata`) here; `orientation`/`productive`/`handoff` phases
  cannot be measured for a real session; `agctl context lifetime --claude-session T --role controller`
  on this session is also refused at line 603 ("message.model differs from the session model" —
  this session changed model mid-history, a separate known limitation). The numbers in this
  document were therefore computed by reading `message.usage` rows and attachment/tool_result byte
  sizes directly from the JSONL.

## 4. Reading state back: the stale/useless share was my cleanup failure

Operator: "if reading state back is mostly useless or stale, this is *your* problem as you did not
clean up correctly before compact." Measured with the estate's own notifier
(`HYGIENE_STATE_DIR=$PWD/.controller-state bash scripts/controller/ctl-hygiene.sh`, read-only, 12:07Z):

```
HYGIENE P2 STATE.md: 16441 B > effective cap 13424 B: 3017 B (18%) NOT served
HYGIENE P3 HANDOFF.md: newest RESUME HERE #9 block 7629 B > effective cap 3835 B: 3794 B (50%) NOT served
HYGIENE H1 HANDOFF.md: 9 blocks (threshold 2; archive the older ones to .controller-state/archive/<topic>-<date>/)
HYGIENE H2 HANDOFF.md: 82019 B (threshold 24576 B under manual maintenance, not a read cap)
HYGIENE D1 DECISIONS.md: 22277 B live decisions; 18442 B (83%) NOT served
HYGIENE D2 DECISIONS.md#DEC-019: still binding, no date on the entry
HYGIENE D3 STATE.md:39: decision section with no decision-file entry
```

What the successor actually received (12:05Z facts before this cleanup):
- HANDOFF.md had 9 `## RESUME HERE` blocks, 81,664 B — the reader prints the newest block only
  (and I then Read the whole file): **#1 16,011 B, #2 4,022, #3 6,478, #4 6,946, #5 5,195,
  #6 5,056, #7 17,321, #8 13,030, #9 7,603** — #1–#8 are superseded by #9 where they differ.
- STATE.md 16,441 B: front-matter 2,188 B + `## Goal` 465 B + `## Operator decisions (2026-12-25…)`
  4,375 B + `## Facts measured` 6,145 B + `## Next step on resume` 1,366 B + `## Compacted #9`
  1,658 B. The middle three are the 2026-12-25 stack-build state: the "Next step on resume" text
  still began "Retry `cmru versions preview …`" — an action completed 17 hours earlier. They were
  never rotated out because each pre-compact `--keep` kept the same four standing headings, and
  they were not refreshed.
- DECISIONS.md 22,277 B: 8 operator-turn sections + DEC-019/DEC-020; reader prints only the last
  3,835 B tail (which happens to contain turns 11:25Z and 11:32Z + DEC-025, so the *useful* tail
  survived — by size luck, not by design). 83 % not served.

**Cleanup done now, 2026-12-26T12:10–12:15Z** (see commit):
- HANDOFF.md: blocks #1–#7 moved verbatim to
  `.controller-state/archive/nginx-mariadb-cx-2026-12-26/HANDOFF-blocks-1-7.md` (with a
  pointer line in the live file); blocks #8 and #9 stay (2 blocks = hygiene H1 clean); the `(#9 …)`
  tick lines stay at the end.
- STATE.md: `ctl state rotate` keeps only `## Goal` and `## Compacted #9` live (standing header kept
  verbatim; the stale 2026-12-25 operator-decisions/facts/next-step sections are rotated whole into
  STATE-archive.md with the verb's pointer line). Goal stays because it is the one standing anchor.
- DECISIONS.md: this session's binding decisions are now written as DEC entries (DEC-021..DEC-026)
  so `ctl decisions` sees them; the older superseded DEC-019/DEC-020 are archived via
  `ctl decisions archive` (both carry implemented-in / superseded status), leaving the live file
  with the turns and the new binding rule.
- Standing lesson for the next block: the `--keep` list in a self-compact must keep only
  forward-relevant sections; a standing section that describes a finished step is replaced, not
  kept.

## 5. AGENTS.md, CLAUDE.md, MEMORY.md and the skills — sizes and what is in them (measured)

### 5.1 `AGENTS.md` (worktree, 96,322 B / 96,489 B `wc -c` → 24.1k tok) — per `##` section

| bytes | section |
|---|---|
| 236 | (preamble) |
| 673 | Canonical doctrine ships with nyxloom |
| 950 | Conventions |
| 7,001 | Directory conventions and VM files (estate-wide) |
| 756 | Writing a handoff / dispatch prompt — honor AUTHORING.md |
| 5,426 | Model routing is the caller's responsibility |
| 4,176 | Reviews: who reviews, how, and what a review must contain |
| 2,052 | Development, release and rigor workflow |
| 2,710 | Tests never depend on host load or speed; limits are host-owned |
| 4,568 | Configuration is centralised and externalised — no default lives in code |
| 3,753 | The gate is never the devcontainer (cockpit doctrine) |
| 1,789 | Host-side Python environment |
| 2,035 | Host cgroup placement for spawned containers |
| 3,986 | Manual tester-unified fallback runs — the four traps |
| 846 | Consuming assay from inside vbpub |
| 2,243 | Stacked branches |
| 1,278 | Worktree protocol |
| 965 | Use supported project workflows |
| 1,754 | Committing from the shared `main` checkout |
| 2,700 | User-facing docs are part of the change, not a follow-up |
| 620 | Carving for a project — where the specifics live |
| 2,310 | A check is only as strong as what it actually compares |
| 1,094 | Read the exit status from the job, never from the wrapper |
| **39,891** | **Long-running controllers: plan, handoff and compaction recovery** (41 % of the file) |
| 270 | Persist reusable work in the repository |
| 2,240 | When you hit an infra or setup gap, fix it and record it in the project's own docs |

Inside the big section (`###` subsections): Interactive controller session 2,684 B; Successor
restart of an interactive session (`compact-resume.sh`, `clear-resume.sh`) 7,722 B; Spawned or
non-interactive session 1,887 B; Context pressure ladder 4,069 B; Readback after a compaction or
resume 4,716 B; Harness support matrix 3,248 B; Controller working state (`plan.yaml`,
`.controller-state/`) 2,538 B; Pi sub-controller harness (`scripts/controller/pi-ctl/`) 11,879 B.

Observations: the file is a mix of (a) durable principles (checks are comparisons, defaults are
hazards, read the exit status from the job, docs are part of the change), (b) incident narratives
of 2–6 sentences each (the incident is re-readable in `nyxloom/reference/LESSONS.md` and the
backlog), (c) long operational procedures already owned by a doc the file names (the controller
section repeats much of `docs/AGENT-INFRA-FACTS.md` + `scripts/controller/README.md`; the
pi-ctl subsection is an operator manual for `pi-ctl-launch.sh`, which has its own docs). The
controller section is 41 % of every session's 24.1k AGENTS.md cost although only controller
sessions use it.

### 5.2 `~/.claude/CLAUDE.md` (4,819 B) and `MEMORY.md` (19,297 B)

MEMORY.md: 115 entries, 19,298 B / 130 lines; sections: Current state/resume pointers 5,070 B,
Routing 786, Work process 6,103, Environment facts 1,031, Durable rules 6,130. Hygiene M1 says
>12,288 B or >70 lines is WARN. Every entry is one line but many lines are 150–250 chars; the
Durable rules section alone is 6.1k B every session.

### 5.3 Installed skills (the harness lists all of them every session; invoked ones get re-injected)

| bytes | skill |
|---|---|
| 23,950 | controller-handover |
| 19,359 | pwmcp-fetch |
| 18,970 | controller-onboarding |
| 15,842 | cmru-cli |
| 14,717 | run-gate-cli |
| 11,109 | ciu-cli |
| 9,458 | assay-cli |
| 8,744 | ciu-stack |
| 4,026 / 4,008 / 3,236 / 2,076 | cgprofile / controller-self-compact / cgpctl / cgprofilectl |

`skill_listing` in the prompt is 24,810 B (6.2k tok) of one-line descriptions. The three skills this
session had invoked earlier were re-injected in full (38,945 B, 9.7k tok) on the resume. The
controller-handover SKILL.md is 23,950 B on disk (20,000 B in the attachment) — much of it is
rationale, incident history and operator quotations; the actionable contract is a fraction of it.
cmru-cli (15.8 KB) is a hand-written mirror of `cmru --help` with the note that the installed
`cmru` is the authority — all of it re-injected per resume if invoked.

## 6. Ideas (no single "just fix": some are tool changes, some are content policy, some are harness)

Ordered roughly by cost/benefit; none implemented in this record.

1. **Say the block's line range in the resume prompt / block** (tool text, cheap). The
   `FIRST ACTION` currently says "read this block in HANDOFF.md in full"; `Read` with no offset
   returns the whole file. Say `lines 3–23` (computed by the verb when it writes the block) or
   "do not Read the file; `resume-read.sh` serves this block already". Saves 18.2k here.
   Alternative: `resume-read.sh` prints the newest block with its line numbers and the hook's
   FIRST ACTION says "run resume-read; the block is in its HANDOFF slice".
2. **One copy of the block** (tool text). If FIRST ACTION reads the block via `Read`, resume-read
   should not print it again (or vice versa). Either `resume-read --no-block` or the block says
   "only resume-read". Saves 1.9k.
3. **Readback delta filter and extractor junk** (nyxloom-harness `extract` preset):
   - drop/compress tool-call intent lines (110 lines / 2.2k tok in this delta; they are in the
     transcript and mostly restated by STATE/HANDOFF);
   - fix the `AGENT-OUT: Bash launch …` / `brief: (brief path not found)` matches (9 lines here):
     the agent-comms extractor is treating injected system text as agent prompts.
   Saves ~2.3k per resume; also makes the prose tail's 10k budget buy more useful prose.
4. **AGENTS.md compression** (content policy, operator-backed): rewrite the controller section
   (39,891 B) as key points + pointers (`docs/AGENT-INFRA-FACTS.md`, `scripts/controller/README.md`,
   `scripts/controller/context-policy.json`, `agctl/docs/CONTROLLER-PRIMER.md`); move the
   `pi-ctl` manual (11.9k) and the harness support matrix to their owning docs; replace incident
   narratives with one-line rules + a link to `nyxloom/reference/LESSONS.md`/the backlog entry;
   keep the MANDATORY principles. Target: half the bytes or better. This is a repo doc change
   (owner review), not a harness change; it touches every session's 24.1k floor.
5. **Skills compression** (content policy): controller-handover 24k and controller-onboarding
   19k, plus hand-written CLI mirrors (cmru-cli 15.8k) — same treatment: key points, principles,
   worked one-liners; move rationale to docs; the harness re-injects invoked skills in full on
   every resume, so the skill bytes are paid again at every resume. Also consider: invoked-skill
   re-injection is harness behaviour (Claude Code 2.1.358) — worth reporting to the harness /
   agctl as an observation, not a repo fix.
6. **HANDOFF block archiving has no verb** (tool gap): `ctl-hygiene.sh` H1 tells the controller to
   "archive the older ones to .controller-state/archive/<topic>-<date>/" but no verb does it —
   `ctl handoff` only prepends/checks; `ctl state rotate` only handles STATE. A `ctl handoff
   archive --keep N` (or `--older-than-block`) writing whole blocks verbatim to the archive beside
   a pointer line would make it mechanical instead of a hand rewrite (the AGC-37/CTL-157 class
   hazard). Until then the controller does it by hand with an exact byte split (done here).
7. **Standing STATE freshness**: the `--keep 'marker-prefix:## …'` list in `ctl compact --self`
   keeps sections by heading, not by currency — stale 2026-12-25 sections stayed live through 9
   compactions. Ideas: (a) controller discipline (done in §4); (b) a `resume-read` weak signal
   when a kept section's heading/date is older than the newest block (it already WARNs on size,
   not on staleness); (c) `ctl-hygiene` D3 already flags "decision section with no decision-file
   entry" — extend P-rules to note stale standing sections by date.
8. **Marker producer ruling** (owner decision already requested in
   `DECISION-marker-sidecar-or-transcript.md`): pick sidecar writer/reader or annotate the
   transcript-marker shape and name the emitter (a skill instruction? a hook? a `ctl` call?).
   Until then the economics instrument cannot measure `orientation` vs `productive` phases and
   the "resume floor" terms of PRODUCT-SHAPE §4e/§4f have no producer. A sidecar
   (`~/.agctl/sessions/<id>.events.jsonl`) has the advantage that its writer can be a hook and
   the transcript stays unpolluted; the transcript channel is accepted only for user text.
9. **ctx-hooks note arithmetic**: the note shows `[ctx 104k | +30k over 2 tool calls since the
   last marker (~15321 tokens/call)]`, not the PRODUCT-SHAPE §4e shape (`floor 85k (harness 38k +
   resume 47k) | growth | optimal | ceiling`). Showing the floor's two components (harness base vs
   resume package) would make a resume that costs 40k visibly attributable — and would have
   flagged the full-file HANDOFF read at once.
10. **What a resume instruction could look like (cheap, immediate)** — for this role:
    `FIRST ACTION: run scripts/controller/resume-read.sh nginx-mariadb-cx (do NOT Read
    HANDOFF.md as a file; the reader serves the newest block). If the job's status file exists,
    check it in one Bash call. Read the readback only after the slices; its delta is optional.`

## 7. Raw appendix — what a successor can re-derive

- Usage rows: `T` lines 12642, 12671, 12691, 12696, 12716, 12733, 12751, 12755 (11:39:34–11:44:01Z);
  `message.usage.{input_tokens,cache_read_input_tokens,cache_creation_input_tokens,output_tokens}`
  on the first line of each `message.id` group (the zero-first pattern of
  `CONTEXT-ECONOMICS.md` — the first member of a group is all-zero, the tool_use line carries the usage).
- Attachment sizes: `T` 12589–12629; `instructions` files list at 12619 (`files[].content` lengths:
  CLAUDE.md 4,819; AGENTS.md 96,321; MEMORY.md 19,297); `invoked_skills` at 12599 (cmru-cli 15,429;
  controller-self-compact 3,516; controller-handover 20,000) and 12600 (`skillsToReload: 1`).
- Tool results: 12644 = 81,024 B (Read HANDOFF); 12657 = 19,522 B (resume-read); 12675 = 27,711 B
  (readback); 12693 = 1,961 B; 12719 = 823 B; 12720 = 1,630 B.
- Readback file: `readback-3b9a3f96-1ebc-4786-a422-2a03ff3b45fa-8.md` 26,467 B; prose 8,050 B;
  delta 17,961 B = 110 tool-call intent lines 8,937 B + 9 AGENT-OUT junk lines 379 B + rest 8,619 B.
- HANDOFF block sizes: #9 7,603; #8 13,030; #7 17,321; #6 5,056; #5 5,195; #4 6,946; #3 6,478;
  #2 4,022; #1 16,011 (sum 81,664 incl. separators; file 80,381 B at 11:40Z, 81,664 B after ticks).
- STATE.md sections: front-matter 2,188; Goal 465; Operator decisions 4,375; Facts measured 6,145;
  Next step 1,366; Compacted #9 1,658.
- `ctl decisions show`: bytes 22,277, cap 4,000; entries DEC-019 keep (587 B), DEC-020
  fold-candidate (16,362 B); counts keep 1, fold-candidate 1, retire 0.
- AGENTS.md section table: §5.1 above; `wc -c AGENTS.md` 96,489 B (utf-8), python read 96,322 chars.
- Marker scans: `T` 15 raw `AGCTL_STATE v1` string lines, 0 user-text marker lines; estate scan of
  571 `.jsonl` files under `/home/vscode/.claude/projects/` → 0 user-text markers.
- Commands that re-derive: an `usage` python snippet over `T`; the attachment walk;
  `HYGIENE_STATE_DIR=$PWD/.controller-state bash scripts/controller/ctl-hygiene.sh`;
  `agctl context lifetime --claude-session T --role controller --json` (currently EXIT 2 on this
  transcript: model switch at line 603).
- Job state at analysis time (separate fact): the DEC-022 pi job `d022-getpy-root` completed
  `EXIT=0 OUTCOME=SUCCESS` at 12:10Z; report `DEC-022-REPORT.md`; tip `4b8bb5c58`.
