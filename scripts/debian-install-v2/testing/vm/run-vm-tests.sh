#!/usr/bin/env bash
# Run debian-install-v2's real block-device/swap contract tests inside the
# QEMU guest. The outer runner is deliberately unprivileged; only the guest
# gets root and a kernel-private loop/swap namespace.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN="debian-install-v2-r1-$$"
GUEST_SRC="/home/tester/debian-install-v2"
RUNNER_SRC="/source/debian_install_v2"

# A fixed forwarded SSH port must not be shared by concurrent runs of this
# worktree. Keep the lock for the complete lane so the runner, guest state,
# and forwarded port are one serialized resource. The lock lives outside the
# judged tree and a second invocation fails clearly instead of testing the
# wrong guest.
LOCK_ID="$(printf '%s' "$HERE" | sha256sum | cut -c1-12)"
LOCK_PATH="/tmp/mdt-debian-install-vm-${LOCK_ID}.lock"
exec 9>"$LOCK_PATH"
flock -n 9 || {
    echo "run-vm-tests: another VM lane is already running for this worktree" >&2
    exit 1
}

run_with_timeout() {
    local seconds="$1"
    shift
    timeout --foreground "$seconds" "$@"
}

cleanup() {
    "$HERE/run-vm-harness.sh" destroy "$RUN" >/dev/null 2>&1 || true
}
trap cleanup EXIT

run_with_timeout 15m "$HERE/run-vm-harness.sh" prepare-base case-b
# Debian's generic-cloud image uses HTTPS apt sources. The optional
# apt-cacher-ng helper is deliberately HTTP-only, so do not install its
# proxy configuration for this lane; otherwise apt treats the proxy as an
# HTTPS CONNECT endpoint and fails before the guest test dependencies exist.
run_with_timeout 2m "$HERE/run-vm-harness.sh" start "$RUN" --case case-b --no-apt-cache
run_with_timeout 10m "$HERE/run-vm-harness.sh" wait "$RUN"

# The guest is the only place where this opt-in is ever set. The test itself
# also requires systemd-detect-virt --vm to report QEMU/KVM, so a copied test
# command cannot accidentally activate swap on a bare host or Docker kernel.
run_with_timeout 10m "$HERE/run-vm-harness.sh" ssh "$RUN" -- \
    'sudo DEBIAN_FRONTEND=noninteractive apt-get update &&
     sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       python3 python3-pytest util-linux fdisk udev systemd rsync procps \
       lvm2 btrfs-progs xfsprogs e2fsprogs cloud-guest-utils'

# run-vm-harness.sh executes vmctl inside the persistent runner container.
# The project is mounted read-only at /source; do not pass the cockpit/
# worktree path here because the Docker daemon's namespace is different.
run_with_timeout 5m "$HERE/run-vm-harness.sh" copy "$RUN" "$RUNNER_SRC" "$GUEST_SRC"

run_with_timeout 15m "$HERE/run-vm-harness.sh" ssh "$RUN" -- \
    "set -eu
     export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:\$PATH
     if systemd-detect-virt --container >/dev/null 2>&1; then
         echo 'VM precondition failed: guest is running in a container' >&2
         exit 1
     fi
     vm_type=\"\$(systemd-detect-virt --vm 2>/dev/null || true)\"
     case \"\$vm_type\" in
         qemu|kvm) ;;
         *) echo \"VM precondition failed: expected qemu/kvm, got \${vm_type:-none}\" >&2; exit 1 ;;
     esac
     for tool in sfdisk blockdev partx losetup mkswap swapon swapoff systemd-tmpfiles sysctl; do
         command -v \"\$tool\" >/dev/null || { echo \"VM precondition failed: missing \$tool\" >&2; exit 1; }
     done
     cd '$GUEST_SRC'
     # VBPUB_REQUIRE_OS_INTEGRATION=1: in this lane a SKIP of an os_integration test is a
     # failure (MDTC-02 T7); gate containers deselect those tests instead.
     sudo env VBPUB_ALLOW_VM_GLOBAL_SWAP_TEST=1 VBPUB_REQUIRE_OS_INTEGRATION=1 \
       PYTHONPATH='$GUEST_SRC' python3 -m pytest \
       -p debian_install_v2.tests.os_integration_plugin \
       debian_install_v2/tests/test_inuse_partition_editor.py \
       debian_install_v2/tests/test_inuse_partition_editor_r1.py \
       debian_install_v2/tests/test_root_growth_crash.py \
       debian_install_v2/tests/test_data_area_vm.py -q \
       --junitxml=/tmp/debian-install-v2-r1.xml
     sudo env VBPUB_REQUIRE_OS_INTEGRATION=1 \
       PYTHONPATH='$GUEST_SRC' python3 -m pytest \
       -p debian_install_v2.tests.os_integration_plugin \
       debian_install_v2/tests/test_lt_mem.py \
       debian_install_v2/tests/test_io_benchmark.py -q -m os_integration \
       --junitxml=/tmp/debian-install-v2-os.xml
     python3 - <<'PY'
import xml.etree.ElementTree as ET

expected = {
    'test_real_commit_via_loop_device_materializes_partition_nodes',
    'test_real_gpt_commit_via_loop_device_materializes_partition_nodes',
    'test_real_root_growth_after_table_ahead_of_kernel',
    'test_real_lvm_data_area_on_loop_disk',
    'test_real_partition_data_area_on_loop_disk',
    'test_real_dev_host_layout_stage_two_with_root_growth_swap_and_cow',
    'test_real_stage2_unit_negation_skips_only_on_installer_sentinel',
}
root = ET.parse('/tmp/debian-install-v2-r1.xml').getroot()
cases = {case.get('name'): case for case in root.iter('testcase')}
missing = sorted(expected - cases.keys())
bad = []
for name in sorted(expected & cases.keys()):
    case = cases[name]
    if any(case.find(tag) is not None for tag in ('failure', 'error', 'skipped')):
        bad.append(name)
if missing or bad:
    raise SystemExit(f'VM lane did not prove both real tests: missing={missing}, not-passed={bad}')
print('verified: both VM-only real loop/swap tests passed')

expected_os = {
    'test_real_systemd_tmpfiles_applies_w_bang_only_with_boot',
    'test_bounded_run_returns_output_and_exit_status',
}
root = ET.parse('/tmp/debian-install-v2-os.xml').getroot()
cases = {case.get('name'): case for case in root.iter('testcase')}
missing = sorted(expected_os - cases.keys())
bad = [n for n in sorted(expected_os & cases.keys())
       if any(cases[n].find(tag) is not None for tag in ('failure', 'error', 'skipped'))]
if missing or bad:
    raise SystemExit(f'VM lane did not prove the os_integration tests: missing={missing}, not-passed={bad}')
print('verified: the real systemd-tmpfiles and sysctl tests passed')
PY"
