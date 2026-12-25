# Installing and operating nginx-mariadb

nginx-mariadb is a generic, hardened **nginx + PHP-FPM + MariaDB** stack for the host-side
`tls-edge`, packaged as a self-contained CIU **root**. `get.py` downloads one release bundle,
verifies it, and builds a private venv from the **bundled** `ciu` and its dependency wheels.
Nothing is fetched from PyPI or GitHub after the download, and the stack runs from one path
(`stack/`) that never changes between updates.

**This release contains no site content and no credential.** No web page, page template, database
dump or password is part of the bundle: the bundle is the stack and its machinery. The operator
supplies the domain set at `configure`, puts their own files in the webroot, and lets CIU generate
the database passwords on first run.

All examples use `example.test`, a reserved placeholder; use your own domain.

## 1. What you get

```text
/srv/nginx-mariadb-instance/       instance root (system scope)
  bin/ciu                          -> ../current/venv/bin/ciu (the bundled ciu)
  bin/nginx-mariadb                instance launcher: runs the stack's bootstrap.sh
  bin/nginx-mariadb-installer      copy of get.py for update / status / rollback
  current                          -> releases/<tag>-<sha12>-<variant>   (atomic switch)
  releases/                        previous releases kept for rollback
  stack/                           THE CIU ROOT: always run the stack from here
    ciu                            stub: execs the ciu pinned by `current` (this is `stack/ciu`)
    bootstrap.sh, bootstrap.env    the stack's one wrapper and its committed config
    hooks/                         the one-shot jobs and the host-side domain validation
    templates/                     the rendered nginx site config and the demo page
    php/Dockerfile                 the local php-fpm image (official base + pdo_mysql)
    versions/oci-images.json       the cmru-resolved image pins this release was built with
    .git, .gitignore               a one-commit repository so ciu can run (see 2)
    .ciu/                          ciu state: secrets, receipts, the applied domain set
    vol-web-html/                  the webroot hostdir (created by ciu; your content goes here)
```

Container names derive from `nginx-mariadb-<INSTANCE_ID>`; `<INSTANCE_ID>` is derived from the
physical path `/srv/nginx-mariadb-instance/stack`, which is why that path is stable. nginx publishes
**no host port**: the host's `tls-edge` owns 80/443 and routes the configured domain set to the
`web` router over the internal network.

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

```bash
install -d -m 0755 /srv/nginx-mariadb-instance
# Fetch get.py from the RELEASE TAG, not the moving `main` branch (it runs as root).
TAG='nginx-mariadb-vX.Y.Z' # replace with the release tag
curl -fsSLO "https://raw.githubusercontent.com/volkb79-2/vbpub/${TAG}/tls-edge/consumer-examples/nginx-mariadb/get.py"
sudo python3 get.py install --version "$TAG" --variant py313
cd /srv/nginx-mariadb-instance/stack
# If Docker has no group entry, use: sudo env DOCKER_GID=<gid> ./ciu env generate
sudo ./ciu env generate
sudo env PUBLIC_FQDN=example.test ./ciu check
```

`ciu env generate` writes this root's own CIU identity. `ciu check` renders the templates offline
and starts nothing: it validates the root, its Compose render and the `pre_compose` host rule.
`PUBLIC_FQDN` is the host's DNS suffix; the stack's default hostname is `nginx-mariadb.<suffix>`,
and the `pre_compose` hook refuses a scheme, port or path in any configured host on **every**
`ciu up`, not only in `ciu check`.

The installer asks one question on a terminal: whether to install a weekly auto-update timer
(`auto_update_timer`, default no — see 6). In an unattended install the default (no timer) is used
unless `--unattended --answers FILE` supplies `auto_update_timer = true`.

For a `--scope user` install the root is `${XDG_DATA_HOME:-~/.local/share}/nginx-mariadb-instance`;
run every stack command as that user and export `CGROUP_PARENT_DEV_INTERACTIVE` first, naming a
**loaded** slice (`systemctl list-units --type=slice` lists the candidates), because ciu >= 7.28.0
refuses `ciu up` without it.

## 4. Initialise, configure, publish

Every stack command is the launcher, which runs `stack/bootstrap.sh` with the bundled ciu first on
`PATH`. From anywhere:

```bash
sudo /srv/nginx-mariadb-instance/bin/nginx-mariadb init            # private bring-up, published NOWHERE
sudo /srv/nginx-mariadb-instance/bin/nginx-mariadb configure --domain example.test --domain www.example.test
sudo /srv/nginx-mariadb-instance/bin/nginx-mariadb status
sudo /srv/nginx-mariadb-instance/bin/nginx-mariadb up
```

