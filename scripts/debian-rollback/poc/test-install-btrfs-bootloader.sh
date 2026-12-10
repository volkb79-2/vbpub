#!/usr/bin/env bash
# Offline dry-run test of install-btrfs.sh's bootloader selection. No disk is touched and no command from the printed
# install plan is executed.
set -uo pipefail
# The extracted payload's modes are asserted below; tar applies the caller's umask when run as a non-root user, so a
# lane that starts this with umask 077 would report the archive's 0755/0644 members as 0700/0600. Fix the umask here: a
# test must not depend on how its caller's shell happens to be configured.
umask 022
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL="$HERE/install-btrfs.sh"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
fail=0
cases=0

bad() { echo "FAIL $*"; fail=1; }

run_dry() { # run_dry LABEL ARGS...
  local label=$1; shift
  cases=$((cases + 1))
  "$INSTALL" --dry-run --yes --device /dev/dr-not-used "$@" >"$WORK/$label.out" 2>"$WORK/$label.err"
  local rc=$?
  [ "$rc" = 0 ] || bad "$label: expected exit 0, got $rc"
}

run_dry_trace() { # run_dry_trace LABEL ARGS...; retain stdout/stderr ordering in one trace
  local label=$1; shift
  cases=$((cases + 1))
  "$INSTALL" --dry-run --yes --device /dev/dr-not-used "$@" >"$WORK/$label.trace" 2>&1
  local rc=$?
  [ "$rc" = 0 ] || bad "$label: expected exit 0, got $rc"
}

contains() { # contains LABEL FILE NEEDLE
  cases=$((cases + 1))
  grep -Fq -- "$3" "$2" || bad "$1: '$2' lacks '$3'"
}

absent() {
  cases=$((cases + 1))
  if grep -Fq -- "$3" "$2"; then bad "$1: '$2' unexpectedly contains '$3'"; fi
}

has_line() { # has_line LABEL FILE TEXT: TEXT must be a WHOLE line, so a short value cannot match inside another
  cases=$((cases + 1))
  grep -Fxq -- "$3" "$2" || bad "$1: '$2' has no line '$3'"
}

assert_include() { # assert_include LABEL FILE PACKAGE_LIST
  local label=$1 file=$2 want=$3 got
  cases=$((cases + 1))
  got=$(grep -o -- '--include=[^ ]*' "$file" | head -n1)
  [ "$got" = "--include=$want" ] || bad "$label debootstrap include list is '$got', want '$want'"
}

assert_payload_order() { # assert_payload_order LABEL DRY_TRACE
  local label=$1 file=$2 usrp ui gm ea epi epr before_menu
  usrp=$(grep -nF '+ payload /mnt/drtarget/usr/local/sbin/dr-state' "$file" | cut -d: -f1)
  ui=$(grep -nF 'update-initramfs -u -k all' "$file" | cut -d: -f1)
  gm=$(grep -nF 'gen-menu --default @os-000001-' "$file" | cut -d: -f1)
  ea=$(grep -nF '+ payload /mnt/drtarget/etc/apt/apt.conf.d/80dr-state' "$file" | cut -d: -f1)
  epi=$(grep -nF '+ payload /mnt/drtarget/etc/kernel/postinst.d/zz-dr-state' "$file" | cut -d: -f1)
  epr=$(grep -nF '+ payload /mnt/drtarget/etc/kernel/postrm.d/zz-dr-state' "$file" | cut -d: -f1)
  cases=$((cases + 1))
  if [ -z "$usrp" ] || [ -z "$ui" ] || [ -z "$gm" ] || [ -z "$ea" ] || [ -z "$epi" ] || [ -z "$epr" ]; then
    bad "$label payload activation markers are incomplete"
    return
  fi
  before_menu=$(sed -n "1,$((gm - 1))p" "$file" 2>/dev/null || true)
  cases=$((cases + 1))
  if grep -Fq '/mnt/drtarget/etc/apt/apt.conf.d/80dr-state' <<<"$before_menu" \
      || grep -Fq '/mnt/drtarget/etc/kernel/postinst.d/zz-dr-state' <<<"$before_menu" \
      || grep -Fq '/mnt/drtarget/etc/kernel/postrm.d/zz-dr-state' <<<"$before_menu"; then
    bad "$label activated a hook payload member before gen-menu --default"
  fi
  cases=$((cases + 1))
  if [ "$usrp" -lt "$ui" ] && [ "$gm" -lt "$ea" ] && [ "$gm" -lt "$epi" ] && [ "$gm" -lt "$epr" ]; then
    :
  else
    bad "$label usr payload or post-gen-menu hook activation order is wrong"
  fi
}

assert_signed_delegator_order() { # assert_signed_delegator_order LABEL MERGED_TRACE
  local label=$1 file=$2 delegator install initialize menu
  delegator=$(grep -nFx 'configfile /EFI/dr/grub.cfg' "$file" | cut -d: -f1 || true)
  install=$(grep -nF 'chroot /mnt/drtarget /usr/local/sbin/dr-state install-grub' "$file" | cut -d: -f1 || true)
  initialize=$(grep -nF 'chroot /mnt/drtarget /usr/local/sbin/dr-state initialize-state' "$file" | cut -d: -f1 || true)
  menu=$(grep -nF 'chroot /mnt/drtarget /usr/local/sbin/dr-state gen-menu --default @os-000001-' "$file" | cut -d: -f1 || true)
  cases=$((cases + 1))
  if [ -z "$delegator" ] || [ -z "$install" ] || [ -z "$initialize" ] || [ -z "$menu" ]; then
    bad "$label delegator or dr-state install sequence is missing from the trace"
    return
  fi
  cases=$((cases + 1))
  if [ "$delegator" -lt "$install" ] && [ "$install" -lt "$initialize" ] && [ "$initialize" -lt "$menu" ]; then
    :
  else
    bad "$label delegator write and dr-state install sequence are out of order"
  fi
}

run_dry grub-default
contains grub-default-package "$WORK/grub-default.err" \
  '--include=linux-image-amd64,grub-efi-amd64,btrfs-progs'
contains python3-package "$WORK/grub-default.err" 'systemd-sysv,dbus,dbus-user-session,libpam-systemd,python3,python3-cffi-backend,openssh-server'
assert_include grub "$WORK/grub-default.err" \
  linux-image-amd64,grub-efi-amd64,btrfs-progs,initramfs-tools,systemd-sysv,dbus,dbus-user-session,libpam-systemd,python3,python3-cffi-backend,openssh-server,cloud-init,sudo,locales,ifupdown,isc-dhcp-client,dosfstools,ca-certificates
