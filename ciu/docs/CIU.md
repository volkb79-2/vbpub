# CIU — Single-Stack User Guide

CIU renders a stack's TOML templates, resolves secrets, executes hooks, generates
the compose overlay, and starts one stack via `docker compose`. For multi-stack
orchestration see [CIU-DEPLOY.md](CIU-DEPLOY.md). Normative contract:
[SPEC.md](SPEC.md).

---

## Quick Start (against test-repo)

```bash
# 1. Bootstrap the workspace env (once per machine / on reset)
cd test-repo
ciu env generate
eval "$(ciu env print)"        # `source ciu.env` still works this release

# 2. Render TOML only (preflight / debugging)
ciu up --dir infra/redis-core --render-toml

# 3. Dry-run — full pipeline except `docker compose up` [S8.3 steps 1–15]
ciu up --dir infra/redis-core --dry-run

# 4. Start the stack
ciu up --dir infra/redis-core

# 5. Inspect the secrets table (names, directives, store paths — never values)
ciu secrets list --dir infra/redis-core    # [S4.25]

# 6. Rotate a local secret (deletes its store file)
ciu secrets reset --dir infra/redis-core --name redis_password   # [S4.25]

# 7. Full reset — containers + volumes + rendered files (keeps secrets)
ciu up --dir infra/redis-core --reset --yes   # [S6.4; one stack]

# 8. Reset everything including secret store files
ciu secrets reset --dir infra/redis-core --yes   # [S4.25; after the reset]
```

---

## CLI Reference

CIU ships one console entrypoint, **`ciu`**, a flat verb dispatcher. The full
verb table and legacy-flag mapping live in **[FEATURES.md](FEATURES.md)**; the
common verbs are:

| Verb | Purpose |
|---|---|
| `ciu env [generate\|print]` | show / regenerate `ciu.env` / print it as shell `export` lines |
| `ciu render` | render global + stack config (TOML only) |
| `ciu up [--profile N \| --dir PATH]` | render + secrets + `compose up` |
| `ciu down [--profile NAME]` | stop selected project containers (volumes preserved) |
| `ciu down --dir PATH` | stop only one stack's running Compose project |
| `ciu clean` | complete teardown (S6.4 invariant) |
| `ciu status [--gate \| --preflight [--strict]]` | per-stack report (default) / health gate verdict / image tool probe |
| `ciu diagnose` | read-only OOM/exit/health/log diagnosis (S10.5) |
| `ciu bake` · `ciu dev <stack>` | build prod image · run the dev loop (S5a) |
| `ciu secrets list\|reset` | inspect / delete secret store files |

`ciu <verb> -h` prints that verb's own options. The public dispatcher does not
accept a flat `ciu -d <stack> …` form: use `ciu up --dir <stack>` for a
single-stack engine run. `ciu render` renders the global chain and stacks
selected by the active/explicit profile; it deliberately has no `--dir` flag.

**What is read-only, and about what** (CIU-162 / S2.8e):

- `ciu env generate` — writes only this checkout's identity records
  (`ciu.env`, `ciu.instance.generated.toml`) plus the rendered config. It does
  NOT create the Docker network and does NOT attach this devcontainer; it
  reports `would create docker network …` / `would connect devcontainer …`.
- `ciu env print` — prints the already-written `ciu.env`; generates nothing.
- `ciu up --dry-run` — no Docker daemon mutation: no network create, no
  devcontainer attach, no hostdir creation (S6.3 plan-only), no `compose up`.
  It still VALIDATES and renders, and `pre_compose` hooks run for real unless
  they are skipped or opt in as `DRY_RUN_SAFE` (S9.6) — a hook is the one
  extension point a dry run cannot make pure. The dry run still REPORTS what
  the real run would create and attach.
- `ciu check` — validates in memory: no hostdir, secret, rendered file or hook
  run (S13.4a). `ciu diagnose` — read-only diagnosis (S10.5).

The real `ciu up` is the verb that creates the network and attaches the
devcontainer, naming the exact container.

### Common public options

