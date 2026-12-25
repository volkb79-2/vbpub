"""AGC-8's reseed: every refusal the script makes, and no token value in any output."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from agctl import accounts, reseed
from agctl.config import ConfigError

SENTINEL = "sentinel-access-token-value-that-must-never-be-printed"
HEADER = "schema_version = 1\n"


def jwt(exp: int, token_marker: str = SENTINEL) -> str:
    """A structurally valid JWT whose payload carries `exp`, built without a dependency."""

    def segment(document: dict) -> str:
        raw = json.dumps(document).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{segment({'alg': 'none'})}.{segment({'exp': exp})}.{token_marker}"


def registry_of(tmp_path: Path, *elements: str) -> accounts.AccountRegistry:
    path = tmp_path / "accounts.toml"
    path.write_text(HEADER + "".join(elements), encoding="utf-8")
    return accounts.load(path)


def account(label: str, home: Path, *, credential_file: str = "auth.json") -> str:
    return (
        "[[account]]\n"
        f'label = "{label}"\n'
        f'id = "{label.split(":", 1)[1]}"\n'
        'harness = "pi"\n'
        'provider = "openai-codex"\n'
        f'auth_home = "{home}"\n'
        f'credential_file = "{credential_file}"\n'
    )


def codex_home(path: Path, *, mode: str = "chatgpt", exp: int | None = 10_000, **tokens) -> Path:
    """A codex CLI home whose auth.json carries the given mode and token shape."""

    path.mkdir(parents=True, exist_ok=True)
    body: dict = {"auth_mode": mode}
    if exp is not None or tokens:
        body["tokens"] = {
            "access_token": tokens.get("access", jwt(exp)) if exp is not None else None,
            "refresh_token": tokens.get("refresh", "refresh-value"),
            "account_id": tokens.get("account_id", "acct-1"),
        }
        if exp is None:
            body["tokens"]["access_token"] = tokens.get("access")
    (path / "auth.json").write_text(json.dumps(body), encoding="utf-8")
    return path


def pair(tmp_path: Path, **kwargs) -> tuple[accounts.AccountRegistry, Path, Path]:
    source = tmp_path / "codex-github2"
    target = tmp_path / "pi-github2"
    reg = registry_of(
        tmp_path,
        account("codex:github2", source),
        account("pi:github2", target),
    )
    return reg, source, target


def test_a_healthy_source_plans_a_write_and_reports_presence_only(tmp_path: Path):
    """The happy path: the plan is READY and states presence, never a value."""

    reg, source, target = pair(tmp_path)
    codex_home(source, exp=10_000)
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    assert planned.status == reseed.READY
    assert planned.has_access and planned.has_refresh and planned.has_account_id
    assert planned.new_expires == 10_000
    assert planned.target == target / "auth.json"
    assert SENTINEL not in json.dumps(reseed.payload(planned))
    assert SENTINEL not in reseed.describe(planned)


@pytest.mark.parametrize(
    ("prepare", "match"),
    [
        ("absent", "does not exist"),
        ("apikey", "cannot refresh"),
        ("no-tokens", "no tokens.access_token/refresh_token"),
        ("not-a-jwt", "not a JWT"),
        ("expired", "ITSELF expired"),
    ],
)
def test_every_refusal_is_named(tmp_path: Path, prepare: str, match: str):
    """Each refusal is the script's own, and each says WHAT is wrong rather than a code."""

    reg, source, _ = pair(tmp_path)
    if prepare == "absent":
        pass
    elif prepare == "apikey":
        codex_home(source, mode="apikey", exp=10_000)
    elif prepare == "no-tokens":
        source.mkdir(parents=True)
        (source / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt"}), encoding="utf-8")
    elif prepare == "not-a-jwt":
        source.mkdir(parents=True)
        (source / "auth.json").write_text(
            json.dumps(
                {"auth_mode": "chatgpt", "tokens": {"access_token": "nope", "refresh_token": "r"}}
            ),
            encoding="utf-8",
        )
    elif prepare == "expired":
        codex_home(source, exp=1_000)
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    assert planned.status == reseed.REFUSED
    assert match in (planned.reason or ""), f"{match!r} must appear in {planned.reason!r}"
    assert not planned.writes


def test_a_token_with_no_exp_claim_is_refused(tmp_path: Path):
    """A JWT without `exp` cannot produce the `expires` the pi file needs."""

    reg, source, _ = pair(tmp_path)
    source.mkdir(parents=True)
    (source / "auth.json").write_text(
        json.dumps(
            {
                "auth_mode": "chatgpt",
                "tokens": {
                    "access_token": base64.urlsafe_b64encode(
                        json.dumps({"alg": "none"}).encode()
                    ).decode().rstrip("=")
                    + "."
                    + base64.urlsafe_b64encode(json.dumps({"sub": "x"}).encode())
                    .decode()
                    .rstrip("=")
                    + ".sig",
                    "refresh_token": "r",
                },
            }
        ),
        encoding="utf-8",
    )
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    assert planned.status == reseed.REFUSED
    assert "exp" in (planned.reason or "")


def test_an_undecodable_payload_is_refused(tmp_path: Path):
    reg, source, _ = pair(tmp_path)
    source.mkdir(parents=True)
    (source / "auth.json").write_text(
        json.dumps(
            {
                "auth_mode": "chatgpt",
                "tokens": {"access_token": "a.b.c", "refresh_token": "r"},
            }
        ),
        encoding="utf-8",
    )
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    assert planned.status == reseed.REFUSED
    assert "decode" in (planned.reason or "") or "exp" in (planned.reason or "")


def test_an_unreadable_source_is_refused_with_its_error(tmp_path: Path):
    reg, source, _ = pair(tmp_path)
    source.mkdir(parents=True)
    (source / "auth.json").write_text("{not json", encoding="utf-8")
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    assert planned.status == reseed.REFUSED
    assert "cannot be read as JSON" in (planned.reason or "")


def test_the_same_account_on_both_ends_is_refused(tmp_path: Path):
    """A reseed copies a Codex home INTO a pi agent dir; one account cannot be both."""

    reg, _, _ = pair(tmp_path)
    with pytest.raises(ConfigError, match="must be different accounts"):
        reseed.plan(reg, from_label="codex:github2", to_label="codex:github2")


def test_an_account_without_an_auth_home_is_refused(tmp_path: Path):
    path = tmp_path / "accounts.toml"
    path.write_text(
        HEADER
        + '[[account]]\nlabel = "pi:keyed"\nid = "keyed"\nharness = "pi"\n'
        'provider = "opendesign"\nkey_var = "K"\n',
        encoding="utf-8",
    )
    reg = accounts.load(path)
    with pytest.raises(ConfigError, match="auth_home"):
        reseed._auth_path(reg.accounts["pi:keyed"], "target")


def test_apply_writes_a_0600_file_inside_a_0700_directory_and_keeps_other_providers(tmp_path: Path):
    """The write keeps a login it was not asked about, and never leaves a partial file."""

    reg, source, target = pair(tmp_path)
    codex_home(source, exp=10_000)
    target.mkdir(parents=True)
    (target / "auth.json").write_text(
        json.dumps({"other-provider": {"access": "keep-me"}}), encoding="utf-8"
    )
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    wrote = reseed.apply(planned)
    assert wrote == str(target / "auth.json")
    document = json.loads((target / "auth.json").read_text(encoding="utf-8"))
    assert "other-provider" in document, "a reseed must not erase another provider's login"
    assert document[reseed.PROVIDER]["type"] == "oauth"
    assert document[reseed.PROVIDER]["expires"] == 10_000_000, "expires is stored in MILLISECONDS"
    assert oct((target / "auth.json").stat().st_mode & 0o777) == "0o600"
    assert oct(target.stat().st_mode & 0o777) == "0o700"
    assert not (target / "auth.json.tmp").exists(), "the temp file must be replaced, not left"


def test_apply_refuses_a_plan_that_is_not_ready(tmp_path: Path):
    """A refusal is applied by FIXING THE SOURCE, never by forcing the write."""

    reg, source, _ = pair(tmp_path)
    codex_home(source, mode="apikey", exp=10_000)
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    with pytest.raises(ConfigError, match="refusing to apply"):
        reseed.apply(planned)


def test_apply_reports_the_old_expiry_normalised_from_milliseconds(tmp_path: Path):
    """The previous file stores milliseconds; the plan reports seconds either way."""

    reg, source, target = pair(tmp_path)
    codex_home(source, exp=20_000)
    target.mkdir(parents=True)
    # A REAL millisecond epoch: the sniff is `> 1e12`, so a small number is read as
    # seconds (which is what the predecessor wrote), exactly as the script sniffs.
    (target / "auth.json").write_text(
        json.dumps({reseed.PROVIDER: {"expires": 1_700_000_000_000}}), encoding="utf-8"
    )
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    assert planned.old_expires == 1_700_000_000
    seconds_stored = target / "auth.json"
    seconds_stored.write_text(
        json.dumps({reseed.PROVIDER: {"expires": 5_000}}), encoding="utf-8"
    )
    assert reseed.plan(
        reg, from_label="codex:github2", to_label="pi:github2", now=9_000
    ).old_expires == 5_000


def test_an_unreadable_or_odd_existing_target_yields_no_old_expiry(tmp_path: Path):
    reg, source, target = pair(tmp_path)
    codex_home(source, exp=10_000)
    for body in ("{broken", json.dumps([1]), json.dumps({"openai-codex": {"expires": "x"}})):
        target.mkdir(parents=True, exist_ok=True)
        (target / "auth.json").write_text(body, encoding="utf-8")
        planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
        assert planned.old_expires is None


def test_describe_and_payload_carry_the_refusal_and_the_expiries(tmp_path: Path):
    reg, source, target = pair(tmp_path)
    codex_home(source, mode="apikey", exp=10_000)
    refused = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    assert "refused" in reseed.describe(refused)
    assert "cannot refresh" in reseed.describe(refused)
    document = reseed.payload(refused)
    assert document["schema"] == "agctl-auth-reseed/1"
    assert document["status"] == reseed.REFUSED
    assert document["applied"] is False


def test_the_ready_report_names_both_expiries_and_the_incomplete_case(tmp_path: Path):
    """An INCOMPLETE account id is stated as such rather than omitted."""

    reg, source, target = pair(tmp_path)
    codex_home(source, exp=10_000, account_id="")
    target.mkdir(parents=True)
    (target / "auth.json").write_text(
        json.dumps({reseed.PROVIDER: {"expires": 5_000}}), encoding="utf-8"
    )
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    text = reseed.describe(planned)
    assert "INCOMPLETE" in text
    assert "old expires:" in text and "new expires:" in text
    assert SENTINEL not in text


def test_the_cli_plans_by_default_and_writes_only_with_apply(tmp_path: Path, monkeypatch):
    """Dry-run is the default: an omitted flag must not overwrite a working login."""

    import argparse

    from agctl import cli as agcli
    from agctl import config as ag_config

    class Output:
        def __init__(self):
            self.values = []

        def primary(self, value):
            self.values.append(value)

    class Runtime:
        def __init__(self, json_mode=False):
            self.json_mode = json_mode
            self.output = Output()

    config = ag_config.Config(
        home=tmp_path / "home", runs_dirs=(tmp_path / "runs",), state_dirs=(),
        repo_state_dir=None, peers_dir=tmp_path / "peers", gate_lock_dir=tmp_path / "locks",
        remote_gate_out=tmp_path / "gates", toml_path=tmp_path / "agctl.toml",
        toml_state="absent", toml_legacy_dirs=(),
    )
    registry, source, target = pair(tmp_path)
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "accounts.toml").write_text(
        HEADER + account("codex:github2", source) + account("pi:github2", target),
        encoding="utf-8",
    )
    monkeypatch.setattr(agcli.ag_config, "load", lambda *a: config)
    codex_home(source, exp=10_000_000_000)

    args = argparse.Namespace(
        registry=None, from_account="codex:github2", to_account="pi:github2", apply=False
    )
    runtime = Runtime()
    assert agcli.auth_reseed_view(args, runtime) == 0
    assert not (target / "auth.json").exists(), "the default must write NOTHING"
    assert "ready" in runtime.output.values[-1]

    args.apply = True
    args_registry = args.registry
    assert args_registry is None
    assert agcli.auth_reseed_view(args, runtime) == 0
    assert (target / "auth.json").exists(), "--apply is what writes"
    assert "WROTE" in runtime.output.values[-1]