contains grub-default-install "$WORK/grub-default.err" \
  'chroot /mnt/drtarget /usr/local/sbin/dr-state install-grub'
absent grub-default-no-state-helper "$WORK/grub-default.err" '_state-name'
absent grub-default-no-systemd-package "$WORK/grub-default.err" 'systemd-boot,'
absent grub-default-no-snapper "$WORK/grub-default.err" ',snapper'

run_dry grub-explicit --bootloader grub
contains grub-explicit-package "$WORK/grub-explicit.err" \
  '--include=linux-image-amd64,grub-efi-amd64,btrfs-progs'

run_dry sdboot --bootloader systemd-boot
assert_include systemd-boot "$WORK/sdboot.err" \
  linux-image-amd64,systemd-boot,systemd-boot-efi,systemd-boot-tools,btrfs-progs,initramfs-tools,systemd-sysv,dbus,dbus-user-session,libpam-systemd,python3,python3-cffi-backend,openssh-server,cloud-init,sudo,locales,ifupdown,isc-dhcp-client,dosfstools,ca-certificates
contains sdboot-packages "$WORK/sdboot.err" \
  '--include=linux-image-amd64,systemd-boot,systemd-boot-efi,systemd-boot-tools,btrfs-progs'
contains sdboot-bootloader-install "$WORK/sdboot.err" \
  'chroot /mnt/drtarget /usr/local/sbin/dr-state install-systemd-boot'
contains sdboot-divert-dir "$WORK/sdboot.err" \
  'chroot /mnt/drtarget mkdir -p /etc/kernel/dr-disabled'
contains sdboot-divert-postinst "$WORK/sdboot.err" \
  'chroot /mnt/drtarget dpkg-divert --local --add --rename --divert /etc/kernel/dr-disabled/postinst-zz-systemd-boot /etc/kernel/postinst.d/zz-systemd-boot'
contains sdboot-divert-postrm "$WORK/sdboot.err" \
  'chroot /mnt/drtarget dpkg-divert --local --add --rename --divert /etc/kernel/dr-disabled/postrm-zz-systemd-boot /etc/kernel/postrm.d/zz-systemd-boot'
contains sdboot-disable-kernel-install-bls-dir "$WORK/sdboot.err" \
  '+ mkdir -p /mnt/drtarget/etc/kernel/install.d'
contains sdboot-disable-kernel-install-bls "$WORK/sdboot.err" \
  '+ ln -s /dev/null /mnt/drtarget/etc/kernel/install.d/90-loaderentry.install'
contains restricted-esp-install-mount "$WORK/sdboot.err" 'mount -o umask=0077'
absent sdboot-no-grub-package "$WORK/sdboot.err" 'linux-image-amd64,grub-efi-amd64'
absent sdboot-no-grub-installer "$WORK/sdboot.err" 'dr-state install-grub'
absent sdboot-no-snapper "$WORK/sdboot.err" ',snapper'
contains sdboot-menu-lesson "$WORK/sdboot.err" \
  'chroot /mnt/drtarget /usr/local/sbin/dr-state gen-menu --default @os-'
contains initial-state-captured "$WORK/sdboot.err" \
  'chroot /mnt/drtarget /usr/local/sbin/dr-state initialize-state @os-000001-'
contains normalized-payload-owners "$WORK/sdboot.err" \
  '--owner=0 --group=0'
contains normalized-payload-extract "$WORK/sdboot.err" \
  'tar -C /mnt/drtarget/usr --same-owner -xf PAYLOAD_ARCHIVE'
absent payload-copy-preserves-builder "$WORK/sdboot.err" 'cp -a '
absent grub-no-systemd-hook-diversion "$WORK/grub-default.err" 'dpkg-divert --local --add --rename'
contains dry-usr-payload-archive "$WORK/sdboot.err" \
  "+ payload_members $HERE/../files/usr /mnt/drtarget/usr | tar -C $HERE/../files/usr --null --owner=0 --group=0 --numeric-owner --no-recursion --files-from=- -cf PAYLOAD_ARCHIVE"
contains dry-hook-payload-archive "$WORK/sdboot.err" \
  "+ payload_members $HERE/../files/etc /mnt/drtarget/etc | tar -C $HERE/../files/etc --null --owner=0 --group=0 --numeric-owner --no-recursion --files-from=- -cf PAYLOAD_ARCHIVE"

