# Changes

## [Unreleased]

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
