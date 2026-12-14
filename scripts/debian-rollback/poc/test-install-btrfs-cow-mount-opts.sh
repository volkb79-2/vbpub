#!/usr/bin/env bash
# Offline test of install-btrfs.sh's fstab option set (IC-M1b): the CoW subvolume must be mounted
# with user_subvol_rm_allowed.
#
# Why this exists: btrfs applies user_subvol_rm_allowed per SUPERBLOCK, so it has to appear on the
# option set install-btrfs.sh writes into /etc/fstab; a mount that lacks it makes every non-root
# `btrfs subvolume delete` return EPERM, which breaks the CoW consumers (vm-lab snapshot teardown,
# per-user roots). Until this test existed, NOTHING in the offline suite asserted the generated
# fstab's btrfs options at all -- the option could be dropped in a refactor and every test still
# passed. That is the gap this closes.
#
# Nothing here needs a disk, a mount, a chroot or this machine's /etc: the installer's OPTS line is
# read out of the script and checked, and the two literals the fstab builder uses are asserted to
# still be built FROM that one variable (so a future edit that hardcodes a second option set on one
# row is caught, not silently shipped).
set -uo pipefail
umask 077
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL=$HERE/install-btrfs.sh
fail=0
cases=0
bad() { echo "FAIL $*"; fail=1; }
ok_case() { cases=$((cases + 1)); }

# --- the option set the installer writes -------------------------------------------------------------
OPTS_LINE=$(grep -E '^OPTS=' "$INSTALL" | head -1)
ok_case
[ -n "$OPTS_LINE" ] || { bad "the installer no longer carries a bare OPTS= line this test reads"; echo "FAILED $cases checks"; exit 1; }
OPTS=${OPTS_LINE#OPTS=}

ok_case
case ",$OPTS," in
  *,user_subvol_rm_allowed,*) ;;
  *) bad "OPTS lacks user_subvol_rm_allowed (IC-M1b): $OPTS" ;;
esac

# The options this installer already relied on must survive the edit.
for opt in defaults noatime; do
  ok_case
  case ",$OPTS," in
    *",$opt,"*) ;;
    *) bad "OPTS lost the pre-existing option '$opt': $OPTS" ;;
  esac
done
ok_case
case ",$OPTS," in
  *,compress=zstd:1,*) ;;
  *) bad "OPTS lost compression: $OPTS" ;;
esac

# --- every fstab btrfs row is built from that ONE variable ---------------------------------------------
# install-btrfs.sh:457 states the invariant ("one option set for every mount of the filesystem") and
# btrfs keeps the option per superblock, so a second hardcoded set on any row would be a real defect
# (it could silently omit user_subvol_rm_allowed on the CoW row specifically).
# shellcheck disable=SC2016  # the $RUUID/$OPTS/$name here are LITERAL installer text being matched, never expanded
ROOT_ROW=$(grep -c 'echo "UUID=$RUUID / btrfs $OPTS 0 0"' "$INSTALL")
ok_case
[ "$ROOT_ROW" = "1" ] || bad "the root fstab row no longer interpolates \$OPTS (found $ROOT_ROW)"
# shellcheck disable=SC2016  # literal installer text, as above
COW_ROW=$(grep -c 'echo "UUID=$RUUID $path btrfs $OPTS,subvol=$name 0 0"' "$INSTALL")
ok_case
[ "$COW_ROW" = "1" ] || bad "the data-subvolume fstab row no longer interpolates \$OPTS,subvol=\$name (found $COW_ROW)"
# shellcheck disable=SC2016  # literal installer text, as above
TOP_ROW=$(grep -c 'echo "UUID=$RUUID /.top btrfs $OPTS,subvolid=5 0 0"' "$INSTALL")
ok_case
[ "$TOP_ROW" = "1" ] || bad "the /.top fstab row no longer interpolates \$OPTS (found $TOP_ROW)"

# --- and no btrfs fstab row carries an option set of its own -------------------------------------------
# A literal `btrfs defaults,` inside an echo would be a second source of truth.
ok_case
if grep -E 'echo "UUID=\$[A-Z]+ /[^"]* btrfs defaults,' "$INSTALL" >/dev/null; then
  bad "a btrfs fstab row hardcodes its own 'defaults,' option set instead of using \$OPTS"
fi

echo "PASSED $cases checks" 2>/dev/null || true
[ "$fail" = 0 ] && echo "ok - install-btrfs fstab options ($cases checks)"
exit "$fail"
