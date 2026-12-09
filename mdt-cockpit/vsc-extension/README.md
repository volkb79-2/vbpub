# MDT Cockpit VS Code Companion

VS Code workspace extension for the MDT cockpit devcontainer. It restores
detached tmux sessions, lets you pick a session, gathers sessions into a chosen
destination, and offers guarded interactive cleanup.

This project lives at `mdt-cockpit/vsc-extension/` in the vbpub repository.
The initial distribution path is a locally built VSIX. The template contains
an optional commented Marketplace entry for a later published build.

## What the repository already provides

- The devcontainer's default terminal profile starts one uniquely named tmux
  session for each new VS Code terminal. Each session has its own shell and
  processes.
- Those sessions survive a VS Code window/server reconnect while the
  container stays running. A reconnect opens new terminals and does not
  reattach the old ones. Container restart, rebuild, or OOM ends the tmux
  processes.
- `mdt-tmux list --json` classifies sessions as `AGENT`, `LIVE`, `REVIEW`,
  `IDLE`, or `OTHER`, with session ids/names, panes, paths, labels, reasons,
  attached-client state, and keep-list matches.
- `mdt-tmux go TARGET` switches the current tmux client to a session, or
  attaches when run from outside tmux. `mdt-tmux gather` moves windows from
  other sessions into a destination session while keeping their panes and
  processes. `mdt-tmux clean` and `prune` can end sessions, with safeguards
  in the CLI.
- The existing Ctrl+Shift+PageUp/PageDown and Ctrl+Shift+[/] tmux window
  shortcuts are configured through the client-side VS Code keybinding snippet
  and tmux configuration; they are separate from server-side template settings.

