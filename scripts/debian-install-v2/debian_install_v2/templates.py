from __future__ import annotations

from .config import (
    DEFAULT_KSM_ADVISOR_MAX_CPU_PERCENT,
    DEFAULT_KSM_SLEEP_MILLISECS,
    DEFAULT_KSM_TARGET_SCAN_TIME_SECONDS,
)


# Control-plane reclaim-protection floors. These are policy values, not
# values scaled to installed RAM. Keep the systemd token beside the exact
# byte count so the post-install check can compare systemctl's numeric output.
#
# The numbers are MEASURED, not placeholders: the 2026-11-15 hot-set
# measurement (evidence `control-plane-hotset`, report
# `control-plane-hotset-REPORT.md`) derived each floor as 1.25 x the service's
# measured hot working set, taking the larger value of the two test-host
# hardware flavors so one table serves both. Re-measure when the Docker or
# containerd version changes; the floors are a base, not a bound, because
# docker/containerd hot sets grow with the number of running containers.
CONTROL_PLANE_MEMORY_MIN = {
    "ssh.service": ("10M", 10 * 1024 * 1024),
    "docker.service": ("210M", 210 * 1024 * 1024),
    "containerd.service": ("92M", 92 * 1024 * 1024),
    "systemd-journald.service": ("24M", 24 * 1024 * 1024),
    "cgprofiled.service": ("4M", 4 * 1024 * 1024),
    "mdt-psi-guard.service": ("5M", 5 * 1024 * 1024),
}
CONTROL_PLANE_MEMORY_MIN_OPTIONAL_UNITS = frozenset({
    "cgprofiled.service",
    "mdt-psi-guard.service",
})
CONTROL_PLANE_MEMORY_MIN_DROPIN = "90-vbpub-memory-min.conf"

# `system.slice` needs its own floor, and it is DERIVED from the table above
# rather than a second hand-written number. Measured on v1001 (2026-11-15):
# cgroup2 is mounted with `memory_recursiveprot`, so a child unit's `memory.min`
# is capped by what its ancestors hand out; while `system.slice.memory.min` is
# 0 the per-unit floors are inert (docker refaulted 231-251 MiB with unit floors
# and no slice floor, 0-4 MiB with the slice floor). Only units that actually
# live under system.slice contribute their floor; `cgprofiled.service` runs
# under `cgprofile.slice`, which already carries MemoryMin=128M.
CONTROL_PLANE_SYSTEM_SLICE_UNIT = "system.slice"
CONTROL_PLANE_SYSTEM_SLICE_CHILD_UNITS = frozenset({
    "ssh.service",
    "docker.service",
    "containerd.service",
    "systemd-journald.service",
    "mdt-psi-guard.service",
})
# Headroom for the other system.slice children (logind, dbus, udevd, hostnamed;
# about 1-3 MiB hot each). Inferred, not measured: the experiment used 64 MiB.
CONTROL_PLANE_SYSTEM_SLICE_HEADROOM_MIB = 32
# Documented ceiling. Above roughly this size the 2026-11-15 measurement saw
# journald/docker refaults at the largest floors and never explained them
# (open anomaly), so the derived value is checked against this bound.
CONTROL_PLANE_SYSTEM_SLICE_MEMORY_MIN_CEILING_MIB = 460
# Installed-RAM bound (DIV2-BL-12). The table above protects 377 MiB -- the
# derived `system.slice` floor plus `cgprofiled.service`, which is the only
# floor that lives outside that slice -- which is 4.6% of an 8 GiB host. A
# reclaim-protection floor that claims a large share of installed memory is no
# longer a hot-set floor, and the kernel clamps it silently, so the installer
# compares the floors with MemTotal instead of trusting the host size. 10%
# leaves over twice the measured ratio as headroom, so the merged table
# installs on every 8 GiB host with room to spare and still installs down to a
# MemTotal of about 3.7 GiB; below that the measured floors cannot be honoured
# and the installer REFUSES (it never scales measured floors down silently).
CONTROL_PLANE_MEMORY_MIN_RAM_BOUND_PERCENT = 10
# The documented, explicit escape hatch for test guests (a 1-2 GiB VM cannot
# honour measured floors). It is a deliberate opt-in, never a silent fallback:
# the refusal message names it, and it is forwarded to stage two only when set.
CONTROL_PLANE_MEMORY_MIN_RAM_BOUND_OVERRIDE_ENV = "VBPUB_ALLOW_CONTROL_PLANE_MEMORY_MIN_OVER_RAM_BOUND"
CONTROL_PLANE_MEMORY_MIN_RAM_BOUND_OVERRIDE_VALUE = "yes"


def control_plane_system_slice_memory_min_bytes(
    entries: dict[str, tuple[str, int]],
) -> int:
    """Derive `system.slice`'s floor from the units that live under it."""
    child_bytes = sum(
        expected_bytes
        for unit, (_token, expected_bytes) in entries.items()
        if unit in CONTROL_PLANE_SYSTEM_SLICE_CHILD_UNITS
    )
    return child_bytes + CONTROL_PLANE_SYSTEM_SLICE_HEADROOM_MIB * 1024 * 1024


def control_plane_ram_charged_bytes(
    entries: dict[str, tuple[str, int]],
) -> int:
    """The floors that actually claim installed RAM, counted once.

    The derived `system.slice` floor already contains the floors of its own
    children, so only the unit floors OUTSIDE that slice are added on top;
    adding the children again would demand RAM for protection that is
    configured once (373 + 345 MiB instead of the real 373 + 4 MiB).
    """
    slice_bytes = control_plane_system_slice_memory_min_bytes(entries)
    outside_slice_bytes = sum(
        expected_bytes
        for unit, (_token, expected_bytes) in entries.items()
        if unit not in CONTROL_PLANE_SYSTEM_SLICE_CHILD_UNITS
    )
    return slice_bytes + outside_slice_bytes


def control_plane_ram_bound_bytes(mem_total_bytes: int) -> int:
    """The documented fraction of MemTotal the floors may claim."""
    return mem_total_bytes * CONTROL_PLANE_MEMORY_MIN_RAM_BOUND_PERCENT // 100


def format_memory_mib_token(nbytes: int) -> str:
    """Render a whole-MiB byte count as the systemd token systemctl reads back."""
    mib, remainder = divmod(nbytes, 1024 * 1024)
    if remainder or mib <= 0:
        raise ValueError(f"not a whole positive MiB count: {nbytes}")
    return f"{mib}M"


def render_control_plane_memory_min_dropin(value: str) -> str:
    """Render one deterministic per-service memory-protection drop-in."""
    return (
        "# Managed by debian-install-v2.\n"
        "# Fixed reclaim-protection floor; this is not a usage limit.\n"
        "[Service]\n"
        f"MemoryMin={value}\n"
    )


def render_control_plane_memory_min_slice_dropin(value: str) -> str:
    """Render the `system.slice` drop-in whose floor is derived from the table."""
    return (
        "# Managed by debian-install-v2.\n"
        "# Derived reclaim-protection floor: the sum of this slice's unit\n"
        "# floors plus headroom for the slice's other children.\n"
        "[Slice]\n"
        f"MemoryMin={value}\n"
    )


