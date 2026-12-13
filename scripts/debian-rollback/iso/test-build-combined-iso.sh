#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's iso/*.sh glob is the gate.
# Refusal and synthetic-build contract for the combined btrfs-or-ZFS ISO builder.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
EFI=zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI
EFI_SHA256=9910458dfe7fc2895214922e22b6ae2513cd0f5a43d4d3c5526eee26e69a2198
SIGNER_FINGERPRINT=971D2693A47CA0E203E1C5DA312485BE75E3D7AC

refused() { # refused LABEL MESSAGE COMMAND...
  local label=$1 expected=$2 output=$WORK/$1.out
  shift 2
  if "$@" >"$output" 2>&1; then echo "FAIL $label: builder unexpectedly succeeded" >&2; exit 1; fi
  grep -Fq -- "$expected" "$output" \
    || { echo "FAIL $label: expected '$expected'; got: $(tr '\n' ' ' <"$output")" >&2; exit 1; }
}
manifest() {
  printf 'ZBM_VERSION=v3.1.0\nZBM_ASSET_NAME=%s\nZBM_ASSET_SHA256=%s\nZBM_SIGNER_FINGERPRINT=%s\n' \
    "$EFI" "$EFI_SHA256" "$SIGNER_FINGERPRINT" >"$1/zbm-artifact.manifest"
}
make_base() { # make_base ROOT ISO
  local root=$1 iso=$2
  mkdir -p "$root/boot/grub" "$root/live"
  cat >"$root/boot/grub/grub.cfg" <<'GRUB'
source /boot/grub/config.cfg
# Live boot
menuentry "live" {
	linux	/live/vmlinuz-test boot=live components quiet splash findiso=${iso_path}
	initrd	/live/initrd-test
}
menuentry "live (fail-safe mode)" {
	linux	/live/vmlinuz-test boot=live components memtest noapic noapm nodma nosplash vga=788
}
menuentry "Verify integrity" {
	linux	/live/vmlinuz-test boot=live components verify-checksums
}
GRUB
  printf 'kernel\n' >"$root/live/vmlinuz-test"
  printf 'initrd\n' >"$root/live/initrd-test"
  xorriso -as mkisofs -R -J -o "$iso" "$root" >/dev/null 2>&1
  sha256sum "$iso" >"$iso.sha256"
}

mkdir -p "$WORK/assets"
printf 'not pinned\n' >"$WORK/assets/$EFI"
printf '%s  %s\n' "$EFI_SHA256" "$EFI" >"$WORK/assets/$EFI.sha256"
manifest "$WORK/assets"
make_base "$WORK/base" "$WORK/base.iso"
refused bad-zbm-hash 'pinned ZBM EFI asset hash check failed' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out "$WORK/bad-zbm-hash.iso" --bootloader grub --zbm-assets "$WORK/assets"

# The repository does not vendor the pinned ZBM EFI. A narrow checksum oracle admits only this synthetic file for tests
# that need to reach base inspection or a positive remaster; base and output checksums still use real sha256sum.
mkdir -p "$WORK/valid-assets" "$WORK/bin"
printf 'synthetic EFI bytes, not a bootable ZBM image\n' >"$WORK/valid-assets/$EFI"
printf '%s  %s\n' "$EFI_SHA256" "$EFI" >"$WORK/valid-assets/$EFI.sha256"
manifest "$WORK/valid-assets"
REAL_SHA256SUM=$(command -v sha256sum)
cat >"$WORK/bin/sha256sum" <<'STUB'
#!/usr/bin/env bash
if [ "${ZBM_TEST_FAKE_PIN:-}" = 1 ]; then
  if [ "$#" = 1 ] && [ "${1##*/}" = "${ZBM_TEST_EFI_NAME:?}" ]; then
    printf '%s  %s\n' "$ZBM_TEST_EXPECTED_HASH" "$1"
    exit 0
  fi
  if [ "$#" = 2 ] && [ "$1" = --check ] && [ "${2##*/}" = "$ZBM_TEST_EFI_NAME.sha256" ]; then
    printf '%s: OK\n' "$ZBM_TEST_EFI_NAME"
    exit 0
  fi
