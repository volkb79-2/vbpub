# WordPress fixture CIU conversion report

## Verdict: PARTIAL

The fixture sources are converted to a CIU stack, but the live verification
could not reach rendering or Docker mutation. CIU 7.28.0 stops before loading
the stack because this checkout has no repository-level
`ciu.global.defaults.toml.j2`. The old false slice guard has been removed; the
failure is CIU root discovery, not Docker daemon or slice visibility. The
requested `ciu check --dir` syntax is also not accepted by the installed CIU
7.28.0 CLI.

The checkout has `ciu.env`, `ciu.instance.generated.toml`, and
`ciu.global.toml`, but `rg --files -g 'ciu.global.defaults.toml.j2'` found no
root defaults file. `ciu up --root-folder /workspaces/vbpub/nyxloom` also
refused this fixture because its path is outside that nested CIU root. No
other paths were changed to work around that repository configuration gap.

## Files

- Added `ciu.defaults.toml.j2`, `ciu.compose.yml.j2`, and
  `hooks/post_compose_seed.py`.
- Rewrote `fixture.py` to call CIU verbs and preserve `start`, `stop`,
  `base_url`, `export_path`, `manifest`, `wpfixture_session`, and `wpfixture`.
- Updated `README.md` for CIU usage and documented the missing root config.
- Rewrote this report.
- Deleted `compose.yaml` and `fixture.env`.
- Kept `run.sh`, `content/seed.php`, the theme payload, and `out/.gitignore`.
- No `ciu.toml.j2` is needed: there is no sparse per-machine override.
- No `pre_compose_secrets.py` is needed: CIU `GEN_LOCAL` secrets use
  `expose_env` for the database image inputs and `consumed_by = "hook"` for
  the administrator password; no derived `env_file` is required.

## CIU design changes from the old fixture

- CIU owns rendering, secrets, stack startup, status, and shutdown. The
  hand-written Compose file and `fixture.env` settings are gone.
- The host-slice verification guard is gone. The stack declares no cgroup
  parent; CIU's workspace governance overlay owns placement. The requested
  governance dry-run line and 2g memory limit remain unverified because CIU
  stopped before rendering.
- The old WP-CLI service/profile is gone. The post-compose hook runs the pinned
  WP-CLI image as a one-shot container, derives the WordPress container from
  config, and discovers its network with `docker inspect`.
- The hook copies the seed payload to the running WordPress volume, installs
  WordPress, seeds once using a WordPress option marker, sets permalinks, and
  produces a normalized WXR export. The admin password is prompted through
  stdin; database credentials use CIU-managed secrets.
- The database and WordPress are on an internal network; only
  The canonical origin `http://wordpress` is reachable only inside the runner. Port and base URL are static and checked by
  the hook's `validate_config`.
- `ciu down` preserves named volumes. The fixture no longer promises a fresh
  database per test. A genuinely fresh stack needs the sanctioned Mode-B CIU
  worktree path; this report did not run project-wide cleanup or remove Docker
  volumes.

## Verification transcript

Commands below were run from `/workspaces/vbpub` unless a fixture directory is
shown. Status is the actual process exit status.

### Required check

```text
$ ciu check --dir wordpress-salvage/tests/wpfixture --json
exit=2
[ERROR] ciu check: unrecognized arguments: --dir wordpress-salvage/tests/wpfixture

CIU 7.28.0 — Container Infrastructure Utility

usage: ciu check [--help] [--version] [--log-level {error,warn,info,debug} | --quiet | --debug] [--debug-raw]
                 [--traceback] [--color | --no-color] [--json] [--log-prefix-time-short] [--ksm | --no-ksm]
                 [--profile NAME] [--phases N,M] [--root-folder PATH] [--live]

Validate the whole config pipeline across the selection (no deploy, S13.4a): stack shape, secret grammar, the requires/provides graph, governance, hooks, the guarded compose render, the leak scan, vault-presence, state-secrets and migration stages. Entirely in memory: no hostdir, secret, rendered file or hook run().
```

### Required dry-run

