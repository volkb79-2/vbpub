#!/usr/bin/env bash
# Offline test of install-zfs.sh's bounded DHCP boot policy (DR-189 parity): the ZFS image must carry the same no-DHCP
# boot bound install-btrfs.sh already installs - `auto` (not allow-hotplug) interface declaration, 15-second ISC DHCP
# acquisition timers, a 20-second networking.service cap, ifupdown-wait-online ordered after networking.service, and the
# provider enabled. Nothing here needs a disk, a mount, a chroot or this machine's /etc: the installer's own helper is
# extracted and driven against a temporary target.
set -uo pipefail
umask 077
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL=$HERE/install-zfs.sh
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
# A full install needs a disk, mounts and a chroot; these are the primitives the boot-policy helper uses.
DRY=0
# shellcheck disable=SC2317  # reached through the extracted installer helper, which shellcheck cannot follow
die() { echo "install-zfs: $*" >&2; exit 1; }
# shellcheck disable=SC2317
run() { echo "+ $*" >&2; [ "$DRY" = 1 ] || "$@"; }
# shellcheck disable=SC2317
write_file() { if [ "$DRY" = 1 ]; then cat; else cat >"$1"; fi; }
# shellcheck disable=SC2317
chroot() { printf 'chroot %s\n' "$*" >&2; return 0; }   # `systemctl enable` inside the target: recorded, not run

# --- the extracted section ------------------------------------------------------------------------------------------
sed -n '/^# BEGIN network boot policy$/,/^# END network boot policy$/p' "$INSTALL" >"$WORK/network.sh"
ok_case
grep -Fq 'install_zfs_network_boot_policy() {' "$WORK/network.sh" \
  || bad "the installer carries no network boot policy section"
ok_case
# shellcheck disable=SC2016  # '$T' and '$NETWORK_INTERFACE' are the installer's literal text, not expansions here
grep -Fqx 'install_zfs_network_boot_policy "$T" "$NETWORK_INTERFACE"' "$INSTALL" \
  || bad "the network boot policy is never installed (no 'install_zfs_network_boot_policy \"\$T\" \"\$NETWORK_INTERFACE\"' line in the installer)"
# shellcheck disable=SC1090,SC1091  # extracted from the installer under test
source "$WORK/network.sh"

TARGET=$WORK/target
mkdir -p "$TARGET/etc/network"
mkdir -p "$TARGET/etc/dhcp"
mkdir -p "$TARGET/etc/default"
# zfs-network-config.sh renders the whole /etc/network/interfaces file before the policy runs; this fixture is the
# exact output it emits for the detected interface (auto, not allow-hotplug).
printf 'auto enp0s1\niface enp0s1 inet dhcp\n' >"$TARGET/etc/network/interfaces"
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
install_zfs_network_boot_policy "$TARGET" enp0s1 >"$WORK/network.out" 2>"$WORK/network.err"
assert_rc network-boot-policy-installed 0 $?

# No-DHCP boot policy: assert the emitted DHCP acquisition timers, networking.service cap, provider ordering, and
# post-configuration interface check. The generated timer is the behavior contract; real-image evidence separately
# checks the installed client, service timeout, and late-DHCP recovery.
INTERFACES_PATH=$TARGET/etc/network/interfaces
DHCLIENT_CFG_PATH=$TARGET/etc/dhcp/dhclient.conf
WAIT_ONLINE_CFG_PATH=$TARGET/etc/default/networking
NETWORKING_DROPIN_PATH=$TARGET/etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf
WAIT_ONLINE_DROPIN_PATH=$TARGET/etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf
printf 'auto enp0s1\niface enp0s1 inet dhcp\n' >"$WORK/want-interfaces"
ok_case
cmp -s "$WORK/want-interfaces" "$INTERFACES_PATH" \
  || bad "/etc/network/interfaces does not retain the enp0s1 auto DHCP interface exactly"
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
ok_case
[ "$(grep -Fc '# BEGIN install-zfs.sh dhclient timers' "$DHCLIENT_CFG_PATH")" = 1 ] \
  || bad "/etc/dhcp/dhclient.conf does not carry exactly one managed timer block"
