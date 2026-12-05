#!/usr/bin/env bash
# Offline test of the wipe guard (iso/dr-plan): no disk, no guest, no root. dr-plan is a pure function of
#   - `lsblk -dnbP -o NAME,TYPE,ROTA,RM,SIZE,TRAN` output (a file),
#   - the install config (a file, or none),
#   - the names the caller excludes (the booted ISO's disk, the config stick, anything mounted),
# and prints DECISION=install|confirm|refuse plus TARGET=/dev/NAME. exit 0 = install or confirm, exit 3 = refuse.
#
# Written BEFORE dr-plan existed (failing-first, controller condition 2 of 2026-11-18): the first run of this file
# must fail for every case because there is no dr-plan yet.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLAN="$HERE/dr-plan"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
fail=0

GIB=$((1024 * 1024 * 1024))
disk() { printf 'NAME="%s" TYPE="disk" ROTA="%s" RM="%s" SIZE="%s" TRAN="%s"\n' "$1" "$2" "$3" "$(($4 * GIB))" "${5:-}"; }

ONE=$WORK/one.lsblk;   disk vda 0 0 20 > "$ONE"
TWO=$WORK/two.lsblk;   { disk vda 1 0 20; disk vdb 0 0 20; } > "$TWO"
THREE=$WORK/three.lsblk; { disk sda 1 0 500; disk nvme0n1 0 0 256 nvme; disk sdb 0 0 500 sata; } > "$THREE"
USB=$WORK/usb.lsblk;   { disk vda 0 0 20; disk sdb 0 1 16 usb; } > "$USB"
SMALL=$WORK/small.lsblk; { disk vda 0 0 4; } > "$SMALL"
NONE=$WORK/none.lsblk; : > "$NONE"
{ disk vda 0 0 20; printf 'NAME="loop0" TYPE="loop" ROTA="0" RM="0" SIZE="%s" TRAN=""\nNAME="sr0" TYPE="rom" ROTA="1" RM="1" SIZE="%s" TRAN="sata"\n' "$((GIB))" "$((2 * GIB))"; } > "$WORK/loop.lsblk"
printf 'NAME="vda1" TYPE="part" ROTA="0" RM="0" SIZE="%s" TRAN=""\nNAME="vda" TYPE="disk" ROTA="0" RM="0" SIZE="%s" TRAN=""\n' "$GIB" "$((20 * GIB))" > "$WORK/part.lsblk"

conf() { printf '%s\n' "$@" > "$WORK/conf"; echo "$WORK/conf"; }

# expect LABEL WANT_DECISION WANT_TARGET LSBLK CONFIG|none [extra dr-plan args...]
expect() {
  local label=$1 want=$2 target=$3 lsblk=$4 cfg=$5; shift 5
  local args=(--lsblk "$lsblk"); if [ "$cfg" = none ]; then args+=(--no-config); else args+=(--config "$cfg"); fi
  local out rc
  out=$("$PLAN" "${args[@]}" "$@" 2>"$WORK/err"); rc=$?
  local dec; dec=$(sed -n 's/^DECISION=//p' <<<"$out" | head -n1)
  local tgt; tgt=$(sed -n 's/^TARGET=//p' <<<"$out" | head -n1)
  local want_rc=0; [ "$want" = refuse ] && want_rc=3
  if [ "$dec" != "$want" ] || [ "$rc" != "$want_rc" ] || [ "$tgt" != "$target" ]; then
    echo "FAIL $label: want decision=$want target='$target' rc=$want_rc; got decision='$dec' target='$tgt' rc=$rc ($(head -c 200 "$WORK/err" | tr '\n' ' '))"
    fail=1
  fi
}

