#!/usr/bin/env bash
# nginx-mariadb bootstrap -- the ONE wrapper over this stack's operational modes.
#
#   bootstrap.sh init                         private bring-up receipt (db init)
#   bootstrap.sh configure --domain D [...]   seed demo data + page, then publish
#   bootstrap.sh configure-relax [--domain D] [--off]  opt-in relax profile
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
: "${NGINX_MARIADB_CIU:?bootstrap.env must set NGINX_MARIADB_CIU (the ciu executable)}"
: "${NGINX_MARIADB_PYTHON:?bootstrap.env must set NGINX_MARIADB_PYTHON (the host interpreter)}"
: "${NGINX_MARIADB_DOCKER:?bootstrap.env must set NGINX_MARIADB_DOCKER (the docker executable)}"
: "${NGINX_MARIADB_PHP_IMAGE:?bootstrap.env must set NGINX_MARIADB_PHP_IMAGE}"
: "${NGINX_MARIADB_INIT_TIMEOUT:?bootstrap.env must set NGINX_MARIADB_INIT_TIMEOUT}"
: "${NGINX_MARIADB_CONFIGURE_TIMEOUT:?bootstrap.env must set NGINX_MARIADB_CONFIGURE_TIMEOUT}"
: "${NGINX_MARIADB_POLL_INTERVAL:?bootstrap.env must set NGINX_MARIADB_POLL_INTERVAL}"
: "${NGINX_MARIADB_LOG_TAIL:?bootstrap.env must set NGINX_MARIADB_LOG_TAIL}"
: "${NGINX_MARIADB_RUN_DIR:?bootstrap.env must set NGINX_MARIADB_RUN_DIR (derived from the checkout)}"
RUN_DIR=$NGINX_MARIADB_RUN_DIR

say() { printf 'nginx-mariadb: %s\n' "$*"; }
die() { printf 'nginx-mariadb: %s\n' "$*" >&2; exit 2; }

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
    cat <<'EOF'
usage: bootstrap.sh <init|configure|configure-relax|up|status> [options]
       bootstrap.sh --help

  init       render CIU mode `init` (the stack published NOWHERE): build the
             local php image, start the stack privately, wait for the receipt
             that proves the application database user can connect.
  configure  seed the demo table with the application user, install the demo
             page into the webroot (or import your content), then publish the
             stack at the domain set and derive the CSP from the content.
             options: --domain HOST  required, repeatable (bare hostnames)
                      --import PATH   content folder or .zip inside this root
  configure-relax  OPT-IN relax profile for an Apache `.htaccess` SPA site
             (strict is the default; see docs/SECURITY.md for the consequences).
             options: --domain HOST (repeatable; the FIRST is canonical),
             --off (drop the opt-in and publish strict again).
  up         the steady state, with the recorded domain set in the edge rule.
  status     what is configured and what runs.

Configuration lives in bootstrap.env and the ignored bootstrap.env.local beside
it. The webroot is the hostdir `vol-web-html` beside this script (CIU creates
and owns it); place your own content there to replace the demo page.
EOF
}

