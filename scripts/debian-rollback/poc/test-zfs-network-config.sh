#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's poc/*.sh glob is the gate.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT

"$HERE/zfs-network-config.sh" enp0s1 >"$WORK/enp0s1"
printf 'allow-hotplug enp0s1\niface enp0s1 inet dhcp\n' >"$WORK/expected"
cmp -s "$WORK/expected" "$WORK/enp0s1"

"$HERE/zfs-network-config.sh" ens3 >"$WORK/ens3"
printf 'allow-hotplug ens3\niface ens3 inet dhcp\n' >"$WORK/expected"
cmp -s "$WORK/expected" "$WORK/ens3"

if "$HERE/zfs-network-config.sh" 'enp0s1;reboot' >"$WORK/out" 2>"$WORK/err"; then
  echo "zfs-network-config: accepted shell syntax in an interface name" >&2
  exit 1
fi
[ ! -s "$WORK/out" ]
grep -Fq 'invalid interface name' "$WORK/err"

echo "test-zfs-network-config: OK"
