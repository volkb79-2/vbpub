# Security and hardening — apache-mariadb

This is the project's canonical security/hardening record: what the stack
isolates, what each operation mode publishes, how the containers are
constrained, why `mod_forwarded_ssl` trusts the edge header, and what the ONE
`AllowOverride All` profile means. The tests in `tests/test_project.py` pin the
mechanical facts (users, capabilities, secrets modes, read-only rootfs, the
published surface); this document says what they mean.

## 1. Trust boundaries and the published surface

```
internet ──> tls-edge (Traefik, host; owns 80/443 + LE certs)
                │  Docker network `ingress_public` — the ONLY external network
                ▼
            web: Apache httpd   (traefik labels on the instance router; container port 8080;
                                 NO host port published — HostConfig.PortBindings is empty)
                │  Docker network `<prefix>-stack_private` (internal: true — no default
                │  gateway, no external route)
      ┌─────────┴──────────┐
      ▼                    ▼
   php:9000              db:3306
   PHP-FPM               MariaDB (only reachable on the private network)
```

php additionally joins the normal (non-internal) `egress` bridge so it can call
the external APIs the site uses; db stays on `private` only and web joins
`private` + `ingress_public` when publishing. No service publishes a host port:
the edge is the only path from outside, and nothing but the edge router and the
stack's own networks can address the containers.

## 2. What each operation mode publishes

`init` and `configure` render NO edge surface at all: `ciu.compose.yml.j2`
branches on `ciu.mode.name` and, outside `normal`, emits no Traefik label and no
`ingress_public` network (Compose cannot unpublish from an overlay, so the mode
decides the block). The stack is unreachable from the internet while it is
being initialised or seeded, and becomes public only on the steady-state
`normal` up after `configure` has recorded a validated domain set and an `ok`
receipt. A bare `ciu up` with no configured set publishes only
`apache-mariadb.<PUBLIC_FQDN>`.

## 3. Container identity, capabilities and filesystems

| service | user | capabilities | rootfs | notes |
|---|---|---|---|---|
| `web` (Apache httpd) | always the image's `www-data` (uid 82):`DOCKER_GID` | `cap_drop: ALL`, NO `cap_add` (even at `CONTAINER_UID=0`) | read-only; tmpfs `/tmp` (`size=16M,mode=1777`) | binds only the unprivileged `Listen 8080`, needs no capability; rendered config files are mode `0444` so uid 82 can read them |
| `php` (PHP-FPM) | always the image's `www-data` (uid 82):`DOCKER_GID` | `cap_drop: ALL` | read-only; tmpfs `/tmp` (noexec), `/run`, `/var/log` | uid 82 in group `DOCKER_GID` can read the `0440` group-readable secrets; running the fpm master as root with zero caps cannot setgid its pool children |
| `db` (MariaDB) | image default | `cap_drop: ALL`, `cap_add: CHOWN DAC_OVERRIDE FOWNER SETGID SETUID` | writable only on the `db_data` named volume + tmpfs | entrypoint needs those five |
| job containers (`init`/`configure`) | `CONTAINER_UID:DOCKER_GID` | `cap_drop: ALL` | — | one-shot seed jobs; carry no edge surface |

All four carry `security_opt: no-new-privileges:true`, memory/CPU limits,
json-file log rotation, and are placed on `dev-background.slice` (never Docker's
unconfined default).

### Why `web` and `php` run as `www-data`

The official `httpd` image ships `www-data` (uid 82) and the official
`php:fpm-alpine` image ships the same uid. Running `web` as `www-data:${DOCKER_GID}`
binds only the unprivileged port 8080 and needs **no capability**; no root
master dropping to `www-data` is used. Running `php` as `www-data:${DOCKER_GID}`
lets the fpm master read the `0440` group-readable secrets and avoids the
`failed to setgid(82)` error a root master with `cap_drop: ALL` hits. Neither
depends on `CONTAINER_UID` (works for the root default and for a non-root
install), and neither gains a capability.

### Config files are mode `0444`

