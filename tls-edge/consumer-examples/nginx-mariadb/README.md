# nginx-mariadb — a generic hardened nginx + PHP-FPM + MariaDB stack for tls-edge

A standalone CIU root serving a hardened **nginx** front end, a **PHP-FPM**
application and a private **MariaDB** database, published only through the
host-side `tls-edge` (Traefik). It is a consumer example and a starting point:
the domain set, the webroot content and the database passwords are supplied by
the operator and are never committed.

- **Public**: only `web` (nginx) joins the external `ingress_public` network and
  carries Traefik labels. The edge terminates TLS and routes the configured host
  names to nginx on container port 8080.
- **Private**: MariaDB is reachable only on the stack's internal (`internal:
  true`) Docker network. It publishes no host port and never joins the ingress
  network. PHP-FPM is reachable only from nginx on the same private network.
- **Hardening**: `php` always runs as the image's own `www-data` (uid 82) in
  `DOCKER_GID`, with `read_only`, `cap_drop: ALL` and `no-new-privileges`; `web`
  runs as `CONTAINER_UID:DOCKER_GID` — as root by default (DEC-024), with
  `cap_drop: ALL` plus the three capabilities its official entrypoint needs
  (`CHOWN`, `SETUID`, `SETGID`) to set up its cache dirs and drop workers to
  `nginx` (uid 101), and as a non-root user it needs none; `db` drops all
  capabilities except the five its entrypoint needs; job containers run as
  `CONTAINER_UID:DOCKER_GID` with `cap_drop: ALL`. All carry
  `no-new-privileges`, and `web` and `php` use read-only root filesystems with
  small tmpfs mounts. Only the two database passwords exist as secrets,
  generated once by CIU into the ignored `.ciu/secrets` store and consumed
  through `/run/secrets/*`.
- **Images**: the nginx, mariadb and php-fpm pins come from
  `versions/oci-images.json`, written by `cmru versions resolve` (nginx and PHP:
  newest stable release, age window 0 days; MariaDB: 14-day age window); the
  PHP image is built from `php/Dockerfile` (the official
  image does not bundle `pdo_mysql`; the image also carries `gd`, `exif` and
  `intl` and the production `php/zz-site.ini` settings).

## Quick start

Prerequisites: a running `tls-edge` owning the `ingress_public` network, the
domains' DNS pointing at this host, and `ciu` on `PATH` (or
`NGINX_MARIADB_CIU=/path/to/ciu`). Work from this directory.

```sh
ciu env generate                     # once per checkout: writes ignored ciu.env
./bootstrap.sh init                  # private bring-up; builds the local php image
./bootstrap.sh configure --domain a.example --domain www.a.example
# or import your own content folder or .zip (under imports/, gitignored):
./bootstrap.sh configure --domain a.example --import imports/site.zip
# opt-in only: an Apache-.htaccess SPA site (see "Relax profile (opt-in)" below)
./bootstrap.sh configure-relax          # reuse the recorded domain set
./bootstrap.sh configure-relax --off    # back to the strict default
./bootstrap.sh status
```

`configure` validates the domain set as bare DNS names (the first one is the
canonical domain, recorded beside the page in `site-config.json`), runs CIU mode
`configure` with **no edge surface**, waits for the seed job's receipt, records the applied set under
`.ciu/nginx-mariadb/run/domains.env`, and only then publishes with a normal
`ciu up` whose router rule covers exactly that set. `--import PATH` stages a
content folder or `.zip` into the webroot and derives the CSP from it instead of
installing the demo page (see below). `./bootstrap.sh up` re-ups with the recorded
set; it refuses if the last configure receipt is not `ok`.

The **relax profile** is an **opt-in** recorded in
`.ciu/nginx-mariadb/run/relax.env` — not a CIU mode, so it applies to every
render (`normal`, `init`, `configure`) once recorded, and `status` prints
`profile: relax (opt-in recorded ..., applied ...)` or `profile: strict`.
`./bootstrap.sh configure-relax [--domain HOST ...]` records it and publishes
with the normal `ciu up` (it runs no seed job and never writes into the
webroot); `./bootstrap.sh configure-relax --off` removes the record and
publishes again in the strict default. `up` and `configure` honour whichever
profile is recorded. The opt-in lives under `.ciu/`, so it survives `update`.

A bare `ciu up --dir .` publishes the fallback host `nginx-mariadb.<PUBLIC_FQDN>`
only (no configured set).

## Webroot: where content goes

CIU creates the webroot hostdir declared as `[nginx_mariadb.web.hostdir] html`
in `ciu.defaults.toml.j2` as `vol-web-html` beside this file
(`vol-<service>-<purpose>`) and owns it as `CONTAINER_UID:DOCKER_GID`
(mode 0775). Its absolute host path is what the compose template emits
(no path is hardcoded); `web` and `php` mount it read-only at `/var/www/html`.

**To serve your own site, put the files in `vol-web-html/`** — `index.php` and
`index.html` are served by nginx, `index.php` runs through PHP-FPM — or import a
folder or `.zip` with `configure --import PATH`. The `configure` step installs a
demo page (`index.php` + `site-config.json`) into the webroot and a demo table
into the database (the demo page mirrors the request's `Host` header and reads
the demo rows when you click "Read demo rows") unless content was imported.
Removing `index.php` and adding your own content replaces it. Content changes
need no restart; re-run `configure` to re-derive the CSP after changing the
webroot content.

Database data lives in the named Docker volume `db_data` (not a host
directory); `ciu clean` removes it together with the stack.

Content carrying absolute links to its original domain (and any `.htaccess`
host rules) must be scanned/converted with `scripts/httpdocs-relink/` from the
vbpub repository root before the stack serves it under a different domain. The
helper rewrites ordinary content links to root-relative paths, reports
canonical/domain-bound references and server-config host rules for manual
regeneration, and leaves third-party origins untouched; a file scan cannot see
database rows.

The webroot directory is gitignored (`vol-*/`). Files you place there must be readable by the
nginx worker (uid 101) and by php (uid 82): use `0644` files and `0755` directories (the
`configure` step seeds its own files `0644`). A restrictive umask (`0600`) or `0640 root:994`
leaves nginx unable to read them. See [docs/SECURITY.md](docs/SECURITY.md) for the root vs
non-root consequences.

## Modes

The relax profile is NOT a mode below: it is a separate opt-in recorded in
`.ciu/nginx-mariadb/run/relax.env` and exported as `NGINX_MARIADB_RELAX=1` to
the templates. Every mode renders whichever profile is recorded.

| Mode | What it renders | Public? |
|---|---|---|
| `init` | base stack + `ciu.compose.init.yml.j2` receipt job (db user connect proof) | no |
| `configure` | base stack + `ciu.compose.configure.yml.j2` seed job (demo table + page) | no |
| `normal` | base stack only, edge labels and `ingress_public` | yes |

Modes come from `ciu.global.defaults.toml.j2` (`[deploy.modes.*]`); the base
template branches on `ciu.mode.name`, so `init`/`configure` carry no label and
no ingress network (Compose cannot unpublish from an overlay — the mode decides
the block).

## Relax profile (opt-in)

Strict is the secure default. `./bootstrap.sh configure-relax [--domain ...]`
opts this stack into the relax profile for a site whose content is an Apache
`.htaccess` SPA (inline scripts and event handlers, external CDNs, uploads,
PHP calling external APIs). `./bootstrap.sh configure-relax --off` removes the
opt-in and publishes strict again. What changes in relax:

- **nginx** renders `templates/nginx-site.relax.conf.j2` instead of the strict
  template: the `.htaccess` rules are translated — a canonical-host 301 from
  every other configured host, `sitemap.xml` → `sitemap.php`, SPA fallback
  (`try_files $uri $uri/ /index.html`), the cache TTL map (index no-cache,
  fonts one year immutable, uploads one year, css/images one week), gzip, the
  `/uploads/` rule (static files only, no script execution, no dotfiles), the
  same five security headers, and a derived CSP: the scanner in
  `hooks/content_csp.py` derives the content's external origins and inline
  script/style needs from the webroot, and with no content or no recorded
  `csp.env` the template emits the generic strict-equivalent default. The
  canonical host for redirects is the **FIRST** `--domain` of the recorded set
  (pass `www.<site>` first to make www canonical).
- **compose**: php joins a normal (non-internal) `egress` bridge network so it
  can call external APIs, and php's `/var/www/html` webroot mount is read-write
  (`:rw`) so `uploads/` can be written; nginx's mount stays `:ro`, `db` stays
  on the internal `private` network only, and `web` keeps its `private` (+
  `ingress_public` when `normal`) membership. All container hardening (users,
  capabilities, read-only root filesystems, `no-new-privileges`, secrets, no
  host ports, db internal) is unchanged.
- **php image**: the local image adds `gd` (freetype/jpeg/webp), `exif`, `intl`
  and `php/zz-site.ini` (`display_errors = Off`, errors to container stderr,
  upload limits). The image tag is `nginx-mariadb-php:v2`; bump it whenever
  `php/Dockerfile` changes.

**Webroot uploads.** The upload directory (for example `vol-web-html/uploads/`)
must be group-writable by `DOCKER_GID` (mode `0775`, owner
`CONTAINER_UID:DOCKER_GID`) so php (uid 82 in `DOCKER_GID`) can write into it;
its content is operator data and is never shipped. **Mail relay** is not
configured: PHP `mail()` has no MTA, so a page that sends mail (for example
`senden.php`) fails until an SMTP relay is provided.

Read [docs/SECURITY.md](docs/SECURITY.md) "Relax profile (opt-in)" before
enabling it: the relaxed CSP weakens XSS defence, php can reach the internet,
and php can modify served content.

## Generic content import: `configure --import PATH` and the derived CSP

The stack ships no site content and no fixed third-party origins. To serve
arbitrary content without hand-copying it into the webroot:

```sh
mkdir -p imports                 # gitignored, beside bootstrap.sh
cp -r /path/to/your-site imports/site
./bootstrap.sh init              # once, if not already done
./bootstrap.sh configure --domain a.example --domain www.a.example --import imports/site
# or a zip (a single shared top-level directory is stripped):
./bootstrap.sh configure --domain a.example --import imports/site.zip
```

`PATH` must live **strictly inside this CIU root** (for example under
`imports/`, which is gitignored); the root itself and a path outside it are
refused, and a relative path resolves against the CIU root. The import may be a
folder or a `.zip`. Zip members must be relative, `..`-free, regular files or
directories (no symlinks, special files, duplicates or conflicting
file/directory members); any symlink in a folder import (in-tree, escaping or
broken) is refused; an empty import is refused. Staged entries are normalised to `0644` files and `0755`
directories so nginx (uid 101) and php (uid 82) can read them. The top-level
`uploads/` directory is the exception: a pre-existing `vol-web-html/uploads/`
directory is kept in place (its inode, group and `0775` write bit for php) while
existing files inside `uploads/` are removed by the replacement, and a newly
imported `uploads/` is `0775`. The importer's optional `--docker-gid GID` sets
that directory's group to `DOCKER_GID` (best effort); `bootstrap.sh configure
--import` passes the stack's gid when it is known (`ciu.instance.generated.toml`
or the environment). The webroot content (`vol-web-html/`) is **replaced** by
the import, and `.ciu/nginx-mariadb/run/import.env` records the source
(`SOURCED_FROM`, `KIND`, `IMPORTED_AT`, `ENTRIES`). The seed job still seeds the
demo database table but does not install the demo page or `site-config.json`.
Give `--import` at most once per invocation; a later `configure` invocation
replaces the webroot again.

After staging (and for a plain `configure` after the seed step, from whatever
content the webroot then holds), `hooks/content_csp.py` scans the webroot and
writes `.ciu/nginx-mariadb/run/csp.env` (`CSP=...`, `EXPORTED_AT=...`, mode
`0600`) plus a human-readable `csp-report.txt` listing each directive's origins,
counts and example files. The policy starts with `default-src 'self'`, names
each external origin as `scheme://host[:port]` (keeping wildcards only where the
content uses one), puts `'unsafe-inline'` in `script-src` only when inline
scripts/event handlers are present, in `style-src` when inline styles are
present, and ends with `form-action 'self'; frame-ancestors 'none'; base-uri
'none'; object-src 'none'`. Own configured hosts are never listed (`'self'`
covers them). Runtime-injected resources in script code are classified by
context with `'`, `"` or backtick template-literal quoting
(`createElement('script')`/`createElement('iframe')` `src`/`setAttribute`
assignments and `<script src>`/`<iframe src>` tag strings are
`script-src`/`frame-src`). `<script>` bodies are scanned as JavaScript only
when the type is absent/empty, `module`, or a MIME type ending in
`javascript`/`ecmascript`; data blocks such as `application/ld+json` or
`text/template` contribute neither `'unsafe-inline'` nor origins and are
excluded from raw tag/`<style>`-block/API scans of PHP files too; a `<style>`
block inside a JS script body is scanned as script code (a `.css` literal adds
the `style-src` origin without `'unsafe-inline'`). A non-empty inline JS
`<script>` without `src` adds `'unsafe-inline'` (a
`<script src="...">fallback</script>` body does not). CSS `@import` is
`style-src`, `@font-face`/font-file URLs are `font-src`, and every other CSS
`url(...)` is `img-src` regardless of extension. A plain URL literal in script
code gets no directive by default: it is classified only by `ws://`/`wss://`,
runtime-injection context, import/API call adjacency (`fetch(`, `axios(`,
`.open(method, url)`, `createClient(...)`, `import()`, `importScripts()`), or an
asset extension (`.js`/`.mjs`, `.css`, image, font or media); a bare literal
after merely naming `XMLHttpRequest`/`axios` etc. gets no directive, and a
protocol-relative `//host/...` literal follows the same rule. SVG `<image
href>` is `img-src`, a `<source src>` is `img-src` when image by extension or
`type=image/...` else `media-src`, a `javascript:` link on `<a>`/`<area>`
counts as inline script, and `.php` markup is also scanned for raw asset tags,
API calls, inline JS `<script>` bodies and `<style>` blocks emitted from PHP
code (the latter two add `'unsafe-inline'`). Markup tokenization is quote-,
comment- and CDATA-aware in both markup and PHP: comments, CDATA and
declarations contribute nothing; a `>` or `<script>`/`<style>` literal inside a
quoted attribute value is not a tag or block; unclosed `<script>`/`<style>`
blocks run to EOF and are classified when non-empty; a `src` attribute present
with any value (including valueless `src`) suppresses the fallback body's
`'unsafe-inline'`; and CSS quoted URLs may contain `)`. These
are the same classification rules as `apache-mariadb` (the shared contract in
`docs/SECURITY.md`). Plain-text content (`.json`, and `.txt`/`.xml` without an
actual `<script>`, `<link>` or `<img>` tag) contributes no origins, so license
text and sitemap `<loc>` URLs never enter the policy. `data:image/...` and
`data:font/...` add `data:` to `img-src`/`font-src` outside inactive comments,
CDATA, declarations and non-JS `<script type>` blocks (`.css`/`.js`/`.mjs` are
scanned whole). An empty webroot records
no `csp.env` and
the relax template uses its generic default:

