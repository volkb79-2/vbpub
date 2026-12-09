#!/usr/bin/env bash
# Offline test of install-btrfs.sh's cloud-init identity and boot contract (DR-154, DR-189, DR-195): cloud-init stays
# installed and can reach its config stage, no DHCP server can hold the boot open for minutes, the DHCP path remains
# enabled, the no-seed line is printed exactly once per boot, and nothing here touches the first-boot password flag.
#
# Nothing in this file needs a disk, a mount, a chroot or this machine's /etc: the installer's own helpers are extracted
# and driven against a temporary target, and the installed seed-report script is run against a temporary root through its
# own DR_CLOUD_INIT_ROOT hook (the same shape the first-boot generator's DR_FIRSTBOOT_ROOT has).
#
# What only a booted system can prove is named in the report, not asserted here: that cloud-init's four units are
# enabled, that NoCloud is really searched first, and that the line appears on a real serial console.
set -uo pipefail
umask 077
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL=$HERE/install-btrfs.sh
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
fail=0
cases=0
bad() { echo "FAIL $*"; fail=1; }
ok_case() { cases=$((cases + 1)); }
assert_rc() { # assert_rc LABEL WANT_RC GOT_RC
  ok_case
  [ "$2" = "$3" ] || bad "$1: exit $3, want $2"
}

# --- the installer's primitives, lifted as the other offline tests do ------------------------------------------------
# A full install needs a disk, mounts and a chroot; these are the two primitives the cloud-init helpers use, plus an
# ownership assertion that is RECORDED instead of performed (the lane's user cannot chown to root).
DRY=0
OWN_LOG=$WORK/own.log
: >"$OWN_LOG"
# shellcheck disable=SC2317  # reached through the extracted installer helpers, which shellcheck cannot follow
die() { echo "install-btrfs: $*" >&2; exit 1; }
# shellcheck disable=SC2317
run() { echo "+ $*" >&2; [ "$DRY" = 1 ] || "$@"; }
# shellcheck disable=SC2317
write_file() { if [ "$DRY" = 1 ]; then cat; else cat >"$1"; fi; }
# shellcheck disable=SC2317
own_target() { printf '%s\n' "$*" >>"$OWN_LOG"; }
# shellcheck disable=SC2317
chroot() { printf 'chroot %s\n' "$*" >&2; return 0; }   # `systemctl enable` inside the target: recorded, not run

# --- the debootstrap include list carries cloud-init and no grow-on-boot helper --------------------------------------
# cloud-init is what a later debian-install-v2 run needs (/usr/bin/cloud-init for `cloud-init clean`, the first boot of
# the installed system). cloud-initramfs-growroot is NOT wanted: the root's size is the installer's and later v2's
# decision (v2 writes its own 99-debian-install-v2-root-cap.cfg when it caps the root).
include_list=$(awk '/^run debootstrap --include=/ { sub(/^run debootstrap --include=/, ""); sub(/ "\$SUITE".*$/, ""); print }' "$INSTALL")
ok_case
[ -n "$include_list" ] || bad "the installer no longer carries the debootstrap --include line this test reads"
has_pkg() { case ",$include_list," in *",$1,"*) return 0 ;; *) return 1 ;; esac; }
ok_case
has_pkg cloud-init || bad "cloud-init is not in the debootstrap include list ($include_list)"
ok_case
has_pkg isc-dhcp-client || bad "isc-dhcp-client is not in the debootstrap include list ($include_list)"
ok_case
has_pkg cloud-initramfs-growroot \
  && bad "cloud-initramfs-growroot is in the debootstrap include list: growth is debian-install-v2's decision, not a boot hook's"

# --- the two extracted sections ------------------------------------------------------------------------------------
sed -n '/^# BEGIN cloud-init identity$/,/^# END cloud-init identity$/p' "$INSTALL" >"$WORK/cloud.sh"
sed -n '/^# BEGIN network boot policy$/,/^# END network boot policy$/p' "$INSTALL" >"$WORK/network.sh"
sed -n '/^# BEGIN first-boot password helpers$/,/^# END first-boot password helpers$/p' "$INSTALL" >"$WORK/firstboot.sh"
ok_case
grep -Fq 'install_cloud_init_identity() {' "$WORK/cloud.sh" \
  || bad "the installer carries no cloud-init identity section"
