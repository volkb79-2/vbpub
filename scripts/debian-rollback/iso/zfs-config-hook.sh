#!/bin/sh
# .sh suffix is deliberate: the registered lane's iso/*.sh glob is the gate.
# Live-config hook: copy the ZFS installer to RAM before starting it.
set -eu
grep -qw 'dr.mode=auto' /proc/cmdline || exit 0
medium=/run/live/medium
[ -d "$medium/dr" ] || medium=/lib/live/mount/medium
[ -x "$medium/dr/dr-zfs-autoinstall.sh" ] || exit 0
mkdir -p /opt/dr
cp -a "$medium/dr/." /opt/dr/
cat >/run/systemd/system/dr-zfs-autoinstall.service <<'EOF'
[Unit]
Description=debian-rollback ZFS unattended installer
After=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/dr/dr-zfs-autoinstall.sh
StandardOutput=journal+console
StandardError=journal+console
TimeoutStartSec=infinity
EOF
systemctl daemon-reload
systemctl start --no-block dr-zfs-autoinstall.service
