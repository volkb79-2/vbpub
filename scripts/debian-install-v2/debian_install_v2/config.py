from __future__ import annotations

import base64
import binascii
import ipaddress
import json
import logging
import os
import re
import struct
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Literal

from . import layout_policy
from .notify import NotifyConfigError, effective_backend, validate_host_label, validate_webhook_url

_LOG = logging.getLogger("debian_install_v2.config")
_WARNED_UNKNOWN_KEYS: set[str] = set()
_WARNED_REMOVED_KEYS: set[str] = set()
# Config keys that existed in an earlier revision and are now ignored (with one
# warning) instead of rejected, so an old saved config or resume state loads.
REMOVED_KEYS = {
    "zswap_zpool": "the zswap zpool knob is absent on 7.x kernels; zsmalloc is the only backend",
}
# Schema 1 remains the current ext4-compatible default. Schema 2 opts into
# root-aware validation; an ISO-installed btrfs root requires it.
SCHEMA_VERSION = layout_policy.LEGACY_SCHEMA_VERSION
LEGACY_SCHEMA_VERSION = SCHEMA_VERSION
BTRFS_SCHEMA_VERSION = layout_policy.ROOT_AWARE_SCHEMA_VERSION
SUPPORTED_SCHEMA_VERSIONS = (SCHEMA_VERSION, BTRFS_SCHEMA_VERSION)
DEFAULT_KSM_ADVISOR_MAX_CPU_PERCENT = 10
DEFAULT_KSM_TARGET_SCAN_TIME_SECONDS = 300
DEFAULT_KSM_SLEEP_MILLISECS = 100
CLOUD_INIT_CLEANUP_MODES = ("retain", "userdata-only", "clean", "clean-all")
# The install-time iobench ladder (TODO.md DIV2-BL-05, operator decision
# 2026-11-10): one closed vocabulary of rungs and ONE outer-timeout table for
# the installer's wait on the runner. Each timeout is iobench's own hard budget
# for that rung (libraries/iobench/src/iobench/plan.py PROFILE_BUDGET_S: 210,
# 720 and 3600 s) plus IOBENCH_OUTER_MARGIN_S for process startup and result
# persistence. The values are literal because this module must stay importable
# without the iobench package (the installer runs on a host that only carries
# the copied iobench sources); debian_install_v2/tests/test_io_benchmark_profile.py
# (`test_one_timeout_table_covers_every_rung_and_is_the_iobench_budget_plus_the_margin`)
# binds every value back to PROFILE_BUDGET_S[profile] + IOBENCH_OUTER_MARGIN_S.
IO_BENCHMARK_PROFILES = ("veryquick", "quick", "standard")
IO_BENCHMARK_PROFILE_DEFAULT = "quick"
IOBENCH_OUTER_MARGIN_S = 60
IO_BENCHMARK_OUTER_TIMEOUT_S = {"veryquick": 270, "quick": 780, "standard": 3660}
OBSOLETE_VARIABLES = {
    "SWAP_ARCH",
    "SWAP_TOTAL_GB",
    "SWAP_FILES",
    "USE_PARTITION",
    "SWAP_PARTITION_SIZE_GB",
    "SWAP_BACKING",
    "BOOTSTRAP_STAGE",
    "NEVER_REBOOT_STAGE2",
}
# v1 keys that v2 replaced under a new name: still refused (a v1 file that sets
# one must be edited, never silently ignored), with a pointer to the new key.
RENAMED_V1_SETTINGS = {
    "run_geekbench": "run_cpu_benchmark (v2 measures the host CPU once with the shared tools/cpu_benchmark.py "
                     "and persists it in /var/lib/mdt/host-facts; see README 'Host CPU benchmark step')",
}
UNSUPPORTED_V2_SETTINGS = {
    "repo_url", "repo_branch", "clone_dir", "send_sysinfo",
    "run_ssh_setup", "run_zswap_validation",
    "telegram_use_forum_topic", "telegram_topic_prefix", "extend_root",
    "pre_shrink_root_extra_gb", "swap_ram_solution",
    "io_benchmark_duration_s", "io_benchmark_max_size_gb",
}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    schema_version: int = SCHEMA_VERSION
    fresh_install: bool = True
    # LEGACY (v1 wrote its logs here). v2 never creates or writes this directory
    # (LT-F-v1001-08): install logs are the provider's custom_script.output*,
    # stage2_output, and journald. Kept so saved configs and LOG_DIR still load.
    log_dir: str = "/var/log/debian-install"
    state_dir: str = "/var/lib/vbpub/bootstrap"
    stage2_output: str = "/root/custom_script.output2"
    auto_reboot_after_stage1: bool = True
    never_reboot: bool = False
    # Cloud-init keeps its fetched user-data under /var/lib/cloud/instance.
    # Cleanup is opt-in and runs only after stage-two installation work succeeds.
    cloud_init_cleanup_mode: Literal["retain", "userdata-only", "clean", "clean-all"] = "retain"

    run_user_config: bool = True
    run_apt_config: bool = True
    run_journald_config: bool = True
    run_docker_install: bool = True
    run_ksm: bool = True
    # The scan-time advisor bounds ksmd work on opted-in anonymous pages.
    ksm_advisor_max_cpu_percent: int = DEFAULT_KSM_ADVISOR_MAX_CPU_PERCENT
    ksm_target_scan_time_seconds: int = DEFAULT_KSM_TARGET_SCAN_TIME_SECONDS
    # Slow repeated scans when the advisor cap does not bind on small sets.
    ksm_sleep_millisecs: int = DEFAULT_KSM_SLEEP_MILLISECS
    run_oomd_config: bool = True
    run_fstrim: bool = True
    run_docker_cleanup: bool = True
    run_apt_auto_upgrade: bool = True
    run_auto_reboot: bool = True
    # These host-tuning bundles are on by default but independently disableable
    # for the minimal `vanilla` profile. Disk and swap transactions remain core.
    run_zswap_config: bool = True
    run_cgroup2_config: bool = True

    # `on` lays out the configured partitions; `off` disables swap and removes
    # root-disk swap partitions. The plan always owns the full disk layout.
    swap_policy: Literal["on", "off"] = "on"
    # None means derive the total from disk size and guest RAM at plan time.
    # An integer is a deliberate fixed-size override in GiB.
    swap_disk_total_gb: int | None = None
    swap_partition_count: int = 4
    swap_priority: int = 10
    swap_discard: bool = True
    # Explicit ceiling for the /tmp tmpfs (tmp.mount). None means derive it as
    # half the effective swap total (installer._effective_swap_total_gb, or
    # TMP_SIZE_OFF_SWAP_FALLBACK_GIB when swap_policy=off). Debian's stock
    # tmp.mount uses `size=50%` (of RAM), which is too large to leave
    # implicit: a runaway fill there once stopped every `docker exec` with a
    # misleading "container is not running" error. The reasoning and the two
    # rejected options (size=0, omitting size) are in docs/DESIGN-GUIDE.md
    # "The /tmp tmpfs ceiling".
    tmp_size_gib: int | None = None
    # The explicit disk plan (README "Disk layout", docs/DESIGN-data-area-v2.md):
    #   {"root": "*"|"keep"|GiB|"N%", "reserve_gb": 0|GiB|"*",
    #    "data": {"kind": "none"|"partitions"|"lvm"|"subvolumes", "vg", "pv_size", "vg_free_gib",
    #             "volumes": partition/lvm: {"name","size","fs","mount","label"},
    #                        subvolumes:   {"name","mount","nocow"}}}
    # An omitted size is "*" (the remainder); exactly one "*" per pool.
    # iobench temporarily uses the planned end-of-disk swap span when enabled.
    partitioning: dict = field(default_factory=dict)
    preserve_root_size_gb: int = 10
    zswap_compressor: Literal["zstd", "lz4", "lzo-rle"] = "zstd"
    zswap_pool_percent: int = 25
    # zswap's accept_threshold_percent (gstammtisch value 90), and the
    # per-cgroup writeback shrinker (Y by default, operator decision
    # 2026-10-06). There is no zpool field: the knob is absent on 7.x.
    zswap_accept_threshold_percent: int = 90
    zswap_shrinker_enabled: bool = True
    # 10 (operator decision 2026-10-21, resolving gstammtisch GG-6; it
    # replaces the 100 of 2026-10-06): on RAM-constrained hosts with cheap
    # reads, prefer evicting clean file cache (zero writes, a refault is a
    # read) over anonymous memory (zswap store, then 4K swap WRITES once the
    # pool is full or the shrinker runs). The kernel accepts 0-200; 0 is
    # avoided because hot mapped files would thrash. Reasoning and
    # measurements: scripts/gstammtisch-guide/MEMORY-ARCHITECTURE.md
    # (vm.swappiness). oomd (run_oomd_config) is the safety net that makes any
    # value safe to run unattended. See debian_install_v2/README.md.
    vm_swappiness: int = 10
    docker_live_restore: bool = True
    # journald, not json-file: container logs must survive `docker rm`
    # (operator requirement, 2026-09-09) -- json-file's log is deleted with
    # the container's own directory, journald's is not. docker_log_max_size/
    # _max_file below only apply when a driver that honors them (json-file,
    # local) is selected instead -- see _configure_journald()'s own
    # SystemMaxUse/MaxRetentionSec for the journald-driver retention knobs.
    docker_log_driver: str = "journald"
    docker_log_max_size: str = "50m"
    docker_log_max_file: str = "3"
    docker_cleanup_max_age_hours: int = 240
    # daemon.json "default-address-pools" (mdt MDT-002): the ranges Docker
    # carves per-network subnets from. Each entry is {"base": CIDR, "size":
    # int}. Empty list = Docker's built-in default (the key is omitted).
    docker_default_address_pools: list = field(
        default_factory=lambda: [{"base": "10.240.0.0/16", "size": 24}]
    )
    # daemon.json builder.gc: size cap for the build cache of Docker's EMBEDDED
    # builder (the `default` buildx builder), written with the Docker 29 policy
    # keys defaultMaxUsedSpace (ceiling) and defaultReservedSpace (floor that GC
    # never goes below). GB are decimal gigabytes as Docker's size parser reads
    # "50GB". 0 = leave the cache unmanaged (removes only these two keys).
    # Applies after a dockerd restart. Caveat: the embedded builder's cache
    # records share overlay2 layers with images, so GC frees little until the
    # images using those layers are removed. Builds through a separate
    # buildkitd (mdt-managed) have their own cache and GC (gckeepstorage).
    docker_builder_gc_max_used_gb: int = 50
    docker_builder_gc_reserved_gb: int = 10
    apt_auto_upgrade_mode: Literal["full", "security-only", "notify-only"] = "full"
    # LT-UPG: run unattended-upgrade once during stage1 (before the stage1
    # reboot, so a new kernel boots then) instead of waiting for the first
    # daily timer. Honors apt_auto_upgrade_mode; no effect when
    # run_apt_auto_upgrade is false or the mode is notify-only (count only).
    apt_upgrade_at_install: bool = True
    reboot_window_time: str = "03:00"
    telegram_bot_token: str = field(default="", repr=False)
    telegram_chat_id: str = field(default="", repr=False)
    # Notification backend: "mattermost" | "telegram" | "none"; empty means
    # "infer from whichever credential is present" (both present and no explicit
    # choice is a config error -- see validate_config()). The webhook URL is a
    # SECRET (it is the only thing needed to post to the channel): repr=False,
    # never logged, never persisted into state.json.
    notify_backend: str = ""
    mattermost_webhook_url: str = field(default="", repr=False)
    # Free-text label shown first in every Mattermost message (e.g. "netcup-1");
    # empty falls back to the hostname alone.
    notify_host_label: str = ""
    telegram_verbose_progress: bool = False
    credential_mode: Literal["root-storage", "systemd"] = "root-storage"
    # A one-line `authorized_keys` entry (type + base64 + comment) for the
    # controller's own ephemeral, per-host, per-run bootstrap key -- installed
    # into /root/.ssh/authorized_keys as the first stage1 step (so SSH
    # monitoring works without depending on netcup's own account-level
    # sshKeyIds injection actually landing) and removed again as the last
    # stage2 step once no further controller access is needed. Empty means
    # this feature is off; the operator's own persistent key (via sshKeyIds,
    # or however else it got there) is never touched either way.
    controller_ssh_pubkey: str = field(default="", repr=False)
    # Persistent root login keys added to /root/.ssh/authorized_keys during
    # stage one. Kept separate from the temporary controller key above, which
    # may be removed after stage two. Public keys are per-host config and must
    # not be placed in a published profile.
    ssh_authorized_keys: list[str] = field(default_factory=list, repr=False)
    # Keep the temporary controller access line after successful stage2.
    # Failure paths always retain it for diagnosis.
    retain_controller_ssh_key: bool = False
    # Runs iobench on the unformatted span of the planned tail swaps, then
    # replaces the span with the regular swaps. Persists the io.cost model in
    # state_dir/io-benchmark.json.
    run_io_benchmark: bool = False
    # Which iobench rung that run uses: veryquick (about 3 min), quick (about
    # 11 min) or standard (about 59 min). Default quick (operator decision
    # 2026-11-10, TODO.md DIV2-BL-05): on the swap span its read numbers
    # match veryquick, and it measures the sequential rates veryquick only
    # estimates. The rung's outer timeout comes from
    # IO_BENCHMARK_OUTER_TIMEOUT_S; the runner keeps one state directory per
    # rung. The key is accepted, and simply unused, when run_io_benchmark is
    # false.
    io_benchmark_profile: Literal["veryquick", "quick", "standard"] = IO_BENCHMARK_PROFILE_DEFAULT
    # Configure io.cost for the ROOT disk from that persisted result (boot-time
    # unit). Takes effect only when a valid result exists; with none, the unit
    # is not installed and the notification says so (never a failure).
    iocost_enabled: bool = True
    # Per-host CPU benchmark (HB-2, rigor-evidence memo 4.6): runs the shared
    # tools/cpu_benchmark.py ONCE at the end of stage two, while the host is
    # still idle, and persists the Geekbench scores in
    # /var/lib/mdt/host-facts/cpu-benchmark.json (+ the 0600 claim file).
    # Advisory: any failure marks the step `warned` and the install continues.
    # Replaces the v1 `run_geekbench` key (that name is now rejected with a
    # pointer to this one). Needs outbound HTTPS to cdn.geekbench.com and
    # browser.geekbench.com; an install without egress warns and moves on.
    run_cpu_benchmark: bool = True
    # Geekbench pin passed to the tool. Both empty = the installer's built-in
    # pin for this CPU architecture (installer.CPU_BENCHMARK_PINS; an
    # architecture without a pin is `warned`, never run unverified). Setting
    # one requires the other: a version without the matching archive sha256
    # (or the reverse) is refused at config load.
    cpu_benchmark_geekbench_version: str = ""
    cpu_benchmark_sha256: str = ""


