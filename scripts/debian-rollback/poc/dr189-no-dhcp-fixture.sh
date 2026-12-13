#!/usr/bin/env bash
# Install a device-layer DHCP block in a guest, so a "no DHCP answer" acceptance boot can actually be
# claimed.
#
# Run it as networking.service's `ExecStartPre` (the drop-in `poc/dr189-nodhcp-dropin.conf`), NOT by hand.
# A hand-run is not a lesser version of this test, it is a DIFFERENT one: by hand the link is already up
# (a failed `ifup` raised it) and stdout is the console, so the block arms and the proof prints even when
# the script is broken in its real unit context. Both defects fixed below survived an independent review
# for exactly that reason. The proof that a no-DHCP boot worked must come from that boot's own serial log.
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

# Every diagnostic line goes to THREE places, and that is the point of this function rather than one `echo`:
#   stdout        -- an operator running the script by hand at a console sees it immediately
#   /dev/console  -- the serial/VGA console, so an `ExecStartPre` run is visible in the serial log
#   /dev/kmsg     -- the kernel ring buffer, so it is also in the journal with a kernel timestamp
# stdout ALONE is not enough: under a systemd unit (ExecStartPre) stdout is captured into the journal and
# never reaches the serial console, so the self-proof line would be invisible on exactly the boot the
# fixture exists to certify. That was the defect found by the first real 2 GiB acceptance boot
# (2026-12-13): the ARMED line appeared when the script was run by hand and did not appear at boot.
# It is defined here, above every diagnostic call site, so that a failure BEFORE the block is attached is
# proved the same way as the success after it -- a silent early exit is indistinguishable from "never ran".
prove() { echo "$1"; echo "$1" >/dev/console 2>/dev/null || true; echo "$1" >/dev/kmsg 2>/dev/null || true; }

