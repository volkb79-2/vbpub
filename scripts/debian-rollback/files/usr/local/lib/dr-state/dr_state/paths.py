"""Resolve every absolute runtime path beneath one optional sysroot."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass(frozen=True, slots=True)
class Paths:
    """The complete path vocabulary for a dr-state invocation."""

    sysroot: Path
    control_root: Path | None = None

    def __post_init__(self) -> None:
        root = Path(self.sysroot)
        if not root.is_absolute():
            raise ValueError("sysroot must be an absolute path")
        object.__setattr__(self, "sysroot", root)
        if self.control_root is not None:
            control = Path(self.control_root)
            if not control.is_absolute():
                raise ValueError("control directory must be an absolute path")
            object.__setattr__(self, "control_root", control)

    @classmethod
    def from_sysroot(cls, value: str | Path | None = None) -> Paths:
        """Build paths for an optional command-line sysroot."""

        return cls(Path("/") if value is None else Path(value))

    def absolute(self, path: str | PurePosixPath) -> Path:
        """Place a namespaced absolute path under this sysroot."""

        requested = PurePosixPath(path)
        if not requested.is_absolute():
            raise ValueError(f"runtime path is not absolute: {path!s}")
        if ".." in requested.parts:
            raise ValueError(f"runtime path escapes the sysroot: {path!s}")
        return self.sysroot.joinpath(*requested.parts[1:])

    @property
    def top(self) -> Path:
        return self.absolute("/.top")

    @property
    def control_dir(self) -> Path:
        return self.control_root if self.control_root is not None else self.top / ".dr-state"

    def with_control_dir(self, control_dir: Path) -> Paths:
        """Return the same sysroot with the selected storage control directory."""

        return Paths(self.sysroot, Path(control_dir))

    @property
    def metadata_dir(self) -> Path:
        return self.control_dir / "metadata"

    @property
    def cache_dir(self) -> Path:
        return self.control_dir / "cache"

    @property
    def counter_file(self) -> Path:
        return self.control_dir / "last-sequence"

    @property
    def control_format_file(self) -> Path:
        return self.control_dir / "format"

    @property
    def esp(self) -> Path:
        return self.absolute("/boot/efi")

    @property
    def esp_dir(self) -> Path:
        return self.esp / "EFI" / "dr"

    @property
    def esp_format_file(self) -> Path:
        return self.esp_dir / "format"

    @property
    def esp_marker(self) -> Path:
        return self.esp_dir / "bootloader"

    @property
    def esp_kernel_dir(self) -> Path:
        return self.esp_dir / "kernels"

    @property
    def esp_grub_cfg(self) -> Path:
        return self.esp_dir / "grub.cfg"

    @property
    def esp_grubenv(self) -> Path:
        return self.esp_dir / "grubenv"

    @property
    def esp_shim(self) -> Path:
        """The user-visible first stage: the path a firmware falls back to."""

        return self.esp / "EFI" / "BOOT" / "BOOTX64.EFI"

    @property
    def esp_boot_second_stage(self) -> Path:
        """The second stage shim loads from its own directory (``grubx64.efi``)."""

        return self.esp / "EFI" / "BOOT" / "grubx64.efi"

    @property
    def esp_debian_dir(self) -> Path:
        """Debian's own ESP layout, which the signed GRUB's embedded prefix reads."""

        return self.esp / "EFI" / "debian"

    @property
    def esp_zbm_dir(self) -> Path:
        """ZFSBootMenu's primary ESP directory."""

        return self.esp / "EFI" / "ZBM"

    @property
    def esp_zbm_efi(self) -> Path:
        return self.esp_zbm_dir / "zfsbootmenu.EFI"

    @property
    def esp_zbm_backup(self) -> Path:
        return self.esp_zbm_dir / "zfsbootmenu.EFI.bak"

    @property
    def zbm_efi_source(self) -> Path:
        """The versioned, installer-verified ZBM artifact staged on the target."""

        return self.absolute(
            "/usr/local/share/debian-rollback/"
            "zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI"
        )

    @property
    def esp_debian_shim(self) -> Path:
        return self.esp_debian_dir / "shimx64.efi"

    @property
    def esp_debian_second_stage(self) -> Path:
        return self.esp_debian_dir / "grubx64.efi"

    @property
    def esp_delegator_cfg(self) -> Path:
        """The stub the signed GRUB reads (its embedded prefix is ``/EFI/debian``).

        It is deliberately NOT ``esp_grub_cfg``: the menu dr-state owns and
        regenerates lives at ``EFI/dr/grub.cfg``, and ``_publish`` refuses to
        overwrite a file at that path whose first line is not its own marker.
        """

        return self.esp_debian_dir / "grub.cfg"

    @property
    def boot_chain_record(self) -> Path:
        return self.absolute("/etc/dr-boot-chain")

    @property
    def shim_efi_source(self) -> Path:
        """Debian's signed shim, as installed by ``shim-signed``."""

        return self.absolute("/usr/lib/shim/shimx64.efi.signed")

    @property
    def grub_signed_source(self) -> Path:
        """Debian's signed GRUB second stage, as installed by ``grub-efi-amd64-signed``."""

        return self.absolute(
            "/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed"
        )

    @property
    def loader_dir(self) -> Path:
        return self.esp / "loader"

    @property
    def loader_conf(self) -> Path:
        return self.loader_dir / "loader.conf"

    @property
    def entry_dir(self) -> Path:
        return self.loader_dir / "entries"

    @property
    def lock_file(self) -> Path:
        return self.absolute("/run/dr-state.lock")

    @property
    def os_release(self) -> Path:
        return self.absolute("/etc/os-release")

    @property
    def fstab(self) -> Path:
        return self.absolute("/etc/fstab")

    @property
    def proc_cmdline(self) -> Path:
        return self.absolute("/proc/cmdline")

    @property
    def proc_osrelease(self) -> Path:
        return self.absolute("/proc/sys/kernel/osrelease")

    @property
    def efivars_dir(self) -> Path:
        return self.absolute("/sys/firmware/efi/efivars")