_SIZE_RE = re.compile(r"^[0-9]+$")
_SAFE_STATE_DIR_RE = re.compile(r"/[A-Za-z0-9._/-]+")
_GEEKBENCH_VERSION_RE = re.compile(r"^[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DOCKER_LOG_MAX_SIZE_RE =re.compile(r"^[0-9]+[bkmg]?$", re.IGNORECASE)
_HHMM_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_SSH_KEY_TYPE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@._+-]*$")
MAX_SSH_AUTHORIZED_KEYS = 64


def _ssh_string(blob: bytes, offset: int, *, field: str) -> tuple[bytes, int]:
    if offset + 4 > len(blob):
        raise ConfigError(f"{field} has a truncated SSH public-key blob")
    length = struct.unpack_from(">I", blob, offset)[0]
    start = offset + 4
    end = start + length
    if end > len(blob):
        raise ConfigError(f"{field} has a truncated SSH public-key field")
    return blob[start:end], end


def validate_authorized_key_line(line: str, *, field: str = "ssh_authorized_keys") -> tuple[str, str]:
    """Validate a plain OpenSSH public-key line and return (type, base64 blob).

    This checks the authorized_keys line shape, strict base64, the embedded
    wire-format key type, and common key-specific lengths. The ISO wizard adds
    ssh-keygen's full parser as an independent check before embedding keys.
    """
    if not isinstance(line, str) or not line or line != line.strip():
        raise ConfigError(f"{field} entries must be non-empty authorized_keys lines without surrounding whitespace")
    if any(ord(char) < 0x20 or ord(char) == 0x7f for char in line):
        raise ConfigError(f"{field} entries must each be one line without control characters")
    parts = line.split()
    if len(parts) < 2 or not _SSH_KEY_TYPE_RE.fullmatch(parts[0]):
        raise ConfigError(f"{field} entry is not an OpenSSH public-key line")
    key_type, encoded = parts[:2]
    try:
        blob = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ConfigError(f"{field} entry has invalid base64 public-key data") from None
    if not blob:
        raise ConfigError(f"{field} entry has an empty public-key blob")
    encoded_type, offset = _ssh_string(blob, 0, field=field)
    try:
        embedded_type = encoded_type.decode("ascii")
    except UnicodeDecodeError:
        raise ConfigError(f"{field} entry has a non-ASCII SSH key type") from None
    if embedded_type != key_type:
        raise ConfigError(f"{field} text key type does not match its encoded public-key type")

    if key_type == "ssh-ed25519":
        public_key, offset = _ssh_string(blob, offset, field=field)
        if len(public_key) != 32 or offset != len(blob):
            raise ConfigError(f"{field} ssh-ed25519 key must contain exactly 32 public-key bytes")
    elif key_type == "ssh-rsa":
        exponent, offset = _ssh_string(blob, offset, field=field)
        modulus, offset = _ssh_string(blob, offset, field=field)
        if (
            offset != len(blob)
            or not exponent or not modulus
            or int.from_bytes(exponent, "big", signed=True) < 3
            or int.from_bytes(exponent, "big", signed=True) % 2 == 0
            or int.from_bytes(modulus, "big", signed=True) <= 0
        ):
            raise ConfigError(f"{field} ssh-rsa key has invalid public parameters")
    elif key_type.startswith("ecdsa-sha2-"):
        curve, offset = _ssh_string(blob, offset, field=field)
        point, offset = _ssh_string(blob, offset, field=field)
        curve_name = key_type.removeprefix("ecdsa-sha2-").encode("ascii")
        expected_lengths = {b"nistp256": 65, b"nistp384": 97, b"nistp521": 133}
        if (
            curve != curve_name or len(point) != expected_lengths.get(curve, -1)
            or not point.startswith(b"\x04") or offset != len(blob)
        ):
            raise ConfigError(f"{field} {key_type} key has an invalid curve or point encoding")
    elif offset == len(blob):
        raise ConfigError(f"{field} entry has no public-key material")
    return key_type, encoded


