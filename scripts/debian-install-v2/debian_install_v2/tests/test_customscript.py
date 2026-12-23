from __future__ import annotations

import ast
import json
import shlex
import urllib.request
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

import pytest

from debian_install_v2 import customscript
from debian_install_v2.bootstrap import main
from debian_install_v2.config import Config, load_config
from debian_install_v2.customscript import (
    ATTEMPT_TOKEN_PLACEHOLDER,
    CONTROLLER_SSH_PUBKEY_MARKER,
    _ast_node_offsets,
    build_customscript_bundle,
    customscript_attempt_contract,
    materialize_customscript_attempt,
    resolve_bootstrap_url,
)
from debian_install_v2.state import StateError, StateStore


@pytest.fixture
def fixed_completion_marker(monkeypatch, tmp_path):
    marker = tmp_path / "root-var-lib-vbpub" / "customscript-complete"
    marker.parent.mkdir(parents=True)
    monkeypatch.setattr(
        customscript,
        "CUSTOMSCRIPT_COMPLETE_MARKER_PATH",
        str(marker),
        raising=False,
    )
    return marker


def _launcher_from_command(command):
    tokens = shlex.split(command)
    python_index = tokens.index("python3")
    assert tokens[python_index + 1] == "-c"
    environment = dict(
        token.split("=", 1) for token in tokens[:python_index]
    )
    return environment, tokens[python_index + 2]


def _marker_config(state_dir):
    return Config(state_dir=str(state_dir), credential_mode="systemd")


def _materialized_launcher(bundle, *, attempt_token=None):
    script, marker, token = materialize_customscript_attempt(
        bundle["customScript"],
        attempt_token=attempt_token,
    )
    assert marker == bundle["completionMarker"]
    return (*_launcher_from_command(script), token)


def _round7_command(state_dir, attempt_token):
    """Reconstruct the pre-DEC-004 launcher contract over a test state dir."""
    marker = Path(state_dir) / "customscript_done"
    launcher = (
        "import glob, json, os, sys\n"
        f"marker = {str(marker)!r}\n"
        f"attempt_token = {attempt_token!r}\n"
        "stage1_marker = os.path.join(os.path.dirname(marker), 'stage1_done')\n"
        "state_path = os.path.join(os.path.dirname(marker), 'state.json')\n"
        "stage2_done = os.path.join(os.path.dirname(marker), 'stage2_done')\n"
        "sentinel = os.path.join("
        "os.path.dirname(marker), 'stage2_installer_complete')\n"
    )
    return (
        "VBPUB_CONFIG_EXTRA_JSON={} python3 -c " + shlex.quote(launcher),
        marker,
    )


def _isolate_provider_glob(launcher, tmp_path):
    return launcher.replace("/root/custom_script*", str(tmp_path / "custom_script*"))


def test_bundle_uses_valid_config_and_resolves_the_configured_bootstrap_source():
    config = load_config(
        raw_json=json.dumps({
            "state_dir": "/srv/vbpub/state",
            "run_docker_install": False,
            "credential_mode": "systemd",
        })
    )
    bundle = build_customscript_bundle(config, repo_branch="feature/install-v2")

    assert set(bundle) == {"config", "customScript", "completionMarker", "attemptToken"}
    assert bundle["config"]["run_docker_install"] is False
    assert (
        customscript.CUSTOMSCRIPT_COMPLETE_MARKER_PATH
        == "/var/lib/vbpub/customscript-complete"
    )
    assert bundle["completionMarker"] == customscript.CUSTOMSCRIPT_COMPLETE_MARKER_PATH
    assert not Path(bundle["completionMarker"]).is_relative_to(
        Path(bundle["config"]["state_dir"])
    )
    assert bundle["attemptToken"] == ATTEMPT_TOKEN_PLACEHOLDER
    assert not bundle["completionMarker"].endswith("stage1_done")
    assert not bundle["completionMarker"].endswith("stage2_done")
    command = bundle["customScript"]
    assert "feature/install-v2/scripts/debian-install-v2/bootstrap-remote.py" in command
    assert "curl" not in command
    assert " | " not in command
    env, launcher = _launcher_from_command(command)
    assert env["REPO_BRANCH"] == "feature/install-v2"
    assert load_config(raw_json=env["VBPUB_CONFIG_EXTRA_JSON"]) == config
    assert "urllib.request.urlopen" in launcher
    assert "exec(compile(source" in launcher
    assert f"attempt_token = {ATTEMPT_TOKEN_PLACEHOLDER!r}" in launcher
    assert customscript_attempt_contract(command) == (
        bundle["completionMarker"],
        ATTEMPT_TOKEN_PLACEHOLDER,
        str(config.state_dir),
    )