APT_SOURCES = """\
# /etc/apt/sources.list.d/debian.sources
# Generated by vbpub debian-install v2; release: {release}
# Components: main (free), contrib (free + non-free deps),
#             non-free (proprietary), non-free-firmware (hardware blobs)
Types: deb deb-src
URIs: http://deb.debian.org/debian
Suites: {release} {release}-updates
Components: main contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb deb-src
URIs: http://deb.debian.org/debian-security
Suites: {release}-security
Components: main contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb deb-src
URIs: http://deb.debian.org/debian
Suites: {release}-backports
Components: main contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: http://deb.debian.org/debian
Suites: testing
Components: main contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb deb-src
URIs: http://deb.debian.org/debian
Suites: unstable
Components: main contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
"""


APT_CUSTOM = """\
// File: /etc/apt/apt.conf.d/custom.conf
// Generated by vbpub debian-install v2.
// No Debug:: keys: Debug::pkgPolicy printed ~100 "Prio of ..." lines on
// every apt command (LT-F-v1001-11).

APT
{
    Get
    {
        Show-Versions "true";
        AutomaticRemove "true";
    };
};
"""


APT_PRIORITIES = """\
# /etc/apt/preferences.d/debian-priorities
# Generated by vbpub debian-install v2; release: {release}
#
# Archive-class (`a=`) pinning, not codename-keyed -- resolves the same
# way across a release upgrade (the sources file's {release} substitution
# is the only thing that needs to change; this file never does).

# Current stable -- normal priority
Package: *
Pin: release a=stable
Pin-Priority: 500

# Point-release updates ({release}-updates) -- same priority as stable
Package: *
Pin: release a=stable-updates
Pin-Priority: 500

# Security updates -- version numbering alone already resolves security
# over stable, but pin above it (550) to go straight to security even
# when installing a package fresh, where both look equally "available".
Package: *
Pin: release a=stable-security
Pin-Priority: 550

# Backports -- priority 600 is ABOVE stable (500), so apt prefers the
# backports version of EVERY package that has one, not only of packages
# explicitly pulled with `-t`. Consequence (operator decision 2026-10-06,
# deliberate): a `full` unattended upgrade moves the kernel (and every other
# package with a backports build) to the backports series. Priority 100
# would be the "only when explicitly requested" setting; this is not it.
Package: *
Pin: release a=stable-backports
Pin-Priority: 600

# Oldstable / oldstable-backports / testing -- visible but never
# auto-selected
Package: *
Pin: release a=oldstable, a=oldstable-backports, a=testing
Pin-Priority: 100

# Unstable -- visible but never auto-selected
Package: *
Pin: release a=unstable
Pin-Priority: 50
"""


# Mirrors gstammtisch-guide/files/etc/systemd/system/zswap-config.service (the
# reference implementation): same unit header, same ExecStart order -- load
# zstd, set compressor, THEN the pool knobs, THEN enabled=1 LAST -- so the
# first and only pool zswap creates already uses the configured compressor.
# Each ExecStart writes exactly ONE knob, and only knobs present on BOTH the
# 6.12 (stable) and 7.x (backports) kernels: there is deliberately no `zpool`
# knob (absent on 7.x; zsmalloc is the only backend left). Nothing zswap.* ever
# goes on the kernel command line.
ZSWAP_SERVICE = """\
[Unit]
Description=Configure & enable zswap before swap activates
Documentation=https://docs.kernel.org/admin-guide/mm/zswap.html
DefaultDependencies=no
After=systemd-modules-load.service
Before=swap.target
ConditionPathExists=/sys/module/zswap/parameters/enabled

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/modprobe zstd
ExecStart=/bin/sh -c 'echo {compressor} > /sys/module/zswap/parameters/compressor'
ExecStart=/bin/sh -c 'echo {pool_percent} > /sys/module/zswap/parameters/max_pool_percent'
ExecStart=/bin/sh -c 'echo {accept_threshold_percent} > /sys/module/zswap/parameters/accept_threshold_percent'
ExecStart=/bin/sh -c 'echo {shrinker} > /sys/module/zswap/parameters/shrinker_enabled'
ExecStart=/bin/sh -c 'echo 1 > /sys/module/zswap/parameters/enabled'
ExecStartPost=/bin/sh -c 'echo "zswap: compressor=$$(cat /sys/module/zswap/parameters/compressor) pool%=$$(cat /sys/module/zswap/parameters/max_pool_percent) shrinker=$$(cat /sys/module/zswap/parameters/shrinker_enabled) enabled=$$(cat /sys/module/zswap/parameters/enabled)"'

[Install]
WantedBy=sysinit.target
"""


ZSWAP_MODULES_LOAD = """\
# Load the zstd compression module early in userspace so zswap can use it.
# zswap's built-in init runs before modules load and always falls back to the
# kernel default compressor first; zswap-config.service re-selects the
# configured one (and only then enables zswap) once this module is available.
zstd
"""


# tmpfiles.d `w!` entries (gstammtisch-guide/files/etc/tmpfiles.d/{thp,ksm}.conf),
# replacing the earlier thp-config/ksm-config oneshot units. A line whose knob
# is absent on a given kernel errors for that line only; the rest still apply.
# THP is `madvise`, not `always`: with zswap in front of swap, `always` makes the
# kernel compress/swap 2 MB units, which wastes pool space and hurts the
# compression ratio under pressure; applications that benefit opt in through
# madvise(MADV_HUGEPAGE).
THP_TMPFILES = """\
# Transparent Huge Pages: madvise (not always) on a zswap-fronted host --
# always makes the kernel compress/swap 2 MB units, which wastes pool space and
# hurts the compression ratio under pressure. Applications opt in with
# madvise(MADV_HUGEPAGE).
w! /sys/kernel/mm/transparent_hugepage/enabled - - - - madvise
w! /sys/kernel/mm/transparent_hugepage/defrag  - - - - madvise
"""


# ksmd stays idle and costs ~nothing until a process opts in via
# prctl(PR_SET_MEMORY_MERGE, 1): this only turns the scanner on, it merges
# nothing by itself. Read-only image pages are already shared through the
# page cache; KSM only dedups identical ANONYMOUS pages across opted-in
# processes.
KSM_TMPFILES_TEMPLATE = """\
# Kernel Samepage Merging: scanner on, idle until a process opts in via
# prctl(PR_SET_MEMORY_MERGE, 1). A missing knob errors on its line only;
# remaining entries still apply and the installer records a warning.
w! /sys/kernel/mm/ksm/run                      - - - - 1
w! /sys/kernel/mm/ksm/advisor_mode             - - - - scan-time
# ksmd should use about 5-10% of one core.
w! /sys/kernel/mm/ksm/advisor_max_cpu          - - - - {advisor_max_cpu_percent}
# Measurement: advisor_max_cpu alone left ksmd near 15% of one core under load;
# sleep_millisecs=100 brought it to about 4% under load.
w! /sys/kernel/mm/ksm/sleep_millisecs          - - - - {sleep_millisecs}
# Scans are slow on purpose: only opted-in processes (ciu/run-gate shim) merge; measured pytest-worker gain is small.
w! /sys/kernel/mm/ksm/advisor_target_scan_time - - - - {target_scan_time_seconds}
# All-zero anonymous pages map straight to the shared zero page instead of the
# general merge path, freeing that RAM without waiting for memory pressure.
w! /sys/kernel/mm/ksm/use_zero_pages           - - - - 1
"""