CIU renders both config files (`httpd.conf` and the `/healthz` text) into the
web configfile staging directory and binds it read-only over `/etc/apache2`.
The rendered files are owned by the run user, but the Apache worker is uid 82
(`www-data`), so the default `0440` would not be readable by it. `ciu.defaults`
declares `mode = "0444"` for both; this was a measured necessity in the probe.

### Running as root: the modes and their consequences

`CONTAINER_UID` defaults to root (`0:0`) with `DOCKER_GID` (994 on this host)
per DEC-024.

1. **Default system install (root).** The instance root is owned by root;
   `get.py` sets the stack files root-owned; containers run `web` as
   `www-data:994` (no caps), `php` as `www-data:994`, `db` with five caps. The
   `vol-web-html` webroot is `CONTAINER_UID:DOCKER_GID` (root:994).
   **Consequence:** the operator's content must be readable by the Apache
   worker (uid 82) and by php (uid 82) — world-readable files `0644` and
   directories `0755` (the seeded `configure` content is `0644`). Files created
   with a restrictive umask (`0600`, or `0640 root:994`) are unreadable by
   Apache and PHP.
2. **Non-root install (`get.py install --root PATH` as another user, or
   `--scope user`).** That user owns the root and the webroot; `CONTAINER_UID`
   becomes that uid and `DOCKER_GID` the host Docker gid (pass `DOCKER_GID=<gid>`
   to `ciu env generate` when the Docker group has no entry for the user). `web`
   and `php` still run as `www-data:GID`, secrets are owned by the effective
   `CONTAINER_UID` (so `0440 CONTAINER_UID:DOCKER_GID`, not root), and no
   template branch differs: the templates render the same for both modes.
   **Consequence:** the non-root owner can create content without root, and its
   files still need world readability (`0644`/`0755`) or group `DOCKER_GID` for
   the stack to read them.
3. **Root-later / mixed.** A root install leaves root-owned files and
   system-scope units, so `docs/INSTALL.md` "Installing as a non-root user" says
   run `get.py` AS the target user, not as root followed by a chown.

## 4. Secrets

Two `GEN_LOCAL` secrets only: `db_password` and `db_root_password`,
materialised once by CIU into the ignored `.ciu/secrets/apache_mariadb/` store.
MariaDB reads them through `MARIADB_PASSWORD_FILE` / `MARIADB_ROOT_PASSWORD_FILE`;
php reads `/run/secrets/db_password`. No credential appears in a container
environment, in a compose file, in the bundle or in the repository. Rotating the
database passwords also resets the database: `ciu secrets reset --dir . --yes`,
`ciu clean --dir . --yes`, then `init` + `configure` again (README "Secrets").

The site content may itself contain a secret (an evaluated site's
`sb_shared.php` holds a service key). That is operator content placed in the
webroot, never committed; the Apache config denies dotfiles and PHP files run
through php-fpm, so source is not served (`GET /sb_shared.php` is executed, not
dumped). The `web` container mount of the webroot is read-only; only `php` and
the configure seed job mount it read-write.

## 5. Request-path rules (Apache template)

`templates/apache-site.conf.j2` is rendered by CIU and mounted read-only at
`/etc/apache2/httpd.conf`:

- `ServerTokens Prod`, `ServerSignature Off`, `TraceEnable Off`; `ErrorLog
  /dev/stderr`, `CustomLog /dev/stdout common`.
- Server-level dotfile denial: `RewriteRule "(^|/)\.(?!well-known)" - [F]`
  (`.env`, `.git`, `.htaccess` → 403).
- `DocumentRoot "/var/www/html"`, `DirectoryIndex index.html index.php`,
  `AccessFileName .htaccess`, `AllowOverride All` (the operator's `.htaccess`
  is the behaviour source), `Options -Indexes -ExecCGI -Includes +FollowSymLinks`.
- `/uploads/` denies script extensions at server level regardless of any
  `.htaccess`: `<FilesMatch "(?i)\.(php[0-9]?|phtml|phar|pl|py|cgi|sh)$">
  Require all denied`.
- `.php` is executed through PHP-FPM: `<FilesMatch "(?i)\.php$"> SetHandler
  "proxy:fcgi://php:9000"`.
