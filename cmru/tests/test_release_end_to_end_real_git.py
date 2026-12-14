"""REL-15: end-to-end ``cmru release`` runs against a real local bare origin.

The real launcher and the real in-worktree child run as subprocesses (through a
tiny PATH-resolved ``cmru`` wrapper). Only the three project steps are faked: a gate whose
behaviour a test scripts through ``GATE_HOOK``, a build that can be told to fail
(``FAIL_BUILD``) and a publisher that appends to ``MARK`` and can be told to fail
(``FAIL_PUSH``). Everything about git (tags, candidate branch, promotion, local
main sync, worktree lifecycle) is real.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import cli_extended
import cmru
import worktree
from cmru import exit_codes, transaction

_TAG = "demo-v0.1.0"

_CMRU_TOML = """\
schema_version = 1

[runtime]
kind = "none"

[github]
owner = "o"
repo = "r"
owner_type = "user"
token_source = "cmru"

[targets]
host = "github"
registry = ["ghcr.io"]

[project]
id = "demo"
description = "demo"
template_revision = 4
prefix = "demo-v"
artifacts = ["wheel"]
scm_dist = "demo"

[project.version]
strategy = "@STRATEGY@"
bump = "conventional"

[project.release]
git_tag = true
build_step = "build"
changelog = "CHANGES.md"
commit_generated = ["CHANGES.md"]
artifact_dirs = ["dist"]

@PREPARE@

[steps.run-tests]
quiet = true
commands = [ { label = "gate", argv = ["sh", "-c", '[ -z "$GATE_HOOK" ] || sh "$GATE_HOOK"'], cwd = "." } ]

[steps.build]
quiet = true
commands = [ { label = "build", argv = ["sh", "-c", '[ ! -e "$FAIL_BUILD" ] || exit 1; mkdir -p dist; echo w > dist/a.whl'], cwd = "." } ]

[steps.push]
quiet = true
commands = [ { label = "push", argv = ["sh", "-c", '[ ! -e "$FAIL_PUSH" ] || exit 1; echo pub >> "$MARK"; printf "%s\\n" "$CMRU_RELEASE_COMMIT" > "$PUBLISHED_COMMIT"'], cwd = "." } ]
"""


def _run(*args, cwd, env=None, check=True):
    result = subprocess.run(
        list(args), cwd=cwd, env=env, capture_output=True, text=True,
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"{args} failed:\n{result.stdout}\n{result.stderr}")
    return result


class _Env:
    """A seeded bare origin, a caller clone and the fake-publisher knobs."""

    def __init__(
        self, root: Path, strategy: str = "scm", *, prepare_version: bool = True,
    ) -> None:
        self.root = root
        self.origin = root / "origin.git"
        self.repo = root / "repo"
        self.project = self.repo / "demo"
        self.mark = root / "mark"
        self.published_commit = root / "published-commit"
        self.fail_build = root / "fail-build"
        self.fail_push = root / "fail-push"
        self.hooks = root / "hooks"
        self.hooks.mkdir()
        sources = [
            str(Path(module.__file__).resolve().parents[1])
            for module in (cmru, cli_extended, worktree)
        ]
        # Redesign section D: the launcher is resolved from PATH, never from an
        # ambient environment variable.
        bin_dir = root / "bin"
        bin_dir.mkdir()
        wrapper = bin_dir / "cmru"
        # The release controller must be the installed CMRU wheel, and this
        # harness runs the source under test. The wrapper therefore swaps only
        # the installed-wheel provenance probe for the neutral identity the unit
        # suite also uses (``conftest.NEUTRAL_RELEASE_CONTROLLER_IDENTITY``); the
        # launcher hands it to the real child exactly as it hands over a real one.
        # That probe has its own tests (``test_release_controller``).
        wrapper.write_text(
            "#!/bin/sh\n"
            f'PYTHONPATH="{os.pathsep.join(sources)}" exec "{sys.executable}" '
            '-c "import sys, cmru.cli as cli; '
            "cli._record_release_controller_identity = lambda phase: {"
            "'version': '6.2.0', 'wheel_sha256': 'a' * 64, "
            "'distribution_sha256': 'b' * 64, "
            "'module_path': '/site-packages/cmru/cli.py'}; "
            'sys.exit(cli.main())" "$@"\n'
        )
        wrapper.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
            "GITHUB_PUSH_PAT": "x",
            "GATE_HOOK": "",
            "MARK": str(self.mark),
            "PUBLISHED_COMMIT": str(self.published_commit),
            "FAIL_BUILD": str(self.fail_build),
            "FAIL_PUSH": str(self.fail_push),
            "EXTERNAL_VERSION": "0.1.0",
            "PREPARE_MARK": str(root / "prepare-mark"),
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        self.env.pop("PYTHONPATH", None)
        seed = root / "seed"
        seed.mkdir()
        self.git("init", "-q", "-b", "main", cwd=seed)
        (seed / "demo").mkdir()
        prepare_step = ""
        if strategy.startswith("external:"):
            write_version = (
                'echo "VERSION=$EXTERNAL_VERSION" > cmru.vars; '
                if prepare_version else ""
            )
            command = write_version + 'echo prepared >> "$PREPARE_MARK"'
            prepare_step = (
                "[steps.prepare]\n"
                "quiet = true\n"
                f"commands = [ {{ label = \"prepare external version\", argv = [\"sh\", \"-c\", '{command}'], cwd = \".\" }} ]\n"
            )
        (seed / "demo" / "cmru.toml").write_text(
            _CMRU_TOML.replace("@STRATEGY@", strategy).replace("@PREPARE@", prepare_step)
        )
        (seed / "demo" / "CHANGES.md").write_text(
            "# Changes\n\n## [Unreleased]\n\n- Preserve this migration note.\n\n"
            "<!-- cmru: release history -->\n"
        )
        (seed / "demo" / "a.txt").write_text("hi\n")
        (seed / "README.md").write_text("root readme\n")
        (seed / ".gitignore").write_text(
            "cmru.release.log\ndist/\n.worktrees/\nlogs/\nevidence/\nartifacts/\ncmru.vars\n"
        )
        self.git("add", "-A", cwd=seed)
        self.git("commit", "-q", "-m", "feat: init", cwd=seed)
        self.git("clone", "-q", "--bare", str(seed), str(self.origin), cwd=root)
        self.git("clone", "-q", str(self.origin), str(self.repo), cwd=root)

    def git(self, *args, cwd=None, check=True):
        return _run("git", *args, cwd=cwd or self.repo, env=self.env, check=check)

    def out(self, *args, cwd=None) -> str:
        return self.git(*args, cwd=cwd).stdout.strip()

    def hook(self, name: str, body: str) -> None:
        path = self.hooks / f"{name}.sh"
        path.write_text(body)
        self.env["GATE_HOOK"] = str(path)

    def advance_main_hook(self, relative_path: str) -> None:
        """A gate that pushes a commit to origin/main from another clone, once."""
        self.hook("advance", f"""\
