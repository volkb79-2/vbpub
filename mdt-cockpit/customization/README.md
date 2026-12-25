# mdt-cockpit customization assets

These files are the image's shipped defaults. They live in the image under
`/usr/local/share/mdt-cockpit/` and are wired in **system-wide** — each tool
reads them from where it already looks for system configuration — so the user's
home starts empty and a user overrides a default simply by creating their own
file. The image never writes these into `/home/vscode`.

Your own overrides go under `~/.config/mdt-cockpit/` (nothing creates that
directory for you):

- `shell.env` — exported shell defaults (pager, editor, less); `shell.env` in
  `~/.config/mdt-cockpit/` is sourced after the image's, so it can override.
- `shell-start.d/` — sourceable files for shell startup. Files are sourced in
  lexical order by `profile.sh` in both bash and zsh, with variable assignments
  exported to child processes.
- `aliases.sh` — aliases and helper functions; yours is sourced after the image's.
- `.env.ai` — a conventional home-level API key file. Register it in
  `shell-start.d/` when shells should export its variables; it is not loaded by
  filename. The example is `/usr/local/share/mdt-cockpit/.env.ai.example`.

What ships here and where it is wired:

| File | Installed where | Notes |
|---|---|---|
| `profile.sh` | sourced by `/etc/profile.d/50-mdt-cockpit.sh`, the `/etc/bash.bashrc` hook and the `/etc/zsh/zshrc` hook | env + aliases + cgroup/KSM banner (below); never edits `PATH` |
| `bashrc` | hook appended to `/etc/bash.bashrc` | history, colours, completion; your `~/.bashrc` runs after it |
| `zshrc` | hook appended to `/etc/zsh/zshrc` | fzf, autosuggestions, syntax highlighting, Oh My Zsh on the VS Code image family |
| `shell.env`, `aliases.sh`, `.env.ai.example` | `/usr/local/share/mdt-cockpit/` | image defaults and examples; user startup files are registered in `shell-start.d/` |
| `htoprc` | `/etc/htoprc` | htop reads it when the user has no `~/.config/htop/htoprc` |
| `mc.ini` | `/etc/mc/mc.ini` | mc reads it when the user has no `~/.config/mc/ini` |
| `nanorc` | appended to `/etc/nanorc` (an `include` would be refused: nano rejects `set` in included files) | nano reads `~/.nanorc` after it |
| `tmux.conf` | `/etc/tmux.conf` | tmux reads `~/.tmux.conf` after it; MDT's VS Code templates start one tmux session per integrated terminal. Prefix Ctrl+Space (Ctrl+B and Ctrl+O collide with Claude Code, mc and vim); Ctrl+Shift+PageUp/Down and Ctrl+Shift+[/] switch windows without the prefix (the VS Code client keybinding snippet routes them to tmux) |
| `scripts/mdt-tmux` | `/usr/local/bin/mdt-tmux` | lists the per-terminal sessions with what each still holds, ends empty remnants (and, from the client-attach hook `init` installs, the tab sessions a reconnect orphaned), and switches a reconnected terminal to its old session (`mdt-tmux help`); state in `~/.local/state/mdt-tmux`, keep list in `~/.config/mdt-tmux/tmux-keep` |
| `gitconfig` | appended to `/etc/gitconfig` | `core.pager=delta` (terminal output only; `interactive.diffFilter`, `delta.navigate`, `delta.line-numbers`), `merge.conflictStyle=zdiff3`, `diff.colorMoved=default`, `push.autoSetupRemote=true`, `init.defaultBranch=main`; `~/.gitconfig` and repository config override |
| `inputrc` | appended to `/etc/inputrc` | readline defaults. A user `~/.inputrc` REPLACES `/etc/inputrc`: start it with `$include /etc/inputrc` |
| `vimrc.local` | `/etc/vim/vimrc.local` | sourced by Debian's `/etc/vim/vimrc`: `syntax on`, `hidden`, 4-space `expandtab`, `ignorecase smartcase incsearch hlsearch`, `wildmenu`, `scrolloff=5`, `ttimeoutlen=50`, `nomodeline`; `~/.vimrc` overrides |
| `nvim/sysinit.vim` | `/etc/xdg/nvim/sysinit.vim`, beside the NvChad tree | redirects a starter-style tree's lazy lockfile into the state directory while the user has no `~/.config/nvim/init.lua` or `init.vim` (Neovim itself starts the tree from `$XDG_CONFIG_DIRS`) |
| `path-hook.sh` | `/usr/local/share/mdt-cockpit/path-hook.sh`, sourced by `/etc/profile.d/50-mdt-cockpit.sh` and `/etc/zsh/zprofile` | merges the image's managed `PATH` entries (from `/usr/local/share/mdt-cockpit/path-entries`) into a login shell's `PATH`, also a cleared one; `/etc/profile` is patched to keep an inherited `PATH` |
| `lesspipe.sh` | `LESSOPEN` in `shell.env` | syntax-highlighting preprocessor for `less` |
| `claude-od` | `/usr/local/bin/claude-od` | Claude Code on one of the two Open Design accounts: it exports the selected account's key from `~/.env.ai` and reads route facts from `~/.config/claude-od/settings.json` |
| `claude-od.d/settings.json` | `/usr/local/share/mdt-cockpit/claude-od.d/settings.json` | the copy-and-edit default for that file: the route's pinned model ids (`ANTHROPIC_MODEL`) and `autoCompactEnabled: false` (auto-compact disabled, no `autoCompactWindow` value). It holds no key |
| `*.example` | `/usr/local/share/mdt-cockpit/` | copy to `~/.config/mdt-cockpit/` and edit |

`profile.sh` also prints, on interactive shells, a compact cgroup-governance
banner (`memory.max`, `memory.high`, `cpu.weight`, `io.max` read from
`/sys/fs/cgroup`, skipped when unreadable/absent) so you can see at a glance
whether the container is host-governed — see "Host resource governance
(cgroups/slices)" in `../DEVCONTAINER-LIFECYCLE.md` — plus a one-line KSM opt-in
status (see "KSM opt-in" in `../README.md`).

- `host-escape` is the compatibility alias for `mdt host-exec`/`mdt host-shell`.
  It enters host namespaces through a privileged helper; `host-escape --help`
  shows the operator warning and examples. See `../docs/CONSUMERS.md` before
  using it.
- `ksm-optin.c` is the `LD_PRELOAD` shim built in a throwaway Dockerfile stage;
  see "KSM opt-in (kernel same-page merging)" in `../README.md`.
- `lnav/formats/nyxloom/nyxloom_events.json` is a bundled `lnav` log-format
  definition for nyxloom's `events.jsonl`, installed image-wide at
  `/etc/lnav/formats/nyxloom/`; see "`lnav`: JSONL inspection" in `../README.md`.

The only thing the in-container finalizer ever writes into the home is a
comment-only `~/.zshrc` stub, and only when none exists (it keeps
`zsh-newuser-install` from taking over the first zsh terminal). See
`../docs/HOME-PERSISTENCE.md`.
