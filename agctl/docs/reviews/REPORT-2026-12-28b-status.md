# Status report — REVIEW-2026-12-28b-holistic-architecture

Reviewed `main` at `0f6c16ab4`. Evidence below verified against `origin/main` =
`f69c825d0` (2026-12-28 20:55Z). Fixing commits were checked as ancestors of that
head with `git merge-base --is-ancestor <sha> origin/main` unless noted.

## Findings

### BLOCKING

1. **Direct launch publishes ownership before the harness starts** — FIXED.
   - `e96e9a2b2` (claude direct `--ignore-tmux` withholds registration, prints the
     commit command); `72d38147b` (pi direct commits after the extension
     `session_start` ack via the pane process setup); merged `8270efed2`.
   - Witnesses: `scripts/controller/tests/test-ctl-start.sh` §4b(h) (direct
     ignore-tmux: index unchanged, prepared session kept, `registration NOT committed`
     + rerun command); `scripts/controller/tests/test-pi-ctl.sh` BLOCKING 1
     (never-ready child: index + `.session` pointer byte-identical, rc 2; ready
     child: registers + pointer updated after ack).
2. **Pi topic resume can choose and re-register the wrong conversation** — FIXED.
   - `5334a83da` (public verb owns start/resume mode; topic resume resolves through
     the shared `sessions/index.tsv`, harness/account check, explicit-id conflict
     refusal unless `--adopt`, cross-harness refusal with the `--prose-from`
     remedy; private `.session` pointer adopted only for unindexed topics); merged
     `8270efed2`.
   - Witnesses: `test-ctl-start.sh` §7 a–d (resolve returns the index row +
     harness/account; conflict refused, `--adopt` loud; pi dry-run picks
     `vbpub-demo-index` over `vbpub-demo-pointer`; cross-harness refused).

### IMPORTANT

3. **Registration can lose the current source or report success after a failed copy** — FIXED (writer); NOTE caller guard.
   - `8f305dfa2` (merge `0e4ae82c2`): prior STATE/HANDOFF bases from index rows read
     AFTER `flock`; absent vs unreadable distinguished (unreadable ⇒ `ok=False`,
     index untouched); index published only after every required seed landed;
     `expected_prior` / `operation_id` stale-retry guard. Moved to
     `agctl/src/agctl/controller/persistence.py` `register_session` (merge
     `4e2137e5d`); mutants retargeted + four new in M4 `bf7557486`.
   - Witnesses: `scripts/controller/tests/test-ctl-compact.py` barrier at the lock
     (`test_...` around line 3060), failed copy, unreadable seed/index,
     `expected_prior` stale/fresh; `agctl/tests/test_persistence.py` (100 % cov).
   - NOTE: `register_session(..., expected_prior=...)` is implemented and tested,
     but the launch path calls `ctl-start.py commit` with `--operation-id` only
     (the row comparison remains the retry guard per DESIGN-GUIDE); no launcher
     passes `--expected-prior` yet. Residual caller-side wiring gap, not a writer
     defect.
4. **Readiness, registration, seed delivery different meanings across launchers** — FIXED.
   - `232f1d8bb` (ordered receipts `process-started` → `session-ready`
     generation-bound → `registration-committed` → `seed-pasted-unsent` /
     `seed-not-pasted`; ONE order readiness→commit→paste; empty-composer probe;
     current-pane waiter receipt file atomic); witnesses `c32222c80`, docs
     `dc1356843`; merged `03e3e8d34`.
   - Witnesses: `test-pi-ctl-wait.sh`, `test-claude-window.sh` case 13,
     `test-pi-ctl.sh` direct receipts.
5. **Claude startup orientation depends on hook wiring enabled only for compaction** — FIXED.
   - `7814d0fb4` (SessionStart honors `CTL_REGISTER_DEFERRED=1`; claude-od
     settings template wires `startup|resume|compact`); `28633af78` (claude-window
     exports `CTL_REGISTER_DEFERRED=1` for managed launches); merged `0e4ae82c2`.
   - HEAD check: `.claude/settings.local.json:90-93` and
     `mdt-cockpit/customization/claude-od.d/settings.json` both carry matcher
     `startup|resume|compact`.
6. **Pi can compact without shared publication; announce success after ineffective reset** — FIXED.
   - `d76f4f8c2` (merge `0e4ae82c2`): `ctl compact --no-resume --operation-id`
     writes `compact-prepared/<sid>.json`; `core.mjs` consumes only a prepared
     receipt (session bind, operation id, handover block);
     `PI_CTL_EMERGENCY_COMPACT=1` explicit emergency outcome; confirmation = measured
     post-reset fill `< compactAt` else `[Compaction INEFFECTIVE]`; ONE threshold
     derivation `PI_CTL_COMPACT_AT` else `context.controller.force_tokens`.
