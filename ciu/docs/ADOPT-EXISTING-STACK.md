# Adopt an existing compose stack (CIU-244)

You already have a working `docker-compose.yml`. This page converts it into a
CIU stack — the two committed SOURCE files, one hook, and the four commands
that prove it — and states the three facts that are otherwise only discoverable
from CIU's source: **which files are source and which are generated**,
**who owns container placement**, and **how a plain loopback port is declared**.

Read this page alone; you should not need `SPEC.md` to finish the conversion.

---

## 1. The three-file mental model

| File (in the stack dir) | Class | Committed? | Written by |
|---|---|---|---|
| `ciu.defaults.toml.j2` | **SOURCE** — required | yes | you |
| `ciu.compose.yml.j2` | **SOURCE** | yes | you |
| `ciu.toml.j2` | **SOURCE** — optional sparse override | yes | you (never auto-created, S3.1a) |
| `hooks/*.py` | **SOURCE** | yes | you |
| `ciu.toml` | GENERATED | **no** (gitignored) | CIU, from `ciu.defaults.toml.j2` + `ciu.toml.j2` |
| `ciu.compose.yml` | GENERATED | **no** | CIU, from `ciu.compose.yml.j2` + overlay |
| `.ciu/` | machine artifacts (secrets, overlays, locks) | **no** | CIU |
| `../../ciu.global.toml` | GENERATED global chain | **no** | CIU, from `ciu.global.defaults.toml.j2` |
| `../../ciu.env`, `../../ciu.instance.generated.toml` | GENERATED identity/facts | **no** | `ciu env generate` |

Two consequences that resolve most adoption confusion:

- **Never edit a generated file.** `ciu.toml` and `ciu.compose.yml` are
  rewritten on every render; an edit there is lost, and a stack directory that
  keeps ONLY them is a *rendered-only* stack — `ciu check` now refuses it and
  names the missing source (`[CIU-244]`).
- **`docker-compose.yml` is not yours to keep in sync.** If you start from a
  hand-written one, its content moves into `ciu.compose.yml.j2`; CIU never
  writes `docker-compose.yml` (the `--shipped` path runs one that a maintainer
  chose to ship, and it has no CIU config at all).

The root owns three more committed files, only one of which is required:
`ciu.global.defaults.toml.j2` (required), `ciu.global.toml.j2` (optional sparse
override), and the gitignored `ciu.global.instance.toml.j2`.

---

## 2. The example: web + database + a one-shot init

Three services, converted from a compose file that had `web`, `db` and a
`init` service that ran `psql` once. In CIU the first two become a stack each;
the one-shot becomes a **`post_compose` hook**, because a `docker compose up`
service that creates a schema and exits is a step, not a service.

### 2a. Root config — `ciu.global.defaults.toml.j2`

```toml
[ciu]
standalone_root = true       # this directory is a root of its own (S1.2)
require_certs = false        # no TLS served from this root
require_fqdn = false
auto_connect_network = false # do not attach the devcontainer to the network
# offline = true             # CIU-248 — see §6: a render-only/CI root declares this

[deploy]
project_name = "shop"
environment_tag = "$INSTANCE_ID"
network_name = "$DOCKER_NETWORK_INTERNAL"
log_level = "INFO"

[deploy.env.shared]
# Machine facts a template may interpolate; all four come from ciu.env.
CONTAINER_UID = "$CONTAINER_UID"
CONTAINER_GID = "$CONTAINER_GID"
DOCKER_GID = "$DOCKER_GID"

[deploy.phases.phase_1]
name = "Data"
services = [ { path = "infra/db", name = "db", enabled = true } ]

[deploy.phases.phase_2]
name = "App"
services = [ { path = "applications/web", name = "web", enabled = true } ]
```

### 2b. Database stack — `infra/db/ciu.defaults.toml.j2`

```toml
[db]
stack_name = "db"

[db.postgres]
name = "postgres"
internal_port = 5432
image_name = "postgres"
image_tag = "16-alpine"

# S6.7a: the image runs as its own internal uid and wants exclusive ownership
# of the data dir, so the hostdir is created for that uid.
[db.postgres.hostdir]
data = { path = "", uid = 70, mode = "0770" }

[db.secrets]
# A credential is declared here (S4.1) and referenced as a compose `secrets:`
# entry — never written into the compose template. See CIU.md §"Secret directives".
postgres_password = "GEN_LOCAL"
```

### 2c. Database compose — `infra/db/ciu.compose.yml.j2`

