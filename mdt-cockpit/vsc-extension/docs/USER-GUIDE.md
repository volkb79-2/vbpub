# Use MDT Cockpit Companion

## What it does

The extension opens VS Code terminals attached to tmux sessions that remain in
the running `mdt-cockpit` devcontainer. It runs as a **workspace extension** in
the remote VS Code extension host, where `mdt-tmux` and the tmux server are
available.

The extension does not restore sessions automatically on reconnect. VS Code
may restore its own terminals, so automatic extension restore could create
duplicate tmux clients. Start a restore when you want it from the Command
Palette (`Ctrl+Shift+P` / `F1`).

## Install a local VSIX trial

The extension is currently supplied as a local `.vsix`; it is not in the
Marketplace.

1. Connect the VS Code window to the running `mdt-cockpit` devcontainer.
2. Obtain a decoded `mdt-cockpit-companion-0.1.0.vsix` from the developer. The
   tester lane exports a base64 artifact that must be decoded first; the
   [developer guide](DEVELOPER-GUIDE.md#compile-test-and-package) describes it.
3. In that connected window, run **Extensions: Install from VSIX…** and select
   the file. Install it into the remote devcontainer window, not only into the
   local VS Code extension host.
4. Reload the window if VS Code asks.
5. Run **Developer: Show Running Extensions** and confirm MDT Cockpit
   Companion is running remotely.

An extension installed from a VSIX does not receive Marketplace auto-updates.
Install a newer VSIX manually when one is provided. To remove the trial, use
the Extensions view in the connected window and uninstall **MDT Cockpit
Companion**.

VS Code's [remote extension guide](https://code.visualstudio.com/api/advanced-topics/remote-extensions)
describes installing an unpublished VSIX into a window connected to a remote
environment. See also [Install from a VSIX](https://code.visualstudio.com/docs/configure/extensions/extension-marketplace#_install-from-a-vsix).

## Commands

| Command | Behavior |
|---|---|
| **MDT Cockpit: Restore Detached tmux Sessions** | Creates one VS Code terminal for every session with no attached tmux client. This includes `IDLE` shells. Sessions already attached to another client are skipped. A second restore does not create duplicates while a session terminal is already opening. |
| **MDT Cockpit: Open tmux Session…** | Shows each session's class, label/name, id, window and pane counts, client state, reason, and path. Opening an attached session asks for confirmation because clients share input. |
| **MDT Cockpit: Gather Sessions into…** | Selects the destination session, then opens `mdt-tmux gather` in a visible terminal. Detached sources are the default. Including attached sources needs a warning confirmation; the CLI still previews the plan and asks about each source. |
| **MDT Cockpit: Clean tmux Sessions…** | Offers the normal cleanup set or, after a warning, the `REVIEW` candidates too. The CLI prompts per candidate by default; `a` approves the current and remaining candidates, while `q` stops and keeps the remainder. |
| **MDT Cockpit: Configure Restore Behavior** | Opens the setting for optional interactive cleanup before a manually requested restore. |

To leave a tmux session without ending its processes, detach with the configured
tmux prefix followed by `d` (the default prefix is `Ctrl+Space`). The client
keybinding snippets and tmux window bindings are documented in
[`templates/vscode/README.md`](../../templates/vscode/README.md). Those keys
switch tmux windows inside the current session; the extension's session picker
chooses among separate tmux sessions.

## Settings

| Setting | Default | Scope | Description |
|---|---:|---|---|
| `mdtCockpit.tmuxCommand` | `mdt-tmux` | Machine | Command name or path used in the remote extension host. Set this if `mdt-tmux` is not on that process's `PATH`. |
| `mdtCockpit.cleanBeforeRestore` | `false` | Window | Before the restore command, run interactive `mdt-tmux clean --all`. This offers the normal candidates plus `REVIEW` candidates; it does not mean every session is offered. |

Cleanup before restore runs only when you invoke **Restore Detached tmux
Sessions**. It is interactive. The CLI prompts per candidate; `a` approves
that candidate and the remaining eligible sessions, while `q` or Ctrl+D keeps
the remainder.
`mdt-tmux` excludes attached, current, and kept sessions when it selects
candidates, then refreshes eligibility before each end and skips any session
that no longer qualifies at that check. Enable terminal shell integration in
VS Code to use this option. If that setting is disabled, restore stops with an
error before cleanup starts. If shell integration is enabled but never becomes
available, the cleanup terminal stays
open while the extension waits; close that terminal to cancel. Restore does
not start, and the extension reports the cancellation. If a cleanup command
fails, its terminal stays open for inspection. Turn off the option to restore
without cleanup.

## What survives

The extension can reconnect only to tmux sessions in the still-running
container. A VS Code window or server reconnect leaves the tmux server alive,
but a container restart, rebuild, or OOM ends its shells and processes. The
extension cannot recover a process that has already ended.

The templates enable persistent VS Code terminals as well. If a terminal was
already restored by VS Code, the extension sees its tmux client and skips it
during **Restore Detached tmux Sessions**. Use **Open tmux Session…** if you
deliberately want another client attached to that same session.

## Troubleshooting

| Symptom | Check |
|---|---|
| `Cannot find 'mdt-tmux' in the remote extension host` | Confirm the command is installed in the devcontainer and available to the remote extension host. If it is only added by an interactive shell startup file, set `mdtCockpit.tmuxCommand` to the executable path. |
| `list --json` returns invalid or unexpected data | Run `mdt-tmux list --json` in a terminal in the devcontainer. Confirm the cockpit image and CLI have the extension's expected JSON output. |
| Restore reports that there are no detached sessions | The sessions may already have clients, including terminals restored by VS Code. Use the picker to inspect them. |
| Cleanup-before-restore stays waiting | If shell integration is enabled but does not arrive, close the `MDT tmux cleanup` terminal to cancel. Restore does not begin after cancellation or failed cleanup. Then enable `terminal.integrated.shellIntegration.enabled`, or disable `mdtCockpit.cleanBeforeRestore`. |
| A gathered session's other client changes or detaches | This can happen when explicitly including an attached source and moving its last window. Let `mdt-tmux` show its plan; cancel at a prompt if the move is not wanted. |

For CLI-level classification, keep rules, and safeguards, see the
[`mdt-tmux` consumer documentation](../../docs/CONSUMERS.md#persistent-vs-code-terminals).
