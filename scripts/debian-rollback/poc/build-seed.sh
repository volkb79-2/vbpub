#!/usr/bin/env bash
# Build the cloud-init NoCloud seed ISO (volume id "cidata") that drives the PoC builder guest:
# user-data and meta-data from seed/, plus poc/install-btrfs.sh and the complete poc/files/ payload
# under poc/ on the medium (the guest mounts /dev/sr0 at /mnt/seed and runs
# /mnt/seed/poc/install-btrfs.sh).
#   build-seed.sh [--bootloader grub|systemd-boot] [--root-ssh-authorized-key-file FILE] OUTPUT.iso
#
# The medium also carries a one-line `bootloader` marker. Its default is grub, matching the
# installer default; the builder guest reads it and passes the selected value explicitly.
#
# --root-ssh-authorized-key-file FILE is the NoCloud path's way of authorising one root SSH key: FILE must hold exactly
# one OpenSSH public key line, and it is staged on the medium as root-ssh-authorized-key. The guest passes it to
# install-btrfs.sh only when that staged file exists, so an install without the option carries no key and no file.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SEED_STAGE=""
ROOT_SSH_KEY_MEMBER=root-ssh-authorized-key   # the staged file name the guest's user-data reads

# One OpenSSH public key line, the same rule dr-plan applies to ROOT_SSH_AUTHORIZED_KEY. A file with a second line, an
# option prefix, quotes or a private key is refused by name; the refusal never echoes the value.
root_ssh_authorized_key_re='^(ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa) [A-Za-z0-9+/]+={0,3}( [A-Za-z0-9_.@:-]+)?$'
validate_root_ssh_authorized_key_file() { # validate_root_ssh_authorized_key_file FILE -> the key line on stdout
  # A key file holds exactly one line and that line is the key. A second line, blank or not, an option prefix, quotes or
  # a private key are refused by name. The value is never echoed.
  local file=$1 line re=$root_ssh_authorized_key_re name=--root-ssh-authorized-key-file
  local -a lines=()
  [ -f "$file" ] && [ -r "$file" ] || { echo "build-seed: $name $file is not a readable regular file" >&2; return 1; }
  while IFS= read -r line || [ -n "$line" ]; do
    lines+=("${line%$'\r'}")
  done <"$file" || { echo "build-seed: cannot read $name $file" >&2; return 1; }
  # Exactly one line, and it is the key: an extra line, blank or not, makes the file not "exactly one public key".
  [ "${#lines[@]}" -eq 1 ] \
    || { echo "build-seed: $name $file holds ${#lines[@]} lines; it must hold exactly one OpenSSH public key line and nothing else" >&2; return 1; }
  line=${lines[0]}
  [ -n "$line" ] || { echo "build-seed: $name $file holds a blank line, not a public key" >&2; return 1; }
  [[ "$line" =~ $re ]] \
    || { echo "build-seed: $name $file is not exactly one OpenSSH public key (ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa, one base64 field, optional comment; no options, no quotes, not a private key)" >&2; return 1; }
  printf '%s\n' "$line"
}

stage_seed() { # stage_seed STAGE [grub|systemd-boot] [FILES_SOURCE] [ROOT_SSH_KEY_LINE]
  local stage=$1 bootloader=${2:-grub} source=${3:-$HERE/../files} key_line=${4:-}
  case "$bootloader" in
    grub|systemd-boot) ;;
    *)
      echo "build-seed: --bootloader must be grub|systemd-boot, got '$bootloader'" >&2
      return 2
      ;;
  esac
  [ -d "$source" ] || {
    echo "build-seed: files payload source $source is missing" >&2
    return 1
  }
  mkdir -p "$stage/poc/files"
  cp "$HERE/seed/user-data" "$HERE/seed/meta-data" "$stage/"
  cp "$HERE/install-btrfs.sh" "$stage/poc/"
  cp -a "$source/." "$stage/poc/files/"
  find "$stage/poc/files" \
    \( -type d -name __pycache__ -o -type f \( -name '*.pyc' -o -name '*.pyo' \) \) \
    -prune -exec rm -rf -- {} +
  printf '%s\n' "$bootloader" >"$stage/bootloader"
  # Only when a key was asked for: an install without the option must leave no such file on the medium.
  [ -z "$key_line" ] || printf '%s\n' "$key_line" >"$stage/$ROOT_SSH_KEY_MEMBER"
}

main() {
  set -euo pipefail
  local out="" bootloader=grub key_file="" key_line=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --bootloader)
        [ "$#" -ge 2 ] || { echo "build-seed: --bootloader needs grub|systemd-boot" >&2; return 2; }
        bootloader=$2
        shift 2
        ;;
      --bootloader=*)
        bootloader=${1#--bootloader=}
        shift
        ;;
      --root-ssh-authorized-key-file)
        [ "$#" -ge 2 ] || { echo "build-seed: --root-ssh-authorized-key-file needs FILE" >&2; return 2; }
        key_file=$2
        shift 2
        ;;
      --root-ssh-authorized-key-file=*)
        key_file=${1#--root-ssh-authorized-key-file=}
        shift
        ;;
      --)
        shift
        break
        ;;
      -*)
        echo "build-seed: unknown option '$1'; usage: build-seed.sh [--bootloader grub|systemd-boot] [--root-ssh-authorized-key-file FILE] OUTPUT.iso" >&2
        return 2
        ;;
      *)
        [ -z "$out" ] || { echo "build-seed: too many arguments; usage: build-seed.sh [--bootloader grub|systemd-boot] [--root-ssh-authorized-key-file FILE] OUTPUT.iso" >&2; return 2; }
        out=$1
        shift
        ;;
    esac
  done
  [ "$#" -eq 0 ] || { echo "build-seed: too many arguments; usage: build-seed.sh [--bootloader grub|systemd-boot] [--root-ssh-authorized-key-file FILE] OUTPUT.iso" >&2; return 2; }
  [ -n "$out" ] || { echo "build-seed: usage: build-seed.sh [--bootloader grub|systemd-boot] [--root-ssh-authorized-key-file FILE] OUTPUT.iso" >&2; return 2; }
  case "$bootloader" in
    grub|systemd-boot) ;;
    *)
      echo "build-seed: --bootloader must be grub|systemd-boot, got '$bootloader'" >&2
      return 2
      ;;
  esac
  # validated before anything is staged or packed: a refused key never reaches a medium
  if [ -n "$key_file" ]; then
    key_line=$(validate_root_ssh_authorized_key_file "$key_file") || return 1
  fi
  [ ! -e "$out" ] || { echo "build-seed: $out exists; refusing to overwrite" >&2; return 1; }
  SEED_STAGE=$(mktemp -d)
  trap 'if [ -n "${SEED_STAGE:-}" ]; then rm -rf -- "$SEED_STAGE"; fi' EXIT
  stage_seed "$SEED_STAGE" "$bootloader" "$HERE/../files" "$key_line"
  xorriso -as mkisofs -quiet -volid cidata -joliet -rock -uid 0 -gid 0 -o "$out" "$SEED_STAGE"
  sha256sum "$out"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
