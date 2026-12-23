# Changelog

All notable changes to debian-install-v2 are recorded here.

## [Unreleased]

### Fixed (installed swap activates after boot; the memory floor reaches /usr before local-fs)
- 2026-12-22: the customScript completion marker moved from
  `<state_dir>/customscript_done` to the fixed
  `/var/lib/vbpub/customscript-complete` path. The launcher now receives
  `state_dir` explicitly and derives `stage1_done`, `state.json`, `stage2_done`,
  and `stage2_installer_complete` from it. A btrfs rollback that replaces an
  `@os-*` state no longer changes the marker's path, content, or meaning.
- 2026-12-22: `materialize_customscript_attempt()` now replaces the unique
  executable `attempt_token` assignment by its AST source range instead of a
  string search. A comment containing identical assignment text can no longer
  make the rewrite target the wrong text. The function re-parses the rewritten
  customScript and refuses to return unless its contract reports the requested
  attempt token.
- 2026-12-22: `build_customscript_bundle` advertises the fixed
  `/var/lib/vbpub/customscript-complete` path as `completionMarker` and emits
  an all-zero 32-hex `attemptToken` replacement anchor. A consumer must
  materialize one fresh token immediately before each submission; the generated
  launcher refuses the unmaterialized anchor. Reusing a saved bundle now
  produces a different token on every launch, and a round-7 bundle's random
  token is treated as an anchor by the new materializer and consumer; its
  two-assignment launcher derives the state directory from `dirname(marker)`,
  exactly as round 7 did. The
  generated customScript's outermost launcher clears stale evidence before the
  download and writes the materialized attempt token into the marker only after
  the bootstrap exits successfully. The launcher clears stale
  stage-one resume evidence only for installer-accepted, unfinished state;
  completed-install markers or state and every manifest `StateStore` refuses
  preserve it. A consumer must reject a marker carrying a foreign attempt token.
  The
  separate in-guest `<state_dir>/stage1_done` remains the stage-two unit's
  resume condition and is written after stage-one setup and configured reboot
  handling succeed. Neither marker proves stage two completed. Consumers must
  treat `stage2_installer_complete` as the installer-only stage-two truth.
- The swap-activation unit and the `/usr/lib/vbpub/vbpub-min-free-floor`
  relocation apply to a fresh install or an unfinished resume. A host whose
  stage two has already completed must be reinstalled to receive them; the
  completed-install refusal remains in place to stop a replayed cloud-init
  seed from re-partitioning a live host.
- A clean stage-two install rebooted with four correct 1 GiB `FSTYPE=swap`
  PARTUUID partitions, all four `/dev/disk/by-partuuid/...` links present,
  and all four rows in `/etc/fstab`, but `swapon --show` and `/proc/swaps`
  empty. Starting one generated
  `/dev/disk/by-partuuid/<id>.swap` also failed while its `.device` job was
  the dependency; `swapon -a` immediately activated all four with
  `PRIO=10`. The installed configuration was therefore proven good and only
  the generated boot path was defective.
- The reported 13 ms failure was measured originally at
  `20:01:24.549835` ("Expecting device") to `20:01:24.562218` ("Job start
  timed out"). A reconstructed boot did not reproduce a zero budget: the
  generated device unit reported `JobTimeoutUSec=infinity
  JobRunningTimeoutUSec=5s`; "Expecting device" was logged at monotonic
  `18.960975`, the four job timeouts followed from `21.248972` through
  `21.279443`, and `swap.target` was still reached at `21.287517`. This
  refutes the narrower hypothesis that the whole budget was spent before
  "Expecting device"; the measured defect is the generated swap/device job's
  short running timeout and ordering, which allows zero-swap boots whether
  the remaining budget is 13 ms or 2.3 s.
- Installer fstab rows now use `nofail,noauto` and no longer carry
  `x-systemd.device-timeout=5s`. `noauto` prevents systemd-fstab-generator
  from enqueueing those generated swap jobs at all. The new
  `/usr/lib/vbpub/vbpub-swap-activate` runs through
  `vbpub-swap-activate.service` before `swap.target`, waits for every named
  fstab source, activates it with the row's priority and discard policy,
  verifies `/proc/swaps` through `swapon --show`, and exits non-zero naming
  the absent or still-inactive source. The unit is `RequiredBy=swap.target`;
  zero swap therefore makes `swap.target` dependency-failed rather than
  looking healthy.
- **Boot proof (2026-12-15, `OVERALL PASS`): a real install from this tree,
  booted from disk, came up with all four swap partitions ACTIVE — the
  installer's own artefacts (`vbpub-swap-activate.service` enabled via
  `swap.target.requires/`, the executable at the relocated `/usr/lib/vbpub/`),
  both units `Result=success ExecMainStatus=0`, four `noauto` fstab rows, and
  `swap.target` active. Reaching it needed a 20 GiB base disk (the stock cloud
  image is 3 GiB with a 1919 MiB root, below the 10 GiB `preserve_root_size_gb`
  floor) and `run_cpu_benchmark: false`, because the default benchmark runs
  Geekbench under emulation and holds stage two open for tens of minutes.
  *Measured precision: on that boot the kernel adds the swaps at 33–35 s and the
  unit starts ~3 min later and VERIFIES them — `noauto` is what lets the fstab
  rows activate promptly instead of the generated jobs expiring during
  coldplug. The unit is the loud-failure path, not the first activator.*
- `vbpub-min-free-floor.service` failed `203/EXEC` at monotonic
  `18.977072` because its script was under `/usr/local`, a separate btrfs
  subvolume in this layout. `usr-local.mount` became active at `27.199456`
  and `local-fs.target` at `28.251538`, after the unit needed the file.
  Keeping `DefaultDependencies=no` and `Before=sysinit.target` is intentional
  for the memory floor; adding `After=local-fs.target` would create an
  impossible ordering. The executable now lives on the root subvolume at
  `/usr/lib/vbpub/vbpub-min-free-floor`, and an old `/usr/local/sbin` copy is
  removed when present. The fixed boot ran it successfully at monotonic
  `19.689432`, before `/usr/local` mounted at `25.400530`.

