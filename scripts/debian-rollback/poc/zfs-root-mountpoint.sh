#!/usr/bin/env bash
# .sh suffix is deliberate: the registered lane's poc/*.sh glob is the gate.

# Validate a root BE while its pool is imported with the installer altroot.
# OpenZFS reports the effective mountpoint, so a dataset with mountpoint=/ is
# reported at the altroot until the pool is exported and imported normally.
check_root_dataset_mountpoint() {
  local pool=$1 dataset=$2 expected_altroot=$3
  local actual_altroot mount_record actual_mountpoint mount_source

  actual_altroot=$(zpool get -H -o value altroot "$pool") || {
    echo "root mountpoint check: cannot read pool altroot for $pool" >&2
    return 1
  }
  if [ "$actual_altroot" != "$expected_altroot" ]; then
    echo "root mountpoint check: pool altroot is $actual_altroot; expected $expected_altroot" >&2
    return 1
  fi

  mount_record=$(zfs get -H -o value,source mountpoint "$dataset") || {
    echo "root mountpoint check: cannot read mountpoint for $dataset" >&2
    return 1
  }
  IFS=$'\t' read -r actual_mountpoint mount_source <<<"$mount_record"
  if [ "$mount_source" != local ]; then
    echo "root mountpoint check: $dataset mountpoint is $mount_source, not a local property" >&2
    return 1
  fi
  if [ "$actual_mountpoint" != "$expected_altroot" ]; then
    echo "root mountpoint check: effective mountpoint is $actual_mountpoint under altroot $expected_altroot; expected the altroot itself" >&2
    return 1
  fi
  return 0
}
