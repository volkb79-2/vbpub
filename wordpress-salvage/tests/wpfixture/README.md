# WordPress salvage fixture

This directory is a CIU stack source for a disposable WordPress origin at
`http://127.0.0.1:18085`. The only published port is bound to loopback. MariaDB
and WordPress share a private network marked internal, so the containers have
no outbound network access. The images are pinned by tag and SHA-256 digest in
[ciu.defaults.toml.j2](ciu.defaults.toml.j2).

The origin contains 11 pages across English and German trees, nested and flat
menus, a tagged post, and three attachments. The orphan attachment appears in
the WXR without an inbound page link. The sitemap lists four pages.
`out/manifest.json` records logical content paths and the SHA-256 of the
normalized export.

## CIU lifecycle

Run these commands from the repository root:

```sh
ciu check --json
ciu up --dir wordpress-salvage/tests/wpfixture --dry-run
ciu up --dir wordpress-salvage/tests/wpfixture --healthcheck
ciu status --gate --dir wordpress-salvage/tests/wpfixture
./wordpress-salvage/tests/wpfixture/run.sh export
./wordpress-salvage/tests/wpfixture/run.sh down
```

CIU requires a repository-level `ciu.global.defaults.toml.j2` above this
stack. The current `/workspaces/vbpub` checkout has generated CIU identity
files but no such defaults template, so the commands above currently stop at
CIU root discovery. Once the checkout's CIU root configuration is present,
the commands operate on this stack directory; do not point this stack at a
different nested project's CIU root.

`ciu up` starts the database and WordPress services, then runs
[`hooks/post_compose_seed.py`](hooks/post_compose_seed.py). That hook installs
WordPress and runs WP-CLI from the pinned `wordpress:cli` image because the
WordPress server image does not include WP-CLI. It uses CIU-managed secrets
under `.ciu/secrets/`, stores its idempotency marker in a WordPress option,
sets the permalink structure, and writes normalized WXR and manifest files
under `out/`.

`run.sh` is a small wrapper around `fixture.py`. `up` and `seed` both call
`ciu up`; the hook seeds only when its WordPress option marker is absent.
`export` also calls `ciu up`, so the hook refreshes the export without
duplicating content. `status` calls `ciu status --gate --dir …`, and `down`
calls `ciu down`. CIU down preserves named volumes. Do not remove CIU volumes
manually or run project-wide `ciu clean`; use an isolated Mode-B CIU worktree
when a genuinely fresh instance is required.

## Pytest use

With the project's `tests/` directory on the import path, register the fixture
module in the project's root test configuration:

```python
pytest_plugins = ("wpfixture.fixture",)
```

```python
from wpfixture.fixture import export_path, manifest

def test_salvage(wpfixture):
    seed = manifest()
    assert wpfixture == seed["base_url"]
    assert export_path().is_file()
```

The `wpfixture_session` and `wpfixture` fixtures share the seeded site. Treat
its data as read-only; CIU down preserves its volumes between runs. If CIU or
the Docker daemon is unavailable, fixture startup skips through pytest (or
raises `unittest.SkipTest` when pytest is absent). `base_url()`, `manifest()`,
and `export_path()` expose the fixture outputs without contacting Docker.

Edit [content/seed.php](content/seed.php) for pages, menus, sitemap membership,
and robots exclusions. The child theme in [content/theme/](content/theme/)
renders the two shortcodes and injects the HTML base on `/base-links/`. Keep
the orphan out of page markup and preserve the route that serves the query
permalink directly. Run two CIU up/export cycles and compare the normalized
export SHA-256 values as described in [REPORT.md](REPORT.md).