| Command | Relevant options |
|---|---|
| `ciu env generate` · `ciu env print` | `--root-folder PATH` |
| `ciu render` | `--profile NAME`, `--root-folder PATH` |
| `ciu up` | `--profile NAME` \| `--dir PATH` \| `--layout NAME`; `--phases N,M`, `--dry-run`, `--yes`, `--ignore-errors`, `--no-preflight`; remote: `--host NAME`, `--thin`, `--bootstrap`, `--rollback` |
| `ciu clean` | `--profile NAME`, `--yes`, `--ignore-errors`, `--dry-run` (print the removal plan, change nothing), `--vanilla` (also reset `ciu.global.toml` / `ciu.env` / `ciu.global.instance.toml.j2` / `ciu.instance.generated.toml`) |
| `ciu secrets list\|reset\|host` | `--dir PATH`; `reset` also accepts `--name N`, `--yes`; `host HOST (--materialize \| --list \| --path NAME)` |
| `ciu check` | `--profile NAME`, `--phases N,M`, `--live` (also probe live state) |
| `ciu graph` | `--format mermaid\|dot` or `--json`, `--profile NAME`, `--phases N,M` |
| `ciu worktree <action>` | `create LOGICAL --prefix P --feature F [--json]`; `adopt LOGICAL PATH [--json]`; `ensure LOGICAL [--json]`; `rm LOGICAL --yes [--force] [--json]`; `list [--json]`; `inspect LOGICAL [--json]`; `branches [--base REF] [--yes] [--json]`; `up LOGICAL`; `exec LOGICAL [--target ALIAS] -- ARGV...` |
| `ciu provenance` | `--ignore-mismatch`, `--no-preflight`, `--json`, `--root-folder PATH` |
| `ciu schema capabilities` | `--json` |

For a single-stack dry run use `ciu up --dir <stack> --dry-run`. With that
public `up --dir` form, CIU forwards the remaining single-stack engine flags,
including `--render-toml`, `--reset`, `--print-context`, `--skip-hooks`, and
`--skip-secrets`. They are **not** accepted as a flat `ciu -d <stack> …`
command. Prefer `ciu env generate` over the older combined `--generate-env`
engine flag.

### Exit codes [S10.3]

| Code | Meaning |
|---|---|
| `0` | Success |
| `1` | Runtime failure (compose, health, hooks, Vault I/O) |
| `2` | Configuration / validation error (static checks: S3/S4/S11, argparse) |
| `3` | Environment / bootstrap error (missing env keys, DooD preflight, S1/S2) |

### Runtime diagnosis [S10.5]

`ciu diagnose` complements the health gate: health says whether the stack is
ready; diagnosis explains common reasons it is not. It reads Docker metadata,
health history, resource limits, and only a bounded log tail. It never reads
container environment variables, restarts a service, or applies a remedy.

```bash
ciu diagnose                         # all CIU-labelled containers
ciu diagnose --project myapp --logs 200
ciu diagnose --project myapp --json # automation/report attachment
```

Findings include definitive Docker OOM flags, probable SIGKILL/137 cases,
unhealthy commands and their latest output, restart loops, swap-disabled
container limits, Redis channel-ACL mistakes, disk exhaustion, and segfaults.
The command intentionally distinguishes evidence from inference; for example,
exit 137 is reported as a probable OOM only when Docker did not retain a
definitive `OOMKilled=true` flag.

`ciu status --preflight --strict` is the complementary static runtime check:
it shell-parses rendered `CMD`/`CMD-SHELL` healthchecks and verifies that each
external executable exists in its image. Quoted inline programs and shell
builtins such as `exit` are not probes. This catches a real `wget`-in-a-distroless
image error without false reports for `exit 1` or Python source text.
Direct healthcheck commands matching a distroless image's declared entrypoint
are recognized without requiring that image to contain a shell.

---

## Dual shipping [S8.5–S8.6]

CIU renders its compose to **`ciu.compose.yml`** (gitignored), never to
`docker-compose.yml`. That frees a maintainer to commit a hand-written
`docker-compose.yml` in the same stack directory for admins who prefer plain
`docker compose up` — CIU never overwrites it, and `--reset` never deletes it.

Two ways to run the shipped file:

```bash
docker compose up -d              # plain — no CIU involvement at all
ciu up --dir <stack> --shipped    # through CIU: adds the wiring below
```

`ciu up --dir <stack> --shipped` is a passthrough that **skips** the stack config requirement and
all secret / overlay / configfile steps, but still:

  - loads the workspace environment — machine facts from
  `[ciu.instance.machine]`, the six identity facts seeded from
  `[ciu.instance.generated]` (S3.1c clause 2a), with `ciu.env` retained only as
  the shell-export surface — so
  the compose file's `${VAR}` interpolation resolves the same UID/GID, network
  name and physical paths as the native path,
- ensures and (in a devcontainer) attaches the workspace network [S2.8],
- runs the DooD reachability preflight [S1.5],
- then `docker compose -f docker-compose.yml up -d` (override the filename with
  `-f`). `--dry-run` stops before the compose up.

For profile-based `ciu up`, set `shipped = true` on a service in
`[deploy.phases.*].services` to route that stack through its
`docker-compose.yml`; it still participates in phase ordering and the health
gate (see [CIU-DEPLOY.md](CIU-DEPLOY.md)).

