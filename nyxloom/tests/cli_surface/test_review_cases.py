"""Parser-only probes for every reviewed Nyxloom CLI grammar candidate."""

from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path

import pytest

from cli_extended.parser import UsageError
from cli_extended.review import check_cli_surface
from nyxloom.cli_registry import harness_cli, primary_cli

PROJECT = Path(__file__).resolve().parents[2]


def _surface(cli_id: str, cli, factory: str, spec: str) -> dict:
    manifest_path = PROJECT / "docs" / f"{factory}-surface.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "id": cli_id,
        "cli": cli,
        "manifest": manifest_path,
        "manifest_data": manifest,
        "review": PROJECT / "docs" / f"{factory}-review.toml",
        "spec": PROJECT / "docs" / spec,
    }


SURFACES = (
    _surface("nyxloom", primary_cli(), "cli", "SPEC.md"),
    _surface("nyxloom-harness", harness_cli(), "harness-cli", "HARNESS-CLI-SPEC.md"),
)


def _test_id(case_id: str) -> str:
    return hashlib.sha256(case_id.encode("utf-8")).hexdigest()[:12]


def _catalog_cases(surface: dict) -> list[object]:
    manifest = surface["manifest_data"]
    candidates = {item["id"]: item for item in manifest["candidates"]}
    review = tomllib.loads(surface["review"].read_text(encoding="utf-8"))
    cases = [item for item in review.get("cases", ()) if item.get("state") == "active"]
    case_ids = {item["id"] for item in cases}
    missing = sorted(set(candidates) - case_ids)
    stale = sorted(case_ids - set(candidates))
    assert not missing and not stale, (
        f"{surface['id']} semantic catalog does not match generated surface; "
        f"missing={missing[:3]!r}, stale={stale[:3]!r}"
    )
    assert len(cases) == len(case_ids), "CLI semantic catalog repeats case IDs"
    return [
        pytest.param(
            (surface, candidates[case["id"]], case),
            id=_test_id(case["id"]),
            marks=pytest.mark.cli_case(case["id"]),
        )
        for case in sorted(cases, key=lambda item: item["id"])
    ]


def _action_for(candidate: dict, route: dict) -> dict:
    action_id = candidate["shape"].get("option_id") or candidate["shape"].get("argument_id")
    if action_id is None and candidate["members"]:
        action_id = candidate["members"][0]
    return next(action for action in route["actions"] if action["id"] == action_id)


def _parse_route(app, invocation: list[str], route_path: list[str]):
    depth = 0
    while depth < len(route_path) - 1 and route_path[depth] in app.delegates:
        app = app.delegates[route_path[depth]]
        depth += 1
    return app.parse_args(invocation[depth:])


@pytest.mark.parametrize(
    "surface",
    [pytest.param(item, id=item["id"]) for item in SURFACES],
)
def test_generated_surface_matches_registered_cli(surface: dict) -> None:
    """The committed contract must still describe the executable parser."""
    report = check_cli_surface(
        surface["cli"],
        review_path=surface["review"],
        manifest_path=surface["manifest"],
        spec_path=surface["spec"],
    )
    assert report.passed, report.render()


REVIEWED_CASES = [case for surface in SURFACES for case in _catalog_cases(surface)]


@pytest.mark.parametrize("reviewed", REVIEWED_CASES)
def test_reviewed_parser_case(reviewed: tuple) -> None:
    """Accept each reviewed minimum, spelling, choice, and positional shape."""
    surface, candidate, case = reviewed
    routes = {item["id"]: item for item in surface["manifest_data"]["routes"]}
    route = routes[candidate["route_id"]]
    parsed = _parse_route(surface["cli"], case["invocation"], route["path"])
    assert parsed.verb == route["path"][-1]

    if candidate["kind"] in {"option-choice", "argument-choice"}:
        action = _action_for(candidate, route)
        actual = getattr(parsed, action.get("dest", action.get("name")))
        expected = candidate["shape"]["choice"]
        assert actual == expected or expected in actual
    elif candidate["kind"] == "argument-shape":
        action = _action_for(candidate, route)
        actual = getattr(parsed, action["name"])
        if action.get("nargs") in {"*", "+"}:
            assert isinstance(actual, list) and len(actual) >= max(1, action["minimum_values"])
        else:
            assert actual is not None


def test_extract_debug_rejects_pi_format() -> None:
    """Pi is supported by extraction, but not by the debug subcommand."""
    with pytest.raises(UsageError, match="invalid choice"):
        harness_cli().parse_args(["extract-debug", "sample-session.jsonl", "--format", "pi"])