HOOK_ROOT=$HERE/../files/etc
cat >"$WORK/80dr-state.want" <<'EOF'
DPkg::Tools::Options::/usr/local/sbin/dr-state::Version "2";
DPkg::Tools::Options::/usr/local/sbin/dr-state::InfoFD "3";
DPkg::Pre-Install-Pkgs { "/usr/local/sbin/dr-state apt-pre-install-pkgs"; };
DPkg::Pre-Invoke { "[ ! -x /usr/local/sbin/dr-state ] || /usr/local/sbin/dr-state snapshot --reason apt || exit 100"; };
DPkg::Post-Invoke { "[ ! -x /usr/local/sbin/dr-state ] || /usr/local/sbin/dr-state gen-menu || true"; };
EOF
cat >"$WORK/zz-dr-state.want" <<'EOF'
#!/bin/sh
# regenerate the ESP boot menu after a kernel is installed or removed
[ -x /usr/local/sbin/dr-state ] || exit 0
/usr/local/sbin/dr-state gen-menu || echo "dr-state: gen-menu failed, boot menu not refreshed" >&2
exit 0
EOF
for spec in \
  "apt/apt.conf.d/80dr-state:644:$WORK/80dr-state.want" \
  "kernel/postinst.d/zz-dr-state:755:$WORK/zz-dr-state.want" \
  "kernel/postrm.d/zz-dr-state:755:$WORK/zz-dr-state.want"; do
  path=${spec%%:*}; rest=${spec#*:}; mode=${rest%%:*}; want=${rest#*:}
  cases=$((cases + 1))
  cmp -s "$want" "$HOOK_ROOT/$path" || bad "hook file $path differs byte-for-byte from the retired heredoc"
  cases=$((cases + 1))
  got=$(stat -c %a "$HOOK_ROOT/$path")
  [ "$got" = "$mode" ] || bad "hook file $path mode is $got, want $mode"
done

# Assemble the archive with the production helper as the lane's non-root user. The archive records root ownership;
# extraction as root then reproduces it. Existing destination directories are omitted so extraction cannot alter them.
cases=$((cases + 1))
[ "$(id -u)" != 0 ] || bad "payload ownership test requires the lane's non-root uid"
sed -n '/^# BEGIN payload-copy helpers$/,/^# END payload-copy helpers$/p' \
  "$INSTALL" >"$WORK/payload-helpers.sh"
# shellcheck disable=SC1091  # extracted from the installer under test
source "$WORK/payload-helpers.sh"

PAYLOAD_SOURCE=$WORK/payload-source
PAYLOAD_TARGET=$WORK/payload-target
mkdir -p \
  "$PAYLOAD_SOURCE/usr/local/sbin" \
  "$PAYLOAD_SOURCE/usr/local/lib/dr-state/dr_state" \
  "$PAYLOAD_SOURCE/etc/apt/apt.conf.d" \
  "$PAYLOAD_SOURCE/etc/kernel/postinst.d" \
  "$PAYLOAD_SOURCE/etc/kernel/postrm.d" \
  "$PAYLOAD_TARGET/usr/local/lib/dr-state/dr_state" \
  "$PAYLOAD_TARGET/usr/local/lib" \
  "$PAYLOAD_TARGET/usr/local/sbin" \
  "$PAYLOAD_TARGET/etc/apt/apt.conf.d" \
  "$PAYLOAD_TARGET/etc/kernel/postinst.d" \
  "$PAYLOAD_TARGET/etc/kernel/postrm.d"
printf 'launcher\n' >"$PAYLOAD_SOURCE/usr/local/sbin/dr-state"
printf 'core\n' >"$PAYLOAD_SOURCE/usr/local/lib/dr-state/dr_state/core.py"
cp "$WORK/80dr-state.want" "$PAYLOAD_SOURCE/etc/apt/apt.conf.d/80dr-state"
cp "$WORK/zz-dr-state.want" "$PAYLOAD_SOURCE/etc/kernel/postinst.d/zz-dr-state"
cp "$WORK/zz-dr-state.want" "$PAYLOAD_SOURCE/etc/kernel/postrm.d/zz-dr-state"
chmod 0755 "$PAYLOAD_SOURCE/usr/local/sbin/dr-state"
chmod 0644 "$PAYLOAD_SOURCE/usr/local/lib/dr-state/dr_state/core.py"
chmod 0644 "$PAYLOAD_SOURCE/etc/apt/apt.conf.d/80dr-state"
chmod 0755 "$PAYLOAD_SOURCE/etc/kernel/postinst.d/zz-dr-state" \
  "$PAYLOAD_SOURCE/etc/kernel/postrm.d/zz-dr-state"
mkdir -p "$PAYLOAD_TARGET/usr/local/__pycache__"
printf 'stale\n' >"$PAYLOAD_TARGET/usr/local/__pycache__/keep.pyc"
chmod 0711 "$PAYLOAD_TARGET/usr"
chmod 2775 "$PAYLOAD_TARGET/usr/local"
chmod 0700 "$PAYLOAD_TARGET/usr/local/sbin"
chmod 0750 "$PAYLOAD_TARGET/etc"

PAYLOAD_USR_ARCHIVE=$WORK/payload-usr.tar
PAYLOAD_ETC_ARCHIVE=$WORK/payload-etc.tar
files_payload_archive "$PAYLOAD_SOURCE/usr" "$PAYLOAD_TARGET/usr" "$PAYLOAD_USR_ARCHIVE"
files_payload_archive "$PAYLOAD_SOURCE/etc" "$PAYLOAD_TARGET/etc" "$PAYLOAD_ETC_ARCHIVE"
tar --numeric-owner -tvf "$PAYLOAD_USR_ARCHIVE" >"$WORK/payload.attrs"
tar --numeric-owner -tvf "$PAYLOAD_ETC_ARCHIVE" >>"$WORK/payload.attrs"
tar -tf "$PAYLOAD_USR_ARCHIVE" >"$WORK/payload.names"
tar -tf "$PAYLOAD_ETC_ARCHIVE" >>"$WORK/payload.names"
for member in \
  local/sbin/dr-state \
  local/lib/dr-state/dr_state/core.py \
  apt/apt.conf.d/80dr-state \
  kernel/postinst.d/zz-dr-state \
  kernel/postrm.d/zz-dr-state; do
  cases=$((cases + 1))
  line=$(grep -F " $member" "$WORK/payload.attrs" || true)
  case "$line" in
    *" 0/0 "*) ;;
    *) bad "payload archive member $member is not uid/gid 0: '$line'" ;;
  esac
done
for existing in \
  local local/sbin local/lib local/lib/dr-state local/lib/dr-state/dr_state \
  apt apt/apt.conf.d kernel kernel/postinst.d kernel/postrm.d; do
  cases=$((cases + 1))
  grep -Fxq "$existing/" "$WORK/payload.names" \
    && bad "payload archive would rewrite existing target directory $existing"
