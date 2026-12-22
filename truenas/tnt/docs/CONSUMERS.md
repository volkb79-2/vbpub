# Using tnt

This guide shows pasteable multi-host config and commands for a vanilla TrueNAS v27 host. For the feature scope and its safety
choices, see the [design guide](DESIGN.md#1-goals-and-non-goals). The quick overview is in the [README](../README.md).
The v27 request shapes and the source revision they were checked against are in [API method evidence](API-METHODS-V27.md).

## Install from GitHub release assets

Download the wheel from a versioned GitHub Release `tnt-vX.Y.Z` (or the moving `tnt-latest`), along with a
`cli-extended>=0.4.0` wheel from that project's GitHub Releases. CMRU also maintains a moving `tnt-latest` release.
Keep both wheels in one directory. The pinned
`truenas_api_client` dependency is fetched from Git when pip installs tnt.

Install the shared CLI wheel first, then tnt with the TUI extra:

```bash
python -m pip install --no-index --find-links . 'cli-extended>=0.4.0'
python -m pip install './tnt-0.1.0-py3-none-any.whl[tui]'
```

For the scriptable CLI without Textual, remove `[tui]` from the wheel path in the second command. The TUI extra installs
`textual>=8.0`; runtime dependencies are declared in `pyproject.toml`. Release wheels are not published to PyPI.

## Configure multiple hosts

Copy both committed examples and protect each private file before entering credentials:

```sh
cp tnt.toml.example tnt.toml
cp tnt.secrets.toml.example tnt.secrets.toml
chmod 600 tnt.toml
chmod 600 tnt.secrets.toml
```

`tnt.toml` contains connection facts only. `tnt.secrets.toml` contains credentials with the same host names. Both must
be regular files owned by your user with exact mode `0600`; tnt refuses symlinks and checks the descriptors it reads.
Credentials in `tnt.toml` are rejected. Each secret entry records the exact `host_url` where that credential was
entered; tnt refuses to authenticate when it differs from the selected config host. This check matters when an
existing cwd `tnt.toml` falls back to an XDG secrets file with the same alias for another appliance. An older secret
entry without `host_url` is also refused until you replace the credential with `tnt hosts edit NAME --set-secret`.
The paired files use this schema:

```toml
schema_version = 1
default_host = "lab"

[hosts.lab]
url = "wss://truenas.example.invalid/api/current"
username = "admin"
auth = "api_key"
tls = "verify"
ssh_user = "admin"
ssh_key_files = ["/home/me/.ssh/id_ed25519"]
ssh_known_hosts = "/home/me/.ssh/known_hosts"
description = "Primary TrueNAS host"
tags = ["primary", "storage"]

[hosts.backup]
url = "wss://backup.example.invalid/api/current"
username = "operator"
auth = "password"
tls = "verify"
description = "Backup host"
```

Save credentials in the separate file:

```toml
schema_version = 1

[hosts.lab]
host_url = "wss://truenas.example.invalid/api/current"
api_key = "REPLACE_WITH_API_KEY"
# Or set api_key_file to an absolute path to a separate mode-0600 key file.

[hosts.backup]
host_url = "wss://backup.example.invalid/api/current"
password = "REPLACE_WITH_PASSWORD"
```

`auth` values are `api_key` and `password`; `tls` values are `verify` and `insecure`. Password auth uses the pinned
client's v27 `PASSWORD_PLAIN` login. API keys use its SCRAM flow. `api_key_file`, when used, is stored only in
`tnt.secrets.toml`; the referenced file must also be owned by you with exact mode `0600`. `ws://` is refused and TLS
verification is on by default. `tls = "insecure"` also requires `--insecure` per connection and explicit warning
acknowledgement when saved.

Config and secrets resolve independently: `--config PATH` or `--secrets PATH`, the matching `$TNT_CONFIG` or
`$TNT_SECRETS`, an existing file in the current directory, then `$XDG_CONFIG_HOME/tnt/` (or `~/.config/tnt/`). They
may live in different directories and pair by matching host name plus the exact endpoint binding in each secret entry.
Supply an explicit path or matching environment variable for whichever file is outside its default search locations.
If you change a host URL, rotate its credential in the same edit so the saved binding is updated:

```sh
tnt hosts edit lab --url wss://new-nas.example.invalid/api/current --set-secret
```

Set `default_host` to connect automatically. If it is unset
with multiple hosts, `tnt tui` opens the picker and CLI commands list available host names and ask for `--host NAME`.
A single host is selected automatically.

Manage the paired files through the CLI. Passwords and API keys are prompted with input hidden:

```sh
tnt hosts list
tnt hosts show lab
tnt hosts add staging --url wss://staging.example.invalid/api/current --username operator --auth api_key --make-default
tnt hosts edit staging --description "Staging system"
tnt hosts test staging --insecure
tnt hosts set-default lab
tnt hosts remove staging --confirm staging
```

The TUI picker shows host name, URL, description, and last status. Press `h` or use Jump (`Ctrl+P`) to switch hosts;
`w` reopens the selected host in the other write mode. Reads, action construction, plan probes, and applies run in
workers with a visible busy message. A switch invalidates its plans and cancels host work before closing the old
session; after five seconds without a drain, choose Keep waiting or Cancel switch. SSH user, key-file, and known-host
settings are private local paths and are not shown.

## Using the TUI

Start a session with a configured host:

```sh
tnt tui --host lab
```

The TrueNAS menu opens on the left and the current host, mode, and page appear above the content. Use Up/Down and Enter
to navigate, `Ctrl+N` to focus the menu, or `Ctrl+P` to open Jump and type a screen or action name. Press `?` for the
keyboard and mouse guide, `h` for the host picker, `r` to refresh, `s` for the configured interactive SSH hand-off,
and `q` to quit after host work drains. `Escape` returns focus to the menu or cancels the open dialog. In tables,
Up/Down select rows and Left/Right or Home/End inspect columns; Tab and Shift+Tab move between form fields and buttons.

Planned, conditional, and tnt-only menu entries are marked in text. Apps, Containers, Virtual Machines, KMIP, and
Enclosure are checked with read-only v27 probes for the selected host generation. Unsupported entries are hidden;
permission or response failures remain visible as unavailable and open without actions. Destructive plan dialogs show
the full target above the confirmation input; type it exactly as displayed. Below 48 columns or 12 rows, resize the terminal to continue.
When no host is configured, the picker focuses Add and disables actions that need a selected host; choose Quit to exit tnt.
See the [navigation and small-terminal design](DESIGN.md#tui-navigation-and-small-terminals).

## Interactive SSH hand-off

Configure an SSH user, one or more private identity files, and a known-hosts file in the selected `[hosts.NAME]` table.
Use absolute local paths. Identity files must be regular files owned by your user with no group/other permissions
(normally mode `0600`, or `0400`). The known-hosts file must be non-empty, regular, owned by your user, readable by you,
and not writable by group or others. Its path must use ordinary absolute path characters without spaces or SSH option
syntax characters.

Add the target's host key to that file from an independently trusted source before connecting. Do not use an
unverified key or rely on automatic key discovery. tnt never runs `ssh-keyscan` and never disables host-key checking.
For example, after verifying the fingerprint through your approved channel, configure:

```toml
schema_version = 1
default_host = "lab"

[hosts.lab]
url = "wss://nas.example.invalid/api/current"
username = "admin"
auth = "api_key"
tls = "verify"
ssh_user = "admin"
ssh_key_files = ["/home/me/.ssh/id_ed25519"]
ssh_known_hosts = "/home/me/.ssh/known_hosts"
```

Then start an interactive session from the CLI or TUI:

```sh
tnt ssh lab
tnt ssh --host lab
tnt tui --host lab  # press s, or choose “Open interactive SSH session” in the command palette
```

The CLI reads only `tnt.toml`; it does not need the paired API credential file. OpenSSH runs with `/dev/null` as its
configuration file, clears the built-in identity defaults, uses only the configured identity files and known-hosts
file, and disables global known-hosts, DNS host-key checks, agent use, and password authentication. The target hostname
comes from the host URL. The TUI is suspended around SSH and returns to its previous screen when the child process
exits; CLI exit status follows the SSH process. Only an interactive session is supported: `tnt ssh lab -- whoami` is
rejected and no remote-command mode is available. Paths are passed as argv values and are never displayed by tnt.

See the [SSH hand-off design](DESIGN.md#82-interactive-ssh-hand-off) for the pinned OpenSSH options and refusal rules.

## Check a host's v27 methods

After configuring the hosts, make one authenticated connection to compare the selected host's WebSocket method list with
tnt's exact v27 adapter manifest:

```sh
tnt doctor --online --host lab
```

The doctor result includes missing manifest methods grouped by feature. A listed gap means workflows that need one of
those methods are unavailable on that host; check the role requirements separately because method presence does not
grant the authenticated user permission to call it. See the [capability-check design](DESIGN.md#23-version-adapters-and-the-method-manifest)
and the [verified v27 contract](API-METHODS-V27.md#v27-adapter-contract).

## Read-only overview and jobs

Use these commands to collect the current v27 overview as JSON. Jobs pages default to 200 rows; `--limit` accepts
1–10000 and `--offset` is zero-based. A full page is marked possibly-more because the API pages are volatile and do not
form an atomic snapshot. In JSON, `rows` and `possibly_more` cover the remote page only. The first page also includes up
to 200 recent process-local job records in `local_jobs`; `local_jobs_possibly_more` marks a truncated local ledger. Later
pages return an empty `local_jobs` list. A remote row with a matching local record includes it in `local`.

```sh
tnt dashboard --host lab --json
tnt alerts list --host lab --json
tnt jobs list --host lab --limit 200 --offset 0 --json
tnt jobs list --host lab --limit 200 --offset 200 --json
tnt services --host lab --json
tnt storage health --host lab --json
tnt storage pools --host lab --json
tnt tui --host lab
```

Dashboard CPU and memory are one bounded hour of historical graph data, not live percentages. A missing reporting role
or graph is represented as unavailable; missing pool/disk values stay `null` or Unknown. The v27 RC.1 host returned
reporting samples as ordered numeric arrays (`[timestamp, series…]`); TnT preserves those rows in JSON and the TUI.
Dashboard uptime seconds remain a finite non-negative number and may be fractional. Jobs shows host-wide scope
only after `auth.me` confirms `FULL_ADMIN`; otherwise TrueNAS limits the list to jobs visible to the authenticated
session. The TUI Jobs screen has Previous/Next page controls. Use `/` to focus search, `r` to refresh, `c` to copy
visible rows, `?` for the key guide, or its Help button for view controls. Dashboard polls every 30 seconds, Jobs every 5 seconds, and Alerts, Services, and
Storage every 60 seconds. Refreshes do not overlap; on failure the TUI retains the last successful sample and shows a
credential-scrubbed error. Services has no start/stop controls. The full v27 methods, role requirements, schemas, and
unknown states are in [API method evidence](API-METHODS-V27.md#read-view-contracts-implemented-against-the-verified-v27-reference);
Dashboard JSON preserves v27 `system.info.uptime_seconds` as a finite, non-negative number; fractional seconds are
valid. The job and view design is in [DESIGN.md](DESIGN.md#non-blocking-jobs-and-core-read-views).

## Run the core workflows

Every command accepts `--host NAME`, `--config PATH`, and `--json` where it returns data. Add `--allow-write` to
apply a planned mutation. Destructive operations also need `--confirm` with the exact target shown in the plan.

```sh
tnt dataset list --host lab --json
tnt dataset show tank/home --host lab --json
tnt dataset create tank/home --host lab --type filesystem --compression LZ4 --allow-write
tnt dataset create tank/archive --host lab --type zvol --volsize 10737418240 --allow-write
tnt dataset update tank/home --host lab --readonly ON --allow-write
tnt dataset delete tank/archive --host lab --recursive --allow-write --confirm tank/archive
tnt snapshot list tank/home --host lab --json
tnt snapshot create tank/home before-maintenance --host lab --allow-write
tnt snapshot hold tank/home@before-maintenance --host lab --allow-write
tnt snapshot release tank/home@before-maintenance --host lab --allow-write
tnt snapshot rollback tank/home@before-maintenance --host lab --allow-write --confirm tank/home@before-maintenance
tnt snapshot clone tank/home@before-maintenance tank/recovered --host lab --allow-write
tnt snapshot delete tank/home@before-maintenance --host lab --allow-write --confirm tank/home@before-maintenance
tnt container list --host lab --json
tnt container show web --host lab --json
tnt container create web --host lab --image alpine:3.24:amd64:default --image-version 20261016_13:00 --pool tank --no-autostart --allow-write
tnt container update web --host lab --cpuset 0-1 --autostart --allow-write
tnt container start web --host lab --allow-write
tnt container stop web --host lab --allow-write --confirm web
tnt container restart web --host lab --allow-write --confirm web
tnt container delete web --host lab --allow-write --confirm web
tnt vm list --host lab --json
tnt vm create guest --host lab --memory 2048 --vcpus 2 --disk-zvol tank/guests/guest --disk-size 10737418240 --allow-write
tnt vm device add guest --host lab --type iso --path /mnt/tank/install.iso --allow-write
tnt vm device add guest --host lab --type nic --attach br0 --allow-write
tnt vm update guest --host lab --memory 4096 --vcpus 4 --no-autostart --allow-write
tnt vm start guest --host lab --allow-write
tnt vm stop guest --host lab --allow-write --confirm guest
tnt vm poweroff guest --host lab --allow-write --confirm guest
tnt vm suspend guest --host lab --allow-write
tnt vm resume guest --host lab --allow-write
tnt vm console guest --host lab --json
tnt vm delete guest --host lab --allow-write --confirm guest
tnt user list --host lab --json
tnt user create deploy "Deployment account" --host lab --group 1001 --password-disabled --allow-write
tnt user update deploy --host lab --full-name "Deployment service" --allow-write
tnt user update operator --host lab --shell /bin/sh --allow-write --confirm-self --confirm operator
tnt user access deploy --host lab --groups 1001,1002 --allow-write --confirm deploy
tnt user ssh-key set deploy --host lab --file ~/.ssh/id_ed25519.pub --add --allow-write
tnt user ssh-key set deploy --host lab --file ~/.ssh/id_ed25519.pub --allow-write
tnt user ssh-key remove deploy --host lab --allow-write
tnt user password deploy --host lab --password-file ~/.config/tnt/deploy-password --allow-write
tnt user delete deploy --host lab --allow-write --confirm deploy
tnt tui --host lab
tnt tui --host lab --allow-write
```

Vanilla v27 accepts VM names made only of ASCII letters and digits. TnT refuses other names before sending a create
request. Containers have no v27 restart RPC: restart is a typed, destructive stop/start plan. Stop enables the
`force_after_timeout` fallback and verifies `container.get_instance` reports `STOPPED` before a restart continues; see
the [lifecycle design](DESIGN.md#vm-and-container-lifecycle-contracts).

### VM disk-image import

Stage a cloud image or ISO only after placing its matching `.sha256` beside the
file in the repository `iso` or `vm-images` folder. `files put` verifies the
digest and streams through `filesystem.put`; it never overwrites a remote file.
Where the host lists the optional conversion methods, import a stopped VM's
NAS-side disk image into a new zvol:

```sh
tnt files put debian-13-genericcloud-amd64.qcow2 /mnt/tank/images --host lab --allow-write
tnt vm disk-image-size /mnt/tank/images/debian-13-genericcloud-amd64.qcow2 --host lab
tnt vm disk-import guest --host lab \
  --source /mnt/tank/images/debian-13-genericcloud-amd64.qcow2 \
  --zvol tank/vms/guest-root --size auto --allow-write
```

Import plans require a stopped VM with autostart off, refuse boot-pool
targets, and check the exact zvol name unused before planning and before
creation. A failed conversion keeps the image, device, and zvol and explicitly
says not to start the VM; cleanup is operator-owned. Vanilla v27 hosts that do
not list `vm.device.virtual_size` or `vm.device.convert` refuse import with the
capability message rather than presenting the workflow.

### Shares

List both protocols independently. Create payloads use v27 field names; the host path must already exist. SMB's
`purpose` accepts `DEFAULT_SHARE`, `LEGACY_SHARE`, `TIMEMACHINE_SHARE`, `MULTIPROTOCOL_SHARE`, `TIME_LOCKED_SHARE`,
`PRIVATE_DATASETS_SHARE`, `VEEAM_REPOSITORY_SHARE`, or `FCP_SHARE`. Guest access is available only with
`LEGACY_SHARE`; the default share options accept `hostsallow` and `hostsdeny`.

```sh
tnt share smb list --host lab --json
tnt share smb show team --host lab --json
cat > smb-share.json <<'JSON'
{"name":"team","path":"/mnt/tank/team","purpose":"DEFAULT_SHARE","enabled":true,"readonly":false,
 "comment":"Team files","options":{"hostsallow":["10.0.0.0/8"],"hostsdeny":[]}}
JSON
tnt share smb create --host lab --file smb-share.json --allow-write --dry-run
tnt share nfs list --host lab --json
cat > nfs-share.json <<'JSON'
{"path":"/mnt/tank/export","networks":["10.0.0.0/8"],"hosts":[],"maproot_user":"root",
 "security":["SYS"],"ro":true}
JSON
tnt share nfs create --host lab --file nfs-share.json --allow-write
tnt share smb delete team --host lab --allow-write --confirm team
```

Share deletion removes only the share record and leaves files intact. Creation uses remote `filesystem.stat`, refuses
paths that do not exist, and rejects `/mnt/boot-pool` paths. The share form follows the same plan/apply and drift-check
flow as other writes. See [share safety decisions](DESIGN.md#shares) and the [v27 method signatures](API-METHODS-V27.md#workflows).

### Data Protection tasks

Periodic snapshot tasks require a dataset, cron schedule, retention, and a v27 naming schema. Snapshot runs add
snapshots; deletion removes only the scheduled task. The v27 reference labels `pool.snapshottask.run` as a job, but
vanilla 27.0.0-RC.1 returned `null` through the pinned client and created the snapshot before the call returned; verify
the result with the snapshot list. Replication run plans identify source and target before apply.
Cloud-sync credential records and encryption values are masked in both clients. The task name is the replication
`name` or cloud-sync `description`; snapshot task actions use its numeric ID.

```sh
tnt task snapshot list --host lab --json
cat > snapshot-task.json <<'JSON'
{"dataset":"tank/home","schedule":{"minute":"00","hour":"02","dom":"*","month":"*","dow":"*"},
 "lifetime_value":14,"lifetime_unit":"DAY","naming_schema":"daily-%Y-%m-%d_%H-%M","enabled":true}
JSON
tnt task snapshot create --host lab --file snapshot-task.json --allow-write
tnt task snapshot run 1 --host lab --allow-write
tnt task snapshot disable 1 --host lab --allow-write
tnt task snapshot delete 1 --host lab --allow-write --confirm 'tank/home [1]'
tnt task replication list --host lab --json
tnt task replication show nightly --host lab --json
tnt task replication run nightly --host lab --allow-write --confirm nightly
tnt task replication disable nightly --host lab --allow-write
tnt task cloudsync list --host lab --json
tnt task cloudsync run offsite-copy --host lab --allow-write --confirm offsite-copy
```

For snapshot task retention, `lifetime_unit` is one of `HOUR`, `DAY`, `WEEK`, `MONTH`, or `YEAR`. Replication task
run-now is typed-confirmed because a configured `allow_from_scratch` task may remove destination snapshots. Cloud sync
`transfer_mode` accepts `SYNC`, `COPY`, or `MOVE`; `MOVE` removes the local source after transfer and is called out in
the confirmation plan. Replication `direction` is `PUSH` or `PULL`, and `transport` is `SSH`, `SSH+NETCAT`, or `LOCAL`.
See the [task safety decisions](DESIGN.md#data-protection-tasks) and [v27 API schemas](API-METHODS-V27.md#workflows).

### Storage Pools and scrub schedules

`tnt storage pools` and Storage > Pools in the TUI are read-only. The bounded pool query shows pool health, space,
scan state, and vdev topology. Use the ID reported there in scrub schedule JSON. Scrub schedule create and update use
v27 fields only; delete requires typing the exact pool name and schedule ID. Run-now submits a tracked full-scrub job.
The middleware can still return successfully without starting when a pool-state validation changes after preflight, so
the displayed job result is not proof that a scan was observed.

```sh
tnt storage pools --host lab --json
tnt task scrub list --host lab --json
cat > scrub-schedule.json <<'JSON'
{"pool":1,"threshold":35,"description":"Regular integrity scan",
 "schedule":{"minute":"00","hour":"03","dom":"*","month":"*","dow":"7"},"enabled":true}
JSON
tnt task scrub create --host lab --file scrub-schedule.json --allow-write
cat > scrub-update.json <<'JSON'
{"threshold":14,"enabled":true}
JSON
tnt task scrub update 1 --host lab --file scrub-update.json --allow-write
tnt task scrub run 1 --host lab --allow-write
tnt task scrub pause 1 --host lab --allow-write     # only while the pool's scrub is running
tnt task scrub cancel 1 --host lab --allow-write
tnt task scrub delete 1 --host lab --allow-write --confirm 'tank scrub schedule [1]'
```

Replace the example pool and schedule IDs with the values returned by the read commands. The schedule pool ID must
resolve to a data pool; boot-pool schedules are refused. Vanilla v27 has no SMART test-task method, so there is no
SMART task command or screen. The signatures and validation behavior are in
[API method evidence](API-METHODS-V27.md#pool-scrub-tasks-and-conditional-menu-probes); the design choices are in
[DESIGN.md](DESIGN.md#data-protection-tasks).

### Network status

Inspect active addresses, interface configuration, installed routes, DNS nameservers, and default gateways with the
read-only network view:

```sh
tnt network show --host lab
tnt network show --host lab --json > network-status.json
tnt tui --host lab  # choose System > Network
```

This screen does not edit interface or resolver configuration. The JSON includes `interfaces`, `addresses`, `routes`,
`dns`, and `default_gateways`; a response that omits required summary fields is an error, not an empty status. See the
[network view design](DESIGN.md#network-status) and [v27 read signatures](API-METHODS-V27.md#network-status).

### Apps

List installed apps and their running state, installed version, and upgrade availability. App IDs are the values passed
to v27 app lifecycle methods:

```sh
tnt app list --host lab --json
tnt app show demo --host lab --json
tnt app start demo --host lab --allow-write --dry-run
tnt app stop demo --host lab --allow-write --confirm demo
tnt app restart demo --host lab --allow-write --confirm demo
tnt app uninstall demo --host lab --allow-write --confirm demo
tnt app uninstall demo --host lab --allow-write --delete-data-volumes --confirm demo
```

Stop and restart are destructive and require typing the exact app ID. Restart is an ordered `app.stop` then `app.start`
pair. Uninstall also requires typing the exact app ID; it preserves data volumes by default. The final example
explicitly opts into deleting TrueNAS-managed app volumes.
See the [Apps design decisions](DESIGN.md#apps) and [v27 app schemas](API-METHODS-V27.md#apps).

### Audit

Audit results are read-only and paginated. `--since` is inclusive, `--until` is exclusive, and both accept
ISO-8601 timestamps with an explicit UTC offset. Use `--offset` to request the next page:

```sh
tnt audit --host lab --service MIDDLEWARE --since 2026-10-27T00:00:00Z \
  --until 2026-10-29T00:00:00Z --user admin --event USER_LOGIN --limit 100 --offset 0 --json
tnt audit --host lab --service MIDDLEWARE --limit 100 --offset 100 --json
tnt tui --host lab  # choose System > Audit, set filters, then Refresh/Older/Newer
```

`--service` is one of `MIDDLEWARE`, `S3`, `SMB`, `SUDO`, or `SYSTEM`; one service is queried per request. The viewer
scrubs known secret keys and inline secret patterns from event data before output. v27 does not expose a generic
middleware or syslog tail method. See the [Audit design](DESIGN.md#audit) and [v27 audit schema](API-METHODS-V27.md#audit).

### API Keys

List and rename keys without exposing the stored SCRAM verifier fields. The CLI can display the one-time key only in
non-JSON terminal output. TUI creation requires an absolute output path and writes directly to a new mode-0600 file;
the raw value never appears on screen. Pass `--write-key` for CLI file output. The TUI updates the paired secrets path
for the selected host when it uses API-key auth. A password-authenticated host must be changed to `api_key` auth in
the host editor before tnt can use the new key:

```sh
tnt apikey list --host lab --json
tnt apikey create deploy-key deploy --host lab --expires-at 2027-01-01T00:00:00Z \
  --allow-write --write-key /home/me/.config/tnt/deploy.key
tnt apikey rename 4 automation --host lab --allow-write
tnt apikey revoke 4 --host lab --allow-write --confirm deploy-key
tnt hosts edit lab --api-key-file /home/me/.config/tnt/deploy.key
```

Do not pass the raw key as a command argument or paste it into shell history. v27 exposes no separate revoke method;
`apikey revoke` uses `api_key.delete`, which removes and invalidates the key record, and requires typing its current name.
The web UI places “My API Keys” in the account menu; tnt puts it under Credentials to make it available in the navigation
tree. See the [API key design](DESIGN.md#api-keys) and [v27 signatures](API-METHODS-V27.md#api-keys).

### System actions

Check updates and available profiles first. The check matches an update-status candidate to exactly one train and
shows its release notes. `profiles` reports the current profile ID and choices; each choice has a profile ID, a
separate display name, and an availability flag. Select only an available profile ID. Profile IDs are not update
trains; after selection, check again to see the candidate train and version TrueNAS offers. `versions` lists exact
train/version pairs across all update trains. Download and apply each require a separate plan and the exact target
version as typed confirmation. Pass `--train TRAIN_FROM_VERSIONS` to bind a version from another train; without it,
download/apply use the update-check candidate. `update.run` sets `reboot=false` and tracks its job; reboot remains a
separate host action:

```sh
tnt system update check --host lab --json
tnt system update profiles --host lab --json
tnt system update versions --host lab --json
tnt system update select PROFILE_FROM_PROFILES --host lab --allow-write \
  --confirm PROFILE_FROM_PROFILES
tnt system update check --host lab --json  # recheck after changing the profile
tnt system update download VERSION_FROM_CHECK --host lab --allow-write \
  --confirm VERSION_FROM_CHECK
tnt system update apply VERSION_FROM_CHECK --host lab --allow-write \
  --confirm VERSION_FROM_CHECK
tnt system reboot --host lab --allow-write --confirm HOST_NAME_FROM_PLAN \
  --wait --expect-version VERSION_FROM_CHECK
tnt system verify --host lab --json
```

Replace placeholders with exact values from `profiles`, `check`, and the rendered reboot plan. For selection, use the
`profile` key from an available `profiles` entry, not its display name or the target train. `download` is an explicit
preparation step; apply can also fetch a candidate that is not already cached. Before selecting a profile,
downloading, applying, rebooting, or shutting down, tnt requires `FULL_ADMIN` so it can inspect all active jobs. Each
plan shows jobs, running VM/container names, and active SMB-session count. Running jobs block the action unless
`--force-with-jobs` is supplied; exact typed confirmation remains required. Reboot and shutdown accept an optional
0–86400 second delay:

To use a version listed on a train other than the check candidate, bind both values from `versions` explicitly:

```sh
tnt system update download VERSION_FROM_VERSIONS --train TRAIN_FROM_VERSIONS --host lab --allow-write \
  --confirm VERSION_FROM_VERSIONS
tnt system update apply VERSION_FROM_VERSIONS --train TRAIN_FROM_VERSIONS --host lab --allow-write \
  --confirm VERSION_FROM_VERSIONS
```

```sh
tnt system reboot --host lab --delay 60 --allow-write --confirm HOST_NAME_FROM_PLAN --wait
tnt system shutdown --host lab --allow-write --confirm HOST_NAME_FROM_PLAN
tnt system reboot --host lab --force-with-jobs --allow-write --confirm HOST_NAME_FROM_PLAN
tnt tui --host lab  # System > Update shows profile IDs separately from update trains
```

`--wait` is valid only for reboot. It uses fresh read-only sessions and never resubmits the reboot request. Retries
are bounded and retry only connection failures; authentication and schema failures stop immediately. Success requires
READY, a new boot ID, and the expected version; `--expect-version` also requires a changed active boot environment.
Without `--wait`, run `tnt system verify` after the host returns. v28 is supported only by the restricted read-only
verification surface, which exposes version, readiness, boot ID, active boot environment, and acceptance dataset /
snapshot readback. It does not expose writes. Do not start a system action outside an approved maintenance window.

### Live update-survival acceptance

The registered `live-update` lane runs the same tnt plan/apply and job paths against one explicitly selected host.
It creates a uniquely named dataset under the selected non-boot data pool and a matching snapshot, then prints a
canonical API-record dump plus SHA-256 before updating. After reboot it reads the same identity records through tnt
and compares the dump and digest. The fixture is API-visible dataset/snapshot metadata, not a file-byte hash. The test
also verifies tnt refuses a fixture under `boot-pool`; it does not weaken the boot-pool guard.

Configure the host and secrets as mode-0600 files outside the checkout. Mount their physical host directory into the
tester path with `RUN_GATE_EXTRA_MOUNTS`; both paths must match the forwarded `TNT_CONFIG` and `TNT_SECRETS` values.
The gate runs inside `tester-unified`. These example assignments select the lane and show the common inputs:

```bash
export TNT_CONFIG=/private/scratch/tnt/tnt.toml
export TNT_SECRETS=/private/scratch/tnt/tnt.secrets.toml
export RUN_GATE_EXTRA_MOUNTS=/private/scratch/tnt=/private/scratch/tnt
export TNT_LIVE=1
export TNT_LIVE_PROFILE=lab
export TNT_LIVE_POOL=tank
export TNT_LIVE_ALLOW_SYSTEM=1
```

Run these phases in order against a disposable test host. Resolve the source version from `system verify`, the target
profile ID from `system update profiles`, and the exact train/version pair from `system update versions`. The lane
selects the requested available profile through a typed tnt plan if needed, then verifies the exact pair is still
available before it creates a fixture. Serialize every connection to the host, including the patch pre-steps, with
an operator-chosen lock file (`TNT_LIVE_HOST_LOCK` names its absolute path; keep it outside the repository):

```bash
export TNT_LIVE_UPDATE_PHASE=vanilla-v27
export TNT_LIVE_UPDATE_SOURCE_VERSION='<exact vanilla v27 source version>'
export TNT_LIVE_UPDATE_TARGET_PROFILE='<available profile ID, such as DEVELOPER>'
export TNT_LIVE_UPDATE_TARGET_TRAIN='<available v27 nightly train>'
export TNT_LIVE_UPDATE_TARGET_VERSION='<exact v27 nightly version from system update versions>'
flock -w 3600 "$TNT_LIVE_HOST_LOCK" run-gate live-update
```

Next, install the v27 patch using the existing `truenas/unchained/boot-pool-patch` CLI's `live-v27-patch` lane and its
documented install or `reapply-after-update` action. Do not reproduce the patch. The fresh install refuses a host
with an existing `boot-disk-data` pool, `boot-pool/user-data` root, patch marker, container, or VM; use the
companion's recovery action only when its exact stale-record guards apply. Run that command under the same `flock`
lock. Then select the v28 train/version from tnt's update check and run the guarded tnt update phase:

```bash
export TNT_LIVE_UPDATE_PHASE=patched-v27
export TNT_LIVE_UPDATE_SOURCE_VERSION='<exact patched v27 version>'
export TNT_LIVE_UPDATE_TARGET_PROFILE='<available profile ID, such as DEVELOPER>'
export TNT_LIVE_UPDATE_TARGET_TRAIN='<available v28 train>'
export TNT_LIVE_UPDATE_TARGET_VERSION='<exact v28 nightly version from system update versions>'
flock -w 3600 "$TNT_LIVE_HOST_LOCK" run-gate live-update
```

After tnt verifies the v28 boot, use the companion patch CLI's documented `live-v28-patch` install/replace action,
again under the lock. Copy the dataset, snapshot, and `canonical_sha256` printed by the `patched-v27` run into the
read-only v28 verification phase:

```bash
export TNT_LIVE_UPDATE_PHASE=patched-v28
export TNT_LIVE_UPDATE_TARGET_VERSION='<exact patched v28 version>'
export TNT_LIVE_UPDATE_DATASET='<dataset printed by patched-v27>'
export TNT_LIVE_UPDATE_SNAPSHOT='<snapshot printed by patched-v27>'
export TNT_LIVE_UPDATE_CANONICAL_SHA256='<SHA-256 printed by patched-v27>'
flock -w 3600 "$TNT_LIVE_HOST_LOCK" run-gate live-update
```

The companion patch consumer instructions are maintained in the `truenas-restore-iso` worktree at
`truenas/unchained/boot-pool-patch/docs/CONSUMERS.md`; its patch operation remains outside tnt. Keep the gate output for
the three phases. The lane intentionally leaves its namespaced data-pool fixtures for inspection; the approved
pristine-snapshot restore can remove them after acceptance. Full inputs and report fields are in
[live-test details](LIVE-TESTING.md#update-survival-acceptance).

Configuration export writes a new local `.tar` file with mode `0600`. It includes the TrueNAS secret seed. The
destination directory must already exist and an existing file is never overwritten. The optional root authorized-keys
file is sensitive too. The export plan stays bound to the selected host while ignoring changing uptime/load readings;
the design guide explains the [plan drift comparison](DESIGN.md#system-actions).

```sh
tnt system config-export /home/me/truenas-config.tar --host lab --allow-write
tnt system config-export /home/me/truenas-config-with-ssh.tar --host lab \
  --include-root-authorized-keys --allow-write
tnt tui --host lab  # System > General Settings
```

Store the export as a credential. See [system action decisions](DESIGN.md#system-actions) and the
[verified v27 methods](API-METHODS-V27.md#system-actions).

Use `--file spec.json` for fields beyond a workflow's minimal create options. Passwords are entered through a no-echo
prompt or `--password-file`, never a command-line argument. User SSH keys are loaded from a public-key file or
validated public-key text; private keys are not accepted or printed.

The dataset CLI kind is `filesystem` or `zvol`, which map to v27 API `type` values `FILESYSTEM` and `VOLUME` when
you use a JSON `--file`; readonly values are `ON`, `OFF`, or `INHERIT`. The compact VM
device option accepts `disk`, `iso`, or `nic`; a schema-complete device JSON file uses v27 device types `DISK`,
`CDROM`, `NIC`, `DISPLAY`, `PCI`, `RAW`, or `USB`. Destructive actions show their exact call plan and ask for the
full target via `--confirm`. Password changes to another account are planned writes; changing the current login
account also needs `--confirm-self` and typed confirmation. Built-in users cannot be deleted. Add `--builtin` only
when intentionally editing a built-in user; it never enables deletion.

User `update` accepts only basic `full_name`, `shell`, and `home` fields. Changing the current login user's `shell` or
`home` requires both `--confirm-self` and typed `--confirm USER`; `auth.me` is bound into the plan and checked again
before apply. Use `user access` for primary or supplementary
groups and for `--password-disabled` / `--password-enabled`, `--locked` / `--unlocked`, or `--ssh-password-enabled` /
`--ssh-password-disabled`. It always asks you to type the target username. Changing the current login account also
requires `--confirm-self`; tnt binds `auth.me` into the plan and checks it again before apply. Built-in, immutable,
root, and admin accounts are refused. `random_password` and username rename are refused by both user update paths.
Current-user password and SSH-key changes also require `--confirm-self` and typed username confirmation.

For VM creation, v27 requires two stages: tnt first reviews `vm.create`, then resolves the new VM ID and displays a
separate exact `vm.device.create` plan for each disk, ISO, or NIC before applying that call. A later device failure
may leave the VM record and any earlier device in place; inspect it before retrying. In the TUI, enter the `disk_zvol`
and `disk_size` values in the VM create action data; `iso` and `nic_attach` are optional. Each generated device call
gets its own plan review.

Each non-read plan is checked recursively for boot-pool names and paths, wherever they occur in its payload. Pool
references in mapping fields such as `pool`, `poolId`, `pool_ids`, and `pools` must resolve to a listed pool; unknown,
null, numeric-string, list, and nested mapping references are refused. VM/container stop, dataset and snapshot removal,
snapshot rollback, app stop/restart, user deletion, current-login shell/home changes, and a password reset of the current login account are destructive operations and
show their typed confirmation target before apply. Other user password changes are planned writes. v27 has no direct
container restart RPC; tnt's restart plan calls stop then start and needs the same typed target confirmation as stop.
Container list adds current
CPU/memory usage from v27's `container.metrics` event source, with a bounded 2.5 second wait and an explicit status
when no sample arrives; update changes autostart and CPU affinity. The v27 CRUD record exposes CPU affinity as
`cpuset`, but not the current image, CPU-count setting, or configured memory limit; JSON and TUI output identify these
unavailable fields. VM console info includes configured display bind/port endpoints and the v27 web display URI when
available, without embedding a VNC client. Use the TUI command palette (`ctrl+p`) to open each implemented workflow
and plan actions.

## Run the test gates

From `truenas/tnt`, run the full suite and the focused terminal suite through Run-Gate:

```sh
run-gate r0-r1
run-gate ux-focused
```

Both lanes use `tester-unified`; neither contacts a TrueNAS host. That image installs `tmux`, which the real-terminal
tests require. A missing `tmux` fails the registered R0/R1, UX, and R2 lanes. On a developer's own local workstation
outside the devcontainer cockpit, an inner-loop run may skip only the tmux cases when `tmux` cannot be installed:

```sh
export TNT_TEST_ALLOW_MISSING_TMUX_FOR_LOCAL_DEV=1
```

Use this opt-out only for local development. Registered Run-Gate commands disable it, so it cannot turn a missing
tester-image dependency into a passing lane. The [design guide](DESIGN.md#9-test-strategy) explains why tmux is
mandatory for gate evidence; the [README test summary](../README.md#tests) lists the covered suites.

## Explicit live lane

The default pytest config deselects tests marked `live`; `tests/test_live_lane_config.py` asserts that registration and
default exclusion remain in place. The live test never skips. If selected, it fails unless `TNT_LIVE=1`, the host named
by `TNT_LIVE_PROFILE` exists in the selected protected config file with a matching credential in the paired secrets
file, and all pool/group/image/VM sizing variables below are present. Run it only against an operator-designated v27
test host with a disposable data pool and an image name/version listed by that host's container image registry. Use the
exact registry name and version; the v27 RC.1 catalog returned `alpine:3.24:amd64:default` and `20261016_13:00` as one
available pair during the 2026-10-29 acceptance run. Config and secrets resolve independently; set `TNT_CONFIG` and/or
`TNT_SECRETS` when the corresponding file is outside its explicit, environment, current-directory, and XDG search paths.
The registered `run-gate live-v27` lane runs the selected tests in `tester-unified`. It checks datasets, snapshots,
users, containers, and VM lifecycle when `vm.supports_virtualization` is true. The M2 probe also checks read-only views,
CLI and TUI reads, same-host alias switching, SMB/NFS share lifecycle, a periodic snapshot task, API-key file handling,
and interactive SSH. Created resources are removed through the same plan/apply guard. See the dated
[live acceptance record](LIVE-TESTING.md#live-acceptance-run-2026-10-29) and the [ACTION-MATRIX B-06 import workflow](ACTION-MATRIX.snapshot.md#actions).
The alias switching check requires a second profile named exactly `<TNT_LIVE_PROFILE>-alt`, targeting the same URL and
using the same username, auth mode, and TLS mode. Its secret entry must bind to that URL. For `TNT_LIVE_PROFILE=lab`,
these complete examples show the required pair:

```toml
schema_version = 1
default_host = "lab"

[hosts.lab]
url = "wss://truenas.example.invalid/api/current"
username = "admin"
auth = "api_key"
tls = "verify"

[hosts.lab-alt]
url = "wss://truenas.example.invalid/api/current"
username = "admin"
auth = "api_key"
tls = "verify"
```

```toml
schema_version = 1

[hosts.lab]
host_url = "wss://truenas.example.invalid/api/current"
api_key = "REPLACE_WITH_API_KEY"

[hosts.lab-alt]
host_url = "wss://truenas.example.invalid/api/current"
api_key = "REPLACE_WITH_API_KEY"
```

Set `RUN_GATE_EXTRA_MOUNTS` to a `host=container` pair for the private scratch directory. The left side is the
physical path visible to the Docker host; the right side is the tester-visible path and must match `TNT_CONFIG`,
`TNT_SECRETS`, and any configured SSH paths. Keep that directory outside the repository and
mode `0700`, with `tnt.toml`, `tnt.secrets.toml`, and any SSH identity/known-hosts files at mode `0600`. Run it only
against an operator-designated disposable v27 host with a data pool and container image available.

```sh
export TNT_CONFIG="$PWD/tnt.toml"
export TNT_SECRETS="$PWD/tnt.secrets.toml"
export TNT_LIVE=1
export TNT_LIVE_PROFILE=lab
export TNT_LIVE_POOL=tank
export TNT_LIVE_GROUP_ID=1001
export TNT_LIVE_CONTAINER_IMAGE_NAME=alpine:3.24:amd64:default
export TNT_LIVE_CONTAINER_IMAGE_VERSION=20261016_13:00
export TNT_LIVE_VM_MEMORY_MIB=2048
export TNT_LIVE_VM_DISK_BYTES=10737418240
export RUN_GATE_EXTRA_MOUNTS="/private/scratch/tnt=/private/scratch/tnt"
run-gate live-v27
```

Set `TNT_LIVE_INSECURE=1` only when the selected host has `tls = "insecure"`; TLS verification stays enabled by
default. `run-gate` forwards only the declared variables and mounts the selected scratch directory into the tester.
Do not run the pytest command directly from the devcontainer cockpit. The live test is not a replacement for the
default FakeServer suite and it must not be pointed at a host with production data or workloads.

