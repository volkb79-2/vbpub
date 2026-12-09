# Develop MDT Cockpit Companion

## Runtime shape

The extension is a VS Code workspace extension. The extension host must run in
the `mdt-cockpit` devcontainer because that is where the `mdt-tmux` executable
and tmux server live.

```mermaid
flowchart LR
  U[VS Code command] --> E[Remote extension host]
  E --> C[mdt-tmux CLI]
  C --> T[tmux server in devcontainer]
  E --> V[VS Code integrated terminal]
```

Keep `mdt-tmux` as the owner of session classification, keep-list semantics,
and safeguards. The extension should present choices and start the existing
CLI; it should not duplicate process inspection or cleanup policy.
The `mdt-cockpit` project owns the CLI implementation and its Python gate;
this project's unit tests check the extension against controlled CLI responses.

## Source map

Paths in the table are relative to `mdt-vsc-companion/`; Markdown
links elsewhere in this guide resolve from this file.

| Path | Responsibility |
|---|---|
| `src/extension.ts` | Registers commands, presents session choices, creates VS Code terminals, and handles interactive cleanup. |
| `src/mdtTmux.ts` | Calls `mdt-tmux list --json` with `execFile`, parses and validates the returned session records, and reports actionable errors. |
| `src/sessionActions.ts` | Pure planning for detached restore and CLI arguments. Keep decision logic here when it can be expressed without VS Code APIs. |
| `test/` | Node built-in tests for JSON parsing, error reporting, restore selection, and command arguments. |
| `package.json` | Extension metadata, command contributions, configuration, dependency pins, and VSIX packaging command. |
| `run-gate.toml` | Registered `release` lane that compiles and tests this extension in `tester-unified`. |
| `cmru.toml` | CMRU project contract: derives the release version from `package.json`, gates, packages the VSIX, and publishes it as a GitHub Release asset. |
| `scripts/resolve-version.cjs` | Supplies CMRU with the extension version read from the package manifest. |

## Behavioral contracts

- `mdt-tmux list --json` returns a JSON array, including `[]` when the server
  has no sessions. Validate records before using their ids or other fields.
- Restore opens every session with `attached === false`, including idle shells.
  It skips attached sessions and ids already opening in the current extension
  host. Do not silently turn this into reconnect-time auto-restore.
- Session ids are passed as process arguments. Do not interpolate a selected
  name, id, label, or path into a shell command.
- New session terminals run `mdt-tmux go <session-id>` and set `TMUX` to an
  empty value so the CLI creates a new client even if the extension host
  inherited tmux state.
- Gather and cleanup run the existing interactive CLI in visible terminals.
  Attached-source gather and `REVIEW` cleanup require UI warnings, while the
  CLI retains its preview and interactive prompts; `a=rest` approves the
  current and remaining cleanup candidates. `clean --all` excludes
  attached, current, and keep-listed sessions when selecting candidates, then
  refreshes eligibility before each end and skips candidates that no longer
  qualify at that check.
- Cleanup-before-restore uses VS Code Terminal Shell Integration to run
  `mdt-tmux clean --all`. Quote each shell argument. An explicitly disabled
  shell-integration setting, terminal close, command error, or nonzero exit
  stops restore. If integration never arrives while the terminal stays open,
  the extension waits until the user closes it; this wait has no timeout.
- Keep user-triggered actions explicit. Terminal restore, gather, and cleanup
  can change which clients are attached or end sessions.

The extension's terminal navigation is separate from tmux window navigation.
Client-side keybindings and tmux bindings are documented in
[`templates/vscode/README.md`](../../mdt-cockpit/templates/vscode/README.md).

## Modify the extension

Update `package.json` when adding a command or setting: command IDs, titles,
activation events, configuration names, descriptions, defaults, and scopes are
part of the extension's user-facing API. Keep the tests aligned with the
contributed command and setting names.

The package currently targets VS Code `^1.93.0` and pins `@types/vscode` to
`1.93.0`. When raising or lowering the supported VS Code version, update both
the engine range and type dependency, then review APIs used by the source. The
shell integration based cleanup path depends on the terminal shell integration
API.

## Compile, test, and package

Do not compile or run tests in the cockpit devcontainer. The registered
`release` lane is the test environment: `tester-unified` supplies the Node/npm
toolchain and Python test environment. CMRU then packages the VSIX in its
`build` step and publishes it in its `push` step.

The lane requires a committed revision. From the repository root, run the
project lane through the remote gate, using an approved host and the full
40-character commit SHA:

```sh
scripts/controller/remote-gate.sh <host-alias> mdt-vsc-companion release <full-commit-sha>
```

The lane performs `npm ci --ignore-scripts`, TypeScript compilation, Node
behavioral tests, and the Python `mdt-cockpit/scripts/test_mdt_tmux.py` suite.
Do not treat compilation or tests in a developer's cockpit shell as a gate
result. The repository's
[agent infrastructure facts](../../docs/AGENT-INFRA-FACTS.md) describe
remote-gate invocation and how to read its commit binding and artifact.

Build the VSIX through CMRU so the package version and published asset name
come from the same manifest version:

```sh
cmru build mdt-vsc-companion
```