def _reject_obsolete(data: dict[str, Any]) -> None:
    obsolete = sorted(set(data) & OBSOLETE_VARIABLES)
    if obsolete:
        names = ", ".join(obsolete)
        raise ConfigError(f"obsolete v1 setting(s) rejected by v2 clean break: {names}")
    renamed = sorted({str(key).lower() for key in data} & set(RENAMED_V1_SETTINGS))
    if renamed:
        raise ConfigError("; ".join(f"{key} was replaced by {RENAMED_V1_SETTINGS[key]}" for key in renamed))
    removed = [key for key in layout_policy.REMOVED_KEYS if key.upper() in data]
    if removed:
        raise ConfigError(layout_policy.removed_keys_message(removed))
    unsupported = sorted({str(key).lower() for key in data} & UNSUPPORTED_V2_SETTINGS)
    if unsupported:
        raise ConfigError(f"setting(s) are not part of minimal v2: {', '.join(unsupported)}")


MAX_ADDRESS_POOLS = 16
TMP_SIZE_GIB_MIN = 1
TMP_SIZE_GIB_MAX = 1024
# Fallback /tmp tmpfs size when tmp_size_gib is unset AND swap_policy=off.
# "Half the effective swap total" has no meaning with no swap, and tmpfs pages
# are unreclaimable without swap (these hosts have none; see the DESIGN-GUIDE
# entry), so a zero/unbounded /tmp is the exact failure this ceiling exists to
# prevent. 2 GiB keeps the stock 50%-of-8-GiB-decimal-host shape (which was
# 3.9 GiB) but bounded, and is still ample for package/postinst work and
# `docker exec` scratch. An operator who wants a different value on a
# swapless host sets tmp_size_gib explicitly.
TMP_SIZE_OFF_SWAP_FALLBACK_GIB = 2