set -e
[ ! -e "{self.root}/advanced" ] || exit 0
touch "{self.root}/advanced"
rm -rf "{self.root}/other"
git clone -q "{self.origin}" "{self.root}/other"
cd "{self.root}/other"
mkdir -p "$(dirname "{relative_path}")"
echo concurrent >> "{relative_path}"
git add -A
git commit -q -m "concurrent change"
git push -q origin HEAD:refs/heads/main
""")

    def release(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        return self.command("release", *args, cwd=cwd)

    def command(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        result = subprocess.run(
            ["cmru", *args],
            cwd=cwd or self.project, env=self.env, capture_output=True, text=True,
            timeout=300,
        )
        result.log = result.stdout + result.stderr
        return result

    def feature_worktree_diverged_from_main(self, branch: str) -> tuple[Path, str, str, str]:
        """Create a pushed feature worktree whose tip differs from both main tips."""
        (self.repo / "local-main-only.txt").write_text("local main\n")
        self.git("add", "local-main-only.txt")
        self.git("commit", "-q", "-m", "chore: local-only main commit")
        local_main = self.out("rev-parse", "main")

        feature = self.root / "feature-worktree"
        self.git("worktree", "add", "-q", "-b", branch, str(feature), "main")
        (feature / "demo" / "feature.txt").write_text("feature source\n")
        self.git("add", "demo/feature.txt", cwd=feature)
        self.git("commit", "-q", "-m", "feat: feature source", cwd=feature)
        source_commit = self.out("rev-parse", "HEAD", cwd=feature)
        self.git("push", "-q", "origin", f"HEAD:refs/heads/{branch}", cwd=feature)

        other = self.root / "other-main"
        self.git("clone", "-q", str(self.origin), str(other), cwd=self.root)
        (other / "remote-main-only.txt").write_text("remote main\n")
        self.git("add", "remote-main-only.txt", cwd=other)
        self.git("commit", "-q", "-m", "chore: remote-only main commit", cwd=other)
        self.git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)
        return feature, source_commit, local_main, self.origin_main()

    def origin_tags(self) -> dict[str, str]:
        lines = self.out("ls-remote", "--tags", "origin").splitlines()
        return {line.split()[1]: line.split()[0] for line in lines}

    def origin_heads(self) -> list[str]:
        return [
            line.split()[1] for line in self.out("ls-remote", "--heads", "origin").splitlines()
        ]

    def candidate_branch(self) -> str:
        candidates = [
            ref.removeprefix("refs/heads/") for ref in self.origin_heads()
            if ref.startswith("refs/heads/cmru-release-")
        ]
        assert len(candidates) == 1, candidates
        return candidates[0]

    def origin_branch_sha(self, branch: str) -> str:
        return self.out(
            "--git-dir", str(self.origin), "rev-parse", f"refs/heads/{branch}",
            cwd=self.root,
        )

    def local_tags(self) -> list[str]:
        return self.out("tag", "--list").split()

    def origin_main(self) -> str:
        return self.out("--git-dir", str(self.origin), "rev-parse", "main", cwd=self.root)

    def worktrees(self) -> list[str]:
        return [
            line.split(maxsplit=1)[1]
            for line in self.out("worktree", "list", "--porcelain").splitlines()
            if line.startswith("worktree ")
        ]

    def retained_workspace(self) -> Path:
        extra = [w for w in self.worktrees() if Path(w).resolve() != self.repo.resolve()]
        assert len(extra) == 1, extra
        return Path(extra[0])

    def scope_files(self, suffix: str) -> list[Path]:
        return sorted((self.repo / ".git").rglob(f"*{suffix}"))

    def published(self) -> list[str]:
        return self.mark.read_text().split() if self.mark.exists() else []


@pytest.fixture(params=["scm"])
def e2e(request, tmp_path, monkeypatch):
    env = _Env(tmp_path, strategy=request.param)
    # Tests that call transaction.promote_workspace in-process make merge commits
    # too; they must not depend on the host having a global git identity.
    for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                "GIT_COMMITTER_EMAIL", "GIT_CONFIG_GLOBAL"):
        monkeypatch.setenv(key, env.env[key])
    return env


def test_rel15_fresh_release_end_to_end(e2e):
    result = e2e.release()

    assert result.returncode == 0, result.log
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    assert e2e.published() == ["pub"]
    # The tagged candidate is what landed on origin/main.
    e2e.git("fetch", "-q", "origin", "main", "--tags")
    assert e2e.git(
        "merge-base", "--is-ancestor", _TAG, "origin/main", check=False,
    ).returncode == 0
    # The isolated worktree is gone, the caller's own main was synced to the
    # release, and the successful release branch remains durable on origin.
    assert len(e2e.worktrees()) == 1
    candidate = e2e.candidate_branch()
    assert sorted(e2e.origin_heads()) == sorted([
        "refs/heads/main", f"refs/heads/{candidate}",
    ])
    tagged_commit = e2e.out("rev-parse", f"{_TAG}^{{commit}}")
    assert e2e.origin_branch_sha(candidate) == tagged_commit
    assert f"Release branch retained at origin/{candidate} at {tagged_commit[:12]}" in result.log
    assert f"Retire it with `cmru abandon {candidate}`" in result.log
    assert e2e.out("rev-parse", "main") == e2e.origin_main()
    assert e2e.published_commit.read_text().strip() == tagged_commit
    tagged_changelog = e2e.out("show", f"{_TAG}:demo/CHANGES.md")
    assert "## [0.1.0]" in tagged_changelog
    assert "Preserve this migration note." in tagged_changelog
    assert "## [Unreleased]\n\n<!-- cmru: release history -->" in tagged_changelog


def _external_env(root: Path, monkeypatch, *, prepare_version: bool = True) -> _Env:
    e2e = _Env(root, strategy="external:VERSION", prepare_version=prepare_version)
    for key in (
        "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL", "GIT_CONFIG_GLOBAL",
    ):
        monkeypatch.setenv(key, e2e.env[key])
    return e2e


def test_ki142_real_external_release_prepares_before_tag_preflight_and_completes(
    tmp_path, monkeypatch,
):
    """A real isolated release reads only the external version its prepare emitted."""
    e2e = _external_env(tmp_path, monkeypatch)

    result = e2e.release()

    assert result.returncode == 0, result.log
    assert e2e.env["PREPARE_MARK"]
    assert Path(e2e.env["PREPARE_MARK"]).read_text().splitlines() == ["prepared"]
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    assert e2e.published() == ["pub"]
    assert len(e2e.origin_heads()) == 2
    assert "refs/heads/main" in e2e.origin_heads()
    candidate = e2e.candidate_branch()
    tagged_commit = e2e.out(
        "--git-dir", str(e2e.origin), "rev-parse", f"refs/tags/{_TAG}^{{commit}}",
        cwd=e2e.root,
    )
    assert e2e.origin_branch_sha(candidate) == tagged_commit
    assert f"Release branch retained at origin/{candidate} at {tagged_commit[:12]}" in result.log


def test_release_default_head_uses_the_local_commit_and_reports_ahead_as_advisory(e2e):
    source_base = e2e.out("rev-parse", "HEAD")
    (e2e.project / "a.txt").write_text("local-only release source\n")
    e2e.git("commit", "-q", "-am", "feat: local-only release source")
    source_commit = e2e.out("rev-parse", "HEAD")
    assert source_commit != e2e.origin_main()

    gate_commit_file = e2e.root / "gate-commit"
    gate_workspace_file = e2e.root / "gate-workspace"
    e2e.hook(
        "head-source",
        f'printf "%s\\n" "$CMRU_RELEASE_GATE_COMMIT" > "{gate_commit_file}"\n'
        f'printf "%s\\n" "$CMRU_WORKSPACE_PATH" > "{gate_workspace_file}"',
    )

    result = e2e.release("demo")

    assert result.returncode == 0, result.log
    assert "Release source: checked-out commit" in result.log
    assert f"{source_commit[:12]} (mode head)" in result.log
    assert "Local main is 1 commit(s) ahead of origin/main" in result.log
    assert "this head release includes those local commits" in result.log
    assert "release branch will carry them" in result.log

    gate_commit = gate_commit_file.read_text().strip()
    assert gate_commit
    assert e2e.git(
        "--git-dir", str(e2e.origin), "merge-base", "--is-ancestor",
        source_commit, gate_commit, cwd=e2e.root, check=False,
    ).returncode == 0
    gate_workspace = gate_workspace_file.read_text().strip()
    assert gate_workspace
    assert ".worktrees" in gate_workspace
    assert not Path(gate_workspace).exists()
    assert source_base != source_commit
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    assert e2e.published() == ["pub"]
    assert e2e.out("show", f"{_TAG}:demo/a.txt") == "local-only release source"
    candidate = e2e.candidate_branch()
    tagged_commit = e2e.out("rev-parse", f"{_TAG}^{{commit}}")
    assert e2e.origin_branch_sha(candidate) == tagged_commit
    assert e2e.out(
        "--git-dir", str(e2e.origin), "rev-parse", f"{candidate}^",
        cwd=e2e.root,
    ) == source_commit
    assert f"Release branch retained at origin/{candidate}" in result.log


def test_release_from_origin_main_uses_the_fetched_base_and_keeps_the_old_warning(e2e):
    original_origin_main = e2e.origin_main()
    (e2e.project / "a.txt").write_text("local-only release source\n")
    e2e.git("commit", "-q", "-am", "feat: local-only release source")
    assert e2e.out("rev-parse", "HEAD") != original_origin_main

    result = e2e.release("demo", "--from-origin-main")

    assert result.returncode == 0, result.log
    assert (
        f"Release source: origin/main {original_origin_main[:12]} "
        "(mode origin-main)"
    ) in result.log
    assert "Local main is 1 commit(s) ahead of origin/main" in result.log
    assert "release uses fetched origin/main" in result.log
    assert "therefore OMITS them" in result.log
    assert e2e.out("show", f"{_TAG}:demo/a.txt") == "hi"
    assert e2e.git(
        "--git-dir", str(e2e.origin), "merge-base", "--is-ancestor",
        original_origin_main, _TAG, cwd=e2e.root, check=False,
    ).returncode == 0


def test_release_promotion_conflict_surfaces_after_publication_and_retains_recovery_state(e2e):
    e2e.advance_main_hook("demo/CHANGES.md")

    result = e2e.release()

    assert result.returncode != 0
    assert e2e.published() == ["pub"]
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    candidate = e2e.candidate_branch()
    tagged_commit = e2e.out(
        "--git-dir", str(e2e.origin), "rev-parse", f"refs/tags/{_TAG}^{{commit}}",
        cwd=e2e.root,
    )
    assert e2e.published_commit.read_text().strip() == tagged_commit
    assert e2e.origin_branch_sha(candidate) == tagged_commit
    workspace = e2e.retained_workspace()
    assert e2e.out("branch", "--show-current", cwd=workspace) == candidate
    assert e2e.out("status", "--porcelain=v1", cwd=workspace) == ""
    assert e2e.git(
        "--git-dir", str(e2e.origin), "merge-base", "--is-ancestor",
        tagged_commit, "main", cwd=e2e.root, check=False,
    ).returncode != 0
    assert (
        "release artifacts are published, but origin/main was NOT advanced"
        in result.log
    )
    assert f"release branch origin/{candidate}" in result.log
    assert tagged_commit in result.log
    assert "Local main was left untouched" in result.log
    assert (
        f"Recovery: merge origin/{candidate} into main (fast-forward or --no-ff, "
        f"preserving the tagged SHA), then run `cmru abandon {candidate}`."
    ) in result.log
    assert f"The published release was retained at {workspace}" in result.log
    assert f"on branch {candidate}; do not repeat the release" in result.log


def test_ki142_external_release_still_refuses_an_existing_target_before_build_or_publish(
    tmp_path, monkeypatch,
):
    e2e = _external_env(tmp_path, monkeypatch)
    gate_ran = tmp_path / "gate-ran"
    e2e.hook("gate-marker", f'echo gated >> "{gate_ran}"')
    e2e.git("tag", _TAG)
    e2e.git("push", "-q", "origin", f"refs/tags/{_TAG}")
    (e2e.project / "a.txt").write_text("new project change\n")
    e2e.git("commit", "-q", "-am", "feat: new release input")
    e2e.git("push", "-q", "origin", "HEAD:refs/heads/main")

    result = e2e.release()

    assert result.returncode == exit_codes.REFUSED, result.log
    assert "demo-v0.1.0 already exists" in result.log
    assert Path(e2e.env["PREPARE_MARK"]).read_text().splitlines() == ["prepared"]
    assert not gate_ran.exists()
    assert e2e.published() == []
    assert e2e.origin_heads() == ["refs/heads/main"]
    assert not (e2e.project / "dist").exists()


def test_ki143_pre_scope_external_failure_remains_refused_by_abandon(
    tmp_path, monkeypatch,
):
    """Missing scope cannot prove publication state, even for a clean local candidate."""
    e2e = _external_env(tmp_path, monkeypatch, prepare_version=False)

    result = e2e.release()

    assert result.returncode != 0
    assert "external version 'VERSION' requires" in result.log
    assert Path(e2e.env["PREPARE_MARK"]).read_text().splitlines() == ["prepared"]
    candidate = e2e.retained_workspace()
    assert e2e.out("status", "--porcelain=v1", cwd=candidate) == ""
    assert e2e.origin_heads() == ["refs/heads/main"]
    abandon = e2e.command("abandon", str(candidate), "--yes")
    assert abandon.returncode == exit_codes.REFUSED, abandon.log
    assert "release scope metadata is missing, malformed, or ambiguous" in abandon.log
    assert candidate.is_dir()


def test_feature_worktree_release_keeps_both_main_tips_unchanged_and_retains_a_pr_candidate(e2e):
    feature, source_commit, local_main, remote_main = e2e.feature_worktree_diverged_from_main(
        "feature/cmru-release",
    )
    assert local_main != remote_main
    assert e2e.out("rev-parse", "HEAD", cwd=feature) == source_commit

    result = e2e.release("demo", "--from-worktree", cwd=feature / "demo")

    assert result.returncode == 0, result.log
    assert "did not update origin/main or local main" in result.log
    assert "public while its PR may still be open or blocked" in result.log
    assert e2e.out("rev-parse", "refs/heads/main") == local_main
    assert e2e.origin_main() == remote_main
    assert e2e.out("rev-parse", "refs/heads/feature/cmru-release") == source_commit
    assert e2e.out("rev-parse", "HEAD", cwd=feature) == source_commit
    assert e2e.out(
        "--git-dir", str(e2e.origin), "rev-parse", f"refs/heads/feature/cmru-release",
        cwd=e2e.root,
    ) == source_commit

    candidate_refs = [
        ref.removeprefix("refs/heads/") for ref in e2e.origin_heads()
        if ref.startswith("refs/heads/cmru-release-")
    ]
    assert len(candidate_refs) == 1, candidate_refs
    candidate = candidate_refs[0]
    candidate_tip = e2e.out(
        "--git-dir", str(e2e.origin), "rev-parse", f"refs/heads/{candidate}",
        cwd=e2e.root,
    )
    tagged_commit = e2e.out(
        "--git-dir", str(e2e.origin), "rev-parse", f"refs/tags/{_TAG}^{{commit}}",
        cwd=e2e.root,
    )
    assert candidate_tip == tagged_commit == e2e.published_commit.read_text().strip()
    # The tag descends from the exact reviewed source commit, and the generated
    # candidate is the only ref CMRU added to origin.
    assert e2e.git(
        "--git-dir", str(e2e.origin), "merge-base", "--is-ancestor",
        source_commit, tagged_commit, cwd=e2e.root, check=False,
    ).returncode == 0
    assert sorted(e2e.origin_heads()) == sorted([
        "refs/heads/main", "refs/heads/feature/cmru-release", f"refs/heads/{candidate}",
    ])
    assert len(e2e.worktrees()) == 3  # main, caller feature, and retained CMRU PR candidate


def test_rel08_release_inputs_commit_carries_the_candidate_trailer(e2e):
    result = e2e.release()

    assert result.returncode == 0, result.log
    body = e2e.out("log", "-1", "--format=%B", "--grep=prepare release inputs", "main")
    assert body.splitlines()[0] == "chore(demo): prepare release inputs"
    assert f"Cmru-Release-Candidate: {_TAG}" in body.splitlines()
    trailers = e2e.out(
        "log", "-1", "--format=%(trailers:key=Cmru-Release-Candidate,valueonly)",
        "--grep=prepare release inputs", "main",
    )
    assert trailers == _TAG


def test_rel04_main_advancing_during_the_gate_is_merged_not_lost(e2e):
    e2e.advance_main_hook("other.txt")

    result = e2e.release()

    assert result.returncode == 0, result.log
    assert e2e.published() == ["pub"]
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    main = e2e.origin_main()
    files = e2e.out("--git-dir", str(e2e.origin), "ls-tree", "-r", "--name-only", main, cwd=e2e.root)
    assert "other.txt" in files  # the concurrent commit survived
    subjects = e2e.out(
        "--git-dir", str(e2e.origin), "log", "--format=%s", main, cwd=e2e.root,
    ).splitlines()
    assert f"Merge origin/main into release candidate {_TAG}" in subjects
    assert "concurrent change" in subjects
    # The published tag is an ancestor of main: nothing was rebased or forced.
    e2e.git("fetch", "-q", "origin", "--tags")
    assert e2e.git(
        "merge-base", "--is-ancestor", _TAG, "origin/main", check=False,
    ).returncode == 0


def test_ki203_clean_merge_touching_the_project_path_promotes_with_metadata_report(e2e):
    e2e.advance_main_hook("demo/a.txt")

    result = e2e.release()

    assert result.returncode == 0, result.log
    assert "changed project paths: demo/a.txt" in result.log
    assert "tag points at the candidate commit" in result.log
    assert "demo/a.txt" in result.log
    assert e2e.published() == ["pub"]
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    # The clean merge lands both the newer main commit and the candidate's
    # release metadata; nothing is rebased or force-pushed.
    subjects = e2e.out(
        "--git-dir", str(e2e.origin), "log", "--format=%s", "main", cwd=e2e.root,
    ).splitlines()
    assert f"Merge origin/main into release candidate {_TAG}" in subjects
    e2e.git("fetch", "-q", "origin", "--tags")
    assert e2e.git(
        "merge-base", "--is-ancestor", _TAG, "origin/main", check=False,
    ).returncode == 0


def _real_candidate(e2e, branch: str):
    """A committed candidate clone whose only change is outside the project path."""
    path = e2e.root / "candidate"
    e2e.git("clone", "-q", str(e2e.origin), str(path), cwd=e2e.root)
    e2e.git("checkout", "-q", "-b", branch, cwd=path)
    base = e2e.out("rev-parse", "HEAD", cwd=path)
    (path / "README.md").write_text("candidate change\n")
    e2e.git("commit", "-q", "-am", "chore: candidate edits the root readme", cwd=path)
    return transaction.ReleaseWorkspace(e2e.repo, path, branch, base)


def test_rel04_merge_conflict_is_aborted_and_the_candidate_is_left_clean(e2e):
    workspace = _real_candidate(e2e, "cmru/release/conflict")
    e2e.advance_main_hook("README.md")
    subprocess.run(["sh", e2e.env["GATE_HOOK"]], check=True, env=e2e.env)

    with pytest.raises(RuntimeError, match="conflicted"):
        transaction.promote_workspace(
            workspace, project_paths=("demo",), release_label="demo-v9",
        )

    status = e2e.out("status", "--porcelain=v1", cwd=workspace.path)
    assert status == ""
    assert not (workspace.path / ".git" / "MERGE_HEAD").exists()
    subjects = e2e.out(
        "--git-dir", str(e2e.origin), "log", "--format=%s", "main", cwd=e2e.root,
    ).splitlines()
    assert subjects[0] == "concurrent change"


def test_rel04_promotion_gives_up_after_bounded_attempts(e2e, monkeypatch):
    workspace = _real_candidate(e2e, "cmru/release/bounded")
    other = e2e.root / "racer"
    e2e.git("clone", "-q", str(e2e.origin), str(other), cwd=e2e.root)
    counter = {"n": 0}
    real_merge = transaction._merge_origin_main_into_candidate

    def racing_merge(*args, **kwargs):
        # After every merge another commit lands, so the next push loses again.
        counter["n"] += 1
        merged = real_merge(*args, **kwargs)
        e2e.git("pull", "-q", "--rebase", "origin", "main", cwd=other)
        (other / f"race{counter['n']}.txt").write_text("x\n")
        e2e.git("add", "-A", cwd=other)
        e2e.git("commit", "-q", "-m", f"race {counter['n']}", cwd=other)
        e2e.git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)
        return merged

    monkeypatch.setattr(transaction, "_merge_origin_main_into_candidate", racing_merge)
    # Make the very first push lose too.
    (other / "race0.txt").write_text("x\n")
    e2e.git("add", "-A", cwd=other)
    e2e.git("commit", "-q", "-m", "race 0", cwd=other)
    e2e.git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

    with pytest.raises(RuntimeError, match="Gave up after 3 merge attempt"):
        transaction.promote_workspace(
            workspace, project_paths=("demo",), release_label="demo-v9",
        )

    assert counter["n"] == 3


def test_ki55_backup_branch_follows_the_candidate_through_merge_retries(e2e, monkeypatch):
    workspace = _real_candidate(e2e, "cmru/release/ki55")
    other = e2e.root / "racer55"
    e2e.git("clone", "-q", str(e2e.origin), str(other), cwd=e2e.root)
    real_merge = transaction._merge_origin_main_into_candidate

    def racing_merge(*args, **kwargs):
        merged = real_merge(*args, **kwargs)
        (other / "race55.txt").write_text(f"{merged}\n")
        e2e.git("add", "-A", cwd=other)
        e2e.git("commit", "-q", "-m", "race 55", cwd=other)
        e2e.git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)
        return merged

    monkeypatch.setattr(transaction, "_merge_origin_main_into_candidate", racing_merge)
    (other / "race55a.txt").write_text("x\n")
    e2e.git("add", "-A", cwd=other)
    e2e.git("commit", "-q", "-m", "race 55a", cwd=other)
    e2e.git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

    with pytest.raises(RuntimeError, match="was not promoted|Gave up"):
        transaction.promote_workspace(
            workspace, project_paths=("demo",), release_label="demo-v9", max_attempts=1,
        )

    local_tip = e2e.out("rev-parse", "HEAD", cwd=workspace.path)
    remote_tip = e2e.out(
        "--git-dir", str(e2e.origin), "rev-parse", "refs/heads/cmru/release/ki55", cwd=e2e.root,
    )
    assert remote_tip == local_tip


def test_rel05_failed_build_rolls_the_tag_back_and_resume_proceeds(e2e):
    e2e.fail_build.write_text("")

    failed = e2e.release()

    assert failed.returncode != 0
    assert "rolling the release tag back" in failed.log
    assert e2e.origin_tags() == {}
    assert e2e.local_tags() == []
    assert e2e.published() == []
    assert len(e2e.scope_files(".tag-absent.json")) == 1
    workspace = e2e.retained_workspace()
    assert f"cmru release --resume {workspace}" in failed.log

    e2e.fail_build.unlink()
    resumed = e2e.release("--resume", str(workspace))

    assert resumed.returncode == 0, resumed.log
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    assert e2e.published() == ["pub"]
    assert len(e2e.worktrees()) == 1


@pytest.mark.parametrize("e2e", ["file:VERSION"], indirect=True)
def test_rel05_file_strategy_resume_retags_the_same_commit_without_a_self_entry(e2e):
    e2e.fail_build.write_text("")
    failed = e2e.release()
    assert failed.returncode != 0, failed.log
    assert e2e.origin_tags() == {}
    workspace = e2e.retained_workspace()
    candidate = e2e.out("rev-parse", "HEAD", cwd=workspace)
    assert "chore: bump demo-v to 0.1.0" in e2e.out(
        "log", "--format=%s", cwd=workspace
    )

    e2e.fail_build.unlink()
    resumed = e2e.release("--resume", str(workspace))

    assert resumed.returncode == 0, resumed.log
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    e2e.git("fetch", "-q", "origin", "--tags")
    # The tag is the exact commit the failed attempt had gated, not a new prepare commit.
    assert e2e.out("rev-list", "-n1", _TAG) == candidate
    history = e2e.out("show", f"{_TAG}:demo/CHANGES.md")
    assert "chore: bump" not in history
    assert history.count("## [0.1.0]") == 1


@pytest.mark.parametrize("e2e", ["file:VERSION"], indirect=True)
def test_a_failure_between_local_tagging_and_tag_push_leaves_no_tag_and_resumes(e2e):
    # The file strategy commits demo/VERSION and tags it locally, then re-gates
    # that bump commit before any tag push. Fail exactly that re-gate.
    fail_regate = e2e.root / "fail-regate"
    fail_regate.write_text("")
    e2e.hook("regate", f'[ ! -e "{fail_regate}" ] || [ ! -e VERSION ] || exit 1\n')

    failed = e2e.release()

    assert failed.returncode != 0, failed.log
    assert "removed the never-pushed local release tag" in failed.log
    assert e2e.local_tags() == []
    assert e2e.origin_tags() == {}
    assert e2e.published() == []
    workspace = e2e.retained_workspace()
    candidate = e2e.out("rev-parse", "HEAD", cwd=workspace)

    fail_regate.unlink()
    resumed = e2e.release("--resume", str(workspace))

    assert resumed.returncode == 0, resumed.log
    assert f"refs/tags/{_TAG}" in e2e.origin_tags()
    assert e2e.published() == ["pub"]
    e2e.git("fetch", "-q", "origin", "--tags")
    assert e2e.out("rev-list", "-n1", _TAG) == candidate


# --- D-001: a retry keeps the exact version plan of its first attempt --------


def _land_a_fix_with_a_note(e2e) -> None:
    """After the first release: a patch-level change plus a curated pending note."""
    changes = e2e.project / "CHANGES.md"
    changes.write_text(changes.read_text().replace(
        "## [Unreleased]\n\n", "## [Unreleased]\n\n- Second release note.\n\n", 1,
    ))
    (e2e.project / "b.txt").write_text("fix\n")
    e2e.git("add", "-A")
    e2e.git("commit", "-q", "-m", "fix: second change")
    e2e.git("push", "-q", "origin", "HEAD:refs/heads/main")


def _fail_the_gate(e2e) -> Path:
    """Make the release gate fail (after the version candidate is committed) until removed."""
    marker = e2e.root / "gate-fails"
    marker.write_text("")
    e2e.hook("gate-fails", f'[ ! -e "{marker}" ] || exit 1\n')
    return marker


def _minor_attempt_that_fails_before_tagging(e2e) -> tuple[Path, Path]:
    first = e2e.release()
    assert first.returncode == 0, first.log  # demo-v0.1.0
    _land_a_fix_with_a_note(e2e)
    marker = _fail_the_gate(e2e)
    failed = e2e.release("--minor")
    assert failed.returncode != 0, failed.log
    assert "Release version plan recorded: demo 0.2.0" in failed.log
    assert "refs/tags/demo-v0.2.0" not in e2e.origin_tags()
    assert e2e.published() == ["pub"]
    return e2e.retained_workspace(), marker


def _assert_released_once_as(e2e, version: str, *, absent: str) -> None:
    tags = e2e.origin_tags()
    assert f"refs/tags/demo-v{version}" in tags and f"refs/tags/demo-v{absent}" not in tags
    e2e.git("fetch", "-q", "origin", "--tags")
    history = e2e.out("show", f"demo-v{version}:demo/CHANGES.md")
    assert history.count(f"## [{version}]") == 1 and f"## [{absent}]" not in history


def test_d001_a_minor_release_resumes_as_the_same_version_without_the_flag(e2e):
    workspace, marker = _minor_attempt_that_fails_before_tagging(e2e)
    marker.unlink()

    resumed = e2e.release("--resume", str(workspace))

    assert resumed.returncode == 0, resumed.log
    assert "Resuming with the recorded version plan: demo 0.2.0" in resumed.log
    _assert_released_once_as(e2e, "0.2.0", absent="0.1.1")
    assert e2e.published() == ["pub", "pub"]
    section = e2e.out("show", "demo-v0.2.0:demo/CHANGES.md").split("## [0.2.0]", 1)[1]
    assert "Second release note." in section.split("## [0.1.0]", 1)[0]


def test_d001_an_explicit_version_resumes_as_that_version_without_the_flag(e2e):
    marker = _fail_the_gate(e2e)
    failed = e2e.release("--set-version", "3.0.0")
    assert failed.returncode != 0, failed.log
    assert "Release version plan recorded: demo 3.0.0" in failed.log
    workspace = e2e.retained_workspace()
    marker.unlink()

    resumed = e2e.release("--resume", str(workspace))

    assert resumed.returncode == 0, resumed.log
    _assert_released_once_as(e2e, "3.0.0", absent="0.1.0")
    assert e2e.published() == ["pub"]


def test_d001_a_conflicting_override_on_resume_refuses_before_any_change(e2e):
    workspace, marker = _minor_attempt_that_fails_before_tagging(e2e)
    marker.unlink()
    origin_refs = e2e.out("ls-remote", "origin")
    local_tags = e2e.local_tags()
    candidate = e2e.out("rev-parse", "HEAD", cwd=workspace)

    refused = e2e.release("--resume", str(workspace), "--set-version", "9.9.9")

    assert refused.returncode == exit_codes.REFUSED, refused.log
    assert "conflicts for: demo 0.2.0 (override selects 9.9.9)" in refused.log
    assert e2e.out("ls-remote", "origin") == origin_refs
    assert e2e.local_tags() == local_tags
    assert e2e.out("rev-parse", "HEAD", cwd=workspace) == candidate
    assert e2e.published() == ["pub"]

    # The retained candidate is intact: an override naming the same plan proceeds.
    resumed = e2e.release("--resume", str(workspace), "--minor")
    assert resumed.returncode == 0, resumed.log
    _assert_released_once_as(e2e, "0.2.0", absent="9.9.9")


def test_d001_a_legacy_candidate_resumes_with_the_version_its_commits_prove(e2e):
    workspace, marker = _minor_attempt_that_fails_before_tagging(e2e)
    marker.unlink()
    (plan,) = e2e.scope_files(".version-plan.json")
    plan.unlink()  # a transaction created before D-001 has no recorded plan

    resumed = e2e.release("--resume", str(workspace))

    assert resumed.returncode == 0, resumed.log
    assert "Resuming with committed candidate evidence: demo 0.2.0" in resumed.log
    _assert_released_once_as(e2e, "0.2.0", absent="0.1.1")


def test_m16_a_non_race_push_failure_fails_at_once_without_merging(e2e, monkeypatch):
    workspace = _real_candidate(e2e, "cmru/release/auth")
    merges: list[str] = []
    monkeypatch.setattr(
        transaction, "_merge_origin_main_into_candidate",
        lambda *a, **k: merges.append("merge") or True,
    )
    real = transaction.run_remote_git

    def failing(path, *args, **kwargs):
        if args[:1] == ("push",):
            return subprocess.CompletedProcess(args, 1, "", "remote: Permission denied (auth)")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(transaction, "run_remote_git", failing)

    with pytest.raises(RuntimeError, match="was not promoted") as raised:
        transaction.promote_workspace(workspace, project_paths=("demo",))

    assert merges == []
    assert "Permission denied" in str(raised.value)
    assert "Gave up" not in str(raised.value)


def test_m14_a_candidate_already_containing_origin_main_needs_no_merge(e2e):
    workspace = _real_candidate(e2e, "cmru/release/contained")

    merged = transaction._merge_origin_main_into_candidate(
        workspace, git_auth=None, project_paths=("demo",), release_label="x",
    )

    assert merged is False  # origin/main is already an ancestor: nothing to merge
    assert e2e.out("rev-list", "--merges", "--count", "HEAD", cwd=workspace.path) == "0"


def test_rel05_failed_publish_keeps_the_tag_and_prints_recovery(e2e):
    e2e.fail_push.write_text("")

    failed = e2e.release()

    assert failed.returncode != 0
    tags = e2e.origin_tags()
    assert f"refs/tags/{_TAG}" in tags
    assert _TAG in e2e.local_tags()
    assert "rolling the release tag back" not in failed.log
    assert f"Publishing of {_TAG} had started" in failed.log
    assert tags[f"refs/tags/{_TAG}"] in failed.log  # the exact object id
    assert f"git tag -d {_TAG}" in failed.log
    workspace = e2e.retained_workspace()

    e2e.fail_push.unlink()
    resumed = e2e.release("--resume", str(workspace))
    assert resumed.returncode != 0  # the surviving tag makes resume refuse
    assert e2e.published() == []


def test_rel06_sync_fetch_failure_still_reports_the_retained_candidate(e2e):
    # The gate fails AND leaves the caller's origin inaccessible, so the
    # best-effort local-main sync after the failure cannot fetch.
    e2e.hook("break", f"""\
