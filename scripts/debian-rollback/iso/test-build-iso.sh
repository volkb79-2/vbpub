#!/usr/bin/env bash
# Build tiny synthetic remasters to prove the target bootloader is fixed in
# each ISO payload, independent of dr-install.conf or optional config media.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$WORK/base/boot/grub" "$WORK/base/live"
cat >"$WORK/base/boot/grub/grub.cfg" <<'EOF'
source /boot/grub/config.cfg
# Live boot
menuentry "live" {
  linux /live/vmlinuz-test
  initrd /live/initrd-test
}
EOF
printf 'kernel\n' >"$WORK/base/live/vmlinuz-test"
printf 'initrd\n' >"$WORK/base/live/initrd-test"
xorriso -as mkisofs -R -J -o "$WORK/base.iso" "$WORK/base" >/dev/null 2>&1
sha256sum "$WORK/base.iso" >"$WORK/base.iso.sha256"
printf 'HOSTNAME=fixture\n' >"$WORK/dr-install.conf"

for bootloader in grub systemd-boot; do
  out="$WORK/debian-rollback-$bootloader.iso"
  "$HERE/build-iso.sh" --base "$WORK/base.iso" --out "$out" --bootloader "$bootloader" \
    --config "$WORK/dr-install.conf" >"$WORK/build-$bootloader.out"
  xorriso -osirrox on -indev "$out" -extract /dr/target-bootloader "$WORK/marker" >/dev/null 2>&1
  [ "$(cat "$WORK/marker")" = "$bootloader" ] \
    || { echo "FAIL $bootloader: ISO carries target '$(<"$WORK/marker")'" >&2; exit 1; }
  xorriso -osirrox on -indev "$out" \
    -extract /dr/files/usr/local/sbin/dr-state "$WORK/launcher-$bootloader" >/dev/null 2>&1
  cmp -s "$HERE/../files/usr/local/sbin/dr-state" "$WORK/launcher-$bootloader" \
    || { echo "FAIL $bootloader: ISO launcher differs from the files payload" >&2; exit 1; }
  [ -x "$WORK/launcher-$bootloader" ] \
    || { echo "FAIL $bootloader: ISO launcher lost its executable mode" >&2; exit 1; }
  for member in \
    /dr/files/etc/apt/apt.conf.d/80dr-state \
    /dr/files/etc/kernel/postinst.d/zz-dr-state \
    /dr/files/etc/kernel/postrm.d/zz-dr-state \
    /dr/files/usr/local/sbin/dr-state \
    /dr/files/usr/local/lib/dr-state/dr_state/core.py; do
    line=$(xorriso -indev "$out" -lsl "$member" 2>/dev/null || true)
    printf '%s\n' "$line" | awk '$2 == 1 && $3 == 0 && $4 == 0 { ok = 1 } END { exit !ok }' \
      || { echo "FAIL $bootloader: $member is not root-owned: '$line'" >&2; exit 1; }
  done
  xorriso -osirrox on -indev "$out" \
    -extract /dr/files/usr/local/lib/dr-state/dr_state/core.py "$WORK/core-$bootloader" >/dev/null 2>&1
  cmp -s "$HERE/../files/usr/local/lib/dr-state/dr_state/core.py" "$WORK/core-$bootloader" \
    || { echo "FAIL $bootloader: ISO runtime differs from the files payload" >&2; exit 1; }
  for pair in \
    "etc/apt/apt.conf.d/80dr-state:644" \
    "etc/kernel/postinst.d/zz-dr-state:755" \
    "etc/kernel/postrm.d/zz-dr-state:755"; do
    path=${pair%:*}; want=${pair##*:}
    extracted="$WORK/hook-$bootloader-${path//\//_}"
    xorriso -osirrox on -indev "$out" -extract "/dr/files/$path" "$extracted" >/dev/null 2>&1
    cmp -s "$HERE/../files/$path" "$extracted" \
      || { echo "FAIL $bootloader: ISO hook $path differs from the files payload" >&2; exit 1; }
    [ "$(stat -c %a "$extracted")" = "$want" ] \
      || { echo "FAIL $bootloader: ISO hook $path mode is $(stat -c %a "$extracted"), want $want" >&2; exit 1; }
  done
  xorriso -osirrox on -indev "$out" -extract /boot/grub/grub.cfg "$WORK/grub.cfg" >/dev/null 2>&1
  grep -q '/live/vmlinuz-test' "$WORK/grub.cfg"
  # exactly one linux line is the unattended entry, it is the one carrying noeject, and nothing else does
  # shellcheck disable=SC2016  # $0 is awk's own record, never a shell expansion
  awk '
    /^[[:space:]]*linux[[:space:]]/ {
      if ($0 ~ / dr\.mode=auto /) {
        auto++
        if ($0 !~ / noeject /) bad = 1
      } else if ($0 ~ / noeject /) bad = 1
    }
    END { exit !(auto == 1 && !bad) }' "$WORK/grub.cfg" \
    || { echo "FAIL $bootloader: want one linux line with dr.mode=auto and noeject and no other linux line with noeject" >&2; exit 1; }
done

if "$HERE/build-iso.sh" --base "$WORK/base.iso" --out "$WORK/no-choice.iso" >"$WORK/missing.out" 2>&1; then
  echo "FAIL build without --bootloader unexpectedly succeeded" >&2
  exit 1
fi
grep -q -- '--bootloader is required' "$WORK/missing.out"
if "$HERE/build-iso.sh" --base "$WORK/base.iso" --out "$WORK/bad-choice.iso" --bootloader zfs \
    >"$WORK/invalid.out" 2>&1; then
  echo "FAIL build with an invalid --bootloader unexpectedly succeeded" >&2
  exit 1
fi
grep -q -- '--bootloader must be grub or systemd-boot' "$WORK/invalid.out"

echo "test-build-iso: OK"
