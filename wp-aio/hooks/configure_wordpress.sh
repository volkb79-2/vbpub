#!/bin/sh
# One-shot URL cutover for CIU-249 mode `configure`.
#
# Runs INSIDE the wp-cli container declared by ciu.compose.configure.yml.j2
# (service wp-cli-configure). It owns two of the three URL mechanisms this
# stack needs (docs/DESIGN-GUIDE.md "Why two URL mechanisms coexist"):
#
#   1. `wp search-replace` rewrites STORED data (home/siteurl and absolute URLs
#      inside post bodies) to the canonical domain. No runtime trick can fix a
#      `http://old-host/...` link stored in a post.
#   2. The host-allowlist drop-in (generated host-side by
#      hooks/wordpress_urls.py) derives WP_HOME/WP_SITEURL per request for every
#      supplied domain, so one database serves all of them with correct absolute
#      URLs. Stored `home`/`siteurl` stay canonical: the drop-in refuses any
#      Host outside the allowlist, so a forged Host cannot poison emitted URLs.
#
# Repeatable: rewriting is skipped once the stored origin already IS the
# canonical domain, and the drop-in is copied byte-identically when the domain
# set has not changed.
set -eu

: "${WP_AIO_STATE_DIR:?WP_AIO_STATE_DIR must be set (the receipt directory)}"
: "${WP_AIO_CANONICAL_HOST:?WP_AIO_CANONICAL_HOST must be set}"
: "${WP_AIO_MU_PLUGIN_SOURCE:?WP_AIO_MU_PLUGIN_SOURCE must be set}"
WP_AIO_DOMAINS="${WP_AIO_DOMAINS:-}"
# The set the PREVIOUS successful configure applied, if any. The overlay always
# renders this key (empty on the first configure), so an empty value means "no
# previous record" -- a fact, not a missing default.
WP_AIO_PREVIOUS_HOSTS="${WP_AIO_PREVIOUS_HOSTS:-}"
WP_AIO_WP_ROOT="${WP_AIO_WP_ROOT:-/var/www/html}"

RECEIPT="$WP_AIO_STATE_DIR/configure.receipt"
LOG="$WP_AIO_STATE_DIR/configure.log"
# How many origins this run TARGETED with the full (scheme + protocol-relative)
# rewrite. It is not a changed-row count: `wp search-replace` is not asked for a
# total here, and an origin whose rows already say the canonical still counts as
# targeted.
REWRITE_TARGETS=0
step="domain-set"

exec >"$LOG" 2>&1

receipt() {
	status=$1
	{
		printf 'MODE=configure\n'
		printf 'STATUS=%s\n' "$status"
		printf 'STEP=%s\n' "$step"
		printf 'REWRITE_TARGETS=%s\n' "$REWRITE_TARGETS"
		printf 'DOMAINS=%s\n' "$WP_AIO_DOMAINS"
		printf 'CANONICAL=%s\n' "$WP_AIO_CANONICAL_HOST"
		printf 'FINISHED_AT=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
	} >"$RECEIPT.tmp"
	mv "$RECEIPT.tmp" "$RECEIPT"
}

fail() {
	printf 'FAILED at step %s: %s\n' "$step" "$*" >&2
	receipt failed
	exit 1
}