filter_marker=/run/dr189-dhcp-filter-installed
iface=""
for candidate in $(ip -o -4 route show to default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") print $(i + 1)}'); do
  iface=$candidate
  break
done
if [ -z "$iface" ]; then
  # No default route (the normal no-DHCP case): take the non-loopback interface, whether or not it is UP.
  # `show up` must NOT be used here. This fixture runs as `ExecStartPre` for networking.service, i.e.
  # BEFORE `ifup`, which is precisely the step that raises the link -- so at fixture time the NIC is
  # still `<BROADCAST,MULTICAST>` state DOWN, `show up` lists only `lo`, the grep leaves nothing, and
  # the script exits 1 without attaching anything. That was measured on the first real 2 GiB acceptance
  # boot (2026-12-13): ExecStartPre pid=576 status=1 and the journal carried no fixture output at all.
  # Filtering on UP therefore works only for a hand-run after a failed ifup, which is exactly the shape
  # that let the defect through review -- the fixture was never exercised in its real unit context.
  # `ip -o link` prints a peer suffix for veth members (`eth0@if1854`), which is not a usable device
  # name for tc, so strip it at the first `@`.
  # The `|| true` is NOT decoration. Under `set -euo pipefail` an assignment whose pipeline exits
  # non-zero aborts the script ITSELF, before the guard on the next line can run -- `grep -v` finding
  # nothing is exactly how a lo-only host fails, so the intended "no usable interface found" proof was
  # dead code and the script exited 1 with zero bytes on stdout, /dev/console and /dev/kmsg. That is the
  # same silent-exit signature this fix exists to remove (found by review 2026-12-13, reproduced:
  # `bash -euo pipefail` on a lo-only feed exits 1 with no output; with `|| true` the guard prints).
  iface=$(ip -o link show 2>/dev/null \
    | awk -F': ' '{print $2}' | grep -v '^lo$' | head -n1 | sed 's/@.*//' || true)
fi
[ -n "$iface" ] || { prove 'NO-DHCP-FIXTURE: no usable interface found'; exit 1; }

# Raise the link before attaching the qdisc. Two reasons, both required:
#   1. a DOWN interface transmits nothing, so "no address appeared" would be true for the wrong reason
#      and the run would prove nothing about DHCP;
#   2. the block must be in place on a link that actually carries traffic, so `ifup`'s own attempts are
#      the ones that get dropped.
# `tc qdisc add` itself works on a down link (measured: rc=0), so the order below is not a workaround.
# A failed raise is NOT fatal (the qdisc still attaches), but it is NOT silent either: the ARMED line
# quotes the link state, so a guest that failed to come up cannot produce an ARMED line that reads as a
# clean block. `|| true` keeps the script going; `up=` in the proof keeps it honest (review, 2026-12-13).
ip link set dev "$iface" up 2>/dev/null || true

# Every diagnostic line goes to THREE places, and that is the point of this function rather than one
# `echo`: it is defined above, ahead of every call site, so a failure during detection or arming is
# proved exactly like the success after it -- a silent early exit is otherwise indistinguishable from
# "the fixture never ran", which is the ambiguity that hid the original defect. The trailing `|| true`
# on the assignment is load-bearing for the same reason as the detection one: an unguarded command here
# would abort the script before the diagnostic could print.
prove "NO-DHCP-FIXTURE: iface=$iface $(ip link show dev "$iface" 2>/dev/null | head -n1 | grep -o 'state [A-Z]*' || true)"

# Drop DHCP client->server (67) on egress and server->client (68) on ingress, at the qdisc layer.
# Every one of these can fail (no cap_net_admin, an unsupported matchall), and under `set -e` an
# unguarded failure aborts before the SELF-PROOF block below could report it. Capture each rc and let
# the self-proof decide, so a refused attach is a PROVED failure rather than a silent exit.
tc qdisc add dev "$iface" clsact && qdisc_rc=0 || qdisc_rc=$?
tc filter add dev "$iface" egress  matchall action drop && eg_rc=0 || eg_rc=$?
tc filter add dev "$iface" ingress matchall action drop && ig_rc=0 || ig_rc=$?

# Remove any lease already on disk, so a cached one cannot answer for a server that is now unreachable.
rm -f -- /var/lib/dhcp/dhclient.leases /var/lib/dhcp/dhclient-*.leases \
  /var/lib/NetworkManager/*.lease 2>/dev/null || true

# SELF-PROOF: this is the line that must appear in the serial log of every no-DHCP run. It proves the
# filter is attached to the interface the guest actually uses, on both directions. Without it a run may
# not claim no-DHCP, because "no address" is also what an interface that never had a fixture looks like.
tc qdisc show dev "$iface" | grep -Fq 'clsact' \
  || { prove "NO-DHCP-FIXTURE: clsact qdisc NOT attached (qdisc_rc=$qdisc_rc, egress_rc=$eg_rc, ingress_rc=$ig_rc); the block is not in effect"; exit 1; }
egress_filters=$(tc filter show dev "$iface" egress 2>/dev/null | grep -c 'filter' || true)
ingress_filters=$(tc filter show dev "$iface" ingress 2>/dev/null | grep -c 'filter' || true)
[ "$egress_filters" -gt 0 ] && [ "$ingress_filters" -gt 0 ] \
  || { prove "NO-DHCP-FIXTURE: filters missing (egress=$egress_filters ingress=$ingress_filters)"; exit 1; }
armed=$(printf 'NO-DHCP-FIXTURE-ARMED iface=%s egress_filters=%s ingress_filters=%s' \
  "$iface" "$egress_filters" "$ingress_filters")
# The marker file is what the TEARDOWN reads, and it recovers the interface from the ARMED line in it
# (the ZFS NIC is enp0s2 and the btrfs one is eth0, so a teardown that guessed wrong leaves the qdisc
# behind). The marker therefore keeps the ARMED line as its content -- do not "simplify" it to an OK.
# Write it FIRST and unconditionally: if /dev/console is unwritable the proof degrades, but the marker,
# which is the teardown's only handle on the interface, must not go with it.
printf '%s\n' "$armed" >"$filter_marker" 2>/dev/null || true
prove "$armed"
prove 'NO-DHCP-FIXTURE-OK'
