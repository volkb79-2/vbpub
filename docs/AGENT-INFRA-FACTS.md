# Agent infrastructure facts — gate, lanes, steering, yields

Measured facts an agent needs *before* it starts, so it does not spend its first 20 tool
calls deducing them. Gathered 2026-12-04 from live runs in the vbpub cockpit. When this
file disagrees with a project's own `run-gate.toml` or with `AGENTS.md`, both win — file
the correction here in the same change.

## 0. Your context window, before you start

Three separate numbers, and confusing them wastes a session:

| what | where it is set | what it does |
|---|---|---|
| `autoCompactWindow` | `~/.claude/settings.json` (per-model and top-level) and `~/.config/claude-od/settings.json` (top-level) | the size at which the harness **auto-compacts**; a top-level value in the file passed with `--settings` (`claude-od`) outranks the per-model value |
| the pressure ladder | `scripts/controller/hooks/ctx-hooks.py` named values: `CTX_INFORM_AT` 200k, `CTX_URGE_AT` 250k, `CTX_FORCE_AT` 300k, `CTX_FORCE_GRACE` 15 (typed `context.controller.*` in `agctl/src/agctl/controller.defaults.toml`: `inform_tokens`/`urge_tokens`/`force_tokens`/`force_grace_calls`) | the **notes and the forced-yield deny** you receive; the Stop hook's `decision:block` at >= 300k is the mechanical backstop at the end of a turn (auto-compact is disabled) |
| the pi yield block | typed `context.worker.*` in `agctl/src/agctl/controller.defaults.toml`: `soft_tokens` 220000, `hard_tokens` 252000 | when a pi implementer yields |

**The ladder does not read `autoCompactWindow`** (operator 2026-11-24: no ceiling, no
window value enters the thresholds). Raising the window therefore does **not** move the
200k/250k/300k notes — it only moves what the harness does on its own.

**Settings are read at process START.** `/compact` summarises the same process in place
and does not re-exec, so a settings edit reaches only sessions started afterwards. Verify,
never infer:

```bash
stat -c '%y' ~/.config/claude-od/settings.json     # when the value changed
ps -o lstart= -p <your-claude-pid>                 # when your window was fixed
```

If the settings file is newer than your process, you are on the old value until you
restart. A pane's "N% until auto-compact" and a post-compact "ctx 49k" both describe the
value the process started with.

**Never compact yourself from inside a turn.** An interactive session cannot `/compact` or
`/clear` itself; the supported route is the ONE call `scripts/controller/ctl compact --pane
<your-pane> --state-dir <dir> --guidance <name> --prompt <name> --spec -` with the handover, the
STATE section, the guidance (usually empty) and the resume prompt as `=== ... ===` sections on
STDIN: it preflights the pane, writes every file, checks them and launches the helper
(`h-claude-compact.sh`) DETACHED itself. ONE call, because auto-compaction can fire between two
tool calls and then nothing is written at all (AGC-46). `scripts/controller/compact-resume.sh
<your-pane> <guidance-file> <prompt-file> <log>`, launched DETACHED (`setsid nohup … &`, never a
`run_in_background` Bash call, which dies with the session), is the FALLBACK for a harness or a
pane where the verb cannot run. `/compact` keeps background work (pi runs, Monitors, subagents)
alive; `/clear` kills it. Procedure and exit codes: `AGENTS.md` "Successor restart of an
interactive session" and the `controller-handover` skill §3a. A pi implementer never compacts:
it yields (section 3).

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

### The hosts table a gate actually uses, and how to read a lane's OWN output (measured 2026-12-22)

`remote-gate.py status|collect` need a hosts file. `lib.sh:619` defaults `CONTROLLER_HOSTS_FILE`
to `$CONTROLLER_HOME/hosts.local.json`, **which does not exist on this cockpit** — so a bare
`remote-gate.py collect <run>` dies `FileNotFoundError` even though the run is right there in
`$CONTROLLER_HOME/remote-gates/`. **`remote-gate.sh` itself prints the path it used on a successful
launch** ("follow with: remote-gate --hosts-file …"), and that is the one to reuse:

