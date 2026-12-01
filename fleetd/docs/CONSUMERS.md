# Using fleetd

## Install the CLI

The `fleet` command is registered with the shared `cli-extended` CLI library.
That library is a real wheel dependency of `fleetd`; it is never vendored and
never put on `sys.path`. `cli-extended` is published on GitHub Releases only
(the bare name is unclaimed on PyPI), so install both wheels from the same
directory:

A managed vbpub host installs it with the runner script, which verifies both
wheel hashes, installs into `/opt/fleetd/<version>/venv` and links
`/usr/local/bin/fleet`:

```sh
wheel_dir=/var/cache/host-wheels
fleetd_sha256=$(awk 'NR == 1 { print $1 }' "$wheel_dir/fleetd-<version>-py3-none-any.whl.sha256")
cli_extended_sha256=$(awk 'NR == 1 { print $1 }' "$wheel_dir/cli_extended-0.5.0-py3-none-any.whl.sha256")
sudo bash "$HOME/runner-scripts/install-fleetd.sh" \
  --wheel-dir "$wheel_dir" \
  --fleetd-version <version> --fleetd-sha256 "$fleetd_sha256" \
  --cli-extended-version 0.5.0 --cli-extended-sha256 "$cli_extended_sha256" \
  --check
sudo bash "$HOME/runner-scripts/install-fleetd.sh" \
  --wheel-dir "$wheel_dir" \
  --fleetd-version <version> --fleetd-sha256 "$fleetd_sha256" \
  --cli-extended-version 0.5.0 --cli-extended-sha256 "$cli_extended_sha256"
fleet --version
```

It never installs into the system Python, which Debian 13 refuses (PEP 668);
`--check` writes nothing and exits 1 when that exact wheel hash is not installed.

Without the runner scripts, install both wheels by hand into a venv of your own:

```sh
python3 -m venv ./venv
./venv/bin/python -m pip install --no-index --no-deps cli_extended-0.5.0-py3-none-any.whl
./venv/bin/python -m pip install --no-index --no-deps fleetd-<version>-py3-none-any.whl
./venv/bin/fleet --version
```

With a wheelhouse that holds both files, one command does the same work:

```sh
./venv/bin/python -m pip install --no-index --find-links ./wheelhouse fleetd-<version>-py3-none-any.whl
```

The console script is `fleetd.entry:main`. It imports only the standard library
before it touches the registered CLI, so a host that lacks `cli-extended` gets
one actionable line and exit 3 instead of a `ModuleNotFoundError` traceback:

```sh
fleet --version
# fleet: ERROR cli-extended is not installed and the fleet CLI is registered with it; ...
```

Do not copy the sources onto a path, and do not treat a source checkout as an
install: the version comes from installed distribution metadata, so an
uninstalled checkout refuses to run instead of inventing a number. From a source
checkout, `PYTHONPATH=src python -m fleetd --version` works once the project is
installed (`pip install -e .`).

### What a managed host needs