usage_configure() {
    cat <<'EOF'
usage: bootstrap.sh configure --domain HOST [--domain HOST ...] [--import PATH]

Validates the domain set as bare DNS hostnames, optionally stages content from
PATH (a content folder or .zip that lives inside this CIU root, for example the
gitignored imports/ directory beside the project) into the webroot and derives
the Content-Security-Policy from it, runs CIU mode `configure`
(private: the base render has no edge label and no ingress network) to seed the
demo table and install the demo page (unless --import staged content), waits
for the receipt, records the
applied set in .ciu/nginx-mariadb/run/domains.env, and then publishes the stack
with a normal `ciu up` whose edge router rule covers exactly this set.

The FIRST --domain is the canonical domain the page lists as canonical. The
published set becomes exactly this --domain set; the stack's fallback host
(`nginx-mariadb.<PUBLIC_FQDN>`) stops routing while a set is configured.

`init` must have succeeded first. The applied set is recorded only after the
job's receipt says ok; `up` refuses to publish while the last configure receipt
is not ok.

With --import the webroot content is replaced by the import and the demo page is
not installed (the demo table is still seeded); the derived CSP is written to
csp.env and exported to the relax template. Without --import the seed job
installs the demo page as before and the CSP is re-derived from whatever content
the webroot then holds. An empty webroot records no csp.env and the relax
template falls back to its generic strict-equivalent default. The import
replaces the webroot content (including existing files inside uploads/); a
pre-existing top-level uploads/ directory itself, its group and its 0775 write
bit are preserved (the stack's DOCKER_GID is passed when known). Give --import
at most once per invocation; a later configure invocation replaces the webroot
again.
EOF
}

usage_configure_relax() {
    cat <<'EOF'
usage: bootstrap.sh configure-relax [--domain HOST ...] [--off]

The strict steady state is the secure default. The relax profile is an explicit
opt-in (OPT-IN) for a site whose content is an Apache `.htaccess` SPA (inline scripts and
event handlers, external CDNs, uploads, PHP calling external APIs). It switches
the nginx template, gives php an outbound bridge network and a read-write
webroot mount, and relaxes the CSP; the container hardening (users, capabilities,
read-only root filesystems, secrets, no host ports, private db) is unchanged.
See docs/SECURITY.md for the consequences.

Without --off it records .ciu/nginx-mariadb/run/relax.env and publishes with a
normal `ciu up`; it runs no seed job and never writes into the webroot, so your
content is untouched. With --domain it validates the set exactly like
`configure` (bare DNS hostnames; the FIRST --domain is canonical and is the
host used for canonical redirects) and requires the last init receipt to be
`ok`. Without --domain it reuses the recorded domains.env (run `configure
--domain ...` first).

--off removes the recorded relax.env and publishes again in the strict default
profile; it needs no --domain.
EOF
}

usage_up() {
    cat <<'EOF'
usage: bootstrap.sh up

Runs `ciu up` with the domain set recorded by the last successful `configure`,
so a plain re-up keeps every published domain in the edge router rule. Refuses
when a set is recorded but the last configure receipt is not `ok`.
EOF
}

usage_status() {
    cat <<'EOF'
usage: bootstrap.sh status

Read-only report: the checkout and state paths, the recorded domain set (claimed
as published only when the last configure receipt is `ok`), the last
init/configure receipts, and `ciu status`.
EOF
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

# Export the recorded profile so CIU's templates see it (CIU renders Jinja with
# env = os.environ). An inherited NGINX_MARIADB_RELAX must never leak in: clear
# it explicitly when no relax.env is recorded.
export_profile_env() {
    if [ -f "$RUN_DIR/relax.env" ]; then
        export NGINX_MARIADB_RELAX=1
    else
        export NGINX_MARIADB_RELAX=""
    fi
}

# Refuse a CSP value unsafe for the quoted nginx directive / Jinja template.
validate_csp_value() { # <policy>
    "$NGINX_MARIADB_PYTHON" "$HERE/hooks/content_csp.py" --validate "$1" >/dev/null 2>&1
}

# Export the derived CSP recorded in csp.env when present, and clear it otherwise
# so an inherited NGINX_MARIADB_CSP never leaks into a render. The strict template
# ignores this value and keeps its own fixed strict CSP.
export_csp_env() {
    if [ -f "$RUN_DIR/csp.env" ]; then
        local csp
        csp=$(receipt_value "$RUN_DIR/csp.env" CSP)
        if [ -z "$csp" ]; then
            die "refusing $RUN_DIR/csp.env: it records no CSP value"
        fi
        if ! validate_csp_value "$csp"; then
            die "refusing an invalid CSP in $RUN_DIR/csp.env (run content_csp.py --validate on it)"
        fi
        export NGINX_MARIADB_CSP="$csp"
    else
        export NGINX_MARIADB_CSP=""
    fi
}

# Derive RUN_DIR/csp.env from the webroot content. An empty webroot records no
# csp.env, so the relax template uses its generic strict-equivalent default.
derive_csp_env() { # <hosts>
    local hosts=$1
    local content_root="$HERE/vol-web-html"
    local host
    local -a own_args=()
    if [ -d "$content_root" ] && [ -n "$(find "$content_root" \( -type f -o -type l \) -print -quit 2>/dev/null)" ]; then
        for host in $hosts; do
            own_args+=(--own-host "$host")
        done
        ensure_state_dir
        say "deriving CSP from webroot content at $content_root"
        "$NGINX_MARIADB_PYTHON" "$HERE/hooks/content_csp.py" \
            --root "$content_root" --domains "$hosts" "${own_args[@]}" \
            --write "$RUN_DIR/csp.env" >/dev/null ||
            die "could not derive a Content-Security-Policy from $content_root"
    else
        rm -f "$RUN_DIR/csp.env" "$RUN_DIR/csp-report.txt"
    fi
}

show_job_log() { # <mode>
    if [ -f "$RUN_DIR/$1.log" ]; then
        say "last $NGINX_MARIADB_LOG_TAIL lines of $RUN_DIR/$1.log:"
        tail -n "$NGINX_MARIADB_LOG_TAIL" "$RUN_DIR/$1.log" >&2 || true
    fi
}

# The php image is built from php/Dockerfile (the official image plus the
# pdo_mysql driver). It carries no `build:` stanza in the compose template, so
# the stack runs the local image this wrapper built; rebuild by removing it.
ensure_php_image() {
    if "$NGINX_MARIADB_DOCKER" image inspect "$NGINX_MARIADB_PHP_IMAGE" >/dev/null 2>&1; then
        return 0
    fi
    say "building local image $NGINX_MARIADB_PHP_IMAGE from php/Dockerfile"
    "$NGINX_MARIADB_DOCKER" build --tag "$NGINX_MARIADB_PHP_IMAGE" \
        --file "$HERE/php/Dockerfile" "$HERE" >"$RUN_DIR/php-image.log" 2>&1 ||
        die "building $NGINX_MARIADB_PHP_IMAGE failed; see $RUN_DIR/php-image.log"
}

run_mode() { # <mode> <timeout-seconds>
    local mode=$1 timeout=$2 receipt="$RUN_DIR/$1.receipt" ciu_log="$RUN_DIR/$1.ciu.log" rc=0 waited=0 status step detail
    ensure_state_dir
    ensure_php_image
    rm -f "$receipt"
    say "rendering CIU mode '$mode'"
    "$NGINX_MARIADB_CIU" up --dir "$HERE" --mode "$mode" 2>&1 | tee "$ciu_log" || rc=${PIPESTATUS[0]}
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
        sleep "$NGINX_MARIADB_POLL_INTERVAL"
        waited=$((waited + NGINX_MARIADB_POLL_INTERVAL))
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
    export NGINX_MARIADB_PUBLIC_HOSTS=""
    export NGINX_MARIADB_DOMAINS=""
    export NGINX_MARIADB_CANONICAL_HOST=""
    export_profile_env
    export_csp_env
    run_mode init "$NGINX_MARIADB_INIT_TIMEOUT"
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
    local joined="" rendered canonical hosts init_status import_path="" docker_gid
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
    if ! rendered=$("$NGINX_MARIADB_PYTHON" "$HELPER" --hosts="$joined" --show 2>&1); then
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
    if [ -n "$import_path" ]; then
        import_path=$(resolve_import_path "$import_path")
        docker_gid=$(resolve_docker_gid)
        if [ -n "$docker_gid" ]; then
            gid_args=(--docker-gid "$docker_gid")
        fi
        "$NGINX_MARIADB_PYTHON" "$HERE/hooks/import_content.py" \
            --project-root "$HERE" --import "$import_path" \
            --webroot "$HERE/vol-web-html" --run-dir "$RUN_DIR" \
            "${gid_args[@]}" ||
            die "configure: could not import '$import_path' (it must be a folder or .zip inside this CIU root, for example $HERE/imports/)"
        export NGINX_MARIADB_IMPORTED=1
        derive_csp_env "$hosts"
    else
        export NGINX_MARIADB_IMPORTED=""
        rm -f "$RUN_DIR/import.env"
    fi
    export NGINX_MARIADB_DOMAINS="$hosts"
    export NGINX_MARIADB_CANONICAL_HOST="$canonical"
    export NGINX_MARIADB_PUBLIC_HOSTS="$hosts"
    export_profile_env
    export_csp_env
    run_mode configure "$NGINX_MARIADB_CONFIGURE_TIMEOUT"
    if [ -z "$import_path" ]; then
        derive_csp_env "$hosts"
    fi
    export NGINX_MARIADB_IMPORTED=""
    export_csp_env
    ( umask 077 && printf 'CANONICAL=%s\nHOSTS=%s\nAPPLIED_AT=%s\n' \
        "$canonical" "$hosts" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$RUN_DIR/domains.env.tmp" ) ||
        die "could not write $RUN_DIR/domains.env"
    mv "$RUN_DIR/domains.env.tmp" "$RUN_DIR/domains.env"
    say "publishing at: $hosts (canonical: $canonical)"
    "$NGINX_MARIADB_CIU" up --dir "$HERE" ||
        die "the publish step ('ciu up') failed; the seed ran, but the stack is still private"
    say "published at: $hosts (canonical: $canonical)"
}

cmd_configure_relax() {
    local -a domains=()
    local off=0 joined="" rendered canonical hosts init_status
    while [ "$#" -gt 0 ]; do
        case $1 in
            --domain) [ "$#" -ge 2 ] || die "configure-relax: --domain needs a hostname"; domains+=("$2"); shift 2 ;;
            --domain=*) domains+=("${1#*=}"); shift ;;
            --off) off=1; shift ;;
            --help|-h) usage_configure_relax; return 0 ;;
            *) die "configure-relax: unknown argument '$1' (see 'bootstrap.sh configure-relax --help')" ;;
        esac
    done
    if [ "$off" -eq 1 ]; then
        if [ "${#domains[@]}" -gt 0 ]; then
            die "configure-relax: --off takes no --domain"
        fi
        ensure_state_dir
        ensure_php_image
        rm -f "$RUN_DIR/relax.env"
        export_profile_env
        export_csp_env
        if [ -f "$RUN_DIR/domains.env" ]; then
            canonical=$(receipt_value "$RUN_DIR/domains.env" CANONICAL)
            hosts=$(receipt_value "$RUN_DIR/domains.env" HOSTS)
            export NGINX_MARIADB_CANONICAL_HOST="$canonical"
            export NGINX_MARIADB_DOMAINS="$hosts"
            export NGINX_MARIADB_PUBLIC_HOSTS="$hosts"
        else
            export NGINX_MARIADB_CANONICAL_HOST=""
            export NGINX_MARIADB_DOMAINS=""
            export NGINX_MARIADB_PUBLIC_HOSTS=""
        fi
        say "publishing in the strict profile (relax opt-in removed)"
        "$NGINX_MARIADB_CIU" up --dir "$HERE" ||
            die "the strict publish step ('ciu up') failed"
        say "published in the strict profile"
        return 0
    fi
    if [ "${#domains[@]}" -ge 1 ]; then
        for host in "${domains[@]}"; do
            case $host in
                *[[:space:]]*)
                    die "configure-relax: refusing domain '$host': a bare hostname cannot contain whitespace" ;;
            esac
            joined="${joined:+$joined }$host"
        done
        if ! rendered=$("$NGINX_MARIADB_PYTHON" "$HELPER" --hosts="$joined" --show 2>&1); then
            die "configure-relax refused the domain set: $rendered"
        fi
        canonical=$(printf '%s\n' "$rendered" | sed -n 's/^canonical: //p')
        hosts=$(printf '%s\n' "$rendered" | sed -n 's/^hosts: //p')
        [ -n "$canonical" ] || die "configure-relax: could not determine the canonical domain from: $rendered"
        if [ ! -f "$RUN_DIR/init.receipt" ]; then
            die "configure-relax: no init receipt at $RUN_DIR/init.receipt; run 'bootstrap.sh init' first"
        fi
        init_status=$(receipt_value "$RUN_DIR/init.receipt" STATUS)
        if [ "$init_status" != "ok" ]; then
            die "configure-relax: the last init did not succeed (STATUS=$init_status at step '$(receipt_value "$RUN_DIR/init.receipt" STEP)'); run 'bootstrap.sh init' first"
        fi
        ensure_state_dir
        ( umask 077 && printf 'CANONICAL=%s\nHOSTS=%s\nAPPLIED_AT=%s\n' \
            "$canonical" "$hosts" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$RUN_DIR/domains.env.tmp" ) ||
            die "configure-relax: could not write $RUN_DIR/domains.env"
        mv "$RUN_DIR/domains.env.tmp" "$RUN_DIR/domains.env"
        say "recorded domain set: $hosts (canonical: $canonical)"
    else
        if [ ! -f "$RUN_DIR/domains.env" ]; then
            die "configure-relax: no domain set is recorded at $RUN_DIR/domains.env; run 'bootstrap.sh configure --domain <host>' first"
        fi
        canonical=$(receipt_value "$RUN_DIR/domains.env" CANONICAL)
        hosts=$(receipt_value "$RUN_DIR/domains.env" HOSTS)
        say "using recorded domain set: $hosts (canonical: $canonical)"
    fi
    ensure_state_dir
    ensure_php_image
    ( umask 077 && printf 'RELAX=1\nAPPLIED_AT=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$RUN_DIR/relax.env.tmp" ) ||
        die "configure-relax: could not write $RUN_DIR/relax.env"
    mv "$RUN_DIR/relax.env.tmp" "$RUN_DIR/relax.env"
    export_profile_env
    export_csp_env
    export NGINX_MARIADB_CANONICAL_HOST="$canonical"
    export NGINX_MARIADB_DOMAINS="$hosts"
    export NGINX_MARIADB_PUBLIC_HOSTS="$hosts"
    say "publishing in the relax profile at: $hosts (canonical: $canonical)"
    "$NGINX_MARIADB_CIU" up --dir "$HERE" ||
        die "the relax publish step ('ciu up') failed"
    say "published in the relax profile at: $hosts (canonical: $canonical)"
}

cmd_up() {
    local hosts configure_status canonical
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h) usage_up; return 0 ;;
            *) die "up: unknown argument '$1' (see 'bootstrap.sh up --help')" ;;
        esac
    done
    ensure_php_image
    export_profile_env
    export_csp_env
    if [ -f "$RUN_DIR/domains.env" ]; then
        configure_status=$(receipt_field "$RUN_DIR/configure.receipt" STATUS)
        if [ "$configure_status" != "ok" ]; then
            die "up: a domain set is recorded but the last configure receipt is '${configure_status:-missing}', not ok; refusing to publish (run 'bootstrap.sh configure' again)"
        fi
        canonical=$(receipt_value "$RUN_DIR/domains.env" CANONICAL)
        hosts=$(receipt_value "$RUN_DIR/domains.env" HOSTS)
        export NGINX_MARIADB_CANONICAL_HOST="$canonical"
        export NGINX_MARIADB_DOMAINS="$hosts"
        export NGINX_MARIADB_PUBLIC_HOSTS="$hosts"
        say "up with configured domains: ${hosts:-none}"
    else
        export NGINX_MARIADB_CANONICAL_HOST=""
        export NGINX_MARIADB_DOMAINS=""
        export NGINX_MARIADB_PUBLIC_HOSTS=""
        say "up with no configured domain set (configure has not run here)"
    fi
    "$NGINX_MARIADB_CIU" up --dir "$HERE"
}