def validate_address_pools(pools: Any) -> None:
    """Validate docker_default_address_pools (see Config)."""
    name = "docker_default_address_pools"
    if not isinstance(pools, list):
        raise ConfigError(f"{name} must be a list of {{base, size}} objects")
    if len(pools) > MAX_ADDRESS_POOLS:
        raise ConfigError(f"{name} may hold at most {MAX_ADDRESS_POOLS} pools")
    networks = []
    for index, pool in enumerate(pools):
        if not isinstance(pool, dict) or set(pool) != {"base", "size"}:
            raise ConfigError(f"{name}[{index}] must be an object with exactly base and size")
        base, size = pool["base"], pool["size"]
        if not isinstance(base, str):
            raise ConfigError(f"{name}[{index}].base must be a CIDR string")
        try:
            network = ipaddress.ip_network(base, strict=True)
        except ValueError as exc:
            raise ConfigError(f"{name}[{index}].base is not a valid network: {exc}") from None
        if network.version == 6 and network.network_address.ipv4_mapped is not None:
            raise ConfigError(f"{name}[{index}].base must not be an IPv4-mapped IPv6 network")
        addr = network.network_address
        if addr.is_unspecified or addr.is_loopback or addr.is_link_local or addr.is_multicast:
            raise ConfigError(
                f"{name}[{index}].base must not be an unspecified, loopback, link-local or multicast range"
            )
        if not network.is_private:
            raise ConfigError(f"{name}[{index}].base must be a private range (RFC 1918 / ULA); public ranges are not allowed")
        if isinstance(size, bool) or not isinstance(size, int):
            raise ConfigError(f"{name}[{index}].size must be an integer")
        upper = 30 if network.version == 4 else 128
        if not network.prefixlen <= size <= upper:
            raise ConfigError(
                f"{name}[{index}].size must be from {network.prefixlen} (the base prefix) to {upper}"
            )
        for other_index, other in networks:
            if other.version == network.version and network.overlaps(other):
                raise ConfigError(f"{name}[{index}].base overlaps {name}[{other_index}].base")
        networks.append((index, network))


