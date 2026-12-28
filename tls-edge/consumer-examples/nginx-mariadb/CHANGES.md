# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

<!-- cmru: release history -->

## [0.3.7] - 2026-12-28
<!-- cmru: generated -->
<!-- cmru: source-end=721ddca78f7e3d3eff90f9c0dbb1c924807f7f22 -->

### Fixed
- fix(tls-edge): restrict createClient connect-context skip to its immediate call argument (16afe4625)

### Changed
- refactor(tls-edge): consolidate consumer-example CSP scanners and importers (TE-19) (afe57a017)


## [0.3.6] - 2026-12-28
<!-- cmru: generated -->
<!-- cmru: source-end=5fc16b4b8afa31de222e58630b43eb488739cceb -->

### Fixed
- fix(tls-edge): DEC-033 round-4 CSP scanner parity fixes (849f18400)


## [0.3.5] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=67870a6e0286cd76da75b3ba1f9aa08def792ef6 -->

### Changed
- DEC-033 r3 fix: quote-aware markup tokenizer, import symlink parity, CSP contract docs (ddc0017cf)


## [0.3.4] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=a875260a46af0a1c2599b34c2103bc8db31ff5bd -->

### Fixed
- fix(tls-edge): scan PHP files with raw extraction in nginx CSP scanner (d131c9623)
- fix(tls-edge): exclude style blocks inside script spans and detect PHP-emitted style blocks (9666395c5)
- fix(tls-edge): exclude non-JS script data from CSP, align scanner and import parity (11fd2bfb7)

### Testing
- test(tls-edge): witness CSS @import not leaking into img-src (fcc7c3315)
- test(tls-edge): avoid config-key false positive in domain oracle TLD list (1fc20859b)
- test(tls-edge): align tests with extracted configure parsers and JS body contract (f978e7501)


## [0.3.3] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=0b0e12965882ff67ddf05379899f729c71cc121a -->

### Fixed
- fix(tls-edge): close remaining scanner/import parity gaps found in self-review (c8698c53c)
- fix(tls-edge): address DEC-033 review B1-B4 and hardening items (468b0b523)

### Documentation
- docs(test): tidy nginx test name and security wording (7038c226a)

### Testing
- test(nginx-mariadb): allow installer tooling host in docs domain oracle (c61b7bd24)


## [0.3.2] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=12f09d1341b77464db8bda51d53bb8452c147e74 -->

### Fixed
- fix(tls-edge): preserve uploads write access across configure --import (941c7b2f9)


## [0.3.1] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=0373b37f37cfa313d6a37356daff2b630b23c5fc -->

### Fixed
- fix(csp): accept backtick quoting in variable createElement lookup (97bcaa185)
- fix(csp): accept backtick runtime literals and stop nginx connect-src over-collection (79084a1ff)
- fix(csp): tighten text-only gating and doc wording (43860faa8)
- fix(csp): capture runtime-injected resources and ignore text URLs (d82b61f19)


## [0.3.0] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=2b8781c42e17da563b722b1ab3d178b3190bcf2b -->

### Added
- feat(scripts): add generic httpdocs-relink scanner/converter (DEC-034) (4d7b6cc53)

### Changed
- nginx-mariadb: tighten import path validation and webroot parent semantics (1639b9cc4)
- nginx-mariadb: fix bootstrap import static witness test (4a70c0fd8)
- nginx-mariadb: derive relax CSP from imported content and add configure --import (7d22d97f2)


## [0.2.0] - 2026-12-26
<!-- cmru: generated -->
<!-- cmru: source-end=7d19352da1005887d45d93b4672fe6eb231b0db8 -->

### Added
- feat(nginx-mariadb): opt-in relax profile for an Apache .htaccess SPA site (12ebcf437)

### Documentation
- docs(agctl,nginx-mariadb): dynamic compaction point (DESIGN §12, AGC-91) and the security/hardening record (84f8ec711)

### Testing
- test(nginx-mariadb): fix raw-string escape warning and SECURITY wording (a5a064eae)


## [0.1.1] - 2026-12-26
<!-- cmru: generated -->
<!-- cmru: source-end=3b66e3223e4d563e1aa36eabc9277a8fd554bb5e -->

### Fixed
- fix(nginx-mariadb): run php as www-data and grant root web entrypoint caps (7e56ddf2a)


## [0.1.0] - 2026-12-26
<!-- cmru: generated -->
<!-- cmru: source-end=dc8c98a72e291b5958ef5d5ed264214baa048d50 -->

### Added
- feat(cmru): DEC-022 --root install root and movable get.py instance (3214773c1)
- feat(tls-edge): nginx-mariadb offline bundle, get.py installer and optional auto-update timer (230ddad72)
- feat(tls-edge): nginx-mariadb consumer stack (nested CIU root) with cmru-resolved pins (859f5fb1c)

### Fixed
- fix(cmru): address DEC-022 review2 findings (moved-root repair, adapter apply, systemd quoting) (e9251a6f8)
- fix(nginx-mariadb): target the instance root in the auto-update timer (f56fe49c2)
- fix(tls-edge): the committed-domain scan allows the docker.io registry host (78573a418)
- fix(tls-edge): self-review fixes for the nginx-mariadb consumer stack (c7c610dd4)

### Changed
- chore(tls-edge): nginx-mariadb takes newest stable nginx 1.30 / php 8.5 (0-day window) (97b7d2fc5)

### Documentation
- docs(nginx-mariadb): repair a moved instance before regenerating ciu.env (4b8bb5c58)

### Testing
- test(nginx-mariadb): pin --root in the user-scope timer test (39bb60ac7)
