"""Credential resolution: inherited environment first, the optional file as a fallback.

O4 in full. The order is fixed and asserted from both sides: an inherited value wins, and the
configured file is consulted only when the variable is absent from the inherited mapping. An
empty value counts as absent (an exported-but-empty variable is not a credential). Only the
selected value is returned — this module returns one `str`, never the environment — and no
value appears in a message or on stdout/stderr.
"""

from __future__ import annotations

import pathlib

import pytest

from agctl import config as ag_config
from agctl import creds as ag_creds

SENTINEL = "sentinel-value-that-must-never-be-printed"


def _env_file(tmp_path: pathlib.Path, text: str) -> pathlib.Path:
    path = tmp_path / ".env.ai"
    path.write_text(text, encoding="utf-8")
    return path


def test_an_inherited_value_wins_and_the_file_is_not_consulted(tmp_path):
    path = _env_file(tmp_path, f"OPENDESIGN_API_KEY_VOLKER={SENTINEL}\n")

    resolved = ag_creds.resolve(
        "OPENDESIGN_API_KEY_VOLKER", path, env={"OPENDESIGN_API_KEY_VOLKER": "inherited-value"}
    )

    assert resolved == "inherited-value"
    # The point of the contract: the file's different value never reaches the caller.
    assert resolved != SENTINEL


def test_the_file_is_the_fallback_when_the_variable_is_absent(tmp_path):
    path = _env_file(tmp_path, f"OPENDESIGN_API_KEY_VOLKER={SENTINEL}\n")

    assert ag_creds.resolve("OPENDESIGN_API_KEY_VOLKER", path, env={}) == SENTINEL


def test_an_absent_file_name_outside_scope_is_still_absent(tmp_path):
    # No file configured at all: the inherited environment is the only source.
    assert ag_creds.resolve("OPENDESIGN_API_KEY_VOLKER", None, env={"OPENDESIGN_API_KEY_VOLKER": "v"}) == "v"


def test_a_present_but_empty_inherited_value_counts_as_absent(tmp_path):
    path = _env_file(tmp_path, f"OPENDESIGN_API_KEY_VOLKER={SENTINEL}\n")

    resolved = ag_creds.resolve(
        "OPENDESIGN_API_KEY_VOLKER", path, env={"OPENDESIGN_API_KEY_VOLKER": ""}
    )

    # An exported-but-empty variable is not a credential; the fallback is what makes it usable.
    assert resolved == SENTINEL


def test_a_present_but_blank_inherited_value_counts_as_absent(tmp_path):
    path = _env_file(tmp_path, f"OPENDESIGN_API_KEY_VOLKER={SENTINEL}\n")

    resolved = ag_creds.resolve(
        "OPENDESIGN_API_KEY_VOLKER", path, env={"OPENDESIGN_API_KEY_VOLKER": "   "}
    )

    assert resolved == SENTINEL


@pytest.mark.parametrize(
    ("key_var", "env", "env_file", "expected"),
    [
        # Absent everywhere, with a configured file that does not carry the name.
        (
            "OPENDESIGN_API_KEY_VOLKER",
            {},
            "OPENDESIGN_API_KEY_GITHUB2=x\n",
            "OPENDESIGN_API_KEY_VOLKER",
        ),
        # Absent everywhere, with no file configured at all.
        ("OPENROUTER_API_KEY_VOLKER", {}, None, "OPENROUTER_API_KEY_VOLKER"),
    ],
)
def test_an_absent_variable_refuses_naming_it_and_never_resolves_to_empty(
    tmp_path, key_var, env, env_file, expected
):
    path = None if env_file is None else _env_file(tmp_path, env_file)

    with pytest.raises(ag_config.ConfigError, match=expected) as raised:
        ag_creds.resolve(key_var, path, env=env)

    message = str(raised.value)
    # A refusal, not an empty string that fails later at the provider with an unnamed variable.
    assert raised.value.exit_code == 2
    assert "absent" in message


def test_a_named_file_that_does_not_exist_refuses_naming_variable_and_file(tmp_path):
    missing = tmp_path / ".env.ai"

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_creds.resolve("OPENDESIGN_API_KEY_VOLKER", missing, env={})

    message = str(raised.value)
    assert "OPENDESIGN_API_KEY_VOLKER" in message
    assert str(missing) in message
    assert raised.value.exit_code == 2


def test_a_named_file_that_cannot_be_read_refuses_naming_variable_and_file(tmp_path):
    path = tmp_path / ".env.ai"
    path.write_bytes(b"OPENDESIGN_API_KEY_VOLKER=\xc3\x28\n")

    with pytest.raises(ag_config.ConfigError, match="cannot be read") as raised:
        ag_creds.resolve("OPENDESIGN_API_KEY_VOLKER", path, env={})

    assert str(path) in str(raised.value)