`init` renders `ciu up --mode init`: the stack is published **nowhere** while it initialises, it
builds the local php image from `stack/php/Dockerfile` (the nginx, mariadb and php-fpm base images
are the cmru-resolved pins in `stack/versions/oci-images.json`) and waits for the one-shot receipt
that proves the application database user can connect.

`configure --domain HOST [...]` validates the domains as bare DNS hostnames (the first is
canonical), runs `ciu up --mode configure` — still private — to seed the demo table with the
application user and install the demo page into the webroot, records the applied set under
`stack/.ciu/nginx-mariadb/run/domains.env`, and only then publishes with a normal `ciu up` whose
edge router rule covers exactly that set. `up` re-ups at the recorded set and refuses while the
last configure receipt is not `ok`. A configured domain set **replaces** the stack's default
hostname.

The webroot is `stack/vol-web-html` (CIU's hostdir, owned by `CONTAINER_UID:DOCKER_GID`). The demo
page (`index.php` + `site-config.json`) is seeded there by `configure`; put your own files there —
`index.php` and `index.html` are served, `index.php` runs through PHP-FPM. Removing `index.php`
and adding your own content replaces the demo page with no restart.

## 5. Operations

| Command | Effect |
|---|---|
| `bin/nginx-mariadb init` | private bring-up + db-user proof; builds the local php image |
| `bin/nginx-mariadb configure --domain HOST ...` | seed the demo table/page, record the domain set, publish |
| `bin/nginx-mariadb up` | re-up at the recorded domain set |
| `bin/nginx-mariadb status` | record, receipts and `ciu status` |

Database data lives in the named Docker volume `db_data`; `ciu clean --dir stack --yes` removes the
containers, the volume and the webroot hostdir, while keeping the generated secrets (pass `--secrets`
to remove those too — the database takes its passwords only on first initialization, so rotating
them also resets the data).

## 6. Updating, rolling back and the optional auto-update timer

```bash
sudo /srv/nginx-mariadb-instance/bin/nginx-mariadb-installer update --variant py313
sudo /srv/nginx-mariadb-instance/bin/nginx-mariadb status       # status of the stack, from the stack
sudo /srv/nginx-mariadb-instance/bin/nginx-mariadb-installer status
sudo /srv/nginx-mariadb-instance/bin/nginx-mariadb-installer rollback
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

The images are **pinned per release** in `stack/versions/oci-images.json` (nginx and php-fpm take the
newest stable release, age window 0 days; mariadb keeps the 14-day window). A new nginx or php
release reaches an installed stack when a new `nginx-mariadb` release is published with a re-resolved
pin; `update` moves the instance to it.

### The optional auto-update timer

Answering `auto_update_timer` with **yes** at install (or on a later `update`) makes the installer
adapter write two systemd units:

| Scope | Unit files | Activation |
|---|---|---|
| system (`/srv/nginx-mariadb-instance`, root) | `/etc/systemd/system/nginx-mariadb-update.service`, `.timer` | the adapter runs `systemctl daemon-reload` and `systemctl enable --now nginx-mariadb-update.timer` when `systemctl` is on `PATH`; otherwise it prints the commands |
| user (`--scope user`) | `${XDG_CONFIG_HOME:-~/.config}/systemd/user/nginx-mariadb-update.{service,timer}` | the adapter prints `systemctl --user daemon-reload && systemctl --user enable --now nginx-mariadb-update.timer` |

The service is a one-shot `ExecStart=/usr/bin/env python3 "<root>/bin/nginx-mariadb-installer" update
--scope <scope>`; the timer runs it `OnCalendar=weekly`, `RandomizedDelaySec=6h`, `Persistent=true`.
The installer is non-interactive on an update: the stored answers file (`shared/answers.toml`) covers
the timer question. Answering **no** (or flipping the answer off on a later update) removes the unit
files the adapter owns. The timer only updates the bundle (which moves the pinned image versions);
it does not restart the running containers. After an update, re-run `bin/nginx-mariadb up` to
recreate a container whose image pin changed.

## 7. Limits

- **No content ships.** The bundle carries the stack, its hooks, templates, php Dockerfile, docs and
  the versions record. The operator supplies the domain set at `configure` and places their own
  files in `stack/vol-web-html/`.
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
<root>/stack/.ciu/secrets/nginx_mariadb/db_password          the application database user
<root>/stack/.ciu/secrets/nginx_mariadb/db_root_password     MariaDB root
```

They are bind-mounted read-only into the containers as files and consumed through `*_FILE`, so the
values never enter a container environment or `docker inspect`. `.ciu/` is the only copy of these
secrets: back it up beside your data, and keep it out of any backup you hand to someone else.