# `origin_host ORIGIN` -> host[:port] without scheme, path or trailing slash.
origin_host() {
	_value=${1#*://}
	printf '%s' "${_value%%/*}"
}

# `rewrite_origin HOST [CURRENT_HOST]`: rewrite stored references to HOST.
#
# `wp search-replace` is a plain string replace over stored rows, so a pass that
# matches a BARE host re-matches the canonical a previous pass just wrote (old
# host `example.com`, canonical `www.example.com` -> `https://www.www.example.com`).
# The third pass is therefore PROTOCOL-RELATIVE: `//example.com` is not a
# substring of `https://www.example.com`, while it still catches the real
# remaining case (`src="//example.com/x"`).
#
# The plain-HTTP pass always runs, including when HOST already IS the canonical
# (a stored `http://canonical` reference is still stale) and when HOST is the
# current origin whose full rewrite just ran (it is a no-op by then). The other
# two passes are skipped for those hosts, since they would rewrite the
# canonical into itself.
rewrite_origin() {
	_host=$1
	_skip=${2:-}
	if [ -z "$_host" ]; then
		return 0
	fi
	wp search-replace "http://$_host" "https://$WP_AIO_CANONICAL_HOST" \
		--all-tables --skip-columns=guid --report-changed-only ||
		fail "wp search-replace http://$_host failed"
	if [ "$_host" = "$WP_AIO_CANONICAL_HOST" ] || [ "$_host" = "$_skip" ]; then
		return 0
	fi
	wp search-replace "https://$_host" "https://$WP_AIO_CANONICAL_HOST" \
		--all-tables --skip-columns=guid --report-changed-only ||
		fail "wp search-replace https://$_host failed"
	wp search-replace "//$_host" "//$WP_AIO_CANONICAL_HOST" \
		--all-tables --skip-columns=guid --report-changed-only ||
		fail "wp search-replace //$_host failed"
	REWRITE_TARGETS=$((REWRITE_TARGETS + 1))
	return 0
}

set -- $WP_AIO_DOMAINS
if [ "$#" -lt 1 ]; then
	fail "no domain set was supplied; run: bootstrap.sh configure --domain <host>"
fi

step="probe-installed"
wp core is-installed >/dev/null 2>&1 ||
	fail "the site is not installed; run 'bootstrap.sh init' before 'configure'"

step="probe-drop-in"
if [ ! -r "$WP_AIO_MU_PLUGIN_SOURCE" ]; then
	fail "the generated drop-in is missing: $WP_AIO_MU_PLUGIN_SOURCE (run bootstrap.sh configure, not ciu up --mode configure)"
fi

step="read-current-urls"
_home=$(wp option get home) || fail "wp option get home failed"
_siteurl=$(wp option get siteurl) || fail "wp option get siteurl failed"
_current=$(origin_host "$_home")
if [ -z "$_current" ]; then
	_current=$(origin_host "$_siteurl")
fi
if [ -z "$_current" ]; then
	fail "cannot read the stored site origin (home=$_home siteurl=$_siteurl)"
fi
echo "stored origin: $_current -> canonical: $WP_AIO_CANONICAL_HOST"

step="search-replace-origin"
rewrite_origin "$_current"

step="search-replace-domains"
for _domain in "$@"; do
	rewrite_origin "$_domain" "$_current"
done

# A domain DROPPED from the set left its stored links pointing at a host that
# stops routing, while the receipt said ok. The previous applied set is what
# this run has to clean up: every host in it that is NOT in the new set is
# rewritten to the new canonical like any other stale origin. Hosts kept in the
# new set are already covered above, so a repeat of the same set targets nothing
# extra here.
step="search-replace-previous"
for _previous in $WP_AIO_PREVIOUS_HOSTS; do
	_kept=no
	for _domain in "$@"; do
		if [ "$_previous" = "$_domain" ]; then
			_kept=yes
		fi
	done
	if [ "$_kept" = "yes" ]; then
		continue
	fi
	rewrite_origin "$_previous" "$_current"
done

step="install-drop-in"
mkdir -p "$WP_AIO_WP_ROOT/wp-content/mu-plugins"
cp "$WP_AIO_MU_PLUGIN_SOURCE" "$WP_AIO_WP_ROOT/wp-content/mu-plugins/wp-aio-urls.php" ||
	fail "could not install the drop-in into $WP_AIO_WP_ROOT/wp-content/mu-plugins"

step="canonical-options"
wp option update home "https://$WP_AIO_CANONICAL_HOST" >/dev/null ||
	fail "wp option update home failed"
wp option update siteurl "https://$WP_AIO_CANONICAL_HOST" >/dev/null ||
	fail "wp option update siteurl failed"

step="done"
receipt ok
echo "configure finished: canonical=https://$WP_AIO_CANONICAL_HOST rewrite_targets=$REWRITE_TARGETS domains=$WP_AIO_DOMAINS"
