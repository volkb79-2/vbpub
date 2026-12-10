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
from dr_state import ids
from dr_state.core import Completed, Context, _esp_uuid, execute
from dr_state.errors import Refused
from dr_state.paths import Paths
from dr_state.storage import KernelPair, Stored

SHIM = b"shim-bytes\n"
GRUB_SIGNED = b"grub-signed-bytes\n"
ROOT_UUID = "11111111-2222-3333-4444-555555555555"
ESP_UUID = "0080-0500"

SHIM_SOURCE = "/usr/lib/shim/shimx64.efi.signed"
GRUB_SIGNED_SOURCE = "/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed"
DELEGATOR_PATH = "/boot/efi/EFI/debian/grub.cfg"

DELEGATOR = (
    f"search --no-floppy --fs-uuid --set=root {ESP_UUID}\n"
    "configfile /EFI/dr/grub.cfg\n"
)


class _UnusedStorage(_support.StorageTestDouble):
    """``install-grub`` reads no state; naming that is clearer than a mock."""

    def __init__(self, paths: Paths) -> None:
        self.paths = paths


class _InstallerStorage(_support.StorageTestDouble):
    """One bootable initial state, so the installer command sequence can publish a menu."""

    def __init__(self, state: ids.StateId, paths: Paths) -> None:
        self.state = state
        self.paths = paths

    def list(self) -> list[Stored]:
        return [Stored(self.state.name, None, None)]

    def running(self) -> str | None:
        return self.state.name

    def kernels(self, state: str) -> list[KernelPair]:
        if state != self.state.name:
            return []
        return [
            KernelPair(
                "6.12.0",
                Path("/boot/vmlinuz-6.12.0"),
                Path("/boot/initrd.img-6.12.0"),
                "/boot/vmlinuz-6.12.0",
                "/boot/initrd.img-6.12.0",
            )
        ]

    def locator(self, state: ids.StateId) -> str:
        _ = state
        return ROOT_UUID

    def root_args(self, state: ids.StateId) -> str:
        return f"root=UUID={ROOT_UUID} rootflags=subvol={state.name}"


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
        self.shim_source = self.paths.absolute(SHIM_SOURCE)
        self.grub_source = self.paths.absolute(GRUB_SIGNED_SOURCE)
        self.delegator = self.paths.absolute(DELEGATOR_PATH)

    # --- fixtures ---------------------------------------------------------------
    def add_signed_source_files(self) -> None:
        for source, payload in (
            (self.shim_source, SHIM),
            (self.grub_source, GRUB_SIGNED),
        ):
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(payload)

    def add_signed_sources(self) -> None:
        self.add_signed_source_files()
        self.record_chain("signed-shim")

    def record_chain(self, value: str) -> None:
        """The install-time fact ``install-btrfs.sh`` writes; it decides the chain."""

        self.paths.boot_chain_record.parent.mkdir(parents=True, exist_ok=True)
        self.paths.boot_chain_record.write_text(value + "\n", encoding="ascii")

    def destinations(self) -> list[tuple[Path, bytes]]:
        esp = self.paths.esp
        return [
            (esp / "EFI" / "BOOT" / "BOOTX64.EFI", SHIM),
            (esp / "EFI" / "BOOT" / "grubx64.efi", GRUB_SIGNED),
            (esp / "EFI" / "debian" / "shimx64.efi", SHIM),
            (esp / "EFI" / "debian" / "grubx64.efi", GRUB_SIGNED),
        ]

    def grub_mkimage_calls(self) -> list[list[str]]:
        return [call for call in self.runner.calls if call[0] == "grub-mkimage"]

    def install(self) -> int:
        return execute(
            Context(
                paths=self.paths,
                storage=_UnusedStorage(self.paths),
                runner=self.runner,
                clock=lambda: datetime(2026, 12, 5, tzinfo=UTC),
                env={},
                stdout=io.StringIO(),
                stderr=io.StringIO(),
            ),
            ("install-grub",),
        )

    def installer_context(self) -> Context:
        initial = ids.make(1, datetime(2026, 12, 5, tzinfo=UTC), "install")
        if initial is None:
            raise AssertionError("invalid initial state")
        (self.paths.top / initial.name).mkdir(parents=True)
        return Context(
            paths=self.paths,
            storage=_InstallerStorage(initial, self.paths),
            runner=self.runner,
            clock=lambda: datetime(2026, 12, 5, tzinfo=UTC),
            env={},
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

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
        for destination, payload in self.destinations():
            self.assertTrue(
                destination.is_file(),
                f"the signed chain did not write {destination}",
            )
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
        self.assertTrue(
            self.delegator.is_file(),
            f"the signed chain did not write {self.delegator}; the signed GRUB "
            "image's embedded prefix is /EFI/debian, so that stub is what it reads",
        )
        self.assertEqual(self.delegator.read_text(encoding="utf-8"), DELEGATOR)
        self.assertEqual(stat.S_IMODE(os.lstat(self.delegator).st_mode), 0o644)
        # The delegator is not the menu: install-grub must leave EFI/dr/grub.cfg to
        # gen-menu, which owns it and checks its marker on every publish.
        self.assertFalse(
            self.paths.esp_grub_cfg.exists(),
            "install-grub must not write the menu; gen-menu owns it",
        )

    def test_canonical_esp_uuid_is_written_and_gen_menu_accepts_delegator(
        self,
    ) -> None:
        self.add_signed_sources()
        context = self.installer_context()

        # install-btrfs writes this stub before it invokes the production dr-state
        # commands below; that is the signed chain's real first-install order.
        self.delegator.parent.mkdir(parents=True, exist_ok=True)
        self.delegator.write_text(DELEGATOR, encoding="utf-8")

        self.assertEqual(execute(context, ("install-grub",)), 0)
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        self.assertTrue(
            self.paths.esp_grub_cfg.is_file(),
            "successful gen-menu must leave the target named by the delegator",
        )
        self.assertEqual(self.delegator.read_text(encoding="utf-8"), DELEGATOR)

    def test_real_vfat_esp_uuid_round_trip_matches_installer_and_menu_guard(
        self,
    ) -> None:
        self.add_signed_sources()
        context = self.installer_context()

        # blkid reports the ESP's vfat UUID in 4-4 form. Include the observed
        # digits-only value and alphabetic values in both cases so this also
        # witnesses the validator's case-insensitive contract.
        for esp_uuid in ("0080-0500", "00AF-05B0", "00af-05b0"):
            with self.subTest(esp_uuid=esp_uuid):
                self.paths.fstab.write_text(
                    f"UUID={ROOT_UUID} / btrfs defaults,noatime 0 0\n"
                    f"UUID={esp_uuid} /boot/efi vfat umask=0077 0 1\n",
                    encoding="ascii",
                )
                self.assertEqual(_esp_uuid(self.paths), esp_uuid)

                self.assertEqual(execute(context, ("install-grub",)), 0)
                expected_delegator = (
                    f"search --no-floppy --fs-uuid --set=root {esp_uuid}\n"
                    "configfile /EFI/dr/grub.cfg\n"
                )
                self.assertEqual(
                    self.delegator.read_text(encoding="utf-8"),
                    expected_delegator,
                )
                self.assertEqual(execute(context, ("gen-menu",)), 0)
                self.assertTrue(self.paths.esp_grub_cfg.is_file())

    def test_esp_uuid_refuses_ext_filesystem_uuid_shape(self) -> None:
        self.paths.fstab.write_text(
            f"UUID={ROOT_UUID} / btrfs defaults,noatime 0 0\n"
            "UUID=66666666-7777-8888-9999-aaaaaaaaaaaa "
            "/boot/efi vfat umask=0077 0 1\n",
            encoding="ascii",
        )

        with self.assertRaises(Refused):
            _esp_uuid(self.paths)

    def test_signed_install_refuses_noncanonical_esp_uuid_token(self) -> None:
        self.add_signed_sources()
        self.paths.fstab.write_text(
            f"UUID={ROOT_UUID} / btrfs defaults,noatime 0 0\n"
            "UUID=0080-0500;set\\040root=(hd1,gpt2) "
            "/boot/efi vfat umask=0077 0 1\n",
            encoding="ascii",
        )

        with self.assertRaises(Refused) as refused:
            self.install()

        message = str(refused.exception)
        self.assertIn(str(self.paths.fstab), message)
        self.assertIn("line 2", message)
        self.assertIn("malformed ESP UUID", message)
        self.assertFalse(self.delegator.exists())

    def test_signed_install_refuses_whitespace_split_esp_uuid_token(self) -> None:
        self.add_signed_sources()
        self.paths.fstab.write_text(
            f"UUID={ROOT_UUID} / btrfs defaults,noatime 0 0\n"
            "UUID=0080-0500;set root=(hd1,gpt2) "
            "/boot/efi vfat umask=0077 0 1\n",
            encoding="ascii",
        )

        with self.assertRaises(Refused) as refused:
            self.install()

        message = str(refused.exception)
        self.assertIn(str(self.paths.fstab), message)
        self.assertIn("line 2", message)
        self.assertIn("malformed ESP UUID", message)
        self.assertFalse(self.delegator.exists())

    def test_gen_menu_refuses_delegator_with_inserted_set_root(self) -> None:
        self.add_signed_sources()
        context = self.installer_context()
        self.delegator.parent.mkdir(parents=True, exist_ok=True)
        self.delegator.write_text(DELEGATOR, encoding="utf-8")

        self.assertEqual(execute(context, ("install-grub",)), 0)
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        self.delegator.write_text(
            f"search --no-floppy --fs-uuid --set=root {ESP_UUID}\n"
            "set root=(hd1,gpt2)\n"
            "configfile /EFI/dr/grub.cfg\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(Refused, "extra line"):
            execute(context, ("gen-menu",))

    def test_gen_menu_refuses_delegator_with_extra_unrelated_line(self) -> None:
        self.add_signed_sources()
        context = self.installer_context()
        self.delegator.parent.mkdir(parents=True, exist_ok=True)
        self.delegator.write_text(DELEGATOR, encoding="utf-8")

        self.assertEqual(execute(context, ("install-grub",)), 0)
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        self.delegator.write_text(
            DELEGATOR + "echo unexpected\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(Refused, "extra line"):
            execute(context, ("gen-menu",))

    def test_gen_menu_refuses_delegator_with_wrong_esp_uuid(self) -> None:
        self.add_signed_sources()
        context = self.installer_context()
        self.delegator.parent.mkdir(parents=True, exist_ok=True)
        self.delegator.write_text(DELEGATOR, encoding="utf-8")

        self.assertEqual(execute(context, ("install-grub",)), 0)
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        self.delegator.write_text(
            DELEGATOR.replace(ESP_UUID, "aaaa-bbbb"),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(Refused, "wrong UUID"):
            execute(context, ("gen-menu",))

    def test_gen_menu_refuses_missing_noncanonical_delegator_target(self) -> None:
        self.add_signed_sources()
        context = self.installer_context()
        self.delegator.parent.mkdir(parents=True, exist_ok=True)
        self.delegator.write_text(DELEGATOR, encoding="utf-8")

        self.assertEqual(execute(context, ("install-grub",)), 0)
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        self.assertTrue(self.paths.esp_grub_cfg.is_file())

        self.delegator.write_text(
            f"search --no-floppy --fs-uuid --set=root {ESP_UUID}\n"
            "configfile /EFI/dr-alt/grub.cfg\n",
            encoding="utf-8",
        )
        with self.assertRaises(Refused) as refused:
            execute(context, ("gen-menu",))

        self.assertIn(str(self.delegator), str(refused.exception))
        self.assertIn("wrong target", str(refused.exception))
        self.assertIn("/EFI/dr-alt/grub.cfg", str(refused.exception))

    def test_gen_menu_refuses_existing_noncanonical_delegator_target(self) -> None:
        self.add_signed_sources()
        context = self.installer_context()
        self.delegator.parent.mkdir(parents=True, exist_ok=True)
        self.delegator.write_text(DELEGATOR, encoding="utf-8")

        self.assertEqual(execute(context, ("install-grub",)), 0)
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        alternate_menu = self.paths.esp / "EFI" / "dr-alt" / "grub.cfg"
        alternate_menu.parent.mkdir(parents=True, exist_ok=True)
        alternate_menu.write_text("set timeout=1\n", encoding="utf-8")
        self.delegator.write_text(
            f"search --no-floppy --fs-uuid --set=root {ESP_UUID}\n"
            "configfile /EFI/dr-alt/grub.cfg\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(Refused, "wrong target"):
            execute(context, ("gen-menu",))

    def test_the_signed_chain_keeps_the_marker_and_the_format(self) -> None:
        self.add_signed_sources()
        self.assertEqual(self.install(), 0)
        self.assertEqual(self.paths.esp_marker.read_text(encoding="utf-8"), "grub\n")
        self.assertEqual(
            self.paths.esp_format_file.read_text(encoding="utf-8"), "1\n"
        )

    def test_signed_install_removes_the_efi_boot_grub_cfg_shadow(self) -> None:
        self.add_signed_sources()
        shadow = self.paths.esp_boot_second_stage.parent / "grub.cfg"
        shadow.parent.mkdir(parents=True)
        shadow.write_text("old standalone GRUB config\n", encoding="utf-8")

        self.assertEqual(self.install(), 0)
        self.assertFalse(
            shadow.exists(),
            "the signed fallback GRUB must not see a stale EFI/BOOT/grub.cfg first",
        )

    def test_signed_install_refuses_a_nonregular_efi_boot_grub_cfg_shadow(self) -> None:
        self.add_signed_sources()
        shadow = self.paths.esp_boot_second_stage.parent / "grub.cfg"
        shadow.mkdir(parents=True)

        with self.assertRaisesRegex(Refused, r"EFI/BOOT/grub\.cfg.*regular file"):
            self.install()
        self.assertTrue(shadow.is_dir(), "the nonregular shadow path was changed")
        self.assertFalse(self.paths.esp_shim.exists())

    def test_previous_install_delegator_with_removed_menu_is_repaired(self) -> None:
        self.add_signed_sources()
        context = self.installer_context()

        # Complete one installer run, then model the prior install's menu being
        # removed while its delegator remains on the ESP.
        self.delegator.parent.mkdir(parents=True, exist_ok=True)
        self.delegator.write_text(DELEGATOR, encoding="utf-8")
        self.assertEqual(execute(context, ("install-grub",)), 0)
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        self.assertTrue(self.delegator.is_file())
        self.assertTrue(self.paths.esp_grub_cfg.is_file())
        self.paths.esp_grub_cfg.unlink()

        self.assertEqual(execute(context, ("install-grub",)), 0)
        self.assertFalse(
            self.paths.esp_grub_cfg.exists(),
            "install-grub must leave menu generation to gen-menu",
        )
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        self.assertTrue(
            self.paths.esp_grub_cfg.is_file(),
            "gen-menu did not restore the missing menu for the existing delegator",
        )
        self.assertEqual(self.delegator.read_text(encoding="utf-8"), DELEGATOR)

    # --- the unsigned fallback ---------------------------------------------------
    def test_without_the_signed_sources_grub_mkimage_keeps_an_absolute_prefix(
        self,
    ) -> None:
        self.assertEqual(self.install(), 0)
        calls = self.grub_mkimage_calls()
        self.assertEqual(len(calls), 1, "the unsigned install must build one image")
        argv = calls[0]
        prefix_index = argv.index("-p")
        self.assertEqual(
            argv[prefix_index + 1],
            "/EFI/dr",
            "the unsigned image's prefix must be the absolute /EFI/dr",
        )
        self.assertNotIn(
            "(,gpt1)",
            " ".join(argv),
            "the image prefix must not name a partition by number: that is only "
            "correct on the disk the image was written for",
        )
        self.assertFalse(
            self.delegator.exists(),
            "the unsigned chain must not write the signed chain's delegator",
        )

    def test_one_signed_source_without_the_other_is_refused_by_name(self) -> None:
        self.record_chain("signed-shim")
        self.shim_source.parent.mkdir(parents=True, exist_ok=True)
        self.shim_source.write_bytes(SHIM)
        with self.assertRaisesRegex(Refused, GRUB_SIGNED_SOURCE):
            self.install()
        self.assertEqual(self.grub_mkimage_calls(), [])
        self.assertFalse(self.paths.esp_marker.exists())

    def test_a_malformed_chain_record_is_refused_by_name(self) -> None:
        self.record_chain("signed")
        with self.assertRaisesRegex(Refused, "signed-shim"):
            self.install()
        self.assertEqual(self.grub_mkimage_calls(), [])

    def test_chain_record_must_be_one_exact_token_on_one_line(self) -> None:
        for malformed in (
            b"signed-\nshim\n",
            b"signed-shim\n\n",
            b" os\n",
            b"os\t\n",
        ):
            with self.subTest(record=malformed):
                self.paths.boot_chain_record.write_bytes(malformed)
                with self.assertRaisesRegex(Refused, "boot chain record"):
                    self.install()
                self.assertEqual(self.grub_mkimage_calls(), [])

    def test_missing_record_with_signed_stages_on_the_esp_is_refused(self) -> None:
        self.add_signed_sources()
        self.assertEqual(self.install(), 0)
        self.paths.boot_chain_record.unlink()

        with self.assertRaisesRegex(Refused, "record .*missing"):
            self.install()
        self.assertEqual(
            self.grub_mkimage_calls(),
            [],
            "a missing record must not replace the signed stages with an unsigned image",
        )

    def test_missing_record_refusal_names_partial_signed_esp_evidence(self) -> None:
        self.paths.esp_debian_shim.parent.mkdir(parents=True, exist_ok=True)
        self.paths.esp_debian_shim.write_bytes(SHIM)

        with self.assertRaises(Refused) as refused:
            self.install()

        message = str(refused.exception)
        self.assertIn(f"esp_debian_shim={self.paths.esp_debian_shim}", message)
        self.assertFalse(
            self.paths.boot_chain_record.exists(),
            "incomplete evidence must not be used to guess and restore the chain record",
        )
        self.assertEqual(
            self.grub_mkimage_calls(),
            [],
            "partial signed evidence must not select the unsigned chain",
        )

    def test_an_os_record_stays_unsigned_after_signed_sources_appear(self) -> None:
        self.record_chain("os")
        self.add_signed_source_files()

        self.assertEqual(self.install(), 0)
        self.assertEqual(len(self.grub_mkimage_calls()), 1)
        self.assertFalse(self.delegator.exists())

    def test_a_signed_record_without_its_sources_is_never_downgraded(self) -> None:
        """The record is a fact: losing the files must be loud, not a silent unsigned image."""

        self.record_chain("signed-shim")
        with self.assertRaisesRegex(Refused, SHIM_SOURCE):
            self.install()
        self.assertEqual(
            self.grub_mkimage_calls(),
            [],
            "a target recorded as signed must never be downgraded to an unsigned image",
        )


if __name__ == "__main__":
    unittest.main()
