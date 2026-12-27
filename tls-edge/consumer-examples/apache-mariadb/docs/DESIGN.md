# Design record — apache-mariadb: why `mod_forwarded_ssl`, and the alternatives

This is the design record for the one non-obvious piece of `apache-mariadb`:
the tiny Apache module built in `web/Dockerfile`, which lets an operator-owned
`.htaccess` work unchanged behind the TLS-terminating `tls-edge`. It also
records the two structural choices (official httpd + PHP-FPM instead of
`php:apache`, and ONE profile with `AllowOverride All`).

## 1. The problem

`tls-edge` terminates TLS at the edge (Traefik) and forwards **plain HTTP** to
the container on port 8080 with the header `X-Forwarded-Proto: https`.

- In httpd 2.4.72, `mod_rewrite`'s `%{HTTPS}` expands to
  `ap_ssl_conn_is_ssl(r->connection)` (`modules/mappers/mod_rewrite.c:2106`),
  which reads the **real TLS socket state** (mod_ssl), NOT the
  `X-Forwarded-Proto` header.
- Measured in `httpd:2.4.72-alpine`: `SetEnvIf X-Forwarded-Proto "^https$"
  HTTPS=on` does **not** satisfy `%{HTTPS}` (it is still "off").
- The operator `.htaccess` contains:

  ```apache
  RewriteCond %{HTTPS} off
  RewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [L,R=301]
  ```

  Without a fix every request — including the HTTPS ones arriving through the
  edge — matches that condition, so Apache redirects to itself forever and the
  browser reports `ERR_TOO_MANY_REDIRECTS`.
- Port 80 never reaches the stack (the edge owns 80/443), so the operator's
  question was: why not simply drop the redirect? Because the edge forwards
  plain HTTP to Apache, `%{HTTPS}` is off for every request, including the ones
  the client made over HTTPS; the redirect is the site's own canonicalisation
  and must keep working.

## 2. Option 1 — ADOPTED: `mod_forwarded_ssl`

A ~45-line Apache module (`web/mod_forwarded_ssl.c`), compiled in a build stage
of `web/Dockerfile` from the SAME pinned official httpd base
(`httpd:2.4.72-alpine@sha256:5f1037…`):

- `xfp_post_read_request` (hook `ap_hook_post_read_request`, `APR_HOOK_FIRST`)
  reads `X-Forwarded-Proto` from the request headers and, when it equals
  `https` (case-insensitive, `apr_strnatcasecmp`), sets the connection note
  `forwarded-ssl` on `r->connection->notes`.
- `xfp_ssl_is_ssl` (hook `ap_hook_ssl_conn_is_ssl`, `APR_HOOK_FIRST`) returns
  `OK` when that connection note is set, else `DECLINED` — so `%{HTTPS}`
  becomes "on" for a request that arrived through the edge with the header, and
  stays "off" otherwise.
- Build stage: `apk add --no-cache --virtual .build-deps apr-dev apr-util-dev
  gcc musl-dev`, copy the source into a writable `/tmp/mod` (apxs creates
  `.libs` and `.o` next to the source, so it must not run on the read-only
  source), `apxs -c mod_forwarded_ssl.c`, copy
  `.libs/mod_forwarded_ssl.so` to `/out/`, then `apk del .build-deps`.
- Final stage: the official httpd image plus that one ~17 KB `.so` at
  `/usr/local/lib/apache2/mod_forwarded_ssl.so`. No runtime packages are added;
  the httpd.conf loads it with `LoadModule forwarded_ssl_module
  /usr/local/lib/apache2/mod_forwarded_ssl.so`.

Consequences (all probed in `httpd:2.4.72-alpine`, the final shape: non-root
uid 994, `--read-only`, `--tmpfs /tmp`, `-f /etc/apache2/httpd.conf`):

- The operator `.htaccess` stays **byte-identical**.
- With `X-Forwarded-Proto: https`: `GET /` → 200 `index.html` with
  `Cache-Control: no-cache` (the `.htaccess` cache rules still run); a deep
  link serves the SPA `index.html`; static CSS is 200 `public, max-age=604800`;
  the apex host 301s to `https://www.<host>/…` (the `.htaccess`'s own rule on
  `%{HTTP_HOST}`).
- With NO header (a caller on the docker network): `%{HTTPS}` stays off →
  `DECLINED` → the 301 fires as before; plain callers cannot bypass the
  redirect.
- The trust boundary is the edge: a direct caller inside the docker networks
  could spoof the header. The web container publishes no host port and only the
  edge joins `ingress_public`; this is recorded in `docs/SECURITY.md`.

## 3. Option 2 — REJECTED: edit the operator `.htaccess`

Add `RewriteCond %{HTTP:X-Forwarded-Proto} !^https$ [NC]` before the redirect
rule. Measured: `%{HTTP:X-Forwarded-Proto}` does work in `RewriteCond`.

Rejected because:

- It modifies **operator-owned content** outside the release (the webroot is
  the operator's; the stack ships no site content).
- The file would then also redirect on a host doing **real TLS** (where
  `X-Forwarded-Proto` may be absent or different).
- The next content export from the webhosting space **drops the added
  condition** and re-breaks the site silently — a fragility the server-side
  fix removes.

## 4. Option 3 — REJECTED: terminate TLS inside Apache + Traefik `serversTransport`

Arrange a (self-signed) TLS listener inside the Apache container and point
Traefik at it with a backend `serversTransport`.

Rejected because:

- Measured on traefik v3.7: Docker provider **labels cannot define a
  `serversTransport`** — the configuration reports `field not found, node:
  serverstransport`, and the HTTPConfiguration `serversTransports` field is
  `label:"-"` (not label-settable).
- A file-provider transport is referenced only as `name@file` and would
  require changing the **live tls-edge `conf.d`** — outside this stack.
- It would also move TLS/certificate handling and a second TLS endpoint into a
  stack whose contract is "TLS terminates at the edge".

## 5. Behaviour notes from the probe

- `%{HTTPS}` is "on" for a request carrying `X-Forwarded-Proto: https`; a plain
  request gets the 301 (no bypass).
- The `.htaccess` reads `%{HTTP_HOST}`, so the apex → `www` redirect is the
  `.htaccess`'s own rule; the stack does not duplicate it server-side.
- PHP runs through `mod_proxy_fcgi`: `<FilesMatch "(?i)\.php$"> SetHandler
  "proxy:fcgi://php:9000"`.
- `/healthz` is an `Alias` to `/etc/apache2/healthz.txt` outside
  `DocumentRoot`; it returns 200 `ok` with no `X-Forwarded-Proto` header, so the
  container healthcheck works on `127.0.0.1`.
- `/sb_shared.php/x` returns php-fpm's 404 "File not found.": Apache hands the
  `PATH_INFO`-style path to `proxy_fcgi`, whereas the `nginx-mariadb` relax
  template returned the SPA `index.html` fallback there. Both execute the PHP
  source rather than serving it.
- Dotfiles are denied at the server level (`RewriteRule "(^|/)\.(?!well-known)"
  - [F]`), `.env`/`.htaccess` → 403; `/uploads/` static files serve and
  `/uploads/x.php` → 403 via the uploads `FilesMatch` deny; `/uploads/.htaccess`
  → 403 via the dotfile rule; `/sitemap.xml` (rewritten by `.htaccess` to
  `sitemap.php`) and `/sitemap.php` both return 200 PHP output.
- The official httpd image has NO `Entrypoint`: its `CMD` is
  `["httpd-foreground"]`, and compose `command:` REPLACES the image `CMD`. The
  stack's command is therefore `["httpd-foreground", "-f",
  "/etc/apache2/httpd.conf"]`; `httpd-foreground` runs
  `httpd -DFOREGROUND "$@"` after `rm -f /usr/local/apache2/logs/httpd.pid`
  (a no-op with `-f` as non-root on a read-only rootfs; measured `RM_RC=0`).
  (A bare `["-f", ...]` command fails at container start with
  `exec: "-f": executable file not found in $PATH`.)
- The rendered config files are mode `0444`: owned by the run user but read by
  uid 82 (`www-data`); the default `0440` would not be readable by the Apache
  worker (measured necessity).

## 6. The other structural choices

### Official `httpd` image + separate `php-fpm`, not `php:apache`

The official `httpd:2.4.72-alpine` image is the upstream reference Apache build
with its own `httpd-foreground` start script (its image `CMD`, no
`Entrypoint`), and it is small. The PHP-FPM image
stays the official `php:8.5.14-fpm-alpine` (plus the extensions the site needs:
`pdo_mysql`, `mysqli`, `gd`, `exif`, `intl` and `php/zz-site.ini`). PHP runs as
`www-data` on its own container — the same isolation pattern as
`nginx-mariadb` — reachable only from Apache over `proxy_fcgi://php:9000` on
the private network. `php:apache` would bundle a different Apache build and
module set (no pinned `httpd:2.4.72-alpine` base to compile `mod_forwarded_ssl`
against, no separate PHP container boundary).

### ONE profile with `AllowOverride All`

The operator's `.htaccess` is the behaviour source for this site (rewrites,
headers, cache, upload protection). Rather than translating `.htaccess` into a
static server template (what `nginx-mariadb`'s relax profile did), this stack
sets `AllowOverride All` on `/var/www/html` and lets Apache read the file
directly. Consequences accepted and documented in `docs/SECURITY.md`:

- `.htaccess` files in the webroot (including an uploaded one under `uploads/`)
  can set Apache directives; the webroot is operator-owned.
- Script extensions under `/uploads/` are denied at server level in the
  rendered `httpd.conf` regardless of `.htaccess`.
- PHP always gets the `egress` bridge network and a read-write webroot mount,
  because the site needs uploads and outbound API calls; there is no
  strict/relax switch, no `configure-relax` subcommand and no `relax.env`.


## 7. Why the CSP is derived at configure, not committed

The stack is generic and works for arbitrary content a webhoster places in its
webspace. A CSP baked into `templates/apache-site.conf.j2` would name one
site's third-party origins in every install: either it denies the content an
operator actually imported, or the next site inherits permissions for origins
it never uses.

Instead, `configure` derives the policy from the webroot content with the
host-side stdlib scanner `hooks/content_csp.py` and records it in
`.ciu/apache-mariadb/run/csp.env` (mode 0600, ignored), which `bootstrap.sh`
validates and exports as `APACHE_MARIADB_CSP` for every render (`configure`
and `up`). The scanner classifies only origins it actually finds by context
(resource attributes, CSS imports/urls, WebSocket/fetch/cURL literals), adds
`'unsafe-inline'`/`data:` only when the content requires them, excludes the
site's configured own hosts, and keeps a fixed tail: `default-src 'self'`
first and `form-action 'self'; frame-ancestors 'none'; base-uri 'none';
object-src 'none'` last. With no content and no recorded `csp.env` the template
renders the strict generic default, which carries the same fixed tail
including `object-src 'none'`. The derivation is host-side because the
scanner only needs read access to the webroot and must not run as a container
privilege; the trust boundary (who may write the webroot) does not change.

Alternatives rejected: a committed broad CSP (above); a strict/relax mode
switch like `nginx-mariadb` has (it still commits one site's origins and needs
an operator decision per site); scanning inside the container at request time
(adds runtime work and a privileged read path for no benefit over the
configure-time scan).