def render_ksm_tmpfiles(
    advisor_max_cpu_percent: int = DEFAULT_KSM_ADVISOR_MAX_CPU_PERCENT,
    target_scan_time_seconds: int = DEFAULT_KSM_TARGET_SCAN_TIME_SECONDS,
    sleep_millisecs: int = DEFAULT_KSM_SLEEP_MILLISECS,
) -> str:
    """Render the deterministic KSM tmpfiles drop-in from validated config."""
    return KSM_TMPFILES_TEMPLATE.format(
        advisor_max_cpu_percent=advisor_max_cpu_percent,
        target_scan_time_seconds=target_scan_time_seconds,
        sleep_millisecs=sleep_millisecs,
    )


KSM_TMPFILES = render_ksm_tmpfiles()


# Memory/swap sysctls, adapted from gstammtisch-guide's 99-gstammtisch-memory.conf
# for a general (zswap-fronted) Debian host. Each value carries its own "why".
SWAP_SYSCTL = """\
# vbpub debian-install v2 -- memory/swap tuning for a zswap-fronted host.

# Low on purpose: on a RAM-constrained host with cheap reads, evicting clean file
# cache costs no writes (a refault is a read), while evicting anonymous memory
# becomes swap WRITES once the zswap pool is full. 0 is avoided (hot mapped files
# would thrash). Kernel range is 0-200; systemd-oomd is the safety net.
vm.swappiness = {swappiness}

# Prefer keeping dentry/inode caches (<100): path-heavy work such as container
# create/teardown and builds does enormous numbers of lookups.
vm.vfs_cache_pressure = 50

# Wake kswapd earlier so background reclaim starts before pressure is acute --
# smoother under bursty load. Kernel default is 10.
vm.watermark_scale_factor = 50

# No swap readahead: wasteful on SSD / thin-provisioned backing and on zswap
# fault-back, which is random access. 0 means one page per fault.
vm.page-cluster = 0

# Reserve ~64 MB so root can still log in and act when memory is exhausted.
vm.admin_reserve_kbytes = 65536

# Cap dirty page-cache lower than the kernel default (20) so a burst of
# writes cannot stall the whole host on I/O.
vm.dirty_ratio = 15

# Start background writeback earlier than the kernel default (10).
vm.dirty_background_ratio = 5

# vm.min_free_kbytes is NOT set here: it is a floor, never a fixed value. See
# vbpub-min-free-floor.service, which only ever raises the kernel's own value.
"""


# vm.min_free_kbytes floor (operator decision 2026-10-06: 65536 KiB). A static
# sysctl.d entry could LOWER the kernel's own computed value on a large-RAM
# host (the kernel scales it with RAM), so this boot-time check only raises it.
# The script takes the file to adjust as $1 so it is testable without /proc.
MIN_FREE_FLOOR_SCRIPT = """\
#!/bin/sh
# /usr/lib/vbpub/vbpub-min-free-floor [PROC_FILE]
# Raise vm.min_free_kbytes to FLOOR_KB only when the kernel's value is lower;
# never lower it (larger-RAM hosts compute a higher value themselves).
set -eu
FILE="${1:-/proc/sys/vm/min_free_kbytes}"
FLOOR_KB=@FLOOR_KB@
CUR=$(cat "$FILE")
case "$CUR" in ''|*[!0-9]*) echo "vbpub-min-free-floor: unreadable value in $FILE" >&2; exit 1 ;; esac
if [ "$CUR" -lt "$FLOOR_KB" ]; then
  echo "$FLOOR_KB" > "$FILE"
  echo "vbpub-min-free-floor: raised vm.min_free_kbytes $CUR -> $FLOOR_KB"
else
  echo "vbpub-min-free-floor: kernel value $CUR >= floor $FLOOR_KB, left unchanged"
fi
"""


MIN_FREE_FLOOR_KB = 65536


def render_min_free_floor_script(floor_kb: int = MIN_FREE_FLOOR_KB) -> str:
    # str.replace, not format(): the script body is full of shell ${...} braces.
    return MIN_FREE_FLOOR_SCRIPT.replace("@FLOOR_KB@", str(int(floor_kb)))


MIN_FREE_FLOOR_SERVICE = """\
[Unit]
Description=Raise vm.min_free_kbytes to a floor when the kernel value is lower
DefaultDependencies=no
After=systemd-sysctl.service
Before=sysinit.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/lib/vbpub/vbpub-min-free-floor

[Install]
WantedBy=sysinit.target
"""


# Fstab rows are installer-owned but marked noauto: that keeps
# systemd-fstab-generator from creating a swap unit pulled through a device
# unit with a five-second coldplug timeout. This script is the one activation
# path. It waits for the named PARTUUID paths, applies the priority/discard
# policy recorded in fstab, and names the exact source that did not activate.
SWAP_ACTIVATE_SCRIPT = """\
#!/bin/sh
# /usr/lib/vbpub/vbpub-swap-activate
# Activate and verify every installer-owned swap row in /etc/fstab.
set -u
SWAPON=${VBPUB_SWAPON:-/usr/sbin/swapon}
FSTAB=${VBPUB_FSTAB:-/etc/fstab}
WAIT_SECONDS=${VBPUB_SWAP_WAIT_SECONDS:-15}
case "$WAIT_SECONDS" in
  ""|*[!0-9]*) echo "vbpub-swap-activate: invalid VBPUB_SWAP_WAIT_SECONDS=$WAIT_SECONDS" >&2; exit 1 ;;
esac

active_swap() {
  _active_swap_names=$("$SWAPON" --show=NAME --noheadings) || return 1
  printf '%s\n' "$_active_swap_names"
}

canonical_swap_path() {
  _canonical_swap_path=$(readlink -f "$1" 2>/dev/null) || return 1
  [ -n "$_canonical_swap_path" ] || return 1
  printf '%s\n' "$_canonical_swap_path"
}

resolve_source() {
  case "$1" in
    PARTUUID=*) printf '%s\n' "/dev/disk/by-partuuid/${1#PARTUUID=}" ;;
    UUID=*) printf '%s\n' "/dev/disk/by-uuid/${1#UUID=}" ;;
    LABEL=*) printf '%s\n' "/dev/disk/by-label/${1#LABEL=}" ;;
    PARTLABEL=*) printf '%s\n' "/dev/disk/by-partlabel/${1#PARTLABEL=}" ;;
    *) printf '%s\n' "$1" ;;
  esac
}

rows=$(awk '$1 !~ /^#/ && $3 == "swap" { print $1 "|" $4 }' "$FSTAB")
[ -n "$rows" ] || { echo "vbpub-swap-activate: no swap rows in $FSTAB" >&2; exit 1; }

# Wait for the names, not for systemd's generated device-unit timeout. A boot
# that cannot resolve every configured source fails swap.target by name.
deadline=$(( $(cut -d. -f1 /proc/uptime) + WAIT_SECONDS ))
while :; do
  missing=""
  for row in $rows; do
    source=${row%%|*}
    path=$(resolve_source "$source")
    [ -e "$path" ] || missing="$missing $path"
  done
  [ -z "$missing" ] && break
  if [ "$(cut -d. -f1 /proc/uptime)" -ge "$deadline" ]; then
    echo "vbpub-swap-activate: swap device path(s) absent after ${WAIT_SECONDS}s:$missing" >&2
    exit 1
  fi
  sleep 0.2
done

active=$(active_swap) || {
  echo "vbpub-swap-activate: could not inspect active swap sources with $SWAPON --show=NAME --noheadings" >&2
  exit 1
}
activation_failures=""
for row in $rows; do
  source=${row%%|*}
  options=${row#*|}
  path=$(resolve_source "$source")
  canonical=$(canonical_swap_path "$path") || {
    echo "vbpub-swap-activate: could not canonicalize existing swap path $path" >&2
    exit 1
  }
  printf '%s\n' "$active" | grep -Fxq "$canonical" && continue
  priority=""
  discard=""
  old_ifs=$IFS
  IFS=,
  set -f
  for option in $options; do
    case "$option" in
      pri=*) priority=${option#pri=} ;;
      discard=*) discard=${option#discard=} ;;
      discard) discard=both ;;
    esac
  done
  set +f
  IFS=$old_ifs
  set -- "$path"
  [ -z "$priority" ] || set -- "$@" -p "$priority"
  if [ "$discard" = "both" ]; then
    set -- "$@" --discard
  elif [ -n "$discard" ]; then
    set -- "$@" "--discard=$discard"
  fi
  if ! "$SWAPON" "$@"; then
    activation_failures="$activation_failures $source($path)"
  fi
done

active=$(active_swap) || {
  echo "vbpub-swap-activate: could not inspect active swap sources with $SWAPON --show=NAME --noheadings" >&2
  exit 1
}
missing=""
for row in $rows; do
  source=${row%%|*}
  path=$(resolve_source "$source")
  canonical=$(canonical_swap_path "$path") || {
    echo "vbpub-swap-activate: could not canonicalize existing swap path $path" >&2
    exit 1
  }
  printf '%s\n' "$active" | grep -Fxq "$canonical" || missing="$missing $source($canonical)"
done
if [ -n "$activation_failures" ]; then
  echo "vbpub-swap-activate: activation incomplete; swapon failed for:$activation_failures; inactive after activation:$missing" >&2
  exit 1
fi
[ -z "$missing" ] || {
  echo "vbpub-swap-activate: fstab swap source(s) inactive after activation:$missing" >&2
  exit 1
}
echo "vbpub-swap-activate: every configured swap source is active"
"""