def test_rendered_launcher_keeps_marker_outside_explicit_state_dir():
    config = Config(state_dir="/srv/vbpub/state", credential_mode="systemd")
    bundle = build_customscript_bundle(config)
    _environment, launcher = _launcher_from_command(bundle["customScript"])
    tree = ast.parse(launcher)
    literal_assignments = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in {"marker", "state_dir", "attempt_token"}
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }

    assert set(literal_assignments) == {"marker", "state_dir", "attempt_token"}
    assert literal_assignments["marker"] == bundle["completionMarker"]
    assert literal_assignments["state_dir"] == bundle["config"]["state_dir"]
    assert not Path(literal_assignments["marker"]).is_relative_to(
        Path(literal_assignments["state_dir"])
    )

    expected = {
        "stage1_marker": customscript.STAGE1_COMPLETE_MARKER,
        "state_path": "state.json",
        "stage2_done": "stage2_done",
        "sentinel": customscript.STAGE2_INSTALLER_COMPLETE_SENTINEL,
    }
    for target, leaf in expected.items():
        assignment = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == target
        )
        assert isinstance(assignment.value, ast.Call)
        assert isinstance(assignment.value.func, ast.Attribute)
        assert assignment.value.func.attr == "join"
        assert isinstance(assignment.value.args[0], ast.Name)
        assert assignment.value.args[0].id == "state_dir"
        assert ast.literal_eval(assignment.value.args[1]) == leaf


def test_current_launcher_requires_its_explicit_state_dir_assignment():
    config = Config(state_dir="/srv/vbpub/state", credential_mode="systemd")
    bundle = build_customscript_bundle(config)
    _environment, launcher = _launcher_from_command(bundle["customScript"])
    state_dir_assignment = "state_dir = '/srv/vbpub/state'\n"
    launcher_without_state_dir = launcher.replace(state_dir_assignment, "", 1)
    custom_script_without_state_dir = bundle["customScript"].replace(
        shlex.quote(launcher),
        shlex.quote(launcher_without_state_dir),
        1,
    )

    assert customscript_attempt_contract(bundle["customScript"]) == (
        bundle["completionMarker"],
        bundle["attemptToken"],
        config.state_dir,
    )
    with pytest.raises(ValueError, match="references state_dir"):
        customscript_attempt_contract(custom_script_without_state_dir)


def test_attempt_contract_refuses_a_source_without_marker_and_token():
    launcher = "state_dir = '/srv/vbpub/state'\n"
    custom_script = "VBPUB_CONFIG_EXTRA_JSON={} python3 -c " + shlex.quote(launcher)

    with pytest.raises(ValueError, match="marker/attempt_token"):
        customscript_attempt_contract(custom_script)


def test_materialization_replaces_the_bundle_anchor_with_a_fresh_attempt_token():
    bundle = build_customscript_bundle(Config())
    first, marker, first_token = materialize_customscript_attempt(
        bundle["customScript"], attempt_token="a" * 32
    )
    second, second_marker, second_token = materialize_customscript_attempt(
        bundle["customScript"], attempt_token="b" * 32
    )

    assert first_token != second_token
    assert first != second
    assert first == materialize_customscript_attempt(
        bundle["customScript"], attempt_token="a" * 32
    )[0]
    assert marker == second_marker == bundle["completionMarker"]
    assert customscript_attempt_contract(first)[1] == first_token
    assert customscript_attempt_contract(second)[1] == second_token


