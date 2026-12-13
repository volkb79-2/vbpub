#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's iso/*.sh glob is the gate.
# build-combined-iso.sh: remaster the official Debian live ISO with both target installer payloads.
#
#   build-combined-iso.sh --base BASE.iso --out OUT.iso --bootloader grub|systemd-boot --zbm-assets DIR
#                [--config dr-install.conf] [--root-ssh-keys FILE]
#                [--root-password first-boot|fixed] [--scratch PARENT_DIR] [--allow-unverified]
#                [--secure-boot]
#
# No squashfs or initrd is rebuilt. The overlay is plain files added to the ISO9660 tree:
#   /dr/*                          the installer payload (dr-autoinstall, dr-plan, dr-pick-disk, install-btrfs.sh)
#   /dr/files/                     the complete target-image payload copied with modes
#   /dr/target-bootloader         immutable target choice selected at ISO build time
#   /dr/secure-boot               `yes` when --secure-boot was given (the signed shim/GRUB chain); ABSENT otherwise
#   /dr/root-authorized-keys       the root SSH keys baked into this image (--root-ssh-keys; absent when none)
#   /dr/root-password-mode         first-boot|fixed: where the root password of the installed system comes from
#   /dr/root-password-hash         the baked crypt(3) hash (--root-password fixed); the plaintext is in the document
#   /dr/dr-install.conf            optional ISO-embedded config (--config); a CIDATA stick takes precedence
#   /dr/target-filesystem          `combined`: the runtime config chooses btrfs or zfs
#   /dr/dr-zfs-autoinstall.sh, /dr/install-zfs.sh, ZBM helpers and pinned assets: ZFS target payload
#   /live/config-hooks/10-dr-autoinstall   run by live-config when the command line has live-config.hooks=file:///run/live/medium/live/config-hooks/10-dr-autoinstall
#   /boot/grub/grub.cfg            two new first entries (unattended, and live with the payload), the rest unchanged
# The base ISO's boot catalog is replayed (`-boot_image any replay`), so UEFI booting works as in the base. The BIOS
# (isolinux) menu is unchanged: the installer is UEFI-only. md5sum.txt/sha256sum.txt on the medium describe the base
# files; they are not regenerated (the 'verify checksums' menu entry of the base will report the changed grub.cfg).
#
# Every build writes the ISO into a fresh 0700 private directory beside --out, so the final move into place is a
# rename. An ISO that embeds a secret is a credential: a build embeds one when the root password is `fixed` (the
# crypt(3) hash is staged as /dr/root-password-hash) or when any --config is given (it is embedded as
# /dr/dr-install.conf without being inspected, and it may set ROOT_PASSWORD in clear text). Only such a build creates
# the image 0600: the writer runs under umask 077, the finished part file's mode is set to 0600 and read back, and a
# filesystem that does not apply that mode is refused. The read-back does NOT turn a writer that ignores the umask
# into a failed build: the 0700 directory protects the write, and the chmod repairs the finished file. The credentials
# document beside the image states the claim. A copy of the image (a Ventoy stick, an upload, another user's job
# directory) does not keep that mode, so a copy must be treated like the credentials document. A build that embeds no
# secret keeps the caller's umask. Baked root SSH keys are public keys and are not a secret. DR-156.
#
# Controller conditions: one process under nice -n 19 / ionice -c3, scratch only inside the given directory (default
# next to the output), no docker, no write to any device (output is a file), scratch removed on exit. The base ISO is
# read-only and its sha256 is checked against BASE.iso.sha256 when that file exists.
#
# The 0600 guarantee needs a filesystem with POSIX modes for --out's directory. --scratch holds the staged payload (the
# baked hash and any embedded config password included), and its mode, and the mode of the part file while it is being
# written, is never checked. On vfat/exFAT, or on a mount whose modes are decided by the mount, chmod does not apply:
# a build that EMBEDS A SECRET is refused unless the mount itself shows the finished part file as 0600, and that refusal
# comes only after the bytes were written. A build that embeds no secret never chmods the image and keeps the caller's umask.
#
# The base must be a stock Debian live ISO: its root is listed read-only before anything is created, and a base whose
# root already carries /dr is refused. xorriso merges the mapped payload tree into the base's tree, so a base that is an
# earlier output of this script would keep every /dr member the new tree does not overwrite (`root-authorized-keys`,
# `dr-install.conf`, ...) while the new document describes only what this build staged. A build that cannot list the
# base's root refuses instead of assuming there is no /dr. DR-161.
#
# A build to the same --out REPLACES the earlier credentials document, without asking: for a `fixed` image it is the only
# record of the root password of a machine already installed from the older ISO. The old document is removed just before
# the new ISO is moved into place (the credentials document last), so a build that fails in those two moves can lose it
# too - and when the document move fails, no ISO is left at --out. Save that password before any rebuild (or build to a
# different --out). Operator decision 2026-11-30, D40.
set -euo pipefail

