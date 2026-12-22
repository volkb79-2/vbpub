# Changes

## [Unreleased]

### Documentation
- The full-site archive route: a crawl cannot recover theme PHP (measured: a
  crawler-only salvage produced 0 PHP files), while an All-in-One WP Migration
  `.wpress` or an UpdraftPlus set obtained with WordPress **admin login only**
  carries the database, the theme and the plugins. Documents the two wp-admin
  routes, the smaller UpdraftPlus set when a host blocks a full export, and why an
  archive restores a site *as it was, including as broken as it was*
  (`docs/ARCHIVE-ROUTE-2026-12-17.md`). Documentation only: no code, test, lane or
  release input changed.

<!-- cmru: release history -->

## [0.1.0] - 2026-12-12
<!-- cmru: generated -->
<!-- cmru: source-end=144df9eac41ff5ffbd0efe05f07d82e32d37579f -->

### Changed
- _installed: a Docker failure that never reached WP-CLI is not "pristine" (f7485ce79)
- Seed hook: a pristine stack provisions end to end (payload modes, measured) (fe1d26c4c)
- Review round 2: the pristine-site verdict, per-lane coverage data, the guide step (c03c89cfa)
- run-gate.toml: one producer per coverage artifact path (aa6fbafbc)
- assay.toml: declare the coverage targets in sorted order, and record the rule (6c8f5c755)
- assay: measure __main__.py, not the zero-line __init__.py (whole-target refusal) (05c488c97)
- Review fixes for the LIVE lane and the coverage tier (8aada772d)
- wpsalvage: resolve the bare root correctly, and witness the B1 semantic fixes (357cb7c8b)
- assay: drop the superseded 22%/36-branch ratchet comment (24a25ddc9)
- B3 ratchet: fail_under 31.6, the measured 31.69 floor to one decimal (4d3f89f50)
- seed hook: place the WP-CLI one-shot on the host tier, refuse without one (ddab4d850)
- B2 docs: canonical runner origin, the exec runner README, and the interim image recipe (8f77856fe)
- B1/B2 docs and packaging: honest fixture README, project README/CHANGES, no phantom package data (7f2bcc38a)
- live test: tolerate the fixture legacy ?page_id link, assert everything else resolves (e36546f10)
- live test: the workspace pre-creates the mirror root, so publish force-replaces it (ef745fd6d)
- live test: publish the raw tree into the mirror before asserting index.html (7f8e2864d)
- assay: snapshot the whole worktree minus the estate symlink omissions (cf5855081)
- B3: instrument the CLI child and ratchet coverage to 31% (b39b3e1e7)
- B2 wiring: mount at the checkout path, import from the checkout, no argv subcommand (736a39e69)
- B2: live runner stack + exec lane on the per-worktree bridge (3f268df67)
- B1: install on a pristine site, and count DISTINCT menu terms (b68d2c3cb)
- B1: the fixture seed reports WHICH command failed and a bounded stderr tail (61dbb87de)
- Declare an assay coverage lane (R0+R1), not just a pytest --cov run (0fbf95294)
- Correct the live-lane rationale; name the intended exec-runner pattern (a32776ade)
- Wire the opt-in live fixture lane (b1438ead8)
- Adopt the deployed-instance config pattern for the fixture stack (f50a528de)
- Add the wordpress-salvage project (wpsalvage toolkit + ciu fixture) (dc2e44d37)

### Documentation
- docs: the CI gate proposal (topology, runner design, CMRU release gates) as agreed (3043d5bd2)

<!-- cmru: pending release notes begin -->
- The seed hook chmods its staged payload to 0644/0755 before `docker cp`. WordPress
  tests uploads with `is_readable` as uid 33, and a payload written under a restrictive
  umask landed `600` owned by the caller, so every media upload failed with
  "Specified file failed upload test". A pristine `ciu up --deploy --healthcheck`
  now provisions, seeds and exports end to end (measured 2026-12-12: 11 pages, 2
  menus, 8 menu items, 3 media, 1 post; health gate passed).
- The fixture guide records that this checkout's stack containers are unlabelled, so
  `ciu down`/`ciu clean` cannot attribute them; teardown is by exact name.
- The seed hook's `_installed` now decides from the probe's **exit status** and the
  absence of WP-CLI's own `Error:` line, not from the words "not installed" in the
  message. Measured against the pinned `wordpress:cli-3.0.1`: a pristine database
  exits 1 with NO diagnostic (the old substring test therefore aborted the hook
  before `core install`), while a bad password or an absent database exits 1 with
  `Error: …`. Both are now told apart, and a failure before WP-CLI runs (docker,
  network, secret) propagates.
- Coverage raw data files are per lane: `tests` writes `.assay/.coverage-tests`, the
  R1 lane `.assay/.coverage-r1`, so one lane can no longer combine or delete the
  other's data in the same worktree.
- The fixture guide names `tests/wpfixture/ensure-run-gate-root.sh` as a required
  step; without it `run-gate wpfixture` refuses before running anything.
- The `tests` lane writes its pytest coverage JSON to `.assay/tests-coverage.json`, not
  `coverage.json`: that path is reserved for the R1 lane's declared artifact, and a second
  producer there made run-gate's closeout re-verify the R1 verdict from the wrong
  measurement.
- `assay.toml`'s `judge.targets` list is kept in sorted order **on purpose**: assay
  records `judgment.r1.targets` sorted, and its campaign closeout compares the
  recorded policy against the declaration verbatim, so an unsorted declaration is
  answered `evidence_error` (assay backlog B654). The `coverage` lane now measures
  `__main__.py` instead of the zero-line `__init__.py`; re-measured 32.046%
  combined line+branch, `fail_under` stays 31.6.
- The LIVE lane's exec prerequisite is explicit: `tests/wpfixture/ensure-run-gate-root.sh`
  creates the machine-local `ciu.global.toml` symlink Run-Gate 25.10.0 reads.
- `tests/runner/README.md` records the reproducible image build (local base,
  `BUILDX_BUILDER=default`) and that the exec declaration's `image` is documentation.

- LIVE `wpfixture` lane now runs inside a CIU exec test-runner on the
  per-worktree bridge; no host port and no bare-host lane.
- Assay `coverage` lane instruments the CLI child (`tests/coverage_lane.sh` +
  `_cov_site/sitecustomize.py`), ratchets `fail_under` to 31.6 and adds the R3
  import-break canary.
- Seed hook reports the failing command and a bounded stderr tail; `_installed`
  uses `wp core is-installed` and the WXR guard counts distinct menu terms.
- `wpsalvage` package and CLI contract tests.
<!-- cmru: pending release notes end -->
