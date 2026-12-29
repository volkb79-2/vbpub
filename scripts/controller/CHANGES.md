# Changelog

All notable changes to the controller kit (`scripts/controller`) are recorded
here, newest first. The kit ships with the repository's `scripts/` tree; it has
no separate version number, so entries are grouped by the work that landed.

## [Unreleased]

### Suite lane budget 90m -> 150m after the mutation phase outgrew it (CTL-245, 2026-12-29)
- `run-gate.toml` `[lanes.suite]` `budget` and `stall_timeout` 90m -> 150m. The suite has
  grown into the existing budget, not regressed against it: lane 9
  `rgw-20261229T094213-p1871733-suite-v1001` @`949abf24a` was PASS in 87m15s of 90m (763 checks
  killed, mutation `elapsed_seconds=3836`); lane 10 `rgw-20261229T111147-p2091593-suite-v1001`
  @`b066e6943` was killed at the 90m hard cap with 742/765 checks KILLED, 0 SURVIVED, 0 FAIL
  (time cutoff only). `expect_killed` occurrences grew 152 (2026-11-24 calibration, `4f811596f`)
  -> 256 at `b066e6943` -> 262 at the B1 CTL-149 tip (+9 registered checks, ~774). Budget =
  slowest measured time x 1.6: 93.9m x 1.6 = 150m; `stall_timeout` matches because the lane is
  silent by construction through the whole mutation phase.

### Decision-heading guard matches the heading's NAME, not prose anywhere on the line (2026-12-29)
- HA-48: `DECISION_HEADING` (`ctl-compact.py`) was `^#{2,4}\s*(?:.*\b)?(DECIDED|DECISION|DECISIONS|BINDING)\b`,
  so any long boundary heading that merely MENTIONED the word in its prose counted as a decision
  section. Measured on the live harness-audit STATE.md: 7 of 9 sections produced a
  `decision_warning` and `ctl state rotate` refused to drop any of them (`#125,#130,#133,#146,#148,#149,#154`).
  The tightened pattern requires the decision word to be the heading's NAME near its start (after
  an optional ordinal and date/time stamp, within 4 words) or to open a parenthetical qualifier
  (`## Decisions (binding)`, `## BINDING deployment rule`, `## 2. MY DECISIONS — …`,
  `## 0. Read this first (binding)`, `## Boundary (DECIDED, U1 accepted)`); an event heading
  (`## 2026-12-29T05:23Z — #146 boundary: … (rotate refused: #130 declares a binding decision)`)
  is quiet. `ctl-hygiene.sh` D3 now reads the ONE owner's `authority.DECISION_HEADING` instead of
  its own copy of the old regex, so the warning and D3 cannot drift.
- Witnesses: `test-ctl-compact.py` (6 boundary-heading negatives + 10 leading/parenthetical
  positives), `test-ctl-hygiene.sh` (same negatives, plus `BINDING` and `(DECIDED` positives).
  Mutants `ctl-compact-decision-heading-anywhere.py` and `ctl-hygiene-d3-declares-anywhere.sh`
  wired in `test-mutations.sh`, both KILLED through the real mutation runner.

### Node-invoking mutation checks use the 2 TiB address-space ceiling (2026-12-29)
- Lane 7 `rgw-20261229T072829-p1515023-suite-v1001` FAIL exit 1: 761/763 killed, only two
  checks failing — `pi-ctl-pidns-typo-accepted` and `context-policy-grace-one-short` — both
  Node-invoking checks registered with the default 1 GiB `ulimit -v` and dying at V8 startup
  (status 133, `Fatal process out of memory: SegmentedTable::InitializeTable`). Both now use the
  2 TiB ceiling (`2147483648` KiB) + `NODE_OPTIONS=--max-old-space-size=256`, as the pi-ctl
  core mutants already did.
- `context-policy-grace-one-short` is TAP/assert (`node --test`) so it is registered with
  `expect_assertion_killed_with_address_space_limit` (assertion-only policy).
- `pi-ctl-pidns-typo-accepted` is a shell `fail()` kill (not TAP) and was found to SURVIVE at
  2 GiB because under the default toml configuration source the typed projection refuses the bad
  `PI_CTL_PIDNS` value before the pane's own case arm runs. New helper
  `expect_killed_with_address_space_limit` keeps the any-nonzero policy with the explicit ceiling;
  `test-pi-ctl.sh` gains a legacy-source (`AGCTL_CONTROLLER_CONFIG_SOURCE=legacy`) arm that proves
  the pane's own enum refusal, and the typo-accepted mutant now dies on that shell `fail()`.
- New witness in `test-mutation-runner.sh` (`any-nonzero-address-space`) pins the helper + policy.
  README documents the Node ceiling rule. The witness's `bash -c '...$(ulimit -v)...'` line carries
  `# shellcheck disable=SC2016` like its siblings (lane 8 `rgw-20261229T093356-p1858198-suite-v1001`
  failed at the lint gate on that one missing comment, before any test ran).

### Controller suite shellcheck lint gate green again (2026-12-29)
- Pre-existing shellcheck findings on `main` made `tests/run-suite.sh` exit at the lint gate
  before ANY test ran (measured on a remote-gate smoke lane on v1001, `scripts/controller:suite`
  FAIL exit 1). Fixed all four: `lib.sh` dynamic `export "$key"` gets its reasoned SC2163
  disable (same convention as the existing `# shellcheck disable=SC2163` at line 375), the
  legacy-only refusal's backtick prose gets its reasoned SC2016 disable, `claude-window.sh`
  drops the dead `pick_receipt_line=override` line (assigned both branches, read nowhere;
  SC2034), and `tests/test-ctl.sh` uses `read -r -a pair_words` + `"${pair_words[@]}"` in the
  contradictory-mode fixture instead of an unquoted `$pair` under a disable that never applied
  to the compound `rc=0; out=$(...)` line (SC2086). Verified `shellcheck` exit 0 on all 98
  suite files; `test-ctl.sh`, `test-claude-window.sh`, `test-config-centralized.sh`,
  `test-controller-config.sh`, `test-ctl-pick.sh` PASS in a fresh worktree.

### CTL-244: `test-suite-coverage.sh` auto-scope guard — SIGPIPE race fixed with here-strings (2026-12-29)
- `scripts/controller/tests/test-suite-coverage.sh`: `printf '%s\n' "${arr[@]}" | grep -qx/qxF`
  under `set -uo pipefail` is a race — `grep -q` exits at the first match, `printf` takes SIGPIPE
  (141) and `pipefail` makes the pipeline non-zero, so an owned changed production file was
  falsely reported `changed production file has no mutant` (measured 10/100 and 15/30 trials with
  the same manifest; pre-existing since the guard landed). All four list greps (invoked-name
  check line 49, manifest-source check line 148, documented-exclusion checks lines 153-154) now
  join the list ONCE and match with a here-string (`grep -qxF -- "$x" <<< "$joined"`): the writer
  is the shell, not a process the exiting grep can kill. Structural witness added in
  `tests/test-mutation-runner.sh` (no `| grep -q` pipeline in the guard; comments stripped).

### CTL-241: `ctl decisions fold <ID> --rule-file PATH` shrinks ONE fold-candidate to rule + pointer (2026-12-29)
- `scripts/controller/ctl-decisions.py` gains `fold <ID> --rule-file PATH` (or `-` for stdin): the
  CONTROLLER supplies the shortened rule text by file (the verb never authors decision prose); the
  live `## DEC-NNN` entry keeps its heading + status/date metadata, receives the rule and a
  `Pointer: folded to DECISIONS-archive.md by ctl decisions at …` line, and the FULL exact original
  entry text is appended to `DECISIONS-archive.md` (same archive file and header convention as
  `archive`; write order archive first, then live; no backup file, as for `archive`). Applies
  immediately like `archive`/`declare` (no `--plan/--apply` pair).
- Refusals leave both files byte-identical: unknown id, duplicate id, a `keep` entry (folding is
  only for fold-candidate), a `retire` entry (point at `archive`), an already-folded entry, the
  only entry in the file, missing/empty rule file, a rule that starts another entry heading or
  carries a fold pointer, and the usual containment check (`resolve_targets`). `archive` still
  refuses anything not retire-class; a folded entry classifies `folded` (counts gain `folded`,
  `folded_ids` lists them) and `archive` does not rotate it.