# --- the safe default: no explicit target
expect single-disk-no-target-installs        install /dev/vda "$ONE"  "$(conf 'HOSTNAME=h1')"
expect two-disks-no-target-REFUSES           refuse  ""       "$TWO"  "$(conf 'HOSTNAME=h1')"
expect three-disks-no-target-REFUSES         refuse  ""       "$THREE" "$(conf 'HOSTNAME=h1')"
expect no-disk-REFUSES                       refuse  ""       "$NONE" "$(conf 'TARGET_DISK=first-ssd')"
# --- the operator's rule, but only when asked for explicitly
expect first-ssd-prefers-nvme                install /dev/nvme0n1 "$THREE" "$(conf 'TARGET_DISK=first-ssd')"
expect first-ssd-over-rotational             install /dev/vdb "$TWO" "$(conf 'TARGET_DISK=first-ssd')"
expect first-ssd-excludes-iso-disk           install /dev/vda "$TWO" "$(conf 'TARGET_DISK=first-ssd')" --exclude vdb
# --- explicit target
expect explicit-target-on-two-disks          install /dev/vda "$TWO" "$(conf 'TARGET_DISK=/dev/vda')"
expect explicit-target-by-kernel-name        install /dev/vdb "$TWO" "$(conf 'TARGET_DISK=vdb')"
expect explicit-target-is-iso-disk-REFUSES   refuse  ""       "$TWO" "$(conf 'TARGET_DISK=/dev/vdb')" --exclude vdb
expect explicit-target-removable-REFUSES     refuse  ""       "$USB" "$(conf 'TARGET_DISK=/dev/sdb')"
expect explicit-target-too-small-REFUSES     refuse  ""       "$SMALL" "$(conf 'TARGET_DISK=/dev/vda')"
expect explicit-target-missing-REFUSES       refuse  ""       "$ONE" "$(conf 'TARGET_DISK=/dev/vdz')"
expect explicit-target-partition-REFUSES     refuse  ""       "$WORK/part.lsblk" "$(conf 'TARGET_DISK=/dev/vda1')"
expect explicit-target-injection-REFUSES     refuse  ""       "$TWO" "$(conf 'TARGET_DISK=/dev/vda;reboot')"
expect explicit-target-dotdot-REFUSES        refuse  ""       "$TWO" "$(conf 'TARGET_DISK=/dev/../etc/passwd')"
expect explicit-target-empty-value-two-disks  refuse  ""       "$TWO" "$(conf 'TARGET_DISK=' 'HOSTNAME=h1')"   # an empty value is unset, so two disks still need a target
expect explicit-target-empty-value-is-unset  install /dev/vda "$ONE" "$(conf 'TARGET_DISK=' 'HOSTNAME=h1')"   # empty = unset when ANOTHER key is set: the one-disk rule applies (not an error; a config that sets NOTHING is refused, see below)
# --- the config stick / mounted disks are excluded by the caller, which can leave exactly one disk
expect config-stick-excluded-leaves-one      install /dev/vda "$USB" "$(conf 'HOSTNAME=h1')" --exclude sdb
# review 2026-11-18: "the only disk" means the only internal disk of any kind, not the only one that qualifies
expect usb-stick-NOT-excluded-REFUSES        refuse  ""       "$USB" "$(conf 'HOSTNAME=h1')"
SMALLBIG=$WORK/smallbig.lsblk; { disk vda 0 0 4; disk vdb 0 0 500; } > "$SMALLBIG"
expect small-boot-disk-plus-big-REFUSES      refuse  ""       "$SMALLBIG" "$(conf 'HOSTNAME=h1')"
expect small-boot-disk-explicit-big-ok       install /dev/vdb "$SMALLBIG" "$(conf 'TARGET_DISK=/dev/vdb')"
expect usb-stick-NOT-excluded-no-config      refuse  ""       "$USB" none
# review round 11: a disk with something mounted ("busy") is never a target but still COUNTS as an internal disk
expect busy-second-disk-REFUSES              refuse  ""       "$TWO" "$(conf 'HOSTNAME=h1')" --busy vdb
expect busy-second-disk-no-config-REFUSES    refuse  ""       "$TWO" none --busy vdb
expect busy-explicit-target-REFUSES          refuse  ""       "$TWO" "$(conf 'TARGET_DISK=/dev/vdb')" --busy vdb
expect busy-explicit-other-target-ok         install /dev/vda "$TWO" "$(conf 'TARGET_DISK=/dev/vda')" --busy vdb
expect first-ssd-skips-busy-disk             install /dev/sdb "$THREE" "$(conf 'TARGET_DISK=first-ssd')" --busy nvme0n1
expect busy-and-excluded-are-different       install /dev/vda "$TWO" "$(conf 'HOSTNAME=h1')" --exclude vdb
expect busy-names-validated                  refuse  ""       "$TWO" "$(conf 'TARGET_DISK=/dev/vda')" --busy 'vdb;x'
expect rom-and-loop-do-not-count             install /dev/vda "$WORK/loop.lsblk" "$(conf 'HOSTNAME=h1')"
# root password hash (never a plaintext password in the ISO or in a process list)
# shellcheck disable=SC2016  # crypt hashes contain literal dollar signs
expect password-hash-ok                      install /dev/vda "$ONE" "$(conf 'ROOT_PASSWORD_HASH=$y$j9T$abcdefgh$XYZ.123/abc')"
# shellcheck disable=SC2016
expect password-hash-bad-REFUSES             refuse  ""       "$ONE" "$(conf 'ROOT_PASSWORD_HASH=plaintext')"
# review r13: components must be non-empty and there must be id, salt and hash
# shellcheck disable=SC2016
expect password-hash-empty-salt-REFUSES      refuse  ""       "$ONE" "$(conf 'ROOT_PASSWORD_HASH=$6$$abcdef')"
# shellcheck disable=SC2016
expect password-hash-no-hash-REFUSES         refuse  ""       "$ONE" "$(conf 'ROOT_PASSWORD_HASH=$6$salt$')"
# shellcheck disable=SC2016
expect password-hash-two-parts-REFUSES       refuse  ""       "$ONE" "$(conf 'ROOT_PASSWORD_HASH=$6$salthash')"
# shellcheck disable=SC2016
expect password-hash-rounds-form-ok          install /dev/vda "$ONE" "$(conf 'ROOT_PASSWORD_HASH=$6$rounds=5000$salt$hashvalue.A/b')"
# review r13: storage that is not TYPE=disk (md raid, multipath, lvm, crypt) at the top level counts as another storage
# device: with no explicit target the unattended default must refuse (it cannot tell what is behind it)
OTHER=$WORK/other.lsblk; { disk vda 0 0 20; printf 'NAME="md0" TYPE="raid1" ROTA="0" RM="0" SIZE="%s" TRAN=""\n' "$((20 * GIB))"; } > "$OTHER"
MPATH=$WORK/mpath.lsblk; { disk vda 0 0 20; printf 'NAME="mpatha" TYPE="mpath" ROTA="0" RM="0" SIZE="%s" TRAN=""\n' "$((20 * GIB))"; } > "$MPATH"
LVMS=$WORK/lvm.lsblk; { disk vda 0 0 20; printf 'NAME="vg-root" TYPE="lvm" ROTA="0" RM="0" SIZE="%s" TRAN=""\n' "$((20 * GIB))"; } > "$LVMS"
expect raid-device-present-REFUSES           refuse  ""       "$OTHER" "$(conf 'HOSTNAME=h1')"
expect mpath-device-present-REFUSES          refuse  ""       "$MPATH" "$(conf 'HOSTNAME=h1')"
expect lvm-device-present-REFUSES            refuse  ""       "$LVMS" "$(conf 'HOSTNAME=h1')"
expect raid-device-present-no-config         refuse  ""       "$OTHER" none
expect raid-device-explicit-target-ok        install /dev/vda "$OTHER" "$(conf 'TARGET_DISK=/dev/vda')"
expect loop-and-rom-still-do-not-count       install /dev/vda "$WORK/loop.lsblk" "$(conf 'HOSTNAME=h1')"
# review r14: `lsblk -d` (the main listing) shows ONLY top-level devices, so a raid/lvm/crypt/mpath device stacked on a
# disk never appears in it. dr-autoinstall therefore passes a second, FULL listing (no -d) with --lsblk-full, and only
# that one is searched for other storage. These fixtures are what the real tools print: -d shows the disk alone.
FULLMD=$WORK/full-md.lsblk
{ disk vda 0 0 20; printf 'NAME="vda1" TYPE="part" ROTA="0" RM="0" SIZE="%s" TRAN=""\nNAME="md0" TYPE="raid1" ROTA="0" RM="0" SIZE="%s" TRAN=""\n' "$GIB" "$((19 * GIB))"; } > "$FULLMD"
FULLLVM=$WORK/full-lvm.lsblk
{ disk vda 0 0 20; printf 'NAME="vda2" TYPE="part" ROTA="0" RM="0" SIZE="%s" TRAN=""\nNAME="vg-root" TYPE="lvm" ROTA="0" RM="0" SIZE="%s" TRAN=""\n' "$((19 * GIB))" "$((18 * GIB))"; } > "$FULLLVM"
FULLPLAIN=$WORK/full-plain.lsblk
{ disk vda 0 0 20; printf 'NAME="vda1" TYPE="part" ROTA="0" RM="0" SIZE="%s" TRAN=""\nNAME="loop0" TYPE="loop" ROTA="0" RM="0" SIZE="%s" TRAN=""\nNAME="sr0" TYPE="rom" ROTA="1" RM="1" SIZE="%s" TRAN="sata"\n' "$GIB" "$GIB" "$((2 * GIB))"; } > "$FULLPLAIN"
expect full-listing-raid-REFUSES             refuse  ""       "$ONE" "$(conf 'HOSTNAME=h1')" --lsblk-full "$FULLMD"
expect full-listing-lvm-REFUSES              refuse  ""       "$ONE" "$(conf 'HOSTNAME=h1')" --lsblk-full "$FULLLVM"
expect full-listing-raid-no-config-REFUSES   refuse  ""       "$ONE" none --lsblk-full "$FULLMD"
expect full-listing-plain-live-system-ok     install /dev/vda "$ONE" "$(conf 'HOSTNAME=h1')" --lsblk-full "$FULLPLAIN"
expect full-listing-raid-explicit-target-ok  install /dev/vda "$ONE" "$(conf 'TARGET_DISK=/dev/vda')" --lsblk-full "$FULLMD"
expect full-listing-missing-file-REFUSES     refuse  ""       "$ONE" "$(conf 'HOSTNAME=h1')" --lsblk-full "$WORK/does-not-exist"
# review r15: a full listing that cannot be trusted must refuse (fail closed), not count as "no other storage"
: > "$WORK/empty.lsblk"; printf 'this is not lsblk output\n' > "$WORK/garbage.lsblk"
expect full-listing-directory-REFUSES        refuse  ""       "$ONE" "$(conf 'HOSTNAME=h1')" --lsblk-full "$WORK"
expect full-listing-empty-file-REFUSES       refuse  ""       "$ONE" "$(conf 'HOSTNAME=h1')" --lsblk-full "$WORK/empty.lsblk"
expect full-listing-garbage-REFUSES          refuse  ""       "$ONE" "$(conf 'HOSTNAME=h1')" --lsblk-full "$WORK/garbage.lsblk"
# review r15: storage stacked ONLY on an excluded disk (a crypt device on the config stick) is not "other storage" of the
# host; the full listing carries PKNAME so descendants of excluded disks are ignored. A raid that also sits on a
# non-excluded disk still counts.
pk() { printf 'NAME="%s" TYPE="%s" ROTA="0" RM="0" SIZE="%s" TRAN="" PKNAME="%s"\n' "$1" "$2" "$((1 * GIB))" "$3"; }
FULLSTICK=$WORK/full-stick.lsblk
{ disk vda 0 0 20; pk vda1 part vda; disk sdb 0 1 16 usb; pk sdb1 part sdb; pk luks-sdb1 crypt sdb1; } > "$FULLSTICK"
FULLSPAN=$WORK/full-span.lsblk
{ disk vda 0 0 20; pk vda1 part vda; disk sdb 0 1 16 usb; pk sdb1 part sdb; pk md0 raid1 vda1; pk md0 raid1 sdb1; } > "$FULLSPAN"
expect crypt-on-excluded-stick-is-ignored    install /dev/vda "$USB" "$(conf 'HOSTNAME=h1')" --exclude sdb --lsblk-full "$FULLSTICK"
expect raid-spanning-excluded-and-other-REFUSES refuse "" "$USB" "$(conf 'HOSTNAME=h1')" --exclude sdb --lsblk-full "$FULLSPAN"
# first-ssd is rule-based, not a named disk: it must not bypass the array check either
expect first-ssd-with-raid-REFUSES           refuse  ""       "$ONE" "$(conf 'TARGET_DISK=first-ssd')" --lsblk-full "$FULLMD"
expect first-ssd-plain-ok                    install /dev/vda "$ONE" "$(conf 'TARGET_DISK=first-ssd')" --lsblk-full "$FULLPLAIN"
# shellcheck disable=SC2016
expect password-and-hash-REFUSES             refuse  ""       "$ONE" "$(conf 'ROOT_PASSWORD=abc' 'ROOT_PASSWORD_HASH=$6$salt$hash')"
# REINSTALL=yes is a known key (the runner reads it; dr-plan only validates it)
expect reinstall-key-known                   install /dev/vda "$ONE" "$(conf 'REINSTALL=yes')"
expect reinstall-bad-value-REFUSES           refuse  ""       "$ONE" "$(conf 'REINSTALL=maybe')"
# --- no config at all: never unattended, at most a typed confirmation
expect no-config-single-disk-confirms        confirm /dev/vda "$ONE" none
expect no-config-two-disks-REFUSES           refuse  ""       "$TWO" none
# --- config hygiene
expect unknown-key-REFUSES                   refuse  ""       "$ONE" "$(conf 'TARGET_DSIK=/dev/vda')"
# shellcheck disable=SC2016  # the value must reach the config file literally, unexpanded
expect bad-value-char-REFUSES                refuse  ""       "$ONE" "$(conf 'HOSTNAME=a b$(id)')"
expect comment-and-blank-lines-ok            install /dev/vda "$ONE" "$(conf '# a comment' '' 'HOSTNAME=h1')"
expect duplicate-key-REFUSES                 refuse  ""       "$TWO" "$(conf 'TARGET_DISK=/dev/vda' 'TARGET_DISK=/dev/vdb')"