When to prefer the shipped path: trivial stacks, or environments that need a
literal `docker-compose.yml` for other tooling. Otherwise the CIU path
(`ciu.compose.yml` + overlay) gives you secrets, configfiles, and host-aware
paths — see the value proposition in the [project README](../README.md).

---

## Dev loop (`ciu dev`) [S5a]

`ciu bake` builds the **production** image. A stack that also needs an iterative
dev loop — a hot-reload server, and/or a pre-build chain coupled to a *live*
service — declares it as `[<root>.dev]` and runs it with `ciu dev <stack>`. CIU
stays build-tool-agnostic: the profile describes any dev server (Vite, Next,
`uvicorn --reload`), no framework specifics live in CIU [CIU-5].

```toml
# applications/webapp-ui/ciu.defaults.toml.j2
[webapp_ui.dev]
image      = "node:22-alpine"
# contract-coupled pre-build: pull the LIVE backend's OpenAPI, then codegen types
prebuild   = ["npm run fetch:openapi", "npm run gen:api"]
command    = "npm run dev"                 # the long-running dev server (HMR)
port       = 5173                          # publish the HMR port
mount      = ["./:/app", "/app/node_modules"]   # source bind + anon node_modules
depends_on = ["webapp-server"]             # wait_healthy before prebuild (CIU-4)
# image OR build = { context = ".", dockerfile = "Dockerfile", target = "dev" }
```

```bash
ciu dev applications/webapp-ui            # render → wait deps → prebuild → dev server
ciu dev applications/webapp-ui --no-prebuild   # re-run the server only
```

What `ciu dev` does [S5a.2]: renders the stack config, validates the profile
(`[S5a]` shape errors exit 2), waits for each `depends_on` service to be healthy
(exit 1 on timeout — start it with `ciu up` first), resolves the image (`image`
or builds `build`), then runs prebuild steps **and** `command` in one ephemeral
`--rm` container — `sh -c '<prebuild…> && exec <command>'`. The single container
means prebuild output lands in the same mounted source tree the server serves,
and a failed prebuild aborts before the server starts. `network` defaults to the
stack's `deploy.network_name`, so prebuild steps reach the live `depends_on`
service. `ciu dev` is the local loop only — it is not part of the
`up`/`down`/`clean` lifecycle and writes no rendered/overlay artifacts.

> Edge cases: `port` accepts an int, `"host:container"`, or a list; `image` and
> `build` are mutually sufficient (give one); without `depends_on` the loop
> starts immediately; a missing `command` or both-`image`-and-`build`-absent is a
> hard `[S5a]` abort.

---

## 17-Step Pipeline [S8.3]

The table below is the execution order for a single-stack `ciu up --dir <stack>` run.
`--render-toml` stops after step 3; `--dry-run` stops before step 16.

| Step | What happens | Spec |
|---|---|---|
| 1 | Load the workspace environment (machine facts from `[ciu.instance.machine]`, identity seeded from `[ciu.instance.generated]`, and `ciu.env` used only as shell-export compatibility); abort on missing required keys | S2.1–S2.2, S3.1c |
| 2 | Render global chain: `ciu.global.defaults.toml.j2` → `ciu.global.toml.j2` → merged `ciu.global.toml` | S3.1–S3.3 |
| 3 | Render stack: `ciu.defaults.toml.j2` → `ciu.toml.j2` → `ciu.toml` (preserving `[state]`) | S3.1–S3.4 |
| 4 | Deep-merge global + stack config | S3.3 |
| 5 | Static validation (single root key, directive placement, name uniqueness, phase keys…) | S11 |
| 6 | Optional reset (`--reset`) | S6.4 |
| 7 | Auto-generate `auto_generated.*` (build_version, build_time, uid, gid, docker_gid) | S3.9 |
| 8 | Pre-create hostdirs with ownership; run seed copy if first creation | S6.1–S6.6 |
| 9 | **`pre_secrets` hooks** — provider bootstrap (unseal Vault, fetch dynamic creds) | S9.1, S8.3 |
| 10 | Resolve + materialize secrets to store files | S4.8–S4.16 |
| 11 | **`pre_compose` hooks** — runs after materialization; may read store files | S9.1, S9.3 |
| 12 | Render configfile templates (secret() available) | S5.1–S5.4 |
| 13 | Render `ciu.compose.yml` (secrets replaced by guard objects) | S4.21, S8.1 |
| 14 | Leak scan: abort if a secret value appears in rendered compose | S4.22 |
| 15 | Generate overlay `.ciu/ciu.compose.overlay.yml` (secrets + configfile mounts) | S4.17, S5.5 |
| 16 | `docker compose -f ciu.compose.yml -f .ciu/ciu.compose.overlay.yml up -d` | S8.1 |
| 17 | **`post_compose` hooks** | S9.1 |