fi
exec "$REAL_SHA256SUM" "$@"
STUB
chmod +x "$WORK/bin/sha256sum"
refused_pinned() { # refused_pinned LABEL MESSAGE COMMAND...
  local label=$1 expected=$2 output=$WORK/$1.out
  shift 2
  if PATH="$WORK/bin:$PATH" REAL_SHA256SUM="$REAL_SHA256SUM" ZBM_TEST_FAKE_PIN=1 \
    ZBM_TEST_EFI_NAME="$EFI" ZBM_TEST_EXPECTED_HASH="$EFI_SHA256" BUILD_ISO_NICED=1 \
    "$@" >"$output" 2>&1; then
    echo "FAIL $label: builder unexpectedly succeeded" >&2
    exit 1
  fi
  grep -Fq -- "$expected" "$output" \
    || { echo "FAIL $label: expected '$expected'; got: $(tr '\n' ' ' <"$output")" >&2; exit 1; }
}

refused missing-base '--base ISO not found' \
  "$HERE/build-combined-iso.sh" --base "$WORK/missing.iso" --out "$WORK/missing.iso.out" --bootloader grub --zbm-assets "$WORK/assets"
refused missing-out '--out is required' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --bootloader grub --zbm-assets "$WORK/assets"
refused missing-bootloader '--bootloader is required' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out "$WORK/no-boot.iso" --zbm-assets "$WORK/assets"
refused missing-zbm-assets '--zbm-assets is required' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out "$WORK/no-assets.iso" --bootloader grub
refused device-output 'refusing to write to a device path' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out /dev/null --bootloader grub --zbm-assets "$WORK/assets"
touch "$WORK/existing.iso" "$WORK/existing-checksum.iso.sha256"
refused existing-output 'output already exists' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out "$WORK/existing.iso" --bootloader grub --zbm-assets "$WORK/assets"
refused existing-checksum 'output checksum already exists' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out "$WORK/existing-checksum.iso" --bootloader grub --zbm-assets "$WORK/assets"

mv "$WORK/base.iso.sha256" "$WORK/base.iso.sha256.save"
refused unverified-base 'next to the base ISO; verify the download' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out "$WORK/unverified.iso" --bootloader grub --zbm-assets "$WORK/assets"
mv "$WORK/base.iso.sha256.save" "$WORK/base.iso.sha256"

mkdir -p "$WORK/nonstock/elsewhere"
printf 'not a live image\n' >"$WORK/nonstock/elsewhere/marker"
xorriso -as mkisofs -R -J -o "$WORK/nonstock.iso" "$WORK/nonstock" >/dev/null 2>&1
sha256sum "$WORK/nonstock.iso" >"$WORK/nonstock.iso.sha256"
refused_pinned nonstock-base 'root listing does not name /boot' \
  "$HERE/build-combined-iso.sh" --base "$WORK/nonstock.iso" --out "$WORK/nonstock-out.iso" --bootloader grub --zbm-assets "$WORK/valid-assets"

mkdir -p "$WORK/stale-dr/dr" "$WORK/stale-dr/boot/grub" "$WORK/stale-dr/live"
cp "$WORK/base/boot/grub/grub.cfg" "$WORK/stale-dr/boot/grub/grub.cfg"
cp "$WORK/base/live/vmlinuz-test" "$WORK/stale-dr/live/vmlinuz-test"
cp "$WORK/base/live/initrd-test" "$WORK/stale-dr/live/initrd-test"
printf 'stale payload\n' >"$WORK/stale-dr/dr/old-installer"
xorriso -as mkisofs -R -J -o "$WORK/stale-dr.iso" "$WORK/stale-dr" >/dev/null 2>&1
sha256sum "$WORK/stale-dr.iso" >"$WORK/stale-dr.iso.sha256"
refused_pinned stale-dr-base 'already carries /dr' \
  "$HERE/build-combined-iso.sh" --base "$WORK/stale-dr.iso" --out "$WORK/stale-dr-out.iso" --bootloader grub --zbm-assets "$WORK/valid-assets"

# The same staging guard used by the real build checks each complete installer payload.
mkdir -p "$WORK/stage/dr/files/usr/local/sbin" "$WORK/stage/dr/files/usr/local/lib/dr-state/dr_state" "$WORK/stage/dr/assets"
for rel in dr-autoinstall dr-plan install-btrfs.sh dr-pick-disk dr-zfs-autoinstall.sh install-zfs.sh zfs-root-mountpoint.sh zfs-network-config.sh; do
  printf '#!/bin/sh\n' >"$WORK/stage/dr/$rel"
  chmod 755 "$WORK/stage/dr/$rel"
