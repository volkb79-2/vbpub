# WordPress salvage fixture

This directory is a CIU stack source for a disposable WordPress origin. It
publishes NO host port: WordPress joins the CIU per-worktree bridge and the
canonical origin is `http://wordpress` (declared once in
[ciu.defaults.toml.j2](ciu.defaults.toml.j2) `[deploy.env.shared]` and rendered
into `WP_HOME`/`WP_SITEURL`). MariaDB and WordPress share a private network
marked internal, so the containers have no outbound network access. The images
are pinned by tag and SHA-256 digest in that file.

The origin contains 11 pages across English and German trees, nested and flat
menus, a tagged post, and three attachments. The orphan attachment appears in
the WXR without an inbound page link. The sitemap lists four pages.
`out/manifest.json` records logical content paths and the SHA-256 of the
normalized export.

## CIU lifecycle

Run these commands from the project root. The LIVE lane needs BOTH stacks: the
fixture and the idle runner that executes the tests.

```sh
ciu up --dir tests/wpfixture --deploy --healthcheck
# runner: the image that carries requests/beautifulsoup4 (see tests/runner/README.md)
RUN_GATE_TESTER_UNIFIED_IMAGE=tester-unified:local \
  ciu up --dir tests/runner --deploy --healthcheck
# exec prerequisite: Run-Gate reads ONLY <git-worktree>/ciu.global.toml (CIU-247),
# while CIU renders the identity file in this project directory
tests/wpfixture/ensure-run-gate-root.sh
# from the judged worktree, with the canonical origin:
WPSFIXTURE_BASE_URL=http://wordpress run-gate wpfixture
```

The `ensure-run-gate-root.sh` step is NOT optional and not a gate step: it
creates the machine-local, gitignored `ciu.global.toml` symlink at the judged
worktree root. Without it the exec resolver cannot derive the runner's
container name and `run-gate wpfixture` refuses before running anything.

CIU discovers its root through `ciu.global.defaults.toml.j2` in this project
directory, which is committed here; the commands above operate on this stack
directory. Do not point this stack at a different nested project's CIU root.

`ciu up` starts the database and WordPress services, then runs
[`hooks/post_compose_seed.py`](hooks/post_compose_seed.py). That hook installs
WordPress and runs WP-CLI from the pinned `wordpress:cli` image because the
WordPress server image does not include WP-CLI. It uses CIU-managed secrets
under `.ciu/secrets/`, stores its idempotency marker in a WordPress option,
sets the permalink structure, and writes normalized WXR and manifest files
under `out/`.

The hook seeds only when its WordPress option marker is absent; re-running
`ciu up` with the same volumes keeps the seeded site and refreshes the export.
CIU down preserves named volumes; use an isolated Mode-B CIU worktree and
`ciu clean` there when a genuinely fresh instance is required.

**Teardown on this checkout (measured 2026-12-12).** The containers this stack
creates carry no CIU ownership labels here, so `ciu down --dir tests/wpfixture`
answers `NOT stopping <name>: unlabelled (cannot be attributed to this worktree
instance)` and stops nothing; `ciu clean` refuses for the same reason. Stop and
remove them by their exact names (`docker stop`/`docker rm -f
wordpress-salvage-<env>-{db,wordpress,wpsalvage-live-runner}`), then
`docker volume rm wordpress-salvage-<env>-wpfixture_{db,wordpress}_data` if a
truly pristine stack is wanted. Re-running `ciu up --deploy --healthcheck` after
that provisions from scratch and is the only measured proof of the hook's
pristine-install path.

The staged seed payload is chmod'ed 0644/0755 by the hook before `docker cp`:
WordPress tests uploads with `is_readable` as uid 33, and a payload written under
a restrictive umask (`600`) fails every media upload with "Specified file failed
upload test" even though the files are present.

The old host-side `fixture.py`/`run.sh` pytest helpers were superseded by the
exec test-runner and were removed: a host pytest process cannot resolve the
container-only `http://wordpress` origin, and the runner lane owns the flow.

Edit [content/seed.php](content/seed.php) for pages, menus, sitemap membership,
and robots exclusions. The child theme in [content/theme/](content/theme/)
renders the two shortcodes and injects the HTML base on `/base-links/`. Keep
the orphan out of page markup and preserve the route that serves the query
permalink directly. Run two CIU up/export cycles and compare the normalized
export SHA-256 values as described in [REPORT.md](REPORT.md).