---

## Stack Authoring Guide

### Root key rules [S3.5–S3.7]

Every stack config MUST have **exactly one** non-reserved top-level key. The
reserved names are: `state`, `ciu`, `deploy`, `topology`, `registry`, `vault`,
`consul`, `service`, `env`, `auto_generated`, `secrets`. Use `snake_case`.

```toml
# Good — root key is redis_core
[redis_core]
stack_name = "redis-core"

# Bad — [vault] collides with the global [vault.paths] table
# [vault]   ← rename to vault_core (see test-repo/infra/vault/ciu.defaults.toml.j2)
```

Subsections under the root key [S3.6]:

```
[<root>]                     — stack-level scalars
[<root>.env]                 — stack-scoped env (key/value, not secrets)
[<root>.hooks]               — hook lists (pre_secrets / pre_compose / post_compose)
[<root>.secrets]             — stack-wide secrets
[<root>.<service>]           — per-service scalars
[<root>.<service>.hostdir]   — bind-mount paths
[<root>.<service>.secrets]   — per-service secrets
[<root>.<service>.configfile.<name>]  — configfile mount
```

> `[env]` at the top level is invalid; always `[<root>.env]`. [S3.6]

---

### Hostdir patterns [S6.1–S6.7]

**Simple auto-generated path** — empty string auto-generates
`<stack>/vol-<service>-<purpose>`, owned `CONTAINER_UID:DOCKER_GID` mode `0775`:

```toml
# test-repo/infra/redis-core/ciu.defaults.toml.j2
[redis_core.redis.hostdir]
data = ""
```

**Fixed-UID image** (e.g. postgres uid 70) — grant the service UID exclusive
ownership while the operator keeps access via the docker group [S6.7a]:

```toml
# test-repo/infra/db-core/ciu.defaults.toml.j2
[db_core.postgres.hostdir]
data = { path = "", uid = 70, mode = "0770" }
```

CIU provisions the ownership directly or via a helper container when the CIU
process lacks privilege [S6.5]. No init containers needed.

**Named volume** (no host visibility required) — author a `volumes:` entry in
the compose template and omit the `hostdir` declaration entirely [S6.7b]. CIU
does not manage named-volume contents; `--reset` cleans them via `down -v`.

**Seed** — copy initial content (config trees, bootstrap data) into a newly
created hostdir [S6.6]:

```toml
[myapp.app.hostdir]
data = { path = "", seed = "seed-data" }   # seed-data/ relative to stack dir
```

The seed is applied **once** on first creation; pre-existing dirs are never
re-seeded.

After merge, every hostdir value exposed to templates is an **absolute physical
path** [S6.2] — emit it directly as the bind source:

```yaml
volumes:
  - {{ redis_core.redis.hostdir.data }}:/data   # absolute physical path [S6.2]
```

---

### Configfile mounts (`configfile` + `secret()`) [S5]

For own applications, mount a rendered config file instead of injecting
individual env vars:

**Stack config** (`test-repo/applications/app-config/ciu.defaults.toml.j2`):

```toml
[app_config.app.configfile.main]
template = "config.toml.j2"
target = "/etc/app/config.toml"
```

**Config template** (`test-repo/applications/app-config/config.toml.j2`):

```toml
[auth]
api_key = "{{ secret('api_key') }}"    # [S5.4] — only place secret values may appear
license  = "{{ secret('license') }}"

[build]
version = "{{ auto_generated.build_version }}"   # [S3.9]
```

For a single service, the compose service key usually equals the `<service>`
component of the configfile section path — here `app` from
`[app_config.app.configfile.main]` [S5.3]. For replicated services, one base
section such as `[app_config.worker.configfile.main]` fans out to rendered
compose keys `worker-1`, `worker-2`, and so on. The mount appears in the
overlay, not in `ciu.compose.yml`:

```yaml
# ciu.compose.yml.j2
environment:
  - APP_CONFIG={{ app_config.app.configfile.main.target }}   # [S5.5] — pointer only
```

Compose env carries only bootstrap pointers [S5.5]: the config-file path, early
log level, TZ. Everything else lives in the mounted file.

---

### Secret directives [S4.2]

Directives are recognized **only** inside tables named `secrets` under the root
key [S4.1]. The seven directives:

