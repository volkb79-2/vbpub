#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's iso/*.sh glob is the gate.
# Fetch and authenticate the pinned ZFSBootMenu recovery EFI image.
# Output is an immutable shared build input; callers resolve its directory via cowtree.
set -euo pipefail

VERSION=v3.1.0
ASSET=zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI
ASSET_SHA256=9910458dfe7fc2895214922e22b6ae2513cd0f5a43d4d3c5526eee26e69a2198
SIGNER_FINGERPRINT=971D2693A47CA0E203E1C5DA312485BE75E3D7AC
KEY_URL=https://raw.githubusercontent.com/zbm-dev/zfsbootmenu/v3.1.0/releng/keys
RELEASE_URL=https://github.com/zbm-dev/zfsbootmenu/releases/download/v3.1.0
SIGNER_KEY_URL="https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x$SIGNER_FINGERPRINT"

OUT_DIR=
die() { echo "fetch-zbm-efi: $*" >&2; exit 1; }
while [ "$#" -gt 0 ]; do
  case "$1" in
    --out-dir) OUT_DIR=${2:?}; shift 2 ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -n "$OUT_DIR" ] || die "--out-dir is required"
case "$OUT_DIR" in /dev/*) die "refusing device output path: $OUT_DIR" ;; esac
for tool in curl gpg signify-openbsd sha256sum; do
  command -v "$tool" >/dev/null 2>&1 || die "required tool is missing: $tool"
done
[ ! -e "$OUT_DIR" ] || die "output path already exists: $OUT_DIR"

PARENT=$(dirname "$OUT_DIR")
mkdir -p "$PARENT"
SCRATCH=$(mktemp -d "$PARENT/.zbm-fetch.XXXXXX")
GNUPG_HOME=
cleanup() {
  rm -rf -- "$SCRATCH"
  [ -z "$GNUPG_HOME" ] || rm -rf -- "$GNUPG_HOME"
}
trap cleanup EXIT
# GnuPG's agent socket is limited by AF_UNIX path length. Keep its home under
# /tmp instead of the often-long worktree path used for the artifact scratch.
GNUPG_HOME=$(mktemp -d /tmp/dr-zbm-gnupg.XXXXXX)
chmod 0700 "$GNUPG_HOME"

fetch() {
  local url=$1 name=$2
  curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 15 --max-time 180 \
    -o "$SCRATCH/$name" "$url" || die "download failed: $url"
  [ -s "$SCRATCH/$name" ] || die "download was empty: $name"
}

fetch "$RELEASE_URL/$ASSET" "$ASSET"
fetch "$RELEASE_URL/sha256.sig" sha256.sig
fetch "$KEY_URL/zfsbootmenu.pub" zfsbootmenu.pub
fetch "$KEY_URL/zfsbootmenu.pub.gpg" zfsbootmenu.pub.gpg
fetch "$SIGNER_KEY_URL" zfsbootmenu-signing-key.asc

# Import through HTTPS instead of GPG's keyserver protocol: tester-unified does
# not need dirmngr, and the pinned full fingerprint authenticates the result.
gpg --homedir "$GNUPG_HOME" --batch --import "$SCRATCH/zfsbootmenu-signing-key.asc" \
  >"$SCRATCH/gpg-import.log" 2>&1 \
  || { cat "$SCRATCH/gpg-import.log" >&2; die "could not import the pinned ZFSBootMenu public-key signer"; }
KEY_FINGERPRINT=$(gpg --homedir "$GNUPG_HOME" --batch --with-colons --fingerprint \
  "$SIGNER_FINGERPRINT" | awk -F: '$1 == "fpr" { print $10; exit }')
[ "$KEY_FINGERPRINT" = "$SIGNER_FINGERPRINT" ] \
  || die "downloaded GPG key fingerprint does not match the pinned signer"

gpg --homedir "$GNUPG_HOME" --batch --status-fd 1 --verify "$SCRATCH/zfsbootmenu.pub.gpg" \
  >"$SCRATCH/gpg-status" 2>"$SCRATCH/gpg-verify.log" \
  || die "the ZFSBootMenu signify key's OpenPGP signature is invalid"
STATUS_FINGERPRINT=$(awk '$1 == "[GNUPG:]" && $2 == "VALIDSIG" { print $3; exit }' "$SCRATCH/gpg-status")
[ "$STATUS_FINGERPRINT" = "$SIGNER_FINGERPRINT" ] \
  || die "OpenPGP signature was not made by the pinned ZFSBootMenu signer"
gpg --homedir "$GNUPG_HOME" --batch --output "$SCRATCH/verified-zfsbootmenu.pub" \
  --decrypt "$SCRATCH/zfsbootmenu.pub.gpg" >"$SCRATCH/gpg-decrypt.log" 2>&1 \
  || die "could not extract the signed ZFSBootMenu signify key"
cmp -s "$SCRATCH/verified-zfsbootmenu.pub" "$SCRATCH/zfsbootmenu.pub" \
  || die "downloaded signify key differs from the inline-signed key"

(cd "$SCRATCH" && signify-openbsd -C -p zfsbootmenu.pub -x sha256.sig "$ASSET") \
  >"$SCRATCH/signify.log" 2>&1 \
  || { cat "$SCRATCH/signify.log" >&2; die "ZFSBootMenu release signature verification failed"; }
ACTUAL_SHA256=$(sha256sum "$SCRATCH/$ASSET" | awk '{print $1}')
[ "$ACTUAL_SHA256" = "$ASSET_SHA256" ] \
  || die "EFI hash mismatch: expected $ASSET_SHA256, got $ACTUAL_SHA256"
KEY_SHA256=$(sha256sum "$SCRATCH/zfsbootmenu.pub" | awk '{print $1}')
SIGNER_KEY_SHA256=$(sha256sum "$SCRATCH/zfsbootmenu-signing-key.asc" | awk '{print $1}')

cat >"$SCRATCH/zbm-artifact.manifest" <<EOF
ZBM_VERSION=$VERSION
ZBM_ASSET_NAME=$ASSET
ZBM_ASSET_SHA256=$ACTUAL_SHA256
ZBM_SIGNIFY_KEY_SHA256=$KEY_SHA256
ZBM_GPG_SIGNER_KEY_SHA256=$SIGNER_KEY_SHA256
ZBM_SIGNER_FINGERPRINT=$SIGNER_FINGERPRINT
EOF
printf '%s  %s\n' "$ACTUAL_SHA256" "$ASSET" >"$SCRATCH/$ASSET.sha256"
chmod 0444 "$SCRATCH/$ASSET" "$SCRATCH/$ASSET.sha256" "$SCRATCH/zbm-artifact.manifest" \
  "$SCRATCH/sha256.sig" "$SCRATCH/zfsbootmenu.pub" "$SCRATCH/zfsbootmenu.pub.gpg" \
  "$SCRATCH/zfsbootmenu-signing-key.asc"
mkdir -m 0755 "$SCRATCH/output"
for file in "$ASSET" "$ASSET.sha256" zbm-artifact.manifest sha256.sig zfsbootmenu.pub zfsbootmenu.pub.gpg zfsbootmenu-signing-key.asc; do
  mv "$SCRATCH/$file" "$SCRATCH/output/$file"
done
mv "$SCRATCH/output" "$OUT_DIR"
trap - EXIT
rm -rf "$SCRATCH"
echo "fetch-zbm-efi: $OUT_DIR/$ASSET sha256=$ACTUAL_SHA256 signer=$SIGNER_FINGERPRINT"