def test_round7_legacy_contract_is_replaced_and_derives_its_state_dir(tmp_path):
    state_dir = tmp_path / "round7-state"
    state_dir.mkdir()
    custom_script, marker = _round7_command(state_dir, "c" * 32)

    assert customscript_attempt_contract(custom_script) == (
        str(marker),
        "c" * 32,
        str(state_dir),
    )
    first, _marker, first_token = materialize_customscript_attempt(
        custom_script, attempt_token="d" * 32
    )
    second, _marker, second_token = materialize_customscript_attempt(
        custom_script, attempt_token="e" * 32
    )

    assert (first_token, second_token) == ("d" * 32, "e" * 32)
    assert first != second
    assert customscript_attempt_contract(first) == (
        str(marker),
        "d" * 32,
        str(state_dir),
    )
    assert customscript_attempt_contract(second) == (
        str(marker),
        "e" * 32,
        str(state_dir),
    )


def test_materialization_replaces_the_ast_assignment_despite_a_matching_comment():
    bundle = build_customscript_bundle(Config())
    _environment, launcher = _launcher_from_command(bundle["customScript"])
    anchor_assignment = f"attempt_token = {bundle['attemptToken']!r}"
    compact_assignment = f"attempt_token={bundle['attemptToken']!r}"
    launcher_with_compact_assignment = launcher.replace(
        anchor_assignment, compact_assignment, 1
    )
    launcher_with_comment = launcher_with_compact_assignment.replace(
        "import glob, json, os, sys\n",
        f"import glob, json, os, sys\n# {anchor_assignment}\n",
        1,
    )
    custom_script_with_comment = bundle["customScript"].replace(
        shlex.quote(launcher), shlex.quote(launcher_with_comment), 1
    )

    # This is the reviewer's trap: only the comment matches the old launcher
    # string, while the real AST assignment has equivalent spacing. The shell
    # command representation escapes the Python quotes around both values.
    assert launcher_with_comment.count(anchor_assignment) == 1
    assert customscript_attempt_contract(custom_script_with_comment)[1] == (
        bundle["attemptToken"]
    )
    rewritten, marker, token = materialize_customscript_attempt(
        custom_script_with_comment,
        attempt_token="a" * 32,
    )
    rewritten_launcher = _launcher_from_command(rewritten)[1]

    assert marker == bundle["completionMarker"]
    assert f"# {anchor_assignment}" in rewritten_launcher
    assert customscript_attempt_contract(rewritten)[1] == token == "a" * 32


def test_materialization_keeps_unicode_line_separators_inside_a_comment():
    bundle = build_customscript_bundle(Config())
    _environment, launcher = _launcher_from_command(bundle["customScript"])
    comment = "# U+2028=\u2028 U+2029=\u2029 U+0085=\x85 all remain comment bytes\n"
    launcher_with_comment = launcher.replace(
        "import glob, json, os, sys\n",
        f"import glob, json, os, sys\n{comment}",
        1,
    )
    compile(launcher_with_comment, "<generated-bootstrap-launcher>", "exec")
    custom_script_with_comment = bundle["customScript"].replace(
        shlex.quote(launcher), shlex.quote(launcher_with_comment), 1
    )

    rewritten, marker, token = materialize_customscript_attempt(
        custom_script_with_comment,
        attempt_token="a" * 32,
    )
    rewritten_launcher = _launcher_from_command(rewritten)[1]

    assert marker == bundle["completionMarker"]
    assert rewritten_launcher.count(comment) == 1
    assert comment.encode("utf-8") in rewritten_launcher.encode("utf-8")
    assert customscript_attempt_contract(rewritten)[1] == token == "a" * 32


