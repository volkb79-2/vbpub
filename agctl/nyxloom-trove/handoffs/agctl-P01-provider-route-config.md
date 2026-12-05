---
schema_version: 1
id: agctl-P01-provider-route-config
project: agctl
title: "Strict provider and route registries with load-time capability validation"
tier: implement-2
input_revision: "54f8a32f8"
source: {kind: backlog, ref: "KNOWN_ISSUES_TODO_BACKLOG.md#agc-6"}
stack: none
depends_on: []
session: fresh
scope:
  touch:
    - "src/agctl/providers.py"
    - "src/agctl/routes.py"
    - "src/agctl/capability.py"
    - "src/agctl/creds.py"
    - "src/agctl/providers.sample.toml"
    - "src/agctl/routes.sample.toml"
    - "src/agctl/cli.py"
    - "tests/test_providers.py"
    - "tests/test_routes.py"
    - "tests/test_capability.py"
    - "tests/test_creds.py"
    - "tests/test_provider_route_cli.py"
    - "README.md"
    - "docs/DESIGN-GUIDE.md"
    - "docs/CONSUMERS.md"
    - "CHANGES.md"
    - "KNOWN_ISSUES_TODO_BACKLOG.md"
  forbid:
    - "scripts/controller/"
    - "src/agctl/estate.py"
    - "src/agctl/runs.py"
    - "src/agctl/sources.py"
    - "src/agctl/bounded.py"
    - "src/agctl/gitstate.py"
    - "src/agctl/config.py"
    - "src/agctl/__init__.py"
    - "tests/conftest.py"
    - "run-gate.toml"
    - "cmru.toml"
    - "pyproject.toml"
    - "scripts/"
oracles:
  - id: O1
    observable: "A route without `effort` is refused at load with exit 2 and the message names the route id and the field; a provider's `default_effort` never becomes any route's resolved effort, proven by a provider carrying `default_effort = \"max\"` beside a route with `effort = \"high\"` resolving to `high`, and by a route-only load that cannot consult a provider default because no such field is ever read"
    negative: "A route omitting `effort` inherits the provider's `default_effort`, or the registry resolves a route's effort from any provider field, or a route whose effort differs from the provider's documented default is refused or downgraded as if that were a defect"
    gate: tests
  - id: O2
    observable: "Unknown key, missing reference, duplicate identity, bad enum value, bad schema_version, and an unparseable file each refuse at load with exit 2, a message naming the file/table/field, and no partially built registry; a schema-valid document loads fully"
    negative: "An unknown key or a dangling `provider`/`account` reference is ignored (load succeeds with a silently incomplete registry), or a malformed document is reported as 'no entries'"
    gate: tests
  - id: O3
    observable: "The capability table refuses every (harness, api_dialect) pair it does not explicitly enable and the refusal lists the valid pairs; the two enabled Pi pairs load; `claude-code`/`codex` pairs are refused in this milestone"
    negative: "Protocol compatibility alone lets an unexercised pair through, or a refusal reports an empty/absent valid-pair list"
    gate: tests
  - id: O4
    observable: "An inherited environment value wins and the optional `env_file` is consulted only when the variable is absent from the inherited environment; only the selected variable is returned, no other variable's value appears in any returned value, message or on stdout/stderr, and an absent variable with no readable `env_file` refuses with exit 2 rather than resolving to an empty string"
    negative: "The env file overrides an inherited value; the function returns a widened mapping (the whole environment) instead of one value string; a present-but-empty inherited value is treated as present; or a missing credential resolves to an empty value instead of a refusal"
    gate: tests
  - id: O5
    observable: "`agctl providers` and `agctl routes` print the loaded registry, each route's resolved effort marked as its own stated choice and each account's credential readiness labelled separately from model availability, and both are read-only (no file written, no network, no subprocess); an unknown `--route`/`--provider` selector exits 2 naming it"
    negative: "A read-view mutates state, emits a credential value, or merges credential readiness into a model-availability claim; or an unknown selector renders as an empty table with exit 0"
    gate: tests
gates: [tests]
escalate_if:
  - "a named contract cannot be met as specified"
  - "scope requires a forbidden file"
  - "an oracle cannot be made to fail on the pre-change code, or requires a live provider or network response"
  - "a behaviour the brief names is contradicted by the existing package and the conflict is not resolvable inside the allowed files"
---

