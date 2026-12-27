# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

<!-- cmru: pending release notes begin -->
### Added
- A `nginx-mariadb` consumer example: a generic hardened nginx + PHP-FPM + MariaDB stack as its own
  CIU root, publishing only through the edge (`web` on `ingress_public` with per-instance router
  names) and keeping MariaDB on the stack's internal network. Image pins come from cmru
  (`versions/oci-images.json`); `configure` seeds the demo page and table before publishing.
- The `nginx-mariadb` example is also released as an offline bundle per interpreter (py313/py314)
  with a generated `get.py` installer: `get.py install --variant py313` creates
  `/srv/nginx-mariadb-instance` with a `bin/nginx-mariadb` launcher (and a one-commit git identity
  in `stack/`), and `bin/nginx-mariadb-installer update|rollback` manage the instance afterwards.
  An opt-in `auto_update_timer` install question (default no) installs a weekly systemd timer
  (`nginx-mariadb-update.{service,timer}`) that runs the installer `update`; `docs/INSTALL.md`
  documents the installed layout, the timer and the ciu >= 7.31.1 floor.
- An `apache-mariadb` consumer example: the Apache httpd sibling of `nginx-mariadb` — the official
  pinned `httpd` image plus a tiny `mod_forwarded_ssl` module (compiled in `web/Dockerfile` from
  the same base) so an operator `.htaccess` that tests `%{HTTPS}` works unchanged behind tls-edge,
  with `AllowOverride All` as the ONE profile, PHP-FPM with the site extensions and a private
  MariaDB. Same edge labels, own CIU root, offline bundle per interpreter and generated `get.py`
  installer (`bin/apache-mariadb`, `/srv/apache-mariadb-instance`), docs and design record
  (`docs/DESIGN.md`).
<!-- cmru: pending release notes end -->

<!-- cmru: release history -->

## [4.0.1] - 2026-11-26
<!-- cmru: generated -->
<!-- cmru: source-end=a3e9c28f31a55be2dc786c66fb5a7bc3ed2f9fb4 -->

### Fixed
- fix(tls-edge): verify.sh reports only what it observed and orders no certificate (bcffebb6e)
- fix(tls-edge): verify.sh reports only what it observed and orders no certificate (3d701d7b3)

### Documentation
- docs(tls-edge): bind the TE-14 archive row and fix three wording nits (a9ea6dabe)
- docs(tls-edge): verify.sh is fixed (7d0f8acf6)
- docs(tls-edge): correct four statements found by review (53a3d70a7)
- docs(tls-edge): verify.sh is fixed (b70cf6154)
- docs(tls-edge): name the flags in the ops-check mitigation row too (70500002b)
- docs(tls-edge): drop release-history prose and pin the tunnelled verify command (9cabaa150)
- docs(tls-edge): 4.0.1 pending notes and the operator verify command (5a3d4dfdb)
- docs(tls-edge): known issues and user-scope install notes after 4.0.0 (641852ebe)
- docs(tls-edge): record the 4.0.0 acceptance findings; enable EVENTS explicitly (306e90f57)

### Testing
- test(tls-edge): make the missing-volume assertion able to fail; doc follow-ups (0aef18d2f)
- test(tls-edge): tolerate the isolated release-gate clone missing the baseline tag (34762be5a)
- test(tls-edge): pin the 4.0.0 release-note fragments to the 4.0.0 section (c867d92c6)

<!-- cmru: pending release notes begin -->
### Changed
- The `dockerproxy` service now sets `EVENTS: 1` explicitly. The Docker provider's `watch: true` needs
  the event stream, which the proxy image already enabled by default; the instance no longer relies on
  that default (TE-14, verified on a host on 2026-11-26: a container started after Traefik was
  routed by the second 0.5 s poll (about 1 s), without a Traefik restart).

### Fixed
- `scripts/verify.sh` check 5 could never pass because the proxy name was not passed to its probe; it
  now requires an explicit HTTP 403 response.
- Check 8 passed the domain test when `acme.json` did not mention `--domain` at all; it now warns. It
  also reported no ACME errors when the log scan could not read the logs; that now fails.
- Check 8 read only a volume name for ACME storage, so a `hostdir` instance fell back to a volume name
  that `docker run` creates empty (found by reading the code, not on a host). It now uses Traefik's
  volume name or bind-mount source, fails when neither exists, and creates no storage.