| Directive | Behavior | Persistence |
|---|---|---|
| `ASK_VAULT:<path>[#field]` | Read from Vault KV2; fail if absent | Vault |
| `GEN_TO_VAULT:<path>` | Create-if-missing in Vault, then read | Vault |
| `GEN_LOCAL:<name>` | Create-if-missing in project store | `<repo-root>/.ciu/secrets/<name>` |
| `ASK_EXTERNAL:<key>` | Env `<key>` / `CIU_SECRET_<NAME>` / interactive prompt, then cached | Stack store |
| `ASK_FILE:<path>` | Pre-provisioned file; referenced in place (no copy) | External file |
| `GEN_EPHEMERAL` | New value every run | None |
| `ASK_HOST:<entry>` | Per-user host file (`~/.ciu/secrets/<entry>`), prompted once; the value is never read from env (S4.14a) | Copied into the stack store each run |

Every non-`ASK_FILE` directive may be written as a plain string or as an
inline table with optional fields [S4.4]:

```toml
[app_config.secrets]
api_key    = "GEN_LOCAL:demo/app_api_key"
license    = "ASK_EXTERNAL:CIUDEMO_LICENSE"
run_nonce  = "GEN_EPHEMERAL"
ca_bundle  = "ASK_FILE:files/demo-ca.pem"

# Inline-table form with options:
db_pass = { directive = "ASK_VAULT:demo/db_password", mode = "0444", uid = 999 }

# expose_env: exports the value to the COMPOSE PROCESS env for the stack's
# own ${...} interpolation [S4.19]; CIU never injects it into a container.
# An image with no *_FILE support needs the wrapper pattern instead [S4.18].
legacy_pass = { directive = "ASK_VAULT:demo/legacy", expose_env = "LEGACY_PASS" }

# produced_by: ASK_VAULT only — names the profile whose deployment
# provisions the Vault path, so a partial selection refuses upfront [S13.6]
bootstrap_token = { directive = "ASK_VAULT:authentik/bootstrap_token", produced_by = "identity" }
```

The only consumer an `expose_env` secret has is the stack's own compose
template, which interpolates the name [S4.19]:

```yaml
# ciu.compose.yml.j2 — this interpolation is what puts the value into a
# container; CIU itself injects no container environment variable.
services:
  legacy_app:
    environment:
      - LEGACY_PASS=${LEGACY_PASS}
```

`expose_env` is per-secret, opt-in, and discouraged — CIU logs a notice for
each exposed secret. The value is exported into the environment CIU runs
`docker compose` with; nothing else reads it, and neither the secret's table
nor the service that declares it selects a target — the template does. An
image with no `*_FILE` support is served by the wrapper pattern [S4.18],
which reads `/run/secrets/<name>` inside the container; `expose_env` is not a
substitute for it. It is invalid on `ASK_FILE`. `produced_by` is valid on
`ASK_VAULT` only; `consumed_by = "hook"` marks a hook-read secret (S4.20).

Secret names follow `[a-z][a-z0-9_]*` and must be unique across all `secrets`
tables of one stack [S4.6].

---

### Secret consumption ladder [S4.17–S4.19]

For each secret, pick the consumption pattern in order of preference:

1. **`*_FILE` convention** — image supports `POSTGRES_PASSWORD_FILE`:
   ```yaml
   secrets: [postgres_password]
   environment:
     - POSTGRES_PASSWORD_FILE=/run/secrets/postgres_password
   ```
   Reference: `test-repo/infra/db-core/ciu.compose.yml.j2`

2. **Wrapper pattern** — image has no `*_FILE` support [S4.18]:
   ```yaml
   secrets: [redis_password]
   entrypoint: ["sh", "-c"]
   command:
     - exec redis-server --requirepass "$(cat /run/secrets/redis_password)"
   ```
   Reference: `test-repo/infra/redis-core/ciu.compose.yml.j2`

3. **`secret()` in a configfile template** — composite value (DSN, URL) [S5.4]:
   ```toml
   dsn = "postgresql://user:{{ secret('db_pass') }}@host:5432/db"
   ```
   Reference: `test-repo/applications/app-config/config.toml.j2`

4. **`expose_env`** — last resort; keeps `${ENV_NAME}` interpolation [S4.19].
   Discouraged; logged.

The overlay (`.ciu/ciu.compose.overlay.yml`) always declares the secret-file
sources; the compose template declares only consumption (`secrets: [name]`).

---

### Hook authoring [S9]

Three hook points exist under `[<root>.hooks]` [S9.1]:

| Point | Runs at step | Typical use |
|---|---|---|
| `pre_secrets` | 9 — before secret resolution | Unseal Vault, fetch dynamic provider credentials |
| `pre_compose` | 11 — after materialization | Read store files; set `apply_to_config` values visible to configfile templates |
| `post_compose` | 17 — after containers start | Record initialized state (e.g. vault bootstrap token) |

**Required interface**: every hook module exposes `run(config, ctx) -> dict`.
A `Hook` class with a `run` method is also accepted. v1 function names
(`pre_compose_hook`, `PostComposeHook`) are withdrawn [S9.1].

