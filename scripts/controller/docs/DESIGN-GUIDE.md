# Controller toolkit design

The controller is operator tooling around the repo's existing worktree,
`run-gate`, CMRU, and remote-gate workflows. It keeps orchestration state local
and leaves lifecycle decisions to those project tools.

## Keep state outside the checkout

(Exception, operator-agreed 2026-11-12: the controller's own working state, a gitignored `plan.yaml` and `.controller-state/` at the repo root, lives in the checkout and has a single owner; see the root `AGENTS.md` section "Long-running controllers: plan, handoff and compaction recovery". Everything below still applies to run records, queue state, host facts, logs and evidence.)

Run streams and completion markers default to `$CONTROLLER_HOME/runs/`; set
`CONTROLLER_RUNS_DIR` to use another run-record directory. Queue state, local
host facts, logs, and release evidence archives live under `CONTROLLER_HOME`,
defaulting to `$HOME/controller`. Gate evidence can use the configured
`CONTROLLER_LOGS_DIR`. This keeps credentials
and machine-specific details out of Git and lets one checkout serve more than
one controller machine. The committed `*.example` files describe the schema;
the local copies carry real paths and provider identity commands.

## Derive project controller roles from state

A project controller role exists exactly while its state root contains a
readable regular `<role>/STATE.md`. `resume-read.sh` uses that predicate both to
select a role and to advertise accepted names; the SessionStart hook derives
its project-controller guidance from the same on-disk files. There is no
`TOPICS` registry to update when a project starts, and the hygiene scan follows
the same derived set. A role without `STATE.md` is a refusal, not an empty
controller read. Symbolic links are refused even when they point to a regular
file: following them could silently make a role read state outside its root.

`main` is reserved for the distinguished coordinator function because
`resume-read.sh main` selects the coordinator's different PRIME, handoff,
programme, decision, and Git slices. `ctl start --topic main` creates an ordinary topic like any other (`main` has no special persistence).

## Planned multipart STATE pruning

`ctl state prune` edits complete `## ` sections from a caller-supplied selector
list; the only non-section target is the exact rotation marker when replacing
it with another marker. `--plan` resolves every selector and prints the exact proposed
receipt without writing. The `plan:` digest binds the state bytes, the decision
file snapshot, the configured advisory cap, selectors and replacement pointers;
`--apply <plan-id>` recomputes that plan and refuses if any input changed. A
successful apply calls the shared sibling-temp-and-rename `write_atomic` once
for `STATE.md`.

The caller supplies `heading-ts:<UTC timestamp>`,
`superseded-by:<value>`, `marker-prefix:<literal line prefix>`, or
`exact-file:<path>` selectors. A selector must identify exactly one whole
section. Missing or ambiguous matches and overlapping selectors refuse before
the write. Exact blocks may omit trailing newline bytes, but cannot select a
substring or a fragment of a section. A section carrying the newest state, the
rotation pointer, or an unrecorded binding decision is protected. The caller
may supply `--replace-pointer <selector> <text>`; that replaces the selected
section body with a one-line `Pointer: ...` under its original heading. The
rotation marker itself can be selected only by quoting that exact line and its
replacement text must itself start with `# Sections above this line were
rotated to ` and name the new target. The
decision refusal reuses `decision_warning`'s existing detection and keeps its
non-blocking behavior in `ctl compact` unchanged. That detection is
`ctl-compact.DECISION_HEADING` — the ONE owner, shared by `ctl-hygiene.sh` D3 —
and it matches a decision word only when it is the heading's NAME near the
start (after an optional ordinal/date stamp) or opens a parenthetical, never
when a long boundary heading merely mentions the word in its prose (HA-48).

This keeps judgment with the controller and mechanical safety with the verb.
The size cap never selects a victim, no prune-to-fit mode exists, and a receipt
may say the state remains over cap after the requested removals. STATE sections
are still written live by `ctl compact`; this verb does not add an archive
reader or remove anything from `DECISIONS.md`.

## The plan file is derived from the role, and both consumers read that one rule

A controller's plan is the anchor AGENTS.md names ("its anchor is its plan file"), so
`resume-read.sh` prints it as a slice and the forced-yield hook permits writing it. Both
must agree on WHICH file it is, or the plan a session is shown and the plan it may save
become two different files. The rule, in one sentence:

> **EVERY role's plan is `<state>/<role>/plan.yaml`, beside its own `STATE.md` --
> `main` included.** There is no checkout-root `plan.yaml` target any more:
> `main`'s plan used to be `<state>/../plan.yaml`, and CTL-163 (operator 2026-12-23:
> "a `main` could exist, but it would be a controller like every other, just having
> different tasks. no special deviating persistence") moved it beside its own STATE.md.
> The old root file is frozen pre-migration lineage, migrated preserve-first.

`hooks/ctx-hooks.py plan_path(state, role)` is the ONE place that sentence is
implemented. The reader asks it (`hooks/ctx-hooks.py plan-path <role>` prints the path) and
the hook builds its writable roots from it, so a project controller may write only its own
plan and never main's. `tests/test-resume-read.sh` pins the two languages together: the
path the hook prints must be the path the reader's header names, for main, a project role
and a `PI_CTL_NAME` alias.

Why the printing half matters as much as the writing half, and why they were ONE change:
before AGC-43 `grep -c plan.yaml resume-read.sh` was 0 — no resume read a plan, for any
role — while the hook allowed `<repo>/plan.yaml` (main's) for every role. A project
controller following the handover skill's bare "update `plan.yaml`" therefore wrote
ANOTHER controller's plan, and no read was there to notice.

Alternatives rejected:

- **The rule stated once in each language** (bash arithmetic in `resume-read.sh`, the
  `pathlib` expression in the hook): it saves one subprocess, but the two statements must
  agree and their disagreement is silent — the reader prints one file while the hook
  permits another. A cross-check test can hold them together, and then the test is the
  third place the rule lives. Measured cost of the single implementation: ~0.12 s added to
  one read that runs once per session start (a warm `ctx-hooks.py` import; the read itself
  is 0.2-0.4 s), which is not material for a restart-time orientation call.
- **A `plans:` list or registry** of which role owns which path: the derived role set
  exists precisely because a list drifted (`Derive project controller roles from state`,
  above), and a plan list would reintroduce it.
- **One shared plan file for every controller**: it is the file that collides — two
  controllers writing one YAML struct is the incident, not an alternative to it.

The topic itself comes from `CTX_TOPIC` or a managed pane's `PI_CTL_NAME` (`vbpub-<topic>`
alias), else the recorded `<session>/topic` marker: the hook input carries no role (the session name a model reads is not in the hook
JSON), so a carrier is the only signal. `ctl start --topic` auto-creates the topic and
`claude-window.sh` forwards `CTX_TOPIC` beside the two
state values (CTL-127): the topic is decided by the verb that launches the pane, never
inferred from a window name.

`ctl start --topic <topic> --account <label>` auto-creates the packaged STATE
skeleton and renders PRIME when absent, prepares a new session and launches
with the actual state root exported to both the reader and hook; the session is
registered in `sessions/index.tsv` only after the launch is confirmed (readiness
and paste succeeded), because a refused or never-ready start must never replace
the topic's active registration. All non-destructive preflight (arguments,
account, tmux availability, target pane resolution/replaceability,
remain-on-exit) runs before `ctl-start.py` prepares anything, and the pi launcher
follows the same ordering (deferring the pi extension's own registration with
`CTL_REGISTER_DEFERRED=1` and committing after readiness + pane alive). The Claude launcher exports the same `CTL_REGISTER_DEFERRED=1` into a topic pane (review #2 finding 5): the settings' SessionStart hook fires on `startup|resume|compact`, and with the flag set it delivers orientation without writing `sessions/index.tsv` or seeding the prepared session dir before the waiter's commit. It accepts a Claude label only when the selected account's
live login is confirmed; it never chooses a registered label by default.

### Launch receipts, commit-before-paste, and the current-pane waiter's receipt file (review #2 finding 4)

Readiness, registration and seed delivery used to mean different things in the Claude and Pi
launchers (Claude pasted before committing, Pi committed before pasting; Pi's session_start token
proved extension startup, not an idle composer). Both launchers now emit the SAME ordered receipts
on stderr, one `receipt: <name> key=value...` line each:

| receipt | meaning |
|---|---|
| `process-started` | the harness process was spawned (tmux create/respawn or direct child) |
| `session-ready` | the harness baseline is up. Claude: idle, EMPTY prompt box. Pi: the extension's `session_start` token; it does NOT prove an idle/empty composer. Carries `session_id=` and `generation=` (pi: the `<session_id>-$$` token; Claude: the expected `CTL_SESSION_ID`) so a stale ready cannot satisfy a new launch generation |
| `registration-committed` | the topic's row is in `sessions/index.tsv` (only when a commit was needed) |
| `seed-pasted-unsent` | the saved `seed-prose.md` was pasted UNSENT (Enter NOT sent) |
| `seed-not-pasted reason=<why> artifact=<path>` | the saved seed was kept, NOT pasted; exit 2 |

**One order for both launchers:** confirm readiness, commit the registration, THEN attempt the
paste. Ownership of a confirmed-started session is recorded first; a paste refusal leaves the
registration in place and the saved artifact on disk, reports `seed-not-pasted artifact=<path>`,
and exits 2.

**Empty-composer evidence before pasting into pi.** The `session_start` token proves extension
startup only. The launcher and `pi-ctl-wait.sh` probe the SAME measured pane geometry the restart
helpers use (`pi-resume-lib.sh` `pi_parse`/`pi_state_of`: footer `NN.N%/NNNk`, flat bottom rule, top
rule, editor region between the rules blank, no busy marker on the top rule); `reason=composer-has-text`
or `reason=composer-not-idle` keeps the seed. Claude already requires the empty input row. Where the
harness exposes no probe (direct `--ignore-tmux` launch), prose is never pasted (already refused).

**Current-pane waiter receipt file.** Launchers that respawn the pane they run in return immediately
with only the pane id on stdout; a detached waiter (`pi-ctl-wait.sh`, `claude-window.sh --_wait-ready`)
finishes the launch. The launcher's stderr line names the waiter log AND the receipt file
(`receipt-file=<path>`, also carried by its `process-started` receipt; for Claude `--_receipt-file`).
The waiter prints and records the remaining receipts and writes the receipt file ATOMICALLY at the
end (temp + rename, mode 0600): the receipt lines followed by
`final status=ok rc=0 reason=none` or `final status=failed rc=<n> reason=<slug>`. A failed launch
still writes a `status=failed` file, so absence of the file means the waiter has not finished.
`account-home.py --list` supplies labels and config homes, not auth state, so
`ctl start` probes `CLAUDE_CONFIG_DIR=<registered-home> claude auth status --json`
and accepts only a boolean `loggedIn: true`. A row is `label<TAB>provider<TAB>home`
and an EMPTY provider or home is a legitimate state — a plain subscription needs no
account home, a gateway route needs no provider key — so `ctl start` refuses only a row
with an empty LABEL or one that is not exactly three fields, and says which rule a
line broke. Making `--list` print a placeholder for an absent value was rejected: a
sentinel that reads as a real provider or home is the bug class the estate rejects. A false result or an unavailable
probe is a refusal before state is created.

This is deliberately provider-specific. Open Design's `claude-od` route uses a
gateway API key, not Claude's logged-in identity, and this tree has no live
identity probe for that gateway; those labels print `login: unknown` and are
refused rather than treating key presence or a prior response as current login.
`agctl accounts` reports local credential readiness only. Codex has a separate
live identity source in its app-server JSON-RPC `account/read`, but `ctl start` (claude harness)
launches Claude only; Pi/Open Design account history is not a live-login source.

### Pi compacts only against a prepared publication; deferred ownership on both launchers (review #2 findings 5-6)

**Why a receipt and not fill alone.** DEC-015 leaves `agent_end` as the mechanical stop, but a
native reset without a durable handover loses the boundary's state. `ctl compact --self --no-resume
--session-id <sid> --operation-id <op>` therefore writes `<write_base>/compact-prepared/<sid>.json`
(schema `agctl-compact-prepared/1`: `session_id`, `operation_id`, `role`, `prepared_at`,
`handover_number`, `handover_path`, `state_path`, `prompt_path`, echoed as `prepared_receipt` in
the verb's JSON receipt) ONLY after the HANDOVER block and STATE section landed on disk — a
refused write never produces a receipt. `pi-ctl/core.mjs` `readPreparedOperation` accepts it only
when bound to `CTL_SESSION_ID`, with a non-empty `operation_id`, a positive `handover_number`, and
a handover file that still holds `## RESUME HERE #N`; it is unlinked only after the compaction
confirms. Without a valid receipt the normal path refuses to compact on fill alone (one
`[Self-compaction withheld]` notice naming the exact `ctl compact --self --no-resume ...` call,
with the session id filled from the environment or left as a literal placeholder — no silent
invented default). `PI_CTL_EMERGENCY_COMPACT=1` is the explicit, operator-authorized bypass
(`emergency` outcome, `[Resume after EMERGENCY compaction]`, never "Compaction completed").

**Why confirmation is measured.** The `onComplete` callback declares success only when the
post-reset fill was measured AND is `< compactAt`; an unknown fill or fill still at/above the
threshold records a failure with backoff and injects `[Compaction INEFFECTIVE]`. `compactAt`,
`forceAt` and the Pi note extension `pi-ctx-note-extension.js` share ONE derivation: the
`PI_CTL_COMPACT_AT` override else the typed `context.controller.force_tokens` in
`controller.defaults.toml` (the retired `context-policy.json` field) — a per-session override
moves all three, never only the trigger.

**Deferred ownership (`CTL_REGISTER_DEFERRED=1`).** The launch path commits registration only
after confirmed readiness, so a startup or resume hook firing before the waiter commits must not
publish the prepared session. Both managed launchers (`claude-window.sh` when a commit is needed,
`pi-ctl-launch.sh`) export `CTL_REGISTER_DEFERRED=1` into the pane; the Claude `SessionStart` hook
(`hooks/ctx-hooks.py`, settings matcher `startup|resume|compact`) and Pi's `recordRoleForSession`
deliver orientation WITHOUT writing `sessions/index.tsv` or seeding the session directory while
it is set. Direct/legacy wiring with the variable unset keeps the index refresh (hand-started
adoption stays explicit). `ctl-start.py commit` accepts an optional `--operation-id` echoed in its
TSV result; the row comparison (`expected_prior`) remains the retry guard, not the id.

## Deployment-only state-root overrides

`CTL_SESSION_REPO` and `SKILLS_SYNC_REPO_ROOT` let the deployed flat `bin/`
find the checkout that owns session state or hand-written skill sources. They
are not general checkout configuration: a nonempty value is accepted only when
the script's parent release directory has both `VERSION` and `MANIFEST.sha256`.
A checkout run with an inherited value refuses and names both the requested and
derived roots.

This is a fail-closed scope check, not a tamper boundary: warning and continuing
would let a shell environment silently redirect state or choose a different
skill source. A release marker distinguishes the deployed layout without adding
a caller-controlled `AGCTL_DEPLOYED=1` switch that a checkout could inherit too.
Rejected: warning-only, because it still performs the unintended write or
installation after warning.

## Record the child process result

Agent launchers save the event stream and a separate `EXIT=` completion
marker. A missing marker stays distinguishable from a successful run even if
the process or shell is interrupted. Codex markers also record the number of
bounded same-thread auto-resumes. The caller selects and records the route
because the child cannot attest reliable invocation metadata.

## Pi Open Design route

Pi's Open Design wrapper uses the shared account helper for account alternation,
blocking, and session-to-account mapping. It makes no quota probe before a
start. Pi's operator-owned provider definitions select API-key environment
variable names; the wrapper sources `$HOME/.env.ai` and exports only the
selected account variable to the pi process. Key values never go in argv or
controller run evidence.

Pi 1.5.0 can report a provider 402 in the final assistant `message_end` event
and still exit zero. The wrapper therefore classifies the final assistant
`stopReason`, records `OUTCOME=USAGE-LIMIT` for an `insufficient_balance`
error, and passes the stream to the shared blocker to store its `reset_at`.
When the reset is missing or malformed, the account helper applies its bounded
temporary block. This keeps success and quota exhaustion distinguishable even
when their process exit codes match.

New sessions are identified by the pi `session` event and stored in the same
thread map the Codex routes use. Resume looks up that session's account and
starts on it; if that account is blocked, the shared helper selects the other
available account or exits 3 when neither can run. The controller starts
`pi-impl.sh` detached and checks its `.done` marker, while the wrapper always
closes pi's stdin to prevent the non-interactive process from waiting for
input.

### Why the pi signal guard is mechanical, not advisory

A pi agent on this estate killed other controller sessions' monitors with
`pkill -f 'sleep 30'` **although its brief banned pattern kills**. The ban was
text, and text did not hold, so the guard is a refusal in the command path: a
rule the agent can only obey by reading it is not a rule at all. Only a check
that can go red without anyone remembering it protects anything.

The guard is a `PATH` entry, not a wrapper flag, because that is the surface a
mechanical refusal needs. `pi-impl.sh` prepends `scripts/controller/pi-shims/`
to the **agent's** `PATH` for the first run, for a resume and for every
automatic continuation alike — all three go through one `invoke_pi`, and the
wrapper's own commands keep the caller's `PATH`. `pkill` and `killall` always
refuse (`pi-shim: refused <name>`, exit 126, the shell convention for a command
that exists and is refused); `pgrep` refuses only when an argument would make
it signal (`--signal`, `--signal=<sig>`, `--kill`, a `-<SIGNAME>` or
`-<number>` spelling), because listing processes is not a kill and a shim that
over-refused would be switched off.

Three decisions, each with the alternative it rejects:

- **Refuse rather than guess, on `pgrep`'s own parse.** pgrep's value-taking
  options are read with their value, so a pattern or a value that begins with
  `-` is never misread as an option (that is why there is a pass-through case
  with `-d -`), and an argument that is not one of pgrep's own options is
  refused. The cost is a wrong refusal on a long-option abbreviation; the cost
  of the alternative — passing an unclassified argument to the real pgrep — is
  signalling a stranger's process.
- **Fail closed at launch, before the name is claimed.** The shims must exist
  and be executable, and pi's own managed-bin directory must hold none of the
  three names, or the launch exits 2 with a named message. That check runs
  before `controller_run_claim`, so a refusal leaves no run record that would
  refuse the retry. The alternative — start the agent and hope the shims are
  there — makes a missing file look like a guarded run.
- **The managed-bin directory is resolved the way pi resolves it.** pi
  prepends `getBinDir()` — `join(getAgentDir(), "bin")` — to the `PATH` of
  every command its bash tool runs (`dist/utils/shell.js:147-157`, passed at
  `dist/core/tools/bash.js:78` and `:160/:287`), so a `pkill` downloaded there
  would be found **before** the shim. `getAgentDir()` is
  `$PI_CODING_AGENT_DIR` (`dist/config.js:510-515`) run through
  `normalizePath` (`dist/utils/paths.js:100-124`), which expands a leading
  `~/` against the home directory; bash does not tilde-expand a variable's
  value, so a literal test of the variable would stat nothing, launch, and let
  pi put the real expanded directory ahead of the shims — silently defeated
  with nothing red. The value is therefore expanded against `$HOME`, and a
  value that is still not absolute is refused: pi joins it to **its own**
  working directory (the worktree), which this wrapper cannot stat as one path,
  so no reading of it can decide the launch.

The inherited `PATH` is not pasted on blind: `PATH=$pi_shims_dir${PATH:+:$PATH}`
and not `${PATH-}`, because an unset or empty `PATH` would otherwise hand the
child a trailing empty field, and an empty `PATH` field means the **current
directory** — the agent's own worktree — both to the shim's lookup and to every
command its bash tool runs.

The shims themselves are mechanical refusals for ordinary `PATH` spellings,
**not a security boundary**. The current tracked launcher imposes the user+PID
namespace described below. With those guard assets unchanged, it blocks that
command's signal attempts to outer PIDs. The checkout is
writable by the same user as the agent, so this is an accidental-command guard,
not tamper-resistant protection against an agent that edits the guard files.
The shims still refuse `pkill`, `killall`, and signalling `pgrep`, and their
managed-bin shadow check still fails at launch rather than hoping a download
does not take precedence.

How each of those can go red is in `tests/test-pi-impl.sh`: the fake pi
asserts with `command -v` that each spelling resolves **inside** the shim
directory (else `GUARD-MISSING`, exit 90) before it calls one, and it calls them
only on a pattern it made random and that matches nothing, so no real
`pkill`/`killall` is ever reached. `check_signal_guard_agent_dir_forms` proves
the `~/` expansion and the relative-value refusal, `check_signal_guard_fail_closed`
the missing/non-executable shim and the managed-bin shadow (all with no pi
invocation and no claimed run name), and the continuation case requires every
guard fact **twice**, because the continuation is a launch too.

### Why implementer bash runs in a user and PID namespace

The PATH shims cannot catch Bash builtins such as `kill`, and a written ban did
not stop a pi agent from running signal probes in the shared devcontainer. The
current launcher therefore starts each implementer Bash execution in a user
and PID namespace. While its tracked guard files are unchanged, this prevents
accidental signal commands issued through that launch path from reaching outer
processes. It is not tamper-resistant: a same-user agent can edit the extension,
Python bootstrap, worker, or launcher and change how a later command starts
(CTL-65).

`pi-impl.sh` passes `--no-extensions -e <absolute pi-pidns-extension.js>` on
every implementer invocation. The explicit extension replaces the built-in
`bash` tool with `createBashTool(..., {operations})`, where the operations use
`createLocalBashOperations({shellPath})` with `pi-pidns-bash`. Its `user_bash`
handler returns those same operations for `!` and `!!`. Pi 1.6.0 documents that
`user_bash` fires for those commands and that returned operations handle them
(`docs/extensions.md:1078-1095`); same-name extension tools replace built-ins
(`docs/extensions.md:2358-2360`). With `--no-extensions`, the resource loader
selects only CLI extension paths (`dist/core/resource-loader.js:426-428`), so a
worktree's `.pi/settings.json` cannot load a later extension; the explicit
extension installs its own `shellPath` via the local operations factory
(`dist/core/tools/bash.js:156-157`). Implementer `PI_EXTRA_ARGS` cannot add or
disable extension flags. No user or worktree settings file is edited. Review
mode is unchanged and has no bash tool.

The Python bootstrap itself starts before bwrap as `/usr/bin/python3 -IS`.
Those flags make Python interpreter startup ignore `PYTHON*` settings and skip
site initialization, including `sitecustomize.py` and user-site hooks. The
bootstrap passes the original environment through to Bash, so `PYTHON*`
variables remain available to commands inside the namespace.

Before the run name is claimed, `pi-impl.sh` calls the wrapper with `-c true`.
A missing wrapper or extension, a missing bwrap executable, or a namespace
setup failure refuses with exit 2 and leaves the name unclaimed. Each actual
command uses these bubblewrap namespace and root-bind options, plus private
tmpfs mounts over `${TMUX_TMPDIR:-/tmp}/tmux-<uid>` and `/run/docker-api`:

```text
bwrap --unshare-user --unshare-pid --die-with-parent --dev-bind / /
```

The wrapper unsets `TMUX`, `TMUX_PANE`, and `DOCKER_HOST`, and covers an
existing default or `DOCKER_HOST=unix://` Docker socket outside
`/run/docker-api` with `/dev/null`. A `--json-status-fd` child-start record lets
the wrapper distinguish a setup failure from a command's own exit code.

With the tracked guard assets unchanged, the namespace blocks PID-based signals
from that pi bash process to processes outside its PID namespace. The same-user
edit limitation above means this does not guarantee that future commands will
continue to use the guard. The mount namespace does not confine file writes,
network traffic, or other Unix sockets. `/proc` stays the outer procfs because
mounting `--proc /proc` fails with `Operation not permitted` in the supported
container;
process listings therefore show outer PIDs and `/proc/$$` does not match the
namespace shell. PID 1 inside is bwrap, so `kill -0 1` succeeds by design.
`sudo` fails inside, and background jobs end with their command. These are
documented limits, not an expanded filesystem sandbox.

### Why a review mode is the wrapper's own switch, and sticky

A review and an implementation run the SAME wrapper, and the difference between
them is what the agent may DO. It used to be a caller convention: `pi-review.sh`
exported a read-only tool list through `pi-impl.sh`'s `PI_EXTRA_ARGS` seam, and
every other path — a review launched straight through `pi-impl.sh`, or a review
RESUMED through it — got the full implementer tool set unless the caller
remembered. That is the same shape as the signal guard's defect: a rule that
holds only while someone remembers it, and a pi reviewer already spent two hours
running kill/trap scripts in the shared devcontainer when it did not.

The mode is therefore `pi-impl.sh`'s own switch:

- **The tool set is the wrapper's argv, not a caller's variable.** Review mode
  reads `pi-review-argv` once and appends it to `base_pi_args`, so the first run,
  a manual `resume` and every automatic continuation carry the same element.
  The list has ONE definition, in that file; `pi-review.sh` sets the mode and
  carries no copy of it. Rejected: a second copy of the literal list in the
  launcher (two definitions drift, and the drift is invisible), and a
  `--review` flag on `pi-impl.sh` (a new reserved argv element that a
  `PI_EXTRA_ARGS` value or a stale wrapper invocation would have to keep
  in step).
- **The seam is refused, not classified.** In review mode any non-empty
  `PI_EXTRA_ARGS` is an error (exit 2), and every spelling pi accepts for a tool
  selection, an extension, an MCP server, a skill, a prompt template or project
  trust (`--tools`, `-t`, `--exclude-tools`, `-xt`, `--no-tools`, `-nt`,
  `--no-builtin-tools`, `-nbt`, `--extension`, `-e`, `--no-extensions`, `-ne`,
  `--no-mcp`, `--skill`, `--no-skills`, `-ns`, `--prompt-template`,
  `--no-prompt-templates`, `-np`, `--approve`, `-a`, `--no-approve`, `-na`) is
  named in the refusal first, so the message says which one. The general refusal
  behind it exists because the alternative — a whitelist of "harmless" additions
  — is a vocabulary that must be kept in step with pi, and a spelling it misses
  fails silently. Rejected: allowing an "equal or narrower" seam, which cannot
  be decided without re-implementing pi's own tool merge.
- **The mode follows both the run name and the pi session.** Every accepted
  launch writes `<run>.mode`; a resume records its known ID in
  `<runs-dir>/session-modes/<session-id>` before invoking pi, while a first
  launch records it after pi returns with the ID. A resume requires the exact id
  in a session-mode record, `.thread`, or a session event in the first 64 KiB
  of a run's `.jsonl`. The bounded head scan covers a still-running or killed
  first review before `.thread` or session-mode state exists. It then reads the
  matching names' mode records and review material. Forced reuse persists the
  old session mode before retiring the name's `.thread` and `.jsonl`. This
  covers a review resumed under a fresh name and sessions created before
  session records existed. If any source says `review`,
  the launch is a review; a caller that ASKS for implementer mode is refused
  (exit 2, before the new name is claimed when its review record is already
  visible); the name is re-read after claim to catch a record written during
  preflight. Resume ids match full recorded ids exactly: prefixes and ids ending
  `.jsonl` are refused. A resume with no named mode takes review. Session writes
  use a lock and move only toward review, so a later
  implementer launch cannot overwrite it. An implementer name or session may be
  resumed STRICTER; its records then become `review`.
- **Missing or unreadable: the safe direction only where the fact exists.** An
  unreadable or invalid name, session, or matching-name mode record is refused —
  no correct writer produces it, and guessing which word was meant is a fallback
  that cannot fail loudly. A missing name record is not the same fact: either a
  legacy `<run>.review/` material directory or current `<run>.review-d/` directory
  is review evidence and resumes as review. A regular `<run>.review` receipt alone
  is not material evidence. A pre-existing implementer session without review
  evidence or any matching review record resumes unchanged rather than being
  turned into a review by a refusal it never asked for.

#### Why the review receipt and material have distinct paths

Readers and `agctl` already name `.review` as the receipt extension, and the
`agctl` scanner consumes file-backed records rather than directory-shaped
material. The current material directory is therefore `<run>.review-d/`, so the
regular-file receipt and material can coexist without changing the scanner's
public vocabulary. Existing `<run>.review/` directories are not migrated: the
shared `lib.sh` classifier treats them as legacy review material for mode
recovery and retirement, while the three shell receipt readers report them as
anomalies instead of trusting `.done`. That difference is intentional because
the scanner never treats directories as receipt records.

A `.review` symlink is always an anomaly, even when dangling: the classifier
checks the link before checking target existence, resolves it for diagnostics,
and never trusts the target. The review child also ignores its current material
and receipt during name preflight only when the pending receipt's owner PID and
start ticks match the child's live parent; an ambient environment flag cannot
turn off the evidence refusal. Moving the receipt instead would make every reader
and the scanner learn another suffix.
- **A host file is a default, not a request.** `.env.controller.local` is parsed
  by `controller_load_config`, never sourced, so a `PI_RUN_MODE=implementer` line
  in it can decide a launch only through the caller-first precedence. The
  launcher saves the caller's own value before loading and re-applies it after,
  so a caller's review is never flipped; a value that only the file supplied is
  treated as the default for launches that name no mode, and on a resume against
  a record it is printed and NOT obeyed. Rejected: refusing any local value (it
  breaks hosts that put their default there) and letting it override a record (a
  silent widening of a review).

### Where a default may live, and what is NOT configuration (2026-12-09)

The rule is one file: `.env.controller` holds every default this kit owns, so a
reviewer reads one place and a host overrides one file. `codex-impl.sh` had
already proved the alternative expensive — it rendered `120000`/`250000` while
`context-policy.json` said `220000`/`252000`, and nothing failed loudly.

Four classes were deliberately kept OUT of that file, and each is a decision
rather than an oversight:

- **Owner-derived values are DERIVATIONS, not defaults.** `RUN_GATE_PROFILE`
  (`controller_run_gate_profile_default`), `CONTROLLER_GATE_SLOTS`
  (`controller_gate_slots_default`) and the two E-021 thresholds
  (`controller_policy_threshold`) live in `lib.sh` and the typed controller
  configuration behind a
  named accessor. Rejected: committing `export RUN_GATE_PROFILE=off`, which
  would export `off` into every child of every controller command and turn
  "nobody set it" into "off was set" for a lane (test-chain-run.sh refuses that),
  and committing `CONTROLLER_GATE_SLOTS=2`, which would hide from `ctl-doctor.sh`
  that a HOST owns the number.
- **Platform variables stay inline** (`TMPDIR`, `TMUX_TMPDIR`, `TERM`): their
  absence has a defined meaning (POSIX `/tmp`, a terminal type), so a committed
  value is not estate policy but a value pushed into every child of every
  controller command. Rejected: putting them in the file for uniformity — the
  uniformity would be a lie about who owns the value.
- **Test seams stay inline** (the fake `/proc` and clock paths named by the check):
  every test sets them itself, so their literal is only what a HAND run gets. A
  key in the committed file would read as host policy and could not be told apart
  from one. `ctl-doctor.sh`'s CTL-158 seams `AGCTL_RESOLVE_CMD`, `AGCTL_PROBE_CMD`
  and `AGCTL_DEPLOY_ROOT` take the empty form (`${KEY:-}`) so the
  `test-config-centralized.sh` check accepts them without an exception, and each test
  sets it.
- **The agctl deploy check reads the install KIND from metadata, not the path.**
  CTL-158's deploy half makes a non-editable wheel in the estate venv the intended
  artifact, so `agctl_check` asks `importlib.metadata` whether the distribution is a
  PEP 660 editable install (`direct_url.json` `dir_info.editable`), a wheel whose files
  sit in the running interpreter's own venv `site-packages` (the `OK` class), or a
  wheel elsewhere. A path-only check would either keep certifying the measured
  out-of-tree editable drift or accept any directory named `site-packages`.
  `agctl_deploy_check` is appended after `residency_check` (not beside `agctl_check`)
  so an independent change to the config section does not collide with it.
- **Shell LOCALS are not findings at all.** A small-letter default
  (`${label:-no recorded base}`, `${exit_line:-RUNNING}`) is message wording or
  control flow: no configuration layer can set it, so moving it into the file
  would document a knob that does not exist.

The enforcement is a check that can go red in both directions
(`tests/test-config-centralized.sh`): a literal fallback on an environment name
fails, and so does a key no script names (dead config) and an exception that no
longer matches (a permanent loophole). Rejected: extending
`tests/test-controller-config.sh`'s fixed key list, which is why 53 defaults
were invisible until this sweep.

### An uninterpretable config line refuses the load (B658, 2026-12-12)

The parser accepts blank and comment lines plus one `NAME=value` assignment per
line. It is deliberately not a shell interpreter. Any other non-comment line
now produces a `file:line` refusal for its unsupported leading token, and an
assignment whose value fails expansion is refused under its key. Either error
returns status 2 from the configuration load; every entrypoint exits 2 without
running its command. This prevents the masked-default
shape where a host file contained a `: "${VAR:?message}"` guard, the parser
skipped it, and a release gate ran with committed defaults as if the intended
setting had no objection.

This was not a recorded product decision to skip lines. The parser arrived in
`ca44beab7` as a replacement for sourcing, and that commit says replacing `. file`
means reproducing sourcing's behavior; it never cites or makes a decision to
discard syntax the replacement did not implement. The later parser-truth wording
documented the resulting behavior without a safety rationale or decision id.

Rejected: executing unknown lines to recover their effects (the parser exists to
keep precedence and assignment handling explicit, and a partly understood file
would again alter process state); silently warning and continuing (the warning is
invisible to a child gate and still permits a defaults run); and making
`ctl-doctor.sh` the only check (the release gate and non-doctor entry points load
the same file directly).

`dev` and `ctl-doctor.sh` are deliberate capturing callers rather than
entrypoints that immediately exit: each runs the loader in a context that keeps
the refusal status and diagnostic, then renders it. `dev` exits with that
status and prints the loader's message unchanged. The doctor turns it into its
normal `FAIL env-file` record and still emits the complete text or JSON report.

The supported ANSI-C quoted value remains one shell word rather than text with
quotes stripped, so a legal newline in a path reaches the caller unchanged.
The existing precedence rules stay exactly as they were, including the
explicitly-empty caller fallback.

### Why every pi prompt carries a rule paragraph, and where enforcement applies

Both modes append a fixed paragraph to every prompt: the implementer one names
the pattern-kill ban and confines signal/TERM-trap tests to a capped container
with a private PID namespace, against PIDs the test recorded itself; the review
one says the run executes nothing at all. The paragraph is a tracked file beside
the script (`implementer-prompt-rules.md`, `review-prompt-rules.md`), appended to
every launch and to the automatic continuation, and a launch whose file is
missing is refused: a prompt that lost the rule is not the contract the wrapper
promises, so the absence must be loud rather than silent.

The prompt's ban on shell experiments in the shared devcontainer remains an
INSTRUCTION. With the tracked guard assets unchanged, each implementer bash
command, including a builtin `kill` or a direct signal syscall, runs in a fresh
user and PID namespace and cannot address outer processes by PID. A same-user
agent can edit those assets and change a later command's launch path (CTL-65),
so this prevents accidental signals through the current guard without claiming
tamper resistance. The `pi-shims` PATH guard still refuses ordinary `pkill`,
`killall`, and signalling `pgrep` spellings. Review mode is
tool-set enforcement (no tool that can execute or write), not a sandbox, and
even it leaves `read` unconfined. The namespace also leaves filesystem writes,
network traffic, and other Unix sockets available; only the tmux socket
directory, `/run/docker-api`, and the identified Docker socket paths are hidden.

### Why the yield rule is appended by the wrapper, not pasted by the controller

A long implementer used to be told when to stop by a block that the controller
pasted into its brief by hand, from a controller file that was not tracked with
the tool. That is the same shape as the rule paragraph above, one step worse: a
controller that forgot the paste (or read an older copy) launched a run with NO
yield contract, so the run kept working into the context window instead of
handing the rest to a successor. The 2026-11-29 observation is the cost: 538
turns with no block, auto-compaction at 302k of 328k, and a third of the reads
spent re-reading a compacted context.

The wrapper already owned the mechanism (a tracked file, appended to every
prompt, refused when unreadable), so the yield block became a second tracked
text on that mechanism: `implementer-yield-block.md`, appended after the rule
paragraph, rendered with this run's name, priming-brief path and the two
thresholds. Three decisions follow from it:

- **Rendered, not pasted.** The block names paths the wrapper knows and the
  controller does not have to guess, so its placeholders are filled by the
  wrapper and an unrendered one would be visible in the launched prompt. The
  replacements are quoted (`${var//pattern/"$value"}`) because bash 5.2 expands
  an unquoted `&` in a replacement to the matched text.
- **Refused, not best-effort.** A missing block file or an unusable threshold
  pair (non-positive, non-numeric, or soft above hard) refuses the launch
  before the run name is claimed, like the rule paragraph. A prompt that states
  a nonsensical threshold is worse than a refused launch, because the agent
  would act on it.
- **One copy.** A controller that still renders this run's block by hand (the
  experiment's own chain procedure) gets no second copy, and a prompt naming a
  DIFFERENT run is left alone so the mismatch stays visible rather than being
  masked. The experiment keeps its arm discipline either way: a successor is a
  NEW name in new mode, never a resumed thread, because continuing the same
  session is the comparison arm.

Review mode never carries the block: a review gets no turn cap either, and its
wall budget (`PI_REVIEW_MAX_SECONDS`, default 7200) is only a runaway guard, not
a bound on the work.

An implementer run also gets a start check: once at about 25 tool calls (do its
first reads match the brief's start priming, and is there a first edit or a
stated finding), then a digest about every 50 tool calls, both on counts read
from `<run>.live` rather than by reading the session. A run that starts wrong is
cheapest to catch early, and counts keep the controller's own cost low; the
session is opened only on an anomaly, and only a real stall is stopped.

### Why a run name is owned by one live wrapper

Everything a run owns is keyed by its NAME: `<run>.done`, `.jsonl`, `.err`,
`.events`, `.live`, `.last.txt`, `.wt`, `.route` and `.thread`. Two wrappers on
one name would therefore interleave on those files with no error: the second
truncates `.events`, both append to one stream, the pid in `.live` is whichever
wrote last, and each writes its own `.done`. A reader then sees one job's
completion as the other job's result — the strongest form of the false
certification the rest of this kit exists to prevent.

The guard is a kernel `flock` on `<runs-dir>/<name>.lock`, taken before any
record is written and released on every exit path. A kernel lock, not a pid
test, because the release must not depend on the dying process running: a
wrapper that is TERMed, KILLed or OOM-killed leaves the name claimable, and a
recycled pid cannot inherit a stale claim. The lock file also records who holds
it (pid, start epoch, the pid's own kernel start ticks, boot id), so the refusal
can name the live owner and `job-check.sh` can tell a dead owner from a live
one. The agent and the liveness sidecar close their inherited copy of the
descriptor, so a child that outlives its wrapper never holds the name hostage.

**Every exec site, not just the first one.** A `codex-impl.sh` run has THREE
places where it execs a child — the new launch, a manual `resume`, and the
automatic continuation loop — and only the first was covered by a SIGKILL
check for a while. The resume path is the ROUTINE one: every follow-up of a
long job runs it, and a killed resume whose child inherited the descriptor
strands the run name exactly as a killed new launch does. So the check kills a
wrapper at EACH site, with the agent and the setsid daemon alive, and asserts
the name is free at once and a forced relaunch is accepted — and a mutant
deletes the close from ONE line at a time, so a fix that covered only the
obvious site fails.

Force is deliberately not a bypass: `CONTROLLER_RUN_FORCE=1` is refused while an
owner is alive, and for a dead owner it RETIRES the whole record set into
`retired/<run>/<utc-stamp>/` with the previous owner's identity written beside
it, instead of deleting or overwriting evidence. `resume` of the same session
takes the same lock rather than a second ownership dimension — it is another
invocation of the same owned run.

### Why the terminal outcome is classified, not just the exit code

An exit code cannot carry what went wrong with pi. Two measured store-crate
stalls ended with `stopReason: stop`, exit zero and NO tool call, while the work
was uncommitted and no report existed: one final assistant message had
`content: []` at 211k context, the other carried only a `thinking` block at
177k. pi treats a turn with no tool call as the end of the run, so the wrapper
must read the stream to tell those apart from a finished job.

The classification compares facts the run itself left behind, in this order: the final
assistant `stopReason` and 402 code (`USAGE-LIMIT`, `ERROR`), the pi exit status
(`ERROR`), the stream's settling (`INCOMPLETE`), a `length` stop
(`CONTEXT-FULL`), a run ended by the context guard (`CONTEXT-BLOCKED`), any other non-`stop` reason (`INCOMPLETE`), the final message's
text and tool calls (`TOOL-CALL-NO-TEXT`, then `EMPTY-COMPLETION`), the
worktree's own porcelain (`UNCOMMITTED`), and the expected report file
(`NO-REPORT`). `SUCCESS` is what survives all of them.

Three of those words exist because their neighbours have a different remedy,
not because the states differ in detail. `CONTEXT-FULL` is the real end state of
a long run: the harness stopped the model because the window filled. The work is
intact, so the action is a FRESH successor seeded from the run's
forward-oriented state file. The wrapper must not continue it, because
continuing a full context is the one continuation that cannot succeed, and a
fresh session pays about an hour of re-orientation that the controller, not the
wrapper, must decide to spend. `INCOMPLETE` is reserved for a stream the
classifier cannot attribute (unsettled, aborted, a `stop` reason it does not
know) and for an unreadable worktree status, where blind continuation or restart
would mask the real state. `TOOL-CALL-NO-TEXT` is a settled `stop` whose final
message is a tool call with no text: the run ended mid-work. It is deliberately
not `EMPTY-COMPLETION`, because that word is bound to the wrapper's one
automatic continuation and a tool call is not the anomaly that continuation
repairs. Text **plus** a trailing tool call is `SUCCESS`, by contrast: the class
is defined on the ABSENCE of text, the text is what the run was supposed to
produce, and the trailing call is bookkeeping pi emits in the same message (a
test pins this so it is never re-argued as the opposite).

Every check is a fact with an authoritative source
(the stream, `git`, the report path the caller named), never an inference: a
worktree that cannot answer `git rev-parse` is refused before pi starts rather
than read as clean, and an unset report path means the report check is
*skipped*, not passed.

The alternative - keep `SUCCESS` for exit zero and let `job-check.sh` explain
it - was rejected: the wrapper already holds the stream, `job-check.sh` runs on
demand and only after someone remembers, and a caller who reads only `.done`
gets the wrong answer. The classes are additive: the first `.done` line keeps
its historical `EXIT=<n> OUTCOME=<word>` shape, so `job-check.sh` and every
consumer that matches on `EXIT=0` keep working.

### Why a pi implementer hears its context size from the harness

A headless pi agent cannot see its context size. Reading a gauge file cost tool
calls (about one in 25), some runs never read it, and a run briefed without the
instruction heard nothing. An extension that appends notes to tool results
costs no call, needs nothing in the brief and no controller watching. Its
defaults come from the typed `context.worker.*` keys in `controller.defaults.toml`
(`soft_tokens`, `hard_tokens` and the
window reserve that keeps a small model's limits below its end) and leave room
to finish a subtask and write the priming brief. That configuration is also where
`pi-impl.sh` takes the two thresholds it renders into the yield block when
`E021_SOFT`/`E021_HARD` are unset, so one policy source describes what the agent
is told and what the harness enforces.

After the forced yield and a short grace, only the brief and a few read-only git
commands run. That is a guard against losing work, not a security boundary. A
run that keeps calling blocked tools is ended and classified
`CONTEXT-BLOCKED`, because its last message can look like a finished one. The
wrapper recognises it by the text prefix of a failed tool result, so a failing
command whose output starts with that prefix, as the very last event, would be
read the same way. If the last message was also cut off at the window's end, the
run is `CONTEXT-FULL`, which names the harder limit.

Threshold compaction is cancelled only once the agent has been told to yield, so
that the brief is written from the full context. Before that pi compacts as
usual and the compaction itself forces the yield. Overflow recovery is never
cancelled: without it the run just dies.

### Why the tmux session is not a liveness fact

`pi-ctl-launch.sh` used to refuse to start whenever tmux reported `has-session` for the role's
session, reading that as "a pi is already running". The two facts are not the same: the session
is a container of WINDOWS and it outlives the pi that was once in one of them — the operator's
own shells, a pane whose command ran and exited, a stale client. On 2026-12-09 the operator held
three windows in `vbpub-hostobs`; after quitting pi the session stayed, the restart was refused
with `tmux session vbpub-hostobs already exists`, and there was no supported way back.

The liveness fact is the role's kernel flock (`locks/<role>.lock`): the pane's bash takes it and
`exec`s pi, so the kernel releases it when pi exits or crashes, and the pane's extension
re-derives the same fact from `/proc/self/fdinfo` before it lets pi run. The launcher therefore
refuses only on a live lock, creates the session when there is none, and otherwise attaches a
DETACHED new window (`tmux new-window -d -P -F '#{window_id}'`) to the session it found — the
operator's windows and their current window stay untouched, because a restart must not cost them
their shells.

The readiness loop probes THAT window (`list-panes -t @N`), not the session: with a session that
may hold unrelated windows, `has-session` never goes false, so a pane that died would have been
reported as a slow start after the whole startup timeout. The window id comes from `-P -F` and is
validated as an id (`@N` or `N`); a value that is not one is a refusal, never a target the loop
guesses at. The two failures are distinct words: `exited before signalling extension session_start`
versus `did not signal ... within N seconds`, so the reader knows whether to look at the pane's
errors or at a slow model/provider handshake.

### Why liveness is a file, not a poll of the process

The controller needs to see a stalled run within seconds, not when a `.done`
marker happens to appear, and it must not learn that by killing or probing a
running agent. While a run is active the wrapper starts one small sidecar
(`pi-live.py`) as a child and kills it on exit; the sidecar appends nothing to
the run's evidence but rewrites `<run>.live` every `PI_LIVE_INTERVAL_SECONDS`
(30 s default) by reading only the bytes its stream gained since the previous
tick. That keeps a 400 MB stream at one incremental parse per tick.

The file holds facts only, as absolute epochs and counts, and is replaced by
temp-file + rename, so a reader never sees a half-written object; every age
(seconds since the last event, tool-call age, since-last-commit) is derived by
the reader, which is why a stale snapshot still describes exactly what it last
saw. A value that cannot be read - git unreachable, a stream not yet created -
is `null` rather than an invented zero.

`job-status.sh` is the read side: one line per run, `STALLED` when the wrapper
is alive and no pi event arrived within `JOB_STATUS_STALL_SECONDS` (600 s),
`LONG-TOOL` when a single tool call has been in flight past
`JOB_STATUS_HUNG_TOOL_SECONDS` (1800 s) while the run still shows progress
evidence, `HUNG-TOOL` for that age with no progress evidence, and
`NO-LIVE`/`WRAPPER-DEAD` kept distinct from `ACTIVE` so a missing snapshot
cannot read as health. It is read-only by construction: `kill -0` on the
recorded pid and file reads, nothing else. A long tool call is therefore
*reported* long before it is judged a failure, and no threshold on this path
stops an agent: the controller decides.

**Why `LONG-TOOL` exists as its own word.** The prototype decided `HUNG-TOOL`
from one quantity: the tool's age. The first weeks of real use showed what that
comparison actually collapses: a `grep -r` over a large tree, a `pytest` run and
an agent's own blocking experiment all exceeded 1800 s while three of the four
were working, and the controller killed runs that were making progress. Age is
not progress, so the sidecar now publishes an observable progress fact
(`progress_epoch`): the last tick at which bytes were appended to the run's
stream, or the CPU-time/IO counters of the in-flight tool call's own subtree
grew on the same set of processes. The summed set matters as much as the growth:
an earlier version summed the wrapper's whole tree, which also holds the agent
(always working) and the snapshotter (scanning `/proc` every tick), so a tool
that had stopped was still certified as progressing and `HUNG-TOOL` became
unreachable — the check was narrower than the word it printed. The set is
located structurally (`os.getpid()` is the snapshotter, the wrapper's other
direct child is the agent, the agent's descendants are the tool's processes),
never by matching a command name. `HUNG-TOOL` requires the absence of that
evidence within the same threshold, and an unreadable `/proc` leaves the fact
`null`, which licenses the weaker word (`LONG-TOOL`) rather than the stronger one. The diagnostic columns exist for the
same reason: `cmd=` and `steer=` are the tool's command and the exact child pid,
because the earlier row named neither and the only actionable process it could
describe was the wrapper — the one process that must not be killed.

**Why progress is a SURVIVOR's delta, not a change of the set.** The first
version compared rounded sums over an exactly-equal set, so ANY churn reset the
comparison: a `make -j` that forked and reaped a worker between two ticks, or a
`pytest` whose per-test subprocesses come and go, changed the set and the tool
looked freshly measured — a silent churn could read `LONG-TOOL` for as long as
it kept churning, and `HUNG-TOOL` was unreachable again. The rule is defined
over members, not over the set: a SURVIVOR (same pid, same kernel start ticks
in both readings) that shows a strictly positive CPU/IO delta is progress; a
set change alone is neither progress NOR a reset of the quiet clock, whose
baseline is the first reading of the current tool call. So churn with idle
survivors reads quiet (and `HUNG-TOOL` at the threshold), churn with a survivor
that burns CPU reads progress, and a pid RECYCLED between two ticks (same
number, different start ticks) is not a survivor at all — its counters say
nothing about the process measured before.

**Why the sidecar publishes `progress_measured`, and not just an epoch.** The
first version of the progress fact was one absolute epoch, and a reader could
not tell three different situations apart: evidence measured on this tick,
evidence from an EARLIER tick carried forward because the tool's subtree could
not be read this time, and evidence from BEFORE the tool call started (the run's
own session bytes). The third was the damaging one: when the tool's subtree
could not be located, the epoch was lifted up to the tool's start, and the tool's
age then stood in for progress — `HUNG-TOOL` decided on wall-clock alone, which
is exactly what the `LONG-TOOL` split exists to stop. So the epoch and its
provenance are two facts: `progress_measured` is false when the tick did not
read the CURRENT tool (no `/proc` subtree, or an epoch older than the call), and
the reader takes an unmeasured epoch as unknown, prints `progress=-` and uses
the weaker word. A payload without the flag is unknown for the same reason: a
missing measurement is not a measurement, and the producer writes the fact now,
so absence can only mean an older snapshot or a broken one.

**Scope of the tool's subtree (by design, CTL-24).** The processes whose
counters count as the tool's progress are ALL descendants of the agent, not only
the ones the tool call started: the sidecar locates the set structurally (the
agent is the wrapper's other direct child) and cannot tell which descendant
belongs to which call. A long-lived helper the agent keeps as a child — a
language server, a watcher, a dev server — therefore sits in the set and, as a
survivor that does work, reads as progress. That errs toward `LONG-TOOL`, the
weaker word, so the controller waits longer on a tool that is really stuck; it
never kills a tool that is working, which is the safe direction for a word that
decides whether an agent is stopped. Narrowing the set to the single call's
processes would need the agent's own call-to-pid mapping, which the stream does
not carry, so it is documented rather than built.

Continuation is bounded and class-specific on purpose. Only `EMPTY-COMPLETION`
is continued, because only that class is a provider/model anomaly: the session
is intact and the same conversation can finish the work. `UNCOMMITTED`,
`NO-REPORT`, `ERROR`, `TOOL-CALL-NO-TEXT`, `CONTEXT-FULL`, `CONTEXT-BLOCKED` and `INCOMPLETE`
describe real states of the worktree, the provider or the context window, and a
blind resume would either loop or mask them. The limit is
two attempts (measured: two store-crate stalls needed one continuation, a
second was unused), it is set by `PI_EMPTY_RETRY_LIMIT`, and the prompt lives in
one file (`continue-empty-completion.md`) so a wrapper revision cannot drift
from the text a hand resume uses. A restart is never automatic: a fresh session
needed about an hour and over 100 tool calls to re-orient, which is a
controller decision, not a wrapper reflex.

### Job-check compatibility

`job-check.sh` keeps the prototype's `any` route as an explicit allowed-set
mode: each commit in the selected base range, including merge commits, must
contain at least one accepted Codex Luna/Sol/DeepSeek or Claude trailer. More than
one recognized trailer is accepted and reported as `INFO`, because one commit
can legitimately carry the trailers of multiple agents. Named routes still
require exactly their own Codex trailer, while `none` skips trailer auditing.
It also retains the prototype's
relative report-litter check for untracked files under `reports/` and
`scripts/*/reports/` and its final-message checks for empty, intent-only,
tool-call, and mid-wait endings. A mid-wait result requires the final sentence
to announce a gate, process, or task that remains pending. This includes
first-person forms such as “I am continuing to wait” and “still waiting on the
gate”; quoted or historical mentions do not count unless they form the final
pending announcement.

For a branch with commits, at least one log under `CONTROLLER_LOGS_DIR` must
contain `run-gate.commit=<full HEAD>` and a terminal Run-Gate lane verdict. The
last `run-gate: lane ... verdict` line must say `PASS`; subtest PASS lines
cannot override a later FAIL. Every supplied report must name the current HEAD
by its short or full hash. The event stream
distinguishes a completed reasoning-only turn (`REASONING-END`), a usage-limit
failure with its reset time (`USAGE-LIMIT`), and a run with no final
`turn.completed` (`KILLED`). A usage-limit message takes precedence over the
generic killed class and over text-ending detectors such as `MID-WAIT`, so the
actionable reset time remains visible. The shared parser in `lib.sh` accepts
the time-only form and the dated `Mon DDth, YYYY H:MM AM/PM` form. The report
prints the text after `try again at` verbatim; the message does not establish a
timezone, so the controller never appends one.

A wrapper killed after `run-gate` started can leave an exited container whose
later collection log has no `run-gate.commit` line. `job-check.sh` accepts that
shape only as a re-attach exception. The collection log must end in PASS and
name exactly one container containing the current head's eight-character
prefix. A different log must bind that exact container name on the same line as
the full current `run-gate.commit` label, and a supplied report must name the
container. All three facts are required; a container name alone, a report alone,
or a label for another commit never establishes gate evidence.

An absent `.done` marker is not read as `RUNNING` by default any more. The
prototype's line asserted a process it had never looked for, so a wrapper killed
by `TERM`/`KILL`, an OOM kill or a container restart read as a live job forever
and the controller never relaunched it. The reader now takes the same owner
record the wrapper writes on a claim (`<run>.lock`: pid, start epoch, the pid's
kernel start ticks, boot id) and separates three real states that used to
collapse into one: a live owner is `RUNNING (no .done)`, an owner that is gone —
or whose kernel start ticks no longer match a recycled pid, or that was recorded
under a previous boot — is `DIED (wrapper pid <pid> gone, no .done)` and a red
flag, and a name nobody ever owned keeps the prototype's `RUNNING (no .done)`
with the explicit `owner record: none`. The comparison is now as strong as the
message: `RUNNING` is only printed when a recorded owner is alive, and every
other case either names why the owner is dead or says that no record exists.

The owner record belongs to a launch that is REAL (CTL-23). The claim takes the
name's lock and creates the lock file empty; the wrapper writes its identity
into it only after every refusal that can still happen (a bad route, a bad
continuation count, blocked accounts, a missing credential file or key), and
`pi-impl.sh` touches the name's own `.wt`, `.route`, `.thread` and `.done`
records only after the same point. A launch refused earlier therefore leaves the
previous owner's identity and the previous run's records byte-identical, so a
name that never started cannot read as `DIED`, and a refused first launch leaves
no evidence that would refuse its retry. What it does leave is the empty lock
file, which `job-check.sh` reads as its own state: an empty lock, no stream and
a lock nobody holds is `NOT-STARTED` (red, exit 1); the same empty lock while a
wrapper holds it is that wrapper still preflighting and stays `RUNNING`; a lock
with unparsable content, or an empty one beside a stream, keeps the
no-owner-record wording because nothing says the name was only claimed. The same
kernel-lock probe is applied whenever the recorded owner is dead: a resume of a
`DIED` name holds the lock while its record still names the previous owner, and
that reads `RUNNING (preflighting, previous owner gone)`, not `DIED`; the same
record with a free lock is `DIED`. `CONTROLLER_RUN_FORCE=1` follows the same
rule: the evidence preflight only decides that a retirement is wanted, and the
retirement into `retired/<run>/<utc-stamp>/` runs together with the owner
record, once the launch is real, so a forced launch that is refused moves
nothing. Known limit (CTL-25): the lock probe itself takes `flock -n` for about a
millisecond, so a claim landing in that window is refused as `already owned by
pid <unknown>`.
The recovery the reader owes a controller does not stop there: a killed wrapper
usually dies before writing `<run>.thread`, and a controller without a thread id
can only restart (about an hour of re-orientation). So the id is READ from the
run's own stream — pi's first `session` event, Codex's `thread.started` — printed
as `thread: <id> (recovered …)`, and the exact `resume:` command printed beside
it. A stream with no id says `thread: none`; the file is never written by this
read-only check and no id is invented.

`job-status.sh` applies the same rule to a run that still has a `.live`: an
`ACTIVE`/`WRAPPER-DEAD` verdict comes from the owner record, and the payload's
own pid is only the fallback when no record exists (the row then says
`owner-record=none`). A dead wrapper with a live agent is its own state — the
row says `wrapper-dead-agent-alive` — named with the agent's pid and the pid of
what that agent is running:
the wrapper's death does not stop the work, and the only actionable process
left is the agent's tool.

## Bounded auto-continue

The observed DeepSeek stall ended with `turn.completed` immediately after a
reasoning item. `codex-impl.sh` resumes that same Codex thread only when this
is the last item in the completed turn. The route default is two attempts for
DeepSeek and zero for Luna; `CODEX_AUTO_CONTINUE` overrides it. Every attempt
is bounded by that count and recorded in `<run>.autoresume.log` and the `.done`
marker. This addresses the detected stream shape while leaving ordinary clean
turns alone. Stale `.done`, `.jsonl`, and `.err` evidence is refused for new
runs. Resume mode intentionally bypasses that new-run collision guard so a
crashed continuation can reuse or rewrite its own output; a completed resumed
run remains distinguishable by its `.done` marker.

## Recover and schedule Codex work

`resume-usage-limited.sh` scans recent completed streams for a `turn.failed`
usage-limit message, reads the saved thread id, route, and explicit `<run>.wt`
worktree map, then calls the existing implementer on that same thread. A
missing map is a refusal; the event stream is never used to guess a worktree.
The default `naf-` exclusion keeps another controller's runs out of this
helper; `RESUME_EXCLUDE_PREFIXES` configures the space-separated prefix list.
The helper skips successful runs, already-resumed names, and live resumed
wrappers. A per-resume `flock` claim is held until the wrapper exits, which
prevents two scans from launching the same run even if both pass their earlier
eligibility checks. For a dated retry, it compares the GNU `date -d` epoch,
after stripping the ordinal suffix, with the current epoch and skips a run that
is still in the future. The source message has no timezone fact, so no zone is
invented. Time-only retry messages retain immediate recovery. `--dry-run`
applies the same map, prefix, live-process and future-retry checks without
launching jobs. `start-after.sh` provides a separate UTC launch time when an
operator wants to schedule work.

## Gate slot scheduling (two slots by default)

`gate-run.sh` requires two distinct absolute lock paths from local controller
configuration (`CONTROLLER_GATE_SLOTS`, 1 to 8, changes the count; the default
stays 2 because the controller devcontainer is memory capped and was OOM-killed once;
the slot lock rule is in the README). Its refusal names `.env.controller.local.example`,
`CONTROLLER_GATE_LOCK`, and `CONTROLLER_GATE2_LOCK`. It tries each slot without
waiting; when all are occupied it polls all locks with non-blocking attempts
every 5 seconds and takes whichever frees first. A progress line every 300
seconds makes a long wait visible. It does not invent a lock path or launch
outside the configured locks. The command runs from the caller's project
directory so Run-Gate reads that project's lane declaration.

## Admission occupancy is a record, not an inference from an mtime

Remote-gate admission state exists ONLY as `flock`s on
`$CONTROLLER_HOME/remote-gate-locks/<host>.<admit|slotN>`. Until AGC-56 nothing
exposed that state, so every "who holds this host" answer was derived from a
file mtime or from `/proc/locks` -- and both are actively wrong rather than
merely uninformed:

- an mtime answers "when did this file last change". `v1001.slot5` carried
  `08:08:48` and was FREE while `slot1..3` carried `11:17:31` and were HELD,
  and `slot4` carried the same `11:17:31` and was FREE: one mtime value covered
  both a held and a free slot. A peer's "all eight v1001 slots FREE" came from
  this reading while its own clients held four.
- `/proc/locks` is not a usable signal: `grep -c <inode> /proc/locks` returned 0
  for inodes that were provably held.

The sound read is `flock -n "<slot file>" true` (exit 0 free, non-zero held).
It agreed exactly with a `/proc/<pid>/fd` link count (slots 1-3 HELD, 4-8 FREE)
on both hosts at 11:32, 11:39 and 11:42. `remote-gate.sh status --occupancy`
(and its pass-through `ctl gate-slots`) IS that read, and it is the only
supported one: it takes each flock and drops it immediately, so a monitoring
command can never hold a slot and make the next lane wait.

The flock is the source of truth but cannot say WHO holds it, so the acquisition
path writes `<host>.slot<N>.holder` beside each slot it takes (`pid`, `run`,
`weight`, `started_utc`, `host`, `slot`, `controller_home`; one `KEY=value` per
line, written through a temporary and renamed) and removes it on release -- only
in the process that owns the slots, because closing a subshell's inherited
descriptor does not release the owner's lock and removing the record there would
erase a held slot's identity for the rest of the run. The record is deliberately
ADVISORY, and the reader combines the two facts instead of trusting either: with
the flock held it prints the record's identity, and with the flock free it prints
`STALE-RECORD` plus the recorded pid's presence, because a killed writer that
never reached its release leaves a record that would otherwise read as an
occupied slot. A held slot whose recorded pid is absent is still HELD (the lock
is the admission), and a slot file the reader cannot open is `UNREADABLE`, never
`HELD`: a failed read is not occupancy.

`controller_home` is in the record because the lock directory is
per-`CONTROLLER_HOME` (the open AGC-30 clause: two controller homes can
over-admit the same host and see only their own locks). That reconciliation is
out of scope here; the field exists so a later fix can attribute a record to the
home that wrote it instead of guessing from a pid.

Rejected alternatives: reading mtimes (wrong in both directions, and the failure
reads as a confident answer); parsing `/proc/locks` (wrong for held inodes);
making `status` take the slot while it prints (it would turn a read into an
admission and starve the next lane); and letting the record be authoritative (it
cannot be, because a killed writer's record outlives its lock).

## Bounded session read-back

The compaction recipe for Claude Code controllers is the `readback` preset of
`nyxloom-harness extract` (see root `AGENTS.md`); it keeps operator turns whole.
`build-readback.py` below is the older character-budget builder and its cut can
truncate operator material.

`build-readback.py` requires the session path, runs directory, marker and
output path as arguments. Its total `--budget-chars` cap covers all four
sections; when the output is too large, it shares the remaining space across
the sections and marks the result as trimmed. Missing markers and a failing
`nyxloom-harness extract` command fail instead of producing a partial
read-back.

## Compaction recovery hooks

`hooks/ctx-hooks.py` exists because a compaction is the one moment a long
controller session cannot recover from alone. The decisions below follow from
the documented harness facts (measured in `docs/design/ctlstat/`):

- **The hook never fails the session.** A hook that raises, hangs or exits
towards the harness does not merely lose the readback, it can block the
compaction itself. So every path exits 0, the extract runs under a 15 s
default / **20 s hard cap**, and a failure is made visible in two safe places
instead: one log line, and (on `session-start`) the exact command to build the
readback by hand. A failure is also recorded durably in
`readback-state-<session_id>.json` (state is per session), because the next
session reads that state, not the log.
- **The whole session is the goal anchor's source, but the anchor is opt-in.**
`pre-compact` runs the preset WITHOUT `--goal-prompt`: a controller session's
anchor is its `plan.yaml`, and its goal shifts (AGENTS.md). A SPAWNED session
(`--session-kind spawned`, or `--goal-prompt`) asks for its first prompt; a
`--goal-file` pin wins over both. The same flags are repeated in the manual
fallback command, so a hand-built readback keeps the same anchor. A PreCompact
fired inside a subagent builds nothing unless a kind is named (it would renumber
and re-mark the controller's state). `--redact-pattern` /
`CTX_READBACK_REDACT_PATTERNS` reach the extract. A pattern can itself be a secret.
The hook shows `<REGEX>` in every command it logs, stores or prints. When patterns are configured it also withholds
the extract's error text from its records (nyxloom 0.13.0 prints an invalid pattern there) and rewrites the
readback's `[redacted paragraph -- matched ...` placeholder lines to `[redacted paragraph]` (0.13.0 names the
matching pattern there). A readback built by hand is not rewritten, so never put a literal secret into a pattern.
- **One hook, one threshold per kind, no number compiled in.** The tracked hook
replaced an untracked 203-line copy that told the controller "auto-compaction is
the only limit: never stop" (it contradicts the operator's 2026-11-18 handover
decision: auto-compaction is not a safe handover) and hard-coded a 500k ceiling.
Since 2026-11-24 (operator) no ceiling and no `autoCompactWindow` enter the policy:
the named thresholds are the one place the wording changes. Below 200k the controller
persists at boundaries, from 200k (urgent from 250k) it writes the handover and launches
`compact-resume.sh` itself, and from 300k a `PreToolUse` deny forces that after a
15-call grace (`controller.force_grace_calls`, DEC-015); the `stop` hook adds a
`decision:block` backstop at the same 300k (once per fill band, auto-compaction is
disabled). An agent finishes or returns PARTIAL from its own threshold. The read
order after a compaction is the READ FIRST line of the newest handover block,
so a handover edit needs no hook edit.
- **State, not a checkout path.** The state directory comes from a flag, then
`CTX_STATE_DIR`, then the nearest `.controller-state` at or above the hook
input's `cwd` (a controller that `cd`s into a worktree keeps its state). No
repository path, transcript path or 30000/10000 budget is compiled in; the
budgets are flags/env with those documented defaults.
- **The numbering is crash-safe.** `readback-<session_id>-N.md` takes one past
the session's highest number ON DISK, not one past a counter in a state file, so a state file lost to
a crash cannot make a later readback overwrite an earlier one. The previous
readback's marker is read from state and passed as `--since`, which is what
makes two consecutive readbacks never duplicate each other (with a tool that
prints a marker line; nyxloom 0.13.0 prints none).
- **What is passed is probed, not versioned.** A newer `nyxloom-harness` takes
`--tail-prose-tokens`, `--goal-file` and `--goal-prompt`; the installed 0.13.0 lists
none of them and refuses an unknown option with exit 2, which made every automatic
build fail. The hook asks `extract --help` and passes each of those three only when
its help lists that exact option NAME (whole name: a longer option that merely
contains it does not count), over stdout and stderr; a probe that cannot run, times
out or exits non-zero offers nothing, because the command without them works on
both versions. A version number was rejected as the source: it records what the
tool was, while the help text records what it does today. The probe runs only
where a command is built or printed (`pre-compact`/`build_readback`, and
`session-start` when it is about to print the by-hand command); `statusline`,
`post-tool-use`, `pre-tool-use` and `stop` build nothing and start no process.
The probe and the extract share the ONE build budget (15 s default, 20 s hard cap):
the probe gets at most 5 s, the extract what is left, and nothing left is the
existing timeout failure, so a hanging probe cannot buy the build a second budget.
- **A redaction is never dropped.** `--preset`, `--budget-tokens`, `--since`,
`--no-color` and every `--redact-pattern` are always passed, whatever the probe
says: leaving a pattern out would produce a readback with unredacted secret text,
while a refused pattern fails the build loudly. The alternatives -- dropping
patterns for an old tool, or refusing to build at all -- were rejected because one
leaks and the other loses the readback for a fixable reason. The options that were
asked for and left out are recorded as `dropped` (option names only) in the hook
log record and in the readback state, and the stored, printed and by-hand command
shows what was really used. A pattern can itself be a secret. The hook shows `<REGEX>` in every command it
logs, stores or prints. When patterns are configured it also withholds the extract's error text from its records
(nyxloom 0.13.0 prints an invalid pattern there) and rewrites the readback's `[redacted paragraph -- matched ...`
placeholder lines to `[redacted paragraph]` (0.13.0 names the matching pattern there). A readback built by hand is
not rewritten, so never put a literal secret into a pattern.
- **A subagent's own transcript is used.** Inside a subagent the hook input's
`transcript_path` is the PARENT's transcript (measured 2026-11-14); reporting
the parent's fill caused a false "past 200k" note that made a subagent stop
early. The hook resolves
`<parent dir>/<session_id>/subagents/agent-<agent_id>.jsonl` and reports nothing
when that file is absent, rather than substituting the parent's size.

None of this replaces the harness's own compaction: on a harness with no
PreCompact hook the session builds its own readback on resume with the same
command (see
[`docs/design/ctlstat/HARNESS-COMPACTION-CHECKLIST.md`](../../../docs/design/ctlstat/HARNESS-COMPACTION-CHECKLIST.md)).

## Queue lane validation

Each `queue_lanes` value is one non-empty `project|lane` pair. The shared
host-table reader rejects missing sides or extra separators before start or
status operations use the value. Rejecting malformed entries at load avoids
repeated queue retries against a lane that could never be dispatched.

## Gate each host action by identity

`hx.sh`, the queue and the remote gate use the same local host table. Host identity rests on
three things, and only the second is optional:

1. **Always, on every remote command: the on-host `guard`.** It runs under `set -e` before the
   requested command and fails closed (`GUARD-FAIL`, exit 98). It tests the host's canonical
   hostname and the provider-assigned server identity against values FIXED IN THE HOST TABLE
   beside the ssh argv.
2. **Opt-in: the provider control-panel check (`api_check`).** It is ON only when
   `CONTROLLER_HOST_API_CHECK_REQUIRED` says so, and OFF by default (operator decision
   2026-12-10, after a provider HTTP 503 refused every remote gate while SSH and the hosts were
   healthy). One switch governs all entry points through `controller_host_api_check` in
   `lib.sh`; `remote-gate.py` applies the same vocabulary. `CONTROLLER_REMOTE_API_CHECK` selects
   which command runs, it does not enable the check.
3. **Transport binding.** The ssh argv names an explicit `user@address`, pins an
   alias-bound `known_hosts` file and sets `StrictHostKeyChecking=yes`, so an answered SSH to
   the alias proves it reached that address and that the host is alive.

Adding a provider API call to that set adds a third party's AVAILABILITY to every host action;
it adds no identity that (1) and (3) do not already prove for the addresses the table pins.
The periodic resource probe in the queue (`probe`) uses the guard and skips the provider call
even when the switch is on, because it is read-only and runs far more often than a lane launch.

## Replace live queue code only after draining it

The checked-in queue is canonical, while an installed copy may be executing
for hours. The update procedure pauses new work, waits for the current remote
run to finish, confirms both that `.current` disappeared and that the final log
line records the loop observed the pause, then stops the loop and waits for its
PID marker to disappear before atomically replacing same-filesystem staged
files. A TERM during an in-flight lane exits the loop without clearing
`.current`; a stale marker needs evidence-based diagnosis. Fixed sleeps or
deleting the marker do not prove the remote run ended.

## Why remote-gate requires a pinned, bound PASS

A remote run is successful only when the wrapper can prove both parts of the
claim: this invocation's record contains a pinned Run-Gate PASS for the
requested lane (or exact shard), and the runner's whole checkout line binds the
host checkout to the requested commit. The run record is created before the
wrapper classifies the outcome, so a missing or unparseable verdict cannot
inherit the runner's zero status. It returns the runner's non-zero status, or 1
when the runner returned zero without the required evidence.

The unknown-lane usage/refusal code is based on the structured result record
and the committed lane declaration, not on parsing human-readable `lane.log`
text. That keeps the refusal identifiable when its diagnostic file is absent
or its wording changes. The known-lane suggestion is printed only if the
expected diagnostic was actually extracted; otherwise the message directs the
operator to the run record without claiming the list is shown. These checks do
not replace the narrow outcomes: an unbound PASS is exit 3, lane-local OOM is
76, and `BUDGET_EXCEEDED` retains Run-Gate's own non-zero code.

## Why admission weighs measured CPU, and why a duplicate is refused

The old weight had no CPU term at all (`weight` MiB against a MiB budget), and
the only pressure feedback, PSI, is a MEMORY signal, so CPU over-admission never
fired: two co-admitted `suite` lanes ran one TAP subtest a median 1.79x slower
(worst 3.9-5.7x) while being admitted perfectly happily. The obvious fix —
weigh the lanes' declared `resources.cpus` against the host's cores — is
knowingly wrong: every lane inherits ONE shared environment cap, and a peer
measured its own `--cpus 3` R2 lanes at 0.3-0.9 vCPU each, because mutation is
serial, so the cap sum overstates real demand about 3x and would
over-serialise a campaign. Admission therefore weighs MEASURED demand (the
project's committed `run-gate.footprint.json` at the judged commit, or the
operator's own third weights-table column), and prefers `avg_median` over the
peak for the same over-serialisation reason. A lane with no measurement is
printed as `cpu unmeasured`, never zeroed: a silent zero would certify an
unmeasured demand as measured, which is the invented-default hazard the kit
refuses. Rejected alternatives: a per-environment CPU budget instead of a
per-lane term (it says nothing about what the lanes in it cost), and a special
case for R2-class lanes (the measurement covers them once they are recorded).

A duplicate launch is refused in the WRAPPER, not in run-gate. run-gate's own
in-flight record keyed by `(project_dir, lane)` deliberately FOLLOWS the first
run (RW-14/R-39e), and run-gate is a separately released project with its own
revision and gate; the wrapper's claim keys on the same pair, so the
controller-visible behaviour is what changed. The owner test is a conjunction
of pid, that process's start time, the pid namespace and the boot id, because
`/proc` alone cannot tell "dead here" from "a pid that belongs to another
namespace": the first cut (pid only) read a killed wrapper in the same
namespace as UNKNOWN, i.e. a stale refusal. Unknown now means LIVE
(fail-closed), and only provable death lets a claim be ignored.

Liveness states are kept apart for the same reason a "could not determine" is
never reported as an observation: `unreachable` (this client could not read the
host) is not `stalled` (the worker's own stamp stopped advancing), and neither
is inferred from lane output, which a silent lane does not produce. A stall is
counted in consecutive unchanged READS rather than seconds so that no test or
assertion depends on host speed.

## Why the pass-through separator belongs to the rendered job, not to the caller

`remote-gate.sh <host> <pdir> <lane> <sha> [-- extra lane args]` has two option parsers in the path, not
one: the caller's `--` separates the wrapper's own argv (that is how the wrapper stops reading `--base`,
`--collect-store`, …), `remote-gate.py`'s `--` separates its `run` subcommand's argv, and run-gate then has ITS
OWN option position, which ends at the first `--` in *its* argv. A pass-through word written straight after the
lane word (`run-gate r2 --shard 2/8`) therefore lands in run-gate's option parser and is refused
(`--shard, --merge-shards, … are assay-only; lane 'r2' has kind 'command'`); it has to arrive after run-gate's own
end-of-options marker (`run-gate r2 -- --shard 2/8`), where run-gate hands it to the lane as `lane_args`. The
chosen owner of that marker is the RENDERED JOB (`JOB_TEMPLATE`'s `args+=` lines), for three reasons: the job is
the only place that composes run-gate's argv at all, so the rule lives where the argv is built; the wrapper's
`.sh` and the runner's `.py` are installed by different mechanisms and updated at different times (the wrapper is
read from its checkout, the runner is snapshotted from `origin/main`), so a rule stated once in the job cannot
disagree with itself across that gap; and the caller then only has to say *what* they want passed, never *where*.
The price of that ownership is that EVERY pass-through word is a LANE word: a run-gate option cannot ride the
pass-through any more (it would have to be a named wrapper option, or `--base`), because the wrapper cannot
tell a lane flag from a run-gate flag without duplicating run-gate's own option vocabulary -- a list that lives
in `run-gate-project/run_gate.py` and would silently drift. The measured evidence that this price is right: the
callers who needed the pass-through needed it for `--shard K/N`, which is a lane flag, and no caller in this
repository passes a run-gate option through it.
The one thing the job cannot do is undo a separator a caller already typed, so both layers strip a leading `--`
(`remote-gate.sh` after its arg loop, `lane_extra()` in the runner — idempotent, so a double strip is a no-op).
That convergence is deliberate: the older two-marker spelling was a working workaround, and a caller who used it
must not suddenly get a doubled separator. The rejected alternative is keeping the marker in the wrapper
(`remote-gate.sh`'s `run_args` tail): it would make the wrapper's argv correct while leaving the runner's own
`run` entry point, the `job.log` echo and the mutation target of `remote-gate-base-after-pass-through` describing
different argv. `CONTROLLER_REMOTE_DRYRUN=1` printing `EXTRA` and the composed argv is what makes this inspectable
without a launch: the defect that prompted the rule cost six shards, each returning `verdict=ERROR exit_code=2`,
while the dry run reported only slots and the commit.

## Keep validation in the registered gate

The `suite` lane runs in `tester-unified` and covers fake-root behavior,
`bash -n`, available ShellCheck, and hand-mutated guard checks. It is not
registered for release. New behavior therefore gets reproducible test
evidence without adding a controller release lifecycle.

## Copy hand-written skills instead of giving them a `skills` verb

cli-extended's `skills` verb is the right owner for a tool whose skill is
package data: it stamps the installed copy and `skills check` exits 1 when the
source moved on, so staleness is a check that can fail. Two of this estate's
skills have no such owner — assay and run-gate carry hand-written, repo-level
`SKILL.md` trees and ship no `skills` verb — and a consumer that copies one by
hand reads it forever, which is exactly how the 2026-11 refresh found a
run-gate skill describing "rev 49, unreleased" for a released 25.6.0. (fleetd
was the third; it adopted the verb while this refresh was in flight, which is
the intended way for an entry to leave this list.)

The alternative, giving each of those tools a `skills` verb, is the better
long-run answer and is filed as backlog entries against each tool. This script
exists because that answer is not available today and an agent that installs
skills by hand today still deserves a check that can go red. It is deliberately
narrow:

- **Ownership, not adoption.** It writes only the directories named in its
  `SOURCES` list, and only into a directory carrying its own
  `.controller-skills-stamp.json`. A directory without that stamp is somebody
  else's (`~/.claude/skills/synced`, a tool-installed skill, a hand copy) and is
  refused rather than replaced. A directory with the stamp whose bytes no longer
  match the stamp is a *local edit*, refused unless `--overwrite-modified`; a
  directory whose bytes match but whose source digest moved is *stale*, which
  install does repair. Conflating those two would either clobber an operator's
  edit or leave a stale copy in place, and both are failures this estate has
  already paid for.
- **Digest of the tree, not the file.** A skill directory may grow a reference
  file; the stamp covers relative path plus bytes, so adding one is a source
  change and not an invisible no-op.
- **Two destinations, same as cli-extended.** `$CLAUDE_CONFIG_DIR` (default
  `~/.claude`) and `~/.agents`, because an agent harness may read either.
- **No lifecycle, no release.** The controller kit is validation tooling, not a
  release lane (see "Keep validation in the registered gate"), so the script is
  a script with a shell test and no packaging.

## Keepalive age uses the observed route policy

`promptCacheRequested` records what the caller asked for and is only a lower bound on cache lifetime. It is not a safe
ping age: a `5m` request can still be cached hours later. The keepalive therefore keeps the transcript's requested
value separate from the typed `context.keepalive.observed` policy's empirical `observed_safe_ping_age_seconds`, keyed by provider and
`requestedModel`.

**A real assistant record carries no `provider` field**, and that is a measured fact, not a guess: across 65 transcripts
and 24,117 assistant records, `requestedModel` appears on 24,081, `promptCacheRequested` on 24,073 and `provider` on
NONE. The provider is therefore a REFINEMENT, never a requirement. When the record names one, the policy looks up that
exact `observed[provider][model]`. When it does not, the route resolves by `requestedModel` alone -- and only because
exactly one provider claims that model (`deepseek-v4.1-flash-eco-1214` -> opendesign; `claude-sonnet-5-5`, `claude-opus-5-5`
and `claude-haiku-5-5` -> anthropic). Zero claimants and two claimants both mean `unknown`, logged as
`ttl unknown; keepalive not armed for this route`, so ambiguity is refused rather than guessed, and a named provider
never falls back to the model-only rule. The suite's default assistant fixture emits no provider either: a fixture that
FABRICATED the field made an earlier version of this policy look green while it armed nothing in production. Rejected:
requiring the provider field the transcript never writes (that is what disabled the watcher on the branch that first
added this policy, rather than on `main`, which is uniformly wrong the other way -- one window for every route), and
joining on `api-request-route` records, which carry transport labels but no `requestId` and are absent from every
claude-model session.

The selected assistant record's timestamp is response-arrival time, not call time; the transcript has no persisted
call timestamp. The policy reserves a bounded `response_anchor_margin_seconds` and then opens a configured
`window_seconds` before the observed safe age. Open Design DeepSeek is configured at 6900 s observed safe age, 300 s
margin and 600 s window, so the eligible response age is 6000-6600 s (100-110 min). Anthropic's model entries are
configured policy whose numbers currently preserve the PRIOR 3300-3540 s (55-59 min) range: 3600 s observed age, 60 s
margin and 240 s width. They are configuration, not a legacy constant the code still holds -- the script no longer
contains one. The named 110/100-minute DeepSeek values remain in
`ctl-keepalive.sh` as operator provenance; the suite asserts that the
policy-derived endpoints still match them. Rejected: deriving the ping age from the requested TTL, inventing a call
timestamp, or silently applying one provider's age to an unmeasured route.
