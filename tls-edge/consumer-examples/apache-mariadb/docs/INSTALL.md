# Installing and operating apache-mariadb

apache-mariadb is a generic, hardened **Apache httpd + PHP-FPM + MariaDB** stack for the
host-side `tls-edge`, packaged as a self-contained CIU **root**. `get.py` downloads one release
bundle, verifies it, and builds a private venv from the **bundled** `ciu` and its dependency
wheels. Nothing is fetched from PyPI or GitHub after the download, and the stack runs from one
path (`stack/`) that never changes between updates.

**This release contains no site content and no credential.** No web page, page template, database
dump or password is part of the bundle: the bundle is the stack and its machinery. The operator
supplies the domain set at `configure`, puts their own files (including `.htaccess`) in the
webroot, and lets CIU generate the database passwords on first run.

All examples use `example.test`, a reserved placeholder; use your own domain.

## 1. What you get

```text
<root>/                           instance root (default system root: /srv/apache-mariadb-instance)
  bin/ciu                         -> ../current/venv/bin/ciu (the bundled ciu)
  bin/apache-mariadb              instance launcher: runs the stack's bootstrap.sh
  bin/apache-mariadb-installer    copy of get.py for update / status / rollback
  current                         -> releases/<tag>-<sha12>-<variant>   (atomic switch)
  releases/                       previous releases kept for rollback
  stack/                          THE CIU ROOT: always run the stack from here
    ciu                           self-locating stub: execs the ciu pinned by `current`
    bootstrap.sh, bootstrap.env   the stack's one wrapper and its committed config
    hooks/                        the one-shot jobs and the host-side domain validation
    templates/                    the Apache httpd.conf, healthz text and the demo page
    web/Dockerfile, web/mod_forwarded_ssl.c  the local web image (pinned httpd + the module)
    php/Dockerfile, php/zz-site.ini          the local php-fpm image (official base + pdo_mysql/gd/exif/intl) and its php.ini
    versions/oci-images.json      the cmru-resolved image pins this release was built with
    .git, .gitignore              a one-commit repository so ciu can run (see 2)
    .ciu/                         ciu state: secrets, receipts, the applied domain set
    vol-web-html/                 the webroot hostdir (created by ciu; your content goes here)
```

Container names derive from `apache-mariadb-<INSTANCE_ID>`; `<INSTANCE_ID>` is derived from the
physical path `<root>/stack`, which is stable across updates **at one root** but changes if the
root is moved (section 9). Apache publishes **no host port**: the host's `tls-edge` owns 80/443
and routes the configured domain set to the `web` router over the internal network. The stack
has **one profile**: `AllowOverride All` makes the `.htaccess` in the webroot the behaviour
source, and `mod_forwarded_ssl` makes its `%{HTTPS}` honour `X-Forwarded-Proto: https` behind the
edge (see [DESIGN.md](DESIGN.md) and [SECURITY.md](SECURITY.md)).

## 2. Requirements

- Linux x86_64 with Docker (the daemon socket must be usable by root), `git`, `bash` and
  `python3` 3.13 or 3.14.
- `git` is not for the repository: a standalone CIU root that is **not** a git repository
  cannot run `ciu env generate` or `ciu up` (CIU-163). The installer creates an empty identity
  in `stack/` so an instance never needs a vbpub checkout.
- The bundle is per interpreter: `--variant py313` for Python 3.13, `--variant py314` for
  Python 3.14 (`python3 --version` tells you which). A mismatch fails closed at install — the
  platform wheels do not match the interpreter.
- A running `tls-edge` on the same host, owning the `ingress_public` Docker network, and DNS for
  the name(s) you configure pointing at this host.
