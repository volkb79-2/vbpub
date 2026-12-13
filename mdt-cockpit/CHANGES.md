# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

### Added
- **`scripts/rollout-cockpit-tools.sh` — carry a newer published first-party tool into a running
  cockpit without an image rebuild.** The image is rebuilt on its own cadence, so `/opt/mdt/venv`
  drifts behind published `cmru`/`run-gate`/`ciu` wheels. The venv is root:`mdt` 2775 and the
  runtime user is in group `mdt`, so an in-place `pip install` works without sudo and persists
  until the container is recreated. The script fetches each `--tag <name>-v<version>` wheel from
  its public GitHub Release, verifies it against the release's own `.whl.sha256`, installs with
  `--no-index --no-deps`, and records the result in `/opt/mdt/venv/.cockpit-tool-rollouts.json`;
  the image's `first-party-wheels.json` is left untouched because it records what the image
  shipped. Documented in `docs/DEVCONTAINER-MECHANISMS.md`; a container recreate reverts a
  rollout, so it is re-run after a recreate until a rebuild carries the newer wheels.
  Applied 2026-12-09 to v1001 and r1002 (cmru 7.4.0→7.5.0, run-gate 25.7.0→25.10.0, ciu 7.26.0→7.28.0).
- **tmux extended keys: Shift+Enter now inserts a newline in `pi` (and terminal-features `extkeys`).**
  `customization/tmux.conf` (installed to `/etc/tmux.conf` by the Dockerfile) never set `extended-keys`,
  so tmux ran at its default `off` and, per tmux(1), "reports only standard keys": the outer terminal's
  Shift+Enter was reduced to a plain CR before the pane, so TUI agents that request xterm
  `modifyOtherKeys=2` (pi writes `ESC[>4;2m` and parses `ESC[13;2u`) saw Enter and submitted instead of
  inserting a newline. Claude Code was unaffected (it has its own native Shift+Enter path). The file now
  sets `terminal-features ",*:extkeys"` (tells tmux the outer terminal supports extended keys),
  `extended-keys on`, and `extended-keys-format csi-u` (the form pi parses; `xterm` emits
  `ESC[27;2;13~` which it does not). `extended-keys` is server-scope, so it takes effect on the next
  server start (a devcontainer rebuild or a fresh tmux server); a live server keeps what it booted with. The
  block carries a comment with the byte-level test (raw-read `\x1b[13;2u` vs a plain `\x1b\r`).
- `mdt-docker-auth`: the docker.io credential source for a VS Code devcontainer's shell. Measured
  2026-12-04: the Dev Containers extension's `credsStore` helper forwards over the Unix socket of the
  window that last connected (`$REMOTE_CONTAINERS_IPC`); a terminal from another window gets `err: exit
  status 255` on every lookup, so plain pulls, BuildKit base-image resolves and `docker login` all fail,
  and `credsStore` outranks `auths`/`credHelpers` (docker/cli `resolveAuthConfigFromImage`), so no inline
  login can paper over it. `env` applies the configured generation's socket, `check` classifies the source
  (`ok`/`env`/`failing`/`absent`, `list` only, never `get`), `repair --source` logs in through the store
  from `DOCKERHUB_USERNAME`/`DOCKERHUB_TOKEN` (detaching an entirely dead store with a 0600 backup), and
  `sessions [--end-stale]` lists or SIGTERMs the leaked Dev Containers server generations (11 generations,
  ~90 MiB on this devcontainer). `customization/profile.sh` evaluates `env` in interactive shells;
  `mdt doctor` reports `check`'s verdict instead of the old config-key guess that read a dead store as
  "cannot confirm" and an old generation's answering `list` as a login. New script
  `scripts/mdt-docker-auth.py`, installed as `/usr/local/bin/mdt-docker-auth`; tests in
  `scripts/test_mdt_docker_auth.py`. Documented in README ("Docker Hub login"), CONSUMERS ("Docker Hub
  login") and DESIGN-GUIDE ("Docker Hub login has one holder", new measured subsection).
- `mdt-tmux`: inspect, reconnect to, and clean up the per-terminal tmux sessions a VS Code
  reconnect leaves behind. Every VS Code terminal starts its own `vscode-<UTC>-<pid>` session; a
  reconnect starts *new* ones and leaves the old ones, so a container accumulates empty remnants
  beside the sessions that still run agents. The tool reads each session's panes and process trees
  and classifies it AGENT / LIVE / REVIEW / IDLE / OTHER: AGENT (an agent runs there, or a pane's
  `pane_current_command` names one), LIVE (a non-shell foreground group on the pane PTY), REVIEW
  (shells only, but one still holds a background job or shows a job notice, the usual leftovers of a
  stopped `claude -p`), IDLE (empty shells, the only cleanable class), OTHER (a dead pane or no
  readable pane). `list` prints the table (`--all` process trees, `--json` data); `clean` asks per
  session (`--yes` for the set, `--dry-run` to look) and never offers the terminal's own session,
  an attached one, or one named in `~/.config/mdt-tmux/tmux-keep`; `go` switches the calling
  terminal's client with `tmux switch-client` (the template's `tmux new-session` client cannot
  nest an `attach`) and ends the empty session that tab created; `init` installs client-attached/
  detached hooks that record `~/.local/state/mdt-tmux/history.db`, the only way to say after the
  fact whether a reconnected tab reattached a live session. The attach hook also runs `mdt-tmux
  prune`: an empty tab session the record shows no terminal on any more is ended (never an agent, a
  job, a keep entry or a named controller session), so the other tabs of a reconnect clean up
  after themselves; `prune --dry-run` prints that set. The record's session fields come from
  `#{q:session_name}`/`#{q:session_id}`: this tmux's `hook_session_name`/`hook_session` expand to
  nothing, which shifted the fields and made an attach record unreadable. New script
  `scripts/mdt-tmux`, installed at `/usr/local/bin/mdt-tmux`; tests in `scripts/test_mdt_tmux.py`
  against a scripted tmux. Documented in README ("VS Code terminal sessions"), CONSUMERS
  ("Persistent VS Code terminals"), DEVCONTAINER-MECHANISMS §9 and `customization/README.md`.
  Failure paths say what happened and exit non-zero rather than look like an empty result: a
  missing or non-executable `MDT_TMUX_BIN` is named instead of reported as "no server", a
  `list --json --all` is a usage error, `init` reports a hook tmux refused and `prune` a session
  it could not end, `clean` treats end-of-input as "keep the rest" instead of a traceback, and
  `go` lists its candidates by id AND name (session name and tab time/pid) when a target is
  ambiguous or unknown.

### Added

### Added
- `claude-od`: Claude Code on either Open Design account (Github2 or Volker) for `deepseek-v4.1-flash-eco` and its siblings. The launcher ships as `/usr/local/bin/claude-od` (`customization/claude-od`), reads the route facts from `~/.config/claude-od/settings.json` (shipped default `customization/claude-od.d/settings.json` at `/usr/local/share/mdt-cockpit/claude-od.d/`), and takes the API key only from `~/.env.ai` (`OPENDESIGN_API_KEY_GITHUB2`/`_VOLKER`), exporting only the selected account's key. It sets no `CLAUDE_CONFIG_DIR`, so Open Design sessions land in the same `~/.claude` store as subscription sessions and `--resume` crosses routes. `ANTHROPIC_BASE_URL` stays at the host root (no `/v1`, which Claude Code would turn into `/v1/v1/messages`): the launcher refuses a `/v1` base by name instead of letting the gateway's 404 surface as "the model may not exist". `ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` and `ANTHROPIC_PROFILE` are cleared for the process. Model aliases map `sonnet`/`opus`/`haiku` to `deepseek-v4.1-flash-eco`/`deepseek-v4-pro`/`deepseek-v4-flash`; `autoCompactWindow` is 200000 because Claude Code assumes a 1M window for unknown models while the route's budget is 328000. The launcher pins the base URL itself and refuses any other value from BOTH the environment and the settings file's `env` block — a settings block overrides process env, so checking only the shell would have passed a `/v1` value hidden in the file straight through to the gateway (found in review, reproduced, and now refused by name). `CLAUDE_OD_PYTHON` selects the interpreter that reads the env block (`-I`, so no `PYTHONPATH` or user site). Docs: README, DESIGN-GUIDE ("An Open Design account is a key, not a second sign-in"), CONSUMERS, AI-HARNESSES (route table plus the per-protocol base URL rule) and `customization/README.md`. Tests: the launcher joins `test-render.sh`'s `bash -n`/shellcheck set, the shipped settings copy joins the runtime byte-identity table, and the docs-in-sync vocabulary and anchor checks cover the new public names.

### Changed
- host-setup acceptance kit v2, fix round 10 (P-plat-19m): measured `.slice` floors are reported as INFO and never added to `DEV_HOST_MEMORY_MIN`; the installed slice MemoryMin stays unchanged.
- host-setup acceptance kit v2, fix round 9 (P-plat-19m): setup reads `avail_operations` as one operation per line and accepts `paddr` anywhere in the list, reporting all operations on refusal. Read-only preflight checks the running kernel config for `CONFIG_DAMON_PADDR=y` when readable and warns when it is absent or unreadable; the live sysfs check remains authoritative.
- host-setup acceptance kit v2, fix round 8 (P-plat-19m): setup, the post-warm-up step-0 boundary and later step boundaries enumerate fresh leaf identities and rewrite the complete DAMON scheme inputs with bounded retries. Samples only read the committed schemes; a unit whose path/inode set changes gets no row for that step, while other units continue and a later boundary can measure it again. Step-local topology drops no longer create a run-wide refusal, and eval prints the drop reason on an untested candidate. `user.slice` may remain untested when session scopes change during a step. The smoke pytest invocation reports its 25 slowest tests and dumps thread stacks after a test has run 120 seconds, without changing its lane budget or silence timeout.
- host-setup acceptance kit v2, fix round 7 (P-plat-19m): each DAMON sample and step refresh re-enumerates leaf identities by cgroup path and inode, records topology changes/drops, and leaves an incomplete unit's floor unproved; retries wait 0.1 s by default and can be disabled in tests. Setup immediately turns off a kdamond it successfully started when the following WAL append fails, with manual recovery documented for the crash gap. The post-run instructions now require the collected run unit to report exactly `inactive` before the restart trap is armed.
- host-setup acceptance kit v2, fix round 6 (P-plat-19m): repair the smoke fixtures' `/proc/iomem` input; run the full declared warm-up and derive the dummy cap from it; keep control-pass aborts informational; map DAMON schemes by `memcg_path`; retry transient cgroup enumeration/configuration/sampling; protect restore from stopping a daemon without a successful kit start record; and align the test model with running-only DAMON commands and resolvable memcg paths. The standalone root-run instructions now check Docker inspect status, reject grep errors before installing SSH cleanup files, define their own SSH key, use one-shot journal output, and treat journal evidence as authoritative after `--collect`.
- `smoke` lane budget 6m -> 15m (P-plat-19m), about 2x the measured worst case: 6m was exceeded with no test failure on both gate hosts under load (1615 of 1659 tests on r1002; 1298 and 1390 on v1001, the latter on the last head that had passed), while the unloaded suite took 157 s. Every wait the accept kit's tests pay is now bounded as well.
- host-setup acceptance kit v2, fix round 5 (P-plat-19m): create context 0 before reading its operations; model `nr_*` child creation in the DAMON fake; preflight the cgprofile endpoint, DAMON sysfs and DAMON_STAT before configuration; and record daemon/context ownership before growth so restore returns counts only when the recorded kdamonds are off and the counts still identify the kit's object. A failed live refresh or sample now stops the step as INCONCLUSIVE. The root-run instructions archive the exact cockpit commit with a host-side checksum, forward published `CGPROFILE_*` values to the transient unit, and set up/clean the restricted loopback SSH key. `/proc/<pid>/stat` parsing now uses the fields after the final closing parenthesis.
- host-setup acceptance kit v2, fix round 4 (P-plat-19m): install and reconcile use a shared accept lock so install's held lock is not mistaken for a live squeeze; the exclusive run still blocks both. A stale WAL that cannot be fully restored now refuses before the new run appends or truncates evidence. systemctl, SSH, Docker, journal and cgprofile probes are bounded; missing restart counts, WAL failures and cgroup write failures remain INCONCLUSIVE with no K proposal, while safety guards and bound_min remain FAIL. Dockerd now requires rc 0 and a version-shaped value. The daemon reload check bounds both cleanup removals. Docs correct the first-WAL-line restore rule and pass the SSH target through `systemd-run`; tests use an elapsed-relative psi assertion.

