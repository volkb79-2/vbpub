<!-- block: brief-template -->
<!-- source: scripts/controller/BRIEF-TEMPLATE.md -->
<!-- block-version: 1 -->
# Implementation brief template

Fill every section before dispatch. The caller selects the model route and
reasoning effort and records route evidence; do not ask the agent to attest to
its own route. The implementer runs and checks its own work (9h) but is not its
reviewer (9i) and does not merge its task branch into the shared main checkout:
reviewing and merging stay with the controller.

## 1. Goal and non-goals

State one concrete outcome and name the changes that are out of scope. State
the target size (changed lines, files) and the explicit launch effort. For a
`deepseek-pi` implementer, the shape this section and section 3 take is in
[section 9](#9-pi-implementer-briefs-deepseek-pi): a goal and why, numbered
subtasks that are the agent's yield boundaries, and a start priming list.

## 2. Checkout and files

- Repository, branch, worktree path, and declared base commit.
- Exact files expected to change.
- Files that must remain untouched.
- Absolute report and review-report paths.

**CHECK THE BASE CONTAINS EVERY FILE THE BRIEF NAMES, before the brief is written (CTL-135).**
A lane-certified head is not the same as a head that contains the predecessor work. Measured
2026-12-18: a brief declared base `64dca4d45` — the head whose suite lane was certified PASS —
and told the agent to edit `agctl/docs/HARNESSES.md` and to flip `AGC-66`'s heading. Both were
committed AFTER that base (`31d9883ca`, `1e1c021ab`; 34 commits separated the two), so the agent
could not see either file. It then wrote a 2479-B stub of a document that is 11189 B on main —
a REPLACEMENT, not an edit — and the heading step was simply undoable, inviting a duplicate entry
in a file the merge would conflict on. One command per named file makes this free:

```bash
# from the repository root, for the declared base
sha=<base>; for f in <every file the brief names>; do
  git cat-file -e "$sha:$f" 2>/dev/null && echo "OK   $f" || echo "ABSENT AT BASE  $f"
done
# and for prose the brief tells the agent to UPDATE (not whole files), check the text itself:
git show "$sha:$f" | grep -c '<the heading or sentence the brief names>'   # 0 = the step is undoable
```

A file that is ABSENT AT BASE has three honest resolutions, and the brief must state which:
raise the base to a commit that has it; have the brief carry the canonical text itself; or
declare the step SKIPPED with the reason and the commits that supersede the base, so the
controller finishes it after the merge. What is NOT allowed is the brief asking an agent to
"update" something it cannot see — the agent either invents a replacement or duplicates.

## 3. Context to read first

Name the exact repository documents, sections, code seams, and reports. Give
the reader the minimum context needed to implement without reopening settled
decisions.

## 4. Contract and oracle

Describe inputs, outputs, error behavior, exit codes, edge cases, and hostile
inputs to reject. Point to the behavioral oracle: tests or observable
behaviors that fail before the change and pass afterward. Do not use a test
that merely asserts implementation shape.

## 5. Work sequence

List steps in order. Each step is a phase with its verification folded in, not a
single command whose result something else waits on. For each step, name its
verification command and expected result. Add tests for each new safety guard or
behavior. Hand-mutate each new guard once; record whether the test killed the
mutation and add coverage for any survivor.

### 5a. Gathering evidence is a phase, not a question

A round-trip costs a turn; a second command in a shell that is already running
costs almost nothing. So read, probe, and grep generously in one call, and
split only where work must stop.

- **Orientation collects more than it needs.** Opening an unfamiliar area means
  version, `--help`, config paths, key names, the listing, and the related doc
  greps in ONE call. Unused output is free to ignore; a missing round-trip
  cannot be recovered.
- **Write the variant matrix up front.** N endpoints, bases, flag values,
  accounts or hosts are ONE loop printing a labelled one-line verdict per case,
  not N turns — and that is also the shape of the eventual evidence.
- **A dependency exists only when the next command's text is unknown.** If it
  can be written before the result arrives (capture, then parse), it belongs in
  the same call, including the parsing (`python3 - <<'PY'`, `awk`, `jq`).
  Summarise in that same call and print only the verdict lines.
- **Read the status from the job, never from the pager** (`cmd | tail` reports
  tail's status; use `pipefail` or capture the file).
- **NEVER pipe a long-running command into `tail`/`head`, and never leave a
  command that outlives its useful result.** `tail` cannot exit until its writer
  closes, so `remote-gate.sh … | tail -25` with a one-hour timeout holds ONE tool
  call for up to that hour — and **the controller cannot steer you until a tool
  call returns**, so a blocked call makes the run unreachable (measured
  2026-12-22 on L2: 25 minutes frozen on a lane that had ALREADY passed, the
  steer sitting queued the whole time). Write the output to a FILE and read the
  file afterwards, or bound the call well below the run's expected duration, or
  let a monitor tell you when it ends. Redirecting to a file (`> out 2>&1`, then
  a separate read) is always correct; a pipe is not.
- **"Sequential" is a claim to state in one line**: name the result the next
  command depends on, then run the dependent steps together in the next call.

## 6. Binding rules

- Paste the six house rules from [`rules.md`](rules.md) ("House rules for
  every implementer brief", CTL-50) verbatim here. They win over any rule
  below that disagrees, except the parts 9h replaces for a pi brief.
- Read the repo `AGENTS.md`, the project guidance, and the controller
  [`rules.md`](rules.md). Gather evidence per section 5a: a phase of commands
  per call, not one probe per turn.
- Keep external working notes as scratch. Anything reusable, cited, or decided
  belongs in the repository.
- Use project-owned workflows. Gate evidence comes only from a registered
  `tester-unified` `run-gate` lane, under the shared gate lock, one lane at a
  time; pre-commit runs follow house rule 1.
- Optional test dependencies FAIL, never skip; no `--skip-gates`; no
  screenshots or binaries in the repository; docs stay agnostic of host, server
  and container names. Third-party dependencies must be at least 14 days past
  release; our own tools use the latest release.
- Docker only by exact container name; never touch a container the brief does
  not name.
- Code reads like its surroundings (comment density, naming, idiom), and docs
  and code agree: update CHANGES `[Unreleased]` and the tool's backlog.
- Every Bash call carries a `description` that states its intent in plain
  words, and groups everything independent into that one call (section 5a).
- Update user-facing README, DESIGN-GUIDE, and CONSUMERS docs together for a
  changed capability, config key, vocabulary, or compatibility fact.
- Use `git commit --only -- <paths>`. Each commit, including an origin/main
  merge commit, carries exactly one trailer, selected by the ROUTE the
  launcher accepts (AGC-53 — the table is keyed on the route, not the model
  name, because route and model are different vocabularies):

  | Route | Exact trailer |
  | --- | --- |
  | Codex Luna (`luna`) | `Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>` |
  | Codex Sol (review route, `sol`) | `Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>` |
  | Codex DeepSeek (`deepseek*`), OpenCode (`opencode`) | `Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>` |
  | ChatGPT subscription (`openai-codex-github2`, `openai-codex-volker`) | the trailer of the MODEL that route runs — **today `gpt-6-luna`, so the Luna row** |

  **A subscription route's trailer follows its MODEL, not its route name.** An
  `openai-codex-*` route reads `defaultModel` from its own agent directory's
  `settings.json` (`~/.pi-codex-<account>/`); both subscription accounts currently
  resolve to `gpt-6-luna`. A model change in that file changes the trailer, so a
  brief must never hard-code "deepseek" for an `openai-codex-*` route merely because
  the route name does not say Luna. `h-pi-job.sh` records the model it launched
  with in `<run>.model`, and `job-check.sh` audits the commits against THAT record
  — so a trailer the brief asserts but the model cannot justify now fails the
  audit instead of silently passing.

  Name the exact route in the brief; never use a generic Codex trailer.
- Do not push, tag, release, or merge the task branch into shared main unless
  the operator explicitly assigned that action.
- As the final content change when required, fetch fresh `origin/main` and
  merge it into the task branch. Then run required gates on a clean tree; each
  gate log must name the final `HEAD`. Any later content change requires a
  gate rerun.
- Put every report at its named absolute path. Do not leave a skeleton or
  promise to write it later.
- For a `deepseek-pi` implementer: never paste the E-021 voluntary-yield block
  into the brief. `pi-impl.sh` appends it to every implementer prompt, rendered
  for that run name ([section 9](#9-pi-implementer-briefs-deepseek-pi)).

## 7. Definition of done

State required gate results and test counts, docs, commits, final head, clean
tree, report path, and any unresolved item. Give a file-by-file disposition,
hand-mutation results, and the exact commit-trailer audit. Never DONE without a
registered-lane PASS bound to the CODE HEAD — the newest commit touching anything the
lane judges — plus the empty-output proof that no later commit touches the lane's judged
paths (`git diff --name-only <code-head>..HEAD -- <paths>`). Report-only and docs-only
commits after it need no lane. Anything short of that is PARTIAL, naming what is still owed.

## 8. Stop conditions

Give mechanical conditions for pausing and escalating: an unavailable
precondition, a failing gate that cannot be run in the supported environment,
a behavior not defined by the contract or an ambiguous specification, tests
that disagree with the contract, or a change that grows beyond the listed
files. Stop and report instead of improvising. Product decisions should be
recorded as explicit decisions with consequences, not vague escalation.

## 9. Pi implementer briefs (deepseek-pi)

This section applies to a `PI_ROUTE=deepseek-pi*` implementer launched through
`scripts/controller/pi-impl.sh`. It does not replace sections 1-8; it states
what a pi brief adds, and what its controller does when the agent yields.

**Before you write the brief, read
[`docs/AGENT-INFRA-FACTS.md`](../docs/AGENT-INFRA-FACTS.md).** It carries the exact
`remote-gate.sh` invocation and lane choice, the intermediate reds that are normal
(and must not be chased into a rework), the `PI_TRANSPORT=rpc` requirement behind
`pi-run-ctl.sh steer`, and the YIELD shape. A brief that omits those facts pays for
them with the agent's tool calls instead — measured twice.

### 9a. Shape

1. **Goal and why**, in 2-4 sentences: what the package achieves, and why it
   matters (who uses it, what breaks today). The agent cannot recover this from
   the files.
2. **Subtasks**, numbered. Each is a coherent unit that ends in a checkable
   state (a commit, a passing test file, an answered question) and each is a
   yield boundary.
3. **Start priming**: `file:line` pointers for every place the work touches or
   must imitate (the function to change, the test file and the neighbour test
   to copy, the wiring point, the doc sentence), what the first edit is, and
   the facts you already verified.

   **Measured 2026-12-04 (P1 cmru follow-up, this is what the priming list buys
   and what it does not):** 68 pre-edit calls / ~74k tokens over a SEVEN-subtask
   brief is 9.7 calls and ~10k tokens per subtask — against 20.0 and ~19k per
   subtask on an unprimed three-task brief over the same package. So the list
   roughly halves the cost PER SUBTASK, and the total only looks flat because
   it is spent on more subtasks at once. The list is NOT a guarantee of a
   ~10-call first edit on a multi-task brief: a wide brief is read wide before
   the first edit, by design, because the agent plans across all boundaries.
   Judge it by calls-per-subtask, never by raw pre-edit calls.
   A YIELD's successor brief carries its own read list for the NEXT subtask
   (implementer-yield-block.md section 7) — the implementer knows what the
   successor needs, so the controller must not have to guess it.

The six house rules of section 6 are pasted as usual, and section 3 stays as it
is: the priming list makes it shorter, not optional.

### 9b. No turn cap for an implementer

An implementer brief gets no turn or tool-call budget. The agent cannot count
its turns, so a number it cannot check reads as an invitation to stop early or
to keep going. The budget is the `[context]` notes that arrive on its tool
results (9d) and the subtask boundaries. A **review** gets no turn cap either
(9i).

Write "Commit per item": one commit per subtask in the brief, so a yield or a
rework always lands on a checkable state.

### 9c. Thinking level

Launch with `PI_THINKING=high` unless the brief states a reason for another
value (a mechanical rename, a doc-only edit). State it in the brief: the caller
selects the route and effort and records the evidence (section 3 of
[`rules.md`](rules.md), house rule 4).

### 9d. The yield block is appended by the wrapper

Do **not** paste the E-021 yield block into the brief. `pi-impl.sh` appends
`implementer-yield-block.md`, rendered for this run, to the first prompt and to
the EMPTY-COMPLETION continuation prompt of every implementer launch, and
review mode never carries it. The block names the run's priming-brief path
`<runs-dir>/<name>.prime.md` and its two thresholds. It deliberately does NOT
name `<runs-dir>/<name>.live`: the agent reads its context size from the
harness's `[context]` notes appended to its tool results, never from a run file.

`E021_SOFT` is the subtask-boundary yield point and `E021_HARD` is the
unconditional cap. Neither default is a literal here: both come from the typed
`context.worker.soft_tokens`/`context.worker.hard_tokens` in
`agctl/src/agctl/controller.defaults.toml` (host `controller.toml` < caller env),
and a variable exported
for the launch wins over the policy. The `context-policy.json` that used to hold
them is RETIRED (Step 7C C1). Each value must be a positive integer of at
most 9 digits, soft must not exceed hard, and a bad value, an unusable typed
configuration or a missing block file refuses the launch (exit 2) before the run
name is claimed. A controller that renders a block by hand for the same run
leaves exactly one copy: the wrapper appends nothing when the prompt already
says `Your run name is <name>, your priming-brief path is <runs-dir>/<name>.prime.md`.

### 9e. Yield procedure

A run has yielded when `<run>.done` exists and the LAST line of
`<run>.last.txt` starts `YIELD run=`:

```bash
[[ -e $RUNS/<run>.done ]] && tail -n 1 "$RUNS/<run>.last.txt" | grep -q '^YIELD run='
```

A yield writes no report and no reply line, so `.done` reads `OUTCOME=NO-REPORT`
or `OUTCOME=UNCOMMITTED`. That is expected: the YIELD line wins, and the
untracked work is the point.

**§6 Failing tests may not say "names unknown".** A yield whose section 6 does not
NAME the failing tests hands the successor a bill it cannot avoid: the gate verdict
structurally cannot supply them (the runner keeps a 65536-B stdout tail, and failing
names are not in it), so the successor re-derives them by running a lane itself.

**Measured 2026-12-18 (PLAN-2 cohort, report
`.controller-state/ciu/reports/pi-lifecycle-analysis-20261218.md`):** ALL THREE
voluntary yields wrote section 6 as "UNKNOWN NAMES", and every successor paid extra
calls plus one full remote-gate lane to recover them — except PKG-8b, whose controller
had already run the local reproduction and put the ten names in its own brief.

So ONE local reproduction is a PRECONDITION of writing the brief, not an optional
favour -- where a reproduction is POSSIBLE. The difference between a successor that
edits and one that first pays ~9 minutes is HAVING THE NAMES, not having run a command.

**NO PYTEST MAY BE ASSUMED OUTSIDE THE TEST CONTAINER (operator, 2026-12-18,
verbatim):** "no pytest can be assumed present in the environment outside the test
container. some cheap preflight checks might be good for early and informed results
before work commences." So never write a pytest command into this section as if the
cockpit had one: CHECK first, and if the toolchain is absent get the names from
whatever actually has them (a lane the controller already ran, or the runner's own
artifacts).

```bash
# 1. is the toolchain here at all? (cheap, before promising anything)
cd <worktree> && python3 -m pytest --version >/dev/null 2>&1 && echo HAVE-PYTEST || echo NO-PYTEST
```

**The durable fix is run-gate's, filed as RG-342:** keep the failing names as a
STRUCTURED field instead of relying on the 65536-B stdout TAIL. Measured: the
`=== short test summary info ===` header sat at 97.2% of the tail with 1853 B left,
the `FAILED <nodeid>` lines had already been cut off the top, and `named=0` on 13
consecutive ciu-gate FAILs. A bigger cap is the same failure mode, not a fix.

Record the names in section 6 with the file:line of the assertion, from whatever source
actually had them. If a
reproduction is genuinely impossible before the boundary (a 20-minute lane, a
flaky-ordering case), say WHICH command the successor must run first — that is still
a section 6 a successor can act on, and it is not "unknown".

1. **Check the priming brief for secrets** before re-sending any of it:
   `python3 -I /workspaces/vbpub/.controller-state/platform/briefs/e021-pi-measure.py check-prime "$RUNS/<run>.prime.md"`.
   It prints `PRIME OK` or `PRIME REJECT <reasons>` (names and counts only, never
   a match). On a secret hit the file is quarantined 0600: never open it and
   never paste a hit; tell the operator to rotate each key it names (the value
   is also in the pi session JSONL), and start the successor cold from the
   chain's template alone.
   A `PRIME REJECT` can also be a SIZE or SECTION rejection (over 24000 bytes,
   or not the 8 headings in order). That arm is not a secret: the run is still
   yielding correctly. Record `brief=REJECTED` for the check, and start the
   successor cold the same way -- from the chain's template alone, with no part
   of the rejected priming brief in its prompt. Do not send a brief the check
   refused: its sections cannot be trusted to be complete.
2. **Start the successor** in the SAME worktree, under a NEW run name
   `<chain>-y<k>`, in `new` mode. Never `resume <thread>`: continuing the same
   session is the measurement's comparison arm, not the recovery path. The
   prompt is the successor block, then the chain's ORIGINAL brief, then the
   priming brief; `pi-impl.sh` appends your successor's own yield block at the
   end:

```bash
# from the repository root; BR is your briefs directory
RUNS=$(CONTROLLER_INIT_READONLY=1 bash -c '. /workspaces/vbpub/scripts/controller/lib.sh; controller_init || exit 2; printf %s "$CONTROLLER_RUNS_DIR"')
N=<chain>-y1; P=<predecessor run>; T=$BR/<chain>.tmpl.md
sed -e "s|@E021_RUN@|$N|g" -e "s|@E021_PRED@|$P|g" \
    -e "s|@E021_PRED_PRIME@|$RUNS/$P.prime.md|g" \
    scripts/controller/implementer-successor-block.md > "$BR/$N.head.md"
{ cat "$BR/$N.head.md"; cat "$T"; printf '\n## PRIMING BRIEF (written by %s)\n\n' "$P"; cat "$RUNS/$P.prime.md"; } > "$BR/$N.prompt.md"
! grep -q '@E021_' "$BR/$N.prompt.md" || { echo 'unrendered placeholder'; return 1; }
scripts/controller/pi-impl.sh <wt> "$BR/$N.prompt.md" "$N" --report <same abs report>
```

3. **Chain cap**: at most 3 yields per chain. A successor that yields with no
   productive edit stops the chain; decide by hand.
4. **A run ceiling counts a chain as one run** and reports its length: N runs
   and M commits for one package, never "N runs".
5. **`readback=MISMATCH`**: read the successor's list of disagreements, fix the
   worktree, or relaunch it cold from the template. Do that once only.

### 9f. The controller's stop backstop is for a STALL only

A growing turn count is no reason to stop an implementer. A yield, not a
controller decision, is what ends a healthy run. The backstop is for a stall,
and only these conditions qualify:

- no productive edit by about 60 turns;
- no commit and no visible progress for about 1 hour;
- the last `[context]` note reads at or above `E021_HARD` and there is no YIELD
  line at the next check (a missed yield, which is recorded as such).

Signalling stays under the exact-PID rule of [`rules.md`](rules.md) and
`AGENTS.md`: the controller names the PID it started, and never a pattern.

### 9g. Start check and digest

Check once that a new run starts as intended, at about 25 tool calls: its first
reads match the brief's start priming, and there is a first edit or a stated
finding. After that check about every 50 tool calls. Use counts only, from one
background wait that returns at the threshold or when the run ends:

```bash
R=<runs-dir>; until [ -f $R/<run>.done ] || [ "$(jq .tool_calls $R/<run>.live 2>/dev/null || echo 0)" -ge <N> ]; do sleep 60; done
jq -c '{tool_calls,commits_ahead,uncommitted_files,latest_total_tokens}' $R/<run>.live
```

Read the session only on an anomaly (for example: no edit by the second check,
the same command repeated, a path outside the worktree, a command the brief
forbids). Stop only a real stall (9f). A run ceiling counts a yield chain as one
run.

### 9h. Run and self-check: every new brief carries the block

The implementer's **self-review** needs nothing added: `pi-impl.sh` appends
`implementer-prompt-rules.md` to every implementer prompt, and that text now
carries it (read `git diff <base>..HEAD` whole, answer the reachability/witness/
doc-accuracy questions per hunk, fix what it finds, run the lane again, report
what it fixed and what it left). It is deliberately NOT in the brief: a brief
that forgets it must not be able to omit it, and the step belongs to the
definition of DONE rather than to one package. Do not restate it in briefs; if a
package needs a different self-review shape, put it in the brief as a delta and
say the tracked rule still applies. The independent review that the controller
runs afterwards is told it exists, so it does not re-file what the implementer
already fixed.

Every NEW pi implementer or fix brief carries
[`implementer-run-and-selfcheck-block.md`](implementer-run-and-selfcheck-block.md)
with its two placeholders rendered (the tracked file keeps them unrendered).
The rendered `$N.block.md` is appended to the brief, directly after the house
rules (or into the chain template that 9e re-sends). Render it from the
repository root, with the project directory and lane list of YOUR package —
nothing is hardcoded, because a copied command that renders the controller's
own lane binds DONE to a PASS that tested nothing of the change:

```bash
# from the repository root
PROJECT_DIR=<project-dir>; LANES=<lanes>; BR=<briefs-dir>; N=<run-name>
sed -e "s|@PROJECT@|$PROJECT_DIR|g" -e "s|@LANES@|$LANES|g" \
    scripts/controller/implementer-run-and-selfcheck-block.md > "$BR/$N.block.md"
if ! test -s "$BR/$N.block.md"; then echo "REFUSED: $BR/$N.block.md is empty"; exit 1; fi
if ! grep -q '## Running things' "$BR/$N.block.md"; then echo "REFUSED: no '## Running things' heading"; exit 1; fi
if grep -q '@PROJECT@\|@LANES@' "$BR/$N.block.md"; then echo "REFUSED: unrendered placeholder"; exit 1; fi
```

The guard exits; it does not `return` from a top level and carry on with an
empty file.

What it binds: registered lanes through `remote-gate.sh` on v1001 (fallback
r1002 when v1001 refuses or is unreachable), never a test run here; red first,
a new or changed behaviour test committed before its fix so the lane fails for
the reason it names; green on the CODE HEAD (the newest commit that touches
anything the lane judges — docs-only and report-only commits after it need no
lane); and DONE only with a PASS bound to that exact sha plus the proof that
nothing later touches the lane's judged paths, otherwise PARTIAL naming the run
id and the sha still owed.

Do NOT tabulate your own head's lane run in your report: the row moves the head
it certifies and your report never converges. State the code head, its binding,
the one-line docs-only proof, and stop.

This block REPLACES, for a pi brief, every older line that conflicts with it:
"git/grep/cat/sed only", "no tests, no gates" (including the same statements in
this file), and the parts of the six house rules of section 6 that say to
compile and test through `dev` before each commit or that allow a local
`gate-run.sh` lane. It also replaces the matching standing rules in
[`rules.md`](rules.md), which are otherwise pasted with house rules 1-2.
Every other safety line stays: no docker or ssh by hand, no
kill/pkill/signal or trap commands, no `git remote`/`git config`, no writes
outside the worktree, no `/tmp`, no python3 in the devcontainer. What it may
still write outside the worktree is what this brief names itself: its report at
the absolute path in section 2, its yield priming brief under the runs
directory, and the lane logs `remote-gate.sh` writes.

**The exception the controller pastes with the house rules.** Paste this
paragraph into the pi brief directly after the house rules, so the pasted rules
carry their own scope and not only the preamble of
[`rules.md`](rules.md):

```text
For this pi brief, the 'Running things' block replaces only the statements, in the rules above, in rules.md (house
rules and standing rules) and in the brief template, that say to compile or test through `dev`, to run a lane through
`gate-run.sh`, or to take the shared gate lock. Everything else in those rules stays in force, including every safety
line of house rule 2: no `hx.sh`, `ssh` or `docker` by hand, no `pytest`, `cargo` or project test script in the
devcontainer, and code that sends signals to processes runs only in a registered lane's container.
```

Two things have no pi-brief tool yet: a single ad-hoc command in a capped
container (the platform builds that tool after the RPC driver), named in the
brief as a limitation rather than run here, and a VM guest, which needs a lease
from the main controller.

### 9i. Review briefs: ONE final review per series

No per-step reviews. A series is the named batch of related packages (a wave, a
fix round, a hand-over unit), not each step in it. Each series gets ONE final
review before its hand-over to the main controller:

- a FRESH agent on the STRONGEST model available (the controller's own model
  class, per `CLAUDE.md` "Model selection": reviewers are not downgraded to a
  cheaper tier): the FIRST launch is a fresh agent, never a fork and never a
  resumed session, read-only, bound to a head: it reviews the delta since the
  series' base at that exact sha;
- the review brief carries the "Beyond the questions" block below, verbatim;
- blocking findings: a fix run, then the lanes again, then the SAME reviewer
  re-checks them (`SendMessage` to that session); other findings go to the tool
  backlog or the next brief;
- the main controller reads any delta after the reviewed head itself (a later
  commit is not covered by that review);
- the test requirements are unchanged: registered lanes PASS bound to the head,
  including the B610 runs and the VM runs installer behaviour needs.

No case-by-case GO is needed for this review, but tell main in one line when it
starts and what it covers (head sha, series name, package list). One review per
topic, at most 2 main-wide; ask main first if two are already running. Opus
still needs main's GO. A pi controller that cannot run Claude (hostobs) sends
main the head and the review brief instead of starting the agent.

The review WRAPPER is not a per-step review. `pi-review.sh` is no longer
required for each step; it stays available for a pi review that the main or the
topic controller orders, and for such a run the no-turn-cap and wall-budget
bullets below apply.

### 9i.1. What a review run still obeys

- No turn cap in the brief: the model cannot count turns, and a run stopped from
  outside loses its report, which is only the final message.
- Ask narrow questions, and ask for each finding in plain text as soon as it is
  confirmed.
- The wrapper's wall budget (`PI_REVIEW_MAX_SECONDS`, default 7200) is only a
  runaway guard: do not set it lower.
- If a review is stopped without a report, recover its findings from the
  session, or resume it once for the report.
- Paste this block into every review brief, verbatim:

```text
## Beyond the questions
The questions say where to start; they are not a fence. Report everything else you notice that you consider important: bugs,
risks, wrong assumptions, doc errors, test gaps, a simpler design, a problem in code the change only touches, or advice for
the next step. Put it under "Beyond the questions", with file:line and why it matters; say in plain text when you notice it,
so it survives a stopped run. Do not drop something because it was not asked or is outside the contract: the controller decides
what to fix and what to file. Items there change the verdict only if they break the contract or are defects of this change.
```
