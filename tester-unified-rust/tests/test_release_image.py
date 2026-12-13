"""Release-image contract for the registered tester-unified-rust project."""
from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release_image.py"
BASE_DIGEST = "sha256:940c7f7ab4a4860c7a27453db4aa2a1c5ad98175ef5c95e7247ab3fc84b4b7f1"
RUST_DIGEST = "sha256:e97df055c54a05160e7c67ba3b2963de6ddb95903911baf8922dbcd1b394f698"


def load_release_image():
    spec = importlib.util.spec_from_file_location("tester_unified_rust_release_image", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ReleaseConfigTests(unittest.TestCase):
    def test_own_base_is_internal_zero_age_and_released(self) -> None:
        config = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))
        target = config["versions"]["targets"]["oci.tester-base"]
        self.assertNotIn("age_window_days", target)
        self.assertIs(target["oci"]["internal"], True)
        self.assertEqual(target["resolved"]["age_window_days"], 0)
        self.assertIs(target["resolved"]["internal"], True)
        self.assertEqual(target["resolved"]["resolved_regime"], "released")
        self.assertEqual(target["resolved"]["sources"]["oci"]["digest"], BASE_DIGEST)

    def test_rust_toolchain_is_external_and_released_under_the_normal_age_window(self) -> None:
        config = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))
        target = config["versions"]["targets"]["oci.rust.toolchain"]
        self.assertNotIn("internal", target["oci"])
        self.assertEqual(target["resolved"]["age_window_days"], 14)
        self.assertEqual(target["resolved"]["resolved_regime"], "released")
        self.assertEqual(target["resolved"]["sources"]["oci"]["digest"], RUST_DIGEST)

    def test_release_inputs_are_tag_plus_digest_not_local_tags(self) -> None:
        module = load_release_image()
        base, rust_toolchain = module.release_inputs()
        self.assertEqual(base, f"ghcr.io/volkb79-2/tester-base:0.2.0@{BASE_DIGEST}")
        self.assertEqual(rust_toolchain, f"docker.io/library/rust:1.99.1@{RUST_DIGEST}")

    def test_release_path_shape_matches_tester_unified(self) -> None:
        config = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))
        steps = config["steps"]
        self.assertEqual(
            steps["prepare"]["commands"][0]["argv"],
            ["python3", "scripts/release_image.py", "build"],
        )
        self.assertEqual(
            steps["run-tests"]["commands"][0]["argv"],
            ["python3", "scripts/release_image.py", "gate"],
        )
        self.assertEqual(
            steps["build"]["commands"][0]["argv"],
            ["python3", "scripts/release_image.py", "tag"],
        )
        self.assertEqual(
            steps["push"]["commands"][0]["argv"],
            ["python3", "scripts/release_image.py", "push"],
        )

    def test_build_uses_private_candidate_and_both_released_inputs(self) -> None:
        module = load_release_image()
        calls = []
        tested = "sha256:" + "b" * 64

        def runner(argv, **_kwargs):
            calls.append(argv)
            if argv[:3] == ["git", "rev-parse", "HEAD"]:
                return "a" * 40
            if argv[:3] == ["docker", "image", "inspect"]:
                return tested
            return ""

        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "tested-image.json"
            candidate = module.build(runner=runner, path=record)
            build_call = next(call for call in calls if call[0].endswith("build-image.sh"))
            base, rust_toolchain = module.release_inputs()
            data = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual(candidate, "tester-unified-rust:release-aaaaaaaaaaaa")
        self.assertEqual(build_call[build_call.index("--base-image") + 1], base)
        self.assertEqual(build_call[build_call.index("--rust-image") + 1], rust_toolchain)
        self.assertEqual(data["image_id"], tested)

    def test_release_tags_name_latest_then_immutable_version(self) -> None:
        module = load_release_image()
        self.assertEqual(
            module.release_tags("1.2.3"),
            [
                "ghcr.io/volkb79-2/tester-unified-rust:latest",
                "ghcr.io/volkb79-2/tester-unified-rust:1.2.3",
            ],
        )

    def test_gate_selects_exact_candidate_through_project_environment(self) -> None:
        module = load_release_image()
        calls = []

        def runner(argv, env):
            calls.append((argv, env))
            return 0

        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "tested-image.json"
            record.write_text(
                json.dumps(
                    {
                        "tag": "tester-unified-rust:release-aaaaaaaaaaaa",
                        "image_id": "sha256:" + "a" * 64,
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(module.gate(runner, path=record), 0)
        argv, env = calls[0]
        self.assertEqual(argv, ["run-gate", "selftest"])
        self.assertEqual(
            env["RUN_GATE_TESTER_UNIFIED_RUST_IMAGE"],
            "tester-unified-rust:release-aaaaaaaaaaaa",
        )
        lanes = tomllib.loads((ROOT / "run-gate.toml").read_text(encoding="utf-8"))
        environment = lanes["environments"]["tester-unified-rust"]
        self.assertEqual(environment["image_env"], "RUN_GATE_TESTER_UNIFIED_RUST_IMAGE")
        self.assertEqual(lanes["lanes"]["selftest"]["environment"], "tester-unified-rust")

    def test_dockerfile_keeps_base_and_toolchain_as_separate_stages(self) -> None:
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn(
            "ARG RUST_IMAGE=rust@sha256:" + RUST_DIGEST.removeprefix("sha256:"),
            dockerfile,
        )
        self.assertIn("FROM ${RUST_IMAGE} AS cargo-tools", dockerfile)
        self.assertIn("ARG TESTER_BASE_IMAGE=tester-base:local", dockerfile)
        self.assertIn("FROM ${TESTER_BASE_IMAGE}", dockerfile)
        base_arg = dockerfile.index("ARG TESTER_BASE_IMAGE=tester-base:local")
        self.assertLess(base_arg, dockerfile.index("\nFROM "))
        self.assertLess(base_arg, dockerfile.index("FROM ${TESTER_BASE_IMAGE}"))
        self.assertIn("COPY --from=cargo-tools /usr/local/cargo /usr/local/cargo", dockerfile)
        self.assertIn("/usr/sbin", dockerfile)
        cargo_copy = dockerfile.index(
            "COPY --from=cargo-tools /usr/local/cargo /usr/local/cargo"
        )
        cargo_chown = dockerfile.index(
            'chown -R "${RUN_UID}:${RUN_GID}" /usr/local/cargo'
        )
        self.assertLess(cargo_copy, cargo_chown)
        rustup_copy = dockerfile.index(
            "COPY --from=cargo-tools /usr/local/rustup /usr/local/rustup"
        )
        rustup_command = dockerfile.find("\nRUN rustup ")
        self.assertTrue(rustup_command == -1 or rustup_copy < rustup_command)
        self.assertIn(
            'org.vbpub.tester-unified-rust.base-image="${TESTER_BASE_IMAGE}"',
            dockerfile,
        )
        self.assertIn(
            'org.vbpub.tester-unified-rust.toolchain-image="${RUST_IMAGE}"',
            dockerfile,
        )
        self.assertIn('org.opencontainers.image.title="tester-unified-rust"', dockerfile)
        self.assertIn(
            'org.opencontainers.image.description="Rust gate image on the released vbpub tester-base"',
            dockerfile,
        )

    def test_entrypoints_are_executable_and_parse(self) -> None:
        for relative in ("build-image.sh", "scripts/release_image.py"):
            path = ROOT / relative
            self.assertNotEqual(path.stat().st_mode & stat.S_IXUSR, 0, relative)
        subprocess.run(["bash", "-n", str(ROOT / "build-image.sh")], check=True)
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run(["python3", "-m", "py_compile", str(SCRIPT)], check=True, env=env)

    def test_consumer_documents_cover_release_and_local_development(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        consumers = (ROOT / "docs" / "CONSUMERS.md").read_text(encoding="utf-8")
        self.assertIn("cmru release tester-unified-rust", consumers)
        self.assertIn("RUN_GATE_TESTER_UNIFIED_RUST_IMAGE", consumers)
        self.assertIn("tester-base:local", consumers)
        self.assertIn("first-party `tester-base`", readme)


if __name__ == "__main__":
    unittest.main()