- Check 11 reported "isolation working" whenever its probe returned nothing, including HTTP error
  answers and a probe that did not run. It now passes only on recognized transport errors.
- Check 9 now routes the canary through a fixed `.invalid` Host with `tls=true` and no `certresolver`,
  so it orders no certificate. Runs that reached the 4.0.0 canary exited 127 because `cleanup_tmp` did
  not exist. From 3.0.0 to 4.0.0, an ACME-mode canary run could order a real certificate for
  `verify.<domain>` once per new name, since Traefik stores it; no certificate was ordered when a
  configured wildcard already covered that name.

### Known issues
- `TE-13`: the ownership of `vol-traefik-acme` under rootless Docker is unverified (not checked before
  4.0.0; waived by the main controller on 2026-11-26). The `py314` bundle passed the release gates but
  was not installed on a host (no python 3.14 there). Both are in
  `KNOWN_ISSUES_TODO_BACKLOG.md`.
<!-- cmru: pending release notes end -->

## [4.0.0] - 2026-11-26
<!-- cmru: generated -->
<!-- cmru: source-end=f041f5eed0ff9479c9e36a6f8c5673ab9d9f533a -->

### Added
- feat(tls-edge): build release bundles with cmru (ae9f8a5f2)
- feat(tls-edge)!: one deployment path for 4.0.0 (9d93c04ed)
- feat(tls-edge)!: remove the Calls preset (114466f4f)
- feat(tls-edge): render the consumer contract (bec52eb7a)
- feat(tls-edge)!: drive configure from one field table (b7d77240b)

### Fixed
- fix(tls-edge): drop the 3.x to 4.0 adoption step (e6d330047)
- fix(tls-edge): refresh installer render for KI-208 note (59a9868e4)
- fix(tls-edge): clarify bundle root and verifier notes (12356be90)
- fix(tls-edge): document the 3.x bundle adoption step (5a2296558)
- fix(tls-edge): pin the generated bundle dependency closure (de560247a)
- fix(tls-edge): fail closed on unreachable render paths (88943d832)
- fix(tls-edge): name removed Calls answer keys in refusals (f7af64b49)
- fix(tls-edge): apply P-edge-07 review nits (aad357589)
- fix(tls-edge): validate generated trial compose in verify.sh (cea360457)
- fix(tls-edge): report Docker discovery failures in certbot hook (e4629bf3d)
- fix(tls-edge): keep checkout configure from creating consumer.env (5881b6910)
- fix(tls-edge): report duplicate consumer env keys accurately (e3ebd3eb4)
- fix(tls-edge): validate ingress network names (ca642ce07)
- fix(tls-edge): refuse removed Calls answer keys directly (9ede06f97)
- fix(tls-edge): name the rejected Calls key precisely (0c97d9546)
- fix(tls-edge): recognize compose-owned consumer env lines (b94839ee6)
- fix(tls-edge): refuse env expansion in ACME hostdir paths (b4fe99d08)
- fix(tls-edge): apply P-edge-04 review round 1 (482f936d1)
- fix(tls-edge): make field kinds exhaustive (32956e664)

### Changed
- refactor(tls-edge): drop the duplicate test manifest and release script (TE-12) (002abcafd)
- chore(tls-edge): remove one-off bundle equivalence lane (8ecc8806f)
- chore(tls-edge): bundle review nits (d13a5d4f6)
- chore(tls-edge): apply review hygiene carry-overs (d205f5541)