# agctl-P01 — strict provider and route registries with load-time capability validation

Worktree `/workspaces/vbpub/.worktrees/agctl-agc6-p1a`, branch `agctl-agc6-p1a`, base
`689e043d6` (the operator-approved rev 5 design). All paths in this brief are relative to
that worktree unless they start with `/`.

**Start state:** your branch already carries three commits on top of the design base
`689e043d6` — the carve (`54f8a32f8`), its `input_revision` freeze, and this brief's
route/effort line. They are already in your tree; start from `HEAD` and add your own
commits. When the self-review step says `git diff <base>..HEAD`, your base is
`689e043d6`: it deliberately includes these three docs-only commits, so you see the
contract and the docs you are asked to complete in one diff.

**Launch route and effort (house rule 4, stated here so the caller's selection is on the
record):** route `deepseek-pi-volker` (OpenDesign, `deepseek-v4.1-flash-eco`), effort
`PI_THINKING=high`. This package is contract class `2d`: every public name, field, refusal
and gate command is fixed above, so the remaining work is ordinary construction and local
debugging, not frontier design. `high` is the wrapper default and the right level here;
`max` is reserved for packages whose design is still open.

## Context to read first

Read exactly these, then start. Each is a pointer, not a summary to trust.

1. `docs/design/agctl/DESIGN.md` §5.1 (lines 69-78), §5.2 (80-89), §5.3 (91-98), §5.4
   (100-110), §5.5 (114-129). §5.4 line 102 is the binding sentence: **every route states
   its effort explicitly; a provider's `default_effort` is documentation no launch reads.**
2. `agctl/src/agctl/config.py:1-55` — the package's error idiom you must copy: the module
   docstring's rule list, `class ConfigError` at `:45` (it carries `exit_code = 2`, which
   cli-extended reads via `getattr`), and `def expand` at `:77`.
3. `agctl/src/agctl/config.py:97-121` — `_read_toml`: read the file, `tomllib.loads`, then
   check unknown keys *explicitly* and raise naming file and key. Your three new loaders
   do the same thing one level deeper.
4. `agctl/src/agctl/cli.py:41-84` — `_estate` (a thin handler that imports the reader lazily),
   `build_cli` (`CliRegistry(...)` with `expected_exceptions=(ConfigError, OSError,
   ValueError)` at `:60`, then `registry.register(VerbSpec(...))` at `:62`).
5. `agctl/tests/test_cli_and_config.py:99-121` — the parametrised malformed-TOML test idiom
   (`pytest.raises(ag_config.ConfigError, match=...)` over a list of `(text, expected)`
   pairs). Mirror this shape; it is how every refusal in this package is proven.
6. `agctl/tests/test_cli_entry.py:99-119` — how a VebSpec's declared flags are asserted, and
   the `_ident()` helper for building a registry in a test.
7. `agctl/README.md` (whole file, 141 lines) — the voice and structure your three doc files
   must match: table of inputs, an explicit "what is unverified" section, a safety contract.
8. `agctl/run-gate.toml:1-30` — the one registered lane, `tests`, and its 100 % line+branch
   floor. Your new modules are judged by that floor.
9. `agctl/CHANGES.md:1-10` and `agctl/KNOWN_ISSUES_TODO_BACKLOG.md:46-54` — where the
   `[Unreleased]` entry and the AGC-6 status line go.

**Facts already verified by the carver — do not re-derive them:**

- `pi` accepts exactly the seven efford values `off, minimal, low, medium, high, xhigh, max`
  (`pi --help`, pi 1.8.0). This is the closed vocabulary `capability.py` owns.
- A bare `[model.gpt-6.2-sol]` TOML header parses as `{'model': {'gpt-6': {'2-sol': {}}}}` —
  quoted keys are mandatory for every dotted id (`[model."gpt-6.2-sol"]`,
  `[provider."openai-codex"]`). Verified with `tomllib` in this container. Your sample files
  and your error paths must assume a quoted-key grammar, and the sample must be loadable by
  the shipped loader.
- The package's `iter`/`pathlib` style: stdlib only, `from __future__ import annotations`,
  type hints on every public function, module docstring stating the rules the module keeps.

## Contract class and packet

**Contract class `2d`** (constrained implementation): exact signatures and shapes below, a
numbered construction recipe, and prepared acceptance shapes. The remaining work is ordinary
code construction, not contract discovery. Anything below that you cannot implement as
written is a BLOCKED trigger, not an invitation to choose a different contract.