ok_case
grep -Fq 'install_network_boot_policy() {' "$WORK/network.sh" \
  || bad "the installer carries no network boot policy section"
ok_case
# shellcheck disable=SC2016  # '$T' is the installer's literal text, not an expansion here
grep -Fqx 'install_cloud_init_identity "$T"' "$INSTALL" \
  || bad "the cloud-init identity is never installed (no 'install_cloud_init_identity \"\$T\"' line in the installer)"
ok_case
# shellcheck disable=SC2016  # '$T' is the installer's literal text, not an expansion here
grep -Fqx 'install_network_boot_policy "$T"' "$INSTALL" \
  || bad "the network boot policy is never installed (no 'install_network_boot_policy \"\$T\"' line in the installer)"
# shellcheck disable=SC1090,SC1091  # extracted from the installer under test
source "$WORK/cloud.sh"
# shellcheck disable=SC1091
source "$WORK/network.sh"
# shellcheck disable=SC1091
source "$WORK/firstboot.sh"

TARGET=$WORK/target
mkdir -p "$TARGET"
mkdir -p "$TARGET/etc/dhcp"
mkdir -p "$TARGET/etc/default"
cat >"$TARGET/etc/default/networking" <<'NETWORKING_PACKAGE_CONFIG'
# Debian ifupdown package configuration fixture.
CONFIGURE_INTERFACES=yes
WAIT_ONLINE_METHOD=ifup
NETWORKING_PACKAGE_CONFIG
cat >"$TARGET/etc/dhcp/dhclient.conf" <<'DHCLIENT_PACKAGE_CONFIG'
# Debian isc-dhcp-client package configuration fixture.
option rfc3442-classless-static-routes code 121 = array of unsigned integer 8;
send host-name = gethostname();
request subnet-mask, broadcast-address, time-offset, routers,
        domain-name, domain-name-servers, domain-search, host-name,
        rfc3442-classless-static-routes, ntp-servers;
timeout 300;
retry 300;
DHCLIENT_PACKAGE_CONFIG
: >"$OWN_LOG"
if declare -F install_network_boot_policy >/dev/null; then
  network_rc=0
  install_network_boot_policy "$TARGET" >"$WORK/network.out" 2>"$WORK/network.err" || network_rc=$?
else
  network_rc=127
fi
assert_rc network-boot-policy-installed 0 "$network_rc"

# No-DHCP boot policy: assert the emitted DHCP acquisition timers, networking.service cap, provider ordering, and
# post-configuration interface check. The generated timer is the behavior contract; real-image evidence separately
# checks the installed client, service timeout, and late-DHCP recovery.
NETWORK_IFACES_PATH=$TARGET/etc/network/interfaces.d/eth0
DHCLIENT_CFG_PATH=$TARGET/etc/dhcp/dhclient.conf
WAIT_ONLINE_CFG_PATH=$TARGET/etc/default/networking
NETWORKING_DROPIN_PATH=$TARGET/etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf
WAIT_ONLINE_DROPIN_PATH=$TARGET/etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf
CLOUD_INIT_NETWORK_DROPIN_PATH=$TARGET/etc/systemd/system/cloud-init-network.service.d/10-dr-network-timeout.conf
printf 'auto eth0\niface eth0 inet dhcp\n' >"$WORK/want-interfaces"
ok_case
cmp -s "$WORK/want-interfaces" "$NETWORK_IFACES_PATH" \
  || bad "/etc/network/interfaces.d/eth0 does not retain the eth0 DHCP interface exactly"
awk '$1 == "timeout" || $1 == "retry" { print }' "$DHCLIENT_CFG_PATH" >"$WORK/got-dhclient"
printf '%s\n' 'timeout 15;' 'retry 15;' >"$WORK/want-dhclient"
ok_case
cmp -s "$WORK/want-dhclient" "$WORK/got-dhclient" \
  || bad "/etc/dhcp/dhclient.conf does not set only the 15-second ISC DHCP acquisition timeout and retry"
for directive in 'send host-name = gethostname();' 'rfc3442-classless-static-routes' 'domain-name-servers'; do
  ok_case
  grep -Fq -- "$directive" "$DHCLIENT_CFG_PATH" \
    || bad "/etc/dhcp/dhclient.conf lost packaged directive '$directive'"