# --- a config that SETS NOTHING is refused (review X1) ---------------------------------------------------------------
# Such a config passes every other rule and then installs unattended on a one-disk host: the operator's TARGET_DISK,
# root password and SSH key are all absent, no typed confirmation is asked, and the install repartitions that one disk.
# A zero-length dr-install.conf (a stick pulled while the copy was being written) is the realistic cause. An empty
# value is still "unset" wherever the settings are read; the rule is about a config with no non-empty value at all.
# expect_err LABEL TEXT: the refusal written by the LAST `expect` carries TEXT (same $WORK/err file).
expect_err() {
  grep -Fq -- "$2" "$WORK/err" \
    || { echo "FAIL $1: the refusal does not say '$2': $(head -c 200 "$WORK/err" | tr '\n' ' ')"; fail=1; }
}
EMPTYCONF=$WORK/conf-empty; : >"$EMPTYCONF"                       # a zero-length file
# comments and blank lines only. (A line of spaces is NOT a blank line to dr-plan's parse loop: it is refused as
# `config line N is not KEY=VALUE`, which is loud and safe, so it is not part of this fixture.)
COMMENTCONF=$WORK/conf-comments; printf '%s\n' '#' '# only comments' '' '' >"$COMMENTCONF"
BAREKEYCONF=$WORK/conf-barekey; printf '%s\n' 'TARGET_DISK=' >"$BAREKEYCONF"   # a key with an empty value
for which in empty comments bare-key; do
  case "$which" in
    empty) f=$EMPTYCONF ;; comments) f=$COMMENTCONF ;; bare-key) f=$BAREKEYCONF ;;
  esac
  expect "sets-nothing-$which-REFUSES"      refuse  ""       "$ONE" "$f"
  expect_err "sets-nothing-$which-REFUSES" 'the config sets nothing'
  # the same three through --check-config, which build-iso.sh/build-cidata.sh call before remastering anything
  out=$("$PLAN" --check-config --config "$f" 2>"$WORK/err"); rc=$?
  [ "$rc" = 3 ] || { echo "FAIL check-config-sets-nothing-$which: rc=$rc, want 3"; fail=1; }
  expect_err "check-config-sets-nothing-$which" 'the config sets nothing'
  [ -z "$(sed -n 's/^CONFIG=ok$/x/p' <<<"$out")" ] \
    || { echo "FAIL check-config-sets-nothing-$which: CONFIG=ok was printed for a config that sets nothing"; fail=1; }
