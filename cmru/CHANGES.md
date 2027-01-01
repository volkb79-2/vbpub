# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

<!-- KI-30 originally refused a tagged release while this body was non-empty. KI-78 now
     folds pending notes into the version section in the disposable release candidate.
     KI-23 still refuses a hand-authored `## [6.0.0] - UNRELEASED` heading, so this file
     carries no 6.0.0 draft. The operator upgrade guide is `docs/UPGRADING-6.0.md`; the
     pre-6.0 hand-written text is recoverable at `68a03b4fe^:cmru/CHANGES.md`.

     6.0.0 release notes (LANDPREP, 2026-10-06): `cmru release` generates the `## [6.0.0]`
     section below from the commit subjects since `cmru-v5.5.0`; a hand-written 6.0.0 section
     cannot coexist with it (the generator refuses to overwrite one). The pre-wave hand-written
     [Unreleased] bullets (versions/age-window, OCI rolling tags, secret-overlay and mutation
     hardening) describe work already shipped in 5.5.0 or covered by those commit subjects, so
     nothing from them is lost by leaving this body empty. The breaking changes (command
     grammar, exit codes, retired cmru-agent/cmru-controller, cli-extended as a wheel
     dependency) are in `docs/UPGRADING-6.0.md`.

     PROVISIONAL RELEASE: the R2 mutation campaign for 6.0.0 was postponed by operator
     decision 2026-10-06 and is tracked as KI-62 (`KNOWN_ISSUES_TODO_BACKLOG.md`); the
     release ran `gate-provisional`, whose evidence carries `.assay/mutation-postponed-cmru.json`.
     The release-notes commit subject (`docs(cmru): 6.0.0 release notes ...`) states this in the
     generated Documentation list. TODO(cmru-6.0 post-release): once KI-62 is closed, append a
     one-line pointer to the 6.0.x notes.

     HOTFIX (KI-63, 2026-10-06): the release-gate secret-overlay inventory no longer aborts on
     a directory owned by another uid that it cannot list (e.g. the live Mattermost postgres
     volume); it skips it with a stderr WARN. The release-notes generator picks this up from
     the `fix(cmru): ...` commit subject. -->

<!-- cmru: pending release notes begin -->
- KI-165 (`cmru handler bundle-build`): a variant rebuild now removes stale archives of that same variant family in `dist_dir` for other versions while preserving sibling variants, non-regular entries, and unrelated files (the template is parsed, literal parts and the variant name are escaped, and `{version}` is a wildcard; sibling-variant survival is guaranteed only when rendered archive names are unambiguous: no sibling variant name is a prefix or suffix of another variant name in the same field position, and no version contains the literal separators or parts of a sibling variant name); `SOURCE_DATE_EPOCH` is validated in preflight before any staging-tree or `dist_dir` removal when the build reads it (`xztar` or a configured manifest), so a missing or non-integer value refuses without destroying the previous output; one-per-variant `[exec].prefix`, the fixed `[vendor]` pip argv with no extra-pip-flags hook (with `[wheel].find_links` as the only `bundle.toml` wheelhouse/`--no-index` control), and the fixed `<bundle_dir>/` archive layout with normalized metadata limited to `xztar` are recorded as documented contracts in SPEC S9.4a/S9.4 and DESIGN-GUIDE.
- KI-208 (`cmru handler bundle-build`): the written bundle manifest now carries the Seam-3 per-distribution entries `manifest[<distribution>] = {sha256, wheel, size}` for every declared `[[project.installer.wheels]]`, matching each declared glob against the final staged bundle exactly as the hardened installer does and refusing zero or multiple matches. Projects without `installer.wheels` keep byte-identical manifests; the generic `bundle-manifest` handler still writes only the base fields (`schema_version`, `project`, `tag`, `created`) plus `files`, with no per-distribution or `vendored` entries (S6.16, S9.5).
- KI-248 remote-rollout declaration for `cmru`: `cmru/cmru.toml` now declares `[project.remote_rollout]` with `after_release = ["dc-rollout:/home/vscode/controller/bin/hook-install-artifact.sh"]` (`after_build = []` for both tables; untagged builds are not auto-deployed and stay on the explicit per-host internal path, KI-242), completing KI-248 step 2 alongside the 2026-12-31 first verified `after_release` into `/opt/mdt/venv`. The declaration only enables remote rollout; the first remote rollout is not yet exercised (`remote: null` in the 8.4.0 evidence; the next cmru release will fan out).
<!-- cmru: pending release notes end -->

<!-- cmru: release history -->

## [8.4.0] - 2026-12-31
<!-- cmru: generated -->
<!-- cmru: source-end=e3a6566798c43ca594748aa5715529faa49cd534 -->

### Added
- feat(cmru): `label` is optional on a github-release source, so the drift SKIPPED branch is live (KI-256, KI-250) (949e42978)
- feat(cmru): `cmru versions drift` compares an image label with the committed pin (KI-250) (25a6ef0d2)
- feat(cmru): resolve a GitHub Release wheel as a real source kind (KI-250) (3dd4df2a0)

### Fixed
- fix(cmru): watchdog sees real nested lane progress, not console silence (KI-253) (3acd58da3)
- fix(cmru): r2 shards name their own evidence and progress paths (KI-257) (91b0f66fa)
- fix(cmru): release --dry-run no longer takes the exclusive release lock (KI-254) (f8e134cd7)
- fix(cmru): versions drift --target narrows the comparison to the requested ids (KI-255) (28c0655fa)
- fix(cmru): the full-tests lane reports every red, and the skill stops claiming --json (KI-250) (a32fd8361)

### Documentation
- docs(cmru): record KI-253 structural fix at 3acd58da3 with its witnesses (d9e53f87a)
- docs(cmru): record KI-257 fixed at 91b0f66fa with its witnesses (d1d1afb64)
- docs(cmru): record KI-254 fixed at f8e134cd7 with its witnesses (00035de8d)
- docs(cmru): record KI-255 fixed at 28c0655fa with its witnesses (3f51014c2)
- docs(cmru): KI-255 -- `versions drift --target` is validated, not applied, and the docs say so (KI-250) (8fe565bde)
- docs(cmru): the wheel-pin example is ONE loadable document, and the block inventory says so (KI-250) (7ba3ed023)
- docs(cmru): register `versions drift` in the CLI surface, the review catalog and the semantics table (KI-250) (6408f19a9)
- docs(cmru,tester-unified): the wheel pin is resolved, recorded and checked (KI-250) (d4f6eb5f3)

### Testing
- test(cmru): witness KI-259 R1 coverage gaps in github-release/drift code (e3a656679)
- test(cmru): cover the r2 prelude's whole-campaign path too (self-review) (2416eeba7)
- test(cmru): boundary witnesses for the 22 KI-250 R2 survivors (40bea3af2)
- test(cmru): the three reds the full suite found behind `-x` (KI-250) (d2536880d)
- test(cmru): the shared wheel-source fixture names the label the schema requires (KI-250) (a44a2166b)
- test(cmru): wire the mismatched-sidecar case, and drop the fixture that cannot load (KI-250) (6a0a203e2)
- test(cmru): the second stale sentence of the internal=true refusal (KI-250) (cee9ed5c6)
- test(cmru): the internal=true refusal now NAMES the declaring table (KI-250) (453e114a0)
- test(cmru,tester-unified): witnesses for the wheel source, the record-driven pin and drift (KI-250) (65e4ed48c)


## [8.3.0] - 2026-12-29
<!-- cmru: generated -->
<!-- cmru: source-end=d47d9b0ff8848914da4cf0a107f6197ffd2cee2d -->

