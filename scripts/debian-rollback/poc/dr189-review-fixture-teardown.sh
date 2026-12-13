#!/usr/bin/env bash
# Remove the exact temporary review-2 DHCP and service-timeout fixtures from a guest.
set -euo pipefail

no_dhcp_dropin=/etc/systemd/system/networking.service.d/90-dr189-review2-no-dhcp.conf
hard_timeout_dropin=/etc/systemd/system/networking.service.d/99-dr189-review2-hard-timeout.conf
no_dhcp_script=/usr/local/sbin/dr189-no-dhcp
seed_network_script=/usr/local/sbin/dr189-seed-network
seed_marker=/var/lib/dr189-seed-runcmd
seed_outcome=/var/lib/dr189-seed-network.outcome
filter_marker=/run/dr189-dhcp-filter-installed

if [ -e "$filter_marker" ]; then
  # The fixture records the interface it armed, because the ZFS target's NIC is enp0s2 and the btrfs
  # target's is eth0 — a teardown hard-coded to eth0 leaves the qdisc on a ZFS guest.
  iface=$(sed -n 's/^NO-DHCP-FIXTURE-ARMED iface=\([^ ]*\).*/\1/p' "$filter_marker" 2>/dev/null | head -n1)
  if [ -z "$iface" ]; then
    iface=$(ip -o link show up 2>/dev/null | awk -F': ' '{print $2}' | grep -v '^lo$' | head -n1 | sed 's/@.*//')
  fi
  if [ -n "${iface:-}" ] && tc qdisc show dev "$iface" 2>/dev/null | grep -Fq 'qdisc clsact'; then
    tc qdisc del dev "$iface" clsact
    echo "REVIEW_FIXTURE_QDISC_REMOVED=$iface"
  fi
fi
rm -f -- "$no_dhcp_dropin" "$hard_timeout_dropin" "$no_dhcp_script" "$seed_network_script" \
  "$seed_marker" "$seed_outcome" "$filter_marker"
systemctl daemon-reload
echo 'SYSTEMD_DAEMON_RELOAD=ok'

ls_rc=0
ls -ld -- "$no_dhcp_dropin" "$hard_timeout_dropin" "$no_dhcp_script" 2>&1 || ls_rc=$?
echo "REVIEW_FIXTURE_LS_RC=$ls_rc"
[ "$ls_rc" = 2 ] || { echo 'REVIEW_FIXTURE_LS_DID_NOT_SHOW_ALL_THREE_PATHS_ABSENT' >&2; exit 1; }
for path in "$no_dhcp_dropin" "$hard_timeout_dropin" "$no_dhcp_script" "$seed_network_script" \
  "$seed_marker" "$seed_outcome" "$filter_marker"; do
  if [ -e "$path" ] || [ -L "$path" ]; then
    echo "REVIEW_FIXTURE_STILL_PRESENT=$path" >&2
    exit 1
  fi
  echo "REVIEW_FIXTURE_ABSENT=$path"
done