done
expect sets-nothing-empty-value-with-another-key-ok  install /dev/vda "$ONE" "$(conf 'TARGET_DISK=' 'HOSTNAME=h1')"

# the emitted settings come from the validated config only
out=$("$PLAN" --lsblk "$ONE" --config "$(conf 'HOSTNAME=h1' 'MIRROR=http://m.example/debian')" 2>/dev/null) || true
if ! { grep -qx 'HOSTNAME=h1' <<<"$out" && grep -qx 'MIRROR=http://m.example/debian' <<<"$out"; }; then
  echo "FAIL settings-are-emitted: $out"; fail=1
fi

# --check-config (used by build-iso.sh): validates the file only, never prints a password
out=$("$PLAN" --check-config --config "$(conf 'TARGET_DISK=/dev/vda' 'ROOT_PASSWORD=s3cret')" 2>/dev/null); rc=$?
if [ "$rc" != 0 ] || ! grep -qx 'CONFIG=ok' <<<"$out" || grep -q s3cret <<<"$out"; then echo "FAIL check-config-valid: rc=$rc $out"; fail=1; fi

# --- ROOT_GIB: where the btrfs root partition ENDS (operator geometry 2026-12-04) --------------------------------
# The installer writes ESP + a small root ending at ROOT_GIB and leaves the tail unpartitioned for debian-install-v2,
# which grows the root and carves data/swap there. So the value is emitted ALWAYS (an absent key and an explicit 10
# must not look different to the installer), and a value that does not fit is refused by name, never clamped.
rroot() { # rroot LABEL ROOT_GIB_LINE WANT(install|refuse) WANT_TEXT  (on the 20 GiB "$ONE" disk)
  local label=$1 line=$2 want=$3 text=$4 cfg out rc dec
  cfg=$(conf 'HOSTNAME=h1' "$line")
  out=$("$PLAN" --lsblk "$ONE" --config "$cfg" 2>"$WORK/rootgib.err"); rc=$?
  dec=$(sed -n 's/^DECISION=//p' <<<"$out" | head -n1)
  local want_rc=0; [ "$want" = refuse ] && want_rc=3
  [ "$dec" = "$want" ] && [ "$rc" = "$want_rc" ] \
    || { echo "FAIL $label: want decision=$want rc=$want_rc; got decision='$dec' rc=$rc ($(head -c 200 "$WORK/rootgib.err" | tr '\n' ' '))"; fail=1; }
  [ -z "$text" ] || grep -Fq -- "$text" "$WORK/rootgib.err" \
    || { echo "FAIL $label: the message does not say '$text': $(head -c 200 "$WORK/rootgib.err" | tr '\n' ' ')"; fail=1; }
}
# absent = 10 (a policy default, printed so the installer never has to invent the geometry)
out=$("$PLAN" --lsblk "$ONE" --config "$(conf 'HOSTNAME=h1')" 2>/dev/null) || true
grep -qx 'ROOT_GIB=10' <<<"$out" || { echo "FAIL root-gib-default-emitted: $out"; fail=1; }
rroot root-gib-explicit-ok              'ROOT_GIB=12' install  ''
rroot root-gib-below-min-REFUSES         'ROOT_GIB=6'  refuse   'below the minimum of 8 GiB'
rroot root-gib-at-min-ok                'ROOT_GIB=8'  install  ''
rroot root-gib-above-disk-max-REFUSES    'ROOT_GIB=18' refuse   'above the maximum of 15 GiB'
rroot root-gib-at-disk-max-ok           'ROOT_GIB=15' install  ''
rroot root-gib-non-integer-REFUSES       'ROOT_GIB=10.5' refuse 'whole number of GiB'
rroot root-gib-gigabyte-suffix-REFUSES   'ROOT_GIB=10G' refuse  'whole number of GiB'
rroot root-gib-negative-REFUSES         'ROOT_GIB=-2' refuse   'whole number of GiB'
rroot root-gib-word-REFUSES             'ROOT_GIB=ten' refuse  'whole number of GiB'
rroot root-gib-leading-zero-is-decimal-ok 'ROOT_GIB=010' install ''
# An EXPLICITLY EMPTY value is not an ABSENT one. dr-plan's comment promises "present is used or refused, never quietly
# replaced"; an empty ROOT_GIB= must therefore be refused by name, not silently become the default 10.
rroot root-gib-empty-REFUSES             'ROOT_GIB='   refuse   'whole number of GiB'
# the value travels out of emit_settings as the number the installer acts on (not the raw config text)
out=$("$PLAN" --lsblk "$ONE" --config "$(conf 'HOSTNAME=h1' 'ROOT_GIB=010')" 2>/dev/null) || true
grep -qx 'ROOT_GIB=10' <<<"$out" || { echo "FAIL root-gib-normalised: $out"; fail=1; }
# --check-config can check only the disk-independent part: the maximum needs a target, and a size check without one
# must not pass silently as "fits"
out=$("$PLAN" --check-config --config "$(conf 'HOSTNAME=h1' 'ROOT_GIB=12')" 2>/dev/null); rc=$?
if [ "$rc" != 0 ] || ! grep -qx 'ROOT_GIB=12' <<<"$out"; then echo "FAIL root-gib-check-config-nameable: rc=$rc $out"; fail=1; fi
"$PLAN" --check-config --config "$(conf 'HOSTNAME=h1' 'ROOT_GIB=6')" >/dev/null 2>&1; rc=$?
[ "$rc" = 3 ] || { echo "FAIL root-gib-check-config-min: rc=$rc, want 3"; fail=1; }
# A disk whose row carries no SIZE cannot be checked against, and "cannot check" must never read as "fits". Two shapes:
# the ordinary one (dr-pick-disk already refuses such a row, so the refusal does not come from the geometry check) and
# one where the picker named the disk anyway -- that is the geometry check's own fail-closed branch, and it must refuse
# by name rather than compute a bound from nothing.
NOSIZE=$WORK/nosize.lsblk; printf 'NAME="vda" TYPE="disk" ROTA="0" RM="0" TRAN=""\n' >"$NOSIZE"
out=$("$PLAN" --lsblk "$NOSIZE" --config "$(conf 'HOSTNAME=h1' 'TARGET_DISK=/dev/vda' 'ROOT_GIB=10')" 2>"$WORK/nosize.err"); rc=$?
if [ "$rc" != 3 ] || ! grep -q 'not a qualifying disk' "$WORK/nosize.err"; then
  echo "FAIL root-gib-target-without-size-REFUSES: rc=$rc ($(head -c 200 "$WORK/nosize.err" | tr '\n' ' '))"; fail=1
