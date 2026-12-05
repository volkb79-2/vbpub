#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's iso/*.sh glob is the gate.
# Refusal-path contract for the separate ZFS ISO builder.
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

mkdir -p "$WORK/assets"
printf 'not the pinned EFI\n' >"$WORK/assets/$EFI"
sha256sum "$WORK/assets/$EFI" | sed "s|$WORK/assets/||" >"$WORK/assets/$EFI.sha256"
write_manifest "$WORK/assets" v3.1.0 "$EFI" "$EFI_SHA256" "$SIGNER_FINGERPRINT"

touch "$WORK/base.iso"
sha256sum "$WORK/base.iso" >"$WORK/base.iso.sha256"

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

echo "test-build-zfs-iso: refusal cases OK"