```text
default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:;
form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'
```

`csp.env` lives in the operator-owned run directory (`0750`, with a `0700`
parent — not world-writable); `bootstrap.sh` exports `NGINX_MARIADB_CSP` from
`csp.env` to every render and clears any inherited value when none is recorded;
the strict profile ignores it
and keeps its fixed strict CSP. `configure-relax` reuses a recorded `csp.env`
when present; re-run `configure` after changing the webroot content to re-derive
it. `status` prints `csp: derived (N origins) from csp.env` or `csp: default
(none recorded)` and the recorded import source. Both `csp.env` and `import.env`
live under `.ciu/`, so they survive `update`.

## Secrets

`db_password` and `db_root_password` are `GEN_LOCAL` secrets materialized once
by CIU at `.ciu/secrets/nginx_mariadb/*` (mode 0440). MariaDB reads them through
`MARIADB_PASSWORD_FILE` / `MARIADB_ROOT_PASSWORD_FILE` and the PHP page and jobs
through `/run/secrets/*`; the values never enter a container environment.

The database takes its passwords only on first initialization, so rotating them
also resets the database: `ciu secrets reset --dir . --yes` (deletes the two
stored secrets), `ciu clean --dir . --yes` (removes containers, the `db_data`
volume and the `vol-web-html` webroot), then `./bootstrap.sh init` and
`./bootstrap.sh configure --domain ...` again. `ciu clean` alone keeps the
stored secrets (S4.25), hence the separate reset.

