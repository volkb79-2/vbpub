#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's poc/*.sh glob is the gate.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT
mkdir -p "$WORK/bin"

cat >"$WORK/bin/zpool" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
[ "$*" = 'get -H -o value altroot rpool' ] || exit 2
printf '%s\n' "${TEST_ALTROOT:?}"
STUB
cat >"$WORK/bin/zfs" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
[ "$*" = 'get -H -o value,source mountpoint rpool/ROOT/be' ] || exit 2
printf '%s\t%s\n' "${TEST_MOUNTPOINT:?}" "${TEST_SOURCE:?}"
STUB
chmod +x "$WORK/bin/zpool" "$WORK/bin/zfs"

check() {
  PATH="$WORK/bin:$PATH" TEST_ALTROOT="$1" TEST_MOUNTPOINT="$2" TEST_SOURCE="$3" \
    bash -c 'source "$1"; check_root_dataset_mountpoint rpool rpool/ROOT/be /mnt/target' _ \
    "$HERE/zfs-root-mountpoint.sh"
}

check /mnt/target /mnt/target local >/dev/null
if check /mnt/target /mnt/target/var local >/dev/null 2>&1; then
  echo "root mountpoint check accepted a non-root effective mountpoint" >&2
  exit 1
fi
if check /mnt/other /mnt/other local >/dev/null 2>&1; then
  echo "root mountpoint check accepted an unexpected pool altroot" >&2
  exit 1
fi
if check /mnt/target /mnt/target inherited >/dev/null 2>&1; then
  echo "root mountpoint check accepted an inherited mountpoint" >&2
  exit 1
fi

echo "test-zfs-root-mountpoint: OK"
