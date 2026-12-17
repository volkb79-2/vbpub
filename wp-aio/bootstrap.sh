#!/usr/bin/env bash
# wp-aio bootstrap — the ONE wrapper over this stack's operational modes.
#
#   bootstrap.sh init [--export PATH]        install privately, import optionally
#   bootstrap.sh init --restore FILE [...]   restore a full-site .wpress archive
#   bootstrap.sh configure --domain D [...]  rewrite URLs, write the allowlist
#   bootstrap.sh up                          the steady state, domains included
#   bootstrap.sh status                      what is installed, configured, running
#
# `init` and `configure` are CIU-249 modes (`ciu up --mode ...`): they render an
# overlay with a one-shot job instead of the steady-state stack. This wrapper
# adds what CIU does not do — argument and file validation, waiting for the job,
# and its postcondition — because `repeat` is declared but not enforced by
# carve (a) and CIU verifies nothing about the install itself.
#
# Nothing here holds a domain, an export path or a credential: the domain set
# and receipts live under the checkout's ignored .ciu/, and the admin password
# is a CIU secret this script prints the PATH of, never the value.
set -euo pipefail

HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# RUN_DIR (the one-shot state directory) comes from bootstrap.env; it is
# overridable so a test can point it at a scratch tree instead of a live
# checkout's `.ciu` (a wrapper test must never delete or rewrite the state of a
# configured stack).
HELPER="$HERE/hooks/wordpress_urls.py"
ADMIN_CREDENTIAL="$HERE/.ciu/secrets/wp_aio/admin_password"

# shellcheck source=bootstrap.env
. "$HERE/bootstrap.env"
if [ -f "$HERE/bootstrap.env.local" ]; then
    # shellcheck source=/dev/null
    . "$HERE/bootstrap.env.local"
fi
: "${WP_AIO_CIU:?bootstrap.env must set WP_AIO_CIU (the ciu executable)}"
: "${WP_AIO_PYTHON:?bootstrap.env must set WP_AIO_PYTHON (the host interpreter)}"
: "${WP_AIO_INIT_TIMEOUT:?bootstrap.env must set WP_AIO_INIT_TIMEOUT}"
: "${WP_AIO_CONFIGURE_TIMEOUT:?bootstrap.env must set WP_AIO_CONFIGURE_TIMEOUT}"
: "${WP_AIO_POLL_INTERVAL:?bootstrap.env must set WP_AIO_POLL_INTERVAL}"
: "${WP_AIO_LOG_TAIL:?bootstrap.env must set WP_AIO_LOG_TAIL}"
: "${WP_AIO_RUN_DIR:?bootstrap.env must set WP_AIO_RUN_DIR (derived from the checkout)}"
: "${WP_AIO_RESTORE_SPACE_MARGIN:?bootstrap.env must set WP_AIO_RESTORE_SPACE_MARGIN}"
# The overlay renders these from the ciu process environment, so the one-shot
# receives the same value the wrapper validated -- not an unset name that CIU
# would render as an empty string.
export WP_AIO_RESTORE_SPACE_MARGIN
RUN_DIR=$WP_AIO_RUN_DIR

say() { printf 'wp-aio: %s\n' "$*"; }
die() { printf 'wp-aio: %s\n' "$*" >&2; exit 2; }

usage_main() {
    cat <<'EOF'
usage: bootstrap.sh <init|configure|up|status> [options]
       bootstrap.sh --help

  init       render CIU mode `init` (the stack published NOWHERE), install
             WordPress, optionally import a WXR export or restore a full-site
             archive, and wait for the job. One input, one contract: `--export`
             imports WXR content only; `--restore` imports a whole site.
             options: --export PATH          the WXR export to import
                      --restore FILE         an All-in-One WP Migration .wpress
                      --theme-from-package  take the theme from package.json
                                            (only with --restore; default off)
  configure  rewrite stored URLs to the canonical (first) domain and install
             the host-allowlist drop-in in CIU mode `configure` (still private),
             then publish the stack at the whole domain set with a normal `ciu
             up` once the job's receipt says ok.
             options: --domain HOST  required, repeatable (bare hostnames)
  up         the steady state, with the recorded domain set in the edge rule.
  status     what is installed, which domains are configured, what runs.

Every subcommand accepts --help. Configuration lives in bootstrap.env and the
ignored bootstrap.env.local beside it.
EOF
}

