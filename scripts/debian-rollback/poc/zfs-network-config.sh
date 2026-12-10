#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's poc/*.sh glob is the gate.
# Render the installed system's ifupdown DHCP config for one detected interface.
set -euo pipefail

die() { echo "zfs-network-config: $*" >&2; exit 2; }
[ "$#" = 1 ] || die "usage: zfs-network-config INTERFACE"
interface=$1
[[ "$interface" =~ ^[A-Za-z0-9][A-Za-z0-9_.:-]{0,14}$ ]] \
  || die "invalid interface name"
printf 'allow-hotplug %s\niface %s inet dhcp\n' "$interface" "$interface"