git -C "{e2e.repo}" config protocol.file.allow never
git -C "{e2e.repo}" remote set-url origin "file:///tmp/cmru-does-not-exist.git"
exit 1
""")

    failed = e2e.release()

    assert failed.returncode == 1
    # (The child prints its own gate-failure traceback; only the launcher's
    # tail, after the retained line, is the REL-06 subject.)
    assert "Release transaction failed; retained " in failed.log
    launcher_tail = failed.log.split("Release transaction failed; retained ", 1)[1]
    assert "Traceback" not in launcher_tail
    assert "Could not sync local main" in failed.log
    assert Path(launcher_tail.split(" ", 1)[0]).is_dir()


def test_ki203_project_path_touch_is_reported_and_clean_promote_succeeds(e2e, capsys):
    workspace = _real_candidate(e2e, "cmru/release/touch")
    e2e.advance_main_hook("demo/a.txt")
    subprocess.run(["sh", e2e.env["GATE_HOOK"]], check=True, env=e2e.env)

    transaction.promote_workspace(
        workspace, project_paths=("demo",), release_label="demo-v9",
    )

    output = capsys.readouterr().out
    assert "changed project paths: demo/a.txt" in output
    assert "tag points at the candidate commit" in output
    assert e2e.out("status", "--porcelain=v1", cwd=workspace.path) == ""
    subjects = e2e.out(
        "--git-dir", str(e2e.origin), "log", "--format=%s", "main", cwd=e2e.root,
    ).splitlines()
    assert "Merge origin/main into release candidate demo-v9" in subjects


@pytest.mark.parametrize(
    ("project_paths", "concurrent", "touched"),
    [
        # Touched-path reporting still uses each project's exact pathspec.
        (("demo",), "other/b.txt", False),
        (("demo", "other"), "other/b.txt", True),
        (("demo", "other"), "demo/a.txt", True),
        (("demo", "other"), "third/c.txt", False),
        # A project nested two levels deep: its siblings, its parent directory and a
        # directory sharing its name prefix are not its own paths; its subtree is.
        (("group/inner",), "group/sibling/x.txt", False),
        (("group/inner",), "group/x.txt", False),
        (("group/inner",), "group/inner-two/x.txt", False),
        (("group/inner",), "group/inner/deep/x.txt", True),
        (("group/inner", "demo"), "group/inner/deep/x.txt", True),
    ],
)
def test_ki203_clean_merge_promotes_for_every_exact_project_path_shape(
    e2e, capsys, project_paths, concurrent, touched,
):
    workspace = _real_candidate(e2e, "cmru/release/multi")
    e2e.advance_main_hook(concurrent)
    subprocess.run(["sh", e2e.env["GATE_HOOK"]], check=True, env=e2e.env)

    transaction.promote_workspace(
        workspace, project_paths=project_paths, release_label="demo-v9",
    )
    output = capsys.readouterr().out
    assert (f"changed project paths: {concurrent}" in output) is touched
    main = e2e.origin_main()
    files = e2e.out(
        "--git-dir", str(e2e.origin), "ls-tree", "-r", "--name-only", main, cwd=e2e.root,
    ).splitlines()
    assert concurrent in files and "README.md" in files
    subjects = e2e.out(
        "--git-dir", str(e2e.origin), "log", "--format=%s", main, cwd=e2e.root,
    ).splitlines()
    assert "Merge origin/main into release candidate demo-v9" in subjects


def test_ki203_unknown_project_paths_do_not_block_a_clean_merge(e2e):
    workspace = _real_candidate(e2e, "cmru/release/unknown")
    e2e.advance_main_hook("other.txt")
    subprocess.run(["sh", e2e.env["GATE_HOOK"]], check=True, env=e2e.env)

    transaction.promote_workspace(workspace, release_label="demo-v9")

    subjects = e2e.out(
        "--git-dir", str(e2e.origin), "log", "--format=%s", "main", cwd=e2e.root,
    ).splitlines()
    assert "Merge origin/main into release candidate demo-v9" in subjects


def test_rel04_an_inaccessible_origin_stops_before_any_merge(e2e):
    workspace = _real_candidate(e2e, "cmru/release/offline")
    e2e.git("config", "protocol.file.allow", "never", cwd=workspace.path)
    e2e.git(
        "remote", "set-url", "origin", "file:///tmp/cmru-missing-origin.git",
        cwd=workspace.path,
    )

    with pytest.raises(RuntimeError, match="fetching origin/main failed"):
        transaction._merge_origin_main_into_candidate(
            workspace, git_auth=None, project_paths=("demo",), release_label="x",
        )


def test_rel04_an_uncomparable_origin_main_stops_before_any_merge(e2e, monkeypatch):
    workspace = _real_candidate(e2e, "cmru/release/uncomparable")
    real = transaction.run_local_git

    def fake(path, *args, **kwargs):
        if "--is-ancestor" in args:
            return subprocess.CompletedProcess(args, 128, "", "fatal")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(transaction, "run_local_git", fake)

    with pytest.raises(RuntimeError, match="could not compare the candidate"):
        transaction._merge_origin_main_into_candidate(
            workspace, git_auth=None, project_paths=("demo",), release_label="x",
        )


def test_cli01_status_does_not_touch_the_release_log_or_redirect_output(e2e):
    log = e2e.project / "cmru.release.log"
    log.write_text("SENTINEL from the previous release\n")

    def run(*args):
        return subprocess.run(
            ["cmru", *args], cwd=e2e.project, env=e2e.env,
            capture_output=True, text=True, timeout=120,
        )

    status = run("status")

    assert status.returncode == 0, status.stdout + status.stderr
    assert log.read_text() == "SENTINEL from the previous release\n"
    # Not redirected through the release tee: the preview is on this process's own
    # stdout, and the (release-only) logging flags are not accepted by status.
    assert "demo" in status.stdout + status.stderr
    for flag in ("--log-append", "--show-run-details"):
        rejected = run("status", flag)
        assert rejected.returncode == 2, flag
    assert log.read_text() == "SENTINEL from the previous release\n"


def test_m24_launcher_snapshots_origin_tags_before_the_attempt(e2e):
    e2e.git("tag", "keep-me", "HEAD")
    e2e.git("push", "-q", "origin", "keep-me")
    e2e.hook("fail", "exit 1\n")

    failed = e2e.release()

    assert failed.returncode != 0
    snapshots = e2e.scope_files(".tags.json")
    assert len(snapshots) == 1, failed.log
    recorded = json.loads(snapshots[0].read_text())
    assert recorded == {"refs/tags/keep-me": e2e.origin_tags()["refs/tags/keep-me"]}