def validate_config(config: Config) -> None:
    """Validate a Config instance with the same rules used by JSON loading."""
    if config.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise ConfigError(
            "schema_version must be one of "
            + ", ".join(str(value) for value in SUPPORTED_SCHEMA_VERSIONS)
            + f", got {config.schema_version}"
        )
    boolean_names = [item.name for item in fields(Config) if item.type == "bool" or item.type is bool]
    for name in boolean_names:
        if not isinstance(getattr(config, name), bool):
            raise ConfigError(f"{name} must be a JSON boolean")
    integer_names = [
        "schema_version", "swap_partition_count", "swap_priority",
        "preserve_root_size_gb", "zswap_pool_percent", "zswap_accept_threshold_percent", "vm_swappiness",
        "ksm_advisor_max_cpu_percent", "ksm_target_scan_time_seconds", "ksm_sleep_millisecs",
        "docker_cleanup_max_age_hours",
        "docker_builder_gc_max_used_gb", "docker_builder_gc_reserved_gb",
    ]
    for name in integer_names:
        value = getattr(config, name)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"{name} must be an integer")
    if config.swap_disk_total_gb is not None and (
        isinstance(config.swap_disk_total_gb, bool) or not isinstance(config.swap_disk_total_gb, int)
    ):
        raise ConfigError("swap_disk_total_gb must be an integer GiB value or null for auto")
    if config.tmp_size_gib is not None and (
        isinstance(config.tmp_size_gib, bool) or not isinstance(config.tmp_size_gib, int)
    ):
        raise ConfigError("tmp_size_gib must be an integer GiB value or null for the derived default")
    string_names = [
        "log_dir", "state_dir", "stage2_output",
        "telegram_bot_token", "telegram_chat_id",
        "notify_backend", "mattermost_webhook_url", "notify_host_label",
        "docker_log_driver", "docker_log_max_size", "docker_log_max_file",
        "reboot_window_time", "controller_ssh_pubkey",
        "cpu_benchmark_geekbench_version", "cpu_benchmark_sha256",
    ]
    for name in string_names:
        if not isinstance(getattr(config, name), str):
            raise ConfigError(f"{name} must be a string")
    if bool(config.cpu_benchmark_geekbench_version) != bool(config.cpu_benchmark_sha256):
        raise ConfigError(
            "cpu_benchmark_geekbench_version and cpu_benchmark_sha256 must be set together "
            "(a version pin needs its archive sha256, and the reverse)"
        )
    if config.cpu_benchmark_geekbench_version and not _GEEKBENCH_VERSION_RE.fullmatch(config.cpu_benchmark_geekbench_version):
        raise ConfigError("cpu_benchmark_geekbench_version must look like 7.1.0")
    if config.cpu_benchmark_sha256 and not _SHA256_RE.fullmatch(config.cpu_benchmark_sha256):
        raise ConfigError("cpu_benchmark_sha256 must be 64 lowercase hex characters")
    if any(char in config.controller_ssh_pubkey for char in "\r\n\x00"):
        raise ConfigError(
            "controller_ssh_pubkey must be one authorized_keys line without CR, LF, or NUL"
        )
    if not isinstance(config.ssh_authorized_keys, list):
        raise ConfigError("ssh_authorized_keys must be a JSON array of authorized_keys lines")
    if len(config.ssh_authorized_keys) > MAX_SSH_AUTHORIZED_KEYS:
        raise ConfigError(f"ssh_authorized_keys supports at most {MAX_SSH_AUTHORIZED_KEYS} entries")
    key_identities = set()
    for index, line in enumerate(config.ssh_authorized_keys):
        identity = validate_authorized_key_line(line, field=f"ssh_authorized_keys[{index}]")
        if identity in key_identities:
            raise ConfigError(f"ssh_authorized_keys[{index}] duplicates an earlier public key")
        key_identities.add(identity)
    if not isinstance(config.zswap_compressor, str) or config.zswap_compressor not in {"zstd", "lz4", "lzo-rle"}:
        raise ConfigError("zswap_compressor must be zstd, lz4, or lzo-rle")
    validate_address_pools(config.docker_default_address_pools)
    if config.docker_builder_gc_max_used_gb < 0 or config.docker_builder_gc_reserved_gb < 0:
        raise ConfigError("docker_builder_gc_max_used_gb and docker_builder_gc_reserved_gb must not be negative")
    if config.docker_builder_gc_max_used_gb and (
        config.docker_builder_gc_reserved_gb > config.docker_builder_gc_max_used_gb
    ):
        raise ConfigError(
            "docker_builder_gc_reserved_gb must not exceed docker_builder_gc_max_used_gb "
            "(set docker_builder_gc_max_used_gb to 0 to leave builder.gc unmanaged)"
        )
    if not config.docker_log_driver:
        raise ConfigError("docker_log_driver must not be empty")
    if not _DOCKER_LOG_MAX_SIZE_RE.fullmatch(config.docker_log_max_size):
        raise ConfigError("docker_log_max_size must be a number optionally suffixed b/k/m/g (e.g. '50m')")
    if not config.docker_log_max_file.isdigit() or int(config.docker_log_max_file) < 1:
        raise ConfigError("docker_log_max_file must be a positive integer string (e.g. '3')")
    if not config.fresh_install:
        raise ConfigError("v2 install is restricted to fresh_install=true in this release")
    for name in ("log_dir", "stage2_output"):
        value = getattr(config, name)
        if "\x00" in value:
            raise ConfigError(f"{name} must not contain a NUL character")
        if not value.startswith("/") or value.endswith("/"):
            raise ConfigError(f"{name} must be an absolute path without a trailing slash")
    if "\x00" in config.state_dir:
        raise ConfigError(
            "unsafe_state_path: state_dir must not contain a NUL character"
        )
    if (
        not _SAFE_STATE_DIR_RE.fullmatch(config.state_dir)
        or ".." in config.state_dir
        or config.state_dir.endswith("/")
    ):
        raise ConfigError(
            "unsafe_state_path: state_dir must be an absolute path containing only "
            "[A-Za-z0-9._/-], with no '..' segment and no trailing slash"
        )
    if config.swap_disk_total_gb is not None and (
        not _SIZE_RE.fullmatch(str(config.swap_disk_total_gb))
        or not 1 <= config.swap_disk_total_gb <= 10240
    ):
        raise ConfigError("swap_disk_total_gb must be an integer from 1 to 10240 or null for auto")
    # A /tmp tmpfs lives in RAM, so the upper bound is deliberately far below
    # swap_disk_total_gb's disk-derived 10240: a ceiling larger than any host's
    # RAM would just inherit the unbounded shape this key replaces. 1 GiB is
    # the floor, not 0 -- a zero-size tmpfs is unusable (see DESIGN-GUIDE).
    if config.tmp_size_gib is not None and (
        not _SIZE_RE.fullmatch(str(config.tmp_size_gib))
        or not TMP_SIZE_GIB_MIN <= config.tmp_size_gib <= TMP_SIZE_GIB_MAX
    ):
        raise ConfigError(
            f"tmp_size_gib must be an integer from {TMP_SIZE_GIB_MIN} to "
            f"{TMP_SIZE_GIB_MAX} GiB or null for the derived default"
        )
    # Keep schema 1's usual positive-count contract, but let a benchmarked
    # zero-slot request reach root discovery so an ext4 plan can report the
    # named tail-span refusal. A btrfs root has no config-level swap rule: the
    # plan's own named refusal (swap_policy=on needs a partition slot) is the
    # one place that shape is judged for every root filesystem.
    minimum_swap_partitions = (
        1 if config.schema_version == LEGACY_SCHEMA_VERSION and not config.run_io_benchmark else 0
    )
    if (
        not _SIZE_RE.fullmatch(str(config.swap_partition_count))
        or not minimum_swap_partitions <= config.swap_partition_count <= 64
    ):
        raise ConfigError(
            f"swap_partition_count must be an integer from {minimum_swap_partitions} to 64"
        )
    if not isinstance(config.swap_policy, str) or config.swap_policy not in {"on", "off"}:
        raise ConfigError("swap_policy must be on or off; untouched was removed because a disk plan must own the full layout")
    for name in ("preserve_root_size_gb",):
        value = getattr(config, name)
        if not _SIZE_RE.fullmatch(str(value)) or not 1 <= value <= 10240:
            raise ConfigError(f"{name} must be an integer from 1 to 10240")
    if not isinstance(config.partitioning, dict):
        raise ConfigError("partitioning must be an object")
    try:
        spec = layout_policy.disk_spec(
            config.partitioning,
            schema_version=config.schema_version,
        )
        layout_policy.validate_prereqs(swap_policy=config.swap_policy)
        if config.swap_policy == "on":
            swap_slots = (
                config.swap_partition_count
                if config.swap_disk_total_gb is None
                else min(config.swap_partition_count, config.swap_disk_total_gb)
            )
        else:
            swap_slots = 0
        # GPT numbers include the boot slot and the root partition before the
        # configured data volumes and tail swaps.
        highest_planned_number = 2 + spec.partition_count + swap_slots
        if highest_planned_number > layout_policy.GPT_MAX_PARTITIONS:
            raise layout_policy.LayoutPolicyError(
                f"configured partition plan needs at least partition number {highest_planned_number}, above the GPT "
                f"limit of {layout_policy.GPT_MAX_PARTITIONS}; reduce data volumes or swap slots"
            )
    except layout_policy.LayoutPolicyError as exc:
        raise ConfigError(str(exc)) from exc
    if config.io_benchmark_profile not in IO_BENCHMARK_PROFILES:
        raise ConfigError(
            "io_benchmark_profile must be one of: " + ", ".join(IO_BENCHMARK_PROFILES)
        )
    if not 5 <= config.zswap_pool_percent <= 60:
        raise ConfigError("zswap_pool_percent must be from 5 to 60")
    if not 0 <= config.swap_priority <= 32767:
        raise ConfigError("swap_priority must be from 0 to 32767")
    if not 0 <= config.zswap_accept_threshold_percent <= 100:
        raise ConfigError("zswap_accept_threshold_percent must be from 0 to 100")
    if not 0 <= config.vm_swappiness <= 200:
        raise ConfigError("vm_swappiness must be from 0 to 200")
    if not 1 <= config.ksm_advisor_max_cpu_percent <= 100:
        raise ConfigError("ksm_advisor_max_cpu_percent must be from 1 to 100")
    if config.ksm_target_scan_time_seconds < 1:
        raise ConfigError("ksm_target_scan_time_seconds must be at least 1 second")
    if config.ksm_sleep_millisecs < 1:
        raise ConfigError("ksm_sleep_millisecs must be at least 1 millisecond")
    if not 1 <= config.docker_cleanup_max_age_hours <= 8760:
        raise ConfigError("docker_cleanup_max_age_hours must be from 1 to 8760")
    if not isinstance(config.apt_auto_upgrade_mode, str) or config.apt_auto_upgrade_mode not in {"full", "security-only", "notify-only"}:
        raise ConfigError("apt_auto_upgrade_mode must be full, security-only, or notify-only")
    if not _HHMM_RE.fullmatch(config.reboot_window_time):
        raise ConfigError("reboot_window_time must be 24h HH:MM (e.g. '03:00')")
    if bool(config.telegram_bot_token) != bool(config.telegram_chat_id):
        raise ConfigError("telegram_bot_token and telegram_chat_id must be supplied together")
    if config.mattermost_webhook_url:
        try:
            validate_webhook_url(config.mattermost_webhook_url)
        except NotifyConfigError as exc:
            raise ConfigError(str(exc)) from None
    try:
        validate_host_label(config.notify_host_label)
    except NotifyConfigError as exc:
        raise ConfigError(str(exc)) from None
    try:
        resolve_notify_backend(config)
    except NotifyConfigError as exc:
        raise ConfigError(str(exc)) from None
    if not isinstance(config.credential_mode, str) or config.credential_mode not in {"root-storage", "systemd"}:
        raise ConfigError("credential_mode must be root-storage or systemd")
    if (
        not isinstance(config.cloud_init_cleanup_mode, str)
        or config.cloud_init_cleanup_mode not in CLOUD_INIT_CLEANUP_MODES
    ):
        raise ConfigError(
            "cloud_init_cleanup_mode must be one of: "
            + ", ".join(CLOUD_INIT_CLEANUP_MODES)
        )
    if config.credential_mode == "root-storage" and not (config.state_dir.startswith("/var/lib/") or config.state_dir == "/var/lib/vbpub/bootstrap"):
        raise ConfigError("credential_mode=root-storage requires state_dir under /var/lib")


