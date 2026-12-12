# Changes

## Unreleased

- The `tests` lane writes its pytest coverage JSON to `.assay/tests-coverage.json`, not
  `coverage.json`: that path is reserved for the R1 lane's declared artifact, and a second
  producer there made run-gate's closeout re-verify the R1 verdict from the wrong
  measurement.
- `assay.toml`'s `judge.targets` list is kept in sorted order **on purpose**: assay
  records `judgment.r1.targets` sorted, and its campaign closeout compares the
  recorded policy against the declaration verbatim, so an unsorted declaration is
  answered `evidence_error` (assay backlog B654). The `coverage` lane now measures
  `__main__.py` instead of the zero-line `__init__.py`; re-measured 32.045%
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
