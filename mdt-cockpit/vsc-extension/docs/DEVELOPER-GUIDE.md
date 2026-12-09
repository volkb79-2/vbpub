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

## Source map

Paths below are relative to `mdt-cockpit/vsc-extension/` unless they begin
with `../../`.

| Path | Responsibility |
|---|---|
| `src/extension.ts` | Registers commands, presents session choices, creates VS Code terminals, and handles interactive cleanup. |
| `src/mdtTmux.ts` | Calls `mdt-tmux list --json` with `execFile`, parses and validates the returned session records, and reports actionable errors. |
| `src/sessionActions.ts` | Pure planning for detached restore and CLI arguments. Keep decision logic here when it can be expressed without VS Code APIs. |
| `test/` | Node built-in tests for JSON parsing, error reporting, restore selection, and command arguments. |
| `package.json` | Extension metadata, command contributions, configuration, dependency pins, and VSIX packaging command. |
| `../../run-gate.toml` | Registered `vsc-extension` lane that compiles, tests, packages the VSIX, and exercises the `mdt-tmux` Python tests in `tester-unified`. |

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
  CLI retains its preview and per-session confirmation.
- Cleanup-before-restore uses VS Code Terminal Shell Integration to run
  `mdt-tmux clean --all`. Quote each shell argument and stop restore on a
  missing shell integration, terminal close, command error, or nonzero exit.
- Keep user-triggered actions explicit. Terminal restore, gather, and cleanup
  can change which clients are attached or end sessions.

The extension's terminal navigation is separate from tmux window navigation.
Client-side keybindings and tmux bindings are documented in
[`templates/vscode/README.md`](../../templates/vscode/README.md).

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

Before distribution, also check the integration guide for the template's
optional extension ID, package version, license state, and distribution status.

## Compile, test, and package

Do not compile or run tests in the cockpit devcontainer. The registered
`vsc-extension` lane is the test environment: `tester-unified` supplies the
Node/npm toolchain and Python test environment, and the lane produces the
collected VSIX artifact.

The lane requires a committed revision. From the repository root, run the
project lane through the remote gate, using an approved host and the full
40-character commit SHA:

```sh
scripts/controller/remote-gate.sh <host-alias> mdt-cockpit vsc-extension <full-commit-sha>
```

The lane performs `npm ci --ignore-scripts`, TypeScript compilation, Node
behavioral tests, VSIX packaging, and the Python `scripts/test_mdt_tmux.py`
suite. Do not treat compilation or tests in a developer's cockpit shell as a
gate result. The repository's
[agent infrastructure facts](../../../docs/AGENT-INFRA-FACTS.md) describe
remote-gate invocation and how to read its commit binding and artifact.

The lane collects a base64-encoded artifact named
`vsc-extension-vsix.log`. From the repository root, decode the collected
artifact to obtain the `.vsix` for a local VS Code trial:

```sh
base64 --decode <path-to-collected-vsc-extension-vsix.log> \
  > mdt-cockpit/vsc-extension/mdt-cockpit-companion-0.1.0.vsix
```

The `.vsix` is a generated artifact and should not be committed.

The package script currently names the artifact using version `0.1.0`, and
the lane reads that exact filename. When changing `package.json`'s version,
update the lane's package filename in the same change.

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
  shell integration stop the dependent action with an error the user can act
  on?
- Are tests added for behavior that can be isolated from the VS Code API, and
  are they exercised by the registered tester lane?