def resolve_notify_backend(config: "Config") -> str:
    """The backend actually used: explicit notify_backend, else inferred."""
    return effective_backend(
        config.notify_backend,
        has_telegram=bool(config.telegram_bot_token and config.telegram_chat_id),
        has_mattermost=bool(config.mattermost_webhook_url),
    )


def require_notify_credentials(config: "Config") -> None:
    """Initial-install check: an explicit backend must carry its credentials.

    Not part of validate_config(): the stage-two config is re-validated with
    credentials deliberately stripped (they arrive via credential files).
    """
    backend = resolve_notify_backend(config)
    if backend == "mattermost" and not config.mattermost_webhook_url:
        raise ConfigError("notify_backend=mattermost requires mattermost_webhook_url")
    if backend == "telegram" and not (config.telegram_bot_token and config.telegram_chat_id):
        raise ConfigError("notify_backend=telegram requires telegram_bot_token and telegram_chat_id")


def drop_removed_keys(data: dict[str, Any]) -> dict[str, Any]:
    """Drop known-removed config keys, warning once per process per key.

    An old saved config may still carry them; they are ignored, not an error
    (unlike a genuinely unknown key, which operator-supplied config rejects).
    """
    removed = sorted(key for key in data if key in REMOVED_KEYS)
    for key in removed:
        if key not in _WARNED_REMOVED_KEYS:
            _WARNED_REMOVED_KEYS.add(key)
            _LOG.warning("ignoring removed configuration key %s: %s", key, REMOVED_KEYS[key])
    return {key: value for key, value in data.items() if key not in REMOVED_KEYS}


