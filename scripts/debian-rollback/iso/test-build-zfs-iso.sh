#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's iso/*.sh glob is the gate.
# Refusal and synthetic-build contract for the separate ZFS ISO builder.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

EFI=zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI
EFI_SHA256=9910458dfe7fc2895214922e22b6ae2513cd0f5a43d4d3c5526eee26e69a2198
SIGNER_FINGERPRINT=971D2693A47CA0E203E1C5DA312485BE75E3D7AC

fail_if_not_refused() { # fail_if_not_refused NAME MESSAGE COMMAND...
  local name=$1 expected=$2 output=$WORK/$1.out
  shift 2
  if "$@" >"$output" 2>&1; then
    echo "FAIL $name: builder unexpectedly succeeded" >&2
    exit 1
  fi
  grep -Fq -- "$expected" "$output" \
    || { echo "FAIL $name: expected '$expected'; got: $(tr '\n' ' ' <"$output")" >&2; exit 1; }
}

write_manifest() { # write_manifest DIR VERSION NAME HASH SIGNER
  local dir=$1 version=$2 name=$3 hash=$4 signer=$5
  printf 'ZBM_VERSION=%s\nZBM_ASSET_NAME=%s\nZBM_ASSET_SHA256=%s\nZBM_SIGNER_FINGERPRINT=%s\n' \
    "$version" "$name" "$hash" "$signer" >"$dir/zbm-artifact.manifest"
}

mkdir -p "$WORK/assets" "$WORK/base/boot/grub" "$WORK/base/live"
printf 'not the pinned EFI\n' >"$WORK/assets/$EFI"
sha256sum "$WORK/assets/$EFI" | sed "s|$WORK/assets/||" >"$WORK/assets/$EFI.sha256"
write_manifest "$WORK/assets" v3.1.0 "$EFI" "$EFI_SHA256" "$SIGNER_FINGERPRINT"

cat >"$WORK/base/boot/grub/grub.cfg" <<'GRUB'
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
printf 'kernel\n' >"$WORK/base/live/vmlinuz-test"
printf 'initrd\n' >"$WORK/base/live/initrd-test"
xorriso -as mkisofs -R -J -o "$WORK/base.iso" "$WORK/base" >/dev/null 2>&1
sha256sum "$WORK/base.iso" >"$WORK/base.iso.sha256"

mkdir -p "$WORK/base-with-dr/dr"
cp -a "$WORK/base/." "$WORK/base-with-dr/"
printf 'obsolete installer\n' >"$WORK/base-with-dr/dr/dr-zfs-state"
xorriso -as mkisofs -R -J -o "$WORK/base-with-dr.iso" "$WORK/base-with-dr" >/dev/null 2>&1
sha256sum "$WORK/base-with-dr.iso" >"$WORK/base-with-dr.iso.sha256"
fail_if_not_refused stale-dr-base 'base ISO already carries /dr' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base-with-dr.iso" --out "$WORK/stale-dr.iso" --zbm-assets "$WORK/assets"

fail_if_not_refused missing-base '--base ISO not found' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/missing.iso" --out "$WORK/missing-out.iso" --zbm-assets "$WORK/assets"
fail_if_not_refused missing-out '--out is required' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --zbm-assets "$WORK/assets"
fail_if_not_refused missing-assets '--zbm-assets is required' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/no-assets.iso"
mv "$WORK/base.iso.sha256" "$WORK/base.iso.sha256.save"
fail_if_not_refused unverified-base 'no checksum next to the base ISO' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/unverified.iso" --zbm-assets "$WORK/assets" \
  --scratch "$WORK"
mv "$WORK/base.iso.sha256.save" "$WORK/base.iso.sha256"
fail_if_not_refused device-output 'refusing to write to a device path' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out /dev/null --zbm-assets "$WORK/assets"

