# Controller toolkit consumers

## Set up local configuration

From a vbpub checkout, copy the examples and set permissions:

```bash
mkdir -p "$HOME/controller"
cp scripts/controller/.env.controller.local.example "$HOME/controller/.env.controller.local"
cp scripts/controller/hosts.local.json.example "$HOME/controller/hosts.local.json"
chmod 600 "$HOME/controller/.env.controller.local" "$HOME/controller/hosts.local.json"
```

Edit the local files. Replace every host-table placeholder with an accepted
remote-gate alias, SSH argv, remote guard, provider identity command (the table
requires one; the provider API check only RUNS when
`CONTROLLER_HOST_API_CHECK_REQUIRED` is on, default off), and `project|lane` assignment. A lane value must have exactly one `|`, with both
sides non-empty. For example:

```json
{"queue_lanes":["pwmcp|r1","scripts/netcup|suite"]}
```

Set `CONTROLLER_REPO` if you install the queue outside the checkout. Keep keys
and provider tokens in their supported local credential stores. The local
configuration file accepts blank/comment lines and one `NAME=value` assignment
per line; any line the loader cannot interpret refuses configuration loading
with its file and line rather than continuing on defaults. See
[configuration details](CONFIGURATION.md) and the
[queue validation design](DESIGN-GUIDE.md#queue-lane-validation).

## Start a project controller

From the repository root, start a FRESH controller conversation bound to a topic;
the topic persistence (STATE from the packaged skeleton, PRIME rendered from the
generic template when absent) and session registration are created automatically,
then read the slices the new topic will receive:

```bash
scripts/controller/ctl start --topic wp-aio --account anthropic:subscription
scripts/controller/resume-read.sh wp-aio
```

`ctl resume --topic wp-aio` continues the SAME recorded conversation instead.
The start verb reports each Claude-compatible label's current login status and
launches only when the selected account is confirmed logged in. Anthropic accounts
are checked with `claude auth status --json` against the registered config home;
if that command reports `loggedIn: false` (or cannot answer), creation is
refused. Open Design gateway labels show `login: unknown` and are refused: the
local account/key readers do not prove the gateway accepts a session now. Use
an Anthropic label only when the status output says `login: logged in`. Copy the
final launch line to start the Claude pane. It carries the state root into both
the reader and SessionStart hook, and the topic (`CTX_TOPIC=<project>`) into the
pane, so the hook permits this role's own `<state>/<project>/plan.yaml` instead
of main's. If you pass `--state-dir`, use the printed launch environment when
reading from another working directory.

See the [design rationale](DESIGN-GUIDE.md#derive-project-controller-roles-from-state)
for why a readable on-disk `STATE.md`, rather than a maintained name list,
registers a role.

## Keep a configured prompt cache warm

From the repository root, start the shared watcher detached; it serves the named interactive controller panes and
uses their newest assistant record to select the route policy:

```bash
setsid nohup scripts/controller/ctl-keepalive.sh >/dev/null 2>&1 &
```

The watcher only pings inside the observed safe-age window in the typed controller configuration (`context.keepalive.observed` in `agctl/src/agctl/controller.defaults.toml`; the JSON file it used to live in is RETIRED, Step 7C C1) and still
requires the pane to be idle with an empty input box. `promptCacheRequested` is a requested lower bound, not a
lifetime. A real assistant record carries no `provider` field, so the route is matched by `requestedModel` and arms
only when exactly one provider claims that model; an explicit provider is looked up exactly, and two claimants are
`unknown`. An unmeasured or ambiguous model is deliberately not armed: the log says
`ttl unknown; keepalive not armed for this route`. To add a route, measure its safe ping age, then add its exact
provider/model observation, response-anchor margin and window to the committed policy and run the controller suite;
never derive the observed age from `promptCacheRequested`. See the
[cache-age design](DESIGN-GUIDE.md#keepalive-age-uses-the-observed-route-policy).

## Prune STATE sections

From the repository root, preview caller-selected whole sections, inspect the receipt, then copy its
`plan:` id into the apply call. The plan id refuses if the file, cap, decision
snapshot, selectors, or replacement pointers changed between calls:

```bash
state_dir="$PWD/.controller-state/wp-aio"
selectors=(heading-ts:2026-12-14T09:12Z superseded-by:CTL-143)
plan=$(scripts/controller/ctl state prune --state-dir "$state_dir" --plan "${selectors[@]}") || exit
printf '%s\n' "$plan"  # inspect before/after, removed bytes, and any remaining overage
plan_id=$(awk '/^plan: sha256:/ { sub(/^plan: /, ""); id=$0 } END { print id }' <<<"$plan")
[[ $plan_id =~ ^sha256:[0-9a-f]{64}$ ]] || exit 2
read -r -p 'Apply this exact receipt? [y/N] ' answer
[[ $answer == y ]] || exit 0
scripts/controller/ctl state prune --state-dir "$state_dir" --apply "$plan_id" "${selectors[@]}"
```

Other selector forms are `marker-prefix:<literal line prefix>` and
`exact-file:<path-to-a-quoted-whole-section>`. If a selected section carries
the newest state or an unrecorded binding decision, name the replacement
explicitly with `--replace-pointer <selector> <one-line-pointer>` on both calls.
For the rotation marker, quote its exact line with `exact-file:` and supply a
replacement line beginning `# Sections above this line were rotated to `.
The verb never drops a rotation pointer without replacing it, never chooses a
section because of the cap, and can leave the file over cap. See the
[design guide](DESIGN-GUIDE.md#planned-multipart-state-pruning).

## Run one lane on a remote gate worker

From the repository root, replace the host alias, project directory and lane
with values from your local host table and the project's `run-gate.toml`; the
commit below pins the current checkout:

```bash
host_alias='configured-host-alias'
project_dir='project-directory'
lane='declared-lane'
commit=$(git rev-parse HEAD)
if scripts/controller/remote-gate.sh "$host_alias" "$project_dir" "$lane" "$commit"; then
  echo 'remote gate passed'
else
  rc=$?
  printf 'remote gate failed (exit %s)\n' "$rc" >&2
fi
```

A created run record is successful only when the wrapper pinned a PASS for this
lane (or exact shard) and verified the host checkout at the requested commit.
Missing or unrecognized verdict evidence is non-zero; an unbound PASS is exit
3, and an unknown-lane refusal is exit 2. See the [remote-gate feature and
exit-code map](../README.md#run-one-lane-on-a-remote-gate-worker) and its
[design rationale](DESIGN-GUIDE.md#why-remote-gate-requires-a-pinned-bound-pass).

Exit 79 means a LIVE run of this lane already exists in this project directory,
and a second launch would have followed it instead of starting its own:

```bash
scripts/controller/remote-gate.sh "$host_alias" "$project_dir" "$lane" "$commit" || {
  rc=$?
  [[ $rc != 79 ]] || echo 'this lane is already running: wait, or pass --adopt to share that run'
}
```

While it runs, the same directory carries the run's liveness record, so "still
working" is a fact you can read instead of a guess:

```bash
out=${CONTROLLER_REMOTE_OUT:-$CONTROLLER_HOME/remote-gates}
cat "$out/<run>/heartbeat"     # state=working|stalled|absent|unreachable, phase, reads, unchanged
```

`state=unreachable` is not `state=stalled`: the first says this client could not
read the host, the second says the worker's own heartbeat stopped advancing.
Admission weighs measured CPU demand, so an unmeasured lane prints
`cpu unmeasured (...)` and tells you to record it with `run-gate footprint
<lane> --write`. See the [design
rationale](DESIGN-GUIDE.md#why-admission-weighs-measured-cpu-and-why-a-duplicate-is-refused).
## Check whether a gate host has room, before launching

```bash
scripts/controller/remote-gate.sh status --occupancy configured-host-alias
```

Read-only and safe to run while lanes are live: it takes no slot. The slot lines
say `HELD` (with the holder's `pid`, `run`, `weight`, `started_utc` and
`controller_home`) or `FREE`; `FREE STALE-RECORD` means a holder record survived
a free flock (a writer that was killed before its release) and the slot is
actually free. Use this verb -- or `ctl gate-slots` -- and never an mtime or
`/proc/locks`. See the [feature](../README.md#who-holds-a-gate-host-right-now) and
the [design rationale](DESIGN-GUIDE.md#admission-occupancy-is-a-record-not-an-inference-from-an-mtime).

```bash
# a scripted gate of "is there room for one ordinary lane?"
if scripts/controller/remote-gate.sh status --occupancy configured-host-alias | grep -q '^configured-host-alias slot[0-9]*: FREE'; then
  echo 'at least one slot is free'
fi
```

## Run and check an implementation job

Use an absolute prompt and report path, then check the completed run against
the exact worktree:

```bash
CONTROLLER_HOME="$HOME/controller" CODEX_ROUTE=luna \
  scripts/controller/codex-impl.sh \
  /path/to/worktree /absolute/path/to/brief.md example-run

scripts/controller/job-check.sh \
  example-run /path/to/worktree luna /absolute/path/to/report.md
```

`job-check.sh` reads `CONTROLLER_HOME`, verifies the child exit marker and
report HEAD, final-head gate log and route trailer across every commit in the
worktree's configured base range, including merges. Gate logs are read from
`CONTROLLER_LOGS_DIR` (default `$CONTROLLER_HOME/logs`); the last lane verdict
in a bound log must be `PASS`. It reports a trailing pending wait as MID-WAIT,
including “I am continuing to wait,” while quoted or historical wait mentions
in a completed close are allowed. Use `any` when the run
intentionally accepts the prototype's supported Codex or Claude trailers;
multiple recognized trailers on one commit are allowed and reported as `INFO`.
A usage-limit failure is reported with its parsed retry time instead of being
masked by pending-wait text. Both `3:46 PM` and
`Nov 17th, 2026 12:59 AM` retry forms are accepted; the latter is printed
verbatim because no timezone is supplied in the message.

When a dead wrapper leaves a Run-Gate container for a later invocation to
collect, pass the report path normally. `job-check.sh` can bind the collection
log only when it names one container containing the current head's
eight-character prefix, an earlier log has the full `run-gate.commit` label on
the same line as that container name, and the report names the container. A
missing report, missing label, wrong commit label, or container without the
head prefix leaves the gate evidence red. A
missing `.done` marker is read from the run name's owner record rather than
assumed: a live owner prints `RUNNING (no .done)` with its pid, a dead one prints
`DIED (wrapper pid <pid> gone, no .done)` and exits nonzero so the controller can
relaunch, a name that was claimed but never started (a launch refused after the
claim) prints `NOT-STARTED` and exits nonzero, and a name no wrapper ever owned
says `owner record: none`. `RUNNING`
never means the child completed; read the wrapper's `.done` marker for its exit
status.

A `DIED` line also prints what a relaunch needs when the wrapper died early:

```text
DIED (wrapper pid 8451 gone, no .done)
thread: 8f2c1d04 (recovered from my-run.jsonl; the wrapper died before writing .thread)
resume: .../codex-impl.sh /path/to/worktree <prompt-file> my-run resume 8f2c1d04
```

`thread: none` means the stream carried no id — start a fresh run instead of
inventing one. If a run still has a `.live`, `job-status.sh` says
`wrapper-dead-agent-alive agent=<pid> tool=<pid>` when the wrapper died but the
agent it started is still working: that agent (or its tool) is what to stop, not
the dead wrapper's pid. See the
[design guide](DESIGN-GUIDE.md#job-check-compatibility) for the checks.

A Codex run derives `.last.txt` from the last completed `agent_message` item in
that invocation's stream, on every exec path. No final assistant text means no
`.last.txt`, rather than an older file. The run states its own outcome in
`.done` as `EXIT=<n> OUTCOME=CODE-EXIT AUTORESUME=<k> EFFORT=<value>`; the
Codex stream carries no pi stop reasons, so the child's exit status is the one
fact the wrapper can state. `EFFORT` is Codex-only; Pi records no thinking level in its `.done` marker.
A resume of an existing run name removes the
previous invocation's marker before its child starts, so a reader never reports
an older resume's exit while the new one works, and a wrapper refused before
the child launches writes no marker.

## Run Pi on Open Design

`deepseek-pi` is the favored Pi route and alternates the two available Open
Design accounts. Pin with `deepseek-pi-volker` or `deepseek-pi-github2`. The
wrapper loads the selected key environment variable by sourcing
`$HOME/.env.ai`; Pi provider definitions stay in the operator-owned
`$HOME/.pi/agent/models.json`. Set `PI_MODEL`, `PI_THINKING`, or
`PI_SESSION_DIR` in the local controller environment to override the defaults.

Start the wrapper detached with an absolute prompt path:

```bash
nohup env CONTROLLER_HOME="$HOME/controller" PI_ROUTE=deepseek-pi \
  scripts/controller/pi-impl.sh \
  /path/to/worktree /absolute/path/to/brief.md pi-run \
  --report /absolute/path/to/report.md \
  > "$HOME/controller/logs/pi-run.launch.log" 2>&1 < /dev/null &
```

The `--report` path (or `PI_REPORT`) is the brief's report file. Naming it lets
the wrapper tell `OUTCOME=NO-REPORT` from a real `OUTCOME=SUCCESS`; leaving it
out skips that one check.

A run name carries one run: the wrapper takes an exclusive lock on
`<runs-dir>/<name>.lock` before writing anything and refuses a second
invocation of the same name (or a `resume` of it) with exit 2, naming the live
owner's pid:

```text
controller: run name 'pi-run' is already owned by pid 12345 (started 2026-11-16T10:00:00Z)
  one run name carries one run: wait for that wrapper, use a different run name, or retire the owner's records explicitly (CONTROLLER_RUN_FORCE=1, refused while an owner is alive)
```

`CONTROLLER_RUN_FORCE=1` only works for a DEAD owner: it moves the whole record
set to `retired/<run>/<utc-stamp>/` (with `PREVIOUS-OWNER.txt`) and starts
fresh, so a deliberate restart never destroys the previous run's evidence.

Every pi launch keeps the **PATH signal shims** (see the
[design rationale](DESIGN-GUIDE.md#why-the-pi-signal-guard-is-mechanical-not-advisory)):
`pi-impl.sh` puts `pi-shims/` first on the agent's `PATH`, so `pkill` and
`killall` refuse with `pi-shim: refused <name>` and exit 126, and `pgrep` with a
signal argument refuses the same way while plain `pgrep` still works. In
implementer mode, while the tracked guard assets are unchanged, the launcher
runs every bash command in a fresh user and PID namespace. This prevents
accidental signal commands through that path; it is not tamper-resistant
against a same-user agent that edits the guard files (CTL-65). Details and
limits follow below. A launch can be
**refused with exit 2 before pi starts**, naming a shim misconfiguration:

```text
pi signal guard is incomplete: …/scripts/controller/pi-shims/pkill is missing or not executable
pi signal guard cannot be enforced: …/bin/pkill shadows the shim
pi signal guard cannot be enforced: PI_CODING_AGENT_DIR must be an absolute path or start with ~/ (got 'agents/pi')
```

The first means the kit is incomplete (a shim does not resolve or is not
executable): reinstall or restore `scripts/controller/pi-shims/` (all three
files, mode 100755). The second means a `pkill`/`killall`/`pgrep` sits in pi's
**own** managed-bin directory (`$PI_CODING_AGENT_DIR/bin`; a leading `~/` in
that value is expanded against `$HOME` the way pi expands it, and a value that
is relative is refused rather than guessed at, because pi would join it to its
own working directory), which pi puts ahead of the guard: remove that file, or
move it out of the way. Both refusals happen before the run name is claimed, so
a refused launch leaves no `.done`, no `.lock` owner record and no evidence
that would refuse the retry.

An agent that meets a shim refusal must not work around it: never use
`pkill`/`killall` by pattern in a shared devcontainer. The shims still do not
cover absolute command paths or a script that resets `PATH`. With guard assets
unchanged, the namespace blocks the current command's signal attempts to outer
PIDs; it does not stop a same-user agent from changing those assets for a later
command (CTL-65).

### Restart a pi sub-controller whose tmux session already exists

Quit pi in its pane (Ctrl-D, or `/quit`), then start it again from the operator's own shell —
the session name is NOT a refusal any more:

```bash
scripts/controller/pi-ctl-launch.sh hostobs                 # a new window in the existing session
tmux kill-session -t vbpub-hostobs                          # only if you want the old windows gone first
PI_CTL_PIDNS=off scripts/controller/pi-ctl-launch.sh hostobs # same, with model bash unsandboxed
```

The launcher prints one of two lines on stderr — `added-window-to-existing-session` (the role's
windows and your current window stay where they are, pi runs in a new detached window) or
`created-session`. A running pi is still refused, by its kernel lock, and the message names the
lock: `controller <role> already has a live session lock`. That line means a pi is alive for the
role, not that a window exists — `tmux kill-session` while a pi holds the lock does not make a
second launch possible; quit the pi first.

The commands above belong in the operator's shell, never in an agent's Bash tool: the controller
sandbox puts an ephemeral tmpfs over the tmux socket directory, so no tmux client inside a tool
call can reach the server that owns `vbpub-<role>`. A pi window that exits before the extension
signals `session_start` is reported as `exited before signalling extension session_start` (a
pane error, look at its output) and is distinct from `did not signal ... within N seconds` (a
slow provider handshake, raise `PI_CTL_STARTUP_TIMEOUT_SECONDS`). Either way the saved session id
is left unchanged, so the next launch resumes the same conversation.

### Yielding a pi implementer to a successor

The prompt of every `deepseek-pi` implementer already carries the voluntary-yield
rule: `pi-impl.sh` appends the tracked `implementer-yield-block.md` (experiment
E-021), rendered for that run, and applies the two thresholds `E021_SOFT` and
`E021_HARD`, whose default is the typed `context.worker.soft_tokens`/`context.worker.hard_tokens`
in `agctl/src/agctl/controller.defaults.toml` (an exported variable wins; the `context-policy.json`
that used to hold them is RETIRED, Step 7C C1). Nothing needs to be pasted,
and a launch with a missing block file, an unusable typed configuration or an unusable
threshold pair is refused
with exit 2. When a run yields, `.done` reads `OUTCOME=NO-REPORT` or
`UNCOMMITTED` and the last line of `<run>.last.txt` starts `YIELD run=`: that is
the expected shape, not a failure. The successor command, the priming-brief
secret check, the 3-yield chain cap, the STALL-only stop backstop, the start
check and ~50-tool-call digest, and the review-brief rules (no turn cap, narrow
questions answered in plain text as they are confirmed, a verbatim "Beyond the
questions" block) are in
[`BRIEF-TEMPLATE.md`](../BRIEF-TEMPLATE.md) section 9; the rationale is in the
[design guide](DESIGN-GUIDE.md#why-the-yield-rule-is-appended-by-the-wrapper-not-pasted-by-the-controller).

### Run mode: implementer or review

Every launch runs under a **run mode**; it is the wrapper's own switch, not a
caller convention (see the
[design rationale](DESIGN-GUIDE.md#why-a-review-mode-is-the-wrappers-own-switch-and-sticky)).

```bash
# implementer (the default): pi's own tool set, plus the fixed rule paragraph
scripts/controller/pi-impl.sh /path/to/worktree /absolute/path/brief.md pi-run

# review: the read-only tool set, no execution at all
PI_RUN_MODE=review scripts/controller/pi-impl.sh \
  /path/to/worktree /absolute/path/review-brief.md pi-review-run
```

In `review` mode the wrapper puts the read-only set from `scripts/controller/pi-review-argv`
(`--tools read,grep,find,ls`, `--exclude-tools mcp__*`, `--no-extensions`, `--no-mcp`)
in its OWN argv, so the first launch, a manual `resume` and every automatic
continuation carry it, and every prompt gets `review-prompt-rules.md` (execute
nothing). The mode is recorded as `<runs-dir>/<run>.mode` and
`<runs-dir>/session-modes/<session-id>`; a resume records its known ID before
invoking pi, while a first launch records it after pi returns with the ID. A resume requires
an exact id in a session-mode record, a `.thread`, or a session event in the
bounded 64 KiB head of a run stream; this finds a running or stopped first
review before its `.thread` or session-mode record exists. Forced name reuse
persists the previous session mode before retiring its `.thread` and `.jsonl`.
The mode is **sticky across run names**:

```text
run name pi-review-run was started as a REVIEW and cannot be resumed in implementer mode
  …/runs/pi-review-run.mode records 'review': a review's session never gets a shell or a writer, so the mode is sticky
```

Resume it with `PI_RUN_MODE=review`, or with no `PI_RUN_MODE` at all and the
record decides. The wrapper also scans `<runs-dir>/*.thread` and the bounded
heads of `<runs-dir>/*.jsonl` for exact matches to the resumed session id, then
reads those run names' mode records and review material. Any review record
forces review;
an explicit implementer request is refused before the new name is claimed when
its review record is already visible, and the name is re-read after claim. Resume
ids must match recorded ids exactly; prefixes and ids ending `.jsonl` are
refused. The
session record is locked and monotonic, so it cannot be changed back to
`implementer`. The reverse direction is allowed: an implementer name or session
may be resumed as a review, and its records then become `review`. An unreadable
or invalid record is refused rather than guessed, and a name that carries a
legacy `<run>.review/` directory or current `<run>.review-d/` material directory
but no mode record is resumed as a review. A regular `<run>.review` file is the
receipt, not material evidence; a symlink at either spelling is an anomaly and
is never trusted. For a run's receipt state, use the shell reader rather than
inferring from `.done`:

```bash
scripts/controller/job-status.sh pi-review-run
```

A pre-existing implementer session without review evidence resumes unchanged.

In `review` mode a caller's `PI_EXTRA_ARGS` is refused (exit 2) instead of
merged: any element at all, and every spelling pi accepts for tools
(`--tools`/`-t`, `--exclude-tools`/`-xt`, `--no-tools`/`-nt`,
`--no-builtin-tools`/`-nbt`), extensions (`--extension`/`-e`,
`--no-extensions`/`-ne`), MCP (`--no-mcp`), skills (`--skill`,
`--no-skills`/`-ns`), prompt templates (`--prompt-template`,
`--no-prompt-templates`/`-np`) and project trust (`--approve`/`-a`,
`--no-approve`/`-na`) is refused by name. A caller who exported the old
`PI_EXTRA_ARGS` review seam gets that refusal and should drop the export.

Every launch also needs its mode's rule file (`implementer-prompt-rules.md` or
`review-prompt-rules.md`) beside the wrapper; a missing one refuses the launch.

**Implementer bash runs in a user and PID namespace.** `pi-impl.sh` explicitly
loads `pi-pidns-extension.js` with `--no-extensions -e` for every first launch,
resume, and automatic continuation. The extension replaces the built-in bash
tool and routes user `!`/`!!` commands through `pi-pidns-bash`. The launcher
refuses extension-control values in implementer `PI_EXTRA_ARGS`, writes no
settings files, and probes `pi-pidns-bash -c true` before claiming the run name.
If the extension or wrapper is missing, or bwrap or namespace setup is
unavailable, pi does not start.
Worktree `.pi/settings.json` extension and `shellPath` values cannot replace
the explicitly selected extension.

With the tracked guard assets unchanged, the PID namespace prevents the current
bash command from addressing outer processes by PID. A same-user agent can edit
those assets and change how a later command starts (CTL-65). `/proc` is left as
the host procfs because `--proc /proc` is unavailable in the
supported container, so listings show outer PIDs and `/proc/$$` does not match
`$$`. PID 1 inside is bwrap, so `kill -0 1` succeeds by design. `sudo` fails
inside, and background jobs end with their command. The mount namespace is not a
filesystem sandbox: file writes, network access, and other Unix sockets remain
available. The wrapper hides the tmux socket directory and `/run/docker-api`,
unsets `TMUX`, `TMUX_PANE`, and `DOCKER_HOST`, and covers an existing
`/var/run/docker.sock` or `DOCKER_HOST=unix://` socket outside
`/run/docker-api`. The prompt still forbids shell experiments in the shared
devcontainer; that shell is not guarded. Review mode remains tool-set
enforcement, not a sandbox, and its `read` tool remains unconfined.

Read the `.done` marker's outcome word before deciding what to do next:

| `.done` outcome | What to do |
|---|---|
| `SUCCESS` | Read the report, then review on another route. |
| `EMPTY-COMPLETION` | An intermediate word: pi stopped with no text and no tool call, so the wrapper continues the same session itself and records the next outcome. It stays in the marker only when `PI_EMPTY_RETRY_LIMIT=0`. |
| `EMPTY-COMPLETION-RETRIES-EXHAUSTED` | Two continuations of the same session also ended empty. Read `<run>.events`, then decide: resume again with a concrete instruction, or restart deliberately (a fresh session costs about an hour of re-orientation). |
| `UNCOMMITTED` | The work is real but not committed. Inspect the worktree and commit, or resume for the finish. |
| `NO-REPORT` | The work may be done but the report is missing. Resume and ask for the report, or write it from the review. |
| `USAGE-LIMIT` | Wait for the reset recorded in the account state, then `resume-usage-limited.sh`. |
| `TOOL-CALL-NO-TEXT` | The run ended on a tool call and said nothing: inspect the worktree and the last tool output, then resume with a concrete instruction or restart. A message with text **and** a trailing tool call is `SUCCESS` instead (see the row above), so this row is never the one to use for it. |
| `CONTEXT-FULL` | The context window filled; the work is intact. Start a FRESH successor session seeded from the run's forward-oriented state file: continuing a full context cannot succeed, and a fresh session costs about an hour of re-orientation, so this is the controller's decision. |
| `CONTEXT-BLOCKED` | The context guard ended a run that kept calling blocked tools after the forced yield. The work is unfinished: check the worktree and `<run>.prime.md`, then start a fresh successor. |
| `ERROR` / `INCOMPLETE` | Read `<run>.err` and the stream's last events before deciding. |

Check the stream, exit code, and account outcome with the route that was
selected, then inspect current run/stall status:

```bash
scripts/controller/job-check.sh pi-run /path/to/worktree deepseek-pi
scripts/controller/job-status.sh pi-run
scripts/controller/ctl-status.sh
```

`job-status.sh` is the liveness read for an ACTIVE run (the controller's
Monitor polls it instead of watching for `.done`). One line per run, with
`STALLED` when the wrapper is alive but no pi event arrived within
`JOB_STATUS_STALL_SECONDS` (default 600), `LONG-TOOL` when one tool call has been
in flight past `JOB_STATUS_HUNG_TOOL_SECONDS` (default 1800) while the run still
shows progress evidence, and `HUNG-TOOL` for the same age with no progress
evidence. Long tool calls are reported, never killed; the thresholds only
choose the word. Progress is read from SURVIVING processes (the same pid and
kernel start ticks in both readings), so a tool that only churns its process set
(`make -j` workers, per-test subprocesses) is not progress and does not reset
the quiet clock — it reads `HUNG-TOOL` at the threshold, while a survivor that
burns CPU keeps the row at `LONG-TOOL`. Evidence the sidecar could not read is
not evidence: a tick that cannot see the tool's subtree carries the previous
epoch forward as UNMEASURED, and an epoch from before the call started is
published as null, so that row prints `progress=- progress-why=unread` and the
weaker word (`LONG-TOOL`).

A `HUNG-TOOL` row carries the tool's command and the exact child pid to steer:

```
pi-run: HUNG-TOOL pid=8123 last-event=1900s tool=bash/1900s cmd=git show :0
        steer=8451(git show :0) turns=12 calls=9 tokens=204118 since-commit=...
```

Kill `8451`, not `8123`. Killing the wrapper throws away the run's
classification, its `.done` marker and its continuation history, and the tool it
was waiting on is what actually needs to stop. When the tool is waiting on
something the agent itself created (a `git` command on a FIFO the agent opened),
the row shows no progress either, so read the command and decide.

The usage and commit columns are qualified facts, not bare numbers:
`tokens=204118 tokens-last-report=0` means the last measured context was 204k
and the most recent usage report said 0 (a streaming delta or an error turn,
never an empty context), and `since-commit=no-commits-yet` means the age would
have belonged to the base commit, not to this run.

An `EMPTY-COMPLETION` run is continued by the wrapper without the controller
doing anything: it resumes the same pi session with the canonical prompt in
`continue-empty-completion.md`, appends each continuation to `<run>.jsonl`, and
records one JSON line per attempt in `<run>.events`. The default is two
attempts; set `PI_EMPTY_RETRY_LIMIT` to change it, or to `0` to see the raw
class without a continuation. No other outcome is continued automatically.

A pi 402 may exit zero; the `.done` record uses `OUTCOME=USAGE-LIMIT` and the
shared account state stores the reset. Resume by the saved pi session id; the
wrapper uses the recorded account and applies the shared blocked-account
fallback:

```bash
PI_ROUTE=deepseek-pi scripts/controller/pi-impl.sh \
  /path/to/worktree /absolute/path/to/brief.md pi-resume resume <session-id>
```

## Resume a usage-limited run or schedule a launch

Preview recent usage-limit failures, then resume eligible runs on their saved
thread, worktree, and route. `RESUME_SKIP` is a space-separated list of run names;
`--skip` can exclude a run for one invocation. A dated retry still in the
future is skipped without sleeping, with this observable form:

```text
SKIP <run> (limit until Nov 17th, 2026 12:59 AM)
```

Time-only retries remain immediately eligible because they carry no date:

```bash
scripts/controller/resume-usage-limited.sh --dry-run --skip release-review
scripts/controller/resume-usage-limited.sh --skip release-review
```

`codex-impl.sh` writes the required `$CONTROLLER_RUNS_DIR/<run>.wt` map when
it starts. The recovery helper refuses a candidate without that explicit map;
it never guesses a checkout from the JSONL stream. It skips live
`<run>-resumed` wrappers and holds a per-run claim while resuming. The default
foreign-controller prefix is `naf-`; set a space-separated list in
`.env.controller.local` to customize it:

```bash
RESUME_EXCLUDE_PREFIXES="naf- external-"
```

To scan a different state directory or wait for a UTC start time on the current
day, paste:

```bash
scripts/controller/resume-usage-limited.sh --runs-dir /path/to/runs --dry-run
scripts/controller/start-after.sh 1430 /path/to/worktree /absolute/path/to/brief.md scheduled-run
```

Codex automatically resumes a reasoning-only completed DeepSeek turn up to
two times by default; Luna defaults to zero. Set `CODEX_AUTO_CONTINUE` to
change the count. Each run records its attempts in `.autoresume.log` and
`AUTORESUME=<k>` in `.done`.

## Take over from a pi implementer that yielded

An implementer run learns its context size from `[context]` notes on its own
tool results; the brief needs no gauge instruction. A run that yields ends
`SUCCESS` (or `UNCOMMITTED`) and the last line of `<run>.last.txt` is

```text
YIELD run=impl-a gauge=214k boundary="item 2 committed" brief=<runs-dir>/impl-a.prime.md next="start item 3"
```

Check that line before treating a run as finished. If it is there, start a fresh
successor under a NEW run name whose prompt holds the original task and says to
read the brief first. The brief is per run name (the last writer wins), so
reusing a name retires it with the other records (with `CONTROLLER_RUN_FORCE=1`
it moves to `<runs-dir>/retired/<name>/<utc-stamp>/`). The wrapper starts no
successor, and review runs get no notes. To move the thresholds for one launch:

```bash
E021_SOFT=150000 E021_HARD=220000 scripts/controller/pi-impl.sh "$worktree" "$prompt" impl-a2
```

## Build a session read-back

For compaction recovery of a Claude Code controller, use the operator-mandated
recipe in the root `AGENTS.md` (`nyxloom-harness extract --preset readback
--budget-tokens N --since <marker>`). It never drops operator turns. The older
character-budget builder below can truncate operator material; use it only for
non-Claude sessions or bounded run summaries.

Provide the session and run directories and a total output character budget:

```bash
scripts/controller/build-readback.py \
  --since-marker SESSION-MARKER \
  --session /path/to/session.jsonl \
  --runs-dir "$HOME/controller/runs" \
  --out /absolute/path/to/readback.md \
  --budget-chars 12000
```

The builder fails on an unknown marker or a failing `nyxloom-harness extract`
command. Set `--harness` when the executable is not named `nyxloom-harness` on
`PATH`.

## Install the compaction recovery hooks

The controller's Claude Code settings point at the repository's hook script; the
repository ships the script and its documentation, never the controller's own
`settings.local.json` or `.controller-state/` contents. A hook block looks like
this (`PreCompact` builds the readback, `SessionStart compact` republishes the
read order, `PostToolUse` delivers the pressure note):

```bash
printf '%s' '<hook JSON>' | scripts/controller/hooks/ctx-hooks.py pre-compact \
  --state-dir "$PWD/.controller-state" --extract nyxloom-harness
printf '%s' '<hook JSON>' | scripts/controller/hooks/ctx-hooks.py session-start \
  --state-dir "$PWD/.controller-state"
printf '%s' '<hook JSON>' | scripts/controller/hooks/ctx-hooks.py post-tool-use \
  --state-dir "$PWD/.controller-state"
```

Everything is a flag or an environment variable (`CTX_STATE_DIR`,
`CTX_EXTRACT_CMD`, `CTX_READBACK_BUDGET_TOKENS` (30000), `CTX_READBACK_TAIL_PROSE_TOKENS`
(10000), `CTX_READBACK_GOAL_FILE`, `CTX_READBACK_GOAL_PROMPT`,
`CTX_READBACK_REDACT_PATTERNS` (one regex per line, forwarded as `--redact-pattern`),
`CTX_READBACK_TIMEOUT`, `CTX_HOOK_LOG`,
`CTX_SESSION_KIND`, `CTX_HOOK_ROLE`, `CTX_INFORM_AT`, `CTX_URGE_AT`, `CTX_FORCE_AT`,
`CTX_FORCE_GRACE`, `CTX_SOFT_AGENT`,
`CTX_REPO_ROOT`, `CTX_HANDOFF_FILE`, `CTX_MAIN_CONTROLLER`). Without
`--state-dir` the state directory is the nearest `.controller-state` at or above
the hook input's `cwd` (else the repo holding the script, else nothing is written),
so nothing depends on a fixed checkout path. Readback files and state are per
session id, so sessions sharing one state directory never read each other's. The pressure
ladder is a note every 50000 tokens from 100000 on. The wording follows the
session kind (`--session-kind` / `CTX_SESSION_KIND` / `CTX_HOOK_ROLE`; default:
the main session is a `controller`, a hook fired inside an Agent-tool subagent is
`spawned`). A controller below 200000 persists at the next semantic boundary and
continues; from 200000 (and again, more urgently, from 250000) it is asked to write the
handover (controller-handover skill) and launch `compact-resume.sh` detached; from 300000
the `pre-tool-use` mode denies every tool call after 15 more (the grace, `controller.force_grace_calls`),
except the handover
writes (state dir, `plan.yaml`, `scratchpad_dir`), the reads of the state dir, `plan.yaml`
and `scripts/controller/` that an Edit needs first, `Skill controller-handover`, and one bare
launch of this checkout's own `compact-resume.sh`/`clear-resume.sh` (the deny reason carries
the template). The `stop` mode is the mechanical backstop at the same 300000: at the end of a
turn of a top-level controller it prints `{"decision":"block","reason":...}` naming
`ctl compact --self … --spec -`, once per fill band, never when `stop_hook_active` is true,
and otherwise the plain `{"systemMessage":...}` marker. An interactive top-level session that is NOT a controller must export
`CTX_HOOK_ROLE=agent`, or it is forced at 300000 too. A spawned session gets the context marker until its threshold
(default 200000), then finish-or-return-PARTIAL. The marker counts calls to the 300k
forced yield; no ceiling or `autoCompactWindow` is read.

Which of the extract options are used depends on the installed `nyxloom-harness`,
not on a version number: before a build (and before printing the by-hand command)
the hook runs `extract --help` once, for at most 5 s out of the ONE build timeout
(`CTX_READBACK_TIMEOUT`, default 15 s, hard cap 20 s) that the extract then gets the
rest of. `--tail-prose-tokens` (`CTX_READBACK_TAIL_PROSE_TOKENS`), `--goal-file`
(`CTX_READBACK_GOAL_FILE`) and `--goal-prompt` (`CTX_READBACK_GOAL_PROMPT`) are
passed only when that help lists that exact option name; a probe that cannot run,
times out or exits non-zero passes none of them. `--preset readback`,
`--budget-tokens`, `--since`, `--no-color` and every `--redact-pattern` are always
passed, because a redaction that is silently dropped would leave text unredacted in
the readback: an extract that refuses the pattern fails the build instead. The
options left out are recorded as `dropped` in the hook log record and in
`readback-state-<session_id>.json`, and the stored, printed and by-hand command
shows only what was really used. A pattern can itself be a secret. The hook shows `<REGEX>` in
every command it logs, stores or prints. When patterns are configured it also withholds
the extract's error text from its records (nyxloom 0.13.0 prints an invalid pattern there) and rewrites the
readback's `[redacted paragraph -- matched ...` placeholder lines to `[redacted paragraph]` (0.13.0 names the
matching pattern there). A readback built by hand is not rewritten, so never put a literal secret into a pattern. The `statusline`, `post-tool-use`, `pre-tool-use` and `stop`
modes build nothing and start no extract, probe included.

On nyxloom 0.13.0 a readback still builds, but it has no recent-prose tail and no goal anchor: the tool has
neither, and a pinned goal file or goal prompt that was asked for is left out (only the hook log and the readback
state say so). Its output carries no `[readback marker: ...]` line, so the hook stores no new marker. Without a
stored marker each build covers the whole session (a marker stored earlier is still passed as `--since`). Operator
turns and answered interviews are always kept, even beyond `CTX_READBACK_BUDGET_TOKENS`, so the file can be larger
than the budget (the extract reports the overrun). A newer `nyxloom-harness` that lists the three options gets them
as before.

To replace a hand-written hook with this script, change only the path in each
`.claude/settings.local.json` command: the five commands are
`python3 <repo>/scripts/controller/hooks/ctx-hooks.py statusline`, `post-tool-use`,
`stop`, `pre-compact` and `session-start` (matcher `compact`); the forced yield adds a
sixth, a `PreToolUse` entry (no matcher) running the same script with `pre-tool-use`.
A failed build never fails the
session: `session-start` then prints the exact manual command, and
`readback-state-<session_id>.json` carries the failure so the next session sees it. Which
harness/situation rows are tested is in
[the compaction checklist](../../../docs/design/ctlstat/HARNESS-COMPACTION-CHECKLIST.md);
the reasoning is in the
[hook design](../DESIGN-GUIDE.md#compaction-recovery-hooks).

## Operate the host queue

After configuring `hosts.local.json`, these commands use only configured
aliases and lanes:

```bash
scripts/netcup/runner/host-sat-queue.sh status
scripts/netcup/runner/host-sat-queue.sh start
scripts/netcup/runner/host-sat-queue.sh pause runner-alias
scripts/netcup/runner/host-sat-queue.sh resume runner-alias
```

Use the guard-checked `scripts/controller/hx.sh runner-alias 'command'`
for a bounded host operation. For queue updates, follow the pause, drain,
stop, wait, atomic replacement, and verify procedure in the
[controller README](../README.md#installing-a-queue-update).

## Run the suite

From a vbpub checkout, enter `scripts/controller/` so Run-Gate reads this
directory's lane declaration, then use the shared gate lock:

```bash
cd scripts/controller
./gate-run.sh suite
```

`CONTROLLER_GATE_LOCK` and `CONTROLLER_GATE2_LOCK` must be distinct absolute
paths from controller configuration; copy their names from
`.env.controller.local.example` and export both (`CONTROLLER_GATE_SLOTS`, 1 to 8,
default 2, changes the slot count; see the README). Once all slots are busy the
wrapper polls all of them every 5 seconds and prints progress every 300 seconds, so a
gate uses the first freed slot instead of waiting only for the first path. The
suite is a validation lane, not a release lane.

## Use a deployed controller against a checkout

The deployed flat `bin/` is separate from the checkout whose state or skill
sources it needs. From the checkout root, pass that root only to the deployed
commands:

```bash
CHECKOUT=$PWD
CTL_SESSION_REPO=$CHECKOUT /opt/mdt/controller/current/bin/ctl-session-dir.sh core --id main
SKILLS_SYNC_REPO_ROOT=$CHECKOUT /opt/mdt/controller/current/bin/skills-sync.sh check
```

These overrides are accepted only when the script is in a release `bin/` whose
parent contains `VERSION` and `MANIFEST.sha256`. Running either checkout copy
with an inherited `CTL_SESSION_REPO` or `SKILLS_SYNC_REPO_ROOT` is refused and
prints both roots; unset the variable to use the checkout containing the script.

## Install the tool skills an agent will read

Skills a tool packages install themselves:
`cmru skills install`, `ciu skills install`, `pwmcp skills install`,
`fleet skills install` (each stamps its own directory and answers
`skills check`). assay and run-gate ship hand-written, repo-level skills with no
`skills` verb; install those from this kit:

```bash
scripts/controller/skills-sync.sh check     # exit 1 unless every owned skill is current
scripts/controller/skills-sync.sh install   # ~/.claude/skills and ~/.agents/skills
```

Run `install` after pulling, and after editing either source: a stale
installed copy is what the next agent reads, and `check` is the only thing that
notices. For a single destination (a test tree, a container home), use
`--dest DIR`; `--dry-run` prints the actions without taking them. An edited copy
is refused by design — `--overwrite-modified` is a deliberate discard of those
edits, not a routine step.