done
printf '#!/bin/sh\n' >"$WORK/stage/dr/files/usr/local/sbin/dr-state"
chmod 755 "$WORK/stage/dr/files/usr/local/sbin/dr-state"
printf 'core fixture\n' >"$WORK/stage/dr/files/usr/local/lib/dr-state/dr_state/core.py"
printf 'synthetic EFI\n' >"$WORK/stage/dr/assets/zfsbootmenu.efi"
printf 'synthetic manifest\n' >"$WORK/stage/dr/assets/zbm-artifact.manifest"
printf 'combined\n' >"$WORK/stage/dr/target-filesystem"
"$HERE/build-combined-iso.sh" _check-combined-stage "$WORK/stage"
rm "$WORK/stage/dr/install-btrfs.sh"
refused missing-btrfs-payload 'lacks executable /dr/install-btrfs.sh' \
  "$HERE/build-combined-iso.sh" _check-combined-stage "$WORK/stage"
printf '#!/bin/sh\n' >"$WORK/stage/dr/install-btrfs.sh"
chmod 755 "$WORK/stage/dr/install-btrfs.sh"
rm "$WORK/stage/dr/dr-zfs-autoinstall.sh"
refused missing-zfs-payload 'lacks executable /dr/dr-zfs-autoinstall.sh' \
  "$HERE/build-combined-iso.sh" _check-combined-stage "$WORK/stage"
printf '#!/bin/sh\n' >"$WORK/stage/dr/dr-zfs-autoinstall.sh"
chmod 755 "$WORK/stage/dr/dr-zfs-autoinstall.sh"
rm "$WORK/stage/dr/install-zfs.sh"
refused missing-zfs-installer 'lacks executable /dr/install-zfs.sh' \
  "$HERE/build-combined-iso.sh" _check-combined-stage "$WORK/stage"
printf '#!/bin/sh\n' >"$WORK/stage/dr/install-zfs.sh"
chmod 755 "$WORK/stage/dr/install-zfs.sh"
printf 'zfs\n' >"$WORK/stage/dr/target-filesystem"
refused wrong-stage-contract 'lacks target-filesystem=combined' \
  "$HERE/build-combined-iso.sh" _check-combined-stage "$WORK/stage"

printf 'FILESYSTEM=zfs\nHOSTNAME=combined-fixture\n' >"$WORK/dr-install.conf"
if PATH="$WORK/bin:$PATH" REAL_SHA256SUM="$REAL_SHA256SUM" ZBM_TEST_FAKE_PIN=1 \
  ZBM_TEST_EFI_NAME="$EFI" ZBM_TEST_EXPECTED_HASH="$EFI_SHA256" BUILD_ISO_NICED=1 \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out "$WORK/combined.iso" \
  --bootloader grub --zbm-assets "$WORK/valid-assets" --config "$WORK/dr-install.conf" >"$WORK/positive.out" 2>&1; then
  :
else
  cat "$WORK/positive.out" >&2
  echo 'FAIL synthetic-build: combined builder rejected the synthetic base and staged payloads' >&2
  exit 1
fi
(cd "$WORK" && sha256sum --check combined.iso.sha256) >/dev/null \
  || { echo 'FAIL synthetic-build: output checksum does not match the built ISO' >&2; exit 1; }
xorriso -osirrox on -indev "$WORK/combined.iso" -extract /boot/grub/grub.cfg "$WORK/grub.cfg" >/dev/null 2>&1
# Every entry THIS builder writes must raise the RAM-backed overlay ceiling. The combined image can install as
# ZFS, whose DKMS zfs.ko link cannot fit the default 50%-of-RAM tmpfs at 2048 MiB; see build-combined-iso.sh and
# decision D46.
#
# Earlier versions counted ALL tab-indented `linux` lines and demanded every one carry the parameter. That
# invariant holds only for this test's own fixture: the real Debian Live base ships five tab-indented `linux`
# lines and none of them can carry `overlay-size`, so the old assertion would have failed against a real base
# while the image it produced was correct (an independent review reproduced `linux lines: 5, overlay lines: 2`
# on a real build). Anchor on the entries this builder emits by their hook path, match the parameter as a
# whitespace-delimited ARGUMENT (not a substring a comment could satisfy), and keep `|| true` on every grep:
# under `set -euo pipefail` a zero-match grep aborts with no FAIL line.
DRHOOK='live/config-hooks/10-dr-autoinstall'
[ "$(grep -Fc -- "$DRHOOK" "$WORK/grub.cfg" || true)" = 2 ] \
  || { echo "FAIL synthetic-build: expected 2 entries for the dr hook, found $(grep -Fc -- "$DRHOOK" "$WORK/grub.cfg" || true)" >&2; exit 1; }
