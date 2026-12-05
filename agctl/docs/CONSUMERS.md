# agctl — adopting the provider and route registries

Paste these examples; they are the shapes the shipped loader accepts. The reasoning behind
each rule is in `DESIGN-GUIDE.md`; the full contract is `docs/design/agctl/DESIGN.md` §5.

## 1. Create the two live files

The live registries are **not** in the package: they live under `$CONTROLLER_HOME`
(`~/controller` by default) and they are gitignored. The committed `*.sample.toml` files in
`src/agctl/` are a starting point, never a default.

```bash
mkdir -p ~/controller
install -m 0644 agctl/src/agctl/providers.sample.toml ~/controller/providers.toml
install -m 0644 agctl/src/agctl/routes.sample.toml    ~/controller/routes.toml
```

Run both commands from the repository checkout: the committed samples live in the source
tree (`agctl/src/agctl/`), and a built wheel does not yet ship them as package data
(backlog AGC-7). This prints the directory to source them from:

```bash
python3 -c 'import agctl.providers as p, pathlib; print(pathlib.Path(p.__file__).parent)'
```

That path is the checkout's `src/agctl/` only when agctl is imported from the source tree
(`PYTHONPATH=src`); from an installed wheel it names the installed package, whose sample
files are absent today.

## 2. `providers.toml` — the services

Quoted keys are mandatory for a dotted id (`[provider."openai-codex"]`, not
`[provider.openai-codex]`, which TOML reads as nested tables).

```toml
schema_version = 1

[provider."openai-codex"]
kind = "openai-subscription"
api_dialect = "openai-codex"
default_effort = "xhigh"          # documentation only; never inherited by a route

[provider."openai-codex".account."volker"]
auth_home = "~/.pi-codex-volker"

[provider."openai-codex".account."github2"]
auth_home = "~/.pi-codex-github2"

[provider."opendesign"]
kind = "openai-compatible"
api_dialect = "openai-compatible"
base_url = "https://amr-link.open-design.ai/v1"

[provider."opendesign".account."volker"]
key_var = "OPENDESIGN_API_KEY_VOLKER"
env_file = "~/.env.ai"
```

## 3. `routes.toml` — the assignments

Every route states `effort`. There is no inherited value to omit.

```toml
schema_version = 1

[route."impl-github2-luna"]
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "xhigh"
harnesses = ["pi"]

[route."review-sol"]
provider = "openai-codex"
account = "github2"
model = "gpt-6.2-sol"
effort = "medium"
harnesses = ["pi"]

[route."od-eco"]
provider = "opendesign"
account = "volker"
model = "deepseek-v4.1-flash-eco"
effort = "high"
harnesses = ["pi"]
```

## 4. Inspect what loaded

```bash
agctl providers                    # human rows; credential readiness labelled, never a value
agctl providers --json             # {"schema": "agctl-providers/1", ...}
agctl providers --provider opendesign    # one provider, or exit 2 naming the id
agctl routes                       # each route's resolved effort, marked as its own choice
agctl routes --json                # {"schema": "agctl-routes/1", ...}
agctl routes --registry ~/controller/routes.toml
agctl routes --route impl-github2-luna   # one route, or exit 2 naming the id
```

`agctl providers` prints one block per provider and one row per account:

```text
provider openai-codex
  kind=openai-subscription api_dialect=openai-codex
  documented default (not inherited)=xhigh
  account volker
    credential=ready
  account github2
    credential=ready
```

`agctl routes` prints each route's own assignment, and its effort is marked as the route's
stated choice rather than as a default it inherited:

```text
route review-sol
  provider=openai-codex account=github2 model=gpt-6.2-sol
  effort=medium (route's own stated choice)
  harnesses=pi
```

Exit 0 renders a view; exit 2 is a refusal or an unknown subject, and the message names the
file and field. Like every reader in this package, nothing is written and no network or
subprocess is used.

## 5. Two real credential cases

**The subscription key is inherited** — the OpenAI-subscription route needs no credential
entry at all; pi reads the account's agent directory.

**The service key is in a file** — OpenDesign's keys live in `~/.env.ai`, which this
development container does *not* export by default:

```bash
# inherited environment first; the file is consulted only when the name is absent
agctl providers           # credential=not_ready: OPENDESIGN_API_KEY_GITHUB2: ...
set -a; . ~/.env.ai; set +a
agctl providers           # credential=ready
```

The reason names the variable and the file; it never prints a value. `credential=ready` means a
credential resolves. It is **not** a claim that the account
serves a particular model: `pi auth check` reports ready for a model a limited subscription
refuses at generation. The two facts are deliberately reported separately (DESIGN §5.3).

## 6. What a refusal looks like

Each is exit 2, synchronous, and names the file and field:

| you wrote | the refusal names |
|---|---|
| a route without `effort` | the route id and the missing `effort` field |
| `api_dialect = "anthropic-messages"` | the provider id and the two valid dialects |
| `harnesses = ["codex"]` | the refused `(harness, dialect)` pair and the enabled pairs |
| `provider = "nope"` on a route | the route id and the unresolved provider |
| a key absent from the environment and the file | the variable name and the file (never the value) |
| `schema_version = 2` | the file, the expected `1`, and what it found |

## 7. What is intentionally not here yet

This package ships the registries, the capability table and credential resolution. Live
provider status, `agctl run`, `agctl limits` and cached/cold resume are later phases (backlog
AGC-6); the design's Phase 1b adds the first supported provider usage reader.
