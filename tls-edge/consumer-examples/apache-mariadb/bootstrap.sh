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

resolve_docker_gid() {
    local gid="${DOCKER_GID:-${CONTAINER_GID:-}}"
    if [ -z "$gid" ] && [ -f "$HERE/ciu.instance.generated.toml" ]; then
        gid=$(awk -F'"' '/^[[:space:]]*docker_gid[[:space:]]*=/ {print $2; exit}' "$HERE/ciu.instance.generated.toml")
    fi
    if [ -z "$gid" ] && [ -f "$HERE/ciu.global.toml" ]; then
        gid=$(awk -F'"' '/^[[:space:]]*DOCKER_GID[[:space:]]*=/ {print $2; exit}' "$HERE/ciu.global.toml")
        if [ -z "$gid" ]; then
            gid=$(awk -F'"' '/^[[:space:]]*CONTAINER_GID[[:space:]]*=/ {print $2; exit}' "$HERE/ciu.global.toml")
        fi
    fi
    case "$gid" in
        ''|*[!0-9]*) return 0 ;;
    esac
    printf '%s' "$gid"
}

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
                      --import PATH   content folder or .zip under this root
                                      (replaces the webroot and derives the CSP)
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
usage: bootstrap.sh configure --domain HOST [--domain HOST ...] [--import PATH]

Validates the domain set as bare DNS hostnames, runs CIU mode `configure`
(private: the base render has no edge label and no ingress network) to seed the
demo table and install the demo page, waits for the receipt, records the
applied set in .ciu/apache-mariadb/run/domains.env, and then publishes the stack
with a normal `ciu up` whose edge router rule covers exactly this set.

--import PATH imports a content folder or a .zip holding the webspace content.
PATH must live inside this CIU root (put it under imports/ beside this script,
gitignored): the host Docker daemon resolves the webroot bind source on the host
filesystem. The import REPLACES the webroot content (a single common top-level
directory in a zip is stripped; symlinks, absolute and traversing zip members
are refused; modes are normalised to 0644/0755 except a preserved top-level
uploads/ directory itself, which keeps its group and 0775 write bit; existing
files inside uploads/ are removed by the replacement), records
.ciu/apache-mariadb/run/import.env, and skips the demo page in the configure
job. Give --import at most once per invocation; a later configure invocation
replaces the webroot again.

The Content-Security-Policy is derived at configure time from the content in the
webroot (imported or placed there manually) by hooks/content_csp.py, recorded in
.ciu/apache-mariadb/run/csp.env and exported as APACHE_MARIADB_CSP for every
render. With no content and no recorded csp.env the template renders the strict
generic default. The redirect to the canonical host and any absolute URLs inside
the content are the operator's own (scripts/httpdocs-relink/ can rewrite links
for a new domain; .htaccess is honoured through AllowOverride All).

The FIRST --domain is the canonical host. The published set becomes exactly this
--domain set; the stack's fallback host (`apache-mariadb.<PUBLIC_FQDN>`) stops
routing while a set is configured.

`init` must have succeeded first. The applied set is recorded only after the
job's receipt says ok; `up` refuses to publish while the last configure receipt
is not ok.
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

# The one-shot jobs run as the checkout user (the same uid as the operator)
# and write receipts under RUN_DIR. RUN_DIR also holds the trusted render
# inputs csp.env/import.env/domains.env, so it is owner-writable but not
# group/world-writable (0750); the parent stays private (0700).
ensure_state_dir() {
    local parent
    parent=$(dirname -- "$RUN_DIR")
    mkdir -p "$parent"
    chmod 0700 "$parent"
    mkdir -p "$RUN_DIR"
    chmod 0750 "$RUN_DIR"
}

receipt_value() { # <file> <key>
    sed -n "s/^$2=//p" "$1" | sed -n '1p'
}

receipt_field() { # <file> <key>
    if [ -f "$1" ]; then
        receipt_value "$1" "$2"
    fi
}

# Export the recorded Content-Security-Policy so CIU's templates see it (CIU
# renders Jinja with env = os.environ). An inherited APACHE_MARIADB_CSP must
# never leak in and a recorded value is validated before it is exported: clear
# it explicitly when no csp.env is recorded.
export_csp_env() {
    local value
    if [ -f "$RUN_DIR/csp.env" ]; then
        if ! value=$("$APACHE_MARIADB_PYTHON" "$HERE/hooks/content_csp.py" --read-env "$RUN_DIR/csp.env" 2>&1); then
            die "configure: refusing the recorded CSP in $RUN_DIR/csp.env: $value"
        fi
        export APACHE_MARIADB_CSP="$value"
    else
        export APACHE_MARIADB_CSP=""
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

# Derive the CSP from the content now in the webroot and record it in
# RUN_DIR/csp.env (plus RUN_DIR/csp-report.txt), then export it for the next
# renders. `hosts` is the validated domain set; every configured host is a
# same-origin host and is excluded from the derived origins.
derive_content_csp() {
    local own_args=() host
    for host in $hosts; do
        own_args+=("--own-host=$host")
    done
    "$APACHE_MARIADB_PYTHON" "$HERE/hooks/content_csp.py" \
        --root "$HERE/vol-web-html" --domains "$hosts" "${own_args[@]}" \
        --write "$RUN_DIR/csp.env" --report "$RUN_DIR/csp-report.txt" >/dev/null ||
        die "configure: content CSP derivation failed for $HERE/vol-web-html"
    export_csp_env
}

run_mode() { # <mode> <timeout-seconds>
    local mode=$1 timeout=$2 receipt="$RUN_DIR/$1.receipt" ciu_log="$RUN_DIR/$1.ciu.log" rc=0 waited=0 status step detail
    ensure_state_dir
    export_csp_env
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

# Parse the configure options into the globals CONFIGURE_DOMAINS (array),
# CONFIGURE_IMPORT (string) and CONFIGURE_HELP (1 when --help was given). Kept
# separate from cmd_configure so the argument rules are testable without
# running the configure job.
parse_configure_args() {
    CONFIGURE_DOMAINS=()
    CONFIGURE_IMPORT=""
    CONFIGURE_HELP=0
    while [ "$#" -gt 0 ]; do
        case $1 in
            --domain) [ "$#" -ge 2 ] || die "configure: --domain needs a hostname"; CONFIGURE_DOMAINS+=("$2"); shift 2 ;;
            --domain=*) CONFIGURE_DOMAINS+=("${1#*=}"); shift ;;
            --import) [ "$#" -ge 2 ] && [ -n "$2" ] || die "configure: --import needs a non-empty path"; [ -z "$CONFIGURE_IMPORT" ] || die "configure: only one --import may be given"; CONFIGURE_IMPORT=$2; shift 2 ;;
            --import=*) [ -z "$CONFIGURE_IMPORT" ] || die "configure: only one --import may be given"; CONFIGURE_IMPORT=${1#*=}; [ -n "$CONFIGURE_IMPORT" ] || die "configure: --import needs a non-empty path"; shift ;;
            --help|-h) CONFIGURE_HELP=1; return 0 ;;
            *) die "configure: unknown argument '$1' (see 'bootstrap.sh configure --help')" ;;
        esac
    done
}

