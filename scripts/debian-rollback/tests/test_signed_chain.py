"""The Secure Boot chain: byte copies of Debian's signed stages, or the unsigned image.

A Secure Boot firmware starts neither a ``grub-mkimage`` image nor anything else it
was not given a signature for. So ``install-grub`` writes, in the signed case, the
two bytes Debian signed — shim as the first stage and its GRUB as the second — into
the ESP, and never runs ``grub-mkimage`` at all. The layout is Debian's own
(``EFI/debian``) beside the path a firmware falls back to (``EFI/BOOT``), and
``EFI/debian/grub.cfg`` is the two-line stub that hands over to the menu ``dr-state``
owns, because the signed GRUB image carries ``/EFI/debian`` as its embedded prefix.

The unsigned case changes by exactly one token: the image's prefix is ``/EFI/dr``.
``(,gpt1)`` named a partition by number, which is only correct for the disk the image
was written on.
"""

from __future__ import annotations

import io
import os
import stat
import unittest
from datetime import UTC, datetime
from pathlib import Path

import _support
from dr_state.core import Completed, Context, execute
from dr_state.errors import Refused

SHIM = b"shim-bytes\n"
GRUB_SIGNED = b"grub-signed-bytes\n"
ROOT_UUID = "11111111-2222-3333-4444-555555555555"
ESP_UUID = "66666666-7777-8888-9999-aaaaaaaaaaaa"

DELEGATOR = (
    f"search --no-floppy --fs-uuid --set=root {ESP_UUID}\n"
    "configfile /EFI/dr/grub.cfg\n"
)


class _UnusedStorage:
    """``install-grub`` reads no state; naming that is clearer than a mock."""


class RecordingRunner:
    """Answers every program and records exactly the argv it was asked for."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def run(self, argv: list[str], *, input: str | None = None) -> Completed:
        _ = input
        self.calls.append(list(argv))
        return Completed(0, "", "")


class SignedChainTest(_support.TemporaryRootTest):
    def setUp(self) -> None:
        super().setUp()
        self.paths.esp.mkdir(parents=True)
        self.paths.fstab.parent.mkdir(parents=True)
        self.paths.fstab.write_text(
            f"UUID={ROOT_UUID} / btrfs defaults,noatime 0 0\n"
            f"UUID={ESP_UUID} /boot/efi vfat umask=0077 0 1\n",
            encoding="ascii",
        )
        self.runner = RecordingRunner()

    # --- fixtures ---------------------------------------------------------------
    def add_signed_sources(self) -> None:
        for source, payload in (
            (self.paths.shim_efi_source, SHIM),
            (self.paths.grub_signed_source, GRUB_SIGNED),
        ):
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(payload)

    def write_chain_record(self, value: str) -> None:
        record = self.paths.absolute("/etc/dr-boot-chain")
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(value, encoding="ascii")

    def context(self) -> Context:
        return Context(
            paths=self.paths,
            storage=_UnusedStorage(),
            runner=self.runner,
            clock=lambda: datetime(2026, 12, 5, tzinfo=UTC),
            env={},
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    def destinations(self) -> list[Path]:
        return [
            self.paths.esp / "EFI" / "BOOT" / "BOOTX64.EFI",
            self.paths.esp / "EFI" / "BOOT" / "grubx64.efi",
            self.paths.esp / "EFI" / "debian" / "shimx64.efi",
            self.paths.esp / "EFI" / "debian" / "grubx64.efi",
        ]

    def grub_mkimage_calls(self) -> list[list[str]]:
        return [call for call in self.runner.calls if call[0] == "grub-mkimage"]

    def install(self) -> int:
        return execute(self.context(), ("install-grub",))

    # --- the signed chain -------------------------------------------------------
    def test_the_signed_chain_copies_debian_stages_and_never_compiles_an_image(
        self,
    ) -> None:
        self.add_signed_sources()
        self.assertEqual(self.install(), 0)
        self.assertEqual(
            self.grub_mkimage_calls(),
            [],
            "the signed chain must not run grub-mkimage: a Secure Boot firmware "
            "cannot start an unsigned image",
        )
        for destination, payload in (
            (self.destinations()[0], SHIM),
            (self.destinations()[1], GRUB_SIGNED),
            (self.destinations()[2], SHIM),
            (self.destinations()[3], GRUB_SIGNED),
        ):
            self.assertTrue(destination.is_file(), f"{destination} was not written")
            self.assertEqual(
                destination.read_bytes(),
                payload,
                f"{destination} is not a byte copy of its signed source",
            )
            self.assertEqual(
                stat.S_IMODE(os.lstat(destination).st_mode),
                0o644,
                f"{destination} is not mode 0644",
            )

    def test_the_signed_chain_writes_the_delegator_stub_for_the_dr_menu(self) -> None:
        self.add_signed_sources()
        self.assertEqual(self.install(), 0)
        delegator = self.paths.esp_delegator_cfg
        self.assertEqual(delegator.read_text(encoding="utf-8"), DELEGATOR)
        self.assertEqual(stat.S_IMODE(os.lstat(delegator).st_mode), 0o644)
        # The delegator is not the menu: install-grub must leave EFI/dr/grub.cfg to
        # gen-menu, which owns it and checks its marker on every publish.
        self.assertFalse(
            self.paths.esp_grub_cfg.exists(),
            "install-grub must not write the menu; gen-menu owns it",
        )

    def test_the_signed_chain_keeps_the_marker_and_the_format(self) -> None:
        self.add_signed_sources()
        self.assertEqual(self.install(), 0)
        self.assertEqual(self.paths.esp_marker.read_text(encoding="utf-8"), "grub\n")
        self.assertEqual(
            self.paths.esp_format_file.read_text(encoding="utf-8"), "1\n"
        )

    # --- the unsigned fallback ---------------------------------------------------
    def test_without_the_signed_sources_grub_mkimage_keeps_an_absolute_prefix(
        self,
    ) -> None:
        self.assertEqual(self.install(), 0)
        calls = self.grub_mkimage_calls()
        self.assertEqual(len(calls), 1, "the unsigned install must build one image")
        argv = calls[0]
        prefix_index = argv.index("-p")
        self.assertEqual(argv[prefix_index + 1], "/EFI/dr")
        self.assertNotIn(
            "(,gpt1)",
            " ".join(argv),
            "the image prefix must not name a partition by number: that is only "
            "correct on the disk the image was written for",
        )
        self.assertFalse(
            self.paths.esp_delegator_cfg.exists(),
            "the unsigned chain must not write the signed chain's delegator",
        )

    def test_one_signed_source_without_the_other_is_refused_by_name(self) -> None:
        shim = self.paths.shim_efi_source
        shim.parent.mkdir(parents=True, exist_ok=True)
        shim.write_bytes(SHIM)
        with self.assertRaisesRegex(
            Refused, "usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed"
        ):
            self.install()
        self.assertEqual(self.grub_mkimage_calls(), [])
        self.assertFalse(self.paths.esp_marker.exists())


if __name__ == "__main__":
    unittest.main()
