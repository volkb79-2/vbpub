# run-gate SPEC — normative implementation contract

**Status:** NORMATIVE for the P01 build. Rev 2: adds exec-mode + extra-mounts. Rev 3: backlog-sweep
amendments (RG-15 `R-21` effective-tree execution; RG-11 reserved exit codes in `R-04`; RG-3
`R-23` dual-mount guard). Rev 4: continues the backlog sweep — RG-16 central lanes (`R-22`),
RG-17/RG-19 declared inputs (`R-24`), RG-1 override-reachability guard (`R-25`), RG-12
failing-container evidence (`R-26`), RG-10 declared `artifacts` + unconditional evidence-path
disclosure (`R-08`, `R-18`), RG-2 pointer↔lane linkage verb (`R-27`), RG-8 `--dry-run`
plan rehearsal (`R-28`), RG-20 resource-aware admission (`R-29`, lane `resources`
key in `R-08`), RG-9 doctor preflight verb (`R-30`), RG-14 wheel as second
artifact (`R-31`), RG-13 adoption hygiene + estate pairing sweep (`R-32`).
Rev 5: adversarial-review hardening (two fresh reviewers; every confirmed
defect its own commit) — one size grammar for all declaration sites,
sorted-order lock acquisition + admission-before-wait + O_NOFOLLOW/0600
locks, pointer collector certifies the console-script form while exempting
discovery/prose, exec-lane slice/argv naming-only disclosure, central-lanes
docs truth, evidence captured only on failure at 0600, doctor survives
broken hosts and exec envs need no slice, normalized verdict dedup,
whole-token pin-version match, reserved lane names + symmetric sidecar
checks.
Rev 6: RG-22 — `R-19a`'s safe.directory write is idempotent under
pre-existing entries (`--replace-all`).
Rev 7: release-adoption program — `R-31` amended (wheel version now DERIVED
from the git tag by setuptools-scm, not `__revision__`; the two-tier split is
now stated explicitly), new `R-33` (estate release orchestration + a
diff-coverage floor pending a total-100% campaign).
Rev 8: RG-27 lane invocation history — new `R-36` (the two-slot store, its
per-instance scoping, the history-eligibility conjunction and the `history`
query verb), with `R-01` (verb), `R-06` (`[history]` top-level table) and
`R-08` (reserved lane name) amended to match.
Rev 9: RG-30 — `doctor` and `--check-env` honor `--worktree` (`R-30`/`R-34`
amended): both passed `None` to `resolve_repo_and_worktree` instead of the
caller's override, so `doctor --worktree B` silently reported the INVOKING
tree's answers under B's name — the same read-scope hazard `R-36i` (RG-27
B1) closed for `history`, closed here for the last remaining instance.
Rev 10: RG-55 wave (per-lane resource profiling against the cgroup-profiler
daemon contract) — new `R-43` (profiling: token, scopes, daemon/basic
paths, degradation, inflight fields, disclosure, config incl.
`RUN_GATE_PROFILE`) and `R-44` (the `run-gate.footprint.json` manifest,
`footprint` verb, `doctor` staleness/drift, the run path's `meta.expected`
and footprint disclosure line); `R-29` amended (RG-48 — lane/environment
`resources.cpus` → real `docker run --cpus`, a `doctor` warning for
undeclared worker-count-vs-cap, and the private-cgroup-namespace WHY on
the pre-existing "no derivable memory ceiling" WARNING); `R-36` amended
(`R-36j` — history schema 2: `resources`/`profile_error`/`profile_ref`
per entry, five new `series_stats` series); `R-08` amended (`profile` lane
key, `resources.cpus`, `footprint` joins the reserved lane names — a
LOAD-TIME BREAKING change; the duplicated key-list paragraph from an
earlier rev removed); `R-07` amended (`mode` and `container_name` — BOTH
had already shipped in code, undocumented here, since RG-39/RG-43;
`resources.cpus` is NOT one of those two — it is new in this SAME rev 10,
RG-48, not a backfill for an older undocumented feature); `R-40c`/`R-08`
amended (the "assay lanes ONLY"
`stall_timeout` text was stale since RG-41 (rev 36) made it legal on
`command` lanes too — a NEW `R-40f`, backfilled, gives RG-41's own
log-stream liveness mechanism the rule id it shipped without).
Rev 11: RG-55 P5 (interface contract v1.1 transport and streaming watch,
daemon policy authoring, verified gates-slice placement, and bounded
wait-then-proceed admission) — `R-43j`..`R-43l` and `R-45`; the in-process
progress fallback is calibrated from the producer's plan and pauses its idle
clock during high host memory PSI (`R-40h`).
Internal vbpub assay lanes may omit `assay_command` and `pins`; the
launcher installs Assay from the selected worktree and records the runtime
judge identity, while explicit command-plus-pin mode remains for external
consumers. The tester-unified image supplies the declared build backend and a
writable runtime venv for that source install.
Rev 12 (run-gate rev 49): RG-66 selective assay requests; RG-68 completed FAIL
footprints; RG-69 merged lane manifest updates; RG-71 declared command args;
RG-72 failure digests and retained artifacts; RG-74 trunk bases and native
sequences; RG-76 v8-shaped assay inventory imports; RG-77 documents the
existing durable state-dir contract; RG-78's closed result table and explicit
modes; RG-80's off-by-default Docker-name count admission, owner tuple,
deadlines, and janitor.
Rev 13 (run-gate rev 50): RG-49 state-root preflight and declarable durable
mount; an unavailable root is NOT_RUN/`state-mount` before Assay.
Rev 14 (run-gate rev 51): RG-64 `status` reads internal exec locks, selected
tree inflight records, and RG-80 admission state; `doctor` checks enabled
admission image and published count policy.
Rev 15 (run-gate rev 52): RG-81 verifies source imports without executing a
project-local shadow package, compares full SHA-1/SHA-256 IDs at Run-Gate's
source-identity boundary (Assay P22 snapshots still require SHA-1), and
records the Assay identity mode in inflight schema 2 so re-attachment uses the
launch-time verdict contract; external artifact mode retains `judge_provenance`.
Recovery preflight checks the requested lane, sequence nodes, and all sequence
members before imported Assay inventory or admission; foreign-runner records
and records left under a lane now configured as a sequence refuse there too.
Rev 16 (run-gate rev 53): RG-81 recovery also refuses container records when a
leaf's current mode changed to host or exec, applies lane mounts and user to
ephemeral Assay inventory probes, and returns a closed refusal for malformed
sequence-record identity values.
Rev 17 (run-gate rev 54): RG-49 hashes an external project's resolved path for
its durable Assay state key; project paths inside the checkout keep their
existing relative layout.
Rev 18 (run-gate rev 55): RG-84 refuses to run as container PID 1 and compares
the run-gate cgroup's `pids.events:max` and `memory.events:oom_kill` around
each real lane; any resource event or unreadable comparison returns
infrastructure ERROR with the raw lane status retained.
Rev 19 (run-gate rev 57): RG-89 adds the opt-in
`resource_observer = "cgprofile"` lane contract for native Assay R2 in a
private cgroup namespace; only cgprofile's observer-only socket is mounted
read-only and its observed GID is granted to the tester container.
Rev 20 (run-gate rev 58): RG-89 also permits that explicit read-only observer
mount on `tester-unified` command lanes, so nested qualification drivers can
receive the endpoint without hand-rolling mounts. The lane declaration is
the opt-in; Run-Gate does not infer command semantics from argv.
Rev 21 (run-gate rev 66): RG-89 permits the observer on any Assay or command
lane whose resolved environment is ephemeral. Before launching such a lane,
Run-Gate requires cgprofile's version response to advertise observer contract
2 at the path from `CGPROFILE_OBSERVER_SOCKET` with `listening = true`.
Rev 22 (Run-Gate 24.0.0): wheel-only distribution. The installed `run-gate`
console command and its wheel SemVer are the only supported CLI identity;
copied scripts and consumer symlinks are retired. Project discovery is from
the current working directory, and persisted `revision` values remain only
record-format provenance, never an upgrade floor.
Rev 24 (Run-Gate 25.6.x, this wave): documentation reconciliation with no
behaviour change except two refusals — RG-150 refuses an ephemeral lane before
it starts when the lane user, the checkout owner and the CoW-root owner are not
one uid (R-56), so a three-error ownership mismatch now arrives as ONE line —
and RG-119 closed the docs-vs-code drift
(backlog rows and LANE-AUTHORING TODO states reconciled against CHANGES.md; the
usage text documents `--version`, `migrate-modes` and `--lock-wait`; the
environment contract names `RUN_GATE_HOST_IMAGE` and the removed
`RUN_GATE_PROFILE_TRANSPORT`; `exit_map` and `--list --json`'s `members` are in
CONSUMERS; the CONSUMERS history example is regenerated from a real history
schema-2 run with host-agnostic paths; the R-36 record field list gains
`closeout`; R-36e names the interruption exception) and a written-null ciu
`schema_version` is now refused by name instead of being read as a legacy
record. The em-dash anchor slug forms GitHub actually renders remain
UNVERIFIED offline; the anchors agree with the repository's own slug oracle
(`tests/test_run_gate.py`), and RG-119's entry records the open question.
Rev 23 (WP-E3): Run-Gate resolves cgprofile endpoints from
`CGPROFILE_CONTROL_SOCKET` and `CGPROFILE_OBSERVER_SOCKET` in its process
environment only. `[profile] socket_path` is refused by name; there is no
file-read, built-in-path, or legacy fallback. Observer directory binds use
identity paths, and Assay receives `ASSAY_RESOURCE_OBSERVER_SOCKET` at the
same endpoint.
Rev 25 (Run-Gate 25.9.x, RG-320 — P1 of
`docs/design/no-time-budgets/DESIGN.md`): EVERY watchable lane kind is armed
with a stall bound (new `R-40i`), including the exec and bare-host command
runners that had no signal at all (`R-40f` extended to the output stream); no
cap is removed and `budget = "unbounded"` is still refused (that is P2). The
bound, its SOURCE (`declared`/`auto`/`auto-derived`) and the signal it judges
are disclosed on the line and recorded as `stall_bound`; command lanes use
`auto` for the 300 s default and assay lanes use `auto-derived` for the RG-7
rule. A sequence lane declares none of its
own and its members carry the watches. RG-58's bare-host "inert" WARN and
`doctor` 2d are retired because the fact they asserted became false.
Distilled from `README.md` (design
authority), `CONSUMERS.md` (adoption contract), `HANDOFF-P01` (build contract)
and the controller's session amendments (§8). Requirement IDs (`R-xx`) are the
adherence targets: the implementation conforms to THESE sentences; the
adversarial review cites them. Where this spec and the prose documents
disagree, §8 amendments win, then README, then CONSUMERS.

## 1. Terms

- **project config** — `run-gate.toml` in the current working directory of the
  installed `run-gate` command. The command's location in the Python
  environment carries no project identity. Defines lanes; may also define
  environments.
- **central config** — the nearest `run-gate.root.toml` in a STRICT ancestor
  directory of the project dir. Optional. Defines shared environment facts
  and (since Rev 3, RG-16) shared lanes inherited by every consumer. An
  ancestor `run-gate.toml` is always a project-local file and is ignored by
  this lookup.
- **environment** — a named container/host execution fact set: `image`
  (required for container modes), `image_env` (optional valid environment
  variable name selecting an invocation-specific image in `ephemeral` mode),
  `cgroup_slice` or `cgroup_slice_env` (at most one, optional), `user`
  (optional, `ephemeral` mode only: `"invoker"` = the invoking process's
  `uid:gid`, or a numeric `uid[:gid]`; passed as `--user` to every container
  the environment starts, RG-106), `mode`
  (required, exactly one of
  `"ephemeral"`, `"exec"`, or `"host"`), `forward_env` (optional list of
  environment-variable names). The names `host` and `bare-host` are ordinary
  names; neither has built-in behavior, and neither exists unless a config
  declares it (RG-101). RG-43 reversed the old meaning of those names, and by
  convention `host` names the default container environment
  (`[environments.host] mode = "ephemeral"` with an `image`;
  `$RUN_GATE_HOST_IMAGE` overrides that image for the declared `host`) while
  `bare-host` names the "no container" environment, declared as
  `[environments.bare-host] mode = "host"`: the literal pre-rev-24 `host`
  behavior, for the rare lane that must observe the real host rather than a
  container's view of it (mountinfo-sensitive tests are the known case — see
  run-gate-project's own `run-gate.toml`). A lane naming either one without
  declaring it is refused at resolution with the exact declaration to add and
  the `run-gate migrate-modes <config>` command that materializes it (in the
  central config when the lane is inherited from there).
- **judged worktree** — the git toplevel containing the project dir, unless
  `--worktree` overrides (the daemon case).