SWAP_ACTIVATE_SERVICE = """\
[Unit]
Description=Activate and verify fstab swap partitions
DefaultDependencies=no
After=zswap-config.service
Before=swap.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/lib/vbpub/vbpub-swap-activate
FailureAction=none
TimeoutStartSec=30s

[Install]
RequiredBy=swap.target
"""


# Ported from mdt-cockpit/host-setup/scripts/
# mdt-dev-governance-reconcile.sh's cgroup2-mount-flags section (the *already-fixed*
# copy, CGROUP2_FLAGS=fix default) rather than reproduced inline in a unit's
# ExecStart= (which would need every '$' doubled to '$$' for systemd's own
# specifier expansion — a real script file avoids that entirely and stays
# byte-for-byte diffable against the source it was ported from).
#
# Unlike host-setup's version, this has no periodic timer behind it — a
# fresh install only gets one shot at boot, so this errs toward being
# unconditionally safe to re-run (idempotent: a no-op once both options are
# already present) rather than toward matching host-setup's sweep cadence.
CGROUP2_FLAGS_SCRIPT = """\
#!/bin/sh
# Restores memory_recursiveprot (+nsdelegate) on /sys/fs/cgroup if a later
# remount stripped it — systemd mounts cgroup2 with these by default at boot
# (>= 248), but a runtime remount from the init cgroup namespace can silently
# drop them, and without memory_recursiveprot every slice's MemoryLow/
# MemoryMin becomes a no-op while `systemctl show` keeps reporting the value
# you set. Also restores memory_hugetlb_accounting on kernel >= 6.6 (a
# systemd >= 260 mount default we can take at the raw kernel-mount-option
# level without waiting for systemd to reach that version) — kernel-gated
# because offering an unsupported mount option fails the WHOLE remount, not
# just that one option.
set -eu

CG=/sys/fs/cgroup
KVER=$(uname -r | grep -oE '^[0-9]+\\.[0-9]+')
KMAJOR=${KVER%%.*}
KMINOR=${KVER##*.}
HUGETLB_OPT=""
if [ -n "$KMAJOR" ] && [ -n "$KMINOR" ] \\
   && { [ "$KMAJOR" -gt 6 ] || { [ "$KMAJOR" -eq 6 ] && [ "$KMINOR" -ge 6 ]; }; }; then
  HUGETLB_OPT=",memory_hugetlb_accounting"
fi

CG_OPTS=$(findmnt -no OPTIONS "$CG" 2>/dev/null || true)
MISSING=0
if [ -n "$CG_OPTS" ]; then
  case "$CG_OPTS" in *memory_recursiveprot*) : ;; *) MISSING=1 ;; esac
  if [ -n "$HUGETLB_OPT" ]; then
    case "$CG_OPTS" in *memory_hugetlb_accounting*) : ;; *) MISSING=1 ;; esac
  fi
fi
if [ "$MISSING" = 1 ]; then
  mount -o "remount,nsdelegate,memory_recursiveprot$HUGETLB_OPT" "$CG"
  echo "cgroup2: restored nsdelegate,memory_recursiveprot$HUGETLB_OPT (was: $CG_OPTS)"
fi
"""


CGROUP2_FLAGS_SERVICE = """\
[Unit]
Description=Restore cgroup2 memory_recursiveprot (+nsdelegate, +memory_hugetlb_accounting)
DefaultDependencies=no
After=local-fs.target
Before=sysinit.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/vbpub-cgroup2-flags.sh

[Install]
WantedBy=sysinit.target
"""


# Units that earlier installer revisions wrote for THP and KSM. They are
# replaced by the tmpfiles.d entries above and must not stay enabled.
LEGACY_TUNING_UNITS = ("thp-config.service", "ksm-config.service")


# io.cost (iocost) for the ROOT disk, from the install-time benchmark's
# persisted coefficients. The device's MAJ:MIN is resolved at BOOT from the
# root mount, never at install time, so a device rename/renumbering cannot
# misconfigure another disk. Model first (ctrl=user, linear), then QoS enable.
# The root cgroup's io.cost.* files take one line per device.
# QoS: `enable=1 ctrl=user` ONLY (controller ruling, review round 1). No
# rpct/wpct/min/max tokens, so there is no latency-based vrate throttling; the
# cost model alone gives proportional io.weight control. Operator-set
# rlat/wlat latency targets are a future option (mdt plan D4: qos must not be
# enabled with latency targets without operator-set rlat/wlat).
IOCOST_MODEL_PATH = "/etc/vbpub/iocost-model"
IOCOST_QOS_TOKENS = "enable=1 ctrl=user"