done
for pair in \
  "local/sbin/dr-state:-rwxr-xr-x" \
  "local/lib/dr-state/dr_state/core.py:-rw-r--r--" \
  "apt/apt.conf.d/80dr-state:-rw-r--r--" \
  "kernel/postinst.d/zz-dr-state:-rwxr-xr-x" \
  "kernel/postrm.d/zz-dr-state:-rwxr-xr-x"; do
  member=${pair%:*}; want=${pair##*:}
  cases=$((cases + 1))
  got=$(awk -v member="$member" '$NF == member { print $1 }' "$WORK/payload.attrs")
  [ "$got" = "$want" ] || bad "payload archive member $member mode is '$got', want '$want'"
done

# Root ownership was verified above. For this non-root extraction fixture, use the lane uid/gid so --same-owner
# exercises the production extractor without relying on the lane's ability to chown files to root.
# shellcheck disable=SC2218,SC2329 # sourced install_files_payload resolves this test override dynamically
files_payload_archive() { # files_payload_archive SOURCE TARGET ARCHIVE (test uid/gid)
  local source=$1 target=$2 archive=$3 uid gid
  uid=$(id -u)
  gid=$(id -g)
  payload_members "$source" "$target" |
    tar -C "$source" --null --owner="$uid" --group="$gid" --numeric-owner --no-recursion --files-from=- -cf "$archive"
}

# shellcheck disable=SC2034 # sourced extract_files_payload reads this for the dry-run trace
DRY=1
# shellcheck disable=SC2034 # sourced install_files_payload passes this placeholder to extract_files_payload
PAYLOAD_ARCHIVE=""
install_files_payload "$PAYLOAD_SOURCE/usr" "$PAYLOAD_TARGET/usr" 2>"$WORK/usr-extract-dry.err"
contains shared-extract-argv "$WORK/usr-extract-dry.err" \
  "+ tar -C $PAYLOAD_TARGET/usr --same-owner -xf PAYLOAD_ARCHIVE"
# shellcheck disable=SC2034 # sourced install_files_payload reads this for real archive extraction
DRY=0
install_files_payload "$PAYLOAD_SOURCE/usr" "$PAYLOAD_TARGET/usr"
install_files_payload "$PAYLOAD_SOURCE/etc" "$PAYLOAD_TARGET/etc"
for pair in "usr:711" "usr/local:2775" "usr/local/sbin:700" "etc:750"; do
  path=${pair%:*}; want=${pair##*:}
  cases=$((cases + 1))
  got=$(stat -c %a "$PAYLOAD_TARGET/$path")
  [ "$got" = "$want" ] || bad "payload copy changed existing directory $path mode $want -> $got"
done
cases=$((cases + 1))
[ -f "$PAYLOAD_TARGET/usr/local/__pycache__/keep.pyc" ] \
  || bad "payload copy deleted a foreign destination file"
cases=$((cases + 1))
[ -z "$(find "$PAYLOAD_TARGET" -type d -name __pycache__ ! -path "$PAYLOAD_TARGET/usr/local/__pycache__" -print -quit)" ] \
  || bad "payload copy introduced generated bytecode"

mkdir -p "$WORK/bytecode-source/usr/local/__pycache__"
printf 'generated bytecode\n' >"$WORK/bytecode-source/usr/local/__pycache__/bad.pyc"
tar -C "$WORK/bytecode-source" -cf "$WORK/bytecode.tar" usr/local/__pycache__/bad.pyc
cases=$((cases + 1))
if extract_files_payload "$PAYLOAD_TARGET" "$WORK/bytecode.tar" 2>"$WORK/bytecode.err"; then
  bad "payload extractor accepted bytecode in the archive"
fi
contains bytecode-archive-guard "$WORK/bytecode.err" \
  'generated bytecode is present in the payload archive'

mkdir -p "$WORK/find-failure-source/a-fail" "$WORK/find-failure-source/z-good" "$WORK/fake-find"
REAL_FIND=$(command -v find)
cat >"$WORK/fake-find/find" <<EOF
#!/bin/sh
if [ "\$1" = a-fail ]; then exit 19; fi
exec "$REAL_FIND" "\$@"
EOF
chmod +x "$WORK/fake-find/find"
cases=$((cases + 1))
# shellcheck disable=SC2030,SC2031  # PATH is set for THIS subshell on purpose (and again for the root-gib driver below)
if ( PATH="$WORK/fake-find:$PATH"; hash -r; \
     payload_members "$WORK/find-failure-source" "$WORK/find-failure-target" >/dev/null ); then
  bad "payload_members masked a find failure inside its child loop"
fi

# The unmount helpers must name exactly the installer's own mount points, so a failed run reports a leftover the
# next run's guard would refuse, and never a look-alike path that belongs to something else.
sed -n '/^# BEGIN unmount helpers$/,/^# END unmount helpers$/p' \
  "$INSTALL" >"$WORK/unmount-helpers.sh"
# The helpers' own mount points; the case below fails if the installer ever moves them.
# shellcheck disable=SC2034  # read by the sourced helpers, not here
T=/mnt/drtarget
# shellcheck disable=SC2034  # read by the sourced helpers, not here
TOP=/mnt/drtop
# shellcheck disable=SC1091  # extracted from the installer under test
source "$WORK/unmount-helpers.sh"
# The real mount table must never be consulted: this file must not need a mount to run.
# shellcheck disable=SC2329  # the sourced helper calls it by name
findmnt() {  # shadows the program the sourced helper names
  printf '%s\n' /mnt/drtop /mnt/drtarget /mnt/drtarget/boot/efi /mnt/drtarget/home \
    /mnt/drtarget2 /mnt/drtopx /var/tmp/mnt/drtarget
}
# The status is captured in its own statement, never chained through `&& ... || ...`: the question here is what
# `mounts_left` returned, and an empty answer is a different fact from a status.
left=$(mounts_left); left_rc=$?
cases=$((cases + 1))
[ "$left_rc" = 0 ] || bad "mounts_left failed with status $left_rc on a readable mount table"
cases=$((cases + 1))
[ "$left" = "$(printf '/mnt/drtop\n/mnt/drtarget\n/mnt/drtarget/boot/efi\n/mnt/drtarget/home')" ] \
  || bad "mounts_left selected '$left'"
# No match is an empty answer to a question that was answered: still a success, so a caller can tell it apart
# from a mount table that could not be read at all.
# shellcheck disable=SC2329  # the sourced helper calls it by name
findmnt() { printf '%s\n' /var/tmp/elsewhere /mnt/drtarget-lookalike ; }  # no such mount point
left=$(mounts_left); left_rc=$?
cases=$((cases + 1))
[ "$left_rc" = 0 ] || bad "mounts_left failed with status $left_rc when nothing matched"
cases=$((cases + 1))
[ -z "$left" ] || bad "mounts_left reported a look-alike path as leftover: '$left'"
# A mount table that cannot be read must never look like "nothing is mounted": that would report a finished install
# as verified while nothing was checked.
# shellcheck disable=SC2329  # the sourced helper calls it by name
findmnt() { return 1; }  # the program fails, as it would with an unreadable table
left=$(mounts_left); left_rc=$?
cases=$((cases + 1))
[ "$left_rc" != 0 ] || bad "mounts_left reported success when findmnt failed, so nothing was verified"
cases=$((cases + 1))
[ -z "$left" ] || bad "mounts_left printed '$left' from a mount table it could not read"
cases=$((cases + 1))
grep -Fq "T=$T ; TOP=$TOP" "$INSTALL" \
  || bad "the installer no longer uses T=$T and TOP=$TOP, which this file's helpers assume"

# Both paths must unmount through the helper itself: the finished install refuses a leftover, and the EXIT trap
# reports one. Each call site is checked on its own body, so the case proves what its message says; searching the
# whole file for the helper's name would keep matching the dry-run trace after a real call had been removed.
sed -n '/^cleanup() {/,/^}$/p' "$INSTALL" >"$WORK/cleanup-body.sh"
cases=$((cases + 1))
grep -qx '  unmount_targets' "$WORK/cleanup-body.sh" \
  || bad "the EXIT trap cleanup does not unmount through the shared helper"
# The range is the top-level dry-run branch through the `trap - EXIT` line that disarms the trap: it carries the
# dry-run trace, the real call and the refusal, and an empty extract cannot make a case below pass on nothing.
# shellcheck disable=SC2016  # the single-quoted expression is the literal range sed is asked for, never an expansion
sed -n '/^if \[ "\$DRY" = 1 \]; then$/,/^trap - EXIT$/p' "$INSTALL" >"$WORK/finish-body.sh"
cases=$((cases + 1))
grep -qx '  unmount_targets' "$WORK/finish-body.sh" \
  || bad "a finished install does not unmount through the shared helper"
# Neither path may go back to inlining `umount`: the helper is then the only place that unmounts, so both paths
# always reach the verification that follows it. Exactly two such lines must live there.
cases=$((cases + 1))
[ "$(grep -c '^  umount ' "$WORK/unmount-helpers.sh")" = 2 ] \
  || bad "the shared helper no longer unmounts the target and the top level"
# The dry-run branch prints both unmounts because it runs neither of them; the real branch calls the helper.
cases=$((cases + 1))
[ "$(grep -c '^  run umount ' "$WORK/finish-body.sh")" = 2 ] \
  || bad "the dry-run trace no longer prints both unmounts"
cases=$((cases + 1))
grep -Fq 'still mounted after unmounting the target' "$INSTALL" \
  || bad "a finished install does not refuse a leftover mount"
cases=$((cases + 1))
grep -Fq 'still mounted after cleanup' "$INSTALL" \
  || bad "a failed install does not report a leftover mount"
cases=$((cases + 1))
grep -Fq 'could not read the mount table; the unmount could not be verified' "$INSTALL" \
  || bad "a failed install does not report that its unmount could not be verified"
cases=$((cases + 1))
grep -Fq 'cannot read the mount table; refusing to report a finished install as successful' "$INSTALL" \
  || bad "a finished install reports success without having read the mount table"

# A missing target program must be named before dr-state fails inside the chroot: the backend's programs are a
# derived list, and the check looks at the target's own PATH directories.
sed -n '/^# BEGIN target tool helpers$/,/^# END target tool helpers$/p' \
  "$INSTALL" >"$WORK/target-helpers.sh"
# shellcheck disable=SC1091  # extracted from the installer under test
source "$WORK/target-helpers.sh"
cases=$((cases + 1))
[ "$(target_tools_for grub 0)" = "grub-mkimage grub-editenv" ] \
  || bad "grub target tools are not derived"
# The signed chain copies Debian's two signed stages instead of building an image, so grub-mkimage is not a target
# tool there: requiring it would refuse an install that never runs it.
cases=$((cases + 1))
[ "$(target_tools_for grub 1)" = "grub-editenv" ] \
  || bad "signed grub target tools still require grub-mkimage"
cases=$((cases + 1))
[ "$(target_tools_for systemd-boot 0)" = "bootctl" ] || bad "systemd-boot target tools are not derived"
T=$WORK/target-root
mkdir -p "$T/usr/bin" "$T/usr/sbin"
touch "$T/usr/bin/bootctl" "$T/usr/sbin/grub-mkimage"
chmod +x "$T/usr/bin/bootctl" "$T/usr/sbin/grub-mkimage"
cases=$((cases + 1))
target_has bootctl || bad "target_has misses an installed program"
cases=$((cases + 1))
if target_has grub-editenv; then bad "target_has accepted a program the target does not install"; fi
cases=$((cases + 1))
grep -Fq 'the target has no ' "$INSTALL" \
  || bad "the installer does not refuse a missing target program by name"

for pair in \
  "etc/apt/apt.conf.d/80dr-state:644" \
  "etc/kernel/postinst.d/zz-dr-state:755" \
  "etc/kernel/postrm.d/zz-dr-state:755"; do
  path=${pair%:*}; want=${pair##*:}
  cases=$((cases + 1))
  got=$(stat -c %a "$PAYLOAD_TARGET/$path")
  [ "$got" = "$want" ] || bad "extracted hook $path mode is $got, want $want"
done

# The BLS override must precede debootstrap's systemd-boot/kernel package configuration; hook diversions and
# dr-state installation follow package installation but precede state capture and menu generation.
cases=$((cases + 1))
kd=$(grep -nF 'mkdir -p /mnt/drtarget/etc/kernel/install.d' "$WORK/sdboot.err" | cut -d: -f1)
kp=$(grep -nF 'ln -s /dev/null /mnt/drtarget/etc/kernel/install.d/90-loaderentry.install' "$WORK/sdboot.err" | cut -d: -f1)
dp=$(grep -nF 'debootstrap --include=linux-image-amd64,systemd-boot,systemd-boot-efi' "$WORK/sdboot.err" | cut -d: -f1)
bc=$(grep -nF 'install-systemd-boot' "$WORK/sdboot.err" | cut -d: -f1)
si=$(grep -nF 'initialize-state @os-000001-' "$WORK/sdboot.err" | cut -d: -f1)
dd=$(grep -nF 'mkdir -p /etc/kernel/dr-disabled' "$WORK/sdboot.err" | cut -d: -f1)
pi=$(grep -nF 'dpkg-divert --local --add --rename --divert /etc/kernel/dr-disabled/postinst-zz-systemd-boot' "$WORK/sdboot.err" | cut -d: -f1)
pr=$(grep -nF 'dpkg-divert --local --add --rename --divert /etc/kernel/dr-disabled/postrm-zz-systemd-boot' "$WORK/sdboot.err" | cut -d: -f1)
gm=$(grep -nF 'gen-menu --default @os-000001-' "$WORK/sdboot.err" | cut -d: -f1)
[ -n "$kd" ] && [ -n "$kp" ] && [ -n "$dp" ] && [ -n "$bc" ] && [ -n "$dd" ] && [ -n "$pi" ] && [ -n "$pr" ] && [ -n "$si" ] && [ -n "$gm" ] \
  && [ "$kd" -lt "$kp" ] && [ "$kp" -lt "$dp" ] && [ "$dp" -lt "$bc" ] \
  && [ "$bc" -lt "$dd" ] && [ "$dd" -lt "$pi" ] && [ "$pi" -lt "$pr" ] \
  && [ "$pr" -lt "$si" ] && [ "$si" -lt "$gm" ] \
  || bad "sdboot BLS override must precede debootstrap, and bootloader setup/state capture must precede gen-menu"
assert_payload_order sdboot "$WORK/sdboot.err"
assert_payload_order grub "$WORK/grub-default.err"

# --- --secure-boot: the signed chain (shim + signed GRUB) replaces the unsigned GRUB image ------------------
# The unsigned image is built by grub-mkimage inside the chroot: a Secure Boot firmware will not start it. With
# --secure-boot the same install instead writes Debian's shim (first stage) and its signed GRUB second stage. The
# unsigned package list above stays exactly as it is: this is a SECOND list for a second chain.
run_dry grub-secure --secure-boot --bootloader grub
assert_include secure-boot "$WORK/grub-secure.err" \
  linux-image-amd64,grub-efi-amd64-signed,shim-signed,btrfs-progs,initramfs-tools,systemd-sysv,dbus,dbus-user-session,libpam-systemd,python3,python3-cffi-backend,openssh-server,cloud-init,sudo,locales,ifupdown,isc-dhcp-client,dosfstools,ca-certificates
contains secure-boot-install-grub "$WORK/grub-secure.err" \
  'chroot /mnt/drtarget /usr/local/sbin/dr-state install-grub'
# The installed target records which chain it boots (signed-shim, or os for the unsigned image). The record is
# written in both modes, so a reader never has to infer the chain from what happens to be in /usr/lib. The value is
# the only content that write_file emits in a dry run, and the chmod trace names the file it lands in.
has_line secure-boot-chain-value "$WORK/grub-secure.out" 'signed-shim'
has_line unsigned-chain-value "$WORK/grub-default.out" 'os'
# The chain record is written in BOTH modes (D-E), so its absence is a defect in the unsigned path too; reading
# it must not be the way a reader guesses which chain was installed.
for f in grub-secure grub-default; do
  contains "chain-path-$f" "$WORK/$f.err" '+ chmod 644 /mnt/drtarget/etc/dr-boot-chain'
done
# The signed GRUB's embedded prefix is /EFI/debian, so that stub is the file the firmware chain reads; it
# delegates to the menu dr-state owns and regenerates. Nothing else may live in EFI/debian/grub.cfg.
contains secure-boot-delegator-uuid "$WORK/grub-secure.out" 'search --no-floppy --fs-uuid --set=root ESP-UUID'
contains secure-boot-delegator-target "$WORK/grub-secure.out" 'configfile /EFI/dr/grub.cfg'
contains secure-boot-delegator-dir "$WORK/grub-secure.err" '+ mkdir -p /mnt/drtarget/boot/efi/EFI/debian'
absent unsigned-no-delegator "$WORK/grub-default.out" 'configfile /EFI/dr/grub.cfg'
absent unsigned-no-signed-packages "$WORK/grub-default.err" 'shim-signed'
# Capture both streams together so the printed delegator payload can be ordered against the later chroot commands.
run_dry_trace grub-secure-order --secure-boot --bootloader grub
assert_signed_delegator_order grub-secure-order "$WORK/grub-secure-order.trace"
# Secure Boot has no systemd-boot second stage in this installer. Refuse by name, naming both choices, before
# anything (the zap included) has been written: the refusal is a policy decision about this install, not a failure
# discovered later on a disk that is already being rewritten.
cases=$((cases + 1))
if "$INSTALL" --dry-run --yes --device /dev/dr-not-used --secure-boot --bootloader systemd-boot \
    >"$WORK/secure-sdboot.out" 2>"$WORK/secure-sdboot.err"; then
  bad "--secure-boot was accepted together with --bootloader systemd-boot"
fi
refusal=$(grep -F 'install-btrfs: ' "$WORK/secure-sdboot.err" | head -n1 || true)
cases=$((cases + 1))
case "$refusal" in *grub*) ;; *) bad "--secure-boot + systemd-boot refusal does not name --bootloader grub: '$refusal'" ;; esac
cases=$((cases + 1))
case "$refusal" in *systemd-boot*) ;; *) bad "--secure-boot + systemd-boot refusal does not name systemd-boot: '$refusal'" ;; esac
absent secure-sdboot-not-zapped "$WORK/secure-sdboot.err" '+ sgdisk --zap-all'