**Context object** (`ctx`). Every member a hook can rely on [S9.3, CIU-44]:

| Member | Type | What it is |
|---|---|---|
| `ctx.stack_dir` | `Path` | Absolute path of the stack directory the hook belongs to |
| `ctx.repo_root` | `Path` | Absolute path of this root |
| `ctx.instance_id` | `str \| None` | This workspace's generated `instance_id`, read by exact path from its own `[ciu.instance.generated]` facts (CIU-75, CIU-80) |
| `ctx.network` | `str \| None` | This workspace's generated Docker network name |
| `ctx.selected_profiles` | `tuple[str, ...] \| None` | The named profiles this invocation resolved (`() ` = the default all-phases profile); `None` outside a deployment render |
| `ctx.deployed_stacks` | `tuple[str, ...] \| None` | Every stack THIS invocation deploys, declaration order, deduped; `None` outside a deployment render |
| `ctx.identity_unreadable` | `bool` | CIU-80 — identity could not be read (never guess from it) |
| `ctx.secret_file(name)` | `-> Path` | The store-file path for a resolved secret [S9.3] |
| `ctx.wait_healthy(service, *, timeout_s=120.0)` | `-> bool` | Readiness probe (see below) |
| `ctx.wait_tcp(host, port, *, timeout_s=30.0)` | `-> bool` | Readiness probe (see below) |

`pre_secrets` hooks run before secret values exist; they must not call
`ctx.secret_file`.

The context also carries two **readiness helpers** [S9.3, CIU-4]. `post_compose`
hooks run immediately after `docker compose up -d` (step 17) with no implicit
health gate, so a hook that talks to a service must wait for it itself:

| Helper | Signature | Use |
|---|---|---|
| `ctx.wait_healthy` | `wait_healthy(service, *, timeout_s=120.0) -> bool` | Poll the service's container Docker health until `healthy` (`no-healthcheck` counts as ready). |
| `ctx.wait_tcp` | `wait_tcp(host, port, *, timeout_s=30.0) -> bool` | Dependency-free port probe for images with no healthcheck. |

```python
# A redis ACL hook waits for the port instead of racing startup:
def run(config: dict, ctx) -> dict:
    if not ctx.wait_healthy("redis-core"):        # or ctx.wait_tcp("redis-core", 6379)
        raise RuntimeError("redis-core did not become healthy in time")
    # ... now safe to connect and apply ACLs ...
    return {}
```

Both return `False` on timeout (the hook decides whether that is fatal); neither
is available to `pre_*` hooks (containers do not exist yet).

**`validate_config(config, ctx)` — the optional check-time entry point** [S9.5].
A hook may define it beside `run`; `ciu check` and `ciu up`'s automatic
preflight call it, and `run` is never invoked by either. The contract, stated
once here:

- return a **list of findings**: a plain `str` (or a finding dict without a
  `severity`) is an **`ERROR`** — it blocks `ciu check` (exit 2) and refuses
  `ciu up`; `WARN` is reported as a stage note and changes no exit code and
  blocks nothing;
- it receives the **same merged, guarded config and the same `HookContext`**
  that `run()` will receive, so it validates exactly what `run()` consumes;
- `ctx.secret_file(name)` raises **`KeyError` for every name** — check time
  materializes nothing; validate that a secret is *declared*, not read it;
- `ctx.wait_healthy` and `ctx.wait_tcp` are **`None`**;
- `ctx.stack_dir`, `ctx.repo_root`, `ctx.instance_id`, `ctx.network`,
  `ctx.identity_unreadable`, `ctx.selected_profiles` and `ctx.deployed_stacks`
  are populated exactly as during a real run;
- an exception raised by `validate_config` is reported **against that hook**
  and CIU keeps checking every other hook and stack;
- the hook file is imported **exactly once per `ciu check`**, however many hook
  points or stacks list it;
- a hook without one is skipped with a note, never an error.

The worked example (findings, `--json` notes, and the `hooks-preflight` stage)
is CONSUMERS.md §14, "Teach a hook to validate its own config".

**`--dry-run` skips `post_compose` hooks unless the hook opts in** [S9.1/S9.2].
`run_hooks` skips EVERY `post_compose` hook under `--dry-run` unless the hook's
source contains the literal

```python
DRY_RUN_SAFE = True       # module-level: "my run() is safe with no containers"
```

and it does not even import the module when the literal is absent. The skip is
reported, so an author can tell "skipped by design" from "broken":

```console
[INFO] [S9.2] --dry-run skipped post_compose hook <path>; declare DRY_RUN_SAFE = True to opt in
```