IOCOST_SCRIPT = """\
#!/bin/sh
# /usr/local/sbin/vbpub-iocost-setup
# Boot-time io.cost setup for the root disk: resolve its MAJ:MIN NOW (from the
# root mount), write io.cost.model from the persisted benchmark coefficients,
# then enable io.cost.qos. Refuses (exit 1) on anything it cannot verify.
# VBPUB_SYS / VBPUB_IOCOST_MODEL exist for tests only.
set -eu

SYS="${VBPUB_SYS:-/sys}"
CG="${VBPUB_CGROUP_ROOT:-$SYS/fs/cgroup}"
MODEL_FILE="${VBPUB_IOCOST_MODEL:-@MODEL_PATH@}"

if [ ! -s "$MODEL_FILE" ]; then
  echo "vbpub-iocost-setup: no model file $MODEL_FILE" >&2
  exit 1
fi
COEFFS=$(head -n 1 "$MODEL_FILE")
if ! printf '%s\\n' "$COEFFS" | grep -Eq '^rbps=[0-9]+ rseqiops=[0-9]+ rrandiops=[0-9]+ wbps=[0-9]+ wseqiops=[0-9]+ wrandiops=[0-9]+$'; then
  echo "vbpub-iocost-setup: malformed model file $MODEL_FILE" >&2
  exit 1
fi

# Root block device -> its whole disk (follow parents until none is left).
SRC=$(findmnt -no SOURCE / 2>/dev/null | head -n 1)
case "$SRC" in /dev/*) ;; *) echo "vbpub-iocost-setup: cannot resolve the root device (got '$SRC')" >&2; exit 1 ;; esac
RESOLVED=$(readlink -f "$SRC" 2>/dev/null || true)
DISK=$(basename "${RESOLVED:-$SRC}")
for _ in 1 2 3 4 5 6; do
  PARENT=$(lsblk -dno PKNAME "/dev/$DISK" 2>/dev/null | head -n 1)
  [ -n "$PARENT" ] || break
  DISK="$PARENT"
done
DEVFILE="$SYS/class/block/$DISK/dev"
if [ ! -r "$DEVFILE" ]; then
  echo "vbpub-iocost-setup: no $DEVFILE for root disk $DISK" >&2
  exit 1
fi
MAJMIN=$(head -n 1 "$DEVFILE")
case "$MAJMIN" in [0-9]*:[0-9]*) ;; *) echo "vbpub-iocost-setup: bad MAJ:MIN '$MAJMIN'" >&2; exit 1 ;; esac

echo "$MAJMIN ctrl=user model=linear $COEFFS" > "$CG/io.cost.model"
echo "$MAJMIN @QOS_TOKENS@" > "$CG/io.cost.qos"
echo "vbpub-iocost-setup: io.cost enabled on $DISK ($MAJMIN)"
""".replace("@MODEL_PATH@", IOCOST_MODEL_PATH).replace("@QOS_TOKENS@", IOCOST_QOS_TOKENS)


IOCOST_SERVICE = """\
[Unit]
Description=Configure io.cost for the root disk from the install-time benchmark
After=local-fs.target
Before=sysinit.target
DefaultDependencies=no
ConditionPathExists=/sys/fs/cgroup/io.cost.model
ConditionPathExists=/etc/vbpub/iocost-model

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/vbpub-iocost-setup

[Install]
WantedBy=sysinit.target
"""


# One-command swap/zswap view. Works on 6.12 and 7.x: the zswap numbers come
# from /proc/meminfo + /proc/vmstat (no debugfs needed); debugfs counters are
# printed as extras only when readable. VBPUB_PROC / VBPUB_SYS are test hooks.
SWAP_HEALTH_SCRIPT = """\
#!/usr/bin/env bash
# /usr/local/sbin/vbpub-swap-health [watch]
# zswap / swap / memory-pressure snapshot. Watch pgmajfault (real disk reads)
# and PSI, NOT `vmstat si`, which mixes fast zswap-pool hits with slow disk reads.
set -uo pipefail
PROC="${VBPUB_PROC:-/proc}"
SYS="${VBPUB_SYS:-/sys}"
ZP="$SYS/module/zswap/parameters"
ZD="$SYS/kernel/debug/zswap"
hr() { printf '%s\\n' "------------------------------------------------------------"; }
param() { cat "$ZP/$1" 2>/dev/null || echo "n/a"; }
vmstat_val() { awk -v k="$1" '$1 == k { print $2; found = 1 } END { if (!found) print "" }' "$PROC/vmstat" 2>/dev/null; }

snap() {
  hr
  if [ -d "$ZP" ]; then
    echo "ZSWAP  enabled=$(param enabled) compressor=$(param compressor)" \\
         "max_pool_percent=$(param max_pool_percent)" \\
         "accept_threshold_percent=$(param accept_threshold_percent)" \\
         "shrinker_enabled=$(param shrinker_enabled)"
  else
    echo "ZSWAP  not available on this kernel ($ZP missing)"
  fi
  # /proc/meminfo: Zswap = compressed pool size, Zswapped = uncompressed size of what it holds (kB).
  pool_kb=$(awk '$1 == "Zswap:" { print $2 }' "$PROC/meminfo" 2>/dev/null)
  orig_kb=$(awk '$1 == "Zswapped:" { print $2 }' "$PROC/meminfo" 2>/dev/null)
  if [ -n "${pool_kb:-}" ] && [ -n "${orig_kb:-}" ]; then
    echo "  pool=${pool_kb} kB  stored(uncompressed)=${orig_kb} kB"
    awk -v o="$orig_kb" -v p="$pool_kb" 'BEGIN {
      if (p > 0) printf "  compression ratio: %.2fx\\n", o / p;
      else print "  compression ratio: n/a (pool empty)" }'
  else
    echo "  (Zswap/Zswapped not in meminfo)"
  fi
  zout=$(vmstat_val zswpout); zwb=$(vmstat_val zswpwb); zin=$(vmstat_val zswpin)
  if [ -n "$zout" ]; then
    echo "  zswpout=$zout zswpin=${zin:-n/a} zswpwb=${zwb:-n/a}"
    if [ -n "$zwb" ]; then
      awk -v wb="$zwb" -v out="$zout" 'BEGIN {
        if (out > 0) printf "  writeback ratio: %.1f%% of pages stored (high = pool too small for the load)\\n", 100 * wb / out;
        else print "  writeback ratio: n/a (nothing stored yet)" }'
    fi
  fi
  if [ -d "$ZD" ] && [ -r "$ZD/stored_pages" ]; then
    for r in stored_pages pool_total_size written_back_pages pool_limit_hit reject_compress_poor reject_alloc_fail; do
      [ -r "$ZD/$r" ] && echo "  debugfs $r=$(cat "$ZD/$r")"
    done
  else
    echo "  (debugfs zswap counters not available: debugfs unmounted or not root -- figures above come from /proc)"
  fi
  hr; echo "SWAP DEVICES"; swapon --show 2>/dev/null || echo "  (none active)"
  hr; echo "SWAP COUNTERS (/proc/vmstat)"; grep -E '^(pgmajfault|pswpin|pswpout|zswpin|zswpout|zswpwb) ' "$PROC/vmstat" 2>/dev/null || echo "  (unavailable)"
  hr; echo "MEMORY PRESSURE (PSI)"; cat "$PROC/pressure/memory" 2>/dev/null || echo "  (PSI unavailable)"
  hr; echo "IO PRESSURE (PSI)"; cat "$PROC/pressure/io" 2>/dev/null || echo "  (PSI unavailable)"
  hr; echo "FREE"; free -h 2>/dev/null || true
}

if [ "${1:-}" = "watch" ]; then exec watch -n 5 "$0"; else snap; fi
"""


# Ported from gstammtisch-guide/files/etc/systemd/oomd.conf.d/gstammtisch.conf
# (global thresholds only) — the per-slice ManagedOOMMemoryPressure=kill
# piece stays with mdt host-setup's dev-tier slices, out of scope here. This
# is the safety net that makes any vm.swappiness value safe to run
# unattended: swap-based kill fires system-wide without needing per-unit
# opt-in; pressure-based kill only fires for cgroups that opt in elsewhere.
OOMD_CONFIG = """\
# /etc/systemd/oomd.conf.d/vbpub.conf
[OOM]
SwapUsedLimit=90%
DefaultMemoryPressureLimit=60%
DefaultMemoryPressureDurationSec=20s
"""