### Documentation
- docs(tls-edge): bind the P-edge-09 archive rows and fix the r2 follow-ups (f1463ae16)
- docs(tls-edge): do not claim the allowlist is what Traefik needs; file TE-14 (59f3bfe24)
- docs(tls-edge): fix the claims the review found untrue (595caabaf)
- docs: correct stale ciu and tls-edge wording across the estate docs (P-edge-09) (2b6760432)
- docs(tls-edge): close TE-06, TE-11 and TE-12 in the backlog (P-edge-09) (2fb9b0d40)
- docs(tls-edge): state facts once, keep rationale in ARCHITECTURE (TE-11) (17af00b3a)
- docs(tls-edge): make the release headline install-and-verify only (TE-06) (6cd7bf1a8)
- docs(tls-edge): say how a 3.x host reaches a fresh 4.0 install (e9d9c6ad6)
- docs(tls-edge): drop the remaining 3.x upgrade notes the ruling made moot (d6fcd4438)
- docs(tls-edge): state that a 3.x host installs 4.0 fresh (58769312e)
- docs(tls-edge): scope the KI-208 shim to fresh installs and 4.x updates (ccc0aee73)
- docs(tls-edge): announce that 4.0 is a fresh install for 3.x (2900dfd7c)
- docs(tls-edge): require clean-tree bundle builds (4baf013d1)
- docs(tls-edge): record the KI-208 bundle manifest workaround (03c55ef01)
- docs(tls-edge): bind TE-03, TE-04 and TE-09 archive lines to the integration merge (071e30b39)
- docs(tls-edge): use the supported Traefik container name (d61ee829b)
- docs(tls-edge): restore Mattermost after a deployment rollback (e2c0e40c0)
- docs(tls-edge): document certbot hook upgrade and symlink install (403f78168)
- docs(tls-edge): bind archived backlog items to merges (b0d9439c3)
- docs(tls-edge): clarify direct Calls media publication (a69080d6a)
- docs(tls-edge): identify the ciu backlog for known defects (3f5f7b48f)
- docs(tls-edge): clarify direct-media example requirements (fce45c909)
- docs(tls-edge): normalize limitation archive entries (a5c576dc9)
- docs(tls-edge): record hook validation boundary (7910e0272)
- docs(tls-edge): restore the Calls cut-over order (2a89b4703)
- docs(tls-edge): link transports to the consumer contract (28052f771)
- docs(tls-edge): make update re-sync self-contained (588f957e2)
- docs(tls-edge): close TE-03 and TE-04 for 4.0.0 (27dfbf21b)
- docs(tls-edge): document the supported instance and generated trial (2f6dafc05)
- docs(tls-edge): document direct media publication and schema 2 (afc2817db)
- docs(tls-edge): close 3.2.0 INSTALL carry-overs (01c27087f)

### Testing
- test(tls-edge): read the curated release notes before and after cmru's fold (9c520e8dd)
- test(tls-edge): restore the release-config pins the TE-12 cleanup dropped (70620ad4c)
- test(tls-edge): assert wheel build and resolution argv (811471871)
- test(tls-edge): pin every generated dependency floor (2b44d33fd)
- test(tls-edge): add P-edge-0607 integration oracles (96342d408)
- test(tls-edge): pin Calls first-key refusal order (fd946187d)
- test(tls-edge): pin certbot hook discovery filters (9614ca166)
- test(tls-edge): require a real standalone render stamp (6c9524b8b)
- test(tls-edge): cover operator lines in duplicate detection (51a107003)
- test(tls-edge): use literal consumer env expectations (d346b6174)
- test(tls-edge): pin numeric public-port ordering (308f5069c)
- test(tls-edge): cover drift parsing with operator lines (f41e032ec)
- test(tls-edge): measure every CLI package module (09481af03)
- test(tls-edge): cover structured port-plan refusals (63c90683a)
- test(tls-edge): prove ciu invokes the validation hook (4999a5fb4)
- test(tls-edge): fix P-edge-04 review carry-overs (47bec13f5)
- test(tls-edge): cover load_site boundary after helper removal (e5cfe7ded)
- test(tls-edge): cover field-table boundaries and cleanup branches (65af6c8b6)

<!-- cmru: pending release notes begin -->
### Breaking
- Updating a 3.x instance to 4.0 in place is not supported: there is no migration, and the installer does not
  refuse the attempt. Install 4.0 fresh (see Upgrade).
- The Mattermost Calls preset is removed. `tls-edge` no longer defines a `calls` key, media CLI questions,
  `mattermost-calls-*` entrypoints, or TCP/UDP media ports.
- Site overrides use schema 2. Schema 1 records with `[tls_edge.calls] enabled = false` (or no `enabled`) and
  only the old port keys are migrated by dropping the table silently. `enabled = true` is refused and names
  `voice-screen-share/mattermost-server`; Mattermost publishes its media port directly on the host.