usage_init() {
    cat <<'EOF'
usage: bootstrap.sh init [--export PATH | --restore FILE] [--theme-from-package]

Installs WordPress privately: CIU mode `init` renders this stack with NO edge
label at all and without the public ingress network, so nothing is published
while the installer is open. Re-running is a clean no-op once the site is
installed, WITHOUT an input file (the hook probes `wp core is-installed`;
CIU-249's declared `repeat = "refuse"` is not enforced by carve (a)). WITH
`--export` or `--restore` it refuses when the site is already installed: a
second import cannot happen, so reviving a failed import needs a fresh volume
or a manual `wp db import`/`wp import`.

One input, one contract -- the two are refused together:

  --export PATH    an official WXR export (content only) to import. The site is
                   installed first and the export's posts are imported into it.
  --restore FILE   a full-site archive from All-in-One WP Migration (.wpress).
                   It carries the database, theme, plugins and uploads, so the
                   imported database is the site: nothing is installed first and
                   the archive's own users are the administrators. The file type
                   is detected by CONTENT (a .wpress begins with its
                   package.json record, a WXR begins with XML), never by its
                   extension; a mismatch is refused naming what was found.

  --theme-from-package  only with --restore. The dump's own `template`/
                   `stylesheet` are kept by DEFAULT and reported (measured: a
                   real archive ships the theme's files while its own options
                   say the theme is empty); with this flag the values named in
                   package.json are applied instead. Either way the receipt says
                   WHICH source was used (THEME_SOURCE).

Both file paths must live under this CIU root (imports/ is the ignored
placeholder for them), so the host Docker daemon can bind them.

On success the admin credential is reported as a PATH under .ciu/secrets/ for a
WXR/empty site; a full-site restore REPORTS that the archive's own users are the
administrators instead (the generated installer password is not used there),
because the value was never applied to that site.
EOF
}

usage_configure() {
    cat <<'EOF'
usage: bootstrap.sh configure --domain HOST [--domain HOST ...]

Rewrites stored URLs (home/siteurl and absolute URLs inside post bodies) to the
canonical domain — the FIRST --domain — and installs a mu-plugin drop-in that
derives WP_HOME/WP_SITEURL per request for every supplied domain only. The stack
is then published at the whole set: the edge router rule covers all of them.

WARNING: the published set becomes exactly this --domain set. The stack's own
default host (`wp-aio.<PUBLIC_FQDN>`) stops routing while a set is configured;
it is published again only by a `configure` whose set includes it. Keep the
host that works today in --domain until the new name resolves (a domain whose
DNS does not reach the edge has no certificate and answers nothing), and put
the host you want stored URLs rewritten to first.

Both mechanisms exist because neither replaces the other: search-replace fixes
data already stored, and the drop-in is what lets one database serve several
domains with correct absolute URLs. A Host outside the allowlist keeps the
canonical URLs it already had (Host-injection guard).

Repeatable: a repeat re-runs the same string-replace passes over the set
(`--report-changed-only` makes a pass that matches nothing visible as "0
rows"), and it also rewrites stored links to any domain that the PREVIOUS
configure applied and this one drops, so a removed domain does not leave pages
pointing at a host that no longer routes.

`init` must have succeeded first: configure refuses when the last init receipt
is missing or not `ok`. The mode render itself publishes nothing -- it is a
rewrite with a postcondition -- and the publishing `ciu up` runs only after the
configure job has written an ok receipt, so a failed cutover leaves the site
private instead of serving a half-rewritten database.

The applied set is recorded (`domains.env`, with `APPLIED_AT`) only AFTER the
job's receipt says ok. A failed configure therefore records nothing: `status`
keeps reporting the previous set as NOT applied and `up` refuses to publish
while the last configure receipt is not ok.
EOF
}

usage_up() {
    cat <<'EOF'
usage: bootstrap.sh up

Runs `ciu up` with the domain set recorded by the last successful `configure`,
so a plain re-up keeps every published domain in the edge router rule. Uses no
recorded set when `configure` has never run (the stack's own default host only).
Refuses when a set is recorded but the last configure receipt is not `ok`: a
cutover that did not prove itself must not be published by a plain re-up
(run `bootstrap.sh configure` again instead).
EOF
}

usage_status() {
    cat <<'EOF'
usage: bootstrap.sh status

Read-only report: the checkout and state paths, the configured domain set with
the URL the drop-in derives for each host (claimed only when the last configure
receipt is `ok`), the last init/configure receipts, the admin credential PATH,
and `ciu status` for live container state.
EOF
}

# The one-shot jobs run as UID 33 and cannot own a host-owned file, so this
# directory is the single place they may write. It holds receipts, container
# logs and the generated drop-in -- no credential -- and the sticky bit stops
# one container replacing another's file. Its parent lives in the ignored
# `.ciu/` tree that holds the secrets, so it is never world-readable.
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

# `receipt_field FILE KEY` -> the value, or empty when the receipt does not
# exist. Calling `receipt_value` on a missing file makes `sed` fail, and under
# `set -e` that aborts the script, so every optional lookup goes through this.
receipt_field() { # <file> <key>
    if [ -f "$1" ]; then
        receipt_value "$1" "$2"
    fi
}

# `file_kind PATH` -> wpress | wxr | empty | unknown.
#
# `--restore` must not trust an extension: a `.wpress` archive begins with its
# own `package.json` record at offset 0, while a WXR begins with XML. The
# refusal names what was actually found.
file_kind() {
    local first
    first=$(head -c 64 -- "$1" 2>/dev/null | tr -d '\000' | sed 's/^[[:space:]]*//')
    case $first in
        '') printf 'empty' ;;
        package.json*) printf 'wpress' ;;
        '<?xml'*|'<rss'*|'<!DOCTYPE'*|'<!--'*|'<wp'*) printf 'wxr' ;;
        *) printf 'unknown' ;;
    esac
}

