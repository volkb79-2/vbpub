# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

<!-- cmru: release history -->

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
