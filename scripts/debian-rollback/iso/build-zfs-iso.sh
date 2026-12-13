#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's iso/*.sh glob is the gate.
# Build the separate ZFS-target ISO. Debian Live itself still boots with GRUB.
set -euo pipefail

BASE='' OUT='' CONF='' SCRATCH_PARENT='' ZBM_ASSETS='' ALLOW_UNVERIFIED=0
ORIG_ARGS=("$@")
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
die() { echo "build-zfs-iso: $*" >&2; exit 1; }
while [ "$#" -gt 0 ]; do
  case "$1" in
    --base) BASE=${2:?}; shift 2 ;;
    --out) OUT=${2:?}; shift 2 ;;
    --zbm-assets) ZBM_ASSETS=${2:?}; shift 2 ;;
    --config) CONF=${2:?}; shift 2 ;;
    --scratch) SCRATCH_PARENT=${2:?}; shift 2 ;;
    --allow-unverified) ALLOW_UNVERIFIED=1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -f "$BASE" ] || die "--base ISO not found: $BASE"
[ -n "$OUT" ] || die "--out is required"
[ -n "$ZBM_ASSETS" ] || die "--zbm-assets is required; fetch and verify the pinned ZBM EFI input first"
case "$OUT" in /dev/*) die "refusing to write to a device path: $OUT" ;; esac
[ ! -e "$OUT" ] || die "output already exists: $OUT"
[ ! -e "$OUT.sha256" ] || die "output checksum already exists: $OUT.sha256"
[ -z "$CONF" ] || [ -f "$CONF" ] || die "--config file not found"
[ -d "$ZBM_ASSETS" ] || die "ZBM asset directory not found: $ZBM_ASSETS"
command -v xorriso >/dev/null 2>&1 || die "xorriso missing"

if [ -f "$BASE.sha256" ]; then
  WANT=$(awk 'NR == 1 {print $1}' "$BASE.sha256")
  GOT=$(sha256sum "$BASE" | awk '{print $1}')
  [ "$WANT" = "$GOT" ] || die "base ISO sha256 does not match $BASE.sha256"
elif [ "$ALLOW_UNVERIFIED" = 1 ]; then
  echo "build-zfs-iso: WARNING base ISO is not verified (--allow-unverified)" >&2
else
  die "no checksum next to the base ISO; verify the download and add $BASE.sha256, or pass --allow-unverified"
fi

# xorriso merges mapped paths into the base tree. Refuse an earlier DR image so files not overwritten by this
# staging tree (including a dropped state manager or stale installer config) cannot survive into the new artifact.
if ! BASE_ROOT_LISTING=$(xorriso -sh_style_result on -indev "$BASE" -find / -maxdepth 1 -- 2>/dev/null); then
  die "base ISO could not be listed, so whether it already carries /dr is unknown; refusing to build"
fi
grep -qxF -- /boot <<<"$BASE_ROOT_LISTING" \
  || die "base ISO root does not list /boot; refusing a base that is not a Debian Live ISO"
grep -qxF -- /dr <<<"$BASE_ROOT_LISTING" \
  && die "base ISO already carries /dr; stale files would survive the remaster, so use a stock Debian Live ISO"

EFI=zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI
EFI_SHA256=9910458dfe7fc2895214922e22b6ae2513cd0f5a43d4d3c5526eee26e69a2198
SIGNER_FINGERPRINT=971D2693A47CA0E203E1C5DA312485BE75E3D7AC
grep -Fxq 'ZBM_VERSION=v3.1.0' "$ZBM_ASSETS/zbm-artifact.manifest" \
  || die "ZBM manifest is missing the pinned version"
grep -Fxq "ZBM_ASSET_NAME=$EFI" "$ZBM_ASSETS/zbm-artifact.manifest" \
  || die "ZBM manifest names a different EFI artifact"
grep -Fxq "ZBM_ASSET_SHA256=$EFI_SHA256" "$ZBM_ASSETS/zbm-artifact.manifest" \
  || die "ZBM manifest does not pin the expected EFI hash"
grep -Fxq "ZBM_SIGNER_FINGERPRINT=$SIGNER_FINGERPRINT" "$ZBM_ASSETS/zbm-artifact.manifest" \
  || die "ZBM manifest signer fingerprint differs from the pinned signer"
[ -s "$ZBM_ASSETS/$EFI" ] || die "pinned ZBM EFI asset is missing"
ACTUAL_EFI_SHA256=$(sha256sum "$ZBM_ASSETS/$EFI" | awk '{print $1}')
[ "$ACTUAL_EFI_SHA256" = "$EFI_SHA256" ] || die "pinned ZBM EFI asset hash check failed"
[ -f "$ZBM_ASSETS/$EFI.sha256" ] || die "pinned ZBM EFI checksum file is missing"
SIDECAR_EFI_SHA256=$(awk 'NR == 1 {print $1}' "$ZBM_ASSETS/$EFI.sha256")
[ "$SIDECAR_EFI_SHA256" = "$EFI_SHA256" ] || die "pinned ZBM EFI checksum file does not pin the expected hash"
(cd "$ZBM_ASSETS" && sha256sum --check "$EFI.sha256") >/dev/null \
  || die "pinned ZBM EFI asset checksum file does not match its bytes"

if [ "${BUILD_ISO_NICED:-}" != 1 ]; then
  BUILD_ISO_NICED=1 exec nice -n 19 ionice -c3 bash "$(readlink -f "$0")" "${ORIG_ARGS[@]}"
fi

[ -n "$SCRATCH_PARENT" ] || SCRATCH_PARENT=$(dirname "$OUT")
OUT_DIR=$(dirname "$OUT")
OUT_NAME=$(basename "$OUT")
mkdir -p "$SCRATCH_PARENT" "$OUT_DIR"
PART=$OUT.part.$$
SHA_PART=$OUT.sha256.$$
[ ! -e "$PART" ] && [ ! -e "$SHA_PART" ] || die "temporary build path already exists"
SCRATCH=$(mktemp -d "$SCRATCH_PARENT/dr-zfs-build.XXXXXX") || die "cannot create a fresh scratch directory"
OUTPUT_PUBLISHED=0
OUTPUT_ISO_CREATED=0
OUTPUT_SHA_CREATED=0
cleanup() {
  rm -rf -- "$SCRATCH"
  rm -f -- "$PART" "$SHA_PART"
  if [ "$OUTPUT_PUBLISHED" != 1 ]; then
    [ "$OUTPUT_ISO_CREATED" != 1 ] || rm -f -- "$OUT"
    [ "$OUTPUT_SHA_CREATED" != 1 ] || rm -f -- "$OUT.sha256"
  fi
}
trap cleanup EXIT

STAGE=$SCRATCH/stage
mkdir -p "$STAGE/dr/assets" "$STAGE/dr/files" "$STAGE/hooks"
printf 'zfs\n' >"$STAGE/dr/target-filesystem"
install -m 0755 "$HERE/dr-zfs-autoinstall.sh" "$STAGE/dr/dr-zfs-autoinstall.sh"
install -m 0755 "$HERE/dr-plan" "$STAGE/dr/dr-plan"
install -m 0755 "$HERE/../poc/dr-pick-disk" "$STAGE/dr/dr-pick-disk"
install -m 0755 "$HERE/../poc/install-zfs.sh" "$STAGE/dr/install-zfs.sh"
install -m 0755 "$HERE/../poc/zfs-root-mountpoint.sh" "$STAGE/dr/zfs-root-mountpoint.sh"
install -m 0755 "$HERE/../poc/zfs-network-config.sh" "$STAGE/dr/zfs-network-config.sh"
cp -a "$HERE/../files/." "$STAGE/dr/files/"
find "$STAGE/dr/files" \
  \( -type d -name __pycache__ -o -type f \( -name '*.pyc' -o -name '*.pyo' \) \) \
  -prune -exec rm -rf -- {} +
install -m 0444 "$ZBM_ASSETS/$EFI" "$STAGE/dr/assets/zfsbootmenu.efi"
install -m 0444 "$ZBM_ASSETS/zbm-artifact.manifest" "$STAGE/dr/assets/zbm-artifact.manifest"
install -m 0755 "$HERE/zfs-config-hook.sh" "$STAGE/hooks/20-dr-zfs-autoinstall.sh"
[ -z "$CONF" ] || install -m 0644 "$CONF" "$STAGE/dr/dr-install.conf"
[ -z "$CONF" ] || "$HERE/dr-plan" --check-config --config "$CONF" >/dev/null 2>"$SCRATCH/conf.err" \
  || { cat "$SCRATCH/conf.err" >&2; die "the embedded config does not validate"; }

xorriso -osirrox on -indev "$BASE" -extract /boot/grub/grub.cfg "$SCRATCH/grub.base" >/dev/null 2>&1 \
  || die "cannot read /boot/grub/grub.cfg from the base"
chmod u+w "$SCRATCH/grub.base"
KERNEL=$(sed -n 's|^[[:space:]]*linux[[:space:]]*\(/live/vmlinuz[^ ]*\).*|\1|p' "$SCRATCH/grub.base" | head -n1)
INITRD=$(sed -n 's|^[[:space:]]*initrd[[:space:]]*\(/live/initrd[^ ]*\).*|\1|p' "$SCRATCH/grub.base" | head -n1)
[ -n "$KERNEL" ] && [ -n "$INITRD" ] || die "cannot find the Live kernel/initrd in the base grub.cfg"
grep -q '^# Live boot' "$SCRATCH/grub.base" || die "base grub.cfg has no '# Live boot' marker"
{
  echo 'set default=0'
  echo 'set timeout=10'
  awk -v k="$KERNEL" -v i="$INITRD" '
    /^# Live boot/ && !done {
      print "# debian-rollback ZFS entries (added by build-zfs-iso.sh)"
      print "# overlay-size=75%: the DKMS build of zfs.ko happens INSIDE the RAM-backed live overlay, which live-boot"
      print "# sizes at 50 percent of RAM by default (9990-overlay.sh, size=${OVERLAY_SIZE:-50%). At 2048 MiB that is"
      print "# 983 MiB and the link was measured failing with 113 MiB free; 75 percent raises the ceiling to about"
      print "# 1536 MiB. Set on BOTH entries because the overlay is sized at mount time and cannot be raised later."
      print "menuentry \"debian-rollback ZFS: UNATTENDED install (UEFI)\" {"
      print "\tlinux\t" k " boot=live components overlay-size=75% live-config.hooks=file:///run/live/medium/live/config-hooks/20-dr-zfs-autoinstall.sh dr.mode=auto dr.after=poweroff console=tty0 console=ttyS0,115200n8"
      print "\tinitrd\t" i
      print "}"
      print "menuentry \"debian-rollback ZFS: live system with installer payload\" {"
      print "\tlinux\t" k " boot=live components overlay-size=75% live-config.hooks=file:///run/live/medium/live/config-hooks/20-dr-zfs-autoinstall.sh console=tty0 console=ttyS0,115200n8"
      print "\tinitrd\t" i
      print "}"
      done=1
    }
    { print }' "$SCRATCH/grub.base"
} >"$SCRATCH/grub.cfg"
grep -qx 'source /boot/grub/config.cfg' "$SCRATCH/grub.cfg" \
  || die "base grub.cfg has no source /boot/grub/config.cfg line"
sed -i 's|^source /boot/grub/config.cfg$|source /boot/grub/config.cfg\nset default=0\nset timeout=10|' "$SCRATCH/grub.cfg"

xorriso -indev "$BASE" -outdev "$PART" -boot_image any replay \
  -map "$STAGE/dr" /dr \
  -map "$STAGE/hooks" /live/config-hooks \
  -map "$SCRATCH/grub.cfg" /boot/grub/grub.cfg \
  -chown_r 0 /dr -- -chgrp_r 0 /dr -- -commit >"$SCRATCH/xorriso.log" 2>&1 \
  || { tail -n 20 "$SCRATCH/xorriso.log" >&2; die "xorriso failed"; }
ISO_SHA256=$(sha256sum "$PART" | awk '{print $1}')
printf '%s  %s\n' "$ISO_SHA256" "$OUT_NAME" >"$SHA_PART"
ln -- "$PART" "$OUT" || die "output appeared during the build: $OUT"
OUTPUT_ISO_CREATED=1
rm -f -- "$PART"
ln -- "$SHA_PART" "$OUT.sha256" || die "output checksum appeared during the build: $OUT.sha256"
OUTPUT_SHA_CREATED=1
rm -f -- "$SHA_PART"
OUTPUT_PUBLISHED=1
trap - EXIT
cleanup
echo "$OUT $(stat -c %s "$OUT") bytes (target filesystem: zfs; Live boot: GRUB)"