cases=$((cases + 1))
if "$INSTALL" --dry-run --yes --device /dev/dr-not-used --bootloader grub2 >/dev/null 2>&1; then
  bad "invalid bootloader accepted"
fi

# --- --root-ssh-authorized-key is repeatable: every occurrence reaches the installer's own key list
run_dry keys-twice \
  --root-ssh-authorized-key 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIexampleKeyOne root@a' \
  --root-ssh-authorized-key 'ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQexampleKeyTwo root@b'
contains keys-twice-first "$WORK/keys-twice.out" 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIexampleKeyOne'
contains keys-twice-second "$WORK/keys-twice.out" 'ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQexampleKeyTwo'
# one bad occurrence refuses the whole run, by name, without echoing the value
SCREEN_BAD_KEY='command="x" ssh-rsa AAAA'
cases=$((cases + 1))
if "$INSTALL" --dry-run --yes --device /dev/dr-not-used \
  --root-ssh-authorized-key 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIexampleKeyOne root@a' \
  --root-ssh-authorized-key "$SCREEN_BAD_KEY" >"$WORK/keys-bad.out" 2>"$WORK/keys-bad.err"; then
  bad "a bad key among good ones was accepted"
fi
contains keys-bad-named "$WORK/keys-bad.err" '--root-ssh-authorized-key is not exactly one OpenSSH public key'
absent keys-bad-not-echoed "$WORK/keys-bad.err" 'command='