for path in etc/network/interfaces etc/dhcp/dhclient.conf etc/default/networking \
    etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf \
    etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf; do
  cp "$TARGET/$path" "$WORK/first-${path//\//_}"
done
install_zfs_network_boot_policy "$TARGET" enp0s1 >"$WORK/network-repeat.out" 2>"$WORK/network-repeat.err"
for path in etc/network/interfaces etc/dhcp/dhclient.conf etc/default/networking \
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
[ "$(grep -Fc '# BEGIN install-zfs.sh wait-online' "$WAIT_ONLINE_CFG_PATH")" = 1 ] \
  || bad "/etc/default/networking does not carry exactly one managed wait-online block"
ok_case
[ "$(grep -Fc '# END install-zfs.sh wait-online' "$WAIT_ONLINE_CFG_PATH")" = 1 ] \
  || bad "/etc/default/networking does not close exactly one managed wait-online block"
awk '
  /^# BEGIN install-zfs.sh wait-online$/ { managed = 1; next }
  managed && /^# END install-zfs.sh wait-online$/ { managed = 0; next }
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
for path in etc/network/interfaces etc/dhcp/dhclient.conf etc/default/networking \
    etc/systemd/system/networking.service.d/10-dr-dhcp-timeout.conf \
    etc/systemd/system/ifupdown-wait-online.service.d/10-dr-after-networking.conf; do
  ok_case
  [ "$(stat -c %a "$TARGET/$path" 2>/dev/null)" = 644 ] \
    || bad "/$path mode is $(stat -c %a "$TARGET/$path" 2>/dev/null), want 644"
done

# A target whose interfaces file lacks `auto` must be refused: networking.service would not own the DHCP wait.
HOTPLUG=$WORK/target-hotplug
mkdir -p "$HOTPLUG/etc/network" "$HOTPLUG/etc/dhcp" "$HOTPLUG/etc/default"
printf 'allow-hotplug enp0s1\niface enp0s1 inet dhcp\n' >"$HOTPLUG/etc/network/interfaces"
printf 'timeout 300;\n' >"$HOTPLUG/etc/dhcp/dhclient.conf"
printf 'CONFIGURE_INTERFACES=yes\n' >"$HOTPLUG/etc/default/networking"
hotplug_rc=0
( install_zfs_network_boot_policy "$HOTPLUG" enp0s1 >"$WORK/hotplug.out" 2>"$WORK/hotplug.err" ) || hotplug_rc=$?
ok_case
[ "$hotplug_rc" = 1 ] || bad "a target whose interfaces file lacks an 'auto' line was not refused (exit $hotplug_rc, want 1)"
ok_case
grep -Fq 'does not declare enp0s1 as auto' "$WORK/hotplug.err" \
  || bad "the missing-auto refusal does not name the interface"

# A target without the packaged dhclient.conf must be refused, not silently replaced.
MISSING=$WORK/target-missing
mkdir -p "$MISSING/etc/network" "$MISSING/etc/default"
printf 'auto enp0s1\niface enp0s1 inet dhcp\n' >"$MISSING/etc/network/interfaces"
printf 'CONFIGURE_INTERFACES=yes\n' >"$MISSING/etc/default/networking"
missing_rc=0
( install_zfs_network_boot_policy "$MISSING" enp0s1 >"$WORK/missing.out" 2>"$WORK/missing.err" ) || missing_rc=$?
ok_case
[ "$missing_rc" = 1 ] || bad "a target without the packaged /etc/dhcp/dhclient.conf was not refused (exit $missing_rc, want 1)"
ok_case
grep -Fq 'did not install /etc/dhcp/dhclient.conf' "$WORK/missing.err" \
  || bad "the missing-package refusal does not name /etc/dhcp/dhclient.conf"

[ "$fail" = 0 ] || exit 1
echo "test-install-zfs-network-policy: OK ($cases cases)"
