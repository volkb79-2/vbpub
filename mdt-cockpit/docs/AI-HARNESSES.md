# OpenDesign DeepSeek in Claude Code, Codex, OpenCode, and Pi

This guide configures the two OpenDesign account routes (Github2 and Volker) for
`deepseek-v4.1-flash-eco-1214` and shows how to change reasoning effort for one invocation. Both routes default to `max`; `low` and `high`
remain available as per-call choices. The harnesses translate those settings to DeepSeek's
thinking-mode request fields ([provider reference](https://api-docs.deepseek.com/guides/thinking_mode/)).

## Set the route keys in `.env.ai`

Use the [consumer guide's `.env.ai` setup](CONSUMERS.md#api-keys-and-shell-startup) to create the
private file and register it in `~/.config/mdt-cockpit/shell-start.d/`. Add the two keys to
`~/.env.ai`; the shipped
[`customization/.env.ai.example`](../customization/.env.ai.example) lists their names:

- `OPENDESIGN_API_KEY_GITHUB2`
- `OPENDESIGN_API_KEY_VOLKER`

Keep the values in `.env.ai`, not in harness config files. Shells export the registered file's
variables to child processes. The local `claude-od`, `opencode-od` and `pi-od` launchers load
`${OPENDESIGN_ENV_FILE:-$HOME/.env.ai}` directly. Codex reads the selected profile's `env_key` from
the shell environment. These are user-level launchers in this workspace; the cockpit image does
not install them. If they are absent, run raw `opencode` or `pi` from a shell where the key was
exported by `shell-start.d/`.

The route identifiers are:

| Account route | Claude Code (`claude-od`) | Codex `CODEX_HOME` | OpenCode provider | Pi provider | Key |
|---|---|---|---|---|---|
| Github2 | `CLAUDE_OD_ACCOUNT=github2` (default) | `~/.codex-opendesign-github2` | `opendesign_github2` | `opendesign_github2` | `OPENDESIGN_API_KEY_GITHUB2` |
| Volker | `CLAUDE_OD_ACCOUNT=volker` | `~/.codex-opendesign-volker` | `opendesign_volker` | `opendesign_volker` | `OPENDESIGN_API_KEY_VOLKER` |

### The base URL is per protocol family, and Claude Code is the exception

The gateway serves three protocol families from one host, each at its native root. Codex,
OpenCode and Pi all speak OpenAI (Responses or Chat Completions), so **they** take the
OpenAI-compatible base with `/v1`. Claude Code is an Anthropic client and appends `/v1/messages`
to the base itself, so **its** base is the host root — the `/v1` form makes it request
`/v1/v1/messages`, which the gateway answers with a 404 that Claude reports as "the selected
model may not exist or you may not have access to it", a message that names everything except
the actual cause. `claude-od` refuses a base ending in `/v1` instead of letting that happen.

| Harness | Base setting | Value |
|---|---|---|
| Claude Code | `ANTHROPIC_BASE_URL` | `https://amr-link.open-design.ai` (no `/v1`) |
| Codex | `base_url` in the provider block | `https://amr-link.open-design.ai/v1` |
| OpenCode / Pi | `baseURL` / `baseUrl` | `https://amr-link.open-design.ai/v1` |

## Claude Code

One `claude-od` launcher selects the account; there is no second config directory and no second
instance. The launcher itself pins the base URL (`ANTHROPIC_BASE_URL=https://amr-link.open-design.ai`)
and refuses any other value from the environment or from the settings file, so the route cannot
silently become `api.anthropic.com`. The other route facts — the model aliases — live in
`~/.config/claude-od/settings.json`, the image's copy is
`/usr/local/share/mdt-cockpit/claude-od.d/settings.json` (copy it to that home path with
`cp .../claude-od.d/settings.json ~/.config/claude-od/settings.json`), and the key stays in
`.env.ai`. Sessions are deliberately **not** redirected: the launcher sets no
`CLAUDE_CONFIG_DIR`, so an OpenDesign run writes to the same `~/.claude` store as a subscription
run and `--resume` works across both routes in either direction.

```bash
claude-od                                       # Github2, deepseek-v4.1-flash-eco-1214, effort high
claude-od --model deepseek-v4-pro --effort max  # the pro sibling
CLAUDE_OD_ACCOUNT=volker claude-od              # the Volker account, same models
claude-od --resume <session-id>                 # any session, whichever route wrote it
```

The model is the route's own id, pinned by `ANTHROPIC_MODEL` in the settings file. The ids the
route serves are `deepseek-v4.1-flash-eco-1214` (the shipped default), `deepseek-v4.1-flash`,
`deepseek-v4-pro` and `deepseek-v4-flash`. It used to
be an Anthropic tier word mapped through `ANTHROPIC_DEFAULT_SONNET_MODEL`/`_OPUS_`/`_HAIKU_MODEL`;
those aliases are **retired**. They made a session print `sonnet[1m]` while running
`deepseek-v4.1-flash-eco-1214`, and the printed tier then disagreed with the harness's
`modelSettings`, which it keys by the REAL id. A tier word on `--model` is refused
by name now, because with no alias it would reach the gateway as an Anthropic id the route does
not serve. Effort travels as `--effort` (or `--effort low|high|max|xhigh` per invocation) and
reaches the gateway as Anthropic's thinking/effort fields. The settings file disables automatic
compaction (`"autoCompactEnabled": false`) and carries **no** `autoCompactWindow` value: auto-compact
is disabled in this estate (see [Disable auto-compact in each harness](#disable-auto-compact-in-each-harness)
below), so no window number is shipped. A session with no pin anywhere is refused
at launch rather than left to invent `claude-sonnet-5-5` and fail on the route.

Overrides that must survive a route change are refused rather than ignored: `ANTHROPIC_API_KEY`
would be sent as `x-api-key` and shadow the bearer token, and `CLAUDE_CODE_OAUTH_TOKEN` or
`ANTHROPIC_PROFILE` would bind the session to a claude.ai sign-in, so the launcher clears all
three for the process it starts. `CLAUDE_OD_SETTINGS` selects another settings file,
`CLAUDE_OD_PYTHON` the interpreter that reads its env block (the read sets `-I`, so no
`PYTHONPATH` or user site can change it).

Anthropic's token-count endpoint is not implemented by the gateway; Claude Code proceeds without
it, so the context estimate comes from the request payloads themselves.

## Disable auto-compact in each harness

Manual setup step, like the route keys above (operator decision 2026-12-25): automatic
compaction is disabled in **every** harness config. The estate's context doctrine is that the
agent compacts itself at a semantic boundary with a written handover (self-compaction); an
auto-compaction that fires between two tool calls would summarise the session with nothing
written down (the hazard atomic self-compaction exists to prevent). This is a per-user settings
edit the image does not own for the global harness homes (the shipped `claude-od.d/settings.json`
template already sets it for `claude-od`).

| Harness | Setting | Where | How |
|---|---|---|---|
| **Claude Code** | `"autoCompactEnabled": false`, and **no** `autoCompactWindow` value (top-level or per-model) | `~/.claude/settings.json`; for `claude-od` also `~/.config/claude-od/settings.json` (copy of the shipped `claude-od.d/settings.json`) | put the key in the top-level object; remove every `autoCompactWindow` (top-level `800000`, `modelSettings.<model>.autoCompactWindow`, and any per-model `400000` workaround — that was temporary, operator 2026-12-25) |
| **Pi** | `"compaction": { "enabled": false }` | `~/.pi/agent/settings.json` | pi's own settings; manual `/compact` still works with `enabled: false` |
| **Codex** | UNVERIFIED — no auto-compact key is set in either `~/.codex-opendesign-{github2,volker}/config.toml`. `model_auto_compact_token_limit` is documented upstream but UNTESTED here | — | — |

**Behaviour on reaching limits (auto-compact off):** the controller pressure ladder is the only
stop in Claude Code: 200k INFORM (advisory: reach a voluntary stop for compaction), 250k URGE,
300k FORCE (a `PreToolUse` deny after a 15-call grace, the typed
`context.controller.force_grace_calls` in `controller.defaults.toml`), plus the Stop hook's `decision:block` backstop when a turn ends
at >= 300k (once per fill band; `stop_hook_active` suppresses it). A session that ignores the
ladder hits the provider's context-limit error at the 328k window. **Claude Code reads its
settings at process START**, so a changed settings file only affects sessions started afterwards
(`/compact` does not reload it). For Pi the ladder is a plan item (`tool_call` block after grace
to be built); Codex is UNVERIFIED. The harness-by-harness comparison lives in
`agctl/docs/HARNESSES.md` §2–§3.

## Codex

Use one Codex home per account. In each home's `config.toml`, configure the OpenDesign provider and
bind `env_key` to that account's environment variable. The provider ID may be `opendesign` in both
files because `CODEX_HOME` selects which file Codex reads.

```toml
model = "deepseek-v4.1-flash-eco-1214"
model_provider = "opendesign"
model_catalog_json = "/absolute/path/to/catalog/opendesign-models.json"

[model_providers.opendesign]
name = "OpenDesign"
base_url = "https://amr-link.open-design.ai/v1"
env_key = "OPENDESIGN_API_KEY_GITHUB2"
wire_api = "responses"
```

Set `model_catalog_json` to the absolute catalog path under the selected Codex home. For the Volker
profile, change `env_key` to `OPENDESIGN_API_KEY_VOLKER`. The selected model's
catalog entry must set `default_reasoning_level` to `max` and list `low`, `high`, and `max` in
`supported_reasoning_levels`. Keep this setting on the Eco model entry, not as a global
`model_reasoning_effort`, so other models keep their own defaults.

The relevant fields inside that model's catalog object look like this:

```json
{
  "slug": "deepseek-v4.1-flash-eco-1214",
  "default_reasoning_level": "max",
  "supported_reasoning_levels": [
    { "effort": "low", "description": "Lower reasoning effort" },
    { "effort": "high", "description": "High reasoning effort" },
    { "effort": "max", "description": "Maximum reasoning effort" }
  ]
}
```

Start a default run with the matching profile:

```bash
CODEX_HOME="$HOME/.codex-opendesign-github2" \
CODEX_SQLITE_HOME="$HOME/.codex/sqlite-shared" \
codex exec --model deepseek-v4.1-flash-eco-1214 "Solve this problem."
```

For Volker, replace `"$HOME/.codex-opendesign-github2"` with
`"$HOME/.codex-opendesign-volker"`. Override one run with
`-c 'model_reasoning_effort="high"'`; use `low` for lower effort:

```bash
CODEX_HOME="$HOME/.codex-opendesign-github2" \
CODEX_SQLITE_HOME="$HOME/.codex/sqlite-shared" \
codex exec --model deepseek-v4.1-flash-eco-1214 \
  -c 'model_reasoning_effort="high"' "Solve this problem."
```

## OpenCode

Add each route as a provider in `opencode.json` or `opencode.jsonc`. This is the Github2 provider;
copy it for Volker, changing the provider ID and environment variable to the values in the route
table above.

```jsonc
{
  "providers": {
    "opendesign_github2": {
      "name": "OpenDesign - Github2",
      "env": ["OPENDESIGN_API_KEY_GITHUB2"],
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": {
        "baseURL": "https://amr-link.open-design.ai/v1"
      },
      "models": {
        "deepseek-v4.1-flash-eco-1214": {
          "name": "DeepSeek V4.1 Flash Eco",
          "capabilities": {
            "tools": true,
            "input": ["text"],
            "output": ["text"],
            "reasoning": { "supported": true }
          },
          "body": {
            "thinking": { "type": "enabled" },
            "reasoning_effort": "max"
          },
          "variants": [
            { "id": "low", "body": { "reasoning_effort": "low" } },
            { "id": "high", "body": { "reasoning_effort": "high" } },
            { "id": "max", "body": { "reasoning_effort": "max" } }
          ]
        }
      }
    }
  }
}
```

Run with the model default or select a variant after `#`:

```bash
opencode-od run --model opendesign_github2/deepseek-v4.1-flash-eco-1214 "Solve this problem."
opencode-od run --model 'opendesign_github2/deepseek-v4.1-flash-eco-1214#high' "Solve this problem."
```

Use `#low` or `#max` for those explicit choices. To select Volker, use
`opendesign_volker/deepseek-v4.1-flash-eco-1214`. If using raw `opencode`, start it from a shell where
the route key has been exported.

## Pi

Add both providers to `~/.pi/agent/models.json`. This Github2 entry shows the model's supported
thinking levels and DeepSeek-compatible request format; copy it for Volker with the matching
provider ID and key variable from the route table.

```json
{
  "providers": {
    "opendesign_github2": {
      "name": "OpenDesign - Github2",
      "baseUrl": "https://amr-link.open-design.ai/v1",
      "apiKey": "$OPENDESIGN_API_KEY_GITHUB2",
      "api": "openai-completions",
      "authHeader": true,
      "models": [
        {
          "id": "deepseek-v4.1-flash-eco-1214",
          "name": "DeepSeek V4.1 Flash Eco",
          "reasoning": true,
          "thinkingLevelMap": {
            "minimal": null,
            "low": "low",
            "medium": null,
            "high": "high",
            "xhigh": null,
            "max": "max"
          },
          "input": ["text"],
          "contextWindow": 328000,
          "maxTokens": 128000,
          "compat": {
            "thinkingFormat": "deepseek",
            "supportsReasoningEffort": true
          }
        }
      ]
    }
  }
}
```

Set the model's default level in `~/.pi/agent/settings.json`:

```json
{
  "modelThinkingLevels": {
    "opendesign_github2/deepseek-v4.1-flash-eco-1214": "max",
    "opendesign_volker/deepseek-v4.1-flash-eco-1214": "max"
  }
}
```

Pi accepts `--thinking` as a one-run override. For example:

```bash
pi-od --provider opendesign_github2 \
  --model deepseek-v4.1-flash-eco-1214 --thinking high --print "Solve this problem."
```

Use `--thinking low` or `--thinking max` for the other supported levels. Change the provider to
`opendesign_volker` to use the Volker route. If using raw `pi`, start it from a shell where the
route key has been exported.

## Request verification

The configurations were exercised on 2026-11-23 against a local capture endpoint using
`codex-cli 0.171.0`, `opencode v2.3.0`, and `pi 1.6.0`, with temporary configs and mock keys. Across
the 18 account/harness/effort combinations, all three harnesses sent `max` by default and both
`low` and `high` when overridden for one invocation. Codex used the account-specific key and sent
the effort in the Responses `reasoning.effort` field. OpenCode and Pi sent the account-specific key,
enabled DeepSeek thinking, and sent `reasoning_effort` in Chat Completions. No OpenDesign API call
was made; this checks the harness request payloads, not live gateway acceptance.

Claude Code was measured against the live gateway on 2026-12-03 with `claude 2.1.335`: both
accounts answered a one-turn `-p` run, the interactive TUI ran a session with tool calls, the
aliases above resolved to the models named, `--effort low|high|max|xhigh` reached the request as
`output_config.effort` (captured with a local recording proxy), and a session written under one
route resumed under the other without an auth error. `POST /v1/messages/count_tokens` answered
404, and `/v1/v1/messages` (the `/v1` base mistake) answered 404 — hence the base rule above.

## Controller lifecycle across harnesses: possible, implemented, proposed

Routing (above) answers "which endpoint does the model come from". A *controller session* needs
more: it must be startable and resumable from an existing shell, know its tmux pane and context
size, be compactable with a machine-checkable receipt, and be steerable while it runs. This section
is the honest comparison; every cell marked **verified** was measured on this host on 2026-12-11
(commands in the last table).

| capability | Claude Code | Codex | Pi |
|---|---|---|---|
| start interactively in the current shell | `claude`, `claude-od` | `codex` (TUI is the default command) | `pi` |
| resume a session | `claude --resume` (shared `~/.claude`, both routes) | `codex exec resume <id> -` (headless); TUI resume exists via `codex resume` | `pi -r` / `--session <id>` |
| headless job | `claude -p` | `codex exec` | `pi -p` |
| provider/account selection | `claude-od` (`CLAUDE_OD_ACCOUNT=github2|volker` → one key from `~/.env.ai`); subscription = plain `claude` | one ChatGPT account per `CODEX_HOME` (`~/.codex`, `~/.codex2`) | `--provider opendesign_volker|opendesign_github2|google` from `~/.pi/agent/models.json` |
| model selection | `--model` (forwarded) | `-m` on exec; config `model` in TUI | `--model provider/id[:level]` |
| effort/thinking | harness default | `-c model_reasoning_effort="medium"` | `:max` suffix / `modelThinkingLevels` in settings |
| context figure visible to the session | **no** (only the harness's own UI) | TUI status line shows `Context N% used`; not exposed to the model | footer `NN.N%/NNNk`; **implemented**: `pi-ctx.sh`, and `pi-ctx-note-extension.js` appends it to tool results |
| compaction command | `/compact` | **unknown** (no documented slash command in 0.174's help) | `/compact <instructions>` |
| compaction receipt a script can check | **no** | **no** | footer percentage drop; **implemented** in `pi-compact-resume.sh` |
| tmux pane known to the session | no | no | `TMUX_PANE` env; **implemented** in the note |
| live steering while running | tmux send-keys | tmux send-keys (verified: paste-buffer + Enter) | tmux send-keys |
| per-session config isolation | shared `~/.claude` by design (resume works across routes) | `CODEX_HOME` per account | `~/.pi/agent` + per-cwd session store |
| `--help` documenting the launcher's own env | **added** to `claude-od` (2026-12-11) | `codex --help` (flags only) | `pi --help` (flags only) |

### Account inventory (as used by these three harnesses)

| account | harness | selected by |
|---|---|---|
| Anthropic subscription | Claude Code | plain `claude` |
| Open Design — Volker / Github2 | Claude Code (via gateway) | `CLAUDE_OD_ACCOUNT` + `~/.env.ai` |
| OpenAI — two ChatGPT accounts | Codex | `CODEX_HOME=~/.codex` vs `~/.codex2` |
| Open Design — Volker / Github2 | Pi | provider IDs in `~/.pi/agent/models.json` |
| OpenRouter ×2 | **not wired** in these three | — |

### Querying Codex's model catalog from the console (slugs, not display names)

`scripts/controller/codex-models.sh [--home PATH] [--json] [--efforts]` asks the app-server's
`model/list` JSON-RPC over stdio and prints the slug `-m` takes, the display name, the default
reasoning effort and every effort the model accepts. The TUI's `/model` picker is NOT a slug
reference: it shows display names ("GPT-6-Sol") and only the server's default page.

Measured 2026-12-11 (codex 0.177.1), and now settled by `account/read`:

| home | account/read | model/list | entitled (TUI picker page) |
|---|---|---|---|
| `~/.codex` | `account: null` — NOT logged in | 11 models (catalog is served unauthenticated) | none |
| `~/.codex2` | `github2@…`, `planType: plus`, `chatgpt` | 8 models | **4**: `gpt-6-astra`, `gpt-6-sol`, `gpt-6-luna`, `gpt-5.6-luna` |

So: the catalog query is the authority for SLUGS, never for entitlement. `gpt-6.2-sol` (and every
`gpt-6.2-*`) is **catalog-only** on this plan: an interactive turn answered it with HTTP 400
`model_not_in_accessible_catalog` ("not supported when using Codex with a ChatGPT account") — the
account was `.codex2`, not the default home; the earlier "wrong home" hypothesis is therefore
**retired**, and the default home is unusable because it has no login at all (it would answer the
catalog and then refuse every turn). Effort defaults and the measured entitled/catalog-only sets are
recorded in `scripts/controller/model-defaults.json`, annotated by
`codex-models.sh --defaults`.

### Gaps against the planned `agctl`

1. **No single entry point.** Today: `claude-od`, `pi-impl.sh`, `codex-impl.sh`, `codex-review.sh`,
   `pi-compact-resume.sh`, `pi-new-resume.sh`, `codex-tmux.sh`, each with its own argument
   grammar. `agctl` is planned but not installed (`command -v agctl` → missing).
2. **`--help` is not a contract.** Only `claude-od` now documents what it consumes. `pi-impl.sh`
   and `codex-impl.sh` take positional arguments and read `.env.controller` keys implicitly
   (`CODEX_ROUTE`, `CODEX_MODEL` are refused loudly with the file named, which is better than
   silence, but not a help page).
3. **Role-bound launchers.** `pi-impl.sh` is *deliberately* implementor-tailored: it owns the
   YIELD/`.done` outcome contract (`SUCCESS`, `CONTEXT-FULL`, `EMPTY-COMPLETION`, ...) and the
   context guard. That is a separate job from "start a controller", which has no launcher at all.
   The role suffix is honest, not accidental.
4. **The start/resume launcher exists only for Pi, and its siblings do not match it.**
   `scripts/controller/pi-ctl-launch.sh [--print-command] [--fresh] <role>` DOES start or resume a
   pi sub-controller in tmux (this section previously missed it) and selects a provider
   (`PI_CTL_PROVIDER`: opendesign_volker default, opendesign_github2). What does not exist is the
   same verb for Claude or Codex, or a way to start a controller in the CURRENT shell: the other
   helpers either launch a detached job (`setsid nohup ... &`) or type into an existing pane. The
   drift is the defect, not the absence.
5. **Context/compact parity** exists only for Pi. Codex shows a context line in its TUI but no
   helper reads it and no automation confirms a compaction; Claude Code exposes neither.
6. **No account registry.** Accounts are selected by three different mechanisms (env var, home
   directory, provider ID), and two OpenRouter accounts are not wired anywhere.

### Proposed `ctl` (the surface `agctl` should expose)

```text
ctl harness                 # what each harness supports on THIS host (the table above, live)
ctl accounts                # registry: name → harness, mechanism, file/home, model allow-list
ctl models -H codex         # models available to that account, from its own config
ctl start  [-H pi|claude|codex] [-a ACCOUNT] [-m MODEL] [-e LEVEL] [--prompt FILE] [--tmux]
ctl resume [-H ...] [SESSION_ID] [--tmux]
ctl status [PANE]           # pane, session id, context %, model, account
ctl compact [PANE]          # harness-specific compact + receipt (pi only today; others refuse by name)
```

Rules it must keep: the caller environment wins over `$CONTROLLER_HOME/controller.local.env`, which
wins over the committed `scripts/controller/.env.controller`; `~/.env.ai` holds only API keys and is
never sourced wholesale into a child; an unknown account/model is a **usage error (exit 2)** naming
the valid values, and `--help` on every entry point prints the harness matrix line for itself, the
account mechanism it honors, the env vars it consumes, and its exit codes.

### Verification (2026-12-11)

| claim | command |
|---|---|
| Codex TUI is the default command | `codex --help` → "If no subcommand is specified, options will be forwarded to the interactive CLI" |
| Codex resume inherits the configured model | launched a resume without `-m`; header said `model: gpt-6-luna` |
| default Codex home refuses sol | `codex` in a pane with the ambient `CODEX_HOME` → `model_not_in_accessible_catalog` |
| Pi exposes no context to the model | `pi --help` lists no context option; the value exists only in the footer (hence the extension) |
| `claude-od` shares `~/.claude` | its header: "this launcher sets no CLAUDE_CONFIG_DIR" |