cp "$WORK/base.iso.sha256" "$WORK/base.iso.sha256.save"
printf '%064d  base.iso\n' 0 >"$WORK/base.iso.sha256"
fail_if_not_refused base-checksum 'base ISO sha256 does not match' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/bad-base-hash.iso" --zbm-assets "$WORK/assets"
mv "$WORK/base.iso.sha256.save" "$WORK/base.iso.sha256"

printf 'wrong version\n' >"$WORK/assets/zbm-artifact.manifest"
fail_if_not_refused manifest-version 'ZBM manifest is missing the pinned version' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/manifest-version.iso" --zbm-assets "$WORK/assets"
write_manifest "$WORK/assets" v3.1.0 wrong.EFI "$EFI_SHA256" "$SIGNER_FINGERPRINT"
fail_if_not_refused manifest-name 'ZBM manifest names a different EFI artifact' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/manifest-name.iso" --zbm-assets "$WORK/assets"
write_manifest "$WORK/assets" v3.1.0 "$EFI" bad-hash "$SIGNER_FINGERPRINT"
fail_if_not_refused manifest-hash 'ZBM manifest does not pin the expected EFI hash' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/manifest-hash.iso" --zbm-assets "$WORK/assets"
write_manifest "$WORK/assets" v3.1.0 "$EFI" "$EFI_SHA256" wrong-signer
fail_if_not_refused manifest-signer 'ZBM manifest signer fingerprint differs from the pinned signer' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/manifest-signer.iso" --zbm-assets "$WORK/assets"
write_manifest "$WORK/assets" v3.1.0 "$EFI" "$EFI_SHA256" "$SIGNER_FINGERPRINT"
fail_if_not_refused efi-hash 'pinned ZBM EFI asset hash check failed' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/efi-hash.iso" --zbm-assets "$WORK/assets"

touch "$WORK/existing.iso"
fail_if_not_refused existing-output 'output already exists' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/existing.iso" --zbm-assets "$WORK/assets"
touch "$WORK/checksum.iso.sha256"
fail_if_not_refused existing-checksum 'output checksum already exists' \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/checksum.iso" --zbm-assets "$WORK/assets"

# The real pinned EFI is a fetched build input and is intentionally not vendored in this repo. For the positive remaster
# exercise, this test gives the builder a narrow sha256sum oracle for only that synthetic EFI filename; all base/output
# checksums still use the real sha256sum. The refusal above runs without the oracle and proves that wrong EFI bytes fail.
mkdir -p "$WORK/valid-assets" "$WORK/bin"
printf 'synthetic EFI bytes, not a bootable ZBM image\n' >"$WORK/valid-assets/$EFI"
printf '%s  %s\n' "$EFI_SHA256" "$EFI" >"$WORK/valid-assets/$EFI.sha256"
write_manifest "$WORK/valid-assets" v3.1.0 "$EFI" "$EFI_SHA256" "$SIGNER_FINGERPRINT"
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
if PATH="$WORK/bin:$PATH" REAL_SHA256SUM="$REAL_SHA256SUM" ZBM_TEST_FAKE_PIN=1 \
  ZBM_TEST_EFI_NAME="$EFI" ZBM_TEST_EXPECTED_HASH="$EFI_SHA256" BUILD_ISO_NICED=1 \
  "$HERE/build-zfs-iso.sh" --base "$WORK/base.iso" --out "$WORK/positive.iso" \
  --zbm-assets "$WORK/valid-assets" >"$WORK/positive.out" 2>&1; then
  :
else
  cat "$WORK/positive.out" >&2
  echo "FAIL synthetic-build: builder rejected the synthetic base and pinned-asset fixture" >&2
  exit 1
fi

(cd "$WORK" && sha256sum --check positive.iso.sha256) >/dev/null \
  || { echo "FAIL synthetic-build: output checksum does not match the built ISO" >&2; exit 1; }
xorriso -osirrox on -indev "$WORK/positive.iso" -extract /dr/target-filesystem "$WORK/target-filesystem" >/dev/null 2>&1
printf 'zfs\n' >"$WORK/expected-filesystem"
cmp -s "$WORK/expected-filesystem" "$WORK/target-filesystem" \
  || { echo "FAIL synthetic-build: ISO does not carry the fixed zfs target marker" >&2; exit 1; }