```bash
/home/vscode/vbpub-release-program-20261027/logs/host-sat-hosts.json
```

For most questions you need NOT collect at all: **`<run-dir>/artifacts.tgz`** (written on the
controller) and `<run-dir>/lane.log` are enough for the verdict. But on a FAIL they are NOT enough —
`artifacts.tgz` routinely holds only `verdict-*.json` + `progress-*.jsonl`, the verdict's `evidence`
can be `[]`, and the lane's "full container logs preserved at /tmp/run-gate/…" path is **inside the
host's `mdt-cockpit-runner`** (reachable only via `hx.sh <host> docker exec mdt-cockpit-runner …`).
Note `lane.log` there can be only ~1.5 kB: the full pytest body is NOT retained by default.

**To keep a lane's own files, `--collect-store <rel>`.** It packs the run's store directories BEFORE
the throwaway checkout is removed (`remote-gate.py:995`, `collect_stores`), which is the only way to
keep something like pytest-cov's `coverage.json` (written to `ciu/coverage.json`):
`remote-gate.sh <host> <project> <lane> <sha> --base <ref> --collect-store ciu`.
`--log-append` is a **cmru** flag and is NOT reachable through `remote-gate.sh`.

**And when a lane reports "first failing test: coverage", do not chase a test of that name**: assay's
fallback regex (`assay/failure_summary.py`, `^_{2,} (?!coverage:\s)(\S.*?) _{2,}$`, IGNORECASE) matches
pytest-cov's colon-less header `____ coverage ____` and reports it as a test name. The underlying fact
is that pytest-cov FAILED the floor; the test name is unavailable until its output is retained.

### A FINISHED remote run looks DEAD locally — read the HOST, not the run dir (CTL-150)

Learned the expensive way 2026-12-19: a lane that ran to `exit=0` in 27 minutes sat for three
days looking like a crash, and I re-launched it.

`result.json`, `lane.log` and the artifacts are written **only by the client's `collect()`**, which
runs after ITS OWN follow loop returns (`remote-gate.py:1403-1409` → `:1501`, sole writer at `:1552`).
**So the local verdict exists only if the client process survives the whole lane.** A controller that
is compacted, restarted, SIGKILLed or simply goes quiet leaves a run dir with a **frozen `heartbeat`**
and **nothing else** — which is byte-identical to a hung run except that the heartbeat stops.

| What you see locally | What it means |
|---|---|
| `heartbeat` advancing, `state=working`, `worker=present` | actually running |
| `heartbeat` FROZEN (mtime old), no `result.json`, no `lane.log`, empty `job.log` | **UNKNOWN — could be finished-uncollected OR dead** |

**Never conclude "the run died" from a frozen local heartbeat.** Ask the host:

```bash
HF=/home/vscode/vbpub-release-program-20261027/logs/host-sat-hosts.json
python3 scripts/netcup/runner/remote-gate.py --hosts-file "$HF" \
  --out-dir /home/vscode/controller/remote-gates status <run-id>
# -> "finished exit=0" + the lane's real timestamps
python3 scripts/netcup/runner/remote-gate.py --hosts-file "$HF" \
  --out-dir /home/vscode/controller/remote-gates collect <run-id>
# -> writes job.log, lane.log, artifacts/ and result.json  ("verdict PASS; exit_code 0")
```

`collect` works on a run the client abandoned, and it is the ONLY way to recover a verdict from one.
**A re-launch before `status` is a wasted 30-minute lane and can overwrite evidence.**

### The gate does NOT run on the host and does NOT run in this devcontainer

Re-learned 2026-12-22. The lane executes **inside the host's cockpit container**, and only the image
is on the host daemon:

- The rendered job runs `docker exec -u vscode "$COCKPIT" ... "$RG_BIN" ...` (`remote-gate.py:951`),
  so **the cockpit's own `run-gate` is the orchestrator** (`COCKPIT` = `mdt-cockpit-runner`,
  verified running on both gate hosts).