def test_ast_offsets_follow_compile_on_a_lone_cr_line_break():
    token = "c" * 32
    expected = f"attempt_token = {token!r}"
    source = f"first = 1\r{expected}\n"
    tree = compile(
        source,
        "<generated-bootstrap-launcher>",
        "exec",
        flags=ast.PyCF_ONLY_AST,
    )
    assignment = next(
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "attempt_token"
    )
    assert assignment.lineno == 2

    start, end = _ast_node_offsets(source, assignment)
    assert source.encode("utf-8")[start:end].decode("utf-8") == expected


def test_generated_launcher_refuses_an_unmaterialized_bundle_anchor(
    monkeypatch, tmp_path, fixed_completion_marker,
):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    bundle = build_customscript_bundle(_marker_config(state_dir))
    _environment, launcher = _launcher_from_command(bundle["customScript"])
    launcher = _isolate_provider_glob(launcher, tmp_path)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("an unmaterialized template must not start the bootstrap")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    stderr = StringIO()
    with redirect_stderr(stderr), pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })

    assert error.value.code == 1
    assert "launched without materialization" in stderr.getvalue()


COMMIT = "0123456789abcdef0123456789abcdef01234567"


def test_repo_commit_pins_the_bootstrap_url_and_exports_repo_commit():
    bundle = build_customscript_bundle(Config(), repo_branch="main", repo_commit=COMMIT.upper())
    env, launcher = _launcher_from_command(bundle["customScript"])
    assert env["REPO_BRANCH"] == "main"
    assert env["REPO_COMMIT"] == COMMIT  # normalised to lower case
    assert f"/vbpub/{COMMIT}/scripts/debian-install-v2/bootstrap-remote.py" in launcher
    assert "/vbpub/main/scripts" not in launcher


def test_unpinned_bundle_has_no_repo_commit():
    env, _launcher = _launcher_from_command(build_customscript_bundle(Config())["customScript"])
    assert "REPO_COMMIT" not in env


@pytest.mark.parametrize("bad", ["", "main", "abc123", COMMIT[:-1], COMMIT + "0", "g" * 40, COMMIT + " ; curl x"])
def test_repo_commit_must_be_a_full_hex_sha(bad):
    with pytest.raises(ValueError, match="repo_commit"):
        build_customscript_bundle(Config(), repo_commit=bad)
    with pytest.raises(ValueError, match="repo_commit"):
        resolve_bootstrap_url(repo_commit=bad)


def test_explicit_bootstrap_url_still_wins_but_commit_is_exported():
    url = "https://git.example.test/ops/vbpub/raw/main/bootstrap-remote.py"
    bundle = build_customscript_bundle(
        Config(), repo_url="https://git.example.test/ops/vbpub", bootstrap_url=url, repo_commit=COMMIT
    )
    env, launcher = _launcher_from_command(bundle["customScript"])
    assert env["REPO_COMMIT"] == COMMIT
    assert url in launcher


def test_python_launcher_reports_download_failure_and_returns_nonzero(
    monkeypatch, tmp_path, fixed_completion_marker,
):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    bundle = build_customscript_bundle(_marker_config(state_dir))
    _environment, launcher, _token = _materialized_launcher(bundle)
    launcher = _isolate_provider_glob(launcher, tmp_path)

    def fail_download(*args, **kwargs):
        raise OSError("network unavailable")

    monkeypatch.setattr(urllib.request, "urlopen", fail_download)
    stderr = StringIO()
    with redirect_stderr(stderr), pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })

    assert error.value.code == 1
    assert "bootstrap download failed: network unavailable" in stderr.getvalue()
    assert "Traceback" not in stderr.getvalue()