def load_config(path: str | None = None, raw_json: str | None = None) -> Config:
    if bool(path) == bool(raw_json):
        raise ConfigError("supply exactly one of --config FILE or --config-json JSON")
    if path is not None and "\x00" in path:
        raise ConfigError("configuration path must not contain a NUL character")
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8") if path else raw_json or "")
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read configuration as JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("configuration root must be a JSON object")
    _reject_obsolete({str(key).upper() for key in data})
    data = drop_removed_keys(data)
    data = _normalize_config_aliases(data)
    allowed = {item.name for item in fields(Config)}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ConfigError(f"unknown configuration key(s): {', '.join(unknown)}")
    config = Config(**data)
    validate_config(config)
    return config


def persisted_config_data(saved: dict[str, Any]) -> dict[str, Any]:
    """Config dict from persisted state.json, tolerant of unknown keys.

    state.json may have been written by an older or newer field set; resuming
    must not abort on that (forward/backward compatibility). Unknown keys are
    dropped with ONE warning naming them (names only, never values). Credential
    keys are always dropped: they arrive through credential files. Operator
    supplied config still goes through the strict ``load_config``.
    """
    saved = _normalize_config_aliases(drop_removed_keys(saved))
    allowed = {item.name for item in fields(Config)}
    secret = {"telegram_bot_token", "telegram_chat_id", "mattermost_webhook_url"}
    unknown = sorted(str(key) for key in saved if key not in allowed)
    # bootstrap._stage2_config and Installer.resume both filter the same state
    # in one stage2 process: warn once per process for each distinct key name.
    fresh = [key for key in unknown if key not in _WARNED_UNKNOWN_KEYS]
    if fresh:
        _WARNED_UNKNOWN_KEYS.update(fresh)
        _LOG.warning(
            "ignoring unknown key(s) in the saved state configuration: %s",
            ", ".join(fresh),
        )
    return {key: value for key, value in saved.items() if key in allowed and key not in secret}