cmd_status() {
    local f status step detail configure_status canonical hosts _csp _origins
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h) usage_status; return 0 ;;
            *) die "status: unknown argument '$1' (see 'bootstrap.sh status --help')" ;;
        esac
    done
    say "checkout: $HERE"
    say "state:    $RUN_DIR"
    say "webroot:  $HERE/vol-web-html"
    if [ -f "$RUN_DIR/relax.env" ]; then
        say "profile: relax (opt-in recorded $RUN_DIR/relax.env, applied $(receipt_value "$RUN_DIR/relax.env" APPLIED_AT))"
    else
        say "profile: strict"
    fi
    if [ -f "$RUN_DIR/csp.env" ]; then
        _csp=$(receipt_value "$RUN_DIR/csp.env" CSP)
        if [ -n "$_csp" ]; then
            _origins=$("$NGINX_MARIADB_PYTHON" "$HERE/hooks/content_csp.py" --count-origins "$_csp" 2>/dev/null || printf '?')
            say "csp: derived ($_origins origins) from csp.env"
        else
            say "csp: default (none recorded)"
        fi
    else
        say "csp: default (none recorded)"
    fi
    if [ -f "$RUN_DIR/import.env" ]; then
        say "imported: $(receipt_value "$RUN_DIR/import.env" SOURCED_FROM) (kind=$(receipt_value "$RUN_DIR/import.env" KIND), entries=$(receipt_value "$RUN_DIR/import.env" ENTRIES), imported $(receipt_value "$RUN_DIR/import.env" IMPORTED_AT))"
    else
        say "imported: none"
    fi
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
    "$NGINX_MARIADB_CIU" status --dir "$HERE" || say "ciu status could not report the live stack (no Docker daemon?)"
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
    configure-relax) cmd_configure_relax "$@" ;;
    up) cmd_up "$@" ;;
    status) cmd_status "$@" ;;
    --help|-h|help) usage_main ;;
    *) usage_main >&2; die "unknown subcommand '$command'" ;;
esac