- `/healthz` is an `Alias` to `/etc/apache2/healthz.txt` outside the
  DocumentRoot; it answers 200 `ok` with no `X-Forwarded-Proto` header.
- Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `X-Permitted-Cross-Domain-Policies: none`,
  `X-Powered-By` unset, `RequestHeader unset Proxy early`, and the
  content-derived CSP (below). `tls-edge` adds HSTS (`max-age=15552000`) and its own
  `Referrer-Policy: strict-origin-when-cross-origin` at the edge, overriding
  Apache's no-referrer for external clients.

### `mod_forwarded_ssl` — the trust boundary

The web image is the pinned official `httpd:2.4.72-alpine` base plus one ~17 KB
`.so` (`/usr/local/lib/apache2/mod_forwarded_ssl.so`), compiled in
`web/Dockerfile` from the same pinned base (`docs/DESIGN.md`). The module's
`post_read_request` hook sets a connection note when `X-Forwarded-Proto: https`
is present; its `ssl_conn_is_ssl` hook returns `OK` then, so `mod_rewrite`'s
`%{HTTPS}` is "on" for requests that came through the edge.

- **What it trusts**: the `X-Forwarded-Proto` header from the private network.
  No host port is published; the edge is the only path from the internet, and
  only the edge and the stack's own networks (web, php workers) reach the web
  container.
- **Accepted risk**: a direct caller on the docker network could spoof the
  header and make `%{HTTPS}` read "on". That only affects the site's
  canonicalisation redirect and `.htaccess` HTTPS conditions; it grants no
  access that the docker network doesn't already have (the webroot is the
  operator's content). It is accepted because the header can otherwise only be
  produced by the edge.
- **No-header behaviour**: a plain request gets `DECLINED` and the `.htaccess`
  301 fires as before; direct plain HTTP cannot bypass the redirect.
- **Built from the pinned base**: the module is not downloaded; its source is
  committed (`web/mod_forwarded_ssl.c`) and compiled in the build stage from
  the same pinned `httpd:2.4.72-alpine` digest the runtime stage uses.

## 6. ONE profile — `AllowOverride All`, content-derived CSP, php egress and uploads

There is no strict/relax split in this stack. The single profile is the one an
Apache `.htaccess` SPA site needs:

- **`.htaccess` is the behaviour source** (`AllowOverride All`). The operator's
  file controls rewrites, headers, cache, the canonical-host redirect and the
  upload protections. The stack does not translate it into a server template.
  **Consequence**: `.htaccess` files anywhere in the webroot — including one
  created under `uploads/` by `media_api.php` — can set Apache directives, and
  Apache honours them (`Require denied`, `Expires`/`Headers`, etc.). The webroot
  is operator-owned and the uploads directory's script extensions are denied at
  server level regardless, so an uploaded `.htaccess` cannot re-enable PHP
  execution there.
- **Content-derived CSP**: no CSP origin is committed to the template. At
  `configure` time `hooks/content_csp.py` scans the webroot content (imported
  or placed there) and derives the policy recorded in
  `.ciu/apache-mariadb/run/csp.env` in the operator-owned run directory
  (`0750`, with a `0700` parent, so another local user cannot plant the trusted
  render inputs `csp.env`/`import.env`/`domains.env`); `bootstrap.sh` validates
  it (no `"`, CR/LF, backslash, `$`, Jinja delimiters `{{`/`{%`/`{#` or
  control characters) and exports `APACHE_MARIADB_CSP` for every render.
  The policy always starts with `default-src 'self'` and always ends with
  `form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src
  'none'`; directives with no sources beyond `'self'` are omitted. The site's
  own configured hosts are excluded (`'self'` covers them). `'unsafe-inline'`
  is added to `script-src` only when the content has inline scripts or `on*=`
  handlers, and to `style-src` only when it has `<style>` blocks or `style=`
  attributes outside script blocks; `data:` is added to `img-src` only for
  `data:image/` occurrences outside inactive spans and to `font-src` only for
  data fonts outside inactive spans. Runtime-injected script and frame URLs
  in script code (including backtick template-literal quoting) are classified
  into `script-src`/`frame-src`; non-JavaScript `<script type>` data blocks
  contribute no origins; a plain URL literal in script code is classified by
  asset extension; `createClient(...)` first arguments are `connect-src`; and
  plain-text content (`.json`, and `.txt`/`.xml` without an actual asset tag)
  contributes no origins. With no content and no recorded `csp.env`, the
  template renders the strict generic default:
  `default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:;
  form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src
  'none'` (the same fixed tail as every derived policy). The trust
  boundary is unchanged: the scanner reads host-side content the operator
  already controls and never expands what the container may reach.