def test_python_launcher_rejects_an_empty_download(
    monkeypatch, tmp_path, fixed_completion_marker,
):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    bundle = build_customscript_bundle(_marker_config(state_dir))
    _environment, launcher, _token = _materialized_launcher(bundle)
    launcher = _isolate_provider_glob(launcher, tmp_path)

    class EmptyResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        @staticmethod
        def read():
            return b"\n \t"

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: EmptyResponse())
    stderr = StringIO()
    with redirect_stderr(stderr), pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })

    assert error.value.code == 1
    assert "downloaded bootstrap source was empty" in stderr.getvalue()


def test_python_launcher_executes_downloaded_bootstrap_and_marks_success(
    monkeypatch, capsys, tmp_path, fixed_completion_marker,
):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    bundle = build_customscript_bundle(_marker_config(state_dir))
    _environment, launcher, attempt_token = _materialized_launcher(bundle)
    launcher = _isolate_provider_glob(launcher, tmp_path)

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        @staticmethod
        def read():
            return b"print('bootstrap source executed')"

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: Response())
    with pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })
    assert error.value.code == 0
    assert capsys.readouterr().out.strip() == "bootstrap source executed"
    marker = Path(bundle["completionMarker"])
    assert marker.read_text(encoding="utf-8") == attempt_token + "\n"
    assert not (state_dir / "stage1_done").exists()


def test_python_launcher_creates_the_fixed_marker_parent(
    monkeypatch, tmp_path,
):
    fixed_marker = tmp_path / "missing" / "root-var-lib-vbpub" / "customscript-complete"
    monkeypatch.setattr(
        customscript,
        "CUSTOMSCRIPT_COMPLETE_MARKER_PATH",
        str(fixed_marker),
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    bundle = build_customscript_bundle(_marker_config(state_dir))
    _environment, launcher, attempt_token = _materialized_launcher(bundle)
    launcher = _isolate_provider_glob(launcher, tmp_path)

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        @staticmethod
        def read():
            return b"pass\n"

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: Response())
    with pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })

    assert error.value.code == 0
    assert fixed_marker.read_text(encoding="utf-8") == attempt_token + "\n"


def test_state_directory_replacement_does_not_change_the_completion_marker(
    monkeypatch, tmp_path, fixed_completion_marker,
):
    state_dir = tmp_path / "os-state"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps({"schema_version": 1, "config": {}, "phase": "done", "status": "success"}),
        encoding="utf-8",
    )
    (state_dir / "stage1_done").touch()
    bundle = build_customscript_bundle(_marker_config(state_dir))
    _environment, launcher, attempt_token = _materialized_launcher(
        bundle,
        attempt_token="a" * 32,
    )
    launcher = _isolate_provider_glob(launcher, tmp_path)

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        @staticmethod
        def read():
            return b"pass\n"

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: Response())
    with pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })
    assert error.value.code == 0

    marker = Path(bundle["completionMarker"])
    assert marker == fixed_completion_marker
    assert not marker.is_relative_to(state_dir)
    marker_before = marker.read_bytes()
    path_before = str(marker)

    rolled_forward_state = tmp_path / "os-state-rolled-forward"
    state_dir.rename(rolled_forward_state)
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps({"schema_version": 1, "config": {}, "phase": "stage1", "status": "running"}),
        encoding="utf-8",
    )
    (state_dir / "stage1_done").touch()

    assert marker.exists()
    assert str(marker) == path_before
    assert marker.read_bytes() == marker_before
    assert marker.read_text(encoding="utf-8").strip() == attempt_token
    assert customscript_attempt_contract(bundle["customScript"])[0] == str(marker)
    assert (rolled_forward_state / "state.json").exists()
    assert (state_dir / "state.json").exists()


def test_python_launcher_clears_stale_markers_before_download_failure(
    monkeypatch, tmp_path, fixed_completion_marker,
):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    bundle = build_customscript_bundle(_marker_config(state_dir))
    marker = Path(bundle["completionMarker"])
    marker.touch()
    decoy_stage1_marker = fixed_completion_marker.parent / "stage1_done"
    decoy_stage1_marker.touch()
    stage1_marker = state_dir / "stage1_done"
    stage1_marker.touch()
    _environment, launcher, _token = _materialized_launcher(bundle)
    launcher = _isolate_provider_glob(launcher, tmp_path)

    def fail_download(*args, **kwargs):
        raise OSError("network unavailable")

    monkeypatch.setattr(urllib.request, "urlopen", fail_download)
    with pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })

    assert error.value.code == 1
    assert not marker.exists()
    assert not stage1_marker.exists()
    assert decoy_stage1_marker.exists()


