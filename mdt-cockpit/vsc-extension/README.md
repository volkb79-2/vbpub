# MDT Cockpit Companion

The MDT Cockpit Companion is a VS Code workspace extension for reconnecting to
tmux sessions that are still running in the `mdt-cockpit` devcontainer. It
calls the existing `mdt-tmux` CLI for session discovery and guarded actions.

The current V1 is distributed as a local VSIX for trial. It is not published
to the Visual Studio Marketplace. Restore is always explicit; installing the
extension does not automatically attach terminals when VS Code reconnects.

## Guides

| Audience | Guide |
|---|---|
| VS Code users | [Install and use the extension](docs/USER-GUIDE.md) |
| Extension contributors | [Develop, change, and verify it](docs/DEVELOPER-GUIDE.md) |
| Devcontainer maintainers | [Integrate and distribute it](docs/DEVCONTAINER-INTEGRATION.md) |

## V1 commands

- **MDT Cockpit: Restore Detached tmux Sessions** opens one VS Code terminal
  for each detached tmux session, including idle shells. Sessions with an
  attached client are skipped.
- **MDT Cockpit: Open tmux Session…** shows classified sessions and opens the
  selected session. Attaching a second client requires confirmation because
  both clients share the same panes and input.
- **MDT Cockpit: Gather Sessions into…** selects a destination and starts
  `mdt-tmux gather` in a visible terminal. Attached source sessions are
  excluded by default.
- **MDT Cockpit: Clean tmux Sessions…** starts the guarded CLI cleanup flow.
- **MDT Cockpit: Configure Restore Behavior** opens the setting that can run
  interactive cleanup before a manually requested restore.

Classification, keep-list handling, and cleanup safeguards belong to
[`scripts/mdt-tmux`](../scripts/mdt-tmux). The extension does not duplicate
those rules. It runs in VS Code's remote workspace extension host so the CLI
and the tmux server are reached from the devcontainer.

## Compatibility and related project docs

The extension manifest currently requires VS Code 1.93 or later. The optional
**Clean Before Restore** setting also needs terminal shell integration. The
devcontainer template has a commented Marketplace extension ID for a future
published build; local VSIX installs are described in the [user guide](docs/USER-GUIDE.md).

- [Persistent terminal and tmux behavior](../docs/CONSUMERS.md#persistent-vs-code-terminals)
- [VS Code template and client-side tmux keybindings](../templates/vscode/README.md)
- [Devcontainer template](../templates/devcontainer.json)