def test_the_cli_exits_2_on_a_refusal_and_never_writes(tmp_path: Path, monkeypatch):
    import argparse

    from agctl import cli as agcli
    from agctl import config as ag_config

    class Output:
        def __init__(self):
            self.values = []

        def primary(self, value):
            self.values.append(value)

    class Runtime:
        json_mode = True

        def __init__(self):
            self.output = Output()

    config = ag_config.Config(
        home=tmp_path / "home", runs_dirs=(tmp_path / "runs",), state_dirs=(),
        repo_state_dir=None, peers_dir=tmp_path / "peers", gate_lock_dir=tmp_path / "locks",
        remote_gate_out=tmp_path / "gates", toml_path=tmp_path / "agctl.toml",
        toml_state="absent", toml_legacy_dirs=(),
    )
    _, source, target = pair(tmp_path)
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "accounts.toml").write_text(
        HEADER + account("codex:github2", source) + account("pi:github2", target),
        encoding="utf-8",
    )
    monkeypatch.setattr(agcli.ag_config, "load", lambda *a: config)
    codex_home(source, mode="apikey", exp=10_000_000_000)
    args = argparse.Namespace(
        registry=None, from_account="codex:github2", to_account="pi:github2", apply=True
    )
    runtime = Runtime()
    assert agcli.auth_reseed_view(args, runtime) == 2
    assert runtime.output.values[-1]["status"] == "refused"
    assert runtime.output.values[-1]["applied"] is False
    assert not (target / "auth.json").exists(), "a refusal must write nothing"


def test_apply_fresh_when_the_target_holds_a_non_object(tmp_path: Path):
    """A target that is valid JSON but not an object is replaced, not merged into."""

    reg, source, target = pair(tmp_path)
    codex_home(source, exp=10_000)
    target.mkdir(parents=True)
    (target / "auth.json").write_text("[]", encoding="utf-8")
    planned = reseed.plan(reg, from_label="codex:github2", to_label="pi:github2", now=9_000)
    reseed.apply(planned)
    assert json.loads((target / "auth.json").read_text(encoding="utf-8"))[reseed.PROVIDER]


def test_describe_omits_an_expiry_it_does_not_have():
    """A READY plan with no old expiry prints only the one it has."""

    planned = reseed.Plan(
        status=reseed.READY, reason=None, source=Path("/s"), target=Path("/t"),
        has_access=True, has_refresh=True, has_account_id=True,
        new_expires=None, old_expires=5_000, source_mode="chatgpt",
    )
    text = reseed.describe(planned)
    assert "old expires:" in text
    assert "new expires:" not in text