def test_python_launcher_preserves_stage1_marker_for_completed_install(
    monkeypatch, tmp_path, fixed_completion_marker,
):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps({"phase": "done", "status": "success"}), encoding="utf-8",
    )
    stage1_marker = state_dir / "stage1_done"
    stage1_marker.touch()
    bundle = build_customscript_bundle(_marker_config(state_dir))
    _environment, launcher, _token = _materialized_launcher(bundle)
    launcher = _isolate_provider_glob(launcher, tmp_path)

    def fail_download(*args, **kwargs):
        raise OSError("network unavailable")

    monkeypatch.setattr(urllib.request, "urlopen", fail_download)
    with pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })

    assert error.value.code == 1
    assert stage1_marker.exists()
    assert not Path(bundle["completionMarker"]).exists()


@pytest.mark.parametrize(
    ("state_bytes", "installer_refuses"),
    [
        (
            json.dumps({
                "schema_version": 1,
                "config": {},
                "phase": "stage1",
                "status": "running",
            }).encode(),
            False,
        ),
        (b"[]", True),
        (b'{"schema_version": 1,', True),
        (b"\xff", True),
        (
            json.dumps({
                "schema_version": 1,
                "config": {},
                "steps": [],
            }).encode(),
            True,
        ),
    ],
)
def test_launcher_preserves_stage1_exactly_when_the_installer_refuses_state(
    monkeypatch, tmp_path, state_bytes, installer_refuses, fixed_completion_marker,
):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    state_path = state_dir / "state.json"
    state_path.write_bytes(state_bytes)
    stage1_marker = state_dir / "stage1_done"
    stage1_marker.touch()

    if installer_refuses:
        with pytest.raises(StateError):
            StateStore(str(state_dir)).load()
    else:
        assert StateStore(str(state_dir)).load()["status"] == "running"

    bundle = build_customscript_bundle(_marker_config(state_dir))
    _environment, launcher, _token = _materialized_launcher(bundle)
    launcher = _isolate_provider_glob(launcher, tmp_path)

    def fail_download(*args, **kwargs):
        raise OSError("network unavailable")

    monkeypatch.setattr(urllib.request, "urlopen", fail_download)
    with pytest.raises(SystemExit) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })

    assert error.value.code == 1
    assert not Path(bundle["completionMarker"]).exists()
    assert stage1_marker.exists() is installer_refuses


def test_readme_does_not_claim_the_completion_marker_proves_stage_one():
    readme = Path(__file__).resolve().parents[2] / "README.md"
    text = " ".join(readme.read_text(encoding="utf-8").split())
    assert (
        "`/var/lib/vbpub/customscript-complete` certifies only that the generated "
        "outer customScript "
        "returned successfully; it does not prove stage one completed."
    ) in text
    assert (
        "`<state_dir>/stage1_done` remains the separate in-guest condition used to resume "
        "stage two."
    ) in text


