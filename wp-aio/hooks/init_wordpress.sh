#!/bin/sh
# One-shot installer for CIU-249 mode `init`.
#
# This runs INSIDE the wp-cli container declared by ciu.compose.init.yml.j2
# (service wp-cli-init): it has the WordPress volume, the private network and
# the database environment, which is why the job is a Compose service and not a
# bare `docker run` (measured: a run without the network answers "Error
# establishing a database connection", and without --user 33:33 it cannot write
# the Debian-owned volume).
#
# The container is the ONLY place that can write the WordPress volume, so the
# idempotency probe, the install, the import and the URL rewrite all happen
# here. CIU-249 carve (a) DECLARES `repeat = "refuse"` but does not enforce it
# (carve (b) is a separate package), so `wp core is-installed` below is what
# makes a repeated `ciu up --mode init` a clean no-op -- WITHOUT an export. With
# one, a repeat refuses: a second import cannot happen on an installed site, and
# reporting `ok` with `IMPORTED=no` would tell an operator that their retry
# worked.
#
# The receipt is the postcondition: CIU verifies "the mode rendered and ran",
# never "the install succeeded". bootstrap.sh reads this file, so a failed step
# can never look like success.
set -eu

: "${WP_AIO_STATE_DIR:?WP_AIO_STATE_DIR must be set (the receipt directory)}"
: "${WP_AIO_CANONICAL_HOST:?WP_AIO_CANONICAL_HOST must be set}"
: "${WP_AIO_ADMIN_USER:?WP_AIO_ADMIN_USER must be set}"
: "${WP_AIO_ADMIN_PASSWORD:?WP_AIO_ADMIN_PASSWORD must be set (CIU admin secret)}"
: "${WP_AIO_ADMIN_EMAIL:?WP_AIO_ADMIN_EMAIL must be set}"
: "${WP_AIO_TITLE:?WP_AIO_TITLE must be set}"
: "${WP_AIO_DB_RETRIES:?WP_AIO_DB_RETRIES must be set}"
: "${WP_AIO_DB_INTERVAL:?WP_AIO_DB_INTERVAL must be set}"
WP_AIO_IMPORT_FILE="${WP_AIO_IMPORT_FILE:-}"

RECEIPT="$WP_AIO_STATE_DIR/init.receipt"
LOG="$WP_AIO_STATE_DIR/init.log"
INSTALLED="no"
IMPORTED="no"
step="start"

# Everything the job prints goes to the drop box as well as to `docker logs`,
# so bootstrap.sh can show it without reaching for the Docker CLI.
exec >"$LOG" 2>&1