# Debian ships fstrim.timer (util-linux) at OnCalendar=weekly; this overrides
# it to daily for this fleet's thin-provisioned virtual disks. A drop-in, not
# a hand-authored timer, so `apt` upgrades to the packaged unit keep working.
# Covers root + swap + everything else mounted — batched TRIM, not the
# continuous `discard` mount option (which has its own latency history).
FSTRIM_OVERRIDE = """\
[Timer]
OnCalendar=
OnCalendar=daily
"""


TMP_MOUNT_UNIT = "tmp.mount"
TMP_MOUNT_DROPIN = "90-vbpub-tmp-size.conf"
TMP_MOUNT_DROPIN_DIR = f"/etc/systemd/system/{TMP_MOUNT_UNIT}.d"
TMP_MOUNT_DROPIN_PATH = f"{TMP_MOUNT_DROPIN_DIR}/{TMP_MOUNT_DROPIN}"
# The stock tmp.mount [Mount] Options= string this installer re-states. A
# systemd `Options=` assignment is a string LIST, so an overriding drop-in
# REPLACES the whole value: dropping any of these would silently change
# permissions (mode=1777), atime policy (strictatime), the nosuid/nodev
# restrictions or the inode ceiling. `size=` is the ONLY member this
# installer rewrites; the value comes from the installer's resolved rule.
# Docs: docs/DESIGN-GUIDE.md "The /tmp tmpfs ceiling".
TMP_MOUNT_STOCK_OPTIONS_WITHOUT_SIZE = (
    "mode=1777",
    "strictatime",
    "nosuid",
    "nodev",
    "nr_inodes=1m",
)


def render_tmp_mount_dropin(size_gib: int) -> str:
    """Render the tmp.mount drop-in that caps /tmp at ``size_gib``.

    The stock unit keeps its other options because this assignment restates
    them beside the resolved size; anything from the stock Options= list that
    is NOT restated here is lost at the next boot.
    """
    if isinstance(size_gib, bool) or not isinstance(size_gib, int) or size_gib < 1:
        raise ValueError(f"tmp.mount size must be a positive whole-GiB integer: {size_gib!r}")
    options = ",".join(
        [f"size={size_gib}G", *TMP_MOUNT_STOCK_OPTIONS_WITHOUT_SIZE]
    )
    return (
        "# Managed by debian-install-v2.\n"
        "# Explicit /tmp tmpfs ceiling; the stock `size=50%` (of RAM) is\n"
        "# deliberately not inherited. Replaces the unit's whole Options=\n"
        "# string, so every stock option is restated here.\n"
        "[Mount]\n"
        f"Options={options}\n"
    )


# Reusable Telegram/Mattermost notifier — any unit/timer/script can call this instead of
# each owning its own HTTP call. Reads the same credential pair
# debian-install-v2 itself already writes to /etc/vbpub/credentials/ for
# EITHER credential_mode (root-storage: read directly; systemd: a caller unit
# with LoadCredential= gets the same two files copied into
# $CREDENTIALS_DIRECTORY at start, which this script prefers when set).
NOTIFY_SCRIPT = """\
#!/bin/sh
# /usr/local/sbin/vbpub-notify MESSAGE
# Backend = whichever credential file exists: Mattermost incoming webhook
# (preferred when present) or Telegram. The installer writes only the selected
# backend's files. The webhook URL is a secret: never echoed, never in argv.
set -eu

CRED_DIR="${CREDENTIALS_DIRECTORY:-/etc/vbpub/credentials}"
HOOK_FILE="$CRED_DIR/mattermost_webhook_url"
TOKEN_FILE="$CRED_DIR/telegram_bot_token"
CHAT_FILE="$CRED_DIR/telegram_chat_id"
MESSAGE="${1:?usage: vbpub-notify MESSAGE}"

if [ -s "$HOOK_FILE" ]; then
  # Status channel: a failed POST must never fail the caller (exit 0).
  VBPUB_HOOK_FILE="$HOOK_FILE" VBPUB_HOST="$(hostname)" python3 - "$MESSAGE" <<'PYEOF' \
    || echo "vbpub-notify: send failed" >&2
import json, os, re, sys, time, urllib.request
url = open(os.environ["VBPUB_HOOK_FILE"], encoding="utf-8").read().strip()
CTRL = re.compile("[\\x00-\\x1f\\x7f-\\x9f\\u2028\\u2029]+")


def clean(value, cap):
    # Same rules as debian_install_v2.notify.sanitize_field: one line, capped,
    # markdown metacharacters escaped, mentions defused with a zero-width space.
    value = CTRL.sub(" ", value).strip()
    if len(value) > cap:
        value = value[: cap - 1] + "…"
    for ch in "\\\\*_[]()#|`~<>":
        value = value.replace(ch, "\\\\" + ch)
    return value.replace("@", "@\\u200b")


text = "ℹ️ **%s** | %s" % (clean(os.environ["VBPUB_HOST"], 64), clean(sys.argv[1], 600))
data = json.dumps({"text": text[:3500]}).encode("utf-8")
for attempt in range(2):
    try:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=10).close()
        sys.exit(0)
    except Exception as exc:
        print("vbpub-notify: mattermost post failed (%s)" % type(exc).__name__, file=sys.stderr)
        code = getattr(exc, "code", None)
        if isinstance(code, int) and code < 500 and code != 429:
            break  # a 4xx will not get better by retrying
        time.sleep(1.5)
sys.exit(1)
PYEOF
  exit 0
fi

if [ ! -s "$TOKEN_FILE" ] || [ ! -s "$CHAT_FILE" ]; then
  echo "vbpub-notify: no notification credentials at $CRED_DIR, skipping" >&2
  exit 0
fi

TOKEN=$(cat "$TOKEN_FILE")
CHAT_ID=$(cat "$CHAT_FILE")

curl -fsS --max-time 15 \\
  --data-urlencode "chat_id=${CHAT_ID}" \\
  --data-urlencode "text=${MESSAGE}" \\
  "https://api.telegram.org/bot${TOKEN}/sendMessage" >/dev/null \\
  || echo "vbpub-notify: send failed" >&2
"""


# Age-filtered only; never touches `docker volume prune` / `--volumes` —
# Wings bind-mounts /var/lib/pterodactyl/volumes/<uuid> by host path for all
# server state, so nothing durable is reachable through Docker's volume
# subsystem at all. That's a structural exclusion, not a filter to get
# right. Stopped containers carry no state Wings can't recreate from its own
# persisted config (wings.db) on next start.
DOCKER_CLEANUP_SERVICE = """\
[Unit]
Description=Prune aged Docker images, stopped containers, and build cache
After=docker.service
Requires=docker.service

[Service]
Type=oneshot
ExecStart=/usr/bin/docker container prune -f --filter until={age_hours}h
ExecStart=/usr/bin/docker image prune -af --filter until={age_hours}h
ExecStart=/usr/bin/docker builder prune -af --filter until={age_hours}h
"""

DOCKER_CLEANUP_TIMER = """\
[Unit]
Description=Weekly Docker image/container/build-cache cleanup

[Timer]
OnCalendar=weekly
RandomizedDelaySec=1800
Persistent=true

[Install]
WantedBy=timers.target
"""