7. **Mutation inventory does not cover new start helper and waiter; extend ownership check for agctl/src/agctl** — FIXED.
   - DONE: `8a888f9b8` (40 mutants + witnesses + test seams for topic-contract
     production files); `8ff2f71ef` (18 more mutation rows); M4 `d3d9ee2ea`
     retargeted 4 moved persistence anchors + 4 new mutants. `ctl-start.py` and
     `pi-ctl-wait.sh` rows exist in `scripts/controller/tests/mutate-sources.py`
     (lines 3201–3208, 3345–3359, 3474–3481).
   - Step 7G `bf95fb899` (merge `15c01b286`): `test-suite-coverage.sh` auto-scope
     filter now includes changed `agctl/src/agctl/**/*.py` production files and
     honours documented exclusions; `test-config-centralized.sh` walks
     `agctl/src/agctl/**/*.py` (`agctl_production_files()`, 147 production files,
     81 documented exclusions) with 4 RED-first agctl cases; `mutate-sources.py`
     gained `_agctl_tree`/`_mutate_agctl_file`/`agctl_env_mutant` and 6 agctl rows
     (`templates.py`, `compaction.py` ×1, `context_policy.py` ×2, `orientation.py`,
     `controller_config.py`; manifest 775 rows), the 51 unowned agctl modules listed
     per-file in `mutation-ownership-exclusions.txt` (agctl pytest 100 % coverage);
     `test-mutations.sh` wires the 6 mutants to their witnesses; `test-mutation-runner.sh`
     fixtures copy `agctl/src` (fixes the RED `FAIL: auto scope staging failed`,
     CTL-242) and add agctl guard witnesses (owned/excluded/unowned). Docs
     CONFIGURATION.md + CHANGES.md. Verified on merged tree: test-mutation-runner
     PASS, test-config-centralized PASS, test-suite-coverage PASS (scoped auto and
     unscoped), mutate-sources all rc 0 (775 rows), doctrine manifest rc 0.

### MINOR

8. **A forwarded selector can reverse the public verb; help examples flag order** — FIXED.
   - `5334a83da` (`ctl start` refuses `--resume/--resume=*`; `ctl resume` refuses
     `--fresh/--new`; help uses `ctl -H <harness> <verb>`). Witness:
     `test-ctl.sh` lines 97–109 + opencode refusal names `ctl -H pi`.

## Migration rows (0–7)

- **0. Stabilize start and resume** — DONE. Merges `8270efed2` (Step 0 part 1),
  `0e4ae82c2` (part 2), `03e3e8d34` (part 1b), `8a888f9b8` (mutants), `8ff2f71ef`
  (follow-ups).
- **1. Authoritative config reader in shadow** — DONE (shadow). Merge `505865ee4`
  (`70467d49e`): `agctl/src/agctl/controller.defaults.toml`,
  `controller-key-map.toml`, `agctl/src/agctl/controller_config.py`,
  `agctl config show|import-preview|projection`, `ctl config` snapshot leg.
