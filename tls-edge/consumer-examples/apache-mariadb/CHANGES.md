# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

<!-- cmru: release history -->

## [0.1.0] - 2026-12-27

### Added
- apache-mariadb first release: a generic hardened Apache httpd + PHP-FPM + MariaDB sibling stack
  built from the official pinned `httpd` image plus the tiny `mod_forwarded_ssl` module
  (`web/Dockerfile`, `web/mod_forwarded_ssl.c`) so an operator `.htaccess` that tests `%{HTTPS}`
  runs unchanged behind tls-edge; ONE profile (`AllowOverride All`, relaxed CSP, php egress and a
  read-write webroot), a private MariaDB, the offline bundle, the generated `get.py` installer and
  the design record (`docs/DESIGN.md`).