BASE="" OUT="" CONF="" SCRATCH="" SCRATCH_PARENT="" BOOTLOADER="" ZBM_ASSETS="" ALLOW_UNVERIFIED=0 SECURE_BOOT=0
ROOT_SSH_KEYS="" ROOT_PASSWORD_MODE="" ROOT_PASSWORD_EXPLICIT=0 CRED_TMP="" SHA_TMP=""
# Every path the EXIT trap removes is initialised here, before the trap is armed: a value inherited from the caller's
# environment (an exported ISO_STAGE or CRED_TMP) must never name something this run did not create.
ISO_STAGE=""
# One OpenSSH public key line: the rule iso/dr-plan applies to ROOT_SSH_AUTHORIZED_KEY, applied here to the key file.
root_ssh_authorized_key_re='^(ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa) [A-Za-z0-9+/]+={0,3}( [A-Za-z0-9_.@:-]+)?$'
ROOT_SSH_TYPES='ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa'
ORIG_ARGS=("$@")   # the option loop shifts $@ away; the nice re-exec below needs the original list
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
die() { echo "build-combined-iso: $*" >&2; exit 1; }
require_combined_stage() { # require_combined_stage STAGE_ROOT; fail before xorriso if a claimed payload is incomplete
  local stage_root=$1
  [ -f "$stage_root/dr/dr-autoinstall" ] && [ -x "$stage_root/dr/dr-autoinstall" ] \
    || die "combined installer staging is missing executable /dr/dr-autoinstall"
  [ -f "$stage_root/dr/dr-plan" ] && [ -x "$stage_root/dr/dr-plan" ] \
    || die "combined installer staging is missing executable /dr/dr-plan"
  "$HERE/dr-autoinstall" _installer-payload btrfs "$stage_root/dr" \
    || die "combined installer staging lacks the complete btrfs payload"
  "$HERE/dr-autoinstall" _installer-payload zfs "$stage_root/dr" \
    || die "combined installer staging lacks the complete ZFS payload"
  if [ ! -f "$stage_root/dr/target-filesystem" ]; then
    die "combined installer staging lacks target-filesystem=combined"
  fi
  if ! { printf 'combined\n' | cmp -s - "$stage_root/dr/target-filesystem" || printf 'combined\r\n' | cmp -s - "$stage_root/dr/target-filesystem"; }; then
    die "combined installer staging lacks target-filesystem=combined"
  fi
}
# Pure staging check used by test-build-combined-iso.sh; the build calls the same guard on its generated tree.
if [ "${1:-}" = _check-combined-stage ]; then
  require_combined_stage "${2:?staging root}"
  exit 0
fi
while [ $# -gt 0 ]; do
  case "$1" in
    --base) BASE=${2:?}; shift 2 ;;
    --out) OUT=${2:?}; shift 2 ;;
    --bootloader) BOOTLOADER=${2:?}; shift 2 ;;
    --secure-boot) SECURE_BOOT=1; shift ;;   # the signed shim/GRUB chain instead of the unsigned grub-mkimage image
    --config) CONF=${2:?}; shift 2 ;;
    --root-ssh-keys) ROOT_SSH_KEYS=${2:?}; shift 2 ;;   # authorised_keys style: blank and '#' lines skipped, every other line a key
    --root-password) ROOT_PASSWORD_MODE=${2:?}; ROOT_PASSWORD_EXPLICIT=1; shift 2 ;;   # first-boot|fixed
    --zbm-assets) ZBM_ASSETS=${2:?}; shift 2 ;;
    --scratch) SCRATCH_PARENT=${2:?}; shift 2 ;;   # a directory to work in; only a fresh subdirectory of it is created and removed
    --allow-unverified) ALLOW_UNVERIFIED=1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -f "$BASE" ] || die "--base ISO not found"
