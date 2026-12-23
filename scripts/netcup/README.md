<!-- Evidence scrub 2026-11-10: environment-specific host identities, host addresses, controller paths, SSH key material and fingerprints were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
<!-- Evidence scrub 2026-11-10: environment-specific home, checkout, worktree, and per-run temporary paths were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
# Netcup SCP installation tools

These scripts provision disposable or fresh hosts through the Netcup Server
Control Panel API. They can optionally pass an operator-supplied cloud-init
`customScript` hook to the provider. The hook may come from
`debian-install-v2`, but this Netcup frontend does not build or interpret it.

Known issues and open test gaps: [`KNOWN_ISSUES_TODO_BACKLOG.md`](KNOWN_ISSUES_TODO_BACKLOG.md).
The retained host-saturation queue workflow is
[HOST-SAT-QUEUE.md](docs/HOST-SAT-QUEUE.md).

The runner scripts also support persistent, resumable T3 R2 campaigns, with
per-start evidence directories and a clean stop command. See the
[runner guide](runner/README.md#persistent-t3-r2-campaigns), the
[consumer steps](CONSUMERS.md#persistent-t3-r2-campaigns), and the
[design rationale](DESIGN-GUIDE.md#persistent-t3-r2-campaign-supervision).
Stop uses Run-Gate labels when available and a captured exact container name
for the established older cockpit default; see the consumer guide for version
requirements. With a Run-Gate that has RG-265/RG-266 and Assay 12.2.0, a
campaign can also run several shard instances of one lane at once
(`--instances K`, cross-host `--shard-total T --shard-offset O`, a strict
`--merge-only T` merge), resume across a judge change (`--carry-over-main
TEXT`), and be inspected with `status <base>`. With an `jobs = "auto"` lane,
an omitted `--jobs` is split across the instances and passed through to each
Run-Gate shard. Expected peaks must fit `MemAvailable - reserve` plus only an
explicit measured `R2_EXPECTED_PEAK_CREDIT_MIB` (default 0); free swap and KSM
state add no automatic credit. `R2_OVERCOMMIT` (default 2.0) applies only to
the sum of full declared container caps against `MemAvailable`. The runner
prints KSM state without changing host settings. An older host Run-Gate is
refused for fleet options while the plain single campaign keeps working. See
[shard instances](CONSUMERS.md#shard-instances-of-one-campaign-nc-42) and the
[shard-instance design rationale](DESIGN-GUIDE.md#shard-instances-of-one-campaign-nc-42),
including the [memory-admission rationale](DESIGN-GUIDE.md#memory-admission-cpu-guidance-and-ksm-visibility-nc-48).

For the Debian-install-v2 data-area plan, offline preview, and saved <host>/<host>
root geometry, see the [Netcup consumer guide](CONSUMERS.md#install-time-disk-plan-debian-install-v2-partitioning).

For the guarded <host>/<host> reinstall path, `pre-reinstall-export.py` collects
allowlisted, redacted host evidence with a 1 MiB input/output file budget, a
4 KiB per-line scan limit, and a 300-second SSH process-group timeout. Longer
lines and files whose redacted output exceeds the budget are skipped and listed.
Ctrl-C on the controller during collection can leave the remote `ssh`/collector
running after the controller exits; it is read-only, but the 300 s limit is
controller-side and no longer applies after interruption.
See the
[design rationale](DESIGN-GUIDE.md#guarded-destructive-reinstall). The
`pre-reinstall.py` wrapper validates the source config, generated bundle, live
identity, disk facts, and wizard payload before submit. Submit requires the
reviewed bundle hash, expected remote commit, and explicit account SSH-key ID. After reinstall,
`update-host-pin.sh` checks a host key against a fingerprint obtained through
the authenticated provider path. See the [consumer steps](CONSUMERS.md#guarded-data-area-v2-reinstall)
for the export and install sequence.

The runner cockpit launcher also binds the vbpub checkout directly at
`/workspaces/vbpub`, which Assay self-qualification requires. See the
[design rationale](DESIGN-GUIDE.md#cockpit-mounts-vbpub-at-assays-declared-workspace)
and [runner consumer steps](CONSUMERS.md#assay-self-qualification-workspace).

Runner provisioning also renders the gates-tier memory policy of a pure test host
from that host's own memory facts: no `MemoryHigh`, a `MemoryMax` that leaves the
measured control plane its floor, swap big enough that oversized lanes page by
design, `OOMPolicy=kill` on each Docker scope, and `OOMScoreAdjust=-900` on the
control-plane units. Remote-gate then admits lanes against live `MemAvailable`.
See the [design rationale](DESIGN-GUIDE.md#pure-test-host-memory-policy),
[consumer steps](CONSUMERS.md#gates-tier-memory-policy), and the
[runner guide](runner/README.md#gates-tier-memory-policy).

Runner host-setup has an offline, hash-verified installer for its required
Augeaswrap command. It installs the release wheels into a versioned root venv
and publishes `/usr/local/bin/augeaswrap`; see the
[design rationale](DESIGN-GUIDE.md#host-augeaswrap-is-installed-from-verified-offline-wheels)
and [consumer steps](CONSUMERS.md#install-augeaswrap-for-host-setup).

Runner rollback notes give copyable removal commands for the additive cockpit
Run-Gate venv and pinned PostgreSQL image. Cleanup of the shared endpoint
aggregate depends on the live publisher set; see the
[design rationale](DESIGN-GUIDE.md#runner-rollback-respects-endpoint-publisher-ownership)
and [consumer steps](CONSUMERS.md#runner-rollback-commands).

The accepted host-profile target is Run-Gate 25.4.1 on both test hosts after
old campaign state is collected. The target and rollout gate are recorded in
the [design guide](DESIGN-GUIDE.md#run-gate-default-waits-for-campaign-state)
and [consumer steps](CONSUMERS.md#run-gate-host-profile-default).

## First-time setup

From the repository root, make an isolated environment for these scripts. The
remaining setup commands below assume the current directory is `scripts/netcup`.
`scp-api.py`, `install-host.py`, `monitor-task.py`, and `install-restore-iso.py` use the repository's
`cli-extended` package, installed in the same environment that runs them:

```bash
cd scripts/netcup
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --editable ../../libraries/cli-extended
```

All four commands use the family version in `VERSION` and generate their
grouped usage and verb help from their command registries. Discovery is
side-effect free and does not require a token or API settings:

```bash
./scp-api.py --help
./install-host.py help wizard
./monitor-task.py --version
./install-restore-iso.py help start
```

Bare invocation prints top-level usage, whose common output options are the
union supported by the CLI. Use `help VERB` or `VERB --help` for detailed
command help; that selected-verb help shows which options such as `--json`
actually apply.

[`CLI-SPEC.md`](CLI-SPEC.md) indexes the canonical grammar and semantic review
of all four CLIs (one `CLI-SPEC-<cli>.md` each, declared in
`cli-extended.toml`). Each generated inventory follows the live registry; the
product-owned catalog records accepted/refused combinations, effects, and the
behavior tests that keep each reviewed call linked to executable evidence.
See the [`cli-extended` design guide](../../libraries/cli-extended/docs/DESIGN-GUIDE.md#keep-a-generated-surface-and-a-human-semantic-record)
for why grammar and semantic decisions have separate sources.

Workflow for a change to any CLI's surface (run from `scripts/netcup`, with the
library installed or on `PYTHONPATH`): edit the registry, then
`cli-extended surface sync --cli <id>` regenerates
`cli-surface-<id>.json` and the marked region of `CLI-SPEC-<id>.md`;
`cli-extended surface check --cli <id>` lists the cases whose signature changed
or that lack a decision. Decisions live in `cli-review-<id>.toml` and problems
in `cli-review-findings-<id>.toml`, both edited by hand
(`cli-extended surface pack --cli <id> --output FILE` prints the review bundle).
Every active case links a behavior test through `cli_case` markers; the pytest
plugin (`pytest_plugins = ["cli_extended.pytest_plugin"]` in `tests/conftest.py`)
fails collection when a link is missing, so run the whole `tests/` directory,
not a single module. The CLI-level tests call `cli_extended.testing.invoke_script`
with `HOME` under `tmp_path`, and the catalog case tests
(`tests/test_cli_cases_*.py`) replay each reviewed invocation in-process through
`tests/case_harness.py` with a fake Netcup client. `cli-extended audit --cli <id>`
must report no `fail`.

Then create the local secret file. A target is optional in an interactive
terminal: the installer can ask the authenticated API for a server list later.

```bash
cp .env.example .env
chmod 600 .env
vi .env                               # optional target/notification settings
./scp-api.py login
```

The browser device-code flow writes `NETCUP_SCP_API_REFRESH_TOKEN` to the
loaded `.env` file and enforces mode `0600` because it contains a long-lived
credential. After a successful login, an interactive terminal also lists
servers whose SCP internal name matches `v<digits>` (for example
`v2202503209318326780`) and offers a numbered selection for the local
protected-server denylist. Each candidate shows its server ID, IP addresses,
and configured or resolver-derived reverse-DNS entries. It does not create an
SSH key.

### Shared local protected-server policy

The login selection is a local safety policy for automated Netcup workflows,
not a Netcup account lock. It is saved in `.env` as `NETCUP_PROTECTED_SERVERS`;
the wizard also records selected server IDs in `NETCUP_PROTECTED_SERVER_IDS`
so a later server rename cannot silently remove protection. API commands use
the shared `netcup_scp_client.assert_server_operation_allowed` guard. Any
automated SCP UI/PWMCP flow must call that same guard before operating on a
server. This repository does not currently provide a managed SCP UI flow, and
the `NETCUP_SCP_UI_*` values are not read by the Netcup CLI. The SCP website
itself does not read this local policy, so a person using the website directly
can bypass it. Existing `.env` files must rename the old
`NETCUP_SCP_API_PROTECTED_*` keys; non-empty legacy keys are rejected instead
of silently disabling the policy. The `.env` writer enforces mode `0600`.

The guarded server mutations are ISO attach/detach, rescue deactivation,
snapshot creation, deletion and restoration, task cancellation, firewall assignment, power
operations, and Debian image installation. Read-only queries, snapshot `dryrun`,
and installer `--dry-run` remain available. Account-level user-ISO upload and
firewall-policy create/PUT are not server-targeted; applying a policy with
`firewall SERVER set` is guarded. Task cancellation needs
`--server-id` while the denylist is configured so the task can be checked
against the protected target.

To change the selection, run login again and choose additional servers. For a
non-interactive login, the token is still saved but selection is skipped; set
the validated `v<digits>` names in `.env` or run login from a terminal. The
same policy variables are independent of whether an automated workflow uses
the REST API or the SCP browser interface.

### SCP API reference and console access

Netcup's [SCP REST API documentation](https://www.netcup.com/en/helpcenter/documentation/servercontrolpanel/api)
is the canonical human reference. The live OpenAPI JSON is published at
[`https://www.servercontrolpanel.de/scp-core/api/v1/openapi`](https://www.servercontrolpanel.de/scp-core/api/v1/openapi)
and the local `netcup-scp-openapi.json` snapshot can be refreshed with:

```bash
./update-scp-openapi.py
```

The API's `/api/v1/servers/{serverId}/rescuesystem` resource reports rescue
status (`GET`), activates the provider rescue system (`POST`), and deactivates
it (`DELETE`). Netcup's rescue system is a separately booted minimal Grml Linux
environment for recovery, network diagnosis, backup, and repair of the
installed OS. The current OpenAPI response for `GET` includes an `active` flag
and optional temporary rescue password; `scp-api.py` redacts the password in
normal output. Activation requires the server to be off, and Netcup documents
that the rescue mode disables the provider firewall. Deactivation shuts the
server down so it can be started from its original disk. This is not an ISO
console or a serial-console endpoint. See
[Netcup's rescue guide](https://www.netcup.com/en/helpcenter/documentation/server/rescue-system).

Netcup exposes the server's “Screen” as browser VNC in the SCP; its REST API
spec has no documented serial/VNC/screen endpoint. A manual PWMCP check on
server 804027 confirmed that the Screen displays the installed TrueNAS
`Console setup` menu and accepts keyboard input after clicking the console
canvas. That ready screen includes the guest's HTTP and HTTPS management URLs.
The generic installer does not consume the SCP UI credentials or inspect this
screen. It still observes provider state: it waits for `RUNNING` and then an
off state, using that shutdown as its configured handoff signal. It does not
read guest console text or independently prove installer success. A guest
waiting at a “press any key to power off” screen remains running, so the wait
times out. A normal guest reboot usually leaves the provider state `RUNNING`
and is not recognized as completion. If a reboot creates an `OFF` sample, the
generic check has no reason code to distinguish it from the configured
handoff and may treat it as completion. For the manual check and the limits on
automated screen recognition, see the [generic install design](DESIGN-GUIDE.md#generic-installer-iso-handoff).
Netcup's [Screen guide](https://www.netcup.com/en/helpcenter/documentation/server/screen)
describes the VNC console.

For a separately managed local browser session, these optional values can be
stored in the ignored `.env` file and kept mode `0600`; the public URL and
variable names are in `.env.example`. No current repository command consumes
these browser-only settings.
SCP credentials do not belong in `netcup.toml`, which contains the REST API
endpoint settings. If the account requires a second factor, it must be
completed interactively; do not save a TOTP seed in `.env`.

### Quickstart: inspect and install a Debian VM

The installer has two separate workflows. `wizard` gathers server-specific
facts live and writes a complete local target config. `install` consumes that
reviewed file without gathering or silently filling values. `configure` is a
compatibility alias for `wizard`; it is no longer a separate server-dependent
recipe command.

```bash
./scp-api.py status
./scp-api.py servers
./scp-api.py imageflavours --filter debian

# Gather and save a complete target config, then ask before installing.
./install-host.py wizard

# Equivalent compatibility spelling:
./install-host.py configure

# The wizard prints the generated per-host file path. Review that file, then
# pass the same path to install to submit exactly that request.
./install-host.py install --config ./artifacts/install-host/target-host.<host>.jsonc

# Preview the gathered payload and account-key decision. Authentication,
# target lookup, and the protected-server check happen before the local
# controller key is reused/generated. No mutating API call is made and no
# no wizard output file is saved.
./install-host.py wizard --dry-run --image 128

# Build a Debian-v2 hook in its own project, then let the Netcup wizard consume
# the resulting JSON bundle (the wizard remains provider-agnostic):
../debian-install-v2/debian-install-v2.py build-customscript \
  --config debian-v2.json --controller-ssh-placeholder > debian-v2-customscript.json
./install-host.py wizard --custom-script-file debian-v2-customscript.json

# A different reviewed config can be selected explicitly.
./install-host.py install --config target-host-<host>.jsonc
```

The wizard writes `target-host.<hostname>.jsonc` before its final install
confirmation so the exact request can be reviewed or reused. By default it
stores the file under the ignored
`scripts/netcup/artifacts/install-host/` directory; use `--out-dir DIR` to
choose another directory. The host-specific filename keeps separate targets
from overwriting one another. Non-interactive wizard runs require an explicit
`--image ID` or `--image newest`; `--yes` never chooses newest silently.
Interactive runs without `--yes` still offer the image picker. To install a
saved wizard request, pass its printed path to
`install --config FILE`; the `install` verb's `target-host.jsonc` default is
separate and is not inferred from the wizard output directory.
Wizard `--config PATH` is an output file path and is refused if it resolves
inside the source worktree. Use `--out-dir DIR` for a per-host output directory;
the default artifacts directory and `target-host.*.jsonc` names are ignored.
Existing Netcup account keys are persistent operator keys: choose `all`,
`none`, or a comma-separated selection, or repeat `--ssh-key-id`. The
installer never creates an account key. The separate local controller
identity is generated/reused for bootstrap monitoring and is never registered
in the Netcup account.

The generic controller-key policy defaults to local `retain`. The consumed
customScript owns any remote key cleanup. If its JSON bundle declares a
`completionMarker`, the Netcup monitor can wait for that marker before applying
`--local-controller-key remove`; without one, the local key is kept. The marker
must be written after the remote work it certifies has finished. A currently
generated debian-install-v2 bundle declares the fixed
`/var/lib/vbpub/customscript-complete` path as `completionMarker`,
independent of `state_dir`. The bundle's `attemptToken` is a replacement anchor,
not the attempt identity. Netcup materializes one fresh 32-hex token
immediately before every wizard or file-driven submission, substitutes it into
the generated launcher, and monitors with that token. A file with another
attempt's token is refused. A saved round-7 bundle uses the same token
replacement path, but only its token is replaced: its `completionMarker` remains
the legacy `<its-state_dir>/customscript_done` path, and monitoring follows that
legacy path rather than the current fixed path. The marker proves only that this
launch's outer customScript finished successfully, not that stage one or stage
two completed.
The separate in-guest `<state_dir>/stage1_done` is the stage-two unit's resume
condition. If monitoring finishes without observing the declared marker, the
command exits 1 and retains the local key for diagnosis. Ctrl-C during
monitoring is the same unobserved-marker failure: the task continues
server-side, but the command exits 1 unless no completion marker was declared.
If Netcup answers a submission with `409 server.lock.error`, an
attempt-token-bound install refuses to reattach to the existing task: Netcup's
task list does not persist the task's original attempt token, so monitoring it
with the rejected request's new token could falsely report a successful task as
unobserved. Before rerunning anything, query
`GET /api/v1/tasks?serverId=<server-id>&limit=50` -- the same task list used by
presence-only reattach -- and identify the running or most recently finished
image-install task for that server. Check its final state: if it is still
running, wait for it to finish; if it finished successfully, the host is already
installed and there is nothing to rerun; only if it failed and the host is
uninstalled should a new install be submitted. If either fact is not
established, do not resubmit. A presence-only marker has no attempt identity
and keeps the legacy best-effort reattach behavior.

Host/local policy (2x2): host `remove` + local `retain` (default), host `remove`
+ local `remove`, and host `retain` + local `retain` are valid. Host `retain` +
local `remove` is **rejected** (exit 2, before authentication): it would leave a
key on the host whose private half was deleted. Host retention is the
producer's setting (`retain_controller_ssh_key` / `RETAIN_CONTROLLER_SSH_KEY`
in debian-install-v2); install-host detects it from the submitted customScript
-- either `RETAIN_CONTROLLER_SSH_KEY=yes|no` or `"retain_controller_ssh_key"`
inside the embedded `VBPUB_CONFIG_EXTRA_JSON` bundle (the bundle value wins,
as in the bootstrap). When the host retains, an unset local choice defaults to
`retain`. Limitation: a customScript that is not shell-splittable or sets the
policy any other way is "not declared"; nothing is guessed, and the dry-run
summary then prints `not declared by the customScript` -- pass
`--local-controller-key` deliberately. The dry-run summary shows both settings.

If the dry-run looks correct, the file-driven install can be made
non-interactive:

```bash
./install-host.py install --config target-host.jsonc --yes
```

`--yes` skips confirmation, so use it only after reviewing the dry-run and
the selected customScript source.

For the guarded data-area-v2 reinstall of <host> and <host>, use
`pre-reinstall-export.py` for the allowlisted read-only evidence snapshot and
`pre-reinstall.py` for bundle/offline-plan validation, API and SSH identity
checks, an explicit image pin, and a logged dry-run or consented submit. The
operator commands and exact stale-payload quarantine list are in the
[consumer guide](CONSUMERS.md#guarded-data-area-v2-reinstall) and its
preflight rationale is in the [design guide](DESIGN-GUIDE.md#guarded-destructive-reinstall).

The wizard does not invent a customScript. Use `--custom-script-file` to
consume a plain command or a JSON bundle with `customScript` (and optionally
`completionMarker` plus `attemptToken`). A file-driven install never loads a
hidden recipe; it sends the one in the selected target file, if present. A file
with no customScript also does not create a temporary controller key.

To preview or repeat a gathered request explicitly, use the generated file:

```bash
./install-host.py install --config target-host.jsonc --dry-run
./install-host.py install --config target-host.jsonc --ssh-key-id 123
```

The `install` command validates that the config is a JSON/JSONC object with a
positive `serverId` (or a resolvable hostname), positive `imageFlavourId`, and
non-empty `diskName` before authenticating or generating any key. `sshKeyIds`
and `customScript` are intentionally optional. The deprecated `--payload FILE`
spelling remains an alias for `--config FILE`.

### Notifications

The installer supports one selected notification backend: `telegram`,
`mattermost`, or `none`. There is no backend unless a credential or `notify_backend` is configured (then notifications are off); when `notify_backend` is unset it is inferred from the one credential present (both present is a config error). The Debian wizard offers Mattermost first. `notify_host_label` is validated (`[A-Za-z0-9 ._:/-]`, max 64) and rejected otherwise. For the
public Mattermost deployment described by
[`voice-screen-share/mattermost-server/CONSUMER.md`](../../voice-screen-share/mattermost-server/CONSUMER.md), use
the producer's incoming-webhook secret in the local `.env`. The externally
reachable host is `mattermost.gstammtisch.dchive.de`:

```dotenv
NOTIFY_BACKEND=mattermost
MATTERMOST_WEBHOOK_URL=https://mattermost.example.test/hooks/REDACTED
```

From this checkout, the local secret file can provide the value without
committing it:

```bash
webhook_url=$(cat ../../voice-screen-share/mattermost-server/.ciu/secrets/installer_webhook_url)
sed -i 's/^NOTIFY_BACKEND=.*/NOTIFY_BACKEND=mattermost/' .env
sed -i "s#^MATTERMOST_WEBHOOK_URL=.*#MATTERMOST_WEBHOOK_URL=\"$webhook_url\"#" .env
```

Use the public Mattermost hostname in the webhook URL; an external Netcup VM
cannot use the Mattermost stack's internal Docker hostname. The webhook is
post-only and channel-bound, so this integration does not need a Mattermost
PAT or REST client. Notification settings belong in the customScript
producer's v2 JSON; `install-host.py` does not read or rewrite Telegram or
Mattermost values.

For Debian v2, build the bundle in that project and review its generated
`config` object and `customScript` before handing it to this tool:

```bash
../debian-install-v2/debian-install-v2.py build-customscript \
  --config debian-v2.json --controller-ssh-placeholder \
  > debian-v2-customscript.json
```

## Install workflow

Preview the reviewed file without mutating the Netcup account:

```bash
./install-host.py install --config target-host.jsonc --dry-run
```

Run the gather-and-install wizard and monitor the provider task:

```bash
./install-host.py wizard --monitor
```

`install` takes its target only from the payload; `NETCUP_SCP_API_SERVER_ID` is
ignored (it still selects the target for `wizard` and `configure`).
Use `install --config FILE` for a separately prepared complete payload. The
file-driven command monitors the task by default; `--no-monitor` returns after
task creation. To inspect or monitor a task after the installer has exited,
use the standalone task CLI. `show` fetches once; `watch` polls until the
provider reports a terminal state and exits 0 for `FINISHED`, 1 for `ERROR`,
`CANCELED` or `ROLLBACK` (the final-state line is printed either way). Bare invocation prints usage and performs
no credential or API work.

```bash
./monitor-task.py show TASK_UUID
./monitor-task.py show TASK_UUID --json
./monitor-task.py watch TASK_UUID
./monitor-task.py watch TASK_UUID --poll 2
```

`install-host.py attach` is the SSH-only counterpart for reconnecting to an
existing install and following its provider customScript output. It requires
`NETCUP_SCP_API_SSH_HOST` in `.env` or `--ssh-host`, makes no Netcup API calls,
and never creates a local key. It uses normal SSH identity discovery unless
you select an existing private key with `NETCUP_SCP_API_SSH_IDENTITY_FILE` or
`--ssh-identity-file`:

```bash
./install-host.py attach
```

The `attach` verb appears in `./install-host.py --help`; it replaces the
former `--attach-only` mode.

JSON output redacts response fields such as generated root passwords. The
explicit `--debug-raw` opt-out prints secret-bearing fields and request/response
diagnostics; it warns on stderr. `watch` progress also goes to stderr, so it
does not corrupt machine-readable output. Pressing Ctrl-C cancels cleanly.

During the interactive key step, existing Netcup account keys are listed.
Enter selects all, `none` selects no persistent account key, and a
comma-separated list selects specific entries. Choosing keys uses them without
registering a new account key. To pin an existing key in a direct payload run,
pass its ID (and repeat the option for multiple IDs):

```bash
python3 install-host.py install --config target-host.jsonc --ssh-key-id 123
```

The local `--ssh-identity-file` is a separate controller key used for
customScript access and monitoring. If it is omitted, an existing valid key whose
filename contains the selected hostname/nickname is reused first, including
older dated installer filenames; only then is a new key generated. An
explicit missing or invalid path is an error. `--ssh-key-id` refers only to a
key already registered in the Netcup account.

`install-host.py` with no arguments prints usage and performs no API or SSH
work. Its `wizard`, `configure`, and `install` commands are documented by
`install-host.py --help`. `scp-api.py` provides read-only account/server
inspection and explicitly gated reversible actions. Read-only resource commands
enumerate every server when no ID is supplied, because the SCP API exposes
image flavours, ISO images, disks, rescue status, snapshots, and ISO attachment
status below each server. Results from an account-wide query include the source
server ID/name. Use a server ID to inspect only one server; mutating actions
such as `detach`, `deactivate`, `create`, and `dryrun` are positional and still
require it. `servers` lists the account inventory; use `server-details SERVER_ID`
for one server's full record. `status` is the compact live view: it queries
server details and prints vname, hostname (or nickname), run state,
architecture, CPU count, RAM/disk in GiB, and an `ssh-connect` result. The
final multiline reverse-DNS column contains only the addresses from the detail
response's `ipv4Addresses` and `ipv6Addresses`; nested live interface data is
not merged into that inventory. Status uses at most four workers, preserves
server-table order, loads the key list once, and performs reverse-DNS lookups
concurrently without caching duplicate addresses. `ssh-connect` first does one
SSH service probe per address until one responds, with a 2-second default timeout, then probes
every recognizable private key in `~/.ssh` plus the configured
`install-host.toml` identity (without creating a key). Server-name, hostname,
and nickname matches in key filenames are tried first. It reports the names of
keys that authenticate, `no keys match`, `rejected`, or `no answer`. `no keys
match` means the SSH service answered but every tested key failed public-key
authentication. `rejected` means the SSH endpoint explicitly refused the
session; `no answer` means no advertised address responded. `no keys found`,
`no server IP`, and configuration/client errors are reported separately when
those are the actual local condition. Use `--ssh-timeout SECONDS` to override
the 2-second probe timeout.

An image flavour is a server-compatible reinstallable OS/image variant (for
example a Debian 13 UEFI amd64 image), not a VM template. ISO images are
bootable installer or recovery media. Useful first queries are:

```bash
./scp-api.py status
./scp-api.py servers
./scp-api.py server-details 799611
./scp-api.py imageflavours --filter debian
./scp-api.py iso-bootable --filter rescue
./scp-api.py iso-bootable 799611 --filter debian --json
./scp-api.py iso-attached
./scp-api.py disks
./scp-api.py snapshots
./scp-api.py tasks

# Explicit, confirmed actions:
./scp-api.py iso-attached 799611 detach
./scp-api.py attach-iso 799611 --iso-id 1234
./scp-api.py rescuesystem 799611 deactivate
./scp-api.py snapshots 799611 dryrun
./scp-api.py snapshots 799611 create --name before-upgrade
./scp-api.py snapshots 799611 delete before-upgrade --dry-run   # shows the target, deletes nothing
./scp-api.py snapshots 799611 delete before-upgrade
./scp-api.py snapshots 799611 revert before-upgrade --dry-run  # previews the disk restore
./scp-api.py snapshots 799611 revert before-upgrade            # confirmed restore
./scp-api.py boot-order 799611
./scp-api.py boot-order 799611 set HDD,CDROM,NETWORK
./scp-api.py tasks --state RUNNING --server-id 799611
./scp-api.py metrics 799611 cpu --hours 24
./scp-api.py guest-agent-status 799611
./scp-api.py firewall-policies
./scp-api.py user-iso
./scp-api.py firewall 799611 get
./scp-api.py firewall 799611 aa:bb:cc:dd:ee:ff set --user-policy-id 12 --active
./scp-api.py power off 799611
./scp-api.py power on 799611
./scp-api.py power cycle 799611
./scp-api.py power reset 799611
```

`--filter` is case-insensitive and searches every displayed non-id column (the
server name in the all-servers view, an ISO's architecture) plus a row's name,
alias, text and description. It never matches an id column (`id`, `serverId`), so `--filter 13` finds "Debian 13" and not every
row whose id happens to contain 13. Every `scp-api.py` verb supports `--help`; resource reads and
API actions support `--json` for machine-readable output. No short `-h` alias
is used, so the complete public spelling is visible in generated usage.

`attach-iso` changes the server's attached media and requires either an ISO ID
from `iso-bootable` or the name of an uploaded user ISO. `metrics` prints a
compact table (one row per series: min, avg, max, last over the window) and
`--json` returns the raw timestamped SCP data. The API spec states no units;
network is shown as B/s and network-packet as pkt/s (marked `*`, inferred from
the samples against the server's monthly traffic counters), cpu and disk are
shown as raw API numbers.

`snapshots SERVER_ID dryrun` asks whether a snapshot is possible. The live API
answers a JSON list: `[]` means possible and a non-empty list holds the blocking
reasons; the CLI also accepts an object or an empty body, and `--json` prints the
raw answer. Both `dryrun` and `create` need a disk (the API rejects a
create without one with HTTP 422 "Disk name cannot be blank"): the server's only
disk is used by default, `--disk-name NAME` selects one (required when the server
has several disks), and `--online` requests an online snapshot, which needs no
disk. `create` also takes `--description TEXT`. `snapshots SERVER_ID delete
SNAPSHOT_NAME` removes a snapshot (`DELETE /servers/{id}/snapshots/{name}`; the
API identifies a snapshot by its name, which `snapshots SERVER_ID` lists). It is
irreversible, so it honours the protected-server denylist, is confirmed (`--yes`
in a non-interactive run, else exit 2), and is refused with exit 2 when the name
is not in the server's snapshot list. `--dry-run` looks the snapshot up and shows
what would be deleted without sending the DELETE. The API answers a task; follow
it with `./monitor-task.py watch TASK_UUID`.

`snapshots SERVER_ID revert SNAPSHOT_NAME` restores the server's disk from the
named snapshot (`POST /servers/{id}/snapshots/{name}/revert`). It replaces the
current disk contents, so it requires an explicit server ID, an exact unique
name from the server's snapshot list, the protected-server guard, and
confirmation. Before submitting it checks for `PENDING`, `RUNNING`, and
`WAITING_FOR_CANCEL` tasks on that server and refuses if one is active.
`--dry-run` shows the selected snapshot without sending the restore request.
The API answers a task; follow it with `./monitor-task.py watch TASK_UUID`, then
inspect server state and boot health before relying on the restored system.
The server record's
`snapshotCount` can be higher than the list `snapshots` shows (live: count 1,
list `[]` on both test hosts); `GET /servers/{id}/snapshots` takes no paging
parameters in the spec, so this is a provider-side discrepancy, not a client
paging gap.

`boot-order SERVER_ID` prints the boot order from the server's live record and
`boot-order SERVER_ID set HDD,CDROM,NETWORK` replaces it (`PATCH
/api/v1/servers/{id}`, `bootorder`; confirmed, subject to the protected-server
denylist). `attach-iso --change-boot-device-to-cdrom` puts the CD-ROM first and
the provider does NOT put the previous order back when the ISO is detached
(live: HDD,CDROM,NETWORK became HDD,NETWORK,CDROM after attach and detach), so
that option prints the previous order and the exact `boot-order ... set`
command that restores it. The hint is a WARNING, so `--quiet` still shows it;
with `--json` it is also the `restore_command` field of the result. It is only
printed when every boot device name the API returned is HDD, CDROM or NETWORK.
When `boot-order set` is answered with a task (HTTP 202) it prints "boot order
change submitted (task UUID)" with a `monitor-task.py watch` hint, because the
change is not applied yet; `--json` emits the task.
`iso-attached SERVER_ID detach` refuses while the server has any PENDING,
RUNNING or WAITING_FOR_CANCEL task (the provider answered HTTP 500 to a detach
during a running attach); wait with `monitor-task.py watch TASK_UUID`. The check
fails closed: if `GET /tasks` errors, detach is refused. `--ignore-active-tasks`
skips the check (it prints a warning and the detach is still confirmed). The
check is check-then-act: a task can start between the check and the DELETE, so
it narrows the window but cannot close it.

Guest-side optical-drive eject is not equivalent to this provider API action.
On TrueNAS 27, Linux's `CDROMEJECT` ioctl returned success, but SCP continued
to report the user ISO as attached and the guest still saw its media. To detach
virtual media, call `iso-attached SERVER_ID detach`; do not use a guest `eject`
command as evidence that SCP removed the ISO. The guest can then reboot from
disk, subject to provider boot order and any pending `configChanged` state.
`snapshots ... --online` cannot be combined with `--disk-name` (exit 2; the
provider error is `online.diskselected`), and the provider may refuse online
snapshots on UEFI hosts (`online.uefi`). `snapshots SERVER_ID dryrun` renders the
spec's HTTP 400 as "snapshot not possible; blocking reasons: ..." with exit 1
(`--json` prints the raw reason list).
`tasks --limit 0` makes no request and prints "limit 0: nothing requested".
`monitor-task.py watch` never displays a progress percentage lower than one
already shown (the provider's estimate is not monotonic); `--debug` notes the
raw value.

Usage errors raised by a verb (a missing argument, an invalid task UUID) print
the one-line error and a hint, not the full help. Errors rejected by the shared
parser (for example a non-integer server id) still print the full help, and
every error is followed by the product banner line; both behaviours belong to
the shared cli-extended library.
`guest-agent-status` reports QEMU guest-agent availability; it is not an SSH
or bootstrap health check. Firewall `get`/`set` operates on one interface MAC:
if the server has exactly one interface, omit the MAC and the command resolves
it from live server details; multiple interfaces require an explicit MAC.
`set` replaces copied/user policy assignments and requires an explicit firewall
active state. `firewall-policies create` and `firewall-policies put` accept a
strictly validated `FirewallPolicySave` JSON object from `--policy-json` or
`--policy-file`; the API still decides provider-side semantic constraints.

### Read, create, and assign a firewall policy

Read the current assignment before changing it. With one interface the MAC is
optional; with several interfaces, obtain the MAC from `server-details` and
provide it explicitly:

```bash
./scp-api.py firewall 799611 get --consistency-check
./scp-api.py firewall 799611 aa:bb:cc:dd:ee:ff get --consistency-check
```

The following creates a policy that accepts SSH from two example addresses and
drops other SSH traffic, while leaving other traffic to the existing implicit
firewall rule. Replace the TEST-NET addresses with the real administrator
addresses:

```bash
POLICY_JSON=$(./scp-api.py firewall-policies create \
  --policy-file firewall-policy-examples/public-ssh-whitelist.json \
  --yes --json)
POLICY_ID=$(jq -r '.id // empty' <<<"$POLICY_JSON")
test -n "$POLICY_ID" || { echo "policy response had no id" >&2; exit 1; }
```

For an inline snippet, use the same validation and confirmation path:

```bash
./scp-api.py firewall-policies create --policy-json \
  '{"name":"ssh-whitelist","rules":[{"direction":"INGRESS","protocol":"TCP","action":"ACCEPT","sources":["198.51.100.10"],"destinationPorts":"22"},{"direction":"INGRESS","protocol":"TCP","action":"DROP","destinationPorts":"22"}]}'
```

To replace an existing policy definition, use its ID and a complete request
document. The input is validated before the API PUT is attempted:

```bash
./scp-api.py firewall-policies put 12 \
  --policy-file firewall-policy-examples/public-ssh-whitelist.json
```

Unknown fields, missing required rule fields, invalid enums, malformed IP
addresses, duplicate addresses, and invalid port/range syntax are rejected.
The API remains authoritative for account-specific semantic validation.

Before assignment, confirm the current `ingressImplicitRule` is
`ACCEPT_ALL`; otherwise the policy above will not keep unrelated public ports
open. Assignment replaces the complete policy list, so preserve any existing
copied/user policy IDs if they are still required. The command is confirmed
unless `--yes` is supplied:

```bash
./scp-api.py firewall-policies
./scp-api.py firewall 799611 get --consistency-check
./scp-api.py firewall 799611 set --user-policy-id "$POLICY_ID" --active
./scp-api.py tasks --state RUNNING --server-id 799611
```

Treat this as a lockout-sensitive change: keep a provider console/rescue path
available and test SSH from an allowed and a deliberately disallowed address.

### Upload a user ISO and boot it

User ISO storage is an SCP account API, not an `iso-bootable` server inventory.
List existing uploads, then upload a local ISO with a streaming PUT to the
presigned object-storage URL. The CLI never sends the SCP bearer token to that
URL:

```bash
./scp-api.py user-iso
./scp-api.py user-iso upload ./debian-custom-recovery.iso --yes
```

For a large image, use multipart upload. The CLI obtains one presigned URL
per part, checks every returned ETag, and completes the upload only after all
parts were uploaded:

```bash
./scp-api.py user-iso upload ./debian-custom-recovery.iso \
  --name debian-custom-recovery.iso --multipart --part-size-mib 64 --yes
```

Then attach and boot it. Keep the returned attach task UUID and wait for it to
reach `FINISHED` before cycling power:

```bash
export ISO_KEY=debian-custom-recovery.iso

# Use --json to retain the attach task UUID; wait for that task to report FINISHED.
./scp-api.py attach-iso 799611 --user-iso-name "$ISO_KEY" \
  --change-boot-device-to-cdrom --yes --json
# Then inspect the UUID returned above:
./scp-api.py tasks TASK_UUID --json
./scp-api.py power cycle 799611 --yes
```

For a large image, the API prepare response supplies an
`uploadId`; `user-iso upload --multipart` performs that flow. The local
`netcup-scp-openapi.json` is a refreshable snapshot of the API schema and
remains authoritative for the presigned-URL response. The boot-device option
requests CD-ROM as the next boot device. See the
[API reference and console access](README.md#scp-api-reference-and-console-access)
section for Netcup's canonical documentation URL and snapshot updater.

The sample policy files in
[`firewall-policy-examples/`](firewall-policy-examples/) cover SSH allow-lists,
public services with private admin ports, WireGuard management, and restricted
egress. The WireGuard example exposes only the outer UDP handshake and drops
other provider-level ingress; a guest `wg0` interface is not a separate SCP
NIC, so the guest firewall must enforce the actual `wg0`-only service rule.

## Runner hosts

[`runner/`](runner/README.md) holds the generic, reviewed scripts that turn an installed host into a parallel test runner
(account, Btrfs CoW area, checkout sync, detached jobs, gate tools and images, cockpit, R2 campaign supervisor).
Runner settings come from a gitignored `runner/runner.env`; cockpit socket paths and endpoint GIDs come from the
host-published endpoint record and fail by variable name when missing. The record is parsed as data and must be a
root-owned regular file without group or other write permission. The cockpit receives both cgprofile socket paths,
including `CGPROFILE_OBSERVER_SOCKET`, so observer lanes and inherited remote-gate jobs can resolve their endpoints;
the observer GID remains lane-scoped. The runner account must be uid 1003 (backlog NC-04). See the [runner endpoint
design](DESIGN-GUIDE.md#runner-cockpit-uses-the-host-endpoint-record) and [host setup
steps](CONSUMERS.md#runner-cockpit-endpoints). For the observed cut-over path on a reinstalled host without mdt
host-setup, including its prerequisites and rollback, see
[the runner host-without-host-setup recipe](runner/README.md#host-without-mdt-host-setup).

The repository also includes a controller-side host-satellite queue for
serial light lanes. Its host identities, SSH argv, provider checks, and lane
assignments come from a local ignored host table. See the [queue design
rationale](DESIGN-GUIDE.md#controller-side-host-satellite-queue) and the
[queue operating steps](runner/README.md#host-sat-queue-pause-flags).

## CustomScript source

The customScript producer is responsible for its remote URL, repository
branch, JSON configuration, notification credentials, and remote controller-key
policy. For Debian v2, use its `build-customscript` action and pass the JSON
bundle to `wizard --custom-script-file`, or copy the bundle's `customScript`
string into a reviewed `target-host.jsonc`. Netcup only validates the generic
controller-key marker and submits the resulting opaque command.

**Provider restart and `never_reboot` (LT-F-<host>-04).** Netcup's cloud-init
ends the customScript run with `Post-Script finished / restarting... / Poweroff
requested`, so the host is restarted after the script returns no matter what the
script's own reboot settings say. For debian-install-v2 this means
`never_reboot=true` cannot hold stage2 back on netcup: the enabled stage2 unit
runs automatically on the provider's restart (observed about a minute into that
boot) and the kernel installed by the stage1 upgrade is the one that boots.
`never_reboot` only stops the installer from scheduling its OWN reboot. See the
`never_reboot` section of `../debian-install-v2/README.md`.

**Key recipe check.** A debian-install-v2 customScript that sets
`retain_controller_ssh_key=true` but carries neither a `controller_ssh_pubkey` nor
the `{{CONTROLLER_SSH_PUBKEY}}` marker could never install a key; `build-customscript`
refuses to build it, and `install-host.py` refuses to send one that was built
elsewhere. Build with `--controller-ssh-placeholder`. Also note
`build-customscript` prints which branch and commit the host will fetch (default
`main`) and warns when the local checkout is on another branch; pass
`--repo-branch` to test unmerged code.

If the bundle declares `completionMarker`, the wizard carries it and any
`attemptToken` into task monitoring. For a generated debian-install-v2 command,
Netcup always materializes a new attempt token before submission; `attemptToken`
in the saved file is only the replacement anchor. For a file-driven target, put
the same marker metadata in the selected config file. A Debian-v2 marker without
an anchor is refused, and the metadata is consumed locally rather than sent in
the provider request. For a generic opaque producer, a token supplied in the
config binds the marker; marker metadata with no token keeps its documented
presence-only meaning. Example:

```bash
./install-host.py install --config target-host.jsonc
```

Add these fields to an otherwise complete target config:

```jsonc
{
  "completionMarker": "/var/lib/example/install-done",
  "attemptToken": "0123456789abcdef0123456789abcdef"
}
```

A token-bound marker certifies only that the producer's matching customScript
attempt completed; it is not a stage-two or full-install proof.
`attemptToken` may be omitted ONLY for a generic opaque producer, whose marker
then keeps its documented presence-only meaning. A **Debian-v2** marker is
always token-bound: omitting `attemptToken` there is refused at submission
(`install-host.py`, "a presence-only marker cannot certify this attempt"),
because such a marker must certify a specific installer attempt.

The rationale for this producer/consumer boundary is in
[`DESIGN-GUIDE.md`](DESIGN-GUIDE.md).

## Generic installer ISO workflow

`install-restore-iso.py install` handles a fresh install ISO. The installer ISO
must power the guest off after a successful installation. Netcup does not
report a guest OS reboot as an installation-complete event; a guest reboot can
continue booting the attached CD and repeat the installer. The command waits
for the guest to reach `RUNNING` and then power off, detaches the provider ISO
while the server is off, restores the boot order saved before the upload, and
only then powers on the installed disk. This prevents the next boot from
entering the installer again.

The TrueNAS unattended image supports this handoff with
`--post-install-action poweroff` and the kernel's `noeject` option. An ordinary
manual TrueNAS install or a third-party installer that only reboots does not
provide this completion signal; configure it to power off after success before
using the generic workflow.

This checks a provider-state transition, not guest installer output. A normal
reboot leaves the guest running and times out; if a brief reboot is observed as
off, the provider API gives no reason code and the handoff check could mistake
it for successful-install poweroff.

```bash
./install-restore-iso.py install 804027 \
  --iso ../../truenas/unchained/vanilla-iso-patcher/artifacts/TrueNAS-27-unattended-relaxed.iso \
  --state-file <temp-path> \
  --yes
```

After the poweroff handoff, the provider ISO is detached and the saved boot
order is restored before the installed disk is booted. By default, completion
means Netcup reports the disk boot as `RUNNING` with `configChanged=false`.
`--ready-url` and optional `--ready-text` add an application-specific HTTP
check, but are not needed for generic installs. For TrueNAS, use the UI or API
separately to verify the installed system and credentials.
Use the [consumer guide](CONSUMERS.md#install-from-a-generic-iso) for a
copyable command and the [design guide](DESIGN-GUIDE.md#generic-installer-iso-handoff)
for the provider completion signal.

## Unattended restore ISO workflow

[`install-restore-iso.py`](install-restore-iso.py) uses the shared SCP client
for `start`, `finish`, `recover`, and `status`. `start` hashes and uploads a local ISO,
saves the server's current boot order in a private checkpoint, attaches the
media, and power-cycles into the restore environment. Netcup task progress and
the guest's Mattermost restore progress are reported separately. `finish`
requires an explicit restore-complete assertion, detaches the provider ISO,
restores the saved boot order, performs a cold provider cycle, and verifies
root SSH plus the TrueNAS boot pool. The restore does not expand the captured
ZFS partition. If the ISO did not report completion, `recover --try-disk-boot`
performs the provider detach, saved boot order restore, cold cycle, and SSH/pool
check while keeping the checkpoint explicitly uncertified. See the
[consumer guide](CONSUMERS.md#restore-a-truenas-golden-disk) for exact commands
and the [design rationale](DESIGN-GUIDE.md#restore-iso-lifecycle) for the
restore handoff and recovery semantics.
