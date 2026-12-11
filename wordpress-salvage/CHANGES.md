# Changes

## Unreleased

- LIVE `wpfixture` lane now runs inside a CIU exec test-runner on the
  per-worktree bridge; no host port and no bare-host lane.
- Assay `coverage` lane instruments the CLI child (`tests/coverage_lane.sh` +
  `_cov_site/sitecustomize.py`), ratchets `fail_under` to 31.0 and adds the R3
  import-break canary.
- Seed hook reports the failing command and a bounded stderr tail; `_installed`
  uses `wp core is-installed` and the WXR guard counts distinct menu terms.
- `wpsalvage` package and CLI contract tests.
