# apache-mariadb — a generic hardened Apache httpd + PHP-FPM + MariaDB stack for tls-edge

A standalone CIU root serving a hardened **official Apache httpd** front end
(`httpd:2.4.72-alpine`, plus the tiny `mod_forwarded_ssl` module), a **PHP-FPM**
application and a private **MariaDB** database, published only through the
host-side `tls-edge` (Traefik). It is a consumer example and a starting point:
the domain set, the webroot content (including the operator's `.htaccess`) and
the database passwords are supplied by the operator and are never committed.

- **Public**: only `web` (Apache httpd) joins the external `ingress_public`
  network and carries Traefik labels. The edge terminates TLS and routes the
  configured host names to Apache on container port 8080.
- **Private**: MariaDB is reachable only on the stack's internal (`internal:
  true`) Docker network. It publishes no host port and never joins the ingress
  network. PHP-FPM is reachable only from Apache on the same private network
  (`mod_proxy_fcgi` to `php:9000`).
- **Hardening**: `php` always runs as the image's own `www-data` (uid 82) in
  `DOCKER_GID`, with `read_only`, `cap_drop: ALL` and `no-new-privileges`; `web`
  always runs as `www-data:DOCKER_GID` (uid 82) with `read_only`,
  `cap_drop: ALL` and no added capability — it binds only the unprivileged
  Listen 8080, no root master drop is used, and the rendered config files are
  mode `0444` so the worker can read them; `db` drops all capabilities except
  the five its entrypoint needs; job containers run as
  `CONTAINER_UID:DOCKER_GID` with `cap_drop: ALL`. All carry
  `no-new-privileges`, and `web` and `php` use read-only root filesystems with
  small tmpfs mounts. Only the two database passwords exist as secrets,
  generated once by CIU into the ignored `.ciu/secrets` store and consumed
  through `/run/secrets/*`.
- **One profile only**: `AllowOverride All` makes the operator's `.htaccess` in
  the webroot the behaviour source. There is no strict/relax profile switch:
  php always joins the `egress` bridge network and mounts the webroot
  read-write (for uploads), and the Content-Security-Policy is **derived at
  configure time from the content actually in the webroot** (the strict generic
  default when no content is present). The rationale and the alternatives are
  recorded in [docs/DESIGN.md](docs/DESIGN.md); the hardening record is
  [docs/SECURITY.md](docs/SECURITY.md).
- **Images**: the httpd, mariadb and php-fpm pins come from
  `versions/oci-images.json`, written by `cmru versions resolve` (httpd and PHP:
  newest stable release, age window 0 days; MariaDB: 14-day age window); the
  local web image is built from `web/Dockerfile` (the pinned official httpd
  base plus `mod_forwarded_ssl.so`) and the local php image from
  `php/Dockerfile` (the official image does not bundle `pdo_mysql`; the image
  also carries `gd`, `exif` and `intl` and the production `php/zz-site.ini`
  settings).

## Quick start

Prerequisites: a running `tls-edge` owning the `ingress_public` network, the
domains' DNS pointing at this host, and `ciu` on `PATH` (or
`APACHE_MARIADB_CIU=/path/to/ciu`). Work from this directory.

```sh
ciu env generate                     # once per checkout: writes ignored ciu.env
./bootstrap.sh init                  # private bring-up; builds the local web + php images
./bootstrap.sh configure --domain a.example --domain www.a.example
./bootstrap.sh status
```

`bootstrap.sh` builds the two local images (`apache-mariadb-web:v1` from
`web/Dockerfile`, `apache-mariadb-php:v1` from `php/Dockerfile`) when their tag
is absent, before any mode or publish. The web build needs network for
`apk add`; once the tag exists it never rebuilds (bump the tag when the
Dockerfile changes).

`configure` validates the domain set as bare DNS names (the first one is the
canonical domain, recorded beside the page in `site-config.json`), runs CIU
mode `configure` with **no edge surface**, waits for the seed job's receipt,
records the applied set under `.ciu/apache-mariadb/run/domains.env`, and only
then publishes with a normal `ciu up` whose router rule covers exactly that
set. `./bootstrap.sh up` re-ups with the recorded set; it refuses if the last
configure receipt is not `ok`.

A bare `ciu up --dir .` publishes the fallback host `apache-mariadb.<PUBLIC_FQDN>`
only (no configured set).

## Behind tls-edge: how the stack works

The edge labels are identical in shape to `nginx-mariadb`: `web` joins
`ingress_public`, carries `traefik.enable=true`, the ingress network name, a
single-parameter OR-joined `Host(...)` rule for the configured domain set, the
`websecure` entrypoint, and the service port 8080 (router/service names derive
from the per-instance prefix). There is **no** `tls`/`certresolver` label: the
`websecure` entrypoint carries the resolver default, and a router-level `tls`
block replaces it and drops the resolver.

TLS terminates at the edge, which forwards plain HTTP to Apache with
`X-Forwarded-Proto: https`. Apache's `mod_rewrite` `%{HTTPS}` reads the real
socket state, not the header, and httpd 2.4.72's `SetEnvIf ... HTTPS=on` does
not satisfy it either, so an operator `.htaccess` with `RewriteCond %{HTTPS}
off` would 301-loop forever. The tiny `mod_forwarded_ssl` module (built from
the same pinned httpd base in `web/Dockerfile`) makes `%{HTTPS}` honour that
header, so the operator `.htaccess` stays byte-identical. A plain request with
no header still gets the 301. See [docs/DESIGN.md](docs/DESIGN.md) for the
measured problem and the rejected alternatives.

## Webroot: where content goes

CIU creates the webroot hostdir declared as `[apache_mariadb.web.hostdir] html`
in `ciu.defaults.toml.j2` as `vol-web-html` beside this file
(`vol-<service>-<purpose>`) and owns it as `CONTAINER_UID:DOCKER_GID`
(mode 0775). Its absolute host path is what the compose template emits
(no path is hardcoded); `web` always mounts it read-only at `/var/www/html`,
`php` mounts it read-write (uploads), and the configure seed job mounts it
read-write while it runs.

**To serve your own site, put the files in `vol-web-html/`** — the operator's
`.htaccess` is read and honoured there (`AllowOverride All`), and `.php` files
run through PHP-FPM. The `configure` step seeds a demo page (`index.php` +
`site-config.json`) and a demo table into the database; the seed page is the
stack's own (removing `index.php` and adding your content replaces it, or
operator content can coexist with it). The page mirrors the request's `Host`
header and reads the demo rows when you click "Read demo rows". Content changes
need no restart.

Database data lives in the named Docker volume `db_data` (not a host
directory); `ciu clean` removes it together with the stack.

Content carrying absolute links to its original domain (and `.htaccess`
host/canonicalisation/CSP rules that name it) must be scanned/converted with
`scripts/httpdocs-relink/` from the vbpub repository root before the stack
serves it under a different domain: the helper rewrites ordinary content links
to root-relative paths, reports domain-bound references and server-config host
rules for manual regeneration, and leaves third-party origins untouched. A file
scan cannot see database rows.

The webroot directory is gitignored (`vol-*/`). Files you place there must be
readable by the Apache worker (uid 82) and by php (uid 82): use `0644` files
and `0755` directories (the `configure` step seeds its own files `0644`). A
restrictive umask (`0600`) or `0640 root:994` leaves Apache unable to read them.
See [docs/SECURITY.md](docs/SECURITY.md) for the consequences. `configure
--import PATH` stages content in place and normalises modes to `0644`/`0755`
while preserving a top-level `uploads/` directory's group and `0775` write
bit; see the next section for the import flow and the derived CSP.

## Generic content import: `configure --import PATH` and the derived CSP

The project is completely generic: no site-specific origin is committed to the
template or any tracked file. To put an existing webspace export into the
webroot:

```sh
mkdir -p imports                       # ignored by git, beside this script
cp -r /path/to/httpdocs imports/httpdocs
./bootstrap.sh configure --domain example.test --import imports/httpdocs
# or a zip:
./bootstrap.sh configure --domain example.test --import imports/site.zip
```

- **The path must live strictly inside this CIU root** (for example under the
  ignored `imports/` directory beside `bootstrap.sh`); the CIU root itself and
  a path outside it are refused with a message naming `imports/`. Relative
  paths resolve against the CIU root, not the caller's working directory. The
  host Docker daemon resolves bind-mount sources on the host filesystem, so a
  path outside the root cannot be mounted.
- **A folder or a `.zip`** is accepted. The import **replaces the webroot
  content** (`vol-web-html/` is content, not state; the CIU-owned webroot
  directory itself is kept). For a zip, a single common top-level directory is
  stripped, absolute paths, `..` traversal, backslash, duplicate, conflicting
  file/directory and special-file (non-regular, non-directory) members are
  refused, and symlinks (in the zip or the folder) are refused. Modes are
  normalised to files `0644` / directories `0755` so the Apache worker and php
  (both uid 82) can read them regardless of the host umask. The top-level
  `uploads/` directory is the exception: a pre-existing `vol-web-html/uploads/`
  directory is kept in place (its inode, group and `0775` write bit for php),
  while existing files inside `uploads/` are removed by the replacement; a
  newly imported `uploads/` is created `0775`. The importer's optional
  `--docker-gid GID` sets that directory's group to `DOCKER_GID` (best effort);
  `bootstrap.sh configure --import` passes the stack's gid when it is known
  (`ciu.instance.generated.toml`, the rendered global config, or the
  environment). An empty import is refused. Give `--import` at most once per
  invocation; a later `configure` invocation replaces the webroot again and
  re-derives the CSP.
- The plan is recorded in `.ciu/apache-mariadb/run/import.env` (`SOURCED_FROM`,
  `KIND=dir|zip`, `IMPORTED_AT`, `ENTRIES`) and the configure job skips the demo
  page (`demo page skipped: imported content present`); the demo table is still
  seeded. Without `--import` the demo page and `site-config.json` are seeded as
  before.
- **The Content-Security-Policy is derived from the content**, at configure
  time, by the host-side scanner `hooks/content_csp.py` (`--root` the webroot,
  `--domains` the configured host set, `--own-host` each configured host). It
  scans text content only (`.html .htm .css .js .mjs .json .xml .svg .php
  .txt`, 2 MiB cap, skipping binaries, `.git` and dot-directories other than
  `.well-known`) and classes external origins by context: `<script src>` →
  `script-src`; `<link rel=stylesheet>`, `@import` and preload `as=style` →
  `style-src`; `<img src/srcset>`, CSS `url()` outside `@font-face`
  (including a `style=` attribute), `<link rel=icon>`,
  `og:image`, video poster and SVG `<image href/xlink:href>` → `img-src`;
  `@font-face`/font-file URLs and preload `as=font` → `font-src`;
  `<iframe>/<embed>/<frame>/<object>` → `frame-src`; `<video>/<audio>/<track src>` and
  a non-image `<source src>` → `media-src`; `ws://`/`wss://` and
  fetch/XHR/WebSocket/EventSource/sendBeacon/axios/ajax/`createClient(...)` (any
  quote form)/PHP cURL URLs → `connect-src`. `data:image/...` adds `data:` to
  `img-src`; `data:font/...` adds `data:` to `font-src` (outside inactive
  comments, CDATA, declarations and non-JS `<script type>` blocks; `.css`/
  `.js`/`.mjs` are scanned whole). Runtime-injected
  scripts and frames in script code are also recognised, with `'`, `"` or
  backtick template-literal quoting: `createElement('script')` with a
  `src`/`setAttribute('src', ...)` assignment or a `<script src>` tag string →
  `script-src`; `createElement('iframe'/'frame')` with a `src` assignment or
  an `<iframe src>` tag string → `frame-src`; `import()`/`importScripts()`
  URLs → `script-src`. A plain URL literal in script code (inline or external,
  including a protocol-relative `//host/...` URL) is classified only by its
  asset extension (`.js`/`.mjs` → `script-src`, `.css` → `style-src`, image →
  `img-src`, font → `font-src`, media → `media-src`); a bare URL with no asset
  extension gets no directive, and a bare literal after merely naming
  `XMLHttpRequest`/`axios` etc. gets no directive either (a real call site such
  as `fetch(...)`/`axios(...)`/`.open(method, url)` is `connect-src` by the
  API-call patterns). Non-JavaScript `<script type>` blocks (for example
  `application/ld+json`, `application/json`, `text/template`; executable JS is
  absent/empty type, `module`, or a MIME type ending in
  `javascript`/`ecmascript`) are data blocks and contribute neither
  `'unsafe-inline'` nor origins; their bodies are never raw-scanned for tags,
  `<style>` blocks or API calls. A `<style>` block inside a JS script body is
  not markup either: its URL literals follow the script-code asset-extension
  rule (a `.css` literal adds the `style-src` origin without
  `'unsafe-inline'`). A non-empty
  inline JS `<script>` without `src` sets `'unsafe-inline'` (a `<script
  src="...">fallback</script>` body does not). A `javascript:` link on
  `<a>`/`<area>` counts as inline script. PHP files also raw-scan tags/API
  calls/inline JS script bodies/`<style>` blocks emitted from PHP code
  (outside non-JavaScript data blocks); a PHP-emitted inline JS script or
  `<style>` block adds `'unsafe-inline'`. Each `<link>`
  uses `as=` only when `rel` includes `preload` (or `modulepreload` for
  scripts). PHP files are scanned for raw asset tags too, so a tag emitted
  from PHP code still contributes its origin. Markup tokenization is quote-,
  comment- and CDATA-aware in both markup and PHP: comments, CDATA and
  declarations contribute nothing; a `>` or `<script>`/`<style>` literal
  inside a quoted attribute value is not a tag or block; unclosed
  `<script>`/`<style>` blocks run to EOF and are classified when non-empty; a
  `src` attribute present with any value (including valueless `src`) suppresses
  the fallback body's `'unsafe-inline'`; and CSS quoted URLs may contain `)`.
  Plain text is not swept: `.json`
  contributes no origins, and `.txt`/`.xml` contribute none unless they contain
  an actual `<script>`, `<link>` or `<img>` tag (which is scanned as markup),
  so license text and sitemap `<loc>` URLs enter no directive.
  `'unsafe-inline'` appears in `script-src` only when a non-empty inline
  `<script>` block without `src`, an `on*=` handler or a `javascript:` link
  exists, and in `style-src` only when `<style>` blocks or `style=` attributes
  outside script blocks exist. Origins are deduplicated, sorted, concrete
  (`scheme://host[:port]`; a leading `*.` only when the source text itself used
  a wildcard), and never
  invented. Every configured domain and each `--own-host` is excluded
  (`'self'` already covers the site's own hosts).
- The emitted policy always starts with `default-src 'self'` and always ends
  with `form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src
  'none'`; directives with no sources beyond `'self'` are omitted. The value is
  recorded in `.ciu/apache-mariadb/run/csp.env` (mode 0600, in the operator-owned
  `0750` run directory — not world-writable — with a `0700` parent) with a human
  report in `csp-report.txt`, validated (no `"`, CR/LF, backslash, `$`, Jinja
  delimiters `{{`/`{%`/`{#` or control characters), and exported as
  `APACHE_MARIADB_CSP` on every render (`configure` and `up`). A re-`up`
  therefore keeps the derived CSP for the configured content.
- **With no content and no recorded `csp.env`** the template renders the strict
  generic default: `default-src 'self'; style-src 'self' 'unsafe-inline';
  img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri
  'none'; object-src 'none'`. `configure` without `--import` and with an already-populated webroot
  also derives the CSP from whatever is in the webroot after the seed step, so
  place-then-configure works too. `./bootstrap.sh status` reports the imported
  source and whether the CSP is recorded, absent, its origin count and mtime.

**Manual check list (the operator's part remains):**

- The `.htaccess` host rules (canonical-host redirect, rewrites, cache) are the
  operator's and are not rewritten by the import; Apache honours them through
  `AllowOverride All`.
- Domain-bound absolute URLs inside the content are **not** rewritten either.
  After importing, review them; the repository's `scripts/httpdocs-relink/`
  helper can rewrite links to the new domain.
- Check the derived policy in `.ciu/apache-mariadb/run/csp-report.txt` (which
  files contributed each origin) and the response header with `curl -sSI
  https://example.test/` after publishing.
- The import preserves a pre-existing top-level `uploads/` directory itself
  (its inode, group and `0775` write bit) while removing existing files inside
  it; `bootstrap.sh configure --import` passes the stack's `DOCKER_GID` via
  the importer's `--docker-gid` flag when known. If no gid is
  known, verify `uploads/` is group-owned by `DOCKER_GID` (mode `0775`); the
  import normalises everything else to `0644`/`0755`.

## Modes

There is ONE profile; the `.htaccess` is the behaviour source. Modes are the
CIU-249 template sets from `ciu.global.defaults.toml.j2` (`[deploy.modes.*]`);
the base template branches on `ciu.mode.name`, so `init`/`configure` carry no
label and no ingress network (Compose cannot unpublish from an overlay — the
mode decides the block).

| Mode | What it renders | Public? |
|---|---|---|
| `init` | base stack + `ciu.compose.init.yml.j2` receipt job (db user connect proof) | no |
| `configure` | base stack + `ciu.compose.configure.yml.j2` seed job (demo table + page) | no |
| `normal` | base stack only, edge labels and `ingress_public` | yes |

**Uploads and mail.** The upload directory (for example
`vol-web-html/uploads/`) must be group-writable by `DOCKER_GID` (mode `0775`,
owner `CONTAINER_UID:DOCKER_GID`) so php (uid 82 in `DOCKER_GID`) can write
into it; its content is operator data and is never shipped. **Mail relay** is
not configured: PHP `mail()` has no MTA, so a page that sends mail (for example
`senden.php`) fails until an SMTP relay is provided.

Read [docs/SECURITY.md](docs/SECURITY.md) before exposing the stack: a derived
CSP with `'unsafe-inline'` (content-driven) weakens XSS defence, php can reach
the internet, php can modify served content, and `AllowOverride All` lets
`.htaccess` files control Apache behaviour.

## Secrets

`db_password` and `db_root_password` are `GEN_LOCAL` secrets materialized once
by CIU at `.ciu/secrets/apache_mariadb/*` (mode 0440). MariaDB reads them through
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
docker ps --filter name=apache-mariadb-          # db has no published port
```

## Install from a release

The stack is also published as an offline bundle per interpreter (`apache-mariadb-v<ver>-py313.tar.xz`,
`-py314`) with a generated `get.py` installer beside it: `get.py install --variant py313` creates
`/srv/apache-mariadb-instance` by default, or any directory with `--root PATH` (e.g.
`--root /srv/apache-mariadb-instance-<site>`; a non-root user's `--root` derives user scope),
the `bin/apache-mariadb` launcher and a one-commit git identity in `stack/`, and
`update`/`rollback` manage the instance afterwards — including a moved instance repaired at
its new root. The installer asks one optional question: whether to install a weekly systemd
timer that runs the installer `update` (default no). See [docs/INSTALL.md](docs/INSTALL.md) for
the installed layout, the install command, moving the instance and the timer's units.

## Files

| Path | Role |
|---|---|
| `ciu.global.defaults.toml.j2` | root marker: deploy identity, modes, governance, standalone root |
| `ciu.defaults.toml.j2` | stack config: image pins, ports, limits, secrets, hostdir, configfiles (`0444`) |
| `ciu.compose.yml.j2` | base compose: db, php, web (mode-aware edge surface) |
| `ciu.compose.init.yml.j2` / `ciu.compose.configure.yml.j2` | one-shot overlay jobs |
| `web/Dockerfile` | pinned official httpd base + `mod_forwarded_ssl.so` build stage |
| `web/mod_forwarded_ssl.c` | the ~45-line module: `X-Forwarded-Proto: https` → `%{HTTPS}` |
| `templates/apache-site.conf.j2` | rendered httpd.conf (configfile S5.3a) |
| `templates/healthz.txt.j2` | `/healthz` plain `ok` response file (Alias outside DocumentRoot) |
| `templates/site-index.php` | the demo page installed into the webroot |
| `hooks/validate_public_host.py` | `pre_compose` hook: refuses invalid public hosts |
| `hooks/domain_set.py` | host-side `--domain` validation for `configure` |
| `hooks/content_csp.py` | host-side webroot scanner and derived-CSP CLI (thin wrapper over `_csp_core.py`) |
| `hooks/import_content.py` | host-side folder/zip staging for `configure --import` (thin wrapper over `_import_core.py`) |
| `hooks/_csp_core.py`, `hooks/_import_core.py` | vendored byte-exact copies of `../shared/csp_core.py` / `../shared/import_core.py`; do not edit by hand |
| `hooks/db_common.sh`, `hooks/init_db.sh`, `hooks/configure_site.sh` | the one-shot jobs |
| `php/Dockerfile` | php-fpm base (cmru pin) + `pdo_mysql`, `mysqli`, `gd`, `exif`, `intl` |
| `php/zz-site.ini` | production php.ini: `display_errors = Off`, stderr logging, upload limits |
| `bootstrap.sh`, `bootstrap.env` | operator wrapper: `init`, `configure`, `up`, `status`; builds the local web + php images |
| `cmru.toml`, `versions/oci-images.json` | version targets, installer declaration and the resolved pins |
| `bundle.toml`, `tools/bundle_wheels.py`, `tools/bundle_contract.py` | release bundle recipe and wheel staging |
| `installer/adapter.py`, `get.py` | install-time adapter and the generated installer |
| `docs/DESIGN.md` | the design record: why `mod_forwarded_ssl`, the alternatives, one profile |
| `docs/INSTALL.md` | install, operate and update an installed instance |
| `docs/SECURITY.md` | canonical security/hardening record: trust boundaries, modes, container identities/capabilities, secrets, headers/CSP, `mod_forwarded_ssl` trust boundary, `AllowOverride All` consequences |
| `tests/` | offline render, contract and installer tests |

The two consumer-example stacks share canonical sources in `consumer-examples/shared/`: `csp_core.py` (the derived-CSP scanner), `import_core.py` (the content importer) and the tests-only fixture table `csp_fixtures.py`. `hooks/_csp_core.py` and `hooks/_import_core.py` are byte-exact vendored copies written by `python3 tls-edge/tools/sync_consumer_shared.py`; edit the canonical file, run the sync tool, and commit the canonical file plus both copies. `python3 tls-edge/tools/sync_consumer_shared.py --check` compares the copies byte-for-byte; the drift tests in `tests/test_release_contract.py` also fail on a hand-edited copy. Both stacks' `tests/test_project.py` import the shared fixture table from `../shared/csp_fixtures.py`.