[ -n "$OUT" ] || die "--out is required"
[ -n "$BOOTLOADER" ] || die "--bootloader is required; build a separate ISO for each target bootloader"
[ -n "$ZBM_ASSETS" ] || die "--zbm-assets is required; fetch and verify the pinned ZBM EFI input first"
case "$OUT" in /dev/*) die "refusing to write to a device path: $OUT" ;; esac
{ [ ! -e "$OUT" ] && [ ! -L "$OUT" ]; } || die "output already exists: $OUT"
{ [ ! -e "$OUT.sha256" ] && [ ! -L "$OUT.sha256" ]; } || die "output checksum already exists: $OUT.sha256"
[ -d "$ZBM_ASSETS" ] || die "ZBM asset directory not found: $ZBM_ASSETS"
case "$BOOTLOADER" in grub|systemd-boot) ;; *) die "--bootloader must be grub or systemd-boot" ;; esac
# Secure Boot can only be honoured with GRUB: this installer builds no signed systemd-boot chain, and a Secure Boot
# firmware starts nothing at the removable-media path unless Microsoft-signed shim is the first stage. Debian does ship
# a signed systemd-boot EFI (`systemd-boot-efi-amd64-signed`) -- it would be the input of a different chain this
# package does not build. Refused HERE, before anything is written, so the choice stays a decision the caller makes and
# never a fallback this script picks (the same rule install-btrfs.sh applies to its own --secure-boot, in the same words).
[ "$SECURE_BOOT" = 0 ] \
  || [ "$BOOTLOADER" = grub ] \
  || die "--secure-boot needs --bootloader grub; this installer has no signed systemd-boot chain, so --secure-boot and --bootloader systemd-boot cannot both be honoured"
case "$OUT" in /dev/*) die "refusing to write to a device path: $OUT" ;; esac
[ ! -e "$OUT" ] || [ -f "$OUT" ] || die "$OUT exists and is not a regular file"
[ -z "$CONF" ] || [ -f "$CONF" ] || die "--config file not found"
command -v xorriso >/dev/null || die "xorriso missing"
command -v sha256sum >/dev/null || die "sha256sum missing"
case "${ROOT_PASSWORD_MODE:-first-boot}" in
  first-boot|fixed) ;;
  *) die "--root-password must be first-boot or fixed, got '$ROOT_PASSWORD_MODE'" ;;
esac
[ -z "$ROOT_SSH_KEYS" ] || { [ -f "$ROOT_SSH_KEYS" ] && [ -r "$ROOT_SSH_KEYS" ]; } \
  || die "--root-ssh-keys $ROOT_SSH_KEYS is not a readable regular file"
# A build that selects the password mode explicitly must not also embed a config that sets a password: the config
# would silently win at install time and the credentials document would name the wrong source.
CONF_PW_KEY=""
CONF_SUITE=""
if [ -n "$CONF" ]; then
  # An EMPTY ROOT_PASSWORD=/ROOT_PASSWORD_HASH= is not a config password: dr-plan drops it and the install falls back to
  # the image's own source, so it must not count here either (the document would name the wrong source).
  CONF_PW_KEY=$(tr -d '\r' <"$CONF" | sed -n -E 's/^(ROOT_PASSWORD|ROOT_PASSWORD_HASH)=.+$/\1/p' | head -n1)
  CONF_SUITE=$(tr -d '\r' <"$CONF" | sed -n -E 's/^SUITE=([A-Za-z0-9_.-]+)$/\1/p' | head -n1)
fi
if [ "$ROOT_PASSWORD_EXPLICIT" = 1 ] && [ -n "$CONF_PW_KEY" ]; then
  die "--root-password and a --config that sets $CONF_PW_KEY are exclusive: the config's password would win at install time; drop either one"
fi
# The first-boot password is shown through /run/issue.d above the console login prompt, which agetty reads only from
# util-linux 2.41 (Debian trixie). An embedded config that asks for another suite while the image's password would come
# from the first boot therefore builds an image that installs a password nothing ever displays: refuse here, where the
# combination is still visible, instead of at install time on the target. A config password keeps any suite working.
if [ "${ROOT_PASSWORD_MODE:-first-boot}" = first-boot ] && [ -z "$CONF_PW_KEY" ]; then
  case "$CONF_SUITE" in
    ''|trixie) ;;
    *) die "this image's root password would come from the first boot, which is only supported on trixie (agetty shows /run/issue.d from util-linux 2.41), but the --config asks for SUITE=$CONF_SUITE: set ROOT_PASSWORD or ROOT_PASSWORD_HASH in the config, or build with --root-password fixed" ;;
  esac
fi
[ -z "$ROOT_PASSWORD_MODE" ] || [ "$ROOT_PASSWORD_MODE" = first-boot ] || command -v openssl >/dev/null \
  || die "openssl is required to hash the fixed root password (openssl passwd -6 -stdin)"

if [ "${BUILD_ISO_NICED:-}" != 1 ]; then BUILD_ISO_NICED=1 exec nice -n 19 ionice -c3 bash "$(readlink -f "$0")" "${ORIG_ARGS[@]}"; fi

if [ -f "$BASE.sha256" ]; then
  want=$(cut -d' ' -f1 <"$BASE.sha256"); got=$(sha256sum "$BASE" | cut -d' ' -f1)
  [ "$want" = "$got" ] || die "base ISO sha256 does not match $BASE.sha256"
elif [ "$ALLOW_UNVERIFIED" = 1 ]; then
  echo "build-combined-iso: WARNING no $BASE.sha256, base ISO NOT verified (--allow-unverified)" >&2
else
  die "no $BASE.sha256 next to the base ISO; verify the download and add it, or pass --allow-unverified"
fi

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

# --- the base must not already carry /dr (DR-161) ------------------------------------------------------------------
# List the ROOT of the base (read-only) and decide from a SUCCESSFUL listing: a base that carries /dr keeps every member
# the mapped staging tree does not overwrite. Files of an earlier build (root-authorized-keys, dr-install.conf, a root
# password hash) would stay in the new image, and a leftover key file and a leftover config would be USED - dr-autoinstall
# passes those keys to the installer and reads that config as the ISO-embedded one - although this build's credentials
# document does not mention them. (The hash is not used: dr-autoinstall reads it for `fixed` only, and a `fixed` build
# overwrites it.)
# Fail closed both ways: a listing that fails, and a listing that does not name /boot (every usable base has
# /boot/grub/grub.cfg, so a parse that matched nothing cannot pass), are both refusals - never "the base has no /dr".
# The listing is a variable, not a pipe: `grep -q` exits at its first match, and under `pipefail` a printf still writing
# a large listing then fails the PIPELINE although grep matched, which reads as "no match" (one line accepted a base
# carrying /dr, the next refused a stock one).
if ! BASE_ROOT_LISTING=$(xorriso -sh_style_result on -indev "$BASE" -find / -maxdepth 1 -- 2>/dev/null); then
  die "the base ISO $BASE could not be listed (xorriso failed on -indev), so whether it already carries /dr is unknown; refusing to build: the base must be a stock Debian live ISO"
fi
if ! grep -qxF -- /boot <<<"$BASE_ROOT_LISTING"; then
  die "the base ISO $BASE could not be listed as a Debian live ISO (its root listing does not name /boot), so whether it already carries /dr is unknown; refusing to build: the base must be a stock Debian live ISO"
fi
if grep -qxF -- /dr <<<"$BASE_ROOT_LISTING"; then
  die "the base ISO $BASE already carries /dr: files of an earlier build (root-authorized-keys, dr-install.conf, a root password hash) would stay in the new image, and a leftover key file and a leftover config would be used although this build's document does not mention them; the base must be a stock Debian live ISO, not an earlier output of this script"
fi

# the scratch is always a fresh directory created here; only that directory is removed on exit, never --scratch itself
[ -n "$SCRATCH_PARENT" ] || SCRATCH_PARENT=$(dirname "$OUT")
mkdir -p "$SCRATCH_PARENT"
SCRATCH=$(mktemp -d "$SCRATCH_PARENT/dr-build.XXXXXX")
# The private directory that holds the part ISO (it carries the baked hash and any embedded config password) is
# removed FIRST, then the scratch, then a half-written credentials document, on every exit, including an interruption
# between the two moves at the end. All three are initialised empty above, so the trap removes only what this run
# created: a directory the caller had in its environment is never named here.
trap 'if [ -n "${ISO_STAGE:-}" ]; then rm -rf -- "$ISO_STAGE"; fi; rm -rf -- "${SCRATCH:-}"; if [ -n "${CRED_TMP:-}" ]; then rm -f -- "$CRED_TMP"; fi; if [ -n "${SHA_TMP:-}" ]; then rm -f -- "$SHA_TMP"; fi' EXIT
STAGE=$SCRATCH/stage
mkdir -p "$STAGE/dr/files" "$STAGE/hooks"
printf '%s\n' "$BOOTLOADER" >"$STAGE/dr/target-bootloader"
printf 'combined\n' >"$STAGE/dr/target-filesystem"
# The boot CHAIN, fixed at build time like the bootloader: dr-autoinstall reads the member's PRESENCE, so an image built
# without --secure-boot carries NO /dr/secure-boot at all (never one holding "no"). Absence keeps meaning what it meant
# for every image built before this option existed: the unsigned chain.
if [ "$SECURE_BOOT" = 1 ]; then printf 'yes\n' >"$STAGE/dr/secure-boot"; fi

# --- what makes this ISO a credential (ONE decision, driving both the file mode and the document's claim) ---------
# A build embeds a secret when the root password is fixed (the hash is staged) or when any --config is given: the
# config's content is embedded without being inspected, and it may set ROOT_PASSWORD in clear text. A baked root SSH
# key is a public key and is not a secret. Any later secret payload (the API key option of DR-148, when it exists) must
# add its reason HERE, so that the mode and the credentials document cannot disagree with what the image carries.
ROOT_PASSWORD_MODE=${ROOT_PASSWORD_MODE:-first-boot}
# The boot CHAIN this image installs, stated once here and used by both the staged marker and the credentials document
# (they cannot disagree, the way the password claim and the staged hash cannot). `signed-shim` and `os` are dr-state's
# own BOOT_CHAIN_* values (core.py:46-49), so an installed system reads back exactly what this build decided.
if [ "$SECURE_BOOT" = 1 ]; then TARGET_BOOT_CHAIN=signed-shim; else TARGET_BOOT_CHAIN=os; fi
ISO_SECRET_REASONS=""
if [ "$ROOT_PASSWORD_MODE" = fixed ]; then ISO_SECRET_REASONS="root password hash"; fi
if [ -n "$CONF" ]; then ISO_SECRET_REASONS="${ISO_SECRET_REASONS:+$ISO_SECRET_REASONS, }embedded install config"; fi

# --- what the image ships for the root password and the root SSH keys --------------------------------------------
# The mode marker is always staged (there is no "no password" image: every image ends up with a working console login).
# The plaintext of a fixed password exists only in the credentials document written at the end; only its crypt(3) hash
# goes into the ISO. Nothing here prints a password, and no argument list ever carries one.
printf '%s\n' "$ROOT_PASSWORD_MODE" >"$STAGE/dr/root-password-mode"
FIXED_PASSWORD=""
if [ "$ROOT_PASSWORD_MODE" = fixed ]; then
  # 12 characters from A-Z0-9 out of /dev/urandom. head closes the pipe early, so the generator must tolerate SIGPIPE
  # under `set -o pipefail`; a short result would also print a failing pipeline, so the length is verified.
  FIXED_PASSWORD=$( (head -c 4096 /dev/urandom || true) | tr -dc 'A-Z0-9' | head -c 12) || true
  [ "${#FIXED_PASSWORD}" = 12 ] || die "cannot generate a 12-character root password from /dev/urandom (got ${#FIXED_PASSWORD} characters)"
  # openssl reads the plaintext on stdin: it never reaches an argument list or the screen.
  FIXED_HASH=$(printf '%s' "$FIXED_PASSWORD" | openssl passwd -6 -stdin) || die "cannot hash the fixed root password (openssl passwd -6 -stdin)"
  # a crypt(3) hash, the same shape iso/dr-plan enforces on a config's ROOT_PASSWORD_HASH
  hash_re='^(\$[A-Za-z0-9./,=-]+){3,}$'
  [[ "$FIXED_HASH" =~ $hash_re ]] || die "openssl produced something that is not a crypt(3) hash; refusing to stage it"
  printf '%s\n' "$FIXED_HASH" >"$STAGE/dr/root-password-hash"
fi
BAKED_KEYS=""
if [ -n "$ROOT_SSH_KEYS" ]; then
  # authorised_keys style: blank lines and lines starting with '#' are skipped, one trailing CR is ignored, every other
  # line must be one OpenSSH public key. A refusal names the line number and never echoes the line (a key is a
  # credential-shaped string that must not land in a log).
  lineno=0
  key_file_stage="$STAGE/dr/root-authorized-keys"
  : >"$key_file_stage"
  while IFS= read -r line || [ -n "$line" ]; do
    lineno=$((lineno + 1))
    line=${line%$'\r'}
    case "$line" in ''|'#'*) continue ;; esac
    if [[ ! "$line" =~ $root_ssh_authorized_key_re ]]; then
      die "--root-ssh-keys $ROOT_SSH_KEYS line $lineno is not exactly one OpenSSH public key ($ROOT_SSH_TYPES, one base64 field, optional comment; no options, no quotes, not a private key)"
    fi
    printf '%s\n' "$line" >>"$key_file_stage"
    BAKED_KEYS+="$line"$'\n'
  done <"$ROOT_SSH_KEYS"
  nkeys=$(grep -c . "$key_file_stage" || true)
  [ "$nkeys" -gt 0 ] || die "--root-ssh-keys $ROOT_SSH_KEYS holds no public key line (blank lines and '#' comments are skipped)"
fi

for f in dr-autoinstall dr-plan; do install -m 0755 "$HERE/$f" "$STAGE/dr/$f"; done
install -m 0755 "$HERE/../poc/dr-pick-disk" "$STAGE/dr/dr-pick-disk"
install -m 0755 "$HERE/../poc/install-btrfs.sh" "$STAGE/dr/install-btrfs.sh"
# Both installers consume the same merged runtime source tree. Copy it once, with the same modes used by each separate
# builder, so the two dispatch choices receive byte-identical /dr/files content.
cp -a "$HERE/../files/." "$STAGE/dr/files/"
find "$STAGE/dr/files" \
  \( -type d -name __pycache__ -o -type f \( -name '*.pyc' -o -name '*.pyo' \) \) \
  -prune -exec rm -rf -- {} +
install -m 0755 "$HERE/dr-zfs-autoinstall.sh" "$STAGE/dr/dr-zfs-autoinstall.sh"
install -m 0755 "$HERE/../poc/install-zfs.sh" "$STAGE/dr/install-zfs.sh"
install -m 0755 "$HERE/../poc/zfs-root-mountpoint.sh" "$STAGE/dr/zfs-root-mountpoint.sh"
install -m 0755 "$HERE/../poc/zfs-network-config.sh" "$STAGE/dr/zfs-network-config.sh"
mkdir -p "$STAGE/dr/assets"
install -m 0444 "$ZBM_ASSETS/$EFI" "$STAGE/dr/assets/zfsbootmenu.efi"
install -m 0444 "$ZBM_ASSETS/zbm-artifact.manifest" "$STAGE/dr/assets/zbm-artifact.manifest"
install -m 0755 "$HERE/config-hook" "$STAGE/hooks/10-dr-autoinstall"
[ -z "$CONF" ] || install -m 0644 "$CONF" "$STAGE/dr/dr-install.conf"
[ -z "$CONF" ] || "$HERE/dr-plan" --check-config --config "$CONF" >/dev/null 2>"$SCRATCH/conf.err" \
  || { cat "$SCRATCH/conf.err" >&2; die "the embedded config does not validate"; }
require_combined_stage "$STAGE"

# grub.cfg: new first entries; kernel and initrd names are read from the base (the version changes per release)
xorriso -osirrox on -indev "$BASE" -extract /boot/grub/grub.cfg "$SCRATCH/grub.base" >/dev/null 2>&1 || die "cannot read /boot/grub/grub.cfg from the base"
chmod u+w "$SCRATCH/grub.base"
kernel=$(sed -n 's|^[[:space:]]*linux[[:space:]]*\(/live/vmlinuz[^ ]*\).*|\1|p' "$SCRATCH/grub.base" | head -n1)
initrd=$(sed -n 's|^[[:space:]]*initrd[[:space:]]*\(/live/initrd[^ ]*\).*|\1|p' "$SCRATCH/grub.base" | head -n1)
[ -n "$kernel" ] && [ -n "$initrd" ] || die "cannot find the live kernel/initrd in the base grub.cfg"
grep -q '^# Live boot' "$SCRATCH/grub.base" || die "base grub.cfg has no '# Live boot' marker line to insert before"
{
  echo 'set default=0'
  echo 'set timeout=10'
  awk -v k="$kernel" -v i="$initrd" '
    /^# Live boot/ && !done {
      print "# debian-rollback entries (added by build-combined-iso.sh)"
      print "# Secure-Boot-ON firmware: with --secure-boot, the intended route is through the Microsoft CA (shim);"
      print "# guest boot has not yet been verified (DR-186). An unsigned chain needs Secure Boot OFF in the firmware."
      print "# The Linux entries below pass overlay-size=75%: live-boot sizes the RAM-backed overlay tmpfs at 50"
      print "# percent of RAM by default (9990-overlay.sh, size=${OVERLAY_SIZE:-50%}). The ZFS branch builds OpenZFS"
      print "# via DKMS inside that overlay, and at 2048 MiB the default 50 percent (983 MiB) is not enough to link"
      print "# zfs.ko (measured: link failed with 113 MiB free, 871/983 used). 75 percent raises the ceiling to about"
      print "# 1536 MiB at 2048 MiB. It is set on BOTH entries because the overlay is sized at mount time and cannot"
      print "# be raised later. See decision D46 in docs/DESIGN-GUIDE.md."
      print "menuentry \"debian-rollback: UNATTENDED install to the disk named by the config (UEFI)\" {"
      print "\tlinux\t" k " boot=live components overlay-size=75% noeject live-config.hooks=file:///run/live/medium/live/config-hooks/10-dr-autoinstall dr.mode=auto console=tty0 console=ttyS0,115200n8"
      print "\tinitrd\t" i
      print "}"
      print "menuentry \"debian-rollback: live system with the installer payload in /run/live/medium/dr\" {"
      print "\tlinux\t" k " boot=live components overlay-size=75% live-config.hooks=file:///run/live/medium/live/config-hooks/10-dr-autoinstall console=tty0 console=ttyS0,115200n8"
      print "\tinitrd\t" i
      print "}"
      done=1
    }
    { print }' "$SCRATCH/grub.base"
} >"$SCRATCH/grub.cfg"
# the base file starts with `source /boot/grub/config.cfg` which may set its own timeout/default: ours comes first and
# config.cfg is sourced after it, so also keep our values after that line
grep -qx 'source /boot/grub/config.cfg' "$SCRATCH/grub.cfg" || die "base grub.cfg has no 'source /boot/grub/config.cfg' line to re-assert default/timeout after"
sed -i 's|^source /boot/grub/config.cfg$|source /boot/grub/config.cfg\nset default=0\nset timeout=10|' "$SCRATCH/grub.cfg"

OUT_DIR=$(dirname "$OUT")
OUT_NAME=$(basename "$OUT")
mkdir -p "$OUT_DIR"
# The image is written inside a fresh private directory in --out's OWN directory, so the final move into place stays a
# rename on one filesystem and the image is unreadable to everybody else while it is being written (0700 directory,
# 0600 file). The part file keeps its name: <basename of --out>.part.
ISO_STAGE=$(mktemp -d "$OUT_DIR/.dr-iso.XXXXXX") || die "cannot create a private build directory beside $OUT"
chmod 700 "$ISO_STAGE" || { rm -rf -- "$ISO_STAGE"; ISO_STAGE=""; die "cannot set 0700 on the private build directory $OUT_DIR/.dr-iso.XXXXXX"; }
OUT_PART=$ISO_STAGE/$OUT_NAME.part
# A build that embeds a secret creates the image 0600 from its first byte: the writer runs under umask 077 inside the
# 0700 directory, so no other user can read the image even for an instant. The finished file's mode is then set to 0600
# and read back below. The read-back refuses a filesystem that does not apply that mode; it does NOT turn a writer that
# ignored the umask into a failed build, because the chmod repairs the finished file and the 0700 directory is what keeps
# the write unreadable.
CALLER_UMASK=$(umask)
if [ -n "$ISO_SECRET_REASONS" ]; then umask 077; fi
xorriso -indev "$BASE" -outdev "$OUT_PART" -boot_image any replay \
  -map "$STAGE/dr" /dr \
  -map "$STAGE/hooks" /live/config-hooks \
  -map "$SCRATCH/grub.cfg" /boot/grub/grub.cfg \
  -chown_r 0 /dr -- \
  -chgrp_r 0 /dr -- \
  -commit >"$SCRATCH/xorriso.log" 2>&1 || { tail -n 20 "$SCRATCH/xorriso.log" >&2; die "xorriso failed"; }
if [ -n "$ISO_SECRET_REASONS" ]; then
  umask "$CALLER_UMASK"
  chmod 600 "$OUT_PART" || die "cannot set 0600 on the ISO $OUT_PART"
  PART_MODE=$(stat -c %a "$OUT_PART") || die "cannot read the file mode of the ISO $OUT_PART"
  [ "$PART_MODE" = 600 ] || die "the ISO $OUT_PART is mode $PART_MODE, not 0600, although it embeds a secret ($ISO_SECRET_REASONS); refusing to publish it"
fi

# --- credentials document (<OUT>.credentials.md) ------------------------------------
# Written for every successful build, mode 0600 from the moment it exists. The checksum is computed BEFORE the document
# is written and outside any `|| ...` group (which would disable errexit inside it): a failing sha256sum must fail the
# build, never produce a document with an empty checksum beside a real ISO.
CRED=$OUT.credentials.md
ISO_SHA256=$(sha256sum "$OUT_PART" | cut -d' ' -f1) \
  || { die "cannot compute the ISO's sha256; refusing to write a credentials document without it"; }
[ -n "$ISO_SHA256" ] \
  || { die "the ISO's sha256 came out empty; refusing to write a credentials document without it"; }
SHA_TMP=$(mktemp "$OUT.sha256.tmp.XXXXXX") || die "cannot create the output checksum sidecar"
printf '%s  %s\n' "$ISO_SHA256" "$(basename "$OUT")" >"$SHA_TMP" \
  || die "cannot write the output checksum sidecar"
# A document of a previous build of the same --out is removed only immediately before the new ISO takes its place,
# after the new document is completely written: interrupted between the two moves it would otherwise stay beside a newer
# ISO and describe a different image (old password, old keys, old checksum). Removing it earlier is worse the other way
# round: a failure while the NEW document is produced (no space, an unwritable directory entry) would leave the older
# ISO without its only description - for a `fixed` image, the only copy of its password.
CRED_TMP=$(mktemp "$CRED.tmp.XXXXXX") || die "cannot create the credentials document"
chmod 600 "$CRED_TMP" || { rm -f "$CRED_TMP"; die "cannot set 0600 on the credentials document"; }
{
  echo "# debian-rollback installer credentials"
  echo
  echo "ISO file: $(basename "$OUT")"
  echo "ISO sha256: $ISO_SHA256"
  # The mode and this line come from the one decision above; a document that claimed "no" beside a 0600 image (or the
  # other way round) would be the silent disagreement DR-156 was about.
  if [ -n "$ISO_SECRET_REASONS" ]; then
    echo "ISO is a credential: yes ($ISO_SECRET_REASONS), file mode 0600"
    echo "Anyone who can read the ISO, or a stick or a copy made from it, can read what it embeds, and a copy does not keep the file mode."
  else
    echo "ISO is a credential: no (no password hash and no install config embedded)"
  fi
  echo "Built: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "Filesystem contract: combined; FILESYSTEM=btrfs|zfs, absent means btrfs"
  echo "Target bootloader: $BOOTLOADER"
  echo "Target boot chain: $TARGET_BOOT_CHAIN"
  echo
  echo "## Boot chain for the btrfs branch"
  if [ "$SECURE_BOOT" = 1 ]; then
    echo "SIGNED: implemented, not yet booted with Secure Boot ON — DR-186."
    echo "The intended chain is shim (BOOTX64.EFI), signed GRUB, then the signed kernel. Upstream shim is documented to"
    echo "load grubx64.efi beside BOOTX64.EFI; that has not been verified in a guest. Add a MOK only if this host has"
    echo "its OWN keys enrolled and ours is not among them."
  else
    echo "UNSIGNED: a grub-mkimage EFI image built here. A host with Secure Boot ON refuses to boot it: turn Secure Boot off in"
    echo "the firmware, or build the image with --secure-boot for the signed chain."
  fi
  echo "The ZFS branch boots through the staged ZFSBootMenu EFI payload. No guest install of this combined image has run."
  echo
  echo "## Filesystem choice"
  echo "FILESYSTEM=btrfs selects the btrfs installer; FILESYSTEM=zfs selects the ZFS installer."
  echo "When FILESYSTEM is absent, including when there is no config, btrfs is selected. Any other value is refused."
  echo "The choice comes from the resolved CIDATA/embedded install config; it is not read from the kernel command line."
  echo "The image's target bootloader and Secure Boot marker describe the btrfs branch; ZFS uses ZFSBootMenu."
  echo
  echo "## Root password of the installed system"
  echo "The image-level root-password mode, baked SSH keys, target bootloader and Secure Boot marker apply to the btrfs"
  echo "branch. The ZFS branch uses its config password/hash, a baked fixed hash, or its own generated-password flow; its"
  echo "bootloader is ZFSBootMenu. ZFS selection is refused when the config requests a root SSH key, the image has baked"
  echo "root SSH keys, or the image carries the signed-shim Secure Boot marker."
  if [ -n "$CONF_PW_KEY" ]; then
    echo "Source: the embedded install config sets $CONF_PW_KEY, which wins at install time and overrides the"
    echo "ISO's own choice; the password is in the config you embedded, not in this file."
  else
    case "$ROOT_PASSWORD_MODE" in
      first-boot)
        echo "For the btrfs branch, source: first boot of the installed system. The installer locks root's password; until the first"
        echo "The ZFS branch, when no config password or fixed hash applies, generates and displays a password during installation."
        echo "INTERACTIVE ROOT login, EVERY boot generates a new 12-character password (A-Z0-9) and shows it"
        echo "above the console login prompt. The password of a boot belongs to that boot: a further boot"
        echo "replaces it, and so does a rollback to a state from before that login."
        echo
        echo "The installed kernel command line also carries console=ttyS0, so the SERIAL console prints the"
        echo "same block: a serial capture, an IPMI/SoL log or a VM console recording of the first boot holds"
        echo "this password in clear text. Treat such a capture like a credential."
        echo
        echo "Run 'passwd' after the first login, so the shown password stops being the one that works. Until"
        echo "the first boot has set a password root's password is locked, so before it only a baked SSH key gets in:"
        echo "the console prompts, but nothing it can type authenticates yet."
        echo
        echo "While the flag exists, a root password set WITHOUT an interactive root login - 'ssh -t root@host"
        echo "passwd', 'ssh root@host chpasswd', automation or a NO-CLOUD SEED RUN ON THE FIRST BOOT - is overwritten at the"
        echo "next boot, because every boot of this image sets a new one. Log in interactively first (that removes the"
        echo "flag), then change the password. First-boot mode is only supported on trixie (only its agetty shows"
        echo "/run/issue.d)." ;;
      fixed)
        echo "Source: fixed at ISO build time; this line is the only place it is written."
        echo "Root password: $FIXED_PASSWORD" ;;
    esac
  fi
  echo
  echo "## Root SSH keys baked into this image"
  if [ -n "$BAKED_KEYS" ]; then
    printf '%s' "$BAKED_KEYS" | sed 's/^/  /'
  else
    echo "  none"
  fi
  echo
  echo "## SSH"
  echo "Password login is refused for every user (PasswordAuthentication no, KbdInteractiveAuthentication no)."
  echo "On the btrfs branch, root is reachable over SSH with the baked key(s) and any config key; without a key, SSH login is impossible."
  echo "The ZFS branch refuses baked root keys and ROOT_SSH_AUTHORIZED_KEY because its existing installer does not consume them."
  echo "That holds for global sshd settings: a Match block added later in any sshd config file, or a drop-in"
  echo "whose name sorts before 00-dr-no-password.conf, can turn password login back on. 'sshd -T' shows it."
  echo
  echo "## cloud-init on the installed system, and the same stick's seed"
  echo "The installed system carries cloud-init and runs it on every boot, so the FIRST BOOT can be seeded."
  echo "ONE CIDATA medium carries both purposes: dr-install.conf (which this install used) and cloud-init's"
  echo "NoCloud seed (user-data and meta-data) at its top level, built with iso/build-cidata.sh --user-data"
  echo "FILE --meta-data FILE. With no seed attached cloud-init does nothing and prints ONE console line saying"
  echo "so (dr-cloud-init-seed-report), so a forgotten stick can be told from a slow boot. This image"
  echo "contains nothing of debian-install-v2 and stages no seed example: the seed is the operator's file."
  echo
  echo "## An install config replaces or extends this"
  echo "A dr-install.conf attached as a CIDATA medium REPLACES the config embedded at build time (--config);"
  echo "with no medium so labelled, the embedded one is used. Either may add one more root key"
  echo "(ROOT_SSH_AUTHORIZED_KEY) and may set the root password (ROOT_PASSWORD or ROOT_PASSWORD_HASH)."
  echo "Its password wins over the baked one; its key is added after the baked keys. An empty"
  echo "ROOT_PASSWORD= is not a password and changes nothing; an empty ROOT_PASSWORD_HASH= is"
  echo "refused by the installer's config check as not a crypt hash."
  echo "The install is REFUSED instead of falling back to the embedded config when a medium labelled CIDATA"
  echo "cannot be mounted or has no top-level dr-install.conf, when more than one labelled medium is attached,"
  echo "and when it carries a config that sets nothing (no known key with a non-empty value)."
} >"$CRED_TMP" || { rm -f "$CRED_TMP"; die "cannot write the credentials document"; }
rm -f -- "$CRED" || { rm -f "$CRED_TMP"; die "cannot remove the previous credentials document $CRED"; }
mv "$OUT_PART" "$OUT" || { rm -f "$CRED_TMP"; die "cannot move the ISO from $OUT_PART into place"; }
mv "$SHA_TMP" "$OUT.sha256" || { rm -f "$OUT" "$CRED_TMP"; die "cannot move the output checksum sidecar into place"; }
SHA_TMP=""
mv "$CRED_TMP" "$CRED" || { rm -f "$OUT" "$OUT.sha256"; die "cannot move the credentials document into place"; }
# the private build directory is gone as soon as it is empty; the EXIT trap removes it on every other path
rm -rf -- "$ISO_STAGE"; ISO_STAGE=""
CRED_TMP=""
echo "$OUT $(stat -c %s "$OUT") bytes (target bootloader: $BOOTLOADER; target boot chain: $TARGET_BOOT_CHAIN)"
if [ "$SECURE_BOOT" = 1 ]; then
  echo "Secure Boot: the btrfs branch installs the SIGNED chain (shim + signed GRUB + signed kernel)."
  echo "Implemented, not yet booted with Secure Boot ON — DR-186."
else
  echo "Secure Boot: the btrfs branch installs the UNSIGNED chain; a host with Secure Boot ON refuses it, and --secure-boot builds the signed chain"
fi
echo "credentials: $CRED"
