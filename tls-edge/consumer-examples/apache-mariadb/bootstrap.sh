#!/usr/bin/env bash
# apache-mariadb bootstrap -- the ONE wrapper over this stack's operational modes.
#
#   bootstrap.sh init                         private bring-up receipt (db init)
#   bootstrap.sh configure --domain D [...]   seed demo data + page, then publish
#   bootstrap.sh up                           the steady state, domains included
#   bootstrap.sh status                       what is configured, running
#
# `init` and `configure` are CIU-249 modes (`ciu up --mode ...`): they render this
# stack with NO edge label and NO ingress network, run a one-shot receipt job,
# and publish nothing. This wrapper adds argument validation, waiting for the job,
# its postcondition, and the final publishing `ciu up`.
#
# Nothing here holds a domain or a credential: the applied domain set and the
# receipts live under the checkout's ignored .ciu/ state, and the database
# passwords are CIU secrets this script never prints.
set -euo pipefail

HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
HELPER="$HERE/hooks/domain_set.py"

# shellcheck source=bootstrap.env
. "$HERE/bootstrap.env"
if [ -f "$HERE/bootstrap.env.local" ]; then
    # shellcheck source=/dev/null
    . "$HERE/bootstrap.env.local"
fi
: "${APACHE_MARIADB_CIU:?bootstrap.env must set APACHE_MARIADB_CIU (the ciu executable)}"
: "${APACHE_MARIADB_PYTHON:?bootstrap.env must set APACHE_MARIADB_PYTHON (the host interpreter)}"
: "${APACHE_MARIADB_DOCKER:?bootstrap.env must set APACHE_MARIADB_DOCKER (the docker executable)}"
: "${APACHE_MARIADB_WEB_IMAGE:?bootstrap.env must set APACHE_MARIADB_WEB_IMAGE}"
: "${APACHE_MARIADB_PHP_IMAGE:?bootstrap.env must set APACHE_MARIADB_PHP_IMAGE}"
: "${APACHE_MARIADB_INIT_TIMEOUT:?bootstrap.env must set APACHE_MARIADB_INIT_TIMEOUT}"
: "${APACHE_MARIADB_CONFIGURE_TIMEOUT:?bootstrap.env must set APACHE_MARIADB_CONFIGURE_TIMEOUT}"
: "${APACHE_MARIADB_POLL_INTERVAL:?bootstrap.env must set APACHE_MARIADB_POLL_INTERVAL}"
: "${APACHE_MARIADB_LOG_TAIL:?bootstrap.env must set APACHE_MARIADB_LOG_TAIL}"
: "${APACHE_MARIADB_RUN_DIR:?bootstrap.env must set APACHE_MARIADB_RUN_DIR (derived from the checkout)}"
RUN_DIR=$APACHE_MARIADB_RUN_DIR

say() { printf 'apache-mariadb: %s\n' "$*"; }
die() { printf 'apache-mariadb: %s\n' "$*" >&2; exit 2; }

usage_main() {
    cat <<'USAGE'
usage: bootstrap.sh <init|configure|up|status> [options]
       bootstrap.sh --help

  init       render CIU mode `init` (the stack published NOWHERE): build the
             local web and php images, start the stack privately, wait for the
             receipt that proves the application database user can connect.
  configure  seed the demo table with the application user, install the demo
             page into the webroot, then publish the stack at the domain set.
             options: --domain HOST  required, repeatable (bare hostnames)
  up         the steady state, with the recorded domain set in the edge rule.
  status     what is configured and what runs.

ONE profile only: `AllowOverride All` makes the operator's `.htaccess` in the
webroot the behaviour source, and mod_forwarded_ssl makes its `%{HTTPS}` honour
`X-Forwarded-Proto: https` behind the edge (docs/DESIGN.md; docs/SECURITY.md for
the hardening record).

Configuration lives in bootstrap.env and the ignored bootstrap.env.local beside
it. The webroot is the hostdir `vol-web-html` beside this script (CIU creates
and owns it); place your own content there to replace the demo page.
USAGE
}