### Added
- feat(cmru): DEC-022 --root install root and movable get.py instance (28f81db58)
- feat(cmru): make [github] and [targets] optional for resolve-only configs (E2') (2f61ca362)
- feat(tls-edge): nginx-mariadb consumer stack (nested CIU root) with cmru-resolved pins (8e0edc89c)

### Fixed
- fix(cmru): tool-deps refuses a resolve-only config naming [github] instead of crashing on github_config.owner (c29b56616)
- fix(cmru): address DEC-022 review2 findings (moved-root repair, adapter apply, systemd quoting) (9000df1d7)
- fix(nginx-mariadb): target the instance root in the auto-update timer (23233a226)
- fix(cmru): check [cleanup] at the loader's end so earlier orchestrator errors keep their order (E2′) (75fc459ce)
- fix(controller): the staleness notes NAME the handover they read -- a CTX_ROLE-less pane was quoting main's frozen file (CTL-161) (96ced19ee)

### Documentation
- docs(controller,cmru,mdt-cockpit): record what the CTL-158 deploy half landed and what remains (docs + backlog) (ab30d6615)
- docs(cmru): file KI-257 -- an r2 shard cannot name its own evidence path (a1e2d0eb6)
- docs(cmru): KI-253 half FIXED -- the config half carried 8.2.2 to 5/5 PASS (e647697f2)
- docs(cmru): file KI-254 -- a read-only dry-run takes the EXCLUSIVE release lock (6f7e532e2)

### Testing
- test(cmru): internal dev-version install reaches installer with PEP 440 local tag (30d9d18e8)
- test(cmru): encode rollback witness adapter fixture bytes (960a54ab9)
- test(cmru): expect newline-terminated adapter scope witness lines (5d657cc6d)
- test(cmru): newline-terminate adapter scope witness log lines (6eec4b804)
- test(cmru): keep the get.py render fixture's github field; fix refresh-hint docstring (E2′) (e67f24ac4)
- test(cmru): pin the E2′ both-or-neither refusal for one-table project configs (cdb0d75b0)

<!-- cmru: pending release notes begin -->
### Added
- KI-249 (MERGED 2026-12-31, merge `75e40c61c`; follow-up nits landed 2026-12-31): projects can declare `[[project.vendored]]` (provider project + wheel distribution) for an unpinned first-party provider vendored at build time; `bundle-build` records the actually staged provider versions in the bundle manifest's optional top-level `vendored` map; the release plan's `detect_changed_projects` probes the provider's newest release when a project's own paths are unchanged and INCLUDEs the project with `[INFO] Vendored provider moved: <project> (vendored <provider> <old> -> <new> since <last-tag>)`; matching or newer recorded versions stay silent and every probe failure is advisory. The probe resolves the provider prefix from full-estate orchestration facts retained on the consumer config, including the release-gate snapshot config and a fallback when an explicit scoped entry lacks a usable prefix, so a targeted `cmru release <consumer>` child that loads only the selected project still sees a provider outside that scope. Prerequisites (`[github]`, `[project.installer]` `asset_suffix`/`manifest_name`, bundle `[manifest].name`) and the advisory preview latency (up to three sequential GitHub requests per provider plus one request per additional 100 releases listed, at 10 s each) are documented in SPEC/CONSUMERS. Witnesses in `tests/test_ki249_vendored_signal.py`.
- Resolve-only configs (E2′): `[github]` and `[targets]` are optional together in `cmru.toml` and `cmru.orchestration.toml`; `cmru versions preview|resolve|adopt` work without them, and verbs that need forge or registry facts fail closed naming the missing table.
- fix(cmru): `tool-deps` now refuses a resolve-only config (`[github]` omitted) unconditionally, naming the missing table; it previously crashed with `AttributeError` on `github_config.owner` when no selected project declared a tool dependency and no `--refresh` was given. Witnesses cover the orchestration root both-or-neither and schema_version gates and the `apply_release_env(None, …)` resolve-only path.
- `get.py` install root is no longer baked (DEC-022): `--root PATH` selects any absolute normalised root on `install|update|status|rollback` (with `--root` and no `--scope`, the scope derives from the effective uid: system for root, user otherwise; without `--root`, `--scope` defaults to `system`), `install_dir_system` stays the default of `--scope system`, the adapter receives the resolved scope as `CMRU_INSTALLER_SCOPE`, `stable_dir` stub launchers are self-locating (relative, symlink-invocation safe), a stub whose content no longer matches the rendered stub is rewritten by update, and a moved install root is repaired in place by the next install/update/rollback (venv script paths rewritten before the adapter runs, adapter `apply` run unconditionally on the same-tag path — idempotent by contract — so a retry after a failed apply completes, and rollback repairs the venvs before invoking adapter `rollback`).
- CMRU-7: `cmru build` gives the isolated snapshot branch the source branch's configured upstream ref (what `@{upstream}` resolves to in the ordinary checkout, e.g. `origin/main` while local `main` is ahead of it) before project steps run, so a `run-gate` lane that derives its comparison base from `@{upstream}` reproduces the ordinary checkout's fork point and does not stop at `NOT_RUN / no-base` or `NO_MEASUREMENT / BASE_IS_HEAD`. The snapshot never tracks the source branch itself (its HEAD is that branch's tip). A detached HEAD source, a source branch with no configured upstream, a source branch whose configured upstream ref does not resolve to a commit (for example a pruned remote-tracking ref whose branch config remains), and `--from-origin-main` (whose snapshot is the fetched `origin/main` itself) leave the snapshot without an upstream instead of aborting the build; `cmru build` warns and a lane needing a comparison base then requires an explicit `--base` (as does a source branch that is not ahead of its configured upstream). Witnesses in `tests/test_cmru7_build_upstream.py`.
<!-- cmru: pending release notes end -->

## [8.2.2] - 2026-12-22
<!-- cmru: generated -->
<!-- cmru: source-end=ae320a297d855c444f1bc8649c6997f23e02182c -->

### Fixed
- fix(cmru): no test may leave a signal handler for the next one (KI-251, mutant-proven) (3aaa12e48)
- fix(cmru): the bootstrap pin test asserted a frozen version, so 994acf836 broke it silently (115a2f2fd)
- fix(tester-unified): pin cli-extended 0.8.1 so lanes carry CLI-EXT-51 (994acf836)

### Documentation
- docs(cmru): file KI-253 -- the release watchdog is BELOW the lane runtime it watches (df30d3dc1)
- docs(tester-unified,cmru): the `**/evidence` count, measured as the delta the rule adds (aaa5a16bc)
- docs(cmru): KI-251 and KI-252 are FIXED, with the measured witnesses (583797742)
- docs(cmru): file KI-252 — the tester-unified image ships the checkout's gitignored files (3a74a7558)
- docs(cmru): file KI-250 — tester-* images hand-pin their tools, and cmru resolves OCI tags not wheels (d7ba5c6fb)
- docs(cmru): file KI-249 — a release is skipped when only a vendored dependency moved (3c275abc3)
- docs(cmru): file KI-248 — KI-241/242 are built and every project leaves them off (ef798ebbe)


## [8.2.1] - 2026-12-16
<!-- cmru: generated -->
<!-- cmru: source-end=489272aa3f0953457ecd13d9d91c045abd7d4201 -->

### Fixed
- fix(cmru): pin the last six R2 survivors, each measured to fail under its mutant (359770140)
- fix(cmru): pin :338 and :373; drop unproven :112/:162 pins (eaa74add9)
- fix(cmru): pin four more rollout predicates (shards 2,3,6) (97e596d6b)
- fix(cmru): pin evidence key ordering - R2 shard 7 survived a sort_keys flip (4757911ec)
- fix(cmru): pin the four rollout predicates R2 found surviving (fcfa409e8)
- fix(cmru): the rollout fixture guards skip in a non-checkout, never fail (c75e4bd8b)
- fix(cmru): include rollout hook sources in fixture (f4b2203c2)

### Documentation
- docs(cmru): KI-245 pins are MERGED, not "still to be merged" (1c2ac7e5d)
- docs(backlog): KI-246/KI-247, and KI-245's close condition widened by what attempt 4 measured (c97f91d62)
- docs(backlog): KI-245's final count is 20 survivors, and the close condition covers every site (b837d198f)
- docs(cmru): file KI-245 - four rollout.py acceptance predicates went unpinned through 6857 tests (1caf6eb76)
- docs(cmru): update KI-243 closure evidence (0b0d23ac3)
- docs(cmru): file KI-244 - a fixture-shape defect is invisible to the gate (c87e97e3e)
- docs(cmru): close KI-243 with its measured before/after evidence (06c55cd32)

### Testing
- test(cmru): scan rollout hook fixture roots precisely (2eec8a570)
- test(cmru): retain rollout fixture omission negative control (177361a29)
- test(cmru): prove copied rollout hook uses fixture sources (34dee1b2b)


## [8.2.0] - 2026-12-15
<!-- cmru: generated -->
<!-- cmru: source-end=10534c6ae04eaac6668a441a93db38f82a4ba6d9 -->

### Added
- feat(cmru): run configured rollout from retained artifacts (0819b8c62)

### Fixed
- fix(cmru): include rollout in full-suite contracts (d3b2d2844)
- fix(cmru): preserve retained inventory and resolve rollout installer (a7099d198)

### Changed
- cmru: close KI-233 in the backlog -- already implemented, verified against the tests (55286d738)
- cmru: cover the KI-240 no-room guard, which the release gate found uncovered (953f9bb5c)
- cmru: assert survivor witnesses through archive and output behavior (75b2462dc)
- cmru: bound many-project transaction scope tokens (KI-240) (30ed8b0ee)
- cmru: cover release precondition survivor behavior (712215c65)
- cmru: cover transaction and bundle R2 survivor behavior (5d53b7800)
- cmru: distinguish cli release and abandon survivor behavior (461da8ec0)

### Documentation
- docs(cmru): explain rollout adoption and degraded outcomes (f163511f0)
- docs(cmru): file KI-240 (unscoped release worktree name overflows 255 bytes), KI-241 (opt-in auto-install after build/release), KI-242 (dev builds have no internal channel) (9ece042cc)

### Testing
- test(cmru): register complete pytest lane for broad review (8ac05acdf)
- test(cmru): cover rollout refusal and post-retention dispatch paths (8dd303dbc)

<!-- cmru: pending release notes begin -->
### Added
- Project-local `auto_install` and `remote_rollout` post-transaction destinations with manifest-backed retained-wheel digest evidence, installed-path installer resolution, and a reference cockpit push hook.
<!-- cmru: pending release notes end -->

## [8.1.1] - 2026-12-14
<!-- cmru: generated -->
<!-- cmru: source-end=6a772a8e1d52645c9f4ba4e7e5cf101ee9bddc70 -->

### Fixed
- fix(cmru): refresh project records through the orchestration root (eaa3168ff)
- fix(cmru): name the retained candidate in promotion failures (bd3a2bba6)
- fix(cmru): update release dry-run test stub after KI-201 rename (69d10bf1e)
- fix(cmru): make release handler preconditions use the selected project (1ea48a7b9)
- fix(cmru): make the evidence rollback boundary directly testable (412277871)
- fix(cmru): make survivor reuse validation self-contained (527bc158a)
- fix(cmru): resume clean R2 survivors without replaying them (a8d72a678)
- fix(cmru): derive wheel-publish selector from the distribution and preflight per-project handlers (ec91dffee)
- fix(cmru): refuse the evidence rollback project boundary (bc92892b0)
- fix(cmru): guard release rollback at the project root (a1ecadf06)
- fix(tester-unified): restore argument-first build refusals (17545cf91)
- fix(cmru): preserve abandon operator path for legacy tag checks (4e1185d14)
- fix(cmru): handle clean promotion and degraded evidence retention (134378071)
- fix(cmru): retire unreachable abandon candidates and cover the skill (3bfe17802)
- fix(cmru): close bundle hardening gate gaps (2a5d66331)
- fix(cmru): reject project-owned bundle staging paths (KI-181) (23ee9e3f6)
- fix(cmru): protect bundle secret classes case-insensitively (KI-167) (750fc8f75)
- fix(cmru): fast-forward caller main only when behind (KI-239) (3dc5f5d5c)
- fix(cmru): the KI-238 advisory report must not lie or abort (review round 1) (51b52838c)
- fix(cmru): scope the ahead report's project roots against the Git root (KI-238) (4c1920654)
- fix(cmru): the ahead-of-origin guard becomes an advisory report (KI-238) (f1b58abd9)
- fix(cmru): page the installer's release listing (KI-202 second half) (043943b8e)

### Changed
- KI-158 cover release retention refusal paths (fa3bec6fc)
- WIP(release-src): preserve dead agent's in-progress docs/tests before resume (ce2d57dac)
- release: retain the published branch and promotion recovery (4af637987)
- release: make the checked-out commit the default source (b0e973893)
- KI-158: keep one drain evidence rollback witness (944aa663f)
- KI-158: witness the drain evidence rollback boundary (00c8997de)
- KI-158: cover drain-root resolution and default retention (716bd2b71)
- KI-158: record the complete closeout commit set (d26a5876c)
- KI-158: cover preflight-resolved retention directly (561a2f192)
- KI-158: document preflight drain-root validation and close the tracker (c8c1ef055)
- KI-158: validate the release drain root in preflight (2661dfd73)
- KI-158: harden preflight-resolved release retention (ecc0e35f9)
- KI-158: document the release drain root in the packaged skill (869d867b4)
- KI-158: tighten the release-from-wt drain patch (7be38b0b8)
- KI-158: fix the release-evidence consumer anchor (dd62bff05)
- KI-158: drain release evidence to durable storage (55ab0377e)
- refactor(cmru): drop the unreachable fallback behind the root record's refresh hint (47e046245)

### Documentation
- docs(cmru): the S-CLI.5a title names the default source, not origin/main (06be854be)
- docs(cmru): show the shipped promotion-failure recovery output (3a6567a5e)
- docs(cmru): remove the retired local-main-ahead refusal example (45ef7676f)
- docs(cmru): align release-source comments with selected-source modes (d79d16690)
- docs(cmru): align the build refusal rule with HEAD as the default (d645774c0)
- docs(cmru): document checked-out release sources and retained branches (8a5d89930)
- docs(cmru): review the release source-mode CLI surface (8d14582d0)
- docs(cmru): regenerate the CLI surface for the scm_dist wheel glob (KI-201) (046fdaffc)
- docs(cmru): state the per-verb handler rows exactly (6d7f48d63)
- docs(cmru): close KI-225 and KI-152 survivors (677c0887b)
- docs(cmru): record tester-unified registration and KI-204 closure (4c27ac18d)
- docs(cmru): record KI-167 and KI-181 fixes (ed91309c9)
- docs(cmru): restore the dirty-checkout remedy KI-239's rewrite dropped (4ca33c402)
- docs(cmru): close KI-239 at the verified code head (b31b52b7b)
- docs(cmru): make the KI-239 entry self-contained (no out-of-repo citations) (2a7d54105)
- docs(cmru): file KI-239 (post-release sync rebases an ahead shared checkout) (14c070a96)
- docs(cmru): tabulate each verb's version regime and the aligned-vs-script overlap (cee31f598)
- docs(cmru): KI-202's intended fix is measured not to work; record the real behaviour (5361e0a9b)

### Testing
- test(cmru): permit pinned zero age on internal targets (9a8f66fb3)
- test(cmru): keep builder base derivation within the skip guard (78d8930d1)
- test(cmru): align tester image identity defaults with split base contract (53f0e46b4)
- test(cmru): pin future tester internal target expectations (47e15a97d)
- test(cmru): cover tester-unified go and rust internal OCI targets (c3475cd71)
- test(cmru): cover release-source refusals and recovery records (40fd662bc)
- test(cmru): align release fixtures with source modes and retained branches (43b6f661f)
- test(cmru): cover checked-out sources, retained branches and promotion recovery (1932a3aaf)
- test(cmru): cover the reachable wheel-distribution fallback (e21ef1a3e)
- test(cmru): retain every fake publication in the wheel fixture (4c9d4c8e5)
- test(cmru): correct wheel-publish fixture and publish assertions (552284398)
- test(cmru): pin handler image rows to their exact verbs (b1d25f2f6)
- test(tester-unified): supply the gate prerequisites the build path requires (2e93e8807)
- test(cmru): cover KI-239 sync terminal branches (da1bbca49)
- test(cmru): pin the resume fingerprint's regime separation (bda0d3144)
- test(cmru): cover the divergence comparison error (7a4532f9f)
- test(cmru): cover R2 reporting boundaries (d833b6f86)
- test(cmru): pin the ROOT target's stale-record refresh hint (R2 8.1.0 survivor) (d4820f59f)

<!-- cmru: pending release notes begin -->
- KI-158 FIXED: successful release evidence can now be drained directly to an explicit,
  existing, durable directory outside the caller worktree with `cmru release --drain-root PATH`.
  The established logs/artifacts/evidence coordinates and hash manifests move there before
  transaction cleanup; absent, escaping, symlinked, or occupied destinations refuse with the
  internal transaction retained. The root is resolved and validated in launcher preflight,
  before dispatch, workspace creation, tags, builds, publications, or promotion; dry runs
  validate it and report the resolved destination, and resumes reuse that resolution. Without
  a drain root, successful completion now warns once with every caller-local path and the exact
  future-release remedy instead of letting a later `rel-*` worktree removal silently delete
  the only evidence.
- `cmru release` now sources the exact checked-out commit by default, so a release can ship local
  work without first pushing it to `origin/main`. `--from-origin-main` is the explicit opt-in for
  the fetched snapshot and the only release source for `--allow-uncommitted`; selected-project
  paths must otherwise be clean for a real HEAD release. Local-main divergence remains advisory.
  Successful releases retain `origin/<candidate>` because it carries the tagged commit, and
  promotion failure after publication preserves the artifacts and retained candidate while
  exiting non-zero with merge-then-`abandon` recovery.

- KI-152 FIXED: a resumed R2 campaign now reuses fingerprint-matched survivor results only when their evidence proves a complete, normal, event-free run. Timeouts, crashes, incomplete/eventful results, and changed campaign/source/test/fixture fingerprints are rerun instead of consuming the campaign window ahead of later candidates.

- KI-225 FIXED: release evidence rollback can no longer climb past its project boundary and remove an empty project root. The survivor `e2fcfc263ad8` now has a behavioral witness that fails under the harmful `and` → `or` mutation.

- KI-201 FIXED: `cmru handler wheel-publish` now derives its default selector from the built
  distribution (the retained build record first, then `[project] scm_dist`, then the one wheel
  in `dist`), never from the tag prefix. Release preflight also checks an explicit
  `wheel-publish --glob` against the project's distribution and planned version, so a mismatch
  refuses before dispatch or tag creation. `libraries/test-policy/cmru.toml` keeps its explicit
  `estate_test_policy-*.whl` selector; its contract test checks that selector and also derives
  the correct selector from `pyproject.toml` when a project legitimately omits `--glob`.

- KI-183 PARTIAL: the wheel-builder and cgroup-probe image rows now run per project in the
  release scope and are keyed on `cmru handler wheel-build` and `cmru tester-gate`, matching
  `docs/DESIGN-DECLARED-PREFLIGHT.md` D3/D13. A non-cmru wheel-build release with an absent
  probe image refuses before dispatch. A project that invokes none of the handler image verbs
  gets no row and no Docker call, and a successful report names each project once even when
  several rows apply to it. The broader declared-preflight system and the remaining cmru-only
  Run-Gate/bootstrap rows stay with KI-190.

- `tester-unified` is now a registered `oci-image` project released on `tester-base`. The release regime builds from the committed `oci.tester-base` tag and digest record with no minimum age because the source is an internal target (`internal = true`); the developer regime keeps `tester-base:local` through `build-image.sh`. The existing `resolved_regime` machinery separates the two inputs.

- KI-204 CLOSED/FIXED: `tester-unified/build-image.sh` now names its tester-gate inputs in `--help`, reports every remaining missing input together before downloading or building, exposes `--builder NAME` with the local-versus-remote BuildKit constraint, and is covered at the fake docker/CMRU boundary (`c36bc5a6e`).

- `tester-unified/build-image.sh` now validates typed arguments before collecting environment prerequisites. A malformed cli-extended request is refused as such instead of being masked by unrelated missing environment values; a valid incomplete request still names every missing tester-gate input in one refusal (`17545cf91`, found by the 2026-12-13 post-merge gate).

- KI-203 FIXED: promotion now accepts a clean merge when `origin/main` advanced the released project's paths. It reports the touched paths, states that the release tag points at the candidate so the gated and published content is unaffected, and still refuses a conflicting or otherwise failed merge.

- KI-160 FIXED: a missing declared evidence path no longer discards every available retention item. Logs, built artifacts, and present evidence are retained; the evidence manifest names the missing declarations; and the successful publication/promotion reports `SUCCEEDED-WITH-DEGRADED-EVIDENCE` with exit code 6. An all-present retention pass remains exit 0 with unchanged files and output.

- KI-179 FIXED: `cmru abandon` now retires an untagged candidate whose head is not reachable from `origin/main` even when a successful retry changed a selected-scope release tag. The plan and refusal print the candidate head, reachability answer, origin tag scan, changed tag refs, and exact operator commands; reachable, tagged, disappeared-ref, and indeterminate cases remain withheld, and the evidence is rechecked before mutation.

- KI-171 FIXED for coverage: `tests/test_w2_pkg5_skills_doctor.py` now fails when any registered leaf verb or non-hidden parser option is absent from the packaged `cmru-cli` skill. The skill now names all 37 leaves and the previously omitted public flags; generation from `docs/cli-surface.json` remains open under P-core-15.

- KI-239 FIXED: when cleanup finds the caller on `main`, it now fast-forwards with `git merge --ff-only origin/main` only when local main is strictly behind. Ahead or diverged local main is refused before any Git mutation, with exact ahead/behind counts and the `git push origin main` / `git rebase origin/main` remedies; cmru no longer rewrites the caller's history or runs rebase cleanup.

- KI-202 badge half CLOSED AS WON'T-FIX by operator decision (2026-12-10): the repository-wide "Latest" badge names the newest non-draft, non-prerelease release of any product and can only be moved, never cleared, so cmru documents it as meaningless in the README instead of fighting it. Publishing as prerelease/draft was considered and rejected — the installer's own resolver skips prereleases.

- KI-238 FIXED: `cmru release` used to refuse whenever the repository's shared `refs/heads/main` was ahead of `origin/main` (`Local main is N commit(s) ahead of origin/main`). In a checkout shared by many sessions that ref is advanced by unrelated work, and the release never reads it — its worktree is reset to a fetched `origin/main`. Ahead is now an advisory warning that names the ahead commits' files when they touch a released project (the case where the caller probably meant to include them) and says so explicitly when they touch none; the check is fail-open and can no longer block a release. `--ahead-check-ref` is unchanged. `cmru build --from-origin-main` reports the same way.

- KI-202 second half FIXED (installer only): the generated installer used to read a single page of the GitHub releases listing, so in a monorepo that publishes many tags a tool's own newest release fell off page 1 and the installer either picked an older version or failed with "No ... releases found". `resolve_latest_tag` now walks the listing page by page and stops at the first page holding a prefix match (the listing is creation-date descending, so later pages cannot hold a higher SemVer; a short or empty page is GitHub's end marker). `ciu/get.py` and `tls-edge/get.py` are regenerated from the changed template. The badge half of KI-202 stays OPEN — see the correction below.

- KI-202 CORRECTION (the 8.1.0 fix is measured NOT to work): 8.1.0's own release still took the repository-wide GitHub "Latest" badge minutes after publishing, although it sent `make_latest: "false"` exactly as the item asked. Direct API experiments on 2026-12-10 against cmru's own release objects established the rule: `true` (either JSON boolean or the string) moves the badge; `false` in either form is ignored. GitHub assigns the badge to the newest non-draft, non-prerelease release and it can only be MOVED, never cleared. The field is kept because it states the intent, but KI-202 stays OPEN; the real options are publishing as prerelease/draft, documenting that `releases/latest` is meaningless in a monorepo, or an operator PATCH per publish. See KI-202 in the backlog for the measured table.

- KI-158 merge follow-up: KI-201's preflight rename left one stale test stub naming the removed `_release_dind_image_preconditions` helper; the adversarial dry-run test now stubs `_release_handler_preconditions`.
<!-- cmru: pending release notes end -->

## [8.1.0] - 2026-12-10
<!-- cmru: generated -->
<!-- cmru: source-end=19b38076400f09491dd21b7024cf11fb903ea369 -->

### Added
- feat(cmru): give a committed record an age verdict in versions preview (KI-233) (60ed49c1b)

### Fixed
- fix(cmru): quote the stale-record refresh command for the shell that pastes it (8.1.0 review) (f281703ef)
- fix(cmru): drop nyxloom collection inputs no cmru test reads (KI-212) (fce046679)
- fix(cmru): never take the repository-wide GitHub Latest badge (KI-202) (71d44e74f)

### Documentation
- docs(cmru): record KI-212/KI-233 in the changelog and name the new verdict in the synopses (b44f1b220)

<!-- cmru: pending release notes begin -->
- KI-202: every release now posts `make_latest: "false"`, so a release never takes the repository-wide GitHub "Latest" badge. In a monorepo with per-tool tag prefixes that badge follows whichever tool released last — measured 2026-12-09, `releases/latest` returned the thin pointer release `cmru-latest`. To clear a badge an existing release already holds (this touches OTHER tools' releases, so it is documented, never run automatically): `gh api -X PATCH repos/volkb79-2/vbpub/releases/<id> -f make_latest=false` (`gh api repos/volkb79-2/vbpub/releases/latest --jq .tag_name` names the current holder). The installer `get.py` single-page `resolve_latest_tag` limit stays open as its own item.
- KI-233: `cmru versions preview` now gives a committed record an AGE verdict. A record carries no expiry of its own, so a consumer that checks a pin against the record's `resolved_at` compares two historical values and passes forever (`tester-base/tests/test_pins.py` did exactly that with a 2026-10-19 record). A record older than `RECORD_MAX_AGE_DAYS` (28 days — twice the 14-day default window) is reported `STALE` with the exact `cmru versions resolve --config FILE --target ID` that refreshes it, and `preview` exits **4** (`REFUSED`: nothing is invalid, one refresh clears it). The verdict judges the RECORD, not the target's `age_window_days`, so a target with `age_window_days = 0` gets the signal too. `preview --json` carries `recorded_at`, `stale_record` and `refresh_record` per target — deliberately their own keys, not new `status` spellings, whose four values are a published contract. `resolve` is unchanged: it refreshes the records it reports, so it has no age to judge.
- KI-212: the mutation fixture no longer copies or fingerprints `nyxloom/pyproject.toml` and `nyxloom/src`; the test that named them (`test_tester_unified_image`'s `_nyxloom_wheel_inputs()`) moved to `tester-unified/tests/` and cmru never collects it. Two guards that lost their subject with those paths now name carried ones instead, so a drift or an untracked file in the candidate fixture is still caught.
<!-- cmru: pending release notes end -->

## [8.0.0] - 2026-12-09
<!-- cmru: generated -->
<!-- cmru: source-end=7d5a6b2d174d4cbc3208724d2f34c22cd2415572 -->

### Added
- feat(cmru): require explicit internal dev version override (74a696e0d)
- feat(cmru): add explicit release version refresh (e312cabf9)
- feat(cmru): record resolved version regimes (0300c07fd)
- feat(cmru): classify internal OCI targets (1dd575c36)
- feat(cmru): budget version resolution requests (46d8f4d6a)
- feat(nyxloom): the agent-cli base comes from the resolver's record (a47c1ac22)
- feat(cmru): make every age-window refusal say how to proceed (KI-230) (8ff5ad8fb)
- feat(cmru): resolve each target under its own effective age window (KI-229) (4ac345491)
- feat(cmru): shard mutation R2 campaigns (b3334b56b)
- feat(tls-edge): build release bundles with cmru (ae9f8a5f2)

### Fixed
- fix(cmru): describe missing OCI declarations accurately (67ccf9d2a)
- fix(cmru): validate resolved internal symmetrically (6973e88ec)
- fix(cmru): validate recorded internal target facts (3b5077bd0)
- fix(cmru): validate internal resume facts (02c6864b5)
- fix(cmru): handle release version config fallbacks (889bb22c7)
- fix(cmru): resolve all orchestration versions for release (7798df87c)
- fix(cmru): expose explicit dev-build resolution (291f50bda)
- fix(cmru): keep adopted targets unresolved (8d7a7361f)
- fix(cmru): omit false internal state (e1f33a6e2)
- fix(cmru): record the digest policy only when a target opts out, and finish the rename (ecfac927e)
- fix(estate): our own pwmcp image opts out of the age window at both consumers (737cd3384)
- fix(cmru): refuse partial Python constraints refresh (e26c5cb87)
- fix(cmru): refuse ported Docker Hub mirror mapping (394c7ce5b)
- fix(cmru): retain unselected resume progress (c3e67a698)
- fix(cmru): classify 429 by responding URL (53a800108)
- fix(cmru): count registry redirect hops (948d1b2ce)
- fix(cmru): preserve unselected OCI resolve outputs (33a436b04)
- fix(cmru): verify Docker Hub mirror manifests (786b18b0d)
- fix(cmru): close registry coverage gaps (830c3f318)
- fix(cmru): describe request resume state accurately (a947affc7)
- fix(cmru): preserve Hub URL on body-bearing 429 (2e1056fef)
- fix(cmru): read x-prefixed registry rate headers (3c55d8371)
- fix(cmru): fall back for Docker Hub manifest reads (74930ffda)
- fix(cmru): drop the per-project try block the sweep never needed, and fix the witness (c85cbdbde)
- fix(cmru): keep a prerequisite failure out of the sweep's collected report (083fa0317)
- fix(cmru): one resolve sweep reports every blocker, not only the first (KI-232 item 2) (03a2ffb40)
- fix(cmru): an age-window refusal is a policy refusal (exit 4), not a config error (33213d1b8)
- fix(cmru): put the weak-evidence warning at the tail of the SemVer age-window refusal (e92f478e6)
- fix(cmru): route the too-new exact-override refusal through the one age-window builder (6caaa0131)
- fix(cmru): a 429 during the OCI match-count probe exits 5, not 2 (REV-C3) (46af3d411)
- fix(cmru): a refusal never prints a match count it did not obtain (F4) (a0598af19)
- fix(cmru): write the effective age window into the `resolved` record (F1) (89c3b605c)
- fix(cmru): filter OCI tag pages against the target template (KI-123) (bb38ecaeb)
- fix(cmru): root retention writes at the checkout (aaa91ea7a)
- fix(cmru): check the release project root only when there is something to retain (a4be4195b)
- fix(cmru): guard all transaction directory roots (3f82fcc33)
- fix(cmru): prevent transaction root recreation (ecd61425a)
- fix(cmru): close R2 lane review r2: candidate window keeps a margin, resumed kills merge (a29742116)
- fix(run-gate): bound silent command lanes across estate (18b12369d)
- fix(run-gate): close RG-320 P1 review findings (3b2076056)
- fix(cmru): count non-killed shard outcomes accurately (9ccc9a76c)
- fix(cmru): make r2 progress bounded but unbudgeted (7b6090bcb)
- fix(run-gate): arm container stall watch by runner (2e84cedaf)
- fix(cmru): close KI-215 by design (3460b85de)
- fix(run-gate): H1 — declare an explicit silence bound on lanes that are silent by construction (RG-320 fix round 1) (ed9a28248)
- fix(cmru): review r1 of the R2 repairs (M1, M2/L3, M3, L1, L2) (30d28a520)
- fix(cmru): R2 lane accepts a merge HEAD by delegating its base (KI-209, KI-210, KI-211, KI-212) (51986743c)
- fix(cmru): carry libraries/test-policy in the mutation fixture (KI-209) (350e9a325)

### Changed
- Review CMRU resolve regime cases (29163a651)
- cmru: record semver OCI digests with opt-out (72291185e)
- cmru: rename versions verbs and explain declines (084cc9242)
- Exclude deleted OCI targets from full templates (8f2624120)
- Clear stale OCI files after full resolve (13ffe66ae)
- Refuse missing template targets accessed with get (442771d92)
- Preserve dated OCI targets when stable record is empty (5b4554468)
- Fix full OCI resolve dropping deleted targets (851587a74)
- cmru: check receiver config is repo-local (ba87feb96)
- cmru: isolate local bare receiver maintenance (9a10f6152)
- cmru: identify KI-227 local remote process leak (0b7e09a2b)
- tests(cmru): batch 3 review fixes: reopen two equivalence claims, order-independent errno witness, drop lost-logs assertion (68cbf276e)
- tests(cmru): finish release retention mutation window (ff54ea141)
- tests(cmru): cover release retention survivors (9a4bee6a3)
- tests(cmru): cover first batch 3 cleanup survivors (6636e0f67)
- tests(cmru): add batch 3 cleanup witnesses (e095a9fab)
- wip(cmru): review fixes for the transaction.py survivor tests, unproven (bf1b-fix1 stopped by main) (80cd21dbc)
- cmru: document output silence bounds and partial R2 records (97c21158e)
- cmru: guard shard runs and validate merges (429f44090)
- cmru: bound R2 children by output silence (0c5bb8df0)
- P-core-12 final-review fixes: DESIGN-DECLARED-PREFLIGHT names estate-lint (not a test-policy lane), tester-unified conftest premise, KI-194 residual and layout limits (f8b5b4b73)
- P-core-12 r1 fixes: estate-lint lane guards PYTHONPATH under set -u, README lane command, KI-190 layout sentence, 'seven' heavy-last files, conftest wording (7b8b27811)
- cmru: drop the moved suite from HEAVY_LAST (its oracle asserts every name exists) (3f1d960e3)
- docs and backlog: estate-lint owns the estate checks, budget tests slimmed (P-core-12 subtask 4) (6c779c3b4)
- budget tests lose the groups 'run-gate lanes --check' already decides (CLI-EXT-45) (f5b405543)
- estate-lint owns the estate-wide checks (KI-194/P-core-12 subtask 2) (1fd5772c1)
- tester-unified judges its own image suite (pure move, KI-194/P-core-12 subtask 1) (0f64aaa5f)
- run-gate: raise the 14 estate assay-wrapper budgets to inner + 5m (RG-307) (892d86ffa)

### Documentation
- docs(cmru): the 8.0.0 upgrade guide and changelog summary (1716f4daf)
- docs(cmru): record the consumer regimes remainders and update the draft (c5191f747)
- docs(cmru): correct version regime record contract (57a4be799)
- docs(cmru): KI-237 — retitle and correct the third clause (U3 already fixed the init message) (7a126a580)
- docs(cmru): KI-237 — two live gates (dstdns + netcup) call versions check, plus a stale init message in versions.py (683ae75d4)
- docs(cmru): file KI-237 — the check→preview rename breaks netcup-api-filter's live release gate (0b140a44a)
- docs(cmru): preview's decline list is what the resolver examined, not what the scan never read (0e349c5b4)
- docs(cmru): design note for the build/release regimes (S-VER.7) (68e1b0e33)
- docs(cmru): S-VER.7 - build and release are regimes, and internal targets resolve differently in each (402e6a6e4)
- docs(cmru): file KI-236 - a narrowed resolve shrinks constraints.txt (85a10ae4c)
- docs(cmru): document registry fallback and resolve selection (a14372e2f)
- docs(cmru): sync versions resolve CLI surface (bacb1a16b)
- docs(cmru): file KI-235 - a semver OCI target cannot record a digest (a72574bfb)
- docs(cmru): file KI-234 - a 429 can be reported with no window detail (b3eac4e69)
- docs(cmru): name intermediate OCI variants in the spec (b6bf0bf04)
- docs(cmru): scope OCI prerelease ceiling behavior (caa13f629)
- docs(cmru): record KI-232's fix commits and the lane binding in its rows (38667798e)
- docs(cmru): reflow the two sweep paragraphs in SPEC S2.7 and CONSUMERS (d9fd6e8ba)
- docs(cmru): say what a project-level sweep blocker actually is (bb6ae48e7)
- docs(cmru): reflow the SPEC S8 clause and mark KI-232's exit-code item historical (62720c15a)
- docs(cmru): record the report defects the self-review found (21b564f16)
- docs(cmru): drop a stale row label from the lane table (5116f1680)
- docs(cmru): add the last bound lane row and drop an inferred detail (5ded76716)
- docs(cmru): state exactly what certifies the suite, not a sub-lane count (847439dd7)
- docs(cmru): make the report's lane table head-agnostic (843c7ff73)
- docs(cmru): bind the report table to the head lane run (3fb9d082a)
- docs(cmru): report the versions age-window package (25c4ea666)
- docs(cmru): scope the eligible-from requirement to a named candidate (7e289841a)
- docs(cmru): close KI-123, KI-229 and KI-230 in the backlog (7c4e04d0d)
- docs(cmru): specify the per-target age window and the refusal's content (98e3ad839)
- docs(cmru): file KI-229/KI-230/KI-232/KI-233 and extend KI-123 for the 2026-12-04 age-window decision (b9c401dec)
- docs(cmru): record KI-225 partial root guards (3e872881e)
- docs(cmru): record the unreached batch 3 candidates and measured totals (dcef59a6d)
- docs(cmru): record open batch 3 abandon mutations (7e8355842)
- docs(cmru): record final survivor counts (f56cf2a20)
- docs(cmru): correct transaction survivor records (0d572633c)
- docs(cmru): record corrected batch two probe results (817e23fc7)
- docs(cmru): reopen batch two review findings (77848433a)
- docs(cmru): close transaction R2 batch two survivors (7dc68dbe3)
- docs(cmru): prove remaining transaction survivor equivalences (8e698e1cb)
- docs(cmru): record all-30 transaction survivor proof (4d2b5bf30)
- docs(cmru): document unbudgeted sharded R2 runs (54f9d7420)
- docs(cmru,ciu): close the round 2 documentation findings (controller fix-forward) (c1cfa2eed)
- docs: correct CMRU and CIU review findings (89fa5084d)
- docs: close cmru and ciu review findings (0b2da473e)
- docs: file open core backlog notes (1d9a595cc)
- docs(cmru): file KI-208 (bundle-build writes no Seam-3 per-distribution manifest entries; edge P-edge-08 review M1/S1) (8ef714aa8)
- docs: file B576 (P-assay-11 review Lows), cmru KI-206 (release-gate needs gh auth, local or release-only) and KI-207 (KI-141 stale comments) (7088403e0)

### Testing
- test(cmru): split missing OCI declaration assertion (42fa438d4)
- test(cmru): assert typed dev-build refusal details (028460896)
- test(cmru): cover version and release refusal paths (68b3f0239)
- test(cmru): scan all own OCI targets for internal policy (fb4d3b87d)
- test(cmru): expect adopt to stay unresolved (dbe5851aa)
- test(cmru): cover template target get success paths (6c7afac0d)
- test(cmru): cover the non-refusal side of the narrowed-constraints guard (a0b2eebc0)
- test(cmru): cover uncovered resolve branches (4afb7025b)
- test(cmru): keep auth rate limits off mirror path (56de1c7af)
- test(cmru): the exit-4 witness asserts the SemVer refusal's own wording (c08df74c5)
- test(cmru): the F1 witness resolves the declared target; the owned-key edit is expected (bbb173c03)
- test(cmru): a written `resolved` record carries its effective age window (F1, red-first) (6b6678a44)
- test(cmru): cover the age-window refusal's remedies, red first (KI-230) (0f95b96e1)
- test(cmru): cover the resolver guard on a target age window (4c77247b3)
- test(cmru): give the two age-window targets their own release history (80708bc27)
- test(cmru): cover the per-target age window (KI-229), red first (7b0111124)
- test(cmru): tighten the KI-227 witness (exact not-found status, reject auto gc) and cite the probe record (922fbd980)
- test(cmru): keep only the verified KI-227 witness; park the batch 3b survivors (aedb7e1a6)
- test(cmru): disable receive auto gc in the isolated global config file (2f571fc7b)
- test(cmru): cover KI-225 retention root boundaries (1d03467b5)
- test(cmru): cover evidence root recreation (4831a4d96)
- test(cmru): withdraw unsafe scope recovery witness (d4cd638af)
- test(cmru): cover batch two removal interleavings (06ea6eef7)
- test(cmru): cover remote stdout diagnostic survivor (2b2a01ab4)
- test(cmru): record batch two survivor probe (9a0bd0e6c)
- test(cmru): cover retained build output survivors (b1dbbcdbb)
- test(cmru): cover transaction R2 branch guards (365e8ed61)
- test(cmru): add transaction R2 batch two survivors (cb3e3647b)
- test(cmru): capture traced local ref diagnostics (b81fee6bc)
- test(cmru): isolate Git helper and config overrides (5454d7a4b)
- test(cmru): refuse disallowed fetch before helper launch (d90c97475)
- test(cmru): restore shared conftest from origin main (d1d0cc668)
- test(cmru): run transaction Git helpers through isolated fixture (a79c382bf)
- test(cmru): isolate and correct transaction survivor witnesses (6e684a29b)
- test(cmru): kill the remaining transaction.py R2 survivors of lines 200-466, 786, 966-977, 1016-1213 (8d5093f5a)
- test(cmru): durable-scope sidecar witnesses for transaction.py (r2 survivors bf1) (1cea8e880)
- test(cmru): reap the adopted holder in the captured-timeout test (7d752b110)
- test(cmru): assert watchdog header flush (46650778f)
- test(cmru): pin quiet error diagnostic cap (d9e75ef64)
- test(cmru): pin Git diagnostic text contracts (2b28375f7)
- test(cmru): cover wide control-gap campaign exit (338692852)
- test(cmru): align captured timeout contract (ac9742cce)
- test(cmru): cover semantic R2 survivors (9ee893d89)
- test(cmru): show child output for KI-143 cleanup failure (52d0bf8bd)
- test(cmru): cover delegated output and doctor probe failures (9367b5105)
- test(cmru): pin the DinD preflight argument defaults and reserved env refusal (32b4791e9)
- test(cmru): stub the release transport in the upload-coordinate refusal (KI-210) (078f34b92)

<!-- cmru: pending release notes begin -->
- 8.0.0 (MAJOR) removes two `versions` verbs: `versions check` is renamed to `versions preview`, and `versions init` is removed. Two live release gates call the removed verb and will fail until migrated: `dstdns/cmru.toml:144` and `netcup-api-filter/cmru.toml:63` (KI-237). See `docs/UPGRADING-8.0.md` (upgrade guide, and the only place the full breaking set is stated).
- The build/release regime model: a resolution records `resolved_regime` (`released` by default, `dev-build` via `versions resolve --dev-build`); `release` pins to the committed record and refuses dev-build internal targets unless `--allow-dev-versions`; `release --resolve-versions` is the deliberate refresh and there is no `--no-resolve`.
- `internal = true` on `.oci` declares an estate-owned image's zero-day window, replacing a hand-written `age_window_days = 0`; a record's `resolved.internal` must now agree with `.oci.internal` (exit 2 otherwise).

                                                                                       
                                                                                      
                                                                                        
                                                                                       
                                                                              

                                                                                          
                                                                                             
                                                                                               
                                                                                             
                                                                                              
                                                                                        
                                                                                     
                                                

                                                                                      
                                                                                      
                                                                                                  
                                                                                                
                                                                                              
                                         

                                                                                              
                                                                                            
                                                                                            
                                             

                                          
- feat(cmru): `release --resolve-versions` explicitly refreshes selected version records against
  the transaction's committed base and commits the generated inputs before release preparation
  and build. Release remains pinned by default; the option is rejected with `--resume`, requires
  a tracked config inside the candidate, and uses resolver no-write mode during dry runs.
- feat(cmru): release refuses internal `dev-build` version records unless `--allow-dev-versions`
  is explicit. The override prints every target, regime and reason and leaves records unchanged;
  external dev-build records remain governed by their age window.
- feat(cmru) [BREAKING]: OCI source tables may declare `internal = true`; an internal target defaults to a
  zero-day age window unless it declares an explicit target window. The fact is recorded with each
  resolved result and is never inferred from the image name; older CMRU readers reject the new key.
- feat(cmru) [BREAKING]: resolved results record `resolved_regime` as `dev-build` or `released`;
  `versions adopt` writes declarations only, and `versions resolve` assigns the regime when it
  records a selected version (`released` by default, `dev-build` with `--dev-build`). Legacy records
  without the field remain unclassified, and unknown values are refused as configuration errors.
- feat(cmru): `versions resolve` accepts repeatable target-ID filters and a
  per-run registry request budget; when a budget stops resolution, the command
  exits 5 with per-target progress and preserves a resume file (KI-122).
- fix(cmru): registry 429 diagnostics read both `ratelimit-*` and
  `x-ratelimit-*`, prefer the `x-` spelling when both are present, and retain
  the detected window in the error detail (KI-234).
- fix(cmru): Docker Hub OCI manifest reads fall back to `mirror.gcr.io` after an
  anonymous 429 or unreachable response, with one stderr warning per failure
  reason, including a body-bearing 429 on the first bearer-authenticated read;
  tag listings never use the incomplete mirror, and authenticated `token_env`
  sources keep their selected registry route.
- fix(cmru): a mirrored OCI manifest is accepted only when its `sha256` digest
  header is valid and matches the raw response body.
- fix(cmru): narrowed `versions resolve --target` refreshes preserve prior OCI
  entries for unselected targets, keep the full template context, and update the
  file-wide `resolved_at` timestamp while retaining any old entry without a new result.
- fix(cmru): narrowed resolves that would regenerate shared constraints from only
  some applicable PyPI targets refuse and name the omitted targets.
- fix(cmru): registry request budgets count every redirect hop and name the
  redirect destination when the budget refuses a follow-up request.
- fix(cmru): 429 diagnostics record the URL that answered after redirects, so
  a non-Hub response cannot qualify for Docker Hub mirror fallback.
- feat(cmru): resolve each version target under its own supply-chain age window, filter
  OCI tag pages against the target template instead of accumulating every raw tag,
  and make every age-window refusal say how to proceed. A target may now declare
  `age_window_days`, where `0` means no minimum age and is the declared opt-out for
  this estate's own published artifacts; a project- or root-level value stays a
  positive integer. The OCI ceiling now counts template matches, so an image that
  lists thousands of raw tags resolves a template that matches a few dozen, and the
  refusal recommends SemVer selection only after measuring that count against the
  ceiling. The refusal keeps its cutoff date and weak-evidence warning and adds
  `eligible from <timestamp>` plus the remedies the tool honours. SPEC S2.7, the
  design guide and the consumer guide describe the grammar, the per-target
  resolution order, the own-versus-external rule and the refusal's required content
  (KI-123, KI-229, KI-230).
- fix(cmru): a registry rate limit hit while measuring the OCI match count no longer
  degrades the refusal into "the listing could not be read". The measured-count
  probe now propagates `RegistryRateLimitedError` instead of folding every
  `RegistryError` into "unknown", so a 429 during a rolling or SemVer age-window
  refusal exits 5 with the documented rerun-after-the-window message instead of
  exiting 2 as a policy/config error. `"unknown"` is still reachable, and still
  only from a genuinely unreadable listing.
- fix(cmru): a `resolved` record now carries `age_window_days`, so the window that
  actually judged a target (its own `0` or the project's/root's inherited value) is
  visible in the committed file, not only in the resolve report. Interoperability
  caveat: `cmru.toml` written by this release is refused by an OLDER installed cmru
  (its `[versions]` reader exits 2 on the unknown `resolved` key); an older record
  without the key still loads, because the field is optional on read.
- fix(cmru): the refusal for an exact override that is newer than the age cutoff and
  carries no `expires` date now goes through the same builder as every other
  age-window refusal, so it states the cutoff, the declared version's publication
  time, `eligible from <timestamp> (<n> days remaining)` and the remedies the tool
  honours (including the future `expires` date where the override is supported)
  before the weak-evidence warning that stays its tail. It used to hand-roll a
  message that said only "bypasses the N-day age window"; SPEC S2.7 requires
  *every* age-window refusal to state the cutoff and the remedies, and scoping that
  rule down to "most refusals" was rejected because the override is the path a
  deliberate hold goes through, where an operator guessing is most expensive. A
  non-OCI override gets the window and override remedies only: there is no tag
  template to measure, so no SemVer advice and no registry page.
- fix(cmru): an age-window refusal now exits `4` (`REFUSED`) instead of `2`
  (`CONFIG_ERROR`), because nothing in the declaration is invalid and nothing was
  written: the release exists, it is merely newer than the cutoff, and a rerun
  after the window succeeds. A CI consumer could not previously tell "wait two
  weeks" from a misconfiguration. The refusal keeps one exception type
  (`versions.VersionsRefusedError`, a `RefusedBeforeChange`) at every refusal
  site, so the message text is never what decides the code. Two shapes keep exit
  `2` on purpose: a source that publishes no candidate satisfying the
  `constraint` at all, and an aligned target whose sources share no version (this
  run cannot distinguish that from a shared version that is merely too young, so
  it must not promise that waiting helps). A registry rate limit still wins over
  the policy refusal: a 429 met while measuring the match ceiling exits `5`
  (KI-232).
- fix(cmru): a refused `cmru versions resolve` no longer stops at its first
  blocking target. The sweep keeps resolving after a target it could not resolve
  and prints one report naming every blocker, in declaration order, each with
  that target's own refusal (cutoff, `eligible from` stamp and remedies), so two
  too-young targets cost one run instead of two (KI-232 item 2, the same shape
  KI-176 already used for manifest contradictions). A single blocker prints
  unwrapped, exactly as before. A prerequisite or registry failure is still not
  collected: an unreadable source or a 429 stops the run with exit `3`/`5`, so a
  partial report never displaces the retry answer. A multi-blocker report exits
  `4` only when every collected blocker is an age-window refusal, and `2` as soon
  as one of them is a declaration problem — `4` must mean "a rerun after the
  window resolves this", and it cannot say that over a report that contains a
  target waiting will never fix. A rejected sweep still writes no `cmru.toml` and
  no native output; the targets it did resolve stay in the resume cache under
  `$XDG_CACHE_HOME`, so the next run skips them.
- test(cmru): the shared Git isolation helper disables the receiving side's
  automatic maintenance in its global config file, so a push into a local bare
  repository leaves no maintenance process behind (KI-227). No product change.
- fix(cmru): transaction directory creation verifies its existing common or caller
  checkout root and creates descendants one level at a time. Retention creates a
  missing project directory below the resolved caller checkout and preserves an
  in-checkout project symlink. The four KI-225 windows now reject a checkout
  removed before each write/copy/move; e2fcfc263ad8 remains open. Per the
  2026-11-28 controller rulings, the release-lock test replaces its assertion that
  the lock was created under missing parents with missing-root refusal and
  existing-root behavior, and the result-record fixture adds its missing common
  root mkdir. The release-retention fixture is unchanged. A checkout removed
  during a running copy/move remains a known limit: its sources are normally under
  that checkout's `.worktrees/` and disappear with it.
- tests(cmru): batch 3 adds cleanup, release-output retention and rollback witnesses
  over the next 30 transaction mutation survivors: 5 killed (one of them already by an
  earlier test), 1 recorded as equivalent (KI-226), 24 open (KI-225, KI-226, KI-227).
  No single final probe over all 30 was run. KI-228 records a partial retained-output
  deletion found on the way. No product code changed.
- tests(cmru): batch 2 review fixes withdraw the unsafe d255 scope-recovery witness
  and correct the 45f rollback witness: the caller still receives the original
  artifact-publication error while a concurrent logs sentinel survives. The final
  all-30 probe measured 24 KILLED, two equivalent, and four open. The
  `14a2f1be5a86` witness is
  `[trailing-dot]`; `[trailing-slash]` is caught by a later component check. No
  product code changed.
- tests: cmru's gate judges cmru again. The tester-unified image suite moved to
  `tester-unified/tests/` (KI-194), the real-estate dependency and bootstrap-doc
  order checks moved to the new `estate-lint/` project, and
  `tests/test_gate_budgets.py` keeps only the budget facts `run-gate lanes --check`
  does not decide.
- fix(cmru): the R2 mutation fixture carries `libraries/test-policy`, so the
  copied suite's conftest locates the estate test-policy source it imports
  instead of failing the known-good control before any mutant is judged
  (KI-209).
- fix(cmru): cmru's R2 lane accepts a merge HEAD. Both R2 tools pass
  `delegated=True` to Assay's `git.resolve_base`; the baseline checker includes
  the result of `git.base_resolution_mode` in its refusal detail when the
  effective base differs, but does not report it on a passing path. The
  mutation campaign does not call that helper or report the mode.
  The lane supplies its own comparison base (`judge.base_source` is not
  involved: cmru's own Assay lanes are `whole_target` and declare no base),
  so the judged diff is
  `selected-release-tag..HEAD` on every HEAD shape instead of the merge's
  first-parent payload; the checker still refuses any effective base that is
  not the selected tag (KI-211).
- tests(cmru): the upload-coordinate refusal stubs the release transport, so
  it no longer needs api.github.com to reach its assertion (KI-210).
- tests(cmru): the all-30 survivor probe killed 28 mutations; two text-mode
  flips are equivalent for successful commands with decodable output. The
  undecodable-output exception case remains unproven (KI-223). Two behaviour
  suites cover the 28 killed mutations among the first 30
  `transaction.py` R2 survivors over the durable scope sidecars and the Git/ref
  guards: an
  unchecked `_git` read returns instead of raising, a failing Git call's
  diagnostic prefers stderr and falls back to stdout, the frozen workspace
  record, legacy-progress refusals quoting Git's own error, the release lock
  creating its scope directory, a failed `origin/main` fetch staying a
  `CalledProcessError`, captured diagnostics for the build-source ancestor and
  traced local-ref probe, legacy adoption refusing a relocated Git top, and
  absence-proof invalidation. Tests only; no product change (bf1).
- feat(cmru): make the standalone R2 campaign unbudgeted but stall-bounded,
  resumable by shard, and mergeable only from three complete matching evidence
  files; remote runs collect `.assay` with `--collect-store` (KI-213, open in
  part).
- fix(cmru): remove R2 and mutation child elapsed limits, bound only output
  silence with measured candidate windows and capped RG-320 memory-pressure
  credit, and bind shard/merge/resume to schema-8 evidence (KI-213).
- fix(cmru): keep the candidate silence window a 120-second margin above the
  suite's longest declared silent timeout and the control's measured gap
  (floor 420 seconds; a wider control gap is INCONCLUSIVE), and let a resumed
  shard merge kills judged under an earlier window (KI-213).
- tests(cmru): cover the surviving zero-timeout, live-output flush, optional
  Docker preflight, and captured Git-probe behaviors with reader-visible
  assertions; the output stream's empty-string/None swap is equivalent.
- tests(cmru): cover the control-gap-too-wide campaign result as INCONCLUSIVE
  with exit 2, a complete progress event, and no evidence creation or resume
  file replacement.
- tests(cmru): cover the first-20 error diagnostic cap and watchdog process-tree
  header flush, and keep separate caller-visible tests for both line-587
  capture/text candidates found across R2 shards.
- test(cmru): align captured-probe timeout polling with the process-group
  signalling and leader-reaping contract; clarify that contract in the SPEC
  (KI-220).
- docs: correct the 2026-11-26 CMRU/CIU review claims. KI-215 is closed by
  design with prose left to review and `assay.toml` lane facts structurally
  pinned; KI-213 records the silent command-lane log, the temporary evidence
  location and separate Run-Gate owner; CIU-231(b) distinguishes cwd root
  discovery from CIU-228's `--dir`/`--root-folder` join.
<!-- cmru: pending release notes end -->

## [7.5.0] - 2026-11-24
<!-- cmru: generated -->
<!-- cmru: source-end=0f9489ac59be125cda591abf812b3a48ce5c2e30 -->

### Added
- feat(cmru): adopt cli-extended procio runner (6effddf03)
- feat(cmru): add shared run_process wrapper (592ba6cec)
- feat(cmru): release preflight also checks the DinD sidecar image (KI-182) (a26b6ffd7)

### Fixed
- fix(cmru): KI-141 6+7 review r1 fix-forward (96b22c5f2)
- fix(cmru): KI-141 part 6: the R2 follow-up lane is always assay-first-release-r2 (986dc48cb)
- fix(cmru): P-core-06 r0-r1 fix-forward 2: move the two remaining test pins of the tester-unified fetch floor to 0.8.0 (7f2244a9b)
- fix(cmru): P-core-06 r1 fix-forward: restore the Dockerfile floor equality test, tester-unified fetch floor 0.8.0, adoption notes (9cf84316d)
- fix(cmru): place procio test fakes on real Git boundaries (57bc20408)
- fix(cmru): complete procio adoption repair (30cd79c0c)
- fix(cmru): process each multiline severity boundary (54b9d3b75)
- fix(cmru): DinD sidecar preflight runs per project in the release scope (KI-182) (649f19234)

### Changed
- refactor(cmru): KI-141 part 7: retire assay-first-release, cmru-first-release and the first-release gate branch (84ee76933)
- cmru: KI-203/204 round-2 fix-forward (commit_generated byte-identical, the folded-notes resolution rule, references) (b85d22260)
- cmru: KI-203/204 review fixes (the real changelog layout and folded-notes conflict, commit_generated as the protected set, builder defaults, orchestration env) (9632a2239)
- cmru: file KI-203 (promotion refuses a clean merge when main touched the project) and KI-204 (tester-unified build-image.sh hand-run assumptions) (c25e06814)
- cmru: file KI-202 (every release takes the repo-wide GitHub Latest; installer reads one page) and KI-201 review notes (7f1d8118b)
- Defer estate-test-policy wheel installation (779e6730a)
- Pin tester-unified wheels and install bootctl (c0b52e4cd)
- cmru: P-core-13 design note records the round-2 fix-forward items F1-F8 (925f1bdb4)
- cmru: file KI-201 (wheel-publish glob from the tag prefix; dry run never checks it) (360109576)
- cmru(KI-141): independent-read fixes: pointer supersedes Constraint/Fix/Close-when, status row, like-for-like P2 numbers, KI-170 measurement pointer (ee993a6f1)
- cmru(KI-141): record the P2 heavy-last measurement (mean 304 s -> 170 s, kills 182 s -> 69 s) (6a9332c14)
- cmru(KI-141): pointer to the T3 ledger (KI-199, assay B562); part 6 follow_up_lane = assay-first-release-r2 (546373a81)
- Repair P6b integrated R0 contracts (7d8418727)
- Correct stale TLS Edge dependency level (1e0755b3b)
- Correct KI-187 evidence wording (059ddc133)
- Close KI-187 with registered gate evidence (cd00bae56)
- refactor(cmru): route config git probe through run_process (1c4cf1628)
- refactor(cmru): route release notes subprocess calls through run_process (aa644b595)
- refactor(cmru): route changelog subprocess calls through run_process (4a40b3cb8)
- refactor(cmru): route versions subprocess calls through run_process (4c6d64821)
- refactor(cmru): route version subprocess calls through run_process (41e251b2f)
- refactor(cmru): route git helpers through run_process (9872901d7)
- refactor(cmru): route delegated tools through run_process (08bc832e6)
- refactor(cmru): route doctor probes through run_process (fe5db2edc)
- cmru: R2 lane comment: current whole-source candidate count (review fix) (60cf7af07)
- cmru: record the measured fail-fast cost of the first-release R2 lane (KI backlog) (2f94a235d)
- config(cmru): enable candidate fail-fast on whole-source R2 lane (72450d211)

### Documentation
- docs(backlog): KI-205 item 10: cmru.toml may only use keys the deployed cmru knows ([runner] table removed) (58d57e7ed)
- docs(backlog): file KI-205 (P-core-06 review follow-ups: escaped PIDs, SystemExit(143) swallowed, test gaps, stale 0.3.0 prose) (04b4d8a28)
- docs(cmru): specify procio runner behavior and close KIs (6cbff8e7b)
- docs(cmru): P-core-13 design r1 fixes (probe row for wheel-build, review N2-N15) (a5c309752)
- docs(cmru): P-core-13 declared preflight design (KI-190, closes KI-183) (a9d4b3eba)
- docs(cmru): P7 note review r1 fixes; align D-178/D-179 binds (P-core-06 step 1) (44eceb424)
- docs(cmru): cut the P7 runner/procio design note to its decisions (P-core-06 step 1) (4eeb473fc)
- docs(cmru): KI-187 closure date and evidence paragraph; KI-180/KI-199 wording (review round 1) (ec2fd20fe)
- docs(cmru): file KI-188..KI-200 from the 2026-11-24 design review; close KI-187 (165f7712f)
- docs(cmru): preserve P7 holder warning format (7f381a2c7)
- docs(cmru): close P7 design after exact-head review (47e11f872)
- docs(cmru): close P7 procio implementation plan (36992832c)
- docs(cmru): design note for adopting cli_extended.procio and the per-step watchdog (KI-178 items 3-4) (892737526)
- docs(cmru): record P6b run_process slice (368bd0c7c)
- docs(cmru): record run_process migration follow-up (9cf2a0733)
- docs(cmru): KI-141 records the whole-source R2 claim shape (operator 2026-11-18) (afdc116bd)
- docs: propose shared line-stream renderer (8c0dbc4c8)
- docs(cmru): record KI-184 severity stream fix (c6cd32a82)
- docs(cmru): DinD preflight is per project in the release scope; KI-182 updated, KI-183 filed; label test (abb2fb07f)
- docs(cmru): DinD sidecar image preflight row, KI-182, KI-179 third and fourth instances (ee5e7f921)

### Testing
- test(cmru): cover process_run uncaptured path without optional keywords (acff93877)
- test(cmru): unmask drain bound and settle captured group (1ea0b8f9c)
- test(cmru): accept tester-unified's TU-XORR xorriso apt layer before the wheel COPY (08f0709ea)
- test(cmru): make pipe holder scan deterministic (KI-187) (afd992c6d)
- test(cmru): assert git probe environment without rendering values (28c9713f3)
- test(cmru): pin git helper capture mapping (7de6bf937)
- test(cmru): keep git auth seam patches scoped (2d164b2bd)
- test(cmru): pin run_process subprocess kwargs (fa3ec0130)
- test(cmru): cover plain lines before severity prefixes (d7350d7cd)
- test(cmru): cover multiline severity writes (e031c9fa5)
- test(cmru): run heavy R2 files last (019d5c0a6)
- test(cmru): one conftest neutral for the per-project DinD preflight; marker real_dind_release_preflight for its own tests (8dd34c0c6)
- test(cmru): stub the per-project DinD preflight in the three remaining scripted-git launcher test files (5d7eb6ff8)
- test(cmru): pin the DinD preflight's fetched-origin revision and moved config path; stub it in the behind-main launcher tests (67aaf2ca7)

<!-- cmru: pending release notes begin -->
- feat(cmru): adopt `cli-extended>=0.8.0` procio for bounded step-output draining, whole-group no-progress watchdogs, replacement streamed decoding and group-reaping captured probes; add optional `[runner]`/step timeout controls and preserve cleanup's D-178 contract (KI-178 items 3-4, KI-180, KI-186 as re-scoped, KI-188, KI-189 routing part). Adoption / Migration Notes: a step that prints nothing for 1800 s now fails (exit 1, naming the winning `steps.<name>.no_progress_timeout_seconds` or default source) where it used to run forever; set the key higher for a step that is legitimately quiet. Captured Git calls (`ls-remote`, `fetch`, the tag-delete `push`) now run in their own session without a controlling terminal, so an SSH passphrase or first-contact host-key prompt fails instead of asking (authenticate the agent or accept the host key beforehand). Malformed output bytes from a step become U+FFFD instead of failing a zero-exit step (D-179). SIGTERM or SIGHUP delivered to cmru during a captured call now ends cmru like a step (it becomes `SystemExit`); code that wraps cmru and catches `SystemExit` as a refusal should not swallow it. The cmru floor for cli-extended is now `>=0.8.0` (the first release with `procio`); the tester-unified image's fetch floor follows it.
- refactor(cmru): route four process seams through `run_process` (internal change; no action needed).
- refactor(cmru): route 19 version, changelog, release-note, and Git-scope process calls through `run_process` (P6b; internal change; no action needed).
- feat(cmru): the release preflight also verifies the DinD sidecar image (KI-182): for every project in the release scope whose own release config has a `[steps.*]` command with `--enable-docker` in its argv (cmru or not), `cmru release` and `cmru release --dry-run` add a `DinD sidecar image` row for `CMRU_TESTER_DIND_IMAGE` (label suffixed ` (<project>)` when the scope has several projects or the project is not cmru), with the cgroup probe's `--pull=never` contract (never pulled; Docker unavailable is `SKIPPED` on a dry-run and a failure on a release). The wheel-builder and probe rows stay cmru-release-only (KI-183). Adoption / Migration Notes: a release of a project whose gate uses `--enable-docker` now refuses at the dry-run when its DinD image is absent; `docker pull <digest>` first. A project with no `--enable-docker` step sees no new row and no docker call.
- fix(cmru): process every severity boundary in a multi-line `SeverityStream.write` call (KI-184).
- refactor(cmru): the R2 follow-up lane recorded in the release marker and snapshot is always `assay-first-release-r2`, and the first-release `assay-first-release`/`cmru-first-release` lanes, the `FIRST-RELEASE-R2` tracking id and the `_plan_gate` first-release branch are retired; a release with no stable tag now runs the ordinary `assay` gate (KI-141 parts 6-7; internal change, no action needed).

### Changed
- cmru R2 (`cmru-first-release-r2`): `candidate_fail_fast = true` removes per-candidate coverage and stops at the first failing test; measured 2026-11-18 on v1001 (21 candidates, two workers): mean 304 s per candidate against ~570 s without it (assay P1 of the R2 time-reduction program).
- cmru R2 (`cmru-first-release-r2`): the eight slowest install/e2e/image-integration test files now run last in both baseline and candidate collection, so a fail-fast kill reaches the fast unit files first without changing suite membership (assay P2 of the R2 time-reduction program; post-ordering cost not yet measured).
<!-- cmru: pending release notes end -->

## [7.4.0] - 2026-11-18
<!-- cmru: generated -->
<!-- cmru: source-end=56e29eda850a12699e530b23b1e16e227c104b97 -->

### Added
- feat(cmru): replace the KI-79 per-minor R2 waiver window by the standing release rule (KI-159) (2b2c38928)
- feat(fleetd): complete the cli-extended adoption (surface, skills, docs, release edge) (843628ed9)

### Fixed
- fix(cmru): drop the stale version-window requirement from SPEC, trim the superseded KI-159 text, remove a stray blank line (274dc4581)
- fix(cmru): versions resolve/init edit cmru.toml surgically and report every stale manifest pin in one run (KI-161, KI-176, KI-177) (7b3364a7b)
- fix(cmru): KI-178 keep an ignored SIGHUP ignored and start the step inside the reaping scope (4d9ecf912)
- fix(cmru): KI-178 poll-based output wait and SIGTERM/SIGHUP reaping of the step group (4b59e8740)
- fix(cmru): KI-178 bound the output drain after child exit and reap the step's process group (d21e1921b)
- fix(cmru): KI-175 refuse a dist_dir outside project_root at parse and before every removal (f582481c4)
- fix(cmru): align release image preflight with build env (953e3668e)
- fix(cmru): include image resolver in coverage targets (e7017dc74)
- fix(cmru): align release image preflight with build behavior (9a5d4ab93)
- fix(cmru): keep batch notes in unreleased changelog (629e478bb)
- fix(cmru): contain bundle staging directories (KI-169) (493ecc6a2)
- fix(cmru): preflight release build images before dispatch (KI-168) (848c83560)
- fix(cmru): identify the main worktree sync remedy (KI-157) (4d36980b8)
- fix(cmru): preserve exit code for large bootstrap refusal lists (KI-137) (54fe9d4cb)

### Changed
- refactor(cmru): close the step pipe in the except and else paths so no unreachable branch remains (3cace7977)
- backlog: subprocess readers that wait for pipe EOF can hang after the child exits (cmru KI-178, mdt-cockpit MDT-104, ciu CIU-220, nyxloom NL-83) (60709acce)
- mdt-cockpit: restore the ADVISORY labels cmru versions resolve dropped; test pins follow the refreshed record; pin 'now' in the cutoff test (d6ee98d5e)
- cmru backlog: KI-176 versions resolve cannot refresh '*' npm targets without a hand-edited package.json (bbc695ee0)
- cmru, tester-unified-rust: make the estate scan git-tracked and pass tester-gate bounds by environment (KI-172, KI-173, KI-174) (26d60e2cc)
- skills: refresh agent skills, drop fleetd-cli (fleetd ships its own), add skills-sync.sh with tests and mutants (squash of pi-skills-refresh-20261115 at b7354f626, rebuilt on current main because the branch carried an untrailered merge commit; content equals the reviewed three-dot diff) (6eeceb398)
- review(cmru backlog): KI-168 names the existing image checks and what they miss, KI-169 reproduced (bundle_dir only; gztar and client_dir fail earlier), KI-157 note wording (ec2a653a7)
- backlog(cmru): KI-168 release base-image preflight, KI-169 bundle_dir/client_dir '.' cleanup, KI-157 reproduced on 7.3.1 (842e94c15)

### Documentation
- docs: record the P9 merge hash (0e6e28f8b) for KI-79/KI-159; rename gate-provisional to release-gate in the bootstrap and testing-methodology docs (795324987)
- docs(cmru): RELEASE-TRANSACTIONS resource-observation table row names the standing rule and release-gate (9a5e1aba9)
- docs(cmru): KI-79 and KI-159 FIXED by the standing release rule, status rows, KI-179 second instance; changelog entry (52745f767)
- docs(cmru): standing release rule (R1+R3+review, R2 async) replaces the KI-79 window in SPEC, README, CONSUMERS, DESIGN-GUIDE, RELEASE-TRANSACTIONS, CHANGES (ffeb47c5f)
- docs(cmru): fix hashes and wording in the P4 backlog entries (KI-161/176/177/179/180); manifest refusal message says cmru does not rewrite them to get past it (2c0fb5935)
- docs(cmru): file KI-179 (abandon of a superseded candidate), KI-180 (KI-178 runner residuals), KI-181 (dist_dir ownership) (baf1cbee0)
- docs(cmru): KI-178 a SIGHUP ignored at start stays ignored; fix-commit hash (5e2a2bacc)
- docs(cmru): KI-178 correct the terminal and signal wording, fill fix-commit hashes, note KI-175 scope (ca0182e86)
- docs(cmru): record KI-168 review correction hash (779df3d9a)
- docs(cmru): correct KI-168 implementation hash (a3fa2ac81)
- docs(cmru): file dist directory escape finding (126b2170b)
- docs(cmru): close KI-150 by design on measured suite cost (76da63657)
- docs(cmru): close KI-126 and KI-162 on the naf equivalence build (3bc2c0b88)

### Testing
- test(cmru): cover the KI-175/KI-178 guards the gate found unexecuted; require project_root in the validator (7df77b732)
- test(cmru): KI-175 pin the removal helper's own project_root recheck (bf9abbbe8)
- test(cmru): cover invalid image resolver context (2e8c40afc)
- test(cmru): explain shell-expanded typed argv failures (KI-173) (f20d3ae56)
- test(cmru): pin bundle keep entry contract (b5ea0b0d5)

<!-- cmru: pending release notes begin -->
- feat(cmru): replace the KI-79 per-minor R2 waiver window by the standing release rule (KI-79, KI-159; operator decision 2026-11-18: a release needs R1 full branch coverage, R3 canary and an independent review, and R2 runs asynchronously). The gate lane `gate-provisional` is renamed `release-gate` (no alias), no release version is refused for its number any more, and the `KI-79 waiver window` row of `cmru release --dry-run` is gone. Adoption / Migration Notes: change a consumer `cmru.toml` `[steps.run-tests]` command from `run-gate gate-provisional` to `run-gate release-gate` and rename the lane in its `run-gate.toml`; the `--postpone-mutation KI-79` flag, the tracking id `KI-79`, the marker `.assay/mutation-postponed-cmru.json` and the snapshot manifest (`schema_version` 4, `state: "provisional"`, `deferred_lanes`) keep their names and shapes, so retained evidence stays readable; the marker's `reason` text changed. R2 stays owed on the latest release (ledger KI-141).
- fix(cmru): the then-current `cmru versions resolve` and `cmru versions init` verbs edit `cmru.toml` as text, changing only the `resolved` values and the target tables they own (KI-161, KI-177), and report every manifest-contradicting target in one run with the exact `package.json` edit (KI-176). Adoption / Migration Notes: comments, blank-line runs, multi-line values, key order and line endings of `cmru.toml` now survive a resolve or init byte for byte, and a new table is inserted after the last `[versions...]` block instead of being hoisted; a target written as an inline table, a dotted key, a multi-line value or a duplicated header makes the command refuse before writing, naming the table and the edit to make by hand. `resolve`, `resolve --dry-run` and the former `check` verb now list all targets whose resolved version the committed manifest does not allow (target, resolved version, manifest requirement, `package.json` edit) and exit non-zero without writing; cmru does not rewrite `package.json` to get past this refusal.
- fix(cmru): refuse a bundle `dist_dir` that is not a strict descendant of `project_root` at parse time and again before every recursive removal (KI-175). Adoption / Migration Notes: a `bundle.toml` whose `dist_dir` is `"."`, `".."`, an absolute path outside the project, or a symlink leaving it now fails with an error naming `dist_dir`, the resolved path and `project_root` instead of deleting that directory; keep the default `dist` or any subdirectory of the project.
- fix(cmru): stop a release step hanging when its child exits but a grandchild keeps the output pipe open, and reap the whole process group on interrupt (KI-178 items 1 and 2; the no-progress watchdog and the shared helper stay open). Adoption / Migration Notes: after a child exits, cmru drains its output for at most 2 s, then continues with the child's own exit code and prints one `[WARN]` naming the pids still holding the pipe; steps now run in their own session and process group, so they have no controlling terminal (plain reads on the inherited standard input still work, but anything that opens `/dev/tty`, such as sudo, ssh or git prompts, now fails with ENXIO), and Ctrl-C, SIGTERM or SIGHUP on cmru ends the whole step tree (SIGKILL of cmru itself cannot be caught and still orphans it; a SIGHUP that was ignored when cmru started, e.g. by `nohup`, stays ignored and the step runs on). The output wait is poll-based, so it works for descriptors numbered 1024 and above.
- test(cmru): explain shell-expanded values for typed options in estate argv failures (KI-173).
- test(cmru): cover unsupported image resolver context for the coverage floor (KI-168).
- fix(cmru): reject bundle staging paths that can escape or overlap dist_dir (KI-169).
- fix(cmru): match release image preflight to the build environment and bound builder pulls (KI-168).
- fix(cmru): identify the linked worktree that owns local main and give its fast-forward command (KI-157).
- docs(cmru): close the temporary-repository optimization by design on measured suite cost (KI-150).
- fix(cmru): keep large bootstrap source-refusal lists from masking exit 2 with SIGPIPE (KI-137).
<!-- cmru: pending release notes end -->

## [7.3.1] - 2026-11-14
<!-- cmru: generated -->
<!-- cmru: source-end=012754056303b86a00a9d08f627bc72cf611528a -->

### Added
- feat(fleetd): scaffold the stdlib campaign planner project (0ac933d68)

### Fixed
- fix(cmru): close bundle archive cleanup and inventory gaps (d6cd7fb54)
- fix(cmru): require explicit keeps for all toml outputs (0cfb6fdcc)
- fix(cmru): identify copy source symlinks (2d887014b)
- fix(cmru): match archive filters to bundle-relative keeps (f3f95baf8)
- fix(cmru): handle suffix exclusions during bundle validation (1098d4893)
- fix(cmru): preserve missing bundle source errors (419bb197e)
- fix(cmru): enforce bundle output policies (f2b56b127)
- fix(cmru): align release evidence with Assay retention (64c11504c)

### Changed
- test+backlog(cmru): pin suffix-named directory symlink skip; KI-167 names the .env/.env.* prefix class (2a7bca868)
- backlog(cmru): correct KI-162..165 after review (vendor only downloads wheels, filter sites, manifest tag duplication reproduces, version fallback must be composed, default archive format, SOURCE_DATE_EPOCH ordering) (7b5bd0f40)
- backlog(cmru): file KI-162..165 from the naf bundle-build canary (hard excludes, untagged version, retained staged tree, smaller gaps) (3f4c9fdfc)
- backlog(cmru): correct KI-161 after review (init also affected, blank-line collapse is value-changing, comment above the next table is lost too) (1f20a18ae)
- backlog(cmru): file KI-161, versions resolve drops comments in the [versions] region of cmru.toml (c8c014630)
- Close reviewer coverage gaps (673c6b8e8)
- Allow verified multi-stage tester base builds (22307b227)
- cmru: include tester-base KSM source in fixtures (78049dee9)
- Add CIU KSM preload to ephemeral Run-Gate lanes (fe428ce6e)

### Documentation
- docs(cmru): close bundle fix round 2 findings (fbc60b923)
- docs(cmru): document bundle build safety rules (3f4027bea)

### Testing
- test(cmru): cover invalid manifest inventories (996783bca)
- test(cmru): cover wheel tree outcomes across variants (6be3d8f0c)
- test(cmru): fix bundle round two fixtures (d43a84e3f)
- test(cmru): cover bundle round two review findings (98348e111)
- test(cmru): pin bundle keep exactness, no-manifest stage validation and non-xztar filtering (a82ef909c)
- test(cmru): update pyproject exclusion contract (dcbe03e1c)
- test(cmru): require explicit keep for client pyproject (ccd496cc8)
- test(cmru): cover resolved exclude paths (522d291fe)
- test(cmru): cover bundle policy rejection paths (5dcfac4d5)
- test(cmru): reproduce bundle source symlink escape (b082ac253)
- test(cmru): reproduce bundle-build defects (74a58f3cf)

<!-- cmru: pending release notes begin -->
- fix(cmru): retain only Assay evidence present in the project tree (KI-160).
- fix(cmru): include tester-base's KSM source in generated project fixtures.
- fix(cmru): align bundle copy, archive, and manifest exclusions; derive dev versions, clean staged trees, and canonicalize manifest tags (KI-162..165).
- fix(cmru): refuse bundle source symlinks that could dereference outside the selected tree (KI-166).
- fix(cmru): remove both bundle and wheel staging trees after success, deduplicate skipped-path warnings, and check manifest membership immediately before archiving (KI-164).
- fix(cmru): harden bundle secret classes with case-insensitive suffixes, protected `.env` / `.env.*` names, and additive exact credential names (KI-167).
- fix(cmru): refuse bundle staging paths that resolve through symlinks or contain Git-tracked or Git-administrative content (KI-181).

### Changed
- Bundle builds no longer implicitly keep `pyproject.toml`; add `keep = ["pyproject.toml"]` under `[archive]` when that exact bundle-relative file is needed.
- Bundle secret classes now match case-insensitively; use exact, case-sensitive `[archive].keep` entries for reviewed public exceptions and `[archive].extra_secret_names` to extend protected credential basenames.
- Hash both tester-base build inputs when checking the local base image identity.
<!-- cmru: pending release notes end -->

## [7.3.0] - 2026-11-12
<!-- cmru: generated -->
<!-- cmru: source-end=a60ac4e7e4f0dd1011b8002f051742bedd173725 -->

### Added
- feat(cmru): per-interpreter bundle builder, bundle-build handler (KI-126) (4bc610347)
- feat(run-gate): enable relaxed io_sync on measured environments (aed77bf92)

### Fixed
- fix(cmru): extend KI-79 postponement through 7.3.x (8217d7bff)
- fix(cmru): repair R2 mutation campaign lane (152ba5c9a)
- fix(cmru): preserve runner prefix validation order (1f8afe2ca)
- fix(cmru): bundle-build takes --name (like bundle-manifest); cmru bans --project in help (test_help_lists_every_public_option) (bca7922f0)
- fix(cmru): bundle-build keeps sibling variant archives, maps find_links into the runner, validates archive name first (KI-126 review) (43b86ffe8)
- fix(cmru): accept PYTHON_VERSION=X.Y build_arg for bundle-build (KI-126, found reading naf's cmru.toml) (48d669108)
- fix(docs): complete host and key scrub in persisted evidence (176e5ad15)
- fix(cmru): keep backlog issue identifiers unique after upstream merge (016dda216)
- fix(docs): complete host and key scrub in persisted evidence (35a98f69a)
- fix(cmru): restore baseline range guard and resolve review findings (853a24939)
- fix(docs): scrub evidence paths and reconcile persistence inventory (6cb74ce43)

### Changed
- Reconcile audit backlogs with fresh main (1588a61ec)
- Reconcile CMRU backlog with fresh main (4bd9abe53)
- Renumber CMRU backlog items in filing6 (ac16753b2)
- Scope pytest 9.2 filesystem syscall fakes (0d9de342f)
- persist-docs: finish fingerprint placeholder scrub (d427fbe00)
- Restore Assay effective-base documentation and guards (04ce3b6d5)
- backlog: file naf-reported gaps (assay R2 test selection, run-gate stack prerequisites, cmru floating image tags) (1300ae206)
- cmru: clarify aggregate and T3 baseline comments (1dc4ec9c8)
- cmru: add T1 R0-R1 lane (51c242499)
- cmru: normalize R2 docs assertion (d285bdec6)
- cmru: align R2 docs oracle with current contract (0d3f40bff)
- cmru: align docs oracle with Assay lane (0de49ae87)
- cmru: align baseline diagnostic oracle (b4ac9b661)
- cmru: retain baseline origin diagnostic (42b5f92e1)
- cmru: install source Assay for survivor checks (0e75803f9)
- cmru: add explicit T3 R2 lane (9e6210f43)
- cmru: run changelog preflight before release gates (a36f74add)
- cmru: fix retired-lane test expectations (da2277f65)
- cmru: retire duplicate coverage and canary lanes (a5a6b66dd)
- cmru: make the R2 baseline an explicit input (0ffd33701)
- cmru: use whole-target judgment for main lane (8e0d0ce08)
- cmru: rewrite KI-141 T3 R2 obligation (3f098a053)

### Documentation
- docs(cmru): separate KI-141 follow-up from source (4e7746b28)
- docs(cmru): retain the KI-141 source link (51ce6c8cb)
- docs(cmru): name the Assay package-dir contract (816d6583d)
- docs(cmru): align KI-126 CLI and bundle cleanup contract (71dcef9cc)
- docs(cmru): close R2 blockers in backlog (3cb6d2713)
- docs(cmru): fix bundle spec anchor (f23ecf077)
- docs: file 2026-11-12 backlog findings (5f46ef553)
- docs(backlog): file search and readback evidence gaps (b4cbf0a7c)
- docs(backlog): fix review findings for backlog filing (54fead686)
- docs(backlog): file backlog-filing2 items (f59972d13)
- docs: bind copied evidence links to retained files (5a7d2f6c6)
- docs: finish copied-document host scrub (9b6378432)
- docs(backlog): file NL-57..59, KI-146..147, RG-256..259, NC-29..30, B523 (ea774a73d)
- docs: persist release designs and cited evidence (e1d5fb29c)
- docs(rust): persist Rust methodology and work packages (670b6d9ec)

### Testing
- test(cmru): pin candidate resource advisories (8f07eaf34)
- test(cmru): check the rendered R2 design anchor (9e998e014)
- test(cmru): align R2 timeout cross-checks (102853943)
- test(cmru): isolate R2 mutation preflight fixtures (10d9d67b5)
- test(cmru): bind review rationale checks to handler routes (dbc750635)
- test(cmru): guard handler review rationales against unknown options (066b36c2d)
- test(cmru): exercise R2 resource control evidence (3e1df2de2)
- test(cmru): bind sibling Assay resume history (a25c26537)
- test(cmru): cover bundle preflight branches (a2702777b)
- test(cmru): assert bundle preflight preserves prior outputs (214f622fd)
- test(cmru): pin head-tag exclusion in baseline helper (d36ef0d9f)
- test(cmru): pin explicit baseline tag identity (9558714e8)
- test(cmru): isolate head-tag baseline refusal (b14e1a2fc)

<!-- cmru: pending release notes begin -->
### Changed

- KI-126: per-interpreter bundle builder. `bundle.toml` gains optional `[vendor]` (cross-ABI `pip download --only-binary`),
  `[stage]` (one command between copy and archive), `[exec]` (runner prefix for those two commands only, container/root
  taken from named environment variables) and `[manifest]` (installer manifest written last); `archive.name_template` may
  carry one `{variant}` field. `run_bundle(config_path, *, variant=None, ...)` takes the declared `VariantConfig`
  (`build_arg` = interpreter version). New `cmru handler bundle-build --bundle-config --cmru-config --name [--variant]`
  loops the project's variants. Inert without the new tables: the legacy archive is byte-identical.

- Filed KI-145, the CMRU-NATIVE Rust dependency lifecycle for assay Rust work package R-5: crates.io freshness source, cargo lock writer, stable-toolchain/cargo-tool co-update, image-cache/lock tripwire, and advisories. The binding model uses the sibling `tester-unified-rust` image with `cargo fetch --locked`; dependencies are not vendored in Git.

### Testing

- R2 regressions cover Assay's `assay-process-tree/2` fixture, tuple-returning resource-limit evidence, repo-local sibling package roots, safe refusal of outside and symlinked roots, and pre-install dirty-source detection (KI-153–KI-155).
- The R2 timeout oracle requires the registered `mutation` and `r2` lanes to allow an 1800-second control based on the 368-, 752-, and 825-second rehearsal measurements.

### Documentation

- README, SPEC, DESIGN-GUIDE, CONSUMERS, and CONTRIBUTING now describe R2's timeout basis, schema-6 resource advisories, and safe Assay sibling-package source binding (KI-153–KI-155).

### Fixed

- R2 preflight fixtures match Assay's process-tree wire format; package discovery and Git cleanliness checks cover declared sibling roots and named `package-dir` mappings; tuple resource-limit advisories are retained in schema-6 evidence (KI-153–KI-155).
- The registered R2 and retained mutation controls use an 1800-second ceiling, 2.18 times the longest control measured in the 2026-11-12 rehearsal.
<!-- cmru: pending release notes end -->

## [7.2.5] - 2026-11-09
<!-- cmru: generated -->
<!-- cmru: source-end=8cd845b57c29cf85b1e9b69406853f7e7ff0ddb3 -->

### Fixed
- fix(cmru): close full assay coverage gaps (4a103229d)
- fix(cmru): resolve checksum opener at call time (KI-144) (b855c61af)
- fix(cmru): guard pre-scope cleanup and retry sidecars (6a27f3e02)
- fix(cmru): prepare external versions before tag preflight (d4654148c)

### Documentation
- docs(cmru): record KI-144 gate regression (c7194061c)
- docs(cmru): record KI-143 and KI-144 closeout (1c20df608)
- docs(cmru): close KI-142 and document KI-143 recovery (e976a6545)
- docs(cmru): bind self-release oracle and refresh backlog refs (e0638a53f)
- docs(cmru): record KI-138 through KI-140 dispositions (843a4fde5)
- docs(cmru): correct R2 evidence and forward the release guidance (298e281e9)
- docs(cmru): file KI-138..KI-141 (s13 survivors, closeout wording, self-release recipe, R2 tracking) (6d102c66d)

### Testing
- test(cmru): restore origin query refusal regression (da6c3a06b)
- test(cmru): close cleanup docs gate edge cases (e349d1bf3)
- test(cmru): close R2 shard s13 survivors (KI-138) (c29fd5cfb)

<!-- cmru: pending release notes begin -->
### Testing
- `tests/test_r2_survivors_s13.py` kills the three surviving `python:compare-swap` mutants from R2 shard s13: workspace-record identity comparison, the five-versus-six touched-file summary boundary, and absent-versus-successful abort-result classification (KI-138).
- Real bare-origin release regressions cover external-version prepare ordering, already-tagged target refusal before build/publish, and the failed-before-scope abandon refusal; reordering prepare after the external tag check makes the release regression fail (KI-142, KI-143).
- The docs-sync oracle executes the pre-scope cleanup recipe against temporary bare origins, covering a safe candidate, an outside path, a branch mismatch, dirty worktree state, an origin candidate branch or release tag, and an origin query error. The checksum-sidecar tests cover transient retry, backoff, immediate permanent failures, digest validation, and final error preservation (KI-143, KI-144).
- The 7.2.5 release-gate regression preserves existing `urllib.request.urlopen` monkeypatches by resolving the module attribute when each checksum read runs, and checks that plain `OSError` failures do not retry or sleep (KI-144).

### Documentation
- `docs/RELEASE-TRANSACTIONS.md`, "Releasing cmru itself", now gives the fresh-wheel recipe for a bootstrap-check self-release: exact merge-head build, non-editable `#sha256=` direct-URL install, explicit 7.2.x `--set-version`, `RUN_GATE_PROFILE=off`, separate `EXIT=` evidence, and supported candidate abandonment after a failure (KI-140).
- README, SPEC, DESIGN-GUIDE, CONSUMERS, and release-transaction recovery docs explain external-version prepare ordering. CONSUMERS gives a fail-closed local cleanup recipe for a pre-scope candidate that `cmru abandon` cannot classify; when scope exists, the supported `cmru abandon` flow removes the recorded origin candidate branch after rechecking it (KI-142, KI-143).
- README, SPEC, DESIGN-GUIDE, and CONSUMERS describe the bounded retry policy for GitHub checksum-sidecar reads and the immediate refusal for permanent HTTP and digest errors (KI-144).

### Fixed
- A real release now runs the external version's prepare step in the candidate before reading `cmru.vars`; the already-tagged target is still refused before build, push, gates, or publish (KI-142).
- GitHub checksum-sidecar reads now retry transient URL errors, timeouts, HTTP 429, and HTTP 5xx up to three attempts with 2-second and 5-second delays; other 4xx responses and invalid digests fail immediately (KI-144).
<!-- cmru: pending release notes end -->

## [7.2.4] - 2026-11-08
<!-- cmru: generated -->
<!-- cmru: source-end=73218241f0bd64cf4e39d2605589f999f5ecb8e2 -->

### Added
- feat(topos): publish observe endpoint record (c6b715a28)
- feat(cgprofile): publish and consume host endpoints (3fafa98a0)
- feat(augeaswrap): add standalone endpoint publisher (8754cacb0)
- feat(tester-unified): install Augeas tools for augeaswrap (5e186258b)

### Fixed
- fix(cmru): classify changelog merges by parent count (45464e1e1)
- fix(cmru): derive bootstrap Run-Gate version once (62b34d8f5)
- fix(topos): review fixes for E2 (B1 generator exemption, B2 hash-pinned augeaswrap wheel kept out of the lock, N1-N6) (c255891ac)
- fix(cmru): omit merge commits from changelog history (0bc1215f0)
- fix(cmru): bootstrap first-release changelog structure (2fb055abe)
- fix(cmru): compare tagged changelog sections from their prior tag (KI-131) (8ee8776b6)
- fix(cmru): refuse already-tagged release targets (KI-130) (84a837fc0)
- fix(tester-unified): whitelist augeaswrap/pyproject.toml in the root .dockerignore (4fbcf6be0)

### Changed
- refactor: point the estate at cgprofile (cmru, tester-unified, run-gate, mdt-cockpit, rigor-record, assay, ciu, root files) (246b30136)
- cmru: align the bootstrap doc levels and the estate-levels test with topos depending on cli-extended (2ce453d39)
- cmru orchestration image override: behavioural test through load_forge_config, docs/sample/template follow (review findings) (087d6899f)
- cmru orchestration: tester image selectable per release via CMRU_TESTER_UNIFIED_IMAGE (default tester-unified:local) (417abd3a7)

### Documentation
- docs(cmru): file KI-133..KI-137 (s4 survivors, s4 budget_exceeded candidate, s12 result, portable shard export/import, SIGPIPE race in the source-binding refusal) (24cff6068)
- docs(cmru): document release history friction fixes (62cd4f0db)
- docs(cmru): defer changelog structural lint as KI-132 (8e9c5ab9d)

### Testing
- test(cmru): cover non-release section headings (cc15b8f0a)
- test(cmru): close KI-130 and first-release coverage gaps (db916eed8)

<!-- cmru: pending release notes begin -->
### Fixed
- `cmru release` refuses an already-tagged target version before prepare, gate planning, or changelog generation, names the existing tag, and directs the operator to advance the project's release coordinate (KI-130).
- A generated section whose version is already tagged is compared from the nearest preceding project tag, so CMRU's own lines are no longer reported as hand edits (KI-131).
- Generated history omits merge commits (commits with more than one parent), regardless of subject; the hand-edit comparison identifies historical merge lines by parent count without rewriting old sections.

### Changed
- A project's first release now receives the canonical `## [Unreleased]` heading and `<!-- cmru: release history -->` marker with its first generated section; duplicate or ambiguous structure still refuses.
- `docs/BOOTSTRAP-FROM-ZERO.md` derives `RUN_GATE_VERSION` once from a `run-gate-v*` tag with an explicit stable `CHANGES.md` fallback, and every release use names that variable.

### Documentation
- README, SPEC, DESIGN-GUIDE, CONSUMERS, and the bootstrap procedure now document the release-history structure, merge omission, tagged-target refusal, and tagged-section comparison.
- The optional read-only structural lint is deferred as KI-132.
<!-- cmru: pending release notes end -->

## [7.2.3] - 2026-11-07
<!-- cmru: generated -->
<!-- cmru: source-end=63d38845b3205141aa619556a94621579b492944 -->

### Fixed
- fix(tester-unified): wait for wheel identity parser (b3ace5dc1)
- fix(cmru): close first-release gate findings (0e2b0ad23)
- fix(cmru): close 7.2.2 R2 shard s1 survivors (ef293876b)
- fix: retirement review round 1 (run-gate CHANGES names the new default host image; gate-image tests guard both the retired and the successor MDT image) (675449f58)
- fix(run-gate): exec-mode docs and refusals (RG-165, RG-166); cmru KI-126 triage plan (d2a7ff436)

### Changed
- chore: retire modern-debian-tools-python-debug; mdt-cockpit is its successor (2015c4e00)
- Merge branch 'rg-167-168-20261105' (1f9b9f829)
- Merge main into rg-167-168-20261105 (dfdc75226)
- Merge main into rg-167-168-20261105 (3399c6dcc)

### Documentation
- docs: sync bootstrap procedure with Run-Gate 25.2.1 (e82c13aa0)

### Testing
- test(cmru): close shard s1 review findings (3bd4a0fcd)

## [7.2.2] - 2026-11-05
<!-- cmru: generated -->
<!-- cmru: source-end=fc596963b611bad5dc6b7c428fbb00b8a401e7f0 -->

### Added
- feat(assay): R2 lanes declare jobs_max and run-gate jobs=auto (assay-jobs audit) (fe53428a8)
- feat(cmru): body handlers publish the rigor record (appendix + <prefix>-v<V>-rigor.json), rigor C-2 (25ec3b93c)
- feat(cmru): version.exclude_paths + always-ignored rigor/ paths (KI-118, rigor C-3) and optional release.record_step (rigor C-1); KI-120 superseded (5b12d429e)
- feat(cmru): Docker Hub request economy for versions resolve (KI-121) (5291c7c2e)

### Fixed
- fix(pwmcp): review fixes: instance deploy/rollback via get.py update --scope user, skew FAIL on major.minor only, platform limit, refuse reinstall of current, unreachable reason; cmru KI-127, PWMCP-36 (17a631297)
- fix(cmru): hub-economy review fixes (KI-121): merged-candidate early stop, resume reuse limits, dry-run no resume, retry-bound docs (9f4ca48b7)
- fix(cmru): bootstrap doc level table lists rigor-record at L1; first-release R2 test expects jobs_max=2 (732265ed7)
- fix(cmru): rigor C-2 fails closed on GitHub immutable releases before any write or asset delete (3aca74e64)
- fix(cmru): rigor kwargs only passed when a record exists (unchanged call shape) (5107a578e)
- fix(cmru): rigor C-1/C-3 review of the first gate run (VersionSpec field order, assay targets, test expectation) (cb7769436)

### Changed
- backlog: renumber cmru KI-127 -> KI-128 (id collision with get-py entry) (725a78596)
- backlog: cmru KI-127 docker credential store for versions resolve (found in netcup-api-filter@68ea380) (9d3443d4b)
- merge main; renumber client-version backlog to PWMCP-37/38/39; fold in operator PWMCP-34 (wire protocol docs, gateway rejection bodies, network reach) (570db5368)
- backlog: cmru KI-126 per-interpreter bundle builder; run-gate RG-165/RG-166 exec-mode docs (c70641b6f)
- Merge branch 'cmru-hub-economy-20261105' (a985f22b9)
- Merge branch 'rigor-c2-20261105' (b9a8773e2)

### Documentation
- docs(cmru): list test-policy in the bootstrap project-order block; name the doc in the failure message (75ba154c0)

### Testing
- test(cmru): exit-code inventory includes RATE_LIMITED (KI-121) (7a525c61c)

<!-- cmru: pending release notes begin -->
- `docs/BOOTSTRAP-FROM-ZERO.md`'s `project-order` block lists `test-policy` (L0), registered in `cmru.orchestration.toml`
  by the flakehunt merge; its absence failed `test_the_bootstrap_doc_order_agrees_with_the_graph` in the 7.2.2 release gate.
  The test's failure message now names the doc and the `cmru dependencies` LEVELS section to copy, and the guide says
  that source-only registered projects still belong in the table.

- `docs/BOOTSTRAP-FROM-ZERO.md` names the current Run-Gate release (25.1.1) in its build, retained-wheel and release
  commands; the 25.0.2 pin had gone stale after the Run-Gate 25.1.1 release and failed
  `test_the_release_commands_follow_the_declared_graph_and_one_set_of_versions` in the release gate.

- `[project.version].exclude_paths` (KI-118, rigor C-3): project-relative subtrees or git globs that never count as project changes
  or generated-note entries; the project's own `rigor/` directory and `RIGOR.md` are always ignored, so record commits never
  schedule a release. New config error for an exclude that covers an explicit `paths` entry.
- `[project.release].record_step` (rigor C-1, optional, inert when absent): a declared step that runs after the build and before
  `push` with protected `CMRU_BUILD_INVENTORY`, `CMRU_GATE_EVIDENCE_DIR`, `CMRU_RECORD_OUT`; it may write only `record.json`
  (64 KiB) and `release-body.md` (8 KiB); the push step receives `CMRU_RECORD_JSON` / `CMRU_RECORD_BODY`. Failure is a
  pre-publication failure (tag rolled back, resumable). KI-120 (`cmru rigor`) is superseded by this design.
- Rigor C-2 (inert without a record step): `wheel-publish`, `tarball-publish` and `oci-image-release` append the record step's
  `release-body.md` under `## Rigor at publication` and upload `record.json` as `<prefix>-v<V>-rigor.json` plus `.sha256`
  (read back from the release asset list). `oci-image-release` gains exactly this one asset-and-sidecar exception to "uploads no
  asset". `release --dry-run` prints the appendix placeholder. New module `cmru/rigor_publish.py`.
  The body-only path fails closed on GitHub immutable releases (assets cannot change after publication): it refuses before
  any write when the repository setting is enabled, and before any asset delete when the release reports `immutable`.
  Draft-first publication (attach, then publish) is not implemented; the remaining delete-then-upload window on a
  non-immutable repository is documented, not closed.
- `cmru versions resolve|check` (KI-121): a single-source OCI target examines tags newest-first and stops at the first
  age-eligible one instead of fetching every matching tag's manifests; a registry HTTP 429 is retried when `Retry-After` is
  short, otherwise exits with the new code 5 (rate limited) naming the `ratelimit-*` headers; `resolve` saves finished targets
  to a user-cache resume file and a rerun continues from them (not rolling-tag targets or soon-expiring overrides; never from
  `--dry-run`). The 429 retry bound is per request, not per run, and Docker Hub sends no `Retry-After`. The newest-first stop
  needs the merged candidate of a version group to be age-eligible. Details in `docs/CONSUMERS.md`.

- `tools/local_baseline_facts.py` + `docs/CONSUMERS.md`: how to start the `mutation` lane outside a release (builds `CMRU_ASSAY_BASELINE_FACTS`
  from local `cmru-v*` tags; the R1 pin must equal the selected tag).
- fix(cmru): close the 56 surviving R2 s1 mutants (KI-129), require complete Run-Gate identity evidence, add hand-discriminating regression oracles, and omit the unmeasurable package initializer from first-release Assay targets.
- test(cmru): read the estate import oracle's sibling consumer from the judged Git commit so shared COW overlays cannot supply stale source bytes.
- fix(cmru): keep the strict first-release whole-target coverage lane measurable by importing the tool dependency type at runtime.
<!-- cmru: pending release notes end -->

## [7.2.1] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=68890590ac7f2581da3aa407552b3245ddf922b8 -->

### Fixed
- fix(cmru): KI-117 scope the GHCR wildcard to this repository's packages, refuse outside a repo (066122c56)
- fix(cmru): KI-117 repo template no longer ships the ghcr_packages wildcard (fdce6180f)
- fix(cmru): KI-117 refuse cleanup.ghcr_packages wildcard; file KI-118..KI-120 (V2-V4) (02aef3bff)

### Changed
- Merge branch 'fix-cmru-4-20261105' (e5674890d)
- cmru: document and script starting the mutation lane outside a release (f87173a0d)

### Documentation
- docs(cmru): close shipped backlog entries against 6.2.0 (KI-58/59/68/74/75/78/80/81/82/84), document cleanup grammars (KI-105) and digest-pin refresh (KI-60) (ce8fc4257)

### Testing
- test(cmru): dependency levels after cgprofile's cli-extended edge; bootstrap doc names run-gate 25.0.0 (090d30d87)

<!-- cmru: pending release notes begin -->
- `tools/local_baseline_facts.py` + `docs/CONSUMERS.md`: how to start the `mutation` lane outside a release (builds `CMRU_ASSAY_BASELINE_FACTS`
  from local `cmru-v*` tags; the R1 pin must equal the selected tag).

                                                                                       
                                                                                      
                                                                                        
                                                                                       
                                                                              

                                                                                          
                                                                                             
                                                                                               
                                                                                             
                                                                                              
                                                                                        
                                                                                     
                                                

                                                                                      
                                                                                      
                                                                                                  
                                                                                                
                                                                                              
                                         

                                                                                              
                                                                                            
                                                                                            
                                             

                                          
### Documentation
- docs: `cleanup --policy` and `cleanup --remove-assets` selection grammars are contrasted in `docs/CONSUMERS.md` and the README; `max_age_days` is `--policy`-only (KI-105).
- docs: a reproducible refresh procedure for digest-pinned probe and DinD images in `docs/CONSUMERS.md` (KI-60).
- docs: backlog entries KI-58, KI-59, KI-68, KI-74, KI-75, KI-78, KI-80, KI-81, KI-82, KI-84 are closed against the 6.2.0 release notes.
- fix: `cleanup.ghcr_packages = ["*"]` listed every GHCR package of the account and could delete versions of other repositories' images. It now resolves only to packages linked to the configured repository (and only when a project publishes an `oci-image`), and is refused with an actionable error outside the repository; explicit names always work (KI-117). Backlog KI-118 (`exclude_paths`), KI-119 (cross-repository pins), KI-120 (`cmru rigor`) filed.
<!-- cmru: pending release notes end -->

## [7.2.0] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=27cbf539a477e7f1013ea94da82d36c5db635379 -->

### Added
- feat(cmru): tarball-publish --variant publishes a multi-variant release all-or-nothing (KI-115); tls-edge uses it (489bdb8c8)
- feat(tls-edge): installer packaging - bundled ciu wheels per interpreter, stable stack root, wizard, adapter; file CIU-163 and KI-115 (c247cc5cb)
- feat(cmru): installer render/check verbs, stable_dir, stub_launchers, self-copy and wizard questions (CMRU-INST62) (f20d8f3ba)

### Fixed
- fix(cmru): extend the KI-79 R2-postponement window to the 7.2 patch line (operator decision 2026-11-04) (4b54852bb)
- fix(cmru): keep GHCR wrong-visibility confirmation a hard failure; in-process tee flush tests (ec1578562)
- fix(cmru): fixture-closure scan resolves every repo-root spelling and guards per function (KI-88) (1c679ba40)
- fix(cmru): dependency preflight checks nested wheel pyprojects declared in project.wheel_pyprojects (KI-83) (4906ed249)
- fix(cmru): scale mutation candidate timeout from the control duration and keep the control's full output (KI-106, KI-87) (60eb2bc13)
- fix(cmru): tee flush restore, KI-55 backup re-push, KI-56 build_step push, KI-102 dry-run resume tip, KI-103 GHCR warn, KI-67 launcher path order (3e8b4712f)
- fix(worktree): refuse workspace removal when a mount sits under the checkout (WT-OW-01) (b59dbf12d)
- fix(tester-unified,wheel-builder,cmru): TB-07, TB-08, TB-10, TB-11, TB-12 (88c851870)

### Changed
- Merge branch 'fix-cmruki115-20261104c' (5979e3e3c)
- Merge branch 'fix-ciu-20261104c' (046484860)
- cmru: renumber the tee-flush backlog entry to KI-116 (KI-115 is the multi-variant publishing entry) (d218c63cf)
- Merge branch 'fix-cmru-1-20261104' (67d136c62)
- Merge branch 'fix-cmru-3-20261104' (7c53e62e3)
- Merge branch 'backlog-platform-20261104' (e69a27940)
- Merge branch 'finish-cmru-1-20261104' (77a973875)
- cmru backlog: build_contexts option, tester-gate owner overlay (KI-113, KI-114) (2986930ea)

### Documentation
- docs(cmru): CHANGES lines and backlog status for KI-106, KI-87, KI-88, KI-83, KI-57 (ee86c2fc3)
- docs(cmru): close KI-55, KI-56, KI-67 (launcher), KI-102, KI-103; file KI-115 (tee flush) (fb749d388)
- docs(cmru): rebase CMRU-INST62 installer features onto main, file KI-112, regenerate the surface (a136afaa7)
- docs(cmru): CMRU-INST62 report with per-feature evidence, plants and gate verdict (e04fbadbc)

### Testing
- test(cmru): ciu is level 1 now that it consumes the cli-extended wheel; bootstrap level view follows (27cbf539a)
- test(cmru): cover keystone existing-only without a pointer and the two-stream tee flush branch; estate argv test accepts the cli-extended built-ins help/version (b52c7ba15)
- test(cmru): refresh stale tls-edge bundle tests for the instance installer (switch off wizard/stable-dir/adapter in the generic bundle test; builder helper name) (812d06cc1)
- test: late-mount tests for the worktree library and a cmru adapter mount-refusal test (bdebd15f6)
- test(cmru): end-to-end merge-promote for multi-project and nested-project paths (KI-57) (3633db417)

<!-- cmru: pending release notes begin -->
### Fixed
- fix(cmru): extend the KI-79 mutation-postponement window through the 7.3 patch line (`>= 7.3.0`, `< 7.4.0`) by operator decision 2026-11-12; 7.4.0 remains refused and the whole-source R2 campaign is owed asynchronously at T3 after the latest provisional release (KI-79, KI-141, KI-159)
- fix(cmru): the KI-79 R2-postponement window covers the 7.2 patch line (`>= 7.2.0`, `< 7.3.0`) by operator decision 2026-11-04; the 7.3.x extension and T3 R2 follow-up are recorded above, and 7.4.0 remains outside the current allowlist (KI-79, KI-109)
- WT-OW-01: the embedded `worktree` library refuses workspace removal (release/build worktree cleanup, `cmru abandon`) when any mount, such as a CoW subvolume or bind mount, sits at or under the checkout. It names each mount ("detach it first"), never unmounts, and `force` does not override it. Ships with the identical library copy in ciu (install ciu first, then cmru).
- fix(cmru): the mutation campaign scales each candidate's timeout from the measured known-good control duration, `max(configured, 2 x control)`, instead of a fixed cap (KI-106)
- fix(cmru): a failed or timed-out mutation control streams its complete output to stderr, so the lane log keeps more than the 1 MiB tail (KI-87)
- fix(cmru): the fixture-closure test scans every repository-root path spelling with an AST walk, per function and per declared guard, and checks tracked-ness (KI-88)
- fix(cmru): `cmru dependencies` checks first-party requirements of nested wheel `pyproject.toml` files declared in `project.wheel_pyprojects` (KI-83)
- test(cmru): end-to-end merge-promote cases for several projects in one transaction and a project nested two levels deep (KI-57)
                                          
- feat(cmru): `cmru handler tarball-publish --variant NAME[=LABEL]` (repeatable, with `--asset-suffix` and release-level `--extra-asset`) publishes a multi-variant release: one asset plus `.sha256` sidecar per variant and the companions under one tag, `latest.json` listing every variant, all-or-nothing input validation (a missing, stale or undeclared variant refuses before any upload), a read-back of the release's assets before `<prefix>-latest` moves, and the same retained build-output guards as a single asset. Single-variant projects are unchanged (KI-115).
- fix(cmru): a `BrokenPipeError` (or closed stream) while flushing stdout/stderr at the end of the release log tee scope no longer skips the descriptor restore or masks the in-flight exception; the flush failure is attached as a note, or raised after the restore when nothing else is in flight (KI-116).
- fix(cmru): the durable candidate backup branch on origin is re-pushed after every merge-promote retry, so a failed or interrupted promotion leaves the merged tip inspectable (KI-55).
- fix(cmru): config validation refuses `project.release.build_step = "push"`, because the publishing step cannot sit inside the release-tag rollback window (KI-56).
- fix(cmru): a `--dry-run --resume` restores the retained candidate tip after previewing, instead of leaving the prepared external-version inputs committed (KI-102).
- fix(cmru): a failed repository-visibility lookup, an unsupported owner type, or a 5xx package lookup after the image push is now a warning with the one-time UI remediation, not a release failure (KI-103).
- fix(cmru): the embedded `worktree` library now re-reads the mount table right before every deletion, including the permission-retry paths (WT-OW-01); a mount under a release or build workspace refuses removal through `cmru` cleanup and `cmru abandon` (adapter test added). The library copy is byte-identical to ciu's (one source directory, packaged by both wheels); release ciu first, then cmru.
- fix(cmru): the bound launcher appends a source root that carries a stale `*.egg-info`, so the installed distribution metadata wins the identity check (KI-67).
<!-- cmru: pending release notes end -->

## [7.1.4] - 2026-11-03
<!-- cmru: generated -->
<!-- cmru: source-end=6350a31b4a35ae26982f550ba6686bbea47e4b8e -->

### Added
- feat(cmru): preflight release gate dry-runs (9d0e63687)

### Fixed
- fix(cmru): KI-79 dry-run check only when gate-provisional is configured; honest KI-111 wording (7684e3e2f)
- fix(mdt): prepare CMRU env before local-dev tag checks (030bc97bb)

### Changed
- cmru tests: make the prepared-version-at-HEAD test hermetic (throwaway git repo; canary copy has no .git) (d902ac079)
- Merge branch 'req-renames-20261103' (1eaaf51c3)
- Merge branch 'r1002-mdt-fixes-20261103' (0cd520954)
- chore: split root Python requirements (54fb70000)

### Documentation
- docs(cmru): file KI-109..111 from the 7.1.3 release attempts (b287feb4b)

### Testing
- test: isolate prepare_project_environment env in mdt-cockpit test; add cmru-side unit test (ba500e561)
- test(cmru): cover release preflight failure branches (8346e4c10)

<!-- cmru: pending release notes begin -->
- feat(cmru): check the planned CMRU release version, Run-Gate image identity, and bootstrap guide version during `cmru release --dry-run`, before allocating a candidate worktree (KI-109, KI-111).
- feat(cmru): `cmru installer render` and `cmru installer check` (byte-for-byte drift check), `[project.installer]` `stable_dir`, `stub_launchers`, installer self-copy to `<root>/bin/<project>-installer`, and `[[project.installer.questions]]` wizard prompts with `--unattended [--answers FILE]` (KI-112, CMRU-INST62); `cmru get-py` remains as a deprecated alias of `installer render` that prints one `[WARN]`.
- fix(cmru): stop writing an unnamed temporary copy of failed coverage-canary control output; the complete output remains in stderr and the lane log (KI-110).
- fix(cmru): `cmru handler wheel-build` honours the wheel-builder's baked build-backend age window and accepts a per-build `CMRU_WHEEL_BUILD_AGE_OVERRIDE_REASON` override that is logged (tester-base TB-08); the bootstrap refuses a tester-unified image tagged `tester-base:local` (TB-11).
<!-- cmru: pending release notes end -->

## [7.1.3] - 2026-11-03
<!-- cmru: generated -->
<!-- cmru: source-end=83c8e6f5f0a9af222b247ee53e2e4b4c2ae4f53a -->

### Added
- feat(tester-unified): install tmux for real-terminal UX checks (a2fdae2b0)

### Fixed
- fix(cmru): retain canary control output in lane logs (2dd0d8da5)
- fix(cmru): close coverage canary fixture (0bf796a97)
- fix(cmru): bound the mutation control and candidates at 600 s so the full-suite control can finish (09053cfde)
- fix(patchseries): close patch stack review findings (f88ad3844)

### Changed
- test tester-unified Go and eatmydata labels (f0fdc2acb)

### Testing
- test(cmru): pin the mutation lane timeout in the regular gate; file KI-106 (c3e759231)
- test(cmru): kill diff-scoped R2 survivors (b8d442c6a)

<!-- cmru: pending release notes begin -->
### Testing
- Add focused process-tree, origin-preflight, and nested release-log tests for
  the 16 non-equivalent survivors from the 7.1.0-era to 7.1.2 diff-scoped R2
  triage. Each test fails its mapped mutation in a disposable source copy;
  KI-79 records the equivalent survivors and remaining whole-source debt.
- Keep the coverage-canary control fixture complete for module-import reads,
  including tests skipped after import; retain failed-control output in the lane
  log so a disposable run leaves one actionable error.
<!-- cmru: pending release notes end -->

## [7.1.2] - 2026-10-28
<!-- cmru: generated -->
<!-- cmru: source-end=f38c85df84cce8cc2ca3fcd7a5413d1a2aec8e83 -->

### Fixed
- fix(cmru): close R2 baseline review gaps (c70982637)
- fix(cmru): own release and test process lifecycles (718f938c3)

### Changed
- Contain CMRU test subprocess descendants (6f1ede53d)

<!-- cmru: pending release notes begin -->
### Fixed
- Reject release-baseline checks without a configured `origin` before Git can
  reinterpret the remote name as a local path.
- Flush buffered Python output into the native release log and preserve the
  release exception if tee cleanup times out.
- Require the bootstrap guide's released wheel digest to be a lowercase
  64-character SHA-256 value, and collect retained Run-Gate wheels without
  process substitution.
- Probe the configured process-guard root when checking `/proc` children
  availability.

### Testing
- Close and wait for the native release log tee at the end of each in-process
  release command; fail the creating test if any new descendant needed cleanup.
- Scan every pytest worker thread's `/proc` children and refuse when that
  process-tree evidence is unavailable.
<!-- cmru: pending release notes end -->

## [7.1.1] - 2026-10-28
<!-- cmru: generated -->
<!-- cmru: source-end=21db65aec4aa8b38b372d0e4bfc131bd1cd2afc5 -->

### Fixed
- fix(cmru): allowlist Assay campaign closeout evidence (39506e9b9)
- fix(assay): forward CMRU release binding to gate container (74f98777e)
- fix(assay): bind provisional waiver to release transaction (beb4128fd)

### Changed
- Merge assay 10.0.0 candidate: R2-free provisional lane, CMRU release-version binding, review fixes (reasonix-reviewed) (f6ad91128)

<!-- cmru: pending release notes begin -->
- docs(cmru): refresh the zero-release bootstrap guide for the current Run-Gate
  24.1.0 release and include iobench in the L1 dependency table.
- fix(cmru): retain Run-Gate's exact Assay campaign closeout artifacts in
  release-gate snapshots while continuing to reject unlisted lane output.
<!-- cmru: pending release notes end -->

## [7.1.0] - 2026-10-28
<!-- cmru: generated -->
<!-- cmru: source-end=89504a321761656c12eea5e23f4aff34144cf34d -->

### Added
- feat(cmru): KI-79 R2 postponement also authorized for the 7.1 line (operator decision 2026-10-27) (c1454cf05)
- feat(tester-unified): first-party packages have no age window (operator decision 2026-10-27) - test that fails if a first-party name could meet --uploaded-prior-to; iobench and vmscreen join the generator's refusal floor; rule documented (ed8641de3)
- feat(wheel-builder,tester-unified): age wheel-builder's pip installs 14 days; runbook and design notes for rebuilding the gate image against published tools (77e865ede)
- feat(tester-unified): build the gate image from the published Run-Gate wheel (fetch-run-gate-wheel.py, build-image.sh --run-gate-published) and age third-party packages 14 days (pip --uploaded-prior-to) (1f97a8b74)

### Fixed
- fix(cmru): KI-79 7.1 window docs sync; postponement guard fails closed on a non-strict prepared heading (c75e7edfe)
- fix(cmru): orphan-sidecar abandon withholds a missing untagged-publication record for an untagged scope; docs state the withhold and manual exit (review round 2) (3a9f9cf52)
- fix(cmru): orphan-sidecar abandon withholds on publication evidence; build-push callers report an unsynced package; cleanup --policy precondition documented (review round 1) (336938cab)
- fix(cmru): post-7.0.0 review: KI-86 (abandon feature-source base), KI-91 (failed dry-run discards), KI-97 (post-push GHCR visibility warns); abandon retires orphan sidecars and refuses gate snapshots; cleanup --policy honours max_age_days; KI-100..105 filed (fb9579036)
- fix(tester-unified): review round 3 - both fetchers stage atomically and exclusively (temp name + link(2), partial removed on failure, OSError is a refusal); runbook states the orchestration file's release order and names the cmru-first wave as the deviation; first-party test also refuses a global PIP_UPLOADED_PRIOR_TO (b624fd876)
- fix(tester-unified): review round 2 - a truncated download or an unwritable staging dir is a refusal, not a traceback; exclusive create for the staged wheel; --help explains the published/age options; tester-base docs-sync lane survives the pin switch (22b963b7f)
- fix(tester-unified): review round 1 - one EXIT trap covers the published staging dir on every path, fetch only after cheap checks, script-level tests, pointer URL allowlist, warn on age without --no-cache (6dd233519)

### Changed
- Merge iogov v1, iomon, cmru post-7.0.0 fixes onto main (recovering merges made on a detached HEAD) (877499fa0)
- Merge tester image stack: published run-gate wheel fetcher, age-window first-party guard, runbook, hardened fetchers — vbpub@b624fd876 (40a15d69b)

### Documentation
- docs(cmru): comma in the KI-79 window list (89504a321)

### Testing
- test(cmru): cover the two changed lines the release gate reported uncovered (naive policy timestamp; uninspectable sidecar directory) (869473a03)
- test(cmru): realign the two remaining KI-97 pins (warn by default, fail on demand); keep retained release output and .run-gate out of the image contract tests (835c94ae1)
- test(wheel-builder): restore the aged-install assertion dropped in round 1 (8bc199778)

<!-- cmru: pending release notes begin -->
### Changed
- The KI-79 R2 (mutation) postponement window also covers the 7.1 patch line (`>= 7.1.0`, `< 7.2.0`), by the operator decision of 2026-10-27 waiving R2 for every release of the current release wave. The window stays a bounded, version-keyed allowlist: 7.2.0 and later refuse, only `mutation` is deferred, and the R2 debt stays open (KI-79, KI-99; now due before 7.2.0).

### Fixed
- The KI-79 postponement guard fails closed on a prepared dated release heading that is not strict `X.Y.Z` (for example `7.2.0rc1`) instead of reading an older, authorized heading below it.
- `cmru abandon` retires a failed `--from-worktree` candidate again (KI-86): the feature-source record is compared with the transaction's recorded base commit, not with the worktree HEAD that `cmru abandon`'s listing carries and that moves with the first prepare commit.
- A failed `cmru release --dry-run` of a new candidate discards its disposable worktree, branch and sidecars instead of retaining a candidate that `abandon` withheld (KI-91); a dry run of a resumed candidate, or any candidate with a pushed backup or a recorded result, is still retained.
- GHCR visibility sync after a successful image push no longer fails the release when the package is still not found after the retries or the token may not read it (KI-97): it warns with the cause and the one-time UI remediation (set visibility once, link the package to the repository) and continues; `mirror_package_visibility(..., missing="fail")` keeps the hard failure, 5xx lookups still fail.
- `cmru cleanup --policy` honours `[cleanup] max_age_days`: a Release published within that window (or without a usable publication time) and its tag are kept, re-checked when the confirmed plan is applied. The key was validated and then ignored. The `--policy` help and the per-project policy line now state that WITHOUT the key every `<prefix>-v*` Release and tag outside `keep_release_tags`/`<prefix>-latest` is deleted.

### Added
- `cmru abandon <cmru-release-...>` retires the orphan sidecar files of a transaction that has no worktree, no local branch and no origin branch (candidates removed by hand, or by an older cmru that did not know every sidecar name), after listing their recorded scope, results, started untagged publications and tag push attempts. Publication evidence withholds (exit 4) exactly as on every other abandon path: a recorded result, an untagged publication that started, a tag push attempt without a confirmed-absent record, a record that cannot be read, or a MISSING untagged-publication record for a scope that names an untagged or unknown project or has no readable scope (a transaction older than KI-98). Nothing else is touched and unknown sidecar names are reported, not deleted.
- Estate `build-push.py` callers (pwmcp, nyxloom, mdt-cockpit, modern-debian-tools-python-debug) log `NOT synced` instead of `Synced` when the visibility sync returns `None`.
- `cmru abandon <cmru-gate-...>` refuses a release-gate snapshot (exit 2) and points at `cmru gate-snapshots --remove`.

### Documentation
- KI-100..KI-105 filed from the post-7.0.0 review (controller identity vs the code that ran, cleanup without the release lock, dry-run resume prepare commits, remaining post-push GHCR hard failures, gate-snapshot selection by name, the two cleanup selection grammars); `docs/RELEASE-TRANSACTIONS.md` and the packaged skill follow the abandon/dry-run/cleanup behaviour.
<!-- cmru: pending release notes end -->

## [7.0.0] - 2026-10-27
<!-- cmru: generated -->
<!-- cmru: source-end=8fb97609d083e74fcabef137c3d7f3566e25c4f1 -->

### Added
- feat(cmru): KI-79 R2 postponement also authorized for the 7.0 line (operator decision 2026-10-23) (2ef0a1620)
- feat(cmru)!: mandatory [github] token_source ("gh" or "cmru") selects the credential source (KI-94); spec/cli-surface/docs follow cmru build --from-origin-main/--allow-uncommitted (KI-95) (ef92c96f6)
- feat(cmru): cmru build builds the checked-out commit by default (--from-origin-main for the old snapshot, --allow-uncommitted named in the dirty refusal); docs(mdt-cockpit): BUILDKITD-FLOWS architecture + trade-offs, governor device-only mode, MDT-026 (a47483296)
- feat(cmru): release --skip-gates REASON, an explicit recorded ungated release (CMRU-SKIP-01) (e9eeaf3ce)

### Fixed
- fix(cmru): KI-98 review follow-up: legacy-safe, atomic, rechecked untagged-publication record; withhold promoted untagged source (aa76d54be)
- fix(cmru): abandon retires a release scope with no git_tag project; empty tag-prefix set means no tags (KI-98) (d4d0feb00)
- fix(pwmcp): OCR review round 3: complete results with low_conf flags, gate fails instead of skipping (PWMCP_REQUIRE_TEST_DEPS), sidecar judged at 100%, http hardening, first-release checklist (1af7ab16a)
- fix(cmru): round-3 review (coverage of new branches, required source_mode, cached gh failures, doc alignment) (af997018f)
- fix(cmru): round-2 review of the gh token work (lazy token stays lazy; parity step injection; no legacy-snapshot support); KI-79 windows prose (15386522d)
- fix(cmru): review of the KI-94/KI-95 changes (H1 HEAD-build publish gate, H2 lazy gh token, M1-M4, L1-L6); KI-96 filed (1228b9e81)
- fix(mdt-cockpit): devcontainer templates declare no features (updateUID build FROM a local tag fails on the remote builder); governor design: prod-latency objective, fill covariates, no stored-calibration bounds; MDT-024/025, cmru KI-94 (3d8e36f0a)
- fix(tester-unified): pin cli-extended 0.5.0 (the pinned 0.3.0 GitHub release no longer exists) (39d8c9482)
- fix(cmru): body-retry gates lookup binds on the annotated tag object, tolerates unrelated records (CMRU-SKIP-01 r2) (1c5a19675)
- fix(cmru): --skip-gates review round: body retry restates the gates fact from evidence, typed refusal for a bad record (CMRU-SKIP-01) (5be0ee9ec)

### Documentation
- docs(cmru): record the 7.0.0 R2 waiver (operator 2026-10-27, KI-79 window) and open KI-99 (d8ddd5e8b)
- docs(mdt-cockpit): IO governor design; MDT-023 backlog; cmru KI-93 (cmru build dirty-tree) (beb15eece)

### Testing
- test(cmru): guard the whole-estate config load test for the isolated canary tree; note the tester-unified image override in the 7.0.0 notes (8fb97609d)
- test(cmru): cover the two KI-98 follow-up branches the release gate's changed-line coverage requires (edb331092)
- test(cmru): repair release-gate regressions from KI-98 follow-up and pwmcp tester-unified closure (fake-workspace tests stub the untagged-publication record; generator fixtures include pwmcp/client) (0be3f657a)

<!-- cmru: pending release notes begin -->
### Breaking
- `[github] token_source` (KI-94) is a MANDATORY key of the committed `[github]` table, exactly `"gh"` or `"cmru"`; a missing or other value exits 2 naming both values. `"cmru"` is the previous behaviour (`GITHUB_PUSH_PAT`, `GITHUB_TOKEN`, then `cmru.secret.toml`). `"gh"` takes the token from `gh auth token --hostname github.com` (minimal environment; no secret file and no `--secret-file` needed in any worktree; failures point at `gh auth login` and, for GHCR, `gh auth refresh -h github.com -s read:packages,write:packages,delete:packages`). `token_source` is not valid in `cmru.secret.toml`. Migration: add `token_source = "cmru"` to each `[github]` table; see `docs/UPGRADING-7.0.md`. `cmru init` scaffolds `"gh"`; `cmru doctor` reports the active source.

### Fixed (review of the 2026-10 changes)
- H1: `build.json` records `source_mode` (`head`|`origin-main`); `publish --build-output` refuses (exit 4) a HEAD build whose commit is not an ancestor of a freshly fetched `origin/main` (a record without the field is checked the same way, which a genuine origin/main build passes).
- H2: the `gh` token is resolved lazily (once per process) where a credential is used, not at config load; `status`/`dependencies`/`run`/`doctor` and the real-estate tests need no `gh` login.
- M1: GHCR scope hints include `delete:packages`. M2/M3: out of scope by operator decision (no legacy-snapshot support; the token reaches the same places a secret-file token did); UPGRADING-7.0 says older snapshots and 6.x controllers are unsupported; KI-96 records optional step-scoping hardening for both modes. M4: a HEAD build warns about dirty tracked files outside the selected project directories.
- Round 2: `cmru status`, `run` and `build` no longer need a `gh` login (the token stays lazy through config rebinding, hashing and the build handoff; step injection is best-effort); records without `source_mode` are ancestor-checked and a failed fetch fails closed (exit 4).
- L1 `--secret-file` is refused under `gh`; L2 doctor reports the declared source even when the config does not load and states that scopes are unchecked; L3 `GH_TOKEN`/`GH_ENTERPRISE_TOKEN`/`GITHUB_TOKEN` are cleared from every step in BOTH `gh` and `cmru` modes (including values an `env_command` sets) and from hooks; a failed `gh` lookup is cached per process; L4 snapshot error labels name the real source; L6 documented plaintext `hosts.yml`.

### Fixed
- `cmru abandon` retires a failed release candidate whose scope has no `git_tag` project (for example mdt-cockpit) instead of refusing "release scope has no usable Git tag prefix" (KI-98). An empty tag-prefix set now means "no tag refs" end to end, including `abandon_workspace`'s recheck (it used to mean "all tags"). An untagged project is treated as unpublished only when the transaction's `untagged-publish` record (created atomically for a brand-new transaction only, marked before any untagged publication starts, re-checked after confirmation) does not name it and the candidate source is not already in origin/main; any transaction that existed before the record, including one resumed by this version, stays withheld. A mixed scope whose tagged project lacks a prefix is still refused.

### Changed
- 7.0.0 is a PROVISIONAL release: the R2 mutation campaign was waived by explicit operator decision on 2026-10-27 ("release and deploy new cmru now without r2"), under the existing KI-79 deferral (window `>= 7.0.0`, `< 7.1.0`). The release gate runs `gate-provisional`: every lane except `mutation` (tests, coverage, Assay R0/R1/R3, installed-wheel/live, ref-probe, canary) must pass for the release to proceed; the retained evidence carries `.assay/mutation-postponed-cmru.json` and a `provisional` snapshot manifest. The release has NO mutation evidence and no R2 pass is claimed; R2 remains owed before 7.1.0 (KI-79 follow-up, tracked by KI-99). Other gates were not waived. The gate ran on `tester-unified:prev-20261027` (published run-gate 24.0.1) selected with `RUN_GATE_TESTER_UNIFIED_IMAGE`, because the local `tester-unified:local` carried a development run-gate wheel; the operator will have `tester-unified:local` rebuilt on the published run-gate.
- `cmru build` builds the checked-out commit (`HEAD`, pushed or not) by default instead of silently building `origin/main` (KI-95). New `--from-origin-main` restores the fetched snapshot (with the ahead/behind checks); new `--allow-uncommitted` builds the committed state past uncommitted project edits, and the dirty-tree refusal now names it. The CLI surface manifest, SPEC, review catalog, README and the packaged skill follow; docs that still called `--from-worktree` an unreleased KI-82 candidate now say it shipped in 6.2.0.

### Added
- Release gates receive the transaction's exact planned version as protected
  `CMRU_RELEASE_GATE_VERSION` for CMRU-derived release plans; ordinary steps clear
  ambient values and project configuration cannot override it.
- `cmru release --skip-gates REASON` (CMRU-SKIP-01) releases without running the `run-tests` gate, as an explicit, recorded operator decision. REASON is required. It skips only the execution of `steps.run-tests`: prepare, build, push, tagging, changelog, integration and every source-consistency and tool-dependency check run as before, and a project that declares no gate is still refused. The skip is announced as a `[WARN]`, shown as `run-tests: skipped (operator: ...)` in the plan and `--dry-run`, recorded in the transaction, and published as `Released without gates (operator): REASON` in every GitHub Release body. A `--resume` uses the recorded choice and refuses the flag. REASON is at most 500 characters. `cmru publish --release-tag` (the post-tag OCI body retry) restates the fact from the retained transaction record or an existing body line and otherwise refuses (exit 4) until the operator declares `--gates-ran` or `--gates-skipped REASON`; a malformed gates record is a typed refusal.
<!-- cmru: pending release notes end -->

## [6.2.1] - 2026-10-21
<!-- cmru: generated -->
<!-- cmru: source-end=a7a58b68ea6750261f7862ec8697b12d21eef613 -->

### Fixed
- fix(cmru): gate-snapshots reports a snapshot whose directory and Git registration are gone as stale-record, not retained; --remove drops it (KI-92) (04757d4de)
- fix(cmru): the public-path 404 no longer over-claims: asset, release or tag missing, or a private repository without a token (C-03a) (004548b87)
- fix(cmru): get.py's missing-asset refusal names the asset, the tag and the <tag><asset_suffix> contract on both download paths (R6-03) (323d22f73)
- fix(cmru): _estate_complete skips only in a non-git tree; a full checkout missing a project fails (KI-90) (beba78f05)
- fix(cmru): authorize the KI-79 postponement for the whole 6.2 patch line (>= 6.2.0, < 6.3.0) (0830c4e91)
- fix(cmru): authorize the KI-79 mutation postponement for exactly CMRU 6.2.0 and 6.2.1 (af7ad82da)
- fix(cmru): remove the get.py legacy-name asset fallback; a 404 on the contract name is a loud refusal (PWMCP-08, KI-89) (2ec1679b2)
- fix(cmru): installer oracle skips only in a non-git tree, derives projects from the orchestration, fails a checkout missing one; file KI-90 (KI-89) (b22b747a6)
- fix(cmru): installer-producer oracle skips its estate-reading checks in an isolated canary tree (KI-89) (1c7fc3826)
- fix(cmru): CONSUMERS bundle.toml example declares schema_version; pin and load it in the docs-example test (KI-89) (dbf9f862a)
- fix(cmru): exclude variant assets from the legacy-name fallback; strengthen the installer-producer oracle (KI-89) (5ed0113d1)
- fix(cmru): one asset-name function, installer-producer oracle, bounded legacy-name get.py fallback (KI-89) (2a47f7167)

### Changed
- gate(cmru): size the assay lane budgets to the measured run (50m lane, 30m canary attempt, 60m outer) for both lanes; coverage 30m, canary 45m; a test pins outer >= inner + 5m (e52813e55)
- gate(cmru): raise the binding assay lane deadline (assay.toml [lanes.cmru] budget 20m -> 40m) (22fe808b0)
- gate(cmru): assay lane budget 20m -> 45m on the shared host (three BUDGET_EXCEEDED runs, no failing test) (a5fb48255)
- backlog(cmru): KI-91 records the manual cleanup and the KI-86 distinction (review R8-01) (043bb0a72)
- backlog(cmru): file KI-91, a failed release --dry-run leaves a candidate that abandon withholds (PWMCP-09) (7992e772c)
- backlog: PWMCP-07 / KI-89 status after merge (fixed on main, not released) (716ceb514)
- backlog: KI-89 follow-up, every committed get.py must equal a fresh render (cce3488e4)
- backlog: file PWMCP-07 / cmru KI-89 (pwmcp get.py cannot download its own release asset) (42251319c)

### Documentation
- docs(cmru): KI-79 release command is a default patch release; R2 follow-up judges the accumulated 6.2.x source; README and CONSUMERS state the R2 obligation (C-01, C-02, C-03) (4a606663a)

### Testing
- test(cmru): drive the remaining KI-92 branches through the production functions (unreadable directory, absent leftover branch, record changed while dropped) (673ffe2f7)
- test(cmru): the 'renders from this checkout's cmru/src' assertion moves into render_project (C-04) (e7c427da1)
- test(cmru): every committed installer get.py equals a fresh render of this checkout's template; skips only in a non-git tree (KI-89 follow-up) (8f8c99f05)

<!-- cmru: pending release notes begin -->
### Changed
- `cmru gate-snapshots` reports a snapshot whose directory and Git registration are both gone as `stale-record` instead of `retained`, and `--remove` drops it; a missing directory that Git still registers, and an existing directory Git does not register, stay `retained` with their own reasons (KI-92).
- The KI-79 provisional R2 deferral is authorized for the 6.2 patch line (`>= 6.2.0`, `< 6.3.0`; operator decisions 2026-10-21) and the 7.0 patch line (`>= 7.0.0`, `< 7.1.0`; operator decision 2026-10-23); every other version still refuses. R2 is owed before the first release judged worth R2 and at the latest before 6.3.0 or 7.1.0 (KI-79).
- One asset-name function now serves bundle producers and the rendered `get.py`, and a test compares every installer project's published bundle name with the name its `get.py` requests (KI-89). The `get.py` download behaviour is unchanged: it requests only `<tag><asset_suffix>` (a legacy-name fallback was added and removed before release, PWMCP-08).
<!-- cmru: pending release notes end -->

## [6.2.0] - 2026-10-20
<!-- cmru: generated -->
<!-- cmru: source-end=378982ef1b73d8397f307dbebb0f19875d00a30b -->

### Added
- feat(cmru): publish tagged notes for OCI releases (KI-78) (44fde767f)
- feat(assay,ciu,cmru,cgroup-profiler,nyxloom,run-gate): complete integrated release wave (1fa737782)
- feat(run-gate): make wheel SemVer the only supported interface (9a0e192ab)
- feat(cmru): KI-78 serves every consumer: exclude the configured changelog from change detection, drop the file-name limit (72e05e3f3)
- feat(cmru): carry [Unreleased] notes into the release body and consume them after a successful publish (KI-78) (07871df27)
- feat(cmru): bind the release gate to HEAD, scope its ref check, add KI-75 release bodies (3cf2e8f37)
- feat(cmru): bind mutation and release gates to source (7bb29e359)
- feat(cmru): pass protected release source identity to artifact steps (b310458e9)

### Fixed
- fix(cmru): single-underscore pytest block headers, loud stale-log removal, KI-87 wording (re-review F-08, F-09) (c2921b190)
- fix(cmru): cause-first control-failure excerpt, guarded and non-stale control log (review CMRU-FIX-01 F-01, F-02, F-04) (f2ff0b2a5)
- fix(cmru): canary fixture carries tester-base/Dockerfile; control failures keep their cause (ad652bea1)
- fix(cmru): make gate-snapshot Git reads immune to ambient repository redirection (03c2f5bab)
- fix(cmru): D-001 a release retry keeps its exact recorded version plan (a45337a50)
- fix(cmru): independent final 6.2.0 review fixes (99e261a47)
- fix(cmru): complete the canary fixture's support inputs; BLOCKED on estate test (81d3a0f1e)
- fix(cmru): give the canary/mutation fixture the suite's collection inputs (34cae01ca)
- fix(cmru): align the from-zero guide and tester-image oracles with Run-Gate 24.0.1 (3266b10fa)
- fix(wheel-builder): build from the upstream Python base with the bootstrap label (de82d894a)
- fix(cmru): restore tester image identity contracts; cover OCI retry refusals (54a9934d9)
- fix(cmru): name a timed-out probe container that could not be removed (7f5437588)
- fix(cmru): add safe OCI release body retry (a87489743)
- fix(cmru): follow CommonMark code spans when folding release notes (75dfe0552)
- fix(cmru): exact-tip review fixes for the 6.2.0 candidate (827b4f136)
- fix(cmru): finalize KI-79 evidence after cleanup, verify probe parent, bind cli-extended bytes (537e7c423)
- fix(cmru): harden release placement, bootstrap identity, publish tags and provisional evidence (9bcaaa3d1)
- fix(cmru): refuse missing builder project registry (14d5e653e)
- fix(cmru): remove unreachable builder fallback (8c53bf7ea)
- fix(cmru): define log_debug and refuse a missing gate before reading Git (351179b3a)
- fix(cmru): recognize protected-ref probe refusal (a8647e761)
- fix(cmru): declare first-release mutation policy (5cffccad8)
- fix: harden Run-Gate release bootstrap and Assay preflights (f466d5839)
- fix(cmru): load bootstrap builder image from remote buildx (3798343cc)
- fix(cmru): verify zero-release bootstrap dependencies (c3d82cb01)
- fix(cmru): bootstrap release graph without prior artifacts (4ce6e3907)
- fix(cmru): yield from release controller test fixture (df167ac09)
- fix: close remaining release wave review findings (edac3e69c)
- fix: bind release gates to exact tool candidates (cd673fecd)
- fix: close release-wave followup findings (08632f747)
- fix: close release-wave review findings (49e4be092)
- fix(tester-unified): probe Run-Gate venv entrypoint explicitly (2c9f6be37)
- fix(cmru): use Run-Gate SemVer as judge floor (482b2ee83)
- fix(cmru): align release gate fixtures and docs (78194a9d6)
- fix(cmru): bind gate identity and release notes (f0f87a50c)
- fix(cmru): fold pending notes into the tagged candidate (45975cf0e)
- fix(cmru): isolate generated test artifacts (187366468)
- fix(cmru): run release gate through installed Run-Gate CLI (b8ad0f01e)
- fix(cmru): isolate release gate driver and use installed run-gate (5916df90d)
- fix(cmru): accept Run-Gate's per-project state store between gate lanes (ea9ee1b93)
- fix(cmru): publish without curated notes through the unchanged call shape (48f566146)
- fix(cmru): fail closed on secret overlay gaps (56a3433b3)
- fix: bind image builds to exact source identity (a0ad6f40d)

### Changed
- Merge cmru-rel-fix-20261020 (c2921b190): the canary fixture carries tester-base/Dockerfile, and control failures keep their cause (378982ef1)
- cmru: file KI-87 (mutation control keeps no log) and KI-88 (fixture scan sees only literal REPO_ROOT) (91646d155)
- cmru: file KI-86, abandon withholds failed feature-source transactions (46c9a6cac)
- INT-01 final round: hash the working-tree tester-base Dockerfile, test a failed pull, file A-20..A-23 and B-12 (d284c1eed)
- tester-unified: Docker's pinned docker-compose-plugin instead of Debian's docker-compose (INT-01 D-006 decided) (2f33410e2)
- INT-01 fix round 2: base pull, marker guard, tester-base identity (reviews A-13..A-17, B-08, B-09) (792bcadc9)
- cmru tests: fixtures follow the tester-base builder and the base-identity label (483e07d78)
- cmru tests: pin the base-identity label contract (review A-10) (826b04f8a)
- Gate-image base decisions and docs triad (review A-02, A-03, A-04, A-07, A-08, A-10, B-01, B-02, B-03) (0f3d2ba44)
- cmru tests: let the wheel-input oracle accept a pure-image stage copy (node-source) (INT-01) (02a3dddb4)
- cmru tests: allow the zsh, systemctl and node-link RUNs before the wheel inputs (INT-01) (67154a4c2)
- tester-unified: userland installs precede the source-built cmru wheel; fix a fixture stage (INT-01) (b83317d21)
- INT-01 gate fixes: overlap tests, bootstrap oracle, topos lane, mattermost drift (fbe8720e5)
- tester-unified: install the real systemctl client (INT-01 semantic-overlap fix) (e4c1872f2)
- Merge mdt-home-persistence-20261018 (daf47a2e9) (INT-01 step 4) (5e2dff706)
- INT-01 amendment review of steps 1-3: fold duplicate KI-85 into KI-83 (3365d8de2)
- Merge cmru-candidate-integrated-20261017 (03c2f5bab) (INT-01 step 2) (66bd6c9f9)
- Merge cgprofile-v1.0.0 (a27fd282f) into estate-integration-20261019 (INT-01 step 1) (12d774477)
- cmru tests: the cli-extended .dockerignore whitelist is intended; the test expected the opposite (W6) (4b233baa4)
- cmru image tests: parse every run-gate.toml for host users incl. [assay] defaults and central lanes (V5); RG-106 filed (D-007) (c461f1086)
- cmru tests: COPY --from=<stage> is not a build-context source in the dockerignore check (007f81667)
- tester-unified: node 26 ships no corepack; copy node, npm and npx only (709f4f7d9)
- tester-unified: no systemctl stub, node from the official image (D-001, D-004), host lanes off the root environment (D-002), R5, R7 (c3bd7f916)
- tester-unified: install nodejs (D-004): two pwmcp runtime-gateway tests skip without node (03efc1096)
- tester-unified: install zsh (D-003): test_path_hook's zsh cases are silently uncollected without it (f8e9864b4)
- tester-base/tester-unified: explicit systemctl stub (D-001) and pycache guard (D-002) found by the T8 skip-diff; topos backlog TP-SYSTEMCTL (262cb9c30)
- cmru: close feature-release coverage gaps (d0253e65e)
- Fix CMRU coverage after feature release integration (afa312098)
- cmru: reconcile release graph and bundled worktree code (d7a3ee057)
- cmru: integrate local release candidate work (9f94742de)
- merge CMRU release hardening and KI-78 notes (510c9e30f)
- merge latest main into Run-Gate SemVer candidate (7af06b66c)
- chore(cmru): advance the Assay R1/R2 base to the latest published release cmru-v6.1.0 (670f99d46)
- wip: checkpoint integrated release candidate (91a4ab26a)
- chore: integrate contract-2 release wave (336336d81)

### Documentation
- docs(cmru): exact-tip review and release-wave inventory report; KI-67 second instance (29ccad28b)
- docs(cmru): correct bootstrap output description (a6532ec86)
- docs(cmru): use installed run-gate command in guide (202387c31)
- docs(cmru): preserve Opus review of release candidate (710f3b89f)
- docs(cmru): implementation report for the 2026-10-13 release-fix wave (31763c61a)
- docs: track release notes and adoption blockers (3af2bc238)
- docs: load tester image from remote builder (6b8615c5d)
- docs(pwmcp): PWMCP-02 report, backlog FIXED, program row 5; file cmru KI-70 and CLI-EXT-32 (194f01e1d)

### Testing
- test(cmru): skip the real-estate wheel-builder test outside a complete estate (cf92f5752)
- test(cmru): cover multi-line code spans and an unclosed final backtick (a5a23ef5a)
- test(cmru): exercise feature worktree release against bare origin (200b78aee)
- test(cmru): cover the remaining error and alternate release-path behaviors (68f292016)
- test(cmru): repair three coverage-lane fixture seams (b59bc435e)
- test(cmru): exercise the exact-source guard on real linked worktrees; update stale doubles (d428efd65)
- test(cmru): allowlist the tester image's pre-copy host-tool RUNs; accept quoted bootstrap values (5c7879f61)
- test(cmru): make the release-gate wheel fixture deterministic and expect the named-ref refusal (f510adacf)
- test(cmru): bring release-transaction fixtures up to the controller, scope and source-match contracts (82656c39e)
- test(cmru): align doc, config and gate-snapshot oracles with the current contracts (5e2b412e7)
- test(cmru): include Docker RUN prefix in assertion (86f68575a)
- test(cmru): assert offline Run-Gate wheel install (0bedb764d)
- test(cmru): match here-doc source and wheel install flags (bb93f8eb1)
- test(cmru): align image checks with Run-Gate wheel build (fb2a502a6)
- test(cmru): cover legacy snapshot digest upgrade (b2f55f7de)
- test(cmru): cover release-note refusal boundaries (1ddc25f1f)
- test(cmru): declare preview publisher in fixtures (81f79ff75)
- test(cmru): fix stale tests and cover gate cleanup branches (0fa13df87)

<!-- cmru: pending release notes begin -->
### Added
- KI-82 candidate: `cmru release --from-worktree` releases a clean named branch only when its fetched `origin/<branch>` tip matches `HEAD`; it leaves local and remote `main` untouched and retains the generated `cmru-release-*` candidate branch (locally and under the same name on origin) for a PR. `--secret-file PATH` explicitly selects a root credential file; an inferred main-worktree path is advice only and is never read automatically. The release may be public before the PR merges; preserve the tagged commit with a merge or fast-forward. Registered gate evidence is pending.
- `cmru abandon` can retire a completed feature-source transaction after hosting has deleted its merged PR branch, but only after verifying the exact published candidate tip in `origin/main` and rechecking release tags; missing branch state alone is not sufficient.
- `cmru gate-snapshots` lists the retained `cmru-gate-*` release-gate snapshot worktrees (read-only, `--json`); `--remove` (with `--dry-run`) removes only snapshots proven unneeded, never a live or unprovable gate, and `--include-current` also removes the resumable snapshot whose source is still at its commit.
- `cmru publish --from-checkout --release-tag TAG` retries only a configured OCI GitHub Release body after validating the explicit local tag, clean checkout and matching origin commit; it never repeats the image build or push.
- `cmru handler oci-image-release --prefix <prefix> --image <registry/repository> --cwd <dir>` (KI-78): an image-only CMRU release now publishes a GitHub Release body with the tagged changelog notes and explicit `docker pull <image>:<version>` instructions (no artifact name or SHA256). Place it after the project's image push; it writes release metadata only (never builds, pushes, tags or touches an asset), derives the image tag from the protected release tag, reads the notes from the protected candidate commit, and refuses before any change when the release identity is absent or malformed, the remote tag is missing or at another commit, or an existing release targets another commit; an existing release is re-fetched and re-verified immediately before its body is edited. It must be the last command of the push step, and CMRU validates its `--prefix`/`--image`/`--cwd`, its position and the one-body-handler rule for every shipped project before any prepare step, gate, tag or image push (`--dry-run` runs the same check). A tag or release change detected only after the write (GitHub cannot make that atomic) is reported as `was written` with the release left in place, not rolled back. `cmru release --dry-run` prints the same complete body, with no placeholders.
- KI-75: `wheel-publish` and `tarball-publish` GitHub Release bodies end with the project's exact `## [X.Y.Z] - YYYY-MM-DD` changelog section read from the tagged commit through the protected `CMRU_RELEASE_NOTES_SOURCE`; a missing or malformed section refuses before any upload, and `cmru release --dry-run` prints the complete body with only the artifact name and SHA-256 as placeholders.
- KI-69: tagged `build` and `push` steps receive the protected `CMRU_RELEASE_COMMIT` and `CMRU_RELEASE_TAG` (the gated commit and the created tag); projects cannot declare them, and every other step has ambient values cleared. The pair is source-consistency metadata, not authentication.

### Changed
- KI-78 stages pending notes inside every tagged candidate's dated section before the gate and tag; direct publishers read the matching tag rather than mutable changelog files. `--no-build`, and an image push without `oci-image-release`, retain notes in the tagged changelog without creating a GitHub Release body.
- Real `cmru release` transactions require a non-editable CMRU wheel controller and record its wheel and installed-file digests in the release logs; `--dry-run` remains source-checkout friendly.
- CMRU's aggregate gate uses Run-Gate SemVer as its compatibility floor and retained judge identity; it no longer treats a source revision counter as a compatibility version.
- CMRU can make its first release without a prior CMRU tag: it verifies an empty origin tag set, runs whole-source R0/R1/R3, and records the whole-source R2 follow-up.
- The native-R2 mutation lane requests contract-2 cgroup resource-event evidence; other tester lanes declare memory and PID limits but do not yet produce event evidence (KI-77). The 6.2.0 release candidate uses `gate-provisional`, so it records an explicit R2 deferral and contains no mutation resource-event evidence (KI-79). The KI-79 deferral is bound to version 6.2.0: release it with `cmru release cmru --minor`, because this candidate's commit subjects alone compute a patch bump that the gate refuses.
- KI-71: a feature or breaking subject scoped to a configured project (identity, distribution, directory or tag prefix) bumps only that project, even when the commit touches other projects' paths; unscoped and unknown-scope subjects keep their path-based effect.
- KI-68: regenerating a stale generated changelog section that carries hand edits now refuses (exit 4, before any gate or tag) and lists the dropped lines, instead of overwriting them. KI-59: the `file:` resume bump-commit skip now requires the exact `chore: bump <prefix> to <version>` subject and a diff limited to the version file and generated changelog.
- KI-70/KI-72: CMRU's mutation campaign (resume evidence schema 5) counts a timeout or any cgroup resource event as inconclusive rather than a kill, reaps adopted descendants, and binds resume identity to every Assay package root its `pyproject.toml` declares; older resume evidence is refused.

### Fixed
- The disposable canary/mutation fixture now carries `tester-base/Dockerfile`, which `test_installed_wheel_subprocess` reads: without it the coverage canary's known-good control failed 37 tests with `FileNotFoundError` (the 6.2.0 release gate's canary lane). A scan test fails when a non-skipping test module reads a repository-root file the fixture does not carry.
- A failing known-good canary or mutation control reported only the last 1-2 KB of pytest output, which is the bare `FAILED` list and hid the cause. The message now leads with the first failure's test header, its `E` cause lines and its `file:line` location (then as much of the block as fits; an output with no FAILURES/ERRORS section is returned as a labelled tail), and the canary writes the full control output to `<evidence stem>.control.log` (a write failure is reported next to the control failure; a green control removes a stale log).
- D-001: a release retry keeps the exact version plan its first attempt chose. A new transaction records each project's resolved version (`<token>.version-plan.json`, bound to the transaction branch and base) before any side effect, and `cmru release --resume` reuses it without repeating `--minor`, `--major` or `--set-version`. A flag that selects a different version refuses (exit 4) before the candidate, a tag or a publication changes; a malformed, foreign or contradicted record refuses instead of recomputing. A candidate created before the record existed resumes only when its committed release-history commit proves the version. Previously a resume without the original flag recomputed the version, tagged a different one and stranded the curated notes under the never-released section.
- A tagged release that fails after CMRU creates its local tag but before the tag push (the candidate backup push, the re-gate of a `file:` version commit, or a candidate check) now deletes that never-pushed local tag at its exact object; previously it stayed behind and every later plan (resume, a fresh release, `abandon`) refused on a local tag missing from origin.
- A resumed release keeps every project with a recorded result in its transaction scope; previously the resume narrowed the scope to the still-changed projects, so a second resume refused the earlier result as foreign and `abandon` read a complete feature-source publication as partial.
- An unclosed `<!--` inside `[Unreleased]` now refuses the release before any change; previously folding the notes silently deleted the text after it from the changelog and the release body.
- A fresh release gate at a commit whose retained snapshot was removed is no longer refused or bound by that snapshot's leftover host manifest; following the refusal's own `cmru gate-snapshots --remove --include-current` remedy previously looped back to the same refusal.
- A release-gate snapshot lease whose holder has exited but was not reaped (a zombie) is now dead rather than live, so it no longer blocks `cmru gate-snapshots --remove` and reruns until its 18-hour TTL.
- A timed-out host-slice or IO probe (`tester-gate`, `wheel-build`) whose exact-name `docker rm -f` cannot be confirmed now names the residual `cmru-probe-*` container in its refusal; previously the failed removal was ignored and a container whose `docker start` hung daemon-side was left in `Created` state unreported. The probe outcome is unchanged: a timeout is indeterminate and still refuses, never certifying the slice.
- OCI release-body publishing now resolves tags with GitHub's commit-by-ref API route, and both tag lookups (`/commits/<tag>`, `/releases/tags/<tag>`) send the tag as one percent-encoded path segment. The explicit `publish --release-tag` path provides a safe retry after an image push succeeds but the metadata handler fails; it runs the validated body command in the push step's declared environment, without the image push's registry login or `clean_dirs`.
- `cmru release --from-worktree` from a detached `HEAD` now refuses as a detached checkout before any origin lookup; the worktree library reports a detached checkout as the branch `HEAD`, which `git check-ref-format` accepts, so the release previously stopped later with a raw `git rev-parse refs/heads/HEAD` error.
- Folding `[Unreleased]` notes treats inline code as text: a note quoting `<!-- ... -->` (or an unclosed `<!--`) in backticks was blanked or hoisted back into `[Unreleased]`, and an unclosed one deleted the following entries from the tagged notes.
- `tools/cli_extended_release_identity.py`, whose output the from-zero guide `eval`s, now validates the remote pointer's URL and version against the exact cli-extended release asset shape and shell-quotes every value, so a replaced pointer cannot inject shell.
- The release gate no longer hands publisher tokens to the not-yet-verified `run-gate --version` probe, and its host-side Assay source preflight runs isolated (`-I -B`) like the controller.
- The tester-unified build context excludes local `build/`, `dist/` and `*.egg-info` output, so a stale module from an earlier local build cannot enter the image's in-tree wheel build.
- A real `cmru release` from a controller installed by name from a wheelhouse (no `direct_url.json`) now names the remedy: reinstall from the wheel file itself. The README's `interactive` install example installs the wheel file with the extra.
- KI-78 independent-review fixes for `oci-image-release`: the GitHub Release is now read back after EVERY write (create included) and must carry the returned ID, the exact tag and exactly the intended body, with the remote tag still at the release commit, so a release replaced after the POST or a body overwritten after the PATCH is no longer reported as published; any read-back failure (missing, malformed, HTTP error, `URLError`) says the release WAS WRITTEN and was not rolled back, and a write that fails in transit says it may or may not have been written; the pre-PATCH re-fetch also refuses a release whose `target_commitish` became a different full commit SHA; `--image` must name an explicit registry (a `.` or `:port` in the first component, or `localhost`), so `registry/team`, which Docker would pull from Docker Hub, is refused; and the handler configuration of every selected project is validated before a dry run's `external:`-version `prepare` step can write anything.
- KI-81: `run-gate gate` and `gate-provisional` no longer fail before any lane with `No module named cli_extended` on a host whose `python3` is not the estate environment. The bare-host controller derives CMRU's declared dependencies from `pyproject.toml` and, only when its own interpreter cannot import them, re-executes itself once (`-I -B`, same script and arguments) under the CMRU environment's interpreter, announcing the switch: inside `cmru release` that is the new protected `CMRU_INTERNAL_PYTHON` (the running cmru's `sys.executable`, since CMRU's bound `cmru` on PATH is a `/bin/sh` wrapper that names no environment), and for a manual run the shebang of the installed `cmru` console script. A missing launcher or an environment without the dependency exits 1 naming the interpreter and the remedy (install the released cmru wheel with its dependencies and put its bin directory on PATH). Nothing is vendored or hardcoded, and the actual test lanes still run in tester-unified.
- KI-81 follow-up: the bare-host gate controller verifies each declared dependency's INSTALLED distribution version against the full declared requirement (`cli-extended>=0.3.0`), not just importability. A host that imports `cli-extended` 0.2.0 switches to the authoritative CMRU interpreter, which is probed for the installed version first; a below-floor authoritative or runtime-reported interpreter refuses before the controller or any worktree code runs, naming the installed version and the remedy. Isolation (`-I -B`) and import order are unchanged.
- The source bootstrap (`build-initial-standalone.sh`) refuses, before any Docker command including the host probe, when tracked, untracked or Git-ignored-but-packaged files under `cmru/pyproject.toml`, `cmru/src`, `libraries/worktree/src` (and, in source mode, the `cli-extended` library) differ from HEAD, so uncommitted source cannot be packaged under a committed identity. `wheel-build` itself is unchanged.
- `oci-image-release` treats everything after a sent POST/PATCH (HTTP errors, transport errors, malformed success JSON or records) as possibly applied: it reads the release back (by returned ID, by captured ID for an update, by tag when a create returned no usable ID), succeeds only if the exact ID, tag, body and target verify, and otherwise reports an unknown outcome, not rolled back, to inspect before any retry; it never resends. A create reads by release ID with finite bounded retries for "not yet visible" (distinct from replacement), and a full-SHA `target_commitish` is verified after both create and PATCH.
- KI-79 finalization: success is decided only after cleanup. If canary removal or snapshot close fails after every lane passed, the gate exits non-zero, deletes the provisional marker and records `state: "failed"` with empty `deferred_lanes`; a gate invocation refused by input validation preserves the previous run's evidence, and a valid new gate clears stale success-shaped state before its first lane. The recorded follow-up lane is now `gate` (the standalone `mutation` lane cannot run without gate-prepared baseline facts).
- The `tester-unified` build context no longer carries `cmru/nyxloom-trove` or `scripts/cgroup-profiler/nyxloom-trove` (root `.dockerignore`): they are repository-only review/evidence, nothing in the image reads them, and a freshly persisted report would otherwise enter the COPYed wheel source tree and fail the COPY-input accounting until committed. An oracle pins the rule for both projects, including a report not yet written, and that the wheels' real inputs stay in the context.
- `wheel-build` read every config-declared input (`CMRU_WHEEL_BUILDER_IMAGE`, `CMRU_TESTER_CGROUP_PROBE_IMAGE`, `CMRU_TESTER_CGROUP_PARENT`) as empty when it was declared in `cmru.orchestration.toml` or a project `[env]` rather than the environment: `_configured_env_value` reused its `name` parameter as a loop variable, so the final lookup searched for a project id. It then refused with "is required" or "cannot verify cgroup parent" although the value was declared. Fixed, with the existing config-resolution tests as the oracle; the other wheel-build tests now stub the host-slice probe like their siblings.
- The zero-release guide (`docs/BOOTSTRAP-FROM-ZERO.md`) is now one pasteable ordered procedure: a fail-fast setup block derives the checkout root and refuses an unset governed slice, `ESTATE_PYTHON` or probe input before pulling anything; step 1 installs the exact wheels the bootstrap built and puts their environment first on `PATH` (and checks `command -v cmru` resolves there) before the first `cmru`, and says the script itself installs nothing; step 2 clears stale local wheels and passes the just-built `cli-extended` wheel's SHA-256 to the image build; the published `cli-extended` digest and the retained Run-Gate wheel path are derived from `cmru.release.log` and the retained `release.json` inventory instead of typed; and the proof status, version-number scope and external prerequisites are stated. Contract tests now parse every fenced command, reject doubled or dangling continuations and fill-in placeholders, require install and `PATH` before the first `cmru`, run the setup block, and compare the release order and versions with the declared graph and CMRU's `cli-extended` floor. The root README bootstrap sample (release-mode script, no `cli-extended` wheel, `--no-deps` of CMRU alone) is replaced by the same verified commands. The bootstrap script is also exercised through its real slice verification against a fake Docker host: a loaded build and gates slice proceed; a typo'd build slice, an unloaded gates slice or a missing gates slice refuse before any Buildx or handler launch; and `wheel-build` refuses a gates tier declared from an unset `${CGROUP_PARENT_DEV_GATES}` before any docker call.
- `wheel-build` verifies its probe parent (`CMRU_TESTER_CGROUP_PARENT`) with `tester-gate`'s self-check before using it to probe the build slice; an unverified gates tier refuses naming that variable, with no builder started and existing wheels preserved.
- Every tester-unified image carries `org.vbpub.cli-extended.wheel-sha256`, verified against the installed wheel and re-read by `build-image.sh`; `--cli-extended-resolve latest` now requires the published digest (`--cli-extended-wheel-sha256`). The from-zero guide passes `RUN_GATE_TESTER_UNIFIED_BASE_IMAGE` and `RUN_GATE_TESTER_CLI_EXTENDED_RESOLVE` to the Run-Gate release, plus `RUN_GATE_TESTER_CLI_EXTENDED_SHA256` only in `latest` mode, because Run-Gate 24.0.1's `run-gate-project/tools/release_candidate.py` refuses the digest with any other mode (the earlier guide passed it unconditionally, which refused a `pinned` release). The CGProfile release, which builds no tester image, now receives only its image. The guide's from-zero Run-Gate version is 24.0.1, and it documents the `org.vbpub.tester-unified.base-image` check. Contract tests run the step-4 block and hand its recorded environment to Run-Gate's own parser and builder command, and the tester-image tests cover the base label in both directions: a requested base the build did not consume, a default build labelled with another base, and an unlabelled image are refused.
- The from-zero bootstrap guide reads the published `cli-extended` identity from `cmru.release.log` (the push step is quiet), names the exact cgroup-parent inputs each command reads, pins the image per release command, and the bootstrap script reports configuration failures as themselves instead of as a bad slice.
- `wheel-build` and the source bootstrap script now prove the build cgroup parent is a real host systemd slice (`LoadState=loaded`, non-empty `FragmentPath`, through the `tester-gate` host probe) before any builder `docker run` or Buildx; a typo'd slice, a missing probe input or an unavailable probe refuses with exit 3 and starts no workload.
- The from-zero bootstrap is executable on a fresh host: the script writes `cmru/dist/bootstrap-artifacts.env` with the exact wheel paths and SHA-256 digests it built, `docs/BOOTSTRAP-FROM-ZERO.md` installs those wheels before the first `cmru` command, and a new `cmru/tools/cli_extended_release_identity.py` check refuses a lagging `cli-extended-latest` pointer and selects `latest` when the Dockerfile's pinned digest differs from the newly released wheel, so the tester image is rebuilt from the released bytes.
- `publish --from-checkout` refuses to read release notes from a local `<prefix>-v<version>` tag unless origin has that tag at the same commit; an absent, moved or unqueryable origin tag refuses before any publish call.
- A deferred-mutation (KI-79) gate is recorded as provisional evidence: the snapshot manifest (schema 4) has `state: "provisional"` and a `deferred_lanes` entry, the marker has `result: "provisional"` and the follow-up prerequisites, and both are written only after every required lane and the canary pass. A full gate records `state: "passed"` and clears stale deferral state.
- Bind release gates to the exact candidate commit and committed file contents. CMRU now refuses a release when a gate changes the candidate or hides tracked edits with Git index flags.
- Recheck the pinned Run-Gate executable, installed wheel, published asset digest, and tester-image labels around each lane; use stable SemVer without a synthetic tester-image suffix.
- Apply project-scope filtering against the full configured project set and refuse published-tag divergence even when only changelog files changed.
- Parse valid indented level-two changelog headings when collecting pending release notes.
- Resolve direct wheel-build invocations from the enclosing CMRU configuration when no
  explicit builder-image environment value is supplied.
- Use the full configured project-scope registry consistently for status, release tags, generated
  changelog headings, and release notes, so cross-project scopes cannot produce mismatched versions.
- Explain that a Run-Gate development/local build fails CMRU's stable `24.0.0` release-gate floor and name the minimum stable SemVer required.
- Fix a `NameError` that stopped every real `cmru release` while it recorded the installed controller identity: the audit line logged through an undefined `log_debug`. It now goes through the shared `cmru` logger at debug level.
- Refuse a selected project with no declared `run-tests` gate as the typed pre-change refusal (exit 4) before CMRU reads any Git state, so the refusal no longer depends on the checkout being a Git worktree.
<!-- cmru: pending release notes end -->

## [6.1.0] - 2026-10-07
<!-- cmru: generated -->
<!-- cmru: source-end=9e2f2cf6ba4b47ae2fce63b1f64bfc2ee2000dc8 -->

### Added
- feat(cmru): CMRU-CREDPASS: hand release credentials to the transaction child over a private pipe, never copy a secret file into the worktree (4bcfee24a)

### Changed
- chore(cmru): post-6.0.0 cleanup: remove landing shims, KI-65..68, bound-launcher refusal names the metadata location, 6.0.0 summary (2ecc41d5e)

### Documentation
- docs(cmru): KI-64 notes RG-NARROW shipped in run-gate 23.10.0; fix heading spacing and trailing newline (f9e40314b)
- docs(cmru): renumber CREDPASS backlog entry KI-63 to KI-64 and note it in KI-65 (KI-63 is the walk hotfix) (5272c18ce)
- docs(cmru): CMRU-CREDPASS report (50f01d224)

### Testing
- test(cmru): cover the unrunnable metadata probe branch of the launcher refusal (940d642ce)

## [6.0.0] - 2026-10-07
<!-- cmru: generated -->
<!-- cmru: source-end=e5fed335bb8984369204805f47f682a8416e5349 -->

**Summary (hand-written post-release curation).** cmru 6.0.0 is a breaking release built
around a redesigned command line (hard renames, a fifth exit code, `cmru-agent` and
`cmru-controller` retired). It adds the installer and host-enrollment mechanism (W1:
project-owned `get.py` extensions), makes `cli-extended` a real wheel dependency instead of a
vendored copy, gives `tester-gate` an `--init` PID 1 plus pids limits and hardened signals, and
hardens the release gate (secret-overlay inventory, hermetic tests, provisional gate with the
R2 mutation campaign postponed under KI-62). Upgrade steps and the old-to-new command table are
in [docs/UPGRADING-6.0.md](docs/UPGRADING-6.0.md); the list below is generated from commit
subjects only.

### Added
- feat(cmru): LANDPREP provisional gate: --postpone-mutation, gate-provisional lane, KI-62 (208c60ba5)
- feat(cmru): CMRU-FLOOR: cli-extended floor 0.3.0, remove KI-61 tolerance, surface sync (e09438f4a)
- feat(cmru): W3-ZERO build/release from zero releases, multi-level dependency graph + pyproject guard (2b842b3ca)
- feat(cmru): W3-PREP - retire origin-only release candidates (KI-35), env-leak fix, standards r5, 6.0.0 changes draft, sweep plan (bce3ab8af)
- feat(cmru): W2-PKG5 item 4 + T5: policy flip to "report", findings, exploration-verb tree-unchanged tests (1ea4b49c1)
- feat(cmru): W2-PKG5 item 3: surface lifecycle, reviewed catalog, S-CLI.9 generated region, pytest plugin (7e99b63eb)
- feat(cmru): W2-PKG5 items 1-2: skills verbs, SKILL rewrite, doctor (AC-19/AC-20) (e361069d1)
- feat(cmru): W2-INTEG cross-package seams (CMRU_INTERNAL_* env, run-step delegate removed, REFUSED alias dropped, SPEC S8, rename sweep, interactive extra, estate contract guard) (f20cfcf74)
- feat(cmru): W2-PKG1 status lists every selected project, transaction exception narrowing (906291cbe)
- feat(cmru): W2-PKG1 root CLI adoption and redesign (checkpoint) (e4b8d0017)
- feat(cmru): W2-PKG2 delegate registries on the shared factory, redesign B8-B12, exit-code taxonomy (d1318694b)
- feat(cmru): W2-PKG4 packaging: cli-extended as a real wheel dependency (fd2a60a79)
- feat(cmru): W2-PKG0 registry factory and library-selector target adapter (a7272ace5)
- feat(cmru): W1-INSTALLER finish: INS-18, rollback message, signature docs, authoring guide, plant table, report (c664861b3)
- feat(cmru,ciu): installer extensions mechanism; move get.py enroll into ciu (W1-CIU-ENROLL, O4) (3aada2d08)
- feat(cmru): W0-TESTER tests, tester-unified image hardening, docs, backlog (76432bb35)
- feat(cmru)!: retire cmru-agent/controller; CLI-04/05/14/18 + CLI-T1, doc drift (W0-RETIRE) (f6fef1d6b)
- feat(cmru): tester-gate hardening core (--init, pids limit, events wrapper, names, signals, DinD limits, digest pins) (577053efc)
- feat(cmru): authenticate transactional Git operations (7c2d7a8be)
- feat: resume mutations with additive test suites (2dca79d55)
- feat: adopt cli-extended and resolve CMRU CLI decisions (f6b577f41)

### Fixed
- fix(cmru): installed-wheel smoke removes the egg-info/build its in-tree wheel build created (5f6d855ba)
- fix(cmru): set the fake gates cgroup parent inside the env-restore fixture (15cbfba33)
- fix(cmru): hermetic release-gate tests; changelog finds its generated section by heading line (496d2f38e)
- fix(cmru): release-gate overlay inventory also skips vanished paths (KI-63) (bd9304a43)
- fix(cmru): release-gate overlay inventory skips foreign-owned unreadable directories (KI-63) (2e02c95c4)
- fix(cmru): W2-PKG5 round 1 - cover the multi-family preflight refusal, drop the dead ReleaseLockHeld branch in abandon (ReleaseLockHeld is now a CliFailure) (7e12b7780)
- fix(cmru): W2-PKG5 review round 1 - retained-record validators raise UnsafeRecord, findings re-synced, REPORT fix-round section (4335f5751)
- fix(cmru): W2-PKG5 review round 1 - sweep of user-reachable refusals into the domain-error family, T5 runs the validators and non-empty tool-deps/versions, SKILL/SPEC wording, staleness guards, DNS sandbox, doctor timeout pin (6dd3a5627)
- fix(cmru): W2-PKG5 review round 1 B1 - one domain-error family (CmruError), exit codes per taxonomy, StepFailed; cli-extended backlog CLI-EXT-27..29 (2245651f2)
- fix(cmru): restore cmru.runner.run_step (MDT build-push.py consumes it); estate import guard (2bb245f64)
- fix(cmru): W2-INTEG review round 1 (C1-C7, run_step removal) (508bc83d6)
- fix(cmru): W2-PKG1 review round 1: forward parsed globals to transaction children, fail closed on empty mode values, pin run --step (6aa9964e1)
- fix(cmru): W2-PKG2 review round 1 (resolve installer loader, HTTPException, template render catch, get-py no-installer exit 2, tests) (7a54514ce)
- fix(cmru): W2-PKG4 review fix round 1 (bootstrap dist-info, https redirects, pinned image, skill symlink) (eedf2f164)
- fix(cmru,ciu): review fixes for W1-CIU-ENROLL (checker gaps, hard-fail drift guard, CIU-131) (2ac2fe2ea)
- fix(cmru): review fixes - file: strategy resume, doc corrections, survivor tests, backlog KI-55..58 (6288ecbe6)
- fix(cmru): W0-GATE review fixes - deterministic gate-report tests, sample/template handler argv, git probe env, mutant-killing tests, CIU-129/NL-31 filed (35b7f2968)
- fix(cmru): review fixes for W0-RETIRE (warn once, estate config, docs) (531e48659)
- fix(cmru): status never configures release logging; candidate trailer; promotion/recovery docs (CLI-01, REL-08, REL-04/05 docs) (53584bb0a)
- fix(cmru): W0-GATE - skip the tls-edge test when the gate fixture lacks that tree (14466be48)
- fix(cmru): W0-GATE - canary fixture closure (tls-edge) and self-contained bootstrap test (31f6be6cf)
- fix(cmru): W0-GATE - gate diagnosability, bound handler launcher, git scope, bootstrap (14e5f013f)
- fix(cmru): merge-promote on rejected fast-forward, tag rollback after failed build, resilient local-main sync (REL-04, REL-05, REL-06, REL-13) (f1228d288)
- fix(cmru): legacy abandon ignores tags below the base; one commit-id pattern (REL-03, REL-14) (2b7ea2ae5)
- fix(cmru): regenerate stale generated changelog section; refuse non-empty [Unreleased] (REL-02, REL-10, KI-30) (68a03b4fe)
- fix(cmru): internal-handoff guards exit 1 instead of escaping RuntimeError (REL-01, KI-54) (06791b345)
- fix(cmru): KI-53 nits - forward only SETUPTOOLS_SCM_PRETEND_VERSION_FOR_*, spy mount_root (a536dc9fd)
- fix(cmru): KI-53 wheel-build mounts the worktree root and forwards build env (890fda002)
- fix(cmru): reject malformed release snapshot output (fccd44be3)
- fix(cmru): handle multi-family preflight errors (536b83dca)
- fix(cmru): make run-gate mode explicit (759444fc1)
- fix(cmru): classify resolved config aliases consistently (5b162b385)
- fix(cmru): harden config aliases and tag retries (036d27da9)
- fix(cmru): guard retained release retries (c2102f828)
- fix(cmru): pin preflighted family release snapshots (3d584ae9f)
- fix(cmru): preflight release policy from origin snapshots (95ee25d73)
- fix(cmru): preflight all families before release dispatch (042639460)
- fix(cmru): preflight local tag inspection support (ea4c2ec37)
- fix(cmru): require explicit local tag lookup status (f96245fc1)
- fix(cmru): complete retained release branch coverage (55dcc5e14)
- fix(cmru): preflight retained publication targets (05095c5f5)
- fix(cmru): preserve tag lookup diagnostics (e30172722)
- fix(cmru): confirm ambiguous local tag absence (c17970954)
- fix(cmru): use explicit ref existence status (5131f7e67)
- fix(cmru): distinguish absent tags from ref lookup errors (f9a87d54d)
- fix(cmru): verify host slice and tag ref records (aa5c87a69)
- fix(cmru): reject unverified cleanup inventories (a26c0bd87)
- fix(cmru): harden retained release paths (e6f63ca33)
- fix(cmru): close release review findings (849f29f78)
- fix(cmru): refresh legacy worktree before resuming (0eaf74d8a)
- fix(cmru): select published ancestor baseline across merges (ddbb11171)
- fix(cmru): protect release gate credentials and baselines (5f5f19d08)
- fix(cmru): strip publisher credentials from abandon probes (59618778e)
- fix(cmru): correct generated askpass quoting (04c5f4901)
- fix(cmru): authenticate Git and freeze cleanup plans (aba42a3a9)
- fix(cmru): preserve tester CPU parse diagnostics (489ce8849)
- fix(cmru): enforce effective tester CPU ceiling (356d259f2)
- fix(cmru): bind sibling sources in release subprocesses (ec95f86b1)
- fix(cmru): reject empty artifact coordinates (231c91d5e)
- fix: tighten CLI review semantics and tester-gate previews (44411a624)
- fix: resume mutations across unrelated monorepo commits (a6c4274be)
- fix: anchor CMRU Assay coverage to release tag (98f98d380)
- fix: pass PATH through CMRU Assay lane (9c71d58e4)
- fix: include CLI dependencies in mutation fixtures (9c78d26e8)
- fix: make empty CMRU runs true no-ops (a6ed9457c)

### Changed
- Merge cmru-relgate-fix: hermetic release-gate tests, changelog finds its own generated section, wheel smoke cleans its build artifacts (e5fed335b)
- Merge nyxloom-successor-2026-10: extract presets (watch/successor/review/ledger), option groups, intent pairing, stop state, effects (9d162f711)
- chore(cmru): LANDPREP image/lane revert - REQUIRES RETAG of tester-unified:cmru6-integ to tester-unified:local (e9fd37c53)
- Merge cmru-w3-prep: KI-35 sweep plan + origin-only abandon, env-leak fixture, standards r5, UPGRADING-6.0, compat audit (8e04e5545)
- chore(cmru): gate lanes on tester-unified:cmru6-integ (temporary), exact module-entry dispatch assertion (5150de172)
- merge(cmru-w2-pkg1): root cmru CLI on cmru_registry, D2 metadata version, redesign B1-7 (run --step, status --json, release --ahead-check-ref, explicit publish/cleanup modes, abandon BRANCH|PATH), exit 4, globals forwarded from the parsed namespace; reviewed ACCEPT after REJECT round (d8ac6b66d)
- merge(cmru-w2-pkg2): nine delegate registries on cmru_registry, redesign B8-12 (resolve --repo/--prefix, --bake-target, forward-*-slice, init prompt driver), exit 3/4, narrowed exceptions; reviewed ACCEPT (5baa68888)
- W1-INSTALLER round2: symlink-clause tests, manifest key grammar, install_dir shape, bundle-manifest errors, M49b, docs (abb6840cd)
- W1-INSTALLER round1: close coverage gaps (bundle_files, variant pass-through), skip tls-edge script test when absent (d1aed127f)
- W1-INSTALLER round1: bundle-manifest verb (--name), SPEC inventory, REPORT section (9c519aded)
- W1-INSTALLER round1: strengthen survivor tests (M05 M24 M59, setuid observable) (056219e0b)
- W1-INSTALLER round1: tests, docs (CONSUMERS authoring guide, SPEC S6), INS-18 leftovers (b25d57d09)
- W1-INSTALLER round1: template/producer fixes (WIP, tests next) (7193017cf)
- wip(cmru-w1-installer): generic get.py installer rewrite (fail-closed, per-release dirs, rollback, offline hash-locked wheels, signature policy); checkpoint (c15d5d873)
- Merge branch 'cmru-wave-2026-10' into cmru-w1-enroll (b311cd3b4)
- Merge cmru-wave-2026-10 into cmru-w0-tester; W0-TESTER review fixes (e582c7461)
- Merge cmru-wave-2026-10 (b9ed0cc01) into cmru-w0-rel (c542a082b)
- merge(cmru-w0-gate): BG-03 no-maxfail + named failures; BG-04/REL-07 bound cmru handler; REL-11, BG-09/10/11 (b9ed0cc01)
- x (26ada0687)
- refactor(cmru): split release/status branch into _release_launcher/_release_child/_status (REL-12) (58bc7c0c3)
- Merge main into cli-extended-unified before release (ce1696562)
- Merge CMRU snapshot safety fixes (d4b17b93b)
- Merge reviewed CMRU release fixes (2ca59036d)
- Follow config symlinks in release snapshots (a54350344)
- Verify release snapshots and follow moved configs (8d64c8fa9)
- Fix CMRU release snapshot policy checks (071046398)
- Preserve adopted metadata in resume migration test (4a1c3e83a)
- Exercise malformed local tag output in regression test (cf2d35378)
- Validate build output ID before path inspection (c8542a5c9)
- Assert resume scope refusal through CLI contract (6369a8457)
- Fix release cleanup and resume edge cases (54f297dac)
- backlog(ciu,cmru): file the shipped CIU-93/KI-24 enrollment defects from v8 round 4 — CIU-122, CIU-123, KI-49, KI-50 (dstdns D-658) (6ccfffb98)
- Merge branch 'cmru-cli-decisions' into integration/cmru-local-cleanup-20260930 (7e639e1dc)
- merge: nyxloom testability doctrine + cmru KI-35 (docs/testability-cleanup-20260928) (5248b345d)
- merge: sync CMRU CLI work with current main (b14643995)
- Document CMRU worktree library adoption (c64a1c1d7)
- Document CMRU module and consumer interfaces (f78c392c3)
- Strengthen CLI semantic boundary coverage (a3620b149)
- Adopt cli-extended and audit CMRU CLI (83ab24cc6)
- Record canonical CMRU CLI semantic audit (0a93ae4b6)
- Resolve CLI source roots for scaffold validation (4de03ca51)
- Include sibling imports in CMRU CLI probes (481c7ebac)
- Add sibling CLI source roots to CMRU gate (131453a9e)
- Adopt cli-extended across CMRU command surfaces (c54e90581)

### Documentation
- docs(cmru): CMRU-LANDPREP report (122ca13ca)
- docs(cmru): CMRU-FLOOR C1 - cli-extended floor text 0.2.0 -> 0.3.0 (UPGRADING, tester-unified README, findings remedy, SPEC) (6bc3f860c)
- docs(cmru): 6.0.0 release notes: R2 mutation postponed (KI-62), provisional release, see UPGRADING-6.0 (58247078b)
- docs(cmru): CMRU-FLOOR report (d243dd770)
- docs(cmru): move 6.0 narrative to UPGRADING-6.0.md, unblock release changelog preflight (525b43376)
- docs(cmru): W3-ZERO report gate results (c690eca9a)
- docs(cmru): W3-PREP report - gate verdicts and plants (1be285b09)
- docs(cmru): W2-PKG5 REPORT - fix round 1 lane verdicts (4789f962a)
- docs(cmru): W2-PKG5 REPORT (06d296a41)
- docs(cmru): W2-INTEG REPORT round-2 lane verdict (947e588d7)
- docs(cmru): W2-INTEG REPORT round-1 lane verdicts (308be74b8)
- docs(cmru): W2-INTEG REPORT part C (dcc4d19ae)
- docs(cmru): W2-PKG1 REPORT review fix round 1 (ae4959bbf)
- docs(cmru): W2-PKG2 REPORT review fix round 1, D-A handoff (3d0220fcd)
- docs(cmru): W2-PKG1 REPORT (plant table, coverage, handoff to W2-INTEG); drop continuation (ee8228814)
- docs(cmru): W2-PKG2 REPORT (supersedes the continuation), handoff to W2-INTEG (d446e68dd)
- docs(cmru): W2-PKG4 review fix round 1 report (8d4ca29fd)
- docs(cmru): W2-PKG4 report (825d6660c)
- docs(cmru): W1-INSTALLER round 2 report (3a8064552)
- docs(cmru): W1-INSTALLER round 1 report results (1054fde5a)
- docs(cmru): W1-INSTALLER report gate results (2fc5e7dca)
- docs(cmru): W1-CIU-ENROLL report, release-gate env fix (87e54f967)
- docs(cmru): W1-CIU-ENROLL report (46a29514e)
- docs(cmru): program plan — Wave 0 merged, Wave 1 sequential order, CLI-01 under W0-REL (fa402bd39)
- docs(cmru): file KI-59 (file: resume bump-commit subject match too loose) (53687365e)
- docs(cmru): W0-REL report - review fixes, merge, gate verdicts (3da4aa7e0)
- docs(cmru): W0-GATE report addendum (de87545f3)
- docs(cmru): W0-RETIRE report, review fixes (44c583c74)
- docs(cmru): W0-REL report - gate verdicts, coverage findings, deviations (4ba5c90fb)
- docs(cmru): W0-TESTER report gate verdicts (50de2b7d0)
- docs(cmru): W0-REL report; remove the continuation file (4fdc3ae90)
- docs(cmru): W0-RETIRE report (final) (c4d17b36b)
- docs(cmru): W0-GATE report (b60dbe1c4)
- docs(cmru): W0-RETIRE report (draft) (059241d83)
- docs(cmru): program 2026-10 plan (fix-up, retirement, adoption, 6.0.0) (baf0ea295)
- docs: discard contaminated Assay R2 outcomes (6882167d0)
- docs(cmru): file KI-54 (pre-existing red handoff dry-run test on main) (40f044ad8)
- docs(cmru): KI-53 report (4455cb6c3)
- docs(backlogs): file host zombie incident — cmru KI-52, assay B145, run-gate RG-83 (2d1db004f)
- docs(backlogs): W10 review nits (assay A-005 offline install, cmru KI-51 install order) (0c4b265e5)
- docs(cli-extended): file planned adoptions in each tool's backlog (W10) (c8a56ad8f)
- docs(ciu): SPEC-V8 draft.10 — T4-07 trust root in the controller's wheel; one grouped [admission] switch, default off; the ticket count mode and published count subset move into 8.0; enrollment proposal rev 4 (dstdns D-661) (1fe6e7564)
- docs(ciu): coverage memo §8 round-3 note; correct line cites in CIU-122/KI-49 (dstdns D-658) (fe0fb5364)
- docs(cmru): clarify tagged head baseline exclusion (2f3b64a62)
- docs(cmru): reconcile FEAT-03 release status (4efd5f334)
- docs: add tester-gate contract anchor (898447dc5)
- docs: apply fresh review to the testability doctrine and cmru KI-35 (851d1648e)
- docs: add mutation-testability design guidance; file cmru KI-35 (703505aa5)
- docs: preserve mutation timeout contract wording (3f391d6ea)
- docs: specify nested CLI group help behavior (7358159d2)

### Testing
- test(cmru): LANDPREP skip the ciu enroll render test while the extensions shim is active (959bd4019)
- test(cmru): CMRU-FLOOR: interactive extra floor assertion to 0.3.0 (cdf54a91d)
- test(cmru): skip estate-wide W3-ZERO tests in the isolated canary tree (aad6e70ac)
- test(cmru): W2-PKG5 doctor error-path coverage; black-box probe uses the suite interpreter path, not the image's installed cmru (e2387889b)
- test(cmru): W2-INTEG estate guards skip dangling symlinks in the canary sparse snapshot (review B2) (74505c9d0)
- test(cmru): estate guard minimum contract count applies to a full checkout only (2f03c240d)
- test(cmru): estate guard requires a sibling's contract only when it exists on disk (sparse canary snapshot) (dc71f9dd6)
- test(cmru): estate-scan sanity check tolerates the canary lane's sparse snapshot (fae4cf516)
- test(cmru): remaining resolve fakes supply the forge config (review B1 fallout) (a22ca4daa)
- test(cmru): resolve fakes load the forge config the way the real path does (e54742120)
- test(cmru): CLI-19 asymmetric option-value case (5f4869dfb)
- test(cmru): stop the registry test leaking the time-prefix env into later tests (d92c96ce1)
- test(cmru): the handler entry assertion follows the child's own distribution view (b3a929329)
- test(cmru): source-module handler entry is exit 3 without an installed distribution (D2) (b5abb94d7)
- test(cmru): cover the legacy parse_target_names None branch (W2-PKG0 coverage gate) (630669a9e)
- test(cmru): cover the unrenderable-value branch of _py_literal (60a18093e)
- test(cmru): cover extension scope analysis branches (9f777fccb)
- test(cmru): restore standards DinD tests lost in merge, cover blank events lines, widen canary skip guard (457e2628f)
- test(cmru): close coverage to 100% (REL-05/08/12 branches, seven arcs already missing on the integration branch) (969e9ee59)
- test(cmru): end-to-end suite sets its own git identity for in-process promotion (found by the coverage lane) (bd91df968)
- test(cmru): skip repository-root image/config tests in the isolated canary tree (aad0ecda4)
- test(cmru): cover signal-handler scoping and shared .cmru directory; docker standards pass case (f3ba542bf)
- test(cmru): keep the non-agent tests from the retired dedicated files (68884bb5c)
- test(cmru): real-git end-to-end release suite (REL-15, m24; plant/revert for REL-04/05/06/13) (9eaafed42)
- test(cmru): select explicit targets in handoff tests (0f96d124f)
- test(cmru): initialize unpromoted candidate fixture repo (5a8b636f5)
- test(cmru): initialize promotion failure fixture repo (ca663b6dd)
- test(cmru): initialize resume source repository (9aded85d2)
- test(cmru): isolate resume policy ordering (beb122cae)
- test(cmru): complete candidate tag fixture (e91b01fdc)
- test(cmru): avoid recreating candidate repo root (afefb38fa)
- test(cmru): initialize snapshot config fixture repo (d6dc05e74)
- test(cmru): unmask origin tag policy checks (119572c90)
- test(cmru): complete origin policy fixture (8dc9bf0c5)
- test(cmru): complete family snapshot config fixtures (7b30e65f7)
- test(cmru): stabilize merge tag tie timestamps (ee1ca832e)
- test(cmru): restore snapshot handoff environment (99956795f)
- test(cmru): stub snapshot handoff marker cleanup (d07fb4e7c)
- test(cmru): allow snapshot fetch before git preflight (2345fab36)
- test(cmru): match local tag listing row order (b4cda901c)
- test(cmru): stub parent release preflight (e0429b17b)
- test(cmru): normalize doc assertion whitespace (2aec743a9)
- test(cmru): stub cleanup in synthetic release (08e926129)
- test(cmru): scope release policy stub to synthetic resumes (f913fba7f)
- test(cmru): stub sidecar cleanup in fake release cases (48899a6ec)
- test(cmru): stub release refusal marker cleanup (18d11ff6d)
- test(cmru): assert full origin tag advertisement (d45ad82a2)
- test(cmru): use canonical release tag in refusal case (0e1986bcb)
- test(cmru): assert release diagnostics on stderr (945d4f1c5)
- test(cmru): assert release refusal on stderr (8d882526c)
- test(cmru): assert publish race diagnostic on stderr (3ea2baf20)
- test(cmru): cover concurrent release identity changes (406030bfc)
- test(cmru): supply abandon tag inspection facts (2ef45bb06)
- test(cmru): intercept leased abandon deletion (82edf2aef)
- test(cmru): intercept leased candidate deletion (5b52ace34)
- test(cmru): model local tag presence checks (8cd2452b8)
- test(cmru): avoid pinning retained scan count (0f7c5e39f)
- test(cmru): update abandon remote push fixture (280601f3d)
- test(cmru): isolate release snapshot writer (28e1e700b)
- test(cmru): stub origin tags in release harnesses (eb759fcfa)
- test(cmru): declare unmanaged release assets (203a1e944)
- test(cmru): stub origin tags in launcher failure (463f77471)
- test(cmru): include cleanup release asset inventory (2d69cf933)
- test(cmru): include release tag format preflight (f742cbacd)
- test(cmru): model tag preflight in push warning (663778e83)
- test(cmru): include strict tag ref checks (7a0e6d545)
- test(cmru): assert ambiguous package 404 wording (8d96f9a2b)
- test(cmru): fail closed on malformed tag refs (05cbc37d4)
- test(cmru): match malformed ref diagnostic (a42623899)
- test(cmru): allow safe recheck short circuit (7649f9d9a)
- test(cmru): match cleanup preview version (ad2762e38)
- test(cmru): request captured cleanup output fixture (c7689c79a)
- test(cmru): expect local tag outcome recheck (c8760ec14)
- test(cmru): accept cleanup dry-run keyword (3997195b7)
- test(cmru): isolate abandon remote boundary fixtures (efa7d4e94)
- test(cmru): assert legacy workspace record purpose (5311ba1c8)
- test(cmru): supply release github config fixtures (a9bf5b58d)
- test(cmru): remove secret backup ordering assumption (1ffb26925)
- test(cmru): align release gate loader mock (0a7f20469)
- test(cmru): checkpoint legacy release resume fixture (cae5f9e3a)
- test(cmru): create candidate source root fixtures (d5adfcd15)
- test(cmru): initialize release tag fixture head (6a02f2d60)
- test(cmru): inspect hook directory within git call (9c381ccee)
- test(cmru): check release changes in a git repo (e88a5df83)
- test(cmru): include token in release config fixture (3eeb95316)
- test(cmru): match Assay first-parent diagnostic (fcaaac728)
- test(cmru): prepare origin facts before moving local tag (14f650fdc)
- test(cmru): pass explicit argv to baseline checker (4bbdb5e26)
- test(cmru): assert cleanup plan is applied (caece5b17)
- test(cmru): provide saved scope to resume fixture (05e0549e9)
- test(cmru): match tag push transport invocation (308987ba4)
- test(cmru): isolate malformed scope remote guard (c1a62ee02)
- test(cmru): validate legacy transaction child fixture (d537f6feb)
- test(cmru): account for cleanup plan dispatch (5177e6a49)
- test(cmru): assert cleanup preview identity handoff (ca5126809)
- test(cmru): match successful tag deletion calls (ea8dc1e36)
- test(cmru): align abandon fixtures with remote preflight (7b799b776)
- test(cmru): align cleanup fake with clean-step contract (700f0f936)
- test(cmru): cover overflowing tester CPU exponents (53757b2a2)
- test(cmru): use valid tester CPU resolver values (4324e57c1)
- test(cmru): cover malformed build coordinates (cf37ed112)
- test(cmru): model existing Git common directory (fad90a5a9)
- test(cmru): close CLI mutation survivors (c83db8862)
- test: cover tester gate cgroup refusal (e26f35c5e)
- test: supply registered agent dry-run default (1588856cc)
- test: cover remaining observable CLI semantics (046bf12c9)
- test: cover CLI semantic boundaries for mutation resume (07b38d541)
- test: cover cli-extended mutation fixture copy (7774d1561)
- test: include estate manifests in CMRU fixture (4e4d9e6b9)
- test: harden CLI semantic checks and transaction context (9b2273d58)
- test: cover CMRU CLI branch alternatives (635decab3)

## [5.5.0] - 2026-09-26
<!-- cmru: generated -->
<!-- cmru: source-end=456164d528b11adea23b8812094bb510d4d5cfb4 -->

### Added
- feat(cmru): adopt age-windowed version tracking estate-wide (910b151d)
- feat(cmru): add age-windowed version resolution (dddf988e)

### Fixed
- fix(cmru): include estate manifests in gate fixtures (3b0254ff)
- fix(cmru): split release R2 from main-based assay lane (3e94c6d4)
- fix(cmru): resolve child worktree project configs correctly (0e96f960)
- fix(cmru): map credential policy fields correctly (2bcd3ad9)
- fix(cmru): reject empty registry URL fragments (441696f7)
- fix(cmru): close version resolver review gaps (1427dbf6)
- fix(cmru): exclude strict Go pseudo-version bounds (417e5c46)
- fix(cmru): timebox and resume mutation campaigns (57ba11d3)
- fix(cmru): handle Go pseudo-versions and workspace rollback (c3b3a692)
- fix(cmru): prepare external versions during dry-run (3629bf12)

### Changed
- merge(cmru): FEAT-03 age-windowed version resolution (325736a1)
- Merge CIU CMRU shared workspace instance (bf02c233)
- doc(cmru): add backlog KI-29 — Release abandonment needs a first-class (239ee8c5)
- test qualify shared worktree and deterministic properties (b6ce9752)
- test CMRU workspace listing mutation survivors (0da8f158)
- fix shared CIU and CMRU workspace ownership review (84b7919d)
- Share native Git worktree inventory across CIU and CMRU (b9cad87c)
- Adapt dry-run test to project scope preflight (61ff5e9d)
- bound mutation candidates and document gate liveness (343d17e7)
- harden workspace lifecycle and gate oracles (8d634211)
- Merge branch 'main' into feat/ciu-cmru-workspace-instance (15e1a346)
- cover transaction failure branches (4115f9e7)
- ci: raise serialized tester gate memory ceiling (e518a9fd)
- Implement CIU CMRU workspace instance plan (d1eb9877)

### Documentation
- docs(cmru): specify registry URL and redirect limits (e97803f8)
- docs(cmru): record FEAT-03 gate result (9a7ef680)
- docs(assay): close v7 release records and log Wave C findings (36723684)

### Testing
- test(cmru): cover rolling age cutoff and evidence boundaries (bbb9205d)
- test(cmru): normalize documented gate contract whitespace (7041dc84)
- test(cmru): make mutation witnesses deterministic (b399fa95)
- test(cmru): cover empty root version resolution (e4f34c0c)
- test(cmru): close mutation review survivors (b10bc5b0)
- test(cmru): cover registry edge paths (e5b9e3de)
- test(cmru): keep npm target declared in malformed lock case (beaeaf0f)
- test(cmru): align resolver diagnostic assertion (e66d661c)
- test(cmru): accept missing-host URL diagnostic (d323659f)
- test(cmru): model killed mutation exit code (5951dc85)
- test(cmru): cover mutation resume timeout policy (b27c252a)
- test(cmru): close Go age evidence mutation gaps (7b76df47)
- test(cmru): cover Go workspace detection errors (cb2a32ab)
- test(cmru): exercise remaining Go failure branches (ccc83d2a)
- test(cmru): cover Go proxy missing metadata paths (9dd4b535)
- test(cmru): exercise strict versions config loader (687cce59)
- test(cmru): cover version config dispatch edges (94d07303)
- test: preserve CMRU documentation link fixtures (5e8eb9b5)
- test: include shared worktree library in CMRU fixtures (f5b32813)
- test: isolate CMRU runtime-kind validation (6d8a5e06)
- test: close final CMRU mutation witnesses (7b7b51a6)
- test: close CMRU mutation survivors and Git spawn retries (67c45c8d)
- test(cmru): assert dry-run consumes prepared version (521c6d65)

## [5.4.1] - 2026-09-19
<!-- cmru: generated -->
<!-- cmru: source-end=39c2a8f94c42965ad3bd07570580a2811ab34426 -->

### Fixed
- fix(cmru): resolve central config for project runner steps (06f1d19c)

### Testing
- test(cmru): cover central runner project mismatch (39c2a8f9)
- test(cmru): pin runner context in local config contract (1ebacd54)

## [5.4.0] - 2026-09-19
<!-- cmru: generated -->
<!-- cmru: source-end=240caa0f7776390a902f58e7c1c32ee69e176902 -->

### Added
- feat: add estate cli version compatibility (05f373a4)

### Changed
- Merge branch 'feat/estate-cli-version-20260919' (0795ebb9)
- cmru: retain declared release gate evidence (1e149e49)

## [5.3.1] - 2026-09-19
<!-- cmru: generated -->
<!-- cmru: source-end=32950335ea21e1b22f9dea04920cfb1a6a69246d -->

### Changed
- cmru: promote release candidates after publication (1a7b5941)
- merge: adopt contextual cmru configuration (f4151963)
- cmru: complete contextual config migration fixes (3af75077)
- cmru: adopt contextual config and positional targets (16961d15)
- chore: land run-gate root and dev-gates migration (41c1cafb)

### Documentation
- docs: record cmru and isolated gate lane plans (6091cfef)

### Testing
- test: declare gates tier in cmru config fixtures (8c56f6b3)

## [5.3.0] - 2026-09-17
<!-- cmru: generated -->
<!-- cmru: source-end=32511a4273f266bb202030da18056b461f79c2e6 -->

### Added
- feat(skills): add canonical single-tool skills for ciu, run-gate, assay, cmru, cgprofile (33c0b0c2)

### Fixed
- fix(skills): repair defects found by independent review of new canonical skills (abcb6e27)

## [5.2.2] - 2026-09-16
<!-- cmru: generated -->
<!-- cmru: source-end=2bc07098c881d10ecbb6cdc522d3c20a39a9abdb -->

### Fixed
- fix(cmru): preserve ignored caller content during cleanup (6b476268)
- fix(cmru): preserve dirty caller main during release cleanup (d775bb40)

### Changed
- refactor(gates): consume assay from selected worktree source (cd4d19b0)
- review(cmru): final dirty-sync adversarial acceptance (b1150e6d)

### Documentation
- docs(cmru): clarify external assay refresh scope (f1d54948)
- docs(gates): close stale assay pin guidance (a8f04686)
- docs(cmru): record release sync final review (443e4d75)
- docs(cmru): record cleanup fix verification (f6972c98)
- docs(cmru): record dirty-main cleanup review (48e99c7f)

### Testing
- test(cmru): collect interrupted rebase coverage (700ef5f8)
- test(cmru): isolate interrupted rebase fixture (2eff6bdd)
- test(cmru): replace rejected release sync survivor oracles (e224579c)
- test(cmru): close release sync mutation survivors (08692bf2)
- test(cmru): cover release sync defensive outcomes (164b114c)

### Fixed
- fix(cmru): refuse cleanup rebase from dirty caller `main` including ignored content, preserve its files/ref, and report the per-call cleanup reason on every release outcome

## [5.2.1] - 2026-09-13
<!-- cmru: generated -->
<!-- cmru: source-end=188a67259c4394c67214613a1ba9067562b79b11 -->

### Fixed
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 6.1.0 -> 6.1.1 (assay-v6.1.1) (dd8b07f1)
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 6.0.0 -> 6.1.0 (assay-v6.1.0) (ec868f14)

## [5.2.0] - 2026-09-09
<!-- cmru: generated -->
<!-- cmru: source-end=617d387ed5b6481cd1d2d85561269dc78d40c8d1 -->

### Added
- feat(cmru): retain release logs+artifacts by DEFAULT, --discard-*-on-release opts out (f3713a8b)

### Fixed
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 5.2.0 -> 6.0.0 (assay-v6.0.0) (ec0bc47f)
- fix(cmru): backlog sweep -- KI-19/20/21/23/25, all verified live (8e3d1ae7)
- fix(cmru,ciu,nyxloom): re-pin stale assay gate zipapps to 5.2.0, file KI-27 (583faad7)

### Documentation
- docs(cmru backlog): KI-26 -- get-py cannot render any project's get.py from an installed cmru (61c842d7)

### Testing
- test(cmru): kill the workspace_purpose two-part-branch survivor (617d387e)

## [5.1.0] - 2026-09-08
<!-- cmru: generated -->
<!-- cmru: source-end=34d0717ae7f4039111b8aade8f132f16ea2a5a53 -->

### Added
- feat(cmru): get.py enroll -- bare-host enrollment for every rendered installer (KI-24) (745046b5)

### Fixed
- fix(cmru): KI-24 review fix -- warn on silent multi-key coexistence, file KI-25 (ed511ddb)
- fix(run-gate): estate-wide sweep of environment="host" lanes broken by RG-43 (f62642c6)
- fix(cmru): run-gate.toml's own assay pin was missed by tool-deps --refresh (6121eec9)
- fix(cmru,run-gate): RG-29 -- cmru/run-gate.toml's assay pin still named the vanished 2.2.0 sidecar (0ad5372d)
- fix(run-gate): RG-1 conjunction overrides forwarded + override-reachability guard (d0401ed0)

### Changed
- chore(cmru): tool-deps --refresh assay -- 5.0.0 -> 5.1.0, including run-gate.toml's own pin (a4addfc5)
- chore(cmru): tool-deps --refresh assay -- 4.1.0 -> 5.0.0 (bc4fb12a)
- backlog(cmru): file KI-23 -- generate_release_changelog never detects a hand-authored `- UNRELEASED` draft section, duplicates instead of folding (8d7aa615)
- chore(cmru): re-pin the judge 2.3.0 -> 4.1.0 (run-gate rev 33 passes --resume/--progress, floor 2.4.1) (b36c6925)
- backlog(cmru): file KI-21, KI-22 -- worktrees crash on a slash-less release branch; a build failure leaves an orphaned tag (8e200938)
- backlog(cmru): file KI-20 -- status/release ahead-of-origin check reads shared local main, no --ref override (f6b386f2)
- chore(consumers): repin assay-v2.3.0 (841d89c8)
- Merge branch 'main' into run-gate-rg-sweep (72cc1f47)
- run-gate RG-20: resource-aware admission — slice RAM budget + shared-infra locks (5b7535bc)
- run-gate RG-10: declared artifacts + evidence-path disclosure on every lane exit (6f859529)
- chore(deps): repin consumers to released assay 2.2.0 (42b6a0de)

### Documentation
- docs(cmru): KI-24 implementation REPORT -- per-oracle evidence + gate verdict (35d312c3)
- docs(cmru): plan KI-24 -- get.py's enroll subcommand (dc86a828)
- docs(ciu,cmru): host enrollment rev 2 for both lines -- ciu host enroll (two steps, no token/callback), v8 SPEC-V8 draft.7 S7.2.4 + V8-29, v7 SPEC.md S14.7 backport, cmru KI-24 get.py enroll subcommand, proposal rev 3.4, round-4 review prompt (b19880bc)
- docs(run-gate): RG-13 adoption hygiene + estate budget↔timeout sweep (df5c9c10)

## [5.0.0] - 2026-08-23
<!-- cmru: generated -->
<!-- cmru: source-end=6711d260974f859dacd947db6cffbdc0511f19da -->

### Added
- feat(cmru): cmru init guided scaffolding + wheel-shipped templates (2f2cd234)
- feat(cmru)!: tester-gate cgroup-parent is DECLARED-CONFIG — supersedes the fallback tier (223e0bb0)
- feat(cmru): declared cgroup-parent fallback tier for bare-host gate runs (b76bb2d3)

### Fixed
- fix(cmru): adversarial-review round — forward-var floor, io-preflight wiring tests, explicit-empty convention, probe honesty (98a27f42)

### Changed
- backlog: file run-gate adversarial-review findings — RG-1..14 (new backlog), cmru KI-19 (mutation skip emits no evidence), assay B011 (stale cross-tool wiring example) (75593bcc)

### Testing
- test(cmru): pin the write-loop/validate mkdir contract site-scoped (6711d260)
- test(cmru): kill the 13 mutation survivors from the release-gate campaign (e8edb08b)
- test(cmru): restore 100% branch coverage over the tester-gate/init wave (b2470223)
- test(cmru): xdist-safe tester-gate main tests — declared cgroup-parent model, unscoped-launch contract, forward var via CMRU_TESTER_CGROUP_FORWARD_VAR (9ea87a32)

<!-- cleared 2026-09-09: this was a stale, never-renamed `[Unreleased]` draft
     block sitting between [5.0.0] and [4.1.1] -- everything it described
     (get.py enroll/KI-24, cmru init scaffolding, tester-gate cgroup-parent
     DECLARED-CONFIG) is already captured in the real [5.0.0]/[5.1.0]
     sections above. Found stale while auditing for unreleased ciu/cmru
     work on 2026-09-09; this is the exact failure mode this file's own
     process note (top of file) describes -- removed rather than folded
     since the detail duplicated what [5.0.0]/[5.1.0] already say. -->

## [4.1.1] - 2026-08-22
<!-- cmru: generated -->
<!-- cmru: source-end=a1f7288b68e2281b9e0d58dcb7681ac7b98d2324 -->

### Changed
- run-gate(cmru): mutation lane skips with notice when the source diff vs the verified-ancestor release tag is empty — a src-unchanged release is ungatable otherwise (d9d9f541)
- run-gate: estate-wide adoption as SSOT test definition (CIU-40 adoption half) (4c6eb2b6)
- cmru(FEAT-03): DECIDED contract — cmru versions {refresh,check}, cmru.orchestration.toml schema (window+pins+resolved state), python+npm+go, per-project cmru.toml overrides, explicit-flag-only build integration (8819ce67)
- cmru(FEAT-03): proposed — central version determination as a dated constraints artifact (uv --exclude-newer age window, explicit refresh, cmru-distributed, ciu-independent) (fbead753)

## [4.1.0] - 2026-08-19
<!-- cmru: generated -->
<!-- cmru: source-end=0b920f806b4aedcc12014ebb028b917858450de0 -->

### Added
- feat(cmru): ciu-align KI-16 naming (flat 1:1) and fix KI-17 gate env preflight (2df06459)
- feat(cmru): S15 declared tool dependencies, and three checks that are not one (9c056def)
- feat(cmru): KI-13 unchanged reasons, KI-14 dry-run parity, KI-15 backup cleanup (8248fcc2)
- feat(cmru): KI-12 release-plan integrity, KI-16 transaction naming (cab5da5d)
- feat(cmru): add pinned Assay gate lane (97ecfb97)

### Fixed
- fix(cmru): mutation gate diffs previous release tag, not origin/main (KI-18) (0b920f80)
- fix(cmru): kill the last two mutants -- one weak assertion, one equivalent (d3b7212f)
- fix(cmru): S15 -- a 404 is not a bootstrap, and four smaller conflations (4be6adea)
- fix(cmru): keep Assay rigor bounded by its snapshot contract (4b8009d5)
- fix(cmru): make promotion retry bound explicit (a230070b)
- fix(cmru): reject disappeared retained artifacts (61f1b570)
- fix(cmru): preserve race-safe retention finalizer (7932471d)
- fix(cmru): restore retained outputs across filesystems (ba28e795)
- fix(cmru): rollback retained outputs after move failure (3fd573c0)
- fix(cmru): preflight release retention atomically (356bb9f8)
- fix(cmru): report missing wheel metadata (10b21e46)
- fix(cmru): fail closed on malformed Consul read values (033a5667)
- fix(cmru): reject invalid desired signatures (9a0f7269)
- fix(cmru): declare Assay test import environment (2acb96e9)
- fix(cmru): reject ambiguous release artifacts (d0cb9248)
- fix(cmru): reject unknown version bump levels (3fea6521)

### Changed
- chore(cmru): refresh assay tool-dependency pin 1.0.0 -> 2.1.0 (S15 freshness) (02836036)
- backlog(cmru): KI-12..KI-16 shipped; KI-17 stays open (5c671413)
- merge(cmru): KI-12..KI-17 and S15 tool dependencies (712ca915)
- review(cmru): adversarial review of S15 tool dependencies (e2c8a137)
- review(cmru): adversarial review of KI-12/KI-16 -- the fourth tag state (390e0508)
- backlog(cmru): correct KI-12(b) -- the two-state rule was wrong (1d4a1991)
- backlog(cmru): KI-12..KI-16 -- five findings from assay's 2.1.0 release (db09ada9)
- Merge commit '525af743' (6a69ac16)
- Merge commit 'a230070b8b9d553882af1d8c567513855e459a8a' (d5e1858b)
- Merge commit 'e08f93c1' (8446bb8f)
- Merge commit '978d4a41b0f3344f43e88e4b00c4df2c4cb88bcd' (85545d90)
- Merge commit '8244d51c71c9ff2cae7d86cb1818f334fd1a7018' (03cdde4b)
- Merge commit '0b9264e52fa8b297f0ec20463c7c47f184d27f9d' (6454b93c)
- Merge commit '5ae43f04' (4868229f)
- Merge commit '4e72041a0c0878463dc40849513daa01eaaf58b0' (9dac40dd)
- Merge commit 'c65501d8' (58352b7b)
- Merge commit '8a1f9b908c0319b76b44e43a64f82dc9e78c9b69' (24d8cace)
- Merge commit '9cf15031' (aeb70972)
- Merge commit '57cbd7ba' (0aea8060)
- Merge commit '786bf1bd' (60da769d)
- Merge commit '61f1b570' (5fbf3dff)
- Merge commit 'b38c7944' (b82972c5)
- Merge commit '7932471d' (10f5fed5)
- Merge commit 'e0ed459f' (99a81532)
- Merge commit '722715d8e52b2e719e090598efd6305431df358b' (d7110190)
- Merge commit 'c0170dd8' (7ca011bb)
- Merge commit '94f95530' (e82066b1)
- Merge commit '8a84b7d64f0a780d61ef08627427a1a7b37bbf6b' (6074ad2a)
- Merge commit 'b28b39b1' (defb62a5)
- Merge commit '4cd619d5' (60b7898d)
- Merge commit 'a4a38f0b4e47a8d892b18672135218a63986b2bf' (c66b67a0)
- refactor: require supported tomllib runtime (a4a38f0b)
- Merge commit 'ba28e795' (80aa8deb)
- Merge commit 'e3d3a33c' (faa8c85d)
- Merge commit '1231349719d9e0007dc38ca9446e8793ac5817c8' (f867e516)
- Merge commit '80fbe7e1' (9d7456a9)
- merge(cmru): review final CLI refusal dispatch (cdbae62f)
- merge(cmru): review CLI refusal safety coverage (0803964e)
- merge(cmru): review runtime residual safety coverage (e57f4a12)
- merge(cmru): review final residual contracts (b35e1d83)
- merge(cmru): review final config transaction policy coverage (4b23557c)
- merge(cmru): review high impact release coverage (841bb303)
- merge(cmru): review residual config transaction coverage (50901a43)
- merge(cmru): review final operational residuals (68ebe752)
- merge(cmru): review top-level cleanup dispatch coverage (b95f28e9)
- merge(cmru): review high-risk retention coverage (505b3c8c)
- merge(cmru): fail closed on malformed wheel metadata (0799eaf4)
- merge(cmru): review CLI cleanup coverage (f7b04b52)
- merge(cmru): review residual operational coverage (61636df0)
- merge(cmru): review CLI operation safeguards (57ca2f11)
- merge(cmru): review transaction retention coverage (0dc0b0c5)
- merge(cmru): review config version coverage (7f0c92f2)
- style(cmru): remove test trailing blank (9266e9b6)
- merge(cmru): review config transaction safety coverage (7f9b3c47)
- merge(cmru): review version runner coverage (02419602)
- merge(cmru): review runtime contract coverage (c883968f)
- merge(cmru): review CLI dispatch protocol coverage (8479dbb8)
- merge(cmru): review runtime boundary coverage (f2c625b2)
- merge(cmru): review smaller boundary coverage (b249f6c8)
- merge(cmru): review operational refusal coverage (fed4fdfb)
- merge(cmru): review CLI dispatch coverage (24d4b6c3)
- merge(cmru): review high residual boundary coverage (a63274c5)
- merge(cmru): make abstract contracts explicit (759eaca4)
- merge(cmru): review remaining runtime coverage (582f59ed)
- merge(cmru): review remaining release transaction coverage (f65c15cd)
- merge(cmru): review 100 CLI config coverage (66e20000)
- merge(cmru): review 100 runtime coverage (02c78165)
- merge(cmru): review exhaustive release agent coverage (bba48724)
- merge(cmru): review exhaustive config runtime coverage (df57ca9b)
- merge(cmru): review final runtime release coverage (b7b20a1f)
- merge(cmru): review final build release coverage (7df31477)
- merge(cmru): review final non CLI coverage (0089914d)
- merge(cmru): review final release transaction coverage (869a5f85)
- style(cmru): remove test eof whitespace (6ca7caf2)
- merge(cmru): review remaining release core coverage (8651ad13)
- merge(cmru): review CLI release orchestration coverage (3c9cd635)
- merge(cmru): review CLI cleanup coverage (f9c7209a)
- merge(cmru): review deep runtime coverage (cabd06c7)
- merge(cmru): review deep release transaction coverage (9abc1f26)
- merge(cmru): review execution boundary coverage (0144698a)
- merge(cmru): review artifact release coverage (6ae4ffd7)
- merge(cmru): review agent controller coverage (22787d06)
- merge(cmru): review release boundary coverage (2642d4de)

### Documentation
- docs(cmru): scope CONTRIBUTING to cmru, point elsewhere for the general (7c8a7265)
- docs(cmru): CONTRIBUTING -- what actually bites you, and KI-17 (a8e66f04)

### Testing
- test(cmru): gate complete mutation and coverage evidence (c499f4fb)
- test(cmru): enforce Assay coverage mutation and canary gate (0fd3dd36)
- test: cover agent status optional dispatch branches (e11d4322)
- test(cmru): cover existing unknown worktree branch (525af743)
- test(cmru): close final CLI branch alternatives (005c2455)
- test(cmru): cover remaining CLI branch alternatives (e08f93c1)
- test(cmru): cover final non-cli branch contracts (978d4a41)
- test: close non-cli release and rollout branches (8244d51c)
- test(cmru): cover final CLI branch alternatives (e19776db)
- test(cmru): cover CLI branch alternatives (cae9788e)
- test(cmru): assert handler release contracts (0b9264e5)
- test(cmru): cover CLI defensive boundaries and module guard (cdfe164e)
- test(cmru): cover runtime branch alternatives (ff5b18c2)
- test(cmru): cover empty child release result (2151b243)
- test(cmru): cover child release completion paths (5ae43f04)
- test: close final dependency and standards branches (4e72041a)
- test(cmru): cover release launcher exception boundary (32f6f026)
- test(cmru): cover release behind-main path (c65501d8)
- test: close dependency and version branch paths (fbf10c8b)
- test: isolate output presentation environment state (8a1f9b90)
- test(cmru): cover behind-main build warning (489f1dd5)
- test: cover core parser and public guard paths (7e5c3bf2)
- test(cmru): cover release revert outcomes (9cf15031)
- test(cmru): close small operational module gaps (57cbd7ba)
- test(cmru): cover release output retention dispatch (fdd45772)
- test(cmru): cover no-tag release refusal (786bf1bd)
- test(cmru): cover sequential no-build release paths (b38c7944)
- test(cmru): cover publish dispatch and pagination (e0ed459f)
- test(cmru): cover public module entrypoints (7cd74084)
- test: correct atomic cleanup and cli guard witnesses (722715d8)
- test: cover small non-cli operational paths (5ed92884)
- test(cmru): cover transaction collision and cleanup races (1091a122)
- test(cmru): close final runtime residuals (c0170dd8)
- test(cmru): cover CLI pagination and asset dispatch (94f95530)
- test: cover resolver and agent operational edges (8a84b7d6)
- test(cmru): cover remaining CLI no-op guards (b28b39b1)
- test(cmru): cover runtime and operational residuals (4cd619d5)
- test: cover remaining config validation branches (de948030)
- test(cmru): cover resumed release cleanup path (e3d3a33c)
- test: cover config and changelog validation paths (12313497)
- test(cmru): cover isolated build failure boundaries (31574cba)
- test(cmru): cover CLI control-flow clusters (f9f745fb)
- test(cmru): cover current CLI semantic gaps (b3022be4)
- test(cmru): cover release REST contracts (80fbe7e1)
- test(cmru): cover delegated CLI dispatch (dc8ada6d)
- test(cmru): cover final CLI refusal and dry-run paths (894b206e)
- test(cmru): cover small final operational contracts (bfa0717d)
- test(cmru): assert cleanup refusal messages (5d11fc13)
- test(cmru): cover final dispatch and variant contracts (dd1cabad)
- test(cmru): cover CLI refusal safety contracts (ed39e7da)
- test(cmru): narrow release retention collision oracle (f98843d0)
- test(cmru): cover runtime residual safety contracts (cad03088)
- test(cmru): cover final residual contracts (436fb20f)
- test(cmru): cover release and cleanup dispatch paths (659bfced)
- test(cmru): cover final config transaction policies (cd65b55f)
- test(cmru): cover high impact release residuals (dab68f1a)
- test(cmru): cover semantic build and worktree dispatch (bfa3e4ac)
- test(cmru): cover residual config transaction version paths (d466e0f0)
- test(cmru): cover final operational residuals (c0db4dd5)
- test(cmru): cover release dispatch boundaries (bc4778a6)
- test(cmru): witness cleanup credential refusal boundary (18f95e8b)
- test(cmru): make retention rollback oracle explicit (67003d13)
- test(cmru): cover top-level cleanup and transaction dispatch (eaa7f2f8)
- test(cmru): cover bundle changelog residuals (aacf4a85)
- test(cmru): cover high-risk residual contracts (6632377a)
- test(cmru): cover cleanup source operations (c9953ed8)
- test(cmru): cover final config version transaction contracts (d7e85079)
- test(cmru): cover operational residual outcomes (bc6fc42c)
- test(cmru): name mount mapping witness accurately (8cd33f54)
- test(cmru): witness untagged mutation refusal (d01a0745)
- test(cmru): cover residual operational refusals (35dcf4d8)
- test(cmru): cover residual config version contracts (53a4ec8f)
- test(cmru): cover cli operation safeguards (6371ce62)
- test(cmru): name retention witness accurately (528e3f85)
- test(cmru): cover transaction retention boundaries (deecfc98)
- test(cmru): cover config version orchestration (f5646af9)
- test(cmru): close cli controller refusal gaps (782ee401)
- test(cmru): strengthen config policy witnesses (0fa5dafe)
- test(cmru): cover controller and cleanup protocols (5228cd85)
- test(cmru): cover config transaction safety edges (cb92cbeb)
- test(cmru): cover version and runner contracts (2d3171f7)
- test(cmru): cover remaining runtime contracts (48339384)
- test(cmru): cover dispatch protocol modes (f6bf8105)
- test(cmru): cover agent controller boundaries (404dad37)
- test(cmru): cover remaining runtime boundaries (0b6d6632)
- test(cmru): cover smaller boundary modules (030ddc2a)
- test(cmru): witness ghcr cleanup refusals (8ff58a43)
- test(cmru): cover orchestration cleanup flows (c331f18e)
- test(cmru): tighten wheel metadata oracle (44ddbd2d)
- test(cmru): harden cli dispatch contracts (5460ba20)
- test(cmru): cover operational refusal paths (9341491d)
- test(cmru): authenticate transaction digests (8dd7b326)
- test(cmru): cover high residual runtime boundaries (acc6e778)
- test(cmru): execute abstract agent contracts (8051f6f7)
- test(cmru): assert sync refusal atomically (736623f5)
- test(cmru): cover remaining runtime boundaries (325d0fcb)
- test(cmru): cover remaining release transaction paths (90a3e797)
- test(cmru): cover remaining CLI helper branches (df07d219)
- test(cmru): deepen CLI and config contract coverage (c87887a8)
- test(cmru): deepen runtime boundary coverage (ecf05690)
- test(cmru): complete release transaction controller coverage (a1903e44)
- test(cmru): exhaust release transaction boundaries (961b4412)
- test(cmru): exhaust runtime build boundaries (3351fdad)
- test(cmru): cover exhaustive CLI dispatch branches (2d97e4dc)
- test(cmru): tighten malformed wheel oracle (3c5e6c83)
- test(cmru): use hermetic Python executable (92a29024)
- test(cmru): cover build and release boundary families (62785351)
- test(cmru): cover runtime release failure pairs (87870139)
- test(cmru): cover final CLI release dispatch paths (0155e4e9)
- test(cmru): cover final release transaction boundaries (de30963f)
- test(cmru): complete noncli boundary witnesses (a981cab8)
- test(cmru): cover final CLI config boundaries (1b0bbe96)
- test(cmru): isolate release asset fixture (ec54c816)
- test(cmru): remove ambient PATH assumption (bc37168a)
- test(cmru): deepen cleanup retention coverage (5f788053)
- test(cmru): cover cli release orchestration flows (a6192665)
- test(cmru): cover remaining release core boundaries (378e43f4)
- test(cmru): deepen runtime and handler boundaries (484b4cdb)
- test(cmru): deepen transaction lifecycle coverage (84cf0bd1)
- test(cmru): deepen config and controller CLI coverage (63e05f0d)
- test(cmru): cover execution boundary contracts (389069b4)
- test(cmru): cover core orchestration boundaries (dc0cd6d4)
- test(cmru): cover artifact and release boundaries (44b3085a)
- test(cmru): witness invalid consul base64 refusal (7c38798a)
- test(cmru): harden agent and controller behavioural coverage (fbb7d181)
- test(cmru): cover release boundary failures (747a11d2)
- test(cmru): cover CLI runner and gate boundaries (e09b6df6)

## [4.0.1] - 2026-08-16
<!-- cmru: generated -->
<!-- cmru: source-end=e126a1f73e239dd2dc33a51ca79cd5fb0c19cb01 -->

### Changed
- cmru: centralize estate release policy (2281181a)

## [4.0.0] - 2026-08-12
<!-- cmru: generated -->
<!-- cmru: source-end=9e98628c934f62fc08d1d89cfa9776b1f36a1fe0 -->

### Added
- feat(cmru)!: retain successful local build outputs (128a3da5)

### Documentation
- docs(cmru): record transaction self-binding defect (e320003f)

## [3.0.0] - 2026-08-12
<!-- cmru: generated -->
<!-- cmru: source-end=b5bd5497d2ba8a6322d3c595252de1a631432381 -->

### Added
- feat(cmru)!: consolidate strict release maintenance (b5bd5497)

## [2.0.1] - 2026-08-12
<!-- cmru: generated -->
<!-- cmru: source-end=8e6359e5c4519feee99a662d7c1e0efa804f7812 -->

### Fixed
- fix(cmru): make the estate shim select its explicit config (8e6359e5)

## [2.0.0] - 2026-08-12
<!-- cmru: generated -->
<!-- cmru: source-end=6abbc2e8933cd90007f8fc8cf41a5c23d02d432b -->

### Added
- feat(cmru)!: adopt strict portable project contracts (6abbc2e8)
- feat(cmru)!: enforce strict release framework (8dd0e416)
- feat(cmru): generate release history by default (df049c27)
- feat(cmru): generate marked project release history (fe40d0a1)