# --- --root-password-first-boot: exclusive with an explicit password, and what it writes when it is the choice
cases=$((cases + 1))
if "$INSTALL" --dry-run --yes --device /dev/dr-not-used \
  --root-password-first-boot --root-password secret >/dev/null 2>"$WORK/firstboot-pw.err"; then
  bad "--root-password-first-boot was accepted together with --root-password"
fi
contains firstboot-with-password-named "$WORK/firstboot-pw.err" '--root-password-first-boot is exclusive with --root-password and --root-password-hash'
absent firstboot-with-password-not-echoed "$WORK/firstboot-pw.err" '--root-password secret'
# shellcheck disable=SC2016  # literal crypt-shaped strings, never expansions
FP_HASH='$6$drsalt$0123456789abcdefghij'
# a fixed hash install is the other mode that must not install the first-boot pieces
run_dry hash-mode --root-password-hash "$FP_HASH"
cases=$((cases + 1))
if "$INSTALL" --dry-run --yes --device /dev/dr-not-used \
  --root-password-first-boot --root-password-hash "$FP_HASH" >/dev/null 2>"$WORK/firstboot-hash.err"; then
  bad "--root-password-first-boot was accepted together with --root-password-hash"
fi
contains firstboot-with-hash-named "$WORK/firstboot-hash.err" '--root-password-first-boot is exclusive'
# shellcheck disable=SC2016  # the literal hash is what the trace must not carry
absent firstboot-with-hash-not-echoed "$WORK/firstboot-hash.err" "$FP_HASH"
run_dry firstboot --root-password-first-boot
contains firstboot-flag "$WORK/firstboot.err" '/mnt/drtarget/etc/dr-firstboot-password.pending'
contains firstboot-flag-mode "$WORK/firstboot.err" '+ chmod 600 /mnt/drtarget/etc/dr-firstboot-password.pending'
contains firstboot-script "$WORK/firstboot.err" '+ write the first-boot generator to /mnt/drtarget/usr/local/sbin/dr-firstboot-password'
contains firstboot-script-mode "$WORK/firstboot.err" '+ chmod 755 /mnt/drtarget/usr/local/sbin/dr-firstboot-password'
contains firstboot-unit "$WORK/firstboot.err" '/mnt/drtarget/etc/systemd/system/dr-firstboot-password.service'
contains firstboot-unit-mode "$WORK/firstboot.err" '+ chmod 644 /mnt/drtarget/etc/systemd/system/dr-firstboot-password.service'
contains firstboot-profile "$WORK/firstboot.err" '/mnt/drtarget/etc/profile.d/dr-firstboot-password.sh'
contains firstboot-enable "$WORK/firstboot.err" 'systemctl enable dr-firstboot-password.service'
# no other mode installs the first-boot pieces: the default install keeps setting root's password itself. (The
# payload dry-run lists every member of files/, which is why the case names the flag and the unit, not the script.)
absent default-no-firstboot-flag "$WORK/grub-default.err" '/mnt/drtarget/etc/dr-firstboot-password.pending'
absent default-no-firstboot-unit "$WORK/grub-default.err" 'dr-firstboot-password.service'
absent hash-mode-no-firstboot-flag "$WORK/hash-mode.err" '/mnt/drtarget/etc/dr-firstboot-password.pending'
absent hash-mode-no-firstboot-unit "$WORK/hash-mode.err" 'dr-firstboot-password.service'