### Interfaces and grammar (normative)

**`src/agctl/providers.py`**

- Owner: `.providers`. Public surface exactly:
  - `DIALECTS = frozenset({"openai-codex", "openai-compatible"})` — the dialects a provider
    may declare in this milestone (DESIGN §5.2's two Pi rows).
  - `PROVIDER_KEYS = frozenset({"kind", "base_url", "api_dialect", "default_effort"})`
  - `ACCOUNT_KEYS = frozenset({"auth_home", "key_var", "env_file"})`
  - `@dataclass(frozen=True) class Account: id: str; auth_home: str | None; key_var: str |
    None; env_file: Path | None`
  - `@dataclass(frozen=True) class Provider: id: str; kind: str; api_dialect: str;
    base_url: str | None; default_effort: str | None; accounts: Mapping[str, Account]`
  - `@dataclass(frozen=True) class ProviderRegistry: path: Path; providers: Mapping[str,
    Provider]`
  - `def load(path: Path) -> ProviderRegistry`

**`src/agctl/routes.py`**

- Owner: `.routes`. Public surface exactly:
  - `ROUTE_KEYS = frozenset({"provider", "account", "model", "effort", "harnesses"})`
  - `REQUIRED_ROUTE_KEYS = frozenset({"provider", "account", "model", "effort", "harnesses"})`
  - `@dataclass(frozen=True) class Route: id: str; provider: str; account: str; model: str;
    effort: str; harnesses: tuple[str, ...]`
  - `@dataclass(frozen=True) class RouteRegistry: path: Path; routes: Mapping[str, Route]`
  - `def load(path: Path, providers: ProviderRegistry) -> RouteRegistry`

**`src/agctl/capability.py`**

- Owner: `.capability`. Public surface exactly:
  - `HARNESS_DIALECTS: Mapping[str, frozenset[str]] = {"pi": frozenset({"openai-codex",
    "openai-compatible"})}` — the ONE enabled pair set for this milestone (DESIGN §5.2:
    Claude Code and Codex have no enabled pair until their adapters exist).
  - `@dataclass(frozen=True) class Refusal: harness: str; dialect: str; valid: tuple[str, ...]`
  - `def check(harness: str, dialect: str) -> Refusal | None` — `None` means enabled.
  - `def require(harness: str, dialect: str) -> None` — raises `ConfigError` naming the pair
    and listing the valid dialects for that dialect, or the enabled pairs when the dialect
    is unknown; message must contain the refused pair verbatim.

**`src/agctl/creds.py`**

- Owner: `.creds`. Public surface exactly:
  - `def resolve(key_var: str, env_file: Path | None, *, env: Mapping[str, str]) -> str`
    — returns the value only; raises `ConfigError` when the variable is absent from both the
    inherited mappping and a readable file, when a named `env_file` does not exist or is
    unreadable, and when the resolved value is empty. Message names the variable and the file,
    never the value.
  - `def read_env_file(path: Path) -> Mapping[str, str]` — parses `KEY=VALUE` lines, strips
    optional `export `, ignores blank lines and `#` comments, and raises `ConfigError` naming
    the line number for any line that is neither. Does not evaluate shell expansions, does
    not run a subprocess, and never logs values.
  - `ALL_EFFORTS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")` and
    `def check_effort(value: str) -> None` raising `ConfigError` naming the value and the
    valid set. Keep this in `capability.py` instead if you prefer — but exactly one module
    owns it, and the brief's `capability.py` surface above then gains
    `ALL_EFFORTS`/`check_effort`. State in the report which module owns it.

`ConfigError` is imported from `.config` and never redefined; `providers.py`, `routes.py`,
`capability.py` and `creds.py` must not define a second error type.

### Valid and invalid examples (grammar proof)

Valid provider document (quoted keys, `schema_version = 1` at top):

```toml
schema_version = 1

[provider."openai-codex"]
kind = "openai-subscription"
api_dialect = "openai-codex"
default_effort = "xhigh"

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

Valid route document:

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
```

Six invalid documents, each a distinct refusal (each is also an oracle case):

| invalid document (essential part) | required refusal |
|---|---|
| a `[route.x]` with `provider, account, model, harnesses` and **no `effort`** | names route id `x` and field `effort`; exit 2 |
| `[provider.dark]` with `api_dialect = "anthropic-messages"` | names file, provider `dark`, and the two valid dialects |
| `[route.y]` naming `provider = "nope"` | names route `y` and the unresolved provider id |
| `[provider.a]` and `[provider.a]` defined twice in one file | `tomllib` refuses it; your loader must not swallow that as "absent" — the message names the file |
| `[route.z]` with `harnesses = ["codex"]` | capability refusal listing the enabled pairs |
| top-level `schema_version = 2` | names the file, the expected `1`, and the found value |

### Required flow

1. `providers.load(path)` — absent file is `ConfigError` naming the path (never "no
   providers"); `tomllib` decode failure is `ConfigError` naming file and the parse error;
   `schema_version` must be present and `== 1`; top level may hold only `schema_version` and
   `provider`; each provider table may hold only `PROVIDER_KEYS` plus `account`; each account
   table may hold only `ACCOUNT_KEYS`; `api_dialect` must be in `DIALECTS`; `default_effort`,
   when present, must pass `check_effort`; `env_file`/`auth_home` expand `~` and resolve
   relative to the registry file's directory, once, at load.
2. `routes.load(path, providers)` — same top-level discipline; every `REQUIRED_ROUTE_KEYS`
   key present and no unknown key; `provider` must exist in `providers.providers`; `account`
   must be a declared account **of that provider** — and because both providers in the sample
   legitimately declare an account called `volker`, a loader that resolved accounts in one
   global namespace would pass a careless test. `tests/test_routes.py` must contain a case
   where the same account id exists under provider A while a route names provider B with that
   account, and the refusal must name B (a globally-resolving implementation accepts it).
   `effort` must pass `check_effort`;
   `harnesses` must be a non-empty list of strings, each checked with `capability.require`
   against that provider's `api_dialect`; a trailing comma or a duplicate route key is
   `tomllib`'s refusal, propagated as `ConfigError` naming the file.
3. Resolve **nothing** about effort from a provider: the returned `Route.effort` is the
   route's own string. There is no code path in this package that reads
   `provider.default_effort` to fill a route. That absence is O1's negative and it is
   asserted by loading a provider with `default_effort = "max"` and a route with
   `effort = "high"` in one test.
4. `creds.resolve` — inherited `env` first (`if key_var in env`), then `env_file` when
   declared; empty string counts as absent; absence refuses. Never mutate or return the
   environment mapping itself.
5. CLI: register **two flat read-only verbs** in `cli.py`, sibling to `estate`, each
   `include_progress=False`, `mutating=False`, with an optional `--registry PATH` and the
   built-in `--json`:
   - `providers` — the loaded provider registry plus each account's credential readiness
     (`ready` / `not_ready:<reason>`), labelled "credential" and never merged with any
     model-availability claim;
   - `routes` — one row per route with its resolved `effort` marked as the route's own
     stated choice.
   `--registry` defaults to `$CONTROLLER_HOME/providers.toml` / `routes.toml`, resolved via
   `config.load(...)`'s `home` field — do **not** reimplement path resolution. JSON is
   `{"schema": "agctl-providers/1"}` / `{"schema": "agctl-routes/1"}` (matching the
   `agctl-estate/1` / `agctl-run/1` naming already in this package). Exit 0 renders a view,
   exit 2 is a refusal or an unknown `--route`/`--provider` selector.

   **cli-extended mechanics, verified by the carver:** `VerbSpec.name` is a single flat token;
   a space-named verb is not selectable, and a nested sub-command is built with
   `delegate=` (a second `CliRegistry(...).build()` registered under the parent verb name),
   exactly as nyxloom's `_group` does (`nyxloom/src/nyxloom/cli_registry.py:235-245`).
   `include_json` is on by default, so do **not** also declare an `--json` `OptionSpec` —
   that raises `ArgumentError: conflicting option string: --json` (measured). Do not build a
   `providers show` / `routes show` hierarchy: the approved design names
   `agctl status providers` and `agctl limits` for the *later* status surface, and this
   package's two flat verb names must not pre-empt that vocabulary.

### Topology and bounds

- The registries live **outside** the package (`$CONTROLLER_HOME`), never in package data.
  The two committed files are `*.sample.toml` beside the modules and are loaded **by tests
  only**; no runtime path defaults to them (DESIGN §5.1 line 75: the samples are never
  silently substituted).
- Path translation happens once, in `providers.load`/`routes.load`, and is never re-derived
  by a consumer: a `~` is expanded there, a relative `env_file` resolves against the registry
  file's own directory. No caller may join a path again.
- `bounds`: every registry file is read whole (they are small and declaratively human-sized),
  so no `bounded.py` helper is needed — do not add one, and do not import `bounded`.

### Decision table

| input state | outcome | message contains | exit |
|---|---|---|---|
| registry file absent | refusal | the path, "does not exist" | 2 |
| TOML parse failure | refusal | the path, the parser's reason | 2 |
| `schema_version` missing / not 1 | refusal | path, expected `1`, found value | 2 |
| unknown top-level or table key | refusal | path, table, key name | 2 |
| `api_dialect` outside `DIALECTS` | refusal | file, provider id, valid dialects | 2 |
| effort outside the seven values | refusal | the value, the valid set | 2 |
| route missing a required key | refusal | route id, the missing field | 2 |
| route's provider/account unresolved | refusal | route id, the missing reference | 2 |
| `(harness, dialect)` not enabled | refusal | the pair verbatim, valid pairs | 2 |
| credential absent everywhere | refusal | the variable, the file | 2 |
| valid documents | loaded registry | — | 0 |
| unknown selector in `agctl routes` | refusal | the id, the declared ids | 2 |

### Traceability

| work | owner | oracle | fixture / test | controlled break |
|---|---|---|---|---|
| required route effort | `.routes` | O1 | `tests/test_routes.py` | fill effort from `provider.default_effort` → O1 red |
| strict load discipline | `.providers`/`.routes` | O2 | both test files, parametrised | ignore an unknown key → O2 red |
| capability refusal | `.capability` | O3 | `tests/test_capability.py` | allow `codex` → O3 red |
| env-first + file fallback | `.creds` | O4 | `tests/test_creds.py` | file wins over env → O4 red |
| read-only verbs, unknown selector | `cli.py` | O5 | `tests/test_provider_route_cli.py` | unknown selector renders empty → O5 red |

### Degrees of freedom

Private helper names, the internal decomposition of one loader, and local error-message
wording **within** the fragments this brief fixes. Everything else — the public names,
the dataclass fields, the seven effort values, the enabled pairs, the resolution order, the
exit codes, the JSON schema ids, and the ownership of `ALL_EFFORTS` (one module, named in
the report) — is fixed. If changing one of those seems necessary, that is `BLOCKED:`.

## Work — numbered subtasks, each a commit and a yield boundary

**Subtask 1 — `capability.py` + its tests (red first).**
Write `tests/test_capability.py` asserting O3 (enabled `pi`×both dialects; refusal for
`codex`×`openai-codex'`, for `claude-code`, for an unknown dialect, and that a refusal's
valid-list is non-empty and names the accepted pairs; plus the effort vocabulary refusal).
Commit the test alone first and run the lane once: it must fail on the missing module, and
name that. Then implement `capability.py`. Commit. **This order is mandatory: the brief and
the gate both require a red witness for each new test file.**

**Subtask 2 — `providers.py` + `tests/test_providers.py`.** Same red-first order. Cover every
row of the decision table for providers, the quoted-key grammar (a dotted provider id loads
as one key), `default_effort` validation, and the two `~`/relative path resolutions. Commit
the tests, run the lane, observe the named failure, then implement, commit.

**Subtask 3 — `routes.py` + `tests/test_routes.py`.** Red first. O1's positive and negative
are both here: a provider with `default_effort = "max"` beside a route with `effort = "high"`
resolves to `"high"`; a route with no `effort` is refused naming route and field. Also: the
`(harness, dialect)` validation calls `capability.require`, and a route naming a provider
that does not exist is refused. Commit tests, run, observe red, implement, commit.

**Subtask 4 — `creds.py` + `tests/test_creds.py`.** Red first. O4 in full: env wins; file is
used only when env lacks the name; empty value counts absent; a `env_file` that does not
exist refuses; a non-`KEY=VALUE` line refuses naming its line number; and a leak test asserting
that neither `str(exc)` nor captured stdout/stderr contains the secret value (use a unique
sentinel value in the fixture). Commit tests, run, observe red, implement, commit.

**Subtask 5 — the two sample registries + a test that they load.** Commit
`src/agctl/providers.sample.toml` and `src/agctl/routes.sample.toml` with the
`volker`/`github2`/`opendesign` facts from DESIGN §5.5 (the agent dirs literally, the OD
`key_var`s and `~/.env.ai`, `impl-github2-luna` at `xhigh`, `review-sol` at `medium`). Add to
`test_providers.py`/`test_routes.py` a test that loads the committed samples through the
shipped loader and asserts the expected ids and resolved efforts. A sample that the loader
refuses is a red the gate catches.

**Subtask 6 — the CLI verbs + `tests/test_provider_route_cli.py`.** Red first: the two
flat read-only `VerbSpec`s, `--registry`, the built-in `--json`, the two schema ids, exit 0/2
behaviour and the unknown-selector refusal, plus asserts that neither verb declares a
mutating option, neither re-declares `--json`, and that `--help` names both. Then implement the handler wiring in `cli.py`
(lazy import from `.providers`/`.routes`/`.creds`, exactly as `_estate` does). Commit tests,
run, observe red, implement, commit.

**Subtask 7 — user documentation.** `agctl/README.md` gains a section for the two registries
(task is WHAT), `agctl/docs/DESIGN-GUIDE.md` (new file) records WHY — the provider/route split,
`effort` required and why `default_effort` is documentation, why the capability table refuses
instead of trusting config, why env-first with the file as fallback, why samples never default
— and `agctl/docs/CONSUMERS.md` (new file) gives pasteable examples: a minimal
`providers.toml`+`routes.toml` pair, `agctl providers show`, `agctl routes show --json`, and
one worked case of the OD key coming from `~/.env.ai` while the subscription key is inherited.

**Every command named in any of the three files must exist in the shipped CLI, and every
config example must load through the shipped loader** — add one test that loads the exact
TOML blocks from `CONSUMERS.md` so a doc rot is a red lane, not a stale sentence. Do **not**
invent a verb for convenience (no `sample-path`, no `providers validate`): if the brief's
verbs do not cover a step a reader needs, describe the concrete file operation instead
(`install -m 0644 agctl/src/agctl/provider-registry.sample.toml ~/controller/providers.toml`).
A named-but-absent command is the hollow-doc failure this package exists to stop.

Update `CHANGES.md` `[Unreleased]` and the AGC-6 line in
`KNOWN_ISSUES_TODO_BACKLOG.md` (Phase 1 is partly landed; the launch/resume and live-status
half is still open).

**Subtask 8 — self-check and the lane on the code head.** Run the lane on the newest commit
that touches source or tests (green), then the docs commit (no lane needed), then prove the
docs-only tail with `git diff --name-only <code-head>..HEAD -- agctl docs` printing the two
`docs/` entries only. Write the report.

## Oracles (the behavioral contract, and what a broken version does)

O1-O5 are in the frontmatter above and are the acceptance set. In the body, the four that
carry the most weight are:

- **O1 (effort).** Observable: a route without `effort` refuses, naming route and field; a
  route states its effort and a provider that documents a different `default_effort` does not
  change it, and that difference is accepted (not an error, not a warning). Negative: a route
  omitting `effort` silently inherits `default_effort`, or a deliberate use-case difference is
  refused.
- **O2 (strictness).** Observable: each malformed/incomplete document refuses at load, names
  file and field, and leaves no partially built registry. Negative: an unknown key or a
  dangling reference loads as a silently incomplete registry.
- **O4 (credentials).** Observable: inherited environment wins; the optional file is a
  fallback only; an empty inherited value counts as absent so the file is consulted; absence
  everywhere refuses; the return type is one `str`; no value escapes to output. Negative: the
  file overrides the environment, or a missing credential resolves to an empty value, or the
  whole environment is returned.
- **O5 (read-only view).** Observable: both verbs render and exit 0; an unknown id exits 2
  naming it; no file is written, no subprocess runs. Negative: the view mutates, leaks a
  value, or reports success for an undeclared id.

**Implementation-packet discipline:** a test that would pass on the pre-change code proves
nothing here — every oracle above has a pre-change failure by construction (the modules do
not exist). The red-first order in the Work steps is what makes that visible at the gate.

## Oracles must NOT contain (§3b — read this before writing any test)

- **Nothing may make the verdict depend on how fast the machine is.** No `monotonic`
  deadlines, no `sleep`, no elapsed-time or iteration-count assertions. Wait on a real
  synchronization point or remove the wait. A timeout is legal only as a generous
  hang-failsafe (60 s) and must never decide pass/fail.
- **Nothing may depend on test order, worker assignment or a sibling test.** Use `tmp_path`
  per test; never mutate `os.environ` without `monkeypatch`; pass the environment as an
  argument (the signatures above take `env: Mapping[str, str]`) rather than reading
  `os.environ` inside the code under test.
- **No hollow tests.** No `pass` bodies, no assert-nothing-raised, no asserting a private
  attribute or a call count instead of behaviour. Never weaken an assertion to get green.
- **No coverage evasion.** No `# pragma: no cover`, no exclusion comments anywhere (the lane's
  100 % line+branch floor is real). If a line is genuinely unreachable, restructure so it
  does not exist.
- **Network, clock and filesystem are inputs.** No live provider, no HTTP, no real
  `$CONTROLLER_HOME`; every path is a `tmp_path` (or one of the two committed samples).
  No `datetime.now()`.
- **No predicted measurements.** Do not write a test asserting a coverage number, a "missing
  lines" list, or that a branch is permanently unreachable. Assert the behaviour; the lane's
  own floor is the policy.

## Running things — the gate

The gate is **agctl's registered `tests` lane** in the shared `tester-unified` image:

```bash
cd /workspaces/vbpub && CONTROLLER_REMOTE_GATE_HOSTS="v1001 r1002" \
  scripts/controller/remote-gate.sh v1001 agctl tests <full-40-char-sha>
```

- It judges a **commit**, so commit first; run it in the **foreground**; fallback host
	returns on `v1001` refusal or unreachability.
- Printed verdict and `run-gate.commit=<sha>` binding are read from the command's own output,
  never from a `| tail`.
- `UNCOVERED_LINES` naming only a file whose new branch lands in the *next* commit is an
  expected intermediate red; the tests-then-implementation commits are what make it green.
  `COMMAND_FAILED` on the deliberately red-first tests-only commit is the witness working.
- Exit 75 (not admitted) or exit 3 transport: retry once, then report. Exit 76
  `INCONCLUSIVE-OOM` is not a lane FAIL. Any other exit 3 is never retried.

## Scope, forbid, out of scope

**Allowed:** only the `scope.touch` paths above. **Forbidden:** `scripts/controller/**`
(owned by rollback until an agreed cutover), every other `agctl/src/agctl/*.py` module
(especially `estate.py`, `runs.py`, `sources.py`, `bounded.py`, `config.py` — this package
adds registries; it does not refactor the readers), `tests/conftest.py`, `run-gate.toml`,
`cmru.toml`, `pyproject.toml`, and `docs/design/agctl/DESIGN.md` (the approved design is
frozen; a design conflict is BLOCKED, not an edit). **Out of scope entirely:** any live
provider status reader, any launch/resume code, `agctl run`, `status`/`limits` subjects,
Pi RPC introspection, the OD usage reader, and the `--effort` override plumbing. Those are
later packages; record them as owed in the report.

## BLOCKED rule (mechanical)

If a named contract cannot be met as specified, if completing the work requires a forbidden
file, if a named oracle cannot be made red first, or if the approved design contradicts what
the brief asks for: **STOP.** Write `BLOCKED: <reason>` to the report file, commit what is
committed, and exit. Do **not** improvise a workaround, and do not quietly widen the file
list. BLOCKED is a success mode — it re-routes the package cheaply.

A gap that is a *product* call (a naming or user-facing choice) is not BLOCKED by default:
state the options and their consequences in the report and continue with the smallest
reversible choice the brief already implies.

## Report

Write the report before you finish, at the exact absolute path
`/workspaces/vbpub/.controller-state/agctl/reports/agctl-P01-provider-route-config.md`
(it is outside the worktree; create the directory if needed). That path is the ONE location outside the
worktree this brief authorises you to write, together with the lane logs `remote-gate.sh`
writes; every other write stays inside the worktree. It carries: the numbered
subtasks with their commit shas, the red-proof run ids and the failing lines each produced,
the green run id bound to the code head, the docs-only proof command and its output, which
module owns `ALL_EFFORTS`, the file-by-file disposition, what was deliberately left to later
packages, and any unresolved item. Do not tabulate per-head lane history.