done
[ "$(grep -Fc '# BEGIN install-btrfs.sh dhclient timers' "$DHCLIENT_CFG_PATH")" = 1 ] \
  || bad "/etc/dhcp/dhclient.conf does not carry exactly one managed timer block"
for path in etc/network/interfaces.d/eth0 etc/dhcp/dhclient.conf etc/default/networking \
    etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf \
    etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf; do
  cp "$TARGET/$path" "$WORK/first-${path//\//_}"
done
install_network_boot_policy "$TARGET" >"$WORK/network-repeat.out" 2>"$WORK/network-repeat.err"
for path in etc/network/interfaces.d/eth0 etc/dhcp/dhclient.conf etc/default/networking \
    etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf \
    etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf; do
  ok_case
  cmp -s "$WORK/first-${path//\//_}" "$TARGET/$path" \
    || bad "reapplying network boot policy changes /$path"
done
for directive in 'CONFIGURE_INTERFACES=yes' 'WAIT_ONLINE_METHOD=ifup'; do
  ok_case
  grep -Fqx -- "$directive" "$WAIT_ONLINE_CFG_PATH" \
    || bad "/etc/default/networking lost packaged directive '$directive'"
done
ok_case
[ "$(grep -Fc '# BEGIN install-btrfs.sh wait-online' "$WAIT_ONLINE_CFG_PATH")" = 1 ] \
  || bad "/etc/default/networking does not carry exactly one managed wait-online block"
ok_case
[ "$(grep -Fc '# END install-btrfs.sh wait-online' "$WAIT_ONLINE_CFG_PATH")" = 1 ] \
  || bad "/etc/default/networking does not close exactly one managed wait-online block"
awk '
  /^# BEGIN install-btrfs.sh wait-online$/ { managed = 1; next }
  managed && /^# END install-btrfs.sh wait-online$/ { managed = 0; next }
  managed { print }
' "$WAIT_ONLINE_CFG_PATH" >"$WORK/got-managed-wait-online"
printf '%s\n' 'WAIT_ONLINE_TIMEOUT=5' >"$WORK/want-managed-wait-online"
ok_case
cmp -s "$WORK/want-managed-wait-online" "$WORK/got-managed-wait-online" \
  || bad "/etc/default/networking managed block does not set only the five-second configured-interface wait-online bound"
printf '%s\n' '[Service]' 'TimeoutStartSec=20s' 'TimeoutStopSec=2s' >"$WORK/want-networking-dropin"
ok_case
cmp -s "$WORK/want-networking-dropin" "$NETWORKING_DROPIN_PATH" \
  || bad "/etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf does not allow the full 15-second DHCP window plus a five-second margin"
printf '%s\n' '[Unit]' 'After=networking.service' >"$WORK/want-wait-online-dropin"
ok_case
cmp -s "$WORK/want-wait-online-dropin" "$WAIT_ONLINE_DROPIN_PATH" \
  || bad "/etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf does not order the interface-state check after networking.service"
ok_case
grep -Fqx "chroot $TARGET systemctl enable ifupdown-wait-online.service" "$WORK/network.err" \
  || bad "the installer does not enable Trixie's ifupdown-wait-online.service provider"
for path in etc/network/interfaces.d/eth0 etc/dhcp/dhclient.conf etc/default/networking \
    etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf \
    etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf; do
  ok_case
  grep -Fqx "$TARGET/$path" "$OWN_LOG" || bad "the installer does not assert root ownership of /$path"
  ok_case
  [ "$(stat -c %a "$TARGET/$path" 2>/dev/null)" = 644 ] \
    || bad "/$path mode is $(stat -c %a "$TARGET/$path" 2>/dev/null), want 644"
done

: >"$OWN_LOG"
install_cloud_init_identity "$TARGET" >"$WORK/cloud.out" 2>"$WORK/cloud.err"
assert_rc cloud-init-identity-installed 0 $?
for path in "$TARGET/$CLOUD_CFG" "$TARGET/$CLOUD_INIT_NETWORK_DROPIN" \
    "$TARGET/$CLOUD_REPORT_SCRIPT" "$TARGET/$CLOUD_REPORT_UNIT"; do
  cp "$path" "$WORK/first-$(basename "$path")"