- It picks the first cockpit `run-gate` satisfying `RG_MIN` (`:1084-1090`); a run dir whose job says
  "no run-gate >= X in the cockpit" is a prereq miss, not a lane failure.
- The **suite** then runs in a `tester-unified:local` **container** the lane starts
  (`run-gate.root.toml:14`), so that image — not the cockpit venv — is what carries cli-extended.

**Consequences:**
1. **`docker image inspect` / `docker run` on THIS devcontainer is a claim about the LOCAL daemon
   only.** The gate hosts have their own daemons and their own image generations. Measured: this
   devcontainer had `tester-unified:local` = `sha256:7d917943` (cli-extended 0.8.1, built 2026-12-18)
   while **v1001 and r1002 both still had `sha256:1298266` (cli-extended 0.8.0, 2026-12-12)**.
   To check a host, ask the host (`scripts/controller/hx.sh <host> 'docker image inspect ...'`) or
   read the lane header, which prints `image ID sha256:... created ...` for the image it actually used.
2. **A version BUNDLED IN the image is not the version that RUNS.** The image carried run-gate 25.10.1
   while the executing CLI was 25.10.0 on both sides — the image's copy is a package, the orchestrator
   is the host/cockpit one. Do not call that a drift.
3. **To update the cockpit's tools, upgrade INSIDE the container, not on the host** (operator
   direction 2026-12-22). `/opt/mdt/venv` is an image layer (lost on recreate); `/home/vscode` is
   bind-mounted and persists. `/workspaces/vbpub` inside the cockpit is bind-mounted from
   `/home/runner/checkouts/vbpub`, which is **an empty shell (no `.git`)** — so a build from inside
   the cockpit needs the source shipped to it first.
4. **A local `pip install` of a new wheel version does not change what a finished lane was judged on.**
   The image is part of the verdict: quote the `image ID` from the lane header when comparing two runs.

**`hx.sh` is the one-liner for all host questions** — `scripts/controller/hx.sh <host-alias> '<cmd>'`
runs through the host table's api-check + remote guard, so it is the supported path and needs no
separate ssh invocation.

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

**What has to be green is the last commit that touches code — not "the final sha".**

A lane PASS must be bound to the **code head**: the newest commit that changes anything the
lane judges (product source, tests, build inputs). Commits after it that touch only reports,
docs or the backlog cannot move R0/R1, and chasing them is a regress with no fixed point —
the report that records the lane run moves the head, so "final" is never reached. This estate
has burned whole lane runs on that regress twice (2026-12-04, both chains; see the
`orient-pi` and `cmru` age-window reports).

So `DONE` requires:

1. A registered-lane PASS bound to the **code head**, verified from a FINISHED log's
   `run-gate.commit=` line (never a directory listing — lanes from other sessions share it).
2. The proof that nothing after it matters:
   `git diff --name-only <code-head>..HEAD -- <the lane's judged paths>` prints **nothing**.
   Quote that command and its empty output in the report.
3. The newest head actually judged, named in the HAND-BACK (the DONE message), not in the
   report file — a report cannot name the commit that contains it.

Anything short of those three is `PARTIAL`, naming the run id and the sha still owed.

A report MUST NOT tabulate a per-head lane history. State the code head and its binding once,
attach the docs-only proof, and stop: every added row about a later head is a row that
invalidates itself.

**Reviews bind to a named sha, not to a live worktree.** A reviewer is given an exact commit
and the material rendered from it (`render-*-review.sh <sha>`); a head that moves afterwards
cannot invalidate the review, because the reviewed code is frozen at the code head. This is
why the headline is "the code head" and not "HEAD".

### Project-specific traps

- **cmru:** `cmru tester-gate` refuses in the cockpit — it needs a Docker host it can
  resolve `dev-gates.slice` on, and in the pi bash namespace
  `$MDT_DOCKER_API_SOCKET`'s directory is empty while `/var/run/docker.sock` is absent.
  Bare `pytest` in the worktree also fails, for an unrelated reason:
  `cmru.process_guard.ProcessTreeUnavailable: cannot enumerate Linux /proc task directory
  for children: /proc/5/task`. Both are cockpit limits, not product failures. Use
  `remote-gate.sh … cmru r0-r1 <sha>`.