# --- the partition step: ESP + a root ENDING at ROOT_GIB, and the tail left FREE ----------------------------------
# The operator geometry of 2026-12-04: `-n2:0:0` (end of disk) left debian-install-v2 no tail to grow the root into and
# carve data/swap from. The dry-run trace is the only place the final geometry is visible without a disk, so every case
# below reads it. GPT's end sector is INCLUSIVE: ROOT_GIB GiB is 2097152 sectors of 512 B per GiB, so the last sector is
# one less, and nothing may be written after it.
run_dry root-gib-default
contains geometry-default-root-end "$WORK/root-gib-default.err" \
  '+ sgdisk -n1:0:+512M -t1:ef00 -c1:ESP -n2:0:20971519 -t2:8300 -c2:drroot /dev/dr-not-used'
# the old form `-n2:0:0` (p2 ending at the disk's end) is what left debian-install-v2 no tail at all: it must be gone
absent geometry-default-not-disk-end "$WORK/root-gib-default.err" '-n2:0:0'
absent geometry-default-no-tail-partition "$WORK/root-gib-default.err" '-n3:'
contains geometry-default-root-label "$WORK/root-gib-default.err" '-c2:drroot'
contains geometry-default-dry-says-unchecked "$WORK/root-gib-default.err" 'ROOT_GIB=10 is not checked against a device size'
run_dry root-gib-12 --root-gib 12
contains geometry-12-root-end "$WORK/root-gib-12.err" \
  '+ sgdisk -n1:0:+512M -t1:ef00 -c1:ESP -n2:0:25165823 -t2:8300 -c2:drroot /dev/dr-not-used'
run_dry root-gib-8 --root-gib 8
contains geometry-8-root-end "$WORK/root-gib-8.err" \
  '+ sgdisk -n1:0:+512M -t1:ef00 -c1:ESP -n2:0:16777215 -t2:8300 -c2:drroot /dev/dr-not-used'