It applies to `post_compose` only: `pre_secrets` and `pre_compose` hooks run
unchanged under `--dry-run` (they have no container to touch). Declaring the
literal on a hook that DOES talk to a running container makes the dry run
report a failure that a real run would not have — declare it only when the
hook's `run()` genuinely needs no started service.

**Structured return** [S9.4]:

```python
# a production Vault bootstrap hook (SPEC §B.2a)
def run(config: dict, ctx) -> dict:
    result = vault_operator_init()     # the hook's own Vault HTTP call
    return {
        "initialized": {
            "value": True,
            "apply_to_config": True,   # visible to later hooks/templates
            "persist": "state",        # a BOOLEAN fact → [state] in ciu.toml
        },
        "root_token": {
            "value": result["root_token"],
            "persist": "secret",       # → <stack>/.ciu/secrets/root_token, 0440
        },                             #    and S4.16 token source #3
    }
```

There are exactly **two** persistence destinations, and the split matters:

- `persist: "state"` writes under `[state]` in `ciu.toml` — an ordinarily
  rendered, ordinarily readable plaintext table, so it is for **non-secret
  facts only**. A secret-shaped key there is refused by `ciu check`'s
  `state-secrets` stage [S3.4a].
- `persist: "secret"` [S9.4a] writes into the stack's secret store with the
  same machinery a directive uses (0440 file, 0700 store dir, atomic write,
  under the stack's lock). It is for a credential a hook **mints** — one no
  directive could have expressed in advance. `apply_to_config` alongside it is
  a contract violation; read the value back with `ctx.secret_file(name)`.

`apply_to_config` merges the value into the in-memory config so later hooks,
configfile templates, and the compose template see it.

> CIU's own `test-repo/infra/vault/post_compose_vault.py` is deliberately NOT
> this shape: it runs Vault in DEV mode with a `GEN_LOCAL`-declared root token
> that is already materialized by the ordinary S4 machinery, so it persists
> only `initialized` and its token reaches later stacks through
> `[vault].token_file` (S4.16 source #2).

Hooks MUST NOT mutate `os.environ`; the v1 plain `{KEY: value}` env-update form
is withdrawn [S9.4]. A listed hook file that does not exist aborts the run [S9.2].

**Ordering, idempotency and failure isolation.** For one hook point:

- all listed hook paths are resolved and validated **before any hook runs**
  [S9.2], so a missing file aborts the point with nothing half-executed;
- hooks then run **sequentially, in declaration order** — never concurrently,
  never re-ordered;
- an exception from one hook's body **stops the run** at that hook (reported as
  `[hook] <path>: <cause>`, engine exit 1); the remaining hooks of that point
  do not run. It does not silently continue;
- hooks re-run on **every** `ciu up`. No hook is remembered as "already run":
  your `run()` must be idempotent (create-if-absent, upsert, or check-then-act),
  because a second `ciu up` calls it a second time.

**Hooks may use `docker run` / `docker exec` where ciu has no verb.** Hooks
exist for the system-specific middle ground — initializing a database, creating
a topic, seeding an index — and CIU deliberately does not grow a verb for each
of them. Where the image's own CLI (or a one-shot `docker run --rm` of it) is
the correct way to do that work, a hook may shell out to it:
CIU does not sandbox hook processes, and that is a stated contract, not an
oversight [S9.4]. It is also the reason the `post_compose` hooks are gated by
`DRY_RUN_SAFE`: a hook that starts a container must say so.

**State persistence** [S3.4]:

```python
# test-repo/applications/app-config/pre_compose_app.py
def run(config: dict, ctx) -> dict:
    return {
        "app_config.runtime_note": {
            "value": "set-by-hook",
            "apply_to_config": True,   # visible in config.toml.j2 at step 12
        }
    }
```

**Where the rest of the hook contract lives.** This section is self-contained
for authoring a hook; these three places carry the neighbouring contracts and
are not duplicates of it:

| Need | Document |
|---|---|
| Check-time contract (`validate_config`, findings, `--json` stage) | [CONSUMERS.md](CONSUMERS.md) §14 |
| Hook templates to adopt instead of hand-writing one (`ciu init --hooks`, S19.1) | [CONSUMERS.md](CONSUMERS.md) §15 |
| `expose_env` vs a container env var — the interpolation rule a hook-written `env_file` often substitutes for | [CIU.md](CIU.md) §Secrets, `expose_env` |

---

## Workspace Environment (`ciu.env`) [S2]

The generated-facts document is the machine identity layer — autodetected facts
about this machine, not project configuration [S2.7]. `ciu.env` is the
shell-export compatibility surface. **Since 7.7.0 it is not where CIU reads the
six INSTANCE identity facts** (`REPO_NAME`, `INSTANCE_ID`,
`DOCKER_NETWORK_INTERNAL`, `PHYSICAL_REPO_ROOT`, `REPO_ROOT`, `PUBLIC_FQDN`):
those come from `[ciu.instance.generated]` and are seeded into every verb's
environment from there, overriding whatever the shell exported [S3.1c].
Generate it once:

```bash
ciu env generate
source ciu.env                 # or, without hand-writing the source call:
eval "$(ciu env print)"
```

`ciu env print` is read-only: it prints the ALREADY-WRITTEN `ciu.env` as
`export KEY='value'` lines and generates nothing. It is deliberately not
called `apply` or `source` — a subprocess cannot mutate its parent shell's
environment, so `eval` around it is where that actually happens. If `ciu.env`
does not exist it refuses and names `ciu env generate`.

`ciu env generate` also writes the identity tuple into this checkout's
`ciu.instance.generated.toml` under `[ciu.instance.generated]` (S3.1b /
CIU-60), so **templates** read these facts from the merged config chain —
`{{ ciu.instance.generated.physical_repo_root }}` — rather than from ambient
environment. The file is CIU's alone and is rewritten in full every time; your
own per-checkout overrides go in `ciu.global.instance.toml.j2`. Managed
create/adopt may write its initial selection before the worktree is ready;
afterward CIU does not rewrite it. See [CONFIG.md](CONFIG.md) for both files
and the ownership rules;
`ciu clean --vanilla` is the only command that removes them.

Always-required keys [S2.2]:

| Key | Detected from |
|---|---|
| `REPO_ROOT` | explicit `--root-folder` → nearest `ciu.global.defaults.toml.j2` above the invocation directory; ambient `REPO_ROOT` is never a selector |
| `PHYSICAL_REPO_ROOT` | pre-set env (only if consistent with mountinfo, or mountinfo absent) → per-repo longest-prefix match of `REPO_ROOT` in `/proc/self/mountinfo` → `devcontainer.local_folder` label via `docker ps`, accepted ONLY when that label is a real ancestor of `REPO_ROOT` (CIU-257: other labels describe the daemon's container origin, are rejected once with a report naming `PHYSICAL_REPO_ROOT` as the explicit override) → native: `= REPO_ROOT` |
| `DOCKER_NETWORK_INTERNAL` | `<repo-name>-<instance-id>-network` |
| `CONTAINER_UID` / `CONTAINER_GID` | current user UID / `DOCKER_GID` |
| `DOCKER_GID` | `stat` of the effective Docker endpoint (CIU-160): `DOCKER_HOST` when it is a `unix://` URI, else `/var/run/docker.sock`, else `/var/run/docker-host.sock`. Never an exported input, never a `docker` group name |

`PUBLIC_FQDN` and `PUBLIC_TLS_*` are required **only** when
`ciu.require_fqdn` / `ciu.require_certs` is true (both default false) [S2.3].

**Pre-set `PHYSICAL_REPO_ROOT` consistency check (2026-07-16):** a pre-set
`PHYSICAL_REPO_ROOT` is a legitimate manual override, but a devcontainer's
login shell may also `source` one repo's `ciu.env` (e.g. via a
`REPO_ROOT`-triggered `.bashrc` hook for the primary workspace) and leave a
stale `PHYSICAL_REPO_ROOT` in the environment when later operating on an
unrelated, nested repo. To guard against this, the pre-set value wins only
when it agrees with this process's own mountinfo-derived physical root for
`REPO_ROOT`, or when mountinfo yields no match at all (nothing to check
against). When mountinfo yields a *different* value, CIU trusts mountinfo
instead and prints a warning to stderr naming the ignored pre-set value.

**Pre-set `REPO_ROOT` disagreement REFUSES, unlike the other keys above
(2026-08-25, CIU-53):** the same stale-sourced-`ciu.env` scenario applies to
`REPO_ROOT` itself, used by `ciu dev`/`ciu worktree *`. When walking up from
cwd finds a `ciu.global.defaults.toml.j2` and a pre-set `REPO_ROOT`
disagrees with it, CIU does not warn and proceed with the derived value the
way it does for `PHYSICAL_REPO_ROOT` above — it REFUSES with a `[S1.1]`
error naming both paths. `REPO_ROOT` decides which repo destructive verbs
(`worktree rm`, `branches -y`, `clean`) operate on, so a masked default here
is worse than a hard stop; see `docs/DESIGN-GUIDE.md`.

Add to `.gitignore`:

```
**/.ciu/
ciu.env
ciu.global.toml
ciu.global.toml.j2
**/ciu.toml
**/ciu.toml.j2
**/ciu.compose.yml
```

See `.gitignored.ciu` at the repo root for the ready-to-copy list [S1.8].