## 1a. Six proxies that have each been mistaken for the truth (measured 2026-12-22/23)

Every one of these cost a real cycle on 2026-12-22, and the common shape is: **a derived value is
cheap to read, so it gets read INSTEAD of the thing it is derived from.** Read the second column
before acting on the first.

| the proxy you will reach for | what is actually the authority |
|---|---|
| a container's `Up N minutes` | the work's OWN process: `docker exec <c> ps -eo pid,pcpu,etime,args`. Liveness = **CPU + a YOUNG child `etime`**. A container stays `Up` while its suite is dead. |
| assay's `--progress-heartbeat` / `command_running` ticks | **a pure time-based tick** (`assay/src/assay/cli.py:721`); it reads identically over a **DEAD child**. assay captures its child with `stdout=subprocess.PIPE` (`assay/runner.py:451-452`), so lane output can never reach a watchdog. |
| a remote run's local `heartbeat` file | the **HOST** (CTL-150, §1). A frozen heartbeat means "finished-uncollected OR dead", never "dead". |
| a lane/campaign summary line ("first failing test: coverage", `NO_MUTANTS`) | the lane's own **event stream** (`.assay/progress-*.jsonl`) and the verdict JSON. `NO_MUTANTS` from a shard that selected 0 candidates is "no work", not a failure. |
| a `ps … \| grep … \| head -N` listing | the COUNT. `head` truncates **oldest-first**, so the newest pid — the one you want — is exactly what falls off. `\| wc -l` first; if it exceeds N, you have not seen the item. |
| **a monitor filter that names only the TERMINAL events of a long phase** | the event that fires **INSIDE** it. Measured 2026-12-23: an R2 watch on `shard\|canary_attempt\|end\|verdict_written` delivered ZERO events in 30 min while the lane was healthy — R2's mid-phase event is **`candidate`**, one per judged mutant. Silence from a terminal-only filter is indistinguishable from a stall. |

**The observer itself demonstrated the rule mid-run**: `run-gate: WARNING profiling: daemon watch
reported lane 'ciu-gate' stalled: no progress-stream event for 316.8s (idle bound 300.0s) **while
cpu grew 29.8s over the trailing 30s**` — the daemon disproved its own stall verdict in the same
line. When a tool reports BOTH a proxy and the underlying measurement, believe the measurement.

**Before calling a long phase stalled, in this order:** the progress file's `mtime` and MAX
`elapsed_s` (is it still advancing?), then a **YOUNG child's CPU and `etime` inside the container**
(`docker exec <c> ps -eo pid,pcpu,etime,args`), and only then a stall claim. A 60 s heartbeat tick can
repeat the same `elapsed_s` value twice when two reads land inside one tick window — that is a TICK
artefact, not a freeze (measured 2026-12-23: 1048.792 -> 1108.793 -> 1168.794).

### A check phrased "if it reads X, stop" waves through a failure that reads Y

The R2 plan said: *if the observer reads `NO_MEASUREMENT`/`CGROUP_OBSERVATION_UNAVAILABLE`, stop*.
The lane failed with a THIRD string — `watch returned a malformed verdict — no profile recorded` —
so the check would have passed a campaign carrying no resource profile. **Gate on the ABSENCE of
a good signal, not the presence of one named bad one.** Concretely: grep the lane log for
`WARNING|profiling|stalled|no profile` unconditionally, and treat "no profile recorded" as a
failure whatever the surrounding wording.

### A LABEL or a NAME is not a BEHAVIOUR — check the layer that owns the claim

Three instances in one evening, all the same shape:

- `vbpub-truenas` reasoned from `kind = "assay"` **on the `ciu-gate` lane** to "an assay lane cannot
  be sharded", and told me my finding was wrong. The lane I sharded was `ciu`, and its own event
  stream proved it (`{"event":"shard","shard_count":8,"shard_index":1}` on a verdict whose `lane` is
  `ciu`). **It had checked a different object than the one under discussion.**