- **2. Deploy ownership + first placement handle** — DONE in repo; LIVE ROLLOUT
  IN PROGRESS under operator GO ("do step 1-6, proceed with everything", 2026-12-29).
  - Handle/lifecycle: `417f7d83d` (`agctl.controller.lifecycle`, `handles`,
    `agctl.harnesses.pi`, `agctl handle` CLI); docs `d9dad64fd`.
  - Deploy ownership: `0e1607bbb` (CTL-158: PEP 440 dev installer,
    `[project.auto_install]`, ctl-doctor agctl wheel/deploy checks).
  - **First release `agctl-v0.1.0` (2026-12-29 11:58Z): N3 items 4–5 DONE; live re-measured 2026-12-29 12:16Z.**
    `cmru release agctl --set-version 0.1.0` rc=0: tag `agctl-v0.1.0` (annotated `da0ecbc3b` → commit `ef02bb437`),
    GitHub release assets `agctl-0.1.0-py3-none-any.whl` + `.sha256`; the release gate ran `run-gate tests`
    (agctl pytest 100% line+branch) inside cmru before tagging. `after_release` `[project.auto_install]`
    installed it into `/opt/mdt/venv` (`installed and verified`) and the declared remote fanout
    (`dc-rollout:/home/vscode/controller/bin/hook-install-artifact.sh`) reported **v1001=ok:released
    r1002=ok:released**, both installed `0.1.0`; evidence `agctl/evidence/cmru-rollout/agctl-v0.1.0.json`.
    `wheelslist-agctl-20261229` (`718681fc5`) merged as `3ff7b06d5`: `agctl` is now in
    `mdt-cockpit/pip/wheels.list`, the Dockerfile manifests it, `cmru.orchestration.toml` depends on it,
    `local-dev-artifacts.toml.example` lists it; 242 mdt-cockpit tests passed before merge.
    Live state at `3ff7b06d5` (12:16Z): `/opt/mdt/venv` agctl **0.1.0** (`OK agctl` in doctor);
    `/opt/mdt/controller/current` still the earlier deploy tree `0.1.dev20021+g5ec86388c`
    (doctor `WARN agctl-deploy` — the tree predates the release and was built with a git-describe
    version; rebuild with `build-deploy-tree.sh <dir> 0.1.0` after the next code merge, keeping the
    older trees `20000/20003/20009/20013/20018/20021` as rollback).
    Suite lane evidence: lane 9 `rgw-20261229T094213-p1871733-suite-v1001` on `949abf24a` PASS
    (763/763, 09:42Z); lane 10 `rgw-20261229T111147-p2091593-suite-v1001` on `b066e6943` launched 11:11Z.
    STILL OPEN (N3 items 6–8): `cmru release cmru` (preconditions PASS after `tester-unified:local` was
    rebuilt on published run-gate 25.10.1; plan cmru-v8.3.0; `cli-extended` unchanged) and the
    `mdt-cockpit` container rebuild (`cmru release mdt-cockpit` — NOT run: `project.version.strategy = "none"`,
    no local `mdt-cockpit-v*` tag history, push requires `GITHUB_PUSH_PAT` outside the caller env, and its
    `image-runtime-built` lane previously FAILed 12 runtime-contract checks; so `rollout-cockpit-tools.sh`
    is not yet PATH-baked in an image and the `agctl` wheel is not yet in a built image).
- **3. Convert consumers and flip host source** — DONE 2026-12-29 under operator GO
  ("do step 1-6, proceed with everything", 2026-12-29): host `~/.config/agctl/controller.toml`
  written (`schema_version = 1`; gate slots 3 + gate.remote slots 8/budget/python)
  and external keys moved to the caller-env home `~/.config/mdt-cockpit/shell.env`
  (sourced by the cockpit profile; legacy `~/controller/.env.controller.local`
  moved aside 2026-12-29 to `~/controller/.env.controller.local.bak-20261229T0301Z`,
  kept as rollback) — legacy-vs-TOML effective config identical except two
  equivalent representations; Node leg shows the host layer. The default flip
  (`lib.sh` `controller_config_source()` → `toml`) LANDED as Step 6
  (`25fb021dc` + fixes `6e78b0358`, `df6337533`, merge `9308293e3`), live-proven:
  after the legacy file moved aside `ctl-doctor.sh` has no SHADOWS WARN (only the same
  two FAILs as before: `hosts:main` host-sat-hosts.json missing, `tester-unified:local`
  image missing) and `source scripts/controller/lib.sh; controller_config_source` prints
  `toml` with the caller env sourced.
  - Merges `527488c22` (estate/ctl-compact/ctl-resume-prose/ctx-hooks read typed
    snapshot), `197a595f5` (policy helpers, ctl-decisions cap, ctl-doctor, pi
    wrapper), `21a9cb7d8` (Node readers on typed JSON projection +
    build-deploy-tree `bin/controller-config.json`), `a98332849` (differential
    Node/Python projection tests + docs).
  - Divergence RESOLVED by `612037945` (merge of `a410f9f59`, 2026-12-29): BOTH
    `routes.defaults.toml` and `.env.controller` now state the operator-ruled
    `review-sol` pair `gpt-6.2-sol`/`medium` (`CODEX_MODEL_SOL`/`CODEX_REVIEW_MODEL`
    = `gpt-6.2-sol`, `CODEX_REVIEW_EFFORT=medium`); `h-codex-job.sh`'s sol route
    reads its effort from config (`${CODEX_REVIEW_EFFORT:?}`), the picker
    divergence line prints only when the picked pair differs from the configured
    default, and the "deliberately does not scale with higher effort" claim was
    rewritten to the cost/complexity policy (OpenAI models scale with effort,
    cost rises; medium baseline; `xhigh` per-launch special-case override).
