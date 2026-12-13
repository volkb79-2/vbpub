#!/usr/bin/env bash
# Install a device-layer DHCP block in a guest, so a "no DHCP answer" acceptance boot can actually be
# claimed. Run it INSIDE the guest over the serial console (scripts/debian-rollback/poc/dr-serial.py).
#
# Why a device-layer drop and not a firewall rule: ISC dhclient opens AF_PACKET raw sockets and bypasses
# OUTPUT-chain netfilter entirely, so an `nft`/`iptables` OUTPUT drop on udp/67 does NOT stop it. Dropping
# at the qdisc is the layer below where the packet is actually sent.
#
# Why the interface is detected and not hard-coded: the ZFS target names its NIC `enp0s2` and the btrfs
# target names it `eth0`. A fixture written for `eth0` attaches no qdisc on a ZFS guest and silently
# blocks nothing — the boot would then look like a clean no-DHCP proof when DHCP had never been blocked.
# The self-proof at the end is what makes that impossible to claim.
#
# Teardown: poc/dr189-review-fixture-teardown.sh (also detects the interface, same rule).
set -euo pipefail

filter_marker=/run/dr189-dhcp-filter-installed
iface=""
for candidate in $(ip -o -4 route show to default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") print $(i + 1)}'); do
  iface=$candidate
  break
done
if [ -z "$iface" ]; then
  # No default route (the normal no-DHCP case): the only non-loopback interface that is UP.
  # `ip -o link` prints a peer suffix for veth members (`eth0@if1854`), which is not a usable device
  # name for tc, so strip it at the first `@`.
  iface=$(ip -o link show up 2>/dev/null \
    | awk -F': ' '{print $2}' | grep -v '^lo$' | head -n1 | sed 's/@.*//')
fi
[ -n "$iface" ] || { echo 'NO-DHCP-FIXTURE: no usable interface found' >&2; exit 1; }
echo "NO-DHCP-FIXTURE: iface=$iface"

# Drop DHCP client->server (67) on egress and server->client (68) on ingress, at the qdisc layer.
tc qdisc add dev "$iface" clsact
tc filter add dev "$iface" egress  matchall action drop
tc filter add dev "$iface" ingress matchall action drop

# Remove any lease already on disk, so a cached one cannot answer for a server that is now unreachable.
rm -f -- /var/lib/dhcp/dhclient.leases /var/lib/dhcp/dhclient-*.leases \
  /var/lib/NetworkManager/*.lease 2>/dev/null || true

# SELF-PROOF: this is the line that must appear in the serial log of every no-DHCP run. It proves the
# filter is attached to the interface the guest actually uses, on both directions. Without it a run may
# not claim no-DHCP, because "no address" is also what an interface that never had a fixture looks like.
tc qdisc show dev "$iface" | grep -Fq 'clsact' \
  || { echo 'NO-DHCP-FIXTURE: clsact qdisc NOT attached; the block is not in effect' >&2; exit 1; }
egress_filters=$(tc filter show dev "$iface" egress 2>/dev/null | grep -c 'filter' || true)
ingress_filters=$(tc filter show dev "$iface" ingress 2>/dev/null | grep -c 'filter' || true)
[ "$egress_filters" -gt 0 ] && [ "$ingress_filters" -gt 0 ] \
  || { echo "NO-DHCP-FIXTURE: filters missing (egress=$egress_filters ingress=$ingress_filters)" >&2; exit 1; }
printf 'NO-DHCP-FIXTURE-ARMED iface=%s egress_filters=%s ingress_filters=%s\n' \
  "$iface" "$egress_filters" "$ingress_filters" | tee "$filter_marker"
echo 'NO-DHCP-FIXTURE-OK'