usage_configure() {
    cat <<'USAGE'
usage: bootstrap.sh configure --domain HOST [--domain HOST ...]

Validates the domain set as bare DNS hostnames, runs CIU mode `configure`
(private: the base render has no edge label and no ingress network) to seed the
demo table and install the demo page, waits for the receipt, records the
applied set in .ciu/apache-mariadb/run/domains.env, and then publishes the stack
with a normal `ciu up` whose edge router rule covers exactly this set.

The FIRST --domain is the canonical host. The published set becomes exactly this
--domain set; the stack's fallback host (`apache-mariadb.<PUBLIC_FQDN>`) stops
routing while a set is configured.

`init` must have succeeded first. The applied set is recorded only after the
job's receipt says ok; `up` refuses to publish while the last configure receipt
is not ok. The redirect to the canonical host is the operator `.htaccess`'s own
rule (AllowOverride All), not a server-side translation.
USAGE
}

usage_up() {
    cat <<'USAGE'
usage: bootstrap.sh up

Runs `ciu up` with the domain set recorded by the last successful `configure`,
so a plain re-up keeps every published domain in the edge router rule. Refuses
when a set is recorded but the last configure receipt is not `ok`.
USAGE
}

usage_status() {
    cat <<'USAGE'
usage: bootstrap.sh status

Read-only report: the checkout and state paths, the recorded domain set (claimed
as published only when the last configure receipt is `ok`), the last
init/configure receipts, and `ciu status`.
USAGE
}

# The one-shot jobs run as the checkout user and write receipts under RUN_DIR.
ensure_state_dir() {
    local parent
    parent=$(dirname -- "$RUN_DIR")
    mkdir -p "$parent"
    chmod 0700 "$parent"
    mkdir -p "$RUN_DIR"
    chmod 1777 "$RUN_DIR"
}

receipt_value() { # <file> <key>
    sed -n "s/^$2=//p" "$1" | sed -n '1p'
}

receipt_field() { # <file> <key>
    if [ -f "$1" ]; then
        receipt_value "$1" "$2"
    fi
}

show_job_log() { # <mode>
    if [ -f "$RUN_DIR/$1.log" ]; then
        say "last $APACHE_MARIADB_LOG_TAIL lines of $RUN_DIR/$1.log:"
        tail -n "$APACHE_MARIADB_LOG_TAIL" "$RUN_DIR/$1.log" >&2 || true
    fi
}

# The web image is built from web/Dockerfile (the official pinned httpd base
# plus mod_forwarded_ssl; see docs/DESIGN.md). It carries no `build:` stanza in
# the compose template, so the stack runs the local image this wrapper built;
# rebuild by removing it and bumping the tag when the Dockerfile changes. The
# build needs network for `apk add`; once the tag exists it never rebuilds.
ensure_web_image() {
    if "$APACHE_MARIADB_DOCKER" image inspect "$APACHE_MARIADB_WEB_IMAGE" >/dev/null 2>&1; then
        return 0
    fi
    say "building local image $APACHE_MARIADB_WEB_IMAGE from web/Dockerfile"
    "$APACHE_MARIADB_DOCKER" build --tag "$APACHE_MARIADB_WEB_IMAGE" \
        --file "$HERE/web/Dockerfile" "$HERE" >"$RUN_DIR/web-image.log" 2>&1 ||
        die "building $APACHE_MARIADB_WEB_IMAGE failed; see $RUN_DIR/web-image.log"
}

# The php image is built from php/Dockerfile (the official image plus the
# pdo_mysql driver, extensions and site ini). Same no-`build:`-stanza contract.
ensure_php_image() {
    if "$APACHE_MARIADB_DOCKER" image inspect "$APACHE_MARIADB_PHP_IMAGE" >/dev/null 2>&1; then
        return 0
    fi
    say "building local image $APACHE_MARIADB_PHP_IMAGE from php/Dockerfile"
    "$APACHE_MARIADB_DOCKER" build --tag "$APACHE_MARIADB_PHP_IMAGE" \
        --file "$HERE/php/Dockerfile" "$HERE" >"$RUN_DIR/php-image.log" 2>&1 ||
        die "building $APACHE_MARIADB_PHP_IMAGE failed; see $RUN_DIR/php-image.log"
}