xorriso -indev "$WORK/positive.iso" -find /dr -type f >"$WORK/dr-tree" 2>/dev/null \
  || { echo "FAIL synthetic-build: could not read the staged /dr tree from the ISO" >&2; exit 1; }
grep -Fqx -- "'/dr/files/usr/local/sbin/dr-state'" "$WORK/dr-tree" \
  || { echo "FAIL synthetic-build: /dr/files is missing the merged dr-state launcher" >&2; exit 1; }
grep -Fqx -- "'/dr/dr-zfs-autoinstall.sh'" "$WORK/dr-tree" \
  || { echo "FAIL synthetic-build: ISO omits the .sh-suffixed ZFS entry point" >&2; exit 1; }
if grep -Fq 'dr-zfs-state' "$WORK/dr-tree"; then
  echo "FAIL synthetic-build: staged /dr tree carries the dropped dr-zfs-state" >&2
  exit 1
fi
xorriso -osirrox on -indev "$WORK/positive.iso" -extract /boot/grub/grub.cfg "$WORK/grub.cfg" >/dev/null 2>&1
grep -Fq 'dr.mode=auto' "$WORK/grub.cfg" \
  || { echo "FAIL synthetic-build: unattended ZFS menu entry lacks dr.mode=auto" >&2; exit 1; }
grep -Fq '20-dr-zfs-autoinstall.sh' "$WORK/grub.cfg" \
  || { echo "FAIL synthetic-build: GRUB hook path does not match the staged .sh hook" >&2; exit 1; }
# Every entry THIS builder writes must raise the RAM-backed overlay ceiling, or a 2048 MiB ZFS install cannot
# link zfs.ko from the DKMS build (the default size=50% tmpfs is 983 MiB there and the link ran out).
#
# Earlier versions of this assertion counted ALL tab-indented `linux` lines and demanded that every one carry
# the parameter. That invariant holds only for this test's own fixture: the real Debian Live base ships five
# tab-indented `linux` lines (quiet/splash, fail-safe, verify-checksums and more) and NONE of them can carry
# `overlay-size`, so the old assertion would have failed against a real base while the image it produced was
# correct. An independent review reproduced exactly that (`linux lines: 5, overlay lines: 2` on a real build).
# The invariant that actually matters is about the entries this builder emits, so anchor on them by their
# hook path, match the parameter as a whitespace-delimited ARGUMENT (not a substring that a comment could
# satisfy), and keep `|| true` on every grep: under `set -euo pipefail` a zero-match grep would abort the
# script with no FAIL line at all.
DRHOOK='live/config-hooks/20-dr-zfs-autoinstall.sh'
[ "$(grep -Fc -- "$DRHOOK" "$WORK/grub.cfg" || true)" = 2 ] \
  || { echo "FAIL synthetic-build: expected 2 entries for the ZFS hook, found $(grep -Fc -- "$DRHOOK" "$WORK/grub.cfg" || true)" >&2; exit 1; }
linuxlines=$(grep -F -- "$DRHOOK" "$WORK/grub.cfg" | grep -Fc -- $'\tlinux\t' || true)
overlaylines=$(grep -F -- "$DRHOOK" "$WORK/grub.cfg" | grep -Fc -- 'overlay-size=75% ' || true)
[ "$linuxlines" = 2 ] \
  || { echo "FAIL synthetic-build: expected 2 live linux lines carrying the ZFS hook, found $linuxlines" >&2; exit 1; }
[ "$overlaylines" = "$linuxlines" ] \
  || { echo "FAIL synthetic-build: $linuxlines live linux lines carry the hook but only $overlaylines pass overlay-size=75%" >&2; exit 1; }
echo 'test-build-zfs-iso: staged /dr tree:'
cat "$WORK/dr-tree"
echo "test-build-zfs-iso: refusal cases and synthetic ISO staging OK"