fi
PICKSIZE=$WORK/pick-no-size; mkdir -p "$PICKSIZE"
printf '#!/bin/sh\ncat >/dev/null\nprintf "/dev/vda\\n"\n' >"$PICKSIZE/dr-pick-disk"; chmod +x "$PICKSIZE/dr-pick-disk"
out=$(DR_PICK_DISK="$PICKSIZE/dr-pick-disk" "$PLAN" --lsblk "$NOSIZE" --config "$(conf 'HOSTNAME=h1' 'ROOT_GIB=10')" 2>"$WORK/nosize2.err"); rc=$?
if [ "$rc" != 3 ] || ! grep -q 'cannot read the size' "$WORK/nosize2.err"; then
  echo "FAIL root-gib-size-unreadable-REFUSES: rc=$rc ($(head -c 200 "$WORK/nosize2.err" | tr '\n' ' '))"; fail=1
fi
# A listing with rows, but NONE for the disk the picker named: the geometry check must refuse by name instead of reading a
# bound out of another disk's row (or out of nothing). The listing here is a healthy one (vdb has a full row); only the
# chosen disk is absent.
NOROW=$WORK/norow.lsblk; disk vdb 0 0 20 >"$NOROW"
PICKROW=$WORK/pick-row; mkdir -p "$PICKROW"
printf '#!/bin/sh\ncat >/dev/null\nprintf "/dev/vda\\n"\n' >"$PICKROW/dr-pick-disk"; chmod +x "$PICKROW/dr-pick-disk"
out=$(DR_PICK_DISK="$PICKROW/dr-pick-disk" "$PLAN" --lsblk "$NOROW" --config "$(conf 'HOSTNAME=h1' 'TARGET_DISK=/dev/vda')" 2>"$WORK/norow.err"); rc=$?
if [ "$rc" != 3 ] || ! grep -Fq 'has no row for vda' "$WORK/norow.err"; then
  echo "FAIL root-gib-target-without-a-row-REFUSES: rc=$rc ($(head -c 200 "$WORK/norow.err" | tr '\n' ' '))"; fail=1