run_dry root-gib-010 --root-gib 010
contains geometry-010-leading-zero-is-ten "$WORK/root-gib-010.err" -n2:0:20971519
absent geometry-010-not-octal "$WORK/root-gib-010.err" '-n2:0:16777215'   # 010 is ten, not octal eight
# the zap still comes first: an old table (whatever it said) must be gone before these two partitions are written
refuses_before_zap() { # refuses_before_zap LABEL ARGS...
  local label=$1; shift
  cases=$((cases + 1))
  if "$INSTALL" --dry-run --yes --device /dev/dr-not-used "$@" >"$WORK/$label.out" 2>"$WORK/$label.err"; then
    bad "$label: expected a refusal, got exit 0"; return
  fi
  # the refusal must land BEFORE the zap: a refused geometry must not leave a wiped table behind
  if grep -Fq '+ sgdisk --zap-all' "$WORK/$label.err"; then bad "$label: the refusal came after the zap"; fi
}
refuses_before_zap root-gib-below-min --root-gib 6
contains root-gib-below-min-names-the-key "$WORK/root-gib-below-min.err" 'ROOT_GIB=6 is below the minimum of 8 GiB'
refuses_before_zap root-gib-non-integer --root-gib 10.5
contains root-gib-non-integer-message "$WORK/root-gib-non-integer.err" 'ROOT_GIB must be a whole number of GiB'
refuses_before_zap root-gib-suffix --root-gib 10G
contains root-gib-suffix-message "$WORK/root-gib-suffix.err" 'ROOT_GIB must be a whole number of GiB'
refuses_before_zap root-gib-negative --root-gib -2
# An EXPLICITLY EMPTY value is not an absent one: the default is a policy choice for an absent value, never a stand-in
# for an empty --root-gib a caller supplied. It must be refused by name, before the zap, exactly like "10G".
refuses_before_zap root-gib-empty --root-gib ''
contains root-gib-empty-names-the-key "$WORK/root-gib-empty.err" 'ROOT_GIB must be a whole number of GiB'
# --- the device-dependent bound, EXECUTED: the installer's own geometry block ----------------------------------
# A dry run has no disk, so the size-dependent half of the rule never runs there. It is extracted between its BEGIN/END
# comments and run in a driver whose DEVICE is a stub path, whose `die` records the refusal, and whose blockdev is a stub
# on PATH that returns a scripted size (or fails). Nothing touches a device: the block only reads a number.
# shellcheck disable=SC2016  # the single-quoted sed range is literal source lines, never expansions
sed -n '/^# BEGIN root-gib geometry/,/^# END root-gib geometry/p' "$INSTALL" >"$WORK/root-gib.sh"
if [ ! -s "$WORK/root-gib.sh" ] || ! grep -Fq 'ROOT_GIB_TAIL_GIB' "$WORK/root-gib.sh"; then
  bad "root-gib-geometry: the BEGIN/END geometry block is gone from install-btrfs.sh"
else
  mkdir -p "$WORK/gib-bin"
  cat >"$WORK/gib-bin/blockdev" <<'EOF'
#!/bin/sh
if [ -n "${STUB_BLOCKDEV_FAIL:-}" ]; then exit 1; fi
[ -n "${STUB_BLOCKDEV_BYTES:-}" ] || exit 0   # a read that SUCCEEDS with nothing in it: unparsable output
printf '%s\n' "$STUB_BLOCKDEV_BYTES"
EOF
  chmod +x "$WORK/gib-bin/blockdev"
  cat >"$WORK/gib-driver.sh" <<'DRIVER'
#!/usr/bin/env bash
# Runs the installer's own geometry block with a scripted device size. The block's only device access is
# blockdev --getsize64, which the stub on PATH answers; nothing else here touches a device.
set -uo pipefail
GEO=$1; ROOT_GIB_ARG=$2; DRY_ARG=$3
DEVICE=/dev/dr-stub
DRY=$DRY_ARG
# `<unset>` models an ABSENT value (no --root-gib, no ROOT_GIB); every other argument is the value as given, empty included.
case "$ROOT_GIB_ARG" in
  '<unset>') unset ROOT_GIB ;;
  *) ROOT_GIB=$ROOT_GIB_ARG ;;
esac
die() { printf 'DIED %s\n' "$*"; exit 1; }
# shellcheck disable=SC1090  # the block is extracted from the installer by this test
. "$GEO"
printf 'GIB=%s END=%s\n' "$ROOT_GIB" "$ROOT_END_SECTOR"
DRIVER
  # gibcase LABEL ROOT_GIB_RAW DISK_GIB WANT(ok|refused|unchecked) WANT_TEXT [FAILFLAG]
  #   WANT_TEXT is the END sector for ok, the refusal text otherwise, the dry-run sentence for unchecked.
  #   DISK_GIB empty = blockdev writes nothing usable; FAILFLAG set = blockdev exits 1.
  # shellcheck disable=SC2031  # PATH is set for the driver (through env) on purpose
  gibcase() {
    local label=$1 raw=$2 disk_gib=$3 want=$4 text=$5 failflag=${6:-}
    local rc=0 out bytes=""
    [ -z "$disk_gib" ] || bytes=$((disk_gib * 1073741824))
    cases=$((cases + 1))
    # `env` gives the driver the stub PATH without changing this file's own environment
    out=$(env PATH="$WORK/gib-bin:$PATH" STUB_BLOCKDEV_BYTES=$bytes STUB_BLOCKDEV_FAIL="$failflag" \
      bash "$WORK/gib-driver.sh" "$WORK/root-gib.sh" "$raw" "${DRY_ARG:-0}" 2>&1) || rc=$?
    case "$want" in
      ok)
        [ "$rc" = 0 ] || { bad "$label: refused (rc=$rc): $out"; return; }
        [ "$(sed -n 's/.*END=//p' <<<"$out")" = "$text" ] \
          || { bad "$label: got ($out), want END=$text"; return; } ;;
      unchecked)
        [ "$rc" = 0 ] || { bad "$label: refused (rc=$rc): $out"; return; }
        grep -Fq -- "$text" <<<"$out" || bad "$label: the dry run does not say '$text': $out" ;;
      *)
        [ "$rc" != 0 ] || { bad "$label: accepted a geometry it must refuse ($out)"; return; }
        grep -Fq -- "$text" <<<"$out" || bad "$label: the refusal does not say '$text': $out" ;;
    esac
  }
  gibcase gib-default-fits-20GiB           '<unset>' 20 ok  20971519
  gibcase gib-empty-REFUSES               ''   20 refused   'ROOT_GIB must be a whole number of GiB'
  gibcase gib-12-fits-20GiB               '12' 20 ok        25165823
  gibcase gib-at-max-fits-exactly         '15' 20 ok        31457279
  gibcase gib-18-above-max-REFUSES        '18' 20 refused   'ROOT_GIB=18 is above the maximum of 15 GiB'
  gibcase gib-8-needs-a-13GiB-device-REFUSES '8' 12 refused 'ROOT_GIB needs a target of at least 13 GiB'
  gibcase gib-barely-fits                 '8' 13 ok        16777215
  gibcase gib-default-above-a-small-device-REFUSES '<unset>' 12 refused 'needs a target of at least 13 GiB'
  gibcase gib-leading-zero-is-decimal     '010' 20 ok      20971519
  gibcase gib-device-size-unreadable-REFUSES '10' 20 refused 'cannot read the size of /dev/dr-stub' fail
  gibcase gib-device-size-unparsable-REFUSES '10' '' refused 'blockdev returned an unreadable size' ''
fi

[ "$fail" = 0 ] && echo "test-install-btrfs-bootloader: OK ($cases cases)"
exit "$fail"