- **generic content import**: `bootstrap.sh configure --import PATH` stages a
  content folder or `.zip` from strictly inside the CIU root (the root itself
  and paths outside it are refused) into `vol-web-html/`, replacing its
  content and normalising modes to `0644`/`0755`, except the top-level
  `uploads/` directory. Zip members are refused when absolute, traversing,
  backslashed, symlinked, special-file, duplicate (including after the shared
  top-level directory is stripped) or conflicting file-vs-directory; staging is
  refused when its parent would be inside the source tree. A pre-existing
  `uploads/` directory itself is preserved in place (its inode, group and
  `0775` write bit so php can write it) while existing files inside it are
  removed by the replacement; a newly imported `uploads/` is `0775`. The
  importer's optional `--docker-gid GID` sets that directory's group to
  `DOCKER_GID` (best effort), and `bootstrap.sh configure --import` passes the
  stack's gid when known.
- **php egress**: `php` joins an `egress` Docker bridge network (`driver:
  bridge`, no `internal: true`) so PHP can call external APIs. `db` stays on the
  internal `private` network only and `web` keeps only its `private` (+
  `ingress_public` when `normal`) membership. No host port is published.
- **php writable webroot**: `php` mounts `/var/www/html` read-write so
  `uploads/` can be written; `web`'s mount stays `:ro`.
