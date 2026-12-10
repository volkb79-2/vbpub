# MDT Cockpit Companion

The MDT Cockpit Companion is a VS Code workspace extension for reconnecting to
tmux sessions that are still running in the `mdt-cockpit` devcontainer. It
calls the existing `mdt-tmux` CLI for session discovery and guarded actions.

CMRU is configured to publish the extension as a VSIX asset in the vbpub
GitHub Releases; its first release has not been published yet. It is not
listed in the Visual Studio Marketplace. Restore is always explicit;
installing the extension does not automatically attach terminals when VS Code
reconnects.

## Guides

| Audience | Guide |
|---|---|
| VS Code users | [Install from GitHub Releases and use the extension](docs/USER-GUIDE.md) |
| Extension contributors and devcontainer maintainers | [Develop, integrate, and distribute it](docs/DEVELOPER-GUIDE.md) |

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
[`scripts/mdt-tmux`](../mdt-cockpit/scripts/mdt-tmux). The extension does not duplicate
those rules. It runs in VS Code's remote workspace extension host so the CLI
and the tmux server are reached from the devcontainer.

## Compatibility and related project docs

The extension manifest currently requires VS Code 1.93 or later. The optional
**Clean Before Restore** setting also needs terminal shell integration. The
devcontainer template keeps the Marketplace extension ID commented until it
is listed there; GitHub Release VSIX installation is in the [user guide](docs/USER-GUIDE.md).

- [Persistent terminal and tmux behavior](../mdt-cockpit/docs/CONSUMERS.md#persistent-vs-code-terminals)
- [VS Code template and client-side tmux keybindings](../mdt-cockpit/templates/vscode/README.md)
- [Devcontainer template](../mdt-cockpit/templates/devcontainer.json)