The retained build output contains
`mdt-vsc-companion-v<version>-vscode.vsix`. CMRU release publication attaches
that file and its SHA-256 sidecar to the versioned GitHub Release. Do not
commit the generated `.vsix`.

`package.json` is the authoritative extension version. CMRU's external version
prepare step reads it and owns the annotated project release tag.

## Template integration and distribution

The extension ID is `vbpub.mdt-cockpit-companion`, derived from the package's
publisher and name. The template's extension list is in
[`mdt-cockpit/templates/devcontainer.json`](../../mdt-cockpit/templates/devcontainer.json), under
`customizations.vscode.extensions`. Its entry for this extension is commented
out because this VSIX is configured for GitHub Release distribution, not the
Marketplace; the first release has not been published yet.

Dev Container extension lists take extension identifiers, not local file
paths. Install the published VSIX manually in a connected devcontainer window;
do not put a host- or container-specific VSIX path in the template. The
[user guide](USER-GUIDE.md#install-a-vsix-from-github-releases) covers that install.

The current template deliberately has no Dev Container `features` block. Its
VS Code tools come from the image, the extension list, and host integrations.
The built-in MDT image does not bake this extension into the image. Keep the
commented extension ID until Marketplace publication.

When changing the template extension list, validate it through the registered
`mdt-cockpit:smoke` lane, which runs the `scripts` test suite, including
`test_devcontainer_template.py` and related devcontainer checks. When changing
the extension or its VSIX, `mdt-vsc-companion:release` is the package behavior
lane described above. Install the resulting VSIX into a connected remote
window for a manual trial.
These existing template checks cover the shared devcontainer contract. A
fresh-window manual trial verifies installation from the GitHub Release VSIX.

The templates also provide persistent VS Code terminals. Keep extension
restore explicit so it can skip sessions whose clients VS Code already
restored; see [Persistent VS Code terminals](../../mdt-cockpit/docs/CONSUMERS.md#persistent-vs-code-terminals).

Before publishing to the Marketplace:

1. Select and add a license before Marketplace publishing. The GitHub Release
   artifact currently uses `--skip-license` because the project has no chosen license.
2. Confirm the publisher account, extension ID, release version, and
   Marketplace publisher workflow.
3. Update `package.json`'s version; CMRU derives the tag and release asset
   filename from it.
4. Run the registered `mdt-vsc-companion:release` lane on the release commit,
   then run `cmru build mdt-vsc-companion` and install the staged VSIX from
   `mdt-vsc-companion/dist/` into a connected remote window for a manual trial.

After the Marketplace release:

1. Confirm the published listing uses the expected extension ID.
2. Update the GitHub-only distribution statements in the extension
   [README](../README.md), the [user guide](USER-GUIDE.md), and the
   [cockpit consumer guide](../../mdt-cockpit/docs/CONSUMERS.md).
3. Uncomment the template extension entry, run `mdt-cockpit:smoke`, then open
   a fresh devcontainer window and verify that the template installs the
   extension and it runs in the remote extension host.

An extension installed from a VSIX does not auto-update. A Marketplace
release would change its distribution and update path, but must preserve the
same remote-host requirement and explicit restore behavior.

## Scope and next candidates

The current extension covers the initial tmux workflow: restore detached
sessions, pick a session, gather sessions, clean candidates, and configure
cleanup before a manual restore. The CLI remains responsible for safety
decisions.

Potential follow-on areas from the cockpit's existing tools are:

| Area | Possible extension workflow | Boundary |
|---|---|---|
| Dev Container configuration | Summarize configured extensions and, if introduced, declared Dev Container features. | The current template has no `features` block; do not imply that feature management is already implemented. |
| CIU worktrees and stacks | Show worktree/stack status and open a selected worktree. | Keep lifecycle actions explicit because they can start or stop containers. |
| Run-Gate, Assay, and CMRU | Discover registered lanes, start a registered gate, and show its status and evidence. | Use registered lanes; do not run project tests directly in the cockpit. |
| `topos`, `cgprofile`, and estate doctor | Present read-only health and endpoint diagnostics. | Show only data available to the remote extension host. |
| Existing editor tooling | Link users to configured Python, Ruff, Docker, YAML/TOML, HCL/Terraform, Jinja, CSV/SQL, shell, and Git integrations. | Avoid reimplementing the core features of existing VS Code extensions. |

Treat these as candidates, not current commands. Add each only when there is a
clear user workflow, a supported command/API boundary, and a tester-lane
oracle for its behavior.

## Review checklist

- Is the behavior implemented by the CLI already? If so, call it instead of
  reproducing it in TypeScript.
- Are attached sessions, `REVIEW` candidates, or destructive operations
  explained before the user confirms?
- Can any session-derived input become shell syntax? Prefer argument arrays;
  quote all tokens only where Shell Integration requires a command line.
- Does the command continue to work when the VS Code server or tmux environment
  inherited by the extension host differs from an interactive shell?
- Does a failed subprocess, invalid JSON response, closed terminal, or missing
  shell integration leave the user a clear error or abort path for the
  dependent action?
- Are tests added for behavior that can be isolated from the VS Code API, and
  are they exercised by the registered tester lane?