- I claimed run-gate's help advertised `--shard` as a pass-through while its parser refused it.
  `vbpub-agctl` refuted it in the tree: `SKILL.md:103` shows `--shard 1/3` in run-gate's **own** position,
  and `add_argument("--shard", …)` exists at `run_gate.py:23114`. **No run-gate defect** — the
  misleading text is `scripts/controller/remote-gate.sh:10-14`, our own front door.
- The real mechanism in that case was a **flag-name OWNERSHIP tuple**
  (`ASSAY_FORWARD_OWNED = ("--jobs", "--shard", "--merge-shards")`, `run_gate.py:15966`, refusal at
  `:16053-16057`) — lane-agnostic, fired before any lane was consulted. The label (`kind`) and the
  directory (`scripts/netcup/`) both pointed AWAY from the truth.

**The discipline that survives: before repeating a claim, find the statement in the layer that
OWNS it** — the `add_argument`, the config key, the event stream, the refusal message — not the
prose that describes it, the directory it lives in, or the label on it. This applies equally to a
peer's correction: **a correction can be measurably false; check its SUBJECT before acting on it.**

### Logs and evidence: `/tmp` is not durable

A release console in `/tmp` **vanished with its process** (2026-12-22), which made a killed run
look like a mystery for several minutes. Put a long job's console under the controller's state
directory (`.controller-state/<project>/logs/`), and copy a candidate's own
`logs/…/run-tests.log` OUT before `cmru abandon`, which deletes the worktree and its logs.

## 1a-bis. Choosing the run environment is a conscious decision: a Claude Agent-tool subagent is pinned to the parent's worktree

Measured 2026-12-26 (session nginx-mariadb-cx; AGC-89). A Claude Agent-tool subagent (every
subagent type, including a fork) **inherits the parent session's pinned worktree and cwd**. It
can READ any path, but the harness refuses writes and git outside that worktree: `Edit`/`Write`
of a file in another worktree returns `<tool_use_error> ... its writes are limited to that
folder`; `git -C <other worktree>` and `cd <other worktree> && git ...` return "This session is
isolated in the worktree <parent>, but this command runs git outside it"; `EnterWorktree`
accepts only `.claude/worktrees/` under the repository. The same happened to two consecutive
subagents for `/workspaces/vbpub/.worktrees/cmru-getpy-root` while the parent was pinned to
`/workspaces/vbpub/.worktrees/tls-edge-nginx-mariadb`.

**So the choice of run environment is a decision to take BEFORE dispatching, not something to
discover:** if the target directory is NOT the parent's own worktree (or the limitation is
known to apply), do not use an Agent-tool subagent — launch a tmux-session job IN that worktree:
`scripts/controller/h-claude-job.sh <worktree> <brief> <run> --detach` (Claude),
`scripts/controller/pi-impl.sh <worktree> <brief> <run> --report <abs>` (pi, the favoured Open
Design route), or `scripts/controller/codex-impl.sh <worktree> <brief> <run>`. A subagent stopped
by the controller resumes with `SendMessage` with its context intact, but its ENVIRONMENT is
unchanged by the resume — resuming it to work around a harness limitation is not a recovery.
The workarounds that did function for an already-misplaced subagent (Bash heredoc writes and
`patch -p1` into the target worktree; a `/tmp/<run>git.sh` wrapper that `cd`s into the target
and `exec git "$@"`, because the Bash-tool check reads the literal command text) are a fallback,
not the normal path. Recorded as AGC-89.

## 1b. Before any image build, pull or push: the Docker credential socket

**A dead `docker pull` with `error getting credentials - err: exit status 255` is not a
network or registry problem. It is a credential-generation mismatch, and one command fixes
it.** Measured 2026-12-13 after two aborted `cmru release mdt-cockpit` attempts and one
`tester-unified/build-image.sh` attempt, each failing at "Failed to pull base image".