run_mode() { # <mode> <timeout-seconds>
    local mode=$1 timeout=$2 receipt="$RUN_DIR/$1.receipt" ciu_log="$RUN_DIR/$1.ciu.log" rc=0 waited=0 status step detail
    ensure_state_dir
    ensure_web_image
    ensure_php_image
    rm -f "$receipt"
    say "rendering CIU mode '$mode'"
    "$APACHE_MARIADB_CIU" up --dir "$HERE" --mode "$mode" 2>&1 | tee "$ciu_log" || rc=${PIPESTATUS[0]}
    if [ "$rc" -ne 0 ]; then
        die "ciu up --mode $mode failed with exit $rc; see $ciu_log"
    fi
    if ! grep -q "merged ciu.compose.$mode.yml.j2" "$ciu_log"; then
        die "mode '$mode' merged no overlay: see $ciu_log"
    fi
    say "waiting up to ${timeout}s for the $mode one-shot receipt"
    until [ -f "$receipt" ]; do
        if [ "$waited" -ge "$timeout" ]; then
            show_job_log "$mode"
            die "the $mode one-shot wrote no receipt within ${timeout}s; inspect its container and $ciu_log"
        fi
        sleep "$APACHE_MARIADB_POLL_INTERVAL"
        waited=$((waited + APACHE_MARIADB_POLL_INTERVAL))
    done
    status=$(receipt_value "$receipt" STATUS)
    step=$(receipt_value "$receipt" STEP)
    if [ "$status" != "ok" ]; then
        show_job_log "$mode"
        die "$mode failed at step '$step'"
    fi
    detail="step=$step mode=$(receipt_value "$receipt" MODE)"
    say "$mode ok ($detail receipt: $receipt)"
}

cmd_init() {
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h) usage_main; return 0 ;;
            *) die "init: unknown argument '$1' (see 'bootstrap.sh --help')" ;;
        esac
    done
    export APACHE_MARIADB_PUBLIC_HOSTS=""
    export APACHE_MARIADB_DOMAINS=""
    export APACHE_MARIADB_CANONICAL_HOST=""
    run_mode init "$APACHE_MARIADB_INIT_TIMEOUT"
    say "init finished; run 'bootstrap.sh configure --domain <host>' to publish"
}

cmd_configure() {
    local -a domains=()
    local joined="" rendered canonical hosts init_status
    while [ "$#" -gt 0 ]; do
        case $1 in
            --domain) [ "$#" -ge 2 ] || die "configure: --domain needs a hostname"; domains+=("$2"); shift 2 ;;
            --domain=*) domains+=("${1#*=}"); shift ;;
            --help|-h) usage_configure; return 0 ;;
            *) die "configure: unknown argument '$1' (see 'bootstrap.sh configure --help')" ;;
        esac
    done
    if [ "${#domains[@]}" -lt 1 ]; then
        die "configure needs at least one --domain (a bare hostname such as site.example)"
    fi
    for host in "${domains[@]}"; do
        case $host in
            *[[:space:]]*)
                die "configure: refusing domain '$host': a bare hostname cannot contain whitespace" ;;
        esac
        joined="${joined:+$joined }$host"
    done
    if ! rendered=$("$APACHE_MARIADB_PYTHON" "$HELPER" --hosts="$joined" --show 2>&1); then
        die "configure refused the domain set: $rendered"
    fi
    canonical=$(printf '%s\n' "$rendered" | sed -n 's/^canonical: //p')
    hosts=$(printf '%s\n' "$rendered" | sed -n 's/^hosts: //p')
    [ -n "$canonical" ] || die "could not determine the canonical domain from: $rendered"
    if [ ! -f "$RUN_DIR/init.receipt" ]; then
        die "configure: no init receipt at $RUN_DIR/init.receipt; run 'bootstrap.sh init' first"
    fi
    init_status=$(receipt_value "$RUN_DIR/init.receipt" STATUS)
    if [ "$init_status" != "ok" ]; then
        die "configure: the last init did not succeed (STATUS=$init_status at step '$(receipt_value "$RUN_DIR/init.receipt" STEP)'); run 'bootstrap.sh init' first"
    fi
    ensure_state_dir
    ensure_web_image
    ensure_php_image
    export APACHE_MARIADB_DOMAINS="$hosts"
    export APACHE_MARIADB_CANONICAL_HOST="$canonical"
    export APACHE_MARIADB_PUBLIC_HOSTS="$hosts"
    run_mode configure "$APACHE_MARIADB_CONFIGURE_TIMEOUT"
    ( umask 077 && printf 'CANONICAL=%s\nHOSTS=%s\nAPPLIED_AT=%s\n' \
        "$canonical" "$hosts" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$RUN_DIR/domains.env.tmp" ) ||
        die "could not write $RUN_DIR/domains.env"
    mv "$RUN_DIR/domains.env.tmp" "$RUN_DIR/domains.env"
    say "publishing at: $hosts (canonical: $canonical)"
    "$APACHE_MARIADB_CIU" up --dir "$HERE" ||
        die "the publish step ('ciu up') failed; the seed ran, but the stack is still private"
    say "published at: $hosts (canonical: $canonical)"
}