done
install_cloud_init_identity "$TARGET" >"$WORK/cloud-repeat.out" 2>"$WORK/cloud-repeat.err"
assert_rc cloud-init-identity-reinstalled 0 $?
for path in "$TARGET/$CLOUD_CFG" "$TARGET/$CLOUD_INIT_NETWORK_DROPIN" \
    "$TARGET/$CLOUD_REPORT_SCRIPT" "$TARGET/$CLOUD_REPORT_UNIT"; do
  ok_case
  cmp -s "$WORK/first-$(basename "$path")" "$path" \
    || bad "reapplying cloud-init identity changes $path"
done

CFG=$TARGET/$CLOUD_CFG
REPORT=$TARGET/$CLOUD_REPORT_SCRIPT
UNIT=$TARGET/$CLOUD_REPORT_UNIT
ok_case
[ -f "$CFG" ] || bad "the installer wrote no /$CLOUD_CFG"
ok_case
[ "$(stat -c %a "$CFG")" = 644 ] || bad "/$CLOUD_CFG mode is $(stat -c %a "$CFG" 2>/dev/null), want 644"
for path in "$TARGET/$CLOUD_INIT_NETWORK_DROPIN" "$TARGET/$CLOUD_REPORT_UNIT"; do
  ok_case
  [ "$(stat -c %a "$path" 2>/dev/null)" = 644 ] \
    || bad "$path mode is $(stat -c %a "$path" 2>/dev/null), want 644"
done
# DR-154's four values, each asserted as the exact line the file must carry: a value left out (or left at cloud-init's
# default, which is what DR-154 exists to prevent) has to fail here.
for line in 'ssh_deletekeys: false' 'ssh_pwauth: false' 'disable_root: true' \
            'datasource_list: [ NoCloud, None ]' 'growpart: {mode: off}' 'resize_rootfs: false' \
            '    lock_passwd: true' '    shell: /bin/bash' '    name: debian'; do
  ok_case
  grep -Fqx -- "$line" "$CFG" || bad "/$CLOUD_CFG does not carry '$line'"
done
# Cloud-init keeps reading NoCloud user-data, including runcmd, while network configuration stays with ifupdown. The
# packaged cloud-config.service ordering is retained; its real ifupdown provider is enabled and bounded above.
ok_case
[ ! -e "$TARGET/etc/systemd/system/cloud-config.service.d/10-dr-no-network-online.conf" ] \
  || bad "the installer writes a cloud-config drop-in that cannot remove vendor After= or Wants= dependencies"
printf '%s\n' '[Service]' 'TimeoutStartSec=12s' 'TimeoutStopSec=2s' >"$WORK/want-cloud-init-network-dropin"
ok_case
cmp -s "$WORK/want-cloud-init-network-dropin" "$CLOUD_INIT_NETWORK_DROPIN_PATH" \
  || bad "/etc/systemd/system/cloud-init-network.service.d/10-dr-network-timeout.conf does not cap startup and shutdown at 12 and 2 seconds"
ok_case
grep -Fqx 'network: {config: disabled}' "$CFG" \
  || bad "/$CLOUD_CFG does not leave interface configuration to ifupdown while keeping cloud-init user-data enabled"
ok_case
[ ! -e "$TARGET/etc/cloud/cloud-init.disabled" ] \
  || bad "the installer disables cloud-init, so a NoCloud seed runcmd cannot run"
ok_case
if grep -Eq '^cloud_config_modules:' "$CFG"; then
  bad "/$CLOUD_CFG overrides cloud-init's cloud_config_modules list, so the packaged runcmd module may no longer run"
fi
# The values cloud-init would use instead must not appear: ssh_deletekeys true would regenerate the host keys every pin
# recorded beside the image (DR-147) names, and ssh_pwauth true / disable_root false would reopen password login.
for wrong in 'ssh_deletekeys: true' 'ssh_pwauth: true' 'disable_root: false'; do
  ok_case
  grep -Fqx -- "$wrong" "$CFG" && bad "/$CLOUD_CFG carries '$wrong', which is the cloud-init default DR-154 refuses"
done
ok_case
grep -Fq -- '99-dr.cfg' "$CFG" || grep -Fq -- 'cloud-init' "$CFG" \
  || bad "/$CLOUD_CFG does not say what it is"