fi
# the range check reads the DISK that was chosen, so it runs for each of the three selection paths
rroot root-gib-explicit-target-fits          'ROOT_GIB=14' install ''
out=$("$PLAN" --lsblk "$ONE" --config "$(conf 'ROOT_GIB=18' 'TARGET_DISK=first-ssd')" 2>"$WORK/fs.err"); rc=$?
if [ "$rc" != 3 ] || ! grep -q 'above the maximum' "$WORK/fs.err"; then echo "FAIL root-gib-first-ssd-refuses: rc=$rc ($(head -c 200 "$WORK/fs.err" | tr '\n' ' '))"; fail=1; fi
# the default 10 GiB needs a 15 GiB disk (1 GiB ESP + 10 GiB root + 4 GiB tail free): on a smaller disk the default
# cannot fit either, and it is refused by name too rather than silently shrunk
SMALL16=$WORK/small16.lsblk; disk vda 0 0 12 >"$SMALL16"
out=$("$PLAN" --lsblk "$SMALL16" --config "$(conf 'HOSTNAME=h1')" 2>"$WORK/small.err"); rc=$?
if [ "$rc" != 3 ] || ! grep -Fq 'ROOT_GIB needs a target of at least 13 GiB' "$WORK/small.err"; then
  echo "FAIL root-gib-default-does-not-fit-a-12GiB-disk-REFUSES: rc=$rc ($(head -c 200 "$WORK/small.err" | tr '\n' ' '))"; fail=1
fi
FIFTEEN=$WORK/fifteen.lsblk; disk vda 0 0 15 >"$FIFTEEN"
out=$("$PLAN" --lsblk "$FIFTEEN" --config "$(conf 'HOSTNAME=h1')" 2>/dev/null) || true
grep -qx 'ROOT_GIB=10' <<<"$out" || { echo "FAIL root-gib-default-fits-a-15GiB-disk: $out"; fail=1; }

"$PLAN" --check-config --config "$(conf 'NOPE=1')" >/dev/null 2>&1; rc=$?
[ "$rc" = 3 ] || { echo "FAIL check-config-unknown-key: rc=$rc"; fail=1; }

# --- filesystem selection: absent is btrfs; only the two installer payloads are valid -----------------------------
filesystem_check() { # filesystem_check LABEL VALUE WANT_RC EXPECTED_OUTPUT EXPECTED_ERROR
  local label=$1 value=$2 want_rc=$3 expected=$4 expected_error=$5 cfg out rc
  cfg=$(conf "HOSTNAME=h1" "FILESYSTEM=$value")
  out=$("$PLAN" --check-config --config "$cfg" 2>"$WORK/filesystem.err"); rc=$?
  [ "$rc" = "$want_rc" ] \
    || { echo "FAIL $label: rc=$rc, want $want_rc ($(head -c 200 "$WORK/filesystem.err" | tr '\n' ' '))"; fail=1; }
  if [ -n "$expected" ]; then
    grep -qx -- "$expected" <<<"$out" \
      || { echo "FAIL $label: expected '$expected' in check-config output: $out"; fail=1; }
  fi
  if [ -n "$expected_error" ]; then
    grep -Fq -- "$expected_error" "$WORK/filesystem.err" \
      || { echo "FAIL $label: refusal does not name '$expected_error': $(head -c 200 "$WORK/filesystem.err" | tr '\n' ' ')"; fail=1; }
  fi
  if [ "$want_rc" = 0 ]; then
    out=$("$PLAN" --lsblk "$ONE" --config "$cfg" 2>/dev/null); rc=$?
    if [ "$rc" != 0 ] || ! grep -qx -- "FILESYSTEM=$value" <<<"$out"; then
      echo "FAIL $label-plan-output: rc=$rc, expected FILESYSTEM=$value: $out"; fail=1
    fi
  fi
}
filesystem_check filesystem-zfs-accepted zfs 0 FILESYSTEM=zfs ''
filesystem_check filesystem-btrfs-accepted btrfs 0 FILESYSTEM=btrfs ''
filesystem_check filesystem-ext4-REFUSES ext4 3 '' 'ext4'
out=$("$PLAN" --lsblk "$ONE" --config "$(conf 'HOSTNAME=h1')" 2>/dev/null); rc=$?
if [ "$rc" != 0 ] || ! grep -qx 'FILESYSTEM=btrfs' <<<"$out"; then
  echo "FAIL filesystem-absent-default: rc=$rc, expected FILESYSTEM=btrfs: $out"; fail=1