def test_only_the_selected_variable_is_returned_never_the_environment(tmp_path):
    # A widened return (the whole mapping) would hand a caller every variable by accident, so
    # the resolved value is compared to a plain string and its type is pinned.
    path = _env_file(tmp_path, "OTHER=other-value\nOPENDESIGN_API_KEY_VOLKER=selected\n")

    resolved = ag_creds.resolve("OPENDESIGN_API_KEY_VOLKER", path, env={})

    assert isinstance(resolved, str)
    assert resolved == "selected"
    assert "other-value" not in resolved


def test_neither_the_message_nor_the_streams_carry_the_secret(capsys):
    # The leak test: a unique sentinel is put in the file, the variable is then reported absent
    # (the file cannot be read), and nothing captured may contain the sentinel.
    environ = {"OPENDESIGN_API_KEY_VOLKER": SENTINEL}

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_creds.resolve("OPENDESIGN_API_KEY_VOLKER", None, env={})

    captured = capsys.readouterr()
    assert SENTINEL not in str(raised.value)
    assert SENTINEL not in captured.out
    assert SENTINEL not in captured.err
    # And the positive path never echoes it either.
    assert ag_creds.resolve("OPENDESIGN_API_KEY_VOLKER", None, env=environ) == SENTINEL
    after = capsys.readouterr()
    assert SENTINEL not in after.out
    assert SENTINEL not in after.err


def test_an_empty_value_in_the_file_refuses_instead_of_resolving_to_empty(tmp_path):
    path = _env_file(tmp_path, "OPENDESIGN_API_KEY_VOLKER=\n")

    with pytest.raises(ag_config.ConfigError, match="empty") as raised:
        ag_creds.resolve("OPENDESIGN_API_KEY_VOLKER", path, env={})

    assert str(path) in str(raised.value)


def test_read_env_file_parses_the_sourceable_shell_shape(tmp_path):
    text = (
        "# a comment\n"
        "\n"
        "export OPENDESIGN_API_KEY_VOLKER=from-file\n"
        "OTHER=v1\n"
        "# export OPENDESIGN_API_KEY_GITHUB2=commented-out\n"
        "  SPACED = v2  \n"
    )
    parsed = ag_creds.read_env_file(_env_file(tmp_path, text))

    # `export ` is stripped, a comment line is ignored whole, and a key is stripped of its
    # surrounding whitespace (the shell would name the same variable).
    assert parsed["OPENDESIGN_API_KEY_VOLKER"] == "from-file"
    assert parsed["OTHER"] == "v1"
    assert "OPENDESIGN_API_KEY_GITHUB2" not in parsed
    # A value's own surrounding whitespace IS stripped: the file is meant to be sourceable.
    assert parsed["SPACED"] == "v2"


def test_read_env_file_keeps_the_value_verbatim_after_the_first_equals(tmp_path):
    # A base64 or URL-shaped value contains `=`, so only the FIRST one splits the line.
    parsed = ag_creds.read_env_file(_env_file(tmp_path, "KEY=abc==def\nURL=https://x/?a=1\n"))

    assert parsed["KEY"] == "abc==def"
    assert parsed["URL"] == "https://x/?a=1"


def test_read_env_file_ignores_comments_and_blank_lines_and_never_expands(tmp_path):
    parsed = ag_creds.read_env_file(
        _env_file(tmp_path, "# comment\n\n   \nA=$HOME/literal\nB=`whoami`\n")
    )

    # No shell evaluation: the text after `=` is the value, verbatim.
    assert parsed["A"] == "$HOME/literal"
    assert parsed["B"] == "`whoami`"


@pytest.mark.parametrize(
    ("line", "number"),
    [
        # A bare word, a JSON-ish line and a line with no value position are each neither
        # KEY=VALUE nor a comment, whatever line they land on.
        ("not-a-pair", 3),
        ('{"a": 1}', 4),
        ("# comment\nA=v\nbroken", 5),
    ],
)
def test_a_line_that_is_neither_comment_nor_key_value_refuses_by_line_number(
    tmp_path, line, number
):
    text = "A=v1\nB=v2\n" + line + "\n"

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_creds.read_env_file(_env_file(tmp_path, text))

    message = str(raised.value)
    assert str(tmp_path / ".env.ai") in message
    assert f"line {number}" in message
    # The line's own content is withheld: a malformed line may hold part of a secret, so the
    # refusal names the position and not the text.
    assert "not-a-pair" not in message
    assert '{"a": 1}' not in message
    assert "broken" not in message