- `classify()`'s fold-candidate reason now names the verb (`ctl decisions fold <ID> --state-dir
  DIR --rule-file PATH`); `scripts/controller/ctl` usage header lists `decisions fold`; the
  controller-onboarding skill's persistence line names fold. Witnesses in
  `tests/test-ctl-decisions.py` (happy path, keep-neighbour byte-identical, all refusals, CLI form,
  stdin rule, front-matter block, real markdown metadata) and two mutants
  (`ctl-decisions-fold-archive-skipped`, `ctl-decisions-fold-pointer-unrecognised`) wired in
  `tests/test-mutations.sh`; `ctl-decisions.py` stays listed in
  `tests/mutation-ownership-exclusions.txt` (reason updated: fold mutants wired, rest no row yet).

### Sol alignment: `review-sol` = `gpt-6.2-sol`/`medium`; effort claim rewritten (2026-12-29)
- `.env.controller`: `CODEX_MODEL_SOL` and `CODEX_REVIEW_MODEL` are both `gpt-6.2-sol`,
  `CODEX_REVIEW_EFFORT=medium` (previously `gpt-6-sol` / `xhigh`). Adjacent comments state
  the operator ruling: OpenAI models scale with effort but cost rises with it, so effort
  follows task complexity — `medium` is the baseline and `xhigh` is a per-launch override
  (`CODEX_EFFORT` / `CODEX_REVIEW_EFFORT` caller env or picker `--effort`). `CTL_MODEL_WINDOW_OPENAI`
  unchanged (separate key).
- `h-codex-job.sh` (`codex-impl.sh` symlink): the `sol)` arm's static `default_effort` is now
  `${CODEX_REVIEW_EFFORT:?}` (from config, not a literal `xhigh`); the review-sol picker block
  prints the divergence line only when the picked pair actually differs from the configured
  `CODEX_MODEL_SOL`/`CODEX_REVIEW_EFFORT` (the aligned pair prints none).
- `agctl/src/agctl/routes.defaults.toml`: `review-sol` block comment rewritten from the wrong
  "does not scale with higher effort" claim to the cost/complexity policy; route values unchanged.
- Tests: `test-ctl-pick-jobs.sh` c8 asserts no divergence line for the equal pair and adds c8b
  (fake picker with a differing pair → line announced); `test-wrappers.sh` reads
  `CODEX_REVIEW_MODEL` from `.env.controller` instead of the stale `gpt-6-sol` literal.
- Docs synced: `AGENTS.md`, `scripts/controller/README.md`, `scripts/controller/docs/CONFIGURATION.md`,
  `agctl/docs/DESIGN-GUIDE.md`, `docs/design/agctl/DESIGN.md`, `agctl/examples/context/agctl-selection.toml`.
- Not touched: trailer literals (`Co-Authored-By: Codex gpt-6-sol …`), `CTL_MODEL_WINDOW_OPENAI`,
  frozen history and controller-owned status rows (`KNOWN_ISSUES_TODO_BACKLOG.md`,
  `REPORT-2026-12-28b-status.md`).

### CTL-243: stacked STATE rotation-pointer lines are stripped unconditionally on the compact write path (2026-12-29)
- `scripts/controller/ctl-compact.py`: the append path now strips rotation-pointer lines
  UNCONDITIONALLY, not only inside the `rotate and len(merged) > cap` branch: a real rotation uses the
  shared `PREAMBLE_POINTER_RE` (both wordings — `by ctl state rotate at` and `by ctl compact at`,
  anchored single-line, no `DOTALL`; `ROTATION_POINTER_RE` stays as the compact-only contract pattern
  the B1 witness pins), while a `rotate=False` append (always the case for `ctl compact --self`) or an
  append with no rotation collapses a stacked preamble to the FIRST pointer verbatim via
  `_collapse_preamble_pointers` (a clean file with 0 or 1 pointer is byte-identical).
- `scripts/controller/ctl-state-rotate.py`: `PREAMBLE_POINTER_RE` now comes from `ctl-compact.py`
  (one definition); a keep-everything fold on a file with two or more stacked pointer lines is NO
  LONGER a `no_op`: it collapses the stack to the first pointer verbatim, writes a backup first
  (`STATE-backup-…-before-rotate.md`), leaves the archive untouched unless `--drop-preamble`, and
  reports `pointers_collapsed`; a clean file (0/1 pointer) is still a no-op and `--apply` on a no-op
  still refuses (CTL-182 F3). The `fold` receipt gains `pointers_collapsed`.
- Witnesses (`test-ctl-compact.py`, `test-ctl-state-rotate.py`, red at `bd57b4d54`) and mutants
  (`ctl-compact-pointer-strip-skipped.py`, `ctl-compact-pointer-collapse-skipped.py`,
  `ctl-state-rotate-noop-collapse-skipped.py`).

### Step 6: controller host-configuration source default flipped `legacy` -> `toml` (2026-12-29)
- `lib.sh` `controller_config_source()`: the default host configuration source is `toml`
  (was `legacy`) since 2026-12-29, after the CONFIGURATION.md canary steps 1–5 passed on the
  host (`~/.config/agctl/controller.toml` exists; external keys in the caller environment).
  `AGCTL_CONTROLLER_CONFIG_LEGACY=1` remains the documented rollback override; an explicit
  `AGCTL_CONTROLLER_CONFIG_SOURCE` (or an empty one, which falls back to the default) and an
  unknown value's refusal (exit 2) are unchanged. `ctl-doctor.sh`'s invalid-source hint now
  names `toml` as the default and the rollback.
- Tests: `test-controller-config.sh` keeps the legacy `.env.controller.local` grammar cases
  through `AGCTL_CONTROLLER_CONFIG_LEGACY=1` and adds default-mode witnesses (source prints
  `toml`; `AGCTL_CONTROLLER_CONFIG_LEGACY=1` forces `legacy`; unknown value refuses; a
  legacy-only host is refused by default naming the old path and the rollback; a host TOML
  SHADOWS a legacy host file with a WARNING; the projection supplies the committed defaults
  with no host file). The suite is hermetic (scratch `HOME`/`XDG_CONFIG_HOME`, no ambient
  `AGCTL_CONTROLLER_CONFIG_*`/`AGCTL_CONTROLLER_TOML`). Test suites that legitimately exercise
  legacy host-file fixtures (`controller.local.env` with derivation/external-class keys) opt
  into `AGCTL_CONTROLLER_CONFIG_LEGACY=1`; tests whose copied kit needs the typed projection
  point `AGCTL_SRC` at the checkout `agctl/src` (claude-window, codex-window, ctl-start,
  build-deploy-tree's deployed `lib.sh` source check).
- Mutants: `controller-config-source-default-legacy.sh` and
  `controller-config-source-drop-legacy-override.sh`, killed through
  `test-controller-config.sh` (wired in `test-mutations.sh`).
- Docs: `docs/CONFIGURATION.md` (default flipped, canary steps kept as history, rollback),
  `README.md`, `agctl/docs/CONSUMERS.md`, `docs/design/agctl/DESIGN.md`,
  `agctl/src/agctl/controller.defaults.toml` header.

### Step 7G: mutation ownership extended to `agctl/src/agctl`; `test-mutation-runner.sh` red fix (2026-12-28)
- `tests/test-config-centralized.sh` (mutation-ownership check) now covers every
  `agctl/src/agctl/**/*.py` production module (test-named files excluded) as well as
  `scripts/controller`: a module with no row in the `mutate-sources.py` manifest must be
  named in `tests/mutation-ownership-exclusions.txt` with a reason (agctl entries are
  repository-relative; stale exclusions still fail). All 56 agctl modules without a row at
  HEAD are listed with their agctl pytest lane as the reason, except the five below which
  gained real mutation rows: `controller/templates.py`, `controller/compaction.py`,
  `controller/context_policy.py` (x2), `controller/orientation.py`,
  `controller_config.py`.
- `tests/test-suite-coverage.sh` auto-scope filter now includes changed
  `agctl/src/agctl/*.py` production files (excluding `agctl/tests/*`, `agctl/docs/*`, `*.md`
  and test-named files) and honours a documented exclusion from
  `tests/mutation-ownership-exclusions.txt` for any changed production file (controller
  paths matched relative to `scripts/controller/` or repository-relative).
- `tests/mutate-sources.py`: `agctl_env_mutant()` / `agctl_controller_variant_mutant()`
  stage agctl package mutants in `mutants-agctl-<name>/agctl/src`; `tests/test-mutations.sh`
  wires their witnesses (`test-ctl-templates.py`, `test-ctx-hooks.sh`,
  `agctl/tests/test_compaction.py`, `test_context_policy.py`, `test_controller_config.py`).
- `tests/test-mutation-runner.sh` (RED at HEAD since `9d46e4f71`): the scope/guard fixture
  repos now mirror the repo's `agctl/src` tree (`copy_agctl_tree`) so `mutate-sources.py`'s
  unconditional `shutil.copytree(repo / "agctl/src", ...)` succeeds; the guard RED fixture
  now creates a NEW unowned production file (the old fixture edited `claude-window.sh`,
  which gained manifest rows in `9d46e4f71` and therefore no longer tripped the guard); added
  agctl guard witnesses (owned row passes, unowned fails naming the file, documented
  exclusion passes).

### Step 7F: `ctl state rotate` no longer stacks one rotation pointer per fold (2026-12-28)
- `scripts/controller/ctl-state-rotate.py`: the previous rotation-pointer line(s) sit above the first
  `## ` section and were carried as `preamble`, so every rotation emitted another pointer and kept all
  previous ones (56 stacked lines / 10,056 B on the captured harness-audit session STATE). The preamble
  is now stripped of every pointer wording — `by ctl state rotate at …` and `by ctl compact at …`,
  anchored single-line `re.MULTILINE` with no `DOTALL` (`PREAMBLE_POINTER_RE`, looping `subn`) — before
  the live file is rendered; the new pointer is the only one written, and the archive never carries
  pointers. Witnesses and mutant (`ctl-state-rotate-pointer-stack.py`) added.

### Step 7 (7A/7B/7C): template wiring, compaction executor, context-policy.json retired (2026-12-28)
- **7A** (`a7ba43d2e`): `h-claude-job.sh`/`h-codex-job.sh`/`h-pi-job.sh` compose rule paragraphs
  and the E-021 yield block through `scripts/controller/ctl-templates.py` ->
  `agctl.controller.templates`; flat `.md` files stay as the no-agctl fallback.
- **7B** (`df3df63f7`): `ctl compact` executes through `agctl.controller.compaction.compact()`
  (env gate `AGCTL_COMPACT_EXECUTOR`: default `compaction`, rollback `legacy`, any other value
  refuses exit 2; detached launch via `_executor_spawn` -> `launched-detached` with
  `launched_pid`/`argv`; operation id `--operation-id` else `random-hex-<session>`; `--self`
  fold and `--no-resume` preserved; receipt `agctl-compact/1` with an `operation` block).
- **7C** (`0f6fdd866`, `a8ffe2be9`): `scripts/controller/context-policy.json` RETIRED (deleted);
  the typed controller configuration (`agctl/src/agctl/controller.defaults.toml` < host
  `controller.toml` < caller env, `agctl.controller_config.snapshot` / the `agctl-controller-config/1`
  JSON projection / `lib.sh` accessors) is the one source. `tests/test-config-centralized.sh`
  replaces the shell-key regex scanner with (1) schema, (2) live-consumer and (3)
  mutation-ownership checks, each with a red-first positive control; old fixtures
  `tests/fixtures/config-scan/` and `tests/config-centralized-exceptions.txt` deleted.
- **7D** (docs only): living docs mark `context-policy.json` RETIRED and name the typed keys;
  DESIGN §15 documents the 7B executor.
- **7E** (fix, Step 7B regression): the default operation id is now PER BOUNDARY
  (`random-hex-<session>-<sha256(canonical payload)[:12]>`), derived through the same
  `_executor_operation_id` in both executors after the payload is known; a second `ctl compact`
  in one session no longer replays the first run's receipt (previously it wrote nothing, launched
  nothing and exited 0 with the old handoff/pid). A replay reports `replayed: true` and
  `launched_at` from the original receipt (never `now_utc()`).

### CTL-238: the limit-aware, probe-free route picker (2026-12-28)
- Slices 1–4 merged (`57d0de69c`, `c7fa0a75f`, `049f5d545`, `2e88f8035`, `460d61046`); slice 5 is
  docs only (this entry, `docs/design/agctl/DESIGN.md` §16, `scripts/controller/README.md`,
  `scripts/controller/docs/CONFIGURATION.md`, `agctl/README.md` + `agctl/docs/{DESIGN-GUIDE,CONSUMERS}.md`,
  backlog CTL-238).
- `agctl/src/agctl/selection.defaults.toml` (shipped `[[selection]]` policies for
  `controller`/`implementer`/`reviewer`/`series-reviewer`); `agctl limits --from-shell <file>` joins
  `ctl-limits.sh --json` into `agctl-limits/1` observations/hints (`limits_shell.py`, pure, never
  probes); `scripts/controller/ctl-pick.py` (`ctl pick`, exit 0/2, `AGCTL_LIMITS_JSON` seam,
  `receipt: pick …`); `lib.sh` `controller_pick_query`/`controller_pick_field`/
  `controller_pick_receipt` seam; picker wired into `pi-ctl-launch.sh`/`claude-window.sh` (fresh
  controller starts) and `h-pi-job.sh`/`h-codex-job.sh`/`h-claude-job.sh` (fresh job/review
  launches): `CTL_PICK=on` (`.env.controller`, shipped `on`), `mode=new` only, caller-origin keys
  via `agent_role_origin` skip (so review wrappers' exported values skip and resume never
  re-picks), a refusal keeps the static default with one explanation line. Documented limits:
  `review-sol` model/effort divergence (`gpt-6.2-sol`/`medium` in `routes.defaults.toml` vs
  `gpt-6-sol`/`xhigh` in `.env.controller`) is a stated fact, not resolved; selector hints
  (`blocked_until`) not used in ranking.

### CTL-239: a controller pane returns to a live shell when its harness exits (2026-12-28)
- Operator, 2026-12-28: "the current pane is used (ok), but on exiting the harness, the pane/shell is
  dead, instead of just returning to the previous shell".
- Implementation (`c92abc81a`): `lib.sh` `controller_shell_quote`,
  `controller_pane_exit_shell_hook` (pane-scoped one-shot `set-hook -p -t %N pane-died` payload:
  `@vbpub_harness_exited=1`, self-unset, `remain-on-exit off`, `respawn-pane -c <cwd> -- <shell>`;
  stale marker cleared at launch; refuses non-`%N` pane and `;`/newline in the shell command) and
  `controller_pane_harness_exited` (dead pane OR marker=1). New config key `CTL_PANE_EXIT_SHELL`
  (`.env.controller`, `pane.exit_shell` in agctl defaults/key-map). Launchers `claude-window.sh`,
  `pi-ctl-launch.sh`, `codex-tmux.sh` register the hook; waiters `claude_wait_ready`, pi
  `pane_alive` (launcher + waiter), `route-relaunch.sh`, `ctl-relaunch-run.py`, `ctl-pane.sh`,
  `codex-tmux.sh --steer` read the marker.
- This follow-up (S3): `resume-lib.sh check_pane` refuses a marker=1 pane at once (no 30-minute
  wait for a prompt box on a bash prompt); witnesses in `test-compact-resume.sh`,
  `test-clear-resume.sh`, `test-pi-resume-helpers.sh`, `test-claude-window.sh`, `test-pi-ctl.sh`;
  docs here, README and `docs/CONFIGURATION.md`; backlog rows CTL-237/CTL-239 marked.
- NOT covered: `codex-window.sh` (the codex CONTROLLER launcher, CTL-236) was written in parallel and
  merged after `c92abc81a` without the hook; it needs the same three call sites plus a
  `codex_wait_ready` marker read (tracked as the open remainder of CTL-239).

### Topic-only controller namespace: legacy `role` compatibility removed (2026-12-28)
- The 2026-12-27 `role` -> `topic` rename shipped with temporary compatibility; it is now removed
  at the operator's direction ("remove legacy compat `role` things, only `topic` now, also in
  tests, parameters, docs"). Only `topic` exists for the controller namespace:
  - CLI: `ctl-start.py`, `ctl-session.py`, `ctl-compact.py`, `ctl-persistence.py`,
    `ctl-state-edit.py`, `ctl-state-rotate.py`, `claude-window.sh`, `pi-ctl-launch.sh` accept
    `--topic` only; the former controller-namespace `--role` flags are REFUSED (argparse exit 2).
    `-r|--role implementer|reviewer|series-reviewer` (`AGENT_ROLE`) is untouched.
  - Carriers: `CTX_TOPIC` and `PI_CTL_NAME` only; `CTX_ROLE` is exported by nothing and read by
    nothing. Session record: `<state>/sessions/<id>/topic` only (writers write `topic` only;
    readers ignore a legacy `role` marker). `sessions/index.tsv` format unchanged.
  - `resume-read.sh`, `ctl-session-dir.sh`, `hooks/ctx-hooks.py`, `pi-ctl/core.mjs` (pi
    deriveRole/recordRoleForSession) follow the same rule.
  - Tests updated with witnesses proving the removed compat (legacy `role` marker ignored,
    `CTX_ROLE` ignored, controller-namespace `--role` refused); docs and skills updated.

### `ctl start` / `ctl resume` semantics, `--topic`, pane targeting, prose seeding; `ctl new` removed (2026-12-27)
- `ctl start` is a FRESH conversation bound to a controller topic; with `--topic` it auto-creates
  STATE.md/PRIME.md and registers a fresh session id (`claude --session-id`), using `ctl-start.py`
  (the old `ctl new` creation code). `ctl resume` continues the SAME conversation (`--resume`).
- Controller namespace renamed role -> topic: CLI prefers `--topic` with legacy `--role` aliases;
  `CTX_TOPIC` preferred over `CTX_ROLE`; session marker written as `topic`, readers read `topic`
  then legacy `role`; `sessions/index.tsv` format unchanged (no live data migration).
- Pane targeting for claude and pi controller launchers: default current tmux pane, `--pane
  %N|name` to an existing dead or shell pane (shell list `CTL_PANE_SHELL_COMMANDS` in
  `.env.controller`), `--new-window`, `--ignore-tmux` (WARN outside tmux; refused with
  `--prose-from`). Live harness panes refused (exit 2); remain-on-exit set before respawn.
- `--prose-from <old-session-id>` renders bounded prose via `ctl resume-prose`'s extractor, saves
  `<session-dir>/seed-prose.md`, and pastes the fenced block into the composer UNSENT (no Enter).
- `ctl resume-prose` gained explicit `--session-id`/`--prose-from-id` resolution across
  claude/pi/codex stores; `ctl new` is removed as an operator verb.

### `ctl compact` writes where the READER looks, so a compaction reaches its own successor (CTL-164, 2026-12-23)
- **The verb wrote `<--state-dir>/…` while `resume-read.sh` prints the registered SESSION directory.**
  `ctl persistence` and `ctl-hygiene.sh` have resolved a role's files through `role_base()` since
  AGC-71/T4; `ctl compact` never did. For any role with a `sessions/index.tsv` row those are two
  different files, so a compaction persisted a handover its own successor never opened — and read
  `DECISIONS.md` as ABSENT, over-stating every remaining cap (rollback: session DECISIONS 20,838 B,
  reported `has_decisions=False`, STATE cap 14,000 instead of the 12,250 the reader applies).
- **The fix is a NAME, not a second rule:** `compact_write_base()` delegates to `role_base()`, and the
  receipt now carries `write_base` / `write_base_source` / `caller_state_dir` so the resolution is
  read off a field instead of inferred. `--state-dir` still names the STATE; a caller who passes the
  session directory itself keeps that choice rather than having it re-derived.
- **Scope that was wider than the ticket:** the same root-literal moved `HANDOFF.md`, `STATE.md`, the
  rotation archive, the prompt, the guidance and the state-dir CLAIM, not only DECISIONS. Measured on
  this estate: cmru's role-dir STATE is 144,558 B (2026-12-10, frozen) while its session holds
  7,836 B (2026-12-22, live); rollback is 46,895 B vs 12,056 B. Witnesses drive the WHOLE verb (all
  elements land in the session dir, the caller dir gains nothing), pin the INERT case for a role with
  no index row, and pin the no-drift contract against `role_base`.

### Measured: no live pane carries a role carrier, so "export on the launch path" is not the fix (CTL-161 addendum, 2026-12-23)
- CTL-127 already shipped the export (`ctl new` prints `CTX_ROLE`, `claude-window.sh` forwards it).
  Measured on the estate: **7 of 7 Claude panes carry NO `CTX_ROLE`, NO `CTX_STATE_DIR`, NO
  `RESUME_READ_STATE`, and an EMPTY `pane_start_command`** -- every one started by hand. There is
  no launch path to export on, so the durable fix is a RECORDED role (read by `resolve_plan_role`),
  which belongs with CTL-163 because it changes that same derivation.

### `run-suite.sh`'s shellcheck gate no longer blocks every test (2026-12-23)
- The gate ran at line 117 and `exit $?`-ed before ANY test, so four shellcheck hits meant the
  controller suite reported nothing at all — including the hits CTL-156 introduced and this kit's own
  dead `local in_tree` (SC2034). Fixed the four (`ctl-doctor.sh`, `tests/test-resume-read.sh`, plus the
  three info-level SC2016 prose literals the file's own convention already disables elsewhere).
  Verified `shellcheck exit=0` on all 65 suite files.

### Filed CTL-163: a dead `main` controller still gets special persistence and overseer status (2026-12-23)
- The `main` role has been dead since 2026-11-24 (both sessions titled `vbpub-main-controller` last
  wrote then), yet `plan_path()`/`resolve_handoff()` give it a different plan/HANDOFF location
  (`<state>/../plan.yaml`, `<state>/HANDOFF.md`) than every project role (`<state>/<role>/…`),
  `resolve_plan_role()` makes an unconfigured session BE main, and `ROLE_RULE` tells every session it
  has a main controller to message. Filed CTL-163 (controller) + AGC-87 (agctl) with the fix shape,
  the migration of the stale root artifacts, and witnesses — NOT built here (it is a refactor whose
  reader and forced-yield allow-list must move together). Report:
  `.controller-state/agctl/reports/MAIN-ROLE-STALE-REFERENCES-2026-12-23.md`.

### The hook's staleness notes NAME the handover they read, so a wrong role is visible (CTL-161, 2026-12-23)
- **A `CTX_ROLE`-less pane was told MAIN's frozen HANDOVER was its own.** `resolve_plan_role()` falls
  back to `main` when no carrier is set, so `handoff_note()` (PreCompact) and the `STALE STATE` block in
  `pressure_note()` (PostToolUse) both measured `.controller-state/HANDOFF.md` — frozen 2026-12-12 —
  while the session's own `.controller-state/<role>/HANDOFF.md` was minutes fresh. Measured twice in
  production on 2026-12-22/23: `05:31Z (15391 / 15519 / 16123 min)`. The number was taken seriously
  because the note said `HANDOFF.md` and **named no path**.
- **The fix names the file (and, in the summariser note, the role):** `This session's role is \`{role}\`
  and the HANDOVER IT READ is {path}; …` and `STALE STATE: the handover you would carry is {path}, …`.
  A misdirected handover is now a fact the controller can check, not a number it trusts.
- Removed the unreachable `handoff is None` fallback (the block runs only when `handoff_age` returned an
  age, which it cannot do for `None`). Witness: `tests/test-ctx-hooks.sh` `pcn` / `stale-old` / new
  `10d3a`, RED-first against the old hook (fails `HANDOVER IT READ is`) and mutation-proven (bare
  `the controller's HANDOFF.md was last written` brings the suite back to exit 1).
- **The carrier half is NOT fixed here** (it needs the pane env on every launch path, `ctl compact`
  included); until it is, this is the safety half — see CTL-161.

### `review_adjudicate`: a review WITH complete text no longer exits 6 (CTL-146, 2026-12-23)
- **`NO-REPORT` was in the settled-FAILURE list, so it short-circuited the review-text test.** The class
  is `codex-impl.sh`'s word for "a `--report` path was given and the child wrote no file there" — a fact
  about the FILE. A consumer reads it as a verdict on the WORK, so a review whose complete answer was on
  disk returned **6 REVIEW-NOT-SETTLED** and wrote **no verdict at all**: a false failure no reader
  could see.
- **The ticket's mechanism was stale and was corrected by measurement.** `codex_extract_last_text` writes
  the child's last `agent_message` to `<run>.last.txt` on BOTH launch paths, and every `agent_message` in
  every stored stream (76/76) is `item.completed`-wrapped — exactly what that extractor reads. Nothing
  needed to write the text; something needed to look at it.
- The text now decides. The `--report` FILE question is settled afterwards by the caller that owns the
  path (`pi-review.sh`) or by a reader of the class. With NO text either, the verdict is **UNSETTLED plus
  a pointer**, never a final `REVIEW-NO-REPORT`: AGC-64 (binding) records that the body may be in
  `<run>.prime.md` or the worktree's own commits. `NO-REPORT` stays in the closed vocabulary — AGC-64's
  discriminator is additive, and `agctl/estate.py:111` reads the name.
- Witnesses: with text -> 0 (failed before the fix); without text -> 6 with the pointer; an EMPTY
  `last.txt` is not text either. The empty case is the lesson: the first fixture DELETED the file in
  every text-less case, so `-s` and `-e` were indistinguishable and a mutant relaxing them **passed the
  whole suite**. It is registered as `review-adjudicate-s-is-not-e.sh`. The pre-existing mutation pin
  was inverted — it rewarded reintroducing this defect.

### `ctl compact`: the documented BARE guidance no longer crashes (CTL-159 defect 1, 2026-12-22)
- **`--guidance-text` is documented OPTIONAL** (AGC-39: "omit it for a bare `/compact`", repeated in the
  verb's own help) and the four-file form dereferenced it unconditionally: `read_element_text(None)` ran
  `Path(None)` and raised `TypeError: ... not 'NoneType'`. The DOCUMENTED path crashed for every caller that
  omitted the flag. `--spec` hid it — that branch composes the guidance from its GUIDANCE section — so the
  defect was unreachable from the form most callers use and reachable from the one the docs describe.
- `read_optional_element_text` is the fix: `None` -> `""` (bare) and an ABSENT file -> `""` (also bare, because
  both mean "no guidance supplied"), while an existing-but-UNREADABLE file still REFUSES — an unreadable
  guidance is not an absent one, and silently treating it as bare would compact a session with guidance the
  caller believed it delivered.
- Witness: a test that drives the four-file form with the flag omitted, plus one on the read itself. Before
  the fix both fail with the TypeError for the defect's own reason.

### CTL-159 defect 2 WITHDRAWN: a handoff-first flow cannot safely reach `ctl compact`, and the refusal now SAYS so
- **The defect is real and it is ours:** `ctl handoff --block-file` (CTL-157) prepends #N, and the natural
  next step `ctl compact` carries that SAME block, so `prepend_handover_block` refuses it `ALREADY APPLIED`
  and the compaction can never run. Partial forms are refused too, so there was no path that both advanced
  the handover and compacted. The `ciu` peer hit it and fell back to `compact-resume.sh`.
- **I TRIED TO MAKE IT WORK AND WITHDREW THE FIX, because it cannot be made safe with today's state.** AGC-62's
  witness requires a re-run of the same payload to refuse, write nothing and LAUNCH NOTHING — the second run
  once compacted a pane the first had just freed. A handoff-first compaction and an AGC-62 re-run are
  INDISTINGUISHABLE from the state dir: both arrive with the block already in the file, and the compaction
  leaves NO record there that a launch happened. My attempt compared the payload against the prompt/guidance
  TARGET files, but those are written FROM the payload, so "already held" was true in the re-run only by
  accident of what a caller had written earlier. It satisfied AGC-62's test in the shape that test uses and
  was wrong in general.
- **WHAT SHIPS INSTEAD: the honest contract, stated where a caller reads it.** The refusal stands, it names
  the way out ("write the NEXT block"), and that way out is proven to work: prepend the block that orients
  the session now, then give `ctl compact` #N+1 as new work — one flow, two blocks. Or use `ctl compact
  --spec` and let it write the block itself. Documented in `ctl handoff`'s own help and in the
  `controller-handover` skill (rolled out; both paths `current`).
- **A test pins both halves**: the refusal fires, the message names the way out, and #N+1 over a file
  holding #N is accepted — so a successor cannot quietly widen the refusal into "always allowed".

### CTL-155 DEMOTED: remote sharding is refused for ASSAY lanes only, and that is correct (2026-12-22)
- **A peer reported "remote shards are impossible as the tooling ships"; that generalisation was WRONG, the
  peer retracted it, and I RE-VERIFIED the retraction rather than accepting it** — trusting a retraction is
  the same N=1 error from the other side.
- **The refusal is a LANE-KIND property, correctly.** `run_gate.py:23712` gates the forward parser on
  `lane["kind"]`: a `command` lane takes the words after `--` verbatim (no owned-flag check); only an
  `assay` lane reaches `parse_assay_forward`, where `ASSAY_FORWARD_OWNED` refuses. So `--shard` after `--`
  reaches topos/hostobs/command lanes and is refused for `ciu`/`ciu-gate`, which declare `kind = "assay"`.
  **`remote-gate.py:942-944` is not wrong and `ASSAY_FORWARD_OWNED` is not a bug.**
- **The real defect was ONE SENTENCE of documentation.** `remote-gate.sh:10-14` said the pass-through delivers
  `--shard` to "the lane's command flags (a lane must declare `accepts_args = true`)" — true for a command
  lane, misleading for an assay one. The docstring now names the split, which is the whole fix.
- **The peer's erratum, kept because it is the estate's recurring error:** it generalised N=1 (`ciu` refused)
  to N=all, then cited `run_gate.py:946` for a sentence that is not there — that line is
  `retained_record_problem`, about retained containers. The counter-case was in the code it was quoting.
- The ticket keeps a genuine FEATURE GAP (the renderer cannot place a flag BEFORE its `--` marker) but the
  "build both surfaces" framing is WITHDRAWN; nothing is built.

### `ctl handoff`: prepend ONE handover block WITHOUT compacting (CTL-157, 2026-12-22)
- **The gap:** `ctl compact --spec` was the only atomic handover form and it does EVERYTHING -- block +
  STATE rotation + resume prompt + pane compaction. A controller wanting to write a block and NOT compact
  had no verb, so it hand-assembled the file. The `ciu` peer's exact one-liner (`tail -n +2` through a `>`)
  chopped `#57`'s header with a dead `head -1` variable, **twice in one session, silently** -- the file
  stays valid markdown, only the numbering is wrong, and the handoff has no second chance.
- `ctl handoff --block-file <PATH>` **reuses `prepend_handover_block` verbatim** (it already inserts at the
  top preserving the file, refuses a skipped/repeated number, refuses an already-applied payload with its
  evidence, and writes atomically). The verb adds NOTHING to that logic; it only makes it **reachable
  without compacting**. `--check` reports the ENUMERATED sequence and refuses a hole or a duplicate;
  `--plan-only` previews.
- **THE GATE ENUMERATES, IT DOES NOT COUNT** -- `#58 #56 #55` is three headings and a hole. The receipt
  echoes the enumerated numbers so a caller sees the numbering it produced.
- **A design flaw the verb found in its own gate, on this role's real HANDOFF:** first run refused with
  `missing [1..18, 28, 41, 42, 44, 46, 62]` -- but handoffs are ROTATED, so a live file legitimately starts
  at `#19`. Counting `1..highest` called archived history damage and would have refused every healthy file
  in the estate. The window is now **LOWEST-present..highest**; the same run reports only the six REAL
  holes (28, 41, 42, 44, 46, 62).
- **The `tail -n +2` baseline is a FAILING test**, and its first draft was wrong in a way worth keeping: a
  handoff WITH a `# handoff` preamble makes `tail -n +2` HARMLESS (it drops the preamble). The peer's file
  began with a BLOCK HEADER, where line 1 carries the header AND its marker -- so #N vanishes whole while
  `grep -c` still says 3. Both fixtures exist now.
- **Six mutants killed.** One needed its own new test: hard-coding `contiguous: True` SURVIVED, because the
  verb refuses to write a holed file, so every successful receipt is contiguous anyway. A flag nothing can
  falsify is decoration; the falsifying path is a PRE-EXISTING hole whose next number is still highest+1.

### STATE is served by the direction the FILE declares, and says which end it served (CTL-156, 2026-12-22)
- **The defect was a DISAGREEMENT ABOUT DIRECTION, not a size.** `ctl compact`'s `append_state_section`
  writes the newest section at the END; `resume-read.sh` served STATE as a HEAD slice. Over cap a successor
  therefore got the OLDEST entries and lost the newest -- exactly where the goal, the in-flight identifiers
  and the next action live. Reproduced in a 7-section fixture: served 1-5, omitted 6-7. On a real role the
  cleared GOAL sat at the top precisely because it was written first.
- **Direction is DERIVED from the file.** Dated headings: the end holding the maximum is the newest.
  A standing undated block above the first dated heading marks a hand-curated STATE (this estate has them),
  and that file is served from BOTH ends with the middle omitted. Everything else serves the head.
- **`--` and NEITHER hard-coded direction passes:** a blind tail slice cuts the standing `## GOAL STATUS`
  block; a blind head slice cuts the goal. Both are mutation-killed by their own fixture.
- **Every over-cap slice now STATES which end it served and NAMES what it omitted**, and the advice is the
  controller-judgement sentence: `ctl persistence --release` is the ONE mechanical relief; which of a
  controller's own sections to retire is the controller's. `state_oversize` was DELETED rather than left
  dead carrying the rejected "shorten it to what the next session needs".
- **Test-quality findings kept deliberately:** mutation exposed an EQUIVALENT mutant (two branches both
  printing `head`), now one branch and mutant-killed; the newest-FIRST branch had no fixture at all; and
  `state_slice` reads its OWN buffer instead of the shared `$TMP`, because a slice whose output depends on
  what the previous slice left in a scratch file is a coupling only a two-slice read reveals.

### `ctl persistence --release`: a pointer stub is now removable by a VERB (CTL-153, 2026-12-22)
- `--move` leaves a 175 B pointer stub in the live file, and the body it points at is already in the
  archive. There was **no verb that removed the stub**, so a controller that compacted often accumulated
  them: this role reached **21 stubs costing 3,607 B of a 22,338 B STATE (16%)**, with all 78 bodies sitting
  in `STATE-archive.md`. The only way to shed one was to hand-edit the file — the operation this verb exists
  to replace.
- `--release` removes every stub whose body is **PROVABLY in the archive**, matched on the heading TEXT the
  archive's own move header declares (the positive control). A stub whose body the archive does not name is
  a **REFUSAL that names the section** — removing it would delete the only route to text that exists nowhere
  else, and *what STATE keeps is the controller's judgement* (`docs/design/agctl/
  DECISION-2026-12-22-state-is-judgement-not-quota.md`, point 2: mechanical only where provable).
- Plan-then-apply holds: every stub is decided before the first byte changes, so a refusal releases nothing.
  `--plan-only` reports the state the call WOULD leave. `--release` may share a call with `--move`, so a
  section can be moved and an older stub shed in one claim.
- **Applied live, lossless:** this role's STATE went **11,909 -> 5,733 B**. Verified INDEPENDENTLY of the
  tool's own receipt: all 21 headings still have archive bodies, all 3 live sections survived byte-identically.
- **Seven mutants killed**, each by an assertion that fails for its own reason: release-writes-nothing,
  release-skips-the-positive-control, unprovable-stub-tolerated, preview-writes, release-eats-live-sections,
  preview-geometry-reads-the-old-file, remaining-measured-on-unreleased-text.
- **A test that spells a CAP is a test of the defaults file.** CTL-153's four pre-existing siblings failed on
  clean `main` because they hardcoded `13,125`/`15,000` after the caps moved to `12,250`/`14,000`; they now
  read `effective_state_cap()` from the one place the arithmetic lives, so a legitimate retune cannot break
  the suite again.

### The resume-read caps are TARGETS, and the handover block gained its forward-oriented standard (2026-12-18)
- **Operator rule, now doctrine and not just a comment:** every `RESUME_READ_CAP_*` is a TARGET. Nothing
  refuses a write on a byte count; a slice over its cap is printed with the cut announced (AGC-71), never
  rejected. Do not shave bytes by hand — MOVE content out with `ctl persistence --move`, or re-measure the
  split (`fit_caps` redistributes a FIXED `RESUME_READ_TOTAL`, so raising one cap lowers another).
- `RESUME_READ_CAP_BLOCK` **3000 -> 4000**, paid for by `RESUME_READ_CAP_STATE` **15000 -> 14000**. The plain
  topic shape still sums to exactly 28000, so nothing scales; a topic WITH a DECISIONS.md prints block
  `2625 -> 3500` and state `13125 -> 12250`. The trade is right because STATE is the slice a successor can
  ROTATE while the handover block is IMMUTABLE once written. **A first attempt that raised BLOCK alone left
  the no-DECISIONS shape at 29000 and made every plain read silently scale — `test-resume-read.sh` caught it.**
- The handover block's authoring standard is now stated where a writer looks (`ctl-compact.py
  --handover-block` help) and in `agctl/docs/CONTROLLER-PRIMER.md` §3: name the NEXT ACTION exactly, give a
  READ ORDER, list every in-flight identifier with the file or verb that checks it, and state DO-NOT lines
  with their reason. A block naming only what HAPPENED is a history, not a handover.
- Four test suites had pinned the old cap values by literal; they now derive them from `.env.controller` (the
  one place a default may live) or assert the `> effective cap N B` shape, because STATE and BLOCK are ONE
  budget and a literal fails for a reason unrelated to the defect each check guards.

### Keepalive resolves a providerless real record by its unique model (AGC-65, 2026-12-18)
- `controller_policy_keepalive_window` (`lib.sh:512`) resolves the exact `observed[provider][model]` when the
  record names a provider, and otherwise resolves by `requestedModel` ALONE only when exactly one provider claims
  that model. Zero claimants and multiple claimants are both `unknown`: ambiguity is refused, never guessed, and a
  named provider never falls back to the model-only rule. The policy stays structurally keyed by provider and
  model; the operator's 110/100-minute DeepSeek values stay in `ctl-keepalive.sh:26-27` as provenance the suite
  asserts the policy arithmetic against.
- `ctl-keepalive.sh` `handle` (`:198`) no longer refuses a route whose record has no provider. A real assistant
  record carries NO `provider` field (measured: 65 transcripts, 24,117 assistant records -- `requestedModel` on
  24,081, `promptCacheRequested` on 24,073, `provider` on none), so the earlier version of this fix armed NOTHING
  in production: it did not narrow DeepSeek, it removed every ping, worse than the wrong-age defect it replaced.
  `requestedModel` and `promptCacheRequested` stay in the gate because their absence is a real gap.
- `tests/test-ctl-keepalive.sh` `a_rec` (`:101`) no longer fabricates `"provider":"anthropic"`; the fixture now
  emits the production shape and the whole suite exercises the providerless path by default, plus an
  explicit-provider arm, a known-provider-exact-miss arm and an ambiguity arm (a copied policy where two
  providers claim one model).
- `analyze`'s output shape is asserted FIRST in the test file, field by field (7 fields; positions 5/6/7 =
  requested TTL, `requestedModel`, provider), and the file stops there when the shape is wrong. Downstream of a
  `fail`-able scenario, a mutant that dropped the requested-TTL field shifted the positional read and died as an
  unrelated `happy path call sequence`; it now fails naming the absent field.

### Admission ticket is released before the wait, not after it (CTL-62, 2026-12-18)
- `remote-gate.sh` took the `<host>.admit` ticket ONCE, before the whole acquire loop, and dropped
  it only after the loop — so a caller that wanted a slot it could not get held the ticket across
  every `sleep 5` for up to `admit_deadline` (7200 s shipped). One heavy lane then blocked EVERY
  other caller from even CHOOSING slots: anti-starvation had become head-of-line blocking.
- The ticket is now taken for ONE SELECTION PASS and `flock -u`'d before the sleep and before both
  `break` paths out of the pass. The guarantee it exists for is unchanged where it is needed (two
  callers cannot split a free set between them INSIDE a pass); the cost is the one the ticket
  always named — a caller may be beaten to a slot by a batch of lighter ones, which is a wait the
  deadline bounds and the progress line reports.
- `acq_utc` is declared once at the top (the script runs under `set -u`) and set once inside the
  first pass, so a later pass that adds a slot cannot restamp the run as newer than it is.
- WITNESS: `test-remote-gate.sh` holds ALL FOUR slots, launches a waiting caller, and requires
  `flock -n <host>.admit` to be FREE. Measured both ways — the pre-fix wrapper FAILS it in 75 s,
  the fixed wrapper passes the whole file in 99 s. The witness reads the LOCK, never a clock: a
  wall-clock version measured 5 s, which is the acquire loop's own `sleep 5`, so a clock cannot
  distinguish a held ticket from a correct park. Slot 4 is held by a SIBLING `bash -c`, because a
  descriptor opened in the test's own shell is inherited by the caller it forks and an inherited
  copy keeps the flock.

### `ctl compact` serializes plan-and-apply (A5, 2026-12-18)
- One `O_CREAT|O_EXCL|O_NOFOLLOW` claim (`<state_dir>/.ctl-compact.claim`, mode 0600) is held
  across BOTH the plan half and the apply half and released in a `finally`, so a second
  `ctl compact` on the same state dir refuses loudly naming the holder's pid instead of planning
  against a tree the first is halfway through applying. Measured on the pre-fix code: two
  concurrent plan-only calls both returned `written == 4` for one HANDOFF.
- The claim identifies its holder as `<pid> <kernel start ticks>` and the ticks are COMPARED, so
  an orphan left by a killed process is RECLAIMED by the next caller and a recycled pid cannot
  impersonate it — one kill can never make a state dir uncompactable. The claim is also refused
  as a write target (`--log .ctl-compact.claim` would have put element text into the guard, whose
  own `finally` would then delete it).
- The launch stays OUTSIDE the claim deliberately: `Popen` starts a detached helper, and holding
  the claim past it would serialize the helper's whole life rather than this verb's writes.
- The limit is stated, not engineered away (**CTL-130**): four `write_atomic` renames are each
  atomic and the SET is not, so a kill between two can leave a later element unwritten. The plan
  half is exact-once, so a REFUSAL changes zero bytes and frees the block number it would have
  spent — the guarantee the review asks for. No journal, no pending files, no replay.

### A `--report` path reaches the agent's prompt (AGC-64, 2026-12-18)
- `--report` was validated (absolute) and then checked for existence at the end, but its value
  never reached any prompt. An agent that learned the path only from a caller's brief — or not at
  all, when the brief named it relatively — could write a complete, high-quality report to a sane
  location and be stamped `NO-REPORT`: a successful run reported as a missing one, which is the
  label a controller reads first. The path is now stated in the launched prompt and in the
  empty-completion continuation, and so in a review's.
### REVIEW-2026-12-14 units 5-7: compaction and restart (2026-12-18)
- **`ctl compact`'s STATE rotation measured the wrong text.** The candidate test built
  `merged[:candidate] + merged[candidate:]`, which is `merged` again — the slice cancels — so every
  section before the newest was sized at the WHOLE file's length and no candidate could ever
  qualify: rotation was all-or-nothing, and the pointer prepended afterwards was never counted, so
  a "rotated" live file could land back over the cap it had just been measured against. It now
  measures `pointer + merged[candidate:]` (the text actually written, built once and reused) and
  walks candidates OLDEST-FIRST, because the review's named defect is OVER-rotation.
- **`ctl-session-dir.sh` refused the honest first session of a fresh checkout.** Containment was
  already measured on the resolved path, but `realpath -e` fails on components that do not exist
  yet — and this script's own `mkdir -p` is what creates the sessions root — while the root
  fallback used the caller's SPELLING, which is the textual comparison the check exists to
  replace. Both sides resolve with `-m` now. `--id a/b` is refused by name: it joins to
  `sessions/a/b`, INSIDE the root, so containment cannot see it. Dangling leaf symlinks are still
  refused by name; resolvable ones are measured by their TARGET.
- **An unconfirmed `/clear` typed the successor prompt anyway.** `h-claude-new.sh` sent `/clear`,
  polled for the cleared marker, and on failure printed `WARN` and typed the long successor
  prompt into whatever state the pane was really in — on a failed clear, the OLD conversation, so
  a brief written to replace that context was pasted into it. It now exits 8 and sends nothing;
  re-running it is a plain retry. Exit 8 is new (7 is the per-pane lock) and the header's exit
  map says so.
  The Pi path is deliberately UNCHANGED and is not the same defect: `pi_fallback` defaults on and
  types the prompt on give-up (exit 9) because CTL-113 measured the opposite outcome — refusing
  there left a pane dead and forced the operator to hand-write the prompt. A prompt may be
  refused where the pane stays recoverable.
### The decision file gets the life cycle STATE already has, fired at pre-compaction (AGC-60, 2026-12-17)
- `ctl decisions` is the verb that EXECUTES a disposition the controller picked. `ctl decisions --state-dir DIR`
  prints the disposition report for one live `DECISIONS.md` and writes nothing: per entry, `retire` (it retired
  itself by an `implemented-in:`/`revoked:`/`superseded-by:` LINE or a retired `status:`), `fold-candidate` (its
  body names a TRACKED path that exists, so the durable knowledge may already live in a doc) or `keep`
  (everything else, INCLUDING every entry that is merely old). `ctl decisions archive <ID>` rotates exactly ONE
  retire-class entry, whole and losslessly, into `DECISIONS-archive.md`, and leaves ONE pointer line at the top of
  the live file naming the archive and the ids moved. There is no bulk form and no `--retired`: a verb that picks
  its own entrants is the pruner this package exists not to build. Every refusal (an unknown id, a duplicated id,
  a `keep` or fold-candidate entry, the last remaining entry, a name that leaves the state dir) is decided before
  the first write, so a refusal leaves both files byte-identical.
- `ctl compact`'s receipt gains `decision_dispositions`: the same report, computed in the PLANNING half
  (`write=False`) and ADVISORY by construction — it never refuses because of what an entry says, never writes,
  and the byte cap is a measurement BESIDE the dispositions, never a trigger. The pre-compaction boundary is the
  host because that is where the information is; a byte cap fires long after the memory of WHICH entry could go
  has decayed.
- hygiene D1's message names the DISPOSITION and the verb: with a retire-class entry present it names the id and
  `ctl decisions archive <ID>`; when the only finding is old entries it says "age is never a reason -- an entry
  may need folding into a tracked doc, or nothing". D1 stays report-only, and the test asserts that a run leaves
  the decision file byte-identical and creates no archive.
- the entry parser is ctl-hygiene.sh's, literal for literal (`ENTRY_HEADING`, `STATUS_LINE`, `KEY_LINE`,
  `ENTRY_DATE` and the retired-status vocabulary), and a test compares the module's own pattern strings against
  the shell file so the two cannot drift.
- `resume-read.sh` gains NO archive reader: `DECISIONS-archive.md` is not printed, so a successor does not pay for
  closed decisions forever. The live file's pointer is what a reader follows.
### One `--` is enough, and the dry run shows the argv (2026-12-16, AGC-54)
- `remote-gate.sh`'s documented pass-through `[-- extra run-gate args]` could not deliver a LANE-level flag: the wrapper
  inserted the `--` separator once (for `remote-gate.py`'s own arguments) and the rendered job then put the caller's
  pass-through words straight after the lane word, i.e. in run-gate's OWN option position, so run-gate refused them
  (`--shard, --merge-shards, … are assay-only; lane 'r2' has kind 'command'`) and a six-shard launch returned
  `verdict=ERROR exit_code=2` on every shard. The job now inserts run-gate's end-of-options marker itself
  (`args+=(-- "${EXTRA[@]}")`, `scripts/netcup/runner/remote-gate.py`), and a caller-supplied leading `--` is stripped
  in BOTH layers (`remote-gate.sh` after its arg loop, `lane_extra()` in the runner) so the one-marker and the older
  two-marker spellings resolve to the same `EXTRA` array and the same argv. Both layers are needed: this file is run
  from its checkout, the runner is snapshotted from `origin/main`. The usage line therefore names the pass-through
  `[-- extra lane args]`: every word after `--` is a LANE word, and run-gate's own options are the named options
  (`--base`) -- a run-gate option can no longer ride the pass-through, because the wrapper will not duplicate
  run-gate's option vocabulary to tell the two apart.
- `CONTROLLER_REMOTE_DRYRUN=1` now prints the resolved pass-through (`remote-gate.sh: EXTRA [<word>]...`) and the argv
  it produces (`remote-gate.sh: run-gate argv: <lane> [<--base> <sha>] [<--> <extra...>]`), which is the question a dry
  run is needed for. The comparison base is printed as the commit the runner hands the job.
- Tests: `tests/test-remote-gate.sh` (both spellings through the wrapper reaching ONE identical pass-through array, and the three
  dry-run shapes), `scripts/netcup/tests/test_remote_gate_repos.py::test_one_marker_pass_through_delivers_a_lane_flag`
  (the argv the rendered job really hands run-gate, whose one-marker assertion fails on the old template), and the
  existing `test_job_places_bundle_base_before_run_gate_pass_through` still kills
  `remote-gate-base-after-pass-through` (its mutation target was re-spelled to the new template lines).

### `ctl new` accepts the registry's real rows, and the launch carries the role (2026-12-16, AGC-59 + CTL-127)
- `ctl-new.py account_labels` accepts a `account-home.py --list` row whose provider and/or home is EMPTY:
  the real first row is `anthropic:subscription<TAB><TAB>`, so requiring every field non-empty refused
  EVERY `ctl new` call at line 1, before the caller's account was reached, for every project and account.
  An absent field stays absent (a placeholder such as `none` was rejected); only a row with an empty LABEL
  or a field count other than three is refused, and the message names the line AND the rule it broke.
- The printed launch line now exports `CTX_ROLE=<project>`, and `claude-window.sh` forwards it into the
  pane beside `RESUME_READ_STATE`/`CTX_STATE_DIR`. A Claude project controller launched by `ctl new`
  therefore resolves its own role, so the forced-yield allow-list permits `<state>/<role>/plan.yaml` instead
  of main's (AGC-43); the hook's permitted roots are not widened.
- Witnesses: `tests/test-ctl-new.sh` (a fixture `--list` in the real shape — both-empty first row, one
  empty-provider row, one empty-home row, plus an empty-label and a two-field malformed row — and the
  end-to-end launch on the both-empty row) and `tests/test-claude-window.sh` (the role reaches the pane).
  `test-claude-window.sh` ran in no lane before this change, so `tests/run-suite.sh` now runs it: a
  witness the lane never runs can regress silently.
### AGC-55: a lane is now alive, unique and weighed on measured CPU (2026-12-16)
- `remote-gate.sh` refuses a second launch of the same `(project_dir, lane)` while the first is LIVE: **exit 79**, naming
the existing run, its owner and the escape. run-gate keys its in-flight record by that pair and a second caller FOLLOWS
the first one instead of starting its own container, so both stream one live log and the duplicate looked exactly like
success. The refusal reads a per-run claim in `$CONTROLLER_HOME/remote-gate-claims/<run>.json` whose owner is a
CONJUNCTION (pid + `/proc/<pid>/stat` start time + pid namespace + boot id): a foreign namespace or boot reads UNKNOWN and
counts as live (fail-closed), a same-namespace absent or reused pid reads dead, and a finished claim blocks nobody.
`--adopt` is the explicit opt-in and says which live run it shares. The run's own record identity (the output directory,
log path, run directory and the pre-existing-record refusal) joined the run name AGC-56 builds before admission, so a
duplicate is refused without waiting for a slot.
- Liveness the CALLER can read (the `suite` lane is silent by construction, so silence is not evidence): the host job
writes `<utc> phase=<phase> pid=<pid>` every 10 s and the wrapper keeps
`$CONTROLLER_HOME/remote-gate-liveness/<run>.heartbeat` (also `heartbeat` inside the run directory) with one of four
states — `working`, `stalled` (the same stamp for `CONTROLLER_REMOTE_HEARTBEAT_STALL_READS` consecutive reads),
`absent`, `unreachable`. A failed read is never reported as a stalled worker, and a stall is counted in READS, not seconds.
The final log and the stdout `liveness:` line carry the summary and the record path.
- Admission gained a CPU term weighed on MEASURED demand: the weights table's optional third column, else the project's
committed `run-gate.footprint.json` at the judged commit (`cpu_cores.avg_median`, falling back to `max`), against
`CONTROLLER_REMOTE_CPUS`. `resources.cpus` stays unread: it is the shared environment cap and overstates real demand
about 3x. An unmeasured lane adds no CPU term and the admission line says `cpu unmeasured (...)`.
- One exit trap does both: it rewrites the claim with `finished_utc`+`rc` and releases AGC-56's holder records through
`close_slots --release` (the occupancy record stays advisory; the flock stays the truth), then removes the scratch worktree.

### Admission occupancy is readable, and the record says who holds it (2026-12-16, AGC-56)
- New read-only verb `remote-gate.sh status --occupancy [host-alias]`, forwarded unchanged by `ctl gate-slots`. Per host it prints `HELD` (with the holder's pid, run, weight, started_utc and controller home when a record exists) or `FREE` per slot, the transient `admit:` ticket line, and a count; with no alias it reads every host in `CONTROLLER_REMOTE_GATE_HOSTS`. It takes each slot's flock with `-n` and drops it at once, so the read is never an admission and never blocks the next lane.
- The acquisition loop now writes `<host>.slot<N>.holder` beside each slot it takes (one `KEY=value` per line: pid, run, weight, started_utc, host, slot, controller_home) and `close_slots --release` removes it on release, only in the process that owns the slots. The record is advisory; the flock stays the source of truth, and the reader reports `STALE-RECORD` when a record survives a free flock instead of believing it. A slot file it cannot open is `UNREADABLE`, never `HELD`. The run name is now built before admission so the record can name the run.
- The header (`remote-gate.sh --help`) states the trap: `ls -la` on a slot file answers a different question than "is it held" (measured 2026-12-16: one mtime value covered a held and a free `v1001` slot), and `/proc/locks` reports provably held inodes as free. `controller_home` is carried for a later two-home reconciliation (AGC-30 stays open and is not changed here).
- Witness: `tests/test-gate-occupancy.sh`, registered in `tests/run-suite.sh` (a real dry-run acquisition holds a slot, announces itself on a FIFO, and the checks synchronise on that write, never on a clock).

### The plan is read, and the one plan path the hook permits is the role's own (2026-12-16, AGC-43)
- `resume-read.sh` prints a new PLAN slice for `main` and for every derived project role: header with the path,
  the file's bytes and its cap, the head-truncated text, and `plan: none at <path>` when the file is absent
  (plus `unreadable` and `unavailable` for a file it cannot read and a derivation that could not run). The plan
  is git-ignored state, so a missing or unreadable one never fails the read. `RESUME_READ_CAP_PLAN=1500` is the
  new committed cap; `RESUME_READ_TOTAL` rises by exactly that (26,500 -> 28,000), so no existing cap changes
  in the plain shape and `fit_caps` still scales the shapes that exceed the budget.
- The path is DERIVED, once: `hooks/ctx-hooks.py plan_path(state, role)` gives main `<state>/../plan.yaml` and a
  project role `<state>/<role>/plan.yaml`, and `resume-read.sh` asks it (`plan-path <role>`) instead of spelling
  the rule in bash. That was 0 occurrences of `plan.yaml` in the reader before this change: no resume read a
  plan, for any role.
- The forced-yield allow-list builds its writable roots from the same function: a project role may write its
  own plan and NOT `<state>/../plan.yaml` (main's), and the refusal names the file it refused plus the role's
  own path. The role comes from `CTX_ROLE`, then a managed pane's `PI_CTL_NAME` (`vbpub-<role>`), else main; a
  launch that exports neither still resolves to main (CTL-127 names the remaining gap).

### AGC-38 receipt ownership, path safety and agctl classification (2026-12-16)
- The receipt bypass now requires the exact live parent to have `/proc` argv for this controller's review wrapper and the same run name; caller-written PID/tick claims alone no longer establish ownership. `h-pi-review.sh` classifies `.review-d` before any write, refuses symlinks/unsupported shapes, and also refuses a dangling `before-state.txt` link.
- `agctl` now exposes receipt, legacy-material, material and anomaly classes in estate run details. Legacy material and anomalous paths cannot be presented as ordinary ended runs; dangling symlinks are classified by `lstat`.
- The removed `PI_REVIEW_WRAPPER` production switch intentionally remains as a test-only forgery in `tests/test-pi-impl.sh`; the fixture must set that exact obsolete name to prove it cannot bypass evidence checks. Thus grep matches in tests/changelog are expected, not a production reference.

### Review material and receipt have distinct paths (2026-12-15, AGC-38)
- The bulky review material is now `<run>.review-d/`; `<run>.review` remains the receipt. This avoids the file/directory collision while preserving the name readers already spell. Existing `<run>.review/` directories are not migrated; resume treats them as legacy review-mode evidence, while shell receipt readers report them as anomalies.
- `review_receipt_pending` fails closed when it cannot write, and `h-pi-review.sh` refuses before launching. `job-check.sh`, `job-status.sh`, and `ctl-status.sh` distinguish regular pending receipts from non-file anomalies and name the concrete path.
- Forced reuse archives both review paths with the retired run, so a killed wrapper's stale receipt and the prior material cannot affect the new run. `agctl`'s `EXTENSIONS` is unchanged; its scanner skips the `.review-d/` directory.
- Witnesses cover simultaneous material/receipt creation, failed claims, legacy-directory anomalies, stale-receipt forcereuse, and the scanner's directory behavior.

### AGC-38 fix round 2 (2026-12-15)
- Removed the caller-forgeable `PI_REVIEW_WRAPPER` bypass. The child recognizes the wrapper's current receipt/material only when the pending receipt's owner PID and start ticks match its live parent; direct environment values cannot suppress evidence checks.
- Centralized receipt/material shape classification in `lib.sh`: legacy `.review/` and current `.review-d/` directories are mode evidence, `.review` regular files are receipts, and symlinks are anomalies even when dangling. Failed receipt claims occur before material rendering, and Codex name preflight now uses the same classifier.
- The file-backed `agctl` scanner intentionally continues to ignore directory-shaped material; shell status/check readers flag it as an anomaly. Documentation records this difference. Regression witnesses cover direct flag forgery, legacy resume/retirement, failed-claim cleanup, Codex receipt-only collision, and dangling symlinks in all three readers.

### A review's completion is its OWNER's receipt, not the child's `.done` (2026-12-15, AGC-30 #4)
- `h-pi-job.sh` writes `EXIT=<rc> OUTCOME=<class>` as `<run>.done` the instant the reviewer's
  process settles, but `h-pi-review.sh` launches that child **in the background** and adjudicates
  only afterwards: it compares the reviewed tree and only then saves the report and can append
  `REVIEW-MODIFIED-TREE` / `REVIEW-NO-REPORT` / `REVIEW-BUDGET` / `REVIEW-NOT-SETTLED`. A poll
  inside that window read `FINISHED EXIT=0 OUTCOME=SUCCESS` for a review about to be refused.
- **The review owner now claims `<run>.review` BEFORE the launch**, and clears it on every way
  out — an `EXIT` trap rather than a list of exits, because this wrapper has twenty of them and
  one missed exit would leave a name pending forever. (Bash runs an `EXIT` trap on `TERM`, so a
  killed wrapper still clears its claim; a `KILL` leaves the receipt, and the readers call that
  `orphaned` rather than inventing a verdict from a dead owner.)
- **All four readers consult it FIRST**, before `.done` — that ordering is the fix, since the
  child writes `.done` inside exactly the window the receipt covers: `job-status.sh` prints
  `REVIEW-NOT-ADJUDICATED (pending|orphaned|stale …)` instead of `FINISHED`; `ctl-status.sh`
  prints the same word in its row; `runs.py state()` returns `active`; `job-check.sh` calls it
  **RED**, because a verdict nobody published is not a review it may pass.
- Liveness is the recorded pid's **kernel start ticks**, never a bare `kill -0`: a recycled pid
  answers for a stranger and would report a dead review as merely slow.
- `EXTENSIONS` gains `review` so the receipt is seen at all; it rides with its own run name and
  never collapses `last.txt` into `txt`.
- Witnesses: `check_review_receipt_window` asserts the **same** `.done` reads `FINISHED` with no
  receipt and `REVIEW-NOT-ADJUDICATED` with one, plus `orphaned` for a dead owner and a red
  `job-check`; two `test_runs.py` cases, whose counterfactual against `HEAD`'s `runs.py` shows
  `ended` where the fix says `active`. Four mutants, one per reader plus the unclaimed launch.

### `ctl compact`'s write targets are contained and distinct (2026-12-15, AGC-30 #8)
- Six caller-named write targets (`--handoff`, `--state`, `--archive`, `--guidance`, `--prompt`,
  `--log`) are resolved and checked **before the pane preflight and before any write**. Before
  this the help said "within the state dir" and nothing enforced it: `Path(state_dir) / "/etc/x"`
  IS `/etc/x`, `../x` is a spelling the next `open` writes through, and a symlink in the state
  dir points anywhere. Containment is measured on the RESOLVED path, the same rule
  `ctl-session-dir.sh` applies.
- **Two names resolving to ONE file now refuse.** `--guidance HANDOFF.md` used to write the
  guidance over the handover and then report the handover's earlier write as landed; measured
  end-to-end on the pre-fix tree, `HANDOFF.md` ended up holding 13 bytes of guidance text and no
  block at all.
- Resolution is **non-strict**: every target may legitimately not exist yet, and non-strict
  resolution still follows a symlink whose target is missing — the case `realpath -e` cannot
  resolve and which changed `ctl-session-dir.sh`'s design.
- The two failures are caller mistakes (exit 2), not pane states (exit 3), so they are decided
  without a live tmux server. 13 witnesses, including one per target (a check wired to a single
  field would pass six refusals) and an end-to-end byte-identical assertion.

### One `AGENT_ROLE` for every harness; a reviewer may run and fix (2026-12-15, AGC-10)
- `lib.sh` gains `agent_role <harness> <default>`, the ONE resolver. It reads `AGENT_ROLE`
  (`implementer | reviewer | series-reviewer`, with `review` as the older spelling) and treats
  `PI_RUN_MODE`, `CODEX_RUN_MODE` and `CLAUDE_JOB_ROLE` as one-release aliases. Precedence is by
  **origin**: a caller's export beats any default, a host-file value is a default for a launch
  that names none (pi's L8 rule), and a shipped default is the migration itself. Only a
  CALLER-versus-CALLER disagreement is refused. The loader now records the origin of EVERY key in
  both layers (`CONTROLLER_CONFIG_DEFAULT_KEYS`, new `CONTROLLER_CONFIG_HOST_KEYS`); before this
  the default-set record only existed for keys a host file overwrote.
- `h-codex-review.sh` unsets `AGENT_ROLE CODEX_RUN_MODE` before exporting review: a review shim
  IS the review entry point (the AGC-9 fix), so it overrides a caller by name rather than
  letting two selectors read as a conflict.
- pi and codex write `<run>.role` beside the mode/route records (claude already carried
  `role=` in `.route`), so one file answers "what role did this run hold" on every harness.
- **The "execute nothing" ban is REMOVED** from `review-prompt-rules.md` (operator 2026-12-13,
  record §11.5). A reviewer may run tests, builds and probes and may commit an easy fix under
  its own trailer; it must also report bad choices, code quality, performance and duplication,
  not only correctness.
- **`pi-review-argv` no longer narrows pi's tools** (operator 2026-12-13, record §12.1: a role is
  a PROMPT, never a sandbox). `--tools read,grep,find,ls` is gone; `--no-extensions --no-mcp`
  remain because they select which extensions load. pi review's read-only rule is measured
  instead: `h-pi-review.sh`'s before/after tree comparison (`REVIEW-FIXED-TREE` /
  `REVIEW-MODIFIED-TREE`) is the control.
- **`series-review-prompt-rules.md`** is new: the whole-diff scope paragraph for the
  `series-reviewer` role (a scope, not a tier — the controller declares the series at the merge
  point). Selected BY ROLE on all three harnesses, and on pi's continuation path too.

### Review adjudication: an unadjudicated review never reads as a clean one (2026-12-14)
- Unit 4/A4. `h-codex-review.sh` and `h-claude-review.sh` no longer `exec` their job
  wrapper: they snapshot the tree, run the child in their own lifetime, and adjudicate
  what it did (`review_adjudicate`, shared in lib.sh). Verdicts, written beside the
  child's own `EXIT=` line so a reader sampling line 1 alone still sees them:
  `REVIEW-FIXED-TREE` (every added commit carries the reviewer's own trailer -- the
  operator allows an easy fix, 2026-12-13), `REVIEW-MODIFIED-TREE`, `REVIEW-NO-REPORT`,
  `REVIEW-NOT-SETTLED`. `--detach` is refused, because a detached run cannot be
  adjudicated.
- A review that CANNOT be adjudicated (the path is not a git checkout) is marked
  `ADJUDICATION-SKIPPED` and every one of the three readers SHOWS it: `job-check`
  prints the skip line and stays green, `ctl-status` appends it to the row's note slot
  beside `REVIEW-FIXED-TREE` (one variable, `note_words`, because the row has one slot
  and a second copy drifts), `job-status` appends `(not adjudicated: ...)` to its line.
  An unverified review must never read exactly like a clean one.
- `mutate-sources.py` gained `wrapper_mutant()`: a review wrapper launches
  `$SCRIPT_DIR/codex-impl.sh` BY PATH, so a variant staged alone died with "No such
  file or directory" -- a kill that proved nothing. The variant now carries the
  sibling set its launch reads, `ctl-limits.sh` included.

### The readback budgets are policy, not literals in the hook (2026-12-14)
- `hooks/ctx-hooks.py` carried `READBACK_BUDGET_TOKENS = 30_000` and
  `READBACK_TAIL_PROSE_TOKENS = 10_000` as Python literals while
  `docs/CONFIGURATION.md` and `README.md` called both host settings -- and
  `test-config-centralized.sh` could not see it, because its `env_int("CTX_X", <number>)`
  rule never matched a bare named constant. Both are now DERIVATIONS of
  `context-policy.json`'s `controller` block (`readback_budget_tokens`,
  `readback_tail_prose_tokens`), like every other threshold the hook reads, and the
  policy refuses a missing or invalid value instead of choosing one.
- `.env.controller` would have been DEAD CONFIG: Claude Code invokes the hook directly
  (`settings.json` names the script path) and the hook never calls
  `controller_load_config`, so no key there reaches it.
- Witness: the solo-copy fixture (a hook copy with its OWN policy file) is edited to
  41000/7000 and the fake extract must be asked for those numbers; the mutant
  `ctx-hooks-readback-budget-literal` puts the constant back and is killed by it.
- **Measured (unit 7/B3, `docs/UNIT7-B3-COUNTERFACTUAL-2026-12-14.md`):** on
  `b0e61dd5`'s transcript the 30000 budget yields ZERO prose blocks, 40000 yields 52 and
  the installed tool's own preset default 50000 yields 107. The loss is the BUDGET
  NUMBER, not the selector: at 30000 the protected class IS the whole document
  (29,705 tokens of 29,705, overrunning by 217). The selector is unchanged and no `nyxloom` code moved.


### Decisions outlive state: DECISIONS.md, the D rules, and the decision warning (2026-12-14)
- Operator: "state sounds more like things that happened and get stale. decisions should persist until
  revoked or changed. so trimming state is fine, trimming decisions only when they already resulted in
  code and docs and guidelines." and "the trigger/incentive has to come from our tool. and it should
  not be hard boundries like a controller 'i have to rewrite to save 300 words'".
- `DECISIONS.md` is a controller's live decision file: one `## DEC-NNN` entry, a `status:` line
  (binding|implemented-in|revoked|superseded-by), a date. An entry leaves only when it carries an
  `implemented-in:` artefact, a revocation or a superseding id; age is never a reason. `STATE.md`
  stays events and measurements and may be rotated freely. Record:
  `docs/design/agctl/DECISION-decisions-vs-state-20261214.md`.
- `ctl-hygiene.sh` gained D1 (live decision file over its 9,000 B share), D2 (a still-binding entry
  undated or older than 21 days - a QUESTION, never a removal) and D3 (a STATE section whose HEADING
  declares a decision but whose body cites no entry in `DECISIONS.md`, reported once per section).
  D3 is structural on purpose: a first cut matched `never`/`must not` anywhere and fired 90+ times on
  ordinary incident prose in five topics - the exact noise the operator rejected.
- `ctl compact` names a decision section it is about to rotate out (`decision_warning` in its JSON)
  instead of silently dropping it: only the ROTATED text is checked, and it is a report, never a
  refusal. Rotation still moves whole sections; the read cap is unchanged.
- `resume-read.sh` prints `DECISIONS.md` as its own slice when the file exists (a topic without one
  is silent, not `MISSING`). Its cap is `RESUME_READ_CAP_DECISION_FILE` (4000 B), added to
  `fit_caps`; `RESUME_READ_TOTAL` stays 26500 because the Bash tool inlines output under 30,000
  characters and the per-slice caps scale down instead.
- Tests: `test-ctl-hygiene.sh` covers D1 threshold, an implemented and a revoked entry (both quiet),
  a stale binding entry, D3 positive, D3 quiet via a cited entry, D3 quiet on a non-declaring heading,
  and the no-decision-file case. `test-ctl-compact.py` covers the rotation warning present and absent.
  `test-resume-read.sh` covers the DECISIONS slice present/absent.

### AGC-22: the pane survives its harness, and a starter can reuse it (2026-12-14)
- Operator, 2026-12-13: "the operator should be able to start a new controller (or resume one) in
  an existing tmux pane, the tmux pane should not close when the harness ends."
- The kit's two pane STARTERS now mark their window `remain-on-exit`
  (`pi-ctl-launch.sh` and `codex-tmux.sh`), so the harness is the transient thing and the pane id
  stays valid after it exits. Before this, `grep -rn remain-on-exit` over `scripts/controller/`
  returned nothing: a pane died with its child, taking with it the id a controller had recorded,
  and AGC-20's self-restart had no pane to restart into.
- NOT covered here: `ctl start -H claude` execs `claude-od` in the caller's own shell, so it creates
  no pane and has none to preserve. Giving claude a pane starter is AGC-17; that starter must set
  `remain-on-exit` the same way, or claude panes keep dying with their harness.
- `pi-ctl-launch.sh --pane %N` starts the role in an EXISTING pane. The pane must be DEAD
  (`#{pane_dead}=1`); a live pane is refused by name, never replaced. Without `--pane`, the launcher
  respawns a dead window it already owns for that exact role (`pi-<role>`, single pane) so corpses
  do not accumulate; otherwise it adds a new window as before.
- Readiness now asks `#{pane_dead}` rather than "does the id answer": with `remain-on-exit` a
  corpse still resolves, so the old probe would have reported a dead harness as a slow start.
- Tests: `test-pi-ctl.sh` covers the created-window `remain-on-exit`, the dead-pane respawn (pane id
  preserved, no second window, no duplicate window option), and the no-dead-window case that must
  still add a window. A pane whose harness exits must remain readable and restartable.

### TMUX_TMPDIR is not a boundary; the no-server fixture uses an explicit socket (2026-12-14)
- The "no tmux server" case in `test-ctl-compact.py` was built on `TMUX_TMPDIR`, which is not a
  client boundary. Measured twice: (1) 2026-12-13 the fixture kept an inherited `TMUX`, silently
  reached the cockpit's LIVE default server, and a probe there ran `kill-server` on it
  (14:57:16Z, every session in the devcontainer); (2) 2026-12-14, with `TMUX`/`TMUX_PANE` removed
  AND `TMUX_TMPDIR` set to a fresh empty directory, `tmux list-sessions` still answered with the
  live `vscode-1` and `vscode-2` sessions. TMUX_TMPDIR only decides where a server is CREATED.
- The honest fixture is an explicit socket: `-S <path>` naming a socket that does not exist, and
  `CONTROLLER_TMUX_SOCKET` passes that same `-S` into `ctl-compact.py`'s own tmux calls, so the
  tool and the fixture cannot disagree about which server is asked. No `list-sessions` probe runs
  in the tests at all - nothing there can touch a live server.
- `pane_command` now reports two distinct preflight refusals, a missing pane and a missing server,
  without either reading as a broken tool. Exit code stays 2 and nothing is written.

### The pre-tool-use hook guards the cockpit's tmux server (incident 2026-12-13T14:57:16Z)
- A `TMUX_TMPDIR=... tmux kill-server` probe, intended to be private, killed the devcontainer's
  default tmux server and every session in it. `TMUX_TMPDIR` does not override an inherited
  `$TMUX`, and a pane exports it; tmux consults `TMUX_TMPDIR` only when it creates a server.
- The `pre-tool-use` hook now refuses `tmux kill-server`, a bare `tmux kill-session`,
  and any `tmux` command that sets `TMUX_TMPDIR` without an explicit `-L`/`-S` socket, for every
  session kind and below the forced-yield threshold. Wrappers (`sudo`, `env`, `xargs`, `bash -c`)
  do not hide the verb; `lab.sh run -- ...`, an explicit `-L`/`-S` socket and a targeted
  `kill-session -t <name>` pass; the deny reason names the lab. `tests/test-ctx-hooks.sh` covers
  the deny and allow shapes.
- Review fixed four bypasses in the first pass: `env -u TMUX` was allowed although without
  `-L`/`-S` it falls back to the default socket (this cockpit's server); a `lab.sh run` substring
  exempted the whole command; readers could execute via `$()`/backticks/`find -exec`/`rg --pre`;
  and a single `&` did not split segments. Each has a test.
- The hook is wired at the user level (`~/.claude/settings.json`) and the main checkout's local
  duplicate is removed, so the forced-yield grace is not counted twice; a session in a worktree
  (where the incident ran) now gets the policy. Known limits: the guard is a text-level brake,
  not a sandbox (it fails open; `python3 -c`, `eval` and `docker exec <this cockpit>` bypass it),
  and bare pi plus the user `!` path are not covered (pi-ctl's bash tool is).
- The pi-ctl extension runs the same policy for its bash `tool_call` via `ctx-hooks.py tmux-guard`
  (commands without `tmux` are filtered before any process starts; every error fails open), so a
  pi controller gets the same refusal as a Claude one.
- The no-server TEST FIXTURE needed more than this hook. Stripping `TMUX`/`TMUX_PANE` is NOT
  enough: measured 2026-12-14, with both removed and `TMUX_TMPDIR` set to a fresh empty directory,
  a listing still answered from the LIVE default server. The fixture now binds an explicit `-S`
  socket that does not exist, and `CONTROLLER_TMUX_SOCKET` passes the same handle into
  `ctl-compact.py`; see the AGC-22 entry above.

### The ephemeral Codex-review rewrite is deleted, not merged (operator 2026-12-13)
- An unmerged, uncommitted 474-line rewrite of `codex-review.sh` (worktree invariance by hashing
  HEAD/index/untracked modes/diff, atomic report publication, NOT-SETTLED handling) was deleted.
  Operator: *"too complicated, we need to trust"*. It tried to prove compliance by measurement
  where the framework should state the rule and the controller should decide placement.
- The standing principles that replace it: the **controller** decides where files go (temporary →
  controller-owned territory, persisted → repo/project); a rule that must hold for every harness
  is designed **once, cross-harness** (claude, codex, pi) — a mechanism justified only for Codex
  does not exist; and a reviewer is told its contract and asked to follow it, not audited into it.
- `review-prompt-rules.md`'s "execute nothing … nothing to write, install, build, format, clean
  up or verify" is **withdrawn**: reviewers may run validation and make small correctness fixes
  under their own trailer, and must report suggestions beyond correctness. (AGC-10.)
- **Feature-first, then freeze:** CTL-40's forward intent returns as a goal — make the scripts
  consistent and surprise-free and get core features working, *then* declare the freeze for new
  development; agctl may be called from an existing script in the interim where that is cheaper.

### The "bash is frozen" rule is withdrawn; it becomes "no new logic in bash" (CTL-40 rejected)
- CTL-40 proposed a 50-line entry-point freeze in 2026-11-24. Measured on non-test files since
  then: 346 commits, `+25,665/−7,274` lines, 82 distinct files changed in December alone, 54 files
  over the 50-line budget, 15 over 500 lines, and nothing tests the budget. A rule that nothing
  enforces and that every session violates is not a constraint; it was being cited as one.
- The binding replacement: new cross-cutting logic goes into `agctl` Python; a file may stay bash
  only while it is ONE harness's execution shim that owns no decision (route, role, mode, default,
  allowance interpretation). The generic `dev` tool's Python port stays planned, but its reason is
  its design target, not a line budget.
- `README.md` states the new rule; `docs/design/agctl/DESIGN.md` §2/§8 records B9 as amended.
  Reasoning and full measurement: `.controller-state/agctl/DECISION-route-selection-and-roles-20261213.md` §2.

### A controller config file must be interpretable or the load refuses (B658)
- `controller_load_config` no longer skips a non-blank, non-comment line its
  assignment parser does not implement. It also refuses a `NAME=value` line
  when the shell rejects the value expansion. The diagnostic names the file,
  line, and either the unsupported leading token or the key whose value failed;
  the loader returns 2 and every entry point exits 2, so no command can continue
  with committed defaults after a host file it only partly understood. `dev`
  and `ctl-doctor.sh` capture that status and render the loader's diagnostic
  through their own reporting surfaces. ANSI-C quoting (`$'...'`) remains
  supported, including newline-valued paths.
- Precedence is unchanged: a non-empty caller value beats the host file, the
  host file beats the committed defaults, and an explicitly empty caller value
  falls back to the file.
- The old skip was an accident of the parser introduced by `ca44beab7`, not a
  recorded decision: that commit required the parser to reproduce sourcing's
  behavior, while the later documentation of skipping merely stated what the
  implementation did. Tests pin statement refusal, malformed and failed values,
  ANSI-C newlines, precedence, and propagation; four hand mutants cover the new
  branches.
- Docs: `README.md`, `docs/CONFIGURATION.md`, `docs/CONSUMERS.md`,
  `docs/DESIGN-GUIDE.md`, `.env.controller.local.example`, `AGENTS.md`, and the
  netcup runner README describe the parsed file and the refusal. Live gate and
  queue recipes ask `controller_init` for configured values instead of
  sourcing either file. Assay's release-gate tests bind the no-defaults-run
  property through `tooling-tests`.

### Codex review launches are review-only and ephemeral
- `codex-review.sh` now selects `CODEX_RUN_MODE=review` itself, so a caller's
  implementer-mode default cannot append the implementer yield block or omit
  the review rules. `h-codex-job.sh` passes `--ephemeral` for review runs,
  while retaining the authorized `danger-full-access` sandbox. The review
  prompt rules now state the actual contract: use read-only shell commands for
  inspection, and execute nothing that changes the tree or run no tests/gates.
- `test-wrappers.sh` pins the selected review rules, the absence of the yield
  block, `--ephemeral` on the primary and auto-resumed calls, the sandbox, and
  the caller-selected medium effort.

### Resume text is flattened before it reaches pi's editor; compaction give-up is recorded
- `pi-resume-lib.sh` gains `pi_send_text`: MEASURED against pi 1.8.0, a literal LF typed into the
  editor is dropped (neither submits nor inserts a newline), so multi-line resume prompts fused into
  one run-together line. Anything read from a file now goes through `pi_send_text`, which flattens
  blank-line runs to ` | ` and single breaks to a space (a one-line message keeps its structure) and
  refuses empty text with exit 2. `pi-compact-resume.sh` and `pi-new-resume.sh` call it instead of
  `send_text`. This landed together with commit `ee6a16266` (same batch, recorded here because that
  commit's own message covers the CTL-113/CTL-114 entries only).
- CTL-113 records the other half of the same incident: compaction ended at 85.3% -> `?%` and sent
  nothing, so the operator wrote the restart prompt by hand; CTL-114 records the generic
  `.controller-state/` helper paths that collided between sessions and their session-scoped fix.

### The provider identity check is opt-in, with one boolean vocabulary (operator decision 2026-12-10)
- A remote gate refused with `provider identity check for v1001 FAILED; refusing to contact the
  host` while SSH to v1001 and r1002 worked and both hosts passed their on-host `guard`. The cause
  was the netcup server-details API answering HTTP 503: the check was an AVAILABILITY dependency on
  a third party, and the identity it proves (server-id 804027 / 799611) is already proven on every
  remote command by the host table's `guard`.
- Operator decision 2026-12-10: normal operation relies on DNS, the alias-bound pinned `known_hosts`
  and the on-host guard, not on the provider API. `CONTROLLER_HOST_API_CHECK_REQUIRED` now
  enables the provider call: `on`/`1`/`true`/`yes` on, `off`/`0`/`false`/`no` (and unset) off,
  anything else REFUSES (`controller_flag_state` in `lib.sh`, and the same vocabulary in
  `remote-gate.py`). A bare non-empty test would have read `0` as ON.
- ONE switch, every entry point: `controller_host_api_check` in `lib.sh` now owns the decision, so
  `hx.sh`, `host-sat-queue.sh` and `remote-gate.sh` cannot drift. `CONTROLLER_REMOTE_API_CHECK`
  selects WHICH provider command runs; it no longer enables one by itself.
- The switch is in `.env.controller` (default `off`) and documented in `docs/CONFIGURATION.md`,
  `docs/DESIGN-GUIDE.md`, `README.md`, `docs/CONSUMERS.md` and `controller.local.env.example`.
- `remote-gate.sh` now refuses an alias missing from the host table EXPLICITLY (exit 3): the
  old refusal only happened because the provider check happened to resolve `api_check` first.
- The runner's `Ctx.verified` is `Ctx.provider_verified` and records a host ONLY after the
  provider API answered 0, so a reader cannot mistake "the check was skipped" for "verified".
- Tests: `test-remote-gate.sh` (every accepted and rejected switch spelling, refusal before any
  contact, the switch-off path still carrying the guard), `test-wrappers.sh` (hx.sh both paths),
  four new mutants (switch ignored, switch lax, and two lib variants that read OFF as ON or
  read `0` as ON), and the python suite (`test_remote_gate.py`: off-by-default, the vocabularies,
  the refusal).

### Gate tool reliability (P-plat-34a)
- `remote-gate.sh` reads a verdict only from a line at column one that names the requested lane exactly or in run-gate's own shard form `<lane>.shard<K>of<N>`; a similar name or a shard of another lane is never this run's verdict, and quoted lane output is never read as one. A shard PASS is printed as `SHARD PASS (not a full-run PASS; ...)`, never as the full-run verdict. A PASS is reported only when `job.log` contains the runner's whole timestamped line `^<UTC timestamp> checkout <path> at <sha>$`; the job's echoed `run-gate` argv is not a binding. An unbound PASS is not reported or accompanied by copied verdict JSON, and exits 3.
- The wrapper runs the runner directly in the public reader output directory. It reads a verdict, lane log, or copied artifact only after the runner returns and that directory contains this invocation's `meta.json`; a refusal that created no record says `run record: NOT CREATED` and never reads or copies an existing record. Run names are `rgw-<UTC-second>-p<PID>-<lane>-<host>`, truncated to 60 characters AFTER the PID. That unique name is the ownership proof: concurrent wrappers cannot share a PID, the wrapper refuses an existing name before launch, and the runner repeats the directory refusal. A wrapper killed after the runner wrote `meta.json` leaves that record directly at `<out>/<name>`, where `remote-gate --out-dir <out> status|logs|collect|cancel <name>` can read it during and after the interruption. There is no staging or recovery step and no `CREATED BUT NOT PUBLISHED` state. `remote-gate.py` places `--base` before the lane's own extra argv words (7d8f2c621).
- `tests/test-mutations.sh` judges the existing `remote-gate-base-after-pass-through` recipe through `NETCUP_REMOTE_GATE_SCRIPT`, so the recipe and its test seam are no longer orphaned.
- `codex-impl.sh` passes the approved 131072-byte project document limit as `-c project_doc_max_bytes=131072` to every exec, manual resume and automatic continuation. Because codex 0.174.0 silently ignores a `-c` key it does not know, the wrapper probes the key first (an invalid value that the CLI must reject BY NAME) and refuses to launch when the installed CLI does not name it.
- `ctx-hooks.py` keeps the extractor's diagnostic line when the extract prints its help after an error (both streams are read, and the line marked as an error wins over the usage tail); its readback command and the manual-recovery command are built from the options the installed extract's `--help` lists.

### PI_CTL_PIDNS now decides the implementer shell too (CTL-109, operator 2026-12-05/09)
- Before this, the committed default said `PI_CTL_PIDNS=off` while `pi-impl.sh` loaded
  `pi-pidns-extension.js` for every implementer run and refused a launch whose wrapper probe failed:
  the switch was honoured by the pane and ignored by the implementer, so an implementer always ran
  sandboxed (and every implementer bash lost the tmux socket, the Docker socket and any detached
  `setsid nohup`). That is the masked-default shape AGENTS.md forbids.
- Now one value decides both: `off` adds no wrapper extension and runs no probe; `on` keeps the
  sandbox and refuses when the probe fails; anything else refuses every launch, naming the value.
  The context extension is still loaded on both paths. The pi-ctl **monitor** path keeps its own
  containment (`pi-ctl/core.mjs`); joining it to the switch is an open operator question, filed
  rather than guessed.
- Tests: the pidns contract runs with `PI_CTL_PIDNS=on`; a new `check_pidns_switch` pins off (no
  probe, no wrapper extension, context extension intact), on (one probe), and a typo (refused before
  the run name is claimed). Four mutants follow the new anchors (args dropped, discovery enabled,
  off-still-wraps, typo accepted).
- Docs: README's sandbox paragraph and `docs/CONFIGURATION.md` state the one default and the monitor
  gap; AGENTS.md's boundary rule names the implementer path.

### A missing pi role rules file explains itself; a stale subscription token can be reseeded (2026-12-09)
- The operator ran `pi-ctl-launch.sh vbpub-assay` (the tmux session name) and got `role rules file
  is missing: .../PRIME-vbpub-assay.md`: true, but it did not say that the role is the bare topic,
  which roles exist, or how a new role is started. The refusal now prints all three, including
  `PI_CTL_PRIME=<abs path>` for a new role; the launch still refuses rather than starting a role with
  no rules (a role's rules are the contract its context is built from).
- `pi-impl.sh`'s subscription-route refusal now names `pi-auth-reseed.py`: a `codex login` refreshes
  only the codex copy, so pi's per-account `auth.json` can stay stale (`invalid`) while the codex
  route is live. The tool (committed here, previously untracked in the main checkout) re-seeds it, refuses
  an API-key or already-expired source, and never prints a token.
- Readiness is measured per agent dir: `PI_CODING_AGENT_DIR=... pi auth check`, not `HOME=...`, whose
  `credentials_not_configured` is indistinguishable from a dead route (measured 2026-12-09: github2
  ready/oauth, volker invalid, and a codex `sol` 401 `token_expired` is a codex-route fact only).
- `tests/test-pi-ctl.sh`: the pane-dies fixture no longer writes the ready file it is meant to die
  without (the launcher reported success and the lane went red), and the new refusal wording is pinned
  (session name -> bare role, `PI_CTL_PRIME`). `run-suite.sh` syntax-checks `pi-auth-reseed.py`.

### A tmux session that already exists no longer blocks a pi restart (operator 2026-12-09)
- The operator held three windows in `vbpub-hostobs` and found the restart refused: `pi-ctl-launch.sh` treated tmux `has-session` as "a pi is running", so quitting pi left no supported way back into the role.
- The role's liveness fact is its kernel flock (`locks/<role>.lock`, taken by the pane and inherited by pi), which is also what the pane's extension verifies in `/proc/self/fdinfo`. Now: a live lock still refuses (same message, naming the lock); with no session the launcher creates one as before; with a session it adds a DETACHED new window (`tmux new-window -d -P -F '#{window_id}'`), leaving the operator's windows and their current window untouched. It prints `added-window-to-existing-session` or `created-session` on stderr.
- The readiness loop follows the window id from `-P -F` (`list-panes -t @N`) instead of `has-session`, which with a reused session never goes false: a pane that died would otherwise be reported as a slow start after the full timeout. The failures now have distinct wording (`exited before signalling extension session_start` vs `did not signal ... within N seconds` vs, for a pane that wrote its token and then vanished, `signalled extension session_start but its pane is no longer running`), and the saved session id is unchanged in all three, so the next launch resumes the same conversation.
- Readiness is a signal, not a life: the launcher confirms the pane window still exists after the token matches, because the lane caught it announcing `Started` for a controller that had already exited. `Started` may only claim what the comparison behind it proves.
- `tests/test-pi-ctl.sh`: the old "existing tmux session was not refused" assertion is inverted — the fake tmux gains `new-window`, `list-panes` and `-P -F` window ids, and the test pins that a reused session gets a window (not a second session), keeps the saved id, forwards no ambient key, and that a dying pane reports an exit rather than a timeout. The fake also records each launch call's pane command in its own file: after a launch the launcher calls `list-panes`, so "the last argument of all tmux calls" is the window id, and the lane below caught exactly that assumption.
- Docs: `README.md` (WHAT, in the pi-sub-controller section), `docs/CONSUMERS.md` "Restart a pi sub-controller whose tmux session already exists" (paste-ready recipe, and why the command belongs in the operator's shell rather than in a tool call), `docs/DESIGN-GUIDE.md` "Why the tmux session is not a liveness fact" (WHY).
### Every controller default has one home, and a check keeps it there (config sweep, operator 2026-12-09)
- The operator's directive — "centralize the config into config file, move every config setting/hard coded value out of all controller scripts so we have a single point to look at and no surprises" — is the rule `AGENTS.md` already states, but it was enforced by `tests/test-controller-config.sh` over five entrypoints and a fixed key list. **53 literal defaults** therefore survived in 17 other scripts, including `RESUME_READ_CAP_*`, `CONTROLLER_REMOTE_*`, the remote gate slot model, the pi-ctl CLI's sizes and the status thresholds.
- All of them are now keys in `.env.controller` with the SAME value and the same meaning, each carrying an `@source <file>:<line>` provenance comment, and the scripts read them with `${KEY:?}` so a missing configuration refuses loudly instead of inventing a value. Two scripts that never loaded the configuration now do (`pi-ctl-send.sh`, `resume-read.sh`), and `dev` imports the two `AGENT_DEV_*` keys it needs through the loader it already used for the host list.
- `tests/test-config-centralized.sh` (registered in `tests/run-suite.sh`) generalises the rule: every executable under `scripts/controller/` is scanned for a literal fallback on an environment name (`${KEY:-literal}`, `os.environ.get("KEY", "literal")`, `env.KEY ?? "literal"`). Three things are deliberately NOT findings, each by CLASS and documented in the check: platform variables (`TMPDIR`, `TMUX_TMPDIR`, `TERM`), test seams (fake `/proc` and clock paths), and small-letter shell locals (no config layer can set one). It also fails on a key `.env.controller` declares that no script names (dead config) unless the key is marked `# @external <why>`, and on an entry in `tests/config-centralized-exceptions.txt` that matches no finding, so a stale exception cannot become a permanent loophole.
- Three values stayed out of the file on purpose and became DERIVATIONS instead: `RUN_GATE_PROFILE` (`controller_run_gate_profile_default`) and `CONTROLLER_GATE_SLOTS` (`controller_gate_slots_default`) in `lib.sh`, because a committed value would export `off` into every child and hide from `ctl-doctor.sh` that a HOST owns the slot count, and `E021_SOFT`/`E021_HARD` (`controller_policy_threshold`), which are caller overrides of `context-policy.json`.
- That last one is also a **fix**: `codex-impl.sh` rendered `120000`/`250000` inline while `context-policy.json` (read by the extension that ENFORCES the thresholds) said `220000`/`252000`, so the Codex route and the pi harness disagreed about when an implementer yields. The Codex launcher now reads the policy through the same accessor the pi launcher uses.
- Docs in sync: `.env.controller`'s header (the `@external` marker, the two allowlisted classes, the accessor-owned values), `docs/CONFIGURATION.md` (the enforcement, the NOT-in-file list, and a table of the 41 new keys (plus the 5 that were already declared and had lost their inline duplicate) with their old inline homes), `README.md` (the config paragraph names the check) and `docs/DESIGN-GUIDE.md` ("Where a default may live, and what is NOT configuration", with the alternatives that were rejected).
- Phase 2 swept the three files the parallel change owned (`pi-impl.sh`, `pi-ctl/extension.mjs`, `pi-ctl/core.mjs`) after the opt-in-PID-namespace change landed. `pi-impl.sh` now reads `PI_EMPTY_RETRY_LIMIT`, `PI_LIVE_INTERVAL_SECONDS`, `PI_COROUTE_THINKING` and `PI_LIVE` with `${KEY:?}`, and its second `CONTROLLER_RUN_FORCE` site lost its `:-0`; the committed values are the four numbers `CONFIGURATION.md` already documented. `pi-ctl/core.mjs` and `pi-ctl/extension.mjs` turned out to have no literal environment fallback (their only `??` defaults derive a path or pass a caller parameter through), so the exceptions written for them were STALE and are removed. `tests/config-centralized-exceptions.txt` is empty, and the sweep covers **57 literal defaults** (53 in 17 scripts in phase 1, plus these four).

### The STATE.md cap is 15 kB, the read budget follows it (operator 2026-12-05)
- The operator asked for a bigger living-state cap after four consecutive trims of a sub-controller STATE.md kept crossing 12,000 B: `RESUME_READ_CAP_STATE` default 12000 -> **15000**.
- `RESUME_READ_TOTAL` default 24000 -> **26500**, or the widest role's caps no longer fit it and `fit_caps` would scale every slice down — including the STATE slice the raise exists for. Measured worst case (platform: STATE 15000 + HANDOFF block 3000 + updates 1200 + successor 1500 + PRIME 3000 + headings 300 + section 8 2500 = 26,500 B) and it stays under the ~30,000-character inline limit that the budget is derived from.
- `tests/test-resume-read.sh`: the budget ceiling moves from `< 26000` to `<= 27000` (it now has to admit the default it checks), and the caps-vs-budget checks still derive every number from the script's own text, so a future divergence fails loudly. `bash scripts/controller/tests/test-resume-read.sh` PASS.

### Evidence gathering is a phase, not a question (CTL-50)
- A tool call costs a round-trip, so the briefs and rules now say to spend it on a phase instead of a question: `BRIEF-TEMPLATE.md` 5a (orientation collects more than the immediate question needs; N variants are one loop with a labelled one-line verdict per case; capture and parse in the same call; only a step whose next command text is unknown is sequential, and that is stated in one line), section 6's repo-reading and Bash-description rules point at it, `rules.md` carries it as a Standing rule, and `implementer-prompt-rules.md` — the paragraph `pi-impl.sh` appends to every implementer prompt — states it first, before the signal rules. No test pins the wording: `test-pi-rpc.sh` matches only the rule file's first line, which is unchanged, so this lands as prose that changes behaviour rather than as a check that cannot fail.

### The compaction readback works on the installed nyxloom 0.13.0 (P-plat-readback)
- `hooks/ctx-hooks.py` used to always pass `--tail-prose-tokens` (and, when asked, `--goal-file`/`--goal-prompt`) to `nyxloom-harness extract`. The installed 0.13.0 does not have those options and refuses an unknown one with exit 2, so EVERY controller session's automatic readback failed with `extract exited 2`, and the by-hand command the hook then printed failed the same way. The hook now runs `extract --help` once, where a command is built or printed (`pre-compact`/`build_readback`, and `session-start` only when it is about to print the by-hand command; `statusline`, `post-tool-use`, `pre-tool-use` and `stop` start no process), and passes each of the three only when its help lists that exact option name over stdout or stderr. A probe that cannot run, times out or exits non-zero passes none of them; `--preset`, `--budget-tokens`, `--since`, `--no-color` and every `--redact-pattern` are always passed, because a dropped redaction would leave text unredacted and a refused one fails the build instead. The probe and the extract share the ONE build timeout (`CTX_READBACK_TIMEOUT`, 15 s default, 20 s hard cap): the probe gets at most 5 s, the extract what is left, and nothing left stays the existing `timeout` failure. What was left out is recorded as `dropped` (option names only) in the hook log record and in the readback state; the stored, printed and by-hand command shows only what was really used. The hook shows `<REGEX>` in every command it logs, stores or prints. When patterns are configured it also withholds the extract's error text from its records (nyxloom 0.13.0 prints an invalid pattern there) and rewrites the readback's `[redacted paragraph -- matched ...` placeholder lines to `[redacted paragraph]` (0.13.0 names the matching pattern there). A readback built by hand is not rewritten, so never put a literal secret into a pattern. The crash fallback text no longer hard-codes `--tail-prose-tokens 10000` (a newer nyxloom has that default itself). On nyxloom 0.13.0 a readback still builds, but it has no recent-prose tail and no goal anchor: the tool has neither, and a pinned goal file or goal prompt that was asked for is left out (only the hook log and the readback state say so). Its output carries no `[readback marker: ...]` line, so the hook stores no new marker. Without a stored marker each build covers the whole session (a marker stored earlier is still passed as `--since`). Operator turns and answered interviews are always kept, even beyond `CTX_READBACK_BUDGET_TOKENS`, so the file can be larger than the budget (the extract reports the overrun). A newer `nyxloom-harness` that lists the three options gets them as before. Tests: a fake extract whose `--help` lists the options named in `FAKE_EXTRACT_OFFERS` (set but empty = the 0.13.0 shape) and which refuses an unknown newer option with exit 2, plus cases for the old fake (`dropped` and the kept redaction), partial offers, a failing probe, a hanging probe, the four modes starting nothing, and the crash fallback text.

### Pi RPC transport and run control (P-plat-3B(a), CTL-95)
- `PI_TRANSPORT=rpc` opts a pi implementer or reviewer into pi's RPC mode. `print` stays the default and its argv is unchanged byte for byte; `rpc` replaces only the start of it (`--mode rpc` instead of `-p --mode json`) and runs `pi-rpc-driver.py` between the wrapper and pi. The driver owns the pi child, writes the same `<run>.jsonl` stream and the same `.done` classes, so classification, the empty-completion continuation, retries and the live sidecar are unchanged. Model, thinking, session dir, the namespace and context extensions, the review argv, `PI_EXTRA_ARGS` and the `--session` suffix stay exactly as in print mode. A non-empty caller value beats `controller.local.env` (restored like `PI_THINKING`); any other value, and in `rpc` a missing or unreadable driver, is refused with exit 2 before the run name is claimed.
- `pi-run-ctl.sh [--from <name>] [--wait <seconds>] <run> state|steer|abort|compact [text|-]` sends one command to a live RPC run: `0` ok, `2` refused before queueing (or a command the driver never executed), `3` rejected or failed, `4` no answer within `--wait` (the message says whether the file is still queued in the inbox or was sent to pi). `state` answers carry only the whitelisted state fields, never the raw `get_state` response, which can carry headers; a `steer` result carries pi's own steer answer (`disposition`) and the log records `delivered` when the text is seen as a user message. `abort` sends `clear_queue` and then `abort` and the run ends `INCOMPLETE`; `compact` interrupts the current tool call (pi aborts first), does not end the run, and the driver resumes it with the compaction's own prompt. An abort during a compaction cycle ends the cycle without a resume prompt once BOTH answers are in (either order, also in one inbox pass), and a later `steer`/`compact` is then rejected `abort requested` until pi answers the abort.
- The run gains the records `<run>.control.journal` (append-only JSON lines with `ts`, `phase`, `id`, `from`, `action`, `ok`, `detail`, `text`: `received`, `sent`, `result`, `delivered`, `undelivered`, `rejected`, `ui-cancelled`) and the directory `<run>.ctl/` (`inbox/`, `results/<id>.json`, `lock`, `open`); `controller_run_record_extensions` lists both, so a forced name reuse retires them with the rest. The journal is never a `*.jsonl`, so the `runs/*.jsonl` readers (`ctl-status.sh`, `resume-usage-limited.sh`, `pi-impl.sh`'s session scan) keep seeing one stream per run. Every pass takes every command file in the inbox (only `steer`/`compact` are held during a cycle, `abort` while its resume prompt is unanswered); on every end path a queued file is answered `rejected`/`stale` and removed, a taken-but-unanswered command gets `failed`, and a dot-prefixed file is left to its sender. A dialog (`extension_ui_request`) that is not a notify/setStatus/setWidget/setTitle/set_editor_text is answered `cancelled` at once, so an RPC run cannot hang on it.
- The trust boundary is the runs directory: anyone with the same user identity who can write it can queue a command, the running agent included. That is BY DESIGN, the same boundary as `<run>.done` and the pi-ctl inbox; the journal is an audit trail, not a tamper boundary. In an implementer run a compaction makes the context extension put the agent into its forced yield (`pi-ctx-extension.js`); `CONTEXT-BLOCKED` is the class of a run that ENDED on a blocked tool call, not of every compacted run, and a failed compaction forces nothing. What a fake pi proves is argv and record level only — abort and compaction behaviour included; real steer delivery, a real abort on a running agent, a real abort during a real compaction and a real successful compaction were shown live against real pi on 2026-12-01, while a real dialog and an abort plus a compaction taken in one inbox pass are still owed (CTL-95 stays OPEN, and the tests prove argv and record level against a fake pi only).

### Implementers run and self-check; one Sonnet review per series (P-plat-GUIDE, operator 2026-11-30)
- The rule that implementers run the registered lanes and self-check their own work, with no per-step reviews and ONE final review per series, lived only in untracked controller files, so a brief written from the committed guidance still carried the older rules. `scripts/controller/implementer-run-and-selfcheck-block.md` is now tracked VERBATIM from the operator's block (placeholders `@PROJECT@`/`@LANES@` unrendered), and `BRIEF-TEMPLATE.md` 9h states that every new pi implementer or fix brief carries it rendered (one `sed` command in the section), replacing for a pi brief any older "git/grep/cat/sed only" or "no tests, no gates" line and the parts of house rules 1-2 that compile/test through `dev` or allow a local `gate-run.sh` lane. What binds: registered lanes through `remote-gate.sh` on v1001 (fallback r1002), red first, green on the final head, DONE only with a PASS bound to that sha else PARTIAL. Every other safety line stays, and the section says plainly that a single ad-hoc command in a capped container has no pi-brief tool yet (the platform builds it after the RPC driver) and that a VM guest needs a lease from the main controller.
- `BRIEF-TEMPLATE.md` 9i replaces per-step reviews with ONE final review per series before the hand-over to main: a fresh Sonnet agent (Agent tool, model `sonnet`, never a fork), read-only, bound to a head, with the verbatim "Beyond the questions" block; blocking findings go through a fix run and the lanes and are re-checked by the SAME reviewer, other findings to the backlog or the next brief, and main reads any delta after the reviewed head. Test requirements are unchanged. No case-by-case GO, but main gets one line when a review starts and what it covers; one per topic and at most 2 main-wide; Opus still needs main's GO; a pi controller that cannot run Claude sends main the head and the brief. `pi-review.sh` is no longer a required per-step review and stays available for a review a controller orders, under the same no-turn-cap and wall-budget bullets (9i.1).
- The template's opening paragraph, 9b's budget sentence (now the `[context]` notes) and section 7 (never DONE without a lane PASS bound to the final sha) no longer contradict the self-check; `rules.md`, `README.md` step 4 and the root `AGENTS.md` Reviews section drop the per-step review wording and point a pi brief at 9h/9i, keeping the other routing and safety bullets. A pi brief ALSO carries the six house rules: the block and 9h replace only the compile-and-test parts of rules 1-2 and the matching Standing rules (`dev`, `gate-run.sh`, the shared gate lock), and 9h carries the one-paragraph exception the controller pastes directly after the house rules. `pi-review.sh`/`codex-review.sh` describe only a review the main or topic controller orders IN ADDITION to that series review. 9h also states the exceptions to "no writes outside the worktree" (the report, the yield priming brief, `remote-gate.sh`'s lane logs), and its render command takes the project directory and lane list as variables from the repository root and exits on empty output, a missing `## Running things` heading or a leftover placeholder.
- Review follow-ups are filed as CTL-92 (a caller's launch variable loses to `controller.local.env`, including the block's `CONTROLLER_REMOTE_GATE_HOSTS` prefix and the documented r1002 fallback) and CTL-93 (the remaining L1-L7 and "Beyond the questions" items, now including the tracked block's host aliases and paths, the missing pi route for a hand-mutated guard, and a tracked pi variant of rules 1-2 as the simpler design), with line numbers re-checked against this head and the CTL-89 table row marked.

### Pi implementer wrapper defaults (P-plat-CTX item 2)
- The yield block names the run's priming-brief path and its two thresholds, and NO gauge file. It used to tell the agent to read `<runs-dir>/<name>.live` once at each boundary, after each test run and otherwise about every 25 tool calls; context size already arrives as the harness's `[context]` notes added to tool results, so the instruction bought reads and nothing else. `gauge=` in the YIELD line is now the last figure such a note reported, the `Gauge:` paragraph and its two bullets are replaced by a three-line `Context size:` paragraph, and the wrapper renders no `@E021_LIVE@` placeholder. A test asserts the rendered block names no `<run>.live` path.
- `pi-impl.sh`'s thinking default is `high`, not `max` (`thinking=${PI_THINKING:-high}`): a `max` default spent most of the output on reasoning and ran for hours. What wins over that default, in order, is a `PI_THINKING` exported by the CALLER, a `PI_THINKING` in `controller.local.env`, or the `effort` argument `start_job` passes for that launch. `pi-review.sh` sets only `PI_ROUTE` and `PI_REPORT`, so a review launched without one of those three takes the SAME `high` default: reviews run at `high` too (P-plat-CTX item 2; operator rule of 2026-11-29, implementers and reviewers at high). `controller.local.env.example`, `docs/CONFIGURATION.md`, `README.md`, `pi-review.sh`'s header and the `pi-default-thinking` mutant say `high` where they state the DEFAULT; `tests/test-pi-review.sh` has a case whose `controller.local.env` names no `PI_THINKING` and asserts `--thinking high`.

### Pi implementer yield rule (P-plat-CTX item 1)
- `pi-impl.sh` appends the tracked `implementer-yield-block.md` (experiment E-021, block v4, rendered for this run) to the first prompt AND to the EMPTY-COMPLETION continuation prompt of every implementer launch; review mode never carries it. The block was an untracked controller file before, so a launch whose controller forgot to paste it had no yield contract (2026-11-29: 538 turns, auto-compaction at 302k of 328k, a third of the reads spent re-reading).
- `E021_SOFT` and `E021_HARD` are the two rendered thresholds. Their default is not a literal in the wrapper: it is `soft_tokens`/`hard_tokens` from `context-policy.json` beside the script, the one file `pi-ctx-extension.js` also reads, so the prompt and the harness enforcement cannot disagree. Each value must be a positive integer of at most 9 digits and soft must not exceed hard; a bad value, a missing or unusable policy file, or a missing block file refuses the launch with exit 2 before the run name is claimed. A set-but-empty variable is still refused.
- A prompt that already renders THIS run's block (`Your run name is <name>, your priming-brief path is <runs-dir>/<name>.prime.md`) is not appended twice; a block naming another run is left visible and the wrapper appends its own.
- An old `<run>.prime.md` is now a run record: `controller_run_record_extensions` lists it, so a new-mode launch of that name refuses it (exit 2) and `CONTROLLER_RUN_FORCE=1` retires it into `retired/` instead of overwriting it.
- `implementer-successor-block.md` is the tracked successor template (E021-SUCCESSOR of block v4, adjusted for the wrapper-appended block). `BRIEF-TEMPLATE.md` section 9 states how a controller briefs a pi implementer, reads a YIELD line, and starts a successor; `README.md` and `AGENTS.md` point at it.
- Tests: the rendered block, its absence in review mode, own-run dedupe, the threshold override and each refusal, plus the `.prime.md` record retirement. Mutants: append dropped (both prompts), appended in review mode, continuation dropped, file refusal dropped, threshold guard dropped, soft/hard order dropped, and the own-run dedupe dropped or keyed on the wrong run. See CTL-87.
- `BRIEF-TEMPLATE.md` section 9 states the rules that bind now: an implementer brief gets no turn or tool-call budget, a review gets no turn cap either (its `PI_REVIEW_MAX_SECONDS` wall budget is only a runaway guard), and the controller runs a start check at about 25 tool calls plus a digest about every 50, on counts from `<run>.live` rather than by reading the session. The review-brief rules name the verbatim "Beyond the questions" block, and the design guide states why the wrapper appends the yield rule and why the start check is cheap.

### Context signals for pi implementers (CTL-88)
- `pi-impl.sh` implementer runs load `pi-ctx-extension.js`: context-size notes on tool results (no tool call spent), a yield instruction from the soft threshold, and at the hard limit or after a compaction a short grace, then only the calls needed to write the priming brief. Thresholds and texts: `context-policy.json` (`E021_SOFT`/`E021_HARD` override). New outcome `CONTEXT-BLOCKED` when the guard ends a run; `<run>.prime.md` is a name-owned run record. `job-check.sh` reports that outcome red. Starting the successor stays with the controller. Review runs are unchanged. Open remainders: CTL-90. The policy loader refuses `soft_tokens` 0 and a `texts.how` that names `{how}`.

### Pi controller detached jobs (P-plat-CTL84)
- Added `start_job` for the allowlisted `codex-impl`, `pi-impl`, and `pi-review` launchers. It validates worktree and launcher-specific arguments, resolves controller run/log paths through `lib.sh`, writes a private append-only launch log, and detaches the job from the pi session. Codex runs through `pi-pidns-bash`; pi launchers run directly because the wrapper cannot be nested, while `pi-impl.sh` starts its agent bash calls inside that wrapper. Jobs have no lifetime cap or stop tool; the tool returns after the owner record changes (or reports early exit / ongoing preflight), and one `pi-ctl-job` notice reports completion while the session remains alive. Fake-pi coverage pins validation, argv, environment, stdio, start/exit/preflight, notice, and shutdown behavior.
- Owner records use the PID and start ticks read from the current shell's visible `/proc/self/stat`, with `CONTROLLER_SELF_STAT` as the test seam. `job-check.sh` treats a recorded owner as gone only when its procfs entry is absent and `kill -0` fails, retaining boot-id, start-ticks and held-lock checks.

### Controller recovery fixes (P-plat-CTL80)
- `compact-resume.sh` sends `/compact ` before guidance, chunks long UTF-8 text at no more than 400 characters, and sends the resume prompt only after the session's `SessionStart(compact)` hook writes a changed receipt for the canonical pane. When known, the receipt must carry the expected session id (explicit `COMPACT_RESUME_SESSION_ID`, or `CLAUDE_CODE_SESSION_ID` when launched from the target pane); if no id is known, any changed receipt for that pane is accepted, so a different session sharing it can confirm. The hook atomically writes the session id, UTC timestamp and per-write id under `$CONTROLLER_HOME/compact-receipts/` (default `$HOME/controller/compact-receipts/`) and skips spawned sessions; a missing or mismatched receipt after the 120-second window and an idle pane exits 8, while an ongoing busy pane is bounded by `DONE_TRIES` and exits 4. Receipt tests cover instant and delayed writes, stale, foreign-pane and foreign-session receipts, self-launch id derivation, idle/pasted input without a receipt, screen spinner text, and the busy timeout. The pane session must run this checkout's hook; otherwise compaction may finish without a receipt and the helper exits 8.
- The context-hook tests pin receipt scope (compact only, main session only), atomic replacement with a distinct write id, rejection of invalid pane ids, spawned-session suppression and non-fatal write failure. Mutation checks cover accepting an unchanged receipt, dropping the expected-session comparison, and writing receipts for non-compact SessionStart sources.
- A `pi-ctl-monitor` notice no longer consumes the new session's original-goal/PRIME slot; the next real prompt receives PRIME once and is saved as the goal. Fake-pi test and mutation cover the monitor-restart case.

### Pi sub-controller smoke findings (P-plat-PICTL-FIX)
- Delivery dedupes at pi's follow-up queue: once `pi.sendMessage()` accepts a
  peer message or wake-up id, the claim is never injected again into that
  session runtime, no attempt is counted and no stall report is written. The
  durable claim stays until pi persists the matching `custom_message` entry or
  a fresh session runtime (`startup`, `resume`, `new`, `fork`) re-delivers it
  exactly once; `/reload` keeps the live agent and re-delivers nothing. Only a
  synchronous `pi.sendMessage()` refusal counts as a failed attempt and reaches
  the bounded report path. A queued id absent from persisted entries during two
  idle/no-pending observations at least 30 seconds apart is reported as an
  asynchronous rejection; the claim remains for a fresh runtime, with a
  persisted idle-poll notice and one bounded delivery report. The fake pi API now models the agent-level queue,
  its persistence on consume and its loss on abort.
- At each `agent_end` (F1b), unresolved inbox claims are recorded in the event
  log and get a one-line notice that does not start a turn. The notice cannot
  redeliver or recursively count itself. Abort can still drop pi's queued copy
  before persistence; the durable claim is replayed after restart, and this
  live-runtime uncertainty is documented as CTL-71. The notice may repeat at
  each later `agent_end` while the claim remains unconfirmed.
- A session-start marker arms the role's bounded PRIME excerpt and original
  goal for the first model turn (PRIME/goal): typed input, a peer message or a
  wake-up can be the original goal. The one-shot persistent context message is
  added before the turn without starting one, and the goal is saved in the session log for
  compaction and restart. Resume does not repeat the context.
- The main bridge (F2) delivers a claim once per watch process: a successful
  print is the delivery, so the same process never prints the same id again.
  A restarted watch replays unacknowledged claims once, and the UNACKNOWLEDGED
  report fires once per message after a real timeout without an ack (30
  minutes by default, `PI_CTL_BRIDGE_ACK_TIMEOUT_SECONDS`, validated 1..604800
  seconds, measured from the first print of any process so restarts cannot
  postpone it). `ack` remains the only thing that ends a claim.
- Route API keys no longer reach the model (F3): `pi-pidns-bash-worker.sh`
  unsets every `OPENDESIGN_API_KEY*` variable by prefix before `bwrap` starts,
  which covers the model-facing bash tool, `!`/`!!` user commands and monitors
  (implementer runs from `pi-impl.sh` use the same backend). The extension's
  monitor environment drops the same names instead of a fixed pair, so a new
  account name cannot silently stay exported. Pi itself keeps its key; reading
  `$HOME/.env.ai` from a shell stays possible and is documented as the limit.
- `scripts/controller/pi-ctl-send.sh <role> <text|->` (F4) queues one peer
  message into a role's inbox from any local shell: the extension's envelope
  format, atomic publish by rename with temporaries that never end in `.msg`,
  0700/0600 modes, one printed message id, and a refusal with a reason for an
  invalid role/sender, an empty or oversized body, or a state root that is
  relative, inside the checkout or has a symlink in any component through
  `inbox/<role>`. Components are checked before directory creation and again
  before publication; a check-then-use swap remains a known race. Sender defaults
  to `main`.

### Pi sub-controller harness (P-plat-PICTL)
- Add a dependency-free JavaScript core and explicit pi extension for
  peer inboxes, bounded loop guards, persistent wake-ups, PID-namespace
  monitors, event logging and self-compaction recovery.
- Add `pi-ctl-launch.sh` and its pane script. The launcher supports either
  Open Design provider, keeps a per-role pi session, and loads only the matching
  key inside the tmux pane. It does not write project trust settings.
- Give peer messages and wake-ups stable ids and retain their claims until pi's
  persisted custom-message entry confirms delivery. Retry unconfirmed delivery
  with bounded backoff, and use a tested main bridge with explicit id
  acknowledgments and the same peer-trust header.
- Wait for a PID-namespace readiness marker before reporting a monitor started,
  and preserve the last resumable pi session id until a new pane signals
  `session_start` readiness. Automatic compaction supplies a supported
  `CompactionResult` summary.
- Add fake-pi API coverage and four mutation checks to the registered controller
  suite. Live pi/provider behavior remains for an operator smoke run.

### Parallel controller mutation checks (P-plat-35)
- `tests/test-mutations.sh` now submits the existing `expect_killed` calls to a
  bounded pool, defaulting to `nproc` capped at the inherited 3-CPU
  `tester-unified` environment limit. `CONTROLLER_MUTATION_JOBS=1..3` selects an
  explicit width; invalid or ineffective values refuse. Worker checks have a
  600-second wall bound, a 1 GiB virtual-address-space bound, and the suite
  lane has a 4 GiB memory cap. Timeout, memory/resource-limit and runner errors
  fail the lane instead of counting as KILLED. The pending dispatcher skips
  blocked same-suite checks, starts other eligible checks, preserves exclusive
  groups, and reaps whichever recorded worker finishes first. Missing results,
  duplicate labels, incomplete counts and survivors still fail closed. The
  ordinary suite test files remain sequential and unchanged.
- Fix round 1 adds deterministic two-survivor ordering, per-bound unit cases,
  effective-width and no-worker wait guards, and reporting that summarizes
  checks left unstarted after a survivor. It lengthens three pi-impl event and
  readiness bounds and three wrapper readiness polls to 60 seconds. The round
  1 work report records the review dispositions and per-file scheduling
  estimate.

### Added
- **Per-command PID namespace guard for pi implementer bash (P-plat-26d).** A tracked `pi-pidns-extension.js`, explicitly selected with `--no-extensions -e` on first launches, resumes and automatic continuations, replaces both the built-in bash tool and user `!`/`!!` operations with `pi-pidns-bash`. With the tracked extension, Python bootstrap, worker and launcher unchanged, each command starts in a fresh user and PID namespace; the wrapper hides the tmux socket directory and Docker API socket paths and refuses with exit 125 before running a command if bwrap cannot set it up. The Python bootstrap starts as `/usr/bin/python3 -IS`: interpreter startup ignores `PYTHON*` settings and skips site initialization before bwrap, while the original environment remains available to Bash commands. It restores `SIGPIPE` and `SIGXFSZ` to their default dispositions before execing Bash, and strips `BASH_ENV`, `ENV`, exported Bash functions, `SHELLOPTS` and `BASHOPTS`; `pi-impl.sh` strips child startup hooks before preflight and every Pi invocation. A same-user agent can edit these guard files and change how a later command starts, so the guard prevents accidental signal commands through the current launch path but is not tamper-resistant (CTL-65). `pi-impl.sh` probes the wrapper before claiming the run name and refuses with exit 2 on failure. Worktree settings cannot replace the CLI extension and no settings file is written. With those guard assets unchanged, the namespace blocks the current command's signals to outer PIDs; it does not confine file writes, network access or other Unix sockets, and `/proc` remains the outer procfs (`kill -0 1` succeeds for namespace PID 1). Tests and mutants cover argv, fail-closed behavior, launch refusal, all pi launch paths, review-mode invariance and a live signal-zero isolation probe that skips loudly if the gate forbids user namespaces.
- **A pi run mode, and review mode is the wrapper's own switch (P-plat-26c).**
  `pi-impl.sh` takes `PI_RUN_MODE=implementer` (default) or `review`. Review
  mode puts the read-only set defined ONCE in `scripts/controller/pi-review-argv`
  (`--tools read,grep,find,ls`, `--exclude-tools mcp__*`, `--no-extensions`,
  `--no-mcp`) in the wrapper's OWN argv, so the first launch, a manual `resume`
  and every automatic continuation carry it; the previous seam (a caller
  exporting the list through `PI_EXTRA_ARGS`) is gone, and `pi-review.sh` sets
  the mode instead of carrying a second copy of the list. In review mode any
  non-empty `PI_EXTRA_ARGS` is refused (exit 2) — every spelling pi accepts for
  tools, extensions, MCP, skills, prompt templates and project trust is named in
  the message first — so a review cannot be widened back to a shell, and an
  unclassified spelling takes the same exit rather than slipping through. The
  mode is recorded by run name (`<runs-dir>/<run>.mode`) and by session
  (`<runs-dir>/session-modes/<session-id>`): a resume records its known id before
  invoking pi, and a first launch records it after pi returns with the id.
  Resumes require an exact id in a session-mode record, `.thread`, or a session
  event in the bounded 64 KiB head of a run stream. They read the matching
  names' mode records and review material, so an active or killed first review
  is found before `.thread` or session-mode state exists. Forced name reuse
  persists the old session mode before retiring its `.thread` and `.jsonl`.
  Review is sticky across
  fresh run names; a CALLER asking for implementer mode on a recorded review is
  refused before the name is claimed. Session records are locked and monotonic:
  review can never be replaced with implementer. An implementer name or session
  resumed as review keeps the stricter mode and records it. An unreadable or
  invalid record is refused instead of guessed, a missing current-name record
  with `<run>.review-d/before-state.txt` beside it is resumed as review, and a
  pre-existing implementer session without review evidence resumes unchanged.
  A `PI_RUN_MODE` value supplied only by `controller.local.env` is a default for
  launches that name none: it never flips a caller's review, and against a
  record it is printed, not obeyed.
- **A fixed rule paragraph on every pi prompt.** `<mode>-prompt-rules.md` beside
  the wrapper is appended to the prompt of every launch and to the automatic
  continuation; a launch whose file is missing is refused (exit 2). The
  implementer paragraph bans pattern kills (`pkill`, `killall`, `pgrep`-then-kill,
  a `/proc` loop, signals to a group or a foreign pid), confines signal and
  TERM-trap tests to a capped container with a private PID namespace against PIDs
  the test recorded itself, and forbids shell experiments in the shared
  devcontainer; the review paragraph says the run executes nothing.
- Tests: `tests/test-pi-impl.sh` gains the run-mode checks (`review-argv`,
  `implementer-mode`, `review-argv-definition`, `mode-value`, `mode-extra-args`,
  `mode-sticky`, `mode-session-thread`, `mode-session-record`,
  `mode-session-implementer`, `mode-evidence`, `mode-rules-file`, `mode-local-env`,
  `mode-record`, `mode-prompt`), the fake pi now records one argv element per
  NUL-terminated record, and `tests/test-mutations.sh`/`mutate-sources.py` carry
  one hand mutant per new refusal. `tests/test-pi-review.sh` asserts the review
  launch is in review mode and records its mode.

### Local gate admission on the 60 s window (CTL-57, operator 2026-11-27)
- `gate-run.sh` now waits while memory PSI `full` **avg60 >= 10** (was avg10 >= 3); avg10 spikes are ignored. The wait,
  bound, exit 75 and unreadable-file rules are unchanged. `dev` host-admission/1 (`full` avg10 >= 3) and
  `scripts/netcup/runner/remote-gate.py` (memory `some` / io `full` avg10 > 25) are unchanged and differ; unifying them
  is open. Tests: `tests/test-gate-slots.sh`; one new hand mutant (`psi-window`).

### Resume and keep-alive pane guards (P-plat-22c)
- `resume-lib.sh` owns the pane view and shared markers used by both resume helpers and `ctl-keepalive.sh`. `pane_view`
  trims rows below the mode line only for the unfocused agents-panel hint, so panel rows cannot hide busy markers or
  dialogs. A resume helper proceeds only when it recognizes a prompt box: the top rule is directly above the live input
  row, a plain rule is directly below it, the input is empty, and no dialog or busy marker is present. The live main
  controller's labelled top rule is recognized. Missing boxes, drafts, dialogs, text and busy panes remain not ready;
  no-box, dialog and spinner refusals log their reason once per wait. Compaction is busy when its marker appears at or below the box's top rule, or
  when one of `·✢✳✶✻✽*` precedes `Compacting` and an ellipsis within the six non-blank lines above that rule. The
  keep-alive watcher uses the shared plain/labelled rule matchers and dialog check, while retaining its 80-column and
  six-line input-box checks. Dash-prefixed draft lines are data to the rule matchers, never command-line switches.
  Tests: panel heights 1, 3, 6 and 12; another permission mode; empty-first-row drafts including dash-prefixed lines;
  spinner frames at the scan boundary and `● Compacting now.` prose; and the live labelled top rule, all in the resume
  tests. Keep-alive draft and pane checks use the shared `tests/pane-frame-lib.sh` and the sanitized real panel capture.
- The logged footer uses the same trimmed view as the idle check. The helpers still do not impose the watcher's width
  floor, so a very narrow pane can wrap or truncate a busy marker; the known limits are recorded in
  `docs/design/agctl/CONTEXT-ECONOMY.md`.
- `ctl-doctor.sh` compares `CONTROLLER_HOME` against a quoted `"${HOME:-}/controller"` (an unquoted right-hand side is
  a glob pattern), and the design note describes the shared pane view without treating the focused panel as captured fact.

### Changed
- **Signal guard for every pi run (P-plat-31).** `pi-impl.sh` now prepends
  `scripts/controller/pi-shims/` to the agent's `PATH` for the first run, a resume
  and every automatic continuation (the agent only; the wrapper's own commands
  keep the caller's `PATH`; `${PATH:+:$PATH}`, so an unset or empty `PATH` never
  hands the child an empty field, which would mean the current directory). The
  three POSIX shims refuse a pattern kill: `pkill`
  and `killall` always (one `pi-shim: refused <name>` stderr line, exit 126), and
  `pgrep` whenever an argument would signal (`--signal`, `--signal=<sig>`,
  `--kill`, a `-<SIGNAME>`/`-<number>` spelling), while a plain `pgrep` still
  execs the real one found on `PATH` (exit 127 when there is none). The launch
  is refused (exit 2) with a named message when a shim is missing or not
  executable (that check runs before the run name is claimed, so a refusal leaves
  no record behind) and when pi's own managed-bin directory
  (`$PI_CODING_AGENT_DIR/bin`, default `$HOME/.pi/agent/bin`) holds one of the
  three names: pi prepends that directory to the agent's `PATH`, so it would
  shadow the shim. The value is resolved as pi resolves it
  (`dist/utils/paths.js` `normalizePath`: `~` and `~/x` against `$HOME`), and a
  value that is still not absolute is refused by name instead of guessed at. No
  environment variable turns the guard off.
  Covered by `tests/test-pi-impl.sh` (`signal-guard-*`; the fake pi asserts
  `command -v` resolves inside the shim directory and only then calls the shims
  on a pattern it made random -- every short signal spelling has its own case,
  plus two pass-throughs -- and the fail-closed check proves the `~/`
  expansion, the relative-value refusal and the managed-bin shadow) and by
  `tests/test-entrypoints.sh`, which now also requires the three shim files to
  be 100755 in the index. Known limits, recorded in the script header and the
  README: the bash builtin `kill` (a negative or foreign pid), an absolute path
  such as `/usr/bin/pkill`, a shell loop over `/proc`, `xargs kill`/
  `python3 -c 'os.kill(...)'`, and any script that resets `PATH` itself.

### Added
- `resume-read.sh <role>` (P-plat-22a): one read-only call prints the slices a restarted
  session needs (main: PRIME, the newest `RESUME HERE #N` block + its `(#N ...)` lines, the
  section 8 tail, the last 3 operator-decision sections, `git log -8 origin/main`, the worktree
  count; a topic: STATE.md, platform/assay HANDOFF block, a newer successor handover,
  PRIME-<topic>, PROGRAM.md sections 1-3 headings + section 8 tail), each under a header with
  size and cap, cut at its cap with a visible marker, `MISSING` for an absent file, exit 2 for an
  unknown role. Test: `tests/test-resume-read.sh` (wired into `run-suite.sh`).

### Pi review launcher (`pi-review.sh`) fix round 2 (P-plat-26b, r2 review)
- **A report the launcher could not save is never green.** The two post-launch write branches (the report path taken by another writer after the checks, and a `cp` that fails) record `REVIEW-NO-REPORT` in the marker of THIS launch before exiting 2. Without it their line 1 stayed pi-impl's `EXIT=0 OUTCOME=SUCCESS`, so `job-status.sh`, `job-check.sh` and `ctl-status.sh` showed a review the launcher had refused to certify as successful. The containment leg of the L5 check (a symlink into the worktree) now has its own name, and the re-check leg has its own test: the path appears DURING the run, which only the re-check before the write can see.
- **`job-status.sh` scans the whole marker.** It read lines 2+ only, so the launcher's no-marker fallback (`EXIT=5 OUTCOME=REVIEW-BUDGET` as line 1) was named only because line 1 was printed verbatim. All three readers now apply the one rule — any line that CONTAINS one of the four class words — and the class word leads the row in every case. A verdict on line 1 and a verdict on line 2 are pinned by tests, and a clean marker must stay unprefixed.
- **The marker records which stop form the budget used.** `REVIEW-BUDGET-STOP=group|pid` is appended beside the verdict. A `pid` stop signalled only the wrapper's child, so it does not confirm that the reviewer's own `pi` stopped; the README says so and tells the controller to read the form before starting a successor review on the same account. The line is a qualifier, not a fifth class word: no reader can treat it as success.
- **Nits:** the budget message no longer prints `pi-impl exit 0` for a launch that was never reaped (`exit unknown` instead), and the L5 re-check says in place that it is check-then-use — it closes the window between the pre-launch refusal and the write, not the instant between `[[ -e ]]` and `cp`.
- Tests: the three readers are asserted on the marker the launcher itself wrote (`test-pi-review.sh`); one new pi-review mutant (`pi-review-report-write-failure-silent`) and one job-status mutant (`job-status-verdict-scan-line1`). The re-check branch of the write is pinned by its own test (rc 2, the racing writer's file intact, the marker verdict, all three readers) rather than by a second full-launch mutant.

### Pi review launcher (`pi-review.sh`) fix round 1 (P-plat-26b, r1 review)
- **A cut-off review no longer certifies itself.** The report is persisted only for a settled success class: `SUCCESS` or `UNCOMMITTED`, read from `<run>.done` line 1. Every other zero-exit class writes no report and exits non-zero — `CONTEXT-FULL`, `TOOL-CALL-NO-TEXT`, `NO-REPORT`, `INCOMPLETE`, `ERROR`, `USAGE-LIMIT` are `REVIEW-NOT-SETTLED` (exit 6), the empty/thinking-only classes stay `REVIEW-NO-REPORT` (exit 2). Text in the final message was never the same thing as a completed review: pi emits partial text on `stopReason=length`. A `USAGE-LIMIT` now says "out of balance" instead of being folded into `REVIEW-NO-REPORT`.
- **An earlier review's material is never rewritten.** `<run>.review-d/before-state.txt` is refused up front (same shape as the stale-report refusal), so a retried run name cannot delete the record of what the tree looked like when the earlier review started and then have pi-impl refuse the launch. The budget validation moved before the material is rendered, for the same reason.
- **The budget stop verifies the process group before using it.** The launch's pgid is read (`ps -o pgid=`); the group is signalled only when it really is the launch's, otherwise the launch pid alone, and the log says which form was used. Liveness is a three-state read (`kill -0` plus `ps` state, so a zombie is `gone`), and an unreadable liveness is `unknown` — never "alive" (which would block forever) and never "gone" (which would certify a stop nobody observed). A launch not confirmed stopped after TERM+KILL+waits is named with its pid and the wrapper exits 5 instead of waiting for it. That last branch is a safety valve the suite cannot construct (a KILL to the wrapper's own child always works here), so it is STATED in the script header and the README and not certified by a test or a mutant; `tests/mutate-sources.py` says the same where its mutant list would otherwise imply it is covered.
- **`REVIEW-NOT-SETTLED` reaches the `.done` readers** (`job-check.sh`, `job-status.sh`, `ctl-status.sh`), and the three readers now share one rule (the marker line *contains* the verdict — a whole-line test missed the launcher's no-marker fallback, which writes its verdict INTO line 1). `ctl-status.sh` no longer prints such a verdict twice.
- **`PI_REVIEW_MAX_SECONDS` defaults to 7200**, not 1800: a max-effort review of a ~1200-line diff did not finish inside 3600 s, so the old default stopped real reviews and reported them as budget stops. The effective limits are printed at launch.
- **Docs say what is enforced and what is not**: the `read` tool is not confined to the worktree (it can read credentials under `$HOME`); exit 0 means exactly one thing; the old "any pi or pi-impl exit status passes through" sentence is gone. `pi-impl.sh` announces every non-empty `PI_EXTRA_ARGS` (L2), `test-pi-impl.sh` and `test-mutations.sh` unset the pi seams (L3), RG-315's test now fails for the plausible wrong glob and `scripts/netcup/CONSUMERS.md` names `*progress*.jsonl` (L4).
- Tests: `tests/test-pi-review.sh` (`pi-length` fixture writes no report and exits 6; the `pi-402` fixture is `REVIEW-NOT-SETTLED`; the retried name leaves the earlier `before-state.txt` byte-identical; a pgid shim proves the pid-only fallback and its message; a dangling report symlink is refused by the containment check), `tests/test-ctl-status.sh`, `tests/test-job-check.sh`, `tests/test-pi-impl.sh`, and **three** new pi-review mutants (`pi-review-report-on-any-text`, `pi-review-material-overwrite`, `pi-review-group-unverified`; `pi-review-stale-report-overwrite` was retargeted, not added). The unreadable-liveness (`unknown`) branch has no test: the only `ps` shim answers `pgid=` and delegates the rest, so nothing exercises it.

### Pi review launcher (`pi-review.sh`): a reviewer that cannot run anything, and honest coverage (P-plat-26b)
- **No shell, no writer, enforced before the launch.** `pi-impl.sh` gains the `PI_EXTRA_ARGS` seam (one argv element per LINE, so a tool list stays ONE value; never word-split or `eval`ed) and refuses the launch contract it owns (`-p`, `--mode`, `--model`, `--thinking`, `--session*`, `--continue`, `--resume`, `--fork`, `--`). `pi-review.sh` exports `--tools read,grep,find,ls`, `--exclude-tools mcp__*`, `--no-extensions` and `--no-mcp` through it, so a reviewer has no tool that can run a program (the 3 GB echo-loop class), and no tool that can write. Source: pi 1.6.0's own `--help` and `docs/cli.md` ("Default enabled tools are `read`, `bash`, `edit`, and `write`"; `--tools` replaces the selection). The launcher renders what the reviewer needs instead, into `<runs-dir>/<run>.review-d/` (outside the worktree): `commits.txt`, `diff.txt`, `files.txt`, `uncommitted.diff`, `status.txt`, a prompt copy naming them, and `before-state.txt`.
- **The reviewer's final message IS the report.** `--report` is no longer passed to `pi-impl.sh` (its report check would always say NO-REPORT) and `PI_REPORT` is cleared for the child: the launcher copies `<run>.last.txt` to `--report` after the run settles, outside the after-state comparison. A settled run with no text is `REVIEW-NO-REPORT` (exit 2).
- **A review budget, enforced during the run:** `PI_REVIEW_MAX_SECONDS` (1800), `PI_REVIEW_MAX_STREAM_BYTES` (268435456), `PI_REVIEW_POLL_SECONDS` (15) and `PI_REVIEW_KILL_WAIT_SECONDS` (10). The launch runs in its own process group; over budget it is TERMed (pi-impl, the pi it execs, the liveness sidecar), KILLed after the wait, and the run is marked `REVIEW-BUDGET` (exit 5). A non-integer value is a refusal.
- **A stale report is refused** (N1): an existing `--report` path exits 2 before anything is rendered or launched, because the reviewer cannot rewrite the file and a retried review that says nothing would otherwise leave the previous one certified.
- **Worktree-scoped state, five more classes** (N2, N3, N4, N11, r1 #10): the symbolic HEAD (`DETACHED` when detached), `git ls-files -s -v -z` (index entry flags), `git rev-parse --git-path info/exclude` (or `ABSENT`), the content hashes of pre-existing untracked files, and `git diff --no-ext-diff --no-textconv --no-color HEAD --binary`. Whole-repo refs and the common config are deliberately NOT compared (other sessions move them). `realpath -m` failing on the report path is now a refusal instead of a raw-spelling comparison.
- **A refused launch no longer stamps a foreign marker** (r1 #7): the marker's mtime is captured before the launch, and if the tree changed while no marker of ours appeared, the wrapper exits 2 naming that record instead of appending to it.
- **The `.done` readers see every review verdict**: `job-check.sh` turns `REVIEW-MODIFIED-TREE`, `REVIEW-BUDGET` and `REVIEW-NO-REPORT` red; `job-status.sh` and `ctl-status.sh` print the verdict beside pi-impl's line (subtask 1 landed the first of the three, this wave completes the set).
- **README and header say what is enforced and what is only detected**: the tool set and the budget are enforced; the before/after comparison is detection, and the README lists the values it compares, the values it deliberately does not (ignored paths, `.git` beyond those values, the shared checkout, other worktrees) and the kill path (`<run>.lock`, never the launcher pid).
- **RG-315 (core's item, not filed on main yet)**: `scripts/netcup/runner/remote-gate.py` collected `-name 'progress*.jsonl'`, and `find -name` matches the BASENAME, so a remote r2 lane's `r2-progress.jsonl` never came back in `artifacts.tgz`; the pattern is now `*progress*.jsonl`, with the `.assay`/`.run-gate` path filter and the 50M cap unchanged. Test: `scripts/netcup/tests/test_remote_gate_repos.py`.
- Tests: `tests/test-pi-review.sh` (the argv is read one-element-per-record, so the tool list is proven to be ONE argv entry and `bash`/`edit`/`write`/`powershell` to be absent; budget kill path with tiny intervals; stale report; branch switch, index flag, exclude, untracked-content and dirty-diff classes; foreign marker; unresolvable report path; the no-text verdict), `tests/test-job-check.sh`, `tests/test-ctl-status.sh`, `tests/test-pi-impl.sh` (`PI_EXTRA_ARGS` contract refusal), the netcup test, and `tests/test-mutations.sh`.

### Pi review launcher (`pi-review.sh`)
- `pi-review.sh` (new; `tests/test-pi-review.sh` with the fake `pi` and account seams of `test-pi-impl.sh`): the pi counterpart of `codex-review.sh`, and a thin wrapper over `pi-impl.sh`. It runs the review on the Open Design account the implementer did NOT use, derived from `<implementer-run>.route` when that pins one and otherwise from `<implementer-run>.thread` via `opendesign-accounts.py find-thread-account`; an account it cannot find is refused with exit 2 (never a fallback to the implementer's account), and `--account volker|github2` pins the reviewer directly. Before and after the launch it records `git rev-parse HEAD`, `git status --porcelain=v1 -uall` and a hash of `git diff HEAD`; any difference appends `REVIEW-MODIFIED-TREE` to `<run>.done`, prints it and exits 4 without reverting the change. `--report` is passed through, so a review that writes no review file stays `OUTCOME=NO-REPORT`, and a report path inside the reviewed worktree is refused. `pi --help` can restrict tools (`--tools`, `--exclude-tools`, `--no-tools`) but `pi-impl.sh` has no pass-through for extra pi arguments, so that restriction is a follow-up rather than part of this change.

### Keep-alive: one trimmed pane view for every ping check (P-plat-22b E fix 1)
- `ctl-keepalive.sh`: `pane_view` gives the busy, dialog and prompt-box checks ONE capture that is measured from the
  MODE line (`⏵⏵ bypass permissions on`) instead of the last line of the pane, so the agents panel below it can no
  longer push `esc to interrupt` or a menu out of the bottom windows and let a ping into a busy pane. The trim happens
  only while the mode line carries the unfocused hint `↓ to manage` (`BOX_PANEL_HINT`): a focused panel is not
  captured yet and may look identical, so without the hint nothing is trimmed and the strict box geometry refuses the
  pane. Built from the real capture (`tests/fixtures/keepalive/idle-agents-panel.ansi` edited per frame): `H1` busy,
  read-back, dialog and draft refusals plus the `M1` focused-panel refusal; `box_ok` no longer trims on its own.
  The watch loop is `while (( ! stop ))`, so a TERM during the sleep ends it without one more poll.
- `ctl-doctor.sh`: the printed start command carries `CONTROLLER_HOME=<path>` when it is not the default
  `$HOME/controller` (else the watcher would write its pid file elsewhere and the check keeps saying absent), and a
  pid file without a trailing newline reads as a pid instead of a stale file.
- `tests/test-entrypoints.sh` fails when `git ls-files` lists no row at all or when `ctl-keepalive.sh` is not among
  them. `docs/design/agctl/CONTEXT-ECONOMY.md` step 5 describes the mode-line view and the one-label top rule.

### Keep-alive follow-ups
- `ctl-keepalive.sh`: break the watch loop immediately after a poll in which SIGTERM/SIGINT set
  `stop`, instead of sleeping once more while holding the singleton lock. The smallest
  source-only test seam is named in its header. `ctl-doctor.sh` now reports
  `keepalive: running pid <n>` only from `/proc/<pid>/cmdline`, otherwise WARNs `absent` or
  `absent (stale pid file)` and prints the detached start command; it remains read-only and
  has no `--fix` mode. The watcher and every other `scripts/controller/*.sh` entry point are
  100755 in the git index (the sourced `lib.sh` and `resume-lib.sh` are the explicit
  exceptions). The watch fixtures now include sanitized real panes for the IDE-switch notice
  and the agents panel below the mode line. Tests: `test-ctl-keepalive.sh`,
  `test-ctl-doctor.sh`, new `test-entrypoints.sh`; all wired into `run-suite.sh`.

### Test fix: piped `grep -q` under pipefail
- `tests/test-ctl-state-backup.sh`, `test-gate-slots.sh`, `test-skills-sync.sh`: a producer piped into `grep -q` could get SIGPIPE (rc 141) when grep exited on the first match while the producer was still writing, and `pipefail` then made the condition false (`--include-large must archive the large file` failed on r1002, 2026-11-24). The three uses now read to EOF (`grep ... >/dev/null`). `test-job-check.sh` was reviewed and left alone: its `grep -qF` calls read a file argument, not a pipe.

### Keep-alive watcher (P-plat-22b part D)
- `ctl-keepalive.sh` (new; `tests/test-ctl-keepalive.sh` with a stub `tmux`, fake sessions, JSONL and /proc, fixed clock): one detached process types `[keepalive] cache refresh only: reply ok, no tools` into the idle, EMPTY single-row prompt box of the named controller panes 55-59 min after the last real API request (newest assistant record with usage; Claude Code's synthetic API-error records are skipped), at most `KEEPALIVE_MAX` = 3 in a row and one per anchor, none at >= 300k context. Pane -> session via `~/.claude/sessions/<pid>.json` with liveness, `procStart`, tmux-session and duplicate-name guards. The ping is read back after 1 s (NBSP = space) and only an exact match gets Enter; a busy pane, a dialog, a multi-line draft or foreign text aborts (our own partial text is cleared with C-u) and `~/controller/keepalive/<sid>.abort` holds the anchor. A SIGTERM waits out a running ping. Dialog and box markers are UNVERIFIED named variables; DeepSeek/Open Design cache constants (110 / 100 min) are recorded in the header, no code path. ctl-doctor integration (`keepalive: running|absent`, `--fix` start) is a follow-up.
- `resume-lib.sh`: `pane_state` split into `pane_state_of` / `input_row_of` (same behaviour, reused by the watcher); `resolve_pane` (exit 2 when the target does not resolve to a pane id) and `lock_pane`. `compact-resume.sh` / `clear-resume.sh` lock on the resolved `#{pane_id}` like the watcher (exit 7 after 2 min on a held lock). Their tests use a temp lock dir (`*_LOCK_DIR`) and a stub `display`.

### Changed
- `hooks/ctx-hooks.py` context policy (P-plat-22a, operator 2026-11-24): the controller is
  INFORMed at 200k to reach a voluntary stop for compaction (write the handover, launch
  `compact-resume.sh` detached), reminded more urgently at 250k, and at 300k the yield is
  FORCED: new mode `pre-tool-use` lets `CTX_FORCE_GRACE` (5) tool calls pass, then denies every
  call except Write/Edit under the state directory or of `plan.yaml` and a Bash call that is only
  the `compact-resume.sh`/`clear-resume.sh` launch (fail open without a readable fill or state;
  never for agents). The 500k/650k ceilings, `CTX_SOFT_CONTROLLER`/`CTX_CONTROLLER_SOFT` and the
  `autoCompactWindow` lookup are removed; the growth marker counts calls to the forced yield.
  A NEW `PreToolUse` entry is needed in `.claude/settings.local.json`. The session-start text
  names `resume-read.sh <role>` as the one first command, keeps the live hook's pointers (PRIME,
  PROGRAM.md sections 1-3 and the section 8 tail, ListAgents, write your state file) and prints
  the block's `FIRST ACTION` line (P-plat-05 r2 nit 4).
- P-plat-05b (r2 nits): the tests run against a throwaway default state directory
  (`CTX_STATE_DIR`), so a run from the main checkout never writes the live hook log;
  `readback-state-<sid>.json` moved to `<state>/hooks/` (the old location is still read);
  pre-compact prunes (newest 3 readbacks per session, pressure/force/readback-state files
  untouched for 14 days); AGENTS.md and HARNESS-COMPACTION-CHECKLIST.md name
  `readback-<sid>-N.md`. Mutants: ceiling/soft-alias/effective-soft/soft-handover removed, 11
  added for the thresholds, the grace, the allow-list, prune, FIRST ACTION and the legacy state.
- `dev-profiles.toml:57` (hostobs profile): `dev_image` is now
  `tester-unified-rust-dev:rs-20261124b`, moved by q266 (hostobs P-hostobs-09,
  vbpub@2d2e1a566); recorded here, the file itself is unchanged by this entry.
- `hooks/ctx-hooks.py` is now a drop-in replacement for the untracked live hook
  `.controller-state/hooks/ctx.py` (CTL-43; wiring and deleting `ctx.py` are the
  controller's step): only the command path in `.claude/settings.local.json`
  changes. The pressure ladder reads its ceiling from
  `~/.claude/settings.json` (`modelSettings.<model>.autoCompactWindow` of the
  transcript's model, else the top-level `autoCompactWindow`, else 500000) and
  prints the live hook's growth marker ("calls to the Nk ceiling"). One soft
  threshold per kind: `CTX_SOFT_CONTROLLER` (alias `CTX_CONTROLLER_SOFT`, default
  650000) and `CTX_SOFT_AGENT` (default 200000). A controller below its threshold
  persists and keeps working; at or past it, it is told to write the handover
  (controller-handover skill), sync the plan, set READY and end the turn
  (operator 2026-11-18: auto-compaction is not a safe handover). An agent gets
  the marker only until its threshold, then finish-or-PARTIAL. `CTX_HOOK_ROLE`
  is honoured. Ported from the live hook: the stale-HANDOFF warning (older than
  15 min, controller past 200k), the growth line, the PreCompact "merges since"
  list. `session-start` prints the READ FIRST list of the newest `RESUME HERE #N`
  block of HANDOFF.md instead of a hard-coded order. New `CTX_REPO_ROOT` and
  `CTX_HANDOFF_FILE`; the default state directory is the nearest
  `.controller-state` above the hook's `cwd` (else the repo holding the script,
  else nothing is written). The pressure state file is keyed by session id as
  well and lives in `<state>/hooks/`. 12 new hand mutants.
- `hooks/ctx-hooks.py` review round 1 (P-plat-05): readback files and state are
  per session (`readback-<session_id>-N.md`, `readback-state-<session_id>.json`),
  `session-start` names a readback only when that session's own last build
  succeeded and prints the live hook's role rule before the main controller's
  list (`CTX_MAIN_CONTROLLER` names it), `CTX_HOOK_ROLE=agent` skips the
  pre-compact build, the handover note fires at `min(soft, ceiling - 50000)`
  (warning event in the log), and the "weigh the three things" sentence is back
  in every note that tells a role to decide. 5 more hand mutants.

### Suite budget and remote-gate OOM classification (P-plat-23)
- `run-gate.toml` `[lanes.suite]` budget 30m -> 90m (measured 29m57s wall on r1002, 34m59s and 55m14s on v1001; slowest x 1.6).
- `remote-gate.sh`: classification reads runner- or run-gate-written evidence only.
  A run-gate `BUDGET_EXCEEDED` verdict (run-gate exits 4), read from run-gate's own
  verdict line for the lane anchored at the line start, is never `INCONCLUSIVE-OOM`
  and keeps its code. rc 76 needs a slice oom_kill delta above 0. Words in the lane's
  own output (`OOMKilled`, `oom-kill`, `Killed`, `exit 137`, `BUDGET_EXCEEDED`, e.g.
  from tests that print them) no longer decide anything.

### Hygiene notifier (P-plat-22b part C)
- `ctl-hygiene.sh` (new, report-only, always exit 0): `HYGIENE <rule> <path>: <value> (threshold <t>)` lines for MEMORY.md size/stale markers/dead links (M1-M3), handoff and STATE block counts and size (H1, H2), stale or non-programme `handovers/` files (S1) and closed-entry share of tracked backlogs (B1). B1 follows the R2-4 review: the entry heading accepts `B001` and `IOB-BL-40` style IDs (any ID part with a digit), a status word in the heading's parentheses closes an entry, and a file with Status lines but no parsable entry is reported as `unparsed`. `ctl-doctor.sh` appends the lines to its report (`hygiene` array in `--json`), never changing the exit status. Tests: `tests/test-ctl-hygiene.sh` (fake trees, pinned date) and a hygiene case in `tests/test-ctl-doctor.sh`; both wired into `tests/run-suite.sh`. Each rule group runs in its own guard (an exception becomes a `HYGIENE error <group>` line, later groups still run). Hand mutants: `ctl-hygiene-state-default`, `ctl-hygiene-heading-paren`, `ctl-doctor-hygiene-default` (the doctor test and `test-ctl-hygiene.sh` also run the production defaults: doctor to hygiene script, main-checkout state dir from a linked worktree, memory dir under HOME). `ctl-doctor.sh --help` stops at the header. Follow-ups: CTL-63, CTL-64.

### Launcher must-fixes (CTL-38, CTL-42 part 1)
- CTL-38: every Codex exec path — new, manual resume, and automatic
  continuation — now derives `<run>.last.txt` from the last completed
  `agent_message` item in that invocation's JSON stream. A stream with no final
  text removes a stale file; the old `.done` outcome remains unchanged.
- Codex and Pi Open Design routes default to the catalog maximum `max` effort;
  `CODEX_EFFORT` and `PI_THINKING` still override it. Codex `.done` appends
  `EFFORT=<value>` after the historical fields; that field is Codex-only and
  Pi records no thinking level in its `.done` marker.
- `CODEX_EFFORT` accepts only `minimal`, `low`, `medium`, `high`, `xhigh` or
  `max`; another value exits 2 before the owner record or child launch.
- CTL-42 part 1: Codex accepts a `sol` route using `$HOME/.codex`, Luna defaults
  to `$HOME/.codex2`, and `CODEX_HOME_OVERRIDE` wins on Luna and an explicit
  `CODEX_ROUTE=sol codex-impl.sh` launch. `codex-review.sh` deliberately gives
  `CODEX_HOME_REVIEW` precedence, so a caller's override cannot redirect a
  review. Repository guidance names the wrappers rather than a Codex home. The
  limits note and reader remain dropped.
- Route/home migration: usage-limit recovery now accepts the review's `sol`
  `.route` value. Previously started Luna threads under `$HOME/.codex` must be
  resumed with `CODEX_HOME_LUNA="$HOME/.codex"`, because new Luna runs default
  to `$HOME/.codex2`.
- `gate-run.sh` validates `CONTROLLER_GATE_SLOTS` with explicit ASCII digit
  lists, so a Unicode collation cannot admit a non-ASCII digit.

### Added
- `dev`, `dev_profile.py`, `dev-profiles.toml`, `docs/DEV.md` (P-plat-02, CTL-52): the generic remote dev tool. `dev -p <project> <verb>` syncs the worktree (committed head as a bundle, plus patch and untracked files up to 20 MiB) to a gate host and runs the project's test, lint, build or shell verbs in the capped, network-less container of its run-gate environment; ten profiles (hostobs, run-gate-project, cmru, libraries/cli-extended, fleetd, assay, tls-edge, ciu, scripts/controller, scripts/netcup). Host admission `host-admission/1` (wait while memory PSI full avg10 >= 3, one start at a time, exit 75 when not admitted), `dev gc` for stale host state. Not gate evidence: banner on the first and last stderr line. `tests/test_dev.py` runs first in the `suite` lane; 8 new hand mutants (`dev-*`). `hostobs/tools/dev` is now a shim over it.
- `dev` review round 1 (P-plat-02): tty mode (`shell`, interactive `gdb`) exports `D`/`W` into the inner bash (it could not start a container); batch mode waits on a backgrounded docker client so a trapped signal removes the container at once (ssh drop without a signal documented as the remaining window); image refs, project key and mount paths are allow-listed (host-side injection) and the read-only `.git` mount is the tool's own, never a profile key; the patch ignores the cockpit's git config and a failed host sync step is exit 3 naming the step; the tool refuses (exit 2) to run from another worktree and the banner names the worktree; `docker inspect --type container`, user exactly 1003:1003, the container starts from the preflight's host image id. 3 more hand mutants (`dev-tty-env`, `dev-git-ro`, `dev-profile-image-regex`).
- `compact-resume.sh <pane> <guidance-file> <prompt-file> <log>` (P-plat-21 r1): the DEFAULT successor restart, productized from the gitignored original (wait for idle, `/compact <guidance>`, wait for the compaction to finish, type the prompt file; context kept as a summary, background work survives; measured 442k -> ~60k in ~46 s). Exit codes 0, 2 (bad arguments or no pane), 3 (never idle), 4 (compaction unfinished), 5 (the input line never emptied: before every typed send the pane must be idle AND the input row, the last line starting with `❯`, empty), 6 (a send-keys call failed; text is sent after `--`, so a prompt starting with `-` survives). The input-row check ignores Claude Code's dim prompt suggestion (capture with `-e`, dim runs dropped with `perl`; a plain capture made every idle pane look as if text was typed). The footer markers, idle polling and log/pane checks moved into the sourced `resume-lib.sh`, which `clear-resume.sh` (the `/clear` clean-slate option) uses too. New `tests/test-compact-resume.sh` (stub `tmux`, `COMPACT_RESUME_*` seams); AGENTS.md, the `controller-handover` skill and the agctl DESIGN (verb `agctl successor <pane> <prompt-file> [--clear]`) updated.
- `clear-resume.sh <pane> <prompt-file> <log>` (P-plat-21): the proven successor-restart helper for an interactive Claude Code session in tmux (wait for idle, `/clear`, wait for `ctx ?`, type the prompt file, Enter), from the gitignored program-directory original. Adds argument validation with a usage line, documented exit codes (0 sent; 2 bad arguments or no pane; 3 never idle, nothing sent; 5 input line never emptied; 6 a send-keys call failed), `set -u`, the footer markers as named variables (tied to Claude Code 2.1.331) and `CLEAR_RESUME_*` test seams. New `tests/test-clear-resume.sh` drives it against a stub `tmux`. Documented in AGENTS.md, the `controller-handover` skill and the agctl DESIGN (future verb `agctl successor`).
- `remote-gate.sh`: forwards `--collect-store <rel>` (repeatable), `--seed-store <local dir>=<rel>` (repeatable; the local side is made absolute) and `--store-max-mib <n>` to `remote-gate.py run`, one argv word per value, accepted in any order with `--base` and before `--`, with the runner's own refusals (including a `.git` path component) applied before a slot is taken (RG-298; semantics in `scripts/netcup/runner/README.md`). Test: `tests/test-remote-gate.sh`.
- `gate-run.sh`: after it holds a slot and before it starts `run-gate`, it waits while memory PSI `full` avg10 is >= 3 (CTL-57): one line a minute, bounded by `CONTROLLER_GATE_PSI_WAIT_S` (default 1800), then exit 75 "not admitted ... nothing ran" (never a lane verdict). An unreadable PSI file exits 75 at once. `CONTROLLER_GATE_PSI_FILE` is the test seam. Same rule as `dev` host-admission/1. Tests in `tests/test-gate-slots.sh` (the other gate-run tests run against a quiet PSI file); 9 new hand mutants.
- `rules.md`: "House rules for every implementer brief" (CTL-50): remote dev container before each commit (interim `hostobs/tools/dev` for Rust), no direct `hx.sh`/`ssh`/`docker` and no tests in the devcontainer, contract plus target size with at most 2 review rounds, explicit launch effort, unique run names with resumed runs verified from git, DONE/PARTIAL/BLOCKED with a finalization. `BRIEF-TEMPLATE.md`, `finisher-generic.md` and the README point to it; the README records the bash freeze (CTL-40).
- `remote-gate.sh`: `CONTROLLER_REMOTE_GATE_WORKROOT` sets where the per-run throwaway worktree lives (default unchanged: `$CONTROLLER_HOME/remote-gate-work`). A workroot under an IDE workspace folder makes the editor's Git extension adopt every scratch worktree as a repository ("too many active changes" popup) and lets language servers index it; point it outside every workspace folder.
- `ctl-limits.sh`: read-only reporting of 5h/weekly Codex usage, resets, credits,
  plan, newest run evidence, and Open Design `blocked_until` for Luna, Sol/review,
  and both pinned DeepSeek routes. Rollout attribution starts from the wrapper's
  `.route`/`.thread` records, never from a shared session directory; it resolves
  the shared session root once, does not follow nested links, reads only regular
  rollout files, inspects at most the final 2 MiB of each, and has a three-second
  wall budget. Supports `--json`, `--route`, `--max-age-hours`, `--runs-dir`,
  and an explicit wrapper-backed `--probe`; new `tests/test-ctl-limits.sh`.
- `codex-impl.sh`: Luna and Sol may print one informational stderr line from the
  newest recorded run's weekly usage. It never refuses, warns, sleeps, or
  changes the launch exit status; a run proceeds until the provider's actual
  limit hits. The reader starts as a best-effort detached background job before
  Codex launches, with no pre-launch rendezvous: the wrapper does not wait for,
  reap, or count it; the line may be lost; the job's own I/O and reader output
  own no caller pipe, while a duplicated original stderr carries only the
  optional line; it excludes the in-flight new run so it reads prior completed
  evidence; and the job uses a five-second timeout with a one-second SIGKILL
  fallback after SIGTERM. `codex-review.sh` pins the explicit `sol` route. A
  same thread resumed under another route is documented as an informational
  attribution limitation rather than guessed around.
- `gate-run.sh`: `CONTROLLER_GATE_SLOTS` (integer 1 to 8, default 2) sets the number
  of local gate slots (CTL-33). Slot 1 is `CONTROLLER_GATE_LOCK`, slot 2 is
  `CONTROLLER_GATE2_LOCK`, slots 3.. are `gate<N>.lock` in `CONTROLLER_GATE_LOCK_DIR`
  or beside `CONTROLLER_GATE_LOCK`; with one slot `CONTROLLER_GATE2_LOCK` is not
  required. Unset behaves and prints exactly as before (the existing two-slot test is
  unchanged); the default stays 2 because the controller devcontainer has an 8 GiB cap
  and was OOM-killed once. Invalid counts exit 2. `ctl-doctor.sh` prints the effective
  count and checks every slot lock. New `tests/test-gate-slots.sh`; 39 new hand mutants.

### Fixed
- `tests/test-pi-impl.sh` `check_live_snapshot` no longer polls 100 x 0.1 s (CTL-55): the fake agent holds after its whole stream is written (`FAKE_PI_HELD_MARKER`), the check asserts on the third distinct sidecar snapshot seen after that, releases the hold and reaps the wrapper on every path. Only a 300 s hang guard remains, reported as `inconclusive: no sidecar progress within the hang guard`, distinct from a real failure.

### Fixed (review round of the controller import)
- `ctl-state-backup.sh`: the member relabel no longer rewrites symlink targets
  (`--transform flags=rh`; an absolute link stays absolute, a relative one stays
  relative, hardlink members keep pointing at the relabelled member); a
  pre-existing `CONTROLLER_BACKUP_DIR` keeps its mode (only a directory the run
  creates is 700); `--verify` exits 1 for an archive with 0 members or without
  its sidecar; a `CONTROLLER_REPO` that is a linked worktree without
  `.controller-state`/`plan.yaml` prints a WARNING. 8 new hand mutants.
- `remote-gate.sh`: each old program-directory environment name that is set
  prints a one-line warning naming its `CONTROLLER_REMOTE_*` replacement (never
  mapped); a weights file that exists but cannot be read warns; the runner
  repository name defaults to `vbpub`; the runner snapshot is written to a
  `mktemp` file and renamed, so concurrent runs cannot corrupt it (a
  concurrent-run test with sync files). README documents the differences, the
  moved throwaway worktree directory and the rule to stop using the old tool
  before using this one. 7 new hand mutants.
- `chain-run.sh`: `--unset-env NAME` (repeatable); the README states that
  `gate-run.sh` requires both gate locks (a chain over unset locks still ends
  with `CHAIN-DONE`, by design) and the old-to-new remote log and marker names.
  2 new hand mutants.
- `ctl-doctor.sh`: FAILs when `CONTROLLER_GATE_LOCK`/`CONTROLLER_GATE2_LOCK` are
  unset, relative, equal or in an unwritable directory; `UserKnownHostsFile=/dev/null`
  no longer counts as a pin; the wording no longer claims nothing is executed
  (`controller.local.env` is sourced by `lib.sh`). 6 new hand mutants; the
  root-only unwritable-directory check prints a SKIP line and the mutation
  runner reports its mutant as skipped under uid 0.
- `run-gate.toml`: the `suite` lane budget is 30m (measured about 15 min wall at
  354 mutants; it was 15m, sized for 222).
- `scripts/netcup/runner/remote-gate-hosts.example.json` carries placeholder
  paths (CTL-30 fixed); CTL-31, CTL-32 in the backlog index; CTL-33 filed (local
  gate slot count is hardcoded to two).

### Changed
- Luna Codex runs now default to `CODEX_HOME_LUNA="$HOME/.codex2"`; the shared
  session database keeps its existing default. `codex-review.sh` keeps its Sol
  model and review-home default, and records the `sol` route so its recorded
  limits and informational note are not attributed to Luna. AGENTS.md and the
  controller README now route repository Codex work by wrapper and route name
  instead of asking an agent to choose a profile home.
- `gate-run.sh` defaults `RUN_GATE_PROFILE` to `off` (the caller can still set
  `on`): local gates run without profiling data so they behave the same before
  and after the resource-observer cutover. Reconciled from the program-directory
  copy, which was otherwise older (the repo copy already polls both slots).
  Two hand mutants.

- `remote-gate.sh` accepts the old pass-through spelling `-- --base <ref>` (and
  `--base=<ref>`) as the `--base` option: the base commit is bundled and
  forwarded once, instead of reaching the host's `run-gate` alone. A base given
  twice is refused. Two hand mutants.

- Rules and templates reconciled with the program-directory copies (the repo
  copies were the newer ones; only missing content was folded in): `rules.md`
  names `gate-run.sh` instead of a bare `flock` on one lock, forbids launching
  other agent sessions from inside a job, reports stale in-flight records
  instead of deleting them silently and requires a `description` on every Bash
  call; `BRIEF-TEMPLATE.md` section 6/8 gain the dependency, Docker, style and
  stop-condition lines; the two finisher prompts gain the "call tools for real"
  and incremental-report wording.

### Added
- `docs/STATE-VS-WORK.md` (the work-versus-state table with measured sizes, what the
  backup covers, what is rebuildable, the `git clean` hazard, operator checklist) and
  `docs/runbooks/host-access-template.md` (sanitized identity-checked host access flow,
  placeholders only, two sample host-table aliases). CTL-31 and CTL-32 filed.
- `ctl-state-backup.sh`: archive of the non-rebuildable controller state into
  `CONTROLLER_BACKUP_DIR` (refuses when unset, relative or inside a git work tree);
  `--list`, `--include-large`, `--max-file-bytes`, `--verify <archive>`; mode 0600,
  temporary name then rename, `.sha256` sidecar, symlinks stored as links, never
  `*.jsonl`, `.git`, worktrees, logs or artifacts. Test `tests/test-ctl-state-backup.sh`,
  15 hand mutants.
- `ctl-doctor.sh`: read-only preflight of a controller machine (home and env file,
  host table schema, key mode 600 and pin files, remote-gate allow-list, required
  tools, default tester image by exact name, the removed `run-gate-2560` tag,
  effective `RUN_GATE_PROFILE`, runs/logs directories, and the symlink-into-a-
  work-tree `git clean` hazard). Exits non-zero on any failure, prints the fix per
  failure, never prints a secret value; `--json` and `--scan <dir>`. `lib.sh`
  gains `CONTROLLER_INIT_READONLY=1` (no directory is created) and the exported
  `CONTROLLER_{HOME,LOGS_DIR,RUNS_DIR}_CONFIGURED` spellings (before symlinks are
  resolved). Test `tests/test-ctl-doctor.sh`, 44 hand mutants.
- `sonnet-continuation-preamble.md` and `backlog-burn-generic.md`: the two
  reusable prompt blocks that only existed in the program directory, sanitised
  (no absolute paths, addresses, pinned image tag).
- `chain-run.sh`: ONE generic chain runner replacing the 38 per-package
  `chain-*.sh` wrappers of the unversioned program directory. Arguments:
  worktree, project subdir, log prefix, lanes; `--head <sha>` pins the commit
  (refuses with `HEAD moved: ...` or `tree dirty` in the marker before any lane),
  `remote:<lane>[:--base=<sha>]` lanes go through `remote-gate.sh`
  (`--remote-host`, or the only allowed alias), `--stop-on-fail` stops on a
  non-zero lane exit; otherwise a failed lane never stops the chain and the
  chain never reads a verdict. Logs `<prefix>-<lane>.log` and
  `<prefix>-remote-<lane>.log`, marker `<prefix>.chain` (`CHAIN-DONE` or the
  reason, written atomically, removed at start). It exports no image tag and no
  profiler socket. New `tests/test-chain-run.sh` (stub launchers; asserts lane
  order, log names, marker content, pin and dirty refusals, remote forms,
  environment) and twenty hand mutants; README section with the migration
  recipe and two worked examples.
- `remote-gate.sh`: the controller's remote gate wrapper, imported from the
  unversioned program directory and parametrised. Host, SSH transport, identity
  check and guard come from the host table (`CONTROLLER_REMOTE_HOSTS_FILE`,
  default `CONTROLLER_HOSTS_FILE`) instead of a private env script; the
  allow-list of gate hosts is the required `CONTROLLER_REMOTE_GATE_HOSTS`; the
  throwaway worktree lives under `CONTROLLER_HOME`, not in the repository;
  `--base <ref>` is a wrapper option forwarded to `remote-gate.py`; the lane
  weight is rounded up (a measured 800 MiB peak with 15 percent headroom is 920,
  not 919). New `tests/test-remote-gate.sh` (fake `remote-gate.py`, ssh and
  identity stubs; no network) and eleven hand mutants. Sample
  `remote-gate-weights.tsv.example`; settings documented in
  `docs/CONFIGURATION.md`.
- `LONG-TOOL` / `HUNG-TOOL` (CTL-18): `job-status.sh` separates a heavy tool that
  is still working from one that stopped. `HUNG-TOOL` requires the ABSENCE of
  progress evidence, and the evidence set is the IN-FLIGHT TOOL CALL's own
  process subtree — never the wrapper's whole tree, which also holds the agent
  (a model loop) and the sidecar (its `/proc` scans and `git` calls), both of
  which grow every tick and once made a blocked tool read as working forever.
  Progress is a strictly positive delta in CPU ticks or IO bytes over the SAME
  processes (`pid` plus the kernel's own start ticks); a decrease, a changed set,
  a tool call's own START and an unreadable `/proc` are baselines, never
  evidence, and an unknown fact stays `null` (the row prints
  `progress=- progress-why=<reason>`). The row also prints the tool's own command
  (`cmd=`) and the exact child pids to steer (`steer=`), because the only process
  the earlier row could name was the wrapper — the one process that must not be
  killed. `pi-live.py` publishes `progress_reason`, `progress_baseline_epoch`
  (measured-but-never-moved, which is what licenses the stronger word) and
  `progress_tree_nodes`/`progress_tree_truncated` for the walk's documented cap
  (`PI_LIVE_TREE_NODE_LIMIT`, default 512).
- `DIED` (CTL-19): `job-check.sh` reports a run whose `.done` is missing from the
  run name's own owner record (`<run>.lock`: pid, start epoch, kernel start
  ticks, boot id) instead of assuming `RUNNING`. A live owner stays `RUNNING (no
  .done)`, a gone owner (or a recycled pid, or one recorded under a previous
  boot) is `DIED (wrapper pid <pid> gone, no .done)` and a red flag, and a name
  nobody ever owned keeps the prototype line plus `owner record: none`.
- One live wrapper per run name (CTL-14): `lib.sh` `controller_run_claim` takes an
  exclusive `flock` on `<runs-dir>/<name>.lock` before any name-owned record is
  written, so a second invocation on the same name is refused with exit 2 and the
  live owner's pid. `CONTROLLER_RUN_FORCE=1` never bypasses a live owner; for a
  dead one it retires the whole record set into `retired/<name>/<utc-stamp>/`
  (nothing is deleted) and names the previous owner.
- A settled `stop` whose final message carries TEXT **and** a trailing tool call
  is `SUCCESS` (pinned by a test): the text is the run's final message and the
  call is bookkeeping pi emits in the same message. `TOOL-CALL-NO-TEXT` is
  defined on the ABSENCE of text, so it never applies to that shape.
- Run outcome vocabulary (CTL-13, CTL-17): `pi-impl.sh` now classifies
  `CONTEXT-FULL` (a settled `stopReason=length`: the context window filled; the
  work is intact and the controller starts a FRESH successor from the run's
  forward-oriented state file — the wrapper never continues it) and
  `TOOL-CALL-NO-TEXT` (a settled `stop` whose final message is a tool call with no
  text: the run ended mid-work). Neither is `SUCCESS` and neither is the continued
  `EMPTY-COMPLETION` class; `job-check.sh` names both so a controller cannot miss
  them.
- `.live` token semantics (CTL-15): `latest_total_tokens` is the last NON-ZERO
  measurement (or `null` when none was ever read) and
  `latest_total_tokens_last_report` is the most recent usage report as its own
  fact, so a `0` from a streaming delta or an error turn never masquerades as an
  empty context. `job-status.sh` prints both.
- `since-commit` (CTL-16) names whose commit the age belongs to:
  `since-commit=no-commits-yet` when the run has no commit of its own,
  `since-commit=123s(ahead=2)` when it does, and `since-commit=null` when
  `commits_ahead` cannot be read — an unreadable qualifier never licenses the
  number, and a run started on an existing branch no longer reports the base
  commit's age as its own.
- `codex-impl.sh` claims its run name (the same `lib.sh` helper as `pi-impl.sh`),
  releases it on every exit path, and writes `<run>.done` on every exit path after
  the child launches as `EXIT=<n> OUTCOME=CODE-EXIT AUTORESUME=<k>`. A resume
  removes the previous invocation's marker before its child starts, so a reader
  never reports an older resume's exit while the new one works. Every launch path
  (new, resume, autoresume) closes the ownership descriptor before exec
  (`controller_close_ownership_fds`), so a SIGKILLed wrapper frees the name at
  once even while the agent it started — or a daemon the agent left behind — is
  still running; `CONTROLLER_RUN_FORCE=1` retires the previous records into
  `retired/<name>/<utc>/` and names what it retired. The owner record itself is
  written only AFTER the invocation's own preflight passes, so a REFUSED
  invocation never overwrites the identity of the owner it refused on.

### Fixed
- A refused launch no longer overwrites the previous owner record (CTL-23): both
  wrappers write the owner record only after every refusal that can follow the
  claim (route, continuation count, blocked accounts, and for `pi-impl.sh` the
  credential file and key), and `pi-impl.sh` touches `.wt`, `.route`, `.thread`
  and `.done` only after the same point, so a launch that never started leaves the
  previous run's records byte-identical and a refused first launch leaves no
  evidence that would refuse its retry. `job-check.sh` reads the empty lock a
  refused launch leaves as `NOT-STARTED` (red) instead of `RUNNING` or `DIED`;
  an empty lock that a wrapper still holds stays `RUNNING` (preflighting).
- CTL-23 review follow-up: `job-check.sh` reads a HELD lock that still carries a
  dead previous owner's record (a `DIED` name being resumed, before its own
  record) as `RUNNING (preflighting, previous owner gone)` instead of `DIED`;
  `CONTROLLER_RUN_FORCE=1` retires the previous records only once the launch is
  real, so a forced launch refused at the route, accounts or credentials moves
  nothing into `retired/`; an accepted pi resume is pinned from the other side
  (lock names the wrapper, `.done` absent while the agent works, `.thread` is the
  session); the `lib.sh` header says the lock records who STARTED the name. Filed
  without fixing: CTL-25 (the lock probe can make a concurrent claim fail) and
  CTL-26 (a vanished member voids the progress reading; churn under an idle
  parent points `steer=` at the parent).
- The scope of the tool's subtree (every descendant of the agent) is documented
  as a known limit that errs toward `LONG-TOOL` (CTL-24, no code).
- The Codex resume and auto-resume exec sites have their own killed-wrapper
  evidence (CTL-22): a SIGKILL check now kills the wrapper at each of the three
  sites (new launch, manual resume, automatic continuation) with the agent and
  the setsid daemon it left alive, asserts the run name is free at once and the
  relaunch is accepted, and one mutant per site deletes the ownership-descriptor
  close from that ONE line — so the routine resume path can no longer lose the
  close unnoticed.
- Progress is a surviving process's delta, not a change of the set (CTL-21):
  `pi-live.py` keeps each member of the in-flight tool's subtree separately and
  counts a SURVIVOR's strictly positive CPU/IO delta (the same pid AND the same
  kernel start ticks in both readings). A process-set change (`make -j` starting
  or reaping a worker, per-test subprocesses) is neither progress nor a reset of
  the quiet clock — its baseline is the first reading of the current tool call —
  so a silently churning tool still reads `HUNG-TOOL` at the threshold while a
  churning tool with a CPU-burning survivor reads `LONG-TOOL`. A recycled pid
  number is a different process and never a survivor.
- An unmeasurable progress epoch is no longer read as measured progress (CTL-20):
  `pi-live.py` publishes `progress_measured` beside `progress_epoch` — true only
  when the current tick read the in-flight tool's own subtree or evidence was
  produced on it, false when the tick could not re-read the subtree (the
  previous epoch is carried forward as a leftover) or when the epoch is older
  than the call (it is then published as `null`, never lifted to the tool's
  start). `job-status.sh` takes that flag as its only licence, so an unmeasured
  epoch prints `progress=- progress-why=unread` and the weaker word: the tool's
  age alone can no longer decide `HUNG-TOOL`, which the lift made it do again
  whenever the run's stream grew before a tool whose subtree could not be read.
- `job-status` liveness and the dead-wrapper/orphan case: `ACTIVE`/`WRAPPER-DEAD`
  is decided from the run name's owner record (`<run>.lock`), the same rule
  `job-check.sh` applies, so a recycled wrapper pid no longer reads `ACTIVE` and
  the row names the RECORDED pid (`recycled` is stated) instead of the stranger
  the snapshot carried. With no record the payload pid is the fallback and the
  row says `owner-record=none`. When the wrapper is dead and the agent it started
  still works, the row says `wrapper-dead-agent-alive` and names the agent
  (`agent=<pid>(<cmd>)`) and what that agent is running (`tool=<pid>`), found
  structurally (cwd = the run's worktree, argv[0] = `pi`/`codex`). The
  `last-event` age of a dead run comes from the run stream's mtime and says so
  (`last-event=42s(stream)`), because the dead sidecar can never be refreshed.
- `job-check` thread recovery: a `DIED` run whose `.thread` was never written now
  has its id READ from the run's own stream (pi's first `session` event, Codex's
  `thread.started`), printed as `thread: <id> (recovered …)`, with the exact
  `resume:` command; `thread: none` when the stream carries no id, and the file
  is never written by this read-only check.
- A final assistant message with `stopReason=stop`, a tool call and no text no
  longer classifies `SUCCESS` (CTL-13), and `stopReason=length` no longer
  classifies `INCOMPLETE` (CTL-17).
- A wrapper killed without writing `.done` no longer reads as a running job
  (CTL-19), and two wrappers can no longer share one run name's records (CTL-14).
- `HUNG-TOOL` is no longer decided on wall-clock alone (CTL-18), and
  `.live`/`job-status` no longer publish a placeholder `0` as the context size or
  an unqualified base-commit age as `since-commit` (CTL-15, CTL-16).

### A pane with no role carrier is MARKED as unconfigured, not presented as a real `main` (CTL-161(c), 2026-23-23)
- The safety half (`7ad17ac41`) named the file a compaction read; it did NOT make the CASE visible.
  `resolve_plan_role()` still answers `("main", "default")` for a pane carrying no
  `CTX_ROLE`/`PI_CTL_NAME`, and the note then states that role as a fact — indistinguishable from a
  real main controller, which this estate has not had since 2026-11-24. Measured: the wrong-file
  note fired on THREE real compactions in one session, every one an unconfigured pane.
- The note now leads with `ROLE NOT CONFIGURED: no role carrier … `main` was ASSUMED` when — and
  only when — the source is `default`. A pane WITH a carrier never carries the mark (the negative
  control), because a mark printed for every session would mean nothing.
- Witness: `tests/test-ctx-hooks.sh` `CTL-161(c)` block, RED first (the mark was absent), with the
  positive control that a `CTX_ROLE='agctl'` pane is NOT marked.