```yaml
services:
  {{ db.postgres.name }}:
    image: {{ db.postgres.image_name }}:{{ db.postgres.image_tag }}
    container_name: {{ deploy.project_name }}-{{ deploy.environment_tag }}-{{ db.postgres.name }}

    secrets:
      - postgres_password
    environment:
      - POSTGRES_PASSWORD_FILE=/run/secrets/postgres_password
      - PGDATA=/var/lib/postgresql/data/pgdata

    healthcheck:                       # S7.7 — `--healthcheck` reads this
      test: ["CMD", "pg_isready", "-U", "postgres"]
      interval: {{ deploy.health.interval }}
      timeout: {{ deploy.health.timeout }}
      retries: {{ deploy.health.retries }}
      start_period: {{ deploy.health.start_period }}

    volumes:
      - {{ db.postgres.hostdir.data }}:/var/lib/postgresql/data
    networks:
      - workspace

networks:
  workspace:
    external: true                     # the shared workspace network (S2.6)
    name: {{ deploy.network_name }}
```

### 2d. Web stack — `applications/web/ciu.defaults.toml.j2`

```toml
[web]
stack_name = "web"
requires = ["stack:infra/db:healthy"]   # S4.2: start db first, wait for it

[web.app]
name = "web"
internal_port = 8080
image_name = "shop-web"
image_tag = "local"
```

### 2e. Web compose — `applications/web/ciu.compose.yml.j2`

```yaml
services:
  {{ web.app.name }}:
    image: {{ web.app.image_name }}:{{ web.app.image_tag }}
    container_name: {{ deploy.project_name }}-{{ deploy.environment_tag }}-{{ web.app.name }}

    # A loopback dev/test stack publishes a port — the same `ports:` shape a
    # plain compose file uses. Every CIU demo is ingress/Traefik, which publishes
    # nothing; that is a deployment choice, not a CIU requirement.
    ports:
      - "8080:8080"

    environment:
      # The other stack's SERVICE name: both stacks join the shared workspace
      # network, so its compose service name resolves as a hostname. A stack
      # template cannot read another stack's config table (`db.postgres` is not
      # in this stack's render context).
      - DATABASE_HOST=postgres
    networks:
      - workspace

networks:
  workspace:
    external: true
    name: {{ deploy.network_name }}
```

### 2f. The one-shot init — `applications/web/hooks/post_compose_init.py`

Declared in the stack's source, not in compose:

```toml
[web.hooks]
post_compose = ["./hooks/post_compose_init.py"]
```

```python
"""Create the schema once, after the app stacks are up. Not DRY_RUN_SAFE."""
import os
import subprocess

SCHEMA = "CREATE TABLE IF NOT EXISTS orders (...);"


def run(config: dict, ctx) -> dict:
    # post_compose runs right after `compose up -d`; nothing waited for us.
    if not ctx.wait_tcp("postgres", 5432, timeout_s=60.0):
        raise RuntimeError("postgres did not accept connections in time")
    env = dict(os.environ)
    env["PGPASSWORD"] = ctx.secret_file("postgres_password").read_text().strip()
    subprocess.run(
        [
            "docker", "run", "--rm", f"--network={ctx.network}",
            "-e", "PGPASSWORD", "postgres:16-alpine",
            "psql", "-h", "postgres", "-U", "postgres", "-c",
            SCHEMA,
        ],
        env=env, check=True,
    )
    return {}
```

Why a hook and not a service: the init "service" has no steady state, so CIU
has no verb for it; CIU does not sandbox hook processes, and a hook may use
`docker run` / `docker exec` for exactly this (CIU.md §"Hook authoring [S9]").
Because it starts a container it must **not** declare `DRY_RUN_SAFE = True`,
so `--dry-run` skips it and prints why.

---

## 3. The four commands, in order

```bash
ciu env generate                 # once per checkout; ciu.env is gitignored
ciu check --dir .                # static validation, side-effect-free (S13.4a)
ciu up  --dir . --dry-run        # renders and reports; creates nothing (CIU-227/248)
ciu up  --dir . --healthcheck    # the real start, with the S7.7 health gate
ciu down --dir .                 # stop; volumes and hostdirs are preserved
```