- **4. Move session ownership and recovery behind shared APIs** — DONE.
  - `4e2137e5d` (persistence.py, ctl-compact/handoff/session delegate),
    `bf7557486` (tail: binding.json at commit, ctl-session normalise),
    `3f6ebd15b` (transcripts.py resolver + ctl-resume-prose delegate),
    `1140dd60d` (read side slices 3–5: state_base, ctl-read-geometry helper,
    sessions --accounts). R3 REMAINING: none (AGC-87 ordinary-topic `main`
    semantics is separate by design).
  - Residual noted by M4: `CTX_MAIN_CONTROLLER` still read by `ctx-hooks.py:2005`
    and `resume-read.sh:1062`; `binding.json` is written and read by
    `persistence.resolve_session` (`read_binding`), not yet by `resume-read.sh`.
- **5. Move prompts and compaction execution** — DONE (7E fixed the 7B regression).
  - `7919375bc` (packaged prompt blocks + `controller.templates`), `c28b0282b`
    (compaction execution module + adapter compact operations; `4ff65ea4b`),
    `9361e7c59` (docs P3), Step 7A `a7ba43d2e` (wrappers compose via
    `ctl-templates.py`), Step 7B `df3df63f7` (`ctl compact` executes through
    `agctl.controller.compaction` with detached launch seam).
  - **7E `d89ce96c5` + `7a1ccab55` (merge `7ffe1ef31`)**: the Step 7B default
    operation id was per-session (`random-hex-<session>`), so a second
    `ctl compact --self` in one session replayed and wrote nothing. Now
    `random-hex-<session>-<sha256(canonical payload)[:12]>`, derived after the
    payload read by both executors (`_canonical_payload_text` /
    `_canonical_payload_from_text`); same payload still replays, a changed
    payload gets a fresh id; replay reports `replayed: true` and the original
    receipt's clock. Witnesses in `test-ctl-compact.py` (131 passed, both
    executors); mutant anchor updated.
- **6. Unify context events, notes and pressure backstop** — DONE (optional follow-ups listed in Q yield only).
  - `578213640` (shared context policy + dual-adapter engine), `9760abbd0`
    (orientation one builder), `64cfbcbe7` (ctx-hooks growth marker + policy
    decision wired, guarded legacy fallback), `5fdc62f84` (Node mirror
    `scripts/controller/context-policy.mjs`, pi adapters wired, parity replay
    tests, DESIGN §11a/§12).
- **7. Retire shims and legacy sources by consumer cohort** — IN PROGRESS
  (7A/7B/7C/7D/7E/7F/7G merged; remaining legacy surface named below).
  - 7A `a7ba43d2e` templates wiring; 7B `df3df63f7` compaction wiring; 7C
    `19141fd99` — `context-policy.json` retired/deleted, config checks replaced by
    schema / live-consumer / mutation-ownership (`test-config-centralized.sh`,
    `scripts/controller/tests/mutation-ownership-exclusions.txt`); 7D `3cb29f5fb`
    docs retire wording, DESIGN §15 7B executor notes, CHANGES; 7E `7ffe1ef31`
    per-boundary operation id; 7F `f69c825d0` — `ctl state rotate` strips every
    previous rotate/compact pointer line from the preamble (`PREAMBLE_POINTER_RE`,
    anchored single-line `re.MULTILINE`, looped `subn`), so a STATE damaged by the
    stacking bug (56 pointers / 10,056 B on this session) recovers to one pointer
    in one fold; witness + mutant `ctl-state-rotate-pointer-stack`. 7G `15c01b286`
    — mutation-ownership guard extended to `agctl/src/agctl/**` (finding 7 above)
    and red `test-mutation-runner.sh` fixtures fixed (CTL-242).
  - Still present at HEAD: `scripts/controller/.env.controller` (552 l; legacy
    loader default + derivation keys in TOML mode), `scripts/controller/context-policy.mjs`
    (Node mirror by design), `route-resolve.sh` and `account-home.py` still
    referenced by `h-pi-controller.sh`, `pi-ctl-launch.sh`, `codex-*.sh` etc. —
    residual legacy lookups the row names; host config flip DONE 2026-12-29 (legacy
    `~/controller/.env.controller.local` moved aside to `.bak-20261229T0301Z`; canary
    toml default live since Step 6 merge `9308293e3`).

## Cross-cutting

- SSoT recommendation "one evaluator with named schemas": shadow evaluator exists
  (`agctl config show`, `ctl config` reports the snapshot alongside shell layers);
  the host flip is DONE 2026-12-29 (toml default live; legacy file `.bak-20261229T0301Z`).
