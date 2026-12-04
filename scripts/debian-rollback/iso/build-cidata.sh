#!/usr/bin/env bash
# build-cidata.sh --config dr-install.conf --out IMAGE [--user-data FILE] [--meta-data FILE]
#
# Make the config medium: a small image whose volume label is CIDATA holding dr-install.conf. ONE medium serves BOTH
# purposes of the physical-install flow: dr-autoinstall reads dr-install.conf from its top level while the live system
# installs, and the FIRST BOOT of the installed system reads cloud-init's NoCloud seed from the same top level as
# user-data/meta-data (L2). The seed options are optional and independent of --config, which stays REQUIRED: the medium is
# still an install config first. Nothing about the seed is validated here (dr-plan --check-config sees dr-install.conf
# only, and no part of this image's seed is interpreted by this product); the two files are imaged byte for byte, under
# the names cloud-init looks for. A cloud-init-only medium, seed without dr-install.conf, is NOT a config medium and
# dr-autoinstall refuses it by name.
# For a physical host, write it
# to a USB stick yourself (`dd`, careful with the device name: this script never writes to a device and refuses a /dev path).
# For the guest tests it is attached read-only as a virtio disk (`vm-lab start --plain-host --config-disk`). ISO9660 (Rock
# Ridge) is used so that no root and no mount are needed to build it, and it is also the filesystem cloud-init's NoCloud
# datasource READS: dr-autoinstall mounts any device labelled cidata read-only, whatever its filesystem, but the seed is a
# different reader with its own rule, so a stick written vfat or ISO9660 serves both purposes and one written btrfs or ext4
# silently loses the seed (the install still works). The label counts in any letter case (CIDATA, cidata, CiData) and padded with
# leading/trailing blanks: a medium so labelled is USED or the install is REFUSED, and EXACTLY ONE may be labelled that
# way (two, a hybrid image included, refuse before any mount); a config that sets nothing is refused too (D41, D42), see
# docs/INSTALLATION-ARCHITECTURE.md.
# The config is validated with dr-plan --check-config first (unknown keys, bad characters and duplicates are refused,
# and so is a config with no non-empty known key).
#
# Every CIDATA image is a credential: the config it carries may set ROOT_PASSWORD in clear text, and the seed it MAY
# carry can hold a password hash, a token for the operator's own first-boot automation, or a private file, and every
# image carries one of the two, so the guarantee is unconditional (DR-160, the mechanism iso/build-iso.sh uses since
# DR-156). Both seed files are read whole and refused by name when they are missing, a symlink, not a regular file or
# not readable (a build never follows a link into something else, and never images a directory):
#   * the image is written into a fresh 0700 private directory beside --out, so the final move into place is a rename on
#     one filesystem and the image is unreadable to anybody else while it is written (the writer also runs under umask 077),
#   * the finished part file's mode is set to 0600 and read back, and a filesystem that does not apply that mode is
#     refused instead of published,
#   * a failed build leaves an older file at --out untouched and nothing beside it: the script removes only what it
#     created, never a part file it found,
#   * the mode is a property of the file on this filesystem: a COPY of the image (a stick written with `dd`, an upload,
#     another user's job directory) does not keep it, so treat every copy exactly like the config it holds,
#   * and this needs a filesystem with POSIX modes for --out's directory and for $TMPDIR: on vfat/exFAT, or on a mount
#     whose modes are decided by the mount, chmod does not apply; the build is refused unless the mount itself shows the
#     image as 0600, and that refusal comes only after the bytes were written. The config is copied in clear text into a
#     cidata.* directory under $TMPDIR first, protected only by that directory's 0700 mode, which a TMPDIR without POSIX
#     modes does not give and nothing checks.
# No credentials document is written beside the image (unlike iso/build-iso.sh, whose document records the password hash
# and the baked keys): the config file the caller passes is its own record, so keep it as carefully as the image.
# A killed build leaves .dr-cidata.* beside --out and a cidata.* directory in $TMPDIR (default /tmp), both holding a copy
# of the config; a later build does not clean them up. Check for them and delete them.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
die() { echo "build-cidata: $*" >&2; exit 1; }
CONF="" OUT="" USER_DATA="" META_DATA=""
while [ $# -gt 0 ]; do
  case "$1" in
    --config) CONF=${2:?}; shift 2 ;;
    --out) OUT=${2:?}; shift 2 ;;
    --user-data) USER_DATA=${2:?}; shift 2 ;;
    --meta-data) META_DATA=${2:?}; shift 2 ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -f "$CONF" ] || die "--config file not found"
