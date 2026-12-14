#!/usr/bin/env python3
"""Release exactly the tester-unified image the suite tested (R1, V1, W1/W2/W5).

`prepare` builds once under tester-unified:release-<source-commit>, from the committed
oci.tester-base tag+digest record, and records the tag and image id. `run-tests` gates
that recorded tag through the project's suite lane. After cmru writes VERSION,
`build` gives the SAME image :latest and :<VERSION>. `push` moves :latest first and
the immutable :<VERSION> last, then verifies both registry digests.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "cmru.toml"
VERSION_FILE = ROOT / "VERSION"
RECORD = ROOT / "build" / "tested-image.json"
REGISTRY = "ghcr.io"
REPOSITORY = "ghcr.io/volkb79-2/tester-unified"
TARGET_ID = "oci.tester-base"
SEMVER = re.compile(r"\d+\.\d+\.\d+")
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
Runner = Callable[..., str]


def run(argv: list[str], *, stdin: str | None = None, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(argv, input=stdin, capture_output=True, text=True, check=False, env=env)
    if result.returncode != 0:
        raise SystemExit(f"release_image: {' '.join(argv)} failed ({result.returncode}): {result.stderr.strip()}")
    return result.stdout.strip()


def release_base(config: Path = CONFIG) -> tuple[str, str]:
    """The committed release input: (tag+digest reference, resolved version)."""
    document = tomllib.loads(config.read_text(encoding="utf-8"))
    target = document.get("versions", {}).get("targets", {}).get(TARGET_ID)
    if not isinstance(target, dict):
        raise SystemExit(f"release_image: {config} declares no versions.targets.{TARGET_ID!r}")
    oci = target.get("oci")
    resolved = target.get("resolved")
    if not isinstance(oci, dict) or not isinstance(resolved, dict):
        raise SystemExit(f"release_image: {TARGET_ID} has no resolved OCI record; run `cmru versions resolve`")
    if oci.get("internal") is not True:
        raise SystemExit(f"release_image: {TARGET_ID}.oci.internal must be true for this own-tools target")
    if "age_window_days" in target:
        raise SystemExit(f"release_image: {TARGET_ID} must derive its zero age window from internal = true")
    if resolved.get("age_window_days") != 0:
        raise SystemExit(f"release_image: {TARGET_ID} must record resolved age_window_days = 0")
    if resolved.get("internal") is not True:
        raise SystemExit(f"release_image: {TARGET_ID}.resolved.internal must be true")
    if resolved.get("resolved_regime") != "released":
        raise SystemExit(f"release_image: {TARGET_ID} must be resolved in the released regime")
    source = resolved.get("sources", {}).get("oci")
    if not isinstance(source, dict):
        raise SystemExit(f"release_image: {TARGET_ID} has no resolved oci source")
    image = str(oci.get("image", ""))
    tag = str(source.get("tag", ""))
    digest = str(source.get("digest", ""))
    version = str(resolved.get("version", ""))
    if not image.startswith("ghcr.io/") or not tag or not SEMVER.fullmatch(version):
        raise SystemExit(f"release_image: {TARGET_ID} has no released registry tag/version")
    if not IMAGE_ID.fullmatch(digest):
        raise SystemExit(f"release_image: {TARGET_ID} must record its released OCI digest")
    return f"{image}:{tag}@{digest}", version


def read_version(path: Path = VERSION_FILE) -> str:
    if not path.is_file():
        raise SystemExit(f"release_image: {path} is missing; cmru writes it before the build step")
    version = path.read_text(encoding="utf-8").strip()
    if not SEMVER.fullmatch(version):
        raise SystemExit(f"release_image: {path} holds {version!r}, not an x.y.z version")
    return version


def release_tags(version: str) -> list[str]:
    if not SEMVER.fullmatch(version):
        raise SystemExit(f"release_image: refusing to tag version {version!r}")
    return [f"{REPOSITORY}:latest", f"{REPOSITORY}:{version}"]


def private_tag(commit: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SystemExit(f"release_image: {commit!r} is not a commit id")
    return f"tester-unified:release-{commit[:12]}"


def image_id(tag: str, runner: Runner = run) -> str:
    value = runner(["docker", "image", "inspect", "--format", "{{.Id}}", tag])
    if not IMAGE_ID.fullmatch(value):
        raise SystemExit(f"release_image: {tag} has no image id ({value!r})")
    return value


def recorded(path: Path = RECORD) -> tuple[str, str]:
    if not path.is_file():
        raise SystemExit("release_image: nothing was recorded; run `build` in the prepare step")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("tag") == "tester-unified:local":
        raise SystemExit("release_image: the developer tag tester-unified:local is never a release candidate")
    return data["tag"], data["image_id"]


def build(runner: Runner = run, path: Path = RECORD) -> str:
    """Build once from the committed release pin and record the private candidate."""
    base, _declared_version = release_base()
    candidate = private_tag(runner(["git", "rev-parse", "HEAD"]))
    runner([
        str(ROOT / "build-image.sh"),
        "--tag", candidate,
        "--base-image", base,
        "--run-gate-published", "latest",
        "--no-cache",
    ])
    tested = image_id(candidate, runner)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "base_image": base,
        "image_id": tested,
        "tag": candidate,
    }, indent=2) + "\n", encoding="utf-8")
    return candidate


def verify(names: list[str], runner: Runner = run, path: Path = RECORD) -> str:
    candidate, tested = recorded(path)
    for name in [candidate, *names]:
        found = image_id(name, runner)
        if found != tested:
            raise SystemExit(f"release_image: {name} is {found}, but the suite tested {tested}: refusing to publish a different image")
    return tested


def gate(runner_exec: Callable[[list[str], dict[str, str]], int] | None = None, path: Path = RECORD) -> int:
    candidate, _tested = recorded(path)
    env = {**os.environ, "RUN_GATE_TESTER_UNIFIED_IMAGE": candidate}
    argv = ["run-gate", "suite"]
    if runner_exec is not None:
        return runner_exec(argv, env)
    return subprocess.run(argv, cwd=ROOT, env=env, check=False).returncode


def tag(version_path: Path = VERSION_FILE, runner: Runner = run, path: Path = RECORD) -> list[str]:
    version = read_version(version_path)
    names = release_tags(version)
    candidate, tested = recorded(path)
    if image_id(candidate, runner) != tested:
        raise SystemExit(f"release_image: {candidate} is not the image the suite tested: refusing to tag it")
    for name in names:
        runner(["docker", "tag", candidate, name])
    verify(names, runner, path)
    return names


def local_digest(name: str, runner: Runner = run) -> str:
    repo = name.rsplit(":", 1)[0]
    digests = runner(["docker", "image", "inspect", "--format", "{{range .RepoDigests}}{{println .}}{{end}}", name]).splitlines()
    mine = [d.split("@", 1)[1] for d in digests if d.startswith(repo + "@")]
    if len(set(mine)) != 1:
        raise SystemExit(f"release_image: {name} has no unique pushed digest in RepoDigests: {digests}")
    return mine[0]


def credentials(environ: dict[str, str]) -> tuple[str, str]:
    user = environ.get("GITHUB_USERNAME", "").strip()
    token = environ.get("GITHUB_PUSH_PAT", "").strip()
    if not user or not token:
        missing = [n for n, v in (("GITHUB_USERNAME", user), ("GITHUB_PUSH_PAT", token)) if not v]
        raise SystemExit(f"release_image: {', '.join(missing)} not set; the push step authenticates explicitly")
    return user, token


def login(user: str, token: str, config_dir: str, runner: Runner = run) -> None:
    runner(["docker", "--config", config_dir, "login", REGISTRY, "-u", user, "--password-stdin"], stdin=token + "\n")


NOT_FOUND = re.compile(
    r"MANIFEST_UNKNOWN|NAME_UNKNOWN|\bmanifest unknown\b|\bname unknown\b|\bno such manifest: \S+|\b404\b", re.IGNORECASE
)


def tag_exists(name: str, config_dir: str, runner: Runner = run) -> bool:
    try:
        runner(["docker", "--config", config_dir, "manifest", "inspect", name])
    except SystemExit as exc:
        if NOT_FOUND.search(str(exc)):
            return False
        raise
    return True


def served_image_id(name: str, config_dir: str, runner: Runner = run) -> str:
    def raw(ref: str) -> dict:
        return json.loads(runner(["docker", "--config", config_dir, "buildx", "imagetools", "inspect", ref, "--raw"]))

    manifest = raw(name)
    if "config" in manifest:
        return manifest["config"]["digest"]
    repo = name.rsplit(":", 1)[0]
    for entry in manifest.get("manifests", []):
        platform = entry.get("platform") or {}
        if platform.get("os") == "linux" and platform.get("architecture") == "amd64":
            return raw(f"{repo}@{entry['digest']}")["config"]["digest"]
    raise SystemExit(f"release_image: {name} serves no linux/amd64 image")


def push(version_path: Path = VERSION_FILE, runner: Runner = run, path: Path = RECORD, environ: dict[str, str] | None = None) -> str:
    version = read_version(version_path)
    names = release_tags(version)
    user, token = credentials(dict(os.environ) if environ is None else environ)
    tested = verify(names, runner, path)
    config_dir = tempfile.mkdtemp(prefix="tester-unified-docker-config-")
    try:
        login(user, token, config_dir, runner)
        version_tag = names[-1]
        published = False
        if tag_exists(version_tag, config_dir, runner):
            served = served_image_id(version_tag, config_dir, runner)
            if served != tested:
                raise SystemExit(f"release_image: {version_tag} already serves {served}, not the tested {tested}; refusing to overwrite")
            published = True
        pushed: dict[str, str] = {}
        for name in names:
            if name == version_tag and published:
                pushed[name] = runner(["docker", "--config", config_dir, "buildx", "imagetools", "inspect", name, "--format", "{{.Manifest.Digest}}"])
                continue
            runner(["docker", "--config", config_dir, "push", name])
            served = runner(["docker", "--config", config_dir, "buildx", "imagetools", "inspect", name, "--format", "{{.Manifest.Digest}}"])
            if served != local_digest(name, runner):
                raise SystemExit(f"release_image: the registry serves {served} for {name}, not the pushed image")
            pushed[name] = served
    finally:
        shutil.rmtree(config_dir, ignore_errors=True)
    if len(set(pushed.values())) != 1:
        raise SystemExit(f"release_image: the release tags point at different digests: {pushed}")
    digest = next(iter(pushed.values()))
    print(f"PUSHED {REPOSITORY}@{digest} ({version})")
    return digest


def main(argv: list[str]) -> int:
    verbs = {"build", "gate", "tag", "push"}
    if len(argv) != 2 or argv[1] not in verbs:
        print("usage: release_image.py build|gate|tag|push", file=sys.stderr)
        return 2
    if argv[1] == "build":
        print(f"built and recorded {build()}")
    elif argv[1] == "gate":
        return gate()
    elif argv[1] == "tag":
        print("tagged " + ", ".join(tag()))
    else:
        push()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