The mechanism: in a VS Code devcontainer the Dev Containers **extension** writes
`"credsStore": "dev-containers-<generation>"` into the persisted `~/.docker/config.json`
when a window connects, and that helper is a shim that forwards over the socket in
`$REMOTE_CONTAINERS_IPC` to *that window's* server. Docker consults `credsStore` before the
config's own `auths`, and a failing helper makes the whole lookup fail — for a plain pull,
for every BuildKit base-image resolve, and for `docker login`'s attempt to *store* a login.

**When it becomes bad:** whenever your shell's `REMOTE_CONTAINERS_IPC` names a different
generation than `config.json` does. That is the normal state of a non-interactive agent
session: an interactive shell gets `eval "$(mdt-docker-auth env)"` from `profile.sh`, but a
pi/codex/tmux/CI session inherits whatever environment started it. Measured here: config
named generation `3190035c-…`, my shell carried `f82955fd-…`; with the env set to
`3190035c-…`, `docker pull` and `docker manifest inspect` (ghcr) worked immediately.

```bash
python3 mdt-cockpit/scripts/mdt-docker-auth.py check   # ok | env | failing | absent
eval "$(python3 mdt-cockpit/scripts/mdt-docker-auth.py env)"   # adopt the generation config.json names
python3 mdt-cockpit/scripts/mdt-docker-auth.py repair --source ~/.config/dockerhub/credentials.env
#   repair logs in through the store while it answers; if its socket is gone it detaches the
#   store (0600 backup) so the config's own auths are used. Docker Hub logins come from
#   ~/.config/dockerhub/credentials.env and are only needed when the registry mirror cannot serve.
```

Do this in the shell that will run the build, **before** the build: a release subprocess
inherits the environment it was started with, so fixing the env afterwards does not help the
run that is already going. The tool lives in `mdt-cockpit/scripts/` (it is not always on
`PATH` — `/usr/local/bin/mdt doctor` repeats its check). Rationale and rejected alternatives:
`mdt-cockpit/docs/DESIGN-GUIDE.md` "The editor's credential store, measured" and
`mdt-cockpit/docs/CONSUMERS.md` "Anonymous pulls from Docker Hub are limited…".

## 2. Live steering of a pi agent

`scripts/controller/pi-run-ctl.sh <run> state|steer|abort|compact [text|-]` writes into
`<runs-dir>/<run>.ctl/inbox/` and reads the answer from `.../results/`.

**It only works if the run was launched with `PI_TRANSPORT=rpc`, which is this estate's
default since 2026-12-16** (`.env.controller`; AGC-50). `print` remains as an explicit
opt-out and is DEPRECATED for dispatches. On a `print` run nothing owns a control directory,
and every action is refused with:

> `run <name> has no live control directory (<runs-dir>/<name>.ctl); nothing was queued`