- Cut-over step: an edge that still runs the Calls preset holds 8443 on that host, so disable it before
  Mattermost's `ciu up`; `configure` writes schema 2 and removes a migrated Calls table.
- `tls-edge configure --answers` now takes a sparse site override in the schema's own shape, such as
  `[tls_edge.http3] enabled = true`. The 3.1 flat answer vocabulary is refused, and each old key names its
  schema-shaped replacement.
- The standalone installer is removed. The generated `edge-proxy/` tree is no longer committed; use
  `tools/render_standalone.py --out DIR --defaults-only` only for a maintainer's disposable trial.
- `tls-edge configure/show/validate --root` now names a stack directory containing `ciu-stack/` (the instance's
  `stack/` directory or a repository checkout). `consumer.env` is optional for a checkout.
- In static mode the certbot deploy hook now discovers the instance's Traefik container and restarts it
  (`docker restart --time 5`), taking about 3 seconds. It writes no synced stack file.

### Changed
- `tls-edge configure` now uses one field table for prompts, answers, explicit override writes and the proposed
  merge. Shipped defaults come only from the rendered defaults file.
- Schema-shaped answers may set any non-open, validated leaf; unmanaged leaves are written explicitly.
- `consumer.env` now carries the six-key rendered consumer contract from the effective configuration. Existing
  lines are kept, duplicate owned lines are removed, and the file remains the contract consumers import.
- `tls-edge validate` and the CIU preflight hook refuse a drifted existing `consumer.env`; `tls-edge show`
  reports drift without failing, and `tls-edge configure` re-syncs it.
- `tls_edge.ingress_network` must be a valid Docker network name.
- `$` is refused in `tls_edge.traefik.hostdir.acme.path` (ciu expands `$VAR`; the validator sees it raw).
- Bundles are built by `cmru handler bundle-build`; maintainer scripts no longer ship in the
  instance, and archives are byte-identical for identical inputs. `ciu` and `cli-extended`
  track their latest release unless `TLS_EDGE_CIU_VERSION` / `TLS_EDGE_CLI_EXTENDED_VERSION`
  pin them.
- `scripts/verify.sh` check 1 now runs the bundled `<root>/ciu check` instead of the
  standalone renderer and SKIPs when the ciu stub is absent.

### Added
- `tls-edge show --json` emits the effective contract, structured public-port plan and
  `consumer_env` state in a versioned `tls-edge.show` envelope.

### Operator notes
- Run `tls-edge configure --answers <empty file> --yes` after every update and before `ciu up`, so
  `consumer.env` carries every owned contract key and the override is written in the installed release's schema.

### Upgrade
- Existing 3.x get.py instances. Do not run the 4.0 `get.py install` on the 3.x instance root: on a root that
  already holds an instance it runs an in-place update. A 3.x `bin/tls-edge-installer update` without
  `--version` resolves to the newest release, so it picks 4.0 and fails wheel verification before the instance
  is switched; pass `--version tls-edge-v3.2.0` to stay on 3.x. To move to 4.0: stop the old edge (it holds
  80 and 443, and 8443 if the Calls preset is enabled), move the old instance root aside (or install into the
  other scope), and install 4.0 as `docs/INSTALL.md` section 3 describes. Copy the old
  `stack/ciu-stack/ciu.toml.j2` into the new instance before `configure` (Calls `enabled = true` is refused),
  run `configure --answers <empty file> --yes`, then `ciu up`. A new instance does not take over the old
  root's `shared/acme`; keep the old root until the new edge has its certificates.
- Anyone who used the removed standalone installer or plain Compose on the committed `edge-proxy/` tree must
  install a get.py instance and run its bundled CIU stack. Follow `docs/INSTALL.md`; do not migrate by copying
  the old rendered tree. From a repository checkout, pass `--root <checkout>/tls-edge`, and from an installed
  instance, pass `--root <instance>/stack`.
- On a 4.x instance a file you edited in the synced set stops `update` with exit 2 and a list; keep host edits in
  `ciu.toml.j2` or pass `--overwrite-local` (the replaced files are saved under `shared/overwritten/<UTC time>/`).
- The certbot deploy hook is a stable symlink to
  `/srv/tls-edge-instance/stack/scripts/certbot-deploy-hook.sh`, and `update` refreshes the file it points at, so
  later instance updates take effect without another copied hook.