- Verification state of THIS report: read-only checks at `origin/main f69c825d0`;
  no full gate/mutation run performed at HEAD by the controller; each fixing
  commit's own lane evidence is in its merge commit. Merged-tree checks at
  `f69c825d0`: `test-ctl-compact.py` + `test-ctl-state-rotate.py` 146 passed,
  agctl 1520 passed 100.00 %, config-centralized PASS, suite-coverage PASS,
  doctrine rc 0, `mutate-sources.py` staging rc 0. Merged-tree checks at Step 7G
  `15c01b286` (2026-12-28 22:12Z): test-mutation-runner PASS,
  test-config-centralized PASS (147 production files, 81 exclusions),
  test-suite-coverage PASS (scoped auto and unscoped), mutate-sources all rc 0
  (775 rows), doctrine manifest rc 0. Sol-alignment worktree checks at `a410f9f59`
  (2026-12-29 02:08Z, before merge `612037945`): test-ctl-pick-jobs PASS,
  test-wrappers PASS, test-ctl-limits PASS, test-job-check PASS,
  test-codex-parity PASS, test-controller-config PASS, test-config-centralized
  PASS, test-suite-coverage PASS (unscoped + auto scope), mutate-sources all rc 0,
  agctl pytest test_routes/test_provider_route_cli/test_controller_config 157
  passed, doctrine manifest rc 0. Step 6 worktree checks at `df6337533` (2026-12-29 02:56Z):
  test-resume-read, test-wrappers, test-claude-window, test-codex-window, test-pi-ctl,
  test-ctl-start, test-build-deploy-tree, test-pi-rpc PASS; test-controller-config default
  and LEGACY=1 PASS; test-config-centralized, test-suite-coverage (unscoped + auto),
  doctrine, mutate-sources all rc 0 (777 rows). Merged-tree checks at `9308293e3` (after
  CTL-243 `598a906e8` + Step 6): test-ctl-compact/test-ctl-state-rotate/test-ctl-decisions
  181 passed, test-compact-resume, test-controller-config (default + LEGACY=1),
  test-config-centralized, test-suite-coverage, test-wrappers, test-ctl-pick-jobs, doctrine
  PASS, mutate-sources all rc 0 (780 rows). CTL-243 worktree checks at `598a906e8`:
  pytest 181 passed, test-compact-resume, test-config-centralized, test-suite-coverage
  PASS, doctrine rc 0, mutate-sources all rc 0 (777 rows), 3 mutants killed. CTL-241
  worktree checks at `236a1b66f`: test-ctl-decisions 41 passed, test-ctl-compact +
  test-ctl-state-rotate 181 passed, test-compact-resume, test-config-centralized,
  test-suite-coverage, doctrine PASS, mutate-sources all rc 0 (777 rows), 2 mutants
  killed. Merged-tree checks at `ea36f481d` (CTL-241 merged): pytest 191 passed,
  test-compact-resume, test-config-centralized, test-suite-coverage, doctrine PASS,
  mutate-sources all rc 0 (782 rows). CTL-244 FIXED `ebf622724` (here-strings replace the four
  `printf | grep -q` list checks in test-suite-coverage.sh; structural witness in
  test-mutation-runner.sh; pipe form measured 10/100 false negatives vs 0/100 here-string;
  test-mutation-runner PASS). Step-6 wording follow-up `80ae2b77c` (controller_config snapshot
  header / agctl config CLI help / README / module docstring now say the typed snapshot is live
  since 2026-12-29, not "shadow mode"; agctl pytest 1520 passed; test_controller_config.py:589
  asserts the new header). STATE.md rotated 2026-12-29 04:00Z: 17,402 → 7,215 B (5 kept
  sections; 3 moved to STATE-archive.md, backup STATE-backup-2026-12-29T0359Z-before-rotate.md);
  plan.yaml collapsed to 1,361 B (within the 1,438 B effective cap; closed-item detail lives in
  plan-archive.yaml / STATE-archive.md).
  Final-main live check at `3ff7b06d5` (2026-12-29 12:16Z re-measure): `/opt/mdt/venv`
  holds released `agctl 0.1.0` (`agctl-v0.1.0`, commit `ef02bb437`; rollout evidence
  `agctl/evidence/cmru-rollout/agctl-v0.1.0.json`, v1001/r1002 `ok:released`);
  `agctl` is in `mdt-cockpit/pip/wheels.list`; deploy tree still
  `/opt/mdt/controller/0.1.dev20021+g5ec86388c` (`current` -> it) so `ctl-doctor.sh`
  reports `OK agctl` and `WARN agctl-deploy` (tree VERSION predates the release;
  rebuild `build-deploy-tree.sh /opt/mdt/controller/0.1.0 0.1.0` after the next code
  merge, older trees kept as rollback). `cmru release cmru` (cmru-v8.3.0) and the
  `mdt-cockpit` image rebuild remain open in row 2.