### Added (`tmp_size_gib`: an explicit /tmp tmpfs ceiling)
- New optional config key `tmp_size_gib` (1–1024 GiB, or `null` for the
  derived default). The installer writes a `tmp.mount` drop-in
  (`/etc/systemd/system/tmp.mount.d/90-vbpub-tmp-size.conf`, step `tmp_size`)
  that restates the stock options beside an explicit `size=`, and remounts the
  live `/tmp` in the same stage-two run when a positive whole-GiB RAM cap
  exists. This replaces Debian's inherited
  `size=50%` (half of RAM) default: a real fill of that tmpfs once left 0 bytes
  free and every `docker exec` failed with a misleading "container is not
  running" error. Unset means half the effective swap total (reusing
  `_effective_swap_total_gb()`), or the documented 2 GiB fallback when
  `swap_policy` is `off`. `size=0` and omitting `size` were rejected (unbounded
  thrash / the same 50 % default); rationale in
  `docs/DESIGN-GUIDE.md` "The /tmp tmpfs ceiling". Before reporting success,
  the step asks the manager for `tmp.mount`'s `DropInPaths`, `FragmentPath` and
  `LoadState`, reads every loaded drop-in except its own, warns on another
  `Options=` assignment or an indeterminate effective set, and reads findmnt's
  `OPTIONS` stdout without merging diagnostic stderr.

### Fixed
- A plan that would require shrinking a btrfs root is refused before any ext-only probe. A fixed
  root target is classified as plan-caused directly; other root kinds are classified by
  re-planning the same pool without tail swap. A fixed-root raise is re-planned against the
  actual installed pool; only success makes "raise partitioning.root" actionable. When the
  installed geometry rejects it, the message reports that failure and names a proven swap
  reduction, the applicable data/reserve allocation, or a larger disk. The swap-less plan remains
  the diagnostic that shows the plan, not the disk, caused the shrink. A swap shrink names
  `swap_policy: "off"` when the legal 1 GiB minimum still shrinks. Percentage-root remedies
  now search a bounded joint space of same-change alternatives against the actual installed pool.
  The proof predicate is `plan_pool(...).root_size >= current_sectors`; growing past the planned
  size is not enough when that plan would shrink the installed root. The search tests every integer
  root basis point above the configured percentage (at most 10,000 values), paired with the
  competing dials: the first eight percentage data volumes individually and then a joint reduction
  across all percentage volumes, or the LVM `pv_size`; for LVM it also tests `vg_free_gib = 0` and
  every non-star LV lowered to the supported minimum, alone and together with the free-space
  reduction. The joint partition distribution derives each volume's minimum from the actual pool
  and that partition's filesystem minimum, then spreads the reduction in proportion to the volume's
  remaining headroom. It does not spend the whole edit on the first volume or leave one volume at or
  below its floor while another still has usable slack. The first-eight cap bounds repeated one-dial
  probes; it is safe because the all-volume joint candidate considers every percentage volume and
  covers a one-dial edit on any later volume as a special case. A fixed reserve is no longer
  considered only as a separate fallback: when `reserve_gb` is nonzero, the search also tests its
  zero-reserve candidates jointly with the root and data dials, and reuses the all-volume joint
  candidate instead of repeating the capped one-dial probes under zero reserve. A root-unchanged
  reserve-only witness remains the last fallback after those joint candidates fail. An LVM candidate
  must pass `plan_pool` and also
  `plan_lvs` with the PV's estimated VG extents. The `lvm-volume-sizes` candidate carries the same
  reduced LV sizes that `plan_lvs` validates: fixed-GiB LVs are lowered to 1 GiB and percentage LVs
  to the planner's 64 MiB extent minimum. Root-raise advice is rendered from the accepted candidate,
  and every LVM sentence names every edit that candidate makes, including a percentage `pv_size`
  reduction alongside the LV-size and/or `vg_free_gib` reduction. The whole search runs only on the
  refusal path. The bound follows from the grid, not from one representative shape. The LVM branch
  has at most eight candidate families per root basis point: `pv_size`, `vg_free_gib = 0`, LV-size
  reduction, and LV-size plus free-space reduction, each also tried under zero reserve when the
  configured reserve is nonzero. A percentage root leaves at most 9,999 basis points above its
  configured value, and exhaustion adds one final reserve-only probe, so the executable upper bound
  is `8 * 9,999 + 1 = 79,993` calls. The 79,993-call policy is attained by a 20,000 GiB disk with
  `root_start=2048`, `preserve_root_size_gb=1`, `root="0.01%"`, `reserve_gb=1`, LVM
  `pv_size="99.99%"`, `vg_free_gib=1`, and 12 volumes: one 1 GiB ext4 LV, ten `"8%"` `fs: none`
  LVs, and one `"*"` ext4 LV, against planned `root_size=4,192,256`. At
  `current_sectors=41,938,841,600`, the search reaches an accepted witness on call 79,991; at
  `current_sectors=41,938,841,601`, all 79,992 generated candidates fail and the final probe raises
  the total to 79,993 calls. With `preserve_root_size_gb=4`, the minimum legal root is `"0.03%"`,
  leaving 9,997 basis points; the attaining shape changes `pv_size` to `"99.97%"`, reaches an
  accepted witness at `current_sectors=41,938,841,600` on call 79,975, and exhausts all 79,976
  candidates plus the final probe at `current_sectors=41,938,841,601`, for
  `8 * 9,997 + 1 = 79,977` calls. The 4 GiB-floor shape plans `root_size=12,580,864`; the
  1 GiB-floor shape plans `root_size=4,192,256`. The earlier 20,000 GiB disk with
  `preserve_root_size_gb=4`, `root="1%"`, and `pv_size="99%"` is the non-maximal shape used in the
  exact-count regression test: at `current_sectors=41,938,841,600` it accepts on call 79,199, and
  at `current_sectors=41,938,841,601` its 79,200 candidates plus final probe exhaust at 79,201.
  Elapsed time is environment-specific and is not the deterministic bound.
  Partition-volume advice is tried before root-only. For LVM, `pv_size` is tried before
  `vg_free_gib`, LV-size reduction, and their combination. A `"*"` PV tries the unchanged root-only
  raise before the LV-size fallback. The final
  "use a larger pool to grow the percentage root" fallback means no witness was found in this
  explicitly bounded search, not that no same-change edit exists outside it. `"*"`-root and
  size-bearing refusal messages remain in sync with the accepted planner contract.