# --- the values the installer DELIBERATELY does not set must stay unset (DR-183's decision, made load-bearing) ------
# Debian's packaged /etc/cloud/cloud.cfg already carries, under the same `system_info.default_user`, `gecos: Debian` and
# `sudo: ["ALL=(ALL) NOPASSWD:ALL"]`, and a file in cloud.cfg.d is merged AHEAD of it, so a value written here would
# override Debian's. The installer sets exactly the three values above and nothing else: that is why the gecos and the
# sudo rule survive as Debian wrote them, which is the decision the operator made: adhere to Debian's own cloud-image
# defaults. What is still unobserved is the ACCOUNT the inherited rule names on a first boot, so a fourth key appearing
# here would silently change the very value that decision is about, which is what these cases catch. They do not and
# cannot prove what /etc/sudoers.d/90-cloud-init-users holds on a booted target (DR-183 is parked for that observation).
# The block is read structurally, not by matching whole lines: the three shipped keys are counted inside it, so any
# extra key - `gecos`, `sudo`, `groups`, or one nobody has thought of - fails here without the test knowing its name.
default_user_block=$(awk '
  /^system_info:$/ { in_si = 1; next }
  in_si && /^  default_user:$/ { in_du = 1; next }
  in_du && !/^    / { in_du = 0; in_si = 0 }
  in_du && /^    [^#[:space:]][^:]*:/ { sub(/^    /, ""); sub(/:.*/, ""); print }
  in_si && !/^  / { in_si = 0 }
' "$CFG")
cases=$((cases + 1))
[ -n "$default_user_block" ] || bad "/$CLOUD_CFG carries no system_info.default_user block, so the default account's values are inherited rather than stated (DR-154)"
ok_case
printf '%s\n' "$default_user_block" | grep -qx 'name' || bad "/$CLOUD_CFG's default_user block does not set name"
ok_case
printf '%s\n' "$default_user_block" | grep -qx 'lock_passwd' || bad "/$CLOUD_CFG's default_user block does not set lock_passwd"
ok_case
printf '%s\n' "$default_user_block" | grep -qx 'shell' || bad "/$CLOUD_CFG's default_user block does not set shell"
for key in gecos sudo groups gecos2 uids; do
  ok_case
  if printf '%s\n' "$default_user_block" | grep -qx "$key"; then
    bad "/$CLOUD_CFG's default_user block sets '$key'; the installer sets exactly name, lock_passwd and shell, so Debian's own gecos (Debian) and sudo rule (ALL=(ALL) NOPASSWD:ALL) survive as the decision to keep Debian's defaults requires (DR-183)"
  fi
done
ok_case
[ "$(printf '%s\n' "$default_user_block" | grep -c .)" = 3 ] \
  || bad "/$CLOUD_CFG's default_user block sets $(printf '%s\n' "$default_user_block" | grep -c .) keys ($(printf '%s\n' "$default_user_block" | tr '\n' ' ')), want exactly the 3 the code documents (name, lock_passwd, shell); a fourth key silently overrides a Debian default the operator's decision keeps intact (DR-183)"
owned() { # owned PATH -> the installer asserted root:root on it (through its run/own_target helpers)
  # In this file `own_target` is the recorder, so each of its lines is the absolute path it was given, and the install
  # path is relative to the target: the line must END with "/PATH".
  # The long-valued assignment (`-v want=...`) is spelled out: a short form such as `-v p="/x"` makes awk split the value
  # into two of its own arguments, and the comparison then silently matches nothing.
  awk -v want="/$1" 'length($1) >= length(want) &&
    substr($1, length($1) - length(want) + 1) == want { found = 1 }
    END { exit !found }' "$OWN_LOG"
}
ok_case
owned "$CLOUD_CFG" || bad "the installer did not own /$CLOUD_CFG"
ok_case
owned "$CLOUD_INIT_NETWORK_DROPIN" || bad "the installer did not own /$CLOUD_INIT_NETWORK_DROPIN"
ok_case
owned "$CLOUD_REPORT_SCRIPT" || bad "the installer did not own /$CLOUD_REPORT_SCRIPT"
ok_case
owned "$CLOUD_REPORT_UNIT" || bad "the installer did not own /$CLOUD_REPORT_UNIT"

# --- the first-boot unit: installed by its own function, and still ordered before the getty ------------------------
install_first_boot_password "$TARGET" >/dev/null 2>&1
assert_rc first-boot-installed-again 0 $?
for path_mode in "$TARGET/$FIRSTBOOT_FLAG:600" "$TARGET/$FIRSTBOOT_SCRIPT:755" \
    "$TARGET/$FIRSTBOOT_UNIT:644" "$TARGET/$FIRSTBOOT_PROFILE:644"; do
  path=${path_mode%:*}
  want_mode=${path_mode##*:}
  ok_case
  [ "$(stat -c %a "$path" 2>/dev/null)" = "$want_mode" ] \
    || bad "$path mode is $(stat -c %a "$path" 2>/dev/null), want $want_mode"
done

# --- the no-seed report: a script, a unit, and ONE line per boot ----------------------------------------------------
ok_case
[ -f "$REPORT" ] || bad "the installer wrote no /$CLOUD_REPORT_SCRIPT (nothing would print the no-seed line)"
ok_case
[ -x "$REPORT" ] || bad "/$CLOUD_REPORT_SCRIPT is not executable; systemd cannot run it"
ok_case
[ "$(stat -c %a "$REPORT")" = 755 ] || bad "/$CLOUD_REPORT_SCRIPT mode is $(stat -c %a "$REPORT" 2>/dev/null), want 755"
ok_case
[ "$(head -n 1 "$REPORT")" = '#!/bin/sh' ] || bad "the report script does not start with a POSIX sh shebang"
ok_case
sh -n "$REPORT" || bad "the written report script does not parse as a POSIX sh script"
ok_case
[ -f "$UNIT" ] || bad "the installer wrote no /$CLOUD_REPORT_UNIT"
for line in '[Unit]' '[Service]' 'Type=oneshot' 'StandardOutput=journal+console' \
            'StandardError=journal+console' "ExecStart=/$CLOUD_REPORT_SCRIPT" '[Install]' \
            'WantedBy=multi-user.target' 'After=cloud-init-local.service'; do
  ok_case
  grep -Fqx -- "$line" "$UNIT" || bad "/$CLOUD_REPORT_UNIT does not carry the required unit directive '$line'"
done
ok_case
if grep -Eq '^(After|Wants|Requires)=.*cloud-final\.service([[:space:]]|$)' "$UNIT"; then
  bad "/$CLOUD_REPORT_UNIT depends on cloud-final.service and can recreate its ordering cycle"
fi
ok_case
grep -Fq 'systemctl enable dr-cloud-init-seed-report.service' "$WORK/cloud.err" \
  || bad "the installer does not enable the no-seed report unit"
# The first-boot generator must not be starved by cloud-init ordering: it runs before getty-pre.target and needs no
# network, so it carries no After=cloud-* line of its own.
ok_case
if grep -Eq '^After=(cloud|network-online)' "$TARGET/$FIRSTBOOT_UNIT"; then
  bad "the first-boot password unit is ordered after a cloud-init or network unit, which would delay the password"
fi
ok_case
grep -Fqx 'Before=getty-pre.target' "$TARGET/$FIRSTBOOT_UNIT" \
  || bad "the first-boot password unit no longer runs before getty-pre.target"

# --- the no-seed line's behaviour, run against a temporary root ---------------------------------------------------
# Three states, each with exactly ONE line and exit 0: a seed was used, cloud-init recorded no datasource, and
# cloud-init-local did not publish a result (as on a seedless boot where the generator does not run that producer).
report_root_with_cloud_id() { # report_root_with_cloud_id NAME CLOUD_ID -> a temporary root whose cloud-id says that
  local root=$WORK/root-$1
  mkdir -p "$root/run/cloud-init"
  printf '%s\n' "$2" >"$root/run/cloud-init/cloud-id"
  printf '%s\n' "$root"
}
report_run() { # report_run NAME -> $WORK/NAME.out/.err; sets REPORT_RC and REPORT_ROOT
  local name=$1 root=$WORK/root-$1
  mkdir -p "$root"
  REPORT_ROOT=$root
  REPORT_RC=0
  DR_CLOUD_INIT_ROOT=$root "$REPORT" >"$WORK/$name.out" 2>"$WORK/$name.err" || REPORT_RC=$?
}
report_case() { # report_case NAME WANT_TEXT [FORBIDDEN_TEXT]
  ok_case
  [ "$REPORT_RC" = 0 ] || bad "no-seed-report-$1: exit $REPORT_RC, want 0"
  ok_case
  lines=$(wc -l <"$WORK/$1.out")
  [ "$lines" = 1 ] || bad "no-seed-report-$1: the report printed $lines lines, want exactly 1"
  ok_case
  grep -Fq -- "$2" "$WORK/$1.out" || bad "no-seed-report-$1: the line does not say '$2' ($(cat "$WORK/$1.out" | tr '\n' ' '))"
  if [ -n "${3:-}" ]; then
    ok_case
    grep -Fq -- "$3" "$WORK/$1.out" && bad "no-seed-report-$1: the line also says '$3'"
  fi
}

seed_root=$(report_root_with_cloud_id seed nocloud)
REPORT_RC=0
DR_CLOUD_INIT_ROOT=$seed_root "$REPORT" >"$WORK/seed.out" 2>"$WORK/seed.err" || REPORT_RC=$?
report_case seed "cloud-init used the datasource 'nocloud'" 'no seed found'

none_root=$(report_root_with_cloud_id none none)
REPORT_RC=0
DR_CLOUD_INIT_ROOT=$none_root "$REPORT" >"$WORK/none.out" 2>"$WORK/none.err" || REPORT_RC=$?
report_case none 'no seed found'

report_run missing_result
DR_CLOUD_INIT_ROOT=$REPORT_ROOT "$REPORT" >"$WORK/missing_result.out" 2>"$WORK/missing_result.err"; REPORT_RC=$?
report_case missing_result 'cloud-init-local did not publish a datasource decision' 'still searching'

# The report must not touch the first-boot flag: while it exists every boot regenerates root's password, and a second
# producer (a seed, a unit, this script) is exactly what DR-154's warning forbids.
report_run flag
mkdir -p "$REPORT_ROOT/etc"
printf 'set by install-btrfs.sh --root-password-first-boot\n' >"$REPORT_ROOT/etc/dr-firstboot-password.pending"
DR_CLOUD_INIT_ROOT=$REPORT_ROOT "$REPORT" >"$WORK/flag.out" 2>"$WORK/flag.err"; REPORT_RC=$?
ok_case
[ -f "$REPORT_ROOT/etc/dr-firstboot-password.pending" ] || bad "the no-seed report removed the first-boot password flag"
ok_case
grep -Fq 'dr-firstboot-password.pending' "$WORK/flag.out" && bad "the no-seed report mentions the first-boot flag on the console"

# --- the installer's no-password drop-in still sorts FIRST: sshd keeps the first value it reads ---------------------
# cloud-init writes its own drop-in (50-cloud-init.conf) when ssh_pwauth is false and disable_root is true. The installer's
# 00-dr-no-password.conf must sort before it under the C locale sshd uses, or the value cloud-init writes would win.
first_dropin=$(printf '%s\n%s\n' 00-dr-no-password.conf 50-cloud-init.conf | LC_ALL=C sort | head -n1)
ok_case
[ "$first_dropin" = 00-dr-no-password.conf ] \
  || bad "sshd would read '$first_dropin' first, so cloud-init's drop-in would decide password login (DR-150)"

# --- a dry run writes nothing ------------------------------------------------------------------------------------
DRY=1
TARGET_DRY=$WORK/target-dry
mkdir -p "$TARGET_DRY"
: >"$OWN_LOG"
install_cloud_init_identity "$TARGET_DRY" >"$WORK/cloud-dry.out" 2>"$WORK/cloud-dry.err"
assert_rc cloud-init-identity-dry-run 0 $?
ok_case
[ ! -e "$TARGET_DRY/$CLOUD_CFG" ] || bad "a dry run wrote /$CLOUD_CFG"
ok_case
[ ! -e "$TARGET_DRY/$CLOUD_REPORT_SCRIPT" ] || bad "a dry run wrote /$CLOUD_REPORT_SCRIPT"
ok_case
grep -Fq 'ssh_deletekeys: false' "$WORK/cloud-dry.out" \
  || bad "a dry run does not print the cloud-init config it would write"
DRY=0

[ "$fail" = 0 ] || exit 1
echo "test-install-btrfs-cloud-init: OK ($cases cases)"