- **repo root** — the checkout owning the shared `.git` (for a linked
  worktree: the common dir's parent). Mounts operate at THIS level.

## 2. CLI contract

- `R-00` `--version` prints the installed wheel's version as
  `run-gate <version>` to stdout and exits 0 without reading project
  configuration. A SemVer release is the public compatibility identity; a
  setuptools-scm development version may also include its normal prerelease,
  `.dev`, or local segment. Missing or malformed distribution metadata is an
  error: the CLI never falls back to a source revision or copied-file marker.
  The output is exactly one identity line with no stderr. Every help, usage,
  and configuration diagnostic starts with `RUN-GATE <version> — per-project
  gate entrypoint` as line 1; lane runs end with a verdict summary; `--json`
  emits one result object on stdout.
- `R-01` `<lane>` runs one lane; `--list` emits `name<TAB>kind<TAB>environment`
  per lane, sorted by name — THREE columns, stable, machine-readable, never
  extended (consumers parse it). `--help`/no-args prints the installed version + the
  human lane table — each lane's `clean_tree`, hard `budget`, `memory`,
  and declared `description` — plus a FLAGS section (`--worktree`,
  `--ksm`, `--no-ksm`;
  `--allow-dirty` with the caveat that assay lanes still enforce assay's own
  clean-tree rule) and an ENVIRONMENT CONTRACT section naming every
  environment variable the tool reads and when it fails
  (`CGROUP_PARENT_DEV_GATES`, `RUN_GATE_EXTRA_MOUNTS`,
  `RUN_GATE_MOUNT_ALIAS`, `RUN_GATE_KSM`) plus `--check-env` (R-24 drift sweep) (RG-7);
  unknown lane exits non-zero naming the
  known lanes and the config path. `--check-env` also runs the assay-lane
  toolchain fitness check (`R-34`): its env-drift half stays advisory (exit
  0), a toolchain FAIL exits 2. `history [LANE] [--json]` (RG-27) is the
  lane-timing query verb (`R-36`); the usage text also documents the store
  location, the `[history] keep` bound and the history-eligibility rule.
  Command-lane arguments after `--` are appended only for a lane that declares
  `accepts_args = true` (RG-71). Assay-only `--reuse-from`, repeatable
  `--rejudge`, and `--rejudge-outcome` are selective request controls (RG-66).
  `footprint --include-failed` admits completed profiled FAIL measurements;
  repeatable `footprint --write --lane NAME` merges selected entries (RG-68/69).
  The usage text documents every verb the CLI accepts, including `--version`
  (the installed SemVer, read from distribution metadata — never a source
  revision), `migrate-modes CONFIG`, `validate-pointers`, and `--lock-wait D`
  (the `budget` grammar, default `10m`: how long a lane WAITS for its RG-20/R-41
  coordination locks before refusing; it bounds a WAIT, never a hold). The
  ENVIRONMENT CONTRACT section names `RUN_GATE_HOST_IMAGE` (the override of
  the DECLARED `host` environment's image; the name alone selects no
  behaviour) and the removed `RUN_GATE_PROFILE_TRANSPORT`, which — like the
  `transport`/`daemon`/`socket_path` keys — is refused by name rather than
  silently ignored (RG-156, RG-119).
  `admission set|show`, `--admission-wait`, and `--override-admission` are
  the RG-80 daemon-wide count-cap interface. `status [--worktree PATH]
  [--json]` reports selected-tree inflight records plus host-wide internal
  exec locks and Docker admission tickets/tombstones (RG-64/RG-80); it is a
  reserved lane name. `doctor --prune [--older-than DUR] [--dry-run]` is the
  scratch-reclamation mode (`R-58`); no other flags and no container start.
- `R-59` **Offline lane-rule check (`lanes --check`, RG-296).**
  `run-gate lanes --check [--project DIR | --all] [--strict] [--json]` checks
  the effective set from `load_config_snapshot()`, unresolved inventory
  placeholders, and `merge_lanes()`: the current project by default,
  `--project DIR` explicitly, or every tracked file named exactly `run-gate.toml`
  below the Git toplevel via `git ls-files -z` with `--all`. Existing project
  configs load their normal refusals; under `--all`, a load refusal is a `load`
  finding and checking continues. The verb performs no Assay, Docker, or network
  work, and `lanes` is a reserved lane name. A structural Assay error (`lanes`
  not a table, or lane `judge`/`judge.canary` not a table) is a `load` FAIL
  finding, not a traceback. An `assay.toml` read/parse refusal is attributed to
  lane `assay.toml` when reported as an `--all` finding.
  `lanes` without `--check`, and any option outside the surface above, is a
  closed usage refusal; lane listing remains `--list`.
  For each effective `kind = "assay"` lane whose Run-Gate and named
  `<project>/assay.toml` lanes both declare a comparable budget, `outer < inner`
  is a `budget` FAIL and `inner <= outer < inner + 5m` is a `budget-margin`
  WARN. Inner `budget = "unbounded"` means no inner deadline and skips both
  comparisons. Any other inner spelling outside Run-Gate's duration grammar
  yields exactly one WARN finding, rule `budget-unreadable`, and skips the
  canary comparison. A declared `judge.canary.budget_per_attempt` must be
  `<=` that Assay lane's comparable budget. The named Assay lane must exist;
  every such lane in a project with no `assay.toml` reports that missing file.
  The same five-minute margin governs the RUN-TIME disclosure: `R-05`'s
  `assay.toml lane budget ...` line stays unconditional, and a `WARNING` is
  printed only when the wrapper budget is below the Assay lane budget plus
  `LANES_CHECK_BUDGET_MARGIN_SECONDS` — the margin wording for the
  `inner <= outer < inner + 5m` case, and a stronger BELOW wording (the
  container is killed before Assay closes its verdict) for `outer < inner`.
  From inner + 5m up the run prints no warning, so a lane that satisfies this
  rule is silent at run time and clean under `lanes --check` alike (RG-308a).
  A native-R2 Assay lane (one that declares
  `judge.mutation`) must admit `--shard 0/2` as instance `<lane>.shard0of2` and
  `--merge-shards 2` through `attach_r2_flex()`, while
  `refuse_serialized_shard()` must not refuse it; a refusal is a `shard` finding
  with its text. Candidate counts, RAM floors, pids, observers and project-specific
  lane names are not rules.
  Text prints one `FAIL|WARN <project>:<lane> <rule> <detail>` line per
  finding, then `checked P projects, L lanes, F failures, W warnings`.
  On a completed check, `--json` prints only
  `{"projects":[{"project","lanes_checked","findings":[...]}]}`, with each
  finding carrying `lane`, `rule`, `detail`, and `level` (`fail` or `warn`).
  WARN findings exit 0 unless `--strict` promotes them to FAIL; any FAIL uses
  the normal closed FAIL exit 1.
- `R-02` `--worktree PATH` overrides the judged worktree (daemon substitutes
  its attempt path textually before invoking) AND the source of every config
  read. First discover the invoking project as usual, then preserve its path
  relative to the invoking Git toplevel: the selected project dir is
  `<worktree>/<project-relative-to-toplevel>`. Load that project's
  `run-gate.toml` and the nearest ancestor `run-gate.root.toml` inside the
  selected tree before resolving lanes, including for `--help`, `--list`,
  `doctor`, `history`, `footprint`, `status`, and `--check-env`. A missing selected
  `run-gate.toml` is a configuration refusal naming the path; never fall back
  to the invoking checkout's project or central config. This preserves
  monorepo project layout while making CWD irrelevant to the judged policy.
- `R-03` `--allow-dirty` bypasses the clean-tree pre-check (assay lanes still
  fail closed inside assay itself — this flag never weakens assay).
- `R-04` Every config/env error is ONE line on stderr naming the offending
  key AND file; a traceback reaching the user for any config/usage error is a
  defect. The lane's raw status is data in a closed `LaneResult`, never the
  process status directly. The one exit table is **PASS 0**, **FAIL 1**,
  **ERROR 2**, **NOT_RUN 3**, and **BUDGET_EXCEEDED 4**. Configuration and
  execution-infrastructure failures are both ERROR; preconditions refused
  before the judge runs are NOT_RUN; only a declared hard lane budget yields
  BUDGET_EXCEEDED. No other process status leaves run-gate.
  `{worktree}` in a lane argv is substituted textually with the judged
  worktree path (all occurrences, every element). Because consumer pointers
  embed that path into `bash -c` STRINGS unquoted (RG-5), the resolved
  worktree must be gate-safe — `^[A-Za-z0-9_./][A-Za-z0-9_./-]*$`, i.e. no
  whitespace or shell metacharacters anywhere in the path; any lane kind run
  from a tree at an unsafe path refuses before execution, naming
  the offending characters.
- `R-04a` Every normal CLI dispatch path returns `LaneResult`; `finish()` is
  the only function that persists the result, prints the final one-line
  summary or `--json` object, and translates the verdict to the closed
  process exit table. Config/usage errors are ERROR. Preconditions that did
  not start the judge use NOT_RUN with one of the closed reasons:
  `realness-mismatch`, `service-down`, `environment-down`,
  `environment-mismatch`, `env-missing`, `external-missing`, `external-down`,
  `dirty-tree`, `no-headroom`, `lock-busy`, `no-base`, `judge-floor`,
  `judge-digest`, `provenance-mismatch`, or `state-mount`. `no-headroom` is reserved for the
  RG-80 count cap: it is returned when an enabled wait expires or unreadable
  policy is `refuse`.
- `R-04b` A command lane's raw code maps to PASS only at zero and FAIL at
  every non-zero value, retaining the raw `exit_code`. A lane may declare
  `[lanes.<name>.exit_map]` to map individual integer statuses to PASS, FAIL,
  or ERROR. A pytest status 5 is FAIL with reason `pytest-collected-no-tests`.
  An assay lane uses the verdict artifact's closed outcome vocabulary;
  `NO_MEASUREMENT` and `INCONCLUSIVE` map to FAIL except
  `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE`, which maps to infrastructure
  ERROR when it is the only non-passing claim/evidence result. Preserve
  `BUDGET_EXCEEDED` if another result has that status, and FAIL if another has
  `FAIL`, `INCONCLUSIVE`, or `NO_MEASUREMENT`; malformed claim/evidence records
  map to ERROR. The raw outcome is retained as `assay_outcome`. Missing/invalid
  judge provenance is ERROR. The top-level `exit_code` in the verified Assay
  verdict must be an integer (booleans are invalid), equal the raw lane process
  status, and match the closed Assay outcome table: PASS 0, FAIL 1, ERROR 2,
  NO_MEASUREMENT 3, BUDGET_EXCEEDED 4, INCONCLUSIVE 5. A missing, malformed,
  runner-mismatched, or outcome-mismatched code returns infrastructure ERROR
  and retains the raw runner code and Assay outcome; it can never certify PASS.
  `--json` lane results contain `verdict`, raw `exit_code`, `reason`,
  `log_path`, `assay_outcome`, and `admission`. The human lane summary names
  verdict, raw code when present, reason when present, and log path when one
  exists.
- `R-04c` run-gate refuses to start as PID 1, because no init process exists
  to reap orphaned lane processes. The one `--version` operation remains
  available without configuration; other invocations return ERROR with the
  remedy to start Docker containers with `--init` or Compose services with
  `init: true`. Before and after every real lane execution, run-gate reads
  `pids.events` (`max`) and `memory.events` (`oom_kill`) from the cgroup
  containing this run-gate process, resolving its cgroup v2 path from
  `/proc/self/cgroup`. An increment in either counter forces ERROR regardless
  of the lane's raw status, retaining that status as `exit_code`. If the
  post-lane counters cannot be read, the cgroup changes, or either counter
  moves backwards, run-gate returns infrastructure ERROR and retains the raw
  status when it was available. Dry runs do not sample counters.
- `R-04d` **Host-owned job events.** `--event-file ABSOLUTE_PATH` and
  `--job-id ID` are paired, lane-run-only flags; neither has a default or
  environment fallback. The ID matches `^[A-Za-z0-9][A-Za-z0-9._-]*$` and is
  at most `JOB_ID_MAX_LENGTH` (128) characters. The event path has an existing
  parent, is absolute, is not a symlink, and, after resolving symlinks, lies
  outside the judged worktree, repository, and every host path mounted into a
  lane container in this run. An existing destination must be a regular,
  single-link file.
  Run-Gate opens it append-only, without following the final symlink, at mode
  `0600`; the file is never passed to a lane container. These checks refuse
  before a lane or its environment starts. The flags cannot be combined with
  `--dry-run`, which has no judged lane execution to report.
  With the event writer active, an unresolvable host source on a Docker
  mount-bearing token is a named pre-start refusal; this source check is not
  run without the event writer.

  `--retain-lane-container` (RG-s1) is the third member of that pair: it
  takes no value, has no default or environment fallback, and is refused on
  its own — `--retain-lane-container requires --event-file and --job-id`.
  It is a REQUEST only. Whether a container is actually kept is decided
  once, after `docker run -d` returned, from that flag plus a recognised
  container id plus the `run-gate.job` label (`R-39c` "Retained lane
  containers"), so no other flag, config key or event field can imply it.
  With the flag a `lane-started` event also carries the boolean `retain`
  (`R-39c` "Retained lane containers"), and the key is absent without it. A
  native sequence forwards the flag to its members without the
  `--event-file`/`--job-id` pair.

  The consumer supplies a fresh event path for each Run-Gate invocation; the
  file is append-only, and a refusal after it opens can leave it empty. Each
  event is one compact JSON object per line with `api` equal to
  `fleet-host-agent/1`, plus `event`, `job_id`, and `lane`. Run-Gate writes
  until the whole line is complete, then flushes it to disk. `lane-started`
  adds `container_id`, `image_id`, and `adopted`; a `container_id` is present
  only when the source is a full lowercase 64-hex Docker id. An unrecognised
  id is null with reason `container-id-unrecognised`; `image_id` is null
  whenever `container_id` is. A shard run reports its `lane` as
  `<lane>.shard<K>of<N>`, in the events and in the anchored line; a composite
  run forwards its members' `lane-started` events under the member lane names.
  The event path is compared with every Docker mount source in Run-Gate's own
  mount namespace, without resolving the sources: the host runner runs
  Run-Gate in the Docker host's namespace and keeps the event directory out of
  reach of a symlinked mount source (RG-331). A no-container lane or
  environment writes both IDs as null and includes a `reason` string. A
  same-named container whose ID does not match the inflight record is never
  reported as that run's container.

  `lane-verdict` adds `verdict`, `exit_code` (Run-Gate's process exit code),
  and `lane_exit_code` (the raw lane code printed as `exit_code` in the
  anchored lane summary, or null). The single `finish()` path writes it only
  after printing `run-gate: lane '<lane>' verdict ...`; with `--json`, the
  JSON object remains on stdout and the anchored summary is printed to stderr
  before the event. An invocation that never reaches `finish()` has no
  verdict event. A write error after a partial write can leave an
  unparseable final line. Consumers ignore an unparseable last line, and a
  missing verdict is never passed; any other unparseable line means not
  passed. An event write failure after lane start
  prints one `run-gate: WARNING:` line and cannot change the verdict or
  process exit.
  Composite members, nested dispatches, serial retries, and worker runs do not
  inherit these flags or the event file. Their container-start facts are
  forwarded to the parent-owned event sink, which writes those `lane-started`
  events; only the top-level invocation writes a verdict event. Without both
  flags, lane behavior and output remain byte-identical.

  Consumers accept a verdict only when the file contains exactly one
  `lane-verdict` event for this `job_id`; zero or multiple matching verdicts
  are not passed. The event, the last lane-log line beginning with the exact
  anchored prefix, and the process status agree: event `exit_code` equals the
  process status, event verdict
  equals the anchored verdict, event `lane_exit_code` equals the anchored
  summary's `exit_code` (or both are null), and the process status matches
  Run-Gate's closed verdict table. Missing verdict events are never PASS.
  For each non-null container ID, the consumer selects its inspection rule
  from its own request's resolved lane environment mode and expected runner
  name, matched to the event's `lane`; `adopted` alone does not select the
  rule. For `mode = "exec"`, inspect the requested persistent runner name,
  require its full ID to equal the event ID, and verify the checkout mount;
  `run-gate.*` labels are not required. For a Run-Gate-started container lane,
  including an adopted container lane, require both the `run-gate.*` labels
  and the checkout mount. The checkout-mount check applies to both modes.
  A null ID has no container to inspect. See `CONSUMERS.md` for the
  integration contract.
  When SIGTERM or SIGINT is deferred until cleanup after the verdict event,
  the resulting process status falls outside the closed verdict table, so the
  consumer treats the run as not passed. If a partial `docker run` failure
  emits `lane-started` before Run-Gate removes the container, its identity can
  no longer be confirmed by `docker inspect`, and the ERROR verdict is not
  passed.
- `R-05` The tool prints, before executing: the selected project config path
  (`run-gate: config: <path>`), revision, lane name, environment source,
  resolved slice + its source (on exec lanes this is naming-only disclosure
  — `docker exec` can neither place nor cap work), and (container AND exec
  lanes) the fully assembled docker argv; forwarded values are never on it
  (`-e KEY`, the value rides in the docker client's environment, RG-117a);
  an ephemeral lane also prints its effective KSM setting and source, and its
  OOM score adjustment. Mechanics are visible, never buried.
- `R-60` **Gate-lane OOM priority (RG-321).** Every ephemeral gate lane
  container starts with Docker `--oom-score-adj 500`, before the image. The
  named module constant is the sole source of the value; there is no config
  key, CLI flag, or environment override. The live and dry-run Docker argv and
  a `run-gate:` lane fact disclose it. This kernel score biases OOM victim
  selection toward gate containers so the interactive controller is more
  likely to survive host memory exhaustion; `memory.low` does not select the
  victim. It applies only to the detached gate lane start: the `docker run
  --rm` environment probes, `docker exec` lanes, and bare-host lanes are not
  covered.

## 3. Config schema (both files; `schema_version` must equal 1)

- `R-06` Top-level keys: `schema_version` (required), `environments`,
  `lanes`, `history`, `profile`, `footprint`, `project`, `assay`, `resources`,
  `defaults`, and project-local `admission`. Unknown top-level key → error naming key + file. A
  central config's `[lanes.*]` are legal (R-22). `[history]` (RG-27) takes
  one optional key, `keep` (integer ≥ 1, default 10 — a bool is refused,
  not silently read as 1); a project `[history]` shadows the central one
  entirely, per R-09's rule. `[project]` accepts `trunk` (a gate-safe local
  branch name; project config shadows an inherited value). `[assay]` accepts
  shared judge defaults and the inventory import policy (`R-49`). `[admission]`
  is forbidden in a central config and is never inherited (`R-50`).
  `[defaults]` accepts the boolean `ksm` and optional string `temp_root`.
  `temp_root` is a canonical absolute host/runner-visible directory path,
  not a container path: commas, colons, LF, CR, and NUL are refused for
  Docker mount syntax, and empty, `.` or `..` path components are refused.
  Project `[defaults].temp_root` wins over central `[defaults].temp_root`;
  absent both, the built-in `tempfile.gettempdir()` candidate keeps the
  existing behavior (normally `/tmp`, or `TMPDIR` if set). There is no CLI
  or lane override. A declared root must already be a real, writable,
  host-visible directory; a missing, non-directory, symlinked, unwritable,
  or unmapped root refuses at exit 2 before a lane starts, with no `/tmp`
  or in-repo fallback. It must be bind-mounted where Run-Gate itself runs
  inside a container. When this key is declared, live and `--dry-run` output
  name the effective root and its config-file source. Default runs print no
  temp-root line, preserving the existing default output; `doctor` reports
  the selected root and names `built-in default` when the key is absent.
  `doctor --prune` keeps scanning the actual system temp as `system-temp`
  and also scans a distinct configured root as `configured-temp`. Project
  defaults also take precedence over central defaults for `ksm`.
- `R-07` `[environments.<name>]`: `mode` is required and must be exactly
  `"ephemeral"`, `"exec"`, or `"host"` — the name selects no behavior.
  `ephemeral` requires `image` and starts a fresh container per invocation;
  `exec` requires `image` and runs inside a PERSISTENT runner this tool never
  starts or stops; `host` is a bare subprocess and forbids `image`. An
  environment named `host` is a container only when it explicitly declares
  `mode = "ephemeral"`; `bare-host` is also an ordinary name, not a built-in.
  To preserve the old bare-host behavior, declare
  `[environments.bare-host] mode = "host"`; `run-gate migrate-modes PATH`
  can materialize legacy names (referenced by a lane, `[assay]` or
  `[assay.import]`) and insert missing mode declarations in one config while
  preserving comments; it acts on the file it is given, so a lane inherited
  from the central config is migrated in `run-gate.root.toml`, and the
  refusal names that file. `image_env` (optional valid
  environment-variable name for `ephemeral` mode only; when present in the
  process environment, its non-empty value overrides `image` for this
  invocation; an unset variable uses the declared image; the variable is not
  forwarded into the container), `cgroup_slice` (optional non-empty
  string) or `cgroup_slice_env` (optional valid environment-variable name;
  the two are mutually exclusive), `container_name` (optional non-empty string — an
  exec-mode environment's persistent runner, when it is not derivable from
  `ciu.global.toml`; declaring it on an ephemeral environment is legal but
  inert), `forward_env` (optional, unique list of valid environment-variable
  names; values are forwarded to container lanes only when set),
  `state_root` (optional canonical absolute in-container path for durable
  Assay state; unavailable for host mode; see `R-38`), `resources`
  (`cpus` plus the environment defaults in `R-52`; lane-level `cpus` wins),
  and `network` (optional, exactly `"none"` or `"default"`, supported only
  for `mode = "ephemeral"`). The environment network is the lane fallback;
  a lane's own `network` wins. `"none"` disables network access for the
  disposable lane container. `"default"` adds no Docker network option and
  therefore retains Docker's existing default. With neither key present,
  existing argv is unchanged. A project environment table still shadows a
  central environment table as a whole. Run-Gate prints the effective value
  and source in live output and `--dry-run` disclosure.
  Redefining
  a config without `mode` → error naming the environment and file.
- `R-08` `[lanes.<name>]` keys: `kind` (`"command"`|`"assay"`|`"sequence"`), `environment`
  (non-empty string), `argv` (command kind: non-empty string list),
  `assay_lane` (assay kind: required) and optional `assay_command` (a
  non-empty string list when supplied). When omitted, run-gate installs the
  `assay/` package from the selected worktree and invokes its `assay` console
  script; this is the internal vbpub mode and the resulting verdict records
  the runtime assay version. `exit_map` is an optional non-empty table on a
  command lane mapping integer raw status keys to `PASS`, `FAIL`, or `ERROR`.
  Supplying `assay_command` selects the explicit
  external-consumer mode. `pins` is legal only with that explicit command;
  source mode rejects a non-empty pin table. `pins` (assay kind: table of
  `{sha256 = "<path>", version = "<str>"}` —
  **those TWO keys and no others: an unrecognized key under
  `[lanes.<name>.pins.<pin>]` is refused at load exactly as an unrecognized
  lane key is (RG-32, rev 34), and `budget` is refused with its own message
  naming the value's real owner** —
  `sha256` required, path relative to the project and existence-checked at
  load (project lanes and inherited central lanes alike); a declared
  `version` is VERIFIED in-lane via the resolved assay command, which must
  succeed and report it as a WHOLE punctuation-delimited token (declared
  `2.1` does NOT match reported `2.11.0`; one decorative leading `v` is
  tolerated; review fix) — declaring it asserts
  the command honors that convention,
  RG-4), `clean_tree` (bool, default **true**), `budget` (`\d+[smh]`,
  advisory only), `stall_timeout` (`\d+[smh]` — bounds SILENCE in the
  lane's liveness signal, never total elapsed time; legal on BOTH `assay`
  and `command` lanes since RG-41 (rev 36 dropped the earlier assay-only
  restriction — a command lane's liveness signal is its own log stream,
  `R-40f`), and since RG-320 (`R-40i`) a lane
  that declares NOTHING is still bounded (`DEFAULT_STALL_BOUND_SECONDS`
  300 s for command lanes, source `auto`); an assay lane keeps RG-7's derived
  bound with source `auto-derived` and its rule recorded. The source and signal
  are disclosed and recorded as `stall_bound`; a declared bound has source
  `declared` on either watched kind. The signal depends on the lane kind
  (assay → progress file, container command → log stream, exec/bare-host
  command → its own output stream, sequence → none, its members carry
  theirs); `R-40c`), `memory` (`\d+[bkmg]?`, docker `--memory` — superseded by
  `resources.memory`, declaring both is refused), `resources` (`R-29`: a
  table — `memory`, `memory_swap`, `cpu_weight`, `io_weight`, `shared`,
  `cpus` (RG-48, rev 10)), `profile` (RG-55, rev 10: `false` to disable
  profiling for this lane outright, or a table `{enabled, damon}`
  overriding `[profile]`'s own defaults — `R-43h`),
  `resource_observer` (RG-89: only `"cgprofile"`, only on an Assay or command
  lane whose resolved environment has `mode = "ephemeral"`; command wrappers
  that launch Assay preserve the endpoint variable for that process; it mounts a separate
  observer-only Unix socket read-only, grants its observed GID, and fails
  closed if that host socket or its ownership/mode is not safe), `judge`
  (`R-08f`, RG-285: optional, exactly `"assay"`, on a `kind = "command"`
  lane only, with an `ephemeral` resolved environment and no `pins`), `network`
  (optional on command/Assay lanes, exactly `"none"` or `"default"`; a lane
  setting overrides its environment's setting, and any declared setting
  requires the resolved environment to be ephemeral), `description` (optional
  non-empty string, one line, shown by `--help`), `required_env` (optional
  unique list of valid environment-variable names this lane's tests
  REQUIRE — enforced per R-24), `artifacts` (optional NON-EMPTY list of
  non-empty path strings the lane is expected to leave behind — disclosed
  after every run per R-18; `{worktree}` tokens are substituted, relative
  entries resolve against the effective project dir). Lane names `doctor`,
  `validate-pointers`, `history` and `footprint` (RG-55/C5, rev 10) are
  RESERVED (they collide with CLI verbs) and refused at load; a lane named
  like a verb could never be invoked anyway. `history` joined the set in
  rev 30 and `footprint` in rev 10 — each a LOAD-TIME BREAKING change for
  any consumer that had declared a lane by that name (no estate project
  had either; flagged in CHANGES and CONSUMERS for external consumers).
- `R-08b` **Declared invocation arguments (RG-71).** A command lane may set
  `accepts_args = true`. Only then are arguments after the invocation's `--`
  appended to the lane argv, in order and as separate argv elements. They are
  refused for assay lanes, undeclared command lanes, and command composites;
  selective arguments do not mutate the stored lane declaration or its
  history identity.
- `R-08c` **Selective assay requests (RG-66, RG-297).** Lane invocations may
  pass `--reuse-from PATH`, repeatable `--rejudge ID`, and `--rejudge-outcome
  BUCKET` only to one assay lane. `--reuse-from` resolves within the judged
  worktree, the request is recorded in history, and the lane's constructed
  Assay argv carries the selected flags. Assay's declared pin version must
  meet `--state-dir`'s `5.2.0` floor (`R-38`). A command or sequence refuses
  these assay-only request flags. A bucket without ids and a carry-over store
  without its reason are Assay's own refusals since RG-297, not Run-Gate's.
- `R-08d` **Sequences (RG-67b/RG-74).** A sequence declares `lanes = [...]`
  in execution order and may set `stop_on = "FAIL" | "never"` (default
  `FAIL`). It accepts no runner or argv keys; each member owns its environment
  and execution settings. Missing members and cycles are configuration
  errors. The sequence records one ordered composite plus each member's
  independent result.
- `R-08f` **Run-Gate provides the judge (RG-285).** A
  `kind = "command"` lane may set `judge` to exactly `"assay"`; nothing
  else is in the vocabulary, and the key is refused on `kind = "assay"`
  (that kind already owns its judge shape — `assay_command` and `pins`) and
  on sequences (which accept no runner keys). The lane's resolved
  environment must be `ephemeral`, and that answer is taken at LOAD with the
  same resolver every runner uses (`resolve_environment`), so an inherited
  (central) environment, an undeclared name and a legacy `host`/`bare-host`
  name are all refused there rather than only by the runtime preflight. Then
  `judge` plus `pins` is a contradiction (pins verify an external artifact).
  Run-Gate MOUNTS the judged worktree's `assay/` and `libraries/cowtree`
  read-only at their own paths, DUAL-mounted. What makes the overlay effective
  is the DESTINATION, not the argv order: Docker orders bind mounts by
  destination depth and refuses a same-path pair as a duplicate mount point
  (measured), so no OTHER mount — the lane's own set,
  `RUN_GATE_EXTRA_MOUNTS`, the CoW root, the KSM preload, the observer socket —
  may target a path at or under a judge tree, and Run-Gate refuses such a mount
  by name before `docker run`. From the lane's own shell it exports
  `PYTHONPATH` carrying `<worktree>/assay/src`,
  `<worktree>/assay/analysis/src` and `<worktree>/libraries/cowtree/src`
  PREPENDED to whatever the lane declared, `PYTHONDONTWRITEBYTECODE=1`,
  `PYTHONNOUSERSITE=1`, and `RUN_GATE_JUDGE_PYTHON` (the `python3` resolved
  in-lane — an image with none is refused by name, and there is no fallback
  interpreter). A `find_spec` guard runs before the lane's command and requires
  `assay`, `assay_analysis` and `cowtree` to resolve to one of the provided
  entries; any other origin is a refusal naming the module and its real
  origin, because an image's own Assay must never judge silently. The refusal
  names the MODULE and one of the three answers `find_spec` can give — its
  origin file, the namespace-package locations that shadowed the tree, or that
  nothing of that name is on `sys.path` — so a refusal never prints a bare
  `None` where a location belongs. Acceptance stays file-origin only: a
  namespace portion (a directory with no `__init__.py`) imports nothing and is
  not a judge. Both in-lane
  refusals end on a code `R-57` reserves, and Run-Gate maps it to ERROR before
  reading the lane's `exit_map` — so "the judge was not provided" can never be
  reported as a PASS or as a failed lane, whatever the lane declared. There is
  no install step: Assay source is stdlib-only, nothing is fetched, and
  `network = "none"` lanes are unaffected. A judged checkout without the judge
  trees, or an `assay/` without `pyproject.toml`, is NOT_RUN 3 with the closed
  reason `external-missing` BEFORE admission, locks or a container — the
  feature has no silent-skip mode. A SEQUENCE preflights each judge member this
  way at its own start, so a precondition is never discovered after the members
  ahead of it have run. A project living inside the judge trees (at their own
  paths or below them) is refused at load, because the read-only overlay would
  make the judged project read-only. The judge's identity — `commit`, `version`
  (`git describe --tags --long --match assay-v*`, else `null` with
  `version_source` stating why), `dirty` (scoped to the judge trees with
  untracked and ignored files shown, `null` with `dirty_source` stating why
  when undeterminable), `source`, `pythonpath`, `mounts`, `provided_by` — is
  recorded in the run record and its history, and disclosed on stdout before
  the lane starts (`R-57`).
- `R-08e` **KSM opt-in.** Command and Assay leaf lanes may set boolean
  `ksm` only when their resolved environment is `ephemeral`; a sequence
  sets it on its member lanes. Top-level `[defaults].ksm` applies to
  ephemeral lanes. The resolution order is `--ksm`/`--no-ksm`, non-empty
  `RUN_GATE_KSM=1|0`, lane `ksm`, project `[defaults].ksm`, central
  `[defaults].ksm`, then built-in true. Empty `RUN_GATE_KSM` is absent;
  other non-empty values are refused. This mirrors CIU's
  `governance.resolve_ksm_optin` and `cli_registry._KsmAction`. The selected
  image advertises the absolute shim library path in
  `org.vbpub.tester.ksm-optin`; an absent label or Docker's `No such image`
  result emits one notice and continues without KSM, preserving the normal
  pull-on-run path for a missing local image. Other inspect failures and
  invalid paths are errors. The shim writes no stdout or stderr whether the
  kernel accepts or rejects the opt-in and has no verbose-banner setting.
  Run-Gate
  combines KSM and eatmydata, when both apply, in one read-only
  `/etc/ld.so.preload` bind. `--ksm` and `--no-ksm` overrides are passed
  through sequences only to ephemeral members. One-run CLI and environment
  overrides are recorded and excluded from history.
- `R-08a` **Pin tables carry two keys, and `budget` is not one of them
  (RG-32).** `[lanes.<name>.pins.<pin>]` accepts `sha256` and `version`
  ONLY. A `budget` key there is refused at load, by name, with the message
  `pin '<pin>' declares 'budget' — this pin table is not the lane budget;
  the lane budget lives in the consumer's assay.toml
  [lanes.<assay_lane>] (delete this key; the lane-level run-gate 'budget'
  is a hard limit)`. This is an
  `R-04`-class defect, not a nit: the key sat one nesting level below a
  REAL, load-bearing `budget` that looks identical when read, and it did
  nothing. Measured cost — three readers on one dstdns session (two
  independent Opus review agents and the controller) each read
  `pins.assay.budget = "90m"` as the governing bound of a mutation lane
  whose `assay.toml` actually declared `120m`; the two numbers had drifted
  with nothing able to notice. Renaming it to `budget_hint` plus a
  drift check was REJECTED: the check would be a second reading of an
  assay-owned fact, which `R-35` already forbids for the comparison base,
  and a decorative key is still a key a reviewer must learn to ignore. The
  generic unknown-key refusal is the durable half — a pin table that
  accepted anything is how `budget` came to live there. **BREAKING** for any
  consumer that declares the key today; the migration is recorded in
  CHANGES, and it is not one deletion (see below).
  - **A misplaced LANE key is named as one, and the remedy is MOVE, not
    delete.** When an unrecognized pin key is itself a legal lane key, the
    refusal says so: `'clean_tree' is a lane key; it belongs one level up in
    [lanes.<n>], where it is load-bearing — move it, do not delete it (under
    a pin table it has never done anything, so the lane has been running
    with the default instead)`. Without this clause the refusal is the
    generic `unknown key(s) clean_tree (allowed: sha256, version)`, whose
    obvious remedy is deletion — and deleting a misplaced
    `clean_tree = false` silently flips that lane to the default `true`,
    i.e. `R-08a` would rename its own defect class rather than close it.
    `budget` is deliberately excluded from this clause and keeps its own
    message: it is the one misplaced key whose remedy really is deletion,
    because the value that governs the lane lives in the consumer's
    `assay.toml`, not one level up. Both checks run BEFORE the generic one.
  - **Measured consumer impact — a number with a DATE, and the command that
    re-takes it.** **18 of 35 dstdns lanes as measured on 2026-09-03** refuse
    at load on `pins.assay.budget` (13 of 29 on 2026-09-02; dstdns merged the
    `assay-p166-result-dedup` family in between, five more lanes carrying the
    same key). A hard-coded count of a peer repo's config cannot stay true
    between a review and a merge, so this spec states the measurement, not a
    fact — re-take it from `run-gate-project/` with:

    ```sh
    python3 -c 'import importlib.util as I, tomllib, pathlib
    s = I.spec_from_file_location("rg", "run_gate.py"); rg = I.module_from_spec(s); s.loader.exec_module(rg)
    L = tomllib.loads(pathlib.Path("/workspaces/dstdns/run-gate.toml").read_text())["lanes"]
    def refuses(n, t):
     try: rg._validate_lane(n, t, "run-gate.toml"); return False
     except rg.GateError: return True
    r = [n for n, t in L.items() if refuses(n, t)]
    print(len(r), "of", len(L), "dstdns lanes refuse at load:", ", ".join(r))'
    ```

    The migration's SHAPE is the durable part and it does not move with the
    count: **four** lanes (`assay-dlq`, `assay`, `sql-mutation`,
    `assay-p129-enumeration-cursor`) also carry `clean_tree = false` in the
    same misplaced position, so the migration is TWO rounds — the `budget`
    refusal fires first and masks the `clean_tree` one (re-measured
    2026-09-03 by deleting every `pins.*.budget` and re-loading: those same
    four, unchanged). Those four inert `clean_tree = false` lines are a live
    consumer defect this check discovered — the lanes have been running
    `clean_tree = true` all along.

- `R-09` Environment resolution: project `[environments.<name>]` shadows the
  central one entirely (same name = project wins, no field merging); an
  undefined name → error naming the lane and BOTH candidate files. The
  environment's origin (project vs central + path) is printed (R-05).
  `image_env` is legal only for `mode = "ephemeral"`; if the selected
  environment declares it and that variable is present but empty, refuse
  instead of silently falling back; otherwise a non-empty override selects
  the invocation's image and the declared `image` remains the fallback only
  when the variable is absent.

  A lane history record for this environment carries an `image_selection`
  object with the environment name and source, declared image, override
  variable and whether it applied, effective image, and the immutable image ID
  read from the created container. If Docker cannot provide that ID, the
  record carries `image_id_status = "unavailable"` and the inspection reason.
  If the container never starts, the status remains `"not-observed"`. The same
  object is kept in the inflight record so a reattached run reports the
  original selection instead of the current config. Older inflight records
  without it do not inherit an image claim from the new config.

- `R-22` **Shared central lanes (RG-16):** a central config may define
  `[lanes.*]`, schema-validated wherever it lives. The EFFECTIVE lane set of
  a project = its own lanes shadowing central lanes BY NAME (whole lane — no
  field merging); both views show the effective set — the human usage marks
  inherited entries `*`, while `--list` stays a plain machine table.
  Per-consumer check at load: a central lane's pin sidecars must
  exist relative to the CONSUMING project dir, else refusal naming lane,
  sidecar, and both files (vendor it or shadow the lane). Free-form argv
  strings are deliberately never stat'd — they are shell text, not declared
  paths. Malformed central tables fail loudly as always.

## 4. Environment-fact resolution (DERIVE / READ / FAIL — never invent)

- `R-10` **Slice:** the environment's declared `cgroup_slice` wins (source
  printed as declared policy); otherwise the value of its declared
  `cgroup_slice_env` variable is used; otherwise `$CGROUP_PARENT_DEV_GATES`
  is used. A missing selected variable is a hard error naming that variable.
  The repository-root tester environment declares
  `cgroup_slice_env = "CGROUP_PARENT_DEV_GATES"`, so consuming projects inherit
  one policy while the host remains the authority for the value. No literal
  slice fallback exists in the source.
- `R-11` **Systemd slice verification** runs where host systemd is reachable
  (`/run/systemd/system` exists). A typo'd slice can be auto-created and still
  report `LoadState=loaded`, so require both `LoadState=loaded` and a
  non-empty `FragmentPath` (`systemctl show <slice>
  --property=LoadState,FragmentPath`). If systemd is present but `systemctl`
  cannot prove those facts, refuse rather than launch into an unverified
  slice. In containerized gate clients without host systemd, the outer gate
  launcher verifies the host unit before launch. The resolved slice is always
  passed explicitly as `--cgroup-parent`; run-gate never falls through to
  Docker's unconfined default.
- `R-12` **Physical repo root:** derived from `/proc/self/mountinfo` (bind
  mount whose mount point contains the repo root; longest mount point wins;
  octal escapes `\040 \011 \012 \134` decoded; the `/` overlay never used).
  Outside a container (`/.dockerenv` absent) the path is already physical.
  Inside a container with no containing bind mount → hard error (a guess
  would silently mount the wrong tree).
- `R-13` **Repo/worktree:** `git rev-parse --show-toplevel` (judged tree) and
  `--git-common-dir` (repo root = its parent for linked worktrees). git
  failure → one-line error carrying git's own last stderr line.

## 5. Execution contract

- `R-14a` **Exec mode (`mode = "exec"`)** runs inside a PERSISTENT,
  externally-managed container via `docker exec`. run-gate refuses to start
  the container itself — that belongs to the project's deployment authority
  (e.g. CIU). The container name is resolved from a declared `container_name`
  on the environment, or derived from a `ciu.global.toml` [deploy]
  table (`project_name + environment_tag`, falling back to
  `network_name stripped of "-network"`). **Which `ciu.global.toml`
  (RG-24/RG-79):** a derived name is read only from the JUDGED WORKTREE's
  own `<worktree>/ciu.global.toml`; there is no fallback to the checkout
  owning shared `.git`. `repo` (R-13) is the MAIN checkout for a linked
  worktree, which is the right authority for object-store questions and the
  WRONG one for a LIVE DEPLOYED container. A multi-instance worktree (dstdns
  "Mode-B": `ciu worktree create` gives it its own stack, rendered config,
  network and runner) would otherwise exec into the main landscape's runner
  — a partial, believable failure because the inner `cd <effective project
  dir>` still reaches the right files while the container's network/env are
  wrong. A missing worktree config is a refusal naming that path and telling
  the operator to start this worktree's own test-runner with
  `ciu up --dir <test-runner stack> --deploy --healthcheck`; this remedy
  requires CIU 7.15.2 or newer (CIU-124). A declared
  `container_name` remains an explicit alternative and uses the project's
  own deployment authority. The resolved name source names the judged
  worktree config. Before `docker exec`, `docker ps` must confirm a
  CIU-derived runner is running; a stopped CIU-derived runner gets the same
  worktree-local CIU remedy, not a raw Docker error. A declared
  `container_name` uses its project's own deployment remedy.

- `R-14b` **Extra mounts:** `$RUN_GATE_EXTRA_MOUNTS` is an optional colon-
  separated list of `host=container` pairs appended as explicit
  `--mount type=bind` entries to ephemeral container lanes only. Docker
  refuses a missing host source instead of creating an empty directory;
  malformed entries fail fast. Commas and newlines in either path are
  refused before Docker; colon remains the list separator. This exists so
  projects that need Docker-in-Docker can pass
  `/var/run/docker.sock=/var/run/docker.sock` without hardcoding infrastructure
  in the TOML config.

- `R-14` **Clean tree:** unless `clean_tree = false` or `--allow-dirty`, the
  judged worktree must have zero `git status --porcelain` entries; refusal
  names the count, first entry, and the flag escape.
- `R-15` **Container lanes** run detached: `docker run -d --name
  <repo>-run-gate-<project>-<lane>-<sha8>-<yymmdd-HHMM>-<ns9> --init
  --oom-score-adj 500 (R-60) --label run-gate.{repo,project,lane,commit,started,name-schema}=...
  (RG-242; pre-RG-242 name `run-gate-<repo>-<lane>-<pid>-<epoch>`, no labels)
  --cgroup-parent <slice> -e
  CGROUP_PARENT_DEV_GATES=<slice> [--network none when the effective
  network setting is `"none"`] <mounts per R-23>
  [--memory M] <image> bash -c <inner>` — the slice passed BOTH ways
  (`--cgroup-parent` AND `-e`), the repo dual-mounted (physical AND
  namespace paths — worktree gitfiles), and Docker's init reaper is required
  so orphaned descendants become reaped instead of accumulating against the
  gate cgroup's `pids.max`. `--rm` is never used (explicit `docker rm -f` in
  a finally). The init flag is lifecycle hygiene, not a substitute for the
  cgroup placement or resource limits. Network policy applies to this lane
  container only: admission and observer probes keep their independently
  declared argv. `--network none` does not prevent a bind-mounted Unix socket
  such as cgprofile's observer socket from being used.

- `R-58` **Scratch lifetime (RG-294/RG-295).** Every `main()` invocation has
  one lazy run id (pid, start time, random suffix) and one 0700 root. With
  `temp_root` absent, it tries host-visible
  `<tempdir>/run-gate-<run-id>/`, then
  `<repo>/.run-gate/tmp/<run-id>/` (creating a fresh default-umask
  `.run-gate`, whose symlinks are accepted). Each root carries `.owner.json`
  with pid, process start ticks, boot id and pid-namespace inode. Private
  children live inside it; allocation outside an active run is an internal
  error. The parent removes it in `try/finally` on normal return, FAIL,
  SIGTERM/`SystemExit`, `KeyboardInterrupt` or an uncaught exception; there is
  no atexit owner, and removal errors only WARN. Inflight records carry
  `scratch_run_id` when one exists. SIGKILL/OOM bypasses Python, so
  `doctor --prune` is the owner-side backstop.

- `R-16` **Inner command** (both kinds) starts `set -euo pipefail`, injects
  `safe.directory=*` through Git's `GIT_CONFIG_COUNT` environment interface,
  then runs the lane body. It does not write a global Git config file. Command
  kind: the lane argv
  (`{worktree}`-substituted, shell-quoted) appended. Assay kind: source mode
  first installs the selected worktree's `assay/` package with no dependency
  resolution; explicit mode instead verifies each pin. Then `cd <effective
  project dir>` (R-21), per-pin `(cd <pin's parent dir> && sha256sum -c <bare
  filename>)` — verification FROM the pin file's own directory — then `mkdir
  -p .assay`, then the resolved assay command runs `<assay_lane> --file
  assay.toml --verdict-json .assay/verdict-<assay_lane>.json --resume
  --progress .assay/progress-<assay_lane>.jsonl` (the two trailing flags
  unconditionally, `R-38`), then `--request-base REF` only for a delegating
  lane (`R-35`).
- `R-17` **Run form + raw status:** `docker logs -f` streams; `docker wait`
  supplies the raw lane exit code. An unreadable exit status is ERROR
  ("refusing to guess"), never 0. `finish()` maps the raw status and any
  infrastructure/refusal through R-04's closed table.
- `R-18` **Verdict discipline:** after EVERY lane exit — any kind, any
  runner mode, success or failure — the gate says where the evidence
  landed: assay lanes always print the verdict artifact path
  (`<effective project dir>/.assay/verdict-<assay_lane>.json`,
  namespace-visible); declared `artifacts` entries each print as
  `run-gate: artifact: <path>` (absolute-or-effective-project-dir-relative,
  `{worktree}`-substituted, deduplicated against the verdict convention);
  every lane prints a final `lane '<name>' verdict <v>; exit_code <raw>; ...`
  summary (raw exit code omitted only when the judge never ran). Disclosure
  is unconditional — a FAILED lane names its evidence paths too.
- `R-19` **`mode = "host"` lanes** exec the substituted argv directly with cwd =
  the effective project dir — or, for a `kind = "assay"` lane on host mode,
  the same assay inner the container runners build (RG-28: the validator
  accepts that combination, and the runner used to raise `KeyError('argv')`
  on it — a traceback for a legal config, which `R-04` calls a defect; this
  fix now applies to every `mode = "host"` lane) (R-21). A command host-mode
  lane uses no docker and no safe.directory — that trap is container-specific;
  an assay host-mode lane inherits the shared inner, whose read-only
  `GIT_CONFIG_COUNT` injection (`R-19a`) does not write the operator's Git
  config. Raw status mapping remains identical on every
  runner through R-04; the environment mode does not select an exit code.
- `R-42` **Explicit environment modes replace built-in-name behavior**
  (RG-78, operator ruling D-654): every environment declares `mode`.
  `host` means the bare invoking host; `ephemeral` means a fresh container;
  `exec` means a persistent external runner. The environment name `host` has
  no special status; the repository may declare `[environments.host]` with
  `mode = "ephemeral"` as an ordinary named container. Existing consumers
  can use `run-gate migrate-modes PATH` on each local or root config; the
  migration inserts the former implicit modes as text and preserves comments.

- `R-45` **Trunk bases and native sequences (RG-74).** `[project].trunk`
  names one gate-safe local branch. When HEAD is a merge commit on that branch,
  the derived request base is `HEAD^1` with source
  `trunk-merge-first-parent`; a non-merge HEAD on trunk is NOT_RUN/`no-base`
  when a lane needs a request base. A `kind = "sequence"` has an ordered,
  non-empty `lanes` list and optional `stop_on = "FAIL" | "never"` (default
  `FAIL`). It resolves a requested base once, then passes that commit only to
  members whose `{base}` argv token or assay inventory declares
  `base_source = "request"`. Members run serially; each has its own history
  result, and the sequence records the ordered composite result. With RG-80
  enabled, one ticket covers the whole composite.
- `R-46` **Selective lane requests (RG-66/RG-71, RG-297).** A command lane may
  declare `accepts_args = true`; CLI arguments after `--` are appended after
  its declared argv. Arguments are refused for undeclared command lanes and
  command composites. An assay lane accepts arguments after `--` too and
  forwards them OPAQUELY to Assay (R-53b), so Assay's own store flags need no
  Run-Gate change. `--reuse-from PATH`, repeatable `--rejudge ID`, and
  `--rejudge-outcome BUCKET` are assay-only, refused on other kinds, and
  forwarded only to the one selected assay lane. A reuse verdict path must
  resolve inside the judged worktree; the request is stored in run history.
- `R-47` **Footprint calibration controls (RG-68/RG-69).** By default the
  committed manifest uses PASS history. `--include-failed` explicitly adds
  completed, history-eligible profiled FAIL runs; timeout, abort, dirty,
  infrastructure-error and unprofiled runs remain excluded. Repeatable
  `footprint --write --lane NAME` requires an existing parseable schema-1
  manifest, replaces only the named entries, and preserves all other lane
  entries. A named lane with no eligible profiled measurement is refused.
- `R-48` **Assay failure evidence (RG-72).** For every non-PASS assay verdict,
  run-gate prints the verdict, up to five failing node IDs and exception
  classes, and the available pytest summary line. Before a later invocation
  overwrites them, existing non-symlink verdict and progress files are copied
  to `<checkout>/.run-gate/failed/<lane>/<run_id>/` as `verdict.json` and
  `progress.jsonl`. The root must be git-ignored; copied files are mode 0600,
  directories mode 0700, the history record names the archive, and only the
  latest ten run directories per lane remain.
- `R-49` **Assay inventory imports (RG-76).** `[assay].import` is a table with
  exactly `environment` and `lanes`. `environment` names the runner used for
  `assay lanes --json`; `lanes` is `"all"` or a non-empty list of exact lane
  names (duplicates and globs are refused). The shared `[assay].command` and
  non-empty `[assay].pins` are required. Each selected inventory entry creates
  one assay lane using its name and the import environment; explicit project
  lanes override imported names. Inventory is resolved only when a selected
  imported lane or a local sequence needs it, or when a verb's answer covers
  every lane. **Never probed (RG-100):** help, `--list`, an omitted lane, the
  verbs with no lane facts (`admission`, `status`, `validate-pointers`,
  `migrate-modes`) and runs of local lanes; `--list` preserves its
  three-column output and says on stderr that the import was not queried. An
  explicit imported name is shown as an unresolved placeholder; `lanes = "all"`
  never invents names. **Always resolved:** `doctor`, `--check-env`, and
  `history` / `footprint` without a lane filter (including `footprint
  --write`), because answering from the declared lanes alone would be a
  clean-looking report that omits imported lanes or a manifest written
  without their entries; a named `history` / `footprint` lane is resolved
  only when it is not declared locally (it may be an imported name). When
  resolution is needed and the judge is unavailable, the verb refuses with an
  infrastructure ERROR and a remedy: it prints no clean result, answers
  nothing partially and writes no manifest. Selecting an imported lane with an
  unavailable judge is the same ERROR. A malformed inventory remains an
  error, never an empty import. The one exception is `doctor --prune`, which
  (`R-30d`/`R-58`) starts no container and therefore does not resolve the
  inventory; it says the import was not queried. The table shape matches
  CIU v8 S16.3's import object.
- `R-50` **Daemon-wide gate count admission (RG-80, CIU v8 S21 count mode).**
  `[admission]` is project-local, has closed keys `enabled` (default false),
  `ticket_image` (required when enabled; already local; must run `/bin/true`),
  and `unreadable_policy = "refuse" | "unbudgeted"` (default
  `unbudgeted`). It is never inherited. Disabled mode creates no admission
  ticket, makes no Docker admission calls, records `admission = null`, and
  accepts `--admission-wait` / `--override-admission` with one notice.
  `run-gate admission set --max-concurrent N [--replace]` and `show`, plus
  enabled lane admission, require a local Docker Unix endpoint independently
  of the run switch. Remote Docker contexts are refused. The ticket
  image is verified with `--pull=never`; ticket and published-policy
  containers are placed in the loaded `CGROUP_PARENT_DEV_GATES` slice.

  - **Published policy object.** `set` creates `ciu-admission-<g>` with a
    positive decimal generation, the count label
    `ciu.admission.tiers.gates.max_concurrent`, compact sorted owner JSON, and
    `unreadable_policy`. Docker's unique container name is the shared CAS;
    generation labels are derived from the winning name. `--replace` creates a
    higher generation and removes every older readable generation. An
    unreadable object blocks replacement rather than being guessed away.
  - **Tickets and fairness.** Enabled gates create `ciu-res-gates-<n>` using
    Docker `create --name`; `n` is the highest visible ticket or tombstone plus
    one, and name conflicts retry after a fresh listing. A reader counts live
    tickets up to its own and starts only when that count is at most the
    published cap. Waiting uses `--admission-wait` (default `10m`) and preserves
    ticket order. `--override-admission` runs past the count with a labeled,
    recorded ticket. Expiry yields NOT_RUN 3/`no-headroom`.
  - **Release and tombstones.** A lower ticket is removed after a higher
    number is visible. The highest released ticket is started as `/bin/true`
    and left exited, so a number is never reused. The owner creates a
    `ciu-run-<ticket>` group marker with a run deadline before starting lane
    containers. Lane and marker labels use the exact
    `tests/fixtures/admission-label-grammar.json` grammar shared with the
    future CIU port. Malformed tickets count live and are reported.
  - **Owner proof and janitor.** The owner tuple is compact sorted JSON with
    `boot_id` (stripped `/proc/sys/kernel/random/boot_id`), unqualified host,
    lane, pid, decimal PID-namespace inode, run id, and field-22 start ticks.
    A reader calls an owner dead only in the same host, boot and PID namespace
    and only when that pid is absent or has different start ticks; other
    namespaces are unknown and wait for deadlines. A missing-marker wait
    deadline is ticket creation plus wait plus five-minute grace. The run
    marker deadline is admission plus the lane budget (24 hours when absent)
    plus one-hour grace. Each waiter reaps abandoned groups. An expired marker
    stops live group members and releases the ticket after no nonterminal
    member remains; the janitor never removes or collects the lane container.
    Owner-dead or deadline cleanup releases the ticket using the same
    tombstone rule.
  - **Budget clock.** For a standalone lane, `budget` begins after shared
    locks and runner lock and when admission succeeds. Queue time therefore
    consumes the admission wait, not the execution budget. A sequence carries
    one ticket, while each member's own execution budget begins after that
    member has acquired its runner lock.
  - **v8 parity boundary.** This backport is count-only: byte charges, `usable`,
    PSI, stack placeholders, and the stacks tier remain outside the v7
    contract. The object names, ticket labels, owner grammar, and count
    semantics are the CIU v8 S21 port surface.

- `R-51` **Runner occupancy status (RG-64/RG-80).** `status
  [--worktree PATH] [--json]` is read-only and returns one result using the
  closed exit table. Its project-scoped source is the selected project's
  `.run-gate/inflight/*.json`; its host-wide sources are run-gate's
  `/tmp/run-gate-exec-<container>.lock` files plus `/proc/locks`, and the
  local Docker daemon's published `ciu-admission-<g>` object, ticket labels,
  run markers, and tombstones. The lock files contain no owner metadata, so
  status joins their device/inode identities to `FLOCK` records in the
  configured proc root. It reports holder and waiter PIDs and liveness; a
  lane name comes from a matching inflight record or process argv when
  readable. Missing PID visibility is `unknown`, not an empty or dead owner.
  Inflight and admission owners are dead only when the reader proves the same
  boot and PID namespace and the pid is absent, a zombie, or has different
  start ticks. Docker status reads labels through the RG-80 shared grammar;
  it never calls `reap`, `create`, `start`, `stop`, or `rm`. No source error is
  treated as an empty list: JSON reports partial sources, `verdict = ERROR`,
  and exit code 2. `--worktree` changes the config and inflight scope, not the
  host lock or Docker daemon scope. `doctor`, only when `[admission]
  enabled = true`, checks the configured `ticket_image` with `docker image
  inspect`, requires a valid published object, and requires a readable
  positive `max_concurrent`; the image check does not run a container. Each
  failed check names a safe local repair when one exists. If a visible
  publication has unreadable identity labels, doctor names it and says that
  `admission set` refuses to replace it rather than prescribing that command
  as a false repair.

- `R-52` **Combined resource settings (CW4/IO1).** A central or project
  config may declare top-level `[resources]`; environment and lane defaults
  use `[environments.<name>.resources]` and `[lanes.<name>.resources]`.
  Resolve per key in this order: CLI override, lane, project, environment,
  central, built-in default. Existing lane Docker caps remain in that same
  table; environment `cpus` remains its established fallback. Reject unknown
  top-level keys, unknown consumer subtables, and unknown consumer keys.
  `[resources.cowtree] mode` accepts `auto|off` at each settings scope and is
  delivered as `COWTREE_MODE`. `auto` with `MDT_COW_ROOT` set requires an
  absolute normalized non-root path with no comma, colon, or newline; an
  ephemeral lane gets a same-path `--mount type=bind` and the unchanged
  `MDT_COW_ROOT` value. Repository paths used in Docker bind mounts reject the
  same delimiters before any Docker call. `off` adds no bind. The resolver
  never stats or applies `physical_path()` to this host value. Container
  probes that use lane resources receive the same CoW bind and consumer
  environment.

  `io_sync` accepts `strict|relaxed` at all defaults and `durable` on a lane
  only; absent means `strict`. A durable lane rejects every `--io-sync`
  override, including `--io-sync strict`; its lane declaration is absolute.
  `strict` adds no mount. `relaxed` requires an
  ephemeral lane and a non-empty, absolute
  `org.vbpub.tester.eatmydata-lib` image label. Docker inspection failures
  remain infrastructure errors; a missing or invalid label is a refusal.
  Run-Gate writes the label value to an owner-controlled generated file,
  flushes and fsyncs it, and bind-mounts it read-only at
  `/etc/ld.so.preload`. It also passes `RUN_GATE_IO_SYNC=<effective value>`
  into the lane. `--io-sync strict|relaxed` is a per-invocation override on
  non-durable lanes; `--cow off` is a per-invocation CoW override. Either
  command-line override makes the run ineligible for history. History
  replacement identity is `(lane, commit, io_sync)`; `[history].keep` bounds
  total measurements across I/O modes. Old
  entries without the field mean
  `strict`, and history JSON/human output separates statistics by mode.
  A sequence with members on different modes is excluded as an aggregate
  history measurement; its per-member records retain their respective modes.

  Every ephemeral run reports one best-effort `ksm: merging_pages=N (X MiB)`
  line based on the host-wide `/sys/kernel/mm/ksm/pages_sharing` high-water
  delta sampled while the lane is alive. This reports host activity and is not
  process-attributed; the run record carries the setting, source, and
  measurement.

  `[resources.vm] disk_cache` accepts `unsafe|writeback` at project or lane
  scope and is valid only for a host-mode VM lane; it is forwarded as
  `VM_DISK_CACHE`. `ram_target` accepts a positive size or `1%` through
  `100%` at central, project, environment, or lane scope. `candidate_ram`
  accepts a positive size on a lane only; native R2 `jobs = "auto"` uses it
  as its declared candidate-RAM estimate floor under `R-53`. `ram_target` is
  also an input to that policy. Neither value is forwarded to the lane or
  changes container capacity. `--cow off` is the only CoW CLI override.
  `RUN_GATE_EXTRA_MOUNTS` entries use Docker's `--mount
  type=bind` form so absent source paths are refused instead of auto-created.

- `R-19a` **safe.directory scope (RG-99):** inner commands inject
  `safe.directory=*` with Git's `GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_<n>`, and
  `GIT_CONFIG_VALUE_<n>` environment variables, where `<n>` is the
  `GIT_CONFIG_COUNT` the lane's own environment already carries (0 when
  unset): the entry is APPENDED, so entries a runner or wrapper injected keep
  their indexes and the count becomes `<n>+1`. A count that is not a plain
  non-negative integer (`abc`, `-1`, `08`, a trailing space) is refused by the
  inner command with exit 2 before the lane body runs, never overwritten. This
  injection creates no config file or lock and adds no mutual exclusion.
  Concurrent lanes in an exec runner therefore do not contend on Run-Gate's
  safe-directory setup. **Supported Git floor: 2.38.** Git honors
  `safe.directory` from command-line-scope configuration (which the
  environment variables are) only from that release; an older Git ignores the
  entry silently and the lane dies as "dubious ownership". When `git` is on
  the lane's PATH and reports an older version, the inner command refuses with
  exit 2 and names the floor; an absent `git` or an unparseable banner is
  left to Git itself. Test containers are single-user environments; Run-Gate
  does not isolate arbitrary global Git writes made by lane bodies, and the
  lane no longer pins `GIT_CONFIG_GLOBAL`, so a lane reads the user's own
  global Git configuration as it would outside Run-Gate. Acceptance: Git's
  own ownership check, forced to see a foreign owner with
  `GIT_TEST_ASSUME_DIFFERENT_OWNER=1`, rejects the repository without the
  injection and accepts it with it.
- `R-20` `budget` is parsed and enforced as a hard wall-clock bound beginning
  at admission, after shared-infrastructure and exec-runner locks have been
  acquired. Lock queue time is excluded (RG-63); when count admission is
  enabled, the lane budget begins only after its Docker ticket admits. Expiry
  stops the lane, preserves resumable assay state, and returns
  BUDGET_EXCEEDED 4 (RG-78/RG-63/RG-80).

- `R-21` **Effective tree (RG-15):** all user-declared execution paths —
  the assay `cd`, pin verification, verdict/artifact locations, command-argv
  `{worktree}` substitution, host-lane cwd — resolve against the JUDGED
  WORKTREE via `<worktree>/<project-relative-to-invocation-toplevel>`. With
  no `--worktree` override this is exactly the invocation project dir.
  Refusal when the project dir lies outside its own toplevel (nothing then
  defines its position inside the override tree). Existence inside the
  override tree is NEVER pre-checked with a local stat — the override tree
  may live in another mount namespace; the inner `cd` fails loudly where the
  right view exists.

- `R-23` **Dual-mount guard (RG-3):** R-15's two repo views must stay
  DISTINCT. When the derived physical path equals the namespace path (bare
  host — mountinfo offers no alias), emitting both `-v` flags would collapse
  into one silent single mount diverging from the documented recipe, so the
  gate refuses (exit 2) unless `$RUN_GATE_MOUNT_ALIAS='<host>=<namespace>'`
  declares the second view. The alias's host side must equal this gate's
  repo root; malformed or mismatched declarations are refused by name.
  Both views always bind-mount the SAME physical tree — only their
  container-side paths differ.

- `R-24` **Declared inputs (RG-17/RG-19):** a lane's `required_env` names
  are verified by the GATE, never discovered by test failure. Before any
  execution (every lane kind): each name must be present and non-empty in
  the invoking environment — else refusal (exit 2) naming the lane and
  variable. For container lanes additionally: every required name MUST be
  on the environment's `forward_env` allowlist (else it can never reach the
  lane — refused on the run path before anything executes, NOT at load:
  listing/inspection verbs stay usable). Every container-lane start prints WHICH
  forwarding keys were present and which were declared-but-absent — NAMES
  ONLY, never values; the printed docker argv masks forwarded
  `-e KEY=...` payloads for the same reason. `--check-env` runs an ADVISORY
  drift sweep over the project's Python sources flagging names covered by
  neither `forward_env` nor `required_env`; it warns and exits 0 — the
  enforcement mechanisms are `required_env` + preflight.

- `R-24a` **Forwarding is DECLARED, never implicit (RG-23).** The ONLY
  variable an exec- or container-mode lane forwards without a declaration is
  `CGROUP_PARENT_DEV_GATES` (infrastructure the tool itself owns).
  Everything else must be named in the environment's `forward_env`.
  **Breaking change, and the migration it requires:** revisions before this
  one hardcoded `MOCK_MODE` and `RUN_LIVE_TESTS` into the exec-mode
  forwarding loop. That allowlist was replaced by `forward_env` with no
  migration pass, so any consumer that relied on either name silently stopped
  receiving it — and the failure is a false GREEN, not an error: a suite that
  skips its live tests on the flag's absence exits 0 having executed none of
  them. Every exec-mode consumer relying on those two names MUST add them to
  its environment's `forward_env`, and SHOULD add them to the lane's
  `required_env` so absence refuses loudly (R-24) instead of skipping
  quietly. No implicit name is coming back: a value that has an
  authoritative source (the consumer's own config) must not be shadowed by a
  literal in the tool.

- `R-24b` **What the drift sweep can and cannot see (RG-23).** The sweep is
  AST-based: `os.environ["X"]`, `os.environ.get/setdefault/pop("X", …)`,
  `getenv("X")`, `"X" in os.environ`, and — the shape that motivated this —
  a literal passed to the project's OWN env-reader helper (a function that
  reads the environment through one of its parameters, e.g.
  `_env_flag_enabled("RUN_LIVE_TESTS")` whose body does
  `os.getenv(name, "")`). Bound-method parameter offsets are accounted for.
  It CANNOT see a name assembled at runtime (`os.getenv(prefix + suffix)`),
  a name read in a non-Python source, or one reached through an
  indirection the pass does not model — so a clean sweep is evidence, never
  a certificate, and `--check-env` stays advisory. A source file that does
  not parse is reported as such and falls back to the old line regex: "could
  not read it" is never rendered as "there is nothing there". A Python file
  that cannot be read or decoded is named in the report and marks the scan
  `INCOMPLETE`; the advisory exit status stays unchanged, and a zero count
  does not certify sources the scanner could not inspect.

- `R-25` **Override-reachability guard (RG-1):** a container command lane
  (ephemeral or exec) invoked with `--worktree` whose argv contains NO
  `{worktree}` token is refused (exit 2) before execution: sub-steps would
  re-derive their own tree and judge something else — the silent false-PASS
  class. Assay lanes relocate automatically (R-21) and host lanes relocate
  via cwd, so both are exempt. Conjunction lanes declare
  `--worktree {worktree}` in EVERY sub-invocation (CONSUMERS recipe; cmru's
  `[lanes.gate]` is the reference shape).

- `R-26` **Failing-container evidence (RG-12):** container logs are copied
  to the evidence directory (`$RUN_GATE_EVIDENCE_DIR`, default
  `/tmp/run-gate`) BEFORE the `rm -f`; a failed lane prints the preserved
  path — readable AFTER the container is gone. A failed `docker run`
  preserves partial logs the same way and its refusal shows up to the last
  10 stderr lines (pull/network failures are multi-line; the interesting
  line is rarely last). Evidence is captured ONLY for a failing run — a
  green lane leaves nothing behind — and is written mode 0600 (container
  logs may echo credential material the suite exercised; review fix).
  Evidence capture is best-effort and NEVER changes
  the lane's exit status; exec-mode containers are externally owned and are
  never removed nor captured here.

- `R-27` **Pointer↔lane linkage (RG-2):** `validate-pointers CONSUMER.toml
  [--root DIR]` certifies every run-gate invocation inside a consumer
  document (any TOML: a trove `[gates.*]`, release-step files) against the
  SSOT lane table it names. Per invocation: exactly one `{worktree}`-
  relative cd target whose project has a `run-gate.toml` (a pointer with no
  cd resolves to the document's own directory when that is a project);
  whenever the pointer substitutes `{worktree}` at all, every invocation
  must carry `--worktree {worktree}`; exactly one positional lane name that
  EXISTS in the effective lane set — loaded with the REAL parser, central
  inheritance included, never re-parsed here. Defects print one line each;
  exit **2** if any defect, else 0; documents that never invoke run-gate are
  trivially clean. `{worktree}` stands for the git toplevel of the pointer
  file unless `--root` says otherwise. Adoption includes one linkage test
  per project running this verb against its own consumer document — the
  dispatched artifact is certified by a test, not assumed (a renamed lane
  goes RED at test time, never at daemon dispatch time).

- `R-28` **Dry run (RG-8):** `--dry-run` rehearses the gate WITHOUT running
  the JUDGED lane: every preflight runs exactly as live (config validation,
  required-env, worktree resolution + charset guard, override-reachability,
  comparison-base resolution per `R-35`, clean-tree — so `--allow-dirty`
  composes), then the fully assembled plan is printed and exit is 0.
  Container lanes print the identical docker argv
  a live run would (same assembly code path; only the container NAME differs
  by pid/epoch) and start nothing; exec lanes rehearse name resolution AND
  the runner-running preflight (a stopped runner reports its real refusal),
  print the identical redacted docker-exec argv a live run would, but exec
  nothing; host lanes print the argv and cwd and run nothing. No
  evidence-path disclosure on a dry run — no JUDGED lane ran, no artifact
  landed.
  **What a dry run DOES execute (amended for `R-35`):** an assay lane's
  read-only `assay lanes --json` inventory probe is itself a preflight — it
  is what resolves the comparison base that the printed plan must show — so
  it runs, in a short container of its own, exactly as it does live. "Nothing
  runs" was true of `R-28` before `R-35` and is not true now; the promise
  `--dry-run` makes is that **no judged lane starts**, which is the promise
  a caller actually relies on. `doctor`'s probes (`R-34`) are the same class
  of read-only preflight.

- `R-29` **Resource-aware admission (RG-20); CPU cap (RG-48, rev 10).**
  gates are admitted by RAM headroom and shared-infra collision, not
  serialized globally. Lane key `[lanes.<name>.resources]`: `memory` (size;
  supersedes top-level `memory` — declaring both is refused), `memory_swap`
  (size → docker `--memory-swap`; tight RAM + ample swap per cmru's proven
  pattern), `cpu_weight`/`io_weight` (integers 1..10000 — VALIDATED and
  PRINTED as advisory; `docker run` has no portable cgroup-v2 flag for
  them, and pretending otherwise would be enforcement theater), `shared`
  (list of service names), **`pids`** (positive integer → Docker
  `--pids-limit`; observer-backed lanes require this and `memory` so local
  event counters are attributable), **`cpus`** (RG-48: a decimal string matching
  docker's own `--cpus` grammar, `^\d+(\.\d+)?$`, strictly > 0 — `--cpus 0`
  is a Docker refusal, not "no limit"). `cpus` ALSO has an
  environment-level fallback, `[environments.<name>.resources] cpus = …`
  — the lane's own value wins when both declare one. Environment `resources`
  also accepts the `io_sync`, `ram_target` and `[resources.cowtree] mode`
  defaults defined by `R-52`; `candidate_ram`, per-lane caps other than the
  established `cpus` fallback, and `[resources.vm]` are not environment
  defaults. **Memory half:** ephemeral container lanes
  account against their slice's cgroupfs truth at admission time —
  `memory.current + declared <= memory.max` read from
  `$RUN_GATE_CGROUPFS_ROOT` (default `/sys/fs/cgroup`; systemd dash-nesting:
  `dev-gates.slice` → `dev.slice/dev-gates.slice`). Over budget →
  refusal naming current usage, budget, declared need, and the overage. No
  derivable ceiling (`max`, hidden cgroupfs) → loud WARNING, admission by
  shared-infra rules only — naming WHY when the cause is a PRIVATE cgroup
  namespace (RG-55/C7, rev 10: `/proc/self/cgroup` reading exactly `0::/`,
  the devcontainer/CI default) rather than a wrong `$RUN_GATE_CGROUPFS_ROOT`:
  host-side slice truth is then reachable ONLY through the cgprofile
  daemon, `doctor`'s own "profiler" check (`R-30c`) being exactly that path.
  The WARNING names exactly ONE remedy (RG-283): under a private namespace it
  names the daemon and `doctor` and never the export (no export can help);
  with a readable-path-but-hidden cgroupfs (`memory.max` absent and the
  namespace not private) it names the `$RUN_GATE_CGROUPFS_ROOT` export and
  never the daemon; a `memory.max` that is readable but not a byte count
  (`max`, empty, garbled) states what was read and prescribes nothing. The
  admission stays a WARNING plus shared-infra-only admission in every case.
  This counts EVERYTHING in the slice (kernel truth), so no cross-process
  bookkeeping can drift. **CPU half (RG-48):** `resources.cpus` (lane, or
  the environment fallback) → a real `docker run --cpus <n>` on ephemeral
  container lanes, mirroring `--memory`'s own argv position. `doctor` warns
  when a container lane's argv spawns workers BY NAME (`-n auto` or
  `--workers auto`, pytest-xdist's own flags) and neither the lane nor its
  environment declares `cpus` — the worker count and the container's real
  CPU budget are then decided in two places that can silently disagree.
  **Shared-infra half:** lanes declaring the same `shared` name serialize
  on a per-name flock (`/tmp/run-gate-shared-<name>.lock`) — the second
  gate WAITS with a notice, then proceeds; fully isolated instances never
  meet and run concurrently. Locks are acquired AFTER all fast-fail
  preflights (a blocking wait never precedes refusals — slice-memory
  admission runs before any wait) and released in `finally`; acquisition
  is in sorted-name order, a canonical global order that makes
  hold-and-wait cycles impossible regardless of how each project lists its
  services. `--dry-run` plans the serialization but never blocks.
  Host/exec lanes get shared-infra rules only — their RAM does not land in
  this tool's slice. On an exec lane a `cgroup_slice`/`resources.memory`/
  `resources.cpus` declaration (lane OR environment) draws a loud
  naming-only WARNING (docker exec has neither placement nor caps;
  pretending otherwise would be enforcement theater), never a refusal.

- `R-30` **Doctor (RG-9):** `doctor` recomposes the implemented preflights
  into one first-contact command — docker present; per-environment slice
  resolution + configured-unit verification where systemd is reachable (R-11);
  exec environments are checked naming-only — they need no slice. If the
  systemd run-dir exists but `systemctl` cannot verify the unit, the report is
  `[FAIL]` with the cause; if host systemd is absent in a container, the
  outer gate launcher owns host-side placement verification;
  physical-path
  derivability from mountinfo (bare-host view = warning naming
  `$RUN_GATE_MOUNT_ALIAS`); git worktree resolution; referenced images present locally
  (advisory — a missing image may legitimately pull). **Sequence lanes
  (RG-103):** a `kind = "sequence"` lane owns no environment (`R-07`/RG-74
  forbid the key), so doctor never resolves one for it. It instead walks the
  sequence's members transitively and reports each leaf member with its
  environment facts (`[OK] sequence 'gate' member 'unit': environment
  'tester-unified': mode ephemeral (declared ...)`); a member that is not a
  declared lane, a cycle, an empty member list, a member with no
  environment, or a member whose environment cannot resolve is a named
  `[FAIL]`, never a crash and never a silently skipped lane. The members are
  also checked as lanes in their own right, and `--check-env` skips the
  sequence itself for the same reason. One `[OK]`/`[WARN]`/
  `[FAIL]`/`[SKIP]`/`[INFO]` line per check plus a summary counting all
  five (`INFO`, `R-44c`, names a NEXT STEP rather than a defect — e.g. "no
  footprint manifest yet"); exit 2
  iff any FAIL. Doctor judges nothing and writes nothing, but since `R-34`
  it **does start short-lived probes**: at most ONE inventory probe per
  (environment, judge identity), ONE batched `command -v` probe per
  environment, and ONE Assay state-root check per assay environment — never
  one per lane, and none at all for a project with no `kind = "assay"` lane.
  The state-root check uses the declared runner: a creatable but absent
  default `.run-gate` root is `[SKIP]` in `ephemeral` and `host` environments;
  a known invalid parent fails. Doctor does not create the root or probe
  lane-user access, because the first live lane in those environments creates
  it before checking access; a
  configured `state_root` or an `exec` environment is checked through that
  runner, never by host-statting a container path. `--check-env` runs only the
  inventory and tool probes; an assay-lane invocation adds one state-root
  check for that lane.
  That count is a claim, so a test owns it
  (`test_doctor_probe_cost_is_inventory_tools_and_state_root_per_environment`):
  a cost stated in the spec and not measured is a cost that
  drifts. The probes are also why the summary now reports SKIPs — "could not
  determine" must be visible, not absorbed into silence. Doctor must itself
  survive a broken host: a
  preflight that tracebacks on exactly the machine that needs it defeats
  its purpose (git/docker absent → FAIL lines, never a traceback).
  Read-scope under `--worktree` (RG-30) is `R-37`.

- **`R-30d` `doctor --prune` (RG-295).** Exclusive: no container probe or
  container starts. It removes only the prefixes and bases in `R-58`, including
  `run-gate-<run-id>` directly under the repo store. The default age is the
  longest declared lane `budget`, or a documented 24h fallback.
  `--older-than DUR` uses the `budget` grammar. A readable live root owner is
  kept across projects; without one, inflight state and age decide, while
  legacy entries use age alone. It reports removed, kept-live, kept-young and
  error counts per prefix; a per-entry removal error warns, continues and
  makes the final status 1. `--dry-run` deletes nothing. Symlinked entries and
  non-matches are untouched, and an unreadable inflight record fails closed
  before deletion.

- `R-34` **Assay-lane toolchain fitness (RG-25).** For every `kind = "assay"`
  lane whose environment resolves, `doctor` and `--check-env` ask the JUDGE
  what the lane needs — the resolved assay command's `lanes --json --file assay.toml`
  (assay ≥ 3.2.0, B044) executed INSIDE that environment — and then check the
  environment for it. run-gate never parses `assay.toml`; the `assay_lane`
  name stays a string it passes through, exactly as before.
  The probe's own read-scope under `--worktree` (RG-30) is `R-37`.
  - **One probe path.** `build_env_probe_argv()` is the ONLY place that
    knows how to reach an environment for a short read-only command; it
    reuses `resolve_container_name()` (exec) and
    `physical_path()`/`dual_mount_flags()` (ephemeral). A probe is attached
    and captured with Docker's init reaper rather than detached like a lane run
    (`R-17`), which is safe
    here and only here because a probe's result is a preflight line, never a
    verdict. Ephemeral probes carry `--cgroup-parent` like any container this
    tool starts; where no slice is derivable the probe SKIPs rather than
    running unconfined.
  - **Probe count.** The inventory is asked once per (environment,
    judge identity) — source-backed lanes sharing an environment ask once;
    different explicit commands ask separately, since caching across them
    would answer with the wrong one. The `command -v` check is asked once per
    ENVIRONMENT, over the UNION of every lane's tools: what is on a `PATH` is
    a property of the environment, not of the lane asking. Each lane is still
    judged against ITS OWN tool list, so batching never smears one lane's
    missing tool onto another.
  - **Tools checked** = `external_tools` ∪ `argv0` (READ from the inventory)
    ∪ the `language` toolchain. The language table exists only because
    assay's own docs state that fact in prose and not in the inventory
    (`external_tools` is `()` for every shipped adapter in 3.2.0), and an
    unmapped language attaches a CAVEAT to the line rather than being
    silently treated as "nothing needed".
  - **Statuses.** `[FAIL]` ONLY for a fact the inventory established: a named
    tool absent from the environment (naming lane, tool AND environment), or
    an `assay_lane` the judge does not declare (naming what it does declare).
    `[OK]` lists the tools verified. Everything meaning "I could not
    determine this" is `[SKIP]` with the reason — judge unreachable, an assay
    with no `--json`, non-JSON output, `inventory_schema != 1` (with the
    value), a `host` environment, docker absent, an unresolvable slice.
    **An older judge can never turn a healthy project red:** the pin declares
    the version the lane needs, and run-gate does not impose a floor it never
    declared.
  - **Exit codes.** `doctor` counts SKIPs in its summary and still exits 2
    only on FAIL. `--check-env`'s env-drift half stays advisory (exit 0 — it
    is a heuristic); a toolchain FAIL exits **2**, because the judge itself
    established it.

- `R-35` **Comparison-base passthrough, `--base REF` (RG-26).** assay 3.0.0
  shipped `judge.base_source = "request"` (B019): a changed-line lane that
  omits `judge.base` and takes its comparison base from the gate, refusing by
  design when invoked without `--request-base`. run-gate had no way to supply
  one, so the judge feature was unusable from every consumer.
  - **Derived, never restated.** Whether a lane delegates is READ from
    `assay lanes --json` through `R-34`'s probe. There is **no new
    `run-gate.toml` key**: `assay.toml` owns the fact, and a second spelling
    of an owned fact is the drift machine this tool exists to remove. The
    probe therefore runs for every `kind = "assay"` lane invocation, not only
    when `--base` is given — it is short, read-only (`assay lanes` executes
    nothing) and shares `R-34`'s single builder.
  - **Resolution.** For a delegating lane the ref is `--base` when given,
    else the `base_ref` a ciu-managed worktree RECORDED as its own fork
    point (`R-35a`), else the judged worktree's `git merge-base HEAD
    @{upstream}`. No record and no upstream → exit 2, `lane 'x' delegates
    its comparison base; pass --base REF (worktree has no upstream)`. There
    is no fallback to `HEAD` or to a default branch name: a changed-line
    judgment whose base was guessed is not a changed-line judgment.

- `R-35b` **Gate-safe comparison base (RG-52).** A comparison base, from ANY
  source, must match `[A-Za-z0-9._/+@][A-Za-z0-9._/+@-]*` before it reaches
  `{base}` substitution, `--request-base`, or any shell. This is narrower
  than git's own ref grammar — git permits `;`, backticks, `$`, `|`, `&` and
  quotes in a ref name — because a conjunction lane's `{base}` lands inside
  an element that the inner `bash -c` re-parses, where `shlex.join`'s quoting
  of the OUTER element does not protect it. The exact counterpart of `R-5`'s
  `{worktree}` charset, and refused for the same reason.
  - `--base` **refuses** (exit 2, naming the offending characters); a
    `ciu.worktree-instance.json` `base_ref` **degrades** to `R-35`'s
    `@{upstream}` fallback instead, because a file must never be able to
    abort a gate run (`R-35a`). One shared expression, so the two cannot
    drift.
  - A **leading `-`** is refused separately and named as a POSITION problem:
    `-` is legal later in a ref, and the hazard is that a sub-invoked
    `run-gate --base <ref>` parses it as an option.
  - This makes the substituted VALUE inert. It does not make a lane author's
    surrounding argv well-quoted, which remains their own.

- `R-35a` **Recorded worktree fork point (RG-51).** `@{upstream}` is a
  REMOTE-tracking ref, so under a "batch commits locally, push later" policy
  `R-35`'s default drifted behind local work with nobody touching config —
  silently reproducing the `judge.base = "origin/main"` staleness hazard that
  `base_source = "request"` exists to escape, relocated out of `assay.toml`
  into run-gate's own fallback. Before that fallback, run-gate reads
  `ciu.worktree-instance.json`.
  - **A file format, never an import.** `ciu worktree create|add|adopt`
    writes that well-known filename at a managed worktree's CIU root; its
    top-level string `base_ref` is the ref the worktree was forked from
    (`create`/`add`) or the adopted checkout's HEAD (`adopt`). run-gate
    `json.loads`es it with the stdlib. There is **no dependency on `ciu`**:
    the two are separate projects and this launcher must run on a fresh
    checkout with the Run-Gate wheel installed.
  - **Two candidate directories, in order:** the judged worktree root, then
    the effective project dir inside it (`R-15`) — ciu writes the record at
    the CIU root, which sits BELOW the git worktree root in a monorepo. An
    unusable record does not end the search; a later candidate may hold a
    good one.
  - **A recorded ref is used only when ALL of the following hold.** Each
    clause closes a way the record would be worse than the `@{upstream}` it
    displaces; three of them are false-greens found by adversarial review of
    this very rule, not hypotheticals.
    - **It is gate-safe ref text** — `GATE_SAFE_BASE_RE`, the same allow-list
      `R-35b` applies to `--base`, checked BEFORE git is asked. This is
      narrower than git's own ref grammar, which permits `;`, backticks, `$`,
      `|` and quotes: a resolved base is substituted into a conjunction
      lane's inner `bash -c` through `{base}` (`R-25`), where `shlex.join`
      quotes the outer element but the element IS the script the inner shell
      re-parses. `git branch 'main;touch$IFS/tmp/PWNED'` is a legal branch
      that executes. That hole predates this rule; `R-35b` closes it on the
      `--base` path, and this clause is what stops this rule from WIDENING
      it from an operator's own command line to a git-excluded JSON file
      `git status` never shows — the same reasoning as
      `check_worktree_charset` (`RG-5`). The two share one regex and differ
      only in consequence: `--base` is REFUSED (exit 2), a recorded ref
      merely degrades to the fallback, because a file must never abort a
      gate run. It also keeps NUL bytes and lone surrogates, which raise out
      of `subprocess` itself, away from git.
    - **git resolves it, IN THE JUDGED TREE, to a LOCAL branch**
      (`refs/heads/…`). `ciu worktree adopt` records the adopted checkout's
      **HEAD** — a frozen commit id; a tag is frozen the same way; a deleted
      or renamed ref resolves to nothing; and a `refs/remotes/…` ref is
      precisely what RG-51 exists to stop defaulting to, so accepting one
      and announcing it as an improvement over `@{upstream}` would be the
      same stale ref with a better disclosure line. Note a raw commit id
      exits 0 with EMPTY output under `--symbolic-full-name`, so the
      returncode alone is not the test.
    - **`merge-base(base_ref, HEAD)`, computed fresh, EQUALS the record's
      `fork_point_sha`** (ciu CIU-106). This is the clause that makes the
      whole rule sound, and it needs a fact `base_ref` alone cannot supply:
      once the base branch has ABSORBED this worktree's work (a `--no-ff`
      merge, or a fast-forward), `merge-base` stops being the fork point and
      becomes this tree's own pre-merge tip, so judging against it silently
      drops everything committed before that point. In the fast-forward case
      no local signal distinguishes that from a healthy fork. EQUALITY, not
      "has the base moved": a base that gains UNRELATED commits leaves
      `merge-base` exactly where it was, which is precisely the long-lived
      worktree this feature exists to serve. **Fail closed** on a missing or
      malformed `fork_point_sha` (`adopt` never records one, and neither did
      any ciu before CIU-106) and on a base with no common history.
    - **That branch does not already contain the tree's HEAD**
      (`git merge-base --is-ancestor HEAD <base>`, FAIL-CLOSED: any error
      refuses). Being a live branch is NECESSARY but NOT SUFFICIENT — a
      merged-but-not-torn-down worktree has a real `base_ref = "main"` that
      local `main` has since absorbed, so `merge-base` is HEAD and the lane
      judges NOTHING: an assay lane reaches assay's own `BASE_IS_HEAD`
      refusal three layers down, and (pre-RW-5/RG-53) a `kind = "command"`
      lane had no such guard while its diff-coverage judge scored `0/0` as
      `100.0% OK` — a silent false green; RW-5 replaced
      that with a distinct `diff-coverage SKIPPED: 0 changed executable
      lines ...` verdict (`"verdict": "skipped"`, never `100.0% OK`), so
      the zero is now visible and named rather than silent. The gap this
      clause exists to close is unchanged either way — a stale base still
      hides real source changes from the judge, honestly-reported SKIP or
      not — which is why this clause stays. It neither subsumes the
      fork-point clause above nor is
      subsumed by it: a worktree that has committed nothing of its own has
      `fork == merge-base == HEAD`, which PASSES equality and is caught only
      here — verified against the real function rather than derived. The
      frozen-id (`adopt`) case is caught by the local-branch clause, since
      such a SHA is an ANCESTOR of HEAD once any commit follows the adopt.
    - **The fork point and HEAD do not have the same TREE**
      (`git diff --quiet <fork> HEAD`, FAIL-CLOSED: any exit other than
      "differences exist" refuses). The clause above asks the commit GRAPH a
      question, which is not the same question as "is there anything to
      judge": a branch that committed work and then REVERTED it has a real
      fork point, an unmoved merge-base and ancestry in neither direction,
      and still produces an empty diff that a changed-line floor reports
      as a distinct `SKIPPED` verdict (post-RW-5; pre-RW-5, `0/0 =
      100%`). No work ESCAPES the judge there, so this is not the
      false-green class the clauses above exist for; it is another inlet
      into `RG-53`, and refusing costs only a fall back to a base that has
      something to judge. This clause DOES subsume the one above
      (containment implies identical trees, never the converse — verified
      against the real functions); the containment clause is kept, and kept
      first, because it names a different and far more common cause and
      answers from the graph without diffing two trees.
  - **A record whose `branch` disagrees with the tree's checked-out branch
    is refused**, the way ciu's own reader refuses it: that is the reused-
    worktree case, where a stale record would widen the judged diff to
    everything since some other branch diverged. `git_worktree_path` is NOT
    compared — path identity is unreliable across bind mounts and symlinks,
    while `branch` is the field that decides the diff. A record that states
    no usable `branch` is still judged on its `base_ref` alone.
  - **Every unusable record falls through to `R-35`'s `@{upstream}` path:**
    missing, unreadable, permission-denied, a non-regular file (a FIFO would
    BLOCK the read forever, a device would read unbounded), not JSON, not a
    JSON object, `RecursionError` from deeply nested JSON (a `RuntimeError`,
    **not** a `ValueError`), a missing/non-string/blank `base_ref`, and each
    rejection above. Nothing this read does can raise or block: it is a
    better DEFAULT, never a requirement, and a malformed record must not be
    able to abort a gate run. `state` and `lease` are NOT inspected —
    validating fields run-gate does not use would turn a forward-compatible
    read into a new drift surface. `schema_version` is read for exactly one
    purpose, choosing which of the two readings below applies.
  - **Schema v6 — `base_branch_ref` is the moving anchor.** From ciu schema
    v6, `base_ref` is the PINNED full commit id the worktree was forked from
    and `fork_point_sha` the same immutable fork commit; the symbolic base
    moves to a separate key, `base_branch_ref`: a canonical LOCAL branch name,
    or JSON null when ciu could not name one (an adopted checkout, a tag, a
    raw commit). A pinned SHA cannot detect that the base absorbed the tree —
    it is an ancestor of HEAD forever, so `merge-base(SHA, HEAD)` is the SHA
    whatever `main` does — so the clauses of this rule (live local branch,
    `merge-base` equals the fork point, base does not already contain HEAD,
    non-empty judged diff) run against `refs/heads/<base_branch_ref>`, and
    what is handed downstream is the validated `fork_point_sha`. The branch is
    never inferred from the SHA, a tag, a remote-tracking ref or a default.
    A v6 record is **refused** (degrading to `R-35`'s fall-through, with the
    reason printed and an explicit `--base` as the remedy) when
    `base_branch_ref` is absent, null, blank or not a plain string, is not
    gate-safe text (`R-35b`), or does not resolve — by its full
    `refs/heads/` name — to a live local branch in this tree (which also
    rejects `refs/heads/x`/`heads/x` spellings, tags, remote-tracking refs and
    revision syntax); when `base_ref` is not a full commit id, `fork_point_sha`
    is missing or malformed, or the two disagree; when `branch` no longer
    describes the tree; and when the branch absorbed this tree
    (`merge-base` moved: the MOVED reason). A `schema_version` that is not a
    positive integer is refused; one newer than 6 is refused rather than read
    as v6. A record with no `schema_version` keeps the legacy reading.
  - **Schemas v1–v5 keep the symbolic `base_ref` reading** described above,
    unchanged. A v1–v5 record whose `base_ref` is a frozen SHA fails the
    live-local-branch clause with a reason that says to pass an explicit
    `--base`; a `base_branch_ref` key in such a record is never consulted.
  - **What is handed downstream is the verified FORK COMMIT**, not the
    branch name. Equality has just established that both spellings resolve
    to the same commit, and an OID cannot be moved by another session
    between this check and the judge's own `merge-base` minutes later
    (container start, pin verification, suite run). Every other source on
    this path already yields an immutable commit.
  - **This rule is sound at run-gate's OWN boundary only.** It guarantees
    the STRING handed over is the real fork commit. What the judge then does
    with it is the judge's contract: assay's `resolve_base` does NOT always
    compute a merge-base — when HEAD is a merge commit it returns HEAD's
    first parent and discards the supplied base entirely (assay B008,
    `base_resolution_mode`). A worktree that merged a SIBLING branch in can
    therefore still have most of its work escape the judge. That predates
    this rule and happens identically under `--base` and `@{upstream}`; see
    `RG-54`.
  - **Scope.** `--base` still wins outright; a non-delegating lane never
    reads the record; a plain checkout is unaffected (`ciu worktree adopt`
    refuses the primary worktree and the record is git-excluded, so it
    cannot arrive there by checkout). Only the base STRING changes — assay's
    own `resolve_base` resolves it under its own documented rules (see the
    boundary note above — those rules are not always a merge-base).
  - **Deliberate widening.** A tree that HAS a usable record but no upstream
    resolves instead of refusing. Nothing is guessed: the ref is one ciu
    wrote down at creation and git has just resolved to a live branch.
  - **Disclosure (`R-05`), both ways.** When the record wins, before
    execution: `run-gate: <record path> pins this tree's fork point at
    <SHA> (its base_ref still resolves there) — using that COMMIT
    instead of merge-base HEAD @{upstream} (<sha>)` — naming the ref NOT
    taken is how origin drift becomes visible — or `… (merge-base HEAD
    @{upstream} yields nothing here …)` in the widening case; `R-35`'s line
    then names the source as `ciu.worktree-instance.json fork point`. When a
    record is found and REJECTED: `run-gate: ignoring <record path>: <why>`.
    A silently ignored record is the same silence RG-51 exists to remove, in
    a new place, so `R-35`'s refusal names it too when there is also no
    upstream.
  - **Refusals (all exit 2, all naming the lane).** A lane that does NOT
    delegate, invoked with `--base`: an assay lane whose inventory reports a
    different `base_source` (naming the value assay declared), or a command
    lane whose argv carries no `{base}` token (the ref could only be silently
    dropped — `R-25`'s hazard class). A judge whose inventory cannot be read
    AND `--base` given: exit 2 naming assay **3.2.0** (B044) as the version
    that first carries the inventory. The same judge WITHOUT `--base`:
    behaviour unchanged, nothing appended.
  - **Conjunction propagation** follows `R-25`'s rule — a conjunction lane
    declares it the way it declares `--worktree`, with a `{base}` token in
    its own argv, substituted into every sub-invocation. A `{base}`-carrying
    lane resolves its ref by the same policy above, so it refuses rather than
    substituting an empty string.
  - **Disclosure (`R-05`).** Before execution, live AND dry:
    `run-gate: comparison base <REF> (from <source>) → --request-base` (or
    `→ {base} in the lane argv`), where `<source>` is one of `--base`,
    `ciu.worktree-instance.json fork point` (`R-35a`) or `merge-base HEAD
    @{upstream}`; the printed docker argv carries the appended flag.

- `R-30a` **Linked-worktree host-lane warning (RG-21).** When the project
  declares at least one `environment = "host"` lane AND the judged tree is a
  LINKED worktree whose gitdir lies outside it (`.git` is a FILE naming an
  absolute path under the main checkout), `doctor` emits ONE `[WARN]` naming
  the worktree, the gitdir, the exact symptom (`not a git repository:
  <gitdir>`) and three remedies (mount the common gitdir into the harness's
  container, pass it as `GIT_DIR`, or run the lane from the main checkout).
  It is a warning, never a refusal, and it does not change doctor's exit
  code: run-gate itself is not defective here — `{worktree}` forwarding and
  exit-status passthrough are correct. The defect is one layer DOWN, in a
  harness that bind-mounts only its own `$repo_root` (= the judged tree) by
  host path, where the gitdir then falls outside the mount and every
  in-container git plumbing call fails. run-gate's OWN container lanes are
  unaffected, because `R-23` dual-mounts the REPO root; the check is
  therefore scoped to host lanes, the only kind that can reach such a
  harness — a warning that fires where it cannot bite gets switched off, and
  then it protects nothing. With a host lane declared and a plain checkout,
  the same check records `[OK]`, so a reader can tell it ran.

- `R-30b` **Unprefixed script path in a container command lane (RG-34).**
  `doctor` emits ONE `[WARN]` per `kind = "command"` lane on a NON-host
  environment whose `argv[0]` is a relative path containing `/` and not
  starting with `{worktree}` — naming the lane, the element, the fix
  (`"{worktree}/<path>"`) and the mechanism: a container that mounts only
  the judged worktree (a Mode-B instance's own runner, not the shared one)
  has nothing at the bare repo root the `--workdir` names, so the argv dies
  with `No such file or directory` there while working under a full-repo
  mount. Measured on dstdns P152: `[lanes.schema] argv =
  ["scripts/schema-gate.sh", "{worktree}"]` — the ARGUMENT templated, the
  script path not — `lane 'schema' exit 127` against a dedicated-container
  worktree, 100% reproducible, while the sibling `p128-schema-lineage` lane
  (`["bash", "{worktree}/scripts/p128-assay-schema.sh"]`) was correct.
  A **warning, never a refusal**, and it does not change doctor's exit code:
  the same argv is CORRECT under a full-repo mount, and which mount a lane
  gets is not visible to run-gate statically — a refusal would break working
  consumers to prevent a hazard that may not apply to them. run-gate does
  not rewrite argv either: the fix is one edit in the consumer's own config,
  and a tool that silently rewrote a declared command would be a worse
  defect than the one it patched. The check reads the DECLARATION only, so
  it still answers for a lane whose environment failed to resolve. With at
  least one container command lane and nothing to flag it records one
  `[OK]`, so a reader can tell it ran (`R-30a`'s precedent).

- `R-30c` **The profiler check (RG-55/C7).** `doctor` resolves the
  PROJECT-level `[profile]` settings (a synthetic empty lane — no
  lane-specific override) and discloses them (`enabled`, `daemon`,
  `interval`, `damon`, `source`, and any `RUN_GATE_PROFILE` override) as
  one `[OK]`/`[WARN]` "profile config" line — `WARN` only when profiling
  is disabled outright, never a `FAIL`: profiling is OPTIONAL
  infrastructure (`R-43e`'s own degradation ladder), so `doctor` never
  blocks a project on it being unavailable. When enabled: `[WARN]` naming
  the SAME `daemon_not_running_reason()` a live run's own warning uses
  (`R-43e`) only when Docker positively reports the named daemon container
  absent/stopped; a failed `docker ps` is a distinct `[WARN]` saying its
  state could not be determined, never absence with a start-it remedy;
  `[OK]` naming `cgprofile`/contract/DAMON versions when it answers. A
  reachable daemon additionally answers `ctl host` for host- and
  slice-level pressure (`[WARN]` if unreachable, one `[OK]` line per slice
  otherwise) — the WORKAROUND `R-29`'s own private-cgroup-namespace WARN
  points to, since a private namespace (the devcontainer/CI default)
  cannot read that truth directly but the daemon, outside that namespace,
  can. RG-58's bare-host `stall_timeout` load-time warning and its matching
  per-lane `[WARN]` here are RETIRED by RG-320, not reworded: the claim they
  made ("no watch of any kind exists on that runner") became false when the
  bare-host runner got a real `StreamWatch` over its own output stream, and a
  check whose message outlives its code is this project's most expensive
  defect class. `host_mode_stall_timeout_inert_reason()` is kept only as an
  unused compatibility helper whose docstring says so; no in-tree caller uses
  it and neither surface prints anything for a watched lane any more.

- `R-31` **Wheel-only SemVer distribution (RG-14, superseded by RG-94):**
  the installed wheel is the only supported distribution and the
  `run-gate` console command is the only supported CLI entrypoint. The wheel
  packages the regular `run_gate` module and exposes
  `run-gate = run_gate:main`. Consumer repositories install the wheel and run
  the command from the directory containing their `run-gate.toml`; there is
  no copied script, symlink, source-tree invocation, or zero-install mode.
  Wheel metadata is the public version source. Release tags are
  `run-gate-vX.Y.Z`, resolved by setuptools-scm from the configured tag
  pattern; CMRU supplies the exact release version during its isolated build.
  The legacy integer tag `run-gate-v22` is excluded from that pattern, so the
  first SemVer release must be at least `23.0.0`. Version output, banners,
  and compatibility floors use the installed metadata version; missing or
  malformed metadata fails closed. Internal persisted `revision` fields may
  remain where they identify the writer or record format, but they never
  determine whether an installed consumer must upgrade. This is a breaking
  migration: all active consumer configs, Buildkite generation, docs, tester
  tooling, and symlinks must migrate in the same release wave.

- `R-32` **Adoption hygiene + estate pairing sweep (RG-13):** the adoption
  contract in CONSUMERS.md is complete enough to execute without tribal
  knowledge: a worked run-gate × assay example stitches both halves; the
  gitignore obligation for lane-written evidence (`.assay/`, declared
  `artifacts`) is stated as an adoption step, because consumer repos do
  not inherit the monorepo root's ignores and a dirty tree fails the NEXT
  lane's clean-tree check; every adopting project names `run-gate` as
  its canonical test entrypoint in its own README; and the repo-root README
  carries the discovery line (`cd <project> && run-gate --list`).
  Consumer `timeout_seconds` paired with a lane's hard `budget` must
  never be TIGHTER than it: `TestEstateBudgetTimeoutPairing` loads each
  nyxloom-trove project's lanes with the REAL parser and enforces
  timeout >= budget wherever a gate argv names the lane as a whole token —
  the drift is caught by test, not by memory.

- `R-33` **Estate release orchestration + coverage floor (release-adoption
  program):** `run-gate-project` is registered in the vbpub-root
  `cmru.orchestration.toml` (`depends_on = []`: it consumes no first-party
  wheel and nothing releases after it that needs its artifact today) and
  ships its own `cmru.toml` (schema identical to ciu/cmru/assay: `[github]`,
  `[targets]`, `[project]` with `id = "run-gate-project"`, which cmru's
  config loader requires to equal the KEY this project is registered under
  in `cmru.orchestration.toml` — that key, not `id` itself, is what drives
  cmru's change-detection watch path; it equals the directory name here
  only by convention). Because the pre-existing tag `run-gate-v22` is a
  bare integer, not semver, cmru's auto-bump cannot parse it and `cmru
  status`/`cmru release` CRASH for this project's first release without an
  explicit `--set-version 23.0.0` override (verified live) — every release
  after that resolves normally. The release gate runs the project's own
  dogfooded selftest and R3 canary through
  `tools/release_candidate.py` (`cmru.toml [steps.run-tests]`; SSOT,
  D-110/D-111: one parser, no duplicated pytest invocation), both in the
  receipt-specific `tester-unified` environment (ephemeral containers the
  lanes own, `run-gate.toml [lanes.selftest]` and `[lanes.assay-r3]`; the suite is
  self-referential — it exercises `physical_path()`'s real
  `/proc/self/mountinfo` lookup against its own pytest fixtures — so pytest's
  basetemp is kept under the bind-mounted checkout, where the real mountinfo
  comparison still resolves) which chains `pytest` with
  `tools/coverage_gate.py` (vendored from `topos/tools/`, the estate's
  thinnest copy — MIGRATION PENDING per its header, do not fork further;
  its own `--source` default is scoped to `run_gate.py` alone, not the
  whole project (the lane repeats `--source` for `run_gate_admission.py`
  too), so a bare invocation can't silently reproduce the
  scoping bug this floor was built to prevent). Because TOTAL line+branch
  coverage measured ~47% at adoption time, the floor enforced is DIFF
  coverage at 100% (topos/nyxloom legacy-code pattern: every changed
  executable line must be covered, same-commit) rather than
  `--cov-fail-under=100`; a later campaign to reach a total 100% floor is
  its own backlog item, and only then does the
  lane flip to a total floor like cmru's own.

- `R-36` **Lane invocation history (RG-27).** run-gate is the layer that
  actually starts each lane, so it is the only one holding start/stop and
  exit status first-hand. It RECORDS them and stops there — no rigor/defer
  POLICY lives in this tool; a controller reads the data and decides.

  - **`R-36a` Two slots per lane, two different contracts.** `latest` holds
    the MOST RECENT invocation whatever happened to it — pass, fail, tool
    error, Ctrl-C, dirty tree, mid-rebase — for immediate diagnostics.
    `history` is a curated trend series keyed by **(lane, commit, io_sync)**
    and bounded to the last `keep` measurements across I/O modes
    (`[history] keep`, default 10, R-06).
    Letting the second inherit the first's permissiveness is the defect this
    requirement exists to prevent: a dirty-tree duration attributed to a
    commit that never ran it, silently overwriting the real measurement.
  - **`R-36b` History eligibility is a CONJUNCTION**, evaluated once, with
    the failing reason recorded on the entry (`excluded_reason`, visible in
    both output forms). A run joins history only when ALL hold: (1) the lane
    completed and reported its own status AND a duration was actually
    measured -- an entry without one is not a measurement; (2) the judged
    tree was clean at
    the moment the run STARTED; (3) no git operation was in flight
    (`rebase-merge`, `rebase-apply`, `MERGE_HEAD`, `CHERRY_PICK_HEAD`,
    `REVERT_HEAD`, `BISECT_LOG`); (4) HEAD resolved to a full commit sha.
    Each of (2)-(4) is INDETERMINABLE-EXCLUDES: "could not determine" never
    collapses into "clean" — a wrong trend entry is invisible, a missing one
    shows up in `count`. Cleanliness is sampled independently of the lane's
    `clean_tree` POLICY: the discriminator is whether the tree WAS dirty,
    never whether dirt was permitted, so a `clean_tree = false` lane run on
    a clean tree is a perfectly good measurement.
  - **`R-36c` Completed fails DO join history** (the design call RG-27
    flagged, resolved yes) — their duration is real measured cost — but they
    are stored WITH their outcome and reported as a SPLIT statistic
    (`passes` vs `completed`), because a failing lane can short-circuit
    (this project's own `pytest && coverage_gate` never reaches the gate
    when pytest is red) and merging the two understates the lane's cost in
    exactly the direction that makes a "cheap, always run it" call wrong.
    run-gate hands over both series; picking one is the consumer's policy.
  - **`R-36d` The reported statistic is the MEDIAN** (with min/max/count),
    never the mean: the named trap is one slow outlier reading as the lane's
    permanent cost, and the mean is precisely the statistic that lets it.
    `max` still reports the outlier — it is information, just not the
    typical cost.
  - **`R-36e` Recording window.** An invocation begins at the clean-tree
    refusal and ends at the lane's own exit status; everything before it is
    a configuration error naming no invocation, and is not recorded at all.
    `--dry-run` records NOTHING (no lane started, so nothing was measured).
    Aborts and infrastructure failures inside the window still update
    `latest`; RG-119 item 6 records the one exception the code already made:
    a caught interruption (`SIGTERM`/`SIGINT`, or a `SystemExit` raised while
    the cleanup runs) has no lane name and no record, so `main()` converts it
    to `ERROR` exit 2 with one `interrupted before a closed result` line —
    nothing at all is recorded, rather than a record pretending the lane ran.
    Every other abort path re-raises unchanged.
  - **`R-36l` Config provenance (RG-47/RG-65).** Every run record stores
    `config_path` and `config_sha256` for the selected project's
    `run-gate.toml`. The digest is over the exact bytes that were parsed.
    When an ancestor `run-gate.root.toml` supplied shared config, also store
    `central_config_path` and `central_config_sha256` over those exact parsed
    bytes. This makes the policy used by a judged run auditable after either
    config file changes.
  - **`R-36f` Storage — per (judged worktree × project).** The store is
    `<effective project dir>/.run-gate/history.json`; because R-21 already
    relocates the effective project dir into the judged tree, `--worktree B`
    writes B's measurement into B's store, never the invoking checkout's.
    This is the PRIMARY concurrent-write answer and it is a scoping answer,
    not an arbitration one: two worktrees' gates address two different files
    and never meet. The residual case — two lanes of ONE project in ONE tree
    — is arbitrated by an exclusive `flock` on a **sibling** lock file
    (`.run-gate/history.lock`, `O_NOFOLLOW`, 0600) held across the whole
    read-modify-write, plus write-temp-then-`os.replace`. The lock is a
    sibling BECAUSE the store is replaced by rename: a lock taken on the
    store itself would guard an inode nobody writes next. Atomic rename is
    also what lets the query verb read with no lock at all. Unlike R-29's
    shared-infra lock (which blocks forever on purpose — it protects the
    correctness of the run), this one is BOUNDED: a gate that hangs waiting
    to write telemetry has inverted the priority.
  - **`R-36g` The store must be git-ignored, and that is CHECKED, not
    documented.** Before writing, run-gate asks git whether every path the
    recorder can leave behind (store, lock, temp) is ignored; if any is not,
    it refuses to write and prints one warning naming the remedy, rather
    than leaving the tree dirty for the NEXT lane's clean-tree check. Two
    details are load-bearing and were verified against real git: the query
    names the FILES, never the bare directory (`git check-ignore .run-gate`
    answers "not ignored" while the directory does not exist yet, even under
    a `.run-gate/` pattern — which would silence recording on every
    project's first run), and the verdict is read from the REPORTED PATHS,
    never the exit status (`git check-ignore a b` exits 0 when ANY argument
    matches, so the exit status would certify a store whose lock file still
    dirties the tree). Index-aware on purpose: a TRACKED store dirties the
    tree whatever `.gitignore` says.
  - **`R-36h` Recording is best-effort and never changes a verdict.** Every
    failure — unignored store, held lock past the bound, corrupt or
    unreadable store, write error — degrades to ONE warning line on stderr
    (never a traceback, R-04) and leaves the lane's exit status untouched.
    A corrupt store is replaced, not fatal. Flushing a record is **at most
    once**, and the claim is staked before the work: the normal-path flush
    runs inside the tool's own exception scope and is not instantaneous (it
    spawns `git check-ignore` and may wait up to the lock bound), so an
    interrupt landing there reaches the abort handler, which flushes again --
    that second flush must be a clean no-op, or the interrupt is replaced by
    a traceback from the telemetry, inverting exactly the priority this
    requirement sets.
  - **`R-36i` The query verb.** `history [LANE] [--worktree PATH] [--json]`.
    No LANE reports every declared lane; an unknown LANE refuses (exit 2)
    naming the known lanes and the config path, exactly like an unknown lane
    on the run path.
    **Read scope follows `--worktree` exactly as the write scope does**
    (`R-36f`): the store is per (judged worktree x project), so a query given
    `--worktree B` reads B's store and never the invoking checkout's --
    answering with A's medians under B's name would be the silent
    substitution this whole requirement exists to prevent, and it is the
    hazard class `R-25`/`R-35` already legislate against for `--worktree` and
    `--base`. The resolved tree is DISCLOSED in both output forms (a `tree:`
    line; a `worktree_scope` key, `null` when unflagged). Resolution is
    opt-in: an unflagged query stays git-free and keeps answering where git
    cannot. An override that is not a directory refuses (exit 2) and one that
    is not a git work tree refuses (ERROR, exit 2, carrying git's own line) -- a read
    has no downstream to fail in, so falling back to the invoking checkout
    here would reintroduce the same substitution through the error path.
    `--json` is honored by this verb AND `footprint` (`R-44`, rev 10); every
    other invocation refuses it by name (exit 2) rather than silently
    printing its human form.
    Default output is a human table (store path, `keep` + its source, and
    per lane: `latest` with its exclusion reason when it has one, the
    bounded series oldest-first, and the split stats); `--json` emits the
    same data machine-readably (`schema`, `revision`, `store`, `keep`,
    `keep_source`, per-lane `latest`/`history`/`stats`). The verb runs no
    lane, starts no container, and exits 0 whenever the QUERY succeeded —
    an empty store is an answer, not a failure. `history` joins `doctor`,
    `validate-pointers` and (rev 10) `footprint` as a reserved lane name
    (R-08).
  - **`R-36j` Schema 2 (RG-55/C4, rev 10; `method` gains `"rusage"` at
    rev 42, RG-57/`R-43i`).** Every entry (`latest` and each
    `history` element) gains three fields: `resources` (the contract's
    Summary object, or `null` — unprofiled, disabled, or a profile error),
    `profile_error` (string | null), `profile_ref` (`{daemon, session,
    session_dir}` | null), and — RG-119 item 6, recording what the B108 phase 2
    closeout had been writing since 24.1.0 without appearing here —
    `closeout` (the campaign-closeout block, or `null` for every lane that is
    not a live `kind = "assay"` lane; its closed statuses are `complete`,
    `incomplete`, `evidence_error`, `unavailable`, `invalid`,
    `retention_error` and `not_applicable`). A schema-1 store loads and reads AS-IS
    (`.get("resources")` everywhere an entry is read, never a bare
    subscript, so an old entry with none of the three keys reads as
    `resources: null` rather than raising) and is written back as schema 2
    the moment ANY lane in it next records an invocation — `schema` is a
    STORE-level field, not a per-entry one, so an entry that is never
    re-run stays schema-1-shaped in the JSON forever; that is the
    documented, permanent steady state, not a transient one. `stats.passes`
    and `stats.completed` each gain FIVE new series, `series_stats`
    generalizing `R-36d`'s own `duration_stats` (median, never mean, same
    reasoning) over `memory_peak_bytes`, `memory_peak_over_baseline_bytes`,
    `hot_set_p90_bytes` (from `resources.damon.hot_bytes.p90` — `null`
    when DAMON was unavailable for that run), `cpu_cores_avg`,
    `memory_full_stall_seconds` (from `resources.host.memory_full_stall_
    seconds`, host-scoped, NOT `resources.pressure.memory_full_stall_
    seconds`, session-scoped — the two are different fields in the
    contract's Summary and only the host-scoped one feeds this series). A
    `null` value (unprofiled run, profile error, or a schema-1 entry with
    no `resources` at all) is EXCLUDED from a series, never coerced to 0 —
    `count` on each series says how many entries actually contributed,
    which can be less than the entry count for exactly that reason. The
    human `history` table gains a PEAK/+BASE/HOT p90/CORES/STALL line under
    each of the two existing stat lines (`-` for a series with zero
    contributing entries).
  - **`R-36k` (RW-24, review round 2 S11) Byte-valued series report the
    NEAREST-RANK p50, never the arithmetic midpoint.** `memory_peak_bytes`,
    `memory_peak_over_baseline_bytes` and `hot_set_p90_bytes` — the three
    series whose key ends `_bytes` — are excluded from `R-36d`'s plain
    "median" on an even count: `round((a + b) / 2, 3)` can synthesize a
    value like `100.5` that no sample ever measured, and Sec 7 says bytes
    are never rounded. `series_stats(..., byte_valued=True)` instead calls
    the SAME `_nearest_rank_value` helper Sec 3's own `hot_bytes.p90`/
    `.median` already use — an actual element of the sorted series
    (`rank = ceil(50/100 * N)`, 1-based). `cpu_cores_avg` and
    `memory_full_stall_seconds` are not byte-valued and are UNCHANGED
    (`R-36d`'s arithmetic median stands for both, and for `duration_stats`'s
    own `duration_seconds`, which never routes through `series_stats` at
    all). `_lane_stats` selects `byte_valued` structurally, from the key's
    own `_bytes` suffix, rather than a second literal list that could drift
    from `RESOURCE_SERIES_GETTERS` itself.

- `R-37` **`doctor`/`--check-env` read scope under `--worktree` (RG-30).**
  `doctor` and `--check-env` both passed `None` to `resolve_repo_and_worktree`
  instead of the caller's `--worktree`, so `doctor --worktree B` silently
  reported the INVOKING tree's answers under B's name — including `R-30a`'s
  worktree-specific host-lane git-view WARN, exactly the kind of per-tree
  answer that legitimately differs between trees. `R-36i` (RG-27) closed the
  identical hazard for `history`; this closes the last remaining instance
  estate-wide, with the same disclosure discipline.
  - **`R-37a` `doctor`'s per-tree checks follow `--worktree`.** Git identity,
    the `R-30a` host-lane git view, and mountinfo all describe a TREE —
    without `--worktree` that is the invoking checkout, WITH it that is the
    named tree, resolved and validated by `resolve_worktree_scope()` (a bad
    override is not a real git worktree, refused by name) INSIDE the same
    try/except the "git" check already wraps every failure in: a garbage
    `--worktree` becomes a `[FAIL] git` record — same as every other
    broken-host case doctor already survives — rather than reaching the
    `R-30a` check at all, whose "no gitdir file here" reads as "plain
    checkout, nothing to warn about" and would otherwise print a FALSE
    `[OK]` for a tree that does not exist. A disclosure line names the
    selected tree up front, and the "git" record itself repeats it (`R-05`).
  - **`R-37b` The toolchain probe's `cd` target follows it too.** Both the
    `repo`/`worktree` a probe mounts AND the `cd` target it runs inside
    (`assay_toolchain_findings()`) follow the SAME override — mounting the
    selected tree's repo while `cd`ing into the invoking checkout's absolute
    project path would not probe the selected tree, it would run against a
    directory the probe container never mounted (or, coincidentally, the
    wrong one). Shared by `doctor` (check 5) and `--check-env`'s toolchain
    half — one relocation, two callers.
  - **`R-37c` `--check-env`'s env-drift scan follows it too, and refuses
    upfront rather than degrading.** The advisory Python-source scan reads
    the SELECTED tree's sources (`resolve_worktree_scope()`), not the
    invoking checkout's. Unlike `doctor`, `--check-env` has no per-check
    ledger for a bad override to land in gracefully, so resolution happens
    upfront and a bad `--worktree` refuses the whole command (exit 2 not a
    directory, ERROR exit 2 not a git work tree, carrying git's own line) rather
    than silently scanning nothing under a nonexistent tree's name — the
    same refuse-loud shape `R-36i` uses for `history`'s read side.

- `R-38` **Every assay lane resumes, reports progress, and keeps durable
  state (RG-33/RG-38).** The assay-kind inner command carries `--resume
  --progress .assay/progress-<assay_lane>.jsonl --state-dir <path>` on EVERY
  invocation, on every runner
  (container, exec, host), live and dry. Measured cause: dstdns's
  `sql-mutation` lane (2026-09-02) spent three 120-minute retries re-testing
  the first of four target files from mutant #1 because the argv never
  carried `--resume` and `.assay/mutation-state/` had never been written.
  - **Unconditional, not rigor-gated.** Assay ignores `--resume` and
    `--progress` on a lane
    that declares no R2 (its own `--progress` help says so; resume state is
    only read or written by the mutation sweep), so on an R0/R1 lane they
    cost nothing, and a lane that later gains R2 resumes from its first
    retry without a run-gate change. Deriving "has R2" from the inventory
    was rejected: a second reading of an assay-owned fact for no behavioural
    gain (`R-35`'s own rule).
  - **Resume never masks a change.** A candidate's id folds in the mutated
    file's exact source bytes, span, replacement and operator; an edited
    file re-executes every candidate touching it (assay CONSUMERS §"Resume
    and shard a long mutation lane"). run-gate adds no policy of its own.
  - **Progress location.** Verdict and progress live under `.assay/` in the
    effective project directory —
    the directory the inner creates one step earlier and every adopter
    git-ignores (`R-32`) — because a progress file anywhere in the judged
    tree makes assay refuse `NO_MEASUREMENT`/`DIRTY_TREE` on that lane's
    NEXT run. The verdict does not name either path (assay's contract),
    `artifacts = [".assay/progress-<lane>.jsonl"]` is how a consumer has it
    printed after every run (`R-08`).
  - **Durable mutation-state location.** `--state-dir` points outside the
    judged worktree to `<checkout-owning-shared-.git>/.run-gate/assay-state/`
    plus the effective project path relative to that checkout. Thus a
    removed CIU-managed worktree can be recreated without losing resumable
    candidate state, and nested projects with the same basename stay
    separate. When the effective project is outside that checkout, it uses
    `assay-state-external/<sha256>` keyed by the resolved absolute path. This
    separate namespace avoids both separator collisions and aliases with
    in-checkout project keys. An environment may declare
    `state_root` to name the in-container mount point when it differs from
    `<repo>/.run-gate`; the same helper builds the argv and disclosed
    state-directory line.
  - **Judge floor, refused by name.** `--resume` shipped in assay 2.4.0,
    `--progress` in 2.4.1, and `--state-dir` in 5.2.0. A pin whose declared
    `version` is below **5.2.0**
    refuses at argv construction — exit 2, naming the lane, the pin, the
    declared version, the floor and the remedy (re-pin the judge) — rather
    than failing inside the lane by argparse under a message run-gate
    never wrote. A pin that declares no version is not checked (there is no
    claim to hold it to); an older judge then fails the lane loudly with
    assay's own `unrecognized arguments` line, never silently.
  - **State mount preflight (RG-49).** Before an assay lane starts, run-gate
    checks that the selected state root exists and is writable as the lane
    user, and that the deepest existing directory on the keyed state path is
    writable. The default is `<checkout-owning-shared-.git>/.run-gate`; a
    container environment may declare `[environments.<name>].state_root` when
    its durable mount uses another in-container path. An unavailable state
    area refuses before Assay with NOT_RUN/`state-mount` and names the mount
    remedy. `doctor` checks once per assay environment. `--dry-run` prints
    the planned probe. A live lane creates the default checkout-owned
    `.run-gate` directory when absent and refuses a symlink or other object
    there; `doctor` reports the not-yet-created state of an ephemeral or
    bare-host lane as unverified rather than certifying or failing the live
    lane. An exec runner is probed directly. Run-Gate never creates or
    chowns an explicitly configured root inside an exec runner: CIU (or the
    environment owner) must mount the durable host directory read-write.
    The inner command creates only per-project descendants beneath this
    checked root. **Judge scratch isolation (RG-98).** The assignments that
    prefix the Assay command are the JUDGE's own environment, and Assay
    allocates its snapshot scratch under `TMPDIR`; that scratch must lie
    outside `repo_top` (the judged worktree). Run-Gate therefore exports the
    state-root-derived path as `RUN_GATE_TMPDIR` always, and as `TMPDIR` only
    when the state root is NOT lexically inside the selected worktree. The
    default `<checkout>/.run-gate` of a primary checkout is inside it, so
    there the judge keeps the operator's own `TMPDIR` and a snapshot-isolated
    lane reaches R0; no preflight refusal or inventory probe is involved, and
    R0-only and R1-R3 lanes are treated alike. `GIT_CEILING_DIRECTORIES` is
    still exported on the judge (it does not move scratch). A lane whose test
    command needs the verified state path as its own `TMPDIR` maps it with an
    Assay infrastructure fact, `TMPDIR = "required-env:RUN_GATE_TMPDIR"`
    (CONSUMERS); a lane that already forwards `TMPDIR` by `env_passthrough`
    keeps working whenever its state root is outside the judged worktree
    (external `state_root`, or a linked worktree beneath the main checkout).
    An unknown state probe result is ERROR, never a writable-root
    certification. For `doctor`, a confirmed missing or unwritable root is
    FAIL and an indeterminate probe is SKIP.
  - **Campaign closeout (B108 phase 2).** For a `kind = "assay"` lane only,
    live runs only, the inner script (every runner) captures the lane's own
    exit status, then runs `assay analyze campaign <assay_lane> --file
    assay.toml --expected-commit <judged commit> --progress <the lane's
    progress path> --state-dir <the lane's state dir> [--request-base <the
    run's>] [--verdict <the lane's verdict> --command-exit <captured exit>]
    --format json|text` with the SAME judge command, writes the two renderings
    to `.assay/campaign-<assay_lane>.{json,txt}` (stderr to `.err`, both exit
    statuses to `.exit`), and exits with the captured lane status. `--verdict`
    and `--command-exit` are passed only when the verdict file exists. The
    stale files are deleted at script start, and the analysis is bounded, when
    `timeout` exists, by the budget the lane did not need: each of the two
    calls (json, then text) gets at most a quarter of what remains of the lane
    `budget` (the pair never more than half), 900 s at most; the closeout is
    skipped under 40 s remaining, a json call that times out skips the text
    call, and a skip or timeout is written to the `.err` file so the host's
    `unavailable` reason names it. No argument is derived or guessed;
    the judged commit is the one Run-Gate already resolved. After the lane's
    result is final, the host reads those four files from beside the verdict,
    checks them, retains the JSON and text as
    `<evidence dir>/lanes/<lane>/<run id>.campaign.{json,txt}` (0600, never
    overwriting) and records `closeout` in the run record. Its closed
    `status` vocabulary is `complete`, `incomplete`, `evidence_error` (the
    analysis's own status, retained verbatim), `unavailable` (absent or
    zero-byte output, unreadable or oversize file, unresolved commit),
    `invalid` (output that is not this lane's or this commit's, whose text
    disagrees with its JSON, whose exits are not the ones that status
    documents, or whose verified verdict differs from the lane result),
    `retention_error` and `not_applicable` (the verified verdict's claims are a
    nonempty list of objects, each passing the verified-claim checks of
    `_observer_unavailable_rollup` (`source == "computed"`,
    `verified_by_assay is True`, a recognized unique `rigor`, a recognized
    `status`, a string-or-null `reason_code`), and none is R2; a malformed,
    unverified, forged, partial, duplicated or unrecognized claim set proves
    nothing and is analyzed instead; R-38 still
    reads no inventory). **The closeout never
    alters the lane:** verdict, `exit_code`, `reason`, `assay_outcome`, log
    and gate exit are computed first and are not inputs to anything the
    closeout does except as a comparison; every closeout failure is a
    `WARNING` naming its status and saying the lane verdict and exit are
    unchanged. A `kind = "command"` lane, including one whose argv runs
    `assay run`, never triggers a closeout: it has no resolved Assay
    artifact paths and Run-Gate does not infer them. No lane key opts a
    command lane in for this release (Assay decision A-497). A lane stopped by its
    budget or killed produces none. A `--dry-run` produces none.

- `R-39` **Re-attach: a lane's container outlives its client, and is found
  again (RG-35).** A container lane runs detached (`R-15`) and is removed by
  an explicit `docker rm -f` in a `finally`. When the CLIENT dies — SIGKILL,
  a devcontainer restart, a harness that reaps a background command — that
  `finally` never runs: the container keeps going, the judge still writes its
  verdict into the bind-mounted worktree, and nobody collects the exit
  status, the evidence (`R-26`) or the history record (`R-36`). Until rev 34
  the next invocation of the same lane then started a SECOND container for
  the same commit. It does not any more.
  - **`R-39a` The inflight record.** On a SUCCESSFUL `docker run -d`, and
    only then, run-gate writes `<effective project dir>/.run-gate/inflight/
    <lane>.json`: `runner` (`"container"` — round-1 review B1/RW-43: RG-60
    gave an exec lane the SAME record shape under the SAME path, keyed only
    by (project dir, lane), so the writer must be distinguishable; see
    `R-39f`), container name and id, `started_at` (UTC ISO) and
    `started_epoch`, the judged commit, worktree, project dir, the lane's
    verdict and progress paths (`null` for a command lane), and
    `__revision__`. Scope is (judged worktree x project x lane) BY
    CONSTRUCTION — `R-21` already relocates the effective project dir into
    the judged tree, so two worktrees' gates address two different files and
    never meet, which is `R-36f`'s scoping answer reused rather than
    re-derived. The record's WRITE is serialised by a sibling
    `inflight.lock` (`O_NOFOLLOW`, 0600, bounded) plus
    write-temp-then-`os.replace`; that lock spans the write and nothing
    else, and it is NOT what arbitrates two live clients — `R-39e` is. The
    record's `schema` is CHECKED on read, not merely written, and a record of
    another schema is **REFUSED (exit 2)**, never degraded: an old client
    reading a future record under today's rules is the silent misread a
    version field exists to prevent, and *treating it as absent* is worse
    still — this client then starts a SECOND container for the lane and
    writes its own record over the newer one, which is the loss `R-39` exists
    to end, performed by the tool. The refusal names both schema numbers and
    every way out: upgrade run-gate to the revision that wrote it; `--fresh`
    where the record's container NAME is readable; else the record's path to
    delete. `--fresh` therefore has to work against such a record, so under
    it exactly two fields are read out of a grammar this client does not
    know — the container name (what to remove) and `started_at` (display) —
    and never the commit, the owner or the artifacts. A record carrying no
    `schema` key at all is not a versioned record but a corrupt one, and
    falls under the no-container rule below. The
    record therefore also names its OWNER: `owner_pid`, `owner_start` (the
    process start time, field 22 of `/proc/<pid>/stat`, so a recycled pid
    cannot impersonate the owner), `boot_id` (a pid means nothing across
    a reboot) and `pid_ns` (the PID namespace's inode — a pid means nothing
    across a namespace either, and `boot_id` alone cannot say so because it
    is host-GLOBAL: every container on one host reads the same value). The
    store must be
    git-ignored and that is CHECKED, exactly as `R-36g` checks it, over all
    three paths the writer can leave behind. A store that cannot be
    confirmed ignored, or cannot be written, degrades to ONE warning that
    says what is lost ("if this client dies … the next invocation will start
    a second one") and the lane RUNS: refusing to write is not refusing to
    run, and run-gate has never made an un-ignored `.run-gate/` fatal.
  - **`R-39b` The decision, taken before anything is built.** With a record
    present, run-gate first asks whether the record's OWNER is still alive
    (`R-39e`); if it is, this invocation FOLLOWS and none of the branches
    below apply. Otherwise `docker inspect` answers for the named container
    and exactly one of five things happens, each DISCLOSED by name (`R-05`)
    — silence here is what turns a surviving container into a duplicate:
    **running + same commit** → re-attach (`run-gate: re-attached to <name>
    (started <t>, running for <m>m <s>s)`, then PLAIN `docker logs -f` +
    `docker wait` — plain, because `logs -f` already replays the container's
    log from its FIRST line before it follows, so a `--since` filter could
    only ever SUBTRACT lines a reconnecting client is entitled to; and the
    only stamp available to filter with is run-gate's own, taken after
    `docker run -d` returned and truncated to whole seconds, so it would
    subtract exactly the container's opening output); **exited + same
    commit** → collect
    (`run-gate: collected <name> (exited <code> at <t>)`) and finish exactly
    as an attached run would; **gone** → say so, record that run as
    `aborted`, clear the record, run fresh; **a different commit** → refuse,
    exit 2, naming both commits, the container, and `--fresh`; **`--fresh`**
    → remove the named container (by name, disclosed), clear the record, run
    anew. An `inspect` answer that parses as NEITHER a state nor a gone
    signal refuses (ERROR, exit 2) rather than guessing — guessing "gone" would
    start the duplicate this requirement exists to prevent.
    - **What "gone" is, exactly.** ONLY `No such object` / `No such
      container` on `docker inspect`'s stderr. Every other inspect failure —
      an unreachable daemon above all — is INFRASTRUCTURE: ERROR exit 2, the
      record UNTOUCHED, no history write. Reading a daemon outage as gone
      (rev 34's first cut did) writes a false `aborted` entry and deletes
      the only thing on disk that can find the still-running container once
      the daemon returns, which is the loss `R-39` exists to end.
    - **The name is not the identity.** Container names are deterministic
      per (environment, repo, lane), so a record that outlives its container
      can name a DIFFERENT container that later took the same name. `{{.Id}}`
      rides along in the same `inspect` format (no extra call) and a
      mismatch is treated as GONE, disclosed by name: `a different container
      now wears this name; run-gate will not touch it`. The record is
      cleared and the lane runs fresh — run-gate never re-attaches to, and
      never removes, a container it cannot identify as its own. Automatic re-attach with `--fresh` as the
    escape, rather than a refusal requiring an `--attach` flag, is decision
    D4 of the post-v10 plan: a restart is the COMMON case after a client
    death, and a manual step is exactly what the host's one-container rule
    was written to avoid.
  - **`R-39c` One finish, one history record.** The fresh, re-attached and
    collected paths share ONE tail (`await_container`): logs, `docker wait`,
    evidence on failure, `docker rm -f`, record cleared in the SAME `finally`
    that removes the container, artifacts disclosed. History records the run
    ONCE, with the outcome from the real exit code and the duration measured
    from the CONTAINER, not from the seconds this client happened to be
    attached.
    - **Which container clock, by path.** A RE-ATTACH measures `now −
      started_epoch`: the client is watching the container finish, so its own
      clock is the container's. A COLLECT does not — the container exited at
      some arbitrary earlier moment and the idle gap since is not part of the
      run — so it takes `FinishedAt − StartedAt` from the same `docker
      inspect` that answered the state question, no extra call. Left as `now
      − started_epoch` it charged one overnight collect with the whole night
      (`duration_seconds: 10800.028` for a container that had exited three
      hours earlier), inside the median/min/max series `R-27` exists to make
      trustworthy. Docker's stamps are hand-parsed: NANOSECOND fractions, and
      the year-1 zero value `0001-01-01T00:00:00Z` that means "never set" (a
      RUNNING container's `FinishedAt` is exactly that). Either stamp
      missing, unparsable or zero, or a finish before its start → the
      record's own `started_at` answers, as before; a duration is never
      invented from half a pair.
    A run whose container is gone is recorded
    `aborted`, never a pass; a container that disappears mid-collect leaves
    `docker wait` unreadable, which is already an exit-3 refusal, never a
    pass.
    - **Retained lane containers (RG-s1).** `--retain-lane-container` hands
      a lane's container to the owning job's consumer instead of removing
      it. The fact is computed ONCE, on a successful `docker run -d`, and
      needs all three of the flag, a full lowercase 64-hex container id
      (`R-04d`'s own container-id grammar) and a nonempty `run-gate.job`
      label — the label `lane_container_identity` actually writes, never
      `--job-id`. Missing any half removes the container exactly as before
      and prints one line naming the missing half (`no full 64-hex container
      id was recognised` / `no run-gate.job label`), so the flag is never
      silently downgraded.
      When all three hold the in-flight record carries a `retained` marker —
      `{container, container_id, job}` — and `INFLIGHT_SCHEMA` stays `2`:
      the key is additive, an older reader ignores it, and a record without
      it is byte-for-byte today's record (not retained, removed as before).
      The marker gains `recorded: true` ONLY after this run's history entry
      was written, so a flag can never claim a result nothing recorded; the
      field's absence, or anything other than exactly `true`, means not
      recorded. On that path `await_container` performs NEITHER `docker rm
      -f` NOR `clear_inflight_record` in its `finally`, and prints one line
      naming the container, the full id, the owning job and the record path;
      a retained stalled or budget-expired lane says the container was kept;
      a promoted follower of a marked record keeps it too.
      A FAILED `docker run` still removes (`docker rm -f <name>`) and its
      `lane-started` events say `retain: false` — there is no container to
      hand on. **`retain` on `lane-started` (RG-s2).** With
      `--retain-lane-container` every `lane-started` event carries
      `retain`; without the flag the key is absent. It is `true` only on a
      fresh ephemeral start whose container is retained — the flag plus a
      full 64-hex id plus the `run-gate.job` label — and `false` on a fresh
      start that cannot retain, on the failed-`docker run` shapes, on an
      adopted in-flight container, on every exec-lane shape, on a sequence's
      own start, and on a host or bare-host lane. A native sequence appends
      the flag to each member's argv (the member needs no `--event-file`
      or `--job-id` of its own; its start events reach the parent's file).
      Reconciliation of a marked record is decided from the RECORD, never
      from this invocation's flag. A LIVE owner is followed, as rule 1
      (`R-39e`), and nothing is removed. A container present under the
      recorded name with the recorded full id, and no live owner, is the
      job consumer's: nothing is removed, attached to, collected or cleared,
      the lane refuses (exit 2) naming the container, the id, the job and
      the record path, and no second container is started for that lane. A
      container present under the recorded name but wearing ANOTHER id, or
      an id docker cannot read, is "not proven absent" and refuses (exit 2)
      too. A container GONE is cleared silently and the lane runs fresh —
      with NO lost-run entry — only when the marker's `recorded` is exactly
      `true`; otherwise the ordinary gone-container path (`R-39b`) records
      the run `aborted` and runs fresh. A marker whose name, id or job is
      unreadable, or which disagrees with the record's own `container`/
      `container_id`, refuses (exit 2) rather than acting on half a pair.
      `--fresh` is the ONE escape from a present, ownerless retained
      container: it removes only when three conditions are PROVEN, in this
      order — the marker is well formed (a name, a full 64-hex id equal to
      the record's own, a nonempty job); the record's owner liveness reads
      exactly `dead` (`live`, `unknown`, a foreign pid namespace, another
      boot and a missing field all refuse); and one inspect BY THE RECORDED
      FULL ID answers that same id, the recorded name and `State.Running`
      exactly `false`. The removal is `docker rm <full id>` — never by
      name, never `-f`, never `stop`/`kill` — then the record is cleared and
      the lane starts anew; a failed `rm` refuses (exit 2) and KEEPS the
      record. Every unproven condition refuses (exit 2), keeps the record
      and names it; a running container additionally prints `docker stop
      <id>` then `run-gate <lane> --fresh`. The new run is an ordinary fresh
      ephemeral start and retains per the flag, deciding its own fact from
      its own container. `--dry-run --fresh` walks the same checks, names
      the refusal or the removal, and removes and clears nothing.
      - **`--fresh` is the ONLY evaluation of that escape.** Without the
        flag the three conditions above are not even asked: a container
        present under the recorded name with no live owner refuses (exit 2)
        with the message above, so an invocation that requested no escape
        can never reach a removal.
      - **`--dry-run` removes and clears nothing, with or without `--fresh`.**
        It names the decision a live run would take on the path that live
        run would take it on, and every branch that performs a removal or a
        `clear_inflight_record` is skipped.
      - **A record of an UNKNOWN schema that carries a `retained` key is
        refused, with and without `--fresh`** (`load_inflight_record`).
        Under an unknown grammar the marker is unreadable, not absent, so
        no `--fresh` degradation to the record's container name is allowed
        — that degradation is how a container gets removed by a name other
        containers can wear. Nothing is removed, attached to, collected or
        cleared, for any `fresh` value and any runner; the refusal names the
        recorded full id and the consumer's `docker stop <id>` when the marker
        yields one (otherwise it says the container's lifecycle owner stops
        it), names the record path, and says `--fresh` does not apply.
      - **A `retained` value that cannot be read is still a retention.** The
        test is the record's `retained` KEY, never the parsed marker: a marker
        that is not a JSON object (`await_container`, `promote_follower`) keeps
        the container and the record when a client finishes or promotes that
        run — no `docker rm -f`, no `clear_inflight_record` — and one line says
        the marker is unreadable (not a JSON object) instead of naming a
        `None` id or job.
    - **What the invocation says about itself.** The usual `rev | lane | env
      | slice` header belongs to a run this client STARTED; a re-attach or a
      follow prints `rev | lane | re-attach` / `| follow` instead, because
      the header's mounts and slice are claims this invocation never made.
      The lane's own BOUNDS are the opposite case and print on all three
      paths (`print_lane_bounds`): `budget` and `stall_timeout` are facts
      about the lane, and a re-attached lane that was never told its
      `stall_timeout` got stopped against a number its own output had never
      mentioned. On a FOLLOW the `stall_timeout` line also names the owning
      pid as the client that will act on it — the same fact, without
      implying this invocation would be the one to stop the container.
      The ARTIFACTS a re-attach or follow discloses are the ones the RECORD
      declared (`verdict`, `progress`), not the ones this invocation's
      config would construct: they are what THAT run was told to write, and
      the live config is not the authority for a run already in flight.
      A record that NAMES no path — the key absent, or the `null` a command
      lane's record writes — falls back to the config, which for a command
      lane still discloses no verdict and arms no watch. Presence of the key
      used to be the test; a `null` then suppressed the artifact and, worse,
      SILENTLY disabled the stall watch of a lane whose `kind` had changed
      between two invocations.
  - **`R-39d` Where it does not apply.** `--dry-run` DISCLOSES a record and
    names what a live run would do with it, and changes nothing — it does
    not attach, collect, clear or remove. The disclosure resolves HEAD and
    the owner FIRST and walks the live decision's branches in the live
    decision's order, so it names the refusal, the follow or the `--fresh`
    removal where those are what would happen; announcing "re-attach or
    collect" for a record the live run refuses is worse than saying nothing,
    because a dry run's whole audience is someone about to act on it. Host lanes and exec lanes start no
    container of run-gate's own, so they have no record and refuse `--fresh`
    by name (`R-25`/`R-35`'s rule), as do `doctor`, `history`,
    `validate-pointers` and a bare invocation. A conjunction lane carries the
    behaviour to each SUB-lane it invokes; the conjunction itself is a
    command lane with no container of its own and no record. `--fresh` is
    per-invocation and deliberately does NOT fan out into a conjunction (no
    token, unlike `--worktree` and `{base}`): it REMOVES a container, and
    propagating it would destroy sub-lane containers that are legitimately
    running. Nothing is lost — a sub-lane that cannot attach refuses on its
    own terms, the `&&` chain stops there, and the refusal naming that
    sub-lane, its container and `--fresh` passes out through the conjunction
    as exit 2 (verified; CONSUMERS "Gate-conjunction lanes" carries the
    transcript and the shape a consumer writes if it wants one sub-lane
    always fresh).
  - **`R-39e` Two clients, one lane: the live owner is FOLLOWED, never
    hijacked.** Scope answers two worktrees (`R-39a`); it does not answer two
    terminals on ONE tree, and that case is common precisely because the
    host's rule is one gate container at a time ACROSS agents. The record's
    owner identity (`owner_pid` + `owner_start` + `boot_id` + `pid_ns`) is
    checked before anything else: the owner is ALIVE when the boot id matches
    this boot, the pid exists, and its start time is the recorded one — a
    conjunction, so a recycled pid and a post-reboot pid both read as DEAD.
    - **Another PID namespace → liveness UNKNOWN → treated as ALIVE.** When
      the record's `pid_ns` is not this client's, the pid cannot be looked up
      here AT ALL, and the answer is not "dead" — it is "I could never have
      seen it". `boot_id` cannot catch this on its own: it is host-global, so
      two clients in two containers that bind-mount the same worktree (this
      host does exactly that) both match on boot and then each read the
      other's live owner as dead — which is `R-39e`'s hijack, back again
      across a namespace boundary. Unknown resolves to ALIVE in the same
      direction every other "could not determine" in this decision takes:
      the run is FOLLOWED, `--fresh` REFUSES, and nothing is removed. The
      boundary itself is disclosed by name, because an assumption of life is
      a different claim from a reading of it. A record written before rev 34
      recorded the inode cannot be compared, so the question is not asked and
      the boot + start-time conjunction answers alone.
    - **Owner alive** → this client FOLLOWS: `run-gate: following <name>
      (owner pid <N>, started <t>)`, then the same `docker logs -f` stream
      and the same exit code — and it removes NOTHING. Not the container, not
      the record, not a history entry: all three belong to the client that
      started the run and is still there to do them, which is what keeps
      `R-39c`'s "ONCE" true with two clients attached. `docker wait` is
      issued BEFORE the log stream and runs concurrently with it, because the
      owner removes the container within milliseconds of its exit and a wait
      issued after that removal would answer "No such container" — a
      follower reporting exit 3 on a lane it just watched pass. The price is
      one EXTRA docker client held open for the lane's whole duration, and
      it is accepted deliberately: the alternative loses the follower's exit
      code on every clean finish, which is every run that matters.
    - **Owner alive, `--fresh`** → REFUSED (exit 2), naming the pid.
      run-gate never removes another client's container; `--fresh` is an
      escape from a container nobody is watching.
    - **Owner alive, container already gone** → the decision is RE-READ
      first, `OWNER_RACE_REPOLLS = 3` times in all (the first read included)
      at `OWNER_RACE_PAUSE_SECONDS = 0.5` apart, ~1 s in total. The two
      facts can only both hold inside the owner's own `docker rm -f` →
      `clear_inflight_record` window, which is microseconds wide, so the
      second read normally finds NO RECORD: this client then says so and
      runs fresh, because a refusal naming a pid whose run is already over
      is worse than a one-second wait. If the record vanished → run fresh.
      If the owner died meanwhile → the ordinary gone-container path
      (`aborted`, cleared, fresh). Only if the owner is STILL alive after
      the full window is it refused (exit 2) naming the pid, record
      untouched: the owner owns that outcome, and a second `aborted` written
      from here would be a second result for one run. Bounded, never a wait
      loop — an owner genuinely wedged between those two statements must
      still produce the refusal.
    - **Owner dies WHILE being followed → the follower is PROMOTED.** The
      three duties are re-decided on a fresh read of the record and of the
      owner's liveness AFTER `docker wait` returns, not assumed from the
      decision taken at the start. If the owner is gone, this client does
      them: `docker rm -f`, clear the record, and write the ONE history entry
      `R-39c` promises, with the exit code it is holding and the CONTAINER's
      start (`R-39c`'s duration rule, unchanged). Evidence is preserved first
      when the run failed (`R-26`) — `rm -f` destroys the logs and the
      client that would have saved them is no longer here. The promotion is
      disclosed BY NAME ("the owning client (pid N) is gone; this client is
      finishing its cleanup"), because a follower that suddenly removes a
      container it announced it would not touch owes the reason, and because
      the failure line it prints changes owner with it. Without this the
      lane still self-heals — the next invocation collects the exited
      container and records it — but that is the NEXT run: until then a
      finished container squats the host's one gate slot, its record points
      at it, and `history` shows a completed run as never having happened.
    - **Owner dead** (or a record from before rev 34, which names no owner)
      → `R-39b` unchanged: re-attach, collect, report-and-clear, or refuse on
      a commit mismatch. "After its client dies" is now literally what the
      code checks.
    - Rejected: a lock held for the LIFETIME of the run, which would refuse
      the second terminal outright and lose the follow — the operator's most
      common second invocation is "show me what it is doing", not "start
      another one".
  - **`R-39f` A foreign record (RG-60/round-1 review B1, RW-43).** RG-60 gave
    an exec lane the SAME `.run-gate/inflight/<lane>.json` path a container
    lane writes to — keyed only by (project dir, lane name), with no schema
    difference between the two writers. Round-1 review: a lane's
    `environment` can flip from an exec-mode one to an ephemeral-container
    one between a crashed run and the next invocation (an ordinary estate
    config move — `R-42`'s own `host`/bare-host role swap is precedent), and
    without a check the container path would re-attach to, follow, or
    (`--fresh`) `docker rm -f` the exec path's PERSISTENT runner — a
    container this invocation never created, potentially a shared CIU
    runner (the CIU-104 incident class). Every writer now stamps `runner`
    (`"container"`/`"exec"`, `R-39a`); the container-lane reconciliation
    CHECKS it FIRST, before any docker call and before any of `R-39e`'s
    owner-liveness questions: a record whose `runner` is present and not
    `"container"` is a FOREIGN record, disclosed by name (both in `--dry-
    run` and live), and touched NOT AT ALL — no attach, no follow, no
    collect, no removal, no replacement launch or record overwrite,
    `--fresh` included. Live is a terminal refusal (exit 2); dry-run names
    that exact outcome and returns without constructing a fresh run. A
    record with no `runner` key
    predates this field and is read as `"container"` (the only writer that
    existed before RG-60), so old records keep their old behavior
    unchanged.

- `R-40` **Progress-judged liveness (RG-36).** `budget` is the hard total wall-clock bound (RG-78); the
  optional `stall_timeout` is a separate silence bound. Assay mutation progress
  supplies the liveness signal, avoiding a guessed total duration: dstdns raised `sql-mutation` from 90m to 120m
  and it still could not finish a window (`R-38`'s transcript). Since rev 33
  every assay lane writes `.assay/progress-<assay_lane>.jsonl` with a
  `candidate_index`/`candidate_total` per candidate, so health is read off
  the file instead — rate, ETA, and the load-bearing one, SILENCE.
  - **`R-40a` Disclosure, every `PROGRESS_POLL_SECONDS = 30`.** While an
    assay lane's container runs, run-gate reads the file the same `R-38`
    constructs and prints, AT MOST once per poll and only when something
    changed: `run-gate: progress <lane>: candidate <i>/<N>, <rate>/min, ETA
    <m>m`. The FIRST observation is a baseline and prints the count alone: a
    single event with no clock in the file is not a measurement, and
    inventing a rate would be the guess this replaces. 30 s judges a
    15-minute `stall_timeout` to within 3%. Each poll costs a `stat()`, a
    full `read_text()` and a `json.loads()` per line — the file is
    append-only and no offset is remembered — so a four-hour lane costs 480
    of those, which on a 4 000-candidate mutation lane is ~2M line parses
    over the run: cheap beside the judge it is watching, but not the "480
    `stat()`s" this paragraph claimed before review round 1 (N1). An
    incremental read from a saved offset would remove the parse half and is
    the obvious step if the file ever grows enough to matter. Disclosure
    only (`R-05`) — nothing here decides anything.
  - **`R-40b` No events is disclosed ONCE and is never a fault.** A missing
    file, a file holding only the `run` header (an R0/R1 lane — one command,
    no candidates), or a judge that writes none, prints `run-gate: progress
    <lane>: no candidate events (not an R2 lane, or the judge writes none)`
    exactly once and is treated as healthy. A torn last line (the judge is
    mid-append) is skipped, not fatal.
    - **A file that VANISHES mid-run is not this case.** Once an event has
      been seen, a file that becomes unreadable — deleted, truncated,
      replaced — gets its own sentence naming the last event it held, and it
      is SILENCE: the stall clock keeps running from the last real movement,
      not from the vanishing. Printing `no candidate events` there was both
      untrue and disabling — stall detection stopped forever, so a lane that
      lost its progress file became permanently unstoppable at the moment it
      most needed bounding (review round 1 N4). The notice is armed once per
      disappearance; a file that comes back reports normally again.
  - **`R-40c` `stall_timeout`, an optional lane key with the `budget`
    grammar.** The lane is stopped ONLY when the container is STILL RUNNING
    and its liveness signal has not advanced for that long — `docker rm -f`,
    evidence saved (`R-26`), ERROR exit 2, naming the stall, the last event seen
    and the age. **NEVER on total elapsed time**: the hard `budget` separately bounds total wall-clock
    duration and returns BUDGET_EXCEEDED when it expires. The "still running" half is structural, not
    asserted: the check only ever runs in the poll of a `docker logs -f` that
    has not returned. A lane whose progress file never appears cannot stall
    by this rule (`R-40b` says so out loud), which is what keeps the key
    from killing R0/R1 containers. **Legal on both `assay` and `command`
    lanes since RG-41 (rev 36) — `R-40f`.** Before RG-41 it was refused at
    load on a `kind = "command"` lane (a command lane writes no progress
    file, so the key could never do anything); RG-41 gave command lanes
    their OWN liveness signal (the arrival time of their log lines,
    `LogStreamWatch`, `R-40f`), which is what makes the key meaningful
    there now. RG-320 (P1) then closed the two kinds that were still
    accepted-but-inert: an `exec` or `bare-host` command lane runs a child
    this tool STARTED, so its own stdout IS a signal (`StreamWatch` over
    `OutputTee`'s chunk arrivals — `R-40f`), and a lane declaring no
    `stall_timeout` at all is armed with `DEFAULT_STALL_BOUND_SECONDS`
    (300 s, the operator's answer to the design's open question Q4) rather
    than left unwatched. The arcity is gone, so there is no row left to
    warn about: a SEQUENCE lane has no signal of its own by construction
    and does not reach this rule — its members carry the watches (`R-40i`).
    - **Where the silence is measured FROM: the FILE.** Real movement
      restarts the clock; the watch's FIRST observation is not movement —
      there is no earlier event for it to have moved from; it is the
      baseline `R-40a` already calls it. Its age is therefore taken from the
      file itself, `wall_now − mtime`, **which for a re-attach is a moment
      before this client existed.** That answers both cases exactly: a
      container ALREADY frozen when this client arrived is as silent as its
      file is old and stalls at once (the `R-39` re-attach case — the run
      being judged started in another process, possibly hours ago), while a
      lane whose first candidate arrives after a long startup has an mtime
      of ~now and gets its FULL window.
      Seeding the clock from the watch's CONSTRUCTION instead — rev 34's
      first cut — bought the first case at the price of the second, which is
      the case `R-40` exists for: an assay mutation lane's startup is image
      entry, `safe.directory`, a Postgres provision, collection, the
      baseline suite and mutant generation, all before candidate #1, so a
      lane declaring the `stall_timeout = "15m"` this spec recommends it was
      announced and stopped by the SAME `poll()` (`candidate 1/172`
      printed, then `has not advanced for 1200s`) — a self-refuting message
      an operator reads only after `docker rm -f` has run.
    - **Which file, on a re-attach.** The one the RECORD names
      (`R-39a`'s `progress`), not the one this invocation's config would
      construct: it is the file that run was told to write, and a lane
      retargeted between the two invocations would otherwise be judged by
      the silence of a file nobody was ever going to append to. A record
      that names no path there — absent, or `null` — falls back to the
      config, so neither a pre-rev-34 record nor a lane that has just become
      an assay lane loses its watch in silence.
  - **`R-40d` Run-relative timing.** Assay's progress records carry
    `emitted_at` and `elapsed_s` (B065), so Run-Gate prefers the record's
    elapsed time when estimating rate; older streams fall back to Run-Gate's
    own clock and the file mtime. Rate counts candidate events in the active
    run segment, not the campaign-wide index, and ETA uses Assay's
    `pending_total` when available. With a `run` header, a missing, invalid,
    or inconsistent `pending_total` suppresses the ETA; campaign-index
    fallback is retained only for legacy streams with no `run` header. These
    estimates are diagnostic only and do not alter the verdict. The run
    boundary and reset behavior are
    specified by `R-40g`.
  - **`R-40e` The documented shape.** For a mutation lane: a generous assay
    `budget` + `judge.mutation.budget_per_candidate` + run-gate
    `stall_timeout`. For R0/R1: `budget` is the command's own bound and
    there is nothing to add.
  - **`R-40f` (rev 10, backfilled — RG-41 shipped rev 36 without a rule id)
    `stall_timeout` on a `kind = "command"` lane is judged from the ARRIVAL
    TIME of its own log lines, not a progress file (`LogStreamWatch`) — the
    only liveness signal available where no progress file exists. The SAME
    rule `R-40c` gives an assay lane's progress-file mtime applies
    identically: silence, never total elapsed time. `await_container`
    invokes `docker logs -f --timestamps` for a watched command lane; each
    line's own RFC3339Nano stamp is translated into the watch's clock
    domain (the same arithmetic `R-40a`'s `ProgressWatch` uses for a file's
    mtime) so a re-attach's REPLAYED backlog (`docker logs -f` re-emits a
    hung container's entire history in a burst) does not hand it a fresh
    stall window — the exact case `R-40c`'s "seeded from re-attach" clause
    exists for, one signal over. The timestamp prefix is stripped before
    the line is re-printed, so a lane declaring no `stall_timeout` sees
    byte-identical output. `print_lane_bounds` (R-05) names WHICH signal is
    judging the lane — "its progress file" or "its own log output" — so an
    operator never has to guess which of the two mechanisms a given
    `stall_timeout` bounds.
    - **RG-320 extended `R-40f` to the OUTPUT stream of an exec/bare-host
      command lane.** Neither of those runners has a container log to tail;
      both start a child whose stdout this tool already streams, so the
      ARRIVAL TIME of each stdout chunk is their liveness signal
      (`StreamWatch` over `OutputTee`). Same rule as above: silence, never
      total elapsed time, and the same PSI pause on an auto bound (`R-40h`'s
      rule, extended to it). The blind spot is named rather than hidden: a
      child that BLOCKS on its own buffering (a fully buffered writer that
      never flushes) is silent for its whole run, which is a stall by this
      rule's own definition — the lane declaring an explicit `stall_timeout`
      sized for that command is the escape, and it is disclosed as such in
      the authoring guide.
  - **`R-40i` (RG-320, P1 of the no-time-budgets design) EVERY watched lane
    is bounded, and the bound names its SOURCE.** A command lane that declares
    no `stall_timeout` is armed with `DEFAULT_STALL_BOUND_SECONDS` (300 s — the
    operator's answer to the design's question Q4); its disclosure line, stall
    message and run record say `source: auto` (`run-gate: stall bound 300s
    (source: auto)`). An assay lane without a declared value keeps RG-7's
    derived rule (`max(300s, 3x cadence)`, 600 s post-command); its disclosure
    and run record say `source: auto-derived` and include the rule, rather than
    claiming the command-lane default. A declared number on either watched
    kind says `source: declared` and is NEVER paused by host pressure (it is
    the operator's own number). `stall_bound_facts(lane)` is the single
    derivation all three read, so the number, the source and the signal cannot
    disagree. A SEQUENCE lane has no runner-level signal and does not invoke
    these runner disclosure or record helpers; its schema rejects runner keys
    such as `stall_timeout`, while each member carries its own watch. Nothing
    in this rule removes a cap: `budget`
    stays exactly as binding as it was (`R-40e`), and `budget = "unbounded"`
    is P2's, not this one. **One limit is stated here rather than buried:**
    the 300 s floor is NOT sound for a mutation shard whose SINGLE candidate
    can legitimately run longer than that while writing no progress record —
    Assay records a candidate once it finishes, so a slow candidate looks
    exactly like a wedge until it ends. Until Assay emits a per-candidate
    heartbeat (or an `expect_next_event_within_s` that covers one candidate),
    such a shard can be reported STALLED by a bound nobody measured it against.
    That is design package **P4** (`docs/design/no-time-budgets/DESIGN.md`
    §7.1 and its P4 row), which arms a per-candidate no-progress watch; this
    rule does not pre-empt it, and assay-side work is tracked there, not
    here.
  - **`R-40g` Assay progress is scoped to the latest run header (RG-90,
    rev 59).** Assay appends a `run` event at the start of each invocation;
    Run-Gate considers candidate events only after the latest valid `run`
    event in that append-only file. A watcher that sees a newer run header
    resets its prior candidate, rate, and silence baselines before observing
    the new run. Candidates from a previous invocation are history, not
    current progress, and cannot arm or satisfy the current run's stall
    timer. Candidate rate counts events in the active segment, because a
    resumed candidate's campaign-wide index is paired with a run-relative
    elapsed clock. When Assay provides `pending_total`, ETA uses that remaining
    work count minus candidates completed in the active segment. A legacy
    stream with no `run` header retains whole-file behavior. Run-Gate does not
    truncate the stream, which Assay uses for resume history.
  - **`R-40h` Calibrated no-daemon fallback (RG-55/P5).** When the daemon or
    its watch transport is unavailable, an assay lane's in-process fallback
    applies an automatic idle bound from the progress stream of the latest
    `run` segment (`R-40g`). Assay emits the R2 `plan` only AFTER its baseline
    command, so before the plan the baseline's `command_started` /
    `command_running` heartbeat (B064; run-gate requests it explicitly with
    `--progress-heartbeat 60`) arms a `300s` minimum bound that every
    heartbeat resets. After `command_finished` a `600s` bound stays armed until
    the `plan` arrives ONLY for a lane whose judge inventory proves it declares
    R2 (Assay runs its R1 judge in that window and writes nothing while it does:
    up to 253 s measured, so 600 s is more than twice that; the window bounds a
    wedge, it is not an expectation of how long the judge takes); an R0/R1 lane (or one whose inventory is unavailable) has
    no post-command bound, because its judge phase (coverage parse,
    changed-line coverage) writes nothing for minutes and no plan follows
    (`verdict_written` clears the bound in any case). After the `plan` the bound is `max(300s, 3 ×
    expect_next_event_within_s)`; the plan arms it even before candidate 0, so
    a wedged collection phase is bounded. A file holding only the `run` header
    and no heartbeat, plan or candidate event remains the `R-40b`
    disclosure-only case. During this automatic bound, host memory PSI `full
    avg10 > 5` pauses the idle clock; the measured high-load interval is not
    converted into a false stall. An explicit `stall_timeout` remains the
    author's policy, and the pre-plan phases are bounded by it too, so the
    loader refuses an assay lane's `stall_timeout` below `120s` (twice the
    requested heartbeat). The watch is liveness,
    not measurement: it is armed for an assay lane even when profiling is
    disabled. In bare-host rusage mode run-gate polls the exact child with
    `wait4(WNOHANG)` while the watch is active and reaps it with `wait4`, so
    the final accounting still belongs to that child. A watch that raises, or
    a daemon watch that cannot be re-attached, is disclosed and degrades to
    ordinary waiting; it never changes the lane's exit. This fallback never
    changes a lane verdict except through the lane's already-declared stall
    path, which is an infrastructure outcome, never a mutant kill/survive
    classification.
- `R-41` **Exec-mode internal mutual exclusion (RG-39).** An exec-mode lane
  no longer depends on every CALLER wrapping its own `flock` around the
  `docker exec` (dstdns `GUIDE.md` §1) to keep two lanes racing the SAME
  persistent container from contaminating each other's evidence: run-gate
  now takes an internal lock keyed on the RESOLVED CONTAINER NAME —
  `resolve_container_name()`'s own identity, resolved once in `main()` and
  threaded into `run_exec_lane()` rather than re-derived, so the lock key and
  the eventual `docker exec` target can never drift apart —
  `/tmp/run-gate-exec-<container>.lock`, the SAME `O_NOFOLLOW`+`0600`
  discipline as `R-29`'s shared-infra locks (a shared `_open_lockfile()`
  helper backs both). `/tmp` is the PRODUCTION default and stays host-wide
  on purpose — this lock exists specifically to coordinate SEPARATE
  run-gate invocations on one host, so scoping it per-worktree would defeat
  its own purpose; `RUN_GATE_LOCK_DIR` overrides the directory for both
  this lock and `R-29`'s (a namespacing knob in the same family as
  `RUN_GATE_CGROUPFS_ROOT`/`RUN_GATE_PROC_ROOT`, and this suite's own test
  isolation — RW-46a: the test suite must never write its locks into host
  /tmp, where several concurrently-run copies of this same suite would
  otherwise collide; `tests/conftest.py`'s `isolate_shared_lock_dir`
  autouse fixture sets it for every test). Acquired strictly AFTER every
  `R-29` shared-infra lock
  the lane declares is already held, and released from the SAME `finally` —
  a fixed global order (shared-infra, then exec target) that makes an ABBA
  deadlock between the two lock kinds impossible regardless of declaration
  order. `LOCK_EX`, blocking: a second lane racing the SAME container WAITS
  (`waiting for container '<name>' — another gate holds <path>`), it does not
  fail; two lanes resolving to DIFFERENT container names never meet. Held
  across the whole exec-and-evidence-collection window; `R-36`'s history
  write (`flush_run_record`) happens after release, never inside it.
  `--dry-run` plans the lock (container name + path) but never takes or
  blocks on it (`R-28`'s pattern). Ephemeral container lanes have nothing to
  serialize here — each `docker run` is per-invocation already, out of scope
  by construction. The caller-side `flock` of dstdns `GUIDE.md` §1 stays
  valid as an outer lock (consistent acquisition order) and becomes optional
  for correctness, not required.

- `R-43` **Per-lane resource profiling (RG-55/RG-57), against the
  cgprofile daemon contract (`RG55-INTERFACE-CONTRACT.md`, contract
  1).** run-gate NEVER depends on the daemon being present: every lane
  still gets a profile — "daemon" (precise, DAMON hot-set included) when
  the daemon answers, "basic" (in-lane cgroup sampling, container/exec
  lanes only) or "rusage" (`os.wait4()` accounting for the bare-host lane's
  own child, with `ru_maxrss * 1024` converting Linux KiB to bytes, and no
  cgroup/pressure/DAMON/events data; bare-host lanes only, RG-57/`R-43i`)
  when it does not — and no profile
  at all only when profiling is disabled outright. A profile never
  changes a lane's verdict (`R-04`/`R-36h`'s rule, one more place it
  applies).
  - **`R-43a` Token.** `secrets.token_hex(16)` generated per lane
    invocation, passed as `-e RUN_GATE_PROFILE_SESSION=<token>` in the SAME
    argv position `forward_env` values already occupy (`docker run` for
    ephemeral lanes, `docker exec` for exec lanes) — recorded as
    `profile_token` in the inflight record immediately on both the `docker
    run` path and the `docker exec` path (`R-43f`; RG-60), and as
    `profile_session` once `ctl start` (daemon path only) confirms it.
  - **`R-43b` Scopes.** `container` (ephemeral: a fresh container per
    invocation, `memory.peak_bytes` read exactly from the cgroup's own
    `memory.peak`) vs `container-shared` (exec: a PERSISTENT runner,
    `memory.peak_bytes` is the max of SAMPLED `memory.current` because the
    runner's own lifetime `memory.peak` predates this invocation). A
    bare-host lane's OWN daemon path is ALSO `container-shared` (`R-43i`,
    RG-57) — run-gate's own devcontainer, when it is one; its daemon-absent
    fallback is `method: "rusage"`, not `container`/`container-shared` at
    all (`scope: null` — rusage is not a cgroup concept, `R-43i`).
  - **`R-43c` Daemon path.** `docker run -d`/`docker exec` → `docker
    inspect` for the real container id → `ctl version` (once per
    invocation) → `ctl start --scope <scope> [--token …] [--damon on|off]
    --interval <n> --meta <json>` → NOTHING per-tick (the daemon samples
    itself; `RW-12`) → in the SAME `finally` that removes the container,
    BEFORE `docker rm -f`: `ctl stop <session>`, whose response IS the
    Summary, copied verbatim into the record's `resources`. A re-attach
    (`R-39`) adopts the inflight record's `profile_session` and calls
    `stop` with it — no new `start`; a container collected already-exited
    records `resources: null`, `profile_error: "collected after exit"`
    (the basic path's in-memory samples cannot survive a client restart
    either — same fact, same field).
  - **`R-43d` Basic path (fallback), one `docker exec <lane container>` per
    `PROFILE_SAMPLE_SECONDS = 5` tick, reading `memory.current memory.peak
    memory.swap.current memory.max memory.high memory.stat cpu.stat
    memory.pressure cpu.pressure io.pressure memory.events.local pids.peak`
    under `/sys/fs/cgroup/`** (twelve files — the contract's own literal
    list names ten; `memory.max`/`memory.high` are read too, both
    implementations agree, because `events.limit_drift` and the golden
    basic-path fixture both require them; flagged as a contract-text drift,
    not a behavior one). Parsed with three string parsers PORTED from
    `cgprofile/src/cgprofile/util.py` (`read_int`, `read_kv`,
    `read_pressure`, attributed in a comment). `method: "basic"`,
    `session`/`daemon`/`damon`/`host.slice`/`target.targets_seen` all
    `null` — the fields ONLY the daemon can fill; host PSI comes from
    `/proc/pressure/{memory,cpu}` read directly (`$RUN_GATE_PROC_ROOT`
    override for tests, like `$RUN_GATE_CGROUPFS_ROOT`). A container that
    exits before the first sample records `resources: null` with a named
    `profile_error`.
  - **`R-43e` Degradation, ONE warning per lane invocation.** `ctl version`
    failing, `ctl start` failing, contract mismatch, timeout, or garbage
    stdout ALL degrade to the basic path (or to no profile at all if the
    basic path also cannot sample); the caller prints exactly one `run-gate:
    WARNING profiling: <reason> — basic in-lane sampling only` or `— no
    profile recorded`, never a traceback, never a verdict change. Disabled
    (`[profile] enabled = false`, a lane's own `profile = false`, or the
    ambient `RUN_GATE_PROFILE=off`, `R-43g`) means no token, no daemon
    call, no sampler, `resources: null`, `profile_error` naming which.
  - **`R-43f` Inflight record fields.** `runner` (`"exec"` — `R-39a`/`R-39f`),
    `profile_token` (recorded on both `docker run` and `docker exec`,
    before any daemon call — RG-60), and `profile_session` once `ctl start`
    confirms it (`run_exec_lane`'s own record is written once, after
    `start` already ran, so the field is filled directly rather than
    needing `run_container_lane`'s own second-write step). A follower that
    promotes itself when the owning client has died (`R-39`) reads these to
    call `stop` with the RECORDED session, never a new `start` — this
    re-attach/promotion machinery itself stays container-lane-only; an exec
    lane's record exists to be FOUND (a recovery aid), not wired into a
    re-attach of its own. It IS wired into the CONTAINER path's own
    `resolve_inflight` one way, defensively: `R-39f`'s foreign-record
    refusal, so a container lane never mistakes an exec-written record for
    one of its own.
  - **`R-43g` Disclosure lines** (exact shapes, contract Sec 4.6): the
    host-PSI line (`| profiler <daemon> (cgprofile <ver>, damon <on|off|
    unavailable>)` appended only when a `version` call already answered
    it), the profile-session line (daemon path only), the ONE warning line
    (`R-43e`), and the footprint line (`R-44`). cgprofile 1.1.0: `ctl stop`
    is retried while the daemon answers the error code `stop-incomplete`
    (four attempts 2 s apart; the daemon finalizes anyway after the third
    consecutive incomplete attempt); a summary carrying `stop_forced` or
    `damon_cleanup.confirmed == false` is recorded verbatim in `resources`
    and disclosed as the one warning line suffixed "profile recorded with
    this caveat" — never a verdict change (`R-36h`). `--dry-run` prints the plan
    (control endpoint variable, scope, damon, token env) and starts nothing — UNCONDITIONAL
    on whether profiling is enabled, so a disabled lane's dry run still
    names WHY (a fix in the same commit that shipped this: gating the print
    call on `profiling` as well as inside the function made the
    disabled-disclosure branch of `print_profile_plan_dry_run` dead code).
    The ambient override `RUN_GATE_PROFILE` (`"on"|"off"`, checked BEFORE
    any config table; any other value refuses by name at load) is the same
    class of knob as `$RUN_GATE_CGROUPFS_ROOT`/`$RUN_GATE_PROC_ROOT` — a CI
    runner without access to the cgprofile control socket it will never
    have sets `off`; `on` force-enables even over a lane's own `profile =
    false`. `doctor`'s "profiler" check (`R-30c`) discloses the effective
    `[profile]` settings AND whether `RUN_GATE_PROFILE` is overriding them.
  - **`R-43h` Config.** `[profile]` (central/project, whole-table shadowing,
    `R-09`'s rule): `enabled` (bool, default true), `interval` (the `budget`
    grammar, default `"1s"`), `damon` (bool, default true), and
    `admission_wait` (the `budget` grammar, default `"10m"`). `socket_path` is
    a named removed key (WP-E3 / RG-244); the control endpoint is supplied
    separately through `CGPROFILE_CONTROL_SOCKET`. Per lane: `profile = false`
    (opt out entirely — `profile = true` is REFUSED by name, a no-op typo for
    "delete this key") or a table `[lanes.<n>.profile] { enabled, damon }`
    overriding those two only. Unknown keys refuse at load like every other
    table.
  - **`R-43i` Bare-host lanes (RG-57/RW-27b).** A bare-host lane IS
    profiled once `[profile]` is enabled — it is NOT categorically
    unprofiled (superseded RG-55 v1 text). Daemon path: the target is
    resolved via `resolve_self_container_id()` — `/etc/hostname` locates a
    candidate, a DIRECT `docker inspect` supplies its full id, and a bounded
    `docker exec <id> /usr/bin/readlink /proc/self/ns/mnt` must equal this
    process's own mount-namespace inode (never `container_state()`, which
    raises on an ambiguous docker failure and must never be allowed to abort
    a bare-host lane's own run). Name existence alone is not object identity.
    A positive Docker “no such object/container” answer is the ordinary
    "not running in a container" case; inaccessible Docker, malformed ids,
    and namespace mismatch are explicitly indeterminate. Every failure
    degrades to the rusage path with its precise reason. On success, scope is
    ALWAYS `container-shared` (`R-43b`) and the profile session is
    disclosed as an EXTRA, bare-host-only line: `profile session <id> is
    DEVCONTAINER-WIDE ... cgroup numbers reflect the whole devcontainer,
    not lane <name> exclusively` — the daemon-path Summary otherwise flows
    through `finish_lane_profiling` unchanged. Daemon-absent path (or ANY
    other failure — `ctl version`/`ctl start` failing): coarse process
    accounting via `os.wait4(pid, 0)` on the LANE'S OWN child (`Popen` +
    `wait4`, never the historical rejected `resource.getrusage(RUSAGE_CHILDREN)`
    algorithm — round-1 review
    B1/RW-43: `RUSAGE_CHILDREN` is a monotone high-water mark over EVERY
    child this process has ever reaped, so it credited a light lane with
    run-gate's own already-reaped tooling children, e.g. a `["true"]` lane
    measured ~36 MiB instead of its own true usage; `wait4()` on the
    specific child pid returns ONLY that child's accounting, with no
    before/after bracket to get wrong), `method: "rusage"`, `scope: null`
    (rusage measures via `wait4()`, never a cgroup read — no contract
    `scope` value is honest here), `memory.peak_bytes = ru.ru_maxrss *
    1024` (Linux reports KiB) — that lane's own child's peak RSS, NEVER a
    number from another child and NEVER a sum, disclosed by
    `footprint`/`doctor`/`history` (`R-44a`) next to any median it
    produces — `cpu.seconds = ru.ru_utime + ru.ru_stime` (that child's
    total, not a delta — `wait4` hands back the whole child's accounting
    directly), `duration_seconds` from a monotonic interval around the child
    (the whole-second UTC display stamps are never subtracted),
    `cpu.cores_avg` derived; every OTHER field
    (`pressure`, `faults`, `pids`, `damon`, `host`, `events`, `session`,
    `daemon`, `target.*`, `samples`, `interval_seconds`) `null` (contract
    Sec 1.7: absent means unknown, never fabricated).

    **`memory.floor_bytes`/`memory.peak_at_floor` (RW-46b).** fork+exec's
    COW page-table inheritance means a short-lived child's own `ru_maxrss`
    high-water mark can never fall below the PARENT's (run-gate's own)
    resident size at the moment of fork — proven directly against
    `Popen`/`posix_spawn`/raw `fork()+exec()` (round-1 review B1 residual
    finding): an artificial small parent (~11 MiB resident) forking
    `/bin/true` measured `ru_maxrss` ~11 MiB for the trivial child; the
    SAME fork with a 300 MiB parent measured ~311–318 MiB for the SAME
    trivial child, on all three mechanisms identically. `run_bare_host_
    lane` reads run-gate's OWN resident set (`/proc/self/statm`, resident
    pages × page size) immediately before spawning the lane's child and
    records it as `memory.floor_bytes`; `memory.peak_bytes` is unchanged
    (still the exact `ru.ru_maxrss * 1024` `wait4()` reports — there is
    nothing left in the accounting itself to fix). `memory.peak_at_floor`
    is `true` when `peak_bytes <= floor_bytes` (this run's peak is
    unmeasurable beyond run-gate's own floor — NOT necessarily the lane's
    true peak), `false` when the child's own footprint genuinely exceeded
    it (a real measurement), `null` only when `floor_bytes` itself could
    not be read (contract Sec 1.7). `footprint`/`history`/`doctor` print
    "(peak <= floor)" next to such a lane's numbers, alongside the
    existing `[source: rusage-maxrss]` caveat; the footprint manifest's
    per-lane entry carries `"peak_at_floor"` from its most-recently-
    profiled run (`R-44a`). `R-45` is the admission-control consumer. It
    should treat a `peak_at_floor: true` lane as small (its true peak is
    bounded above by nothing this measurement can express, but bounded
    BELOW by nothing useful either — the honest reading is "small or
    unmeasured", never "large").

    NEVER a `BasicSampler`
    fallback on this path — no cgroup here is safely attributable to just
    this lane's own child the way a fresh ephemeral container's cgroup is;
    a basic-path sample would silently mix in run-gate's own process and
    every OTHER bare-host lane running concurrently in this devcontainer.
    `R-36h` containment applies exactly as elsewhere: self-id resolution,
    `ctl start`, AND the `wait4()` bracket are each individually guarded
    (an ordinary `Exception` there preserves any earlier degradation reason,
    appends the wait failure, and degrades to a null record, the
    child still reaped via a plain `wait()` so it is never launched twice
    and the lane's own exit code is unaffected; a `KeyboardInterrupt` or
    similar instead kills the child and re-raises, mirroring
    `subprocess.run`'s own Ctrl-C handling), so an unexpected exception in
    any of them degrades to a null or partial record rather than aborting
    the lane's own run. `RUN_GATE_PROFILE=off`/`profile = false` still opt
    out entirely (no token, no daemon call, no `wait4()` bracket);
    `--dry-run` rehearses the plan (`container-shared`) and attempts
    nothing for real.

- **`R-43j` Socket-only carrier (RG-55/P5 C2, RG-156).** Run-gate reaches
  the profiler daemon only through its control socket. Its path comes only
  from `CGPROFILE_CONTROL_SOCKET` in the process environment; Run-Gate never
  reads the host endpoint record file and has no built-in path or fallback.
  There is no `docker exec` carrier, no `transport` or `daemon` key and no
  `RUN_GATE_PROFILE_TRANSPORT`; each is refused by name at load. A reachable
  environment value whose socket is unavailable carries its CP-31 cause tag
  in the one warning (`socket-not-mounted`, `socket-missing`,
  `daemon-refusing`, `socket-permission`; classified from errno and the socket
  directory) and the lane falls back as for any unavailable profiler. A
  socket, daemon, or parser failure is profiling state unknown and follows
  `R-36h`; it never changes the lane's verdict.
- **`R-43l` Host endpoint environment (WP-E3).** `CGPROFILE_CONTROL_SOCKET`
  is required when profiling is enabled and for every observer lane because
  its observer version preflight uses the control socket.
  `CGPROFILE_OBSERVER_SOCKET` is required only for observer lanes. Run-Gate
  reads both lazily from its process environment; an unset or empty required
  value is an infrastructure error naming the variable and directing the
  operator to `cgprofiled doctor` and the host endpoints record. `RUN_GATE_PROFILE=off`
  explicitly opts out of profiling, but it does not exempt an observer lane
  from either endpoint requirement. If an observer endpoint or daemon
  capability preflight fails, the refusal names the
  `resource_observer = "cgprofile"` declaration and states that
  `RUN_GATE_PROFILE=off does not waive this preflight`.
- **`R-43k` Streaming watch (RG-55/P5 C5).** After a successful profile
  `start`, run-gate creates one `ctl watch` reader for that session. `reading`
  and `verdict` events update the inflight/history watch field. A daemon
  `killed` verdict is the declared stall path; `reported` emits one warning
  and does not fail the lane. The additive `unknown` state is informational:
  accept and record it without a stalled warning, then continue consuming the
  stream so a later terminal `killed` verdict is delivered. A closed or failed watch is disclosed and the
  client reattaches once before using the in-process fallback. A healthy
  daemon watch is the sole liveness verdict authority: local log/progress
  silence cannot declare a stall until the daemon watch fails. If a daemon
  kill ends the lane before the stream delivers its terminal event, the
  stopped session summary supplies that verified `killed` verdict. A watch
  that ends without a verdict is not itself a verdict. Shared-scope lanes
  without an explicit placement request author `on-stall report`, never a
  shared-cgroup kill; their existing local stall watch remains authoritative.
- **`R-43l` Placement and parent (RG-55/P5 C3/C6).** A daemon-backed exec or
  bare-host lane with a declared `resources.memory`, or with a committed
  manifest median from which one can be derived, sends a placement request.
  The request uses the declaration when present, otherwise `ceil(median ×
  1.5)`; `resources.memory_max` is the explicit ceiling, otherwise the client
  derives a ceiling from the request and verified gates-slice cap. Applied
  placement is recorded as nullable history/inflight data. Before ctl start,
  exec and bare-host runners launch a token-bearing wrapper that waits outside
  the lane body. The runner releases it only after the daemon confirms the
  requested placement and reads back its leaf and memory limits. An explicit
  refusal or missing/malformed applied-placement fact aborts and reaps the
  wrapper, stops the session, and returns an infrastructure refusal before
  any lane body or mutation candidate executes; it is not a candidate verdict.
  If the profiler or transport is unavailable before returning a placement
  result, R-36h's disclosed non-verdict fallback remains in force. With no
  placement request, the lane starts normally. Ephemeral lanes retain their
  Docker memory/CPU controls and resolve their parent from the environment's
  `cgroup_slice`, then `cgroup_slice_env`, then `$CGROUP_PARENT_DEV_GATES`.
  The selected source is required; absence is a hard configuration error,
  never an unconfined Docker launch. The inherited tester environment binds
  `cgroup_slice_env` to the host-provided gates value.
- **`R-45` Bounded admission (RG-55/P5 C7).** Before a daemon-backed lane starts,
  run-gate reads the profiler's host document. If the verified gates slice's
  current memory plus the lane request exceeds 90% of its maximum, the client
  checks again every 30 seconds, prints a waiting notice at most once per
  minute, and honors `[profile] admission_wait` (default `"10m"`). It admits
  immediately when headroom appears; at the bound it proceeds with exactly
  one warning. Missing or indeterminate capacity is disclosed as skipped.
  Neither host PSI, registry contention, a timeout of this wait, nor a
  transport failure refuses a lane or changes its verdict. `--dry-run`
  reports `would-wait` without sleeping or starting a lane. Admission is
  performed before an ephemeral Docker start.

- `R-44` **The footprint manifest (RG-55/C5), `run-gate.footprint.json`
  (schema 1, TRACKED — committed, unlike `.run-gate/`).** `footprint [LANE]
  [--json] [--write] [--worktree PATH]` reads the SAME history store
  `history` reads (no lock — a query), distills PASS + history-eligible
  entries into ONE manifest object per lane (the exact shape `--write`
  persists is also what plain `footprint`/`--json` print — a preview of
  what would be written), and joins `doctor`/`validate-pointers`/`history`
  as a reserved lane name (`R-08`).
  - **`R-44a` Per-lane distillation.** A lane with no history-eligible PASS
    entry that was ever actually PROFILED (`resources` not null) is
    OMITTED entirely (`R-43e`'s degradation and a schema-1 entry both leave
    `resources: null`; absent means unknown, contract Sec 1.7, never a lane
    silently reported at zero). `runs` counts every history-eligible PASS
    entry (profiled or not); `completed_runs` additionally counts fails
    (the SAME two populations `R-36j`'s `stats.passes`/`stats.completed`
    report). `scope`/`method`/`source` (RG-57, C4: `source` pulled from
    `memory.source` of that same most-recent-profiled entry) come from the
    MOST RECENT profiled entry (a lane's profiling method can change — the
    daemon becomes available, `[profile]` changes — and the manifest should
    describe how it is profiled NOW); `source` is disclosed downstream
    (`_fmt_footprint_row`, `doctor`'s footprint section) ONLY when it is
    `"rusage-maxrss"` (`R-43i`) — every other method's row is unchanged.
    `peak_at_floor` (RW-46b) is read the SAME way, one field over
    (`memory.peak_at_floor` of that same most-recent-profiled entry) and
    disclosed downstream ONLY when it is `true` — see `R-43i`.
    `io_sync` (RG-136) names the single I/O mode the entry was distilled
    from: the lane's policy mode, or for a sequence the mode of the most
    recent profiled run. Only history entries of that mode feed `runs`,
    `completed_runs` and every series, and the live footprint line and
    `doctor`'s drift check compare against the SAME mode's history. An
    entry without `io_sync` (a manifest written before this field) is
    treated as `strict`, and `doctor` names the migration (re-run
    `footprint --write`).
    `last_commit`/`last_at` name the single most recent
    completed run of that mode, pass or fail. The five numeric series
    (`duration_s`, `memory_peak_bytes`, `memory_peak_over_baseline_bytes`,
    `hot_set_bytes` as `p90_median`/`p90_max`, `cpu_cores` as
    `avg_median`/`max`, `memory_full_stall_s`) reuse `R-36j`'s own
    `series_stats` machinery verbatim — median, never mean, same
    reasoning, including `R-36k`'s (RW-24) nearest-rank-p50 rule for the
    three byte-valued series: `run-gate.footprint.json` is the TRACKED
    file `R-36k`'s own rationale names, so a `.5`-byte value here would be
    a false measurement committed to git, not merely a transient one.
  - **`R-44b` `--write`.** Writes next to the EFFECTIVE project's
    `run-gate.toml` (temp file + `os.replace`, sorted keys, `indent=2`,
    trailing newline — `_write_json_atomic`'s exact pattern, reused, not
    re-implemented). REFUSES (exit 2) when no lane in the (possibly
    LANE-filtered) selection has an eligible profiled run, naming why.
    REFUSES (exit 2) when combined with a LANE filter — a partial write
    would silently drop every other lane's distilled data from the file on
    disk; query one lane's numbers without `--write` instead. Unlike
    `history`, `footprint` ALWAYS resolves the judged worktree (never
    `history`'s "stay git-free when unflagged") — a manifest's
    `from_commit` is meaningless without one.
  - **`R-44c` `doctor` staleness and drift.** `[footprint] tolerance_pct`
    (int, default 25) and `max_age_days` (int, default 30) — the SAME
    whole-table shadowing (`R-09`) `[history]`/`[profile]` already use. No
    manifest → one INFO line naming `footprint --write`. A manifest exists
    → per lane, WARN when the LIVE history's median peak differs from the
    manifest's own by more than `tolerance_pct`; one WARN when
    `distilled_at` is older than `max_age_days`. Neither ever FAILS
    doctor — a stale or drifted manifest is a fact to re-measure, not a
    defect to block on.
  - **`R-44d` The run path reads the manifest.** When one exists and names
    the invoked lane, `profile_meta()`'s `expected` field (contract Sec 2.2
    `--meta`) is filled with the contract's five-key object
    (`memory_peak_median_bytes`, `hot_set_p90_bytes`, `cpu_cores_avg`,
    `duration_median_s`, each `int|float|null`, built from the manifest
    lane entry's `memory_peak_bytes.median`/`hot_set_bytes.p90_median`/
    `cpu_cores.avg_median`/`duration_s.median`; `source`, `str|null`, B5
    round-2 review RW-51/contract Sec 3a — the manifest lane's own
    `source`, or, when a manifest entry predates that key, the value its
    `method`/`scope` pair already pins down per Sec 3's `source =
    "memory.peak" | "sampled-max"` rule and Sec 3a's `"rusage-maxrss"`,
    else `null`) — `null` (the whole field, not a key inside it) otherwise:
    no manifest, or the lane is not in it yet (B2, round-1 review: a bare
    scalar here violated contract Sec 2.2, which requires `null` or the
    object, never a number). The footprint disclosure line's `| manifest
    <n> MiB` tail reads a DIFFERENT, independent scalar lookup
    (`footprint_manifest_lane_peak_median`) — the two are not the same
    call.
  - **`R-44e` The disclosure line** (contract Sec 4.6, exact shape):
    `run-gate: footprint <lane>: peak <n> MiB[ (+<n> MiB over baseline)],
    p90 <n> MiB, <c> cores avg, <s> s stalled on memory (full)[, hot-set
    p90 <n> MiB]; history median peak <n> MiB (<k> runs)[ | manifest <n>
    MiB]` — printed once per lane invocation in the SAME `finally` as
    `finish_lane_profiling`, a no-op when this invocation recorded no
    `resources` at all (disabled, or a profile error the warning line
    already named). `<s> s stalled on memory (full)` reads
    `resources.host.memory_full_stall_seconds` — the SAME field
    `R-36j`'s series feeds, deliberately NOT `resources.pressure.*`
    (session-scoped, a different field): one name, one source, in one
    sentence, or the two stall numbers in it would silently describe
    different things. `history median peak` and its run count are read
    from the STANDING history BEFORE this run's own flush — a comparison
    ("this run measured X; the trend has been Y"), not this run's own
    number folded into itself.

- `R-45` **Narrow container mounts (RG-86, package RG-NARROW).** `R-15`'s
  "the repo dual-mounted" is superseded: every container run-gate itself
  creates (ephemeral lanes and ephemeral probes, one shared mount set)
  mounts ONLY what the judged tree needs. Isolation comes from mounting
  less, never from masking named files; run-gate has no knowledge of any
  project's secret files.
  - **`R-45a` Linked worktree.** Mounted, each at its physical AND
    namespace path (`R-23` applies, with sub-paths of the aliased root taking
    the same namespace prefix): the judged worktree (all of its own files,
    git-ignored ones included) and the git common directory READ-WRITE
    (assay's repository snapshot runs `git worktree add`; the per-worktree
    admin dir lies inside it). For assay lanes whose environment declares
    no `state_root`, `<repo>/.run-gate` is also mounted (created when
    absent), because the durable resume state lives in the main checkout.
    `RUN_GATE_EXTRA_MOUNTS` (`R-14b`) is unchanged. NOT mounted: the main
    checkout, every other worktree, every ignored file outside the judged
    worktree.
  - **`R-45b` Credential-free git config.** `<common>/config` and any
    `config.worktree` (common and per-worktree admin) are overlaid
    READ-ONLY with a per-run copy re-rendered from `git config --file X
    --list -z`, kept in a private 0700 directory outside every mount
    (system temp; `<repo>/.run-gate` only when system temp has no host
    path), removed at process exit. Every file named `config` or
    `config.worktree` at ANY depth under `<common>/modules` (submodule
    repositories are named by path: `modules/libs/a/config`, nested
    `modules/libs/a/modules/b/config`; the `objects`/`refs`/`logs`/`hooks`/
    `info` dirs of a git dir are not descended) and every existing sibling
    `<common>/worktrees/*/config.worktree` (at most 256 files in all, see
    `R-45e`) gets the same sanitized overlay. Removed: URL userinfo in keys and
    values (http/https/ftp/ftps and any `<x>+http(s)` scheme such as
    `git+https`: any userinfo; other schemes only `user:pass@`),
    `credential.*`, `*.extraheader`, `*.cookiefile`, `core.askpass`,
    `core.sshCommand`, `include.*`/`includeIf.*`, the whole `sendemail.*`
    and `imap.*` sections, any key whose last segment ENDS with
    pass/passwd/password/token/secret/apikey/api-key/api_key
    (case-insensitive: `smtppass`, `oauth-token`), and
    `url.*.(push)insteadOf` whose base or value embeds credentials. A
    missing common config or an unreadable one is an infrastructure error,
    never an unsanitized mount.
  - **`R-45c` Plain (main) checkout.** An ephemeral lane or probe on a
    plain checkout is REFUSED (exit 2) naming `--allow-main-checkout` and
    `RUN_GATE_ALLOW_MAIN_CHECKOUT`. With either set (`1`/`true`/`yes`; the
    flag sets the env var for the whole process) the whole checkout is
    mounted as before, a WARN says every git-ignored file is visible (once
    per tree), and the `R-45b` overlay still applies.
  - **`R-45d` Out of scope.** `mode = "exec"` lanes and probes (containers
    owned by ciu or the project's stack) compute no run-gate mounts and are
    never refused.
  - **`R-45e` Sibling admin dirs are read-only and VISIBLE (prune/gc
    hazard).** The common directory is read-write, so an in-container `git
    worktree prune` would delete, ON THE HOST, the admin dirs of every
    worktree whose path is not mounted, and a `git gc --prune=now` that
    cannot see a sibling's `HEAD` and `index` deletes the objects only those
    reference (round 3 hid the siblings behind an empty directory and lost
    data that way; `git branch -D` of a sibling's checked-out branch also
    succeeded). `<common>/worktrees` is therefore mounted READ-ONLY with its
    REAL contents, at both mount paths, and the judged worktree's OWN admin
    dir `<common>/worktrees/<own>` is mounted READ-WRITE on top of it (a
    nested bind mount): two mounts however many siblings exist. For a plain
    checkout the whole `worktrees/` dir is read-only; with no `worktrees/`
    dir there is no such mount. Effects: `prune` fails (EROFS); `gc` sees
    every sibling's `HEAD`/`index`; `branch -D` of a sibling's branch is
    refused as on the host; the judged worktree's own status/log/commit
    work. Consequence: `git worktree add` from inside the container cannot
    create a NEW admin dir (EROFS); assay's snapshot uses `clone
    --no-local` and is unaffected. A sibling `config.worktree` that exists
    gets the `R-45b` sanitized read-only overlay; module plus sibling
    config files are capped at 256 (infrastructure error beyond).
  - **`R-45f` Host Git hooks and info metadata are not writable in a lane.**
    For linked and opted-in plain-checkout ephemeral runs, `<common>/hooks`
    MUST be a real directory and is overlaid at both mount paths by a private,
    empty directory mounted READ-ONLY. `<common>/info` MUST also be a real
    directory and is mounted READ-ONLY with its real contents. Missing,
    symlinked, or non-directory paths are infrastructure errors before lane
    launch. The common Git directory remains read-write for the behaviors in
    `R-45a`, but a tester cannot plant a common `post-commit` hook for later
    host Git commands or change host `info/exclude`. The registered real-container
    oracle plants a host hook, attempts both in-container writes, verifies both
    are refused, and then verifies a host commit did not execute the hook.

- `R-46` **Private-namespace Assay R2 resource observer (RG-89).**
  `resource_observer = "cgprofile"` is an optional, closed lane key. It is
  legal only when `kind = "assay"` or `kind = "command"` and the lane's
  resolved environment has `mode = "ephemeral"`. The lane declaration
  is the opt-in; command wrappers that launch Assay R2 must preserve the
  inherited endpoint variable for that process. The endpoint remains a
  read-only query bound to the command's own peer. Before launching the lane,
  Run-Gate queries the daemon's control version response and requires observer
  contract 2, the path advertised by `CGPROFILE_OBSERVER_SOCKET`, and
  `listening = true`. Before building Docker argv, Run-Gate lstats the
  directory containing that endpoint as a `root:root`
  directory with no group or world write access and group search permission.
  The directory GID must be 0 but does not grant socket access or need to match
  the socket GID. The read-only mount lets this metadata
  check run in the devcontainer without adding the observer GID. Its socket
  must be root-owned,
  group-connectable, and grant no access to other users. Its GID must be non-zero
  and differ from the host Docker GID and the control socket GID. The host Docker
  GID is `$RUN_GATE_HOST_DOCKER_GID` (the explicit strict non-root decimal
  override) when set, else `$MDT_HOST_DOCKER_GID` (the strict numeric value
  supplied by the host launcher). The Docker API socket and the cockpit's group
  database are never used to infer it; the socket's owning GID can belong to a
  proxy or relay instead of the host Docker group. If neither variable is set,
  preflight refuses and names both variables, states that the host launcher
  publishes the value as `$MDT_HOST_DOCKER_GID` (the other variable is the
  explicit override) and that it cannot be derived from inside the
  container, without presenting "set the variable" as something a cockpit
  operator can do (RG-283; the profiling warning appends what degrades,
  "basic in-lane sampling only"); a malformed selected value names
  the variable that failed validation. Collision messages print both GIDs and
  the source. Before every
  control-socket connection Run-Gate checks that its GID is non-zero and differs
  from the host Docker GID, and that the process has the control GID in its
  effective GID or supplementary groups; UID 0 is accepted because the tester
  runner uses `--user 0:0`. A missing group reports `cgprofile-control` and
  tells the user
  to recreate the devcontainer with its `--group-add`. The control socket GID
  is never added to a lane container. Missing or unsafe
  state is infrastructure ERROR; Docker must not invent a bind source. The
  lane must declare `resources.memory` and positive-integer `resources.pids`,
  which become `--memory` and `--pids-limit`; observer lanes refuse
  `RUN_GATE_EXTRA_MOUNTS`. The container receives the observer directory via
  a read-only identity bind: source and target are both
  `dirname(CGPROFILE_OBSERVER_SOCKET)`. Run-Gate supplies the observer socket
  GID as a supplementary group and sets `ASSAY_RESOURCE_OBSERVER_SOCKET` to
  the same endpoint value. When an Assay lane or command needs this fact in
  its judge process, its `assay.toml` declares
  `ASSAY_RESOURCE_OBSERVER_SOCKET = "required-env:ASSAY_RESOURCE_OBSERVER_SOCKET"`
  under `[lanes.<lane>.infrastructure]`; this fails by name rather than
  silently dropping an unset value. Run-Gate does not mount the control
  endpoint, grant the Docker socket,
  or change the container's
  private PID/cgroup/network namespaces.
  This release takes both endpoints only from the `CGPROFILE_CONTROL_SOCKET`
  and `CGPROFILE_OBSERVER_SOCKET` environment variables. A host or session
  that does not deliver the variables a lane needs fails preflight naming the
  variable, with the remedy to check it, run `cgprofiled doctor`, and repair the
  host endpoints record; there is no built-in path to fall back to.
  - The observer listener belongs to the existing cgprofile daemon and accepts
    exactly one `resource-limits` request with a positive native thread ID.
    It has no `start`, `stop`, `place`, or other control verbs. The daemon
    binds the request to `SO_PEERCRED`, proves the requested native TID maps
    to a live thread of that peer, proves all peer threads share cgroup and
    credentials, and refuses capability/DAC states that could migrate the
    peer into an unsampled cgroup. The request cannot name a PID, path, or
    slice. The service maps the private-namespace cgroup path through its
    mountinfo-verified full-root cgroup2 mount and returns only that peer
    cgroup's ancestry beneath the configured gates slice—never PIDs,
    processes, or sibling cgroup data.
  - Assay first uses its already-validated local cgroup view. It calls the
    configured observer only for the specific hidden-ancestor refusal; other
    local errors do not trigger fallback. It validates the response schema,
    thread identity, full leaf-to-root ancestry, mount IDs, limits, and event
    counters before using the sample. Per-path deltas remain internal to
    Assay: an event at a shared ancestor without a matching candidate-leaf
    delta is an infrastructure error with no candidate bucket. Only a
    candidate-attributable resource event may classify a started candidate as
    `crashed`; a resource event never certifies `killed` or `survived`.
  - This is a read-only observation seam in the existing daemon, not a host
    broker, placement authority, or namespace-sharing shortcut. The separate
    socket is required because a read-only filesystem bind does not restrict
    the verbs accepted by a Unix socket protocol.

- `R-53` **Native R2 worker selection (PR3).** A native R2 Assay lane may
  declare `jobs = N|"auto"`; the CLI `--jobs N|auto` overrides TOML. An
  omitted value leaves Assay's serial default unchanged. Run-Gate forwards
  `--jobs` only when the inventory's `assay_version` is a comparable release
  at or above 11.0.0. Auto and explicit one-worker requests use the serial
  default without a flag for older or unknown versions; an explicit count
  above one refuses with the required Assay floor. The inventory's native
  mutation `jobs_max` is a hard upper bound.
  - Auto selects
    `max(1, min(jobs_max, floor(cpu_cap * r2_oversubscribe),
    floor(memory_budget / candidate_RSS_p95), candidates_remaining))`
    (RG-266). `r2_oversubscribe` is a `[resources]` setting (any scope,
    decimal string `"1.0"`..`"4.0"`, default `"1.0"`; `"1.5"` is the
    recommended opt-in for I/O-heavy suites); memory is never
    oversubscribed. `cpu_cap` may exceed one only when an ephemeral
    lane or environment declares the CPU limit Run-Gate applies to the lane;
    observed affinity alone does not establish an enforced cap. The memory
    budget comes from the enforced lane `resources.memory` on an ephemeral
    container or the target container's observed `memory.max` on `mode =
    "exec"`. Host RAM, parent limits not enforced by the lane, and an
    uncapped probe do not raise auto above one. If either cap needed for
    parallel selection is absent, auto selects one worker.
  - Candidate RSS is the nearest-rank p95 of valid candidate peak RSS samples
    from Run-Gate history, falling back to Assay progress. A lane's declared
    `resources.candidate_ram` floors measured p95; with no history, the
    declaration alone is used. With neither history nor declaration, the
    estimate is 1 GiB per candidate. Run-Gate prints the selected estimate's
    source (`declared`, `measured p95`, or `default`) in the INFO line and
    stores it with the selected count in run evidence/history. The closeout
    stores p95 and sample count for a later selection.
  - Parallel selection also requires a Cowtree-confirmed btrfs cheap-clone
    workspace. Auto clamps to one if it cannot confirm the workspace;
    explicit counts above one refuse. `--dry-run` may perform the capacity and
    Cowtree probes for an auto request, but does not start the judged lane.

- `R-53a` **Flexible native R2 campaigns (RG-265).** `--shard K/N`,
  `--merge-shards N`, `--carry-over DIR` + `--carry-over-reason TEXT`,
  `--merge-state DIR`, `--only-candidates FILE` and `--exclude-candidates
  FILE` apply only to a `kind = "assay"` lane whose inventory reports native
  R2, never to a query verb.
  - Judge floor: the inventory's `assay_version` must meet 12.2.0 (a
    development build of 12.2.0 itself, an unknown or unparsable version
    refuse with a named judge-floor error before admission). The lane script
    also checks `assay run --help` for `--merge-shard-store` (defence in
    depth).
  - `--shard K/N` runs instance `<lane>.shard<K>of<N>` with its own
    in-flight record, container name and labels, history key, artifacts
    `.assay/{verdict,progress}-<assay_lane>.<lane>.shard<K>of<N>.*` and store
    `.run-gate/assay-shards/<project>/<lane>/<assay_lane>/<K>of<N>`; it
    reads the main store through Assay `--merge-state`. It refuses a lane in
    a `mode = "exec"` environment or with `resources.shared` (they would
    serialize), and, for an ephemeral environment, an image absent from the
    host.
  - `--merge-shards N` requires every store `0..N-1` to exist before
    admission (a host-visible state root) or before Assay starts (a
    container `state_root`), never creates one, and passes each as Assay's
    STRICT `--merge-shard-store`, which refuses absent, duplicate,
    foreign-judge, changed-plan, incomplete or polluted stores.
  - Every flexible run is recorded `selective` with an `r2_flex` block.

- `R-53b` **Assay flags after `--` for an assay lane (RG-297, T12).** Each
  tool validates only its own rules: Assay owns the semantics of its
  mutation-store flags, so Run-Gate forwards an assay lane's `--` arguments
  OPAQUELY, in order and verbatim (`--flag VALUE` and `--flag=VALUE` alike),
  appended after its own constructed argv. Run-Gate checks only:
  - its **own** flags may never be forwarded: `--state-dir`, `--progress`,
    `--progress-heartbeat`, `--verdict-json`, `--file` and `--request-base`
    are injected by Run-Gate, `--jobs`, `--shard` and `--merge-shards` are
    Run-Gate's own (give them before `--`). Nor may a forwarded flag
    DUPLICATE a name this same invocation's own options already put on the
    judge's argv (`--rejudge-outcome`, `--carry-over`, `--merge-state`,
    `--merge-shard-store` from `--merge-shards`, and so on) -- refused with
    its own line, `<flag> is already set by a Run-Gate option in this
    invocation; drop it after '--'` (the flag is already before it, so the
    remedy is to delete the copy) -- because a second copy would be last-wins
    at the judge (replace-valued) or silently additive (append-valued), so
    the run would be one Run-Gate never recorded. A bare token is legal only
    as the value of the preceding flag;
  - **mount visibility**: the value of `--merge-state`, `--merge-shard-store`,
    `--merge-manifest`, `--carry-over`, `--carry-forward`, `--reuse-from`,
    `--only-candidates`, `--exclude-candidates` or `--candidates-file` is
    made absolute -- a RELATIVE value against the project directory the lane
    runs in, which is the directory the judge resolves it against, never the
    invoking cwd -- and must resolve under the checkout or the judged
    worktree (Run-Gate adds no mount for it). A `--merge-manifest FILE` is
    checked on its PARENT DIRECTORY, because the stores it names resolve
    relative to the file. Run-Gate never opens, parses or checks the
    manifest: an absent or inconsistent manifest is Assay's refusal, passed
    through unreworded;
  - a **capability probe**, only when arguments were forwarded: the lane
    runs `<judge> capabilities --json` and Run-Gate reads exactly `schema`
    (must be `assay-capabilities/2`; an unknown schema, unparseable output or
    a non-zero exit is a refusal) and `commands.run` (every forwarded long
    flag must appear there, compared by EXACT name -- the token's text before
    its first `=`, so `--merge-manifest` and `--merge-manifest-x` are
    different flags -- else `this judge does not support <flag> (assay
    capabilities)`). The forward floor is `assay >= 12.3.0` (`R-53b`,
    RG-318), read from the inventory version before a container starts, and
    its refusal names the remedy (`update the checkout, or re-pin the judge
    to >= 12.3.0`); a judge whose inventory cannot be read AT ALL is refused
    there too, before a container starts, with its own line (`arguments after
    '--' for lane 'x' need an inventory proving the judge accepts them
    (assay >= 12.3.0, RG-318): <why>. Update the checkout, or re-pin the judge
    to >= 12.3.0`), because the version floor itself is
    only answerable from a readable inventory. The probe stays the CHECK
    above that floor. A judge that refuses `capabilities` itself keeps its
    own line, unreworded: no degraded mode, no fallback to the `run --help`
    probe, which stays for Run-Gate's OWN flags. The probe runs after the
    lane's setup steps and before `run`, in the same environment and with the
    same judge command.
  - A forwarded-token run is recorded `selective` with an `assay_forward`
    token list, so it never certifies the whole lane's duration.
  - `--rejudge-contaminated` forces its own selection and refuses `--`
    arguments. Run-Gate's own flags (`--shard K/N`, `--merge-shards N`,
    `--carry-over DIR`, `--merge-state DIR`, `--only-candidates FILE`,
    `--exclude-candidates FILE`, `--reuse-from`, `--rejudge`,
    `--rejudge-outcome`) keep working unchanged; `--carry-over`'s pairing with
    its reason and the existence of a candidate file are Assay's checks.

- `R-54` **xdist workers for command lanes (RG-146, RG-147).** A command
  lane may declare `workers = N|"auto"`, `workers_max` (default 8) and
  `xdist_safe`. Load refuses `workers` without the `{workers}` argv token (and
  the token without `workers`), `workers != 1` without `xdist_safe = true`, a
  count above `workers_max`, and any of the keys on a non-command lane.
  - Run-time refusals: `workers != 1` on an ephemeral lane without enforced
    `resources.memory` and `cpus`, and on a bare-host or exec lane without
    `resource_observer = "cgprofile"`. `{workers}` is substituted in the
    declared argv only; `RUN_GATE_WORKERS` is exported; `--workers N|auto`
    overrides the lane.
  - `auto` is `max(1, min(workers_max, cpu term, memory term, io term, tests
    term))` over the clean per-worker basis of the latest scaling run or the
    last two or more clean passing runs, with `cpu = floor(cpus / max(0.25,
    p50 cpu_seconds / wall))`, `memory = floor((memory x 0.75 - controller RSS
    p95) / worker RSS p95)` (declared `resources.worker_ram` or 1 GiB when no
    p95 exists), `io = floor(io write cap / worker write rate p95)` only with
    an io write cap, `tests = floor(tests_collected / 20)`. No clean profile or
    no caps selects 1 with the reason. An explicit count is honoured and the
    terms it exceeds are listed. The selection and basis are stored as
    `workers`; per-worker distributions as `per_worker`, `controller` and
    `tests_collected`. One history entry is kept per commit, io_sync and worker
    count.
  - A command lane run at N > 1 that exits 1 is re-run once with `{workers}` =
    1 and `PYTEST_ADDOPTS=--lf` (no recheck during measurement steps). If the
    serial run passes, the result is verdict `FAIL`, reason `XDIST_ISOLATION`
    (printed `INCONCLUSIVE/XDIST_ISOLATION`), history outcome `inconclusive`,
    excluded from history; otherwise the original FAIL stands. When this run's
    container is retained (`R-39c`), the serial recheck is SKIPPED with one
    line (`run-gate: xdist recheck SKIPPED: this run's container is KEPT for
    the owning job, ...`) and the verdict stands; an unretained run rechecks
    as before. The serial recheck and the `--xdist-parity`/`--scaling` steps
    run without `--retain-lane-container`, so their events carry no `retain`
    and their containers are removed.
  - `--xdist-parity [--workers k]` and `--scaling N,N,.. [--repeat N:R,*:R]`
    re-dispatch the invocation per worker count with a junit report in
    `PYTEST_ADDOPTS`. Parity stores `.run-gate/xdist-parity/<lane>.json` (config
    digest, k, test count) only when outcomes are identical to N=1; a mismatch
    or missing junit evidence is a `FAIL` with reason `XDIST_ISOLATION` or
    `no-parity-evidence`. Scaling repeats a contaminated step once, then ends
    `FAIL`/`scaling-contaminated`.

- `R-55` **Lane inventory with derived rigor: `--list --json` (RG-d).** A
  separate machine form beside R-01's frozen three-column `--list`. It prints
  one JSON document `{"schema": "run-gate-list/1", "lanes": [...]}`, rows
  sorted by name, canonical (sorted keys, 2-space indent). Each row has
  `name`, `kind`, `environment` (`null` for a sequence), `environments`
  (the lane's environment, or a sequence's transitive set), `assay_lane`
  (`null` unless `kind = "assay"`), `members` (a sequence's direct members in
  order, else `null`), `imported`, and the rigor facts below. Run-gate holds
  no level table and no policy (R-36); a level is READ:
  - `kind = "assay"`: `rigor` and `rigor_reachable` are the judge's own,
    from `assay lanes --json` (sorted, de-duplicated), `rigor_basis`
    `assay-declared`. One probe serves every lane of the same environment and
    judge identity. A probe that cannot be answered, or a lane the judge does
    not declare, gives `rigor: null`, `rigor_reachable: null`, `rigor_basis`
    `unavailable` and a `rigor_reason`; never an empty list.
  - `kind = "command"`: `rigor` is `["R0"]`, `rigor_basis`
    `declared-not-judged`, `rigor_reachable` `null`, whatever the argv runs
    (an `assay run` inside a command lane is not inferred to be judged).
  - `kind = "sequence"`: `rigor` is `["R0"]`, `rigor_basis` `sequence`; its
    members' levels are on the members' rows.
  `--json` with `--list` resolves an `[assay.import]` inventory (the derived
  levels of an imported lane are a judge fact) and so, unlike plain `--list`,
  needs the judge reachable for assay lanes and imports. `--worktree` selects
  the tree the judge is asked about. Every other verb still refuses `--json`
  by name.
- `R-56` **One uid owns the checkout, the CoW root and the lane user
  (RG-150).** Before an ephemeral lane starts — ahead of admission, locks and
  the runner — Run-Gate compares the lane user's numeric uid with the owner
  of the checkout and, when the lane's `[resources.cowtree] mode` is `auto`
  and `MDT_COW_ROOT` is set, the owner of that root. A disagreement is
  NOT_RUN 3 with the closed reason `environment-mismatch` and ONE line naming
  every disagreeing owner, the uid the lane would run as, and the
  CONSUMERS.md section that explains the one-uid layout. The lane uid is
  READ, never assumed: a declared `[environments.<n>] user`'s numeric head,
  else the selected image's own `Config.User` from `docker image inspect`.
  A uid of 0 is NOT a lane fact to compare, whether it is declared
  (`user = "0"`, `"0:0"`, or an `invoker` that resolves to root) or read
  from the image: a CI-as-root or rootless-userns lane runs as uid 0, which
  maps onto the HOST owner, so "the lane uid disagrees with the tree owner"
  is the normal shape there rather than a defect. When no numeric
  non-root uid can be established — root, a named user, an image that is
  not inspectable locally, no docker — the check asserts nothing, because
  an invented uid would either refuse a healthy estate or certify a broken
  one. `mode = "host"` and `mode = "exec"` lanes declare no lane user and
  are unaffected.
- `R-57` **A provided judge is named, recorded and proven (RG-285).** A lane
  that declares `judge` (R-08f) carries a `judge` object in its run record
  and therefore in `<project>/.run-gate/history.json`'s `latest` entry:
  `provided_by` (`"run-gate"`), `name`, `commit` (the judged worktree's
  HEAD — what the read-only mount contained), `version`
  (`git describe --tags --long --match 'assay-v*'`, or `null` with
  `version_source` stating that no such tag is reachable), `dirty`
  (`git status --porcelain --ignored=traditional` scoped to the judge trees, with
  untracked and ignored files shown regardless of the repository's own
  `status.showUntrackedFiles` setting, and regenerated bytecode caches
  (`**/__pycache__/**`, `**/*.pyc`) EXCLUDED — measured: `--ignored=matching`
  answers an ignored directory as one `!! <dir>/` entry that no pathspec
  exclude can remove, so a worktree where the judge ran on the host reported
  DIRTY on every lane; `null` when Git could not answer, never
  folded into "clean"), `dirty_source` (the command that answered — the full
  one, excludes included — or which failure produced `null`), `source`,
  `pythonpath` and `mounts`. The same
  identity is disclosed on stdout before the lane starts, and the lane's own
  script repeats it, so a dry run, a live run and a re-attached run cannot
  describe two different judges. Every disclosure line of this identity —
  the judge line, each of its two warnings, and the SEQUENCE's per-member
  line — is FLUSHED as it is written, because Run-Gate's stdout is a pipe
  whenever a caller consumes it live and a pipe is block buffered: unflushed,
  the line naming the judge can reach the operator after the container output
  it is supposed to precede. The dirt question is answered from the BYTES of
  `git status` (only "did it report anything" is asked), so a repository with
  `core.quotepath=false` and a non-UTF-8 path inside a judge tree still yields
  a stated answer instead of a decode error, and a `git describe` whose tag
  name is not valid UTF-8 yields `version: null` with that reason rather than
  an exception. It is re-derived at the CONTAINER's own start
  and the difference is disclosed when the preflight's snapshot no longer
  matches what the mount will hold; the inflight record carries the identity,
  so a re-attached or collected run reports the judge it was STARTED with and
  never today's worktree. Lanes without the key record no such field, in the
  run record or in the inflight record (the key is absent, not `null`).
  `kind = "assay"` lanes keep their own `judge_provenance` unchanged; this
  rule adds no second parser of Assay's verdict. The exit code a provided
  judge's own in-lane refusal ends on is RESERVED: Run-Gate maps it to
  `ERROR` (reason `judge-not-provided`) BEFORE consulting the lane's
  `exit_map`, so a refusal can never be reported as PASS or as a lane failure,
  and a judge lane that tries to remap that code is refused at load.

## 6. Non-goals (unchanged from CONSUMERS)

No second parser of run-gate documents (`run-gate.toml` and
`run-gate.root.toml`); no judgment policy here (assay owns floors/R-levels/
verdict meaning); no non-stdlib imports; no silent defaults for environment
facts; no test definitions in consumer configs — the SSOT is the applicable
run-gate document; release policy stays with the consumer (cmru/nyxloom).

## 7. Distribution — installed wheel only (`R-31`, RG-94)

Run-Gate is shipped and invoked as an installed wheel. The public command is
`run-gate`; consumers run it from the project directory containing
`run-gate.toml`. The package version from installed wheel metadata is the
compatibility identity: tagged releases use SemVer (`run-gate-vX.Y.Z`), and
`run-gate --version` reports that value. Development wheels may report the
PEP 440 version setuptools-scm derives from the same SemVer tag.

Copied source files, source-tree execution, consumer symlinks, and zero-install
operation are unsupported and are removed by the migration. A missing or
invalid installed version is an error; no source revision fallback is allowed.
Historical persisted `revision` fields remain only as provenance for existing
records and schemas. They are not a compatibility floor, and consumers decide
whether to upgrade by comparing the installed SemVer with the version they
require.

## 8. Controller amendments (this session, 2026-08-22)

- **A1 — adoption scope:** first consumer is **nyxloom** (command-kind lane);
  ciu adoption is DEFERRED (ciu under parallel development; its tree is
  off-limits this package). The assay-kind path ships construction-tested
  (fake-docker pins) with live proof deferred to ciu's adoption.
- **A2 — central defaults:** shared environment facts live ONCE in a
  repo-root `run-gate.root.toml` (vbpub root); projects inherit by the §1
  discovery rule; lanes override per-lane (`memory`). The root tester
  environment binds `cgroup_slice_env` to the host-provided gates variable;
  no per-project hardcoded slice names.
- **A3 — slice policy:** `$CGROUP_PARENT_DEV_GATES` is the repository's
  central host binding for dev gates. `nyxloom-gates.slice` was intended for a
  FUTURE prod instance outside this repo. A literal `cgroup_slice` remains
  available only for a genuine per-environment policy override.

## 9. Open items (explicitly OUT of this package)

Docker-probe slice verification where systemd is unreachable (cmru
tester-gate precedent); budget enforcement; async long lanes (assay B009);
dstdns adoption (timed per D-111); ciu adoption + live assay proof (A1).
