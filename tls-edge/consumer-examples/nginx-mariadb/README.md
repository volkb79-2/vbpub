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
  image does not bundle `pdo_mysql`).

## Quick start

Prerequisites: a running `tls-edge` owning the `ingress_public` network, the
domains' DNS pointing at this host, and `ciu` on `PATH` (or
`NGINX_MARIADB_CIU=/path/to/ciu`). Work from this directory.

```sh
ciu env generate                     # once per checkout: writes ignored ciu.env
./bootstrap.sh init                  # private bring-up; builds the local php image
./bootstrap.sh configure --domain a.example --domain www.a.example
./bootstrap.sh status
```

`configure` validates the domain set as bare DNS names (the first one is the
canonical domain, recorded beside the page in `site-config.json`), runs CIU mode
`configure` with **no edge surface**, waits for the seed job's receipt, records the applied set under
`.ciu/nginx-mariadb/run/domains.env`, and only then publishes with a normal
`ciu up` whose router rule covers exactly that set. `./bootstrap.sh up` re-ups
with the recorded set; it refuses if the last configure receipt is not `ok`.

A bare `ciu up --dir .` publishes the fallback host `nginx-mariadb.<PUBLIC_FQDN>`
only (no configured set).

## Webroot: where content goes

CIU creates the webroot hostdir declared as `[nginx_mariadb.web.hostdir] html`
in `ciu.defaults.toml.j2` as `vol-web-html` beside this file
(`vol-<service>-<purpose>`) and owns it as `CONTAINER_UID:DOCKER_GID`
(mode 0775). Its absolute host path is what the compose template emits
(no path is hardcoded); `web` and `php` mount it read-only at `/var/www/html`.

**To serve your own site, put the files in `vol-web-html/`** — `index.php` and
`index.html` are served by nginx, `index.php` runs through PHP-FPM. The
`configure` step seeds a demo page (`index.php` + `site-config.json`) into the
webroot and a demo table into the database; the page mirrors the request's
`Host` header and reads the demo rows when you click "Read demo rows". Removing
`index.php` and adding your own content replaces it. Content changes need no
restart.

Database data lives in the named Docker volume `db_data` (not a host
directory); `ciu clean` removes it together with the stack.

The webroot directory is gitignored (`vol-*/`). Files you place there must be readable by the
nginx worker (uid 101) and by php (uid 82): use `0644` files and `0755` directories (the
`configure` step seeds its own files `0644`). A restrictive umask (`0600`) or `0640 root:994`
leaves nginx unable to read them. See [docs/SECURITY.md](docs/SECURITY.md) for the root vs
non-root consequences.

## Modes

| Mode | What it renders | Public? |
|---|---|---|
| `init` | base stack + `ciu.compose.init.yml.j2` receipt job (db user connect proof) | no |
| `configure` | base stack + `ciu.compose.configure.yml.j2` seed job (demo table + page) | no |
| `normal` | base stack only, edge labels and `ingress_public` | yes |

Modes come from `ciu.global.defaults.toml.j2` (`[deploy.modes.*]`); the base
template branches on `ciu.mode.name`, so `init`/`configure` carry no label and
no ingress network (Compose cannot unpublish from an overlay — the mode decides
the block).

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
| `templates/nginx-site.conf.j2` | rendered nginx server config (configfile S5.3a) |
| `templates/site-index.php` | the demo page installed into the webroot |
| `hooks/validate_public_host.py` | `pre_compose` hook: refuses invalid public hosts |
| `hooks/domain_set.py` | host-side `--domain` validation for `configure` |
| `hooks/db_common.sh`, `hooks/init_db.sh`, `hooks/configure_site.sh` | the one-shot jobs |
| `php/Dockerfile` | php-fpm base (cmru pin) + `pdo_mysql` |
| `bootstrap.sh`, `bootstrap.env` | operator wrapper: `init`, `configure`, `up`, `status` |
| `cmru.toml`, `versions/oci-images.json` | version targets, installer declaration and the resolved pins |
| `bundle.toml`, `tools/bundle_wheels.py`, `tools/bundle_contract.py` | release bundle recipe and wheel staging |
| `installer/adapter.py`, `get.py` | install-time adapter and the generated installer |
| `docs/INSTALL.md` | install, operate and update an installed instance |
| `docs/SECURITY.md` | canonical security/hardening record: trust boundaries, modes, container identities/capabilities, root vs non-root consequences, secrets, the strict-CSP PoC limits |
| `tests/` | offline render, contract and installer tests |