### Changed (btrfs root owns the disk plan; ROOT_GIB geometry)
- A btrfs root now takes the SAME disk plan as an ext4 root: the root partition
  and filesystem are grown to the planned size, the tail swap partitions are
  placed at the end of the disk, and the data area is laid out as configured.
  `layout_policy.disk_spec` applies the shared shape rules to btrfs and keeps
  only `btrfs_config_requires_schema_version_2`; the retired codes are
  `btrfs_root_resize_unsupported`, `btrfs_reserve_unsupported`,
  `btrfs_data_kind_unsupported` and `btrfs_swap_needs_p3`. The schema-2
  `swap_partition_count == 0` config guard is gone: each root filesystem's own
  named plan rule refuses that shape (ext4 keeps
  `ext4_swap_partition_count_required`).
- `root_backends.py` gains `BtrfsBackend` (`btrfs filesystem resize max /`,
  verified by the backing device size from `btrfs filesystem show --raw`,
  because btrfs has no `dumpe2fs` block-count equivalent). `btrfs filesystem
  resize` joined the argv allowlist.
- Stage two now APPLIES the plan on a btrfs root: the guarded table write, the
  root grow through the backend, the tail-swap activation (`mkswap` +
  `swapon -p` + the shared fstab row) and the btrfs data-subvolume area, in the
  same order as ext4. The `btrfs_swap_stage_two_pending` and
  `btrfs_root_grow_stage_two_pending` records are gone, and the btrfs health
  gate verifies the activated swaps (PARTUUID, active, present in fstab)
  instead of naming a skip.
- `_grow_root_to_plan` refuses a grown root extent that covers a partition
  starting at the old root end, and an exact-size guard refuses a root the
  table did not grow to the planned size (`maximum_size` is now enforced, not
  only reported). This holds for every root filesystem; the ext4 proofs are
  unchanged. The pre-change table is captured before `sfdisk -N`, PERSISTED to
  `<state_dir>/backups/ptable-<time_ns>.sfdisk` (+ its `.sha256` sibling)
  before that edit, and every refusal past it restores that table AND passes
  `update_numbers` to the restore's `partx -u`, so the kernel's own view of
  the root shrinks back too; the refusal says "restored and confirmed (table
  and kernel)" only when both are read back at the captured size, and a failed
  restore names the persisted backup file instead of a transaction manifest a
  resumed stage-one/offline path need not have.
- An ext4 root's `swap_policy: "on"` with `swap_partition_count: 0` on schema 2
  changed its error contract: it used to fail at load with exit 2
  (`invalid installation configuration`); it now loads and fails during
  `inspect()` as an exit-1 `InstallerError` carrying
  `ext4_swap_partition_count_required`. `validate_config` cannot know the
  discovered root filesystem, so the refusal has to wait for it.
- `show_plan` returns the resolved plan for both root filesystems (only
  `root_fs`/`data_subvolumes` differ). A dry-run btrfs preview refuses with
  `btrfs_plan_requires_real_geometry` instead of printing an invented table.