cmd_up() {
    local hosts configure_status canonical
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h) usage_up; return 0 ;;
            *) die "up: unknown argument '$1' (see 'bootstrap.sh up --help')" ;;
        esac
    done
    ensure_state_dir
    ensure_web_image
    ensure_php_image
    if [ -f "$RUN_DIR/domains.env" ]; then
        configure_status=$(receipt_field "$RUN_DIR/configure.receipt" STATUS)
        if [ "$configure_status" != "ok" ]; then
            die "up: a domain set is recorded but the last configure receipt is '${configure_status:-missing}', not ok; refusing to publish (run 'bootstrap.sh configure' again)"
        fi
        canonical=$(receipt_value "$RUN_DIR/domains.env" CANONICAL)
        hosts=$(receipt_value "$RUN_DIR/domains.env" HOSTS)
        export APACHE_MARIADB_CANONICAL_HOST="$canonical"
        export APACHE_MARIADB_DOMAINS="$hosts"
        export APACHE_MARIADB_PUBLIC_HOSTS="$hosts"
        say "up with configured domains: ${hosts:-none}"
    else
        export APACHE_MARIADB_CANONICAL_HOST=""
        export APACHE_MARIADB_DOMAINS=""
        export APACHE_MARIADB_PUBLIC_HOSTS=""
        say "up with no configured domain set (configure has not run here)"
    fi
    "$APACHE_MARIADB_CIU" up --dir "$HERE"
}

cmd_status() {
    local f status step configure_status canonical hosts
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h) usage_status; return 0 ;;
            *) die "status: unknown argument '$1' (see 'bootstrap.sh status --help')" ;;
        esac
    done
    say "checkout: $HERE"
    say "state:    $RUN_DIR"
    say "webroot:  $HERE/vol-web-html"
    if [ -f "$RUN_DIR/domains.env" ]; then
        configure_status=$(receipt_field "$RUN_DIR/configure.receipt" STATUS)
        if [ "$configure_status" = "ok" ]; then
            canonical=$(receipt_value "$RUN_DIR/domains.env" CANONICAL)
            hosts=$(receipt_value "$RUN_DIR/domains.env" HOSTS)
            say "configured canonical: $canonical"
            say "published domains:    $hosts (applied $(receipt_value "$RUN_DIR/domains.env" APPLIED_AT))"
        else
            say "configured domains:   NONE (a set is recorded, but the last configure receipt is '${configure_status:-missing}', not ok)"
        fi
    else
        say "configured domains:   none (configure has not run here)"
    fi
    for f in init configure; do
        if [ -f "$RUN_DIR/$f.receipt" ]; then
            status=$(receipt_value "$RUN_DIR/$f.receipt" STATUS)
            step=$(receipt_value "$RUN_DIR/$f.receipt" STEP)
            say "last $f: $status, step=$step, finished $(receipt_value "$RUN_DIR/$f.receipt" FINISHED_AT)"
        else
            say "last $f: never ran here"
        fi
    done
    say "live stack state (ciu status):"
    "$APACHE_MARIADB_CIU" status --dir "$HERE" || say "ciu status could not report the live stack (no Docker daemon?)"
}

if [ "$#" -lt 1 ]; then
    usage_main >&2
    exit 2
fi
command=$1
shift
case $command in
    init) cmd_init "$@" ;;
    configure) cmd_configure "$@" ;;
    up) cmd_up "$@" ;;
    status) cmd_status "$@" ;;
    --help|-h|help) usage_main ;;
    *) usage_main >&2; die "unknown subcommand '$command'" ;;
esac