@pytest.mark.parametrize(
    ("exit_expression", "exception_type", "expected_code"),
    [
        ("raise SystemExit(7)", SystemExit, 7),
        ("raise KeyboardInterrupt()", KeyboardInterrupt, None),
    ],
)
def test_python_launcher_never_marks_a_failed_bootstrap(
    monkeypatch, tmp_path, exit_expression, exception_type, expected_code,
    fixed_completion_marker,
):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    stage1_marker = state_dir / "stage1_done"
    bundle = build_customscript_bundle(_marker_config(state_dir))
    marker = Path(bundle["completionMarker"])
    marker.touch()
    _environment, launcher, _token = _materialized_launcher(bundle)
    launcher = _isolate_provider_glob(launcher, tmp_path)
    source = (
        "from pathlib import Path\n"
        f"Path({str(stage1_marker)!r}).touch()\n"
        f"{exit_expression}\n"
    ).encode()

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        @staticmethod
        def read():
            return source

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: Response())
    with pytest.raises(exception_type) as error:
        exec(compile(launcher, "<generated-bootstrap-launcher>", "exec"), {
            "__name__": "__main__",
            "__file__": "<generated-bootstrap-launcher>",
        })

    if expected_code is not None:
        assert error.value.code == expected_code
    assert stage1_marker.exists()
    assert not marker.exists()


def test_bundle_can_emit_provider_replacement_marker():
    bundle = build_customscript_bundle(Config(), controller_ssh_placeholder=True)
    assert bundle["config"]["controller_ssh_pubkey"] == CONTROLLER_SSH_PUBKEY_MARKER


def test_placeholder_refuses_to_replace_an_existing_configured_key():
    with pytest.raises(ValueError, match="must be empty"):
        build_customscript_bundle(
            Config(controller_ssh_pubkey="ssh-ed25519 AAAA operator"),
            controller_ssh_placeholder=True,
        )


def test_custom_repository_requires_explicit_bootstrap_url():
    with pytest.raises(ValueError, match="bootstrap_url is required"):
        build_customscript_bundle(Config(), repo_url="https://git.example.test/ops/vbpub")


@pytest.mark.parametrize(
    ("field", "value"),
    (("repo_url", ""), ("repo_branch", "")),
)
def test_explicit_empty_bootstrap_source_is_rejected(field, value):
    with pytest.raises(ValueError, match="non-empty"):
        build_customscript_bundle(Config(), **{field: value})


def test_empty_bootstrap_url_falls_back_to_the_default():
    """LT-REG item 7: truthiness, as before e3cd117c1."""
    default = resolve_bootstrap_url()
    assert resolve_bootstrap_url(bootstrap_url="") == default
    assert resolve_bootstrap_url(bootstrap_url=None) == default
    # a custom repository still has to supply a real URL
    with pytest.raises(ValueError, match="bootstrap_url is required"):
        resolve_bootstrap_url(repo_url="https://git.example.test/ops/vbpub", bootstrap_url="")


def test_cli_build_customscript_prints_a_valid_bundle(capsys, tmp_path):
    config_path = tmp_path / "install.json"
    config_path.write_text(json.dumps({"schema_version": 1, "fresh_install": True}))

    assert main([
        "build-customscript",
        "--config", str(config_path),
        "--controller-ssh-placeholder",
    ]) == 0
    bundle = json.loads(capsys.readouterr().out)
    assert bundle["config"]["controller_ssh_pubkey"] == CONTROLLER_SSH_PUBKEY_MARKER


def test_cli_protects_secret_bearing_bundle_output(capsys, tmp_path):
    config_path = tmp_path / "install.json"
    config_path.write_text(json.dumps({
        "schema_version": 1,
        "fresh_install": True,
        "telegram_bot_token": "123:private-token",
        "telegram_chat_id": "chat-42",
    }))

    assert main(["build-customscript", "--config", str(config_path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--debug-raw" in captured.err
    assert "123:private-token" not in captured.err

    assert main([
        "build-customscript", "--config", str(config_path), "--debug-raw"
    ]) == 0
    raw = json.loads(capsys.readouterr().out)
    assert raw["config"]["telegram_bot_token"] == "123:private-token"


def test_customscript_source_is_not_written_outside_the_cli_output(tmp_path, monkeypatch):
    # This module is a pure renderer: it returns the command/config bundle and
    # does not create files or make network/API calls.
    monkeypatch.chdir(tmp_path)
    build_customscript_bundle(Config())
    assert not Path("remote-install-config.json").exists()