### Added
- host-setup acceptance kit v2, the squeeze test and the DAMON floors (P-plat-19m, `host-setup/tools/accept/`; design `host-setup/docs/DESIGN-ACCEPT-KIT-V2.md`, corrected from the P-plat-19k r2 review). `accept-run.sh` is rewritten around **one** dummy container in `dev-gates` that grows by exactly 128M per step on `SIGUSR1` while `memory.min` keeps its protected part resident, so `dev.slice` stays at its ceiling and the **host reserve** K shrinks: steps 0-6, 300 s dwell (60 s settling, the last 240 s judged), `K(s) = K0 - s*128M`, each step judged alone by pressure (`some`/`full avg10` on system/user/cgprofile), ssh p95 of 10 vs step 0, and seven liveness probes; refaults are `INFO` only. New `accept-hotset.py` (one paddr kdamond, one `stat` scheme per leaf, the **AND** chain `memcg reject` then `young allow`, 400 ms/8 s, `refresh_ms` 0, `sz_filter_passed` per the config, `sz_ops_filter_passed` per unit, a zero-count self-test that refuses that unit's floor) and `accept-restore.sh` (a write-ahead `squeeze-state.env`, compare-then-restore, mins before maxes under the 64M rule, `off` to the WAL-named kdamond and never a write to `nr_kdamonds`, `--from-unit` for `ExecStopPost`). `accept-eval.py` now judges each step (`--live-step`), derives the floors from the hot set (integer `ceil(1.10*H)`, a candidate row never entering `F_new`), re-checks M over the deepest **passing** step (`M = p99(U) + p99(init.scope) + W + 64M`, the larger of squeeze and unpressured when they differ by 25 %), applies the **one** K rule `K_proposed = max(F_new + M, k_last_pass)` and prints the measured K — the FAIL header prints no K at all, and `1280M` appears nowhere; a v1 evidence directory is refused with exit 2. The run holds `flock /run/mdt-accept.lock` for its whole length: `mdt-dev-governance-reconcile.sh` skips its memory block with a NOTE while the lock is held and `install.sh` refuses (exit 3, nothing done), so neither a converge nor a `daemon-reload` can write a lower `memory.max` under a live squeeze. Run order, the `systemd-run` line, the restore command and the duration (≈55 min squeeze, ≈3 h with eval/apply) are in `host-setup/README.md` "Acceptance and measurement kit". Tests: `host-setup/tests/test_accept_kit.py` on the shared fake host `host-setup/tests/accept_kit_fakes.py`.

### Changed
- host-setup acceptance kit v2, fix round 1 (P-plat-19m, from the Opus review of `319aaeb86`): the restore now puts the host back at what the run **found**. `accept-run.sh` captures `DEV_MIN_START`/`TIER_MIN_START` once beside `DEV_MAX_START`, so every WAL `MIN=` line carries the start value as its original (from step 2 on they carried the kit's own step s-1 raise, and a PASS ladder's `finish` then "restored" several GiB of leftover `memory.min` while printing `restore=ok`); `accept-restore.sh` takes the original from the **first** WAL line of a relpath and accepts **any** value the kit wrote for it (a death between a line and its write leaves an earlier step's value), leaves a value the kit never wrote alone and reports it as `restore=foreign:<file>` with exit 1 and the WAL kept, and `restore=ok` is written only when every kit-written value is back at its start value. The `psi_guard` probe records its own duration (it recorded the run's elapsed time, which the judge then FAILed around step 3-4) and the judge exempts `psi_guard` and the degraded `cgprofiled` probe from the latency rule, which §3.3 never gave them. Every `docker rm -f` on a restore path is timeout-bounded and its failure never stops the min restores or the kdamond `off`; every WAL append is checked before the cgroup write it protects (a failed append aborts the run) and the preflight checks free space on the evidence filesystem; the sshd probe keeps `is-active`'s rc separate from the banner's; the 64M rule treats an unreadable `memory.current` as "no headroom" and defers; the ssh samples are `ceil(judged/10)` (12 before); the preflight refuses a leftover `memory.min` above systemd's `MemoryMin`; the traps are armed before `hotset setup`; the guard runs during the grow wait and between probes; the remote boot_id read is the literal kernel path; an unreadable `memory.pressure` aborts instead of reading as "not holding". The reconcile's accept-lock block no longer redirects the script's own stderr to /dev/null for the rest of the sweep, and `install.sh` takes and **holds** the lock from the commit point until the converge ends (it only tested it before). README §4 and `docs/DESIGN-ACCEPT-KIT-V2.md` §2.6/§3.3 follow.
- host-setup `HOST_ROLE=dedicated-dev` (P-plat-19h, operator ruling 2026-11-24): the `dev-gates` / `dev-background` tier `MemoryMax` now equals dev.slice's own `MemoryMax`; the "minus P" subtraction (P = the protected tiers' `MemoryLow` sum) and its 1G floor are gone. The interactive `MemoryLow` protection, the swap ceilings (still dev swap minus P) and the `DEV_{GATES,BACKGROUND}_MEMORY_MAX` pin (at most dev's Max) are unchanged. r1002 design inputs: tier Max 4507009024 -> 7191363584 B; at the live 6375M dev.slice (`DEV_HOST_MEMORY_KEEP=1560M`) 6684901376 B. v1001 (installed 2026-11-24): dev 7190765568 B, tier 4506411008 -> 7190765568. Admission's gates memory term floor(Max / 2G) is 3 on all (both hosts pin `ADMISSION_MAX_CONCURRENT=4`, which wins). Reclaim and OOM now happen at dev.slice: the tier Max is inert and the load tiers no longer isolate each other. A `-`/`0` tier pin still renders `max` (MDT-113). Code `mdt_capacity.dedicated_memory`; README, `host-setup.env.example`, DESIGN-DEDICATED-DEV-MEMORY, CGROUP-NOTES and the check.sh messages follow; tests pin the new value and fail if the subtraction returns. Apply: re-run `install.sh` (the converge raises `memory.max` directly).
- host-setup accept kit (P-plat-19h): `accept-eval.py`'s FAIL header names the proposed K (floors + measured margin, never below the tested one; a `DEV_HOST_MEMORY_KEEP` pin in the snapshot is dropped from the proposal and noted) as `pin DEV_HOST_MEMORY_KEEP=<K>M`, not a fixed 1280M (run 2 on r1002: K 1507M -> 1560M); the README run order now starts with the checkout set (`mdt-cockpit/` AND `scripts/debian-install-v2/tools/`: without the second `install.sh` exits 2).

### Added
- host-setup acceptance and measurement kit for the dedicated-dev memory model (P-plat-19g, `host-setup/tools/accept/`): `accept-run.sh`, `accept-eval.py` and `daemon-reload-check.sh`; run order in `host-setup/README.md`.

### Changed
- host-setup dedicated-dev memory model (P-plat-19e, `host-setup/docs/DESIGN-DEDICATED-DEV-MEMORY.md`): the dev tree carries no `MemoryHigh` (dev.slice, the tiers, the `docker-.scope` default and psi-guard's enforce stage); `dev.slice` `MemoryMax` = `MemTotal - MDT_EXCLUDED_RAM - K` with the host reserve `K` = measured `MemoryMin` floors (ssh, docker, containerd, journald, psi-guard, cgprofiled, `system.slice` derived sum, `user.slice` 64M) + `DEV_HOST_MEMORY_MARGIN` (512M); `DEV_HOST_MEMORY_KEEP` is now only a pin of K and no longer means RAM+swap. `dev-gates`/`dev-background` get `MemoryMax` = dev Max minus the protected tiers' `MemoryLow` (the load OOM domain); the cockpit gets a 512M `MemoryMin`, `--oom-score-adj=-900` (devcontainer.json `MDT_COCKPIT_OOM_SCORE_ADJ`, published on this role only) and `docker-.scope` gets `OOMPolicy=kill`. An empty `DOCKER_SCOPE_BACKSTOP_MEMORY_MAX` renders 8G on dedicated-dev and 12G elsewhere (`host-setup.env.example` no longer pins 12G). The reconcile converges the kernel to systemd's memory properties (never `set-property`, lowering `memory.max` only with 64M headroom), admission's memory term uses the gates `MemoryMax` on this role, `mdt-host-check.sh` verifies the floors and FAILs on hand-set memory/oomd runtime overrides. New keys `DEV_HOST_MEMORY_MIN`, `DEV_HOST_MEMORY_MARGIN`, `DEV_HOST_MEMORY_MEASURED`. Host migration: README "Memory of the dedicated-dev role".
- host-setup follow-up to MDT-108 (P-plat-19d): `mdt-host-check.sh` now FAILs when `ManagedOOMMemoryPressure`/`ManagedOOMSwap` is not `auto` on a dev slice or `oomctl dump` monitors a `dev*.slice` or the root slice (WARN when `oomctl` is absent); `install.sh` checks every file it reads outside `host-setup/` before changing anything and refuses naming the missing paths (a checkout of `mdt-cockpit/` alone aborted mid-install after the units were rendered; the required checkout set is documented), warns once about the retired `DEV_{GATES,BACKGROUND}_OOM_PRESSURE_LIMIT`/`MDT_MEMORY_POLICY` keys, and its admission NOTE says that a missing host `run-gate` is expected on a runner-container gate worker (set `ADMISSION_COCKPIT`). Stale oomd wording removed from `mdt_capacity.py` and the `cgprofile.slice` comment. Documented (operator decision 2026-11-24, no code cap): on dedicated-dev, `dev-interactive` and `dev-buildkitd` are bounded only by dev.slice `MemoryHigh`.
- host-setup's dev-tier slices no longer opt into systemd-oomd: `dev-gates.slice`
  and `dev-background.slice` render no `ManagedOOMMemoryPressure`,
  `ManagedOOMMemoryPressureLimit` or `ManagedOOMSwap`, and the now-dead
  `DEV_{GATES,BACKGROUND}_OOM_PRESSURE_LIMIT` knobs are removed. Finite
  `MemoryMax` plus a large `MemorySwapMax` is the overcommit design because
  cgroup v2 reclaims to swap before OOM; only fleetd freezes at host memory
  PSI `full avg10 >= 3` (operator directive 2026-11-24, MDT-108).
- New `templates/vscode/multi-root.code-workspace.example` (a `.code-workspace` with `files.watcherExclude` and the Git detection settings) and a `templates/vscode/README.md` section "File watcher exhaustion": the measured 2026-11-18 case (the container held 523,900 of 524,288 inotify watches, 522,385 of them in the watcher, because the template's exclusions never reached the window, MDT-076), how to read the watcher's requests (Server log at Trace), how to count watches per process, and that putting the block into the workspace file's `settings` (plus four estate-specific home excludes the example leaves out) cut the total to 9,400; the example alone was not re-measured. Docs and template only; mdt itself still cannot refresh the machine settings (MDT-076 stays open).
- The bootstrap no longer warns that a published socket group will be missing when the `devcontainer.json` itself names that GID as the `${localEnv:KEY:<gid>}` default. The controller host's own config (and dstdns's) now defaults `CGPROFILE_CONTROL_GID` to that host's real `cgprofile-control` GID, so a VS Code server started before the host endpoint record existed still adds the right group; the shipped templates keep the inert 65534.
- The btrfs CoW area is now ON in both devcontainer templates and the controller's own `.devcontainer`: the `/srv/mdt-cockpit-cow/${localEnv:USER}` bind (rslave) and `MDT_COW_ROOT` are active instead of commented out (operator decision 2026-11-17). A host without the area comments both out together; the `--mount` refusal while the source is missing stays the fail-closed guarantee.
- The image gains `btrfs-progs` (btrfs subvolume/snapshot tooling for the CoW work root and VM disks), `eatmydata` + `libeatmydata1` (fsync-free runs for VM image builds) and `xorriso` + `mtools` (live-ISO and EFI boot image building without a helper container) in `apt/packages.list`.
- The devcontainer templates (per-repo and host-folder) and the controller's own `.devcontainer/devcontainer.json` now deliver the host endpoint facts Run-Gate 25.6.0, Assay and cgprofile 3.0 need (MDT-086): `initialize_container_environment.py` copies the allow-listed keys the host has published (`CGPROFILE_*`, `TOPOS_OBSERVE_*`, `MDT_HOST_DOCKER_GID`, `MDT_BUILDKIT_*`, `MDT_DOCKER_API_*`) from `/etc/host-endpoints.env` into the generated `.devcontainer/mdt-endpoints.env`, `runArgs` passes it with `--env-file`, unpublished keys stay unset (never empty) and the bootstrap warns by name without refusing; the cgprofile-control and topos-observe groups are added with `--group-add ${localEnv:KEY:65534}`. When the host has no endpoint record at all, the bootstrap delivers the facts the live cgprofile sockets and the `docker` group show (a labelled bridge; the control group already equals the Docker group on the controller host) and warns. The stale RG-55 comment block in the host-folder variant is replaced.
- Documented that Docker's embedded `default` builder is outside every dev-tier slice (re-measured 2026-11-17: `RUN` steps run in `/system.slice/dev-background.slice:docker:<id>` with default weights, no memory cap) and that its cache shares layers with images (`docs/BUILD-ARCHITECTURE.md`, `host-setup/README.md`, `docs/BUILDKITD-FLOWS.md`); added measured btrfs+zstd savings and the new `docs/REMOTE-BUILDER-GUIDE.md` (remote buildkitd over SSH or mTLS, DNS-name certificates, nftables allowlist for Debian 13). The embedded cache cap (`builder.gc`) is owned by debian-install-v2, not host-setup.
- GitHub Copilot CLI is kept out of the image until further notice (`INSTALL_COPILOT=false` in `cmru.toml [env]` and the bake default); its version record stays resolved.
- The release environment variable that skips the newer-devcontainer-base stop is renamed `DEVCONTAINERS_IGNORE_NEW_RELEASES` → `MDT_COCKPIT_IGNORE_NEW_RELEASES` (it is read only by mdt-cockpit's build, so it carries the project prefix). The stop message and the build-push hint now name the environment form for `cmru release`, which has no `--ignore-new-releases` flag. No alias for the old name.
- The IO governor recorder `mdt-cockpit/iogov` moved out into its own independent project `iogovmon/` (host-tuning WP-IGM-a, pure move and rename: package/distribution `iogovmon`, console scripts `iogovmond` and `iogovmonctl`, units `iogovmond-*` and `iogovmond.service` in `iogovmon.slice`, own cmru release config). mdt-cockpit imports nothing from it; its tests left the `smoke` lane (they run in `iogovmon`'s own `r0-r1` lane), the design note `docs/IO-GOVERNOR-V1-DESIGN.md` is now `iogovmon/docs/DESIGN-GUIDE.md`, backlog items MDT-028..MDT-031 are IGM-04..IGM-07 in `iogovmon/BACKLOG.md`, and `iogov/README.md` is a pointer. Nothing in the repository installed it on a host; only hosts where an operator ran the old installer by hand need the migration steps in `iogovmon/README.md`.

### Removed
- Retired the `modern-debian-tools-python-debug` predecessor project from the repository and CMRU orchestration. `mdt-cockpit` is its successor; GHCR images under the old project name are no longer built.
- Removed `units/mdt-cgprofile.conf`, `units/mdt-cgprofile-observer.conf`, `units/mdt-cgprofile.sysusers`, `units/mdt-topos.conf`, `units/mdt-topos-service.conf`, the cgprofile/topos tmpfiles and service drop-in installs, `mdt-cgprofile-install.sh`, `--observer-only`, `--cgprofile-only`, and the `CGPROFILE_*`/`TOPOS_*` config keys. cgprofile and topos now own installation and health checks through `cgprofiled install` and `toposd install`; both publish their endpoint records through augeaswrap.
- Host-setup refuses before host changes while any retired cgprofile/topos file, `/etc/profile.d/mdt-buildkit.sh`, or the old `# BEGIN mdt-buildkit` block remains. Remove those named artifacts manually before upgrading. Its documented manual uninstall withdraws the `mdt-host-setup` endpoint first.
- Upgrade note (cutover): after removing the retired files and running `install.sh`, log in again and restart long-lived sessions (the VS Code Remote-SSH server, systemd units and services, which never read `/etc/environment`): builds from processes that started earlier still carry the old `BUILDX_BUILDER`/`BUILDKIT_HOST` without `MDT_BUILDKIT_SOCKET` and exit 2 with "MDT_BUILDKIT_SOCKET is unset". The refusal message gives the safe removal order, `systemctl daemon-reload`, and the caveat that removing the tmpfiles rules stops `/run/cgprofile` and `/run/topos` being recreated at boot until `cgprofiled install` / `toposd install` run, so do not reboot in between.

### Fixed
- The `_fifo_file` fixture in `host-setup/tests/test_io_governance.py` raced under load (MDT-111): its writer reopened the FIFO as soon as the previous writer closed, so a reopen that beat the reader to EOF fed `cat` the content twice and the lister tests timed out at 30 s (the `smoke` lane failed 3/3 on r1002). Every read is now served from a fresh FIFO inode renamed into place before the content is written, and the serving thread is stopped and joined. The new `io-governance-stress` lane (both tests, 50 repetitions pinned to one CPU beside a busy loop) fails on the old fixture and passes on the new one (its budget is 4m, the write fd is blocking so a payload over the pipe buffer arrives whole, and cleanup asserts the serving thread ended).
- The image ends with a keepalive `CMD` (`trap 'exit 0' TERM; while :; do sleep 3600 & wait $!; done`) instead of the base image's `python3` (MDT-107, the devcontainer stopped whenever its PID-1 `sleep` child was killed, measured twice on 2026-11-18). The Dev Containers default made PID 1 a `while sleep 1 & wait $!` loop that exited with its child; a devcontainer that sets `"overrideCommand": false` and `"init": true` runs this `CMD` under a real init instead. Killing the keepalive shell itself still stops the container. `test_devcontainer_template.py` runs the `CMD` against a killed `sleep` and a SIGTERM. Both devcontainer templates and the controller's `.devcontainer/devcontainer.json` now set `"overrideCommand": false` and `"init": true`; this needs the released image's `CMD` (an older image's `python3` exits at once, so rebuild only after the release) and a devcontainer rebuild. `test_devcontainer_template.py` pins the settings in all three files.
- The image-runtime tests no longer assume every optional tool is installed. `tests/runtime/harness.py` gains `tool_disabled()` / `requires_tool()` (the build switch `INSTALL_<TOOL>` read from the environment, then `cmru.toml [env]`; `claude` maps to `INSTALL_CLAUDE_CODE`); the AI CLI contract test requires a switched-off tool to be ABSENT and the claude and opencode update tests skip when their tool is off.
- `_vetted_ai_cli_versions` bound `_load_version_records` as a default argument at import, so a replaced loader was ignored and the staging tests silently read the committed `cmru.toml` (their expected versions only matched it by coincidence, and `test_the_cutoff_is_the_records_own_age_cutoff` aged out of the 28-day limit on 2026-11-16). The loader is now resolved at call time and that test pins `now`.
- The image build failed at the first-party wheel install (`No matching distribution found for augeaswrap>=0.1.0 (from cgprofile)`): cgprofile 3.0.0 depends on augeaswrap and the install is `--no-index`. `augeaswrap` is now a first-party wheel (`pip/wheels.list`, `FIRST_PARTY_WHEEL_NAMES`, `FIRST_PARTY_NO_AGE_WINDOW`, the Dockerfile manifest line, README, `docs/CONSUMERS.md`) and a declared build dependency of mdt-cockpit in `cmru.orchestration.toml`.
- Codex installs are now verified in place instead of trusted to have worked. `scripts/install_ai_cli_tools.py`
  gains `verify_codex_install()`: after `npm install -g @openai/codex@<staged>`, it derives the platform package
  from the `os`/`cpu` values the packages themselves declare (`@openai/codex/node_modules/@openai/codex-<os>-<cpu>`),
  finds its single vendor directory, and requires the package and vendor-manifest versions to equal the pinned
  `CODEX_VER`, the manifest's `target` to match the directory, and `bin/codex` plus the code-mode companion
  `bin/codex-code-mode-host` to be executable regular files; it then runs the installed
  `$NPM_CONFIG_PREFIX/bin/codex --version` and requires exit 0 and the pinned version in the output (which also
  proves the launcher selects a vendor target for the host). A partial tree (for example `npm install
  --omit=optional`, which omits the platform package) now fails the installer instead of shipping a Codex that
  errors "Missing optional dependency" at run time. Nothing is copied out of the npm tree: `codex update`
  rewrites it, so a copy would silently drift. The dead archive-installer path (`install_binaries_from_archive`
  and its tests) is deleted; `find_binary`/`install_binary_from_archive` stay for Antigravity.
- The Dockerfile manifest step no longer records whatever a broken CLI printed: `claude --version` and
  `codex --version` must exit zero and print something, or the build aborts (the old
  `$(... | head -1)` succeeded whatever happened, so an image with a broken Codex shipped an error string as
  its version). `scripts/test_install_ai_cli_tools.py` pins both probes.
- host-setup smoke tests `test_hs02.py` and `test_excluded_capacity.py` now anchor on the main flow's
  `--validate-config "$CANDIDATE_PATH"` call instead of the first occurrence of the bare string. The first
  occurrence is the `admission_only()` helper, which precedes everything, so the two order assertions passed
  whatever the main flow did (removing the main-flow call kept them green; they now fail).
- Devcontainer templates and vbpub's `.devcontainer/devcontainer.json`: `files.watcherExclude`, `search.exclude` and `git.repositoryScanIgnoredFolders`
  also cover `.assay` (assay's ignored isolation and scratch trees, which hold throwaway repositories), and `search.followSymlinks` is `false`. Python
  Environments 1.42.0 re-runs `rg --files --follow --no-ignore` (one result wanted, up to a whole-workspace walk) on every marker-file create/delete it sees; under gate churn the walks
  piled up faster than they finished (192 concurrent rg processes, measured 2026-11-05). The watcher excludes keep generated trees from triggering it;
  `followSymlinks` stops each walk from following links into other trees (pytest's `*current` links, links out of a home folder). The template comments
  and `templates/vscode/README.md` now say that a rebuild does not rewrite an existing machine settings file (MDT-076) and how to keep a home folder in a
  multi-root workspace without watching its tool state.
- host-setup `tests/test-render.sh` stopped on unresolved `@DEV_CACHE_MEMORY_LOW@` / `@DEV_CACHE_ZSWAP_WRITEBACK@` (MDT-075): the tree-cache templates belong to `mdt_tree_cache.py`, not install.sh's `render()`. The test now renders them through `mdt_tree_cache.py render` (the installer's own path, one `OWNED_TEMPLATES` list), `_render()` raises on any token it was not given, and `TemplateWiringTests` fails if a template key is wired into neither renderer.
- Release builds failed at `Dockerfile` "Manifest not found in build context ... curl: (22) 404": a vestigial step pre-fetched the build's own
  versioned manifest (`PACKAGE_MANIFEST_SOURCE`) from the `OCI_DOCUMENTATION` blob URL. That file is generated by the manifest RUN and extracted
  post-build, so for a new BUILD_DATE it never exists in the context or on main. The step is removed (nothing read its result); `scripts/test_dockerfile_manifest_prefetch.py` guards it.
- nano 8.x printed `Command "set" not allowed in included file` for every line of the image defaults, because they were pulled in with an `include`
  from `/etc/nanorc`. The Dockerfile now appends the defaults to `/etc/nanorc` itself (the `/usr/local/share/mdt-cockpit/nanorc` copy stays for reference);
  `~/.nanorc` still overrides per setting. Runtime test `test_system_defaults.py` updated.

- The estate-doctor CLI-host test inherited the provider API check switch instead of stating it.
  The check is opt-in and OFF by default (operator 2026-12-10), so with the shipped environment the
  fixture's first fake result went to the component probe and the case failed `exit_code == 0` —
  blocking every `cmru release mdt-cockpit` through its `smoke` lane (reported by `vbpub-assay` at
  `origin/main` `210dddad3`). The identity case now patches the switch on, and a second case pins the
  default-off path (no provider call, exactly one ssh probe). Filed as MDT-119; `estate-doctor` lane
  PASS `rgw-estate-doctor-20261213T023509-r1002` and `smoke` lane PASS
  `rgw-smoke-20261213T023544-r1002`, both at `dba1f7b91`.

### Added
- Codex's npm layout is documented where an adopter looks: `README.md` (the `codex` bullet), `docs/CONSUMERS.md`
  ("The Codex layout inside `/opt/mdt/npm`: launcher, platform package, vendor `bin`, do not copy the binary or
  the companion out), and `docs/DESIGN-GUIDE.md` (why the tree is verified in place, and why a custom-provider
  model catalog must set `tool_mode` to null when the provider cannot serve code mode - measured with Codex
  0.167.0 against the Open Design gateway, where `code_mode_only` fails with "incompatible payload").
  `handoff/MDT-P01-REPORT.md` is replaced by a superseded note: Codex has been an npm install since this tree's
  first commit, and the archive flow it described no longer exists.
- Host-setup publishes `/etc/host-endpoints.d/mdt-host-setup.env` through `augeaswrap endpoints publish` after the managed BuildKit socket is ready. The fragment carries the managed builder, Docker group GID, BuildKit socket/path/GID, and Docker API socket/path; augeaswrap renders the shared aggregate, `/etc/environment` block and profile loader. The `docker-buildx` shim no longer carries a socket default: it needs the published `MDT_BUILDKIT_SOCKET` and exits 2 without it. Moving the consumers (devcontainer templates and `.devcontainer`, `cmru.orchestration.toml`, the release builder script and finalizer, run-gate lane `required_env`) onto the published facts is a separate phase-2 cutover and is NOT part of this change. Missing augeaswrap is a preflight refusal. `install.sh --dry-run-endpoints` prints the derived fragment, `check.sh` reports one endpoint-record line and runs its fresh-user builder probe with the facts read from that record (as `install.sh` does with the facts it derived), and manual uninstall withdraws the fragment before removing host-setup files.
- host-setup publishes the run-gate gates admission cap (MDT-077). A reinstalled host has a new Docker daemon and so no `ciu-admission-<g>` object, and every lane of a project with `[admission] enabled` ended `NOT_RUN no-headroom` while the host idled. `mdt_admission.py` derives the cap from the effective minimum of the parent `DEV_CPU_QUOTA` and gates-tier `DEV_GATES_CPU_QUOTA` limits (auto shares come from `mdt_capacity`) and the gates `MemoryHigh`, then publishes idempotently through run-gate on the host or in the cockpit container. A full install with default `ADMISSION_PUBLISH=auto` creates a cap only when no readable cap exists and preserves a differing readable cap; explicit `install.sh --admission-only` reconciles it. `missing` never replaces, `replace` lets full installs reconcile too, and `off` disables management. `ADMISSION_MAX_CONCURRENT` always pins the desired value. The checker warns on a difference unless pinned, fails on a pinned mismatch or a missing cap, and distinguishes an unreachable Docker daemon from an absent ticket image. `--admission-only` can repair an unparseable published limit using the unchanged run-gate `set --replace` path. Nine optional `ADMISSION_*` keys are validated by the wizard's strict validator. After reinstall, operators must run `sudo ./host-setup/install.sh --admission-only` once run-gate and the ticket image exist. The focused `host-setup-admission` Run-Gate lane covers the unit, wizard, installer, and capacity subset; `host-setup/tests/test_admission.py` includes a fake-run-gate installer behavior test.
- Devcontainers bind the host topos socket directory read-only via `runArgs -v`; `toposd install` owns that directory and publishes the endpoint. Host-setup no longer ships a topos tmpfiles rule or drop-in.
- host-setup `HOST_ROLE=dedicated-dev` load-tier ceilings made reachable (AD2-0; shared-prod byte-identical): `dev-gates.slice` / `dev-background.slice` MemoryMax = dev.slice
  MemoryHigh (dev's own RAM+swap Max is never reachable), MemorySwapMax = dev.slice swap max minus the protected tiers' MemoryLow sum (floor 256M); that sum now also counts the
  new optional `DEV_CACHE_MEMORY_LOW` (the `dev-cache.slice` Low, default empty = 0). Pins still win (`DEV_{GATES,BACKGROUND}_MEMORY_{HIGH,MAX,SWAP_MAX}`). A lane with no swap left is
  OOM-killed inside gates instead of thrashing (intended). `mdt-host-check.sh` verifies memory.max and memory.swap.max against the derivation. README "Load tiers yield first" and env example 4.0b updated;
  supersedes the MemoryMax/MemorySwapMax statements of the entry below.
- host-setup `HOST_ROLE=dedicated-dev` shared tree cache (AD2-2, MDT-074; shared-prod byte-identical, owned units removed when the role is left): persistent
  `dev-cache.slice` under dev.slice (`DEV_CACHE_MEMORY_LOW`, counted in dev.slice's MemoryLow and in the protected-Low sum that the gates/background MemoryHigh and MemorySwapMax subtract; MemoryMax is dev High and does not),
  tmpfs mount units for `MDT_TREE_CACHE_ROOT` (`/srv/tree-cache`) and `MDT_TREE_UPPER_ROOT` (`/srv/tree-upper`) (`mode=2770 root:runner`, `nosuid,nodev,huge=never`,
  sizes default 25 % / 10 % of RAM, inode bounds), a `tree_cache` block merged into `/etc/mdt/host-capacity.json`, and `mdt-tree-cache-gc.timer`
  (idle, unleased, unmounted keys, stale builds, orphan uppers; documented directory/lease format in `mdt_tree_cache.py` and the README). Keys `MDT_TREE_*`,
  `DEV_CACHE_*`; wizard, env example, README, `mdt-host-check.sh` and hermetic tests included. Optional convenience: the neutral host contract any host can meet
  without mdt-cockpit is `libraries/cowtree/HOST-CONTRACT.md`. Hardened after review: the cache plan is validated before the installer's commit point, the GC
  tolerates vanished/zombie processes and hostile `.lease` entries (symlink, FIFO) per entry, `render` refuses to overwrite a unit it does not own, and tree roots
  may not overlap system directories.
- host-setup `HOST_ROLE=dedicated-dev` load tiers yield first (MDT-TESTHOST-MEM-2; shared-prod byte-identical): `dev-gates.slice` and `dev-background.slice` MemoryHigh =
  dev.slice MemoryHigh minus (`DEV_INTERACTIVE_MEMORY_LOW` + `DEV_BUILDKITD_MEMORY_LOW`), MemoryMax derived the same way from dev.slice MemoryMax (floor 1G, never above
  dev.slice's, MemoryMax >= MemoryHigh); MemorySwapMax and CPU weights unchanged. `DEV_{GATES,BACKGROUND}_MEMORY_{HIGH,MAX}` are now pins on this role (`-`/`0` omit).
  `mdt-host-check.sh` verifies the values and that each is below dev.slice's. Documented in README "Memory of the dedicated-dev role" and the env example 4.0b.
- host-setup `HOST_ROLE=dedicated-dev` memory (MDT-TESTHOST-MEM; the memory half of MDT-TESTHOST-IO; shared-prod and an empty role are unchanged): the
  whole of RAM plus disk swap belongs to the dev tier minus `DEV_HOST_MEMORY_KEEP` (new key, default 1G, minimum 256M, validated; not named `*_RESERVE_*`, which the
  2026-11 rename guard refuses). `dev.slice` MemoryMax = `MemTotal + SwapTotal - MDT_EXCLUDED_RAM - MDT_EXCLUDED_SWAP - keep`, MemoryHigh = `MemTotal - MDT_EXCLUDED_RAM - keep`
  (the RAM the tier may hold; above it the kernel reclaims into zswap/swap), MemoryLow = the sum of the tiers' MemoryLow; explicit `DEV_MEMORY_*` pins win per value.
  The tiers' MemoryHigh/MemoryMax are ignored (named at every install) and a tier's MemorySwapMax equals dev.slice's, so no tier is tighter than dev.slice;
  tier MemoryLow/MemoryMin, weights and oomd stay as the protection. The host is protected: `system.slice` MemoryLow = keep and an `OOMScoreAdjust=-900` drop-in
  (never ssh: sshd hands its score to every login session, and an ssh drop-in an earlier version rendered is removed; never weakening a lower existing value such as containerd -999; units that leave the list lose their drop-in; running services are lowered in place, nothing restarted) on `DEV_HOST_PROTECTED_UNITS`, so the dev tier is
  killed first; `mdt-psi-guard` also watches those units on this role (its thresholds were reviewed: stall fractions plus a 256M floor, unchanged), and
  `mdt-host-check.sh` verifies the derived values and "no tier ceiling". New wizard prompts under the host role; zswap policy reviewed and unchanged. Hermetic tests in
  `host-setup/tests/test_testhost_mem.py`; backlog MDT-072. `memory.max` is documented as unreachable (no leak-backstop claim): MemoryHigh throttling, swap.max, oomd, then the global OOM killer bound the tier.
- `install.sh cpu-benchmark [--force|--resolve]` (HB-3, `mdt host-setup cpu-benchmark`): measures the host CPU once with the shared
  sha256-pinned `cpu_benchmark.py` (Geekbench version and archive sha256 per architecture from `cpu_benchmark.pins.json`), via the
  installed wrapper `mdt-host-cpu-benchmark.py`; refuses to re-measure without `--force` and while CPU PSI `some avg10` is 5 or more;
  `mdt-host-check.sh` gains a "per-host CPU benchmark" section (OK / missing / partial / STALE when `cpu_model` or vCPU count
  changed); every install now also installs the helper; wizard ends with a pointer. Tests: `host-setup/tests/test_cpu_benchmark_hostsetup.py`.
  Live runs are backlog MDT-066 (installer step in a vm-system run), MDT-067 (dev host, r1002, v1001), MDT-068 (aarch64 pin).
- Hermetic tests for the shared host CPU benchmark tool `scripts/debian-install-v2/tools/cpu_benchmark.py` (HB-1:
  `host-setup/tests/test_cpu_benchmark.py` with Geekbench stdout and result-page fixtures); the tool writes
  `/var/lib/mdt/host-facts/cpu-benchmark.json` (+ root-only `.claim.json`) and is wired into `mdt host-setup` by HB-3.
- host-setup `HOST_ROLE` (`shared-prod` | `dedicated-dev`, section 4.0; the wizard asks it first): on a sole-tenant dev/test host `dev.slice` takes
  its absolute IO ceilings from the MEASURED iobench result (`proposals.caps.dev_aggregate`, identity-verified through the new
  `scripts/mdt_iobench_caps.py`) or the `DEV_IO_*_MAX` pins, with NO static fallback: without either, `install.sh` refuses and the reconcile
  keeps the current cap and fails, printing the remedy. An unset role stays conservative (shared-prod) with a NOTICE. Fixes the 500-IOPS static default
  that throttled all gate lanes on r1002/v1001 (disk 1-2% busy). Hermetic tests in `tests/test_testhost_io.py`. Deferred: running iobench inside
  debian-install-v2 (MDT-063), io.cost QoS latency targets (MDT-064); the btrfs/page-cache read-volume observation is recorded without a cause (MDT-065).
- The cockpit image carries the `cgpctl` client: `cgprofile` joins `pip/wheels.list` and every first-party wheel table, the
  `report` extra stays out of the closure, `SKILLS_CLIS` gains `cgpctl` and the estate dependency graph declares the edge
  (MDT-048).
- docs: the README names every staged tool and the apt utilities it had omitted (`bat`, `rg`, `rga`, `yq`, `gh`, `grpcurl`,
  `consul`, `vault`, `awscli`, `b2`, `hadolint`, `grype`, `cdebug`, `shellcheck`, `ncdu`, `httpie`, `w3m`, `sshfs`, `skopeo`,
  `minisign`, `sqlite3`, `strace`, `gdb`, sysstat, `iotop`), with a docs-in-sync test (MDT-042).
- docs: `docs/BUILD-ARCHITECTURE.md` "Release inputs" documents `LATEST_KNOWN_PYTHON` and `DEVCONTAINERS_IGNORE_NEW_RELEASES`,
  with a docs-in-sync test (MDT-046).
- docs: the design guide and two build-input comments no longer name the reference host or a consumer project (MDT-041).
- Backlog: MDT-032 (iogov fill test, `6f669fa26`), MDT-034 and the TODO "ship run-gate in the image" (`c5938f3b0`) are closed with
  evidence; the stale renumbering references (Dockerfile, run-gate.toml, tests, BUILD-ARCHITECTURE) now cite MDT-060/MDT-061.
- `image-runtime-built` lane: the runtime acceptance scenarios run against the native and VS Code images the release just built
  (derived from the OCI layouts like `oci-push`); `cmru release` runs it after `oci-push` (MDT-012).
- `cmru release` runs `run-gate smoke` before the `release` lane, so the pytest-style staging tests are part of a release
  (MDT-060).
- Bake declares and passes `INSTALL_COPILOT`, `INSTALL_CLAUDELINK`, `INSTALL_PI`, `INSTALL_REASONIX`, `INSTALL_OPENCLAW`,
  `PI_VERSION`, `REASONIX_VERSION`; `cmru.toml` forwards the first four and `PI_VERSION` (MDT-035).
- A version-override waiver expires after 14 days from the overridden release; staging then fails until re-resolved (MDT-015).
- Backlog MDT-049 to MDT-052 filed from a live runner reinstall: the BuildKit shim rewrites an explicit `BUILDX_BUILDER=default`
  (`MDT_BUILDX_PASSTHROUGH=1` is the workaround), the example `DEV_INTERACTIVE_MEMORY_LOW`, `mdt-host-check.sh` `auto` noise, and the
  missing UID remap in the docker-run form of the host-folder cockpit.
- Backlog: the older duplicates of MDT-032 and MDT-033 are renumbered MDT-060 (cmru release smoke lane) and
  MDT-061 (build inputs in `/tmp`); MDT-032 and MDT-033 now each name one entry. The stale "not on main yet" note is gone.
- The finalize step attaches a recreated or rebuilt devcontainer to the network of an already
  running PWMCP stack (filtered `docker ps`, `docker inspect --type container`, alias `pwmcp`;
  idempotent, non-fatal). The stack is selected by exact name: `PWMCP_STACK_CONTAINER` override, else the
  shipped instance `/srv/pwmcp-instance` (its `ciu.env`, or the running stack labelled with that compose
  working dir), else `INSTANCE_ID` from the environment or the workspace `ciu.env`; other stacks on the host
  are never joined, an unknown or unmatched identity joins nothing and logs how to choose, and a failing
  `docker ps` is a warning, not "no stack". So `PWMCP_MCP_URL=http://pwmcp:8931/mcp` resolves without a manual
  `docker network connect`. With no running stack it logs how to start it.
- The Python version of a release is a top-level input: `LATEST_KNOWN_PYTHON=3.15 cmru release mdt-cockpit`
  (the environment wins over the `docker-bake.hcl` default, as `docker buildx bake` itself resolves
  variables) publishes `trixie-py3.15-php8.5-<date>` and its `-latest` next to the default variant.
  `DEVCONTAINERS_IGNORE_NEW_RELEASES=true` skips the newer-base stop when a release intentionally stays
  on an older base.

### Changed
- host-setup: the capacity unavailable to MDT drives sizing and protection (MDT-033). The operator names
  three numbers, `MDT_EXCLUDED_RAM`, `MDT_EXCLUDED_SWAP` (disk swap only, zswap ignored) and
  `MDT_EXCLUDED_CPU_CORES` (fractions allowed), plus `DEV_TIER_EXCLUDED_CPU_CORES`, `MDT_PROTECTED_UNITS` and
  `MDT_HOST_SWAP_MARGIN` (512M). The wizard proposes tiers from `RAM_MDT = MemTotal - MDT_EXCLUDED_RAM`
  (dev.slice 100%/92%; tiers 60/45, 70/50, 70/50, 35/25 percent, overcommitted by design), `dev.slice`
  `MemorySwapMax` is `SwapTotal - MDT_EXCLUDED_SWAP - MDT_HOST_SWAP_MARGIN`, and the CPU quotas derive from
  `nproc - MDT_EXCLUDED_CPU_CORES`. The install refuses `RAM_MDT < 1G` and `CPU_MDT < 0.5`, and asks to
  confirm (`--confirm-no-disk-swap`) when MDT would get no disk swap. `mdt-host-check.sh` and the wizard warn
  when the named units' `memory.min` does not cover the excluded RAM, when children exceed the parent, or when
  their weights are below 4x `dev.slice`; `install.sh --apply-protection` (opt-in, confirmed) writes
  `50-mdt-protection.conf` drop-ins for exactly those units. The new `mdt_capacity.py` module holds the
  one implementation.
- host-setup ships `mdt-psi-guard` (MDT-033.e): a stdlib service outside `dev.slice` that watches the
  protected units' memory and CPU pressure and the host's memory `full` pressure. `MDT_PSI_GUARD=report`
  (shipped) only writes `/run/mdt/psi-guard/events.jsonl`; `enforce` sets the tier weights to 1 and then
  lowers `MemoryHigh` of the gates and background tiers, reverting on release, stop and the next start;
  `off` disables the service. `mdt-dev-governance-reconcile.sh` only logs the keys the guard owns (it writes none of them);
  the real overwriter is systemd re-applying unit values on `daemon-reload` (see the Known limit in `mdt-psi-guard.py`).
- host-setup keys renamed outright, with no alias: `DEV_CPU_RESERVE_CORES` is `MDT_EXCLUDED_CPU_CORES`,
  `DEV_SUBSLICE_CPU_RESERVE_CORES` is `DEV_TIER_EXCLUDED_CPU_CORES` (`max(0, k - c)`), `DEV_MEMORY_RESERVE` is
  `MDT_EXCLUDED_RAM`. The installer, the wizard and `mdt-host-check.sh` refuse the old names with a message
  naming the new key; the rename table is in the host-setup README ("Renamed keys (2026-11)"). The
  operator renames `/etc/mdt/host-setup.env` before the next install; the shipped defaults move from
  "1 and 3 cores withheld" to 0.
- The default CoW root is renamed `/srv/devcontainers-cow/<user>/` to `/srv/mdt-cockpit-cow/<user>/`
  (templates, `.devcontainer/devcontainer.json`, docs, `MDT_COW_ROOT` examples); there is no alias and no
  fallback to the old path. Existing hosts must rename the mountpoint: `findmnt /srv/devcontainers-cow`
  to see the mount, `umount` it, `chattr -i /srv/devcontainers-cow` (BTRFS-COW §3.1 sets the immutable
  flag, which makes `mv` fail with EPERM), `mv /srv/devcontainers-cow /srv/mdt-cockpit-cow` (the empty
  mountpoint directory), `chattr +i /srv/mdt-cockpit-cow` (still unmounted), edit the fstab entry's
  mountpoint field to `/srv/mdt-cockpit-cow` (the LV and filesystem
  label may keep their names), `systemctl daemon-reload && mount /srv/mdt-cockpit-cow`, and check that
  the per-user directory `/srv/mdt-cockpit-cow/<user>/` is still owned by the user
  (`mdt-cow-init-user.sh`). Already-running devcontainers keep the old bind mount until they are
  recreated. Migrate the host **before** the next rebuild of a container whose CoW mount is active
  (vbpub's own devcontainer): `--mount` refuses a missing source, so the rebuild fails closed otherwise.
  A `DEV_BUILDKITD_CACHE` host path under the old root needs the same update in
  `/etc/mdt/host-setup.env`.
- The devcontainer templates mount one home and one `/tmp` **per checkout**:
  `${localEnv:HOME}/mdt-cockpit-${localWorkspaceFolderBasename}-home/` and `-tmp/` (the vendored
  initializer expands the variable to the checkout's folder name). The shared `~/mdt-cockpit-home/`
  is no longer the template default; an existing shared home is not moved automatically, see
  `docs/HOME-PERSISTENCE.md` "Moving from the shared `~/mdt-cockpit-home/`" (a git worktree checkout
  gets a fresh, empty home).
- Age policy (operator decision 2026-10-27): first-party wheels (`cli-extended`, `ciu`, `cmru`, `topos`,
  `nyxloom`) and the PWMCP bundle have no age window; the 14-day buffer applies to third-party tools only.
  `MDT_TOOL_MIN_AGE_DAYS` defaults to the estate's `versions.age_window_days`.

### Fixed
- The image manifest records bare versions (grype, lazydocker, glances, copilot, claude, codex and every
  other banner are normalised; aider no longer records its usage banner), lists every first-party wheel
  and derives the system-package inventory from `apt/packages.list`.
- host-setup: `install.sh` now refuses the retired `/etc/environment` block before host changes and
  publishes the replacement endpoint record through augeaswrap; it never aborts silently when dockerd
  is not running, and `mdt-host-check.sh` checks the inotify setting against the policy minimum.
- Build inputs (apt/pip lists, wheel set, requirements, customization, installer scripts, staged tool versions) are
  no longer COPYed into the image's `/tmp`: a throwaway `mdt-build-inputs` stage is bind-mounted at `/tmp/mdt-inputs`
  by each RUN that reads it, and the timestamped `metadata.json` has its own stage so it never invalidates the
  tool-install cache (MDT-061).
- The aged-latest resolvers (`_resolve_latest_aged_release`, `_resolve_sss_commit`) follow pagination (bounded to 5
  pages of 30) instead of failing when the newest 30 entries are all inside the age window; the error reports how many
  were inspected (MDT-036).
- The in-image PWMCP installer says "is the source commit pushed to GitHub?" on a 404, and `docs/BUILD-ARCHITECTURE.md`
  documents the push-before-build ordering (MDT-040).
- host-setup (bugfix program `fix-mdt-3`): `mdt-host-check.sh` verifies the dedicated Docker API socket (drop-in, listener
  `root:docker` 0660) and warns on a pending daemon restart (MDT-037); `install.sh` writes `max(live, shipped)` into
  `99-mdt-inotify.conf` so a boot never lowers a higher host value (MDT-038); the earlier observer-only mode and group checks
  were retired in H1g'; the cgroup lister
  bounds each control-file read (`MDT_CG_READ_TIMEOUT`, default 5 s) and its tests kill the process group on timeout
  (MDT-022); a transient missing IO device with a valid baseline keeps the per-container IO caps for that sweep (MDT-019).

<!-- cmru: release history -->

## [source-dfa29e3187e9] - 2026-12-13
<!-- cmru: generated -->
<!-- cmru: source-end=dfa29e3187e9d2c19b9a602cb8902b8f6453d736 -->

### Added
- feat(mdt-vsc-companion): register standalone project (47cb1ca63)
- feat(mdt-cockpit): add VS Code tmux companion (24cd137f5)
- feat(mdt-cockpit): tmux gather remant panes to session (4096f179e)
- feat(host-setup): P-plat-19g dedicated-dev memory acceptance + measurement kit (e053a703b)
- feat(host-setup): P-plat-19e reconcile converge, check.sh floors/overrides/cockpit score, env example, wizard, README/CGROUP-NOTES/CHANGES, golden checksums (note sections 6.2, 7, 8) (dd420e172)
- feat(mdt-cockpit): P-plat-19e devcontainer runArg --oom-score-adj from localEnv MDT_COCKPIT_OOM_SCORE_ADJ (default 0; -900 published on dedicated-dev only) (1cce78665)
- feat(host-setup): P-plat-19e install.sh: 95- MemoryMin floors (raise-only), system.slice Low from K, OOMPolicy=kill scope drop-in, 8G/12G scope default, cockpit oom-score publication, unit comments (note sections 4, 5.2-5.4, 7) (47338ee5f)
- feat(host-setup): P-plat-19e model derivation: floors, K = F + M, no MemoryHigh, load-tier MemoryMax, gates ceiling for admission, psi-guard without a High stage (note sections 4, 5.1, 6.3, 7) (f20bf7159)
- feat(mdt-cockpit): admission NOTE says a missing host run-gate is expected on a runner-container gate worker (P-plat-19d item 8) (a95946ac2)
- feat(mdt-cockpit): install.sh refuses an incomplete checkout set before any host change; WARN on retired oomd keys (P-plat-19d items 5, 7) (b258069ce)
- feat(mdt-cockpit): host check FAILs when systemd-oomd can act on the dev tier (P-plat-19d item 1) (594491ed7)
- feat(host-setup): opt-in dedicated runner memory overcommit (6ceb69b13)

### Fixed
- fix(mdt-tmux): recheck cleanup candidates before ending (51e3fd0bc)
- fix(mdt-cockpit): resolve VSIX repository links (24fca8e28)
- fix(mdt-cockpit): pin VS Code 1.93 API types (7a2e0b457)
- fix(mdt-cockpit): restore idle tmux shells (fa2484ec5)
- fix(mdt-cockpit): enable tmux extended keys so Shift+Enter reaches pi (42cc28d25)
- fix(accept): preserve DAMON non-topology refusals (af17e3a11)
- fix(accept): make DAMON samples topology-safe (b5e5a5055)
- fix(accept): restore owned DAMON on setup failure (39f29b6e4)
- fix(accept): require run unit inactive before post-run (e3783e38b)
- fix(accept): delay DAMON topology retries (bfac1ddfc)
- fix(accept): track DAMON leaf topology per sample (f94c57cea)
- fix(accept): close review round six gaps (774bcbf76)
- fix(accept): retry transient hotset changes (ae547db70)
- fix(accept): map DAMON samples by memcg path (d23209776)
- fix(accept): run full warmup and isolate control aborts (f379c9578)
- fix(run-gate): bound silent command lanes across estate (18b12369d)
- fix(host-setup): bound daemon reload container cleanup (333030caf)
- fix(host-setup): keep unmeasured acceptance data inconclusive (85280c342)
- fix(host-setup): bound acceptance systemd probes (3cfcc50c4)
- fix(host-setup): refuse runs with unrestored stale WAL (95ab6a20f)
- fix(host-setup): share accept lock during install converge (5100639c6)
- fix(host-setup): the accept kit reports a refusal's own exit status again (55a194b21)
- fix(run-gate): H1 — declare an explicit silence bound on lanes that are silent by construction (RG-320 fix round 1) (ed9a28248)
- fix(host-setup): P-plat-19g r2 fix-forward (reload poll, NeedDaemonReload, accept lock, no PASS without mdt_capacity, README) + MDT-110 (8b3361f73)
- fix(host-setup): P-plat-19g disk precheck with POSIX df -Pk (867cf0bd6)
- fix(host-setup): P-plat-19g df -P and --output are exclusive (disk precheck refused every run); long-run tests fail fast (75be624b6)
- fix(host-setup): P-plat-19g r1 fixes (Opus FIX-FIRST 1-13) (d6f6d0138)
- fix(host-setup): P-plat-19g accept-eval: a load that never hit the ceiling is INCONCLUSIVE, not FAIL (b33f2295c)
- fix(host-setup): P-plat-19e r2 fix-forward: zero-with-suffix DEV_MEMORY_MAX refused (B1a), migration block corrected (both control dirs, drain held through step 4, derived targets, role guard), MDT-109 follow-ups (cd9cfe868)
- fix(host-setup): P-plat-19e impl r1 fix round 1: F1 migration sets keys empty, F2 reload caveat + drain step 0, F3 reclaim the load tiers not dev.slice, B1 refuse unlimited DEV_MEMORY_MAX; leftovers filed as MDT-109 (82b0e571e)
- fix(host-setup): P-plat-19e shellcheck SC2034 (render-var arms, unused loop variable) (57a96d679)
- fix(host-setup): P-plat-19e drop the word 'reserve' from code and key text (WordingTests: the excluded capacity is never a reserve); K is the host keep (58c36ea78)
- fix(host-setup): P-plat-19e pre-flight floor scan is systemctl-free (read-only), wizard accepts DEV_HOST_MEMORY_MEASURED, tests follow (63549e514)
- fix(mdt-cockpit): P-plat-19d review r1 findings 1-4, 6 (3b32e3aca)
- fix(mdt-cockpit): retired-key WARN avoids the _mdt_ helper namespace; oomd check tests use an absolute bash (P-plat-19d, gate round 1) (a80d80b96)
- fix(host-setup): rely on finite caps and swap, not systemd-oomd (07dc9d689)
- fix(mdt-cockpit): devcontainers run the image CMD under an init (MDT-107, json flip) (ae7fd75ea)

### Changed
- Record Codex account entitlement and per-model effort defaults (8dfe25286)
- Add a console query for the Codex model catalog; correct the sol/home claim (4cc7578cf)
- Document per-harness controller capabilities and give claude-od its own --help (1a6d9e2f7)
- cmru: rename versions verbs and explain declines (084cc9242)
- scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md: self-review round 2 -- a false conclusion in MDT-118/CTL-109 wording (dc5fc4953)
- mdt-cockpit/KNOWN_ISSUES_TODO_BACKLOG.md: MDT-118 -- the --load build flow presupposes a dockerd an agent's tool shell does not have (10ca2a39f)
- chore(mdt-cockpit): export tester artifacts (cd639e76a)
- chore(mdt-cockpit): align VS Code API type floor (771e5cffa)
- mdt-cockpit: rollout script carries newer first-party wheels into a running cockpit (e96673747)
- mdt-cockpit: keep the credential status line unindented for the shell hook (dfbddce7d)
- mdt-cockpit: fix the review findings in `mdt-docker-auth` (c4db9d0d8)
- mdt-cockpit, wings: record the true credential-store cause and file MDT-117 (6808c72a8)
- mdt-cockpit: `mdt-docker-auth` — repair the Dev Containers credential source (04db917d9)
- mdt-cockpit: `mdt-tmux` for the per-terminal tmux sessions a reconnect leaves (72f1f228d)
- claude-od: pin the base URL and check the settings file, not only the shell (e1fcc0872)
- mdt-cockpit: `claude-od` for both Open Design accounts; controller: batch evidence by phase (1d89972cc)
- Fix accept kit slice floor proposal rows (68b1a9cc6)
- Fix accept kit DAMON operation check (ca4b64ddb)
- Harden acceptance run host probes and source identity (1e146eb56)
- Document repeatable root acceptance run delivery (78cb6452a)
- Run accept environment preflight before host changes (d40181e3a)
- Restore only WAL-owned DAMON sysfs growth (5c342bd11)
- Model DAMON sysfs child creation in accept kit fakes (3a796c432)
- Audit DAMON sysfs configuration and sampling (ba1c46675)
- Create DAMON context before reading operations (af7ca8822)
- accept kit v2 fix round 3: the sshd row records the larger duration as S.mmm, never as bash arithmetic (07dfbe0d2)
- mdt-cockpit: size the smoke lane budget from the measured loaded-host worst case (6m -> 15m, P-plat-19m) (8031f7732)
- accept kit v2 fix round 2: every wait the kit's tests pay is bounded, and the stale-container rm stops being unbounded (22772c7c4)
- accept kit v2 fix round 1: README restore text, the design's 2.6/3.3 sentences, the CHANGES entry (292cc5c5e)
- accept kit v2 fix round 1: H2 latency exemption, M2-M4, L1-L7 and the nits (6dc5a9cba)
- accept kit v2 fix round 1: the restore puts the host back at what the run found (ea50a6d1a)
- accept kit v2 (gate fix): the drift test raises its own dwell so a second judged tick carries the foreign write (319aaeb86)
- accept kit v2 (gate): the fake host runs two ticks per step so the smoke lane fits its budget (28ce5fa35)
- accept kit v2 (6/7): the run order, the v2 changelog entry, the DA-02 backlog entry (9f6166dde)
- accept kit v2 (3+4+5): squeeze run, DAMON hot set, the step-and-run judge (932504344)
- accept kit v2 (2/7, fix): the unopenable-lock case asserts the value that is really there (eb72e0ce6)
- accept kit v2 (2/7, fix): accept-restore.sh must be executable (7b2082ed9)
- accept kit v2 (2/7): restore safety first — accept-restore.sh, the WAL, the accept-lock pause (4dde6e921)
- accept kit v2 design: apply the P-plat-19k r2 fix text (N1-N11, L, nit) (f3c8cfd22)
- mdt-cockpit: MDT-111 review follow-ups (stress budget 4m, blocking fixture write fd, serving thread asserted ended, docs) (b1b130db0)
- mdt-cockpit host-setup: tighten the pinned-FAIL header assertion (P-plat-19h r2) (a162c4590)
- mdt-cockpit host-setup: P-plat-19h r2 fixes (accept-eval proposed K never below the tested K, runaway/OOM docs aligned with tier Max = dev Max) (ef1b36c78)
- mdt-cockpit: MDT-111 FIXED (backlog evidence, CHANGES, stress-lane budget 8m) (557966c7d)
- mdt-cockpit: serve each io-governance FIFO fixture read from a fresh inode (MDT-111) (a37ab07a0)
- mdt-cockpit: io-governance-stress lane (MDT-111: 2 FIFO lister tests x50 on one CPU with a busy loop) (c7ebd99a3)
- mdt-cockpit host-setup: refresh the dev-gates.slice render golden for the corrected comment (P-plat-19h r1) (6371bd0ae)
- mdt-cockpit host-setup: P-plat-19h r1 fixes (accept-eval drops a KEEP pin from the proposal, tier-Max-inert and v1001 doc corrections, MDT-113) (48296d4b3)
- mdt-cockpit host-setup: converge-deferral test current sits above the new 6375M target minus 64M (P-plat-19h) (96b8a4217)
- mdt-cockpit host-setup: refresh the no-policy dev-gates.slice render golden for the comment change (P-plat-19h) (254f1cb49)
- mdt-cockpit host-setup: dedicated-dev tier MemoryMax = dev.slice's Max (no minus-P), accept-eval FAIL pin names measured K, accept kit checkout step (P-plat-19h) (2f3304ec8)
- augeaswrap AW-BL-51: host install documented; mdt host-setup refusals name the procedure (da3fff872)
- run-gate: raise the 14 estate assay-wrapper budgets to inner + 5m (RG-307) (892d86ffa)

### Documentation
- docs(mdt-cockpit): file MDT-120 for the signalled-run lock flake (1d68d1cfd)
- docs(mdt-cockpit): record MDT-119 and the release-block fix (21e440d12)
- docs(mdt-cockpit): document companion extension (cecaba943)
- docs(mdt-cockpit): document companion extension (28ce66235)
- docs(mdt): file MDT-116, the P-plat-19m review follow-ups and kit run lessons (77588be86)
- docs(accept): make post-run recovery standalone (f74618273)
- docs(host-setup): align acceptance kit round four contract (e58e34045)
- docs(host-setup): illustrative step 4 is a psi FAIL with a real load (f00940396)
- docs(host-setup): accept kit v2 r1 review fixes, consistency pass and length (93ba51bb7)
- docs(host-setup): accept kit v2 review r1 fix round (H1-H3, M1-M10, L1-L7, nits) (25595e842)
- docs(host-setup): design the accept kit v2 squeeze test and DAMON floors (P-plat-19k) (b1b5cdf5a)
- docs(mdt-cockpit): P-plat-docs2 r1 fixes F5-F6 (MDT-110 addendum, MDT-111 cross-reference) (7661ddc7a)
- docs(mdt-cockpit): file MDT-111/112, MDT-110 addendum (P-plat-docs2) (d93ec6dfd)
- docs(mdt-cockpit): P-plat-19e design note (from plat-19e-memmodel @da4518f90) (43ba6e21c)
- docs(mdt-cockpit): checkout set, admission on gate workers, oomd check, no own cap for interactive/buildkitd (P-plat-19d items 1, 6, 7, 8) (ea5a79231)
- docs: drop oomd from the dev-tier bounds in mdt_capacity and the cgprofile.slice comment (P-plat-19d item 3) (b03ab4292)
- docs(mdt-cockpit): say what still uses systemd-oomd; host-setup gives it no dev-tier policy (P-plat-19d item 2) (4d7889ff0)
- docs(backlog): scope MDT-108 to finite caps and no systemd-oomd kills (f203cafa0)
- docs(backlog): record MDT-108 dedicated runner overcommit as fixed (5c71296bc)

### Testing
- test(estate-doctor): state the provider-check opt-in instead of inheriting it (dba1f7b91)
- test(mdt-cockpit): match tmux command error guidance (c40ade6ce)
- test: repair accept kit harness and add option A red proofs (caab8c9cb)
- test(accept): normalize fake DAMON sysfs paths (c3244925e)
- test(accept): isolate iomem and fix README phrase (67b48c663)
- test(host-setup): P-plat-19g failed-start test counts the refused bg run (3b6f2cae4)
- test(host-setup): P-plat-19e fix round 1: the F3 test compares the stripped reclaim file (the fake cgroup helper appends a newline) (d1a69866e)
- test(host-setup): P-plat-19e tests: derivation (r1002 numbers), floors + DI2 parity, install blocks, converge over a fake cgroupfs, psi-guard without a High stage, admission from gates MemoryMax (note section 7) (a4282cfef)
- test(mdt-cockpit): drop duplicate ManagedOOM check; assert finite MemoryMax on dedicated-dev gates/background (P-plat-19d item 4) (ca6000ad0)
- test(host-setup): audit the memory policy helper in preflight (84c0f90e0)


## [source-81620d4f91a2] - 2026-11-24
<!-- cmru: generated -->
<!-- cmru: source-end=81620d4f91a25519af79fe198b0bf4ad4fe43572 -->

### Fixed
- fix(mdt-cockpit): image CMD keeps the devcontainer up when its sleep is killed (MDT-107, image part) (26be6c51a)
- fix(mdt-cockpit): change to `.env.ai`, mechanism to source defined files on new shells `$MDT_USER_CONFIG/shell-start.d/`,  deepseek config guide (313ae9dcb)

### Changed
- mdt-cockpit: watcher docs round 2 (9,400 provenance in CHANGES and backlog, MDT-089 gap 3 reconciled) (3616c4bf2)
- mdt-cockpit: watcher docs review fixes (defaults list, process vs container counts, count scope, 9,400 provenance, home-settings cross-reference) (8cb715a3c)
- mdt-cockpit: document the VS Code file-watcher exhaustion case and add a multi-root workspace template with the exclusions (MDT-076 follow-up) (d4aecf063)
- RP-06: docs and backlog texts say the flat downloads files moved and the placeholders are committed (754949c6a)
- RP-04: netcup examples, mounttrace lane, pwmcp, zswap and docs take vm-lab from the resolver (6c829fded)
- mdt-cockpit: MDT-086 verified on the controller host after the cutover (440e44835)
- mdt-cockpit: bootstrap honours a devcontainer.json GID default for the socket groups; the controller host's config defaults to its real cgprofile-control GID (ade725079)
- vm-lab: repoint every reference to the old scripts/vm-lab location; Pillow as the optional record extra (0f3c54385)
- mdt-cockpit: host cutover executed (runbook status), MDT-105 codex install has no retry on ETARGET (dd0b61e71)
- cowtree: resolve refuses a symlinked root, same mode check in resolve and provision, topmost mount wins, exact permission wording, honest zstd rationale (delta review) (2579b6fc4)
- rename repo-paths.toml to vm-lab.toml (named after the project that owns ISOs, base images and VM state); module, verb and wrapper names stay (e7391bc2d)
- cowtree: a set MDT_COW_ROOT that is not on btrfs raises RootInvalid; only unset/empty (and a permission error) means plain (f8f2c2683)
- cowtree: repo-paths.toml gets a required top-level repo key; the CoW folder no longer derives from the directory name, so worktrees share the main checkout's CoW folders (f05f26240)

### Documentation
- docs: review r1 fixes for P-plat-00/03 (house rules consistency, interim exit 3, FD-041/043) (4dfd1fee0)
- docs(backlog): file CTL-37..54, MDT-106/107, FD-039..046 (P-plat-00) (696310699)
- docs: vm-lab.toml is now cowtree.toml in AGENTS.md, BTRFS-COW, MDT-044, downloads README, vm-lab docs and WORK-PACKAGES; state who owns the schema, the entries and the host settings (a3857edd8)
- docs: repo-paths.toml is the single source of the shared paths; checkout stays on ext4, CoW mirror under MDT_COW_ROOT/<repo-name> (MDT-044, cowtree docs, AGENTS.md) (c1b55093a)


## [source-8747b3689fc9] - 2026-11-17
<!-- cmru: generated -->
<!-- cmru: source-end=8747b3689fc90aafd2798994fe2ad1bcad372eac -->

### Changed
- mdt-cockpit: variants test expects the CoW lines active; a host without the area comments both out (8747b3689)
- mdt-cockpit: CoW area on in the templates and the live config; tests keep main()'s endpoint env file out of the repo (9d06724b0)
- mdt-cockpit: endpoint-bridge test expects the optional observer GID the bridge also delivers; augeaswrap AW-BL-51 (no documented host install) (b2c1202e2)
- mdt-cockpit: image also gains xorriso and mtools (527c6755f)
- mdt-cockpit: image gains btrfs-progs, eatmydata, libeatmydata1; host cutover runbook (legacy cgprofile 1.1.0 to the endpoint record) (fb2030844)
- mdt-cockpit: bootstrap bridges a host without an endpoint record from its live cgprofile sockets and docker group (b27986406)
- mdt-cockpit: devcontainer templates and the live .devcontainer deliver the host endpoint facts (MDT-086) (845498f8b)

### Documentation
- docs: interim CoW subvolumes for downloads/iso, downloads/vm-images and the debian-rollback vm-lab; flat downloads files stay until their consumers accept subfolders (9d44fb22b)
- docs: VM file layout (<project>/vm-lab, downloads/iso, downloads/vm-images), raw reflink disks, zstd VM disks; BTRFS-COW.md rewritten forward-only (8dceea1b7)

## [source-38e9092cf1c3] - 2026-11-17
<!-- cmru: generated -->
<!-- cmru: source-end=38e9092cf1c308cbfd36652e6c24b3e44e0d5a97 -->

### Added
- feat(mdt-cockpit): ship OpenCode 2 via @opencode/cli platform packages (fa1d93e51)
- feat(iogovmon): split daemon and control CLIs (640c72fa3)
- feat(mdt-cockpit): host-setup publishes the run-gate gates admission cap from host capacity (MDT-076) (c657acdef)
- feat(iogovmon): extract the IO governor recorder from mdt-cockpit/iogov into its own project (WP-IGM-a) (8f7e01e40)

### Fixed
- fix: verify published run-gate wheel identity (8311c94ba)
- fix: address estate requirements review findings (d3c569a4f)
- fix(docs): complete host and key scrub in persisted evidence (35a98f69a)
- fix(docs): complete evidence scrub headers (d52fb6bf8)
- fix(docs): note remaining evidence scrubs (e16c4acc4)
- fix(docs): scrub evidence paths and reconcile persistence inventory (6cb74ce43)
- fix(cgprofile): address REN-A review findings (e89209ddc)
- fix(mdt-cockpit): apply admission review findings (07320f3e9)
- fix(mdt-cockpit): exclude .assay, stop following symlinks in file searches; document the machine-settings gap (MDT-076) (ad833bd58)

### Changed
- mdt-cockpit: runtime tests honour every INSTALL_<TOOL> build switch via one shared harness helper; AGENTS.md: context-pressure note differs for controller and agent (38e9092cf)
- backlog: subprocess readers that wait for pipe EOF can hang after the child exits (cmru KI-178, mdt-cockpit MDT-104, ciu CIU-220, nyxloom NL-83) (60709acce)
- mdt-cockpit docs: embedded builder is ungoverned; btrfs+zstd measurements; remote builder guide (caa65c2de)
- mdt-cockpit: image contract test honours INSTALL_<TOOL>=false (copilot is off until further notice): disabled tools must be absent, not present (55756b42c)
- mdt-cockpit: resolve the version-record loader at call time so staging tests use their in-memory record (055b9d308)
- mdt-cockpit: restore the ADVISORY labels cmru versions resolve dropped; test pins follow the refreshed record; pin 'now' in the cutoff test (d6ee98d5e)
- mdt-cockpit: augeaswrap joins the first-party wheel set (cgprofile 3.0.0 depends on it; the install is --no-index) (54e2af4ed)
- mdt-cockpit: re-resolve tool versions (record was 30 days old, limit 28); copilot kept out of the image until further notice (ad1f01e6b)
- mdt-cockpit: rename release skip variable to MDT_COCKPIT_IGNORE_NEW_RELEASES; name the env form in the stop hint (cb11414f7)
- Keep VS Code terminal sessions in tmux (111986043)
- skills: refresh agent skills, drop fleetd-cli (fleetd ships its own), add skills-sync.sh with tests and mutants (squash of pi-skills-refresh-20261115 at b7354f626, rebuilt on current main because the branch carried an untrailered merge commit; content equals the reviewed three-dot diff) (6eeceb398)
- Complete persistence fix round 2 (b217175db)
- backlog: fix filing9 review and file follow-ups (cd933d7ba)
- backlog: file KSM and R2 runner follow-ups (bbdb2f9ad)
- mdt-cockpit: preserve bind-source behavior notes (ddb17291c)
- mdt-cockpit: add estate requirements checker (ef7019090)
- backlog: file R2 restart and cockpit follow-ups (6e972a588)
- Merge branch 'persist-docs-20261110' (persist: 588 files of release-program evidence and docs persisted into the repo with SSH-identity, account-identity, host and address scrub, inventory with omission lists and redacted-copy hashes; gates PASS bound to c5ff8eb07; 3 deepseek-fix rounds, luna reviews 1-2 and Sonnet review 3 MERGE) (b21882b37)
- backlog: file r1002 reinstall and CIU R2 follow-ups (24669fd94)
- Merge fresh origin/main into persist-docs-20261110 (17307f0b5)
- Correct IO backlog filing to design rev 4.1 (6557d4cbd)
- Merge origin/main (11b4a7c34) into codex-image-20261108 (ed23b19b8)
- mdt-cockpit: verify_codex_install runs the installed launcher and requires the pinned version (1588e925b)
- mdt-cockpit tests: run the guarded claude/codex manifest probes against shims (dd7669c4d)
- mdt-cockpit docs: Codex npm layout, code-mode tool_mode rule, MDT-P01 report superseded (1ff559f82)
- mdt-cockpit host-setup tests: anchor the validator-order checks on the main-flow call (662e2d912)
- mdt-cockpit: verify the Codex npm install in place; fail the manifest on a broken --version (e8e4cceca)
- Split H1g': keep only the host-setup change; fix review B1 (check.sh probe), survivors and refusal text (70885e1c9)
- Consume published endpoint facts in cockpit templates (58ac28389)
- Update renderer checks for published Docker endpoint (1b85987e5)
- Retire host-setup service provisioning and publish endpoint facts (064ca0916)
- refactor: point the estate at cgprofile (cmru, tester-unified, run-gate, mdt-cockpit, rigor-record, assay, ciu, root files) (246b30136)
- Merge branch 'iogovmon-20261105' (iogovmon: extraction from mdt-cockpit/iogov, iogovmond/iogovmonctl split, version stamping) (c88ed115b)
- mdt-cockpit: fix round 2 admission review findings (710da6cdf)
- Merge remote-tracking branch 'origin/main' into iogovmon-20261105 (88aabb884)
- Merge remote-tracking branch 'origin/main' into mdt-admission-20261105 (40ef88505)
- chore: retire modern-debian-tools-python-debug; mdt-cockpit is its successor (2015c4e00)
- mdt-cockpit: renumber admission backlog item to MDT-077 (56e38fe9b)
- Merge remote-tracking branch 'origin/main' into mdt-admission-20261105 (43edbe407)
- Merge remote-tracking branch 'origin/main' into iogovmon-20261105 (70aac26bc)

### Documentation
- docs: sync KSM rollout status and file NC-53 (044529b2a)
- docs: refresh KSM backlog status after Run-Gate release (333802857)
- docs(backlog): file backlog-filing2 items (f59972d13)
- docs: persist release designs and cited evidence (e1d5fb29c)
- docs(mdt-cockpit): MDT-091 dated worktree audit figures (review nit) (d2a5cb841)
- docs(mdt-cockpit): reconcile memory and worktree inventory facts (13da4f695)
- docs(mdt-cockpit): file MDT-089..MDT-091 (devcontainer Pylance/watcher memory, cockpit cgprofilectl image, worktree pruning policy) (d4287a012)
- docs(backlog): correct stale line cites, blank line, AW-BL-04 open items (review findings 1-7) (1bf488a12)
- docs(mdt-cockpit): file OpenCode 2, codex-image and H1g' review follow-ups as MDT-079..MDT-088 (e7116ee08)
- docs(mdt-cockpit): retirement backlog entry is MDT-078 (MDT-077 is reserved for the admission branch) (95061616f)
- docs(mdt-cockpit): name the marker-file glob exactly; the rescan is up to a whole-workspace walk (review round 1) (629fc43aa)
- docs(mdt-cockpit): terraform.languageServer.enable is window-scoped, not per folder (d9ff3753d)

### Testing
- test: require published run-gate wheel identity (f826fc817)
- test: cover estate doctor review gaps (8f46fa11e)

## [source-b1659836e323] - 2026-11-05
<!-- cmru: generated -->
<!-- cmru: source-end=b1659836e323cd3995105d94455c897968fd5ff9 -->

### Added
- feat(mdt-cockpit): bind host /run/topos read-only into devcontainers (6589c010b)
- feat(mdt-cockpit/host-setup): dedicated-dev shared tree cache host plumbing (AD2-2, MDT-074) (202435a20)
- feat(mdt-cockpit/host-setup): AD2-0 load-tier MemoryMax = dev High, MemorySwapMax = dev swap - protected Lows (267e70c8e)
- feat(mdt-cockpit/host-setup): dedicated-dev load tiers (gates, background) MemoryHigh/Max below dev.slice by the protected tiers' MemoryLow (286002597)
- feat(mdt-cockpit): HOST_ROLE=dedicated-dev memory (MDT-TESTHOST-MEM): RAM+swap minus DEV_HOST_MEMORY_KEEP, no tier ceilings, host protected (de9507821)

### Fixed
- fix(mdt-cockpit): test-render renders tree-cache units via mdt_tree_cache.py; unresolved token guard (MDT-075) (49f8b8889)
- fix(mdt-cockpit/host-setup): tree areas use whole-page sizes; GC tolerates processes that exit mid-scan (8cc7d89d0)
- fix(mdt-cockpit/host-setup): host-check treats DEV_{GATES,BACKGROUND}_MEMORY_SWAP_MAX=auto as derived (54b44ca44)
- fix(mdt-cockpit): dedicated-dev memory review fixes F1-F6 (no ssh OOM drop-in + stale removal, 1G keep with floors, honest bounds docs, 0 pins omit, stale drop-in cleanup, stronger tests) (4e663da8c)

### Changed
- mdt-cockpit: topos.service drop-in keeps /run/topos reachable by the docker group (8dba9c9a7)
- merge(mdt-cockpit/host-setup): AD2-0 load-tier ceilings + AD2-2 tree cache, with review fixes (f1daf2f4d)

### Documentation
- docs(cowtree,mdt-cockpit): neutral shared-tree-cache host contract; host-setup is one optional implementation (6750b9cd2)

## [source-626f9034d12e] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=626f9034d12e092ce5b8437e9d904c4128bdd5ea -->

### Added
- feat(mdt-cockpit): install.sh cpu-benchmark subcommand, mdt-host-check CPU benchmark doctor section, wizard/README text, backlog MDT-066..068 (HB-3) (a8e5081b1)
- feat(host-benchmark): Geekbench 7 baseline 2500 (Ryzen 7 7700 reference), per-major baselines kept (HB-1) (cbda960d5)
- feat(host-benchmark): generalise cpu_benchmark over the Geekbench major (6/7), CDN version discovery, per-major baselines (HB-1) (c251c43a4)
- feat(host-benchmark): shared Geekbench 6 CPU benchmark tool, measured once per host (HB-1) (76ab4ba1d)
- feat(mdt-cockpit): HOST_ROLE=dedicated-dev sizes dev.slice from measured iobench caps, no static fallback (MDT-TESTHOST-IO) (2040f561a)
- feat(netcup): generic runner scripts under scripts/netcup/runner; file r1002 reinstall findings (5498092cd)
- feat(mdt-cockpit): release Python version is a top-level input (LATEST_KNOWN_PYTHON env overrides the bake default) (b2c63bd87)

### Fixed
- fix(mdt-cockpit): drop the Dockerfile pre-fetch of the build's own versioned manifest (404 failed the 20261104 release) (f19c3e088)
- fix(mdt-cockpit): append the nano defaults to /etc/nanorc instead of include (nano rejects set in included files) (77b164cf3)
- fix(mdt-cockpit): shellcheck-clean measured-caps reset (8e2990be5)
- fix(mdt-cockpit): shellcheck clean for the measured-caps loader (48b1abdee)
- fix(mdt-cockpit): release runs smoke and image-runtime-built; bake wires the AI CLI switches; waivers expire (MDT-060/032, MDT-012, MDT-035, MDT-015) (814c45e5e)
- fix(mdt-cockpit): PWMCP join reads the shipped instance identity; fix CHANGES reconcile claim; renumber duplicate backlog ids MDT-032/033 to MDT-060/061 (d1981a718)
- fix(mdt): prepare CMRU env before local-dev tag checks (030bc97bb)

### Changed
- Merge branch 'rigor-hb23-20261105' (12df2ddb4)
- Merge branch 'rigor-hb1-20261105' (b434a9b1f)
- Merge branch 'backlog-findings-20261105' (300a24578)
- Merge branch 'mdt-nanorc-20261105' (713f1d814)
- backlog: CP-57 (doctor caller-group fails for root), MDT-062 (cgprofile 1.x container cutover) (bff860d9b)
- host-setup docs, CHANGES and backlog statuses for MDT-055 / MDT-048 (ba601c9e5)
- host-setup: install, pin and upgrade the native cgprofile service from the released wheel (MDT-055) (3d7f087ab)
- mdt-cockpit: cockpit image carries the cgprofile wheel (cgpctl client), report extra excluded (MDT-048) (b13f21674)
- mdt-cockpit host-setup: docker API socket check (MDT-037), inotify never lowered (MDT-038), install synopsis/observer preflight (MDT-039), bounded cgroup reads + killpg tests (MDT-022), keep caps on transient device loss (MDT-019) (7af159fbe)
- mdt-cockpit: build inputs bind-mounted not COPYed (MDT-061), paginated aged-latest resolvers (MDT-036), PWMCP installer 404 hint (MDT-040) (418058aea)
- mdt-cockpit: test_release_flow finds the wizard's sibling module without PYTHONPATH (release lane was RED) (567c7e8c0)
- mdt-cockpit: smoke lane budget 2m -> 6m (outgrown; the release flow now runs it) (85a844e4a)
- Merge branch 'backlog-platform-20261104' (e69a27940)
- mdt-cockpit backlog: mdt-docker group, image/templates, cgprofile host service, oci-layout bases, shim check, remote runner docs (MDT-053..059) (a6e056c5d)
- Merge branch 'fan-wheels-fix-20261103' (c250b6609)
- Merge branch 'fan-pwmcpnet-fix-20261103' (115825022)
- mdt-cockpit: warn on dev.slice MemoryMax vs RAM_MDT and no disk swap in install/check, revert the dev.slice MemoryLow proposal, VM old-key refusal step (MDT-033 F4, F5, F8) (53f7a7349)
- mdt-cockpit: psi-guard counters keyed by path, vanished source releases, events bounded; drop the vacuous reconcile skip (MDT-033 F2, F3, F6) (c27cc28df)
- mdt-cockpit: --apply-protection never lowers protection, refuses without MDT_EXCLUDED_RAM, shows old->new (MDT-033 F1, F9) (ba27b7683)
- mdt-cockpit: CoW migration needs chattr -i and ordering; devcontainer.json nits; mdt help name; watcher comment (4b55bcdd2)
- mdt-cockpit: pwmcp network join selects this workspace's stack by exact name (F1), inspect --type container (F2), docker ps failure is a warning (F3) (ba95b8df8)
- mdt-cockpit: skills step bounded, warn-once, crash-aware; live docs name /opt/mdt/venv (368f57788)
- Merge branch 'fan-mdt033-20261103' (83c0eb844)
- mdt-cockpit: mdt-psi-guard, the PSI control signal for the protected units (MDT-033.e) (bfdc37cee)
- mdt-cockpit: finalize joins a recreated devcontainer to the running PWMCP stack network (6d89b6fc4)
- mdt-cockpit: host-setup names the capacity unavailable to MDT (MDT-033 a-d) (e811fd40e)
- Merge branch 'mdt-image-wheels-20261103' (4e18dea64)
- mdt-cockpit: finalize installs the first-party CLIs' agent skills into a fresh home (3c5c3a0a1)
- mdt-cockpit: add run-gate to the image's first-party wheels; file MDT-048 (cgprofile ships no wheel) (c5938f3b0)
- Merge branch 'r1002-mdt-fixes-20261103' (0cd520954)
- mdt-cockpit: raise inotify watch limit to 1M (shared by all devcontainers of one user) (0aa7b2df7)
- Merge branch 'devcontainer-reconcile-20261103' (fec43bd21)
- refactor(mdt-cockpit): reconcile the three devcontainer.json files; name mdt-cockpit-<user>-<repo> (7a60ded0b)
- refactor(mdt-cockpit): rename default CoW root /srv/devcontainers-cow to /srv/mdt-cockpit-cow (b4c8898fa)

### Documentation
- docs(mdt-cockpit): file MDT-071, host-setup cannot express no IO limit on dedicated-dev (dd6e5367b)
- docs(mdt-cockpit): file MDT-069 (psi-guard resets cpu.idle) and MDT-070 (Geekbench result page Cloudflare-blocked) (6ec5054d2)
- docs: mdt host-setup, templates and workspace comments name the native profiler service (a4929b53e)
- docs(mdt-cockpit): README tool inventory (MDT-042), release inputs (MDT-046), host-neutral design doc (MDT-041), backlog closes and MDT-060/061 renumber references (7ee7530e2)
- docs(ciu): sweep callers of the adoption's forced spellings across the monorepo (bfb2a0b07)
- docs(mdt-cockpit): keep the old-name guard green (reword MDT-033 note) (af47617f4)
- docs(mdt-cockpit): file MDT-044..047 (CoW host setup, Python variants, release inputs, installer Docker restart) (0a2fd38c3)
- docs(mdt-cockpit): MDT-033 final design (three excluded-from-MDT inputs, disk swap only, no aliases) (2ef29fff1)

### Testing
- test(mdt-cockpit): nano rc check uses a stdlib pty helper (script has no pty on a pipe); cgprofile wheel is checked through cgpctl and cgpd (626f9034d)
- test(mdt-cockpit): the nano rc test quits via Ctrl-X with a 120 s failsafe (runtime lane forbids scenario timeouts under 120 s) (3cc39b32d)
- test(mdt-cockpit): nano rc-error check runs the editor on a pty with a control (36603e338)
- test: isolate prepare_project_environment env in mdt-cockpit test; add cmru-side unit test (ba500e561)
- test(mdt-cockpit): isolate fill prevention test from host disk state (6f669fa26)

## [source-c08b5b89f8a9] - 2026-11-03
<!-- cmru: generated -->
<!-- cmru: source-end=c08b5b89f8a97919b7913dda7259884a8c953145 -->

### Added
- feat(mdt-cockpit): iomon sync.bt (eatmydata proof), preload check, IO-MONITORING-SETUP doc, analyze fixes (ef7c7e5a9)
- feat(mdt-cockpit): iomon eBPF collector (bpftrace block/stall/iocost/writeback/swap) and merged analyze (d1a19a159)
- feat(mdt-cockpit): iogov v1, a recommend-only recorder of long-term storage-capability shifts (raw 4 KiB reads, adaptive scratch write bench, CUSUM recognizer, covariates, distress episodes); design note and tests (2db1712aa)
- feat(mdt-cockpit): iomon - stdlib IO/latency/PSI monitor with active O_DSYNC probe and analyze command (5aba27feb)

### Fixed
- fix(mdt-cockpit): iogov re-review (sysfs hook only with --destdir, fail-closed udev ID_PATH check, LC_ALL=C, detect() unresolved names, longest same-majmin mount, dm/md and .. refusals, stale old/new package recovery, README) (99d163421)
- fix(mdt-cockpit): iogov review findings (unresolved stacked devices, st_dev mount preference, installer path/value validation, whole-disk and ID_PATH cross-checks, atomic package swap, docs) (8d2bfbb70)
- fix(mdt-cockpit): iogov install blockers (btrfs/LVM/md device resolution, explicit-device existence, preflight, install.sh, deployment options) (bec3e7877)
- fix(mdt-cockpit): iomon review findings (locked Writer, surviving readers, capped bpf log, run.sh validation and --mount, opt-in ptrace/apparmor, stop warnings, 64-hex ids, tests, host-agnostic docs) (0dd5e5583)
- fix(mdt-cockpit): iogov residual review notes (clock rollback keeps the budget spent, strict ASCII fullmatch for the budget day) (c73ab1521)
- fix(cmru): orphan-sidecar abandon withholds on publication evidence; build-push callers report an unsynced package; cleanup --policy precondition documented (review round 1) (336938cab)
- fix(mdt-cockpit): iogov final-review follow-up for f2aa25ee3 (huge-int validator crash, budget fails closed, repair-once with preserved unknown keys, future-dated timestamps, sticky-aware symlink chain, hop limit tested) (a155c03de)
- fix(mdt-cockpit): iogov fifth-review follow-up for c3e018efb (one schema for the persisted state, trusted symlink chain for the config, interpreter-agnostic unit verification) (f2aa25ee3)
- fix(mdt-cockpit): review round 2 — manifest version normaliser, host-setup oracles, per-checkout home docs (555e0ad9a)
- fix(mdt-cockpit): iogov fourth-review follow-up for 4e6f87f37 (oneshot units bound by TimeoutStartSec and verified with systemd-analyze, refused state load leaves the file untouched, tolerant resets.log, byte-counted journal limits, NaN-safe schedules, root-owned symlinked config, error note in the journal) (c3e018efb)
- fix(mdt-cockpit): host-setup script defects and docs that disagreed with the code (440f5f258)
- fix(mdt-cockpit): iogov third-review follow-up for 9708c6f8a (no open can block or flood a reader, typed state and journal reads, kill-switch race, rate-limited passive-on-skip, read contract, hung-flush backstop, deprecated config keys) (4e6f87f37)
- fix(mdt-cockpit): manifest records real versions and the full inventory; age policy split pinned (25d8480fb)
- fix(mdt-cockpit): smoke lane green again (5 failures on main since 5a0517dc0/b3b1a0366) (ef271fcff)
- fix(mdt-cockpit): iogov second-review follow-up for 7f38a7743 (operator-uid reports, budget rollover, 4 KiB lane watchdog, fd-verified raw reader, passive evidence on gated ticks, memory pressure in episodes, dead code, docs agree with code) (9708c6f8a)
- fix(mdt-cockpit): iogov review follow-up for 2db1712aa (crash-safe reserved budget and bench backoff, streaming recognizer with persisted baselines and closed windows only, no-follow/TOCTOU-safe files, locks, hard clamps, flush watchdog, container cache, mutant-killing tests, hardened units) (7f38a7743)

### Changed
- Merge iogov install fixes: btrfs/LVM/md device resolution, preflight, install.sh, deployment options — vbpub@99d163421 (8aa3fdd3a)
- Merge iogov v1, iomon, cmru post-7.0.0 fixes onto main (recovering merges made on a detached HEAD) (877499fa0)
- Merge cmru post-7.0.0 fixes: KI-86/91/97, orphan sidecar withhold, cleanup max_age, dockerignore artifacts — vbpub@869473a03 (ea3ce6291)
- Merge iomon sampler + bpftrace container, setup doc and findings (reviewed, fixes folded) — vbpub@0dd5e5583 (039ff443d)

### Documentation
- docs(mdt-cockpit): MDT-033 revision 2 (set-aside RAM + expected prod swap are the two inputs) (c08b5b89f)
- docs(mdt-cockpit): MDT-033 revision (overcommit via zswap, weights, memory.min on host services, PSI control) (aef6747c7)
- docs(mdt-cockpit): file MDT-033 (RAM reserve drives host-setup memory sizing) (7494d68cf)
- docs(mdt-cockpit): file MDT-032 (iogov prevention test depends on live disk fill) (457a31c35)
- docs(mdt-cockpit): backlog MDT-032..MDT-043 from the 2026-10-27 deep review (MDT-028..031 are the iogov branch's) (e9de4be55)
- docs(mdt-cockpit): backlog MDT-028..MDT-031 from the iogov v1 second review (per-cgroup swap counters in episodes, protected-process canary, gate reachability on a never-calm host, iobench ceilings bridge) (df1846f22)
- docs(mdt-cockpit): host-setup README restart note for the preserved runtime directory (review round 1); CHANGES wording (383e83ccf)
- docs(mdt-cockpit): land the unmerged parts of MDT-008 (directory bind-mount identity design, README/CONSUMERS notes, docker-api-socket comment); re-point examples at pwmcp 1.64.0-r4; retire the stale UNRELEASED CHANGES block; MDT-027 status (cc0408e46)

### Testing
- test(mdt): avoid pipefail false negative in renderer gate (32c2aa7fb)
- test(mdt-cockpit): pin Docker API socket bind-mount identity in test-render.sh (bcdc57122)
- test(mdt-cockpit): shellcheck is required, not optional, in the HOME-PERSISTENCE snippet lint (c0139e54e)

## [source-1bc10c5a6b68] - 2026-10-27
<!-- cmru: generated -->
<!-- cmru: source-end=1bc10c5a6b68e64434255137407821a8483fba2a -->

### Added
- feat(mdt-cockpit): wire ov, dry, yazi and sss as pinned, sha256-verified staged tools (15f1b1cf7)
- feat(mdt-cockpit): terminal defaults (zsh, scrollback, persistent sessions), opt-in key/tmux VS Code snippets, tmux/git/readline/vim system defaults (8020843f4)
- feat(mdt-cockpit): MDT_BUILD_UNSAFE_IO (cmru.toml [env] -> bake -> Dockerfile ARG) makes dpkg skip fsync during the image build only; host-setup install.sh reminds about a docker restart only when pending (b3b1a0366)
- feat(host-setup): DEV_BUILDKITD_GC_KEEP bounds the BuildKit build cache (gckeepstorage, default 50 GB) (2bbc0d2b1)
- feat(cmru): cmru build builds the checked-out commit by default (--from-origin-main for the old snapshot, --allow-uncommitted named in the dirty refusal); docs(mdt-cockpit): BUILDKITD-FLOWS architecture + trade-offs, governor device-only mode, MDT-026 (a47483296)
- feat(host-setup): DEV_BUILDKITD_CACHE selects the BuildKit cache source (volume or host path); stage_tool_artifacts caches under artifacts/cache, not .git; governor design: protect list, cgroup targets, optional tracing (01ae755e0)
- feat(estate): builder defaults are environment-overridable; pwmcp builds through a plain builder when no managed endpoint is configured (45efdcebf)

### Fixed
- fix(mdt-cockpit): oci-push test polls for the registry:2 start-up instead of probing once, and removes the registry when setUpClass fails (first real release run failed the lane once, passed on identical rerun) (1bc10c5a6)
- fix(mdt-cockpit): manifest recorded 'ov version 0.55.0 rev:...' and 'Yazi' instead of the versions (multi-line/prefixed --version output); seen in the first real build of vbpub@093420989 (2eefd4c92)
- fix(mdt-cockpit): manifest RUN sourced no tool-versions.env, so DRY_VER/SSS_VER were unbound and the build failed after the tool installs (found by the first real build of the aged-latest tools) (093420989)
- fix(mdt-cockpit): review round 1 for the aged-latest resolver (normalise a v-prefixed override, verified-API wording, README and CHANGES no longer claim pins) (ee33544e4)
- fix(mdt-cockpit): review round 1 for ov/dry/yazi/sss (dry checksum grep lost its file operand and broke the build; add the staging tests the first commit lacked; dry has no confirmed version flag) (1a3aaf24b)
- fix(mdt-cockpit): review round 1 (broken runtime tests, zsh readline parity, Task-Manager key, balanced-profile costs, check.sh threshold path, non-fatal sysctl, stale docs, manifest list) (540d893cf)
- fix(mdt-cockpit): install inotify sysctl, check it, exclude generated trees from the VS Code watcher (MDT-003) (d4b844f0d)
- fix(mdt-cockpit): install inotify sysctl, check it, exclude generated trees from the VS Code watcher (MDT-003) (68a4cb487)
- fix(host-setup): reject a multi-line cache value, soften the unmounted-mountpoint claim; artifact cache falls back when the toplevel is unusable (review fixes) (67dc38912)
- fix(mdt-cockpit): devcontainer templates declare no features (updateUID build FROM a local tag fails on the remote builder); governor design: prod-latency objective, fill covariates, no stored-calibration bounds; MDT-024/025, cmru KI-94 (3d8e36f0a)

### Changed
- mdt-cockpit: replace hard pins for gdu/dust/ov/dry/yazi/sss with build-time newest-release-at-least-14-days-old resolution (b78805d85)
- mdt-cockpit: update docs, script, template (5a0517dc0)
- refactor(estate): BUILDX_BUILDER/BUILDKIT_HOST declared once in cmru.orchestration.toml; old mdt copy builds through the configured endpoint (210bb05e2)

### Documentation
- docs(mdt-cockpit): IO governor: iogov-probe spec v1 (Fable round 5) and Astra's critique (3126b6233)
- docs(mdt-cockpit): IO governor Fable round 4: probe ladder and long-term shift recognizer (zram out) (3be8337c1)
- docs(mdt-cockpit): IO governor third opinion (Fable 5.1 blind then disclosed), session id recorded (fe0d86d57)
- docs(mdt-cockpit): IO governor second opinion (Codex gpt-6-astra, blind round and critique), session id recorded (0a68165ad)
- docs(mdt-cockpit): bash/zsh common use, DEVCONTAINER-MECHANISMS.md (60be76637)
- docs(mdt-cockpit): governor test plan - slow fsync via dm-delay in the guest (3345b9d4d)
- docs(mdt-cockpit): governor design 2a - vrate floor is caused by our own nr_requests=16 (tracepoint measurement) (b44d85e83)
- docs(mdt-cockpit): IO governor candidate designs and VM test plan (e152bb3ec)
- docs(mdt-cockpit): MDT-024 cold-cache btrfs trial result (18ecaa3ae)
- docs(mdt-cockpit): governor infers passively with bounds and no probe; MDT-024 buildkitd cache on btrfs (d7441ebdc)
- docs(mdt-cockpit): IO governor design; MDT-023 backlog; cmru KI-93 (cmru build dirty-tree) (beb15eece)

## [source-c7938ea382b8] - 2026-10-23
<!-- cmru: generated -->
<!-- cmru: source-end=c7938ea382b8a1f2d11e5fc3be41c0cdb4575be1 -->

### Fixed
- fix(mdt-cockpit): oci-push builds only through the managed mdt-buildkitd (f21f4c147)

### Changed
- refactor(mdt-cockpit): oci-push wording and fixtures name no mdt-specific endpoint (c7938ea38)

## [source-41944bebeb34] - 2026-10-22
<!-- cmru: generated -->
<!-- cmru: source-end=41944bebeb342f78fb747413bbfed28d8a6af475 -->

### Changed
- Release metadata prepared by CMRU.

## [source-6779722438f3] - 2026-10-22
<!-- cmru: generated -->
<!-- cmru: source-end=6779722438f3027e190067cb97e55d9b136912fa -->

### Added
- feat(mdt-cockpit): host-setup wizard: nine numbered steps, related questions grouped, change summary (a8baa4ba8)
- feat(mdt-cockpit): host-side-folder devcontainer template and opt-in CoW mount lines (666db1b7c)

### Fixed
- fix(mdt-cockpit): route every host build through mdt-managed; bootstrap roles from mount targets (MDT-HS-08) (7ab0d0187)

### Documentation
- docs(mdt-cockpit): CoW btrfs exploration, tool ciu integration (677972243)
- docs(mdt-cockpit): restructure host-setup.env.example (overview, apply-mode tags, logical order; no value changes) (8a3b087a6)
- docs(mdt-cockpit): optional btrfs copy-on-write area for the cockpit (BTRFS-COW guide, user-area and self-check scripts) (1ea00398d)

## [source-174351ab708e] - 2026-10-21
<!-- cmru: generated -->
<!-- cmru: source-end=174351ab708e540e0d7781d0646b1899c9feaedf -->

### Changed
- mdt-cockpit: MDTC-05 skopeo temporary pin 601 -> 701 (66ae8550a)
- mdt-cockpit: MDTC-05 review fixes - vendor origins at 700, oldstable wording (66ad84a0c)
- mdt-cockpit: MDTC-05 apt priority policy by archive name (backports pin was inert) (cb92959f4)
- mdt-cockpit: skopeo/testing step after the last other apt update; capture dry-run output (no pipefail SIGPIPE race) (29c152164)
- mdt-cockpit: review fixes (priority-100 docs, testing COPY before skopeo, skopeo fails closed, oldstable pins checked) (8e3433a61)
- mdt-cockpit: docs triad, CHANGES and tests for gdu/dust/testing; pwmcp examples to 1.64.0-r3 (d5c01b6d6)
- mdt-cockpit: Debian testing visible but pinned to 100 (one stanza per archive) (b867e4346)
- mdt-cockpit: add gdu 5.38.0 and dust 1.2.6 (pinned, sha256-verified) (1e7947d2f)
- SWAP-01 round 2: M5 title quote, guide section cite, [I] on the 30-60 suggestion, UTC time (a6d127942)
- SWAP-01: vm.swappiness low (10) on these hosts; resolves GG-6 (a4bc5b211)
- mdt-cockpit backlog: drop the old-project-name mention (rename guard) (43e5e2986)
- DOCS-FOLD-01 round 2: repoint MDT-021 and DESIGN-GUIDE to MEMORY-ARCHITECTURE; drop process remarks (aacb94f24)
- DOCS-FOLD-01 review fixes F-01..F-08: memory.low claim corrected, boost chain labelled, one canonical home per fact, 125 s, stale rows, README:130, MDT-022 citations (fa215e600)
- DOCS-FOLD-01: fold operator-approved facts A-D into the docs (c5b79f9f2)
- mdt-cockpit host-setup: keep the pre-rename project name out of a lib comment (MDT-HS-07) (1b7392713)
- mdt-cockpit host-setup: MDT-HS-07 review round 3 (H-71 daemon chain, H-69 pause reader) (a814ec5af)
- mdt-cockpit host-setup: MDT-HS-07 review round 2 (H-65, H-66, H-67, the re-assert pause) (a6cc60b7b)
- mdt-cockpit host-setup: check.sh sub-ceiling min() and conditional mdt-buildkitd restart (MDT-HS-07 live findings) (7929bae28)
- mdt-cockpit host-setup: MDT-HS-07 review fixes (H-58, H-59 and non-blocking items) (254021d80)
- mdt-cockpit host-setup: IO scheduler and io.cost as host-setup keys; BFQ retired as the weight mechanism (MDT-HS-07) (588cd6ca2)
- mdt-cockpit host-setup: MDT-HS-06 review fixes (H-55, H-56 and nits) (de42b1dd9)
- mdt-cockpit host-setup: MDT-HS-06 docs, backlog incident record, VM spelling-migration step (089bd4546)
- mdt-cockpit host-setup: apply and verify the whole IO batch, reload once for all units (MDT-HS-06) (6a16e2488)
- mdt-cockpit host-setup: MDT-HS-05 review fixes (H-46..H-51) (0210aa4dc)
- mdt-cockpit host-setup: reload udev rules when MDT's queue rule is removed (MDT-HS-05) (8ab2732e2)
- mdt-cockpit host-setup: writeback and root-queue settings as host-setup keys (MDT-HS-05) (bc3dcfbc4)
- mdt-cockpit host-setup: persist the self-heal reload limiter across runs (MDT-HS-04 review H-39..H-41) (d383783f2)
- mdt-cockpit host-setup: allowlist the read-only IO device helpers in the install preflight scan (MDT-HS-04) (113127462)
- mdt-cockpit host-setup: match the IO_SD_DEV derivation inside install.sh's if (MDT-HS-04) (e8748de55)
- mdt-cockpit host-setup: test-render exempts the install-derived IO_SD_DEV from the env.example rule (MDT-HS-04) (9c3818cc7)
- mdt-cockpit host-setup: self-heal stale per-spelling IO limit entries with one daemon-reload (MDT-HS-04 live evidence) (561c161c1)
- mdt-cockpit host-setup: systemd gets /dev/<DEVNAME> of the whole disk; split install messages; MDT-020 (MDT-HS-04 review H-33..H-35) (f4e1f5ab2)
- mdt-cockpit host-setup: IO caps use /dev/block/MAJ:MIN and reset-then-set in one call (MDT-HS-04) (79ed3c7d2)
- mdt-cockpit host-setup: check.sh reports guard state distinctly, unreadable journal, rm race (MDT-HS-03 review H-29..H-31) (2ee58ffea)
- mdt-cockpit host-setup: guard survives vanished containers, rolling malformed window, throttled sweep (MDT-HS-03 review H-25..H-28) (a0ec58bcb)
- mdt-cockpit host-setup: guard reads Actor.ID and survives one malformed event (MDT-HS-03) (ecc7ee741)
- mdt-cockpit host-setup: MDT-HS-02 review fixes (H-18..H-20, H-22..H-24) (f872df62c)
- mdt-cockpit host-setup: buildkitd socket wait 60 s; upgrade acceptance shows the install output on failure (cab998e80)
- mdt-cockpit: MDT-HS-02 item 4 (devcontainer template audit) and VM upgrade acceptance (48ddc9218)
- mdt-cockpit host-setup: MDT-HS-02 items 1-3 (optional keys single source, DAMON default yes, guard re-confirmation) (8ff509d82)
- mdt-cockpit host-setup: README wording matches the doc test (inactive) (1cb2fde93)
- mdt-cockpit host-setup: final round (H-15, H-16, H-17) (2471120d4)
- mdt-cockpit host-setup tests: order check uses the destroy command, not a comment (e38aae5fa)
- mdt-cockpit host-setup: review fix round 2 (H-11..H-14) (e8e4dd0b9)
- mdt-cockpit host-setup tests: guest install wrapper runs ./install.sh from host-setup/ (815f94a35)
- mdt-cockpit host-setup tests: shared-definition comparison uses the same labels (43ab605f4)
- mdt-cockpit host-setup: review fix round 1 (H-01..H-10, buildkitd timeout, VM diagnostics) (6bc43bc35)
- mdt-cockpit host-setup tests: fixture fixes from the first smoke run (206976032)
- mdt-cockpit host-setup tests: watcher fixture uses schema 3 and an explicit baseline checker (862871eda)
- mdt-cockpit host-setup: per-tier IO caps, VM governance acceptance, plausibility in both consumers (MDT-HS-01 A1) (946d60f73)
- mdt-cockpit host-setup: dev.slice IO governance that is really in effect (MDT-016) (a823bda37)
- backlog: file A-06 (Calls defaults), A-11/A-12 (tester-base TB-01/TB-02), B-06 (MDT-015) from INT-01 review (9eaf6f960)
- mdt-cockpit: credsStore message and comment, aider window clock (review B-04, B-05) (3f3b62701)
- mdt-cockpit README: resolve committed conflict markers; add a repo-wide marker guard (review A-01) (236cd57fe)
- Merge mdt-home-persistence-20261018 (daf47a2e9) (INT-01 step 4) (5e2dff706)
- mdt-cockpit: aider deps_before is held to the estate window; an override released inside the window is shown as waiving it; the doctor never echoes an invalid credsStore name (MDTC-03 Z1-Z3) (daf47a2e9)
- mdt-cockpit: dependencies obey the 14-day window (npm --before / pip --uploaded-prior-to), record cross-checks, override reasons, exact 28-day boundary, manifest cutoffs; advisory docs and test (MDTC-03 Y1-Y3, Y5) (feff2d485)
- mdt-cockpit: label the eight OCI version records advisory (not consumed by the build, MDT-009) (MDTC-03 Y1) (a989b6d55)
- mdt doctor: a credsStore is queried with the helper's list verb, never get; absent helper reads 'cannot confirm' (MDTC-03 Y4) (a96c1e968)
- mdt-cockpit: the venv installer layer loads tool-versions.env (aider's commit pin was unset at build time; -18 build failed there) (574c1c925)
- mdt-cockpit: Docker Hub login docs + non-fatal mdt doctor notice, AI CLI version docs, cmru gaps G6/G7 and backlog (MDTC-03 X2/X3) (ff2f4185a)
- mdt-cockpit: stage copilot/openclaw/claudelink from the committed cmru-versions record; aider pinned to an exact main commit (MDTC-03 X1) (8e88ca315)
- mdt-cockpit: make cmru versions resolvable - literal patch tags for the OCI targets, npm targets for copilot/openclaw/claudelink, committed resolved state (MDTC-03 X1) (561b9df44)
- mdt-cockpit: the oci-push generated-path allowance mirrors cmru's changelog rule (W3) (78447b4fe)
- mdt-cockpit: the oci-push layout is bound to the current build; the target is explicit; the private tag is always removed (V4) (48bb2b44e)
- tester-base: the release version is derived late from VERSION, the push logs in explicitly and pushes the version tag last (V1, V2); cmru gaps recorded (908ca11e3)
- mdt-cockpit: the smoke lane also deselects the OCI-layout push module explicitly (R6 completion) (9288d680e)
- mdt-cockpit: zsh cases fail when required (D-003), oci-push image derived from the release (D-006), explicit bake-test deselection (R6) (d5140dabd)
- mdt-cockpit: the buildx-dependent bake-file test moves to the oci-push lane (T8 skip-diff) (cd119a5f8)
- mdt-cockpit: oci-push lane runs the OCI-layout push test inside the mdt-cockpit image (MDTC-02 T6) (3cd0b0131)
- mdt-cockpit: step 0 (M1-M3) exact recorded versions for codex/reasonix/pi/opencode, published npm pins, one install-enabled rule (b8aca9fc1)
- mdt-cockpit: handoff MDTC-02 (tester-base) with controller amendments A1-A6 (317a37d55)
- mdt-cockpit: history parser passes non-RUN base layers (debian.sh) but still fails unrecognised RUN forms (cfafccf32)
- mdt-cockpit: R16 version policy for user-updatable tools; N7 history parser for bash; N8 skip Claude resolution; N9 /etc/profile assertion (92da43cdb)
- mdt-cockpit: the login hook de-duplicates PATH, keeping the first occurrence (N6) (5a85bd9a3)
- mdt-cockpit: record the measured 00-restore-env growth in login shells (dc0ab38e8)
- mdt-cockpit: cleared-environment PATH expectation names the shell's own default (env -i bash) (876cbabc9)
- mdt-cockpit: login shells keep runtime PATH additions; the hook merges the managed entries (N1, operator decision) (532b03d8e)
- mdt-cockpit: document the measured login-shell PATH limit (N1) (836dbb3af)
- mdt-cockpit: round 3 - Claude version is required and age-checked, local-dev purges same-distribution wheels, history parser ignores the ARG blob (N2-N5) (5b97af1d0)
- mdt-cockpit: zsh login shells get the image PATH too (found by the lane on the -10 images) (ca89e30b1)
- mdt-cockpit: ignore the generated pip/wheels/RESOLVED.json report (79d271696)
- mdt-cockpit: lane scenarios drive tools by what they show; nvim starts the tree once; finalizer runs in the template environment (R3, R4, R5) (1f94cbd65)
- mdt-cockpit: Claude Code is an npm-global install under /opt/mdt/npm; update policy documented (R14, R15) (f9ac5abd0)
- mdt-cockpit: permission-layer detector catches find -exec and metadata-only rewrites (R13); ZSH_COMPDUMP doc corrected (R12) (e71efa9f4)
- mdt-cockpit: the rename guard scans every text file for both spellings and its retired-name list can match (R11) (ffabf0808)
- mdt-cockpit: the D1 notice prints a full GitHub URL (R7) (d39c2c4d0)
- mdt-cockpit: publishing requires the exact release label (R8) (b2e41be16)
- mdt-cockpit: mdt-perms requires g+rw, pins its group, and fails closed (R6, R8) (47d84b952)
- mdt-cockpit: PATH hook reads a build-time file; provenance compares wheel content (R2, R10) (9bd51ca65)
- mdt-cockpit: local-dev wheels travel in their own context; the wheel set must equal the resolver report (R1, R9) (685a1752a)
- mdt-cockpit: mdt-perms wrong-group check no longer needs a second group membership (C7) (baacee61d)
- mdt-cockpit: smoke lane reports skip reasons (-rs) (2f68fe938)
- mdt-cockpit: an empty or incomplete first-party wheel set fails the build in every mode (C6) (5e68efc1d)
- mdt-cockpit: build-mode label is asserted present; local-dev provenance cannot skip (C4, C5) (51eba89c5)
- mdt-cockpit: retire the old display name from image labels and templates; drop stale console logs (C1-C3) (1810c90e0)
- mdt-cockpit: stop the ordering test leaking MDT_BUILD_MODE into other tests (6c5af0240)
- mdt-cockpit: close MDT-006, document /srv claim and measured AI CLI update paths (9743ad0bc)
- mdt-cockpit: image-runtime lane, runtime scenarios, and fixes from the first real build (3427dd734)
- mdt-cockpit: local-dev build sets the build mode before evaluating the tag plan (1eeee8e38)
- mdt-cockpit: fresh-home redesign, mdt group, system-wide defaults, local-dev build (MDTC-01 phase 1) (d41ee1a40)
- mdt-cockpit: handoff MDTC-01 (fresh-home redesign + runtime tests) (d834ea8eb)
- mdt-cockpit: baseline fork with full-home persistence (pre-review) (ad46d4fa1)

## Detailed notes for the 2026-10-21 to 2026-10-23 source releases (hand-written)

These entries describe changes (MDT-HS-07, MDT-HS-08, MDTC-04, MDTC-05) that already shipped in the generated source releases above; the block was a leftover draft under a bare unreleased heading and is kept only for its prose detail.

### Fixed (MDT-HS-08)
- host-setup: every build on the host now reaches `mdt-managed` whoever starts it. Live incident 2026-10-22: VS Code Remote-SSH "Reopen in Container" failed with `No such container: buildx_buildkit_keen_mestorf0` because the Dev Containers CLI (a child of VS Code's non-login SSH server, user shell zsh) never read `/etc/profile.d`, fell back to a stale per-user `docker-container` builder, and `mdt-buildkit-guard` removed its worker. New `docker-buildx` Docker CLI plugin shim (`host-setup/scripts/docker-buildx-shim.sh` -> `/usr/local/lib/docker/cli-plugins/docker-buildx`, ahead of the packaged plugin in Docker's search order) selects `mdt-managed` when `BUILDX_BUILDER` is unset or the CLI-injected `default`, registers the `remote` node (`default-load=true`) in the caller's own Buildx state on first use, never falls back to the built-in builder, and leaves a named builder, a non-`unix://` `DOCKER_HOST`, the metadata handshake and `MDT_BUILDX_PASSTHROUGH=1` alone. A marked `BUILDX_BUILDER`/`BUILDKIT_HOST` block in `/etc/environment` covers PAM sessions; `install.sh` proves a fresh user with an empty environment resolves `mdt-managed` (exit 2 otherwise). Design, measurements and rejected alternatives: `docs/BUILD-ARCHITECTURE.md` "Making every build use mdt-managed". Oracle `host-setup/tests/test_docker_buildx_shim.py`
- host-setup: `/etc/profile.d/mdt-buildkit.sh` no longer exports `BUILDX_CONFIG=/etc/mdt/buildx`. Measured: that root-owned directory fails every non-root build (`permission denied` on `activity/`, then `refs/`) because Buildx writes build state there on each build; users build from their own `~/.docker/buildx`. A stale export from an older shell is dropped by the shim; `/etc/mdt/buildx` remains the installer's root-owned reference and reachability proof. `mdt_buildkit_builder.py` runs Buildx with `MDT_BUILDX_PASSTHROUGH=1` (it manages builders explicitly) and registers with `--driver-opt default-load=true`
- host-setup: warnings and errors name the variable or file that decides them and say what to change. New shim/installer/check messages carry the cause, the path or variable involved (`BUILDX_CONFIG`/`DOCKER_CONFIG`/`HOME`, the socket, the plugin directories) and the way out; the shim registers under the account's passwd home when `HOME` is unset (as the Docker CLI itself does), and shows Buildx's own output when registration fails. Existing install-time warnings now name their variables: `WARN: DEV_IO_CAP_PCT=30 is outside the recommended 60-80 band ...`, and the memory `REVIEW WARNING`s name the `DEV_*_MEMORY_*` keys to change. Bootstrap errors for conflicting spellings, a source mounted as both home and `/tmp`, an unresolvable cgroup slice and the fallback set say which `devcontainer.json` entry or host step to fix
- host-setup: the guard's TERMINATED/REPORT-ONLY line for an unapproved worker names the builder (from the container name) and the remedy (`docker buildx rm <builder>`, build via the shim or `--builder mdt-managed`); `mdt-host-check.sh` reports the shim, the `/etc/environment` block and a fresh-user probe
- host-setup: every variable in `host-setup.env.example` states its allowed values on a `# Allowed KEY[, KEY...]: <grammar>` line (brace groups allowed); `host-setup/tests/test_env_example_allowed_values.py` fails for a variable without one or a line naming a variable that is not set
- devcontainer bootstrap (`templates/initialize_container_environment.py`): the home/`/tmp` role of a `$HOME` source comes from the mount **target** (`/home/<remoteUser>`, `/tmp`), not from the names `mdt-cockpit-home`/`mdt-cockpit-tmp`; a consumer that renames its sources (for example `mdt-cockpit-vbpub-home`) now gets `0700`/`1777` instead of `0755`, and the old-state notice names the source actually mounted. One source mounted as both home and `/tmp` is refused. The `DEVCONTAINER_MISSING_BIND_SOURCE_POLICY=fail` error names the variable, `/etc/mdt/host-setup.env`, the allowed values and the exact `mkdir -p`/`touch` for the missing path; the start-up banner lists the allowed values. `test_loaded_host_cgroup_unit_must_have_an_installed_file` no longer depends on whether the machine running it has the real unit installed

### Fixed (MDTC-05)
- apt priorities: the old `backports.pref.in` rendered `Pin: release a=trixie-backports`, which matches no archive (`a=` compares the Release `Suite:`, here `stable-backports`; `trixie-backports` is the `Codename:` for `n=`). Measured with a synthetic index: backports stayed at its built-in 100 (`NotAutomatic`), so the image never preferred backports. Replaced by the operator's `apt/debian-priorities.pref` (`/etc/apt/preferences.d/debian-priorities`: `a=stable` 500, `a=stable-backports` 600), copied as is; the `@SUITE@` template and `/etc/apt/preferences.d/backports` are gone. The backports source stays codename-based; rebuild when trixie becomes oldstable (DESIGN-GUIDE). The system-package install now takes backports versions where offered. Vendor repositories (sury PHP, pgdg, redis.io, docker.com) are pinned to 700 by origin in `apt/vendor-origins.pref` so backports (600) cannot replace their packages; the oracle requires a pin for every vendor host the Dockerfile adds. The temporary skopeo pin is 701 (was 501) so neither a vendor (700) nor a backported (600) skopeo can beat testing's. Oracle `scripts/test_apt_preview_archives.py`; image check `tests/runtime/test_apt_preview.py`

### Added (MDTC-04)
- Tools: `gdu` 5.38.0 (released 2026-10-05; sha256 from upstream `sha256sums.txt`) and `dust` 1.2.6 (released 2026-09-16; upstream publishes no checksum, sha256 pinned in `stage_tool_artifacts.py`), static linux/amd64, pinned to the newest release at least 14 days old **Superseded 2026-10-27:** gdu and dust no longer carry a fixed version or digest pin; the newest release at least 14 days old is resolved at every build, and the dust digest comes from the GitHub release asset (README, "Shell and CLI tooling").
- Debian `testing` as a permanent apt source (`apt/testing.sources`) pinned with `oldstable` and `oldstable-backports` to priority 100 (`apt/preview-archives.pref`, one stanza per archive: a comma list in one `Pin: release` line is an AND and matches nothing); install a package with `apt install -t testing <pkg>`. The skopeo step uses it with a temporary skopeo-only pin removed in the same layer. Oracle `scripts/test_apt_preview_archives.py`; image check `tests/runtime/test_apt_preview.py`
- pwmcp examples re-pointed at 1.64.0-r3 (the build derives the pinned release and `get.py` sha256 from `pwmcp/pwmcp.contract.json` and `pwmcp/get.py` at the source commit; the published `get.py.sha256` f91c7018... matches)

### Added (MDT-HS-07)
- host-setup (review round 3): buildkitd is idle only when the container scope holds exactly the measured daemon chain `rootlesskit` -> `exe` -> `buildkitd` (comm and parent chain); any `buildkit-runc` or other process is busy; the pause reader enforces the 240-minute bound itself and refuses a symlink, a non-regular file, a file or directory not owned by the reconcile's user, or a group/world-writable one
- host-setup (review round 2): the re-assert is split by mechanism (udev trigger / `sysctl -p` / `_mdt_apply_iocost`) with a 30-minute back-off after a failed re-apply, and an explicit time-bounded pause (`mdt-io-reassert-pause <minutes> <reason>`, shown by `mdt-host-check.sh`); the running mdt-buildkitd records what it was started from, so a pending restart is reported by install.sh (exit 2), check.sh and the reconcile and never as "unchanged"; busy detection reads the buildkitd container scope; `--restart-buildkitd` documented
- host-setup (live findings): `mdt-host-check.sh` computes the same `min(sub-ceiling %, absolute pin)` as the reconcile for dev-gates/dev-buildkitd IOPS, so a correct pinned state is no longer a WARN; plain `install.sh` restarts `mdt-buildkitd.service` only when its rendered unit or config changed, and not while a build may be active unless `--restart-buildkitd` is given (WARN, old service kept, non-zero exit)
- host-setup (review fixes): a scheduler is accepted when listed OR available as a module; the minute reconcile verifies and re-applies the scheduler, queue values and io.cost on drift (logged); the legacy path notices a live scheduler that differs from what its rule re-applies; a kept non-identical BFQ rule is reported also under `IO_ROOT_SCHEDULER=kernel`; the VM io.cost acceptance proves the live apply with mq-deadline or `none` (no refusal-only pass); VM budget margin raised to 15 minutes
- host-setup: `IO_ROOT_SCHEDULER` (mq-deadline | none | bfq | kernel, checked against the root disk's scheduler list), `IO_COST_MODEL` (`kernel` = ctrl=auto, or six coefficients) and `IO_COST_QOS` (`off` = enable=0, or six numbers within the kernel's bounds), runtime-optional (empty/absent = not managed, the legacy BFQ rule is kept), asked by the wizard (model from an identity-verified IOB-02 result > existing > `kernel`; QoS existing > `off`). install.sh renders `60-mdt-io-scheduler.rules` for the derived disk (replacing the BFQ rule; a non-MDT BFQ rule only when byte-identical to a known repo copy), writes `io.cost.model` and `io.cost.qos` for the whole disk's MAJ:MIN and reads both back field by field; `mdt-io-cost.service` re-applies them at boot from the env. BFQ is retired as the weight mechanism: IOWeight comments are scheduler-conditional. `mdt-host-check.sh` reports the live weight mechanism (io.cost / bfq / none) from the live files and the scheduler, model and QoS states, and no longer claims "IOWeight is inert" under io.cost

### Fixed (MDT-HS-06)
- host-setup: the IO reconcile applies every managed unit (dev.slice and each capped tier), verifies ALL, reloads systemd ONCE if any disagrees while `systemctl show` reports the intended values, re-applies EVERY unit and re-verifies all; the persisted reload limiter stays. Live incident 2026-10-20: healing one unit reloaded, the next unit then failed as "reload suppressed" and was left uncapped. The VM lane gained a two-spelling migration step; MDT-020 (device-mapper root) stays open with the incident recorded

### Added (MDT-HS-05)
- host-setup (review fixes): interim files are retired only when MDT's own file carries every key they set (else kept with a WARN); the wizard derives the root disk (`_mdt_root_disk_node`) instead of `IO_DEV_PATH`; benchmark proposals are defaulted only with a verified identity beyond the device number; values reject leading zeros, `dirty_bytes` below two pages and an unaligned or sub-page `max_sectors_kb`; `mdt-host-check.sh` reports "live only, not persisted" and notices later overrides
- host-setup: four keys `IO_WRITEBACK_DIRTY_BYTES`, `IO_WRITEBACK_DIRTY_BACKGROUND_BYTES`, `IO_ROOT_QUEUE_NR_REQUESTS`, `IO_ROOT_QUEUE_MAX_SECTORS_KB` (positive integer or `kernel`, runtime-optional), asked by the wizard (benchmark proposal > existing > `kernel`, measured values shown only as a labelled example), validated by one shared validator, rendered by install.sh as `/etc/sysctl.d/90-mdt-io-writeback.conf` and `/etc/udev/rules.d/61-mdt-io-queue.rules` (derived whole disk, sorted after the BFQ rule), applied and read back (non-zero exit on mismatch), the interim files retired only after a verified apply; `mdt-host-check.sh` reports OK / MISMATCH / not managed / could not read per key

### Fixed (MDT-HS-04)
- host-setup: IO caps are given to systemd as `/dev/<DEVNAME>` of the derived whole disk (from sysfs uevent; survives dynamic major renumbering) (reconcile, per-container watcher, rendered `dev.slice` static lines) because `/dev/mapper/<lv>` left the kernel `io.max` empty on systemd 257; every IO `set-property` resets then sets each key in one call so a stale spelling cannot shadow the cap; log lines name the path given to systemd; when the kernel io.max disagrees with `systemctl show` (stale per-spelling all-max entry inside systemd), the reconcile warns, runs one `systemctl daemon-reload`, re-applies and re-verifies, at most once per 30 minutes across runs (stamp file `/run/mdt/io-selfheal-reload.stamp`, cleared by a clean run) and only when show reports all intended values; refusals say what was tried and list the other causes

### Fixed (MDT-HS-03)
- host-setup: `mdt-buildkit-guard` reads the container id from `Actor.ID` (Docker 29 no longer sends top-level `id`) and no longer crash-loops; disagreeing ids are refused, non-container events ignored, and one malformed event triggers a throttled full reconcile instead of an exit (five in a row, or 20 in 60 s, exit); a container vanishing before inspect is skipped (daemon errors still fail); full 64-hex ids required and the sweep uses `--no-trunc`; `check.sh` reports the guard's state distinctly (not installed / not running / active with N restarts) and a journal it could not read as such, not as zero malformed events; `docker rm -f` of a container already gone is treated as gone

### Fixed (MDT-HS-02)
- host-setup: `install.sh` on an existing env file no longer refuses the runtime-optional keys: ONE definition (`host-setup/runtime-optional-keys.re`) is read by both the strict Python validator and the shell helper; present optional keys are still validated, render-time keys still refuse
- host-setup: a non-wizard re-install with an already-confirmed `terminate` guard policy keeps the running guard; the confirmation is recorded in `/var/lib/mdt/guard-terminate.confirmed`; a refusal now happens before any mutation (pre-flight / COMMIT POINT split)

### Changed (MDT-HS-02)
- host-setup: `DAMON_STAT_DISABLE_DEFAULT` now defaults to `yes` (operator decision 2026-10-20)

### Fixed
- host-setup: the dev.slice IO reconcile no longer resets the runtime IO list to empty (which removed the unit-file cap as well); it re-asserts explicit values, reads the kernel `io.max` back after every apply and exits non-zero on a mismatch (MDT-016)

### Added
- host-setup: operator-pinned `DEV_IO_RBPS_MAX`, `DEV_IO_WBPS_MAX`, `DEV_IO_RIOPS_MAX`, `DEV_IO_WIOPS_MAX` runtime keys; baseline schema 3 with a plausibility refusal (old results are stale); `UNCAPPED SWAP` warning; `mdt-cgroup-io-limits.sh`. The 20 new pin keys and `IO_BASELINE_ROTATIONAL_FLAG` are runtime-optional: absent from an existing `/etc/mdt/host-setup.env` they mean "not set", a plain `install.sh` works and prints a NOTICE naming the effective cap source; run `install.sh --wizard` to review them

## [source-998a43552c36] - 2026-10-02
<!-- cmru: generated -->
<!-- cmru: source-end=998a43552c36a51bc4a87932bd40098f227fd93d -->

### Fixed
- fix(mdt): make host resource policies explicit (df874d003)

### Changed
- mdt: set fs.inotify.max_user_watches = 524288 (10a344e2f)

### Documentation
- docs(mdt): clarify shared Codex session storage (82176d26a)

## [source-ec95f86b1edd] - 2026-09-30
<!-- cmru: generated -->
<!-- cmru: source-end=ec95f86b1edd51315be821b5b3f966423b96452d -->

### Added
- feat(mdt): persist codex profiles across disconnects (69ae760b)
- feat(mdt): classify missing bind sources by spelling (5e2c95d9)

### Fixed
- fix(mdt): seal BuildKit socket path before permission change (0af1b2d7)
- fix(mdt): escape systemd stat format specifiers (0d7f8df4)
- fix(mdt): grant docker group access to BuildKit socket (51248fdc)
- fix(mdt): expose parser to user image layer (7d6757f8)
- fix(mdt): make build inputs readable under release umask (6981838f)
- fix(mdt): expose staged version inputs to image user (133dd1d6)

### Changed
- merge: integrate origin main with local main (9f3158f0)
- doc(mdt): plan do not use user home (c4dbc4f8)

## [source-f10a9ada3ccd] - 2026-09-22
<!-- cmru: generated -->
<!-- cmru: source-end=f10a9ada3ccd8234bff1376b879ef2329f973552 -->

### Added
- feat: add estate cli version compatibility (05f373a4)

### Fixed
- fix(gates): correct release and VM lane contexts (a4bba60d)
- fix(mdt): stage CLI parser with AI installer (90a37794)
- fix(mdt): preserve Docker pull diagnostics (a4420c42)

### Changed
- cli: universalize vbpub parser diagnostics (aa0e69fa)
- chore: land run-gate root and dev-gates migration (41c1cafb)

### Documentation
- docs(mdt): explain VM and Assay test boundaries (5885cd03)
- docs: record cmru and isolated gate lane plans (6091cfef)

### Testing
- test(mdt): add governed VM and assay lanes (79a0d5ee)
- test(mdt): make assay source imports explicit (46744b07)

## [source-b0210c0e25a2] - 2026-09-18
<!-- cmru: generated -->
<!-- cmru: source-end=b0210c0e25a2dab723abcd50eb456bc1cc2d9abc -->

### Changed
- Release metadata prepared by CMRU.

## [source-3bdb473105fe] - 2026-09-18
<!-- cmru: generated -->
<!-- cmru: source-end=3bdb473105febf0a995610b7b085b7b4134d1a97 -->

### Fixed
- fix(mdt): keep release cache on managed BuildKit remote (98015f29)
- fix(mdt): avoid forced recompression during large OCI exports (0c338a87)

### Documentation
- docs(mdt): align cache example with non-forced compression policy (2063f1a1)

## [source-32e006235d05] - 2026-09-18
<!-- cmru: generated -->
<!-- cmru: source-end=32e006235d051df3e865a73c827dfc40840e4ed9 -->

### Changed
- Release metadata prepared by CMRU.

## [source-69c5fd50af56] - 2026-09-18
<!-- cmru: generated -->
<!-- cmru: source-end=69c5fd50af5655f99a08af760faab15d3052a81a -->

### Added
- feat(mdt): add headless VM tooling (fcce2d80)
- feat(mdt): harden host setup wizard and io baseline (5ed374f7)
- feat(mdt): persist Pi and ClaudeLink state (80d393f5)
- feat(mdt): add BuildKit governance (51245d69)

### Fixed
- fix(mdt): isolate BuildKit caches by compression policy (c2deb87f)
- fix(mdt): reconcile shared venv after aider install (0ce89ad2)
- fix(mdt): close offline Nyxloom wheel dependencies (880b98c9)
- fix(mdt): make wizard auto controls and watcher fail safe (9a2f1275)
- fix(mdt): harden wizard validation and explain watcher policy (f706ce87)
- fix(mdt): clear stale caps and validate wizard candidates (422f526f)
- fix(mdt): disable unmeasured per-container IO caps (d4074266)
- fix(mdt): use tester coverage report syntax (6d83f3e3)
- fix(mdt): initialize assay state and declare gate resources (697f2e85)
- fix(mdt): repair IO watchers and memory wizard UX (7f182139)
- fix(mdt): close host setup wizard review findings (d93492b7)
- fix(mdt): make host setup wizard host-only (c594c185)
- fix(mdt): document dynamic host config source (85142e9f)
- fix(mdt): validate host config before mutation (2c4a670e)
- fix(mdt): align release docs and host-scaled wizard defaults (aec4df70)
- fix(mdt): align wizard and managed-builder guidance (df3f514b)
- fix(mdt): close BuildKit governance correctness gaps (1ebe42d5)
- fix(mdt): publish load-flow OCI layouts after gate (dd370563)

### Changed
- chore(nyxloom): archive historical handoffs and reports (28801a95)
- Merge remote-tracking branch 'origin/main' into mdt-origin-merge-probe-20260916 (05900455)
- WIP: modernize MDT host setup and IO governance (d1bd75db)

### Documentation
- docs(mdt): require VMs for host-kernel tests (950ba935)
- docs(mdt): clarify derived wizard values (d10671b9)
- docs(mdt): align wizard proposal rationale (2bb110f2)
- docs(mdt): migrate container persistence safely (ea0529cf)
- docs(mdt): document source-first release flow (dd6c95e6)

### Testing
- test(mdt): cover finalizer builder wiring (e9ff4f29)
- test(mdt): make assay baseline process-tree safe (50e45ce4)
- test(mdt): clarify wizard hierarchy and harden coverage (7ddf3859)
- test(mdt): bound native mutation candidates (3d637cca)
- test(mdt): clarify wizard and run full tester gate (1b47f3ee)
- test(mdt): cover fail-closed host config staging (a0293524)

## [source-652a118cb83f] - 2026-09-14
<!-- cmru: generated -->
<!-- cmru: source-end=652a118cb83f7440ff2c79488f757d580093279c -->

### Changed
- Release metadata prepared by CMRU.

## [source-9a08f1260f1c] - 2026-09-13
<!-- cmru: generated -->
<!-- cmru: source-end=9a08f1260f1cd1e97cb8dc2a883ba8f554e8ced2 -->

### Added
- feat(mdt-host-setup): round-1 repairs C9 -- devcontainer.json /run/cgprofile mount (RW-31/A2, D-30, M5) (d3aa5e6a)
- feat(mdt-host-setup): export CGROUP_PARENT_DEV_INFRA/_GATES to devcontainers (M3) (1de4c93c)
- feat(mdt-host-setup): render/install dev-infra+dev-gates, placement report, checks (M2) (22049949)
- feat(mdt-host-setup): add dev-infra.slice and dev-gates.slice units (M1) (16f3a476)
- feat(nyxloom): adopt cmru release orchestration, ship the wheel via mdt (928b7fc2)
- feat(host-setup): interactive host-setup.env wizard (install.sh --wizard) (f9c1623f)
- feat(host-setup): add dev-memory_min_guaranteed.slice (not yet applied to any host) (c4caaee9)
- feat(mdt): mount host debugfs read-only in the devcontainer template (659d94ec)
- feat(mdt,host-setup): self-heal cgroup2 flags by default, inotify-driven per-container MemoryMax, docker.json ownership trim, device-class + kernel-build docs (1195026c)
- feat(cmru)!: adopt strict portable project contracts (6abbc2e8)
- feat(cmru)!: enforce strict release framework (8dd0e416)
- feat(mdt-host-setup): add dev-buildkitd.slice tier for a shared BuildKit worker (c0f84816)
- feat(host-governance): rename+merge dev-tier cgroup slices, own daemon.json, close preflight/fallback gaps (7e32949c)
- feat(cmru): release projects one after another, not in a shared batch (bc29f43b)
- feat(cmru): release from isolated source-first worktrees (bde0bd11)
- feat(mdt): repair the docker socket relay's half-close timeout at finalize (da0841ed)
- feat(mdt): option for KSM opt-in, add `lnav` for JSONL (074e9f09)
- feat(ciu,mdt): share one io-baseline, and make its provenance explicit (8e87c12c)
- feat(mdt): KSM opt-in by default; chore(ciu): carve physical-root fix (ce70ef73)
- feat: adopt evidence-driven image delivery and handoff design (bfab1abd)
- feat(mdt): add verified OCI registry tooling (773d10b2)
- feat: harden shared browser testing and diagnostics (c7cd3a62)
- feat(mdt): migrate to cmru built-in oci-image handler with repack (d5797c91)
- feat: add PHP 8.5 support and related tooling (acf4acce)
- feat(mdt): in-container finalize_container_environment.py with consumer hooks; modernize templates (c47d1764)
- feat(mdt): add hadolint/grype/cdebug (pre-staged + verified); docker-repack trial script (a02b0de9)
- feat(mdt): container-inspection + IO/swap diagnostics tools; pre-staged + checksum-verified installs (dd168ccd)
- feat(mdt): devcontainer template + initialize_container_environment.py host-bootstrap (55725732)
- feat(mdt): add AI CLI tools (reasonix, deepcode, openclaw) + GHCR visibility sync (4e688faa)
- feat(mdt): unify ciu into wheels.list + ship docker CLI in the image (eee2e27e)
- feat(mdt): externalize first-party wheels (ship cmru in the image) (829e99fa)
- feat(cmru): delegated version strategy + rename build-push.toml → cmru.build.toml (P2 core) (57177aae)
- feat(cmru)!: unify on one cmru.toml schema + cmru.* naming (P1, S-CLI/S2) (6521da28)

### Fixed
- fix(mdt-host-setup): round-2 repairs RC1 -- B7 byte-size parser, mdt-cgprofile.conf rename, S20(a)/(b) vacuous-assertion fixes (2922928c)
- fix(mdt-host-setup): round-1 repairs C10 -- wizard earmark-sum fourth tier (S2) (e6af30df)
- fix(mdt-host-setup): round-1 repairs C6 -- check.sh B3 fail mechanism + M5 (S9, S5 leftover) (6d9da520)
- fix(mdt-host-setup): round-1 repairs C5 -- install.sh B3 WARN + M5 tmpfiles (83521c56)
- fix(mdt-host-setup): round-1 repairs C4 -- D2 gates ManagedOOMSwap, S5/S12 stale phrasing (21ca5e3f)
- fix(mdt-host-setup): round-1 repairs C3 -- cap-watcher covers dev-gates.slice (B1/D1) (b1ec4f2e)
- fix(mdt-host-setup): round-1 repairs C2 -- env.example B5 + D1 cap knob (f0601a17)
- fix(nyxloom): cmru adoption -- pin structlog<27 in mdt toolkit, note GHCR image drift in NL-15 (834d1803)
- fix(host-setup): wizard round-2 review fixes F1/F2/F3 (088e22ae)
- fix(host-setup): wizard round 2 -- resolve_default() blank-value bug, memory-min invariant check, UX pass (7a02c8a9)
- fix(host-setup): wizard review fixes — small-value size formatting, root permission guard (ecc6b943)
- fix(host-setup): render DEV_MEMORY_MIN_GUARANTEED_CEILING into the slice units (27a0fcc1)
- fix(mdt-host-setup): rootless buildkitd needs --oci-worker-no-process-sandbox (ce40537f)
- fix(mdt-host-setup): directory-mount the Docker API socket, not the file (12fb4629)
- fix(mdt-host-setup): grant the rootless buildkitd its socket dir write access (9f5da2f2)
- fix(mdt): push each OCI-layout tag by its own ocidir ref, not a bare dir (f5ccbf16)
- fix(mdt): raise governed builder memory ceiling to stop content-store stalls (a78c6754)
- fix(mdt): serialize bake group targets to avoid content-store lock races (de8578d4)
- fix(cmru): resolve_versions_from_git crash under per-project sequential release (083158cb)
- fix(cmru): eliminate silent version fallback in containerized wheel builds (308ab737)
- fix(mdt): keep release discovery live (025985c6)
- fix(mdt): configure cache through bake targets (35126ca6)
- fix(mdt): extract private build manifest before publication (c404e857)
- fix(mdt): preserve successful release bake status (f24007cf)
- fix(mdt): normalize regctl manifest version (7149e44a)
- fix(mdt): fail closed on malformed repack output (0a57f5dd)
- fix(mdt): govern repack by cgroup pressure (6888c039)
- fix(mdt): extract manifests from repacked OCI layouts (c3165bd3)
- fix(mdt): preserve explicit retry coordinates (96e9ec40)
- fix(mdt): govern OCI-native repack releases (cebdeaa0)
- fix(mdt): install OpenCode platform package directly (69f3c84c)
- fix(mdt): clean staged tool metadata as root (1145097d)
- fix(mdt): polish AI CLI packaging review (c538461a)
- fix(skopeo): install from Debian testing with fallback to trixie (edb27443)
- fix(mdt): correct trial-docker-repack.sh for docker-repack v0.5.0 CLI (deb15724)
- fix(build): set uid/gid on the vscode pip cache mount so caching works as non-root (c99bdf33)
- fix(build): use valid default devcontainers base image (e42e5411)
- fix(mdt): purge stale wheels before staging new version (bd13d456)
- fix(mdt): export staged tool-versions.env so install_ai_cli_tools.py sees resolved tool versions (2d3bb899)
- fix(mdt): allow-list ai-cli-tools.list + install_ai_cli_tools.py in .dockerignore (75f3568c)
- fix(mdt): generate package manifests dynamically per built target only (c70ec667)

### Changed
- modern-debian-tools: finish cgroup governance redesign (18716556)
- revert(mdt-host-setup): withdraw dev-infra.slice (RW-30) -- the daemon ships its own cgprofile.slice (b9e628f5)
- merge(nyxloom): adopt cmru release orchestration, ship the wheel via mdt (41761951)
- merge(assay): B068 + quick-wins -- linked-worktree gap named, 3 RecursionError sites closed, tests/ pyflakes-clean, honest skips outside a repo, crash diagnostics kept (B068/B072/B062/B063/B071/B074) (309bedca)
- run-gate: estate-wide adoption as SSOT test definition (CIU-40 adoption half) (4c6eb2b6)
- cmru: exclude offline nyxloom from estate builds (d5fe1a19)
- mdt: safe docker DOCKER_SCOPE_BACKSTOP_MEMORY_MAX (97ceaeb6)
- mdt: fix docker socket fix `/run/docker-api` (1eddd1df)
- cmru: quiet flag for output, log reference stage_tool_artifacts.py: use combined `checksums.sha256` first (a812690b)
- perf(mdt): reuse verified release build caches (7c9c61c7)
- build(cmru): register nyxloom as a wheel project; ship wheel into mdt devcontainer (21de72bc)
- build(cmru,mdt): containerize wheel-build, retire ad hoc repo venv, add host-escape (7a7d9b8c)
- wings-cgroups: fix remaining review findings; allow disk paging on every tier (bee7b40f)
- refactor(mdt,gstammtisch): own dev-tier cgroups in mdt host-setup (738e3779)
- refactor: rename groop -> topos (deep, vbpub) (2860d3f5)
- fix mdt env (7e8397d5)
- perf(mdt): keep volatile labels out of build cache (dd44dc1e)
- template devcontainer.json update for opencode (f5ccd009)
- MDT-P01: Codex companion host and OpenCode integration (0a4c999b)
- mdt: update devcontainer template (7048be38)
- mdt: update devcontainer template (1cd68b81)
- Dockerfile: fix skopeo apt source format for Debian trixie (7d321add)
- │ modern-debian-tools-python-debug: overhaul manifest generation — single source of truth, Node/PHP sections, source annotations │ │ Architecture change: │ - Manifest is now generated ONCE inside the Dockerfile from live probes │   (pip freeze, dpkg-query, php -m, tool versions) via manifest_sections.py │ - Post-build extraction (build-push.py extract_manifests) copies the in-image │   manifest into package-manifests-versioned/ so committed and in-image always match │ - Pre-build resolver (resolve-devcontainers-release.py) writes placeholder stubs; │   real manifests come from the image │ - All rendering consolidated into manifest_sections.py — the single shared module │   called both at build time (in Dockerfile) and post-build (extraction) │ │ New manifest content: │ - Dedicated ## Node Runtime section (source: nodesource apt repo) │   with node + npm versions │ - Enriched ## Python & PHP Runtime section with php -m extension listing, │   composer version, and sury.org source URL (conditional on INSTALL_PHP) │ - Installation-source annotations on every section heading, e.g. │   "## AI CLI Tools (source: npm / PyPI / GitHub Releases)" │ - node/npm removed from Custom Tooling table into their own section │ │ Dockerfile: │ - NODE_MAJOR default 24 → 26 │ - PHP_VERSION and NODE_MAJOR now have no defaults in Dockerfile — │   they are architectural decisions set in docker-bake.hcl only │ - Added PHP runtime probes (php -v, php -m, composer --version) │ - Added TARGET ARG for bake target metadata │ - Fixed php_system_packages cross-RUN-layer bug by inlining PHP debs │ │ docker-bake.hcl: │ - Added NODE_MAJOR variable (default 26), passed through base target args │ │ cmru.build.toml: │ - Added NODE_MAJOR to bake_set_vars for both build-images and push-images │ │ package-manifests-versioned: │ - Stale pre-build manifests replaced with placeholder stubs │   (regenerated from image on next build) (c2630a94)
- mdt: cleanup, refactor manifest generator/layout, add copilot CLI (7f8679d2)
- mdt: parallel repack workers + compression/concurrency knobs (dda71702)
- mdt: php8.5 is a tag variant, not a package family (1d965afd)
- `.ghcr-auth.json` - is a runtime fallback for skopeo-based release steps that cannot reuse ~/.docker/config.json. - If we wanted to centralize anything, the right place would be cmru/release tooling generating or passing REGISTRY_AUTH_FILE, not storing the     auth blob itself. (19955664)
- Drop unavailable php8.5 opcache package (2feab4f9)
- Copy staged tool artifacts before Neovim install (17d13b90)
- Use staged tool versions for Neovim install (9b5de1df)
- Export Neovim release pins to build env (c5063d24)
- Pass Neovim build args through release bake (8faa7aeb)
- Add Neovim bake vars to release env (6bca38ed)
- Declare Neovim bake variables (4c5850dc)
- Fix devcontainer cgroup caps and release retries (e5c11978)
- chore(modern-debian-tools-python-debug): repo-backed customization and manifest cleanup (4d0c378c)
- modern-debian-tools-python-debug: drop /root/.cache from cleanup rm list (7161c7c6)
- modern-debian-tools-python-debug: fix cdebug --version invocation (b1f1a4be)
- modern-debian-tools-python-debug: remove deepcode from image build plans (6b55d0c3)
- Fix modern-debian-tools-python-debug release staging (10d741d5)
- perf(build): add BuildKit cache mounts for pip/apt/npm (8da7ad90)
- chore(release): ciu SPEC v4.0.0/Active, minisign in mdt toolchain, signing fast-follow spec (c7e157ec)
- Remove outdated package manifests for modern-debian-tools-python-debug (trixie-py3.14-20260616-4 and -5). Add new toolkit requirements for the development environment. Update manifest_sections.py to include grpcurl in the custom tool order. Modify resolve-devcontainers-release.py to include w3m in system package names. Enhance stage_tool_artifacts.py to stage grpcurl as a new tool artifact. (e5d99b38)
- rename ciu-forge → cmru; ciu v3 flat CLI dispatcher (c411f5f7)
- ciu-forge P6: migrate all consumers → ciu_forge, delete release_manager shim (cb84e7f2)
- release: unified versioned-release architecture + reproducible checksums (10c834db)
- modern-debian-tools-python-debug: release 20260616-5 (ciu 2.0.1.dev12+g55d43da) (80065a15)
- modern-debian-tools-python-debug: unify devcontainer manifests into single file (55d43da4)
- modern-debian-tools-python-debug-vsc-devcontainer: multi version python (46e29cbe)
- add note (17461c98)
- modern-debian: document browser-free policy + multi-Python workflow (cc7dfffc)
- modern-debian image: track new ciu tag scheme + add packaging tooling (2c3133fc)
- modern-debian-tools-python-debug: move to build-push.py (0b6f8ee1)
- modern-debian-tools-python-debug: include ai cli tools (1ae04efb)
-  modern-debian-tools-python-debug: add  CODEX_VERSION, CLAUDE_CODE_VERSION, ANTIGRAVITY_VERSION, AIDER_VERSION, and INSTALL toggles (8346fd28)
- Shared manifest rendering, Project-owned env / release defaults (719810f3)
- Add stable GHCR docs links (6fe3ec95)
- Add versioned GHCR package manifests (cb9d787b)
- update modern-debian-tools-python-debug creation (afbf7bc5)
- unified modern-debian-tools-python-debug /modern-debian-tools-python-debug-vsc-devcontainer (77dc34e2)

### Documentation
- docs(mdt): handoff for cgroup CPU/swap/zswap redesign review fixes (873d99fa)
- docs(mdt-host-setup): round-2 repairs RC2 -- B8 docker-fail-open correction, S16 worst-case share, S19 ordering sentence (f3ef7b80)
- docs(mdt-host-setup): round-1 repairs C7 -- README B4 sequence rewrite, D1/D2/D3/S1/S4/S10/S11 docs, D5 Changes (20d52736)
- docs(mdt-host-setup): dev-gates docs, operator upgrade sequence (M4) (4ec6dcfa)
- docs(host-setup): plan io.cost integration -- device-wide latency-QoS layer (5c383801)
- docs(host-setup): wizard round 2 -- LOG + REPORT (6c94aa01)
- docs(host-setup): plan wizard round 2 -- UX fixes + a real resolve_default() bug (c23967f1)
- docs(host-setup): correct the unit file's own stale "CIU-94 not yet implemented" comment (817cd8d2)
- docs(host-setup): re-land CGROUP-NOTES.md's stale-header fix (lost in a concurrent merge) (ff3d5303)
- docs(host-setup): correct CGROUP-NOTES.md's stale "not built" framing (51427d60)
- docs(host-setup): mdt-host-setup-wizard LOG/REPORT (6e95ab77)
- docs(host-setup): plan an interactive host-setup.env wizard (7bd8ba67)
- docs(host-setup): document vm.swappiness settings + the tool/metric to validate one (099e33c1)
- docs(host-setup): design the dev-memory_min_guaranteed tier (not built) (f248d981)
- docs(run-gate): RG-13 adoption hygiene + estate budget↔timeout sweep (df5c9c10)
- docs: zswap writeback verification + toggle procedure; record pool drift (9e120d83)
- docs(mdt): rewrite README for the matured layout (d888f128)
- docs(mdt): refine build load attribution (d535ce3e)
- docs(mdt): map release load and cgroup boundaries (7a692d35)
- docs(mdt): explain and harden governed release builds (3fa08133)
- docs(mdt): carve AI CLI packaging handoff (4bb777e1)
- docs(readme): add notes on docker buildx/bake and docker-repack usage (f5d9eebe)
- docs(mdt): correct the ciu-dependency TODO — ship+encourage ciu, never enforce it (e765c449)
- docs(ciu+mdt): config-architecture note (env stays for secrets; HOST_MDT_TMP); mdt no-ciu-dependency TODO (0a217364)
- docs(mdt+ciu): canonical devcontainer-lifecycle doc; awesome-docker post-launch TODO for ciu (a7106d95)
- docs(bake): keep release group print stable (7beeff0b)
- docs(bake): self-documenting groups + per-variable comments (8b81ec8f)
- docs(mdt): pristine Container Doctrine (lean devcontainer; deps in their own containers) (080195ba)

### Testing
- test(mdt-host-setup): round-1 repairs C1 -- test-render.sh B2/B6/S7/S8/S14 (244728c0)
- test(mdt-host-setup): add renderer test, wire into the registered gate (62927f1f)