# Resolve a --import path: absolute paths stay as given; relative paths resolve
# against the CIU root (HERE), never the caller's working directory.
resolve_import_path() { # <path>
    local path=$1
    case $path in
        /*) ;;
        *) path="$HERE/$path" ;;
    esac
    printf '%s\n' "$path"
}

cmd_configure() {
    local -a domains=() gid_args=()
    local joined="" rendered canonical hosts init_status
    local import_path="" imported=0 _import_dir _import_real _msg docker_gid
    parse_configure_args "$@"
    if [ "$CONFIGURE_HELP" = "1" ]; then usage_configure; return 0; fi
    if [ "${#CONFIGURE_DOMAINS[@]}" -gt 0 ]; then
        domains=("${CONFIGURE_DOMAINS[@]}")
    fi
    import_path=$CONFIGURE_IMPORT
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

    if [ -n "$import_path" ]; then
        import_path=$(resolve_import_path "$import_path")
        [ -e "$import_path" ] ||
            die "configure --import: '$import_path' does not exist; put the content folder or .zip under $HERE/imports/"
        _import_dir=$(cd -- "$(dirname -- "$import_path")" 2>/dev/null && pwd -P) ||
            die "configure --import: cannot resolve the parent directory of '$import_path'"
        _import_real="$_import_dir/$(basename -- "$import_path")"
        case "$_import_real" in
            "$HERE"/*) ;;
            *) die "configure --import: '$import_path' is outside this CIU root ($HERE); put the content folder or .zip under $HERE/imports/ (ignored by git) so the host Docker daemon can bind-mount the webroot" ;;
        esac
        docker_gid=$(resolve_docker_gid)
        if [ -n "$docker_gid" ]; then
            gid_args=(--docker-gid "$docker_gid")
        fi
        _msg=$("$APACHE_MARIADB_PYTHON" "$HERE/hooks/import_content.py" \
            --source "$_import_real" --webroot "$HERE/vol-web-html" \
            --root "$HERE" --run-dir "$RUN_DIR" "${gid_args[@]}" 2>&1) ||
            die "configure --import: $_msg"
        say "$_msg"
        imported=1
        export APACHE_MARIADB_IMPORTED=1
        derive_content_csp
    else
        export APACHE_MARIADB_IMPORTED=""
        rm -f "$RUN_DIR/import.env"
        export_csp_env
    fi

    run_mode configure "$APACHE_MARIADB_CONFIGURE_TIMEOUT"
    if [ "$imported" = "0" ]; then
        # Place-then-configure works too: derive the CSP from whatever is in the
        # webroot after the seed step; an empty webroot keeps no csp.env.
        if [ -n "$(find "$HERE/vol-web-html" -type f -print -quit 2>/dev/null)" ]; then
            derive_content_csp
        else
            rm -f "$RUN_DIR/csp.env" "$RUN_DIR/csp-report.txt"
            export_csp_env
        fi
    fi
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
    export_csp_env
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
    local f status step configure_status canonical hosts _csp _origins _mtime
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
    if [ -f "$RUN_DIR/import.env" ]; then
        say "imported content: $(receipt_value "$RUN_DIR/import.env" SOURCED_FROM) ($(receipt_value "$RUN_DIR/import.env" KIND), $(receipt_value "$RUN_DIR/import.env" ENTRIES) entries, imported $(receipt_value "$RUN_DIR/import.env" IMPORTED_AT))"
    else
        say "imported content: none recorded (import.env absent)"
    fi
    if [ -f "$RUN_DIR/csp.env" ]; then
        _csp=$(receipt_value "$RUN_DIR/csp.env" CSP)
        _origins=$(printf '%s\n' "$_csp" | awk -F';' '{for(i=1;i<=NF;i++){n=split($i,a," ");for(j=2;j<=n;j++){if(a[j] ~ /^(https?|wss?):\/\// || a[j] ~ /^\*\./) c++}}} END{print c+0}')
        _mtime=$(date -u -r "$RUN_DIR/csp.env" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || printf 'unknown')
        say "csp: derived ($_origins origins) from csp.env (exported $(receipt_value "$RUN_DIR/csp.env" EXPORTED_AT), mtime $_mtime)"
    else
        say "csp: absent (csp.env not recorded; template renders the strict generic default)"
    fi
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