`--dir .` is the stack directory you are in. Because it is a stack directory of
this root, `ciu up` there selects the ROOT profile's stacks, not that one — so
pass `--dir .` explicitly (CIU-231's remedy says the same thing).

### Read the `[GOVERNANCE]` line from the dry run

`ciu up --dir . --dry-run` ends its compose render with one line that states
the placement and caps the containers will actually get:

```console
[GOVERNANCE] enabled — cgroup_parent=dev-background.slice; mem_limit=2g
```

That line is the **single fact** that resolves placement questions. Where it
comes from:

- The values are the merged `[governance]` table: the root's
  `ciu.global.defaults.toml.j2`, a stack's overridable `[<root>.governance]`,
  and the host's `CGROUP_PARENT_DEV_BACKGROUND` for an empty
  `cgroup_parent` (SPEC S15; `docs/CONFIG.md` §governance).
- **Governance owns placement. Never declare `cgroup_parent`, `mem_limit`,
  `cpus` or another resource cap in a compose template.** CIU refuses a
  compose-authored `cgroup_parent` whose slice does not resolve (`[S15.G9-1]`),
  and a cap written into the template bypasses the admission checks that exist
  precisely because two stacks can contest one slice.
- Do not build your own in-container placement guard "to prove placement":
  a devcontainer cannot see the host's slices, so such a guard can only fail
  closed. The `[GOVERNANCE]` line is the proof.

---

## 4. The `deploy` guard: `{% if deploy is defined %}`

Every demo template wraps references to the global chain, copied from
`test-repo`:

```yaml
{% if deploy is defined %}
    container_name: {{ deploy.project_name }}-{{ deploy.environment_tag }}-{{ app.name }}
{% endif %}
```

Why: a compose template can be rendered in contexts that carry **no global
chain** — a unit render, a `render_stack` against a stack alone, a tool
inspecting one directory. `deploy` is the top-level table of the root's
rendered global config (`[deploy] project_name/environment_tag/network_name/
health/env`). When it is absent, a bare `{{ deploy.project_name }}` is a
`jinja2.UndefinedError`, which aborts the render with a traceback that names
neither the template nor the reason. The guard makes the same mistake
renderable-but-empty for those read-only contexts, while a real root always
has `[deploy]`.

---

## 5. Converting a `docker-compose.yml` in practice

| Compose thing | Becomes |
|---|---|
| `image:` / `build:` | a `[<stack>.<service>]` table in `ciu.defaults.toml.j2` (`image_name`, `image_tag`) |
| `ports:` | unchanged, but only if you actually serve on loopback (§2e) |
| `volumes:` with a host path | `[<stack>.<service>.hostdir]` — CIU creates, owns and seeds the directory (S6) |
| a secret in `environment:` | a `[<stack>.secrets]` directive plus `secrets:` in compose and a `*_FILE` env var in the image |
| a service that runs once | a `post_compose` hook (§2f) |
| `depends_on` | `requires = ["stack:<path>:healthy"]` in the dependent stack's source |
| compose `deploy:` key (Swarm `replicas`) | carry it as your compose runtime needs; CIU never interprets it. The `deploy` that §4 guards is CIU's own `[deploy]` table |
| several compose files (`-f a -f b`) | one template per STACK; profiles (`--profile`) select stacks, not file merges |

Ordering matters: `requires`/`provides` (S4.2) are linted as a graph by
`ciu check`, so a `depends_on` converted into a cycle is refused before
anything starts.

---

## 6. If your root only renders (the offline lane, CIU-248)

A CI lane that validates without a Docker daemon declares, in the root's own
committed config:

```toml
[ciu]
offline = true
```

Then `ciu env generate`, `ciu check` and `ciu render` run with **no socket, no
`docker` group and no `DOCKER_GID`**: no network is created, no TLS probe runs,
and the identity writes `DOCKER_GID` as the placeholder `offline`. The render
is byte-identical whether or not a socket is reachable, and a value copied out
of such a checkout cannot mount a socket under the wrong group. A verb that
starts containers refuses the placeholder and names the fix.

That means an offline root does not `ciu up`. A project that needs BOTH
lanes keeps the declaration and regenerates its identity on the host lane with
the explicit per-invocation flag:

```bash
ciu env generate --online     # derive a real Docker gid for this host lane
```

`--online` is a flag you type; it is never an ambient variable and never a
default. The host lane also still refuses a socketless environment, which is
the converse this feature deliberately keeps (SPEC S2.8a's principle: suppress
the side effect, never the check).

---

## 7. Refusals you will meet, and what they mean

| Message | Cause |
|---|---|
| `[S3.1c] …/ciu.env is missing` | identity was never generated; run `ciu env generate` (add `offline = true` to the root if this lane has no Docker) |
| `[S3.1c] cannot derive the workspace identity from the git checkout` | a checkout with a `.git` but no commit; make one commit first |
| `[CIU-244] … is a RENDERED-ONLY stack directory` | the directory has `ciu.toml`/`ciu.compose.yml` but no `ciu.defaults.toml.j2`; add the source, delete the stale renders |
| `[S1.2] standalone_root is true but REPO_ROOT does not match` | a shell sourced another checkout's `ciu.env`; regenerate from this root |
| `[S15.2] no cgroup_parent is resolvable` | governance is enabled but neither the stack nor `CGROUP_PARENT_DEV_BACKGROUND` names a slice; set the host variable or `cgroup_parent` in `[<root>.governance]` |
| `DOCKER_GID not found` | no socket and no `docker` group: the host lane needs one; a render-only root declares `offline = true` (§6) |

---

## 8. Where the rest lives

- [CIU.md](CIU.md) — the reference for every directive, hook and secret rule.
- [CONFIG.md](CONFIG.md) — the `[<root>.<service>]` table shapes.
- [CONSUMERS.md](CONSUMERS.md) §14 — `ciu check`, its stages and its `--json` envelope.
- `SPEC.md` S3.1a/S3.1c/S4/S6/S7.7/S9/S13.4a/S15 — the normative statements behind
  each rule above.