fi
out=$("$PLAN" --lsblk "$ONE" --no-config 2>/dev/null); rc=$?
if [ "$rc" != 0 ] || ! grep -qx 'FILESYSTEM=btrfs' <<<"$out"; then
  echo "FAIL filesystem-no-config-default: rc=$rc, expected FILESYSTEM=btrfs: $out"; fail=1
fi

# --- an explicit TARGET_DISK in a candidate list LARGER than the pipe buffer (DR-162) ----------------------------
# dr-plan matched the list with `printf '%s\n' "$candidates" | grep -qx "/dev/$name"` under `set -uo pipefail`: grep -q
# exits at its FIRST match, the producer is still writing the rest of a large listing, gets SIGPIPE, and pipefail reports
# that non-zero status although grep matched, so the `if` reads "not a qualifying disk" and a valid TARGET_DISK is
# refused. The stub picker reads the whole lsblk listing first (so the pipe INTO it is never the one that breaks) and then
# prints the target first, followed by about 2 MB of other names: the window is not a race there.
PICKBIG=$WORK/big-pick; mkdir -p "$PICKBIG"
cat >"$PICKBIG/dr-pick-disk" <<'EOF'
#!/usr/bin/env bash
cat >/dev/null
printf '/dev/vda\n'
awk 'BEGIN { for (i = 0; i < 150000; ++i) printf "/dev/z%d\n", i }'
EOF
chmod +x "$PICKBIG/dr-pick-disk"
pickcase() { # pickcase LABEL TARGET_DISK WANT_DECISION WANT_TARGET
  local label=$1 spec=$2 want=$3 want_target=$4 out rc dec tgt
  out=$(DR_PICK_DISK="$PICKBIG/dr-pick-disk" "$PLAN" --lsblk "$ONE" --config "$(conf "TARGET_DISK=$spec")" 2>"$WORK/pick.err"); rc=$?
  dec=$(sed -n 's/^DECISION=//p' <<<"$out" | head -n1)
  tgt=$(sed -n 's/^TARGET=//p' <<<"$out" | head -n1)
  local want_rc=0; [ "$want" = refuse ] && want_rc=3
  if [ "$dec" != "$want" ] || [ "$rc" != "$want_rc" ] || [ "$tgt" != "$want_target" ]; then
    echo "FAIL $label: want decision=$want target='$want_target' rc=$want_rc; got decision='$dec' target='$tgt' rc=$rc ($(head -c 200 "$WORK/pick.err" | tr '\n' ' '))"
    fail=1
  fi
}
pickcase big-candidate-list-explicit-target     /dev/vda install /dev/vda
pickcase big-candidate-list-target-absent-REFUSES /dev/vdz refuse ""

