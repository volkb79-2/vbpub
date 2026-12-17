#!/bin/sh
# Shared helpers for the wp-aio one-shot hooks (POSIX sh, sourced, not run).
#
# `origin_host` and `rewrite_origin` live here so the WXR import
# (hooks/init_wordpress.sh) and the full-site archive restore
# (hooks/restore_wordpress.sh) use ONE cutover, not two bespoke ones. A copy of
# this pass drifted once already, and the bare-host pass re-matched its own
# output (`www.www.example.com`) until 700bcca19 fixed it; a second copy is
# exactly how that returns.
#
# The `configure` hook keeps its own variant: it takes the current-origin skip
# argument and counts REWRITE_TARGETS (origins targeted by the full passes),
# which neither of these callers needs.
#
# A sourcing script must define `fail` and set WP_AIO_CANONICAL_HOST first.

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