A host that runs only `fleet facts collect` needs the fleetd wheel and its
declared `cli-extended` dependency, plus nothing from this repository. The
separate `fleetd-agent` entry point is also in the wheel; its runtime modules
import only the Python standard library. `fleet facts collect` reads
`/etc/fleetd/facts.toml` and the host's own `/proc`, `/sys`, `systemctl`
service properties and Geekbench record; all of those are host-owned and
absolute (see [the facts config below](#collect-and-validate-host-facts)).

The campaign commands are the *controller's*: `fleet run`, `status`, `tick` and
`collect` launch jobs through the controller kit's identity-checked `hx`
wrapper, which must sit beside a repository checkout. A facts-only host needs
neither the wrapper nor a checkout (FD-023 tracks the installed-wheel path for
the wrapper).

### Host agent packages C3a, C3b-1 and C3b-2a

`fleetd-agent serve --socket-path /run/fleetd-agent/agent.sock` binds a local
Unix socket, while `fleetd-agent serve --listen-fd 3` accepts an inherited
listening descriptor. The direct path form requires an existing real runtime
directory and never creates or removes that directory. `fleetd-agent
forced-command --group GROUP` serves one framed request on the ssh forced
command's stdin/stdout. Package C3a supplies the protocol, admission wiring and
CLI.
C3b-1 adds the standard-library host executor and worker, guarded by the optional
`executor_enabled` key described below. When enabled, after scope start is
confirmed, the worker owns the admission flock in one transient systemd scope
per job. The root supervisor runs checkout, seed unpack, lane, collection and
other repository-content operations as the non-root `runner_user` required by
the enabled executor policy.
C3b-2a adds the legacy-job and Docker inspection providers. C3b-1 does not
install or enable host services; the systemd units, socket group and mounts
belong to C3c. FD-074 recovery runs only from the `serve` loop. Each tick
lists admitted and completed record names, reads readable admitted records without
terminal records, and sorts and rotates the list by `job_id`; only
`resume_job` attempts are limited to 16. Listing and reads grow with history.
The selected job has a shared proof budget
of three times `query_timeout_s`; a job that exceeds the budget stays charged.
Recovery requires exact stopped-scope proof and, when a lane may have started,
the strict final Run-Gate event proof and exact read-only container inspections.
A proof refusal exposes its latest reason in state field
`recovery_blocked_reason`, which changes only when the reason changes. Only a
`lane-started` event with `retain: true` names a container recovery may remove,
and recovery removes nothing until every named container passes the same
proof the live worker applies (exact id, this job's checkout mount, complete
run-gate labels for the event lane, an `ephemeral` lane mode, the request
commit, and a stopped container). The checkout stays on disk; containers no
event line names are not touched. Restart-safe finalization resumes before
terminal completion. Slice 2 retains ambiguous starts, jobs without confirmed
start, dead lanes without a verdict, terminal records with unfinished result
or state publication (FD-081), remaining reboot cases, and cleanup of checkouts
and of containers no event line names. Upload object collection is available
but disabled by default.

When a retained container keeps a job charged, the state field
`recovery_blocked_reason` carries the clearing hint with the full container id.
The id comes from the job's event file and may not have passed any proof, so as
the host operator first run `docker inspect <id>`. Stop it if it is running
(`docker stop <id>`) and remove it (`docker rm <id>`) only when its
`run-gate.job` label is this job's id and it mounts this job's checkout.
Otherwise leave it alone and treat the event line as suspect; the job then stays
charged. With the container gone, a later `serve` tick passes the proof and
completes the job as ERROR. Recovery itself never stops a container and never
removes one that fails the proof. The tick that completes the job reports the
ids that tick removed in state `recovery.removed_container_ids`; a tick that
removes a container and then keeps the job charged records no such field, only
the job log line `recovery removed retained container <id>` (FD-087).
A container that the job's label names but
no `lane-started` event does stays on disk; a person finds it with
`docker ps -a --filter label=run-gate.job=<job_id>`, which recovery never runs.

The optional closed-schema `upload_collection_enabled` key accepts only a TOML
boolean and defaults to false. Enable it only after reviewing host retention
behavior. Collection runs when a new put would exceed the store cap, preserves
objects named by durable job requests, and refuses the put without deleting
anything if the reclaimable set cannot make it fit. Re-uploads count toward the
cap and do not trigger collection. An uploaded object can be collected before a
later submit names it; a missing seed/dev/candidate object makes submit refuse
with its name, and the controller can upload it again. With collection
enabled, each `in.bundle` put (including a repeated put) records under the
upload-store lock, in private state outside `uploads/`, the same-group job ids
whose `request.json` is already published. A bundle is collectable only when
all group jobs have valid terminal book records and at least one terminal job
was published after the latest put. Missing, unreadable, malformed, or
non-private records keep the bundle and do not refuse collection; collection
removes a valid record. A bundle with no later submit or no usable record stays
until manual removal and counts against the cap. Over-cap refusal reports the
bytes held by unsubmitted bundles. A different same-group job submitted after
the put can make the bundle collectable once every group job is terminal.
Seed, dev, and candidate objects keep today's behavior: submit refuses a
missing object by name and the client re-uploads it. A missing bundle is not
detected by submit; a job whose checkout needs it fails with
`CHECKOUT_FAILURE`. `have` continues to list repo checkout refs and does not
report upload presence. A replay collected while its request body is streaming
is committed again or refused. Collection preflights both store-cap
and disk-floor deficits and deletes nothing if the reclaimable set is too
small. A floor-only breach refuses without collection, and the floor is
rechecked after collection. For a valid durable `request.json`, executor and
worker outputs beside it do not block collection; the request contents and
admission-book state determine which uploads remain protected. Seed/dev/
candidate collection before submit is by design (FD-076).

The optional closed-schema integer `lane_log_max_bytes` defaults to 268435456
(256 MiB) and accepts 1048576 through 4294967296. The worker counts merged
stdout and stderr and bounds `lane.log`; overflow stops the lane through the
normal stop path and binds terminal ERROR after stop proof. A log write error
also drains and discards output, requests stop, and reports
`lane-log-write-failed`. A drainer creation, start, or pipe-reader bootstrap
failure after the child starts keeps the process handle, requests stop, and
closes the captured stdout pipe and duplicate log descriptor. The worker
reports `lane-log-setup-failed` after stop proof. It records an already
observed exit once without returning state to `running`. The summary scan reads
raw chunks and counts every fetched byte against the ceiling; the post-exit
pipe drain is bounded as well. No lane runtime limit is imposed.

The optional closed-schema integer `checkout_max_bytes` accepts 1048576 through
1099511627776; `checkout_max_entries` accepts 1024 through 16000000. Both are
opt-in and have no default. If neither is configured, checkout storage is
unbounded and there is no monitor. With one key, only that ceiling and the
depth bound are enforced. `checkout_scan_interval_s` defaults to 30 and accepts
1 through 3600. After each completed walk, the monitor waits for the greater of
that interval and nine times the walk duration, measured with a monotonic
clock. A root supervisor repeatedly measures allocated blocks, including the
checkout root directory, and entry names while the lane runs, then measures
once more at exit. After each completed walk it polls that the checkout name
still identifies the held directory without following links; rename and
restore between scans is not detected. Exceeding a configured ceiling, a walk
failure, or a moved/replaced directory publishes a `checkout-storage-*` reason,
requests normal stop, and binds ERROR with the lane exit status after stop
proof. If stop cannot be proven, the job remains stopping and charged. This is
detection by repeated measurement, not a kernel quota.
Writes can overshoot during a walk, its pause, and the stop interval; that
overshoot grows with the interval and slow walks. Deleted-but-open files and
writes outside the checkout are not counted. Ceilings are per job. Checkout
removal is link-safe and has no entry, listing-size, or depth ceiling. After a
replacement directory is placed at the checkout name, cleanup removes that
directory and the moved original stays on disk. If the replacement is a
non-directory entry, cleanup unlinks only that entry without following it; a
symlink target is left untouched. The metadata-only walk by the root supervisor is the
exception to the rule that every step touching checkout content drops
privileges. FD-079 tracks the residual that a runner-user lane can write
outside its checkout. Bundle submission record reads support the maximum
listed job history and maximum job id length; records above that derived limit
are invalid and keep the bundle.

The optional closed-schema key `executor_enabled` accepts only a TOML boolean.
If absent it is false; a present non-boolean refuses policy loading. While
false, `fleetd-agent` wires no executor: submit refuses with exit 2 before any
durable request record or admission charge, while status and cancel of an
admitted job answer exit 70 (`RUNNER_FAILURE`, executor unavailable) and touch
neither record nor charge. Keep it false until FD-067 is closed and run-gate 25.11.0 or later
(revision 78) is released and deployed on the host, with a fleetd that includes
the FD-s4 slice of FD-067 and the lane mode refusal described here, and until a
live agent, worker and Run-Gate run on a host has shown a retained lane
container being removed (FD-097; needed after the Run-Gate release). **The one
exception to that rule is the acceptance run described under "First enablement
of the executor on one test host" below**: the key goes true on one named test
host for the length of that run, under that section's conditions, and is false
again at its end whatever the result; that exception is for one test host only
and is not an enablement of any other host. The operator may override that
acceptance. This is "the one exception to keeping the key false until FD-067 is
closed and FD-097 has passed": FD-067 is still OPEN during that run and is
closed only by the release, the deploy and the close-out after it. Check the
start-requested-but-unconfirmed case first as well (FD-104): a job whose start
was requested and never confirmed keeps its charge and has no supported release,
and what the tests then show is stated under "Completion, cancellation and the
enable checks" (a live host run is still unverified); FD-104's retention is
accepted for that one test host, and beyond one test host a supported release
path (FD-130) is required too. Check
FD-109 as well: first enablement is allowed only on a host whose recorded
`guard_present` is false, measured on thrashguard's own config path (see the
guard-presence section); with presence true or unknown a cancel, the log ceiling
and the checkout ceiling cannot stop a running lane; the executor must not be
enabled there.

#### First enablement of the executor on one test host (FD-097, FD-104, FD-109)

The one named test host in the record is the only host this procedure covers.
It exists because the rule above (keep the key false until FD-067 is closed and
FD-097's live run has passed) and the FD-097 run itself are circular: with the
key false, `submit`
refuses with exit 2 before any durable request record or admission charge and
wires no executor at all (`agent_verbs.py:1558-1562`, `agent_entry.py:92-110`),
so the run that must pass before enablement cannot happen. The main controller
ruled on 2026-12-01 that the run counts as an enablement, so its presence
record, its submitters check and its set-back come first and last, and FD-104's
retention is accepted for this one host only; the rulings are in
`KNOWN_ISSUES_TODO_BACKLOG.md` under FD-067, FD-104 and FD-130.

Every step names the command or file change, whether it changes the host, what
to record, what counts as pass and what to do on failure. **Before the enable
edit a failure stops the run; the key has not been changed. From the enable edit
on, every failure goes to step f and then step g: no step after the edit ends in
"stop", and no failure continues to the next step.** The repository ships no host service unit, socket group or mount for
this agent (C3c, above) and no submit/status/cancel/fetch client for the
socket: `AgentClient` is a library API (`agent_client.py:157-221`) and the
`fleet` CLI has no agent verb (`cli.py:445-466`). Those two are GAPS: this
procedure writes the driver's request fields from source and invents no
command.

**a. Preconditions (read-only; no host change).** All of these must hold before
any host is touched.

- Two enable-list checks that no live host run has ever shown are read here, not
  closed by this run: FD-100 (no agent verb released the charge of an admitted
  job that never started, for the never-requested case it is FIXED and for the
  requested-but-unconfirmed case it is FD-104) and FD-105 (a cancel of a running
  lane: the cancel path is proven by tests through the real worker `run()` and
  the real `AdmissionBook`, and no live cancel of a running lane has ever been
  shown). Both entries say "Must be checked before `executor_enabled = true`",
  and so do FD-104 and FD-109. The acceptance run does not close either of
  them. FD-100 and FD-105 stay required before `executor_enabled = true`; no
  ruling excepts them from the one-host run. Whether to go ahead with them
  unshown is decided for the host session, by the main controller with the
  operator, and FD-132 records the live-cancel part. Read, in the same order:
  `KNOWN_ISSUES_TODO_BACKLOG.md` FD-100, FD-105, FD-104 and FD-109.
- FD-132, a decision to record before the host session: does that session also
  do one live cancel of a running lane on a host with guard presence false
  (which is this host)? Record the answer in the run record before a. Nothing in
  this procedure depends on it.
- The known limits FD-110, FD-112, FD-120 and FD-121 stay OPEN and are not closed
  by this run; they are stated under "Known limits before enabling the
  executor" below and must be read beside this list.

- Run-Gate on the host is 25.11.0 or later (revision 78) and installed where the
  worker finds it: `run-gate` on `PATH` or `/home/vscode/.venvs/gate-tools2502/bin/run-gate`
  (`executor_worker.py:65`, `:1755-1758`). Read the version and, as a second
  proof, the parse-time refusal of the retain flag:
  ```sh
  run-gate --version                    # prints "run-gate <version>" (run_gate.py:23155)
  run-gate --retain-lane-container      # must exit 2 and print its parse-time refusal
  ```
  (the worker itself runs both and refuses with `PREREQUISITE_MISSING` when
  either fails, `executor_worker.py:1760-1812`). Record the version line and the
  probe's exit status and first stderr line. Pass: the version is 25.11.0 or
  later and the probe exits 2 with `--retain-lane-container requires --event-file
  and --job-id`. Failure: stop; the worker will refuse every lane.
- The installed fleetd is newer than `fleetd-v0.2.0` and contains both FD-s4 and
  FD-126. Read the installed version; do not take a version number from this
document:
  ```sh
  fleet --version
  ```
  (the version comes from installed metadata, `cli.py:112-127`; the wheel list
  the host installs into is `/opt/fleetd/<version>/venv`, `README.md:32`). Record
  that line and the install path. Pass: the line names the release the record
  was made for, and the release notes name FD-s4 and FD-126. Failure: stop.
- `CGROUP_PARENT_DEV_GATES` names a loaded systemd slice, because the worker
  refuses ephemeral Docker work without one (`executor_worker.py:322-349`,
  `:1318-1326`). Read-only:
  ```sh
  printf '%s\n' "${CGROUP_PARENT_DEV_GATES:?unset}"
  systemctl show --property=LoadState --value "$CGROUP_PARENT_DEV_GATES"   # must print loaded
  ```
  Record both lines. Pass: `loaded`. Failure: stop.
  The variable and `PATH` reach the worker from the environment of the
  `serve` or forced-command process it belongs to, inherited by the job scope
  (`executor_worker.py:936`, `:1295`; `executor.py:102-111` passes no `env`),
  so this shell check can pass while the worker refuses. Set the variable and
  `PATH` explicitly in the command that launches `serve` (and in the
  forced-command wrapper), and run the `run-gate` and slice checks with exactly
  those values.
- `legacy_jobs_dir` in `/etc/fleetd/agent.toml` is the legacy runner user's fully
  resolved `$HOME/jobs`; an absolute path without `..`, no default
  (`agent_policy.py:240`, `:139-144`). Read the key as root, then walk its
  components:
  ```sh
  grep -n 'legacy_jobs_dir' /etc/fleetd/agent.toml
  namei -l <the path that key names>          # every component until the last
  ```
  Record the resolved walk. Pass: every component is a real directory and the
  last one is `$HOME/jobs` of that account. Failure: correct the key (a
  configuration change, not this procedure's enablement) and re-read; do not
  continue with a symlinked or wrong path.
- `/etc/fleetd/agent.toml` loads, i.e. its keys and ranges are the closed set
  (`agent_policy.py:233-271`), and `/etc/fleetd/facts.toml` exists: without it
  facts collection refuses and there is no presence value (`facts.py:161-175`).
  Read-only:
  ```sh
  test -f /etc/fleetd/facts.toml && echo facts-config-present
  ```
  (nothing here loads `agent.toml`; its first load is the launch at the end of
  c, and that launch refusing with `PREREQUISITE_MISSING` is a policy-load
  failure). Pass: the file is there. Failure: stop; if that launch refuses, go
  to step f and then step g.

**b. One host, named in the record.** The record states the test host by name
and says it is the only host enabled. No second host enters this procedure.

**c. Presence and guard check BEFORE the key goes true (read-only; no host
change).** Run the checks as the agent's user with the agent's installed
fleetd, and write down the exact output:

```sh
fleet facts collect --json | jq '.guard.guard_present'
fleet facts collect --json            # the whole document, into the run record
ps -C thrashguard -o pid=,args=
systemctl show -p LoadState -p ExecStart thrashguard.service
```

The last two are the read-only unit/process check of the section above
(`:268-269`). Record all four outputs, the whole facts document included, in the
run record; the procedure names no host path for it, because the repository ships
none. Pass:
`guard_present` is `{"v": false}`, no thrashguard process line, and the unit is
`not-found` or loads with no `--config`; and `[paths] guard_config` in
`/etc/fleetd/facts.toml` names the file that unit or process actually reads
(the H2 rule above, default `/etc/thrashguard/thrashguard.toml`). A `false`
measured on any other path says nothing. Failure:
present (`{"v": true}`) or unknown (`{"v": null}` with a reason) → **stop,
never enable** (FD-109). The value is a pre-check: the agent collects again at
admission and once more in `HostJobExecutor.start` (`executor.py:415-439`), and
a different user, namespace or wheel can answer differently.

**d. No other submitters, checked and not asserted (read-only; no host change).**
Every way a request can reach the executor is enumerated from source; each gets
one check. All of these are read-only: no key command is executed and nothing
here changes the host. A failure here stops the run; the key has not been
changed.

1. The local socket, whose peers are mapped by exact numeric UID/GID pairs from
   `identities` rows with `transport = "peer"` (`agent_policy.py:55-75`,
   `:166-200`); any other UID/GID is refused (`"unknown local socket peer
   UID/GID"`). Check which rows can answer:
   ```sh
   awk '/^\[\[identities\]\]/{print; inside=1; next} /^\[/{inside=0} inside' /etc/fleetd/agent.toml   # read as root
   ```
   Pass: every peer row is an account named in the record as a permitted
   submitter. There is also an inherited-listener transport: `fleetd-agent serve
   --listen-fd <fd>` (`agent_entry.py:68`, `agent_server.py:281-294`) serves a
   descriptor that a socket unit or a parent process holds, so the record names
   that unit or parent, or states that none exists:
   ```sh
   systemctl list-units --type=socket --all --no-pager     # read-only
   ss -xl                                                  # listening AF_UNIX sockets
   ```
   Pass: no socket unit or listening descriptor for this agent is unaccounted
   for. Failure: stop; the key has not been changed.
2. `fleetd-agent forced-command --group GROUP`, one framed request per ssh
   connection, the group fixed by the wrapper and resolved only against
   `transport = "forced-command"` rows (`agent_policy.py:78-84`,
   `agent_entry.py:72-76`). Any ssh key or certificate of any account that can
   reach that line can send a request. As root, list every login account
   (`getent passwd`). For each run `sshd -T -C user=<u>,host=<h>,addr=<a>` and
   record `authorizedkeysfile`, `authorizedkeyscommand`, `trustedusercakeys`,
   `authorizedprincipalsfile`, `passwordauthentication`, `permitrootlogin` and
   `forcecommand`. Print every named key and principals file whole:
   ```sh
   getent passwd                                           # every login account
   sshd -T -C user=<u>,host=<h>,addr=<a> | grep -i -E \
     'authorizedkeysfile|authorizedkeyscommand|trustedusercakeys|authorizedprincipalsfile|passwordauthentication|permitrootlogin|forcecommand'
   cat <each key and principals file the record names>      # whole, as root
   ```
   (`sshd -T` ignores `Match` blocks without `-C`, so every account is asked by
   name; do not send its errors to `/dev/null`). Pass: every entry that logs in
   as root or the agent user is named in the record, as either the forced
   `command=` line or a named operator key; any key command or CA not named in
   the record fails. Failure: stop; the key has not been changed.
3. root. A `peer` row with uid 0 is legal (`agent_policy.py:181-185`), so root
   is not assumed away: list the uid 0 accounts, the privileged groups and the
   sudo configuration, and name any uid 0 row of the policy in the record:
   ```sh
   getent passwd | awk -F: '$3==0'                         # every uid 0 account
   getent group sudo wheel                                # privileged groups
   cat /etc/sudoers /etc/sudoers.d/*                      # read as root, whole
   awk '/^\[\[identities\]\]/{print; inside=1; next} /^\[/{inside=0} inside' /etc/fleetd/agent.toml   # any uid 0 row, whole table
   ```
   Pass: only the named operator can become root, and every uid 0 account or
   peer row is named in the record. The whole table, not its `transport` line,
   is what makes that judgeable: a row's `uid` and `gid` are on the lines after
   its `transport` line (`agent_policy.py:181-188`).
   The driver that performs step e is one of those peers: `serve` runs as root
   (the socket is bound `root:root` with mode `0660`, `agent_server.py:263-276`,
   so a non-root peer cannot connect), and the driver runs as root too, which
   needs a uid 0 peer row named per d.3; any `chgrp` or `chmod` of the socket is
   a host change that must be recorded and added to the d.1 check. Failure:
   stop; the key has not been changed.
4. Running processes, which the socket and sshd checks do not list:
   ```sh
   ps -eo pid=,user=,lstart=,args= | grep '[f]leetd-agent'
   ```
   Pass before the enable edit: no process. Pass after the launch below: only
   the operator's `serve`. Failure: stop (before the edit) or go to step f and
   then step g (after the launch).
5. The other in-process paths are `agent_server.py:263-276` (the socket path
   itself, absolute, real parent, `0660`) and `agent_entry.py:62-131` (the two
   parsers and `serve`); there is no third in-process path into
   `HostJobExecutor.start` (`executor.py:390-393`).

**What these checks cannot prove:** they are read-only snapshots. They cannot
prove that no key was added after the snapshot, that no account holds an
unknown socket group, that no root process acts for someone else, or that a
`serve` instance started with another state directory is not reachable from a
host path this host does not show. They also cannot prove that no listener is
held by an fd this host does not show. The repository ships no socket unit, so
the operator's own launch below is the authority for the one socket this run
uses.

**Only after c and d pass, the enable edit (this changes the host).** Edit
`/etc/fleetd/agent.toml` and add, in one change, `executor_enabled = true`
together with `runner_user` (required once the key is true,
`agent_policy.py:266-271`) and both checkout ceilings `checkout_max_bytes` and
`checkout_max_entries` (without both, checkout storage stays unbounded,
`agent_policy.py:257-265`, `executor_worker.py:1006-1007`); a non-boolean key, a
non-boolean ceiling or an out-of-range value refuses policy loading. Record the
old and the new key set (a diff), not the secret-bearing parts of the file.
That same change also sets `upload_collection_enabled = true`
(`agent_policy.py:251-253`, default false at `:49`), which e.2 needs and g
restores; record its old value with the diff, and keep a copy of the file as it
was before this edit, outside the agent state, for the failure path in g.4.
Pass: nothing here proves the
edit loads; the launch below is the first load. Failure of the edit itself (a
refused key or range) or a refusal from the launch below: restore the file from
that copy, then go to step f and then step g.
Every `fleetd-agent` process started after this edit loads the enabled executor,
including any forced-command connection (`agent_entry.py:81`, `:92-110`).
Nothing reloads a changed policy: each process reads it at its own start
(`agent_entry.py:81`, `:126-131`; `executor_worker.py:4724-4725`), and the
repository ships no unit that would restart one (C3c).

**The launch that carries the enabled executor (this changes the host).** Start
the one `serve` as root, in the operator's own foreground session:

```sh
CGROUP_PARENT_DEV_GATES=<the loaded slice> \
PATH=<the full PATH, including the directory that holds run-gate> \
  fleetd-agent serve --socket-path <path> [--policy <file>] [--state-dir <dir>]
```

The launch sets the variable and `PATH` explicitly (M2); neither is taken from
the operator's shell. `--socket-path` or `--listen-fd` is required, `--policy`
defaults to `/etc/fleetd/agent.toml` and `--state-dir` to the agent state
directory (`agent_entry.py:63-70`). Record the PID of that process, then
check the socket file it created:

```sh
namei -l <the path given to --socket-path>          # real parent, no symlink
stat -c '%a' <the same path>                        # must print 660
```

The mode is set by the binder (`agent_server.py:273`), and a restart needs no
file handling by the operator: `open_agent_socket` removes a stale socket file
itself and refuses a live listener or a path that is not a socket
(`agent_server.py:232-261`, `:263-276`). Failure: restore the file from the copy
if the launch refused because the file does not load, then go to step f and then
step g.

**e. The acceptance run (this changes the host).** First record the old
`policy.max_upload_store_bytes` from `/etc/fleetd/facts.toml` and leave it set
(`facts.py:265-270`; it is read by every `put`, `agent_verbs.py:496-500`,
`:1428`, `:1741`). Its new value is set in e.2, after every job of the group is
`completed`, so neither job's own bundle upload is refused by a limit set first
here. Then perform two jobs. There is no
shipped client, so the driver is operator-supplied: use an operator-written
driver over `fleetd.agent_client.AgentClient(<socket>, <installed version>).request(...)`
(`agent_client.py:157-221`; errors are raised as `AdmissionError` with the wire
exit code). Its request fields come from `_CAPABILITIES`
(`agent_verbs.py:168-182`): `submit` takes `verb`, `job_id`, `repo`, `sha`,
`base`, `project`, `lane`, `shard`, `resources`, `priority`, `requested_by`,
`stores`, `extra_argv`, `env`, `dev`, `kind`; `status` takes `job_id`; `cancel`
takes `job_id` and `reason`; `fetch` takes `job_id`, `artifact`, `offset`,
`length`; `put` takes `name`, `sha256` and `bytes`. The frame is a four-byte
big-endian length prefix, and the `fetch` artifact set is closed (`job.log`,
`lane.log`, `lane-detail.log`, `artifacts.tgz`, `assay-store.tgz`,
`assay-store.tgz.sha256`, `result.json`, `agent_protocol.py:24-31`).

   The request shapes are fixed by the wire. `job_id` must start with the
   authenticated group and a hyphen (`agent_protocol.py:333-339`), e.g.
   `ops-1` for group `ops`. `resources` is an object with exactly
   `planned_cores` (positive), `cpu_set` (must be null), `footprint` (`tiny`,
   `small`, `medium`, `large`) and `declared_peak_bytes` (`agent_protocol.py:496-510`);
   `requested_by` is an object with exactly `client` (on the policy's
   `requested_by_clients` allow-list), `version` (SemVer) and `run`
   (`:512-518`); `stores` is an object with exactly `collect` and `seed`, either
   may be null (`:520-543`); `shard` must be `null` (`:493-494`); for a lane job
   `kind` is `"lane"` and `dev` is `null` (`:562-565`). `put in.bundle`
   delivers the commit: a job with no `in.bundle` on the store is refused with
   `no verified in.bundle upload contains the requested commit`
   (`executor_worker.py:1667-1669`), so a bundle upload is needed even when the
   host already holds that repository.

1. FD-097's retain-and-removal job: submit one `ephemeral` lane that starts a
   lane container; if that job needs a bundle, `put in.bundle` first, while
   `policy.max_upload_store_bytes` still holds the recorded old value. The
   worker itself passes `--retain-lane-container` with
   `--event-file` and `--job-id` (`executor_worker.py:2378`) and removes the
   retained containers after the strict proof, before the terminal completion
   (`:4088-4092`). Record: the submit reply's `job_id`, the `status` replies, and
   after completion the `docker ps -a --filter label=run-gate.job=<job_id>`
   listing. Pass: `completed`/`PASS`; the fetched `result.json` `containers`
   has at least one entry with `status: "verified"` (it still existed when the
   terminal record was written, `executor_worker.py:3581`, `:4088-4092`);
   `docker inspect <that id>` now reports no such object; and the label filter
   is empty. Failure: go to step f.
2. Bundle-upload collection after a worker-completed job, in the lane's own
   group. `put in.bundle`, then submit the job that uses it and
   wait until every job of the group is `completed`. The bundle's record lists
   the jobs that predate its `put`; a job submitted after it that is terminal
   makes it collectable (`agent_verbs.py:876-900` writes that record and
   `:1329-1332` reads it). The uploads directory is `<state-dir>/uploads`, one
   directory per group, and the submission records live in
   `<state-dir>/.upload-submissions` beside it (`agent_verbs.py:342-354`). List
   the store before, as root, both directories:
   ```sh
   find <state-dir>/uploads <state-dir>/.upload-submissions -type f -printf '%T@ %s %p\n'
   ```
   Now, with every job of the group `completed`, edit
   `policy.max_upload_store_bytes` in `/etc/fleetd/facts.toml` to a value the
   next `put` exceeds (`facts.py:265-270`, read by every `put`,
   `agent_verbs.py:496-500`, `:1428`, `:1741`) and put an object that exceeds it.
   Pass: the
   bundle is gone; everything gone was unreferenced, and collection is oldest
   first across all groups (`agent_verbs.py:1310` orders by modification time
   across groups) and stops once the new put fits, so other groups' unreferenced
   uploads on this host can go too and e.1's own bundle can be removed once its
   job is terminal; if the candidates cannot cover the need, nothing is deleted
   (`agent_verbs.py:1289-1327`: oldest first, across all groups, and a shortfall
   deletes nothing).
   Record: the `put` reply, both listings and the terminal `status` of every job
   in the group. Failure: go to step f.
3. Evidence that the removal happened has two halves: the terminal
   `result.json` (`containers` and `collection`, fetched with
   `fetch artifact=result.json`) proves retention, because a verified container
   entry is one that still existed when the result was written
   (`executor_worker.py:4088-4092`); the failed `docker inspect` of that id
   proves removal. Keep the `docker inspect` output and the `job.log` of both
   jobs outside the agent state.

**f. Every submitted job is terminal before set-back.** While the enabled
`serve` is still running (it alone runs dead-worker recovery,
`agent_server.py:107-121`), read `status` for every job id of the run: an
admitted job that has not finished answers a state other than `completed`
(`agent_admission.py:469-480`), while a finished one carries `state: completed`
(`:639`, `_terminal_state` `:530-544`). Submit nothing new once set-back
starts.

For a job that is not `completed`, send `cancel` (guard presence is false, so a
worker that has not exited the lane can stop it) and keep reading `status` for
**10 minutes, and never less than three `lease_reconcile_interval_s`** (that
key is required and positive, `agent_policy.py:241-243`, and its own reconcile
tick uses it, `agent_server.py:101`, `:120`). A queued job is withdrawn by
`cancel`. Never resubmit work under a new job id, stop a scope or edit a record.
Only then, if a job is still not completed, record it and go to step g:
record the job id, the exact `status` reply, the admitted record and its charge,
and the `job.log`: the admitted record is
`<state-dir>/admission/admitted/<job_id>.json` and its charge is that record's
`charged_bytes` and `planned_cores` (`admission.py:1031`, `:1224-1237`,
`:1346-1355`), and the job directory is `<state-dir>/jobs/<job_id>`
(`executor.py:339-344`). A retained charge is acceptance result data, not
something to clean up by hand (FD-104; a supported release is FD-130). While
that job is not terminal, none of its group's `in.bundle` objects can be
collected (`agent_verbs.py:1027-1036`, `:315-324`), so the upload store can fill
and refuse later `put`s (FD-130).

**g. Set-back: the key returns to false whatever the result, aborts included.**
This changes the host.

1. Edit `/etc/fleetd/agent.toml` and set `executor_enabled = false` (or remove
   the key: absent is false, `agent_policy.py:233-234`, `:249-251`), and restore
   `upload_collection_enabled` to the value recorded before e. In
   `/etc/fleetd/facts.toml`, restore `policy.max_upload_store_bytes` to the value
   recorded at the start of e. Nothing else in either file changes.
   `upload_collection_enabled` refuses a non-boolean (`agent_policy.py:251-253`)
   and the store limit is `facts.py:265-270`; `agent.toml` is read at the next
   process start, `facts.toml` by every `put`.
2. Each process reads that key once, at its own start: the `serve` process in
   `_service` (`agent_entry.py:81`), every forced-command invocation likewise
   (`agent_entry.py:80-112`, `:126-131`), and a job's worker when it starts
   (`executor_worker.py:4724-4725`, which refuses `executor-disabled-by-agent-policy`).
   There is no reload and no SIGHUP anywhere. So a `serve` already running keeps
   the executor loaded until it is restarted; a new forced-command connection and
   any worker not yet started read false at once.
3. End the `serve` you launched in step c by interrupting that foreground
   session (no unit, scope or worker is stopped), then start it again with the
   same command from that section. A terminal interrupt reaches only the
   `serve` process: `serve` installs no signal handler, and the job scope is
   started with `start_new_session=True` (`executor.py:102-111`), so a running
   worker is not in `serve`'s session and receives nothing. The interrupt is
   delivered after step f, so no running `submit` is left behind: an interrupt
   during one would leave the request's result unread, and the job itself would
   continue under its own scope. If the socket path still holds a file, the new
   `serve` removes it itself (`agent_server.py:232-261`); the operator removes
   no file. That restart ends the process that owns the reconcile tick
   (`agent_server.py:107-121` → `agent_verbs.py:446-458`), so dead-worker
   recovery stops for good; recovery itself is skipped
   whenever the executor is not wired (`agent_verbs.py:448-450`), i.e. in a
   `serve` started with the false key. Running job workers are not children of
   `serve` in the sense that matters: each is its own transient
   `fleetd-job-<job_id>.scope` (`executor.py:102`, `:414`) and holds the
   admission flock, so restarting `serve` does not stop one. All jobs are
   terminal already (step f). After set-back no `serve` runs recovery, because
   the executor is not wired: a charge still held then stays held (FD-130), and
   so does the block its non-terminal job puts on every `in.bundle` of its group
   (`agent_verbs.py:1027-1036`).
4. Read back the refusal with the driver, not with an assertion. First the
   `ps` check from d.4 shows only the new `serve`; if that `ps` check shows a
   `forced-command` process, wait until it exits before reading back. Only then
   `submit`. A
   not-wired `serve` answers exit 2 with `executor unavailable` before it
   reads any record, whatever the job id (`agent_verbs.py:1558-1562`), so the
   request used here is the identical request of a job that already completed
   in this run. If the run was aborted before any job completed, use the
   identical request of an already submitted job id; only if nothing was ever
   submitted, use a minimal valid request. Never submit the same work under a
   new job id. Then `status` and `cancel` of any admitted job left over answer
   exit 70 (`RUNNER_FAILURE`) with `executor unavailable`
   (`agent_admission.py:479-480`, `:555-556`). Write the exit codes down. Pass:
   exactly those values. Failure: end your own `serve`, record the `ps` output
   and the file, and report; if the file does not load, restore it from the
   step c copy with the key false. Do not hunt processes.

**h. What this run closes and what it does not.** A passed run closes FD-097. It
does not close FD-067, which stays OPEN until release, deploy and close-out. It
does not close FD-104, which stays OPEN for the host confirm of the
requested-but-unconfirmed case. It does not close FD-109, which stays OPEN for
the true and unknown presence case. It does not close FD-105: a live cancel of a
running lane is still unshown, and FD-132 records whether this session was
decided to do one. It does not close FD-110, FD-112, FD-120 or FD-121; those
limits stay OPEN with their priority and are read under "Known limits before
enabling the executor" below. Enablement of a second host needs FD-067 closed
and FD-130's supported release path.

#### The guard-presence value the enable decision turns on (FD-126)

A host's recorded guard presence is one of three values, not two
(`fleetd/src/fleetd/facts.py:909-954`):

| recorded value | how it is proven | `guard.frozen_units` reason | meaning for the enable decision |
|---|---|---|---|
| `{"v": true}` | the configured `[paths] guard_config` path stats as a regular file (symbolic links are followed to the final target); an unreadable or unparsable config *content* still stats as present and keeps its own digest reason | `not-collected: hostobs freeze events are unavailable` | presence true |
| `{"v": false}` | the path's own `stat` reports that it does not exist and no parent is a dangling link — nothing else records absence, and only with the path check below | `thrashguard-absent` | presence false: first enablement is allowed |
| `{"v": null, "reason": "guard configuration presence is unknown (<the failure>)"}` | the path cannot be checked, a symbolic link's target does not exist, a path below such a link, the path is not a regular file, or the component above it is not a directory | `guard-presence-unknown: <the same failure>` | presence unknown: not false, and not an absence |

Only an absolute configured path without `..` is accepted
(`fleetd/src/fleetd/facts.py:100-106`), so a configuration holding a relative path
or one with `..` refuses config loading and emits no facts record.

A guard configuration whose *content* cannot be read or parsed is still
`guard_present: true`, because the stat proved the file is there. Unreadable
content gives a null digest with the reader's reason; unparsable content keeps a
digest of its bytes (`fleetd/src/fleetd/facts.py:832-906`), and its runtime state
is read separately (`fleetd/src/fleetd/facts.py:963-966`). The tests are
`tests/test_facts.py::test_guard_regular_file_with_unreadable_content_is_still_present`
and `::test_guard_invalid_config_or_missing_main_retains_independent_state`.
Facts collection does not raise because of the guard path on any Python version.

**`guard_present` answers only for the file `[paths] guard_config` names, which is
not necessarily the file thrashguard reads (H2).** thrashguard reads
`/etc/thrashguard/thrashguard.toml` by default, or the `--config` of its unit
(`thrashguard/src/config.rs:32`, `thrashguard/deploy/systemd/thrashguard.service:10`).
A recorded `false` counts for the enable check only when `guard_config` names the
file that host's thrashguard unit or process actually reads; a `false` measured on
any other path says nothing about a running guard. The operator also confirms on
the host, with read-only commands only, whether a thrashguard unit or process exists
and, if so, which configuration it uses; `guard_config` must name that file (the
default path when no `--config` is given). For example:

```sh
ps -C thrashguard -o pid=,args=
systemctl show -p LoadState -p ExecStart thrashguard.service
```

Do not stop, remove or reconfigure thrashguard to change the result.

A `false` also cannot prove absence of a guard by itself: thrashguard merges its
main file with `<file>.d/*.toml` drop-ins (`thrashguard/src/config.rs:330-385`),
but its `load` reads the main file first, so a missing main file is an error even
when drop-ins exist (`thrashguard/src/config.rs:336`) — and an operator-installed
unit may name another `--config`.

What changed with FD-126: a directory or other non-regular path, a dangling
symbolic link, a link loop, a path below a non-directory and a path below a
dangling parent symbolic link used to record false and now record unknown. A
failing `stat` such as permission
denied or an I/O error recorded false on Python 3.14 and raised on 3.11 to 3.13;
it now records unknown (`tests/test_facts.py:996-1100`).

To read the value before enabling, on the host, as the agent's user and with the
agent's installed fleetd:

```sh
fleet facts collect --json | jq '.guard.guard_present'
```

It is a pre-check, not the job's recorded value: the agent collects again at
admission and once more in `HostJobExecutor.start`, and a different user,
mount namespace or installed wheel can answer differently, so a `false` here
does not prove what a job records.

A host whose `/etc/fleetd/facts.toml` is missing makes `fleet facts collect`
refuse instead of emitting a record (`fleetd/src/fleetd/facts.py:161-175`), so
there is no facts record and no value to read: that is unknown presence, not
false. The value is taken from host facts when `HostJobExecutor.start` runs, once
per job (see Cancel below); no
supported command reports the `guard` block a job's `state.json` recorded.

#### Known limits before enabling the executor: FD-110, FD-112, FD-120 and FD-121

Four failure windows leave an operator without a supported verb, or with an
answer that hides a running job. All four are OPEN and must be read beside the
enable list above. The main controller ruled on 2026-12-01 that neither FD-120
nor FD-121 blocks first enablement; neither is added to an enable list, and both
stay open with their priority. FD-104 stays OPEN.

**Rule for an exit 70 or exit 75 in this block**: query or retry only the SAME
job id, and never submit that work again under a new job id. A same-id retry
answers the job's current state or the same refusal and starts no second worker,
while a new job id is either a second run of work that may already be running
(FD-120's after-rename case) or a fresh charge for work the old id never started
(FD-121).

**FD-110, a completion refusal that never becomes a result.** The worker retries
every `AdmissionError` from the book's completion, a permanent `REFUSAL`
included, in a loop with no attempt limit (`executor_worker.py:3812-3857`, the
`while True` retry at `:3823-3840`). `status` then answers state `stopping` with a reason
`terminal record persistence deferred: <the refusal>`, and the admission charge
is still held: the admitted record stays, no terminal record is written, so the
job id never reads `completed`. **No verb releases it.** While no lane has
exited, `cancel` answers `stopping` and only records `cancel_requested`
(`agent_admission.py` `cancel`); for a job whose marker is
`start_requested: true` it releases nothing (the one release an agent verb makes
needs exactly `false`, `:557-566`); once the lane has exited it refuses that
cancel with exit 2, "lane ... has exited and is being finalized"
(`executor.py:514-515`), so a cancel is accepted only while no lane has exited. `fetch` answers only the closed
artifact set (`agent_protocol.py:28-31`),
which has no record artifact. The operator can read `job.log` and the snapshot
in `status`.

Stopping the worker is **not neutral**. Copy `result-pending.json` and `job.log`
out of the job directory first, then stop the worker with
`systemctl stop fleetd-job-<job_id>.scope` — the unit name `start` created
(`executor.py:414`) — and file the case. The next `serve` reconciliation run
(`agent_server.py:114-121`) runs one recovery pass, which examines a single
dead-worker job per pass and then rotates to the next one; this job is examined
once its turn comes. When its proofs pass — the durable record still matches the
request digest and group, the scope is proved stopped and this job's containers
are proved — the pass removes the retained containers, renames
`result-pending.json` to `result-superseded.json`, writes an `ERROR` result with
the detail `recovered-dead-worker: scoped worker died after lane completion`,
completes the admission and so **releases the charge** (`recovery.py:196-228`).
That result replaces whatever the real lane produced, and the retained
containers are removed with it, so anything only they held is lost. A record or
digest mismatch, or a proof that does not pass, instead retains the job: the pass
writes its reason into `state.json` and appends it to `job.log`
(`recovery.py:170-175`), and looks at the job again on a later pass: each pass
examines at most sixteen jobs and then rotates through the sorted admitted
records from the last one examined (`recovery.py:102-118`). One refusal comes after `result-pending.json` was
already renamed to `result-superseded.json`: `_remove_retained` can refuse
(`recovery.py:285-300`), and the job then keeps only that superseded copy of the
pending result. No agent verb releases this charge.

**FD-112, a `completed` job with no `result.json`.** A worker that dies between
the durable terminal record and the publication rename leaves the book reading
`completed` at once (the completion released the charge), while
`result-pending.json` stays in the job directory unpublished
(`executor_worker.py:3859-3875`). `status` answers the terminal record
(`state: completed` with `result_sha256` and `result_size`, both always present:
`admission.py` `TERMINAL_RESULT_FIELDS`), but `fetch artifact=result.json`
refuses with exit 2 `requested file 'result.json' is missing`
(`agent_verbs.py:1878`). The recovery pass does not repair it: a completed job
is normally not listed for recovery at all (`admission.py:1139`), and a job a
race still lists with a terminal record is skipped (`recovery.py:135`). The pending document is
`result-pending.json` in the job directory, and the terminal record's
`result_sha256` and `result_size` are what an operator compares it against.
**No supported verb publishes or repairs it today, and no repair exists**:
the recovery-side repair (`finish_publications`) is FD-081, which is OPEN,
unmerged and unreviewed, so no released build has it.
Renaming or editing the file by hand is not a supported path, and the terminal
record's hash is the only thing that would make a manual rename verifiable.

**FD-120, exit 70 "charge retained" although the job runs.** A start can
return exit 70 `executor start failed; durable request and admission charge are
retained: <cause>` although `state.json` already holds `start_confirmed: true`,
`state: running` and the worker pid: the confirmed record is renamed into place
and its directory fsync fails afterwards (`executor.py:237-260`), and the agent
answers from the exception, not from the record (`agent_admission.py:453-461`).
The worker then passes its start gate and can run the lane, complete the job,
publish `result.json` and release the charge — while the caller was told the start
failed. `start_error` is absent from that record, and the reply carries no
`start_error` at all, so a failed start and a running job can look alike on the
wire. The unit is `fleetd-job-<job_id>.scope`. What to do: do **not** stop the worker
or its unit. While it lives, copy what you need: `job.log`,
`result-pending.json` if one exists, and the artifacts `fetch` serves; the
worker removes its retained containers when it completes, so an artifact only a
container holds survives only while that container lives. Then let the worker
complete, do **not** run the same work under a new job id, and file the case.
`status` answers
the job snapshot; `progress` reads the lane's progress stream — `lane.log` for a
non-assay lane, the assay progress file for an assay lane
(`agent_verbs.py:2043-2069`); and `fetch` serves `job.log` and `lane.log` while
the job runs, as well as the closed artifact set after it, so none of the three
alone is the whole view. The worker's completion
releases the charge. A worker that dies first leaves the charge to the recovery
pass described under FD-110 — and only after the agent is restarted, because the
agent's descriptor keeps the job lock while it lives and the pass therefore
skips a live owner (`recovery.py:133-136`). Restarting the agent closes its
descriptor without unlocking it, so a live worker keeps the job lock. FD-120
is OPEN and P2, with a filing in `KNOWN_ISSUES_TODO_BACKLOG.md`; it does not
block first enablement (main controller ruling, 2026-12-01).

**FD-121, a charged job with no `state.json` at all.** `HostJobExecutor.start`
resolves the runner user, creates and checks the job directory, opens the
durable request record and reads the guard before it writes the first
`state.json` (`executor.py:397-439`), and the agent has already marked
`start_requested: true` and taken the charge by then
(`agent_admission.py:439-453`). A failure in any of those steps — the likeliest
one is an unknown `runner_user`, which refuses at `executor.py:378-389` —
therefore leaves the job charged with **no `state.json`**, and no worker ever
runs. Later reads answer exit 75 only while the job directory itself passes
that check: when the failing step was the job-directory check — a job directory
that is a symlink, not a directory, or accessible by other users
(`executor.py:339-352`) — every later verb answers exit 2 with that refusal
instead, so this is exit 75 only for the other steps. From then on every verb
that reads the `state.json` answers exit 75: `submit`
(`agent_admission.py:429-435`), `status` (`:497-499`) and `cancel`
(`agent_admission.py:566-570`, through `executor.py:502-511`). The recovery pass
cannot record a reason either, because `_blocked` needs the state file
(`recovery.py:170-175`) and `_state()` raises without it
(`executor_worker.py:1220-1228`), so the pass only reports the wrapper reason
`recovery proof or finalization failed: cannot open state.json: ...` and writes
nothing (`recovery.py:139-147`). The cause is visible **only in the submit
reply**: its exit 70 reason is `executor start failed; durable request and
admission charge are retained: <cause>` (`agent_admission.py:453-461`), and no
later verb repeats it. There is no `job.log` to read, because only the worker
writes that file (`executor_worker.py:1244`). **The charge stays held and
nothing releases it**: the record's `start_requested` is already `true` and the
one release an agent verb makes needs exactly `false`
(`agent_admission.py:557-566`), and the recovery pass refuses for the same
missing state file. What the operator does: keep the submit reply, record the
job id, and file the case — no supported verb or maintenance command releases
this charge today: the only release in the agent code is
`_release_never_started`, and it needs a durable `start_requested` of exactly
`false` (`agent_admission.py:502-530`), which this failure has already set to
`true`; the recovery pass would complete the job, but it needs the `state.json`
this failure never wrote, so it writes nothing (`recovery.py:139-147`, `:177-179`).
No recovery reason is recorded or shown, before or after an agent restart;
the submit reply is the only place the cause appears (`agent_server.py:117`
discards the pass's result, so the wrapper reason reaches nobody). Correct the
cause (for example `runner_user`, then restart the agent, because the setting
is read once at startup, `agent_policy.py:266-271` / `agent_entry.py:81`)
before submitting any other job (this work is not resubmitted); every further
job whose submit fails this way holds another charge. A same-id retry of that request answers exit 75 and launches
nothing, so the work does not start that way either. The rule above still
applies: query or retry only this job id, and do not resubmit the work under a
new one. FD-121 is OPEN and P2, with a filing in
`KNOWN_ISSUES_TODO_BACKLOG.md`; it does not block first enablement (main
controller ruling, 2026-12-01).

#### Completion, cancellation and the enable checks

A job a worker admitted through the real `AdmissionBook` now completes through
that book: the worker builds the book with a real `clock` and `waiter`, and
passes `complete` exactly its seven terminal result fields and no more, so the
binding reasons stay in `result.json` and in the job state where they were
already recorded. Tests cover a finished lane, a binding failure, a refusal
before the lane starts, a setup failure before the lane starts and a pre-lane
cancellation, each from `run()` to the durable terminal record: the admitted
record and its charge are gone, `result.json` is published, the job state is
`done`, `failed` or `cancelled`, and `AgentAdmission.status` answers the
terminal verdict (FD-105). These are tests against the real book in the
worker's state directory, not a live host run (FD-097).

A start that was requested and never confirmed is also tested against the real
book, from the agent's own `submit` path with the real `HostJobExecutor`:
`test_a_start_requested_and_never_confirmed_keeps_its_charge_to_the_end`
(six faults: `launch` raises; `launch` answers an inactive scope, a wrong unit
or pid 0; the confirmed `state.json` write fails before its rename; a
`KeyboardInterrupt` at the same point) and
`test_a_confirmed_write_that_fails_after_the_rename_lets_the_worker_finish_and_takes_the_lock`
(`tests/test_agent_admission.py`). Five of the first six answer exit 70 with
`executor start failed; durable request and admission charge are
retained: <cause>`; the sixth, `write-interrupted`, propagates the
`KeyboardInterrupt` with that same handle filed, so the caller sees an interrupt,
not an exit code. In all six the durable state keeps `start_confirmed: false`
with `start_error`, the admitted record and its charge stay listed, `status`
answers that state document (the reply carries neither `start_confirmed` nor
`start_error`; those two fields exist only in the host's `state.json`), `cancel`
answers `stopping` and releases nothing (before any lane has run, which is every
case here), a repeated submit launches no second worker (`scenario.executor.starts
== 1` over the real `HostJobExecutor`), and the real worker's `run()`
returns 70 without writing a result; the recovery pass then retains the job with
the reason `worker start was not confirmed` (`recovery.py:182-183`) once the
agent's handle is gone and the worker is dead, and the charge stays held. Here
the caller and the book agree:
the start failed and the charge is retained. The after-rename case is the one the
book and the caller disagree about: the confirmed record landed, so the worker
passes its start gate and can complete the job and release the charge, while
`submit` still answered exit 70 "charge retained" and the agent holds a live but
stale handle. A worker that dies while that agent still lives leaves the job
charged until the agent restarts, because the agent's descriptor keeps the lock
and recovery skips a live owner (FD-120) — this state is **`code-read`**, not
shown by a test: the after-rename test submits before the cancel,
after it, while the worker publishes and after completion, never through a
restarted agent and never with the job lock free before the worker completes
(`tests/test_agent_admission.py:2299-2319`, `:2365-2421`). No live host run has
shown any of this (FD-097).

Retrying the identical request (the same job id, every field but
`requested_by.version` equal; any other difference is refused with exit 2,
`admission.py:846-879`) starts no second worker in any state tested here: the book
returns an existing admitted or terminal record with no handle
(`admission.py:1053-1079`), and `submit` answers success with that job's current
state — `starting` or `stopping` for an unconfirmed start (without
`start_error` on the wire, possibly for ever), `running`, `stopping`,
`lane-starting` or `collecting` while a confirmed job is unfinished, and
`completed` afterwards — or exit 75 when
`state.json` is missing or unreadable (`agent_admission.py:429-435`). `tested`:
a-d before and after the cancel (the `starting` answer at
`tests/test_agent_admission.py:2146` and the `stopping` one at `:2166`), while
the worker's descriptor holds the lock (`:2220`), through a restarted agent
while that worker still holds the lock (the same test, `:2210-2222`), with the
lock free (`:2235`), after the recovery pass (`:2267`), and the three 75 answers
of a job with no `state.json`
(`test_a_missing_executor_state_record_answers_seventy_five_three_times`, whose
submit retry, status and cancel each assert the exit code and reason); case e
before the cancel (`:2305`), after it
(`:2318`), while the worker is finishing (`:2411`) and after completion (`:2420`),
in the two tests named above. `code-read`: a
`lane-starting` or
`collecting` answer from an unfinished confirmed job, the after-rename case's
repeated submit through a restarted agent while the worker holds the lock (the
a-d answer above is the tested one), and
the terminal-record race. **Do not run
the same work under a new job id after this exit 70 (or exit 75 in the cases
above)**: in the after-rename case
the first job may be running or already done, so that is a second run.

After completion, `status` answers `state: completed` and so does a repeated
`submit` of the same request: the terminal record's answer is `job_id`, `state`
and `completed_at`, plus `verdict`, `exit_code`, `lane`, `api`, `collected_at`,
`result_sha256` and `result_size` when present, and it carries **no `reason`**
(`agent_admission.py:532-544`, `status` `:469-476`, submit `:422-424`). The reply
fields carry none of the binding reasons; those live in host files. `fetch` with
`artifact=result.json` returns the whole result document — binding reasons
included — **when that file is published**: the worker renames
`result-pending.json` to `result.json` only after the book holds the durable
terminal record, so a job that already reads `completed` has no `result.json`
yet while its publication is retried, and can have none at all (a job the cancel
released before it started, a job whose worker died between the terminal record
and the rename, FD-081/FD-112); `fetch` then refuses that the file is missing
(`agent_protocol.py:28-31`, closed-set check `:454`, dispatch
`agent_verbs.py:1553`, `_fetch` `:1896-1935`, missing file
`_safe_file:1870-1888`). When it is published, the document keeps the reasons
under `binding.reasons` (`executor_worker.py:3583`, `:3681`).

A submit
whose `extra_argv` holds the element `--` is refused with exit 2 before any
durable request record or admission charge, even when the host allow-lists it;
the worker also refuses a stored request holding it before the lane starts, and
the job ends `failed` with verdict `ERROR` and its charge released, as any
refusal before the lane starts does (FD-105 tests that path with a request kind
outside the lane executor). A `--` entry
in the `extra_argv` allow-list of the policy is accepted when the policy loads,
but it can never be used: every request carrying it is refused with exit 2
(FD-101). The worker
runs `ephemeral` lanes only. Before any lane runner starts it refuses a lane
that resolves to `exec` or `host` mode, a lane whose mode cannot be determined
(a `sequence` lane included), and a lane whose `argv` or `assay_command` invokes
run-gate itself, because its member modes cannot be determined; the same applies
to that refusal: the job ends `failed` with verdict `ERROR` and its
charge released (the same pre-lane path FD-105 tests). It likewise refuses,
as one whose mode cannot be determined, a request whose `extra_argv` holds
`--worktree` or `--project` (or an abbreviation) or whose `env` names `PATH`,
`HOME` or a `PYTHON*`, `LD_*` or `GIT_*` variable, a project below an
intermediate `run-gate.root.toml`, a project `.` that does not declare the lane
and its environment in its own `run-gate.toml` (an assay lane there without its own `assay_command` also needs an `[assay]` `command` in that file, because Run-Gate takes an inherited one for project `.` from a root config above the job checkout, which fleetd does not read), and an assay lane that inherits
an `[assay]` command invoking run-gate. FD-068, FD-069 and
FD-070 therefore block only `exec` and `host` modes. An ephemeral lane whose
script calls run-gate indirectly cannot be detected before start. The worker
refuses an older or unsupporting run-gate before checkout
(PREREQUISITE_MISSING). Recovery does not release a started host-mode lane
(FD-069). The executor uses the host worker's `CGROUP_PARENT_DEV_GATES` value
for prerequisite
containers and refuses unless it resolves to a loaded systemd slice. Deploy the
disabled binary with the existing policy unchanged; add `runner_user` only in
the later enablement change, together with `executor_enabled = true` and both
checkout ceilings. Without both ceilings, checkout storage remains unbounded.

`/etc/fleetd/agent.toml` is a closed host-owned config. It requires
`schema_version`, `idle_connection_s`, `query_timeout_s`, `legacy_jobs_dir`,
`lease_reconcile_interval_s`, `lease_bind_timeout_s`, `max_connections`, `identities`,
`repo_roots`, `requested_by_clients`, `extra_argv`, `dev_argv`, and
`env_values`; none has a consumer-invented fallback. All four time values are
positive. `runner_user` is required only when `executor_enabled = true`. If
present while disabled, its name is validated but it is never looked up. When
enabled it must resolve to a known non-root host account; a missing key,
unknown name or uid 0 refuses execution. The root supervisor stays root and
drops privileges for every step that touches checkout content except the
opt-in metadata-only measurement. `legacy_jobs_dir` is an absolute,
fully-resolved path with no
default. It must point to the legacy runner user's real `$HOME/jobs`
directory, and the resolved directory must be checked before enabling the
agent. The provider opens every path component from `/` with descriptor-
relative `O_DIRECTORY | O_NOFOLLOW`; any symlink or non-directory component
refuses admission. It charges every entry without a regular `EXIT` marker,
including symlinks, non-directories, unreadable entries and odd names. IDs are
derived from each name, so inserting or removing other entries does not change
them. It lists the pinned directory twice, retains entries judged live in the
first pass, judges second-pass-only names by the same marker rule, then requires
the configured path to reopen to the same device and inode. These listings
are a point-in-time observation: `run-job` does not take `queue.lock`, a job
created after the final listing is not seen, and the jobs-directory owner is
trusted to write its own `EXIT` markers. Listing errors, a changed root, or
more than 65,536 entries refuse admission with 75. Completed directories
accumulate and must be pruned before the limit. A host reboot can leave a job
without `EXIT` charged until someone removes its directory (FD-064).
`lease_reconcile_interval_s` sets the exact-lease reconciliation
period; there is no default. `lease_bind_timeout_s` is also positive with no
default; it bounds the whole bind frame from grant on the monotonic clock, so
trickling bytes cannot extend it. It has no effect after bind. `max_connections`
is a positive integer with no default and bounds ordinary local connections.
`query_timeout_s` bounds capacity, legacy-job-list, object-inspector and
container-identity inspector calls. A lease name consisting of 12 through 63
lowercase hexadecimal characters is refused at request validation and
admission with `container_name must not be 12-63 lowercase hexadecimal
characters`; existing lease-state loading remains compatible. Production
Docker execution uses exactly
`/usr/bin/docker --host unix:///var/run/docker.sock inspect --type=container
<target>`, cwd `/`, and environment `PATH=/usr/bin:/bin`, `HOME=/nonexistent`,
`LC_ALL=C`; it is argv, never a shell or environment-selected Docker context.
Names must be exact, full IDs are 64 lowercase hex characters, and lowercase
hex targets of length 12 through 63 return `ERROR`. Each output stream is
drained up to 4 MiB with strict UTF-8 decoding. The outer bounded admission
call uses `query_timeout_s` to bound its answer. The provider's monotonic
deadline starts before process creation and bounds output collection and
direct-child reaping after creation returns. Process creation itself cannot be
cancelled; it can finish after the outer call refuses, in which case the
provider immediately attempts to signal the child process group with
`SIGKILL` and makes a bounded reap attempt before returning `ERROR` (FD-066).
On the normal result path, after both pipes reach EOF, the provider waits for
the leader's pidfd to become readable without reaping it. Cleanup runs in
`finally`: every child-created outcome, including `Exception` and
`BaseException` paths before EOF, attempts `SIGKILL` on the process group while
the leader is unreaped, then attempts the bounded reap even if signaling
raises. `ProcessLookupError` means the group is already empty; another signal
or reap failure returns `ERROR`. The pidfd, selector, stdout pipe, and stderr
pipe are each closed independently; a close failure is reported as `ERROR`
after the remaining closes are attempted. Any non-`Exception` interruption
from the body or cleanup is re-raised without wrapping; if several occur, the
first in occurrence order takes precedence over ordinary failures from the
body, signal, deadline calculation, reap, post-reap check, or closes. When no
interruption occurs, ordinary errors keep the existing precedence. A success
requires both pipes at EOF, exit observed before the deadline, and status from
the reap. Expiry or an output-cap breach also uses this cleanup path. The peer
table maps exact UID/primary-GID pairs to a principal and group;
forced-command entries map their trusted group argument to the same identity
shape. Request fields cannot choose either value. Loading the policy refuses
overlapping authenticated group prefixes.

Deploy the required key and provider binary together. Resolve and check the
legacy runner user's real `$HOME/jobs` directory before enabling the agent;
the configured `legacy_jobs_dir` must be that fully resolved absolute path.
Stop the agent, install the new binary, add the `legacy_jobs_dir` key, then
start the agent. For rollback, stop the agent, remove that key, reinstall the
old binary, then start it.

The agent sends and receives four-byte big-endian length-prefixed UTF-8 JSON
objects capped at 64 KiB. Each ordinary connection carries one request; the
client half-closes its write side before dispatch, and `put` does so after its
declared body. The server rejects trailing bytes or a second frame. `lease`
keeps its write side open through bind and the held connection. The idle
deadline applies while reading a request
and while a response write makes no progress; it is not a total transfer limit,
submit wait or run limit, and it does not apply to a lease after grant. An
excess ordinary connection receives exit 3; after a lease admission handle is
acquired, that held connection leaves the ordinary connection count. `probe`
includes `agent_version` and the verb
field capabilities. Clients refuse a major-version mismatch; a minor or patch
mismatch requires the host to advertise the requested verb and every field.
A failure uses the nested `error: {exit_code, reason}` object and has no
top-level `exit_code` or `reason`; success omits `error`. The client looks only
for `error`, so a status `exit_code` is returned as job data. A malformed
`error` maps to exit 70. See the [response schema](agent-response.schema.json).

A successful `submit`, `status` or `cancel` reply holds `schema`,
`agent_version` and at most these job fields; read nothing else from it:

- strings of at most 512 bytes each: `job_id`, `state`, `started_utc`,
  `ended_utc`, `collected_at`, `stop_signal`, `verdict`, `result_sha256`,
  `lane`, `api`;
- strings of at most 1024 bytes each: `reason`, `cancel_reason`;
- integers of magnitude at most 2^53: `exit_code`, `result_size`;
- booleans: `cancel_requested`, `cancel_refused`;
- `completed_at`: a finite integer or float of magnitude at most 2^53.

A string bound counts the bytes of its UTF-8 JSON encoding, quotes and escapes
included; a longer string is cut and ends in `…[truncated]`. Every job field is
optional: one that the job's record lacks or holds as null, as another type,
outside its bound or as text UTF-8 cannot encode is omitted. The reply stays
under the 64 KiB frame cap. It has no field for the state document's checkout,
event file, scope unit, containers or `start_error`; `reason` can still quote
error messages, host paths included.

With a configured executor, status and cancel of an admitted job exit 75 when
the job directory does not exist (the reason says so and that whether the job
started is unknown), when `state.json` is missing (also the normal result when a
submit stopped before the executor's first state write, since agent submit had
already created the directory), when `state.json` is a symlink, unreadable,
not a regular file, over 1 MiB, not valid JSON, or has another schema or job id,
or when the opened `state.json` cannot be `fstat`ed or read (the reason is
`cannot read executor state record: ...`, FD-102). A repeated submit of the same
admitted job answers 75 too where status and cancel do: a missing `state.json`
now answers `executor has no state for job '<id>'` (FD-099) instead of the 70 it
used to answer.

One 75 does show that the start was never requested: the reason "job '<id>'
admitted, executor start never requested; cancel releases its admission
charge", answered by status and by a repeated submit before any executor state
is read, and by cancel after it released the charge ("...; the admission
charge is released and this job id will not start"). This case needs a durable
`start_requested` of exactly `false` and no live holder of the job lock. It is
the job of a crashed or interrupted submit; a running agent whose durable marker
write failed answers it too, because that marker write happens before the start
is requested. Status re-reads the record once the job lock shows nothing is
running and answers it only while the record still says exactly that, so a job
that finished in that window answers its completed state instead. A caller may
conclude only that the job id never started and will not start; cancel is the
only agent verb that releases the charge, and it is the only way out of this
state. That release and the repeated-submit answer both take
`jobs/<job_id>/submit.lock`, so they need a private job directory and a private
lock file: when the job directory is a symlink or accessible by other users,
or the lock file is accessible by other users or is a non-regular file that can
still be opened, cancel and a repeated submit exit 2 with the lock's refusal and
release nothing, while status still answers the never-requested 75. Two bad
shapes fail earlier and exit 70 instead: a `submit.lock` that is a symlink or a
directory in its place cannot be opened ("cannot lock durable job state"), and a
job path (or the `jobs` path) that is not a directory fails the directory
creation and exits 70 the same way. After the release the job id reads `completed` (from the
durable terminal record, without a verdict) to status and to a repeated submit,
and running the work again needs a new job id: this is the one case where that
is right, because the released job id holds a terminal record and will never
start the work, unlike the exit 70 case and FD-121 above.

All the other 75 answers above show something else: agent submit creates the
directory itself, so a missing directory of a job it admitted was removed and
the job may still be running, and a missing or unreadable `state.json` does not
say whether the job started. Do not treat those as permission to run the work
again.
Cancel also exits 75 when the state lock cannot be taken or is not a private
regular file. Both exit 2 when the executor's `jobs` directory is missing, not a
real directory or accessible by other users, and when the job directory is a
symlink, not a directory, accessible by other users, or cannot be inspected.

A probe includes `lease` only when exact-object inspection, the legacy-job
list, and container-identity inspection are configured. C3b-2a wires these
providers from `legacy_jobs_dir` and `query_timeout_s`; the shipped C3a CLI has
none and refuses lease with exit 2.
A configured inspector reconciles pending and bound leases at startup and at
the configured interval. Pre-bind disconnect tombstones before checking the
exact name; bound leases are checked by immutable ID. Only a confirmed absence
releases a charge. The granted-but-never-bound live-connection case has no
deadline in §4.5; its held flock prevents pending reconciliation, so it remains
charged until disconnect and exact-name reconciliation confirms absence.
A missing or refusing local socket returns 3 with no fallback transport.
C3b-1 conditionally wires the executor when `executor_enabled = true`, while
C3b-2a wires the legacy-job and Docker providers. Keep the key false until
FD-067 is closed, run-gate 25.11.0 or later is released and deployed, and a live
retain and removal run on a host has passed (FD-097); the one exception to
keeping the key false until FD-067 is closed and FD-097 has passed is the
acceptance run on one named test host under "First enablement of the executor on
one test host", whose key is false again at its end and which closes FD-067 only
by the release, the deploy and the close-out after it. Check FD-104 first:
a job whose start was requested and never confirmed keeps its charge and has no
supported release, and what the tests then show for it (the submit's exit 70, the
retained charge, the worker's 70 and the recovery reason) is stated under
"Completion, cancellation and the enable checks"; the known limits FD-110,
FD-112, FD-120 and FD-121 are stated under "Known limits before enabling the
executor", with no live
host run. Check FD-109 as well: first enablement is allowed only on a host whose
recorded `guard_present` is false, measured on thrashguard's own config path (see
the guard-presence section); with presence true or unknown a cancel, the log
ceiling and the checkout ceiling cannot stop a running lane; the executor must
not be enabled there. Before enablement beyond that one test host, FD-130's
supported release path for a requested-but-unconfirmed start is required too. The
worker refuses `exec` and `host` lanes, and lanes whose member modes it cannot
determine, before runner start (FD-068, FD-069, FD-070). An ephemeral lane
whose script calls run-gate indirectly cannot be detected before start. With
the key absent or false, submit refuses with exit 2 before request record or
charge, while status and cancel of an admitted job answer exit 70 (executor
unavailable). C3b-1 does not install or enable host services; see the
executor section below.

Lane declarations and progress files are opened from trusted directory
descriptors with no-follow traversal of every component. Progress replies cap
each range at 8 MiB and return the matching `next_offset`; the client refuses a
larger response body. The host counts Assay candidates only when the opened
progress file is at most 8 MiB; larger files return `done: null` and a
non-empty `done_reason`, while smaller files omit `done_reason`. The scan is
bounded to the opened-size snapshot. Incremental counting remains FD-063.
Terminal status reads only `fleet-admission-terminal/1` and returns the
recorded completion time plus C3b-1's `verdict`, `exit_code`, `lane`, `api`,
`collected_at`, `result_sha256` and `result_size` when present. Older C2 records
remain readable; absent executor fields are unknown. Cancel of a terminal job
refuses with exit 2. For an executed lane, PASS requires agreement among the
request sha, host checkout line, Run-Gate event, exact-lane summary, process
status, and inspected container identity and checkout mount.
The worker observes and persists each `lane-started` container while Run-Gate is
running. A container gone at observation is an error; the short-lane race is
FD-067 and must be closed before enabling submissions. The worker confirms that
its scope contains only itself and that Docker has no running container with
this exact job label before it collects or releases the charge. The strict
persistent exec checkout-mount requirement still needs a real runner probe
(FD-070).

Cancel records intent only. The worker deregisters/thaws through the merged
thrashguard interface, sends TERM and waits for the lane process itself.
For a running lane whose recorded guard presence is true or unknown (null) and
with no callable `deregister` injected, it keeps the job in `stopping` with its
charge and checkout and sends no TERM, so the lane is not stopped and its
finalization defers (`executor_worker.py:2584-2626`, `:4029-4050`; FD-109).
After a cancel, finalization defers and the charge stays held while that worker
lives, and only while it lives: if the deferred worker dies, recovery completes
the job as ERROR and releases the charge after its scope and container proofs
(`recovery.py:177-250`; `test_recovery_releases_a_cancelled_job_without_consulting_guard_presence` in
`tests/test_recovery.py`).
Recovery also requires the worker's start to be confirmed (`start_confirmed`
`true`), a job state it can recover (`starting`, `running`, `lane-starting` or
`stopping`) and no ambiguous lane start (`recovery.py:180-186`). Those proofs are
the exact job scope reporting `ActiveState` `inactive` or
`failed` with its control group empty (`recovery.py:44-84`), the durable
request's digest and group matching the admission record (`:177-201`), and
`_container_proof`'s Run-Gate event read: exactly one `lane-verdict` as the last
event, naming the request's lane with a verdict inside the closed Run-Gate
verdict table and, only when a lane status was recorded, a process status equal
to it (`:375`), a `lane-started` event for that lane, the recorded container
observations, and a Docker inspection of every recorded id (`:336-455`): an id
Docker no longer knows passes (`:428-430`), a container that is running or
restarting fails, except that in exec mode the recorded persistent runner of that
lane may still be running (`:441-451`), and a container whose `Running` is
neither true nor false fails (`:451-452`). **They do not consult guard presence
at all: `recovery.py` names no `guard` fact.**

The same refusal covers the lane's log ceiling and checkout ceiling stops
(`:1054-1066`, `:1198-1218`), but only a cancel is refused: after a ceiling stop
alone the lane runs to its own end, then the job finalizes as ERROR from the
recorded lane error and releases the charge. That is test-proven:
`_finalize_lane` reads the guard only when `cancel_requested` is true
(`executor_worker.py:4021`), and
`tests/test_agent_executor.py::test_a_really_admitted_job_stopped_at_a_ceiling_completes_as_error`
runs a lane whose only stop request is a ceiling, with guard presence unknown and,
as its second case, true, through the real worker `run()` and the real
`AdmissionBook`, with the production wiring (no thrashguard client, so in both
cases nothing is deregistered and nothing is TERMed), and asserts the ERROR
terminal record and the removed admitted
record with its charge; the unit-level test
`::test_finalize_lane_without_a_cancel_ignores_guard_presence` pins the same
finalization with both presence values, but it stubs publication, so it proves
no release (FD-129 F3).
A cancel before the lane starts completes and releases the charge for any
presence value (`_cancel_checkpoint`, `:1378-1381`, then `_finish_unstarted`,
`:4132-4180`, which reads no guard fact;
`tests/test_agent_executor.py::test_a_really_admitted_job_cancelled_before_its_lane_completes_as_cancelled`,
tested with presence false; for other values this is from source).
Presence is
the value `HostJobExecutor.start` recorded in the job's `state.json` `guard`
block into the first record, before the worker is launched
(`executor.py:415-439`); it is a snapshot, and a later change on the host does
not reach a job already running. A host whose recorded `guard_present` is false
cancels normally: the worker reads that recorded value and sends TERM. First
enablement of the executor is allowed only on a host whose recorded guard
presence is false, measured on thrashguard's own config path (see the
guard-presence section); FD-109 stays OPEN for the true and unknown
cases, and no deregister client exists (`_worker_main` passes no
`thrashguard_client`, `executor_worker.py:4731`). A guard configuration that
appears on a host after the value was read does not affect a running job. New
jobs record true or unknown. A new job whose admission collection sees true is
admitted when its recorded guard state is `off` or `report`; unknown at admission
is refused (75, `admission.py:405-413`). The second collection at start can still
record unknown for an admitted job. A running lane of a job recording true or
unknown cannot be stopped by a cancel or a ceiling stop. Nothing in fleetd enforces the enable rule: it is an operator decision
the documents prescribe, and no code refuses `start` or admission on a presence
that is not false (FD-127).
The production worker refuses exec and host lanes before start
(FD-068). Were exec enabled, an exec-mode cancellation or an end without the
Run-Gate verdict proof could not establish that the in-runner process stopped,
so the job would remain charged and stopping (FD-068). A host-mode lane would
share the runner uid that owns the event file and could modify it (FD-069).

### Agent skills

The packaged skill source is `fleetd/skills/fleetd-campaigns/SKILL.md` inside
the wheel. The library verbs install a stamped copy plus an integrity sidecar,
so a modified copy is detected rather than silently overwritten:

```sh
fleet skills install                 # default: ~/.agents/skills and ~/.claude/skills
fleet skills install --harness claude
fleet skills install --dest /some/dir
fleet skills check                  # exit 1 unless every copy is current
fleet skills list --json
fleet skills uninstall --dry-run
```

## Adoption checklist status

`cli-extended audit` rows for this CLI, as of the registration commit. The
audit is mechanical; the two `manual` rows are judgements recorded here.

| Checklist row | Status | Evidence |
|---|---|---|
| AC-01 version source | pass | `CliIdentity.resolve(distribution="fleetd")`, no literal (`tests/test_cli_entry.py`) |
| AC-02 identity fields | pass | `FLEET` / `fleet` / long name in `fleetd.cli.identity` |
| AC-03 registered grammar | pass | every verb, argument and option is a `VerbSpec`/`ArgumentSpec`/`OptionSpec` |
| AC-04 synopsis overrides | pass | none; the synopsis is derived |
| AC-05 shadowed controls | pass | no consumer option reuses `--json`, `--dry-run`, `--traceback`, ... |
| AC-06 declared constraints | pass | `--candidates/--hosts/--demand` and `--campaign` are `required` in the specs |
| AC-07 configure callbacks | pass | none |
| AC-08 hidden options | pass | none |
| AC-09 SelectorList | not used | no comma- or space-separated name list exists in this CLI |
| AC-10 exception policy | pass | `unexpected_exceptions="report"` on every registry |
| AC-11 domain failures | pass | one mapping in `fleetd.cli._domain` → `CliFailure(exit_code=2)` (`tests/test_cli_boundary.py`) |
| AC-12 mutation safety | **manual, accepted** | `run`/`tick` are mutating without `--yes` or `--dry-run` because they are idempotent supervisors: `run` re-adopts jobs by deterministic name, `tick` is one scheduling step whose only state is the campaign's own versioned file, and an accidental repeat changes nothing a first call would not have changed. A confirmation prompt would break the controller loop that calls `tick` unattended. Destructive acts (`skills install` overwriting a modified copy) do require `--overwrite-modified`, a library-owned guard. |
| AC-13 shared prompts | pass | no interactive question is asked by this CLI |
| AC-14 output and `--json` | pass | `runtime.output`; every read verb declares `include_json` |
| AC-15 progress/colour | pass | no long operation renders progress; the library colour policy applies |
| AC-16 surface configured | pass | `[tool.cli-extended.clis]` in `pyproject.toml` |
| AC-17 surface check | pass | `cli-extended surface check` exits 0 (manifest, spec region, 130 reviewed cases, no open finding) |
| AC-18 syntax complete | pass | `syntax_complete: true` in `docs/cli-surface.json` |
| AC-19 skills packaged | pass | `fleetd/skills/fleetd-campaigns` as package data, no checkout install tree (`tests/test_cli_skills.py`) |
| AC-20 doctor | **manual, deferred** | needs a doctor only when it has an environment to verify. `facts collect` already *is* the environment report for a host (it emits `host-facts/2` with a reason for every unavailable value), and the controller's environment is the runner checkout it already refuses to guess. A separate `fleet doctor` would duplicate both; revisit if a third environment appears. |
| AC-21 contract tests | pass | `tests/test_cli_characterization.py` pins the pre-migration contract; `tests/test_cli_review_cases.py` replays the reviewed catalog |
| AC-22 pytest plugin | pass | `pytest_plugins = ["cli_extended.pytest_plugin"]` in `tests/conftest.py`. A focused run — a single test file, or the `campaign-contract` lane, which collects only `tests/test_campaign.py` — passes `--cli-case-partial`; `r0-r1` collects the whole suite and stays strict. |
| AC-23 invoker helpers | not applicable | fleetd's tests do not wrap `subprocess` for the CLI; they call `main()` and, where a real process matters, the library's helpers |
| AC-24 dependency declared | pass | `dependencies = ["cli-extended>=0.5.0"]`, no `package-dir` mapping |
| AC-25 no path hacks | pass | no `sys.path`/`PYTHONPATH` insertion in project sources |

## Collect and validate host facts

The facts command is read-only. A fixture root reads only the supplied files
and does not query the calling machine's systemd:

```sh
fleet facts collect --root ./host-root > host-facts.json
fleet facts validate host-facts.json
```

On a host, `fleet facts collect` requires `/etc/fleetd/facts.toml`. The file is
host-owned and must declare schema version 1, the control-plane slice, the
existing planner policy, and source paths. It may set
`control_plane.profile_reserve_bytes` to
the fixed fallback for that host profile; if omitted, fleetd uses the 768 MiB
compatibility profile constant. `--root DIR` maps both this config path and the
config's absolute source paths beneath `DIR`; tests can collect facts without
reading the calling machine. The Geekbench JSON path is host-owned config;
fleetd reads the record and never invokes Geekbench. It exports only the
matching model/count score fields. A missing, stale, or invalid record leaves
`speed` as `{"v": null, "reason": "..."}`. Collection emits
`host-facts/2`; measured and configured values use `{"v": value}` or
`{"v": null, "reason": "..."}`. `reason` appears if and only if `v` is
null. `schema`, `agent_version`, and `collected_utc` remain plain metadata.
`fleet facts validate` accepts `/1` for this migration release and `/2`, and
prints the schema it validated. The planner, campaign and CLI consumers read
`/2` only; a needed null value refuses with its recorded reason.

```toml
schema_version = 1

[paths]
geekbench_record = "/var/lib/mdt/host-facts/cpu-benchmark.json"
host_setup_env = "/etc/mdt/host-setup.env"
guard_config = "/etc/thrashguard/thrashguard.toml"
# guard_state is optional; thrashguard writes no file holding off, report, enforce or unknown, so leave it out.
checkout_root = "/var/lib/fleetd"
docker_root = "/var/lib/docker"

[control_plane]
slice = "ctl.slice"
profile_reserve_bytes = 805306368

[gate_slice]
slice = "dev-gates.slice"

[policy]
overcommit = 1.5
oversubscribe_max = 1.25
psi_refuse_some_avg10 = 25
max_lane_containers = 8
host_reserve_bytes = 805306368
planning_cap = 5
max_footprint = "large"
max_planned_bytes = 7516192768
max_upload_bytes = 1073741824
max_upload_store_bytes = 10737418240

[policy.footprint_charges_bytes]
tiny = 67108864
small = 268435456
medium = 1073741824
large = 4294967296

[policy.priority_classes_by_principal]
worker = ["dev", "gate", "campaign"]

[policy.disk_floors]
checkout = 1073741824
docker = 2147483648

[policy.admission]
queue_path = "/run/fleetd/queue"
wait_s = 30
settle_s = 5
```

`overcommit`, `oversubscribe_max`, and the PSI refusal threshold are explicit
host policy inputs, so an incomplete file fails with a field-specific error.
The added policy settings in this example are optional facts: omitting one
does not supply a default and emits null with a `not-configured` reason. Install
a fleetd release that accepts `policy.max_upload_store_bytes` before adding
that key to the closed host config; configure it before enabling `put` on the
host. Until it is configured, `put` refuses with exit 2. The
`host_reserve_bytes` setting is emitted once as `memory.host_reserve_bytes`;
the other policy settings remain under `policy.*`. `planning_cap` is the
configured policy value; `cpu.planning_cap` is separately derived from the
gate-slice CPU limit. Checkout and Docker roots enable `disks[]` collection;
without either configured root, the disk list is null with a reason, and a
missing per-disk floor is null in that disk's row.

The optional admission policy keys `aging_s`, `legacy_charge_bytes`, and
`legacy_planned_cores` are accepted by the C3a source. They are positive
seconds, bytes, and cores respectively, and `/2` records their unit and
`/etc/fleetd/facts.toml` source. Omission produces a null fact with a reason;
it does not create an admission default. Add these keys to a host's config only
after installing a released fleetd version that accepts them, because the
config schema rejects unknown keys. In particular, do not copy the keys from
this unreleased worktree into a host config before that release is installed.

The host role is read from `host_setup_env`, which points to the existing
host-owned `HOST_ROLE` setting. `max_lane_containers`, `guard_state`, and
`ksm_optin_shim` may be omitted; their facts stay null with a reason. The
collector reads guard config plus lexically ordered `.toml` drop-ins for its
digest and reads runtime state from its configured source. It reports
`guard_present`, `guard_state`, `config_digest`, and `frozen_units` but does not
apply guard rules. Freeze events are not collected yet, so
`guard.frozen_units` is null with a reason: `thrashguard-absent` only when the
config path is proven not to exist, `guard-presence-unknown: ...` when it
cannot be checked, `not-collected` otherwise. `guard_present` follows the
three-valued rule above. It reads cgroup v2 controllers,
configured slice presence and `cpu.weight`, PSI, load averages, swap counters,
and KSM sysfs values. It also reads
`MemoryMin` for the fixed, bounded `CONTROL_PLANE_SERVICE_UNITS` list in
`fleetd.contracts` with `systemctl show -p MemoryMin`. A fixture root does not
invoke systemctl; its service entries remain null with reasons. `0`,
`infinity`, unset, and failed queries are not reported values.
`memory.total_bytes` is raw `MemTotal`. Each listed unit's row also carries its systemd `load_state`
(`null` with a reason when it was not queried). Planning resolves one term per
listed unit: the reported positive value, that unit's documented per-service
default when the fact is missing or implausible, or `0` when a declared-optional
unit is absent (`LoadState` `not-found` or `masked`). `reserve_source` is
`service-memory-min` when every term was reported and `per-service-default`
otherwise, with `reserve_missing_services` naming the units that were not
reported. The per-profile fixed constant
(`reserve_source = "profile-constant"`) is used only when no per-service fact
exists at all (every row is a failed query). The collector
reports the parent slice's `memory.min` as `control_plane.memory_min_bytes`; the
planner ignores that field, in `/2` as in older `/1` facts. KSM
swappiness-argument support is unknown because the collector makes no write
probe.

## Plan a candidate set

The collector records a reason when the host role source or
`max_lane_containers` is unavailable. Planning requires both values, so
collection can succeed while the planner refuses an incomplete host
configuration. Unknown role strings are also rejected; only `dedicated-dev`
and `shared-prod` are accepted.

The candidate table identifies candidates and their source files. Candidate
IDs must be the lowercase 64-character SHA-256 digests emitted by native
Assay R2. Each candidate may carry its own measured RAM, elapsed seconds,
measurement host, and retry evidence. Measurements are optional; absent
values fall through to same-file and lane medians, then the lane demand
declaration.

The demand file may declare the Assay baseline wall time in seconds. Fleetd
adds this value to the first stall window; if it is absent, fleetd uses
completed baseline measurements from the same host.

```toml
schema_version = 1

[lanes.r2.demand]
unit = "candidate"
instance_memory = "250m"
unit_memory = "120m"
unit_memory_high = "600m"
unit_seconds_ref = 95
efficient_upper_bound = 2
baseline_seconds = 400
```

The input envelopes are closed and versioned. Candidate files use
candidate-table/1; host files use fleet-host-set/1. The host envelope
contains { "id", "facts", "other_running" } per host, with optional f_h.
facts is a validated host-facts/2 record from fleet facts collect.
The planner reads `/2` `cpu.online` and `memory.total_bytes`, and refuses
`/1`; legacy `/1` `cpu.for_lanes` and `memory.for_lanes_bytes` are therefore
accepted only by `fleet facts validate` during the migration release and no
longer affect placement.
other_running is always explicit (use [] when empty) and each row gives the
job id, expected memory charge, worker count, and container count. Every
running name present in facts.jobs must be represented. f_h defaults to 1.0
and must be in [0.5, 2.0]. The files
[candidate-table.valid.json](../tests/fixtures/candidate-table.valid.json)
and [fleet-host-set.valid.json](../tests/fixtures/fleet-host-set.valid.json)
show the exact input shapes.

The planner refuses a host whose role is shared-prod or unknown, as well as
hosts with unknown physical lane memory, CPU, or PSI admission facts. Missing
or partial service values, including an absent control-plane slice, do not
refuse the host: the host profile's fixed reserve is applied, and the plan
lists each service without a positive value. The default profile constant is
768 MiB, the former lower bound and above the measured 450–500 MB near-idle hot
RSS on the two 8 GiB hosts. A host profile can provide its own fixed value;
reserve selection does not use `MemTotal`, `MemAvailable`, or measured RSS.
Calibration of profile constants from measured p95 under load remains open as
[FD-007b](../KNOWN_ISSUES_TODO_BACKLOG.md#fd-007b-calibrate-profile-reserve-from-measured-p95-under-load).

```sh
fleet plan r2 \
  --candidates candidates.json \
  --hosts hosts.json \
  --demand lane-demand.toml
```

Normal output is stable JSON with host capacities, assigned candidates,
batches, and ETA. Add `--commands` to print self-contained host sections. Each
section writes one batch's candidate IDs beneath `.assay/fleetd-plan/` and
then invokes the existing Run-Gate selector:

```sh
fleet plan r2 --candidates candidates.json --hosts hosts.json \
  --demand lane-demand.toml --commands
```

The selected candidate files are consumed by Run-Gate as
`--only-candidates FILE`. A section has one command per batch, with
`--jobs` no greater than the planned worker slots. Batches run serially because
selected-only invocations in one checkout share the lane's in-flight record
and Assay state store. A retry command uses `--jobs 1`. Run only the matching
`# host <id>` section from that host's lane checkout; the output has no
transport and running every section in one shell sends them all to that one
machine. `fleet plan` itself writes no files; the copied section creates the
candidate files beneath `.assay/fleetd-plan/`.

Assay reports candidates left out of an `--only-candidates` selection as never
started, so the claim is `PARTIAL` and Run-Gate exits 4 (`BUDGET_EXCEEDED`).
The generated script accepts exit 0 or 4 so the next batch runs, and stops on
any other result. Exit 4 cannot tell a normal partial selection from a batch
that really exhausted the lane budget, so the script does not prove the
selected candidates finished; the whole-lane closeout below executes any that
did not. Exit 2 (for example a crashed candidate) and exit 1 stop the section.
An unplaceable candidate or a host refused by the PSI
admission threshold is reported in the plan with a reason, never silently
dropped. Each batch keeps the design's wave accounting in JSON, while one
selected-only invocation pays the baseline once for that batch.

The planned `--jobs` value is bounded by the lane's efficient upper bound.
Run-Gate can refuse `--jobs > 1` when the lane does not use a supported cheap
clone workspace. Fleetd's host-specific `B_h` is not passed through the
current selected-candidate interface; the command does not enforce that
per-host budget. Runtime admission is still provided by the host and lane's
existing Run-Gate, Assay, and cgroup limits (FD-003). The future Run-Gate
campaign client must pass the host budget into Assay admission or establish an
equivalent enforced bound before treating the planner's wave proof as an
execution guarantee.

## Run and collect a lite campaign

For automated dispatch, generate the plan from a clean Git project. The plan
then includes the full commit and project path that the runner must have in
its persistent checkout. Host IDs in `hosts.json` are local aliases already
configured for the hx wrapper; the repository contains no alias table or host
address. Prepare the runner checkouts and scripts through the existing runner
workflow before dispatch.

```sh
fleet plan r2 --candidates candidates.json --hosts hosts.json \
  --demand lane-demand.toml > plan.json
fleet run plan.json --transport hx --campaign r2-week46
fleet status r2-week46
fleet tick r2-week46
fleet collect r2-week46
```

`fleet run` starts the first available batch on each planned host and returns.
It can be invoked again after a controller restart; the same named jobs are
probed and re-adopted. The plan's host slot limit is respected. `fleet status`
refreshes progress, candidate rate, and the ETA blended from planner and
observed rates. `fleet tick` makes one scheduling step; the caller decides
when to call it again. Fleetd does not run a daemon or a hidden polling loop.

If a host cannot be reached, stall time pauses. More than 30 minutes without
contact marks it `LOST`; the next `tick` re-plans unfinished IDs from both
running and never-started queued batches on the reachable planned host with
the largest alone-capacity. Planned idle hosts are probed and may receive that
work. A batch becomes `STALLED` after the larger of the 15-minute floor,
three times its predicted p95 candidate time on that host, and three times
that host's observed p95 candidate time. The first window also includes the
declared `baseline_seconds` or the host's measured baseline. A batch that
exits, goes missing, or stalls without finishing any candidate becomes
`FAILED`; status shows the reason and collect marks its candidates missing
with the exit code when one is available. A batch that made progress can be
re-queued without an attempt cap.
Matching job names are idempotent. If the plan's sorted candidate list
changes, the digest and job name change; the old job is stopped before
replacement work starts.

The runner stores each candidate list below the selected project in its
persistent checkout. The first detached command writes the full list digest
before starting `run-r2-campaign.sh`; a probe can recover the digest from the
uploaded ID file during that startup window. Each runner job records the
append-only progress file's start and end byte offsets. Probe matches the byte
range and the job's candidate IDs, then uses that job's verdict for candidates
resumed by Assay. This prevents an older campaign's records on the same commit
from counting as new progress. Probe sends file paths instead of large
candidate arrays, resolves the Assay lane from the checkout's `run-gate.toml`,
and reads that lane's `progress-<assay-lane>.jsonl` in the project `.assay`
directory. This is the plain-run layout and does not depend on an instance
`progress-file` pointer.

`fleet collect` writes one combined `fleet-campaign-result/1` JSON file and a
Markdown report under the state directory. Each candidate has one owner, the
earliest finished record; additional host or batch copies are counted as
duplicates and ignored. The report includes totals, per-host wall time and
rate, failed batches, and missing artifacts/candidates. A verdict entry whose
process-tree evidence says `not-started` stays `missing` with a distinct
reason; ordinary `budget_exceeded` and `hung` outcomes remain timeouts. A
transport or contract error marks only that host `ERROR`, and the next tick
continues supervising other hosts. The state directory defaults to
`$XDG_STATE_HOME/fleetd/campaigns` or
`~/.local/state/fleetd/campaigns`; if you pass `--state-dir` to `run`, repeat
it on every later command. Keep this local JSON state outside Git. State
schema 2 records monotonic and UTC timestamps plus the controller boot ID.
Same-boot deadlines use monotonic time; after a reboot they use UTC elapsed
time. A backward UTC correction is clamped to zero and delays detection. A
forward UTC correction counts as downtime and can advance detection after a
reboot.

The campaign client passes its generated `--jobs` and `--only-candidates`
arguments only; arbitrary Run-Gate options such as `--base` and
`--carry-over-main` are outside this MVP. Project paths follow the runner's
relative-path rule and cannot contain `..` within a component. hx timeouts and
unreachable results pause stall time; identity-check and guard refusals (exit
97/98) remain errors instead of being treated as host loss.

MVP-B-lite collects candidate verdicts but does not combine remote Assay state
stores into a strict whole-lane verdict. Use the manual state-copy and
Run-Gate closeout below when that merged store is required. Assay owns the
manifest and strict store combination (B544/B565) and the baseline cache
(B542); Run-Gate's pass-through is RG-277. The restricted forced-command host
entry (CIU-218), daemon (FD-009/FD-011), and thrashguard job registration
(TG-1/FD-012) remain follow-up work.

After all host sections finish, copy each host's whole same-judge Assay state
store to its own directory beneath the final checkout's ignored
`.run-gate/collected/`. The store to copy is the directory each batch run
prints as `run-gate: state directory: <path>`. By default that is
`<repo>/.run-gate/assay-state/<project>/`, where `<repo>` is the checkout that
owns the shared `.git` and `<project>` is the planned lane's project directory
relative to it (a linked worktree inside `<repo>` adds its own path prefix, and
an environment with a declared `state_root` moves the store there), so copy
the printed path rather than reconstructing it. Copy that directory as a
whole, for example to `<repo>/.run-gate/collected/host-small/`. Then run a
whole-lane closeout without `--only-candidates` from the lane's project
directory; Run-Gate merges the copied records and executes any remaining
candidates before writing the complete verdict:

```sh
run-gate r2 \
  --merge-state "<repo>/.run-gate/collected/host-small" \
  --merge-state "<repo>/.run-gate/collected/host-large"
```

Replace `<repo>` and the example host names with your checkout and the hosts
in the plan. A relative `--merge-state` path resolves from the current
directory (the project directory), not from `<repo>`. The source paths must be
directories beneath the checkout or judged worktree. `--batch-multiplier N`
changes the batch target from its default of 4 × worker slots.

Run every host section with the same lane commit and tester image. Run-Gate's
`--merge-state` imports only records for the current judge identity; records
from a different commit or image are ignored and those candidates run again at
closeout. Compare the closeout's candidate counts with the planned list before
using its elapsed time as the campaign ETA.

The host arithmetic uses one term per service in the fixed list: the reported
positive `memory_min_bytes`, that service's documented default when it reports
none (or a value above its documented sane ceiling), or `0` when a
declared-optional unit is absent from the host. A missing mandatory fact is
therefore replaced by its documented floor, not by zero, and the reserve never
falls below the sum of what was actually reported. The fixed profile constant
(768 MiB when the host config has no override) applies only when no per-service
fact exists at all. An implausible report is refused with a reason instead of
being summed, and the per-service provenance appears as `reserve_services`.
The legacy parent `control_plane.memory_min_bytes` is accepted but ignored.
`P = memory.total_bytes - reserve_h`, O = other running charges + one
campaign instance's `instance_memory`, and B = P × overcommit - O. Each host
plan and campaign status record `reserve_bytes`, `reserve_source`, and
`reserve_missing_services` so the input to P is visible. Worker slots are the
CPU-based count after other workers, bounded by the lane's
`efficient_upper_bound`. The manual planner reserves one campaign slot per
host; parallel slots need the future supervisor (FD-006). Shared placement
also applies the physical candidate cap: a candidate never exceeds P - O.
Expected sums in each wave, including an alone or retry wave, must fit B. Overcommit increases
only that sum budget; it never increases a candidate's physical cap.

RAM class is low when a candidate's expected charge is no greater than the
smallest host average budget b = B / W; all other candidates are high. The
planner places constrained and longer candidates first, honors each host's
mix limit where possible, and flags the assignment when no eligible host can
keep the mean within b. It builds batches around 4 × W, interleaving high and
low candidates. A candidate with memory-crash evidence is retried once on the
host with the largest physical alone cap, only if its charge also fits that
host's sum budget.

Elapsed measurements are normalized with the source host's single-core
score. Time is compared only when Geekbench major, exact version, and
baseline score agree. Host ETA applies baseline / single_core × f_h; multi-core
scores are not used. Missing or incomparable timing leaves placement intact
and reports ETA as unavailable with a reason.

The lane demand is a `[lanes.<lane>.demand]` table. Released Run-Gate (25.6.0)
refuses `demand` as an unknown lane key, so do not add it to a project's
`run-gate.toml` yet; keep it in a separate TOML file that you pass to
`--demand`. Run-Gate will accept the table in its own file when RG-275 lands
(see [RG-276](../../run-gate-project/KNOWN_ISSUES_TODO_BACKLOG.md#rg-276-the-run-gate-campaign-plan-client-is-not-implemented)).
The example below is such a standalone file:

```toml
schema_version = 1

[lanes.r2.demand]
unit = "candidate"
instance_memory = "250m"
unit_memory = "120m"
unit_memory_high = "600m"
unit_seconds_ref = 95
efficient_upper_bound = 3
```

Keep `efficient_upper_bound` at or below the native R2 lane's
`judge.mutation.jobs_max`. The standalone planner validates and uses its demand
file but cannot derive that authoritative lane value yet; the follow-on Run-Gate
client will derive or refuse a mismatch (see [FD-002](../KNOWN_ISSUES_TODO_BACKLOG.md#fd-002-demand-upper-bound-is-not-joined-to-assay-inventory)).

The schema accepts `candidate`, `worker`, and `run`, but this R2 candidate
planner currently requires `unit = "candidate"`; it refuses the other valid
schema units until their placement meaning is defined. Memory accepts positive
integer bytes with `B`, `k`, `m`, `g`, `kib`, `mib`, or `gib` suffixes.
See the [specification](SPEC.md) and [design choices](DESIGN-GUIDE.md).

## Declare the campaign scope

The default R2 scope is the lines changed since the tool's previous release
tag: a candidate is in scope only when its start line is an added line of that
diff. Generate the id file Run-Gate consumes with `--only-candidates`:

```sh
assay plan r2 --json > plan.json
fleet scope r2 --plan plan.json --repo . --from-tag tool-v1.4.0 \
  --out .run-gate/r2-candidates.txt > scope.json
run-gate r2 --only-candidates .run-gate/r2-candidates.txt
```

`fleet scope` exits `0` when it produced a scope, `4` when the release changed
no mutation target line (`nothing-to-judge`, and `--out` refuses to write an
empty file), and `3` when a rolling cursor no longer describes the list. Each
of those prints its `fleet-r2-scope/1` document on stdout, so redirect it to
keep the record; a bad argument or a refused `--out`/`--write-cursor` exits `2`
with the reason on stderr and writes nothing.

To run a rolling whole-target baseline instead — every release judging the
next slice of the whole list — commit this file beside the project's
`run-gate.toml`. Without it a project keeps the default:

```toml
schema_version = 1

[r2]
mode = "rolling-whole-target"
slice_size = 40
reserve_percent = 25
cursor = ".assay/r2-scope-cursor.json"
note = "each release judges the next 40 candidates"
```

Then pass the cursor through. The cursor is keyed by **file content**, not by
candidate id: each marked path records the git blob id of the content it was
judged at plus the candidate keys judged there, so an edit to another file
never invalidates the sweep. A release that edits a target file judges that
file **whole** (its candidates are due again), and a file whose content did not
move keeps its marks:

```sh
fleet scope r2 --plan plan.json --repo . --from-tag tool-v1.4.0 \
  --cursor .assay/r2-scope-cursor.json \
  --write-cursor .assay/r2-scope-cursor.json \
  --out .run-gate/r2-candidates.txt > scope.json
```

The scope's `slice` object is the accounting: `changed_files`/`changed_candidates`
(candidates due again because their file content moved), `never_judged_candidates`,
`pending_candidates` (not yet judged in this content), `judged_candidates`,
`retired` (paths whose candidates left the plan, with their reason), and
`new_pass` (a finished sweep restarting). Nothing is dropped silently. The
changed candidates and the sweep share `slice_size`, and `reserve_percent` of
it (default 25, set in `[r2]`, `0` restores the changed-first slice) is
reserved for the non-changed remainder (never-judged and the pending
candidates of a half-judged file, in path order), so a target edited every
release still sweeps (FD-038). The slice also reports `reserve_percent`,
`reserved_candidates`, `deferred_changed_candidates` and `deferred_changed_files`
(each changed file whose candidates did not all fit, with `candidates` and
`deferred_candidates`); a deferred file keeps its mark and continues next
release. Changing the reserve changes what the next release judges.

`--mode changed-lines|rolling-whole-target` overrides the declared mode. A
cursor written by an older producer (`fleet-r2-scope-cursor/1`) is refused with
its migration; `--rebaseline` is that migration: it discards the marks and
starts one new pass from the current content. Reach for it when you *intend*
to restart the sweep, not to make a changed list fit.

An empty rolling scope is `nothing-to-judge` with its reason (exit 4): either
the lane plans no candidate at all, or — the one normal case — the whole target
is empty because nothing was planned. A finished sweep is never reported as
empty: it starts a recorded new pass.

## Size the campaign from measured units

Sizing needs the per-worker unit in the demand file. Keep
`efficient_upper_bound` at or below the native lane's
`judge.mutation.jobs_max`:

```toml
schema_version = 1

[lanes.r2.demand]
unit = "candidate"
instance_memory = "250m"
unit_memory = "120m"
unit_memory_high = "600m"
unit_seconds_ref = 95
efficient_upper_bound = 3
baseline_seconds = 400
worker_memory = "120m"
worker_cpu = 1
instance_cpu = 1
```

```sh
fleet sizing plan.json
fleet sizing plan.json --measurement r2-week46.measurement.json
```

The first call sizes from the lane's declared estimate and reports
`"basis": "declared"`; the second uses a finished campaign's own medians and
reports `"basis": "measured"`. Each shard row states its `candidate_count`,
`jobs`, `estimate_seconds`, `margin`, `budget_seconds` and `outer_budget_seconds`,
so a lane's `budget` and the Run-Gate outer bound come from one derivation. A
measured budget uses the per-candidate mean and a margin derived from the
measured spread (`seconds_statistic`, `margin_source` and `dispersion` say so);
`--margin` overrides that margin. The budget is an estimate: a shard that
reaches it stops, and the remainder continues in a later instance. Override
policy numbers with `--margin`, `--minimum-budget`, `--startup-allowance`,
`--per-candidate-seconds` and `--per-candidate-memory`.

## Record what a candidate cost

```sh
fleet collect r2-week46
fleet measurement r2-week46
```

`fleet measurement` writes `<campaign>.measurement.json` beside the campaign
result in the same state directory. Each planned candidate carries its
`outcome_bucket`, `elapsed_seconds` and `memory_peak_bytes`; the `summary`
keeps medians over `killed` and `survived` candidates and the additive
per-candidate sum fields (`cost_candidates`, `cost_seconds_sum`,
`cost_seconds_mean`, `cost_seconds_stdev`, `cost_seconds_max`) over every
candidate that occupied a worker, `budget_exceeded` and `hung` ones at their
bound. A candidate the cgprofile
observer could not measure keeps `null`, never `0`, and the summary reports
`memory_measured_candidates`, so you can see how much of the number is
observed. The probe and collector preserve this peak from the real progress
record through duplicate ownership. Pass that file to
`fleet sizing --measurement` next time.

Strict shard merging belongs to assay: use `--merge-shard-store` (driven by
run-gate's `--merge-shards N`) with B565's `strict-shard` policy. Fleetd copies shard stores but does not compare
identities or synthesize a merge document. Guard rule validation belongs to
thrashguard (TG-1); fleetd only reports `guard_present`, the configuration
digest and owner-emitted runtime state in `host-facts/2`.
