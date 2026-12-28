---
name: controller-handover
description: Controller sessions only (the session that dispatches agents and owns its role's plan file). Write the controller's own handover, the prose that primes its next session after a compaction, restart, devcontainer rebuild or takeover - first action, binding decisions with reasons, temporary constraints, what is in flight and how to check it, the merge queue, the forward plan with its reasoning, open operator questions and a read-first list. Use when a context pressure note for the controller appears, before /compact or a rebuild, or when the operator asks to prepare for a compact, write the handoff or readback, or prime the next session. Not for implementers or reviewers (they return DONE, PARTIAL or BLOCKED with a finalization). Packaged in agctl; install and update it with `agctl skills install`.
---

# Controller handover

Rationale: `docs/design/agctl/DESIGN.md` **sections 6 and 6a** (controller context and handover; successor restart). The controller's value is prose: decisions with their reasons, what is in flight, what comes next and why. Tool output, logs and file contents are re-readable: point to them, never paste. You write it because you know (a) the whole past and (b) the plan, at the moment you are about to lose (a). This skill defines WHAT to write; the ceiling and timing are configured elsewhere (a big warm context is cheap, the tail is the cost).

## 1. The block (draft it here, deliver it in ONE call)

The block lands in **the HANDOFF.md the reader will actually open** — and the verb of §3a PREPENDS it, numbered, newest first; you never append it by hand. The rule is ONE rule for every role, `main` included: the handover is `<state>/<role>/HANDOFF.md`, unless a session directory for that role is registered in `.controller-state/sessions/index.tsv`, in which case it is that directory's `HANDOFF.md`. A `main` is a controller like every other (operator 2026-12-23: "a `main` could exist, but it would be a controller like every other, just having different tasks. no special deviating persistence"); the central `.controller-state/HANDOFF.md` is **frozen pre-migration lineage**, not any role's target. `resume-read.sh` decides from the file, not from a list: a topic that keeps a HANDOFF.md with a `## RESUME HERE #N` block gets it read, one without gets none.

**"NEVER BY HAND" APPLIES TO EVERY REWRITE, INCLUDING THE BLOCK-ONLY CASE — so if you only want to add a block and not compact, WAIT for the tool, do not improvise a shell rewrite** (CTL-157, measured: a session did `{ cat block; tail -n +2 $H; } > new && mv`, which chopped an existing `## RESUME HERE #57` header because `tail -n +2` strips line 1 unconditionally, then a dead `head -1` variable meant it was dropped twice). The hazards a hand-rewrite reintroduces are exactly the ones the verb removes: a non-atomic `>` write (a failed `mv` leaves half a handover) and an unchecked number. **ONE ORDERING RULE, measured the hard way (CTL-159):** `ctl handoff --block-file` and `ctl compact`
cannot both carry the SAME block. If you prepend #N with the verb and then hand #N to `ctl compact`, the
compact is REFUSED `ALREADY APPLIED` — correctly, because AGC-62 exists to stop a second compaction of a
pane the first run just freed, and the two cases are indistinguishable from the state dir (both arrive
with the block already in the file, and no record there says a launch happened). **The way out is ONE
flow with TWO blocks:** prepend the block that orients the session now, then give `ctl compact` the NEXT
number (#N+1) as new work. Or simply use `ctl compact --spec` and let it write the block itself. What
you must not do is prepend #N and then compact #N.

**THE STANDALONE VERB NOW EXISTS — use it (CTL-157, shipped 2026-12-22):**

```
ctl handoff --block-file <PATH>     # prepend ONE block; no pane, no STATE rotation, no compaction
ctl handoff --check                 # report the ENUMERATED '## RESUME HERE #' sequence; refuse a hole
```

It reuses the same `prepend_handover_block` the compact path uses: it inserts at the top preserving the
file, refuses a skipped or repeated number naming the number that IS next, refuses an already-applied
payload with its evidence (AGC-62 — do not "fix" a taken number), and writes atomically. The receipt
echoes the NUMBERING it produced. **A ROTATED handoff is not a holed one**: old blocks are archived to
`.controller-state/archive/`, so a live file legitimately starts at `#19`; `--check` windows the
contiguity test to the LOWEST present number for exactly that reason, and refuses only a genuine gap
(the gap the reported incident left was `#57`).

The other honest options, in order: `ctl compact --spec` (block + real compaction), or write the block
into the payload and end the turn — **not** a `tail -n +2`/`>` one-liner. Whatever you choose, verify by
ENUMERATING the headers (`ctl handoff --check`) — **a count of headings certifies nothing**: `#58 #56
#55` counts correctly and has a hole.

**Draft the block as a TEXT, not as a file write.** It travels as the `=== HANDOVER ===` section of the payload §3a hands to `ctl compact --spec`, together with the `=== STATE ===` section, the resume prompt and (usually empty) the guidance. Four separate tool calls — a HANDOFF.md write, a STATE.md write, a guidance write, a prompt write — are exactly the defect AGC-37 closed: auto-compaction can fire between two of them, and then the session compacts with NO handover and NO resume prompt at all.

**Do not guess the size limit — it is enforced, not passed on by this skill.** `resume-read.sh` reads `RESUME_READ_CAP_BLOCK` and `RESUME_READ_CAP_STATE` from `.env.controller`, prints each slice with its size and cap, and WARNs when a slice is over. It also scales every cap down to fit `RESUME_READ_TOTAL`. So: after writing, RUN the reader and read what its header and WARN say.

**THE CAP IS A TARGET, AND OVER IT IS ALLOWED — THE READER INFORMS, IT DOES NOT "SILENTLY TRUNCATE".** (operator 2026-12-25, verbatim: *"we explicitly do allow overshoot. numbers are just targets. any size reduction is the responsibility of the controller. mechanical advisement only."*) An over-target slice is SERVED up to the target and its header/WARN **NAMES what it omitted** — for a HEAD slice a top AND bottom `[... TRUNCATED: N B omitted ... (omitted below: <headings>)]` marker, for a TAIL slice a top marker — so a successor sees the loss and can read the file for the rest. That is INFORMING, which is the reader's job; it is NOT a data-loss failure to prevent by shaving. Reducing a file is the CONTROLLER's judgement, performed by MOVING a whole unit with a verb (`ctl compact` rotation, `ctl persistence --move`), or simply KEPT over target as a valid decision. Do **not** treat a WARN byte count as a quota, and do **not** call an over-target slice "truncated" as if the reader lost data — say "served the first/tail N B and named the omission". (The one silent-loss case to watch is your OWN assembly, never the reader: an old `tail -n +2`/`>` rewrite of HANDOFF.md — use `ctl handoff --block-file`.)

**WHICH ENTRIES OF STATE.md TO KEEP IS YOUR JUDGEMENT, NOT THE TOOL'S — AND "shorten it" IS NOT AN INSTRUCTION YOU SHOULD OBEY MECHANICALLY** (operator 2026-12-22, verbatim: *"what may be pruned, compacted, updated, ... is a controller / session decision, we cannot do this mechanical. - except if agctl would own some state entries and *can* mechanically verify it is obsolete and irrelevant now"*, and *"resume-read should not truncate but inform how to treat things the right way"*). A WARN naming a byte count is a SIGNAL to decide, never a quota to satisfy by shaving paragraphs: the cap is a TARGET (CTL-153/CTL-156). You may mechanically relieve bytes ONLY where the tool can PROVE obsolescence — today that is just **pointer stubs whose body is already in `STATE-archive.md`**; anything resting on "this looks old" is your call and must be justified as one. When you rewrite a STATE section, keep the standing blocks (goal, open decisions, in-flight identifiers) and cut narrative, not measurements.

**AND DO NOT RELY ON THE READER SHOWING YOU THE NEWEST ENTRIES.** `ctl compact` APPENDS the newest STATE section at the END while `resume-read.sh` serves STATE as a HEAD slice in the ordinary case — so an over-cap STATE can silently serve the OLDEST sections and cut the newest (measured, CTL-156). Therefore, after writing, read the reader's own statement of what it served and omitted, and if your newest section is the one omitted, that is the defect to act on — not the byte count.

The newest block supersedes older ones; mark it `SUPERSEDES #N-1`.
```
## RESUME HERE #N (<date -u>, <controller name>) SUPERSEDES #N-1 where they differ
FIRST ACTION: the one thing to do before anything else (a hazard to revert, a lease to renew), or "none".
HEADLINE: where we are, what the operator wants now (2-3 sentences).
TEMPORARY CONSTRAINTS: what, until when, who lifts it (e.g. gate profile off until the rebuilt container; no docker during a cut).
STATE (events and measurements only — this is what `ctl compact` rotates, so nothing here needs to survive forever)
  merged since #N-1: <merge number> <hash> <what>; next merge number
  in flight, one line each: what | where (worktree/branch/log/unit/agent id) | check command | on arrival do X | agent: resume route (SendMessage, or successor if user-stopped) and expected DONE/PARTIAL/BLOCKED + finalization path
  hosts/experiments: units, timetable, stop and cleanup commands, what to check after a reboot
  PEERS and reservations: other sessions, keep-out paths, host leases, what each waits for
  MERGE QUEUE with conditions (e.g. q57 after lane PASS bound to the head, then q58)
  MONITORS: id, prefix, expiry, re-arm name. FINISHED agents: nothing to stop.
NEXT STEPS, ordered, each with why this order.
OPEN QUESTIONS for the operator: exact question, my default, what depends on it.
UNKNOWNS: what you did not verify; do not assume it.
RULES: pointers (AGENTS.md sections, memory file names), not restatements.
READ FIRST, in order, each with why.
AFTER A RESTART OF THE ENVIRONMENT: what dies (subagents, monitors, background tasks, scratch), what lives, the first commands.
```
**The two labels the machine parses are `FIRST ACTION:` and `READ FIRST:`** — `ctx-hooks.py` prints those lines from the newest block at session start and the hook's fallback names them. Keep both present and keep `READ FIRST` complete; nothing about a controller's plan is hard-coded in the hook, so a shortened list is a list nobody gets.

Between blocks append `(#N HH:MMZ) ...` update lines from `date -u`; the next block folds them in. Keep merged-since hashes and the merge numbering; keep a lesson only as a rule; drop incident narratives, tool output, file contents, re-derivable facts.

## 2. Before writing: check reality (one pass, keep only facts)
```
date -u; git fetch -q origin; git log origin/main --oneline -8; git worktree list
for each in-flight worktree: git -C <wt> status --short; git -C <wt> rev-parse HEAD
ListAgents + run records without .done; armed monitors (id, expiry); pgrep -af 'run-gate|cmru release'
gate logs: verdict line AND run-gate.commit; remote-gates/<id>/result.json
scripts/controller/job-check.sh <run>; ctl-status.sh; ctl-doctor.sh
host units: read-only checks through hx.sh (failed units, timers, the experiment's own log tail)
docker: exact container names only; grep YOUR OWN `<state>/<role>/DECISIONS.md` for unanswered questions
```
Every number, hash and status in the block comes from this pass; a fact from a peer or an agent is tagged `(peer said)` / `(agent said)`. Never estimate a timestamp.

## 3. Procedure
1. Reach a boundary: nothing half-edited, your worktrees clean, each agent has a living state file. 2. Run the reality pass. 3. Update YOUR OWN plan file's item statuses (items, not stories) -- `.controller-state/<role>/plan.yaml` for EVERY role, `main` included, which `resume-read.sh <role>` prints as the PLAN slice. There is no checkout-root `plan.yaml` target any more: CTL-163 moved main's plan beside its own STATE.md like every other role's, so the old `.controller-state/../plan.yaml` is frozen pre-migration lineage. Never edit another role's plan: the forced-yield hook permits only your own, and a bare `plan.yaml` is how a project controller used to write MAIN's (AGC-43). 4. Append unrecorded operator turns verbatim to **YOUR OWN role's** `<state>/<role>/DECISIONS.md` with the derived decisions (create it if absent). Write to `DECISIONS.md` and NOT to a separate `OPERATOR-DECISIONS.md`: the reader prints `DECISIONS.md` and nothing reads an `OPERATOR-DECISIONS.md`, so a rule written there is invisible to every successor — the CTL-163 class of misalignment (a skill telling a controller to write where no tool looks). The state root's `operator-decisions.md` is FROZEN history from the main-controller era (an estate-wide log spanning every project) and is NOT a live write target for any role — appending to it is how one role's turns leaked into every other project's record (CTL-163, 2026-12-23). A `main` writes its own the same way every role does. 5. **Put every rule that still binds into `DECISIONS.md`** — one `## DEC-NNN` entry, newest first: the rule, a `status: binding|implemented-in|revoked|superseded-by` line, the date, and the operator wording where contested. A decision outlives the event that produced it; STATE rotates, DECISIONS does not. Remove one ONLY when it carries an implemented-in artefact, a revocation or a superseding id — age is never a reason. See `docs/design/agctl/DECISION-decisions-vs-state-20261214.md`.
5a. **AND PUBLISH EVERY PRODUCT DECISION TO THE PROJECT'S CANONICAL DOCS — `DECISIONS.md` IS STILL STATE** (operator 2026-12-22, verbatim: *"be sure to not only write our dicussion results to controller state, this should probably go to projects cannonical docs. - controller state is only our conversation, we did make decisions that belong in the project."*). The distinction is by AUDIENCE, not by durability:
   - **`.controller-state/<role>/` (STATE, DECISIONS, HANDOFF, plan) = OUR CONVERSATION.** It is git-ignored. It serves the NEXT CONTROLLER of THIS role and nobody else, and a `git clean` or a lost volume removes it. The state ROOT's `operator-decisions.md` is frozen pre-CTL-163 shared history, not this role's.
   - **The project's canonical docs = THE PROJECT.** A decision that changes what the PRODUCT is, how it works, or what a future maintainer must honour belongs in the repo, where it outlives every controller: `docs/design/<project>/DECISION-*.md` for a decision record, the project's own `CHANGES.md`/backlog for a work item, `AGENTS.md`/`README`/`docs/` for a rule that binds the code.
   - **The test to apply:** *would a maintainer who never met this controller need this?* If yes, it is project material and it is NOT done until it is committed. If it is only "what this session did, and where it got to", it is state.
   - **A decision recorded ONLY in `DECISIONS.md` is not recorded**: it is invisible to the repo, to a reviewer, to a successor of another role, and to anyone reading the product later. `DECISIONS.md` is the ROUTING TABLE that keeps a controller from contradicting itself; the canonical doc is the decision.
   - **Practise:** publish FIRST, then reference it from state (quote the path and the commit sha). State may summarise a decision; it must never be the only copy. Do this at the boundary too: a handover that carries a decision found nowhere in the repo is a handover that will lose it. 6. Draft the block, the new STATE section, the guidance (usually EMPTY) and the resume prompt as the four SECTIONS of the ONE payload, and deliver them in ONE `ctl compact --spec` call (§3a) — never as separate writes. 7. Update the `MEMORY.md` controller line (read order, N, headline). 8. The ctx hook asks for this handover at 200k and 250k and forces it at 300k; past 300k it denies every tool call except the handover writes, your role's OWN plan file, the `controller-handover` skill and that ONE `ctl compact` call. 9. Cold-read test: follow only READ FIRST as a stranger: every path exists, every command runs (dry where it mutates), the next action needs no question, no secrets or host addresses anywhere. **Then run `resume-read.sh <role>` and confirm no slice is over its cap.**

## 3a. Restarting into the successor without the operator
After the block is drafted and the reality pass is done: choose a clean boundary, then hand every element to the tool in **ONE call** — a single `--spec` payload on STDIN carrying all four sections. This is the ONLY form to use, and the reason is atomicity, not convenience: the four-file form below cannot be interrupted-proof, because auto-compaction can fire between two tool calls and then the session compacts having written NO handover, NO guidance and NO resume prompt (AGC-37, measured twice by the operator). One call has no window to be interrupted in. It is also the ONE call the forced-yield hook lets through at 300k+.

```
scripts/controller/ctl compact --self --pane %N --state-dir <dir> --topic <topic> \
  --keep 'marker-prefix:## <heading>' \
  --guidance compact-guidance.txt --prompt compact-prompt.txt --spec - <<'SPEC'
=== HANDOVER ===
## RESUME HERE #N (UTC stamp, topic) SUPERSEDES #N-1
<the block, verbatim>
=== GUIDANCE ===
<EMPTY is the NORMAL case: nothing after this marker means a bare /compact. Fill it ONLY if
something must be said that the hook and the state files do not carry -- then a few hundred
characters of POINTERS, never a copy of the handover>
=== PROMPT ===
FIRST ACTION: read <handoff path> in full, then <state path>.
<the resume prompt>
=== STATE ===
<the new STATE section, verbatim>
SPEC
```

`--guidance` and `--prompt` are REQUIRED and name the two files the verb WRITES inside the state dir (keep them bare file names: a path or a `..` component is refused, because these names are file names within the state directory, never paths). The GUIDANCE section body may be empty — that is the bare `/compact`. For self-compaction use the `--self --keep` form (the `controller-self-compact` skill is the one-call procedure): `--self` validates the payload FIRST, then folds STATE keeping only `--keep`, then persists and launches; add `--no-resume` to write everything WITHOUT resuming (no pane needed, nothing launched). An optional `=== DECISIONS ===` section lists decision ids to archive, one per line.

The format is deliberately plain text with four marker lines, not JSON: the bodies are markdown full of quotes, backslashes and shell fragments, and JSON is exactly the escaping layer that turns a correct handover into a corrupted one. The body after a marker is verbatim — do not add, strip or re-wrap lines.

`--spec` refuses (exit 2) if it is combined with any of `--handover-block` / `--guidance-text` / `--prompt-text` / `--state-text`: two authorities for one element is how one of them silently wins. It also refuses an unknown, duplicated or missing section, and it refuses BEFORE the pane preflight, so a malformed payload on a busy pane reports the payload, not tmux. **The four-file flags are the narrow FALLBACK**, for a caller that already HOLDS the four files (a script writing them itself, or a harness with no heredoc): a partial four-file call is refused, because a missing handover, prompt or state cannot produce a complete handover (`--guidance-text` alone is optional — its absence is the bare `/compact`). Do not use that form for a self-compaction: it is the four calls the verb exists to replace.

It preflights the pane (present, a Claude pane, idle, input empty), persists every file with cap checks and whole-section STATE rotation, and launches the helper detached; there is no hand-assembly step. **The receipt is its ONE JSON object** (`own_turn`, `ready`, `within_cap`, the rotation totals, the session id, and `guidance_mode`) — never the helper's process or exit code. The guidance is the EXCEPTION, not the default: leave the GUIDANCE section empty (or omit `--guidance-text`) and the tool types a BARE `/compact`, because the SessionStart hook already re-primes the session with its role, its one first command and this session's readback — a typed guidance is normally a hand-made copy of facts the hook delivers mechanistically, spent from the context the compaction exists to relieve (AGC-39 measured 12 KB of it against a 119 KB readback). Supply one ONLY when something must be said that the hook and the state files do NOT carry, and then a few hundred characters of POINTERS, never a copy of the handover (`/compact` re-summarises and caps its argument at 10,000 characters). `guidance_mode` in the receipt says which form was typed, so a reader is told rather than left to infer. The helper underneath is `h-claude-compact.sh` (`/compact`: context kept as a summary, background work survives); the resume prompt says: read the handover's newest block, check each in-flight run's report, continue, report back. `ctl restart -H claude --new` (`clear-resume.sh`, `/clear`) is only the clean-slate option (untrustworthy summary, other role). A sub-controller replies "ready for compact" (or "at boundary, ready for successor" for `/clear`) and ends its turn; its controller launches the helper for that pane DETACHED too — `setsid nohup scripts/controller/compact-resume.sh <pane> <guidance-file> <prompt-file> "$STATE/compact-launch.log" >/dev/null 2>&1 &` (the log INSIDE the state dir: a relative `>log` resolves outside it and the forced-yield deny then refuses the launch), never a foreground or `run_in_background` Bash call (the tool timeout is 2-10 min, the helper may wait up to 90 min, possibly between `/compact` and the resume prompt). Your own pane: the `ctl compact` call above already launches it; use the helper directly only where the verb cannot run.

**A resumed session gets NO appended rule paragraph.** The three job wrappers append `implementer-prompt-rules.md`; an interactive or compacted session appends nothing, so the estate's self-review policy (AGENTS.md "Reviews") IS your instruction. Read `git diff` as a whole before calling anything done — a DONE that skipped it is not DONE.

## 4. Variants
Rebuild: fill AFTER A RESTART fully (first commands: `ctl-doctor.sh`, re-arm one monitor, check each host unit, re-test observer-lane availability and drop the profile-off default if it works). Successor takeover: add a BOUNDED prose extract as the mechanical complement and name the transcript — `nyxloom-harness extract <session.jsonl> --format <claude-code|pi|codex> --prose-only --max-words 600 --max-checkpoints 4`, which is measured at ~4-8 KB for all three formats; adopt a controller name only with a stale lease or `--force`. **Do not reach for `--preset readback`**: its size is whatever `--budget-tokens` buys (that flag is REQUIRED by the preset and refused with any other form), so a single quoted byte figure goes stale the moment the budget or the transcript changes — measured 2026-12-24 at `--budget-tokens 200` on a 40 MB session it produced **48,243 B** against **4,065 B** for the bounded prose form above, ~12x for one call. Quote the RATIO and its two conditions, never a bare byte count. The extract is INPUT to your judgement — fold what you CONCLUDED into the block, never paste it. Before the operator's `/compact`: the handover stays a FILE (text through the PreCompact hook is re-summarised and capped at 10,000 characters).
