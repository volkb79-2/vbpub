# Changes

## Unreleased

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