# `init_detail RECEIPT` -> what the init run DID, from the receipt.
#
# "step=done" alone does not tell an operator whether the site was installed,
# whether a WXR was imported, or whether a full-site archive was restored --
# nor, for a restore, which theme decision was taken. The restore fields are
# printed only when the receipt says a full-site archive produced the site.
init_detail() { # <receipt>
    local path=$1 detail
    detail="step=$(receipt_value "$path" STEP) mode=$(receipt_value "$path" MODE) installed=$(receipt_value "$path" INSTALLED) imported=$(receipt_value "$path" IMPORTED)"
    if [ "$(receipt_value "$path" RESTORED)" = "yes" ]; then
        detail="$detail restored=$(receipt_value "$path" RESTORED) restore_type=$(receipt_value "$path" RESTORE_TYPE) theme=$(receipt_value "$path" THEME) theme_source=$(receipt_value "$path" THEME_SOURCE) plugins=$(receipt_value "$path" PLUGINS) tables=$(receipt_value "$path" TABLES) admin=$(receipt_value "$path" ADMIN) permalinks=$(receipt_value "$path" PERMALINKS)"
    fi
    printf '%s' "$detail"
}

show_job_log() { # <mode>
    if [ -f "$RUN_DIR/$1.log" ]; then
        say "last $WP_AIO_LOG_TAIL lines of $RUN_DIR/$1.log:"
        tail -n "$WP_AIO_LOG_TAIL" "$RUN_DIR/$1.log" >&2 || true
    fi
}

run_mode() { # <mode> <timeout-seconds>
    local mode=$1 timeout=$2 receipt="$RUN_DIR/$1.receipt" ciu_log="$RUN_DIR/$1.ciu.log" rc=0 waited=0 status step detail
    ensure_state_dir
    # A stale receipt from an earlier run must never stand in for this one.
    rm -f "$receipt"
    say "rendering CIU mode '$mode'"
    "$WP_AIO_CIU" up --mode "$mode" 2>&1 | tee "$ciu_log" || rc=${PIPESTATUS[0]}
    if [ "$rc" -ne 0 ]; then
        die "ciu up --mode $mode failed with exit $rc; see $ciu_log"
    fi
    if ! grep -q "merged ciu.compose.$mode.yml.j2" "$ciu_log"; then
        die "mode '$mode' merged no overlay: this stack carries no ciu.compose.$mode.yml.j2, so CIU kept the base render and the one-shot never ran (CIU announces this on stdout; see $ciu_log)"
    fi
    say "waiting up to ${timeout}s for the $mode one-shot receipt"
    until [ -f "$receipt" ]; do
        if [ "$waited" -ge "$timeout" ]; then
            show_job_log "$mode"
            die "the $mode one-shot wrote no receipt within ${timeout}s; inspect its container and $ciu_log"
        fi
        sleep "$WP_AIO_POLL_INTERVAL"
        waited=$((waited + WP_AIO_POLL_INTERVAL))
    done
    status=$(receipt_value "$receipt" STATUS)
    step=$(receipt_value "$receipt" STEP)
    if [ "$status" != "ok" ]; then
        show_job_log "$mode"
        die "$mode failed at step '$step'"
    fi
    # What the run DID, from the receipt: "step=done" alone does not tell an
    # operator whether the site was installed or whether the export was imported
    # (`init --export` can no longer report ok without importing, but a reader
    # still needs to see which of the two happened).
    detail="step=$step mode=$(receipt_value "$receipt" MODE)"
    case "$(receipt_value "$receipt" MODE)" in
        init) detail=$(init_detail "$receipt") ;;
    esac
    say "$mode ok ($detail receipt: $receipt)"
}

