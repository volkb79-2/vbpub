# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

<!-- cmru: release history -->

## [0.2.7] - 2026-12-28
<!-- cmru: generated -->
<!-- cmru: source-end=9d0c0504905e5d5ed6a6a47ee4afdcc704826afd -->

### Fixed
- fix(tls-edge): restrict createClient connect-context skip to its immediate call argument (16afe4625)

### Changed
- refactor(tls-edge): consolidate consumer-example CSP scanners and importers (TE-19) (afe57a017)


## [0.2.6] - 2026-12-28
<!-- cmru: generated -->
<!-- cmru: source-end=302bd4afc122fa8770e71f0ac0686c6946ad77f4 -->

### Fixed
- fix(tls-edge): DEC-033 round-4 CSP scanner parity fixes (849f18400)


## [0.2.5] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=67870a6e0286cd76da75b3ba1f9aa08def792ef6 -->

### Changed
- DEC-033 r3 fix: quote-aware markup tokenizer, import symlink parity, CSP contract docs (ddc0017cf)


## [0.2.4] - 2026-12-27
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


## [0.2.3] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=7f2a74458a142828c3399734b5d3cd4fd38a3f48 -->

### Fixed
- fix(tls-edge): close remaining scanner/import parity gaps found in self-review (c8698c53c)
- fix(tls-edge): address DEC-033 review B1-B4 and hardening items (468b0b523)


## [0.2.2] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=9d78657441ad1672b9d4c8b9ced86a218b20ddbc -->

### Fixed
- fix(apache-mariadb): keep empty uploads dir from zip imports (5e9a72ebf)
- fix(tls-edge): preserve uploads write access across configure --import (941c7b2f9)


## [0.2.1] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=8183fcef3cf85fefe94c316454e0c3714112ec40 -->

### Fixed
- fix(csp): accept backtick quoting in variable createElement lookup (97bcaa185)
- fix(csp): accept backtick runtime literals and stop nginx connect-src over-collection (79084a1ff)
- fix(csp): tighten text-only gating and doc wording (43860faa8)
- fix(csp): capture runtime-injected resources and ignore text URLs (d82b61f19)


## [0.2.0] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=aab3e68bbcf34d7053c310307871d7808ec18ef6 -->

### Added
- feat(scripts): add generic httpdocs-relink scanner/converter (DEC-034) (4d7b6cc53)
- feat(apache-mariadb): derive CSP from imported content, add configure --import (363bfda66)

### Changed
- chore(apache-mariadb): ignore imports/, point Webroot at import section (0f0db322d)

### Documentation
- docs(apache-mariadb): spell out --import and own-host in INSTALL webroot section (0d7ec2a2c)

### Testing
- test(apache-mariadb): normalise SECURITY.md whitespace in docs oracle (bd4452e63)
- test(apache-mariadb): match wrapped README phrase in docs oracle (a4e9642e3)
- test(apache-mariadb): accept the web command and built-web-image contract (7508e18fd)


## [0.1.2] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=d18289ce51be073c54f1996cb16cdfcdc761b73f -->

### Fixed
- fix(apache-mariadb): run the locally built web image, not the raw httpd base (d18289ce5)


## [0.1.1] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=b165f1a177ef08dbfc8c266b5a590b18e4396933 -->

### Fixed
- fix(apache-mariadb): name httpd-foreground in the web command (b165f1a17)


## [0.1.0] - 2026-12-27
<!-- cmru: generated -->
<!-- cmru: source-end=0e39c5b6d31ec7c78b179e6be1d613ac66c9d14a -->

### Added
- feat(tls-edge): add apache-mariadb sibling stack with mod_forwarded_ssl (22ffdb4b4)

### Testing
- test(apache-mariadb): pin the release-notes env name in the contract (3a9eff022)
- test(apache-mariadb): assert the web Dockerfile base against the versions record (3d5eec088)