linuxlines=$(grep -F -- "$DRHOOK" "$WORK/grub.cfg" | grep -Fc -- $'\tlinux\t' || true)
overlaylines=$(grep -F -- "$DRHOOK" "$WORK/grub.cfg" | grep -Fc -- 'overlay-size=75% ' || true)
[ "$linuxlines" = 2 ] \
  || { echo "FAIL synthetic-build: expected 2 live linux lines carrying the dr hook, found $linuxlines" >&2; exit 1; }
[ "$overlaylines" = "$linuxlines" ] \
  || { echo "FAIL synthetic-build: $linuxlines live linux lines carry the hook but only $overlaylines pass overlay-size=75%" >&2; exit 1; }
xorriso -indev "$WORK/combined.iso" -find /dr -type f >"$WORK/dr-tree" 2>/dev/null \
  || { echo 'FAIL synthetic-build: could not read staged /dr tree' >&2; exit 1; }
for member in \
  '/dr/target-filesystem' \
  '/dr/dr-autoinstall' \
  '/dr/install-btrfs.sh' \
  '/dr/dr-zfs-autoinstall.sh' \
  '/dr/install-zfs.sh' \
  '/dr/dr-plan' \
  '/dr/dr-install.conf' \
  '/dr/assets/zfsbootmenu.efi' \
  '/dr/assets/zbm-artifact.manifest' \
  '/dr/files/usr/local/sbin/dr-state'; do
  grep -Fqx -- "'$member'" "$WORK/dr-tree" \
    || { echo "FAIL synthetic-build: staged /dr tree omits '$member'" >&2; exit 1; }
done
xorriso -osirrox on -indev "$WORK/combined.iso" -extract /dr/target-filesystem "$WORK/target-filesystem" >/dev/null 2>&1
printf 'combined\n' >"$WORK/expected-filesystem"
cmp -s "$WORK/expected-filesystem" "$WORK/target-filesystem" \
  || { echo 'FAIL synthetic-build: image does not declare the combined filesystem contract' >&2; exit 1; }
xorriso -osirrox on -indev "$WORK/combined.iso" \
  -extract /dr/files/usr/local/lib/dr-state/dr_state/core.py "$WORK/combined-core.py" >/dev/null 2>&1
cmp -s "$HERE/../files/usr/local/lib/dr-state/dr_state/core.py" "$WORK/combined-core.py" \
  || { echo 'FAIL synthetic-build: shared /dr/files runtime differs from the repository payload' >&2; exit 1; }
grep -Fq 'Filesystem contract: combined; FILESYSTEM=btrfs|zfs, absent means btrfs' "$WORK/combined.iso.credentials.md" \
  || { echo 'FAIL synthetic-build: credentials document omits the combined filesystem contract' >&2; exit 1; }
grep -Fq 'The ZFS branch uses its config password/hash, a baked fixed hash, or its own generated-password flow' "$WORK/combined.iso.credentials.md" \
  || { echo 'FAIL synthetic-build: credentials document omits ZFS password sources' >&2; exit 1; }
grep -Fq 'The ZFS branch, when no config password or fixed hash applies, generates and displays a password during installation.' "$WORK/combined.iso.credentials.md" \
  || { echo 'FAIL synthetic-build: credentials document describes the ZFS first-boot password incorrectly' >&2; exit 1; }
echo 'test-build-combined-iso: staged /dr tree:'
cat "$WORK/dr-tree"
cp "$WORK/base.iso.sha256" "$WORK/base.iso.sha256.save"
printf '%064d  base.iso\n' 0 >"$WORK/base.iso.sha256"
refused bad-base-checksum 'base ISO sha256 does not match' \
  "$HERE/build-combined-iso.sh" --base "$WORK/base.iso" --out "$WORK/bad-base-hash.iso" --bootloader grub --zbm-assets "$WORK/assets"
mv "$WORK/base.iso.sha256.save" "$WORK/base.iso.sha256"
echo 'test-build-combined-iso: refusal cases and synthetic ISO staging OK'