```text
$ ciu up --dir wordpress-salvage/tests/wpfixture --dry-run
exit=3
[INFO] Checking runtime dependencies...
[INFO] Validating runtime dependencies...
[STEP 1/17] Loading workspace environment...
[ERROR] [no-ciu-root] no CIU root above /workspaces/vbpub/wordpress-salvage/tests/wpfixture; expected ciu.global.defaults.toml.j2. Use --root-folder PATH for an explicit root.
```

No compose render or governance output was produced.

### Required live bring-up

```text
$ ciu up --dir wordpress-salvage/tests/wpfixture --healthcheck
exit=3
[INFO] Checking runtime dependencies...
[INFO] Validating runtime dependencies...
[STEP 1/17] Loading workspace environment...
[ERROR] [no-ciu-root] no CIU root above /workspaces/vbpub/wordpress-salvage/tests/wpfixture; expected ciu.global.defaults.toml.j2. Use --root-folder PATH for an explicit root.
```

This is the actual blocker. The hook did not run, no containers or volumes were
created, no status/export files were produced, and idempotency/re-export could
not be exercised.

```text
$ ./run.sh status                         # from tests/wpfixture
exit=1
wpfixture: ciu status --gate exited 2: CIU 7.28.0 — Container Infrastructure Utility
[ERROR] [no-ciu-root] no CIU root above /workspaces/vbpub; expected ciu.global.defaults.toml.j2. Use --root-folder PATH for an explicit root.

$ ./run.sh export                         # from tests/wpfixture
exit=1
wpfixture: ciu up --dir exited 3: [INFO] Checking runtime dependencies...
[INFO] Validating runtime dependencies...
[STEP 1/17] Loading workspace environment...
[ERROR] [no-ciu-root] no CIU root above /workspaces/vbpub/wordpress-salvage/tests/wpfixture; expected ciu.global.defaults.toml.j2. Use --root-folder PATH for an explicit root.

$ ciu down --dir wordpress-salvage/tests/wpfixture
exit=2
CIU 7.28.0 — Container Infrastructure Utility
[ERROR] [no-ciu-root] no CIU root above /workspaces/vbpub; expected ciu.global.defaults.toml.j2. Use --root-folder PATH for an explicit root.
```

No fixture containers were left running because none were created.

### Image digest inspection

`docker buildx imagetools inspect` first returned an unavailable credential
helper error. `docker manifest inspect` then succeeded for each exact pinned
reference; each response was schema version 2 with an OCI image index.

```text
$ docker buildx imagetools inspect mariadb:11.4.10@sha256:3b4dfcc32247eb07adbebec0793afae2a8eafa6860ec523ee56af4d3dec42f7f
exit=1
ERROR: error getting credentials - err: exit status 255, out: ``

$ docker manifest inspect mariadb:11.4.10@sha256:3b4dfcc32247eb07adbebec0793afae2a8eafa6860ec523ee56af4d3dec42f7f
exit=0
"schemaVersion": 2
"mediaType": "application/vnd.oci.image.index.v1+json"

$ docker manifest inspect wordpress:6.9.4-php8.3-apache@sha256:5d2c212561c4b5442ebc4d98933a9cbadcf3dee8888ed3fd9ed44667c27cc905
exit=0
"schemaVersion": 2
"mediaType": "application/vnd.oci.image.index.v1+json"

$ docker manifest inspect wordpress:cli-3.0.1-php8.3@sha256:06b0e31efc424ad870f9c536eb9cf9f10073d854ef8fa7f33d3702d340218df8
exit=0
"schemaVersion": 2
"mediaType": "application/vnd.oci.image.index.v1+json"
```

The inspection output listed platform manifests. The configured tag@digest
references were retained exactly from the previous compose source.

### Static checks

```text
$ python3 -B -c 'from pathlib import Path; compile(Path("wordpress-salvage/tests/wpfixture/fixture.py").read_bytes(), "fixture.py", "exec"); compile(Path("wordpress-salvage/tests/wpfixture/hooks/post_compose_seed.py").read_bytes(), "post_compose_seed.py", "exec")'
exit=0

$ shellcheck wordpress-salvage/tests/wpfixture/run.sh
exit=0
```

The `.ciu/` ignore rule is present in the repository root `.gitignore` as
`**/.ciu/`. No tests were run from the cockpit.