- Swap totals now report the ACHIEVED figure beside the REQUESTED one. Each
  tail swap partition is floored to whole MiB, so the table a plan writes can
  hold less than the configured target (2 GiB over 3 partitions reaches 2046
  of 2048 MiB); only the requested figure was shown, so the plan read as
  exactly the target. `show_plan` gained the `swap_achieved_mib` key, and the
  start report, the live `plan` rendering (built from `show_plan`'s output) and
  the `swap_partitions` step detail each
  append the same `"achieved <achieved> MiB against a requested <requested> MiB"`
  sentence (`short of the target` added when the plan holds less), which
  the earlier surfaces computed separately. `swap_total_gb` keeps its
  meaning (the configured target). The offline `plan --disk-size` preview is
  unchanged and carries no achieved figure: it resolves an imaginary layout
  with no device to read.

### Changed (WP-10 P3: benchmark the temporary tail swap span)
- Removed the permanent `iobench-raw` allocation. On ext4, install-time
  iobench temporarily uses a guarded `vbpub-swap-span` partition covering the
  contiguous tail swaps, then clears signatures and restores regular swaps.
  Added resume handling for the live table/step state and fail-closed handling
  for in-use, foreign-signed, or unreapable targets. Installer-written swap
  fstab rows at that milestone included `nofail,x-systemd.device-timeout=5s`;
  the Unreleased boot-activation fix supersedes that generated-device path.
- The legacy `partitioning.iobench_raw_gb` key is accepted only when absent or
  `false`; integer values fail with `iobench_raw_removed`. The install runner
  opts into iobench `raw_write` while retaining its exact size and PARTUUID
  guard. Btrfs swap/benchmark and installed-host re-benchmarking remain outside
  this package.
- Fix round 1: probe the planned span extent before its first table write,
  reject nested partition tables and foreign signatures, and clear
  blank-or-swap signatures with `wipefs -a` before and after iobench. The
  first-MiB zeroing command is removed; the marker remains in the last MiB of
  the last swap and a later init overwrites it. Fresh installs can replace
  eligible existing tail swaps; resume shapes remain strict. Btrfs benchmark
  requests with the legacy raw key absent or false are accepted and skipped in
  stage two. The GPT partition cap now counts both boot and root slots.

### Changed (R2 is a native Assay lane: shardable, resumable, load-independent)
- `run-gate.toml`'s `[lanes.r2]` is `kind = "assay"` with `assay_lane = "r2"`
  instead of a `kind = "command"` lane that drove Assay by hand (DIV2-BL-22). A
  command lane could not shard: Run-Gate refuses `--shard`, `--merge-shards`,
  `--carry-over` and `--only-candidates` on anything but a native R2 lane.
  The lane declares `environment = "tester-unified"` (ephemeral),
  `resource_observer = "cgprofile"`, `jobs = 2`, `clean_tree = false`, `budget =
  "450m"` and `resources = {pids = 8192, memory = "2g", io_sync = "durable"}`
  (no `resources.shared`: Run-Gate refuses sharding on a lane that declares
  one). `io_sync = "durable"` REPLACES tester-unified's inherited `relaxed` and
  refuses every `--io-sync` override, `strict` included (`run_gate.py:1187-1194`
  and `:2188-2193`; `SPEC.md:961-966`), so every shard, merge and resume of this
  lane runs under ONE mode and the installer's own `os.fsync` writes stay real
  (`debian_install_v2/state.py:26`, `actions.py:388`, `config.py:733`,
  `failure_notify.py:232`). Assay's own store writes are unaffected: they use
  the raw `SYS_fsync` of `assay/src/assay/_durable.py:96-107`, which the relaxed
  preload cannot intercept. The judge binds from the judged worktree's own
  `assay/` source (RG-285), never a pinned zipapp.
- `assay.toml`'s `[lanes.r2]` keeps its scope, rigor, argv, isolation and judge
  policy, and its env is now DECLARED and checkout-RELATIVE
  (`PYTHONPATH = ".:../../libraries/cowtree/src"`, `env_passthrough = ["PATH"]`).
  `PYTHONPATH` is no longer a PASSTHROUGH at all, so no passthrough value can
  carry a checkout path into `judge_sha256` and a seeded resume in a new
  checkout keeps its records. That is a stronger statement than the earlier
  one in this file (a checkout-relative passthrough value is stable too, but
  only because of the value it happens to hold): the absolute `{worktree}`
  value existed from `c2d7d6729` to `2ea1912ca` and produced the 14-record
  rejection of 2026-11-24; `c17b2f5f9` made it relative the same evening and
  the base commit `f57ae80e2` already carried that relative value, so the later
  186-record rejection of 2026-11-25 happened WITH it. Its cause (from code and
  recorded fingerprints, not reproduced): the old lane ran with liveness on,
  Assay prepends a per-run `assay-liveness-*` temp dir to `PYTHONPATH`, and the
  passthrough fingerprinted that effective value, so every run was a new judge.
  cli-extended is deliberately NOT on that path: the tester-unified image installs
  the released wheel, so the lane tests against it (AC-25, as `ciu/assay.toml`
  does).
- `judge.mutation.budget_per_candidate = "10m"`, explicit, replacing `auto`
  (DIV2-BL-22). `auto` derives the bound from the baseline measured at START
  (`max(3 x baseline, baseline + 60)`), so a quiet baseline (46.5 s -> 139.6 s)
  followed by a loaded host ended eight `layout_policy.py` candidates as
  `budget_exceeded` where a loaded baseline (97.8 s -> 293 s) let the same head
  finish. 10m is twice that 293 s bound, under which all 194 candidates
  completed: a CEILING for a slow or contended mutant, not a target. It is part
  of the judge identity, so changing it rebinds every stored record.
  `liveness = false`, as `libraries/iobench`'s `iobench-diff` lane declares: the
  explicit 10m ceiling still ends a hung candidate, but without liveness it is
  recorded exactly like a slow one and costs the full 600 s per attempt.
- The shard artifacts are `.assay/verdict-r2.r2.shard<K>of3.json` and
  `.assay/progress-r2.r2.shard<K>of3.jsonl`; the declared `artifacts` list keeps
  the UNSHARDED spelling (`.assay/verdict-r2.json`, `.assay/progress-r2.jsonl`)
  as `libraries/iobench/run-gate.toml` does -- Run-Gate appends the shard suffix
  itself, and the list is disclosure only.
- New `docs/R2-RUNBOOK.md` (the procedure the two TOML files point at): plan the
  split, the three shard commands with `--base` and `--collect-store`, the merge
  run seeded from all three stores with `--merge-shards 3` (the binding verdict),
  and a seeded resume proved from the progress stream (`resumed_total > 0`;
  the verdict JSON has no such field). No campaign was run from this change:
  the documented plan is whole 194 / shards 58 + 72 + 64, and the host proof
  stays DIV2-BL-22's open half.
- The `_ensure_btrfs_subvolume()` survivor test now also asserts that NO create-path
  `btrfs subvolume create` argv is planned (`actions.planned`), the same class of
  assertion the other survivors got.

### Changed (R2 lane budget)
- The `r2` budgets are 430m (assay) and 450m (run-gate). This is headroom for
  slow or loaded hosts, not a measured need: complete 194-candidate runs took
  174 to 224 min at 2 jobs. The `LANE_TIMEOUT` runs of 2026-11-25 never reached
  the lane bound (`814c5129` ended after 166 min under a 310m bound): their
  candidates exceeded the derived per-candidate bound, which follows the
  baseline measured at start (DIV2-BL-22). Both figures were measured on the
  preceding command lane, which declared no `io_sync` and therefore ran under
  tester-unified's RELAXED mode -- they are history for the sizing, not
  measurements of the native lane's `durable` mode.

### Added (WP-10 P2, `io_benchmark_profile`)
- New config key `io_benchmark_profile` next to `run_io_benchmark`, accepted
  values `veryquick`, `quick` and `standard`, default `quick` (operator
  decision 2026-11-10). Anything else is refused at load with
  `io_benchmark_profile must be one of: veryquick, quick, standard`; the key is
  accepted and unused when the benchmark is off. The configuration wizard
  offers the three rungs.
- One outer-timeout table replaces the hard-coded `IOBENCH_OUTER_TIMEOUT_S`:
  `config.IO_BENCHMARK_OUTER_TIMEOUT_S` = veryquick 270 s, quick 780 s,
  standard 3660 s (each rung's iobench budget + 60 s). This supersedes
  DIV2-BL-05's 5/12/45 min ladder, whose 45 min was below standard's own
  budget. `IOBENCH_OUTER_TIMEOUT_S` is **REMOVED, with no alias**: the per-rung
  table above is the only timeout source, and a caller that needs the bound
  for a rung reads `IO_BENCHMARK_OUTER_TIMEOUT_S[profile]`; a second name would
  be a shadowing default that silently kept the old single 270 s.
- `tools/iobench-install-runner` takes `--profile` and `--output` instead of
  the hard-coded veryquick and `state_dir/../io-benchmark.json`; the installer
  passes `state_dir/iobench/<rung>` as the state directory, so one rung can
  never reuse or overwrite another rung's record (the runner refuses with
  `state_dir_profile_mismatch`). The output file names the rung in `profile`.
- A rung that finishes without all six io.cost coefficients no longer fails
  the step with a generic message: it is recorded `warned` with the missing
  key names, and io.cost stays unconfigured (never a crash, never a partial
  model). The `io_benchmark` step detail names the rung in every summary.
- The action allowlist covers the new runner argv shape (13 arguments: profile,
  target, size, PARTUUID, state dir, output), still refuses the retired shape
  and an unreleased rung, and now accepts only the exact pair the installer
  builds: `--state-dir <state_dir>/iobench/<rung>` and `--output
  <state_dir>/io-benchmark.json`. An arbitrary absolute path as the output is
  refused, so a caller bug can never have the root runner replace another file.

### Fixed (v2 r2 fix-forward)
- IC-M1a's measured R2 campaign planned 179 candidates (about 137 s each in
  its first chunk, about 96 s each in the 31-candidate run) and judged 31
  (21 killed, 10 survived) before a 50-minute bound. The new
  regression tests cover all ten survivors without changing installer behavior.
  The full 194-candidate campaign then ran at `--jobs 2` and finished in
  2 h 53 m, killing 147 and leaving 47 survivors (this package's subject).
  Chunked resume had rejected every prior record because `PYTHONPATH` embedded
  the throwaway `{worktree}` and was in Assay's `env_passthrough`, so
  `judge_sha256` changed on every run (Assay B577; Run-Gate RG-314). The change
  below did not fix this: on 2026-11-25 a run seeded with the records of an
  earlier run at the same commit reused none of them (`resumed_total: 0`,
  `rejected_total: 186`; the `PYTHONPATH` passthrough digest differed), so
  B577 is still open. The R2 lane now passes checkout-relative library roots, runs with `--jobs 2`
  (`jobs_max = 2`), and sizes the measured 179 x 137 / 2 x 1.5 = about
  306.5-minute campaign at 310 minutes in Assay and 330 minutes in Run-Gate.
- Round two of the survivor work pins 43 of those 47: one test per mutant
  (two for `_health_gate_swap_devices()`, three for `_root_btrfs_fstab()`, two for
  `_configure_btrfs_subvolumes()`), and a near-miss per line for the six `Or->And`
  runner allow-list checks (`actions.py:189-200`), each breaking exactly one
  half of the condition so only the mutated `and` lets the argv through. The
  four remaining survivors are recorded as equivalent by proof, not waived:
  `_completion_skip_summary()` (`return ""` whose sole caller tests truthiness),
  `_configure_btrfs_subvolumes()` (`mounted` is reassigned on both paths before it is
  read), and `layout_policy.DataVolume` (the only construction whose
  `nocow` field is read always passes it explicitly). No installer behaviour
  changed.

### Added (IC-M1a, btrfs-root configuration)
- v2 now configures a single-device btrfs root installed by the rollback ISO
  without writing a partition table or resizing the filesystem. Root discovery
  uses `findmnt --nofsroot`, multi-device btrfs is refused, and ZFS is detected
  and refused with `root_fs_unsupported`.
- Config loading now also accepts `schema_version: 2`, which carries the
  root-aware validation. Schema 1 remains the default for existing ext4
  configurations and keeps its legacy ext4 meaning; an ISO-installed btrfs
  root requires schema 2. On btrfs, only root `"*"`, reserve 0, data kind
  `none` or `subvolumes`, no raw benchmark partition, and `swap_policy: "off"`
  with `swap_partition_count: 0` are accepted; each unsupported shape has a
  named refusal.
- Config load applies `unsafe_state_path` to every root, ext4 included:
  `state_dir` must be absolute and contain only characters matching
  `[A-Za-z0-9._/-]`, with no `..` segment and no trailing slash.
- `data.kind: "subvolumes"` creates top-level `@...` children under `/.top`,
  verifies idempotent NOCOW properties before writing the setting, reapplies
  `chattr +C` to an empty subvolume after an interrupted create, writes fstab
  rows from the root's source/options plus `user_subvol_rm_allowed` and
  `subvol=<name>`, and verifies an already-mounted target is the configured
  subvolume. The r1002 `@cow` at `/srv/cow` example is documented.
- v2 stage environments export `DR_STATE=none`. A completing btrfs stage two
  writes the done marker first, then ends with one checked
  `dr-state snapshot --reason host-setup` when the layer manages the running
  root; layer absence/unmanaged roots are named skips. A snapshot failure
  removes the marker and propagates, and a rerun after the marker takes no
  snapshot.
- The stage-two unit removes only `/root/.vbpub/firstboot.json` and
  `/root/.vbpub/firstboot.started` after the completion marker exists, using
  one literal `ExecStartPost` command. v2's existing install guard is unchanged.
- Btrfs skips ext4 shrink/growth/root-cap work. Swapfiles and permanent
  `iobench-raw` partitions are not implemented: WP-10 P3 and the Q-A import
  remain follow-ups, and the benchmark/io.cost skips are named in state.
  IC-M1b/c remain outside this package.

### Changed (rp-04, shared paths from the repo path config)
- The VM test harness (`testing/vm/run-vm-harness.sh`, `vmctl`, `testing/download-base-image.sh`) no longer
  hardcodes `artifacts/vm-lab` and `downloads/`: the host folders come from the repo path resolver
  (`libraries/cowtree/repo-path`): the `vm-lab` folder of the selected project (plain `<project>/vm-lab/`,
  committed placeholder replacing `artifacts/vm-lab/`) is bound at `/vm-lab`, and the `vm-images` folder
  (plain `downloads/vm-images/`) at `/downloads` where base images are downloaded; the in-runner mount points
  and `vmctl --state-dir/--downloads-dir` are unchanged and an explicit option or `download-base-image.sh`
  argument still wins. A CoW-resolved folder outside the checkout is translated through the Docker mount table.
  Runner layout label `vm-lab-3` -> `vm-lab-4` (a running runner is refused as stale: `--stop-daemon` once).
  Existing VM state under `artifacts/vm-lab/` and the cloud image under `downloads/` are not moved by this
  change; the cloud image and base moved into the resolved `vm-images` folder afterwards (RP-06).
- RP-06: `downloads/iso/` and `downloads/vm-images/` are committed placeholder folders (README +
  `.gitignore`), so the harness and `download-base-image.sh` find `vm-images` in a fresh clone or worktree;
  their "folder is missing" refusals now say it is the committed placeholder (recreate with `mkdir -p` or
  `git checkout -- downloads/vm-images`) and name `repo-path vm-images --provision` for the CoW subvolume.

### Fixed (run-gate lanes)
- `run-gate.toml` lanes `r0-r1` and `fake-integration` put `{worktree}/libraries/cowtree/src` on their
  PYTHONPATH (the VM path resolver imports `cowtree`; the run-gate-project estate guard was red on `main`).

### Added (div2-docker-builder-gc)
- `docker_builder_gc_max_used_gb` (default 50) and `docker_builder_gc_reserved_gb` (default 10)
  config keys, rendered as `builder.gc` (`enabled`, `defaultMaxUsedSpace`, `defaultReservedSpace`)
  in `/etc/docker/daemon.json`: a disk cap on the build cache of Docker's embedded builder, using
  the Docker 29 policy keys (not the legacy `defaultKeepStorage`). 0 leaves it unmanaged and removes
  only the two size keys; hand-added GC keys are preserved; wizard field and validation included.
  Applies after a dockerd restart. Owned here with the other base daemon keys, not by mdt
  host-setup (which keeps only `cgroup-parent`).

### Changed (div2-memorymin-rambound)
- Bound the control-plane `MemoryMin` floors against installed RAM (DIV2-BL-12).
  The floors were measured on 8 GiB hosts; on a much smaller host a 373 MiB
  `system.slice` floor claims a large share of memory and the kernel clamps it
  silently, so the configuration would look applied while protecting nothing
  that matters. The installer now charges the floors that actually claim RAM —
  the derived `system.slice` floor (whose children's floors are already inside
  it) plus the floors outside that slice, 377 MiB on the default profile — and
  REFUSES when they exceed 10% of `MemTotal`. 10% is twice the measured 4.6%
  ratio, so every 8 GiB host passes with room to spare (their real `MemTotal`
  is slightly below the nominal 8 GiB) and the smallest accepted host is about
  3.7 GiB. It refuses rather than scales measured floors down: a floor below
  about 1.0 × the measured hot set is exactly the configuration the 2026-11-15
  measurement showed failing. The check runs in the configure step before any
  drop-in is written and again in `verify`, so a completed install whose host
  shrank fails verification instead of reading back healthy. An explicit, documented
  test-guest override (`VBPUB_ALLOW_CONTROL_PLANE_MEMORY_MIN_OVER_RAM_BOUND=yes`)
  is the only way past the bound; it has no default and is forwarded to
  `/etc/vbpub/bootstrap.env` only when set, so a resumed stage-two run decides
  the same way. `MemTotal` comes from the installer's existing
  `_memory_total_bytes()` reader (shared with automatic swap sizing); a dry run
  keeps the 8 GiB planning assumption. The measured charge is recorded in the
  `control_plane_memory_min` step detail. Documented in
  `docs/CONTROL-PLANE-MEMORY.md`, `docs/DESIGN-GUIDE.md`, the README and
  `docs/CONSUMERS.md`.

### Changed (div2-memorymin measured)
- Replace the unmeasured control-plane `MemoryMin` placeholders with the measured
  hot-set floors from the 2026-11-15 per-service measurement (evidence
  `control-plane-hotset`, report `control-plane-hotset-REPORT.md`): ssh 10,
  docker 210, containerd 92, journald 24, cgprofiled 4, psi-guard 5 MiB (345 MiB
  total, down from 640 MiB). Each floor is 1.25 × the service's measured hot
  working set, taking the per-service max of the two test-host flavors so one
  table serves both. The docs now say what is measured (hot sets, the v1001
  floor ladder), what is inferred (r1002's 1.25 ×, the slice headroom, the
  per-container effect), and that a re-measurement is due when the Docker or
  containerd version changes.
- Add a mandatory `system.slice` `MemoryMin` drop-in, derived in code from the
  per-service table (floors of the units under `system.slice` + 32 MiB headroom
  = 373 MiB). Measured on v1001: per-unit floors are inert while
  `system.slice.memory.min` is 0, because cgroup2 is mounted with
  `memory_recursiveprot`. The installer refuses a derived value above the
  documented 460 MiB ceiling, the point beyond which the same measurement saw
  unexplained journald/docker refaults. The slice drop-in sets `MemoryMin` only
  and leaves an existing `system.slice` `MemoryLow` untouched. Post-install
  verification reads this derived value back like a unit floor.
  Open: DIV2-BL-10 (the large-floor anomaly), DIV2-BL-11 (per-container
  increment), FD-007c (fleetd's per-service fallback, which v1001 still needs
  because it has no psi-guard unit).

### Added (div2-memorymin placeholder round)
- Install fixed per-service `MemoryMin` drop-ins for `ssh.service`, `docker.service`,
  `containerd.service`, `systemd-journald.service`, `cgprofiled.service`, and
  `mdt-psi-guard.service`; omit the Docker pair when Docker installation is disabled.
  The latter two are optional: verification skips them only when systemd reports
  `LoadState=not-found` or `masked`, and fails if a loaded unit has a missing or
  wrong value.
  The values were unmeasured policy placeholders at that time (the total was
  considered too large); the measured table replaced them in the same wave (see
  "Changed (div2-memorymin measured)").
  Values and measurement status are recorded in `docs/CONTROL-PLANE-MEMORY.md`; existing
  hosts still need a separately scheduled in-place application or reinstall.
  `verify` now reads these values back, so it fails on a host installed before
  this change until mandatory and installed-unit drop-ins are applied
  (DIV2-BL-08). The placeholder round's recorded caveat about the unset
  `system.slice` floor (DIV2-BL-09) is now closed: the installer writes a
  derived `system.slice` floor and verifies it.

### Changed
- KSM defaults to `advisor_max_cpu=10` (percent of one CPU), a 300-second target scan, and
  `sleep_millisecs=100`. Installer config can override them with `ksm_advisor_max_cpu_percent` (1–100),
  `ksm_target_scan_time_seconds` (positive seconds), and the positive-integer `ksm_sleep_millisecs`
  (milliseconds). Measurements showed the advisor CPU cap alone left ksmd near 15% of a core under
  load; the 100 ms sleep brought it to about 4%. Existing hosts should refresh the drop-in by rerunning
  the installer step or updating its KSM entries and applying them with
  `systemd-tmpfiles --create --boot /etc/tmpfiles.d/vbpub-ksm.conf`.

### Fixed (netcup NC-17..NC-20 and DIV2-BL-01/02/04)
- Host-pin scans count and store only key records, ignoring the newer `ssh-keyscan` banner comment,
  while still refusing multiple keys.
- Runner provisioning reports the selected `MDT_COW` device and whether it reused or formatted it;
  the runner README puts host-setup before its dependent steps and states that host-setup is mandatory.
- Swap rows now identify partitions by the `mkswap` filesystem label plus fstab PARTUUID rather than
  a nonexistent PARTLABEL. The preview column is `Identifier`.
- Failed advisory CPU and I/O benchmark steps retain their complete already-redacted output in
  `<state_dir>/cpu-benchmark.log` and `<state_dir>/io-benchmark.log`, named in the step detail.
- Adopt `tools/swap-bench-window.sh` with the review-3 hardening: any live `swapoff` blocks a restore,
  required tools fail closed, PARTLABEL/PARTUUID/UUID identity is re-checked before wipe, and the
  runbook requires a persistent terminal session. `end` restores only the selected device with its
  fstab row's options and verifies its identity, active state, and configured priority.

### Added (DIV2-AUG)
- Install `augeas-tools` with the base packages on every host, then verify
  `augtool` and `augparse` are available. This supports `augeaswrap` without a
  later network step; the stdlib-only remote bootstrap remains independent of
  Augeas.

### Added (div2 fix 6): pin the reviewed commit in the customScript
- `build-customscript --repo-commit SHA` (API: `build_customscript_bundle(repo_commit=...)`) exports `REPO_COMMIT` and names that
  commit in the default bootstrap URL; `bootstrap-remote.py` fetches the commit by SHA, checks it out detached and refuses unless
  `HEAD` equals it. Without the option behaviour is unchanged (branch head). A malformed `REPO_COMMIT` is refused before any download.

### Fixed (third review of div2-data-area-v2)
- Refuse every `/usr/local` data mount because stage one writes installer executables there and the stage-two data mount does not seed them.
- Refuse mounts intersecting `/var/lib/docker` or `/var/lib/containerd`; stage two runs after those services may have live state, with no stop or seed step.
- Protect `/lib64`, `/lib32`, `/libx32`, `/var/lib/systemd`, and `/var/lib/cloud`. Allow `/var/log/journal` as the documented persistent-journal exception while keeping other `/var/log` mounts protected.
- Add regression coverage for mount boundaries, raw-partition type/name/size checks, offline root-number reporting, GPT slot arithmetic, fixed reserves, and benchmark-before-data formatting order.

### Changed (BREAKING, div2-data-area-v2): one explicit `partitioning` plan, partition numbers follow disk position
- Live finding 2026-11-05 (v1001): data partition numbered 8 although it sat before swaps 4-7, and a 166.8 GiB hole between root
  and data (rule-sized `dev-host`: root 5/16, data 1/3, rest "reserve").
- NEW `partitioning` config object: `root` (`"*"`/`"keep"`/GiB/`"N%"`), `reserve_gb` (0 default, number or `"*"`), optional `data`
  (`kind: partitions|lvm`, volumes with `size`/`fs`/`mount`/`label`, LVM `vg`/`pv_size`/`vg_free_gib`). `iobench_raw_gb` defaults to
  an always-planned 8 GiB raw partition and accepts 2..10240 or `false`. Exactly one `"*"` takes the remainder; the plan must account for
  the whole disk or it is refused with the resolved table/fix. Design, algorithm and exact messages:
  `docs/DESIGN-data-area-v2.md`; README "Disk layout".
- Numbering follows physical order: after root, data partitions first (config order), then `iobench-raw`, then swaps; ascending
  partition numbers match ascending start sectors. The raw partition is never formatted or mounted and is the only install benchmark target.
- Root behaviour derives from `partitioning.root`; `root_resize_policy` is removed with no plan-less path. A plan accepts `swap_policy`
  `on`/`off` (not `untouched`).
- LVM: LV sizes GiB / percent of the VG (`-l` extents) / `"*"` (`-l 100%FREE`, created last); `vg_free_gib` keeps VG space.
  Raw partitions (`fs: none`, optional `type: zfs`) are planned but never formatted. Docker and containerd state paths are not valid
  data mount targets because the data filesystem is configured after those services may have started. Allowlist: `lvcreate -l`.
- REMOVED, no migration: `disk_layout`, `root_max_size_gb`, `data_area`, `data_partition`, `data_lvm` (a config with one is
  refused with a pointer to `partitioning`), and the rule sizing (`recommended_root_gib`, 1/3 data, `min_root_gib` floor).
  Migration by hand: the old `dev-host` + runner-created CoW layout is
  `{"partitioning": {"root": 160, "data": {"kind": "partitions", "volumes": [{"fs": "btrfs", "mount": "/srv/cow", "label": "MDT_COW"}]}}}`
  (data takes the remainder before the raw partition and swap); old capped-root-only settings must be rewritten as an explicit plan.
- Deferred: `fs: zfs` as a managed filesystem, btrfs `subvol` (both refused with a clear message).
- Fixed root/data sizes cannot mix with percentage sizes; a numeric fixed reserve can accompany a percentage pool. The offline resolver
  accepts `--root-start-sector` and `--root-number` (netcup: `2500608`, `3`). Config load and both planners enforce GPT's 128-entry limit.
- Mount refusals name the protected OS-state path. Exact `/`, `/var`, `/var/lib`, `/srv`, and `/home` mounts are refused, as are mounts
  covering `/usr`, `/etc`, `/boot`, `/root`, `/tmp`, `/proc`, `/sys`, `/dev`, `/run`, `/bin`, `/sbin`, `/lib`, `/lib64`, `/lib32`,
  `/libx32`, `/var/lib/dpkg`, `/var/lib/apt`, `/var/lib/systemd`, `/var/lib/cloud`, `/var/cache/apt`, `/var/log`, `/srv/tree-cache`,
  or `/srv/tree-upper`. `/var/log/journal` and its descendants are allowed for persistent journal data; Docker/containerd state mounts
  and all `/usr/local` mounts are refused.
- Tests cover boundary behavior with swap on/off, raw partition geometry and wipe ordering, PARTLABEL-only recognition, static invalid
  plans, protected and allowed mounts, offline root geometry, and the GPT partition-number limit. `test_data_area_vm.py` remains in `r1-vm-real-commit`.

### Fixed (div2-data-area-v2 review): one GPT-safe pool boundary and raw benchmark allocation
- The swap planner and data planner now share the same exclusive pool end. Swap-off plans reserve backup-GPT metadata and remain
  contiguous, aligned, and within the last usable sector.
- `run_io_benchmark` no longer creates a temporary tail partition, formats/mounts it, or writes a temporary table. The installer wipes
  and runs iobench against the planned `iobench-raw` partition, which stays in the final table.
- `show_plan`, the install summary, wizard summary, and refusal output describe the raw reservation; the resolved plan table is shown
  in GiB when disk facts suffice.
- Stage two runs `iobench` on the planned raw partition before configuring io.cost, so its benchmark result is available to the model.
- All root growth now updates only the root partition with `sfdisk -N <root-number>`, refreshes it with `partx -u`, and verifies the
  exact planned size. This applies to every current plan; the plan-less `root_resize_policy` path has been removed.

### Tests / hardening (div2-layout-tests)
- Every fake or mocked run path in the installer tests now validates its argv through the production
  `HostActions._validate` (`tests/argv_guard.py`), so allowlist drift fails unit tests. This is the
  class of bug behind the 2026-11-05 v1001 stage-two failure (`sfdisk -N` / `--no-tell-kernel`).
- `tests/test_layout_argv_coverage.py`: an AST scan validates every literal installer argv (executed
  or not), and a stateful walk of the 512 GiB plan (root growth, four tail swaps, MDT_COW, raw
  iobench partition) runs through the validator.
- `tests/test_data_area_vm.py::test_real_dev_host_layout_stage_two_with_root_growth_swap_and_cow` (existing lane `r1-vm-real-commit`): real stage-two steps on a loop disk with the
  production allowlist: sfdisk -N + partx + resize2fs exact growth, mkswap/swapon at the disk end,
  mkfs.btrfs MDT_COW + fstab + mount.
- Allowlist: `mkswap` (-L), `resize2fs` (-P), `blkid` (-s -o -t -U -L -p) now have flag allowlists;
  `dd` operands are limited to if/of/bs/count/conv.

### Superseded predecessor waves

The earlier NC-12/NC-13 interim disk layouts and runner-side partition creation
were superseded by the single `partitioning` plan described above. Their
removed config fields, rule-based sizing and partition-carve instructions are
not part of the current installer contract. The optional wizard manifest is
`requirements-wizard.txt`.

### Added
- Installer step `run_cpu_benchmark` (HB-2, default on, `vanilla` profile off): at the end of stage two, after io.cost and the swap
  health gate and before the apt timers are released, runs the shared `tools/cpu_benchmark.py` once while the host is idle,
  passing BOTH pins (`--geekbench-version`, `--sha256`) from `tools/cpu_benchmark.pins.json` (x86_64: Geekbench 7.1.0) or the config pair
  `cpu_benchmark_geekbench_version` / `cpu_benchmark_sha256`. The tool is checked against its `.sha256` first. Failure is advisory
  (`warned`; exit 4 points to `mdt host-setup cpu-benchmark --resolve`); one summary line (scores, result URL, never the claim link) is
  appended to the `Install complete` milestone. The v1 key `run_geekbench` stays refused, now with a pointer to `run_cpu_benchmark`.
  `bootstrap-remote.py` fetches the tool, its pin and the pins file; README, DESIGN-GUIDE and CONSUMERS aligned; tests in
  `debian_install_v2/tests/test_cpu_benchmark_step.py`. Live check: backlog MDT-066 (mdt-cockpit).
- `tools/cpu_benchmark.py` (HB-1, sha256-pinned in `tools/cpu_benchmark.py.sha256`): shared stdlib tool, logic lifted
  from the v1 `geekbench_runner.py` and generalised over the Geekbench major (6 or 7, default newest = 7 via CDN probing;
  records `tool_major`, per-major normalisation baselines, refuses to mix majors), that runs
  Geekbench once per host and writes `/var/lib/mdt/host-facts/cpu-benchmark.json` (0644, scores, CPU, conditions,
  result URL) and `cpu-benchmark.claim.json` (0600, claim link). Scores from the CLI output, else the result page
  (ported from the v1 runner); `--resolve` re-reads the page without running; refuses to re-measure without `--force`
  and under CPU pressure; hermetic tests in mdt-cockpit `host-setup/tests/test_cpu_benchmark.py`. The installer step
  and `mdt host-setup cpu-benchmark` follow (HB-2, HB-3).
### Fixed
- Remote bootstrap imports the config validator from freshly fetched source
  even when no profile is selected.