[ -n "$OUT" ] || die "--out is required"
case "$OUT" in /dev/*) die "refusing to write to a device path: $OUT" ;; esac
[ ! -e "$OUT" ] || [ -f "$OUT" ] || die "$OUT exists and is not a regular file"
command -v xorriso >/dev/null || die "xorriso missing"
"$HERE/dr-plan" --check-config --config "$CONF" >/dev/null || die "the config does not validate (see dr-plan's message above)"

# cloud-init's NoCloud seed, when the caller stages one. Both names or neither: cloud-init reads both, and an image with
# half a seed cannot be run on the first boot. Each file is refused BY NAME instead of being followed: a symlink would
# image whatever it points at (possibly outside the caller's intent), a directory has no bytes to image, and a file the
# caller cannot read would be imaged as an empty one.
if [ -n "$USER_DATA" ] && [ -z "$META_DATA" ]; then
  die "--user-data was given and --meta-data was not: cloud-init reads both files and half a seed cannot run; pass --meta-data \"\$FILE\" too, or neither"
fi
if [ -n "$META_DATA" ] && [ -z "$USER_DATA" ]; then
  die "--meta-data was given and --user-data was not: cloud-init reads both files and half a seed cannot run; pass --user-data \"\$FILE\" too, or neither"
fi
for seed_file in "$USER_DATA" "$META_DATA"; do
  [ -n "$seed_file" ] || continue
  [ -L "$seed_file" ] && die "refusing a symlink as a seed file: $seed_file (the image must carry the bytes the caller staged, never a link's target)"
  [ -e "$seed_file" ] || die "seed file not found: $seed_file"
  [ -f "$seed_file" ] || die "refusing a seed path that is not a regular file: $seed_file"
  [ -r "$seed_file" ] || die "seed file is not readable by this build: $seed_file"
done

# Every path the EXIT trap removes is initialised here, before the trap is armed: a value inherited from the caller's
# environment (an exported CIDATA_STAGE or CIDATA_TREE) must never name something this run did not create. The trap
# removes the private output directory FIRST, then the temp tree, and nothing else.
CIDATA_TREE=""
CIDATA_STAGE=""
trap 'if [ -n "${CIDATA_STAGE:-}" ]; then rm -rf -- "$CIDATA_STAGE"; fi; if [ -n "${CIDATA_TREE:-}" ]; then rm -rf -- "$CIDATA_TREE"; fi' EXIT

CIDATA_TREE=$(mktemp -d "${TMPDIR:-/tmp}/cidata.XXXXXX") || die "cannot create the temporary tree"
mkdir "$CIDATA_TREE/tree"   # only this directory is imaged; the error log lives next to it, never inside
install -m 0644 "$CONF" "$CIDATA_TREE/tree/dr-install.conf"
# The NoCloud names are the image's own file names: cloud-init looks for user-data and meta-data at the medium's top
# level, and a renamed copy is a seed it never finds. install rather than cp follows no link at the destination either.
if [ -n "$USER_DATA" ]; then
  install -m 0644 "$USER_DATA" "$CIDATA_TREE/tree/user-data" || die "cannot stage the user-data file $USER_DATA"
  install -m 0644 "$META_DATA" "$CIDATA_TREE/tree/meta-data" || die "cannot stage the meta-data file $META_DATA"
fi

OUT_DIR=$(dirname "$OUT")
OUT_NAME=$(basename "$OUT")
# The image is written inside a fresh private directory in --out's OWN directory, so the final move into place stays a
# rename on one filesystem. The part file keeps its name: <basename of --out>.part.
CIDATA_STAGE=$(mktemp -d "$OUT_DIR/.dr-cidata.XXXXXX") || die "cannot create a private build directory beside $OUT"
chmod 700 "$CIDATA_STAGE" || { rm -rf -- "$CIDATA_STAGE"; CIDATA_STAGE=""; die "cannot set 0700 on the private build directory $OUT_DIR/.dr-cidata.XXXXXX"; }
OUT_PART=$CIDATA_STAGE/$OUT_NAME.part
# The image carries the config from its first byte: the writer runs under umask 077 inside the 0700 directory, the
# finished file is then set to 0600 and read back. The read-back refuses a filesystem that does not apply that mode; it
# does not turn a writer that ignored the umask into a failed build (the chmod repairs the finished file, and the 0700
# directory is what covers the write).
CALLER_UMASK=$(umask)
umask 077
xorriso -as mkisofs -quiet -V CIDATA -r -J -o "$OUT_PART" "$CIDATA_TREE/tree" >/dev/null 2>"$CIDATA_TREE/err" \
  || { cat "$CIDATA_TREE/err" >&2; die "xorriso failed"; }
umask "$CALLER_UMASK"
chmod 600 "$OUT_PART" || die "cannot set 0600 on the image $OUT_PART"
IMAGE_MODE=$(stat -c %a "$OUT_PART") || die "cannot read the file mode of the image $OUT_PART"
[ "$IMAGE_MODE" = 600 ] \
  || die "the image $OUT_PART is mode $IMAGE_MODE, not 0600, although every CIDATA image carries the install config; refusing to publish it"
mv "$OUT_PART" "$OUT" || die "cannot move the image from $OUT_PART into place"
# the private build directory is gone as soon as it is empty; the EXIT trap removes it on every other path
rm -rf -- "$CIDATA_STAGE"; CIDATA_STAGE=""
echo "$OUT $(stat -c %s "$OUT") bytes"