receipt() {
	status=$1
	{
		printf 'MODE=init\n'
		printf 'STATUS=%s\n' "$status"
		printf 'STEP=%s\n' "$step"
		printf 'INSTALLED=%s\n' "$INSTALLED"
		printf 'IMPORTED=%s\n' "$IMPORTED"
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

# `rewrite_origin HOST` -> rewrite every stored reference to HOST.
#
# `wp search-replace` is a plain string replace over stored rows, so a pass that
# matches a BARE host re-matches the canonical a previous pass just wrote:
# old host `example.com` and canonical `www.example.com` turn
# `https://example.com` into `https://www.example.com` (scheme pass) and then
# into `https://www.www.example.com` (bare pass). The third pass is therefore
# PROTOCOL-RELATIVE: `//example.com` is not a substring of
# `https://www.example.com`, while it still catches the real remaining case
# (`src="//example.com/x"`).
#
# The plain-HTTP pass runs even when HOST already IS the canonical, because a
# stored `http://canonical` reference still has to become HTTPS; the other two
# passes are skipped then, since they would rewrite the canonical into itself.
rewrite_origin() {
	_host=$1
	if [ -z "$_host" ]; then
		return 0
	fi
	wp search-replace "http://$_host" "https://$WP_AIO_CANONICAL_HOST" \
		--all-tables --skip-columns=guid --report-changed-only ||
		fail "wp search-replace http://$_host failed"
	if [ "$_host" = "$WP_AIO_CANONICAL_HOST" ]; then
		return 0
	fi
	wp search-replace "https://$_host" "https://$WP_AIO_CANONICAL_HOST" \
		--all-tables --skip-columns=guid --report-changed-only ||
		fail "wp search-replace https://$_host failed"
	wp search-replace "//$_host" "//$WP_AIO_CANONICAL_HOST" \
		--all-tables --skip-columns=guid --report-changed-only ||
		fail "wp search-replace //$_host failed"
	return 0
}

# A WXR records its source site; those origins are what the imported body text
# actually points at, and no runtime trick can rewrite a stored absolute URL.
rewrite_export_origins() {
	for _tag in base_site_url base_blog_url; do
		_origin=$(sed -n "s|.*<wp:$_tag>\(.*\)</wp:$_tag>.*|\1|p" "$WP_AIO_IMPORT_FILE" | sed -n 1p)
		if [ -z "$_origin" ]; then
			continue
		fi
		_host=$(origin_host "$_origin")
		if [ -n "$_host" ]; then
			rewrite_origin "$_host"
		fi
	done
}

step="db-ready"
_attempt=0
until wp db check >/dev/null 2>&1; do
	_attempt=$((_attempt + 1))
	if [ "$_attempt" -ge "$WP_AIO_DB_RETRIES" ]; then
		fail "the database never accepted a connection after $_attempt attempts"
	fi
	sleep "$WP_AIO_DB_INTERVAL"
done

step="probe-installed"
if wp core is-installed >/dev/null 2>&1; then
	if [ -n "$WP_AIO_IMPORT_FILE" ]; then
		fail "the site is already installed and an export was supplied, so the
import was NOT performed: a second import needs a fresh volume (or a manual
'wp import' of the export into this site)"
	fi
	echo "already installed, nothing to do"
	receipt ok
	exit 0
fi

step="core-install"
wp core install \
	--url="https://$WP_AIO_CANONICAL_HOST" \
	--title="$WP_AIO_TITLE" \
	--admin_user="$WP_AIO_ADMIN_USER" \
	--admin_password="$WP_AIO_ADMIN_PASSWORD" \
	--admin_email="$WP_AIO_ADMIN_EMAIL" \
	--skip-email ||
	fail "wp core install failed"
INSTALLED="yes"
# The installer credential has now been used for its ONLY purpose. Every later
# `wp` call (importer install, import, search-replace, option update) works
# without it, and CIU's `expose_env` is NOT mode-scoped: the value is in this
# container's environment for the whole run and a stopped one-shot still shows
# it to `docker inspect` (see ciu.defaults.toml.j2 [wp_aio.secrets]).
unset WP_AIO_ADMIN_PASSWORD

if [ -n "$WP_AIO_IMPORT_FILE" ]; then
	step="probe-import-file"
	if [ ! -r "$WP_AIO_IMPORT_FILE" ]; then
		fail "the export is not readable inside the container: $WP_AIO_IMPORT_FILE (pass a path under the CIU root)"
	fi
	step="importer-install"
	# The importer is NOT bundled in the pinned cli image, so this needs the
	# network -- which is why the VERSION is pinned too: a floating install would
	# run whatever wordpress.org serves next inside a job that has egress. 0.9.7
	# is the version the acceptance run installed (live init.log). A site that
	# silently has no content looks exactly like success, which is why this
	# refuses instead of continuing.
	wp plugin install wordpress-importer --version=0.9.7 --activate ||
		fail "wordpress-importer could not be installed; the import was NOT performed"
	step="import"
	wp import "$WP_AIO_IMPORT_FILE" --authors=create ||
		fail "wp import failed; the site has no imported content"
	IMPORTED="yes"
	step="rewrite-urls"
	rewrite_export_origins
fi

step="canonical-options"
wp option update home "https://$WP_AIO_CANONICAL_HOST" >/dev/null ||
	fail "wp option update home failed"
wp option update siteurl "https://$WP_AIO_CANONICAL_HOST" >/dev/null ||
	fail "wp option update siteurl failed"

step="done"
receipt ok
echo "init finished: installed=$INSTALLED imported=$IMPORTED canonical=https://$WP_AIO_CANONICAL_HOST"
