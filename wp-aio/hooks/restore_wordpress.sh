#!/bin/sh
# One-shot FULL-SITE restore from an All-in-One WP Migration archive (`.wpress`).
#
# `init --restore FILE` runs CIU mode `init` exactly as an empty install does;
# hooks/init_wordpress.sh dispatches here when WP_AIO_RESTORE_FILE is set. It is
# a DIFFERENT contract from `--export`: a WXR is content only (no options, no
# theme, no uploads), while this archive carries the database, the theme PHP,
# the plugins and the uploads. That is why the imported database supplies the
# site: there is no `wp core install` here, and the archive's own users are the
# administrators (the CIU-generated installer password is never used on a
# restored site).
#
# FORMAT — MEASURED on the real producer; do not "correct" it from the widely
# cited 437-byte header, which mis-walks this archive (it desynchronises after
# the first record and every file looks like `index.php`):
#
#   offset  len   field
#   0       255   name   file name ONLY, no path           (`style.css`)
#   255      14   size   ASCII decimal, NUL-padded          (`18921`)
#   269      10   mtime  ASCII decimal, NUL-padded           (`1793297226`)
#   279       2   zero   (measured gap; absolute offsets, not field sums, are
#                        what walk this archive: 255+14+10 sums to 279)
#   281    4079   path   directory relative to wp-content    (`themes/clean/css`)
#   4360      9   zero
#   4369      8   CRC32 hex                                  (`fb11104a`)
#   4377   size   payload, raw bytes
#
# The path field is MANDATORY: without it the archive appears to hold
# `index.php` 72 times, because names alone are not unique. The destination is
# `<wp-content>/<path>/<name>`. `package.json` (the first record) and
# `./database.sql` are archive metadata, not content: they are captured, not
# unpacked. The archive ends with one more 4377-byte block whose name is empty
# and whose size field is the archive's own length (measured: 1,791 records, the
# last `database.sql`, then that trailer at offset 85,530,907 of an
# 85,535,284-byte file).
#
# The reader is POSIX sh + `tail -c`/`head -c`, not PHP: the gate (tester-unified)
# carries no PHP, so a PHP-only reader would have an oracle that can never run.
#
# The receipt is the postcondition (CIU verifies "the mode rendered and ran",
# never "the site was restored"), exactly as for the installer.
set -eu

# Nothing in this path uses the installer credential, so it does not stay in the
# environment of a job that can be inspected afterwards.
unset WP_AIO_ADMIN_PASSWORD

: "${WP_AIO_STATE_DIR:?WP_AIO_STATE_DIR must be set (the receipt directory)}"
: "${WP_AIO_CANONICAL_HOST:?WP_AIO_CANONICAL_HOST must be set}"
: "${WP_AIO_RESTORE_FILE:?WP_AIO_RESTORE_FILE must be set (the archive to restore)}"
: "${WP_AIO_WP_ROOT:?WP_AIO_WP_ROOT must be set (the WordPress volume)}"
: "${WP_AIO_THEME_FROM_PACKAGE:?WP_AIO_THEME_FROM_PACKAGE must be set (0 or 1)}"
: "${WP_AIO_RESTORE_SPACE_MARGIN:?WP_AIO_RESTORE_SPACE_MARGIN must be set (percent headroom)}"
: "${WP_AIO_DB_RETRIES:?WP_AIO_DB_RETRIES must be set}"
: "${WP_AIO_DB_INTERVAL:?WP_AIO_DB_INTERVAL must be set}"

ARCHIVE=$WP_AIO_RESTORE_FILE
CONTENT="$WP_AIO_WP_ROOT/wp-content"
PACKAGE="$WP_AIO_STATE_DIR/restore.package.json"
DATABASE="$WP_AIO_STATE_DIR/restore.database.sql"

RECEIPT="$WP_AIO_STATE_DIR/init.receipt"
LOG="$WP_AIO_STATE_DIR/init.log"
INSTALLED="no"
IMPORTED="no"
RESTORED="no"
RESTORE_TYPE=""
THEME=""
THEME_SOURCE=""
PLUGINS="0"
TABLES="0"
ADMIN=""
PERMALINKS=""
step="start"

exec >"$LOG" 2>&1