- A released `ciu` at or above **7.31.1**. `ciu up --mode` arrived in `7.29.0` (CIU-249 carve (a));
  `7.30.0` lets a vendored ciu resolve its own project root (CIU-254); `7.31.0` fixes CIU-256 (a
  `--mode` run's residue sweep removed every container it had just started); and `7.31.1` fixes
  CIU-257 (a native install at a path the host mount table does not know could adopt another
  project's `PHYSICAL_REPO_ROOT` and `INSTANCE_ID`). A bundle built on an older released ciu
  installs and then cannot complete `init`, or completes it under a borrowed identity.

## 3. Install

`install_dir_system` (`/srv/apache-mariadb-instance`) is the default root of a system install, not
a constraint: pass `--root PATH` (absolute) to install at any other path, e.g.
`/srv/apache-mariadb-instance-<site>`. With `--root` and no `--scope`, the scope is derived from
the effective uid: a root install (`sudo`) derives `system`, any other user derives `user`.
Without `--root`, `--scope` defaults to `system`; a non-root `get.py install` then fails with
exit 3, so pass `--scope user` for the default-root user install (see below). An explicit
`--scope` wins (`--scope system` still requires root; `--scope user` is allowed for any uid).

```bash
# Choose the root (default /srv/apache-mariadb-instance; use --root for any other path).
ROOT=/srv/apache-mariadb-instance-example
sudo install -d -m 0755 "$ROOT"
# Fetch get.py from the RELEASE TAG, not the moving `main` branch (it runs as root).
TAG='apache-mariadb-vX.Y.Z' # replace with the release tag
curl -fsSLO "https://raw.githubusercontent.com/volkb79-2/vbpub/${TAG}/tls-edge/consumer-examples/apache-mariadb/get.py"
sudo python3 get.py install --root "$ROOT" --version "$TAG" --variant py313
cd "$ROOT/stack"
# If Docker has no group entry, use: sudo env DOCKER_GID=<gid> ./ciu env generate
sudo ./ciu env generate
sudo env PUBLIC_FQDN=example.test ./ciu check
```

`ciu env generate` writes this root's own CIU identity. `ciu check` renders the templates offline
and starts nothing: it validates the root, its Compose render and the `pre_compose` host rule.
`PUBLIC_FQDN` is the host's DNS suffix; the stack's default hostname is `apache-mariadb.<suffix>`,
and the `pre_compose` hook refuses a scheme, port or path in any configured host on **every**
`ciu up`, not only in `ciu check`.

The installer asks one question on a terminal: whether to install a weekly auto-update timer
(`auto_update_timer`, default no — see 6). In an unattended install the default (no timer) is used
unless `--unattended --answers FILE` supplies `auto_update_timer = true`.

### Installing as a non-root user

Run `get.py` **as that user**, not as root followed by a `chown`: `get.py` attributes ownership
and scope from the effective uid, and a root install leaves root-owned files and system-scope
units. Create the root owned by that user, run the installer with `--root`, and run every later
`update`/`status`/`rollback` as the same user with the same `--root`:

```bash
ROOT=/srv/apache-mariadb-instance-site
sudo install -d -o apachemdb -g apachemdb -m 0755 "$ROOT"
sudo -u apachemdb python3 get.py install --root "$ROOT" --version "$TAG" --variant py313
sudo -u apachemdb "$ROOT/bin/apache-mariadb-installer" update --root "$ROOT" --variant py313
```

A non-root `--root` derives `--scope user`: no root is needed, and the optional auto-update timer
(if enabled) writes user units under `${XDG_CONFIG_HOME:-~/.config}/systemd/user/` and prints the
`systemctl --user` enable commands. For a default-root user install (no `--root`), pass
`--scope user`; the root is `${XDG_DATA_HOME:-~/.local/share}/apache-mariadb-instance`. Run every
stack command as that user and export `CGROUP_PARENT_DEV_INTERACTIVE` first, naming a **loaded**
slice (`systemctl list-units --type=slice` lists the candidates), because ciu >= 7.28.0 refuses
`ciu up` without it.

## 4. Initialise, configure, publish

Every stack command is the launcher, which runs `stack/bootstrap.sh` with the bundled ciu first on
`PATH`. From anywhere:

With `ROOT` set as in section 3 (the default root is `/srv/apache-mariadb-instance`). The `sudo`
forms below assume a system-scope instance; for a user-scope instance run every command as the
instance's owner user without `sudo`:

```bash
sudo "$ROOT/bin/apache-mariadb" init            # private bring-up, published NOWHERE
sudo "$ROOT/bin/apache-mariadb" configure --domain example.test --domain www.example.test
sudo "$ROOT/bin/apache-mariadb" status
sudo "$ROOT/bin/apache-mariadb" up
```

`init` renders `ciu up --mode init`: the stack is published **nowhere** while it initialises, it
builds the two local images from `stack/web/Dockerfile` (the pinned official httpd base plus
`mod_forwarded_ssl`) and `stack/php/Dockerfile` (the httpd, mariadb and php-fpm base images are
the cmru-resolved pins in `stack/versions/oci-images.json`) and waits for the one-shot receipt
that proves the application database user can connect.

`configure --domain HOST [...]` validates the domains as bare DNS hostnames (the first is
canonical), runs `ciu up --mode configure` — still private — to seed the demo table with the
application user and install the demo page into the webroot, records the applied set under
`stack/.ciu/apache-mariadb/run/domains.env`, and only then publishes with a normal `ciu up` whose
edge router rule covers exactly that set. `up` re-ups at the recorded set and refuses while the
last configure receipt is not `ok`. A configured domain set **replaces** the stack's default
hostname.

`configure --domain HOST [...] --import PATH` imports a content folder or a `.zip` into the
webroot: `PATH` must live strictly inside this CIU root (for example under the ignored `imports/`
directory beside `bootstrap.sh`; the root itself and outside paths are refused, because the host
Docker daemon resolves the bind source on the host filesystem). The import **replaces** the
webroot content, strips a single common top-level directory from a zip, refuses
symlinks (in a zip or anywhere in a folder import)/absolute/`..`/`.`/empty-component/backslash/duplicate/special-file/conflicting zip members, normalises modes
to `0644` files and `0755` directories, records `run/import.env`, and makes the configure job skip
the demo page (the demo table is still seeded). The top-level `uploads/` directory itself is
preserved in place (its inode, group and `0775` write bit for php) while existing files inside
`uploads/` are removed by the replacement; a newly imported `uploads/` becomes `0775`. The importer accepts an optional `--docker-gid GID` to set
that directory's group to `DOCKER_GID` (best effort); `bootstrap.sh configure --import` passes
the stack's gid when known (`ciu.instance.generated.toml`, the rendered global config, or the
environment). Give `--import` at most once per invocation; a later `configure` invocation replaces
the content again.

The Content-Security-Policy is **derived at configure time** from the content in the webroot
(imported or placed there before `configure`) by `stack/hooks/content_csp.py`, recorded in
`run/csp.env` and each render exports it as `APACHE_MARIADB_CSP` (so `up` keeps it). With no
content and no recorded `csp.env` the Apache template renders the strict generic default
(`default-src 'self'` plus a fixed non-negotiable tail; see [SECURITY.md](SECURITY.md)).
Domain-bound absolute URLs inside the content are not rewritten: see the repository's
`scripts/httpdocs-relink/` helper and review `.htaccess` host rules yourself.

The apex → `www` (or other canonical-host) redirect is the operator `.htaccess`'s own rule:
Apache reads the `.htaccess` in `stack/vol-web-html` (`AllowOverride All`), and
`mod_forwarded_ssl` makes `RewriteCond %{HTTPS} off` see an HTTPS request arriving through the
edge (`X-Forwarded-Proto: https`), so the redirect fires only for a genuinely wrong host, not in a
loop. There is no strict/relax profile and no `configure-relax` command — the `.htaccess` is the
behaviour source, php always has the `egress` bridge and a read-write webroot mount, and the CSP
is derived from the content at configure time (the strict generic default when none is present).
Read [SECURITY.md](SECURITY.md) §6 for the consequences.

The webroot is `stack/vol-web-html` (CIU's hostdir, owned by `CONTAINER_UID:DOCKER_GID`).
`configure --import PATH` takes a folder or `.zip` under this CIU root, replaces the webroot
content (a single common top-level zip directory is stripped; symlinks, absolute and traversing
members are refused; modes become `0644`/`0755` except a preserved top-level `uploads/`, which
keeps its group and `0775` write bit and takes `--docker-gid` when supplied), and derives the CSP
from what it finds; the
configured hosts are excluded (`--own-host HOST` repeatable). The demo page (`index.php` +
`site-config.json`) is seeded by `configure` unless `--import` was used (then the demo page is
skipped and imported content is kept); you can also put your own files there before `configure`
— the `.htaccess` is honoured, `index.php` runs through PHP-FPM. Removing `index.php` and adding
your own content replaces the demo page with no restart. Re-run `configure` (with or without
`--import`) to re-derive the CSP after changing content.

Before serving content that was authored under a different domain, scan/convert
absolute old-domain links with `scripts/httpdocs-relink/` from the vbpub
repository root; the helper rewrites ordinary content links to root-relative
paths, reports domain-bound references and `.htaccess` host/CSP rules for
manual regeneration, and never alters third-party origins. Remember to update
or regenerate the `.htaccess` canonical-host rule and CSP origins yourself —
the helper never rewrites server config, and a file scan cannot see database
rows.

The upload directory (for example `stack/vol-web-html/uploads/`) must be group-writable by
`DOCKER_GID` (mode `0775`, owner `CONTAINER_UID:DOCKER_GID`) for php (uid 82 in `DOCKER_GID`) to
write it; its content is operator data and never ships. `configure --import` preserves a
pre-existing top-level `uploads/` directory itself (its inode, group and `0775` write bit) while
removing existing files inside it, and passes the stack's `DOCKER_GID` to the importer's
`--docker-gid` option when known. No mail relay is configured, so PHP
`mail()` (e.g. `senden.php`) fails until an SMTP relay exists.

Files you place in `stack/vol-web-html/` must be readable by the Apache worker (uid 82) and by
php (uid 82): use `0644` files and `0755` directories (the `configure` seed is `0644`). A
restrictive umask (`0600`) or `0640 root:994` leaves Apache unable to read them. See
[SECURITY.md](SECURITY.md) for the hardening record and the root vs non-root consequences.

## 5. Operations

| Command | Effect |
|---|---|
| `bin/apache-mariadb init` | private bring-up + db-user proof; builds the local web and php images |
| `bin/apache-mariadb configure --domain HOST ... [--import PATH]` | seed the demo table/page (or import content), derive the CSP, record the domain set, publish |
| `bin/apache-mariadb up` | re-up at the recorded domain set |
| `bin/apache-mariadb status` | record, receipts and `ciu status` |

Database data lives in the named Docker volume `db_data`; `ciu clean --dir stack --yes` removes the
containers, the volume and the webroot hostdir, while keeping the generated secrets (pass `--secrets`
to remove those too — the database takes its passwords only on first initialization, so rotating
them also resets the data).

## 6. Updating, rolling back and the optional auto-update timer

With `ROOT` set as in section 3 (the default root is `/srv/apache-mariadb-instance`). The `sudo`
forms assume a system-scope instance; a user-scope instance runs the same commands as its owner
user without `sudo`:

```bash
ROOT=/srv/apache-mariadb-instance   # the root chosen in section 3
sudo "$ROOT/bin/apache-mariadb-installer" update --root "$ROOT" --variant py313
sudo "$ROOT/bin/apache-mariadb" status       # status of the stack, from the stack
sudo "$ROOT/bin/apache-mariadb-installer" status --root "$ROOT"
sudo "$ROOT/bin/apache-mariadb-installer" rollback --root "$ROOT"
```

`update` installs the newest release (or `--version TAG`), keeps the previous one for rollback, and
re-syncs `stack/` to the new release. The sync touches only the files the release ships: `.ciu/`
(secrets, receipts, the applied domain set), `vol-web-html/`, rendered TOML and Compose are never
written or deleted, and a file you edited under `stack/` that the new release would change makes the
sync **refuse** before `current` moves (`--overwrite-local` replaces it, saving the original under
`shared/overwritten/`). `rollback` re-points `current` at the previous release and re-syncs `stack/`
the same way. Neither action rewrites your domain set or your data. The interpreter variant is
remembered: a later `update` without `--variant` stays on the interpreter the instance was installed
with.

The images are **pinned per release** in `stack/versions/oci-images.json` (httpd and php-fpm take
the newest stable release, age window 0 days; mariadb keeps the 14-day window). A new httpd or php
release reaches an installed stack when a new `apache-mariadb` release is published with a
re-resolved pin; `update` moves the instance to it. The local web image tag is
`apache-mariadb-web:v1` and the local php image tag is `apache-mariadb-php:v1`; bump a tag when its
Dockerfile changes.

### The optional auto-update timer

Answering `auto_update_timer` with **yes** at install (or on a later `update`) makes the installer
adapter write two systemd units:

| Scope | Unit files | Activation |
|---|---|---|
| system (root install: default root or any `--root` as root) | `/etc/systemd/system/apache-mariadb-update.service`, `.timer` | the adapter runs `systemctl daemon-reload` and `systemctl enable --now apache-mariadb-update.timer` when `systemctl` is on `PATH`; otherwise it prints the commands |
| user (`--scope user`, or a non-root `--root`) | `${XDG_CONFIG_HOME:-~/.config}/systemd/user/apache-mariadb-update.{service,timer}` | the adapter prints `systemctl --user daemon-reload && systemctl --user enable --now apache-mariadb-update.timer` |

The scope is the resolved install scope get.py exports as `CMRU_INSTALLER_SCOPE`, not a property
of the path: the default `/srv/apache-mariadb-instance` and any `--root PATH` can be either scope.
The service is a one-shot `ExecStart=/usr/bin/env python3 "<root>/bin/apache-mariadb-installer" update
--scope <scope> --root "<root>"`; the timer runs it `OnCalendar=weekly`, `RandomizedDelaySec=6h`, `Persistent=true`.
The installer is non-interactive on an update: the stored answers file (`shared/answers.toml`) covers
the timer question. Answering **no** (or flipping the answer off on a later update) removes the unit
files the adapter owns. The timer only updates the bundle (which moves the pinned image versions);
it does not restart the running containers. After an update, re-run `bin/apache-mariadb up` to
recreate a container whose image pin changed.

## 7. Limits

- **No content ships.** The bundle carries the stack, its hooks, templates, web Dockerfile and
  module source, php Dockerfile and site ini, docs and the versions record. The operator supplies
  the domain set at `configure` and places their own files in `stack/vol-web-html/`.
- **ciu floor.** Releases are built against the latest released `ciu`, and the floor is `7.31.1`
  (section 2 explains the four reasons). Below it `init` stops or completes under a borrowed
  identity; nothing else changes.
- **Unsigned releases.** Integrity rests on the SHA-256 sidecar and the in-bundle manifest, served
  from the same origin as the bundle: that detects corruption, not a compromised publisher.
- **The gate lane is the repository's.** `run-gate.toml` is shipped so the root declares its gate
  next to its stack, but the bundle carries no `tests/`: the suite needs the `ciu` source tree and
  runs from the vbpub checkout, not from an installed instance.
- **One instance per root.** The instance root holds one stack; a second site is a second root.

## 8. Where your credentials live

Both database passwords are generated by CIU on the first `ciu up` — random per instance, never
committed, rendered into a tracked file or printed:

```text
<root>/stack/.ciu/secrets/apache_mariadb/db_password          the application database user
<root>/stack/.ciu/secrets/apache_mariadb/db_root_password     MariaDB root
```

They are bind-mounted read-only into the containers as files and consumed through `*_FILE`, so the
values never enter a container environment or `docker inspect`. `.ciu/` is the only copy of these
secrets: back it up beside your data, and keep it out of any backup you hand to someone else.

## 9. Moving the instance

Renaming the instance root is supported, but the stack's CIU identity is derived from the
physical path (`<root>/stack`), so a moved stack is a NEW instance with a new `INSTANCE_ID` and
new container names.

Run every command below as the instance's owner user: root for a system-scope instance, the
installing user for a user-scope instance (no `sudo` for a user-scope instance; from a root
shell use `sudo -u <owner>`). The `sudo` forms shown assume a system-scope instance; the move
itself may need root if the parent directory is not writable by the owner.

1. Stop the old containers (they belong to the OLD `INSTANCE_ID`); `ciu down` preserves the
   volumes, so run `ciu clean` too if the old instance's volume and webroot should be removed:

   ```bash
   OLD=/srv/apache-mariadb-instance-example
   NEW=/srv/apache-mariadb-instance-example-2
   sudo "$OLD/stack/ciu" down --dir "$OLD/stack"
   # optional, destructs the OLD instance's db_data volume and webroot hostdir:
   sudo "$OLD/stack/ciu" clean --dir "$OLD/stack" --yes
   ```

   `stack/ciu` is the installer's pinned ciu stub; `--dir` names THIS stack rather than the
   current directory (CIU S1.2). `ciu down` stops the containers but keeps the volumes;
   `ciu clean` removes them.
2. Move the directory:

   ```bash
   sudo mv "$OLD" "$NEW"
   ```

3. Repair the instance at NEW with one mutating transaction; run it as the owner user (root for
   a system-scope instance, the installing user for a user-scope instance):

   ```bash
   sudo "$NEW/bin/apache-mariadb-installer" update --root "$NEW"
   ```

   This rewrites the kept release venvs in place (their console-script shebangs and `pyvenv.cfg`
   named OLD), rewrites the self-locating `stack/ciu` stub if it still has the pre-DEC-022
   absolute content, rewrites `bin/apache-mariadb` with `ROOT="NEW"`, and rewrites the systemd
   timer unit (if enabled) with the NEW `ExecStart` and the same resolved scope. If the copied
   `bin/apache-mariadb-installer` predates `--root` (pre-DEC-022), run the current release tag's
   `get.py update --root "$NEW"` instead (it copies itself into `bin/`). Repair FIRST so
   `stack/ciu` runs again; `status --root NEW` works read-only at any point.
4. The installed `ciu.env` still holds the OLD `REPO_ROOT`/`PHYSICAL_REPO_ROOT`/`INSTANCE_ID`,
   and CIU S1.2 refuses a stale `REPO_ROOT`, so regenerate the root's CIU identity inside NEW
   (the repaired stub now runs):

   ```bash
   cd "$NEW/stack"
   sudo ./ciu env generate
   ```

5. Bring the new instance up and re-check:

   ```bash
   sudo "$NEW/bin/apache-mariadb" check
   sudo "$NEW/bin/apache-mariadb" up
   ```

**What keeps working without the re-run:** `state.json`, `current`, the relative `bin/<cmd>`
launchers, the self-locating `stack/ciu` stub text, `current/venv/bin/python` (a symlink), and
`status --root NEW` (read-only; health check passes). **What does NOT work until the re-run:**
the installed console-script shebangs still name OLD, so `stack/ciu` / `bin/ciu` fail with
"cannot execute: required file not found"; `bin/apache-mariadb` still has `ROOT="OLD"`; the
systemd service still has the OLD `ExecStart`; and the old `ciu.env` identity makes CIU refuse
the stack at NEW until `ciu env generate` runs (so regenerate it after the repair, which makes
`stack/ciu` run again). The database volume and webroot hostdir belong to the OLD instance (its
compose project): `ciu down` preserves them, `ciu clean` removes them; the new instance starts
empty unless you copy your data across before `up`.
