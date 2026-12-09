# Integrate and distribute the extension

This guide is for maintainers of the `mdt-cockpit` devcontainer template and
for people preparing a wider extension trial.

## Runtime requirements

The extension declares `extensionKind: ["workspace"]`. VS Code must run it in
the remote extension host for the connected devcontainer so it can find
`mdt-tmux` and reach the devcontainer's tmux server. The extension requires
VS Code `^1.93.0`; its optional cleanup-before-restore setting also requires
terminal shell integration.

When testing a remote installation, open the devcontainer window first, then
install the VSIX in that window. Use **Developer: Show Running Extensions** to
verify the extension is running remotely. VS Code documents this flow in
[Supporting Remote Development](https://code.visualstudio.com/api/advanced-topics/remote-extensions).

The remote extension host must be able to execute `mdt-tmux list --json`.
Interactive shell startup files are not a reliable PATH source for extension
processes, so the extension exposes `mdtCockpit.tmuxCommand` for installations
where the command is not already on the host's PATH.

## Template integration

The template's extension list is in
[`templates/devcontainer.json`](../../templates/devcontainer.json), under
`customizations.vscode.extensions`. Its `vbpub.mdt-cockpit-companion` entry is
commented out because the current V1 is a local VSIX and has not been published
to a Marketplace.

Dev Container extension lists take extension identifiers, not local file
paths. For a local trial, build or obtain the VSIX and install it manually in
the connected VS Code window; do not put a host- or container-specific VSIX
path in the template. The user's [guide](USER-GUIDE.md#install-a-local-vsix-trial)
covers the trial install.

After the extension is published and its package identity is confirmed as
`vbpub.mdt-cockpit-companion`, a maintainer can uncomment that identifier in
the template. Then run the template's registered validation lane and exercise
the install from a fresh devcontainer window. The versioned template is the
source for the optional install policy; the built-in MDT image does not bake
the extension into the image.

The templates also provide persistent VS Code terminals. Extension restore
stays a manual command so it can detect clients VS Code already restored and
avoid opening duplicates. See the [terminal behavior documentation](../../docs/CONSUMERS.md#persistent-vs-code-terminals).

## Local VSIX and publication status

The `vsc-extension` tester lane packages
`mdt-cockpit-companion-0.1.0.vsix` and exports it as the collected
`vsc-extension-vsix.log` artifact. It is suitable for a local trial. The local
VSIX should not be committed.

Before publishing to a Marketplace, maintainers still need to:

1. Select and add a license. The current package command uses `--skip-license`
   for the local trial because the project has no chosen license.
2. Confirm the publisher account, extension ID, release version, and
   Marketplace publisher workflow.
3. Update the package version and the filename expected by the
   `vsc-extension` lane together.
4. Run the registered tester lane on the code commit and install its package
   into a connected remote window for a manual trial.
5. Only after the published extension ID and install behavior are confirmed,
   enable the template Marketplace entry.

An extension installed from a local VSIX does not auto-update. A Marketplace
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
| Dev Container configuration | Summarize configured extensions and, if introduced, declared Dev Container features. | The current template does not declare a `features` block; do not imply that feature management is already implemented. |
| CIU worktrees and stacks | Show worktree/stack status and open a selected worktree. | Keep lifecycle actions explicit because they can start or stop containers. |
| Run-Gate, Assay, and CMRU | Discover registered lanes, start a registered gate, and show its status and evidence. | Use registered lanes; do not run project tests directly in the cockpit. |
| `topos`, `cgprofile`, and estate doctor | Present read-only health and endpoint diagnostics. | Show only data available to the remote extension host. |
| Existing editor tooling | Link users to configured Python, Ruff, Docker, YAML/TOML, HCL/Terraform, Jinja, CSV/SQL, shell, and Git integrations. | Avoid reimplementing the core features of existing VS Code extensions. |

Treat these as candidates, not current commands. Add each only when there is a
clear user workflow, a supported command/API boundary, and a tester-lane
oracle for its behavior.