# apt_auto_upgrade_mode in {"full", "security-only"}. Reboot handling is
# deliberately NOT this package's Automatic-Reboot — vbpub-reboot-check.timer
# owns it instead (see REBOOT_CHECK_*), so there's exactly one reboot-on-
# update mechanism, not two racing each other.
UNATTENDED_UPGRADES_CONFIG = """\
#clear Unattended-Upgrade::Origins-Pattern;
#clear Unattended-Upgrade::Allowed-Origins;
// /etc/apt/apt.conf.d/51-vbpub-unattended-upgrades
// Generated by vbpub debian-install v2; apt_auto_upgrade_mode={mode}
// apt MERGES list entries across apt.conf.d files, so without the two clears
// above the package's own 50unattended-upgrades defaults (incl. the main pocket,
// origin=Debian,codename=<release>,label=Debian) stay allowed and
// security-only would also install point-release packages. The clears must
// stay the first two lines: apt applies them to what earlier files (50-*)
// accumulated.
Unattended-Upgrade::Origins-Pattern {{
{origins}
}};
Unattended-Upgrade::Remove-Unused-Dependencies "true";
Unattended-Upgrade::Remove-Unused-Kernel-Packages "true";
Unattended-Upgrade::Automatic-Reboot "false";
// LT-UPG: the install-time `unattended-upgrade -v` run has no -o switch, so
// the dpkg frontend-lock wait comes from apt config (same value the installer
// passes to its own apt-get calls). dpkg is invoked via apt-pkg, which honors it.
DPkg::Lock::Timeout "{lock_timeout}";
"""

APT_PERIODIC_CONFIG = """\
// /etc/apt/apt.conf.d/20auto-upgrades
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
"""

# Non-interactive by default: unattended-upgrades' automated runs must never
# stall on a TTY prompt needrestart would otherwise show interactively.
NEEDRESTART_CONFIG = """\
# /etc/needrestart/conf.d/vbpub.conf
$nrconf{restart} = 'a';
$nrconf{kernelhints} = 0;
"""


# notify-only mode: reports pending upgrades, installs nothing. Deliberately
# a separate small script rather than unattended-upgrades in a disabled
# state, so "notify-only" doesn't carry a mostly-unused package + its own
# apt-daily timers along for no reason.
APT_UPDATE_NOTIFY_SCRIPT = """\
#!/bin/sh
# /usr/local/sbin/vbpub-apt-check
set -eu
/usr/bin/apt-get -o DPkg::Lock::Timeout=600 update -qq
COUNT=$(apt list --upgradable 2>/dev/null | grep -c '/' || true)
if [ "$COUNT" -gt 0 ]; then
  /usr/local/sbin/vbpub-notify "vbpub: ${COUNT} package(s) upgradable (apt_auto_upgrade_mode=notify-only, nothing installed automatically)"
fi
"""

APT_UPDATE_NOTIFY_SERVICE = """\
[Unit]
Description=Report pending apt upgrades (notify-only mode, installs nothing)

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/vbpub-apt-check
"""

APT_UPDATE_NOTIFY_TIMER = """\
[Unit]
Description=Daily pending-upgrade report

[Timer]
OnCalendar=daily
RandomizedDelaySec=1800
Persistent=true

[Install]
WantedBy=timers.target
"""


# Fixed /etc/vbpub/ path, not the configurable state_dir — matches the
# existing convention (bootstrap.env, credentials/ already live there
# regardless of state_dir). Runs once daily in the configured maintenance
# window; a no-op unless /var/run/reboot-required is present (dpkg's
# standard signal, shipped once update-notifier-common — an
# unattended-upgrades dependency — is installed).
REBOOT_CHECK_SCRIPT = """\
#!/bin/sh
# /usr/local/sbin/vbpub-reboot-check
set -eu

if [ ! -e /var/run/reboot-required ]; then
  exit 0
fi

PKGS=""
if [ -s /var/run/reboot-required.pkgs ]; then
  PKGS=$(tr '\\n' ' ' < /var/run/reboot-required.pkgs)
fi
MSG="vbpub: rebooting now for pending updates"
if [ -n "$PKGS" ]; then
  MSG="$MSG ($PKGS)"
fi
/usr/local/sbin/vbpub-notify "$MSG"
mkdir -p /etc/vbpub
touch /etc/vbpub/rebooted-for-updates
/usr/bin/systemctl reboot
"""

REBOOT_CHECK_SERVICE = """\
[Unit]
Description=Reboot for pending updates if required (maintenance window)

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/vbpub-reboot-check
"""

# Persistent=false: a missed daily check (host was off) should not fire an
# immediate surprise reboot on next boot — only within its intended window.
REBOOT_CHECK_TIMER = """\
[Unit]
Description=Daily reboot-required check ({time} maintenance window)

[Timer]
OnCalendar=*-*-* {time}:00
RandomizedDelaySec=300
Persistent=false

[Install]
WantedBy=timers.target
"""

BOOT_NOTIFY_SERVICE = """\
[Unit]
Description=Notify once after a scheduled reboot-for-updates
ConditionPathExists=/etc/vbpub/rebooted-for-updates
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/vbpub-notify "vbpub: back up after scheduled reboot"
ExecStartPost=/usr/bin/rm -f /etc/vbpub/rebooted-for-updates

[Install]
WantedBy=multi-user.target
"""

# Case B (root-fills-disk): build-time hook, runs during `update-initramfs -u`
# itself, not at boot. Embeds sfdisk AND resize2fs into the image and
# copies in the plan files ROOT_SHRINK_LOCAL_PREMOUNT_HOOK reads at boot --
# a plain /etc/vbpub/ file is NOT part of the initramfs image unless
# something explicitly copies it in. Defensive against both files being
# absent (a build triggered long after stage2's own cleanup already
# deleted this hook, in case that delete ever raced or failed).
#
# resize2fs must be copy_exec'd explicitly -- e2fsprogs's OWN
# initramfs-tools hook only bundles e2fsck (needed for the standard boot-
# time root fsck initramfs-tools itself performs), not resize2fs, which
# is only ever needed by this custom shrink flow. Live-confirmed
# 2026-09-09 (r1002, round 4, the first time -k all let both kernels'
# initrds actually carry this hook far enough to matter): the previous
# comment here assumed resize2fs was "already bundled automatically" the
# same way e2fsck is -- it isn't. `lsinitramfs` on the real, booted
# initrd showed e2fsck/sfdisk/blockdev present but resize2fs entirely
# missing. At boot, ROOT_SHRINK_LOCAL_PREMOUNT_HOOK's `resize2fs -P
# "$DEVICE"` then failed as "not found", $MIN_BLOCKS came back empty,
# and the hook took its own silent-skip branch ("could not read minimum
# filesystem size, skipping"; exit 0) -- a safe, non-boot-blocking
# degradation by design, but it meant root never actually shrank, with
# no failure ever logged anywhere the initramfs stage can reach
# (log_failure_msg output there doesn't reach the persistent journal).
ROOT_SHRINK_BUILD_HOOK = """\
#!/bin/sh
PREREQS=""
case "$1" in prereqs) echo "$PREREQS"; exit 0 ;; esac
. /usr/share/initramfs-tools/hook-functions

copy_exec /usr/sbin/sfdisk /usr/sbin/sfdisk
copy_exec /usr/sbin/resize2fs /usr/sbin/resize2fs

for f in /etc/vbpub/root-shrink-plan.env /etc/vbpub/root-shrink-plan.sfdisk; do
  [ -f "$f" ] && copy_file vbpub-root-shrink-plan "$f" "$f"
done
"""