<!-- cmru: pending release notes end -->

## [3.2.0] - 2026-11-24
<!-- cmru: generated -->
<!-- cmru: source-end=b9ed1c8ac3ca2c636fdbca3fc69fb39b0757062e -->

### Added
- feat(tls-edge): persist new-instance ACME state in hostdir (4995df452)
- feat(tls-edge): unify configuration validation on every path (1aae1ba1e)

### Fixed
- fix(tls-edge): hook validates ciu's merged config, restoring only the hostdir table (1eabd9df0)
- fix(tls-edge): harden ACME hostdir bootstrap (f0bcdf037)
- fix(tls-edge): preserve explicit ACME volume adoption (2f26f5e3e)
- fix(tls-edge): P-edge-02 r2 fix-forward (docs + verify skip) (4b9bf3912)
- fix(tls-edge): keep repair and validator checks reachable (d4f042474)
- fix(tls-edge): validate existing configure input before repair (d0d81c4ef)
- fix(tls-edge): preserve standalone defaults validation (33e569a25)

### Documentation
- docs(tls-edge): P-edge-04b r2 fix-forward (3.2.0 notes, INSTALL rollback + §8) (c216be9da)
- docs(tls-edge): correct ACME storage and teardown guidance (3dc330256)
- docs(tls-edge): remove stale TE-10 dependency (cf2f6a33d)
- docs(tls-edge): D1 note review changes (8f3bcef6d)
- docs(tls-edge): schema and consumer-contract design note (P-edge-D1) (13b4bc57d)
- docs(tls-edge): TE backlog review nits (TE-02, TE-06, TE-08, TE-09, TE-11) (f5be93751)
- docs(tls-edge): file TE-01..TE-12 from the 2026-11-24 design review (2fea61448)

### Testing
- test(tls-edge): apply P-edge-03 review fixes (a15357bc5)
- test(tls-edge): add behavioural render oracles and coverage policy (67efa0f72)
- test(tls-edge): run oracle against base CIU in memory (9f3be62c3)
- test(tls-edge): add shared validation path oracle (015950977)

<!-- cmru: pending release notes begin -->
### Added
- Site overrides now record `[tls_edge] schema = 1`; absent means schema 1 and newer schemas are refused.
- `tls-edge configure`, `tls-edge validate`, the standalone renderer, `ciu check`, and `ciu up` use the same
  tls-edge validation, including the same refusal messages, while the shipped `hooks/validate_edge.py`
  declarations stay in place.
- New root-run instances store their ACME account and certificates in `shared/acme` (root:root, mode 0700),
  outside `stack/`, which the volume and `vol-*` passes of `ciu --reset`, `docker compose down -v` and
  `ciu clean` cannot reach.
- Every instance whose hostdir path is empty (all volume-store instances) now gets an empty root-owned
  `ciu-stack/vol-traefik-acme`; on a non-root run ciu creates it through the S6.5 helper.

### Changed
- Unknown keys in the site override are refused (`unknown override key tls_edge.<path>`); 3.1 overrides written by `configure` are unaffected.
- Site overrides are plain TOML: Jinja markers are refused, while
  `[tls_edge.acme.dns.environment]`, `[tls_edge.secrets]`, and `[tls_edge.hooks]` remain open tables.
- An override that sets `[tls_edge.hooks] pre_secrets` must keep `hooks/validate_edge.py` in that list; a 3.1
  override that replaced the list is refused until the entry is added back.
- `tls-edge configure` now writes `acme.store` explicitly. Existing 3.1 instances and user-scope installs keep
  their `acme-data` volume; `acme.volume_name` adoption is unchanged.

### Testing
- Added standalone/ciu port-plan and renderer oracles plus D10's classified coverage-exclusion policy.
<!-- cmru: pending release notes end -->

## [3.1.1] - 2026-11-21
<!-- cmru: generated -->
<!-- cmru: source-end=5e6a00842ddfc7c02c4b8333eb4919566c01d81e -->

### Fixed
- fix(tls-edge): correct release notes and port contract (6b15d0c3e)

### Testing
- test(vss): check Jitsi against tls-edge defaults (47022cffc)
- test(tls-edge): cover the repository Jitsi consumer (27a65b73b)

