#!/bin/sh
# Shared helpers for the one-shot jobs (db-init and site-configure). Sourced
# by hooks/init_db.sh and hooks/configure_site.sh, which run inside the
# mariadb image (it ships the `mariadb` client and a POSIX sh).
#
# The database is reached over the stack's private network as the application
# user. Its password never enters an argument list: it is written to a 0600
# defaults file under the container's own tmpfs.

: "${DB_HOST:?DB_HOST must be set by the job service}"
: "${DB_PORT:?DB_PORT must be set by the job service}"
: "${DB_NAME:?DB_NAME must be set}"
: "${DB_USER:?DB_USER must be set}"
: "${DB_PASSWORD_FILE:?DB_PASSWORD_FILE must be set}"

JOB_CNF="/tmp/job-client.cnf"

write_client_cnf() {
    if [ ! -r "$DB_PASSWORD_FILE" ]; then
        fail_step "database credential file $DB_PASSWORD_FILE is not readable"
    fi
    _pw=$(cat "$DB_PASSWORD_FILE")
    umask 077
    {
        printf '[client]\n'
        printf 'host=%s\n' "$DB_HOST"
        printf 'port=%s\n' "$DB_PORT"
        printf 'user=%s\n' "$DB_USER"
        printf 'password=%s\n' "$_pw"
        printf 'default-character-set=utf8mb4\n'
    } >"$JOB_CNF"
    chmod 600 "$JOB_CNF"
    unset _pw
}

db_sql() {
    mariadb --defaults-extra-file="$JOB_CNF" --batch --skip-column-names --database="$DB_NAME" -e "$1"
}

receipt_write() { # <receipt-path> <body>
    _rec=$1
    _body=$2
    umask 022
    printf '%s\n' "$_body" >"$_rec.tmp"
    mv "$_rec.tmp" "$_rec"
}