# Case B: runtime hook, local-premount (fires pre-mount, before the real root
# is ever mounted -- the one window ext4 can be shrunk offline). Every
# failure branch falls through to exit 0 (boot the unmodified, still-
# oversized root) rather than abort the boot -- these are unattended remote
# installs with no assumed console access, so a host that stays reachable
# and gets flagged "shrink didn't happen" beats one stuck at an initramfs
# rescue shell. The one exception is sfdisk failing AFTER the filesystem was
# already shrunk: growing the filesystem back to fill the still-large
# partition actively repairs consistency rather than merely not making it
# worse. No `set -e`: every command that can fail is explicitly `||`-guarded
# instead, so the fall-through behavior never depends on subtle semantics.
ROOT_SHRINK_LOCAL_PREMOUNT_HOOK = """\
#!/bin/sh
PREREQS=""
case "$1" in prereqs) echo "$PREREQS"; exit 0 ;; esac
. /scripts/functions
set -u

PLAN_ENV=/etc/vbpub/root-shrink-plan.env
[ -f "$PLAN_ENV" ] || exit 0
DEVICE=""
DISK=""
TARGET_BLOCKS=""
TARGET_SECTORS=""
SAFETY_BLOCKS=""
SFDISK_PLAN=""
. "$PLAN_ENV"
[ -n "$DEVICE" ] && [ -n "$DISK" ] && [ -n "$TARGET_BLOCKS" ] && [ -n "$TARGET_SECTORS" ] && [ -n "$SAFETY_BLOCKS" ] && [ -n "$SFDISK_PLAN" ] || exit 0
[ -f "$SFDISK_PLAN" ] || exit 0
[ -b "$DEVICE" ] || exit 0
[ -b "$DISK" ] || exit 0

# Idempotent no-op: already shrunk (a prior boot's hook succeeded but
# stage2 hasn't cleaned up yet) or shrunk further by something else.
CURRENT_SECTORS=$(sfdisk --dump "$DISK" 2>/dev/null | sed -n "s#^$DEVICE *:.*size= *\\([0-9][0-9]*\\).*#\\1#p")
case "$CURRENT_SECTORS" in ''|*[!0-9]*) exit 0 ;; esac
[ "$CURRENT_SECTORS" -le "$TARGET_SECTORS" ] && exit 0

e2fsck -f -y "$DEVICE" || { log_failure_msg "vbpub-root-shrink: fsck failed, skipping shrink"; exit 0; }

MIN_BLOCKS=$(resize2fs -P "$DEVICE" 2>&1 | sed -n 's/^Estimated minimum size of the filesystem: *\\([0-9][0-9]*\\).*/\\1/p')
case "$MIN_BLOCKS" in
  ''|*[!0-9]*) log_failure_msg "vbpub-root-shrink: could not read minimum filesystem size, skipping"; exit 0 ;;
esac
[ "$((MIN_BLOCKS + SAFETY_BLOCKS))" -le "$TARGET_BLOCKS" ] || {
  log_failure_msg "vbpub-root-shrink: target too small for filesystem minimum plus safety margin (min=$MIN_BLOCKS margin=$SAFETY_BLOCKS target=$TARGET_BLOCKS)"
  exit 0
}

resize2fs "$DEVICE" "$TARGET_BLOCKS" || { log_failure_msg "vbpub-root-shrink: resize2fs shrink failed"; exit 0; }
e2fsck -f -y "$DEVICE" || { log_failure_msg "vbpub-root-shrink: post-shrink fsck failed"; exit 0; }

sfdisk --no-reread --force "$DISK" < "$SFDISK_PLAN" || {
  log_failure_msg "vbpub-root-shrink: sfdisk apply failed; growing filesystem back to stay consistent"
  resize2fs "$DEVICE"
  exit 0
}
# Deviation from CASE-B-ROOT-SHRINK-DESIGN.md's original skeleton, which
# assumed initramfs's own subsequent device-open naturally triggers a
# kernel partition re-read with no explicit call needed. blockdev
# --rereadpt was ALREADY pre-allowlisted in actions.py (--rereadpt
# specifically, unused by any other caller) before this hook existed --
# a strong signal this exact call was anticipated -- so it's used here
# for certainty rather than relying on an unverified implicit kernel
# behavior. 2>/dev/null || true: never fail the boot over a re-read that
# the normal mount sequence would have forced anyway (belt-and-suspenders,
# not the load-bearing step).
blockdev --rereadpt "$DISK" 2>/dev/null || true
"""


# The stage-two unit's retry guard must not trust stage2_done: customScript
# callers may write it after stage one and before the reboot-crossing stage two
# has run. Only the installer writes this sentinel.
STAGE2_INSTALLER_COMPLETE_SENTINEL = "stage2_installer_complete"

# Left in place by the installer at the end of stage one on both filesystem
# paths, after stage-two unit setup and configured reboot handling: an automatic
# delayed reboot leaves it only after its transient timer was observed active,
# while an explicit defer leaves it as the manual stage-two resume condition.
# This is an IN-GUEST unit condition, not the caller-facing completion marker.
STAGE1_COMPLETE_MARKER = "stage1_done"

# Written by the generated customScript's outermost launcher only after the
# bootstrap process exits successfully. The installer's stage-one resume marker
# is written earlier and must remain usable if the outer wrapper dies after the
# child has finished, so the provider-facing consumer uses this separate file.
CUSTOMSCRIPT_COMPLETE_MARKER = "customscript_done"

STAGE2_SERVICE = """\
[Unit]
Description=vbpub debian install stage2
After=network-online.target local-fs.target
Wants=network-online.target
ConditionPathExists={state_dir}/{stage1_complete_marker}
ConditionPathExists=!{state_dir}/{installer_complete_sentinel}
OnFailure={failed_unit}

[Service]
Type=oneshot
EnvironmentFile=-{env_file}
Environment=DR_STATE=none
{load_credential_lines}WorkingDirectory={working_directory}
# ONE launch path: the installed entrypoint puts the cli-extended wheel beside
# it on sys.path. `python3 -m debian_install_v2...` bypasses that and crashes
# with ModuleNotFoundError: cli_extended (live v1001 2026-10-06).
ExecStart={python} {entrypoint} resume --yes
ExecStartPost=/bin/sh -c 'if [ -e {stage2_done_marker} ]; then exec /usr/bin/rm -f -- /root/.vbpub/firstboot.json /root/.vbpub/firstboot.started; fi'
TimeoutStartSec=infinity
StandardOutput=append:{output}
StandardError=append:{output}

[Install]
WantedBy=multi-user.target
"""

# Template unit started by OnFailure= of the stage2 unit (%i = failed unit
# name). It must work when the failure IS a broken import path, so it runs the
# stdlib-only notifier script directly, never the installer entrypoint.
BOOTSTRAP_FAILED_SERVICE = """\
[Unit]
Description=vbpub bootstrap failure notifier for %i

[Service]
Type=oneshot
EnvironmentFile=-{env_file}
ExecStart={python} {notifier} %i
StandardOutput=append:{output}
StandardError=append:{output}
"""
