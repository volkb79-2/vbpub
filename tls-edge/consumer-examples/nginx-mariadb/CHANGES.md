# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

<!-- cmru: release history -->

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