<!-- cmru: pending release notes begin -->
### Added
- Jitsi's registered consumer suite checks its real `websecure` route against tls-edge's rendered HTTPS/TLS defaults and optional HTTP/3 listener. JVB media stays direct on UDP 10000.
<!-- cmru: pending release notes end -->

## [3.1.0] - 2026-11-21
<!-- cmru: generated -->
<!-- cmru: source-end=b5984c7f0d4e3b2ff2d16ec44e67d88d84ce02c1 -->

### Added
- feat(tls-edge): add instance configuration CLI and HTTP/3 (5794004bc)

### Fixed
- fix(tls-edge): filter fresh bundle wheels at resolution (b5984c7f0)
- fix(tls-edge): share pytest source import config (60366f564)
- fix(tls-edge): keep ACME data outside config mounts (2d8a0b825)

### Testing
- test(tls-edge): restore validator after show branch (c2fbf2a59)
- test(tls-edge): cover config CLI edge cases (7e5ea473e)
- test(tls-edge): include CLI dependencies in tester image (febc2c16b)
- test(tls-edge): add release rigor gate for configuration CLI (ec4f857ef)

### Operator notes
- BREAKING: the Calls media preset is disabled by default in 3.1.0; it was enabled on 8443/tcp+udp in 3.0.0. Existing Calls deployments must set `[tls_edge.calls] enabled = true` to retain those listeners.
- HTTP/3 over QUIC/UDP is new in 3.1.0 and remains opt-in. It shares the HTTPS port and keeps the TCP listener for HTTP/1.1 and HTTP/2.
- `get.py install` installs the offline bundle and CLI without site answers; run `tls-edge configure` afterward to write the instance's site config and `consumer.env`.
- The CIU ACME startup fix mounts state outside the read-only configfile parents. The volume name and `acme.json` file at its root are preserved, so upgrades reuse certificates. Inside the container the file moved from `/etc/traefik/acme/acme.json` to `/var/lib/traefik/acme.json`.

## [3.0.0] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=9278e19d2cb75ff664bae4074722548af555c74b -->

### Added
- feat(tls-edge): run-gate.toml lane tests (tester-unified) and requirements-test.txt (794478658)
- feat(cmru): tarball-publish --variant publishes a multi-variant release all-or-nothing (KI-115); tls-edge uses it (489bdb8c8)
- feat(tls-edge): installer packaging - bundled ciu wheels per interpreter, stable stack root, wizard, adapter; file CIU-163 and KI-115 (c247cc5cb)
- feat(tls-edge): tested consumer examples (web, media tcp+udp, guarded), render/lint tests, opt-in Traefik config validation (b43abdf55)
- feat(tls-edge): host-name routing only - drop the alternate HTTPS port, publish 80/443/8443; standalone ciu root; adopt-existing network/volume switches (848245f68)
- feat(cmru): W1-INSTALLER finish: INS-18, rollback message, signature docs, authoring guide, plant table, report (c664861b3)
- feat(cmru,ciu): installer extensions mechanism; move get.py enroll into ciu (W1-CIU-ENROLL, O4) (3aada2d08)
- feat(cmru): authenticate transactional Git operations (7c2d7a8be)

### Fixed
- fix(tls-edge): stage-wheels can pin the bundled ciu and logs its sha256 (7c733a7aa)
- fix(tls-edge): Calls on by default at 8443 TCP+UDP, alt HTTPS default 9443; add Calls defaults agreement tests (5cbeef22c)
- fix(tls-edge): re-render get.py with the non-over-claiming 404 message (C-03a) (89f001b17)
- fix(tls-edge): re-render get.py with the clearer missing-asset refusal (R6-03) (953914481)
- fix(tls-edge): re-render get.py from the template without the legacy-name fallback (PWMCP-08) (85060ee95)
- fix(tls-edge): re-render get.py from the updated cmru installer template (KI-89 fallback) (5d91d11a4)
- fix(cmru,ciu): review fixes for W1-CIU-ENROLL (checker gaps, hard-fail drift guard, CIU-131) (2ac2fe2ea)