**Read that message as "this run was launched print-transport", NOT as "this run is dead"**:
a `print` run is alive and working while it answers this (measured: 86 assistant turns,
221k tokens, 7 commits, still refused). In `print` mode the only levers are the prompt you
wrote and the worktree you can inspect — write the brief so it does not need steering, and
if it does, let it settle and prime a successor, or resume the same run name with rpc
(`pi-impl.sh <wt> <prompt> <name> resume <session-id>`, which keeps the run's records).
Steering a print run INTERACTIVELY in a tmux pane is NOT a substitute: `pi-ctl-launch.sh`
writes no run records at all, so the run identity does not exist there (AGC-50).

Exit status: 0 ran and ok; 2 refused before queueing (nothing queued); 3 driver answered
rejected/failed or disappeared; 4 no answer within `--wait` — the command **stays queued**
and may still run, so a later `state` observes its effect.

### Steering only lands when a TOOL CALL RETURNS (measured 2026-12-22, L2 run)

`state` reporting `pendingMessageCount: 1` with `isStreaming: true` means the steer is queued
and **invisible to the model until its current tool call finishes**. A run inside a long call is
therefore steer-immune, and this is indistinguishable from a stall if you read the counters.

**The `.live` counters are NOT a liveness signal** — the DRIVER writes them, so they move (or
freeze) independently of model output. `latest_total_tokens` / `assistant_turns` / `toolCalls`
can sit unchanged for 25 minutes while the model is fine. The real signal is the **event
stream** (`<run>.jsonl`): filter out every `"command": "get_state"|"get_session_stats"` line —
your own probes — and read the tail. A last genuine event of
`tool_execution_start … "timeout":3600` with no matching `tool_execution_end` is a **blocked
call, not a dead run**.

**The specific trap: `cmd | tail -N` in a long-running bash call.** `tail` cannot exit until its
writer closes, so a remote-gate client that outlives its lane (its run dir may already hold
`result.json` while the client lingers) holds the call for its full `timeout`. Measured here: a
lane had PASSED at 15:37:37Z and the implementer was still blocked on `remote-gate.sh … | tail -25`
from before that. When the call finally returned, the queued steer was delivered within the same
sample and the counters jumped `112344 → 126579` / turns `33 → 40`.

Diagnose with, in this order:
```bash
scripts/controller/pi-run-ctl.sh --wait 5 <run> state     # note pendingMessageCount + isStreaming
grep -v '"command": "get_state"\|get_session_stats' "$RUNS/<run>.jsonl" | tail -2
pgrep -af '<the command from that tool_execution_start>'   # is a client still holding a slot?
scripts/controller/remote-gate.sh status --occupancy <host>
```
A slot shown HELD whose recorded pid is gone is a stale record, not a live lane (the record is
advisory and compared against the flock). Prefer firing a monitor on **token movement** rather
than on elapsed time, and never conclude "working" from `.live` alone.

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

Thresholds come from the typed `context.worker.soft_tokens`/`context.worker.hard_tokens`
(shipped `220000`/`252000` in `agctl/src/agctl/controller.defaults.toml`; the
`context-policy.json` that used to hold them is RETIRED, Step 7C C1) and reach the agent
as `[context] … of 328k used` notes appended to tool results.

## 4. Brief hygiene (why runs stall or thrash)

- A pi brief needs **numbered subtasks that are declared the yield boundaries**. Without
  them the yield block has nothing to fire at and the run stops mid-task.
- A pi brief needs a **start-priming list** of `file:line` pointers. Measured: a primed
  successor made its first edit at ~7 tool calls; an unprimed one spent 60 one-call turns
  reading single `sed` ranges.
- **That orientation estimate is measured by the estate's own tool**, offline and
  stdlib-only: `python3 nyxloom/tools/jsonl-metrics.py orient <run.jsonl>` prints
  calls, ~tokens and classified files before the first recognized file write.
  Auto-detection recognizes Claude `assistant`/`user` message envelopes and a
  supported Pi run-only record in the first 16 lines. A stored Pi session,
  unsupported Pi version, or unrecognized JSONL shape is refused; compaction
  records alone do not identify a Pi run because stored sessions can contain them.
  `orient-pi` selects the Pi reader for a supported version-3 run stream.
  The pi engine pairs each call by `toolCallId`, measures its `tool_execution_end`
  result, ignores cumulative `tool_execution_update`/`message_update` snapshots, and
  reports unknown record types, incomplete pairs and unclassified paths. Common Bash
  writes end the boundary, but that command scan is heuristic: arbitrary programs can
  write in ways it cannot recognize, so the output does not claim a complete boundary
  when Bash calls are present.
- Claude `jsonl-metrics.py` call indices count each safe `message.id` once
  when at least one copy has a timezone-qualified timestamp and a recognized
  token dimension. The index uses the first qualified copy's timestamp, even
  when the deduplicated representative itself has a missing, invalid, or naive
  timestamp. Conflicting or unidentified usage rows are omitted; tool blocks
  from all copies of a message share its unique call index. A copy with a
  missing, invalid, or naive timestamp contributes no call or tool index only
  when no other copy of the same `message.id` has a qualified timestamp.
  `jsonl-metrics.py` indexes conversation rows including sidechains;
  session-family extraction filters sidechain rows when primary-thread rows
  exist, so mixed transcripts can have different call totals.
  Readset, orientation, and boundary outputs do not currently report an
  excluded-row count.
- `pi-impl.sh` appends `implementer-prompt-rules.md` (which carries the batching rule) and
  the yield block. It does **not** append `implementer-run-and-selfcheck-block.md` — the
  caller must. Rendered, with the package's own project and lanes.
- **A successor's prompt, beyond the primed brief:** the wrapper appends its blocks on
  every launch, so re-appending them duplicates. Give it, in order: the successor head
  (rendered from `scripts/controller/implementer-successor-block.md`), the original brief,
  the run-and-selfcheck block (rendered `@PROJECT@`/`@LANES@`), the predecessor's
  check-primed brief, and an **amendment** that supersedes rather than repeats. Check the
  rendered prompt for residual `@PLACEHOLDER@` tokens and for the right lanes before you
  launch — a `@LANES@` that renders as the 3-hour lane by accident costs the run half a
  session. The priming brief is gated once, before launch:
  `python3 -I .controller-state/platform/briefs/e021-pi-measure.py check-prime <priming-brief>`
  must print `PRIME OK`.
- Mid-flight steering is impossible on a `print`-transport run (section 2), so a
  mid-chain fact goes into the **decisions file** the successor is told to read, not into
  a message the running agent will never see.
- **The implementer self-reviews before DONE**, and you do not have to ask for it:
  `pi-impl.sh` appends `implementer-prompt-rules.md` to every implementer prompt and that
  text carries the step (whole-diff read, reachability, "does each new test fail when its
  behaviour is reverted", message/doc accuracy, unintended changes → fix → lane again →
  report what it fixed and what it left). It is not in the brief on purpose, so a brief
  cannot omit it. The independent review you order afterwards still runs: tell it the
  implementer's self-review outcome, and do not let it or the report treat the self-review
  as a substitute.
- Red-first applies to your own tests: one lane run proves the test fails for the reason
  it names before the fix exists.

## 5. Guest VMs and the CoW estate — intent, not inventory

Hints, deliberately general. Numbers and host names change; the intent does not.

- **Raw base + reflink is the intended mechanism.** Guest disks are reflink copies of a base in
  `downloads/vm-images/`, which only works when the resolved `vm-images` and `vm-lab` paths sit on
  **btrfs**. The checkout is on ext4; the CoW area is not. If you measure the checkout's filesystem
  and conclude "no reflink", you measured the wrong volume — resolve paths through `cowtree`
  (`libraries/cowtree/repo-path NAME`) rather than reading a path literal. `qcow2` is the portability
  and fetched-image case, not the default.
- **Guests are a background-tier workload.** They belong in `dev-background` / `dev-gates`, never in
  `dev-interactive` (that tier is the devcontainer/IDE). `--cgroup-parent` is the control.
- **Overcommit is intended; paging is the answer.** Tiers are sized so their sum exceeds RAM on
  purpose. Do not read a slice `MemoryMax` as a budget you must fit inside. The only stop signal is
  memory PSI `full`; a host with low free RAM and healthy PSI is working as designed.
- **`MemoryLow`/`MemoryMin` are floors, and floors hoard.** On a host whose tier is idle (a
  dedicated test host with no IDE attached) a generous floor quietly reserves RAM that productive
  work could have. Keep floors token-sized unless something is actually contended.
- **`vm-lab` needs exactly one host-side cgroup collector before any cockpit-mode guest can start.**
  The collector is classified by Docker label `io.vbpub.hostctx=1`, and its host `/sys/fs/cgroup`
  and system D-Bus mounts must be read-only. Missing, duplicate, or writable labelled collectors
  are refused. Treat absence as an unmet precondition and configure the existing collector with
  the label; do not create a second collector.
- **Host setup is declarative and rendered; do not hand-edit rendered units.** Config lives in
  `/etc/mdt/host-setup.env`; the units say so in their own header. Re-run the installer to re-render,
  and verify the result by reading the value **back from the kernel** (`systemctl show <slice>`) — the
  config file agreeing with itself proves nothing.
- **`install.sh` refuses an incomplete checkout** (it needs `mdt-cockpit/` plus the tools beside it).
  Ship tracked files (`git archive`), not a working tree: those directories carry large ignored bulk.