## Verified externally (how to check)

```sh
curl -fsS https://<domain>/ | grep -o '<title>.*</title>'
curl -fsS 'https://<domain>/?read=demo' | grep -c '^<tr>'
docker ps --filter name=nginx-mariadb-          # db has no published port
```

## Install from a release

The stack is also published as an offline bundle per interpreter (`nginx-mariadb-v<ver>-py313.tar.xz`,
`-py314`) with a generated `get.py` installer beside it: `get.py install --variant py313` creates
`/srv/nginx-mariadb-instance` by default, or any directory with `--root PATH` (e.g.
`--root /srv/nginx-mariadb-instance-<site>`; a non-root user's `--root` derives user scope),
the `bin/nginx-mariadb` launcher and a one-commit git identity in `stack/`, and
`update`/`rollback` manage the instance afterwards — including a moved instance repaired at
its new root. The installer asks one optional question: whether to install a weekly systemd
timer that runs the installer `update` (default no). See [docs/INSTALL.md](docs/INSTALL.md) for
the installed layout, the install command, moving the instance and the timer's units.

## Files

| Path | Role |
|---|---|
| `ciu.global.defaults.toml.j2` | root marker: deploy identity, modes, governance, standalone root |
| `ciu.defaults.toml.j2` | stack config: image pins, ports, limits, secrets, hostdir, configfile |
| `ciu.compose.yml.j2` | base compose: db, php, web (mode-aware edge surface) |
| `ciu.compose.init.yml.j2` / `ciu.compose.configure.yml.j2` | one-shot overlay jobs |
| `templates/nginx-site.conf.j2` | rendered nginx server config, strict default (configfile S5.3a) |
| `templates/nginx-site.relax.conf.j2` | rendered nginx server config, opt-in relax profile |
| `templates/site-index.php` | the demo page installed into the webroot |
| `hooks/validate_public_host.py` | `pre_compose` hook: refuses invalid public hosts |
| `hooks/domain_set.py` | host-side `--domain` validation for `configure` |
| `hooks/content_csp.py` | host-side webroot scanner and derived-CSP CLI (thin wrapper over `_csp_core.py`) |
| `hooks/import_content.py` | host-side folder/zip staging for `configure --import` (thin wrapper over `_import_core.py`) |
| `hooks/_csp_core.py`, `hooks/_import_core.py` | vendored byte-exact copies of `../shared/csp_core.py` / `../shared/import_core.py`; do not edit by hand |
| `hooks/db_common.sh`, `hooks/init_db.sh`, `hooks/configure_site.sh` | the one-shot jobs |
| `php/Dockerfile` | php-fpm base (cmru pin) + `pdo_mysql`, `mysqli`, `gd`, `exif`, `intl` |
| `php/zz-site.ini` | production php.ini: `display_errors = Off`, stderr logging, upload limits |
| `bootstrap.sh`, `bootstrap.env` | operator wrapper: `init`, `configure`, `configure-relax`, `up`, `status` |
| `cmru.toml`, `versions/oci-images.json` | version targets, installer declaration and the resolved pins |
| `bundle.toml`, `tools/bundle_wheels.py`, `tools/bundle_contract.py` | release bundle recipe and wheel staging |
| `installer/adapter.py`, `get.py` | install-time adapter and the generated installer |
| `docs/INSTALL.md` | install, operate and update an installed instance |
| `docs/SECURITY.md` | canonical security/hardening record: trust boundaries, modes, container identities/capabilities, root vs non-root consequences, secrets, the strict-CSP PoC limits, the opt-in relax profile |
| `tests/` | offline render, contract and installer tests |

The two consumer-example stacks share canonical sources in `consumer-examples/shared/`: `csp_core.py` (the derived-CSP scanner), `import_core.py` (the content importer) and the tests-only fixture table `csp_fixtures.py`. `hooks/_csp_core.py` and `hooks/_import_core.py` are byte-exact vendored copies written by `python3 tls-edge/tools/sync_consumer_shared.py`; edit the canonical file, run the sync tool, and commit the canonical file plus both copies. `python3 tls-edge/tools/sync_consumer_shared.py --check` compares the copies byte-for-byte; the drift tests in `tests/test_release_contract.py` also fail on a hand-edited copy. Both stacks' `tests/test_project.py` import the shared fixture table from `../shared/csp_fixtures.py`.
