#!/bin/sh
# CIU-249 mode `init`: the private bring-up receipt job.
#
# Runs INSIDE the mariadb image (service db-init in ciu.compose.init.yml.j2)
# after the database is healthy. The image itself created the database and the
# application user on first start; this job proves the application user can
# actually connect and that the database is reachable, then writes a receipt.
# It publishes nothing and changes no data.
set -eu

: "${APACHE_MARIADB_STATE_DIR:?APACHE_MARIADB_STATE_DIR must be set}"
. /apache-mariadb/hooks/db_common.sh

RECEIPT="$APACHE_MARIADB_STATE_DIR/init.receipt"
LOG="$APACHE_MARIADB_STATE_DIR/init.log"
step="db-connect"
exec >"$LOG" 2>&1

finish() {
    _status=$1
    _detail=$2
    printf 'MODE=init\nSTATUS=%s\nSTEP=%s\nDETAIL=%s\nFINISHED_AT=%s\n' \
        "$_status" "$step" "$_detail" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$RECEIPT.tmp"
    mv "$RECEIPT.tmp" "$RECEIPT"
}
fail_step() {
    step=${step:-unknown}
    finish failed "$*"
    printf 'init failed at step %s: %s\n' "$step" "$*" >&2
    exit 1
}

write_client_cnf

step="db-connect"
_tables=$(db_sql "SHOW TABLES;") || fail_step "application user cannot connect to database $DB_NAME on $DB_HOST"
_table_count=0
for _t in $_tables; do
    _table_count=$((_table_count + 1))
done
finish ok "database reachable as application user ($_table_count tables)"
