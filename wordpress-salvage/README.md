# wordpress-salvage

Salvage a WordPress site into a static mirror plus a CMS-agnostic content kit.

`wpsalvage` crawls a live WordPress origin into a raw tree, exports WXR, and
publishes a static mirror whose internal references are portable relative
paths. The published package is the wheel; `wpsalvage repoint` is deliberately
not registered yet (its semantic is recorded in `src/wpsalvage/cli.py`).

## Use

```sh
wpsalvage crawl --base-url https://example.org --work-dir ./salvage
wpsalvage publish --work-dir ./salvage
wpsalvage verify --work-dir ./salvage
wpsalvage export-wxr --work-dir ./salvage
wpsalvage report --work-dir ./salvage
```

Every verb answers `--help`; usage/config errors exit `2`, a failed operation
exits `1`, sum-checked downloads are the default and are not retried silently.
`--json` prints exactly one document on stdout and diagnostics on stderr.

## Full-site archives

A crawl sees only what the origin's web server serves, and a WordPress origin
*executes* its PHP — so no crawl can recover a theme's source. If you still have
WordPress **admin** access, a full-site archive (All-in-One WP Migration
`.wpress`, or an UpdraftPlus backup set) carries the database, the theme and the
plugins: strictly more than a crawl or a WXR can give you. `wpsalvage` does not
read those archives — obtain one out of band and import it with a WordPress-side
consumer. Why a crawl cannot get PHP, what an archive measurably carries, the two
wp-admin routes and the warning that an archive restores a site *as it was,
including as broken as it was* are in
[`docs/ARCHIVE-ROUTE-2026-12-17.md`](docs/ARCHIVE-ROUTE-2026-12-17.md).

## Gate

The release gate is Assay's `coverage` lane over `src/wpsalvage` (R0 command,
R1 line+branch coverage including the CLI child, R3 import-break canary) plus
the LIVE `wpfixture` lane that executes the tests inside the CIU runner
container. A hand-run `pytest --cov` is not a gate verdict.

```sh
# bring-up (once per worktree): fixture, runner, then the exec prerequisite
ciu up --dir tests/wpfixture --deploy --healthcheck
RUN_GATE_TESTER_UNIFIED_IMAGE=tester-unified:local \
  ciu up --dir tests/runner --deploy --healthcheck
tests/wpfixture/ensure-run-gate-root.sh

RUN_GATE_TESTER_UNIFIED_IMAGE=tester-unified:local run-gate coverage
WPSFIXTURE_BASE_URL=http://wordpress run-gate wpfixture
```

Run-Gate 25.10.0 resolves an exec container from `<git-worktree>/ciu.global.toml`
only (CIU-247); the rendered file is project-local, so `ensure-run-gate-root.sh`
creates the machine-local, gitignored symlink it reads.

The fixture topology and its stack commands live in `tests/wpfixture/README.md`;
the runner and its image requirement live in `tests/runner/README.md`. The CI
gate design is in `docs/PROPOSAL-CI-GATE-2026-12-11.md`.

## Layout

- `src/wpsalvage/` — crawl, extract, rewrite, publish, verify, WXR, CLI.
- `tests/` — hermetic unit/contract tests and the opt-in LIVE lane.
- `tests/wpfixture/` — CIU stack, seed hook, canonical origin.
- `tests/runner/` — the idle exec target for the LIVE lane.
- `docs/` — the full-site archive route and the CI gate proposal.
- `assay.toml`, `run-gate.toml` — declared lanes and their budgets.
- `cmru.toml` — release contract (`[github] token_source = "gh"`, SCM version).