receipt() {
	status=$1
	{
		printf 'MODE=init\n'
		printf 'STATUS=%s\n' "$status"
		printf 'STEP=%s\n' "$step"
		printf 'INSTALLED=%s\n' "$INSTALLED"
		printf 'IMPORTED=%s\n' "$IMPORTED"
		printf 'RESTORED=%s\n' "$RESTORED"
		printf 'RESTORE_TYPE=%s\n' "$RESTORE_TYPE"
		printf 'THEME=%s\n' "$THEME"
		printf 'THEME_SOURCE=%s\n' "$THEME_SOURCE"
		printf 'PLUGINS=%s\n' "$PLUGINS"
		printf 'TABLES=%s\n' "$TABLES"
		printf 'ADMIN=%s\n' "$ADMIN"
		printf 'PERMALINKS=%s\n' "$PERMALINKS"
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

. "$(dirname -- "$0")/wp_aio_common.sh"

# `at OFFSET LENGTH` -> those raw bytes of the archive. `tail -c +N` seeks on a
# regular file, so the 1.5 MB dump and the 85 MB archive read in one pass each.
at() {
	tail -c "+$(( $1 + 1 ))" "$ARCHIVE" | head -c "$2"
}

# `field OFFSET LENGTH` -> the ASCII value of a fixed-width header field.
#
# The producer pads with NULs, so only NULs (and trailing line noise) are
# removed: a name may legitimately contain a space (`my logo.png`), and a
# blanket `tr -d ' '` would rename it.
field() {
	at "$1" "$2" | tr -d '\000' | sed 's/[[:space:]]*$//'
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

step="probe-archive"
[ -r "$ARCHIVE" ] || fail "the restore archive is not readable inside the container: $ARCHIVE (pass a path under the CIU root)"
_first=$(field 0 255)
if [ "$_first" != "package.json" ]; then
	fail "this file is not a full-site .wpress archive: its first record is '$_first', not 'package.json'. A WXR export is content only -- restore it with --export instead"
fi
RESTORE_TYPE=wpress

# A restore imports a whole database over the site: it can only run on a fresh
# volume, exactly as a second WXR import cannot run on an installed site.
step="probe-installed"
if wp core is-installed >/dev/null 2>&1; then
	fail "the site is already installed and a full-site archive was supplied, so the
restore was NOT performed: a second import cannot happen on an installed site.
Re-run 'bootstrap.sh init --restore FILE' with a fresh volume (or import the
archive's database manually with 'wp db import')"
fi

# Contract: refuse below a margin rather than half-write a site. The archive's
# own size bounds the unpacked bytes (it is every payload plus the headers), and
# the margin is a whole percentage of it, configured in bootstrap.env.
step="space-check"
case $WP_AIO_RESTORE_SPACE_MARGIN in
	''|*[!0-9]*) fail "WP_AIO_RESTORE_SPACE_MARGIN must be a whole number of percent (got '$WP_AIO_RESTORE_SPACE_MARGIN')" ;;
esac
_archive_bytes=$(stat -c %s "$ARCHIVE")
_free_kb=$(df -P -k "$WP_AIO_WP_ROOT" | awk 'NR==2 {print $4}')
[ -n "$_free_kb" ] || fail "could not read the free space of $WP_AIO_WP_ROOT"
_need_kb=$(awk -v bytes="$_archive_bytes" -v margin="$WP_AIO_RESTORE_SPACE_MARGIN" \
	'BEGIN { printf "%d", (bytes * (100 + margin)) / 100 / 1024 }')
if [ "$_free_kb" -lt "$_need_kb" ]; then
	fail "not enough free space under $WP_AIO_WP_ROOT: ${_free_kb} KiB available, ${_need_kb} KiB required (${_archive_bytes} bytes of archive plus ${WP_AIO_RESTORE_SPACE_MARGIN}% headroom). Nothing was unpacked"
fi

# Walk the records. Every header is 4377 bytes; the name field decides which
# record we are looking at, and the path field is what keeps same-named files
# from different directories apart.
step="unpack"
_count=0
_off=0
_total=$(stat -c %s "$ARCHIVE")
_pkg_seen=no
_db_seen=no
mkdir -p "$CONTENT"
while :; do
	if [ $((_off + 4377)) -gt "$_total" ]; then
		break
	fi
	_name=$(field "$_off" 255)
	_size=$(field $((_off + 255)) 14)
	_path=$(field $((_off + 281)) 4079)
	case $_size in
		''|*[!0-9]*) fail "unreadable record header at offset $_off: size field is '$_size'" ;;
	esac
	# The trailer: one more header block whose name is empty. Everything before
	# it has already been unpacked.
	if [ -z "$_name" ]; then
		break
	fi
	if [ $((_off + 4377 + _size)) -gt "$_total" ]; then
		fail "record '$_name' claims $_size bytes but the archive ends before them"
	fi
	case $_name in
		*/*) fail "record name '$_name' carries a path; the header's name field is a file name only" ;;
		*..*) fail "record name '$_name' escapes the destination" ;;
	esac
	case $_path in
		''|.) _rel="" ;;
		/*) fail "record '$_name' has an absolute path '$_path'; paths are relative to wp-content" ;;
		*..*) fail "record '$_name' has a path that escapes wp-content: '$_path'" ;;
		*) _rel=$_path ;;
	esac
	case $_name in
		package.json)
			# ONLY the root record is the archive's manifest. Measured: the
			# archive also carries two `themes/<name>/package.json` files, and
			# capturing those would replace the manifest with a theme's own.
			if [ -z "$_rel" ]; then
				at $((_off + 4377)) "$_size" >"$PACKAGE" || fail "could not capture package.json"
				_pkg_seen=yes
			else
				mkdir -p "$CONTENT/$_rel"
				at $((_off + 4377)) "$_size" >"$CONTENT/$_rel/$_name" ||
					fail "could not unpack $_rel/$_name"
				_count=$((_count + 1))
			fi
			;;
		database.sql)
			# The dump is metadata too: it is imported, never unpacked into
			# wp-content. Only the root record is the database.
			if [ -z "$_rel" ]; then
				at $((_off + 4377)) "$_size" >"$DATABASE" || fail "could not capture database.sql"
				_db_seen=yes
			else
				mkdir -p "$CONTENT/$_rel"
				at $((_off + 4377)) "$_size" >"$CONTENT/$_rel/$_name" ||
					fail "could not unpack $_rel/$_name"
				_count=$((_count + 1))
			fi
			;;
		*)
			if [ -n "$_rel" ]; then
				mkdir -p "$CONTENT/$_rel" || fail "could not create $CONTENT/$_rel"
				at $((_off + 4377)) "$_size" >"$CONTENT/$_rel/$_name" ||
					fail "could not unpack $_rel/$_name"
			else
				at $((_off + 4377)) "$_size" >"$CONTENT/$_name" ||
					fail "could not unpack $_name"
			fi
			_count=$((_count + 1))
			;;
	esac
	_off=$((_off + 4377 + _size))
done
[ "$_pkg_seen" = "yes" ] || fail "the archive has no package.json record, so no theme or plugin facts can be read"
[ "$_db_seen" = "yes" ] || fail "the archive has no ./database.sql record, so there is nothing to import"
echo "unpacked $_count files into $CONTENT"

# The dump uses the producer's own placeholder, `SERVMASK_PREFIX`, wherever the
# origin prefix appeared. Measured on the real archive: the placeholder stands
# in for the prefix WITHOUT its trailing underscore (`SERVMASK_PREFIX_commentmeta`
# is table `<prefix>commentmeta`), and no occurrence sits inside a PHP-serialized
# string (a serialized `s:15:"SERVMASK_PREFIX..."` would carry a stale length
# after a plain rewrite and corrupt the row; the guard below refuses instead).
step="db-import"
_prefix=$(wp config get table_prefix) || fail "could not read this site's table_prefix from wp-config.php"
case $_prefix in
	''|*[!A-Za-z0-9_]*) fail "this site's table_prefix is not a plain identifier: '$_prefix'" ;;
esac
_placeholder_replacement=${_prefix%_}
if grep -Eq 's:[0-9]+:"[^"]*SERVMASK_PREFIX' "$DATABASE"; then
	fail "the dump embeds the prefix placeholder inside a PHP-serialized string; a plain text rewrite would leave a stale length prefix and corrupt that row"
fi
sed "s/SERVMASK_PREFIX/$_placeholder_replacement/g" "$DATABASE" >"$DATABASE.rewritten" ||
	fail "could not rewrite the table prefix in database.sql"
mv "$DATABASE.rewritten" "$DATABASE"
TABLES=$(grep -c '^CREATE TABLE ' "$DATABASE" || true)
if [ "${TABLES:-0}" -lt 1 ]; then
	fail "the dump declares no CREATE TABLE statement, so it is not a database dump"
fi
wp db import "$DATABASE" || fail "wp db import failed; the site has no imported database"
rm -f "$DATABASE"
# The import is only real when wp-config's prefix finds the imported tables;
# `wp core is-installed` is that check, and a prefix mismatch fails it.
if ! wp core is-installed >/dev/null 2>&1; then
	fail "the imported database does not make WordPress installed under table_prefix '$_prefix': the tables and wp-config.php disagree"
fi
INSTALLED="yes"

# The archive's stored origin is what the imported rows point at; the SAME
# cutover the WXR import uses rewrites it to this site's canonical host.
step="rewrite-urls"
_origin=$(wp option get siteurl) || fail "wp option get siteurl failed after the import"
_host=$(origin_host "$_origin")
[ -n "$_host" ] || fail "the imported database has no stored origin to rewrite (wp option get siteurl returned '$_origin')"
rewrite_origin "$_host"

step="canonical-options"
wp option update home "https://$WP_AIO_CANONICAL_HOST" >/dev/null ||
	fail "wp option update home failed"
wp option update siteurl "https://$WP_AIO_CANONICAL_HOST" >/dev/null ||
	fail "wp option update siteurl failed"

# The theme decision is a FLAG with a stated default, never a silent choice:
# the measured archive carries the theme's PHP files but its own options say
# `template=''` and `stylesheet=''` (and `active_plugins='a:0:{}'`), while
# package.json names the theme. Rewriting the dump's value on every restore
# would be a silent repair; not doing so must be reported instead.
step="theme"
case $WP_AIO_THEME_FROM_PACKAGE in
	0|1) ;;
	*) fail "WP_AIO_THEME_FROM_PACKAGE must be 0 or 1 (got '$WP_AIO_THEME_FROM_PACKAGE')" ;;
esac
pkg_field() {
	_v=$(grep -o "\"$1\"[[:space:]]*:[[:space:]]*\"[^\"]*\"" "$PACKAGE" | sed -n 1p)
	[ -n "$_v" ] || return 0
	_v=${_v#*:}
	_v=${_v#*\"}
	_v=${_v%\"}
	printf '%s' "$_v"
}
pkg_plugins() {
	# `"Plugins"` occurs TWICE in the measured manifest: once as the plugins
	# DIRECTORY (a string) and once as the list of plugin files (an array).
	# Only an array is the list, and the list is the last such occurrence.
	_list=$(grep -o '"Plugins"[[:space:]]*:[[:space:]]*\[[^]]*]' "$PACKAGE" | tail -n 1 |
		sed 's/^[^[]*\[//')
	if [ -z "$_list" ]; then
		printf 0
		return 0
	fi
	printf '%s' "$_list" | grep -o '"[^"]*"' | wc -l | tr -d ' '
}
PLUGINS=$(pkg_plugins) || fail "could not count the Plugins list in package.json"
_pkg_template=$(pkg_field Template)
_pkg_stylesheet=$(pkg_field Stylesheet)
_db_template=$(wp option get template) || fail "wp option get template failed"
if [ "$WP_AIO_THEME_FROM_PACKAGE" = "1" ]; then
	[ -n "$_pkg_template" ] ||
		fail "--theme-from-package was requested but package.json names no Template"
	wp option update template "$_pkg_template" >/dev/null ||
		fail "wp option update template failed"
	wp option update stylesheet "${_pkg_stylesheet:-$_pkg_template}" >/dev/null ||
		fail "wp option update stylesheet failed"
	THEME=$_pkg_template
	THEME_SOURCE=archive
else
	# No repair: what the dump says stands, and an empty value is reported as
	# empty rather than quietly replaced by the archive's package.json.
	THEME=$_db_template
	THEME_SOURCE=repair
fi

step="import-facts"
PERMALINKS=$(wp option get permalink_structure) || fail "wp option get permalink_structure failed"
ADMIN="archive"
RESTORED="yes"

step="done"
receipt ok
echo "init finished: restored=$RESTORED type=$RESTORE_TYPE theme=$THEME ($THEME_SOURCE) plugins=$PLUGINS tables=$TABLES canonical=https://$WP_AIO_CANONICAL_HOST"
