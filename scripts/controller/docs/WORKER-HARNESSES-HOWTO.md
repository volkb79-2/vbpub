# Worker harnesses — how to launch, steer and read a worker you own

Operator rule (2026-12-25, DEC-021): the **controller** stays on its own account (today
`opendesign:github2`); **child agents** are started on another account (today `opendesign:volker`).
A worker is launched so a human or controller can steer it mid-task — prefer a **tmux pane** (every
harness here runs under tmux), not a headless print-mode run, so you can type into it and read it
later.

## 1. Launch a claude worker in its own window

```
scripts/controller/claude-window.sh --account opendesign:volker --new-window \
  --name agent-<label> --cwd <worktree-or-repo>
```

It prints the pane id (`%NN`) on stdout; progress on stderr. Options (`--help`): `--topic NAME`
(with auto-create/registration), `--resume <id>`, `--pane %N|name` (existing dead or shell pane
only), `--new-window`, `--ignore-tmux`, `--prose-from <old-id>` (pasted unsent), `--account`.
The default target is the current tmux pane (`$TMUX_PANE`). `remain-on-exit` is on: an exited
session leaves a readable, respawnable pane.

**Volker startup can outlast the readiness timeout (CTL-232, minor issue):** the launcher waits for
an IDLE prompt box and exits 3 after 30 s, leaving the pane open. Its timeout message names what the
last capture showed: `still BUSY/STARTING` (an `esc to interrupt` busy line), `shows its prompt box
but NOT an idle one` (the box is drawn but the input row is not an empty `❯` row — text or a
placeholder/tip is in it), `NOT LOGGED IN`, or only `did not show its prompt box` when no box shape
is visible. An `opendesign:volker` pane can still show the prompt box shortly after that timeout: do
not treat the line as failure; capture the pane (`tmux capture-pane -p -t %NN | tail -5`) and send
once the box is idle (not while `esc to interrupt` is shown).

## 2. Send a prompt / steer to ANY harness pane

`scripts/controller/ctl-pane.sh` is the harness-neutral contract (AGC-19): one tmux mechanism for
every harness, the pane ALWAYS named explicitly.

```
scripts/controller/ctl-pane.sh send <pane> <file>       # paste file text + Enter
scripts/controller/ctl-pane.sh send-text <pane> '<text>' # short inline steer
scripts/controller/ctl-pane.sh read <pane>              # visible screen, verbatim
scripts/controller/ctl-pane.sh wait-idle <pane> [SECS]  # until the screen stops changing
scripts/controller/ctl-pane.sh exists <pane>            # 0 if pane exists and is not dead
```

- A missing or dead pane exits 2 (loud, never a silent no-op).
- `send` does NOT prove the harness SUBMITTED the text: after sending, `read` the pane and decide
  yourself. A busy Codex pane can sit on a paste in its composer (20+ min measured); `codex-tmux.sh
  --steer <pane> <file>` has the receipt-checking variant for codex.
- `read` returns the visible screen, not scrollback (`tmux capture-pane -p -S -N -t %NN` for more).

## 3. A pi controller

```
scripts/controller/pi-ctl-launch.sh --fresh <topic>      # NEW pi controller conversation (default)
scripts/controller/pi-ctl-launch.sh --resume <topic>     # continue the recorded conversation
```

Options (`--help`): `--topic NAME` (alias of the positional topic), `--print-command`, `--pane
%N|NAME` (existing dead or shell pane only), `--new-window`, `--ignore-tmux`, `--prose-from
<old-id>` (pasted unsent), `--provider P --model M --thinking T` (route override), `--agent-dir
PATH` (subscription account selector).
For a pi worker driven by a launcher that supports RPC (`PI_TRANSPORT=rpc`, `pi-impl.sh`), steer with

```
scripts/controller/pi-run-ctl.sh <run> steer - <<'EOF'
<text>
EOF
```

`pi-run-ctl.sh <run> state|steer|abort|compact [text|-]`; see README.md "pi RPC" section.

## 4. Headless jobs and reviews

`scripts/controller/ctl -H <harness> job …` (harness `pi|codex|claude|opencode`) runs an
implementation job to completion; `ctl -H <harness> review …` a review. `-H` is a ctl-level flag and
MUST precede the verb. `-r|--role implementer|reviewer|series-reviewer` sets the cross-harness role
(`job` defaults to implementer, `review` to reviewer). Headless runs are NOT steerable mid-task — use
them for a finished task, a pane when you want to steer.

## 5. Codex panes

`scripts/controller/codex-tmux.sh` starts the Codex TUI in a tmux window and pastes the brief;
`codex-tmux.sh --steer <pane> <file>` delivers into a running pane with a receipt.

`scripts/controller/codex-window.sh` (CTL-236) starts a Codex CONTROLLER session bound to a topic
(no brief paste): `ctl -H codex start --new-window --topic <topic> [--prose-from <old-id>]
[--account codex:<acct>] [--model M] [--effort E] [--pane %N|NAME]`. It prepares the topic
(STATE/PRIME/session dir), waits for the Codex composer (`›` row), commits the registration in
`sessions/index.tsv`, then pastes any seed prose UNSENT. Codex has no `resume` launcher (no
launch-time session id): a successor is `ctl -H codex start --topic <topic> --prose-from <old-id>`;
for self-compaction use the save path `ctl compact --self --no-resume` and a fresh session.
A Codex controller pane shows no context-pressure notes (the `ctx-hooks.py` hooks are Claude Code
hooks); the controller tracks its own context and the model window applies.

## 6. Accounts (today)

- Controller: `opendesign:github2`. Children: `opendesign:volker` (DEC-021).
- `claude-window.sh --account <label>` / `pi-ctl-launch.sh --agent-dir <path>` pick the account;
  the harness HOME encodes the (provider, account) pair (memory `harness-home-encodes-provider-account`).
- A worker launched from a controller pane inherits that pane's exported `CTX_TOPIC` (an explicit
  carrier always wins over a `--name vbpub-<topic>` derived name). Put
  the child in its own `--name`
  (`agent-<label>`) so its window is recognisable, and note that its hook notes/state paths will
  follow the inherited `CTX_TOPIC` unless the launch env unsets or overrides it.