- **Shared scanner and importer sources**: the CSP scanner core is `consumer-examples/shared/csp_core.py`, vendored byte-exact as `hooks/_csp_core.py`; the importer core is `consumer-examples/shared/import_core.py`, vendored byte-exact as `hooks/_import_core.py`. Both stacks' `hooks/content_csp.py` and `hooks/import_content.py` are thin wrappers that keep that stack's API, CLI and messages. The shared derived-CSP fixture table is `consumer-examples/shared/csp_fixtures.py`, imported by both test suites. Edit the canonical file, run `python3 tls-edge/tools/sync_consumer_shared.py`, and commit canonical plus copies; never edit a vendored copy by hand.
- **Scanner and importer symlink policy (never follow)**: a symlinked file is skipped and a symlinked directory is not descended into; skipped symlinks are counted in `files_skipped`. A symlink source, a symlink inside a folder import, or a symlink zip member is refused.
- **Derived CSP scanner: shared classification contract** (the same rules as
  `nginx-mariadb`, with mirrored fixtures in both test suites): resource
  attributes map to directives (`<script src>`, `<link rel=stylesheet>`,
  `<iframe>/<embed>/<frame>/<object>`, `<img>/<video>/<audio>/<track>`, `<meta property=og:image>`,
  SVG
  `<image href>`, `<source src>` as `img-src` when image by extension or
  `type=image/...` else `media-src`); `<link as=...>` is honoured only with
  `rel=preload` (`modulepreload` for scripts). CSS rules: `@import` →
  `style-src`; `@font-face` and font-file URLs → `font-src`; every other CSS
  `url(...)` (outside `@font-face`, including a `style=` attribute) → `img-src`
  regardless of extension. A CSS `url(...)`/`@import` referencing `ws://` or
  `wss://` also records `connect-src` in addition to its asset directive. URL
  matching uses a left word boundary before the scheme, so a longer identifier
  such as `xwss://` or `xhttps://` is not treated as a URL. `ws://`/`wss://` and real API call sites — `fetch(`,
  `axios(`/`axios.get(`, `.open(method, url)`, WebSocket/EventSource,
  `sendBeacon(`, `.ajax(`, PHP cURL, and `createClient(...)` first arguments —
  are `connect-src`. A plain URL literal in script code (inline or external,
  protocol-relative `//host` included) is classified only by asset extension
  (`.js`/`.mjs` → `script-src`, `.css` → `style-src`, image → `img-src`, font →
  `font-src`, media → `media-src`); a bare URL with no asset extension or a
  literal after merely naming `XMLHttpRequest`/`axios` etc. gets no directive.
  `<script src>` blocks are `script-src` and a fallback body inside them adds
  no `'unsafe-inline'`; an inline JS `<script>` block without `src` and with
  non-empty content adds `'unsafe-inline'`, as do inline `on*=` attributes and
  `javascript:` links on `<a>`/`<area>`. Every non-empty `on*=` attribute value
  and the body of a `javascript:` link are also scanned as JS code, with the
  same classification rules as inline script bodies (so a `fetch(...)` origin in
  an inline handler is `connect-src`, and an image literal is `img-src`). A
  non-JavaScript `<script type>` block (for example `application/ld+json`,
  `application/json`, `text/template`; executable JS is absent/empty type,
  `module`, or a MIME type ending in `javascript`/`ecmascript`) is data and
  contributes neither `'unsafe-inline'` nor origins — its body is excluded from
  markup-tag, `<style>`-block, API-call and code-context scanning, including in
  PHP files; a `<style>` block inside a JS script body is likewise not markup
  (its URL literals follow the script-code asset-extension rule, so a `.css`
  literal adds the `style-src` origin without `'unsafe-inline'`). PHP files are
  scanned by the same quote-, comment- and CDATA-aware
  `_tokenize_markup(..., php=True)` tokenizer as markup, with `<?`/`<?php`/`<?=`
  treated as PHP text rather than declarations, so tags and blocks emitted by
  PHP code are extracted; the `.php` whole-file API-call scan runs over the
  normalised text outside inactive spans. Before both the tokenizer and the
  whole-file sweep, `.php` text is normalised by replacing every backslash-escaped
  `\"`/`\'` pair anywhere in the `.php` file with `"`/`'` (a documented
  approximation that also normalises a literal backslash-quote in PHP single-quoted
  text), so tags and
  attributes in PHP string literals are tokenised with aligned spans; a
  PHP-emitted inline JS script or `<style>` block adds `'unsafe-inline'` in
  both scanners. `data:image/` and `data:font/` add `data:` to
  `img-src`/`font-src` only when the token appears outside inactive spans
  (HTML comments, CDATA, declarations and non-JS `<script type>` blocks; `.css`,
  `.js` and `.mjs` files have no markup tokens and are scanned whole), and
  `.json` and tag-free `.txt`/`.xml` contribute no origins or `data:`. There is
  no third-party host or loader-path allowlist in either scanner; both are
  generic; both are quote-, comment- and CDATA-aware tokenizers implementing
  this same classification contract, and mirrored fixture tables in both test
  suites pin identical derived policies for the shared cases. Rules pinned by
  that table: HTML comments (`<!-- ... -->`), CDATA (`<![CDATA[ ... ]]>`) and
  other declarations (`<!...>`) are inactive in markup and in PHP files;
  HTML processing instructions (`<?...>`) are inactive in markup, while in
  PHP `<?`/`<?php`/`<?=` are PHP code, not declarations, so tags and blocks
  emitted by PHP code are still extracted; a quoted attribute value may
  contain `>`, `<script>` or `<style>` without starting/ending a tag or block;
  an unquoted `<` followed by a letter or `/` inside a start tag makes that
  tag incomplete (no contribution) while later markup stays scannable;
  unclosed `<script>`/`<style>` blocks run to EOF and are classified when
  non-empty (an unclosed `<style>` body records `'unsafe-inline'` and its CSS
  origins in both stacks, `.html` and `.php`); `</script/>` and `</style/>`
  (an end tag with `/` after the name) close raw-text blocks; duplicate
  attributes keep the first occurrence (`html_dup_attr`, `html_dup_src`);
  `<script/>` is raw text, not self-closing (`html_selfclose`); a `src`
  attribute present with any value, including valueless `src`, suppresses the
  fallback body's `'unsafe-inline'`; inline `on*=` attribute values and
  `javascript:` link bodies are scanned as JS code; `data:` tokens count only
  outside inactive spans (comments/CDATA/declarations/non-JS script blocks)
  while `.css`/`.js` are scanned whole; PHP string escapes `\"`/`\'` are
  normalised in `.php` (the documented approximation above); IPv6 literal hosts
  are not emitted as CSP origins; and CSS quoted `url(...)`/`@import` targets
  may contain `)`.