# `admin_note RECEIPT` -> whose administrators this site has.
#
# A restored site keeps the ARCHIVE's own users, so the CIU-generated installer
# password was never applied to it: reporting that PATH as a credential would be
# a false claim (the check's message has to match what the code compared).
admin_note() { # [receipt]
    if [ -n "${1:-}" ] && [ -f "$1" ] && [ "$(receipt_value "$1" ADMIN)" = "archive" ]; then
        say "admin: the archive's own users (this site was RESTORED; the generated installer password was not applied to it, so no credential is reported here)"
    else
        print_admin_credential
    fi
}

print_admin_credential() {
    if [ -f "$ADMIN_CREDENTIAL" ]; then
        say "admin credential: $ADMIN_CREDENTIAL ($(stat -c %a "$ADMIN_CREDENTIAL" 2>/dev/null || echo 'mode unknown'))"
        say "read it as the checkout owner; this wrapper never prints the value"
    else
        say "WARNING: no admin credential at $ADMIN_CREDENTIAL — CIU materializes it at 'ciu up', so check 'ciu secrets'"
    fi
}

cmd_init() {
    local export_path="" restore_path="" host_path kind theme_from_package=no
    while [ "$#" -gt 0 ]; do
        case $1 in
            --export) [ "$#" -ge 2 ] || die "init: --export needs a path"; export_path=$2; shift 2 ;;
            --export=*) export_path=${1#*=}; shift ;;
            --restore) [ "$#" -ge 2 ] || die "init: --restore needs a path"; restore_path=$2; shift 2 ;;
            --restore=*) restore_path=${1#*=}; shift ;;
            --theme-from-package) theme_from_package=yes; shift ;;
            --help|-h) usage_init; return 0 ;;
            *) die "init: unknown argument '$1' (see 'bootstrap.sh init --help')" ;;
        esac
    done
    if [ -n "$export_path" ] && [ -n "$restore_path" ]; then
        die "init: --export and --restore are two different contracts (WXR content only vs a whole site), so exactly one input is allowed"
    fi
    if [ "$theme_from_package" = "yes" ] && [ -z "$restore_path" ]; then
        die "init: --theme-from-package only means something with --restore (a WXR carries no theme at all)"
    fi
    # One input at most, and never one inherited from the caller's environment:
    # a stale WP_AIO_RESTORE_PATH would otherwise restore over this run.
    # `init` also owns the canonical host it writes (the stack's default host);
    # an ambient WP_AIO_CANONICAL_HOST must not become init's target.
    export WP_AIO_EXPORT_PATH=""
    export WP_AIO_RESTORE_PATH=""
    export WP_AIO_CANONICAL_HOST=""
    if [ "$theme_from_package" = "yes" ]; then
        export WP_AIO_THEME_FROM_PACKAGE=1
    else
        export WP_AIO_THEME_FROM_PACKAGE=0
    fi
    if [ -n "$export_path" ]; then
        [ -f "$export_path" ] || die "export file does not exist: $export_path"
        host_path=$(realpath "$export_path")
        case $host_path in
            "$HERE"/*) ;;
            *) die "export must live under the CIU root $HERE (e.g. $HERE/imports/) so the host Docker daemon can bind it; got $host_path" ;;
        esac
        export WP_AIO_EXPORT_PATH="$host_path"
    fi
    if [ -n "$restore_path" ]; then
        [ -f "$restore_path" ] || die "restore archive does not exist: $restore_path"
        host_path=$(realpath "$restore_path")
        case $host_path in
            "$HERE"/*) ;;
            *) die "restore archive must live under the CIU root $HERE (e.g. $HERE/imports/) so the host Docker daemon can bind it; got $host_path" ;;
        esac
        kind=$(file_kind "$host_path")
        case $kind in
            wpress) ;;
            wxr) die "init --restore was given a WXR/XML export: $host_path begins with XML. A WXR is content only -- no theme, no options, no uploads -- so it cannot configure this stack like the original site; use '--export' for it, or an All-in-One WP Migration .wpress archive for a full-site restore" ;;
            empty) die "init --restore was given an empty file: $host_path" ;;
            *) die "init --restore expects a full-site .wpress archive (its first record is 'package.json'), but $host_path begins with something else" ;;
        esac
        export WP_AIO_RESTORE_PATH="$host_path"
    fi
    # init publishes nothing: no extra host may enter the edge rule.
    export WP_AIO_PUBLIC_HOSTS=""
    run_mode init "$WP_AIO_INIT_TIMEOUT"
    admin_note "$RUN_DIR/init.receipt"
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
    # 1. Argument validation first, and off the disk: a bad domain is the
    #    operator's typo and must be refused before any state is written or
    #    anything starts, without leaving a half-configured stack behind.
    # `--hosts=...`: a value such as `-bad.example` must reach argparse as a
    # value, never be read as an option.
    if ! rendered=$("$WP_AIO_PYTHON" "$HELPER" --hosts="$joined" --show 2>&1); then
        die "configure refused the domain set: $rendered"
    fi
    canonical=$(printf '%s\n' "$rendered" | sed -n 's/^canonical: //p')
    hosts=$(printf '%s\n' "$rendered" | sed -n 's/^hosts: //p')
    [ -n "$canonical" ] || die "could not determine the canonical domain from: $rendered"
    # 2. `init`'s postcondition gates this mode: configuring an uninstalled site
    #    rewrites nothing, and configuring a site whose install failed would
    #    publish the result. A `STATUS=failed` receipt is not evidence either --
    #    the hook writes it before exiting non-zero.
    if [ ! -f "$RUN_DIR/init.receipt" ]; then
        die "configure: no init receipt at $RUN_DIR/init.receipt; run 'bootstrap.sh init' first"
    fi
    init_status=$(receipt_value "$RUN_DIR/init.receipt" STATUS)
    if [ "$init_status" != "ok" ]; then
        die "configure: the last init did not succeed (STATUS=$init_status at step '$(receipt_value "$RUN_DIR/init.receipt" STEP)'); run 'bootstrap.sh init' first"
    fi
    # 3. Only now is state written and the one-shot allowed to run. The drop-in
    #    SOURCE must exist before the job starts (the job copies it into the
    #    volume), but the APPLIED set is a POSTCONDITION: it is recorded only
    #    after the job's receipt says ok, so a failed configure cannot leave a
    #    state that `status` calls "published" and `up` publishes.
    ensure_state_dir
    "$WP_AIO_PYTHON" "$HELPER" --hosts="$joined" --write-mu-plugin "$RUN_DIR/wp-aio-urls.php" >/dev/null ||
        die "could not write the allowlist drop-in to $RUN_DIR/wp-aio-urls.php"
    export WP_AIO_DOMAINS="$hosts"
    export WP_AIO_CANONICAL_HOST="$canonical"
    export WP_AIO_PUBLIC_HOSTS="$hosts"
    # The set the PREVIOUS successful configure applied: without it the job can
    # only rewrite the current origin and the new set, so a domain DROPPED from
    # the set keeps its stored links to a host that stops routing. Empty on a
    # first configure, and never inherited from the caller's environment.
    export WP_AIO_PREVIOUS_HOSTS=""
    if [ -f "$RUN_DIR/domains.env" ]; then
        WP_AIO_PREVIOUS_HOSTS=$(receipt_value "$RUN_DIR/domains.env" HOSTS)
    fi
    run_mode configure "$WP_AIO_CONFIGURE_TIMEOUT"
    # The job's postcondition now holds for this set: record it as APPLIED. 0600
    # in the ignored .ciu/ tree, and a whole-file rename so a reader never sees
    # half a record.
    ( umask 077 && printf 'CANONICAL=%s\nHOSTS=%s\nAPPLIED_AT=%s\n' \
        "$canonical" "$hosts" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$RUN_DIR/domains.env.tmp" ) ||
        die "could not write $RUN_DIR/domains.env"
    mv "$RUN_DIR/domains.env.tmp" "$RUN_DIR/domains.env"
    # Publication is a separate, deliberate step: the mode render is private, so
    # the site answers nothing until the cutover has proved itself here.
    say "publishing at: $hosts (canonical: $canonical)"
    "$WP_AIO_CIU" up ||
        die "the publish step ('ciu up') failed; the cutover ran, but the site is still private"
    say "published at: $hosts (canonical: $canonical)"
}

cmd_up() {
    local hosts configure_status
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h) usage_up; return 0 ;;
            *) die "up: unknown argument '$1' (see 'bootstrap.sh up --help')" ;;
        esac
    done
    if [ -f "$RUN_DIR/domains.env" ]; then
        # The record is evidence only together with the receipt that produced
        # it: `configure` deletes the receipt before every run, so a recorded
        # set whose receipt is not `ok` belongs to a cutover that did not
        # prove itself (its job may have half-rewritten the database).
        configure_status=$(receipt_field "$RUN_DIR/configure.receipt" STATUS)
        if [ "$configure_status" != "ok" ]; then
            die "up: a domain set is recorded but the last configure receipt is '${configure_status:-missing}', not ok; refusing to publish a set whose cutover did not succeed (run 'bootstrap.sh configure' again)"
        fi
        hosts=$(receipt_value "$RUN_DIR/domains.env" HOSTS)
        export WP_AIO_PUBLIC_HOSTS="$hosts"
        say "up with configured domains: ${hosts:-none}"
    else
        export WP_AIO_PUBLIC_HOSTS=""
        say "up with no configured domain set (configure has not run here)"
    fi
    "$WP_AIO_CIU" up
}

cmd_status() {
    local f status step canonical hosts url detail configure_status
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h) usage_status; return 0 ;;
            *) die "status: unknown argument '$1' (see 'bootstrap.sh status --help')" ;;
        esac
    done
    say "checkout: $HERE"
    say "state:    $RUN_DIR"
    if [ -f "$RUN_DIR/domains.env" ]; then
        configure_status=$(receipt_field "$RUN_DIR/configure.receipt" STATUS)
        if [ "$configure_status" = "ok" ]; then
            canonical=$(receipt_value "$RUN_DIR/domains.env" CANONICAL)
            hosts=$(receipt_value "$RUN_DIR/domains.env" HOSTS)
            say "configured canonical: $canonical"
            say "published domains:    $hosts (applied $(receipt_value "$RUN_DIR/domains.env" APPLIED_AT))"
            for url in $hosts; do
                say "  request Host $url -> $("$WP_AIO_PYTHON" "$HELPER" --hosts="$hosts" --show | sed -n "s|^url $url: ||p")"
            done
        else
            # A recorded set proves nothing without its receipt; do not let the
            # output claim a state that the failed cutover never applied.
            say "configured domains:   NONE (a set is recorded at $RUN_DIR/domains.env, but the last configure receipt is '${configure_status:-missing}', not ok: run 'bootstrap.sh configure' again)"
        fi
    else
        say "configured domains:   none (configure has not run here)"
    fi
    for f in init configure; do
        if [ -f "$RUN_DIR/$f.receipt" ]; then
            status=$(receipt_value "$RUN_DIR/$f.receipt" STATUS)
            step=$(receipt_value "$RUN_DIR/$f.receipt" STEP)
            detail="step=$step mode=$(receipt_value "$RUN_DIR/$f.receipt" MODE)"
            case $f in
                init) detail=$(init_detail "$RUN_DIR/$f.receipt") ;;
            esac
            say "last $f: $status, $detail, finished $(receipt_value "$RUN_DIR/$f.receipt" FINISHED_AT)"
        else
            say "last $f: never ran here"
        fi
    done
    admin_note "$RUN_DIR/init.receipt"
    say "live stack state (ciu status):"
    "$WP_AIO_CIU" status || say "ciu status could not report the live stack (no Docker daemon?)"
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
