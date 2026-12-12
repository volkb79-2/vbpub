# WordPress Salvage CI and gate proposal

**2026-12-11 · Proposed · branch `wpsalvage-fixture`**

One CIU root owns two ordered stacks. An opt-in Run-Gate exec lane runs live tests inside the CIU-managed runner. Ephemeral
tester-unified runs fast tests and Assay release qualification.

## Policy and evidence

- “Prefer, in order: **DERIVE** what has a derivation, **READ** what has a source, **FAIL** otherwise.” Use CIU’s rendered identity and
  URL. [AGENTS.md:315](../../AGENTS.md#L315)
- “Do not execute tests from the devcontainer cockpit.” “A release needs R0 (baseline), R1 (unit and coverage at the project's floor), R3
  (canary rejection) and an independent review of the exact commit.” [AGENTS.md:209](../../AGENTS.md#L209)
  [AGENTS.md:356](../../AGENTS.md#L356)
- “When a project CLI owns a workflow … read its consumer guide and use its supported verb end to end.”
  [AGENTS.md:593](../../AGENTS.md#L593)

CIU 7.28.0 and Run-Gate 25.10.0 are installed here (`ciu --version`, `run-gate --version`). F1–F12 refer to [the CIU consumer friction
report](../../../../ciu/docs/CIU-CONSUMER-FRICTION-WPSALVAGE-2026-12-11.md). The supplied current evidence supersedes the earlier fixture
REPORT and README. The failing hook operation remains unidentified. The supplied hermetic baseline is 25 passed, 2 skipped, 22% lines and
36/536 branches. The 20.0 floor judges the combined line-and-arc percentage. `require_branch` requires measurable branches
(`assay/src/assay/evaluate.py:1311–1341`, `assay/src/assay/runner.py:2918–2963`).

## CIU topology and seed

Keep the existing `wordpress-salvage/` root. One default selection gives up, health and down the same stack set (F7/F9, CIU-244/246). A
second CIU root would add another S16 root registration and cross-root network dependency (F12, CIU-247). Apply these table replacements
and additions to the root template. Retain existing standalone and cert/FQDN settings. Set `auto_connect_network` to false in that
existing `[ciu]` table so the cockpit need not join for testing. CIU takes background placement from the host environment when governance
is enabled (`ciu/src/ciu/governance.py:300–335`, `ciu/docs/CONFIG.md:162–163`).

```toml
[deploy]
project_name = "wordpress-salvage"
environment_tag = "$INSTANCE_ID"
network_name = "$DOCKER_NETWORK_INTERNAL"

[deploy.env.shared]
CONTAINER_UID = "$CONTAINER_UID"
CONTAINER_GID = "$DOCKER_GID"
DOCKER_GID = "$DOCKER_GID"
log_level = "INFO"
WPSFIXTURE_BASE_URL = "http://wordpress"

[deploy.profiles.default]
phases = ["phase_1", "phase_2"]

[deploy.profiles.seed]
stacks = ["tests/wpfixture"]
compose_profiles = ["seed"]

[deploy.phases.phase_1]
name = "WordPress fixture"
services = [{ path = "tests/wpfixture", name = "wpfixture", enabled = true }]

[deploy.phases.phase_2]
name = "Live gate runner"
services = [{ path = "tests/runner", name = "wpsalvage-live-runner", enabled = true }]

[governance]
enabled = true
```

Phase 1 must finish its post-compose hook and health assessment before phase 2 starts. Use `--deploy --healthcheck` with the selected
profile (`ciu/docs/SPEC.md:1251–1266`, `ciu/src/ciu/deploy_pkg/profiles.py:160–190`, `ciu/src/ciu/engine.py:3202–3214`, `ciu/src/ciu/deploy.py:6938–6945`). Put WordPress on the
existing fixture-private DB bridge and on the CIU-managed per-worktree bridge. The runner joins only the latter. Keep MariaDB and WP-CLI
on the private bridge. Use the WordPress service alias `wordpress` there and set WP_HOME, WP_SITEURL, install URL and crawl URL from the
same origin. Delete the `port` and name fallback in fixture defaults, use `base_url = "{{ deploy.env.shared.WPSFIXTURE_BASE_URL }}"`, and
replace `validate_config`’s loopback assertions with canonical-origin validation. Drop the superseded loopback use in `fixture.py` and
`lane.sh` too. Publish no ports. The existing `[wpfixture.network] external_default` does not replace the template’s explicit `networks:
[private]`. Express the external default in Compose as shown below. CIU’s bridge name denotes a workspace network. CIU creates it without
Docker’s `--internal` flag. Keep the existing WordPress HTTP block and updater settings. Network attachment does not certify egress
denial. Sources: `tests/wpfixture/ciu.toml.j2:1–8`, `tests/wpfixture/ciu.compose.yml.j2:26–77`, `ciu/src/ciu/workspace_env.py:981–1015`,
`/workspaces/dstdns/tools/test-runner/ciu.compose.yml.j2:61–62,150–153`.

Fixture Compose edits. Remove WordPress’s `ports` and replace its service `networks` with `[private, default]`. Replace the network
table. Keep the existing volume keys, healthchecks and CIU secret directives. CIU receives the three resolved image references from CMRU.

```yaml
networks:
  private:
    driver: bridge
    internal: true
  default:
    external: true
    name: {{ deploy.network_name }}
```

First add named operations, exit status and bounded, secret-redacted stderr to the hook. Diagnose the first error before changing WP-CLI
argv or UID. Replace the unplaced Docker one-shot and its single-network inspection with the CIU-managed helper below. Replace the
administrator directive’s `consumed_by = "hook"` with `expose_env = "WPFIXTURE_ADMIN_PASSWORD"`. CIU gives Compose an interpolation input
and only WP-CLI receives it (F5/F6, CIU-245). Pipe it inside the one-shot. CIU forwards foreground stdin only on a terminal
(`ciu/docs/CONSUMERS.md:2440–2483`).

```yaml
  wpcli:
    profiles: [seed]
    image: {{ wpfixture.cli_image }}
    user: "33:33"
    working_dir: /var/www/html
    entrypoint: ["/bin/sh", "/fixture/payload/wpcli.sh"]
    environment:
      HOME: /tmp
      WORDPRESS_DB_HOST: db:3306
      WORDPRESS_DB_NAME: {{ wpfixture.db_name }}
      WORDPRESS_DB_USER: {{ wpfixture.db_user }}
      WORDPRESS_DB_PASSWORD: "${WPFIXTURE_DB_PASSWORD}"
      WPFIXTURE_ADMIN_PASSWORD: "${WPFIXTURE_ADMIN_PASSWORD}"
      WPFIXTURE_BASE_URL: {{ wpfixture.base_url }}
    volumes:
      - wordpress_data:/var/www/html
      - type: bind
        source: "${PHYSICAL_REPO_ROOT:?run ciu env generate}/tests/wpfixture/out"
        target: /fixture
        read_only: true
        bind: {create_host_path: false}
    networks: [private]
```
Stage the existing payload and generated PNGs in `out/payload`; this replaces the hook’s Docker copy and deletion operations. The helper
dispatches the hook’s WP-CLI argv and has one special case for core install.

```sh
#!/bin/sh
set -eu
if [ "$1" = core ] && [ "${2-}" = install ]; then
  printf '%s\n' "${WPFIXTURE_ADMIN_PASSWORD:?}" |
    wp --path=/var/www/html "$@" --prompt=admin_password
else
  exec wp --path=/var/www/html "$@"
fi
```
Invoke `ciu run --yes --profile seed tests/wpfixture:wpcli --` with the actual WP arguments from the post-compose hook, from the project
root. Use `eval-file /fixture/payload/seed.php` and retain the WP option marker, rewrite, XML validation, normalization and atomic
output. Frame the seed JSON and raw WXR output in the helper with a single operation-specific envelope and validate it in the hook, so
CIU diagnostics cannot be mistaken for application output. First prove the selected `ciu run` plan and the live hook’s access to the
private bridge and WP volume. `ciu run` invokes only the selected service without dependencies or post-compose hooks
(`ciu/src/ciu/oneshot.py:434–524,565–598`). Keep the hook outside `DRY_RUN_SAFE` (F2/F3, CIU-243). See
`tests/wpfixture/hooks/post_compose_seed.py:48–115,174–263`.

## Runner and Run-Gate configuration

Append the following table to the existing **vbpub** `run-gate.root.toml`. Retain its tester-unified image override, forwarded host facts
and resources table (lines 12–42), plus the existing host environment declarations. A nearer root would shadow the outer central file as
a whole. A root alongside `wordpress-salvage/run-gate.toml` is never consulted for that project because lookup walks strict parents. The
loader also accepts project-local environment tables (as dstdns uses); the shared-root placement here follows the existing vbpub
convention and avoids copying tester-unified. Installed source: `run_gate.py:2753–2769,3085–3103`, dstdns
`run-gate.toml:160–190,214–239`, vbpub `run-gate.root.toml:12–64`.

```toml
[environments.wpsalvage-live-runner]
mode = "exec"
image = "tester-unified:local"
forward_env = ["WPSFIXTURE_BASE_URL"]
```

Create `tests/runner/ciu.defaults.toml.j2` and `tests/runner/ciu.compose.yml.j2` as follows. Select the same verified tester-unified
build for both envs via `RUN_GATE_TESTER_UNIFIED_IMAGE`. Bring the project runtime and test dependency closure into the estate image via
its pyproject COPY and PROJECTS pattern. Use the installed cli-extended wheel and built-in tester identity. CIU selects the exec image;
`image_env` is ephemeral-only (installed `run_gate.py:1345–1352`). Verify the image and imports before acceptance (`tester-unified/Dockerfile:199–211,386–387,446–469`,
`tester-unified/gen-requirements.py:59–77`, `pyproject.toml:12–23`).

```toml
[wpsalvage_runner]
name = "wpsalvage-live-runner"
```

```yaml
services:
  {{ wpsalvage_runner.name }}:
    image: "${RUN_GATE_TESTER_UNIFIED_IMAGE:?select the verified tester-unified image}"
    container_name: {{ deploy.project_name }}-{{ deploy.environment_tag }}-{{ wpsalvage_runner.name }}
    command: ["sleep", "infinity"]
    init: true
    working_dir: {{ ciu.repo_root }}
    volumes:
{% for path in ["src", "pyproject.toml", "tests/test_wpfixture_live.py", "tests/wpfixture/lane.sh", "tests/wpfixture/out"] %}
      - type: bind
        source: "${PHYSICAL_REPO_ROOT:?run ciu env generate}/{{ path }}"
        target: "{{ ciu.repo_root }}/{{ path }}"
        read_only: true
        bind:
          create_host_path: false
{% endfor %}
    networks: [default]
networks:
  default:
    external: true
    name: {{ deploy.network_name }}
```

Use the rendered nested CIU root’s physical path as the mount source and its checkout path as the target. Verify both via the plan and
the registered lane. The bind set keeps fixture secrets out and makes the mounted export directory see atomic replacements. Keep
container-private `/tmp`. This runner is command only and needs no `state_root`, Git common-dir bind or named gate volume. If it ever
hosts Assay, use a writable named volume at `/run-gate-state` and matching `state_root`, plus CIU’s linked worktree Git mount policy.
Qualify snapshot writes separately. Today Assay uses ephemeral state. Sources: dstdns `tools/test-runner/ciu.compose.yml.j2:75–95`, `ciu/docs/CONSUMERS.md:854–883`,
`assay/docs/INTERNAL-CONSUMERS.md:32–53`.

**Resolver prerequisite.** In 25.10.0, installed `run_gate.py:5307–5343, 19238–19286` resolves the Git worktree separately from the
project and reads only `<git-worktree>/ciu.global.toml` for derived exec identity. The rendered file here is
`wordpress-salvage/ciu.global.toml`, and the Git-root file is absent (verified by `ls -ld` on both paths). Adding the environment table
cannot fix this. Request a reviewed Run-Gate change to resolve the nearest CIU root from the **effective judged project directory**,
bounded by its judged Git worktree. Require its rendered file and nonempty project/tag, then resolve
`<project_name>-<environment_tag>-<environment name>` once for both lock and exec. Cover a nested root, a missing nested render with a
present outer render, two worktrees, an explicit `--worktree` and existing repo-root consumers. Use the effective project directory as
the nested runner’s exec workdir (current exec uses the Git-common-dir owner, installed `run_gate.py:19352`). Until this ships, use CIU’s
one-shot runner for scoped live acceptance only. Keep the hermetic lanes registered. Run-Gate’s ephemeral network accepts `none` or
`default` and the existing lane has no socket (`run-gate-project/SPEC.md:509–513`, current `run-gate.toml:45–56`).

## Lane declarations
Final `wordpress-salvage/run-gate.toml` follows. Put `pythonpath = ["src"]` in the existing pytest config. Use the live script below and
change its selected tests to fail on missing inputs. Verify the digest against the actual export and the XML counts against the manifest.
A second seed operation and digest comparison outside pytest establishes repeatability. The current live test only checks digest shape
and can skip the export assertion (`tests/test_wpfixture_live.py:21–26,53–60`, `tests/wpfixture/lane.sh:23–47`).

```bash
#!/usr/bin/env bash
set -euo pipefail
: "${WPSFIXTURE_BASE_URL:?use the rendered CIU fixture origin}"
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
export WPSFIXTURE_EXPORT_MANIFEST="$PWD/tests/wpfixture/out/manifest.json"
test -s "$WPSFIXTURE_EXPORT_MANIFEST"
test -s tests/wpfixture/out/export.xml
exec env PYTHONDONTWRITEBYTECODE=1 /opt/tester-venv/bin/python -m pytest \
  tests/test_wpfixture_live.py -m wpfixture -q -rs -p no:cacheprovider
```

```toml
schema_version = 1

[lanes.tests]
kind = "command"
environment = "tester-unified"
argv = ["bash", "-c", "cd {worktree}/wordpress-salvage && exec env PYTHONDONTWRITEBYTECODE=1 /opt/tester-venv/bin/python -m pytest tests -m 'not wpfixture' -q -rs -p no:cacheprovider"]
budget = "10m"

[lanes.release-gate]
kind = "assay"
environment = "tester-unified"
assay_lane = "release-gate"
budget = "30m"

[lanes.wpfixture]
kind = "command"
environment = "wpsalvage-live-runner"
required_env = ["WPSFIXTURE_BASE_URL"]
argv = ["bash", "{worktree}/wordpress-salvage/tests/wpfixture/lane.sh"]
budget = "30m"
```

Use the following final Assay lane. During migration `coverage` stays R0/R1. Fold it into `release-gate` when R3 passes to keep one
floor and one covered command. `tests` remains fast R0. Development runs of `wpfixture` are opt-in. CMRU requires both `release-gate`
and `wpfixture` on its prepared release candidate. Assay installs from the judged sibling source by omitting judge
pins and command overrides (`assay/docs/INTERNAL-CONSUMERS.md:32–53`). Use the tls-edge monorepo snapshot exclusions for the three known
unsafe symlinks (`tls-edge/assay.toml:23–32`).

```toml
schema_version = 2

[lanes.release-gate]
scope = "S1"
rigor = ["R0", "R1", "R3"]
enforcement = "gate"
argv = [
  "/opt/tester-venv/bin/python", "-m", "pytest", "tests", "-m", "not wpfixture",
  "-q", "-rs", "-p", "no:cacheprovider",
  "--cov=wpsalvage", "--cov-branch", "--cov-config=pyproject.toml",
  "--cov-report=json:coverage.json",
]
env = { PYTHONDONTWRITEBYTECODE = "1" }
env_passthrough = ["PATH"]
budget = "20m"
allow_argv_append = false

[lanes.release-gate.isolation]
snapshot_selection = "repository-minus-unsafe-symlinks"
unsafe_symlink_omissions = [
  "topos/tests/fixtures/inspect_files/_danger/passwd_link",
  "topos/tests/fixtures/inspect_files/cgroup_escape/system.slice/ssh.service/dangerous_link/passwd_escape",
  "topos/tests/fixtures/inspect_files/cgroup_nonreg/system.slice/ssh.service/memory.current",
]

[lanes.release-gate.judge]
language = "python"
source_roots = ["src/wpsalvage"]
mode = "whole_target"
targets = [
  "src/wpsalvage/cli.py", "src/wpsalvage/crawl.py", "src/wpsalvage/errors.py",
  "src/wpsalvage/extract.py", "src/wpsalvage/log.py", "src/wpsalvage/net.py",
  "src/wpsalvage/paths.py", "src/wpsalvage/publish.py", "src/wpsalvage/report.py",
  "src/wpsalvage/rewrite.py", "src/wpsalvage/serve.py", "src/wpsalvage/sitemap.py",
  "src/wpsalvage/urls.py", "src/wpsalvage/verify.py", "src/wpsalvage/wxr.py",
]
fail_under = 20.0
allow_excluded = false
require_branch = true

[lanes.release-gate.judge.coverage]
format = "coverage-py-json"
artifact = "coverage.json"

[lanes.release-gate.judge.canary]
mechanism = "import-break"
target = "src/wpsalvage/urls.py"
budget_per_attempt = "10m"
```

**CLI subprocess coverage.** Add `patch = ["subprocess"]` to `[tool.coverage.run]` in `pyproject.toml`, require pytest-cov 7.1 and
coverage.py >=7.10.6 with subprocess patch support in the tester image, and keep the black-box invoker. Verify the patch picks up the
config and combines child data even though the child works in `tmp_path`. Keep `cli.py` in the target set and assert executed CLI lines
and arcs beyond import, using the existing usage, doctor and export contracts (`tests/test_cli_contract.py:19–104`,
`tests/_invoke.py:13–24`, `src/wpsalvage/cli.py:322–401`, `libraries/cli-extended/src/cli_extended/testing.py:22–92`,
`assay/pyproject.toml:39–42`). Raise 20.0 to the verified combined result rounded down on each test batch. Track 80% lines and 60%
branches separately. Declare no R2 lane yet. At 80/60, pilot native R2 on hermetic crawl/URL logic using an observable ephemeral
environment. Declare an opt-in campaign after a nonempty complete pilot yields at least 80% kills with reviewed survivors. Use that 80%
mutation score as the initial floor and schedule against the latest release only. See `assay/docs/CONSUMERS.md:4361` and dstdns
`run-gate.toml:192–209` for the exec observation limitation.

## Ownership, cleanup and concurrent use

Use this block as the body of `tools/run-wpfixture-gate.sh` during implementation, run from the judged project directory.
Generate identity once per root with `ciu env generate` after CIU
worktree registration (F8/F11). This can create a network. Keep the generated env and instance files ignored. Only use the project’s
nested root. CIU checks the committed fork and primary root offset for S16 (F12, CIU-247). Keep the provisional marker `a265e6c67`. New
instances fork with this marker in their base and the project sources at the judged tip. `ciu worktree ensure` alone cannot fix an older
fork. The supplied recovery used merge of main, refork, then ensure.

```bash
(
  set -euo pipefail
  : "${RUN_GATE_TESTER_UNIFIED_IMAGE:?export the verified tester-unified image}"
  : "${CGROUP_PARENT_DEV_BACKGROUND:?use the host-provided stack tier}"
  image_exports=$(python3 tools/wpfixture-image-env.py)
  eval "$image_exports"
  if [[ -n ${CMRU_RELEASE_GATE_COMMIT:-} && ! -f ciu.instance.generated.toml ]]; then
    ciu env generate
  fi
  assignments=$(ciu env print)
  eval "$assignments"
  : "${REPO_NAME:?missing CIU project facts}" "${INSTANCE_ID:?missing CIU instance}"
  : "${DOCKER_NETWORK_INTERNAL:?missing CIU network}"
  exec 9>"/tmp/${REPO_NAME}-${INSTANCE_ID}-testrunner.lock"
  flock 9
  cleanup() {
    local rc=$? stop_rc=0
    trap - EXIT
    if [[ -n ${CMRU_RELEASE_GATE_COMMIT:-} ]]; then
      ciu clean --yes || stop_rc=$?
    else
      ciu down --profile default || stop_rc=$?
    fi
    if (( rc == 0 )); then rc=$stop_rc; fi
    exit "$rc"
  }
  trap cleanup EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  if ! ciu up --profile default --deploy --healthcheck || ! ciu status --gate --dir tests/wpfixture; then
    printf '%s\n' 'wpfixture: CIU bring-up or health gate failed' >&2
    exit 1
  fi
  WPSFIXTURE_BASE_URL=$(python3 -c 'import tomllib; print(tomllib.load(open("ciu.global.toml", "rb"))["deploy"]["env"]["shared"]["WPSFIXTURE_BASE_URL"])')
  export WPSFIXTURE_BASE_URL
  : "${WPSFIXTURE_BASE_URL:?missing rendered fixture origin}"
  run-gate wpfixture
)
```

For provisional acceptance replace the last command with `ciu run --yes --env-name WPSFIXTURE_BASE_URL tests/runner -- bash
tests/wpfixture/lane.sh` after setting the runner service’s workdir as above. Treat its output as CIU fixture acceptance. The registered
live lane remains pending. Operator bring-up and teardown must use the same host lock, including manual retries. RG-39 serializes lane
execs into the same resolved container, and its lock does not encompass CIU bring-up, seed export writes or teardown. Run the entire
transaction under the outer flock on the same host and lock namespace (installed `run_gate.py:5767–5808`, ciu-stack skill lines 43–49,
102–113). Separate CIU worktrees get distinct instance identities, container names, external bridges, output trees and Compose volume
prefixes. Audit both instance-scoped and bare project-prefix volume names with CIU ownership and Compose labels. A fixed host port or
explicitly global volume name would collide. See `ciu/docs/CONSUMERS.md:1082–1106,2565–2596`.

`down` keeps named volumes, networks and the seed export. For zero fixture resources, in a disposable, verified Mode-B root run `ciu
clean --dry-run` then `ciu clean --yes` with the same flock held and archive evidence first. Check that the clean report names removal of
instance-owned resources and reports no kept endpoints or errors. For failed or interrupted runs, use `ciu status --json`, `ciu diagnose`
and the same locked teardown. F1/CIU-242 blocks per-stack reset. Use fresh Mode-B for empty-volume repeatability and avoid root-wide
clean in a shared workspace. Use `ciu status --gate --dir` for either single stack (F1). For new roots document the required env
generation and source/generated split (F4/F7/F8/F11). F10 requires `ciu check --json` for the selected root or an individual `ciu up
--dir … --dry-run`.

## Release and version resolution (CMRU)

Keep the SCM wheel contract and handlers. Add the GitHub and targets tables and replace the release and test tables shown below.
Since 7.0, `token_source` is mandatory. With `gh`, the active GitHub CLI login supplies credentials. See `cmru.toml:1–50`,
`cmru.project.sample.toml:12–21`, `cmru-cli/SKILL.md:122–129`, and `cmru/cmru.toml:32–49`.
```toml
[github]
owner = "volkb79-2"
repo = "vbpub"
owner_type = "user"
token_source = "gh"
[targets]
host = "github"
registry = ["ghcr.io"]
[project.release]
git_tag = true
build_step = "build"
artifact_dirs = ["dist"]
evidence_paths = [".assay"]
[steps.run-tests]
quiet = true
commands = [
  { label = "wordpress-salvage R0/R1/R3", argv = ["run-gate", "release-gate"], cwd = "." },
  { label = "wordpress-salvage live fixture", argv = ["bash", "tools/run-wpfixture-gate.sh"], cwd = "." },
]
```

Add this estate edge and put `wordpress-salvage` after `cli-extended` in `project_order`. Keep `cli-extended>=0.8.0` in wheel metadata.
Install its SHA-256-verified GitHub Release wheel through the tester image’s existing mechanism. Keep PyPI out of that path. `[[project.tool_dependencies]]` requires a
vendored file, so the installed wheel uses the artifact dependency edge. CIU, Run-Gate and source-backed Assay belong to gate provisioning.
See `cmru.orchestration.toml:64,263–265`, `cmru/docs/SPEC.md:2231–2256`, `pyproject.toml:12–19`,
`libraries/cli-extended/docs/ADOPTION-CHECKLIST.md:83–88`, and `tester-unified/Dockerfile:232–273,289–305`.
```toml
[orchestration.project.wordpress-salvage]
config = "wordpress-salvage/cmru.toml"
depends_on = ["cli-extended"]
```

Resolve the wheel asset URL and digest with `cmru resolve cli-extended --format json --config ../cmru.orchestration.toml`. Use `--format url` for
a URL alone. `cmru resolve` reads GitHub Releases. For the images, `cmru versions resolve wordpress-salvage` queries Docker Hub for the three OCI
targets below. Keep the existing image families and let the registry select patch tags. See the 8.0.0 help for both verbs,
`cmru/docs/CONSUMERS.md:940–978,1021–1035`, and `tests/wpfixture/ciu.defaults.toml.j2:13–20`.
```toml
[versions.targets."oci.wordpress"]
mode = "single"
constraint = ">=6.9.0,<6.10.0-0"
[versions.targets."oci.wordpress".oci]
image = "docker.io/library/wordpress"
tag = "{version}-php8.3-apache"
[versions.targets."oci.mariadb"]
mode = "single"
constraint = ">=11.4.0,<11.5.0-0"
[versions.targets."oci.mariadb".oci]
image = "docker.io/library/mariadb"
tag = "{version}"
[versions.targets."oci.wp-cli"]
mode = "single"
constraint = ">=3.0.0,<3.1.0-0"
[versions.targets."oci.wp-cli".oci]
image = "docker.io/library/wordpress"
tag = "cli-{version}-php8.3"
```

Resolve during deploy preparation or release build preparation. Carry the generated records into the judged commit so acceptance and release share the same
images. Templates contain only variable references. The deployment launcher reads `versions/oci-images.json` once and exports the references below for CIU
up, the seed hook and cleanup. `tools/wpfixture-image-env.py` matches all three records to their declared repository and tag template, requires a stable
patch version and a valid `sha256:` digest, and exports each reference as `<image>:<tag>@<digest>` with shell quoting. Fail on missing, incomplete or ineligible resolution,
including a partial registry run. Never substitute `latest` or reuse older output after a failed refresh. See `cmru/src/cmru/versions.py:1957–1987`,
`ciu/docs/CONFIG.md:95–106`, `/workspaces/dstdns/ciu.global.toml.j2:14–24`, and `cmru/README.md:725–735,944` for the separate purpose of `cmru.vars`.
```toml
[wpfixture]
cli_image = "$WPSFIXTURE_CLI_IMAGE"
[wpfixture.db]
image = "$WPSFIXTURE_DB_IMAGE"
[wpfixture.wordpress]
image = "$WPSFIXTURE_WORDPRESS_IMAGE"
```
```bash
cmru dependencies --json --config ../cmru.orchestration.toml
cmru versions resolve wordpress-salvage --config cmru.toml --dry-run --target oci.wordpress --target oci.mariadb --target oci.wp-cli
cmru versions resolve wordpress-salvage --config cmru.toml --target oci.wordpress --target oci.mariadb --target oci.wp-cli
cmru versions preview wordpress-salvage --config cmru.toml --json
```

Use the preview in CI and before release. Require three matching records and no stale or unresolved results. In the 7.x skill this is `cmru versions check
wordpress-salvage --json`. Installed 8.0.0 rejects `check` and names `preview`. Run the write command only during explicit refresh. CMRU can perform that
refresh in a new release candidate with `--resolve-versions`, which commits the generated inputs before the gate. Use the reviewed records for an ordinary
release. The first `wordpress-salvage-v` tag needs `--set-version` because no existing prefix version can be bumped. “Version is resolved BEFORE the tag,
never after it.” See `cmru versions preview --help`, `cmru/src/cmru/versions.py:1644–1656,3654–3697`, `cmru/README.md:725–731`, `cmru.toml:16–28`, and `cmru-cli/SKILL.md:114–120`.

### Candidate, gates and publication

The CLI verb is `cmru release` (see `cmru release --help` and `codex --help`). From the linked source worktree’s project directory, use a clean named branch matching fetched `origin/<branch>` and put the approved first version in `FIRST_VERSION`.
```bash
cmru release wordpress-salvage --config ../cmru.orchestration.toml --from-worktree --set-version "${FIRST_VERSION:?}" --dry-run
cmru release wordpress-salvage --config ../cmru.orchestration.toml --from-worktree --set-version "${FIRST_VERSION:?}"
cmru resolve wordpress-salvage --format json --config ../cmru.orchestration.toml
```

CMRU allocates its own candidate and binds the gate to the prepared commit via `CMRU_RELEASE_GATE_COMMIT`. Judge that snapshot in place. CMRU’s own aggregate gate allocates separate `cmru-gate-*` snapshots. The launcher uses `ciu env generate` if the candidate needs
CIU facts and cleans under the same lock. Qualify ownership and cleanup on a CMRU candidate before publication. CIU treats CMRU’s workspace record as a separate purpose, so use generated CIU facts and keep `a265e6c67` in the primary base and the
root at the same path in the candidate (F8/F11/F12, CIU-247). If ownership or teardown fails, block release until the tool integration is fixed. See
`cmru/src/cmru/transaction.py:692–712`, `cmru/src/cmru/cli.py:3546–3572,5334–5342`, `cmru/tools/run_release_gate.py:1314–1324`,
`ciu/src/ciu/worktree.py:5572–5594`, and `ciu/src/ciu/deploy.py:4598–4619,5748–5772`.

`wpfixture` remains a declared Run-Gate command lane. CMRU runs its host launcher only after Run-Gate accepts the Assay verdict (installed
`run_gate.py:22739–22776`). `cmru tester-gate` runs a command in an ephemeral tester container, while the live lane needs the CIU runner on its candidate’s
network. If the fixture is unreachable during CIU bring-up, the launcher emits `wpfixture: CIU bring-up or health gate failed` and exits 1. CMRU exits 1 with `step
'run-tests' of project 'wordpress-salvage' failed (exit 1); see <log>` before tag or publication. If the persistent runner disappears before exec, Run-Gate
reports `NOT_RUN/environment-down` (3) and CMRU reports the corresponding step failure with child exit 3. If HTTP fails after bring-up, the required live
test fails and Run-Gate returns 1. See `cmru-cli/SKILL.md:222–246`, `cmru/src/cmru/runner.py:661–670`, and `run-gate-project/run_gate.py:20515–20536`.

Before release require estate registration, verified wheel-builder and tester images, candidate fixture cleanup, both green lanes and independent review. CMRU then tags that commit, builds and publishes the wheel plus its SHA-256
sidecar. Retain the feature-source candidate for a PR that preserves the tagged commit and the CIU marker. After the merge, run `cmru abandon
"$CMRU_CANDIDATE" --dry-run` and then `cmru abandon "$CMRU_CANDIDATE" --yes` from the credentialed primary checkout. R2 and that post-merge retirement can
follow publication. See `cmru.orchestration.toml:73–91`, `cmru-cli/SKILL.md:87–112,167–170`, `cmru/src/cmru/handlers.py:727–756`, and `AGENTS.md:209–215`.

### Open questions for the operator

- **Resolver ownership.** Approve the Run-Gate nested-root change as a prerequisite. Publish it through its normal release path before
  switching the live lane.
- **Network policy.** Approve DNS-only publishing and WordPress HTTP-level controls for the fixture peer. If Docker-level egress denial
  is required, request CIU support for a worktree-owned internal bridge before claiming it.

## Migration checkpoints

1. **Resolve fixture inputs.** Add the three OCI targets and run CMRU’s targeted resolve dry run, resolve and preview. Verify
   each selected tag and digest reaches the fixture render and a missing record refuses before startup. See the CMRU commands above.
2. **Seed and topology.** Run `ciu check --profile default --json` and `ciu up --dir tests/wpfixture --dry-run` with the resolved exports.
   Require a valid render and host-derived placement. During live bring-up, once phase 1 has created its private bridge,
   use `ciu run --dry-run --json --profile seed tests/wpfixture:wpcli -- --info` to verify the volume and bridge
   (`ciu/src/ciu/oneshot.py:972–1007,1709–1715`). Fix the identified failing hook operation, then require a 2xx origin,
   valid WXR/counts and two live passes via the locked acceptance command. Under the same lock, save the manifest digest
   and repeat `ciu up --profile default --deploy --healthcheck`. Require the same digest and the seed-marker message.
3. **Register exec.** Once the resolver ships, run `run-gate wpfixture --dry-run` with the runner up and URL exported. Require the exact
   judged nested root, correct derived runner and only the declared live input. Run the locked transaction for a real PASS with two tests
   and zero skips. With the runner down require environment-down. Repeat in two Mode-B trees and verify same-tree serialization, distinct
   resources and clean teardown.
4. **Ratchet.** Run `run-gate tests` and `run-gate coverage` through the estate tester-unified image. Require 25 existing hermetic
   passes, coverage of child CLI decisions, measurable arcs, no excluded lines and a combined score at or above 20.0. Raise using the
   verified verdict. For remote hermetic runs use `docs/AGENT-INFRA-FACTS.md:43–66` and its full-commit binding.
5. **Qualify the CMRU gate.** Register the project, require the dependency report to show the cli-extended edge, and run
   `run-gate validate-pointers cmru.toml`. Run `run-gate release-gate`, `assay verify .assay/verdict-release-gate.json` and
   `bash tools/run-wpfixture-gate.sh` on a prepared candidate. Require R0/R1 PASS, R3 rejection attributable to the import-break
   nonce, two live passes and complete CIU cleanup. Repeat with fixture health withheld and require the documented pre-tag refusal.
   Sync README, DESIGN-GUIDE, CONSUMERS and CHANGES. Run `(cd ../estate-lint && run-gate suite)` for lane-config-only changes
   (AGENTS.md:352–354).
6. **Release and retire.** Obtain independent review of the prepared commit, run the first-version CMRU dry run and transaction,
   verify the published wheel and checksum with `cmru resolve wordpress-salvage --format json`, merge the candidate PR, then
   preview and retire the candidate with `cmru abandon`. The command block and source references above define the pass criteria.

