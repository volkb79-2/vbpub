# Agent infrastructure facts — gate, lanes, steering, yields

Measured facts an agent needs *before* it starts, so it does not spend its first 20 tool
calls deducing them. Gathered 2026-12-04 from live runs in the vbpub cockpit. When this
file disagrees with a project's own `run-gate.toml` or with `AGENTS.md`, both win — file
the correction here in the same change.

## 1. Running a gate from the cockpit

The doctrine is `AGENTS.md` "The gate is never the devcontainer". The mechanism is:

```bash
cd /workspaces/vbpub && CONTROLLER_REMOTE_GATE_HOSTS="v1001 r1002" \
  scripts/controller/remote-gate.sh <host> <project-dir> <lane> <full-40-char-sha>
```

- Run it from the **controller repo root**, not from the worktree. It bundles that commit
  from the controller repo to a remote worker, so your worktree needs no lease.
- It judges a **commit**, so commit first. Run it in the **foreground**; it waits for the
  verdict.
- It prints the lane log path and a binding line `run-gate.commit=<sha>` (the host
  checkout verified at that commit). Read the verdict and the binding **from the
  command's own output**, never from a `| tail`.
- Dry run first when unsure: `CONTROLLER_REMOTE_DRYRUN=1` prints the slot weight and the
  resolved commit and sends nothing.
- Admission is flock slots weighted by each lane's declared `resources.memory`. Heavy
  lanes queue behind a ticket lock; a full queue is exit 75, not a failure.
- Exit 76 `INCONCLUSIVE-OOM` is an OOM kill in the host's gate slice — not a lane FAIL.
  A `BUDGET_EXCEEDED` verdict stays the lane's own code.

### Lane choice

The lane must be a `[lanes.<name>]` in **that project's own** `run-gate.toml`. Projects
declare lanes of kind `command`, `sequence` and `assay`. Conjunctions are real lanes but
their budgets are large; do not reach for one to check a small change:

| project | lane | what it runs | budget / weight |
|---|---|---|---|
| cmru | `r0-r1` | release-preconditions + assay-r0-r1 (R0/R1 coverage) | ~10 min, 4096 MiB |
| cmru | `assay-r0-r1` | the assay judgement alone | ~10 min |
| cmru | `release-gate` | every non-mutation lane, R2 postponed as owed (KI-79) | 3 h |
| cmru | `gate` | everything including the R2 mutation campaign | 14 h |

Rule of thumb: run the **smallest declared lane that covers the change**, and name in
your report exactly which lanes you ran, their verdicts, counts and the bound sha.

### Expected reds that are NOT defects

- `UNCOVERED_LINES` naming only the file whose new branch lands in a **later commit**:
  assay judges coverage per commit, so a code-before-tests commit shows the untested
  branch. The tests-only commit right after it is what makes the lane green.
- `COMMAND_FAILED` on a **deliberately red-first** tests-only commit: that is the
  witness working. It must fail on the product code it is about to get.

Only a lane run on the **final sha** has to be green. Without a PASS bound to that exact
sha the outcome is `PARTIAL`, never `DONE`.

### Project-specific traps

- **cmru:** `cmru tester-gate` refuses in the cockpit — it needs a Docker host it can
  resolve `dev-gates.slice` on, and in the pi bash namespace
  `$MDT_DOCKER_API_SOCKET`'s directory is empty while `/var/run/docker.sock` is absent.
  Bare `pytest` in the worktree also fails, for an unrelated reason:
  `cmru.process_guard.ProcessTreeUnavailable: cannot enumerate Linux /proc task directory
  for children: /proc/5/task`. Both are cockpit limits, not product failures. Use
  `remote-gate.sh … cmru r0-r1 <sha>`.

## 2. Live steering of a pi agent

`scripts/controller/pi-run-ctl.sh <run> state|steer|abort|compact [text|-]` writes into
`<runs-dir>/<run>.ctl/inbox/` and reads the answer from `.../results/`.

**It only works if the run was launched with `PI_TRANSPORT=rpc`.** With the default
`print` transport `pi-impl.sh` runs `pi -p --mode json`, nothing owns a control directory,
and every action is refused with:

> `run <name> has no live control directory (<runs-dir>/<name>.ctl); nothing was queued`

So: if a run may need a mid-flight correction, launch it with `PI_TRANSPORT=rpc`. In
`print` mode the only levers are the prompt you wrote and the worktree you can inspect —
write the brief so it does not need steering, and if it does, let it settle and prime a
successor.

Exit status: 0 ran and ok; 2 refused before queueing (nothing queued); 3 driver answered
rejected/failed or disappeared; 4 no answer within `--wait` — the command **stays queued**
and may still run, so a later `state` observes its effect.

## 3. Detecting a yield, and what it means

A run has yielded when `<run>.done` exists **and** the last line of `<run>.last.txt`
starts `YIELD run=`:

```bash
[[ -e $RUNS/<run>.done ]] && tail -n 1 "$RUNS/<run>.last.txt" | grep -q '^YIELD run='
```

A yield writes no report and no reply line, so `.done` reads `OUTCOME=NO-REPORT` or
`OUTCOME=UNCOMMITTED`. **That is expected** — the untracked work is the point. Do not
read a yield as a failure, and do not "resume" the session: start a successor in the same
worktree under a new run name (`<chain>-y<k>`), from the successor block + the original
brief + the checked priming brief. See `scripts/controller/BRIEF-TEMPLATE.md` §9e for the
exact composition and the `check-prime` gate.

Thresholds come from `scripts/controller/context-policy.json` (soft 120 000, hard
250 000) and reach the agent as `[context] … of 328k used` notes appended to tool results.

## 4. Brief hygiene (why runs stall or thrash)

- A pi brief needs **numbered subtasks that are declared the yield boundaries**. Without
  them the yield block has nothing to fire at and the run stops mid-task.
- A pi brief needs a **start-priming list** of `file:line` pointers. Measured: a primed
  successor made its first edit at ~7 tool calls; an unprimed one spent 60 one-call turns
  reading single `sed` ranges.
- `pi-impl.sh` appends `implementer-prompt-rules.md` (which carries the batching rule) and
  the yield block. It does **not** append `implementer-run-and-selfcheck-block.md` — the
  caller must. Rendered, with the package's own project and lanes.
- Red-first applies to your own tests: one lane run proves the test fails for the reason
  it names before the fix exists.