def _normalize_config_aliases(data: dict[str, Any]) -> dict[str, Any]:
    """Translate the old misleading swap_file_count spelling on input/state."""
    normalized = dict(data)
    has_legacy = "swap_file_count" in normalized
    legacy = normalized.pop("swap_file_count", None)
    if has_legacy:
        if "swap_partition_count" in normalized:
            if normalized["swap_partition_count"] != legacy:
                raise ConfigError("swap_file_count and swap_partition_count conflict")
            # Equal duplicate spellings are harmless; the explicit canonical
            # spelling remains authoritative.
        else:
            normalized["swap_partition_count"] = legacy
    return normalized


def save_config(path: str, config: Config, *, overwrite: bool = False) -> None:
    """Atomically write a validated install configuration with mode 0600."""
    validate_config(config)
    if "\x00" in path:
        raise ConfigError("configuration output path must not contain a NUL character")
    destination = Path(path).expanduser()
    if destination.is_symlink():
        raise ConfigError(f"refusing to write configuration through a symlink: {destination}")
    if destination.exists() and not destination.is_file():
        raise ConfigError(f"configuration output is not a regular file: {destination}")
    if destination.exists() and not overwrite:
        raise ConfigError(f"configuration already exists: {destination}")
    if not destination.parent.is_dir():
        raise ConfigError(f"configuration output directory does not exist: {destination.parent}")

    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            delete=False,
        ) as handle:
            temporary = handle.name
            os.fchmod(handle.fileno(), 0o600)
            handle.write(json.dumps(asdict(config), indent=2, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

        if overwrite:
            os.replace(temporary, destination)
            temporary = None
        else:
            # link() is an atomic no-clobber commit on the same filesystem.
            os.link(temporary, destination)
            os.unlink(temporary)
            temporary = None
    except FileExistsError as exc:
        raise ConfigError(f"configuration appeared while writing: {destination}") from exc
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