### Changed
- Merge branch 'fix-cmruki115-20261104c' (5979e3e3c)
- chore(tls-edge): bump docker-socket-proxy v0.4.2 -> v0.5.0 (f087d8c1d)
- Merge branch 'vss-20261103_175855-voice-screen-share' (f80080ed5)
- refactor: move mattermost-server/ to voice-screen-share/mattermost-server/ and update references (24c216156)
- chore(ciu,tls-edge): re-render the committed get.py with the new template; point refs at cmru installer render (e28bc5015)
- backlog: file A-06 (Calls defaults), A-11/A-12 (tester-base TB-01/TB-02), B-06 (MDT-015) from INT-01 review (9eaf6f960)
- Enable Mattermost Calls through tls-edge (93c6a39aa)
- W1-INSTALLER round2: re-render tls-edge/get.py for the manifest key grammar (a96905ff7)
- W1-INSTALLER round1: bundle-manifest verb (--name), SPEC inventory, REPORT section (9c519aded)
- W1-INSTALLER round1: template/producer fixes (WIP, tests next) (7193017cf)
- wip(cmru-w1-installer): generic get.py installer rewrite (fail-closed, per-release dirs, rollback, offline hash-locked wheels, signature policy); checkpoint (c15d5d873)

### Documentation
- docs(tls-edge): explicit 3.0.0 release intent, unsigned-release trust model, tag-pinned get.py, release notes (78c6a6511)
- docs(tls-edge): INSTALL.md with the 8-step migration plan, consumer-examples README, 80/443/8443 everywhere; cut examples b and c, drop wrapper.sh; instance gitignore covers ciu artifacts (76a7d7329)
- docs: formalize version target schema and backlog name (99d460ec1)
- docs(pwmcp): centralize modernization and disable legacy SSE (afe9f7a9b)

### Testing
- test(tls-edge): installer test fails instead of skipping; tamper and --overwrite-local cases (85c700e66)
- test(tls-edge): offline installer test - install, update, rollback, adapter validation against the committed get.py (58b8a8b89)

### Release details
- chore(deps): pinned `tecnativa/docker-socket-proxy` v0.4.2 -> v0.5.0 (haproxy 3.2.4 -> 3.4.2 base, optional `ALLOW_PAUSE`/`ALLOW_UNPAUSE` and `BIND_CONFIG` override; no default or env-name changes, tls-edge config unaffected). Multi-arch index digest sha256:1f5038b54f06c3e18422902cf00ba21803d1c97805aae032e5e6673d532d3459; images stay tag-pinned like traefik.
- Calls media defaults to enabled on 8443/tcp+udp, agreeing with Mattermost's default media port.
- BREAKING: the alternate HTTPS port (9443, entrypoint `websecure-alt`, `https_alt`) is removed. Routing is by host name only; the public ports are exactly 80/tcp, 443/tcp and 8443 tcp+udp (Calls TCP and UDP both on 8443). Port 80 defaults on.
- The offline installer creates `/srv/tls-edge-instance/stack` with the bundled ciu, stable root, and `consumer.env`; it publishes one bundle per interpreter. See `docs/INSTALL.md`.
- BREAKING (CIU deployments): container names are `tls-edge-<id>-traefik` and `tls-edge-<id>-dockerproxy` (alias `traefik` kept); plain Compose keeps `edge-traefik`. Site switches `ingress_external` and `tls_edge.acme.volume_name` adopt an existing network and ACME volume.
- Releases are unsigned (SHA-256 plus an in-bundle manifest); the trust model and tag-pinned `get.py` guidance are documented in `docs/INSTALL.md`.
- The installer test fails rather than skips when cmru is unavailable unless `TLS_EDGE_ALLOW_INSTALLER_SKIP=1`; it covers bundle tampering and `--overwrite-local`.
- `run-gate.toml` adds the `tests` lane in tester-unified; wheel staging can pin the bundled ciu with `TLS_EDGE_CIU_VERSION`.
- The per-interpreter bundles publish through `cmru handler tarball-publish --variant` as one all-or-none release; standalone `get.py` ships beside the bundles (CMRU KI-115).
- Consumer examples cover public-only web, guarded web, and TCP+UDP media routes.

## [2.0.0] - 2026-09-13
<!-- cmru: generated -->
<!-- cmru: source-end=85c236dd5dae4c212a7e5652798dfd69c61e2f9a -->

### Added
- feat(cmru)!: adopt strict portable project contracts (6abbc2e8)