- **php image**: `php/Dockerfile` adds `gd` (freetype/jpeg/webp), `exif`, `intl`
  and copies `php/zz-site.ini` (`display_errors = Off`, `error_reporting = E_ALL
  & ~E_DEPRECATED`, `log_errors = On`, `error_log = /proc/self/fd/2`,
  `expose_php = Off`, upload limits). PHP errors go to the container stderr
  (`docker logs`) instead of response bodies. The local image tag is
  `apache-mariadb-php:v1`.

Consequences, stated plainly:

- **(a) Weaker XSS defence when content needs it.** If the imported content has
  inline scripts/handlers or external script origins, the derived policy allows
  `'unsafe-inline'` in `script-src` and those concrete origins, so an injected
  inline script or a compromised external origin executes in the page origin.
  Static content with no inline code gets no `'unsafe-inline'`; always review
  `run/csp-report.txt` after importing content.
- **(b) PHP has outbound internet access.** The `egress` bridge is an ordinary
  non-internal Docker network: a compromised PHP process can initiate
  connections to arbitrary hosts. The database remains private-only and `web`
  keeps only the external ingress it already had.
- **(c) PHP can alter served content.** The read-write webroot mount means a
  compromised PHP process can rewrite `index.html` or any served file in
  `vol-web-html` (and add a `.htaccess`, which Apache honours — see above).
- **(d) Container hardening is unchanged.** `web`/`php`/`db` users,
  `cap_drop: ALL` (no web capability at all), read-only root filesystems,
  `no-new-privileges`, secrets through `/run/secrets/*`, no published host
  ports, and db only on the internal private network.
- **(e) Uploads and mail.** The upload directory must be group-writable by
  `DOCKER_GID` (mode `0775`) for php to write it; `configure --import`
  preserves a pre-existing top-level `uploads/` directory's group and `0775`
  write bit (and takes the stack's `DOCKER_GID` via the importer's
  `--docker-gid` flag when known); its content is operator data and never
  ships. No mail relay is configured: PHP `mail()` has no MTA, so a
  mail-sending page (e.g. `senden.php`) fails until an SMTP relay is supplied.

## 7. What to re-verify after any change

| fact | command (on the host) |
|---|---|
| no published host ports | `docker ps --format '{{.Names}} {{.Ports}}'` — only internal `8080/tcp`, `9000/tcp`, `3306/tcp`; `docker inspect … HostConfig.PortBindings` is `{}` |
| private network is internal | `docker network inspect <prefix>-stack_private --format '{{.Internal}}'` → `true` |
| membership | db only on private; php on private + egress; web on private + `ingress_public` when publishing |
| secrets modes | `stat -c '%a %U:%G'` on `.ciu/secrets/apache_mariadb/*` → `440` |
| container hardening | `docker inspect` `HostConfig` rows: `User`, `CapDrop`, `CapAdd` (empty for web/php), `ReadonlyRootfs`, `SecurityOpt` (no-new-privileges) |
| response headers | `curl -sSI https://<domain>/` shows CSP, nosniff, X-Frame-Options, HSTS |
| dotfile/dynamic rules | `curl -o /dev/null -w '%{http_code}' https://<domain>/.env` → 403; `/healthz` → 200 `ok`; `/uploads/x.php` → 403 |
| header trust | request with `X-Forwarded-Proto: https` → 200; without → 301 |
| webroot readability | `namei -l <root>/stack/vol-web-html/index.html` from the host (uid 82 must read it: `0644`/`0755`) |