# --- root SSH authorised key (contract 1 of P-rollback-31b) ------------------------------------------------------
# It has its OWN rule: one OpenSSH public key, not the generic value charset (which has no space). Optional and at
# most once. The refusals never echo the value: a public key is a credential-shaped string that must not land in a log.
KEY_ED=AAAAC3NzaC1lZDI1NTE5AAAAIexampleEdKeyBase64Pad=
KEY_ECDSA=AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBexampleEcdsaKey
KEY_ECDSA384=AAAAE2VjZHNhLXNoYTItbmlzdHAzODQAAAAIbmlzdHAzODQAAABhBexampleEcdsa384Key
KEY_RSA=AAAAB3NzaC1yc2EAAAADAQABAAABgQexampleRsaKey
# Shape of a real ecdsa-sha2-nistp521 line: the base64 field is 232 characters (a 172-byte key blob, two '=' of
# padding) and the comment carries '@', '.' and '-'. The rule judges the shape of the line, not a specific key.
NIST521_B64='AAAAE2VjZHNhLXNoYTItbmlzdHA1MjEAAAAIbmlzdHA1MjEAAACFBAC'
for ((i = 0; i < 43; i++)); do NIST521_B64+='AAAA'; done
NIST521_B64+='AAA=='
[ "${#NIST521_B64}" = 232 ] || { echo "FAIL fixture: nistp521 base64 has ${#NIST521_B64} characters, want 232"; fail=1; }
KEY_ECDSA521=$NIST521_B64
keyconf() { echo "$WORK/keyconf"; printf '%s\n' "$@" > "$WORK/keyconf"; }
# refuses_quiet LABEL LINE: expected exit 3, the refusal names the key, and the base64 never appears in any output.
refuses_quiet() {
  local label=$1 line=$2 out rc
  out=$("$PLAN" --check-config --config "$(keyconf "$line")" 2>&1); rc=$?
  [ "$rc" = 3 ] || { echo "FAIL $label: rc=$rc, want 3 ($out)"; fail=1; }
  grep -qF 'ROOT_SSH_AUTHORIZED_KEY' <<<"$out" \
    || { echo "FAIL $label: the refusal does not name ROOT_SSH_AUTHORIZED_KEY ($out)"; fail=1; }
  grep -qF 'AAAAIexample' <<<"$out" \
    && { echo "FAIL $label: the refusal echoed the value ($out)"; fail=1; }
  return 0
}
expect key-ed25519                            install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED")"
expect key-ed25519-with-comment                install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED root@example-host")"
expect key-ecdsa                              install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ecdsa-sha2-nistp256 $KEY_ECDSA")"
expect key-ecdsa-with-comment                 install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ecdsa-sha2-nistp256 $KEY_ECDSA me@box:22")"
expect key-ecdsa-p384                          install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ecdsa-sha2-nistp384 $KEY_ECDSA384")"
expect key-ecdsa-p384-with-comment             install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ecdsa-sha2-nistp384 $KEY_ECDSA384 me@box:22")"
expect key-ecdsa-p521-real-shape              install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ecdsa-sha2-nistp521 $KEY_ECDSA521 operator@host.example.net-dot")"
expect key-ecdsa-p521-no-comment              install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ecdsa-sha2-nistp521 $KEY_ECDSA521")"
expect key-rsa                                install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ssh-rsa $KEY_RSA")"
expect key-rsa-with-comment                   install /dev/vda "$ONE" "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ssh-rsa $KEY_RSA admin_1@host.example.org")"
expect key-optional-absent                    install /dev/vda "$ONE" "$(keyconf 'HOSTNAME=h1')"
# refusals: one rule, so every one of them is refused by name and none echoes the value
refuses_quiet key-options-REFUSES            "ROOT_SSH_AUTHORIZED_KEY=command=\"/bin/true\" ssh-ed25519 $KEY_ED"
refuses_quiet key-quoted-REFUSES             "ROOT_SSH_AUTHORIZED_KEY=\"ssh-ed25519 $KEY_ED\""
refuses_quiet key-tab-separated-REFUSES      "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519"$'\t'"$KEY_ED"
refuses_quiet key-type-only-REFUSES          "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519"
refuses_quiet key-unknown-type-REFUSES       "ROOT_SSH_AUTHORIZED_KEY=ssh-dss $KEY_ED"
refuses_quiet key-private-key-body-REFUSES   "ROOT_SSH_AUTHORIZED_KEY=b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW"
refuses_quiet key-padding-in-middle-REFUSES  "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 AAAA=${KEY_ED#AAAAIexample}"
refuses_quiet key-second-key-REFUSES         "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED ssh-rsa $KEY_RSA"
refuses_quiet key-trailing-space-REFUSES     "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED "
refuses_quiet key-two-comments-REFUSES       "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED root@a b@c"
refuses_quiet key-duplicate-REFUSES          "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED"$'\n'"ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED"
# --check-config reports the key as set and never echoes it
out=$("$PLAN" --check-config --config "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED host")" 2>/dev/null); rc=$?
[ "$rc" = 0 ] || { echo "FAIL check-config-key: rc=$rc $out"; fail=1; }
grep -qx 'ROOT_SSH_AUTHORIZED_KEY=(set)' <<<"$out" || { echo "FAIL check-config-key-set: $out"; fail=1; }
grep -qF 'AAAAIexample' <<<"$out" && { echo "FAIL check-config-key-echoed: $out"; fail=1; }
# the value travels out of emit_settings unchanged, spaces and '=' padding included
out=$("$PLAN" --lsblk "$ONE" --config "$(keyconf "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED me@host")" 2>/dev/null) || true
grep -qx "ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 $KEY_ED me@host" <<<"$out" \
  || { echo "FAIL settings-carry-key: $out"; fail=1; }

# --- a main listing read that FAILS (B2): the decision must refuse, never come from a cut short listing ---------------
# `input=$(cat ...)` threw the reader's status away, so a read that stopped early left a PARTIAL listing behind: a
# truncated listing of a two-disk host reads as a one-disk host and the plan installs on the first disk. A `cat` stub
# prints exactly one qualifying disk row and exits 1, the shape of a failed read; it answers both paths (the file and
# `--lsblk -` from stdin).
CATBIN=$WORK/catbin; mkdir -p "$CATBIN"
cat >"$CATBIN/cat" <<'EOF'
#!/bin/sh
printf '%s\n' "$STUB_CAT_ROW"
exit 1
EOF
chmod +x "$CATBIN/cat"
catfail() { # catfail LABEL MODE(file|stdin)
  local label=$1 mode=$2 row out rc
  row=$(<"$ONE")
  if [ "$mode" = file ]; then
    out=$(PATH="$CATBIN:$PATH" STUB_CAT_ROW=$row "$PLAN" --lsblk "$ONE" --config "$(conf 'HOSTNAME=h1')" 2>"$WORK/cat.err")
  else
    out=$(printf '%s\n' "$row" | PATH="$CATBIN:$PATH" STUB_CAT_ROW=$row "$PLAN" --lsblk - --config "$(conf 'HOSTNAME=h1')" 2>"$WORK/cat.err")
  fi
  rc=$?
  [ "$rc" = 3 ] \
    || { echo "FAIL $label: rc=$rc, want 3 (a cut short listing decided '$(sed -n 's/^DECISION=//p' <<<"$out" | head -n1)')"; fail=1; }
  grep -qx 'DECISION=refuse' <<<"$out" || { echo "FAIL $label: decision is not refuse: $out"; fail=1; }
  grep -q 'cannot read' "$WORK/cat.err" \
    || { echo "FAIL $label: the refusal does not say 'cannot read': $(tr '\n' ' ' <"$WORK/cat.err")"; fail=1; }
  return 0
}
catfail cut-short-main-listing-REFUSES       file
catfail cut-short-main-listing-stdin-REFUSES stdin

[ "$fail" = 0 ] && echo "test-dr-plan: OK"
exit "$fail"
