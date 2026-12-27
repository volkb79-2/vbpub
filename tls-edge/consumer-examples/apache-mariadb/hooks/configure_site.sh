#!/bin/sh
# CIU-249 mode `configure`: ONE-SHOT seeding job.
#
# Runs INSIDE the mariadb image (service site-configure in
# ciu.compose.configure.yml.j2). It:
#   1. creates the demo table with the APPLICATION database user and inserts a
#      few demo rows (only when the table is empty -- repeatable);
#   2. installs the demo page into the webroot and records the configured
#      domain set beside it; the page mirrors the Host header at request time
#      and reads the demo rows on demand. When imported content is present
#      (APACHE_MARIADB_IMPORTED=1 from `configure --import`) this step is
#      skipped so imported files are never overwritten; the demo table is
#      still seeded;
#   3. writes configure.receipt, which `bootstrap.sh configure` waits for
#      before it publishes the stack (mode `normal`).
set -eu

: "${APACHE_MARIADB_STATE_DIR:?APACHE_MARIADB_STATE_DIR must be set}"
: "${APACHE_MARIADB_WEBROOT:?APACHE_MARIADB_WEBROOT must be set}"
. /apache-mariadb/hooks/db_common.sh

APACHE_MARIADB_DOMAINS="${APACHE_MARIADB_DOMAINS:-}"
APACHE_MARIADB_CANONICAL_HOST="${APACHE_MARIADB_CANONICAL_HOST:-}"
APACHE_MARIADB_IMPORTED="${APACHE_MARIADB_IMPORTED:-}"

RECEIPT="$APACHE_MARIADB_STATE_DIR/configure.receipt"
LOG="$APACHE_MARIADB_STATE_DIR/configure.log"
DB_ROWS=0
step="domain-set"
exec >"$LOG" 2>&1

finish() {
    _status=$1
    _detail=$2
    printf 'MODE=configure\nSTATUS=%s\nSTEP=%s\nDETAIL=%s\nDB_ROWS=%s\nDOMAINS=%s\nCANONICAL=%s\nFINISHED_AT=%s\n' \
        "$_status" "$step" "$_detail" "$DB_ROWS" "$APACHE_MARIADB_DOMAINS" "$APACHE_MARIADB_CANONICAL_HOST" \
        "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$RECEIPT.tmp"
    mv "$RECEIPT.tmp" "$RECEIPT"
}
fail_step() {
    step=${step:-unknown}
    finish failed "$*"
    printf 'configure failed at step %s: %s\n' "$step" "$*" >&2
    exit 1
}

step="domain-set"
[ -n "$APACHE_MARIADB_DOMAINS" ] || fail_step "no domain set was supplied; run: bootstrap.sh configure --domain <host>"
[ -n "$APACHE_MARIADB_CANONICAL_HOST" ] || fail_step "no canonical domain was supplied"

write_client_cnf

step="seed-demo-table"
# The demo table is created and filled by the APPLICATION user, not root: the
# stack must prove the app role can do its job. CREATE TABLE IF NOT EXISTS and
# the empty-table guard make a repeat run a no-op.
db_sql "
CREATE TABLE IF NOT EXISTS demo_items (
  id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
" || fail_step "could not create the demo table as $DB_USER"

_existing=$(db_sql "SELECT COUNT(*) FROM demo_items;") || fail_step "could not read the demo table"
if [ "$_existing" = "0" ]; then
    db_sql "
INSERT INTO demo_items (name) VALUES
  ('apache httpd front end'),
  ('php-fpm application'),
  ('mariadb private database');
" || fail_step "could not insert the demo rows as $DB_USER"
fi
DB_ROWS=$(db_sql "SELECT COUNT(*) FROM demo_items;") || fail_step "could not count the demo rows after seeding"

step="install-page"
if [ "$APACHE_MARIADB_IMPORTED" = "1" ]; then
    _page="demo page skipped: imported content present"
    printf '%s\n' "$_page"
else
    [ -d "$APACHE_MARIADB_WEBROOT" ] || fail_step "webroot directory $APACHE_MARIADB_WEBROOT does not exist"
    [ -r /apache-mariadb/templates/site-index.php ] || fail_step "page template /apache-mariadb/templates/site-index.php is missing"
    cp /apache-mariadb/templates/site-index.php "$APACHE_MARIADB_WEBROOT/index.php" ||
        fail_step "could not write index.php into the webroot"
    chmod 0644 "$APACHE_MARIADB_WEBROOT/index.php" || fail_step "could not chmod index.php"

    # The configured domain set the page lists. Built with printf + escaped JSON
    # strings; hosts are already validated as bare DNS names by bootstrap.sh.
    _first=yes
    _json=""
    for _host in $APACHE_MARIADB_DOMAINS; do
        if [ "$_first" = "yes" ]; then
            _first=no
        else
            _json="$_json,"
        fi
        _json="$_json\"$_host\""
    done
    printf '{"canonical":"%s","domains":[%s]}\n' "$APACHE_MARIADB_CANONICAL_HOST" "$_json" \
        >"$APACHE_MARIADB_WEBROOT/site-config.json" ||
        fail_step "could not write site-config.json into the webroot"
    chmod 0644 "$APACHE_MARIADB_WEBROOT/site-config.json" || fail_step "could not chmod site-config.json"
    _page="demo page installed"
fi

finish ok "demo table ready ($DB_ROWS rows) and $_page"