See [`templates/README.md`](../templates/README.md),
[`templates/vscode/README.md`](../templates/vscode/README.md),
[`docs/CONSUMERS.md`](../docs/CONSUMERS.md#persistent-vs-code-terminals),
[`docs/DESIGN-GUIDE.md`](../docs/DESIGN-GUIDE.md#vs-code-terminal-sessions),
and [`scripts/mdt-tmux`](../scripts/mdt-tmux).

## V1 behavior

- **Restore all detached sessions:** one explicit command creates one VS Code
  terminal per detached session, including idle shells. Attached sessions are
  skipped so a persistent terminal VS Code already restored is not duplicated.
- **Pick a session:** inspect class, label, reason, panes, path, and client state;
  attaching a second client requires confirmation because it shares input.
- **Gather sessions:** choose a destination. Detached sources are the default;
  including attached sources needs a separate warning confirmation because
  that can move windows used by other clients. `mdt-tmux` prints its plan and
  asks per source session before moving windows. An attached destination gets
  its own warning before the new client is opened.
- **Clean sessions:** choose normal suggested candidates or include REVIEW
  candidates. REVIEW requires a warning confirmation, and the CLI still asks
  before ending each candidate. Protected, attached, current, and kept sessions
  remain governed by `mdt-tmux`.
- **Optional cleanup:** a Settings UI checkbox can run interactive
  `mdt-tmux clean --all` before restore. The CLI still prompts per candidate,
  offers the normal cleanup set plus REVIEW candidates (not every tmux
  session), and skips protected sessions; restore then lists the sessions again
  and opens the detached survivors.
- **Keep actions explicit:** there is no reconnect-time auto-restore. The
  command palette has restore, picker, gather, cleanup, and restore-settings
  commands.

## Broader feature candidates

The current [`templates/devcontainer.json`](../templates/devcontainer.json)
does not declare a Dev Container `features` block. Its IDE/tooling capabilities
come from VS Code extension recommendations, the cockpit image, host endpoints,
and the command-line tools installed in the container. The table notes which
tmux workflows are already implemented and lists later feature areas:

| Existing capability | Possible extension use case |
|---|---|
| `mdt-tmux` list/go/gather/clean/prune | Restore, picker, gather, and cleanup are in this initial slice; later add gather preview and pane/session switching. |
| CIU worktrees and devcontainer lifecycle | Show worktree/stack status and open a selected worktree. Lifecycle actions should remain explicit because they can start or stop containers. |
| Run-Gate, Assay, and CMRU | Discover lanes, start a registered gate, and show its status/evidence; do not run test commands directly in the cockpit. |
| topos, cgprofile, and estate doctor | Read-only health and endpoint diagnostics where the current container has access. |
| Python/Ruff, Docker, YAML/TOML, HCL/Terraform, Jinja, CSV/SQL, ShellCheck, ESLint/Prettier, GitLens, Markdown | Explain or link to existing editor integrations; avoid duplicating their core features. |

The template's exact extension inventory and CLI names are the source for this
candidate list. The next broad feature area is CIU worktree/stack status,
followed by registered Run-Gate and Assay actions.

## Technical direction to validate

- Run as a **workspace/remote extension** so CLI discovery and child processes
  run in the devcontainer where tmux lives.
- Treat `mdt-tmux` as the owner of session classification and guarded actions;
  the extension should not duplicate the `/proc` analysis or session safety
  rules.
- Use VS Code commands and a Quick Pick for initial discovery. Use the VS Code
  terminal API to create named terminals for chosen sessions.
- Run interactive cleanup through Terminal Shell Integration, introduced in
  VS Code 1.93; the manifest sets that minimum. See the [1.93 release notes](https://code.visualstudio.com/updates/v1_93)
  and [Terminal API](https://code.visualstudio.com/api/references/vscode-api).
- Pass session ids as individual process arguments, not shell-interpolated
  text. Preserve `MDT_TMUX_SERVER` and other relevant environment settings.
- Keep restore user-initiated at first. Automatic restore may race with VS
  Code's persistent terminal restore and create duplicate clients.
- Keep client-side shortcuts in the client keybindings/template flow unless a
  deliberate extension keybinding contribution proves more reliable.

The VS Code docs confirm workspace extensions run in the workspace/remote
environment and can contribute commands, keybindings, and terminal UI. See
[extension hosts](https://code.visualstudio.com/api/advanced-topics/extension-host),
[remote extensions](https://code.visualstudio.com/api/advanced-topics/remote-extensions),
[the VS Code API](https://code.visualstudio.com/api/references/vscode-api), and
[contribution points](https://code.visualstudio.com/api/references/contribution-points).

## Local VSIX trial and template integration

The registered `vsc-extension` lane in `mdt-cockpit/run-gate.toml` uses the
existing `tester-unified` image's pinned Node/npm toolchain. It compiles the
extension, runs the Node built-in behavioral tests, packages a VSIX, and
declares a base64 transfer log for the VSIX as a collected gate artifact.
Keep compilation and tests in that tester lane, not in the cockpit shell. The
same lane runs the `mdt-tmux` CLI test module, checking its session-list and
cleanup behavior alongside the extension.

For a local trial, decode the collected
`artifacts/.run-gate/vsc-extension-vsix.log` from the remote-gate run into
`vsc-extension/mdt-cockpit-companion-0.1.0.vsix`, then install it with VS Code's
**Extensions: Install from VSIX…** command. The devcontainer template extension
list accepts extension identifiers, not local file paths, so the local VSIX
install is a one-time VS Code action. The template has a commented
`vbpub.mdt-cockpit-companion` entry to enable after publishing to a registry.
VS Code also supports `code --install-extension <path-to-vsix>`; use it in the
VS Code client/extension host that owns the remote devcontainer window.
The VSIX uses `--skip-license` for this local trial because no license has been
selected; add one before publishing.

## Candidate project structure

```text
vsc-extension/
  package.json          # VS Code manifest, commands, settings, menus
  tsconfig.json
  src/extension.ts       # activation and VS Code command handlers
  src/mdtTmux.ts         # safe CLI invocation and JSON parsing
  src/sessionActions.ts  # pure restore/gather/cleanup argument planning
  test/                  # Node built-in behavioral tests, run in tester-unified
  README.md              # install, commands, supported workflow
```

The package emits a local VSIX as a collected `tester-unified` lane artifact.
Do not copy session classification logic from `mdt-tmux` into the extension.

## Develop and verify

Do not run extension compilation or tests in the cockpit. Use the registered
`vsc-extension` lane, which installs dependencies with lifecycle scripts
disabled, compiles, runs the behavioral tests, and packages the VSIX in
`tester-unified`.

Install the collected VSIX for a local trial. The remote extension host must
have `mdt-tmux` on `PATH` or a configured command path.

## Current development slice

The initial source slice implements five explicit commands:

- **MDT Cockpit: Restore Detached tmux Sessions** creates one integrated
  terminal for each currently detached session, including idle shells. It
  skips sessions that already have a client.
- **MDT Cockpit: Open tmux Session…** shows the classified session picker.
  Opening a session that already has a client requires a confirmation because
  tmux clients attached to the same session share its panes and input.
- **MDT Cockpit: Gather Sessions into…** picks the destination and starts
  `mdt-tmux gather` in a visible terminal. The CLI previews and confirms source
  sessions; detached sources are the default. Attached sources require a UI
  warning confirmation and remain subject to the CLI's per-source prompts.
- **MDT Cockpit: Clean tmux Sessions…** starts guarded CLI cleanup in a visible
  terminal. REVIEW candidates are a separate option with a warning; the CLI
  retains its per-session confirmation and keep/attached protections.
- **MDT Cockpit: Configure Restore Behavior** opens the Settings UI at the
  `Clean Before Restore` checkbox. It is off by default. When enabled, a
  temporary interactive bash terminal runs `mdt-tmux clean --all` through VS
  Code Shell Integration; the extension waits for completion, refreshes the
  session list, and restores detached survivors. This requires VS Code 1.93 or
  later and terminal shell integration. If integration is unavailable, the
  cleanup terminal can be closed and the setting turned off to continue
  restoring without cleanup.

The generated terminal starts `mdt-tmux go <session-id>` as its process. That
lets the existing CLI attach to the chosen session and honors its configured
tmux socket. The extension sets `TMUX` empty in this terminal so `go` treats it
as a new client even if the VS Code server itself inherited a tmux environment.

`mdt-tmux list --json` emits `[]` when the server has no sessions, keeping its
JSON mode machine-readable in the empty state.
