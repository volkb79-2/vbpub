"""B088 -- a resume record's identity now includes what JUDGED the mutant.

`candidate_id` folds the mutation: path, source bytes, byte span,
replacement, operator. Nothing in it depended on the test command or the
content of the test files that command collects, so a mutant's source bytes
were "the same mutant" whether or not the suite judging them had just gained
the assertion that kills them. `--resume` therefore replayed the prior
`survived` verdict for a candidate a real, test-only fix had just killed --
measured twice in one week, in two repositories (dstdns
`worker-execution-admission-r2-flips`, 2026-09-09; vbpub nyxloom
`session-extract`, 2026-09-10).

This file measures the fix on three levels:

* `isolation._manifest_sha256` -- the content digest of the judged tree;
* `mutation.judge_sha256` -- that digest combined with the resolved command;
* two REAL repositories running the REAL CLI, where a strengthened test file
  genuinely flips a candidate from `survived` to `killed` across a
  `--resume`, and where an unchanged suite still resumes exactly as B066
  documents.

Boundary values are named rather than assumed (nyxloom
`reference/TESTING-METHODOLOGY.md`, "Definition of done"): zero entries, one
entry, identical content at a different path, content-identical-but-touched,
an empty argv, an empty environment, and a lane whose argv names no path at
all.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest
from conftest import GitRepo, make_lane, make_plan, zero_resource_limit_evidence_dict

from assay import (
    isolation,
    liveness,
    mutation,
    mutation_store,
    mutation_witness,
    observer_windows,
)
from assay.cli import main
from assay.errors import Outcome, ReasonCode
from assay.mutation import MutationStateError, judge_sha256
from assay.resource_limits import ResourceLimitCounters


@pytest.fixture(autouse=True)
def _stable_resource_counters_for_identity_campaigns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep these synthetic campaigns independent of the host cgroup layout.

    This module tests mutation-state identity and resume behavior, not B145's
    cgroup reader. Its temporary Git repositories have no real lane cgroup;
    resource-observer and native-reader behavior is covered separately.
    """
    zero = ResourceLimitCounters(
        pids_max=0,
        memory_oom=0,
        memory_max=0,
        memory_oom_kill=0,
        memory_oom_group_kill=0,
    )
    monkeypatch.setattr(mutation, "_read_candidate_resource_counters", lambda: zero)


# --- the tree digest ----------------------------------------------------------


def _entry(path: str, oid: str, *, mode: str | None = None, target: str | None = None):
    return isolation._Entry(
        path=PurePosixPath(path),
        mode=isolation._MODE_REGULAR if mode is None else mode,
        oid=oid,
        size=1,
        target=target,
    )


def _manifest(*entries, omitted: tuple[str, ...] = ()):
    return isolation._Manifest(
        entries=tuple(entries),
        directories=(),
        omitted=tuple(PurePosixPath(path) for path in omitted),
    )


def test_an_empty_tree_digests_to_a_stable_value():
    """Boundary: ZERO entries. A degenerate manifest must still produce one
    stable digest rather than an empty string, a crash, or a value that
    happens to equal some other manifest's."""
    first = isolation._manifest_sha256(_manifest())
    assert first == isolation._manifest_sha256(_manifest())
    assert len(first) == 64
    assert first != isolation._manifest_sha256(_manifest(_entry("a.py", "a" * 40)))


def test_a_single_entry_tree_digests_to_a_stable_value():
    """Boundary: ONE entry -- the smallest non-degenerate suite, and the
    shape every "did anything change" comparison below is built on."""
    digest = isolation._manifest_sha256(_manifest(_entry("tests/one.py", "a" * 40)))
    assert digest == isolation._manifest_sha256(
        _manifest(_entry("tests/one.py", "a" * 40))
    )


def test_changed_file_content_changes_the_tree_digest():
    """The B088 case in miniature: same path, different bytes (a different
    Git object id IS different bytes) -- a different judge."""
    assert isolation._manifest_sha256(
        _manifest(_entry("tests/t.py", "a" * 40))
    ) != isolation._manifest_sha256(_manifest(_entry("tests/t.py", "b" * 40)))


def test_identical_content_at_a_different_path_is_a_different_tree():
    """DECIDED AND DOCUMENTED, not left implicit: moving a file with its
    bytes intact is a DIFFERENT judging suite.

    The test runner collects, imports and names tests BY PATH -- a
    `conftest.py` applies to its own directory and nowhere else, a pytest
    node id leads with the file path, and `-k`/`--deselect` match spellings.
    A file whose bytes are unchanged but whose path moved can therefore judge
    differently, so it must not be treated as the same judge. The opposite
    choice (content-only, path-blind) would be unsound in exactly the
    direction this whole item exists to close: it would keep trusting a
    verdict after a `git mv` that changed which tests run.
    """
    assert isolation._manifest_sha256(
        _manifest(_entry("tests/a.py", "a" * 40))
    ) != isolation._manifest_sha256(_manifest(_entry("tests/b.py", "a" * 40)))


def test_a_changed_file_mode_changes_the_tree_digest():
    """An executable bit is behaviour, not decoration: a judge script that
    stops being executable judges differently."""
    assert isolation._manifest_sha256(
        _manifest(_entry("tests/run.sh", "a" * 40))
    ) != isolation._manifest_sha256(
        _manifest(_entry("tests/run.sh", "a" * 40, mode=isolation._MODE_EXECUTABLE))
    )


def test_a_changed_symlink_target_changes_the_tree_digest():
    assert isolation._manifest_sha256(
        _manifest(_entry("tests/link", "a" * 40, mode=isolation._MODE_SYMLINK, target="x"))
    ) != isolation._manifest_sha256(
        _manifest(_entry("tests/link", "a" * 40, mode=isolation._MODE_SYMLINK, target="y"))
    )


def test_declared_omissions_participate_in_the_tree_digest():
    """An omitted leaf is absent from the materialized worktree, so the set
    of omissions is part of what the suite actually sees."""
    entries = (_entry("tests/t.py", "a" * 40),)
    assert isolation._manifest_sha256(
        _manifest(*entries)
    ) != isolation._manifest_sha256(_manifest(*entries, omitted=("danger/link",)))


def test_omitted_identity_filter_preserves_the_legacy_tree_digest():
    """B092's omitted-key compatibility promise is byte-for-byte, not merely
    semantic: the old whole-tree serialization remains the default path."""
    manifest = _manifest(
        _entry("src/app.py", "a" * 40),
        _entry("tests/test_app.py", "b" * 40),
        omitted=("danger/link",),
    )
    assert isolation._manifest_sha256(manifest) == (
        "cf62f90ce6217e7fac362d8385d19c7ad15e59da080314fca4435db1d1b2d9b9"
    )


def test_identity_filter_changes_only_matching_tree_content():
    """B092: report-only changes are ignored, but an included source change
    still invalidates the judging suite, including when both change together.
    """
    base = _manifest(
        _entry("src/app.py", "a" * 40),
        _entry("nyxloom-trove/reports/run.md", "b" * 40),
    )
    report_changed = _manifest(
        _entry("src/app.py", "a" * 40),
        _entry("nyxloom-trove/reports/run.md", "c" * 40),
    )
    both_changed = _manifest(
        _entry("src/app.py", "d" * 40),
        _entry("nyxloom-trove/reports/run.md", "c" * 40),
    )
    filtered = ("nyxloom-trove/**",)
    assert isolation._manifest_sha256(base, identity_exclude=filtered) == (
        isolation._manifest_sha256(report_changed, identity_exclude=filtered)
    )
    assert isolation._manifest_sha256(base, identity_exclude=filtered) != (
        isolation._manifest_sha256(both_changed, identity_exclude=filtered)
    )


def test_identity_filter_is_case_sensitive_and_filters_omitted_paths():
    manifest = _manifest(
        _entry("nyxloom-trove/reports/run.md", "a" * 40),
        _entry("NYXLOOM-TROVE/reports/run.md", "b" * 40),
        omitted=("nyxloom-trove/unsafe-link",),
    )
    filtered = ("nyxloom-trove/**",)
    changed_case = _manifest(
        _entry("nyxloom-trove/reports/run.md", "a" * 40),
        _entry("NYXLOOM-TROVE/reports/run.md", "c" * 40),
        omitted=("nyxloom-trove/unsafe-link",),
    )
    assert isolation._manifest_sha256(manifest, identity_exclude=filtered) != (
        isolation._manifest_sha256(changed_case, identity_exclude=filtered)
    )
    assert isolation._manifest_sha256(
        _manifest(_entry("src/app.py", "a" * 40), omitted=("nyxloom-trove/x",)),
        identity_exclude=filtered,
    ) == isolation._manifest_sha256(
        _manifest(_entry("src/app.py", "a" * 40)),
        identity_exclude=filtered,
    )


def test_explicit_empty_identity_filter_is_a_new_identity_domain():
    manifest = _manifest(_entry("tests/test_app.py", "a" * 40))
    assert isolation._manifest_sha256(manifest) != isolation._manifest_sha256(
        manifest, identity_exclude=()
    )
    assert isolation._manifest_sha256(manifest, identity_exclude=()) != (
        isolation._manifest_sha256(
            _manifest(_entry("tests/test_app.py", "b" * 40)),
            identity_exclude=(),
        )
    )


def test_entry_order_does_not_reach_the_tree_digest():
    """A property, stated over a real permutation rather than asserted: the
    digest answers "what is in this tree", never "in what order did the walk
    happen to yield it"."""
    entries = [
        _entry("z.py", "c" * 40),
        _entry("a.py", "a" * 40),
        _entry("m/n.py", "b" * 40),
    ]
    forward = isolation._manifest_sha256(_manifest(*entries))
    assert forward == isolation._manifest_sha256(_manifest(*reversed(entries)))
    assert forward == isolation._manifest_sha256(_manifest(entries[1], entries[2], entries[0]))


def test_the_tree_serialization_cannot_be_forged_by_field_injection():
    """Injectivity, attacked rather than assumed.

    The serialization joins fields with `\\0`. Git itself forbids `\\0` in a
    path, so this is safe in practice -- but a hand-built manifest can still
    put one there, and if the joiner were the only thing separating fields, a
    crafted path could impersonate a different manifest entirely. Fixed
    four-field arity plus length-prefixed sections is what makes that
    impossible; this is the test that would fail if either were dropped.
    """
    crafted = _manifest(
        _entry("a.py\x00100644\x00" + "b" * 40 + "\x00", "a" * 40),
    )
    honest = _manifest(
        _entry("a.py", "b" * 40),
        _entry("a.py", "a" * 40),
    )
    assert isolation._manifest_sha256(crafted) != isolation._manifest_sha256(honest)

    # The same attack across the section boundary: an "omitted" path that
    # spells out what an extra entry would have contributed.
    assert isolation._manifest_sha256(
        _manifest(_entry("a.py", "a" * 40), omitted=("b.py",))
    ) != isolation._manifest_sha256(
        _manifest(_entry("a.py", "a" * 40), _entry("b.py", "0" * 40))
    )


# --- the judge identity -------------------------------------------------------


def _plan(*, argv=("pytest", "tests"), env=None, passthrough=(), prefix="."):
    lane = make_lane(
        argv=tuple(argv),
        env={} if env is None else dict(env),
        env_passthrough=tuple(passthrough),
    )
    return make_plan(
        lane,
        project_prefix=prefix,
        passthrough_source={name: f"value-of-{name}" for name in passthrough},
    )


def test_the_judge_identity_is_stable_for_identical_inputs():
    plan = _plan()
    assert judge_sha256(tree_sha256="a" * 64, plan=plan) == judge_sha256(
        tree_sha256="a" * 64, plan=plan
    )


def test_a_different_tree_is_a_different_judge():
    plan = _plan()
    assert judge_sha256(tree_sha256="a" * 64, plan=plan) != judge_sha256(
        tree_sha256="b" * 64, plan=plan
    )


def test_a_different_argv_is_a_different_judge():
    """Same tree, narrowed selection: `-k` or a shorter test-file list means
    a mutant is judged by fewer tests than the record was produced under."""
    base = judge_sha256(tree_sha256="a" * 64, plan=_plan())
    assert base != judge_sha256(
        tree_sha256="a" * 64, plan=_plan(argv=("pytest", "tests", "-k", "frozen"))
    )
    assert base != judge_sha256(tree_sha256="a" * 64, plan=_plan(argv=("pytest",)))


def test_argv_order_is_part_of_the_judge_identity():
    assert judge_sha256(
        tree_sha256="a" * 64, plan=_plan(argv=("pytest", "a", "b"))
    ) != judge_sha256(tree_sha256="a" * 64, plan=_plan(argv=("pytest", "b", "a")))


def test_an_empty_argv_is_accepted_and_distinct():
    """Boundary: ZERO argv entries. A hand-built plan can carry one; the
    digest must neither crash nor collide with a one-element argv."""
    empty = judge_sha256(tree_sha256="a" * 64, plan=_plan(argv=()))
    assert len(empty) == 64
    assert empty != judge_sha256(tree_sha256="a" * 64, plan=_plan(argv=("",)))


def test_a_different_declared_environment_is_a_different_judge():
    """A verdict produced under a different DECLARED `PYTHONPATH` is not
    evidence about this run -- it may not even have imported the same
    package. Declared values are committed lane configuration, so folding
    them by value is both sound and reproducible."""
    assert judge_sha256(
        tree_sha256="a" * 64, plan=_plan(env={"PYTHONPATH": "src"})
    ) != judge_sha256(tree_sha256="a" * 64, plan=_plan(env={"PYTHONPATH": "lib"}))


def test_a_changed_passthrough_value_is_a_different_judge():
    """B142 review repair: a resumed candidate cannot be certified under a
    different credential/DSN than the one that produced its saved outcome.
    Only the value fingerprint enters the identity; the raw value does not.
    """
    first = _plan(passthrough=("P165_PHYSICAL_REPO_ROOT",))
    second = make_plan(
        make_lane(argv=("pytest", "tests"), env={}, env_passthrough=("P165_PHYSICAL_REPO_ROOT",)),
        passthrough_source={"P165_PHYSICAL_REPO_ROOT": "/a/completely/different/worktree"},
    )
    assert first.env_effective != second.env_effective, "the fixture must differ by value"
    assert judge_sha256(tree_sha256="a" * 64, plan=first) != judge_sha256(
        tree_sha256="a" * 64, plan=second
    )


def test_absent_and_empty_passthrough_pythonpath_are_different_judges():
    lane = make_lane(argv=("pytest", "tests"), env={}, env_passthrough=("PYTHONPATH",))
    absent = make_plan(lane, passthrough_source={})
    empty = make_plan(lane, passthrough_source={"PYTHONPATH": ""})
    assert judge_sha256(tree_sha256="a" * 64, plan=absent) != judge_sha256(
        tree_sha256="a" * 64, plan=empty
    )


def test_surrogateescaped_passthrough_bytes_have_a_stable_judge_identity():
    """POSIX environment values can carry non-UTF-8 bytes, represented by
    Python's surrogateescape range. Hash their original bytes rather than
    crashing while constructing an R2 resume identity."""
    value = "dsn-\udcff-value"
    lane = make_lane(argv=("pytest",), env={}, env_passthrough=("DSN",))
    first = make_plan(lane, passthrough_source={"DSN": value})
    same = make_plan(lane, passthrough_source={"DSN": value})
    other = make_plan(lane, passthrough_source={"DSN": "dsn-\udcfe-value"})

    digest = judge_sha256(tree_sha256="a" * 64, plan=first)
    assert digest == judge_sha256(tree_sha256="a" * 64, plan=same)
    assert digest != judge_sha256(tree_sha256="a" * 64, plan=other)


def test_component_digests_accept_surrogateescaped_passthrough_values():
    """Component metadata hashes the same original POSIX bytes as the judge."""
    lane = make_lane(argv=("pytest",), env={}, env_passthrough=("DSN",))
    plan = make_plan(lane, passthrough_source={"DSN": "dsn-\udcff-value"})
    components = {}

    judge_sha256(tree_sha256="a" * 64, plan=plan, _component_digests=components)

    assert components["passthrough_names"] == ["DSN"]
    assert len(components["passthrough_other_values_sha256"]) == 64


def test_infrastructure_values_are_hashed_unless_fact_opts_out():
    lane = make_lane(argv=("pytest",), env={}, env_passthrough=())
    first = make_plan(lane, passthrough_source={})
    first = replace(
        first,
        env_effective={"NETWORK": "secret-a"},
        pre_injection_env_effective={"NETWORK": "secret-a"},
        infrastructure_identity_names=("NETWORK",),
    )
    second = replace(
        first,
        env_effective={"NETWORK": "secret-b"},
        pre_injection_env_effective={"NETWORK": "secret-b"},
    )
    a_components = {}
    b_components = {}
    a = judge_sha256(
        tree_sha256="a" * 64,
        plan=first,
        infrastructure_identity_sha256={"NETWORK": hashlib.sha256(b"secret-a").hexdigest()},
        _component_digests=a_components,
    )
    b = judge_sha256(
        tree_sha256="a" * 64,
        plan=second,
        infrastructure_identity_sha256={"NETWORK": hashlib.sha256(b"secret-b").hexdigest()},
        _component_digests=b_components,
    )
    assert a != b
    assert "secret-a" not in repr(a_components)
    assert "secret-b" not in repr(b_components)
    assert "infrastructure_values_sha256" in a_components
    assert judge_sha256(
        tree_sha256="a" * 64,
        plan=first,
        infrastructure_identity_sha256={"NETWORK": hashlib.sha256(b"secret-a").hexdigest()},
        infrastructure_identity_opt_outs=("NETWORK",),
    ) == judge_sha256(
        tree_sha256="a" * 64,
        plan=second,
        infrastructure_identity_sha256={"NETWORK": hashlib.sha256(b"secret-b").hexdigest()},
        infrastructure_identity_opt_outs=("NETWORK",),
    )


def test_declared_infrastructure_fact_requires_digest():
    plan = replace(
        _plan(),
        env_effective={"NETWORK": "configured"},
        infrastructure_identity_names=("NETWORK",),
    )
    with pytest.raises(ValueError, match="missing SHA-256 digests: NETWORK"):
        judge_sha256(tree_sha256="a" * 64, plan=plan)


def test_declared_infrastructure_fact_requires_effective_environment_name():
    plan = replace(
        _plan(),
        env_effective={},
        infrastructure_identity_names=("NETWORK",),
    )
    with pytest.raises(ValueError, match="absent from the effective environment: NETWORK"):
        judge_sha256(
            tree_sha256="a" * 64,
            plan=plan,
            infrastructure_identity_sha256={"NETWORK": hashlib.sha256(b"x").hexdigest()},
        )


def test_infrastructure_identity_digest_must_be_sha256_hex():
    plan = replace(
        _plan(),
        env_effective={"NETWORK": "configured"},
        infrastructure_identity_names=("NETWORK",),
    )
    with pytest.raises(ValueError, match="infrastructure identity values must be SHA-256 hex digests"):
        judge_sha256(
            tree_sha256="a" * 64,
            plan=plan,
            infrastructure_identity_sha256={"NETWORK": "not-a-digest"},
        )


def test_infrastructure_digest_requires_pre_injection_environment():
    plan = replace(
        _plan(),
        env_effective={"NETWORK": "configured"},
        pre_injection_env_effective=None,
        infrastructure_identity_names=("NETWORK",),
    )
    with pytest.raises(ValueError, match="pre-injection environment is required"):
        mutation._infrastructure_identity_digests(plan)


def test_infrastructure_digest_requires_declared_value_before_injection():
    plan = replace(
        _plan(),
        env_effective={"NETWORK": "injected"},
        pre_injection_env_effective={},
        infrastructure_identity_names=("NETWORK",),
    )
    with pytest.raises(ValueError, match="absent from the pre-injection environment: NETWORK"):
        mutation._infrastructure_identity_digests(plan)


def test_infrastructure_digest_of_a_pre_injection_value_reaches_the_effective_refusal():
    # (B620) The lane digests the pre-injection value first and hands that
    # result to the judge, so exercise the composition rather than each half.
    value = "distinctive-network-value-9f2c"
    plan = replace(
        _plan(),
        env_effective={},
        pre_injection_env_effective={"NETWORK": value},
        infrastructure_identity_names=("NETWORK",),
    )
    digests = mutation._infrastructure_identity_digests(plan)
    assert set(digests) == {"NETWORK"}
    assert digests["NETWORK"] == hashlib.sha256(value.encode()).hexdigest()

    with pytest.raises(ValueError, match="absent from the effective environment: NETWORK") as error:
        judge_sha256(
            tree_sha256="a" * 64,
            plan=plan,
            infrastructure_identity_sha256=digests,
        )
    assert value not in str(error.value)
    assert digests["NETWORK"] not in str(error.value)


def test_a_supplied_infrastructure_digest_is_consumed_by_the_judge_digest():
    # (B625) With the name present in the effective environment the missing
    # environment refusal cannot fire first, so these see the digests argument.
    plan = replace(
        _plan(),
        env_effective={"NETWORK": "configured"},
        infrastructure_identity_names=("NETWORK",),
    )
    with pytest.raises(ValueError, match="missing SHA-256 digests: NETWORK"):
        judge_sha256(
            tree_sha256="a" * 64, plan=plan, infrastructure_identity_sha256=None
        )
    first, second = (
        judge_sha256(
            tree_sha256="a" * 64,
            plan=plan,
            infrastructure_identity_sha256={"NETWORK": digit * 64},
        )
        for digit in ("1", "2")
    )
    assert first != second


def test_infrastructure_digest_refuses_unrecorded_effective_value_rewrite():
    plan = replace(
        _plan(),
        env_effective={"NETWORK": "child-value"},
        pre_injection_env_effective={"NETWORK": "saved-value"},
        infrastructure_identity_names=("NETWORK",),
    )
    with pytest.raises(ValueError, match="NETWORK") as error:
        mutation._infrastructure_identity_digests(plan)
    assert "saved-value" not in str(error.value)
    assert "child-value" not in str(error.value)


def test_infrastructure_digest_refuses_unrecorded_pythonpath_rewrite():
    plan = replace(
        _plan(),
        env_effective={"PYTHONPATH": "/child/rewrite"},
        pre_injection_env_effective={"PYTHONPATH": "/saved/path"},
        infrastructure_identity_names=("PYTHONPATH",),
    )
    with pytest.raises(ValueError, match="PYTHONPATH"):
        mutation._infrastructure_identity_digests(plan)


def test_opted_out_infrastructure_digest_skips_environment_consistency_check():
    plan = replace(
        _plan(),
        env_effective={"NETWORK": "child-value"},
        pre_injection_env_effective={"NETWORK": "saved-value"},
        infrastructure_identity_names=("NETWORK",),
        infrastructure_identity_opt_outs=("NETWORK",),
    )
    assert mutation._infrastructure_identity_digests(plan) == {}


def test_infrastructure_pythonpath_identity_ignores_run_local_injections():
    lane = make_lane(argv=("pytest",), env={}, env_passthrough=())
    first = make_plan(lane, passthrough_source={})
    first = replace(
        first,
        env_effective={"PYTHONPATH": "/consumer/src"},
        pre_injection_env_effective={"PYTHONPATH": "/consumer/src"},
        infrastructure_identity_names=("PYTHONPATH",),
    )
    second = replace(
        first,
        env_effective={"PYTHONPATH": "/liveness/two:/consumer/src"},
        pre_injection_env_effective={"PYTHONPATH": "/consumer/src"},
        assay_pythonpath_insertions=("/liveness/two",),
    )
    other_user_value = replace(
        second,
        env_effective={"PYTHONPATH": "/liveness/two:/consumer/other"},
        pre_injection_env_effective={"PYTHONPATH": "/consumer/other"},
    )
    assert mutation._infrastructure_identity_digests(first) == mutation._infrastructure_identity_digests(second)
    assert mutation._infrastructure_identity_digests(first) != mutation._infrastructure_identity_digests(other_user_value)
    assert judge_sha256(
        tree_sha256="a" * 64,
        plan=first,
        infrastructure_identity_sha256=mutation._infrastructure_identity_digests(first),
    ) == judge_sha256(
        tree_sha256="a" * 64,
        plan=second,
        infrastructure_identity_sha256=mutation._infrastructure_identity_digests(second),
    )
    assert judge_sha256(
        tree_sha256="a" * 64,
        plan=first,
        infrastructure_identity_sha256=mutation._infrastructure_identity_digests(first),
    ) != judge_sha256(
        tree_sha256="a" * 64,
        plan=other_user_value,
        infrastructure_identity_sha256=mutation._infrastructure_identity_digests(other_user_value),
    )


def test_an_identical_passthrough_value_still_resumes_across_plans():
    first = _plan(passthrough=("SCHEMA_GATE_DSN",))
    second = make_plan(
        make_lane(argv=("pytest", "tests"), env={}, env_passthrough=("SCHEMA_GATE_DSN",)),
        passthrough_source={"SCHEMA_GATE_DSN": "value-of-SCHEMA_GATE_DSN"},
    )
    assert judge_sha256(tree_sha256="a" * 64, plan=first) == judge_sha256(
        tree_sha256="a" * 64, plan=second
    )


def test_a_passthrough_name_appearing_or_vanishing_is_a_different_judge():
    """The name set is still part of the identity, and must be: a lane that
    starts (or stops) passing something through has changed what it declares,
    and `resolve_command_plan` drops a passthrough name that is absent from
    the source -- so presence alone is a real difference."""
    present = make_plan(
        make_lane(argv=("pytest",), env={}, env_passthrough=("TERM",)),
        passthrough_source={"TERM": "xterm"},
    )
    absent = make_plan(
        make_lane(argv=("pytest",), env={}, env_passthrough=("TERM",)),
        passthrough_source={},
    )
    assert judge_sha256(tree_sha256="a" * 64, plan=present) != judge_sha256(
        tree_sha256="a" * 64, plan=absent
    )


def test_a_declared_name_and_a_passthrough_name_are_not_interchangeable():
    """The two env sections are folded differently, so the serialization must
    keep them apart -- a declared `A=` must not digest like a passed-through
    `A`."""
    declared = _plan(env={"A": ""})
    passed = make_plan(
        make_lane(argv=("pytest", "tests"), env={}, env_passthrough=("A",)),
        passthrough_source={"A": ""},
    )
    assert judge_sha256(tree_sha256="a" * 64, plan=declared) != judge_sha256(
        tree_sha256="a" * 64, plan=passed
    )


def test_assays_own_version_is_part_of_the_judge_identity():
    """Round-1 review finding 6. The code that CLASSIFIES a result is as much
    the judge as the suite is, and because B088 deliberately does not bump
    `MUTATION_STATE_SCHEMA_VERSION` there would otherwise be NO lever that
    invalidates records across an assay upgrade changing bucket semantics."""
    plan = _plan()
    assert judge_sha256(
        tree_sha256="a" * 64, plan=plan, tool_version="6.1.0"
    ) != judge_sha256(tree_sha256="a" * 64, plan=plan, tool_version="6.2.0")


def test_the_real_sweep_folds_the_real_assay_version():
    """The seam, not just the parameter: whatever `run_mutation` passes must
    be assay's actual version, or the dimension above is decorative."""
    from assay import __version__

    assert mutation_store._tool_version() == __version__
    assert isinstance(mutation_store._tool_version(), str)


def test_an_empty_environment_is_accepted_and_distinct():
    """Boundary: ZERO environment entries, the common case for a lane that
    declares `env = {}`."""
    empty = judge_sha256(tree_sha256="a" * 64, plan=_plan(env={}))
    assert len(empty) == 64
    assert empty != judge_sha256(tree_sha256="a" * 64, plan=_plan(env={"A": ""}))


def test_environment_iteration_order_does_not_reach_the_judge_identity():
    """The plan carries a mapping, and a mapping's insertion order is an
    accident of how it was built -- it must never decide whether a verdict
    is trusted."""
    forward = _plan(env={"A": "1", "B": "2"})
    backward = _plan(env={"B": "2", "A": "1"})
    assert judge_sha256(tree_sha256="a" * 64, plan=forward) == judge_sha256(
        tree_sha256="a" * 64, plan=backward
    )


def test_a_different_project_prefix_is_a_different_judge():
    assert judge_sha256(
        tree_sha256="a" * 64, plan=_plan(prefix=".")
    ) != judge_sha256(tree_sha256="a" * 64, plan=_plan(prefix="assay"))


def test_a_different_declared_cwd_is_a_different_judge():
    with_cwd = make_plan(make_lane(argv=("pytest",), cwd="sub"))
    without = make_plan(make_lane(argv=("pytest",)))
    assert judge_sha256(tree_sha256="a" * 64, plan=with_cwd) != judge_sha256(
        tree_sha256="a" * 64, plan=without
    )


def test_declared_link_paths_are_part_of_the_judge_identity():
    """`[isolation] link_paths` (B041(b)) links directories into the snapshot
    from the invoking checkout, so declaring, dropping, re-pointing or
    changing one changes what judges the mutant."""
    plan = _plan()
    bare = judge_sha256(tree_sha256="a" * 64, plan=plan)
    assert bare != judge_sha256(
        tree_sha256="a" * 64,
        plan=plan,
        link_paths=("app/node_modules",),
        linked_content_sha256={"app/node_modules": "b" * 64},
    )
    assert judge_sha256(
        tree_sha256="a" * 64,
        plan=plan,
        link_paths=("a", "b"),
        linked_content_sha256={"a": "a" * 64, "b": "b" * 64},
    ) != judge_sha256(
        tree_sha256="a" * 64,
        plan=plan,
        link_paths=("a",),
        linked_content_sha256={"a": "a" * 64},
    )


def test_linked_content_digest_is_required_and_must_match_declarations():
    with pytest.raises(ValueError, match="exactly the declared"):
        judge_sha256(tree_sha256="a" * 64, plan=_plan(), link_paths=("linked",))
    with pytest.raises(ValueError, match="exactly the declared"):
        judge_sha256(
            tree_sha256="a" * 64,
            plan=_plan(),
            linked_content_sha256={"linked": "b" * 64},
        )


def test_linked_content_digest_rejects_non_sha256_value():
    with pytest.raises(ValueError, match="values must be SHA-256 hex digests"):
        judge_sha256(
            tree_sha256="a" * 64,
            plan=_plan(),
            link_paths=("linked",),
            linked_content_sha256={"linked": "not-a-digest"},
        )


def test_link_digest_argument_does_not_change_lanes_without_link_paths():
    baseline = judge_sha256(tree_sha256="a" * 64, plan=_plan())
    assert judge_sha256(
        tree_sha256="a" * 64, plan=_plan(), linked_content_sha256={}
    ) == baseline


def test_link_path_declaration_order_does_not_reach_the_judge_identity():
    """The verdict already records `link_paths` sorted; the identity must
    agree, or the same lane digests two ways depending on how the list was
    spelled."""
    assert judge_sha256(
        tree_sha256="a" * 64,
        plan=_plan(),
        link_paths=("b", "a"),
        linked_content_sha256={"a": "a" * 64, "b": "b" * 64},
    ) == judge_sha256(
        tree_sha256="a" * 64,
        plan=_plan(),
        link_paths=("a", "b"),
        linked_content_sha256={"a": "a" * 64, "b": "b" * 64},
    )


def test_the_judge_serialization_cannot_be_forged_by_field_injection():
    """Injectivity again, at the other level: an argv element or environment
    value containing the joiner must not be able to spell out a different
    judge. Length-prefixed sections are what prevent it."""
    assert judge_sha256(
        tree_sha256="a" * 64, plan=_plan(argv=("pytest\x00tests",))
    ) != judge_sha256(tree_sha256="a" * 64, plan=_plan(argv=("pytest", "tests")))
    assert judge_sha256(
        tree_sha256="a" * 64, plan=_plan(env={"A": "1\x00B\x002"})
    ) != judge_sha256(tree_sha256="a" * 64, plan=_plan(env={"A": "1", "B": "2"}))


# (The same invariants are stated over GENERATED input in
# `test_mutation_judge_identity_properties.py`, which is a separate module so
# that a missing Hypothesis skips the property tests alone and never this
# file's behavioural ones.)


# --- the record reader's dispositions -----------------------------------------


_TEXT_PY = "a = True\n"


def _job():
    from assay.adapters.python import PythonAdapter

    sites = mutation.collect_mutation_sites(
        (mutation.MutationTarget(path="pkg/flags.py", text=_TEXT_PY, lines=frozenset({1})),),
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=10,
    )
    assert sites != mutation.UNSUPPORTED and sites, sites
    return sites[0]


def _record(job, *, judge: str, **overrides) -> dict:
    import hashlib

    default_process_tree_leader = (
        "timeout-killed"
        if overrides.get("outcome_bucket") in {"hung", "budget_exceeded"}
        else "exited"
    )
    payload = {
        "schema_version": mutation_store.MUTATION_STATE_SCHEMA_VERSION,
        "candidate_id": mutation.candidate_id(job),
        "path": job.path,
        "operator": job.site.operator,
        "replacement_sha256": hashlib.sha256(job.site.replacement).hexdigest(),
        "source_sha256": hashlib.sha256(job.original_text.encode("utf-8")).hexdigest(),
        "judge_sha256": judge,
        "outcome_bucket": "survived",
        # B203/B206: every current record states its worker count and profile.
        "worker_count": 1,
        "profile": observer_windows.build_profile(
            None, subject={"tool": "assay", "id": mutation.candidate_id(job)},
            wall_seconds=0.5, not_started=True,
        ),
        "resource_limit_evidence": zero_resource_limit_evidence_dict(),
        "process_tree_evidence": {
            "protocol": "assay-process-tree/2",
            "leader_status": default_process_tree_leader,
            "group_signalled_before_reap": False,
            "outliving_descendants": 0,
            "descendants_signalled": 0,
            "signal": None,
            "descendants": [],
            "clean": True,
        },
    }
    payload.update(overrides)
    if "terminal_result" not in overrides:
        terminal_by_bucket = {
            "killed": ("FAIL", "COMMAND_FAILED", 1),
            "survived": ("PASS", None, 0),
            "hung": ("BUDGET_EXCEEDED", "CANDIDATE_HUNG", None),
            "budget_exceeded": ("BUDGET_EXCEEDED", "LANE_TIMEOUT", None),
            "crashed": ("ERROR", "EXEC_FAILED", None),
            "equivalent": ("PASS", None, 0),
        }
        outcome, reason_code, returncode = terminal_by_bucket[
            payload["outcome_bucket"]
        ]
        payload["terminal_result"] = {
            "outcome": outcome,
            "reason_code": reason_code,
            "returncode": returncode,
        }
    if (
        payload["outcome_bucket"] == "equivalent"
        and "equivalence_evidence" not in overrides
    ):
        payload["equivalence_evidence"] = {
            "artifact": ".assay/schema-dump.sql",
            "baseline_sha256": "a" * 64,
            "observed_sha256": "a" * 64,
        }
    return payload


def _available_resource_snapshot() -> dict:
    return {
        "schema_version": 1,
        "status": "available",
        "cgroup_identity": "fixture-cgroup",
        "host_psi": {
            "cpu": {"some": 0},
            "memory": {"some": 0, "full": 0},
            "io": {"some": 0, "full": 0},
        },
        "cgroup_psi": {
            "cpu": {"some": 0},
            "memory": {"some": 0, "full": 0},
            "io": {"some": 0, "full": 0},
        },
        "cgroup_cpu": {"nr_throttled": 0, "throttled_usec": 0},
    }


def _hung_evidence(*, sample_count: int = 32) -> dict:
    last_elapsed = float(sample_count - 1)
    samples = []
    for elapsed in range(sample_count):
        samples.append(
            {
                "wall_elapsed_s": float(elapsed),
                "eligible_elapsed_s": float(elapsed),
                "eligible_interval_s": 0.0 if elapsed == 0 else 1.0,
                "candidate_cpu_s": 3.0,
                "event_count": 0,
                "stdout_bytes": 0,
                "stderr_bytes": 0,
                "resource_interval": "unknown" if elapsed == 0 else "clear",
                "resource_deltas": {},
                **({"previous_resources": None} if elapsed == 0 else {}),
                "resources": _available_resource_snapshot(),
            }
        )
    return {
        "schema_version": 1,
        "policy": "pressure-adjusted-idle-v1",
        "decision": "idle-hang",
        "candidate_pid": 4242,
        "candidate_cpu_source": "process-tree-cpu-seconds",
        "wall_elapsed_s": last_elapsed,
        "eligible_elapsed_s": last_elapsed,
        "idle_eligible_s": last_elapsed,
        "required_idle_eligible_s": 15.0,
        "required_cpu_growth_window_s": 30.0,
        "required_cpu_growth_floor_s": 1.0,
        "candidate_session_finish_seen": False,
        "session_finish_eligible_s": None,
        "trace_complete": True,
        "trace_truncated": False,
        "samples": samples,
    }


def _pressure_then_clean_hung_evidence() -> dict:
    evidence = _hung_evidence()
    initial = _available_resource_snapshot()
    pressured = _available_resource_snapshot()
    pressured["host_psi"]["memory"]["full"] = 1
    evidence["samples"][0].update(
        resource_interval="stalled",
        resource_deltas={"host_psi.memory.full_us": 1},
        previous_resources=initial,
        resources=pressured,
    )
    for sample in evidence["samples"][1:]:
        sample["resources"] = pressured
    return evidence


def _store(tmp_path: Path, job, payload: dict) -> Path:
    root = tmp_path / "state"
    root.mkdir(parents=True, exist_ok=True)
    name = mutation.mutation_state_record_name(mutation.candidate_id(job))
    (root / name).write_text(json.dumps(payload), encoding="utf-8")
    return root


def test_state_record_resources_roundtrip(tmp_path: Path):
    job = _job()
    resources = {
        "cpu_seconds": 1.5,
        "peak_rss_bytes": 2048,
        "write_bytes": 4096,
        "judge_rss_bytes": 8192,
        "phase_seconds": {
            "materialize": 0.1,
            "command": 1.0,
            "integrity": 0.2,
            "teardown": 0.3,
        },
        "startup_seconds": {"to_session_start": 0.1, "to_first_test": 0.4},
    }
    root = _store(tmp_path, job, _record(job, judge="j" * 64, resources=resources))

    loaded = mutation_store._load_validated_state_record(root, job, judge="j" * 64)

    assert isinstance(loaded, dict)
    assert loaded["resources"] == resources


def test_state_record_resources_roundtrip_with_unavailable_measurements(
    tmp_path: Path,
):
    job = _job()
    resources = {
        "cpu_seconds": None,
        "peak_rss_bytes": None,
        "write_bytes": None,
        "judge_rss_bytes": None,
        "phase_seconds": None,
        "startup_seconds": {"to_session_start": None, "to_first_test": None},
    }
    root = _store(tmp_path, job, _record(job, judge="j" * 64, resources=resources))

    loaded = mutation_store._load_validated_state_record(root, job, judge="j" * 64)

    assert isinstance(loaded, dict)
    assert loaded["resources"] == resources


@pytest.mark.parametrize(
    ("resources", "message"),
    [
        ("not-an-object", "resources must be an object"),
        ({"cpu_seconds": 1.0, "unrecognized": 2}, "resources has unknown fields"),
        (
            {"cpu_seconds": True},
            "resources.cpu_seconds must be a non-negative number or null",
        ),
        (
            {"cpu_seconds": "not-a-number"},
            "resources.cpu_seconds must be a non-negative number or null",
        ),
        (
            {"cpu_seconds": float("inf")},
            "resources.cpu_seconds must be a non-negative number or null",
        ),
        (
            {"cpu_seconds": -1.0},
            "resources.cpu_seconds must be a non-negative number or null",
        ),
        (
            {"peak_rss_bytes": -1},
            "resources.peak_rss_bytes must be a non-negative integer or null",
        ),
        (
            {"judge_rss_bytes": 1.5},
            "resources.judge_rss_bytes must be a non-negative integer or null",
        ),
        (
            {"write_bytes": 1.5},
            "resources.write_bytes must be a non-negative integer or null",
        ),
        (
            {"write_bytes": -1},
            "resources.write_bytes must be a non-negative integer or null",
        ),
        (
            {"phase_seconds": "not-an-object"},
            "resources.phase_seconds must be an object or null",
        ),
        (
            {"phase_seconds": {}},
            "resources.phase_seconds has missing or unknown fields",
        ),
        (
            {
                "phase_seconds": {
                    "materialize": 0.0,
                    "command": None,
                    "integrity": 0.0,
                    "teardown": 0.0,
                }
            },
            "resources.phase_seconds.command must be a non-negative number",
        ),
        (
            {"startup_seconds": "not-an-object"},
            "resources.startup_seconds must be an object or null",
        ),
        (
            {"startup_seconds": {}},
            "resources.startup_seconds has missing or unknown fields",
        ),
        (
            {"startup_seconds": {"to_session_start": "bad", "to_first_test": None}},
            "resources.startup_seconds.to_session_start must be a non-negative number or null",
        ),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)
def test_state_record_with_malformed_resources_is_rejected(
    tmp_path: Path, resources, message: str
):
    """(B186) ``message`` names the malformation in the test id."""
    job = _job()
    root = _store(
        tmp_path,
        job,
        _record(job, judge="j" * 64, resources=resources),
    )

    assert (
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
        is mutation_store._RECORD_REJECTED
    )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        (
            {
                "outcome_bucket": "budget_exceeded",
                "execution": {"mode": "full"},
                "evidence": None,
                "mutated_file_sha256": "f" * 64,
            },
            "stale mutated_file_sha256",
        ),
        ({"resource_observation": "bad"}, "invalid resource_observation"),
        ({"worker_count": 0}, "worker_count must be a positive integer"),
    ],
)
def test_malformed_resources_do_not_hide_a_fatal_record_defect(
    tmp_path: Path, overrides: dict, message: str
):
    """(B186) The rejection comes after every fatal check."""
    job = _job()
    root = _store(
        tmp_path,
        job,
        _record(job, judge="j" * 64, resources="not-an-object", **overrides),
    )

    with pytest.raises(MutationStateError, match=message):
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)


def test_a_record_with_malformed_resources_is_rejected_and_rerun(
    git_repo: GitRepo,
    tmp_path: Path,
):
    """(B186) A resume counts the record, re-executes it and does not fail."""
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"
    _run(git_repo, state_dir, tmp_path / "first.jsonl")
    record_path = next(state_dir.glob("*.json"))
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["resources"] = "not-an-object"
    record_path.write_text(json.dumps(record), encoding="utf-8")

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")

    resume = next(event for event in second if event.get("event") == "resume")
    assert resume["resumed_total"] == 0
    assert resume["rejected_total"] == 1
    assert [event["outcome_bucket"] for event in _candidates(second)] == ["survived"]
    assert _records(state_dir)[0].get("resources") != "not-an-object"


def test_hung_record_without_resource_evidence_is_rejected(tmp_path: Path):
    job = _job()
    root = _store(
        tmp_path,
        job,
        _record(job, judge="j" * 64, outcome_bucket="hung"),
    )

    assert (
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
        is mutation_store._RECORD_REJECTED
    )


def test_hung_record_with_complete_resource_evidence_resumes(tmp_path: Path):
    job = _job()
    root = _store(
        tmp_path,
        job,
        _record(
            job,
            judge="j" * 64,
            outcome_bucket="hung",
            liveness_resource_evidence=_hung_evidence(),
        ),
    )

    record = mutation_store._load_validated_state_record(root, job, judge="j" * 64)

    assert record is not mutation_store._RECORD_REJECTED
    assert record["liveness_resource_evidence"]["decision"] == "idle-hang"


def test_session_finish_hang_evidence_needs_a_full_clean_grace(tmp_path: Path):
    job = _job()
    evidence = _hung_evidence()
    evidence.update(
        decision="session-finish-hang",
        idle_eligible_s=31.0,
        required_idle_eligible_s=30.0,
        candidate_session_finish_seen=True,
        session_finish_eligible_s=1.0,
    )
    root = _store(
        tmp_path,
        job,
        _record(
            job,
            judge="j" * 64,
            outcome_bucket="hung",
            liveness_resource_evidence=evidence,
        ),
    )

    assert (
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
        is not mutation_store._RECORD_REJECTED
    )


@pytest.mark.parametrize("cpu_shape", ["growing", "short-window"])
def test_session_finish_hang_evidence_requires_a_quiet_complete_cpu_window(
    cpu_shape: str,
) -> None:
    evidence = _hung_evidence()
    evidence.update(
        decision="session-finish-hang",
        idle_eligible_s=31.0,
        required_idle_eligible_s=30.0,
        candidate_session_finish_seen=True,
        session_finish_eligible_s=1.0,
    )
    if cpu_shape == "growing":
        for sample in evidence["samples"]:
            sample["candidate_cpu_s"] = 3.0 + sample["eligible_elapsed_s"]
    else:
        for sample in evidence["samples"][:-2]:
            sample["candidate_cpu_s"] = None

    assert not mutation_store._valid_hung_resource_evidence(evidence)


@pytest.mark.parametrize("sample_count, accepted", [(32, False), (42, True)])
def test_finish_hang_cache_cpu_window_restarts_after_tree_sum_drops(
    sample_count: int, accepted: bool
) -> None:
    evidence = _hung_evidence(sample_count=sample_count)
    evidence.update(
        decision="session-finish-hang",
        required_idle_eligible_s=30.0,
        candidate_session_finish_seen=True,
        session_finish_eligible_s=1.0,
    )
    for sample in evidence["samples"][10:]:
        sample["candidate_cpu_s"] = 1.0

    assert mutation_store._valid_hung_resource_evidence(evidence) is accepted


@pytest.mark.parametrize("version", [0, 2])
def test_hung_resource_evidence_with_a_non_current_schema_version_is_refused(version):
    """A-477: the one refusal test for the persisted hung-evidence record
    (`liveness.py` writes `schema_version: 1`; resume re-reads it through
    `_valid_hung_resource_evidence`). A non-current version is never trusted."""
    evidence = _hung_evidence()
    assert mutation_store._valid_hung_resource_evidence(evidence) is True
    evidence["schema_version"] = version
    assert mutation_store._valid_hung_resource_evidence(evidence) is False


def test_idle_hang_evidence_may_also_retain_a_candidate_finish_event():
    evidence = _hung_evidence()
    evidence.update(
        candidate_session_finish_seen=True,
        session_finish_eligible_s=10.0,
    )

    assert mutation_store._valid_hung_resource_evidence(evidence) is True


def test_first_retained_clean_interval_carries_its_prior_snapshot():
    evidence = _hung_evidence()
    first = evidence["samples"][0]
    first["resource_interval"] = "clear"

    assert mutation_store._valid_hung_resource_evidence(evidence) is False

    first["previous_resources"] = _available_resource_snapshot()

    assert mutation_store._valid_hung_resource_evidence(evidence) is True


def test_hung_trace_accepts_pressure_then_a_complete_clean_cpu_window():
    evidence = _pressure_then_clean_hung_evidence()
    assert mutation_store._valid_hung_resource_evidence(evidence) is True


def test_hung_trace_rejects_pressure_labeled_as_eligible():
    evidence = _pressure_then_clean_hung_evidence()
    evidence["samples"][0]["eligible_interval_s"] = 1.0

    assert mutation_store._valid_hung_resource_evidence(evidence) is False


def test_hung_trace_rejects_mismatched_pressure_delta():
    evidence = _pressure_then_clean_hung_evidence()
    evidence["samples"][0]["resource_deltas"]["host_psi.memory.full_us"] = 2

    assert mutation_store._valid_hung_resource_evidence(evidence) is False


def test_hung_trace_rejects_inconsistent_eligible_time():
    evidence = _hung_evidence()
    evidence["samples"][1]["eligible_interval_s"] = 2.0

    assert mutation_store._valid_hung_resource_evidence(evidence) is False


def test_hung_trace_rejects_unproved_idle_or_intervening_progress():
    inflated = _hung_evidence()
    inflated["samples"] = inflated["samples"][1:]
    assert mutation_store._valid_hung_resource_evidence(inflated) is False

    progressed = _hung_evidence()
    progressed["samples"][15]["event_count"] = 1
    assert mutation_store._valid_hung_resource_evidence(progressed) is False

    missing = _hung_evidence()
    missing["samples"][15].pop("stdout_bytes")
    assert mutation_store._valid_hung_resource_evidence(missing) is False


def test_hung_trace_rejects_idle_span_shorter_than_claimed():
    evidence = _hung_evidence()
    evidence["idle_eligible_s"] = 30.0

    assert mutation_store._valid_hung_resource_evidence(evidence) is False


def test_maximum_complete_hung_trace_fits_mutation_state_record_limit():
    job = _job()
    evidence = _hung_evidence(sample_count=mutation.liveness._LIVENESS_RESOURCE_TRACE_MAX_SAMPLES)
    payload = _record(
        job,
        judge="j" * 64,
        outcome_bucket="hung",
        liveness_resource_evidence=evidence,
    )
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

    assert mutation_store._valid_hung_resource_evidence(evidence) is True
    assert len(encoded) <= mutation_store.MUTATION_STATE_RECORD_LIMIT


@pytest.mark.parametrize(
    "damage",
    [
        lambda evidence: evidence.update(trace_complete=False),
        lambda evidence: evidence.update(trace_truncated=True),
        lambda evidence: evidence.update(idle_eligible_s=1.0),
        lambda evidence: evidence["samples"][1].update(
            resource_interval="stalled", eligible_interval_s=1.0
        ),
        lambda evidence: evidence["samples"][1]["resources"]["host_psi"][
            "memory"
        ].update(full=1),
        lambda evidence: evidence["samples"][1].update(
            resource_deltas={"host_psi.memory.full_us": 1}
        ),
        lambda evidence: evidence["samples"][-1].update(candidate_cpu_s=4.5),
        lambda evidence: evidence["samples"].__setitem__(
            1, {**evidence["samples"][1], "wall_elapsed_s": 2.0}
        ),
    ],
)
def test_incomplete_or_inconsistent_hung_evidence_is_rejected(
    tmp_path: Path, damage
):
    job = _job()
    evidence = _hung_evidence()
    damage(evidence)
    root = _store(
        tmp_path,
        job,
        _record(
            job,
            judge="j" * 64,
            outcome_bucket="hung",
            liveness_resource_evidence=evidence,
        ),
    )

    assert (
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
        is mutation_store._RECORD_REJECTED
    )


@pytest.mark.parametrize(
    "damage",
    [
        lambda evidence: evidence.pop("required_cpu_growth_window_s"),
        lambda evidence: evidence.update(samples=None),
        lambda evidence: evidence.update(samples=[]),
        lambda evidence: evidence.update(samples=evidence["samples"] * 33),
        lambda evidence: evidence["samples"].__setitem__(0, None),
        lambda evidence: evidence["samples"][1].update(wall_elapsed_s=float("nan")),
        lambda evidence: evidence["samples"][1].update(resource_interval="pressure"),
        lambda evidence: evidence["samples"][1].update(resource_interval="unknown"),
        lambda evidence: evidence["samples"][1].update(
            resources={"schema_version": 1, "status": "unavailable"}
        ),
        lambda evidence: evidence["samples"][0].pop("previous_resources"),
        lambda evidence: evidence["samples"][0].update(
            previous_resources=_available_resource_snapshot()
        ),
        lambda evidence: evidence["samples"][1].update(
            previous_resources=None
        ),
        lambda evidence: evidence["samples"][1].update(resource_deltas=[]),
        lambda evidence: evidence["samples"][1].update(resource_deltas={"x": True}),
        lambda evidence: evidence["samples"][1].update(resource_deltas={"x": 0}),
        lambda evidence: evidence["samples"][1].update(resource_deltas={"x": 1}),
        lambda evidence: evidence["samples"][1].update(resource_interval="stalled"),
        lambda evidence: evidence["samples"][0].update(resource_deltas={"x": 1}),
        lambda evidence: evidence.update(wall_elapsed_s=30.0),
        lambda evidence: evidence.update(wall_elapsed_s=32.0),
        lambda evidence: evidence.update(eligible_elapsed_s=30.0),
        lambda evidence: evidence.update(eligible_elapsed_s=30.0, idle_eligible_s=30.0),
        lambda evidence: evidence["samples"][1].update(
            eligible_elapsed_s=-1.0
        ),
        lambda evidence: evidence.update(
            decision="session-finish-hang",
            candidate_session_finish_seen=True,
            session_finish_eligible_s=2.0,
            required_idle_eligible_s=30.0,
        ),
        lambda evidence: evidence.update(
            decision="session-finish-hang",
            candidate_session_finish_seen=True,
            session_finish_eligible_s=-1.0,
            required_idle_eligible_s=30.0,
        ),
        lambda evidence: evidence.update(
            candidate_session_finish_seen=True,
            session_finish_eligible_s=-1.0,
        ),
        lambda evidence: evidence["samples"].__setitem__(
            slice(None),
            [
                {**sample, "candidate_cpu_s": None}
                for sample in evidence["samples"]
            ],
        ),
        lambda evidence: evidence["samples"].__setitem__(
            slice(None),
            [
                {**sample, "eligible_elapsed_s": 31.0}
                for sample in evidence["samples"]
            ],
        ),
        lambda evidence: evidence.update(
            candidate_session_finish_seen=True,
            session_finish_eligible_s="invalid",
        ),
        lambda evidence: evidence.update(
            candidate_session_finish_seen=True,
            session_finish_eligible_s=32.0,
        ),
        lambda evidence: evidence.update(candidate_session_finish_seen=None),
    ],
)
def test_hung_evidence_validator_rejects_incomplete_or_inconsistent_trace(damage):
    evidence = copy.deepcopy(_hung_evidence())
    damage(evidence)

    assert mutation_store._valid_hung_resource_evidence(evidence) is False


@pytest.mark.parametrize(
    "payload", [None, False, 0, ["schema_version"], "schema_version"]
)
def test_non_object_resume_records_are_unreadable_artifacts(
    tmp_path: Path, payload
):
    job = _job()
    root = _store(tmp_path, job, payload)
    with pytest.raises(MutationStateError) as refused:
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
    assert refused.value.outcome is Outcome.ERROR
    assert refused.value.reason_code is ReasonCode.UNREADABLE_ARTIFACT


@pytest.fixture
def bounded_integer_decoder():
    """Control and restore the interpreter's decimal conversion limit."""
    previous = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(sys.int_info.str_digits_check_threshold)
    try:
        yield sys.int_info.str_digits_check_threshold
    finally:
        sys.set_int_max_str_digits(previous)


def test_numeric_resume_record_exceeding_decoder_limit_is_unreadable(
    tmp_path: Path, bounded_integer_decoder: int
):
    job = _job()
    root = _store(tmp_path, job, None)
    record, = root.glob("*.json")
    raw = "1" * (bounded_integer_decoder + 1)
    assert len(raw) < mutation_store.MUTATION_STATE_RECORD_LIMIT
    record.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError, match="integer string conversion"):
        json.loads(raw)
    with pytest.raises(MutationStateError) as refused:
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
    assert refused.value.outcome is Outcome.ERROR
    assert refused.value.reason_code is ReasonCode.UNREADABLE_ARTIFACT
    assert record.read_text(encoding="utf-8") == raw


def test_decoder_recursion_refusal_is_an_unreadable_artifact(tmp_path: Path, monkeypatch):
    job = _job()
    root = _store(tmp_path, job, None)

    def recursion_refusal(raw):
        raise RecursionError("JSON decoder nesting limit")

    monkeypatch.setattr(mutation.json, "loads", recursion_refusal)
    with pytest.raises(MutationStateError) as refused:
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
    assert refused.value.outcome is Outcome.ERROR
    assert refused.value.reason_code is ReasonCode.UNREADABLE_ARTIFACT


@pytest.mark.parametrize(
    "record_text",
    ["null", "true", "false", "0", "1.5", '"schema_version"', "[]", '["schema_version"]',
     "1" * (sys.int_info.str_digits_check_threshold + 1)],
)
def test_cli_writes_structured_verdict_for_non_object_resume_record(
    git_repo: GitRepo, tmp_path: Path, record_text: str, bounded_integer_decoder: int
):
    """B099's edge-to-edge contract: corrupt JSON must reach the existing
    CLI refusal boundary, not escape as a traceback with no verdict file."""
    _seed(git_repo, _STRICT_JUDGE)
    state_dir = tmp_path / "state"
    progress = tmp_path / "progress.jsonl"
    common = [
        "run",
        "unit",
        "--file",
        str(git_repo.path / "assay.toml"),
        "--state-dir",
        str(state_dir),
        "--progress",
        str(progress),
        "--resume",
    ]
    assert main(common) == Outcome.PASS.exit_code
    record, = state_dir.glob("*.json")
    record.write_text(record_text, encoding="utf-8")
    verdict = tmp_path / "verdict.json"
    stdout, stderr = io.StringIO(), io.StringIO()
    exit_code = main(
        [*common, "--verdict-json", str(verdict)],
        stdout=stdout,
        stderr=stderr,
    )
    assert exit_code == Outcome.ERROR.exit_code
    document = json.loads(verdict.read_text(encoding="utf-8"))
    assert document["outcome"] == Outcome.ERROR.value
    assert document["reason_code"] == ReasonCode.UNREADABLE_ARTIFACT.value
    assert "TypeError" not in stderr.getvalue()
    assert "Traceback" not in stdout.getvalue() + stderr.getvalue()
    assert record.read_text(encoding="utf-8") == record_text


def test_a_matching_judge_resumes_the_record(tmp_path: Path):
    job = _job()
    root = _store(tmp_path, job, _record(job, judge="j" * 64))
    loaded = mutation_store._load_validated_state_record(root, job, judge="j" * 64)
    assert loaded is not None and loaded["outcome_bucket"] == "survived"


def test_equivalent_record_requires_matching_declared_artifact_evidence(
    tmp_path: Path,
):
    job = _job()
    root = _store(
        tmp_path,
        job,
        _record(job, judge="j" * 64, outcome_bucket="equivalent"),
    )

    loaded = mutation_store._load_validated_state_record(
        root,
        job,
        judge="j" * 64,
        context=mutation_store.RecordContext(
            equivalence_artifact=".assay/schema-dump.sql",
            baseline_equivalence_sha256="a" * 64,
        ),
    )
    assert loaded is not mutation_store._RECORD_REJECTED
    assert (
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
        is mutation_store._RECORD_REJECTED
    )
    assert (
        mutation_store._load_validated_state_record(
            root,
            job,
            judge="j" * 64,
            context=mutation_store.RecordContext(
                equivalence_artifact=".assay/other.sql",
                baseline_equivalence_sha256="a" * 64,
            ),
        )
        is mutation_store._RECORD_REJECTED
    )


def test_forced_crash_cannot_be_relabelled_as_killed(tmp_path: Path):
    job = _job()
    payload = _record(
        job,
        judge="j" * 64,
        outcome_bucket="crashed",
        forced_bucket="crashed",
        terminal_result={
            "outcome": "FAIL",
            "reason_code": "COMMAND_FAILED",
            "returncode": 1,
        },
    )
    root = _store(tmp_path, job, payload)
    loaded = mutation_store._load_validated_state_record(root, job, judge="j" * 64)
    assert isinstance(loaded, dict) and loaded["outcome_bucket"] == "crashed"

    payload["outcome_bucket"] = "killed"
    root = _store(tmp_path / "relabelled", job, payload)
    assert mutation_store._load_validated_state_record(
        root, job, judge="j" * 64
    ) is mutation_store._RECORD_REJECTED


def test_hung_cleanup_descendants_follow_shared_leak_precedence():
    from assay.process_tree import ProcessTreeDescendant, ProcessTreeEvidence
    from assay.verify import _check_b162_process_tree_evidence

    job = _job()
    evidence = ProcessTreeEvidence(
        leader_status="timeout-killed",
        group_signalled_before_reap=True,
        outliving_descendants=2,
        descendants_signalled=2,
        descendants=(
            ProcessTreeDescendant(pid=10001, ppid=1, comm="child"),
            ProcessTreeDescendant(pid=10002, ppid=1, comm="child"),
        ),
        clean=True,
    )
    payload = _record(
        job,
        judge="j" * 64,
        outcome_bucket="hung",
        terminal_result={
            "outcome": "BUDGET_EXCEEDED",
            "reason_code": "CANDIDATE_HUNG",
            "returncode": None,
        },
        process_tree_evidence=evidence.to_dict(),
    )

    assert mutation_store._terminal_result_matches_bucket(
        payload, process_tree_evidence=evidence
    )
    failures: list[str] = []
    _check_b162_process_tree_evidence(
        "hung", {"process_tree_evidence": evidence.to_dict()}, failures
    )
    assert failures == []


def test_raw_verifier_requires_signal_for_a_signaled_process_tree_leader():
    from assay.verify import _check_b162_process_tree_evidence

    evidence = {
        "protocol": "assay-process-tree/2",
        "leader_status": "signaled",
        "group_signalled_before_reap": False,
        "outliving_descendants": 0,
        "descendants_signalled": 0,
        "signal": None,
        "descendants": [],
        "clean": True,
    }
    failures: list[str] = []

    _check_b162_process_tree_evidence(
        "crashed", {"process_tree_evidence": evidence}, failures
    )

    assert any("signaled leader that requires a signal" in failure for failure in failures)


def test_normal_exit_with_descendants_cannot_be_a_functional_kill():
    from assay.process_tree import ProcessTreeDescendant, ProcessTreeEvidence

    job = _job()
    evidence = ProcessTreeEvidence(
        leader_status="exited",
        group_signalled_before_reap=False,
        outliving_descendants=1,
        descendants_signalled=1,
        descendants=(ProcessTreeDescendant(pid=10001, ppid=1, comm="child"),),
        clean=True,
    )
    payload = _record(
        job,
        judge="j" * 64,
        outcome_bucket="killed",
        process_tree_evidence=evidence.to_dict(),
    )
    assert not mutation_store._terminal_result_matches_bucket(
        payload, process_tree_evidence=evidence
    )


@pytest.mark.parametrize(
    "terminal_result",
    [
        {"outcome": "PASS", "reason_code": None},
        {"outcome": 1, "reason_code": None, "returncode": 0},
        {"outcome": "PASS", "reason_code": None, "returncode": True},
    ],
)
def test_present_malformed_terminal_evidence_is_corruption(
    tmp_path: Path,
    terminal_result: dict,
):
    job = _job()
    root = _store(
        tmp_path,
        job,
        _record(job, judge="j" * 64, terminal_result=terminal_result),
    )

    with pytest.raises(MutationStateError, match="invalid terminal evidence"):
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)


def test_a_pass_with_a_limit_event_is_reused_as_survived(tmp_path: Path):
    job = _job()
    evidence = {
        "cgroup_version": 2,
        "pids_events": {"max": {"before": 0, "after": 1, "delta": 1}},
        "memory_events": {
            "max": {"before": 0, "after": 0, "delta": 0},
            "oom": {"before": 0, "after": 0, "delta": 0},
            "oom_kill": {"before": 0, "after": 0, "delta": 0},
            "oom_group_kill": {"before": 0, "after": 0, "delta": 0},
        },
    }
    root = _store(
        tmp_path,
        job,
        _record(job, judge="j" * 64, resource_limit_evidence=evidence),
    )

    loaded = mutation_store._load_validated_state_record(root, job, judge="j" * 64)
    assert isinstance(loaded, dict) and loaded["outcome_bucket"] == "survived"


def test_a_crashed_pass_with_a_limit_event_is_rejected_and_rerun(tmp_path: Path):
    job = _job()
    evidence = {
        "cgroup_version": 2,
        "pids_events": {"max": {"before": 0, "after": 1, "delta": 1}},
        "memory_events": {
            "max": {"before": 0, "after": 0, "delta": 0},
            "oom": {"before": 0, "after": 0, "delta": 0},
            "oom_kill": {"before": 0, "after": 0, "delta": 0},
            "oom_group_kill": {"before": 0, "after": 0, "delta": 0},
        },
    }
    root = _store(
        tmp_path,
        job,
        _record(
            job,
            judge="j" * 64,
            outcome_bucket="crashed",
            resource_limit_evidence=evidence,
            terminal_result={"outcome": "PASS", "reason_code": None, "returncode": 0},
        ),
    )

    assert mutation_store._load_validated_state_record(
        root, job, judge="j" * 64
    ) is mutation_store._RECORD_REJECTED


def test_a_current_judge_record_without_b145_evidence_is_rejected(tmp_path: Path):
    job = _job()
    payload = _record(job, judge="j" * 64)
    del payload["resource_limit_evidence"]
    root = _store(tmp_path, job, payload)

    assert (
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
        is mutation_store._RECORD_REJECTED
    )


@pytest.mark.parametrize("bucket", ["survived", "crashed"])
def test_unobserved_resource_record_is_reused_with_explicit_state_marker(
    tmp_path: Path, bucket: str,
):
    job = _job()
    payload = _record(job, judge="j" * 64, outcome_bucket=bucket)
    del payload["resource_limit_evidence"]
    payload["resource_observation"] = {
        "status": "unobserved",
        "reason": "memory.max changed: 4096 -> 8192",
    }
    root = _store(tmp_path, job, payload)

    loaded = mutation_store._load_validated_state_record(root, job, judge="j" * 64)

    assert isinstance(loaded, dict)
    assert loaded["outcome_bucket"] == bucket
    assert loaded["resource_observation"]["status"] == "unobserved"


def test_unobserved_kill_record_without_clean_report_is_rejected(tmp_path: Path):
    job = _job()
    payload = _record(job, judge="j" * 64, outcome_bucket="killed")
    del payload["resource_limit_evidence"]
    payload["resource_observation"] = {
        "status": "unobserved",
        "reason": "memory.max changed: 4096 -> 8192",
    }
    root = _store(tmp_path, job, payload)

    assert mutation_store._load_validated_state_record(
        root, job, judge="j" * 64
    ) is mutation_store._RECORD_REJECTED


def test_unobserved_kill_record_with_clean_report_is_reused(tmp_path: Path):
    job = _job()
    payload = _record(
        job,
        judge="j" * 64,
        outcome_bucket="killed",
        execution={
            "mode": "full",
            "witness": {
                "node_id": "tests/test_flags.py::test_case",
                "when": "call",
                "outcome": "failed",
                "session_exit_status": 1,
                "process_exit_status": 1,
            },
        },
    )
    del payload["resource_limit_evidence"]
    payload["resource_observation"] = {
        "status": "unobserved",
        "reason": "memory.max changed: 4096 -> 8192",
    }
    root = _store(tmp_path, job, payload)

    loaded = mutation_store._load_validated_state_record(root, job, judge="j" * 64)

    assert isinstance(loaded, dict)
    assert loaded["outcome_bucket"] == "killed"
    assert loaded["resource_observation"]["status"] == "unobserved"


def test_resource_state_cannot_claim_observed_and_unobserved_windows(
    tmp_path: Path,
):
    job = _job()
    payload = _record(job, judge="j" * 64)
    payload["resource_observation"] = {
        "status": "unobserved",
        "reason": "observer disappeared after preflight",
    }
    root = _store(tmp_path, job, payload)

    with pytest.raises(MutationStateError, match="cannot carry both"):
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)


@pytest.mark.parametrize(
    "memory_events",
    [
        {
            "oom_kill": {"before": 0, "after": 0, "delta": 0},
            "oom_group_kill": {"before": 0, "after": 0, "delta": 0},
        },
        {
            "oom": {"before": 0, "after": 0, "delta": 0},
            "oom_kill": {"before": 0, "after": 0, "delta": 0},
            "oom_group_kill": {"before": 0, "after": 0, "delta": 0},
        },
    ],
)
def test_pre_current_b145_state_shapes_are_validated_then_rejected(
    tmp_path: Path, memory_events
):
    job = _job()
    payload = _record(
        job,
        judge="v" * 64,
        resource_limit_evidence={
            "cgroup_version": 2,
            "pids_events": {"max": {"before": 0, "after": 0, "delta": 0}},
            "memory_events": memory_events,
        },
    )
    root = _store(tmp_path, job, payload)

    assert (
        mutation_store._load_validated_state_record(root, job, judge="n" * 64)
        is mutation_store._RECORD_REJECTED
    )


def test_corrupt_pre_current_b145_state_shape_is_still_an_error(tmp_path: Path):
    job = _job()
    memory_events = {
        "oom": {"before": 0, "after": 1, "delta": 0},
        "oom_kill": {"before": 0, "after": 0, "delta": 0},
        "oom_group_kill": {"before": 0, "after": 0, "delta": 0},
    }
    payload = _record(
        job,
        judge="v" * 64,
        resource_limit_evidence={
            "cgroup_version": 2,
            "pids_events": {"max": {"before": 0, "after": 0, "delta": 0}},
            "memory_events": memory_events,
        },
    )
    root = _store(tmp_path, job, payload)

    with pytest.raises(MutationStateError, match="invalid resource-limit evidence"):
        mutation_store._load_validated_state_record(root, job, judge="n" * 64)


def test_b251_advances_judge_identity_for_durable_candidate_errors():
    """/14 predates durable candidate_error state and the completed-leak
    cache-miss rule, so those records are re-executed under /15."""
    assert mutation._JUDGE_DIGEST_LABEL == "assay-judge-identity/15"


def test_a_different_judge_is_rejected_not_treated_as_tampering(tmp_path: Path):
    """B088's headline disposition, and the B021 precedent it follows: the
    ground moved, so re-execute -- without failing the lane. A
    `MutationStateError` here would make every strengthened test a lane
    outage.

    REJECTED, not `None`: a refused record is a different fact from an
    absent one, and the counter that difference feeds is the only way an
    operator can tell "the cache is cold" from "the cache is refused every
    run" (round-1 review finding 2)."""
    job = _job()
    root = _store(tmp_path, job, _record(job, judge="j" * 64))
    assert (
        mutation_store._load_validated_state_record(root, job, judge="k" * 64)
        is mutation_store._RECORD_REJECTED
    )


def test_a_pre_b088_record_with_no_judge_at_all_is_rejected(tmp_path: Path):
    """Upgrade path. Records written before this change recorded nothing
    about what judged them, so nothing can vouch for them -- and a consumer
    must not have to hand-delete a state directory to upgrade."""
    job = _job()
    payload = _record(job, judge="j" * 64)
    del payload["judge_sha256"]
    root = _store(tmp_path, job, payload)
    assert (
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
        is mutation_store._RECORD_REJECTED
    )


def test_a_non_string_judge_field_is_rejected_even_against_a_none_judge(tmp_path: Path):
    """Fail-CLOSED, pinned (round-1 review finding 8).

    `payload.get("judge_sha256") != judge` alone trusts a judge-less record
    whenever the caller's own judge is `None`, because `None != None` is
    False. That is unreachable through `run_mutation` and guarded by two
    asserts -- which vanish under `python -O`. For the one code path whose
    whole bug class is a cache that trusts too much, the type check is the
    guarantee and this is the test that keeps it.
    """
    job = _job()
    payload = _record(job, judge="j" * 64)
    payload["judge_sha256"] = None
    root = _store(tmp_path, job, payload)
    assert (
        mutation_store._load_validated_state_record(root, job, judge=None)  # type: ignore[arg-type]
        is mutation_store._RECORD_REJECTED
    )


def test_an_absent_record_is_absent_not_rejected(tmp_path: Path):
    """The other half of the three-way outcome: a cold cache really is
    `None`, so the rejection counter counts refusals and not first runs."""
    job = _job()
    root = tmp_path / "empty-state"
    root.mkdir()
    assert mutation_store._load_validated_state_record(root, job, judge="j" * 64) is None


def test_a_corrupt_record_still_raises_even_when_the_judge_also_moved(tmp_path: Path):
    """ORDERING, pinned. The judge check runs LAST, after every
    identity-vs-filename check. If it ran first, a routine test edit would
    become a way to launder a hand-edited state file into a silent rerun --
    B021's corruption evidence would be discarded exactly when it is least
    likely to be noticed.
    """
    job = _job()
    root = _store(tmp_path, job, _record(job, judge="j" * 64, source_sha256="0" * 64))
    with pytest.raises(MutationStateError, match="stale source_sha256"):
        mutation_store._load_validated_state_record(root, job, judge="k" * 64)


def test_a_stale_schema_version_is_still_rerun_and_not_a_lane_failure(tmp_path: Path):
    """B021's disposition is untouched by B088 -- still a silent rerun, never
    a `MutationStateError`. Pinned here because this change deliberately did
    NOT bump `MUTATION_STATE_SCHEMA_VERSION` (that constant is also the
    shard-summary document's version, which `merge_mutation_shards` refuses
    outright on any other value)."""
    job = _job()
    root = _store(tmp_path, job, _record(job, judge="j" * 64, schema_version=99))
    assert (
        mutation_store._load_validated_state_record(root, job, judge="j" * 64)
        is mutation_store._RECORD_REJECTED
    )


def test_the_shard_summary_schema_version_is_unchanged():
    """The reason the bump was declined, stated as a fact rather than a
    comment: a consumer's existing shard summary documents still merge."""
    assert mutation_store.MUTATION_STATE_SCHEMA_VERSION == 1


# --- two real repositories, the real CLI --------------------------------------


_LANE = """\
schema_version = 2

[lanes.unit]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["/bin/sh", "tests/judge.sh"]
env = {}
env_passthrough = ["PATH"]
budget = "2m"
allow_argv_append = false

[lanes.unit.isolation]
snapshot_selection = "repository"

[lanes.unit.judge]
language = "python"
source_roots = ["pkg"]
base = "base"

[lanes.unit.judge.mutation]
jobs = 1
max_mutants = 10
operators = ["python:bool-const-flip"]
"""

_FILTERED_LANE = _LANE.replace(
    'operators = ["python:bool-const-flip"]\n',
    'operators = ["python:bool-const-flip"]\n'
    'identity_exclude = ["nyxloom-trove/**"]\n',
)

#: Every mutant survives: the judge looks at nothing.
_BLIND_JUDGE = "exit 0\n"

#: The strengthened suite. `pkg/flags.py` is `a = True` in the judged tree,
#: so the BASELINE still passes; the bool-const-flip mutant rewrites it to
#: `a = False`, which this judge now detects -- the exact shape of the real
#: incident (a NEW assertion, zero bytes of the mutated source touched).
_STRICT_JUDGE = "grep -q '^a = False$' pkg/flags.py && exit 1\nexit 0\n"


def _seed(repo: GitRepo, judge: str, lane: str = _LANE) -> None:
    repo.write("assay.toml", lane)
    repo.write("pkg/flags.py", "a = True\n")
    repo.write("tests/judge.sh", judge)
    repo.commit_all("lane")
    repo.git("checkout", "-q", "-b", "base")
    repo.write("pkg/flags.py", "a = False\n")
    repo.commit_all("base flag")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("pkg/flags.py", "a = True\n")
    repo.commit_all("restore flag")


def _seed_sql_equivalence_repo(repo: GitRepo, judge: str) -> None:
    repo.write(".gitignore", ".assay/\n")
    repo.write("src/schema.sql", "CREATE TABLE t (a INT);\n")
    base = repo.commit_all("add base SQL schema")
    repo.write(
        "src/schema.sql",
        "CREATE TABLE t (a INT, CONSTRAINT ck CHECK (a > 0));\n",
    )
    repo.write("tests/judge.sh", judge)
    repo.write(
        "assay.toml",
        f'''\
schema_version = 2

[lanes.unit]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["/bin/sh", "tests/judge.sh"]
env = {{}}
env_passthrough = ["PATH"]
budget = "2m"
allow_argv_append = false

[lanes.unit.isolation]
snapshot_selection = "repository"

[lanes.unit.judge]
language = "sql"
source_roots = ["src"]
base = "{base}"

[lanes.unit.judge.mutation]
jobs = 1
max_mutants = 10
operators = ["sql:drop-check"]
equivalence_artifact = ".assay/dump.txt"
''',
    )
    repo.commit_all("add SQL equivalence lane")


def _events(destination: Path) -> list[dict]:
    return [
        json.loads(line) for line in destination.read_text(encoding="utf-8").splitlines()
    ]


def _run(repo: GitRepo, state_dir: Path, progress: Path) -> list[dict]:
    main(
        [
            "run",
            "unit",
            "--file",
            str(repo.path / "assay.toml"),
            "--state-dir",
            str(state_dir),
            "--progress",
            str(progress),
            "--resume",
        ]
    )
    return _events(progress)


def _candidates(events: list[dict]) -> list[dict]:
    return [event for event in events if event.get("event") == "candidate"]


def _resumed(events: list[dict]) -> int:
    for event in events:
        if event.get("event") == "resume":
            return event["resumed_total"]
    return 0


def _records(state_dir: Path) -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(state_dir.glob("*.json"))
    ]


def test_a_strengthened_test_file_re_executes_instead_of_replaying_survived(
    git_repo: GitRepo, tmp_path: Path
):
    """B088's acceptance criterion 1, as the incident actually happened.

    Run one: the judge looks at nothing, the mutant SURVIVES, the verdict is
    persisted. Then a real, test-only fix lands -- `tests/judge.sh` gains the
    check that detects the mutation, and NOT ONE BYTE of `pkg/flags.py`
    moves, so the candidate id is bit-identical. Run two, with `--resume`.

    Before this fix, run two resumed the stale record and reported the same
    `survived` for a mutant the new suite kills. The assertions below are
    each individually fatal to that behaviour: nothing is resumed, the
    candidate is re-executed, and the persisted verdict flips to `killed`.
    """
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"

    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event["outcome_bucket"] for event in _candidates(first)] == ["survived"]
    assert [record["outcome_bucket"] for record in _records(state_dir)] == ["survived"]
    before = git_repo.git("rev-parse", "HEAD:pkg/flags.py").strip()

    git_repo.write("tests/judge.sh", _STRICT_JUDGE)
    git_repo.commit_all("strengthen the suite")
    assert git_repo.git("rev-parse", "HEAD:pkg/flags.py").strip() == before, (
        "the fixture must change ONLY the test file -- a changed source file "
        "would produce a new candidate id and prove nothing about B088"
    )

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0, "a strengthened suite must not be resumed past"
    assert [event["outcome_bucket"] for event in _candidates(second)] == ["killed"]
    assert [record["outcome_bucket"] for record in _records(state_dir)] == ["killed"]


def test_an_unchanged_suite_resumes_exactly_as_before(git_repo: GitRepo, tmp_path: Path):
    """B088's acceptance criterion 2: no regression to B066/RG-38's
    documented resume. Same tree, same commit, same command -- the second run
    resumes and re-executes nothing."""
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"

    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert len(_candidates(first)) == 1

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 1
    assert _candidates(second) == [], "an unchanged suite must re-execute nothing"


@pytest.mark.parametrize(("judge", "bucket"), [(_BLIND_JUDGE, "survived"), (_STRICT_JUDGE, "killed")])
def test_resume_reexecutes_after_linked_content_changes(
    git_repo: GitRepo, tmp_path: Path, judge: str, bucket: str
):
    """Before linked bytes entered judge identity this resumed the old record:
    the declared path name and Git tree stayed fixed, so combine accepted the
    same-judge candidate. The changed bytes now produce a new judge identity."""
    lane = _LANE.replace(
        'snapshot_selection = "repository"\n',
        'snapshot_selection = "repository"\nlink_paths = ["linked"]\n',
    )
    _seed(git_repo, judge, lane=lane)
    git_repo.write(".gitignore", "linked\n")
    git_repo.commit_all("ignore generated linked input")
    linked_file = git_repo.write("linked/input.txt", "version one\n")
    state_dir = tmp_path / "state"
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event["outcome_bucket"] for event in _candidates(first)] == [bucket]

    linked_file.write_text("version two\n", encoding="utf-8")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0
    assert [event["outcome_bucket"] for event in _candidates(second)] == [bucket]


@pytest.mark.parametrize(("judge", "bucket"), [(_BLIND_JUDGE, "survived"), (_STRICT_JUDGE, "killed")])
def test_resume_reexecutes_after_hashed_infrastructure_changes(
    git_repo: GitRepo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    judge: str, bucket: str,
):
    lane = _LANE + '''\

[lanes.unit.infrastructure]
NETWORK = "required-env:NETWORK_FOR_JUDGE"
'''
    _seed(git_repo, judge, lane=lane)
    monkeypatch.setenv("NETWORK_FOR_JUDGE", "network-a")
    state_dir = tmp_path / "state"
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event["outcome_bucket"] for event in _candidates(first)] == [bucket]

    monkeypatch.setenv("NETWORK_FOR_JUDGE", "network-b")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0
    assert [event["outcome_bucket"] for event in _candidates(second)] == [bucket]


def test_resume_reuses_record_when_only_opted_out_infrastructure_changes(
    git_repo: GitRepo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    lane = _LANE + '''\

[lanes.unit.infrastructure]
NETWORK = { source = "required-env:NETWORK_FOR_JUDGE", identity = false, reason = "external network transport" }
'''
    _seed(git_repo, _STRICT_JUDGE, lane=lane)
    monkeypatch.setenv("NETWORK_FOR_JUDGE", "network-a")
    state_dir = tmp_path / "state"
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event["outcome_bucket"] for event in _candidates(first)] == ["killed"]

    monkeypatch.setenv("NETWORK_FOR_JUDGE", "network-b")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 1
    assert _candidates(second) == []


def test_relabelled_survivor_without_equivalence_artifact_reexecutes(
    git_repo: GitRepo,
    tmp_path: Path,
):
    """A persisted PASS cannot become an ``equivalent`` disposition by relabeling."""
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event["outcome_bucket"] for event in _candidates(first)] == ["survived"]

    record_path = next(state_dir.glob("*.json"))
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["outcome_bucket"] = "equivalent"
    record_path.write_text(json.dumps(record), encoding="utf-8")

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    resume = next(event for event in second if event.get("event") == "resume")
    assert resume["resumed_total"] == 0
    assert resume["rejected_total"] == 1
    assert [event["outcome_bucket"] for event in _candidates(second)] == ["survived"]
    assert _records(state_dir)[0]["outcome_bucket"] == "survived"


@pytest.mark.parametrize(
    ("judge", "initial_bucket", "relabelled_bucket", "artifact_relation"),
    [
        (
            "mkdir -p .assay\nprintf 'stable\\n' > .assay/dump.txt\n"
            "grep -q 'CHECK (a > 0)' src/schema.sql\n",
            "equivalent",
            "killed",
            "equal",
        ),
        (
            "grep -q 'CHECK (a > 0)' src/schema.sql || exit 1\n"
            "mkdir -p .assay\nprintf 'stable\\n' > .assay/dump.txt\n",
            "crashed",
            "killed",
            "missing",
        ),
        (
            "mkdir -p .assay\ncp src/schema.sql .assay/dump.txt\n"
            "grep -q 'CHECK (a > 0)' src/schema.sql\n",
            "killed",
            "crashed",
            "different",
        ),
    ],
)
def test_relabelled_sql_failure_is_reexecuted(
    git_repo: GitRepo,
    tmp_path: Path,
    judge: str,
    initial_bucket: str,
    relabelled_bucket: str,
    artifact_relation: str,
):
    """SQL FAIL records retain enough artifact facts to reject relabeling."""
    _seed_sql_equivalence_repo(git_repo, judge)
    state_dir = tmp_path / "state"

    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event["outcome_bucket"] for event in _candidates(first)] == [initial_bucket]
    record_path = next(state_dir.glob("*.json"))
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["outcome_bucket"] == initial_bucket
    assert record["terminal_result"]["outcome"] == "FAIL"
    evidence = record["equivalence_evidence"]
    assert evidence["artifact"] == ".assay/dump.txt"
    if artifact_relation == "equal":
        assert evidence["observed_sha256"] == evidence["baseline_sha256"]
    elif artifact_relation == "different":
        assert evidence["observed_sha256"] is not None
        assert evidence["observed_sha256"] != evidence["baseline_sha256"]
    else:
        assert evidence["observed_sha256"] is None

    record["outcome_bucket"] = relabelled_bucket
    record_path.write_text(json.dumps(record), encoding="utf-8")

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    resume = next(event for event in second if event.get("event") == "resume")
    assert resume["rejected_total"] == 1
    assert resume["resumed_total"] == 0
    assert [event["outcome_bucket"] for event in _candidates(second)] == [initial_bucket]
    assert _records(state_dir)[0]["outcome_bucket"] == initial_bucket


def test_b145_worker_capability_guard_reexecutes_a_pre_fix_kill(
    git_repo: GitRepo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A worker-capability guard repair cold-starts earlier B145 results.

    Generate a realistic persisted `killed` record using the former `/6`
    identity, then resume the unchanged lane under `/10`. This models builds
    whose Assay version string is unchanged; the judge label alone must reject
    a zero-delta kill that may have come from an unguarded worker.
    """
    _seed(git_repo, _STRICT_JUDGE)
    state_dir = tmp_path / "state"
    monkeypatch.setattr(mutation, "_JUDGE_DIGEST_LABEL", "assay-judge-identity/6")
    zero_counters = mutation.ResourceLimitCounters(
        pids_max=0,
        memory_oom=0,
        memory_max=0,
        memory_oom_kill=0,
        memory_oom_group_kill=0,
    )
    monkeypatch.setattr(
        mutation, "_read_candidate_resource_counters", lambda: zero_counters
    )

    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event["outcome_bucket"] for event in _candidates(first)] == ["killed"]
    old_record = _records(state_dir)[0]
    assert old_record["resource_limit_evidence"] == zero_resource_limit_evidence_dict()

    monkeypatch.setattr(mutation, "_JUDGE_DIGEST_LABEL", "assay-judge-identity/12")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")

    assert _resumed(second) == 0
    resume_events = [event for event in second if event.get("event") == "resume"]
    assert len(resume_events) == 1
    assert resume_events[0]["rejected_total"] == 1
    assert [event["outcome_bucket"] for event in _candidates(second)] == ["killed"]
    assert _records(state_dir)[0]["judge_sha256"] != old_record["judge_sha256"]


def test_filtered_identity_resumes_across_an_excluded_report_commit(
    git_repo: GitRepo, tmp_path: Path
):
    """B092's end-to-end seam: the runner's one resolved filter reaches both
    the resume reader and the state-record writer, so a report-only commit
    does not reject the prior candidate record."""
    _seed(git_repo, _BLIND_JUDGE, lane=_FILTERED_LANE)
    state_dir = tmp_path / "state"

    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert len(_candidates(first)) == 1

    git_repo.write("nyxloom-trove/reports/run.md", "report-only evidence\n")
    git_repo.commit_all("record the run")

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 1
    assert _candidates(second) == []


def test_a_touched_but_unchanged_test_file_still_resumes(
    git_repo: GitRepo, tmp_path: Path
):
    """Boundary, and the reason this is content-hashed rather than
    mtime-stamped: rewriting a file with IDENTICAL bytes and moving its mtime
    forward changes nothing about what judges the mutant, and must not cost a
    re-execution."""
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"
    _run(git_repo, state_dir, tmp_path / "first.jsonl")

    judge = git_repo.path / "tests" / "judge.sh"
    judge.write_text(_BLIND_JUDGE, encoding="utf-8")  # identical bytes, new mtime
    judge.touch()
    assert git_repo.git("status", "--porcelain") == "", "the tree must be unchanged"

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 1
    assert _candidates(second) == []


def test_the_same_tree_at_a_different_commit_still_resumes(
    git_repo: GitRepo, tmp_path: Path
):
    """The discriminator that proves this hashes the TREE, not the commit.

    A commit id would have been a far cheaper identity and would have closed
    B088 too -- by invalidating every record on every commit, including an
    amended message or a rebase that touched nothing. This pins the narrower,
    honest behaviour: identical content resumes, whatever its commit id.
    """
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"
    _run(git_repo, state_dir, tmp_path / "first.jsonl")
    before = git_repo.head()

    git_repo.git("commit", "-q", "--amend", "-m", "same tree, new commit")
    assert git_repo.head() != before
    assert git_repo.git("rev-parse", f"{before}^{{tree}}") == git_repo.git(
        "rev-parse", "HEAD^{tree}"
    )

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 1
    assert _candidates(second) == []


def test_a_relocated_test_file_re_executes(git_repo: GitRepo, tmp_path: Path):
    """The documented path-is-identity decision, measured end to end: a
    helper whose bytes never changed but whose path moved re-executes."""
    _seed(git_repo, _BLIND_JUDGE)
    git_repo.write("tests/helper.py", "SHARED = 1\n")
    git_repo.commit_all("add a helper")
    state_dir = tmp_path / "state"
    _run(git_repo, state_dir, tmp_path / "first.jsonl")

    git_repo.git("mv", "tests/helper.py", "tests/renamed_helper.py")
    git_repo.commit_all("relocate the helper")

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0
    assert len(_candidates(second)) == 1


def test_a_lane_whose_argv_names_no_path_still_notices_a_changed_suite(
    git_repo: GitRepo, tmp_path: Path
):
    """Boundary: EMPTY test-path selection.

    `/bin/sh -c '...'` names no test file, no test directory, nothing a
    reader could resolve to a path -- the shape of several real lanes in this
    estate (`bash -c`, `bash scripts/....sh`). An identity derived from the
    paths named in argv would have had nothing to hash here and would have
    silently kept the B088 defect for exactly these lanes. Digesting the
    judged tree has no such blind spot.
    """
    inline = _LANE.replace(
        'argv = ["/bin/sh", "tests/judge.sh"]',
        'argv = ["/bin/sh", "-c", ". ./tests/judge.sh"]',
    )
    _seed(git_repo, _BLIND_JUDGE)
    git_repo.write("assay.toml", inline)
    git_repo.commit_all("inline judge")
    state_dir = tmp_path / "state"

    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event["outcome_bucket"] for event in _candidates(first)] == ["survived"]

    git_repo.write("tests/judge.sh", _STRICT_JUDGE)
    git_repo.commit_all("strengthen the suite")

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0
    assert [event["outcome_bucket"] for event in _candidates(second)] == ["killed"]


def test_two_worktrees_of_one_commit_still_share_one_state_dir(
    git_repo: GitRepo, tmp_path: Path
):
    """B066's headline acceptance, re-measured under B088's stricter
    identity: the judge identity is derived from the COMMIT's tree and the
    lane's own resolved command, neither of which knows which worktree it was
    computed in, so a second worktree of the same commit still resumes."""
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"
    _run(git_repo, state_dir, tmp_path / "first.jsonl")

    second_tree = tmp_path / "second-worktree"
    subprocess.run(
        [
            "git", "-C", str(git_repo.path), "worktree", "add", "-q",
            "--detach", str(second_tree), "feature",
        ],
        check=True,
        capture_output=True,
    )
    events = _run(GitRepo(path=second_tree), state_dir, tmp_path / "second.jsonl")
    assert _resumed(events) == 1
    assert _candidates(events) == []


_INSTANCE_LANE = _LANE.replace(
    'env_passthrough = ["PATH"]',
    'env_passthrough = ["PATH", "INSTANCE_ROOT"]',
)


def test_two_instances_with_different_passthrough_values_do_not_resume(
    git_repo: GitRepo, tmp_path: Path, monkeypatch, capsys
):
    """B142's resume identity binds each present passthrough value.

    `test_two_worktrees_of_one_commit_still_share_one_state_dir` retains the
    same value and still resumes. Two instances with different worktree-root
    values must execute again rather than reuse an outcome judged under the
    other instance's environment.
    """
    _seed(git_repo, _BLIND_JUDGE)
    git_repo.write("assay.toml", _INSTANCE_LANE)
    git_repo.commit_all("pass an instance-scoped fact through")
    state_dir = tmp_path / "state"

    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-a")
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert len(_candidates(first)) == 1
    capsys.readouterr()

    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-b")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0, "changed passthrough values must invalidate resume"
    assert len(_candidates(second)) == 1
    resume = next(event for event in second if event.get("event") == "resume")
    assert resume["judge_mismatch_components_available"] is True
    assert resume["judge_mismatch_components"] == ["passthrough_values"]
    assert resume["judge_mismatch_passthrough_names"] == ["INSTANCE_ROOT"]
    stderr = capsys.readouterr().err
    assert "passthrough_values" in stderr
    assert "INSTANCE_ROOT" in stderr
    assert "/workspaces/instance-a" not in stderr
    assert "/workspaces/instance-b" not in stderr


def test_other_passthrough_value_digests_are_not_written_to_the_sidecar(
    git_repo: GitRepo, tmp_path: Path, monkeypatch
):
    _seed(git_repo, _BLIND_JUDGE, lane=_INSTANCE_LANE)
    value = "low-entropy-instance-secret"
    monkeypatch.setenv("INSTANCE_ROOT", value)
    state_dir = tmp_path / "state"
    _run(git_repo, state_dir, tmp_path / "progress.jsonl")

    sidecars = tuple(
        (state_dir / ".diagnostics" / "judge-components").glob("*.json")
    )
    assert len(sidecars) == 1
    raw = sidecars[0].read_bytes()
    assert hashlib.sha256(value.encode("utf-8")).hexdigest().encode("ascii") not in raw
    components = json.loads(raw)["components"]
    assert "INSTANCE_ROOT" in components["passthrough_names"]
    assert set(components["passthrough_values"]) <= {"PATH", "PYTHONPATH"}
    assert len(components["passthrough_other_values_sha256"]) == 64


def test_sidecar_write_failure_does_not_undo_candidate_records(
    git_repo: GitRepo, tmp_path: Path, monkeypatch
):
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"
    real_fsync = mutation._durable.fsync
    state_directory_syncs = 0

    def fail_diagnostic_directory_sync(descriptor):
        nonlocal state_directory_syncs
        if os.readlink(f"/proc/self/fd/{descriptor}") == str(state_dir):
            state_directory_syncs += 1
            if state_directory_syncs == 2:
                raise OSError("injected diagnostic directory sync failure")
        return real_fsync(descriptor)

    monkeypatch.setattr(mutation._durable, "fsync", fail_diagnostic_directory_sync)
    events = _run(git_repo, state_dir, tmp_path / "progress.jsonl")

    records = _records(state_dir)
    assert len(_candidates(events)) == 1
    assert len(records) == 1
    assert state_directory_syncs == 2
    assert not (
        state_dir
        / ".diagnostics"
        / "judge-components"
        / f"{records[0]['judge_sha256']}.json"
    ).exists()


_TWO_INSTANCE_LANE = _LANE.replace(
    'env_passthrough = ["PATH"]',
    'env_passthrough = ["PATH", "INSTANCE_A", "INSTANCE_B"]',
)


def test_aggregated_passthrough_mismatch_names_candidates(
    git_repo: GitRepo, tmp_path: Path, monkeypatch, capsys
):
    _seed(git_repo, _BLIND_JUDGE, lane=_TWO_INSTANCE_LANE)
    monkeypatch.setenv("INSTANCE_A", "value-a-one")
    monkeypatch.setenv("INSTANCE_B", "value-b-one")
    state_dir = tmp_path / "state"
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert len(_candidates(first)) == 1
    capsys.readouterr()

    monkeypatch.setenv("INSTANCE_A", "value-a-two")
    monkeypatch.setenv("INSTANCE_B", "value-b-two")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    resume = next(event for event in second if event.get("event") == "resume")
    assert resume["judge_mismatch_passthrough_names"] == []
    assert resume["judge_mismatch_passthrough_name_candidates"] == [
        "INSTANCE_A",
        "INSTANCE_B",
    ]
    stderr = capsys.readouterr().err
    assert "one or more of: INSTANCE_A, INSTANCE_B" in stderr


def test_passthrough_name_appearing_is_named_exactly(
    git_repo: GitRepo, tmp_path: Path, monkeypatch, capsys
):
    _seed(git_repo, _BLIND_JUDGE, lane=_TWO_INSTANCE_LANE)
    monkeypatch.setenv("INSTANCE_A", "same-a")
    monkeypatch.delenv("INSTANCE_B", raising=False)
    state_dir = tmp_path / "state"
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert len(_candidates(first)) == 1
    capsys.readouterr()

    monkeypatch.setenv("INSTANCE_B", "new-b")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    resume = next(event for event in second if event.get("event") == "resume")
    assert "INSTANCE_B" in resume["judge_mismatch_passthrough_names"]
    assert "INSTANCE_B" in capsys.readouterr().err


def _judge_components_for_sidecar(passthrough: tuple[str, ...] = ()):
    components = {}
    judge = judge_sha256(
        tree_sha256="a" * 64,
        plan=_plan(passthrough=passthrough),
        _component_digests=components,
    )
    return judge, components


def test_linked_content_component_is_reported_and_old_sidecars_remain_readable(
    tmp_path: Path,
):
    components = {}
    judge = judge_sha256(
        tree_sha256="a" * 64,
        plan=_plan(),
        link_paths=("linked",),
        linked_content_sha256={"linked": "b" * 64},
        _component_digests=components,
    )
    previous = {**components, "linked_content": "c" * 64}
    difference = mutation._judge_component_differences(
        components, {"c" * 64: previous}
    )
    assert difference["components_available"] is True
    assert difference["components"] == ["linked_content"]

    state_dir = tmp_path / "state"
    mutation_store.write_judge_components(
        state_dir, judge=judge, components=components
    )
    assert mutation_store.read_judge_components(state_dir, judge=judge) == components

    # Simulate a valid pre-change components sidecar: all old required keys,
    # with the new optional linked-content component removed.
    sidecar = state_dir / ".diagnostics" / "judge-components" / f"{judge}.json"
    document = json.loads(sidecar.read_text(encoding="utf-8"))
    document["components"].pop("linked_content")
    document["binding_sha256"] = mutation_store.judge_components_binding(
        judge, document["components"]
    )
    sidecar.write_text(json.dumps(document), encoding="utf-8")
    assert mutation_store.read_judge_components(state_dir, judge=judge) == document[
        "components"
    ]


def test_pythonpath_preinjection_snapshot_requires_valid_exact_insertions():
    lane = make_lane(
        argv=("pytest",), env={}, env_passthrough=("PYTHONPATH",)
    )
    original = make_plan(lane, passthrough_source={"PYTHONPATH": "consumer"})
    injected = replace(
        original,
        env_effective={"PYTHONPATH": "/run/plugin:consumer"},
        assay_pythonpath_insertions=("/run/plugin",),
    )
    original_judge = judge_sha256(tree_sha256="a" * 64, plan=original)
    assert judge_sha256(tree_sha256="a" * 64, plan=injected) == original_judge

    rewritten = replace(
        injected, env_effective={"PYTHONPATH": "/run/plugin:rewritten"}
    )
    assert judge_sha256(tree_sha256="a" * 64, plan=rewritten) != original_judge

    malformed_insertions = replace(injected, assay_pythonpath_insertions=("",))
    assert (
        judge_sha256(tree_sha256="a" * 64, plan=malformed_insertions)
        != original_judge
    )

    no_snapshot = replace(injected, pre_injection_env_effective=None)
    assert judge_sha256(tree_sha256="a" * 64, plan=no_snapshot) != original_judge


def _resign_sidecar(document, judge: str | None = None) -> None:
    """Recompute a hand-edited sidecar's binding so a SHAPE check is judged.

    Every test that edits a valid sidecar and expects the reader to reject it
    for its shape must re-sign, or the binding check hides the shape check.
    """
    document["binding_sha256"] = mutation_store.judge_components_binding(
        document["judge_sha256"] if judge is None else judge,
        document["components"],
    )


def _rewrite_sidecar_names(document, names: list[str]) -> None:
    components = document["components"]
    components["passthrough_names"] = sorted(names)
    components["passthrough_values"] = {
        name: "b" * 64 for name in names if name in {"PATH", "PYTHONPATH"}
    }
    _resign_sidecar(document)


def test_sidecar_writer_refuses_invalid_judges_and_oversized_metadata(
    tmp_path: Path,
):
    state_dir = tmp_path / "invalid-judge-state"
    with pytest.raises(
        ValueError, match="judge identity must be a SHA-256 digest"
    ):
        mutation_store.write_judge_components(
            state_dir, judge="not-a-digest", components={}
        )
    assert not state_dir.exists()

    judge, components = _judge_components_for_sidecar()
    oversized = {**components, "padding": "x" * mutation_store._JUDGE_COMPONENTS_LIMIT}
    large_state_dir = tmp_path / "oversized-state"
    with pytest.raises(ValueError, match="metadata exceeds its size limit"):
        mutation_store.write_judge_components(
            large_state_dir, judge=judge, components=oversized
        )
    assert large_state_dir.is_dir()
    assert not (large_state_dir / ".diagnostics").exists()


@pytest.mark.parametrize("remove_temp_first", [False, True])
def test_sidecar_writer_closes_and_removes_temp_after_stream_open_failure(
    tmp_path: Path, monkeypatch, remove_temp_first: bool
):
    judge, components = _judge_components_for_sidecar()
    state_dir = tmp_path / "state"
    opened_descriptors: list[int] = []

    def fail_fdopen(descriptor, mode):
        assert mode == "wb"
        opened_descriptors.append(descriptor)
        if remove_temp_first:
            temporary_path = Path(os.readlink(f"/proc/self/fd/{descriptor}"))
            temporary_path.unlink()
        raise OSError("injected sidecar stream-open failure")

    with monkeypatch.context() as scoped:
        scoped.setattr(mutation_store.os, "fdopen", fail_fdopen)
        with pytest.raises(OSError, match="injected sidecar stream-open failure"):
            mutation_store.write_judge_components(
                state_dir, judge=judge, components=components
            )

    assert len(opened_descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(opened_descriptors[0])
    sidecar_dir = state_dir / ".diagnostics" / "judge-components"
    assert sidecar_dir.is_dir()
    assert list(sidecar_dir.iterdir()) == []


def test_sidecar_writer_removes_temp_when_atomic_replace_fails(
    tmp_path: Path, monkeypatch
):
    judge, components = _judge_components_for_sidecar()
    state_dir = tmp_path / "state"
    real_unlink = mutation_store.os.unlink

    def remove_source_then_fail(source, destination, *, src_dir_fd, dst_dir_fd):
        assert destination == f"{judge}.json"
        real_unlink(source, dir_fd=src_dir_fd)
        raise OSError("injected sidecar replace failure")

    monkeypatch.setattr(mutation_store.os, "replace", remove_source_then_fail)
    with pytest.raises(OSError, match="injected sidecar replace failure"):
        mutation_store.write_judge_components(
            state_dir, judge=judge, components=components
        )

    sidecar_dir = state_dir / ".diagnostics" / "judge-components"
    assert list(sidecar_dir.iterdir()) == []


def test_sidecar_writer_removes_temp_after_file_fsync_failure(
    tmp_path: Path, monkeypatch
):
    judge, components = _judge_components_for_sidecar()
    state_dir = tmp_path / "state"
    real_fsync = mutation_store._durable.fsync

    def fail_sidecar_file_sync(descriptor):
        target = os.readlink(f"/proc/self/fd/{descriptor}")
        if target.endswith(".tmp"):
            raise OSError("injected sidecar file sync failure")
        return real_fsync(descriptor)

    monkeypatch.setattr(
        mutation_store._durable, "fsync", fail_sidecar_file_sync
    )
    with pytest.raises(OSError, match="injected sidecar file sync failure"):
        mutation_store.write_judge_components(
            state_dir, judge=judge, components=components
        )

    sidecar_dir = state_dir / ".diagnostics" / "judge-components"
    assert list(sidecar_dir.iterdir()) == []


def test_read_sidecar_reports_invalid_or_missing_sources_as_unavailable(
    tmp_path: Path,
):
    missing_state = tmp_path / "missing-state"
    assert mutation_store.read_judge_components(
        missing_state, judge="not-a-digest"
    ) is None
    assert not missing_state.exists()
    assert mutation_store.read_judge_components(
        missing_state, judge="a" * 64
    ) is None
    assert not missing_state.exists()

    empty_state = tmp_path / "empty-state"
    empty_state.mkdir()
    assert mutation_store.read_judge_components(
        empty_state, judge="a" * 64
    ) is None
    assert not (empty_state / ".diagnostics").exists()


def test_legacy_generation_path_sidecar_is_unavailable(tmp_path: Path):
    # (B602) A fully VALID current sidecar document, written by the real
    # writer, is unavailable when it sits at the legacy generation path.
    judge, components = _judge_components_for_sidecar()
    source_state = tmp_path / "source-state"
    mutation_store.write_judge_components(
        source_state, judge=judge, components=components
    )
    written = (
        source_state / ".diagnostics" / "judge-components" / f"{judge}.json"
    ).read_bytes()
    state_dir = tmp_path / "state"
    legacy_dir = state_dir / "judges" / judge
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "judge-components.json").write_bytes(written)

    assert mutation_store.read_judge_components(state_dir, judge=judge) is None
    # The same bytes at the current path ARE readable, so the refusal above
    # is about the legacy location, not about the document.
    current_dir = state_dir / ".diagnostics" / "judge-components"
    current_dir.mkdir(parents=True)
    (current_dir / f"{judge}.json").write_bytes(written)
    assert mutation_store.read_judge_components(state_dir, judge=judge) == components


@pytest.mark.parametrize("sidecar_kind", ["directory", "oversized"])
def test_reader_refuses_nonregular_or_oversized_sidecars(
    tmp_path: Path, sidecar_kind: str, monkeypatch
):
    judge = "a" * 64
    components = None
    if sidecar_kind == "oversized":
        judge, components = _judge_components_for_sidecar()
    sidecar_dir = tmp_path / ".diagnostics" / "judge-components"
    sidecar_dir.mkdir(parents=True)
    sidecar = sidecar_dir / f"{judge}.json"
    if sidecar_kind == "directory":
        sidecar.mkdir()
    else:
        mutation_store.write_judge_components(
            tmp_path, judge=judge, components=components
        )
        sidecar.write_bytes(
            sidecar.read_bytes()
            + b" "
            * (mutation_store._JUDGE_COMPONENTS_LIMIT + 1 - sidecar.stat().st_size)
        )
        real_fdopen = mutation_store.os.fdopen
        read_boundary_calls = []

        def record_fdopen(descriptor, mode="r", *args, **kwargs):
            if os.readlink(f"/proc/self/fd/{descriptor}") == str(sidecar):
                read_boundary_calls.append(descriptor)
            return real_fdopen(descriptor, mode, *args, **kwargs)

        monkeypatch.setattr(mutation_store.os, "fdopen", record_fdopen)

    assert mutation_store.read_judge_components(
        tmp_path, judge=judge
    ) is None
    if sidecar_kind == "oversized":
        assert read_boundary_calls == [], "oversized sidecar reached fdopen before refusal"


def test_reader_rechecks_the_size_after_reading_a_growing_sidecar(
    tmp_path: Path, monkeypatch
):
    judge, components = _judge_components_for_sidecar()
    sidecar_dir = tmp_path / ".diagnostics" / "judge-components"
    sidecar_dir.mkdir(parents=True)
    sidecar = sidecar_dir / f"{judge}.json"
    mutation_store.write_judge_components(
        tmp_path, judge=judge, components=components
    )
    sidecar.write_bytes(
        sidecar.read_bytes()
        + b" "
        * (mutation_store._JUDGE_COMPONENTS_LIMIT + 1 - sidecar.stat().st_size)
    )
    real_fstat = mutation_store.os.fstat

    def stale_fstat(descriptor):
        info = real_fstat(descriptor)
        if os.readlink(f"/proc/self/fd/{descriptor}") == str(sidecar):
            return SimpleNamespace(st_mode=info.st_mode, st_size=0)
        return info

    monkeypatch.setattr(mutation_store.os, "fstat", stale_fstat)
    assert mutation_store.read_judge_components(tmp_path, judge=judge) is None


def test_reader_io_error_closes_sidecar_descriptor_and_degrades_to_unavailable(
    tmp_path: Path, monkeypatch
):
    judge, components = _judge_components_for_sidecar()
    mutation_store.write_judge_components(
        tmp_path, judge=judge, components=components
    )
    opened_descriptors: list[int] = []

    def fail_fdopen(descriptor, mode):
        assert mode == "rb"
        opened_descriptors.append(descriptor)
        raise OSError("injected sidecar read failure")

    with monkeypatch.context() as scoped:
        scoped.setattr(mutation_store.os, "fdopen", fail_fdopen)
        result = mutation_store.read_judge_components(tmp_path, judge=judge)

    assert result is None
    assert len(opened_descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(opened_descriptors[0])


@pytest.mark.parametrize("raw", [b"\xff", b"{", b"[" * 2000 + b"]" * 2000])
def test_reader_refuses_invalid_utf8_json_and_nested_sidecars(
    tmp_path: Path, raw: bytes
):
    judge = "a" * 64
    sidecar_dir = tmp_path / ".diagnostics" / "judge-components"
    sidecar_dir.mkdir(parents=True)
    (sidecar_dir / f"{judge}.json").write_bytes(raw)

    assert mutation_store.read_judge_components(tmp_path, judge=judge) is None


def test_reader_refuses_wrong_schema_shape_and_component_digests(tmp_path: Path):
    judge, components = _judge_components_for_sidecar()
    mutation_store.write_judge_components(
        tmp_path, judge=judge, components=components
    )
    sidecar = (
        tmp_path / ".diagnostics" / "judge-components" / f"{judge}.json"
    )
    baseline = json.loads(sidecar.read_bytes())
    # Each variant below is malformed in its SHAPE, so each is re-signed first:
    # otherwise the binding check would reject it and hide the shape check.
    malformed_documents = (
        [],
        {**baseline, "schema": "assay-judge-components/1"},
        {**baseline, "judge_sha256": "b" * 64},
        {**baseline, "components": []},
        {
            **baseline,
            "components": {**baseline["components"], "unexpected": "field"},
        },
        {
            **baseline,
            "components": {**baseline["components"], "tree": "not-a-digest"},
        },
    )
    for document in malformed_documents:
        if isinstance(document, dict):
            _resign_sidecar(document, judge)
        sidecar.write_text(json.dumps(document), encoding="utf-8")
        assert mutation_store.read_judge_components(
            tmp_path, judge=judge
        ) is None


def test_sidecar_binding_refuses_a_replaced_component_digest(
    tmp_path: Path,
):
    # (B603) A damaged sidecar (one well-formed component digest replaced,
    # binding untouched) is unavailable and names NO cause -- the diagnostic
    # reports the component digests as unavailable rather than guessing.
    judge, components = _judge_components_for_sidecar()
    state_dir = tmp_path / "state"
    mutation_store.write_judge_components(
        state_dir, judge=judge, components=components
    )
    sidecar = state_dir / ".diagnostics" / "judge-components" / f"{judge}.json"
    document = json.loads(sidecar.read_bytes())
    document["components"]["tree"] = "b" * 64
    sidecar.write_text(json.dumps(document), encoding="utf-8")

    previous = mutation_store.read_judge_components(state_dir, judge=judge)
    assert previous is None
    result = mutation._judge_component_differences(
        components, {judge: previous}
    )
    assert result["components_available"] is False
    assert result["components"] == []
    assert result["passthrough_names"] == []


def test_sidecar_binding_refuses_components_copied_from_another_judge(
    tmp_path: Path,
):
    # (B603) Judge A's components AND binding, stored under judge B's own
    # name with judge B's `judge_sha256`: unavailable, because the binding is
    # recomputed from the requested judge.
    judge_a, components_a = _judge_components_for_sidecar()
    judge_b, _ = _judge_components_for_sidecar(("PATH",))
    state_dir = tmp_path / "state"
    source_state = tmp_path / "source-state"
    mutation_store.write_judge_components(
        source_state, judge=judge_a, components=components_a
    )
    document = json.loads(
        (
            source_state
            / ".diagnostics"
            / "judge-components"
            / f"{judge_a}.json"
        ).read_bytes()
    )
    document["judge_sha256"] = judge_b
    sidecar_dir = state_dir / ".diagnostics" / "judge-components"
    sidecar_dir.mkdir(parents=True)
    (sidecar_dir / f"{judge_b}.json").write_text(
        json.dumps(document), encoding="utf-8"
    )

    assert judge_a != judge_b
    assert mutation_store.read_judge_components(
        state_dir, judge=judge_b
    ) is None
    assert mutation_store.read_judge_components(
        state_dir, judge=judge_a
    ) is None


def test_judge_components_binding_is_pinned_to_a_fixed_digest():
    # (B603) The binding is used by both the writer and the reader, so a
    # change of its encoding would leave every other test green while making
    # every stored sidecar unreadable. The digest below was derived outside
    # the production code, never from a failing assertion: the payload is
    # `assay-judge-components-binding/1`, a NUL byte, then the sorted, unspaced
    # JSON `{"components":{"argv":"<64 c>","tree":"<64 b>"},
    # "judge_sha256":"<64 a>"}`, piped into sha256sum. The mapping below is
    # handed over in non-sorted order on purpose.
    judge = "a" * 64
    components = {"tree": "b" * 64, "argv": "c" * 64}
    assert mutation_store.judge_components_binding(judge, components) == (
        "c545e5612247e7e92c221b9b3d84b780bb69d645eccd5656be7314f6a1c9de32"
    )


def test_reader_refuses_sidecars_without_or_with_a_wrong_binding(
    tmp_path: Path,
):
    # (B603) Neither a missing binding key nor a wrong binding value is read.
    judge, components = _judge_components_for_sidecar()
    mutation_store.write_judge_components(
        tmp_path, judge=judge, components=components
    )
    sidecar = (
        tmp_path / ".diagnostics" / "judge-components" / f"{judge}.json"
    )
    baseline = json.loads(sidecar.read_bytes())
    assert baseline["binding_sha256"] == (
        mutation_store.judge_components_binding(judge, components)
    )
    without_binding = copy.deepcopy(baseline)
    del without_binding["binding_sha256"]
    wrong_binding = {**baseline, "binding_sha256": "0" * 64}
    wrong_judge_binding = {
        **baseline,
        "binding_sha256": mutation_store.judge_components_binding(
            "b" * 64, components
        ),
    }
    for document in (without_binding, wrong_binding, wrong_judge_binding):
        sidecar.write_text(json.dumps(document), encoding="utf-8")
        assert mutation_store.read_judge_components(
            tmp_path, judge=judge
        ) is None


def test_reader_refuses_an_older_v2_sidecar_document(tmp_path: Path):
    # (B603) A `/2` sidecar is unavailable: there is no compatibility reading.
    judge, components = _judge_components_for_sidecar()
    mutation_store.write_judge_components(
        tmp_path, judge=judge, components=components
    )
    sidecar = (
        tmp_path / ".diagnostics" / "judge-components" / f"{judge}.json"
    )
    baseline = json.loads(sidecar.read_bytes())
    older_with_binding = {**baseline, "schema": "assay-judge-components/2"}
    _resign_sidecar(older_with_binding)
    older_without_binding = {
        key: baseline[key]
        for key in ("schema", "judge_sha256", "components")
    }
    older_without_binding["schema"] = "assay-judge-components/2"
    for document in (older_with_binding, older_without_binding):
        sidecar.write_text(json.dumps(document), encoding="utf-8")
        assert mutation_store.read_judge_components(
            tmp_path, judge=judge
        ) is None


def test_judge_component_difference_rejects_nonmapping_passthrough_values():
    _, current = _judge_components_for_sidecar()
    previous_components = {**current, "passthrough_values": []}

    result = mutation._judge_component_differences(
        current, {"a" * 64: previous_components}
    )

    assert result["components_available"] is False
    assert result["components"] == []
    assert result["passthrough_names"] == []


def test_judge_component_difference_names_changed_path_values_exactly():
    _, current = _judge_components_for_sidecar(("PATH",))
    previous_components = {
        **current,
        "passthrough_values": {**current["passthrough_values"], "PATH": "f" * 64},
    }

    result = mutation._judge_component_differences(
        current, {"a" * 64: previous_components}
    )

    assert result["components_available"] is True
    assert result["components"] == ["passthrough_values"]
    assert result["passthrough_names"] == ["PATH"]
    assert result["passthrough_name_diagnostic"] == "passthrough name: PATH"


def test_hostile_sidecar_names_make_components_unavailable(tmp_path: Path):
    judge, components = _judge_components_for_sidecar(("PATH",))
    state_dir = tmp_path / "state"
    mutation_store.write_judge_components(
        state_dir, judge=judge, components=components
    )
    sidecar = state_dir / ".diagnostics" / "judge-components" / f"{judge}.json"
    baseline = json.loads(sidecar.read_bytes())
    hostile_name_sets = (
        ["PATH", "BAD\nNAME"],
        ["PATH", "BAD\x1b[31mNAME"],
        ["PATH", "A" * 129],
        ["PATH", *(f"X{index:03d}" for index in range(128))],
    )
    for names in hostile_name_sets:
        document = copy.deepcopy(baseline)
        _rewrite_sidecar_names(document, names)
        sidecar.write_text(json.dumps(document), encoding="utf-8")
        assert mutation_store.read_judge_components(state_dir, judge=judge) is None


def test_judge_component_diagnostic_bounds_generation_count(tmp_path: Path):
    _, components = _judge_components_for_sidecar()
    previous = {f"{index:064x}": components for index in range(33)}
    result = mutation._judge_component_differences(components, previous)
    assert result["components_available"] is False
    assert result["components"] == []
    assert result["passthrough_names"] == []


def test_judge_component_diagnostic_bounds_output_size(tmp_path: Path):
    judge, components = _judge_components_for_sidecar()
    state_dir = tmp_path / "state"
    mutation_store.write_judge_components(
        state_dir, judge=judge, components=components
    )
    sidecar = state_dir / ".diagnostics" / "judge-components" / f"{judge}.json"
    document = json.loads(sidecar.read_bytes())
    names = [f"N{index:03d}" + "A" * 124 for index in range(64)]
    _rewrite_sidecar_names(document, names)
    sidecar.write_text(json.dumps(document), encoding="utf-8")
    previous = mutation_store.read_judge_components(state_dir, judge=judge)
    assert previous is not None
    result = mutation._judge_component_differences(
        components, {judge: previous}
    )
    assert result["components_available"] is False
    assert result["components"] == []
    assert result["passthrough_names"] == []


def test_resume_over_a_tampered_sidecar_reports_digests_unavailable(
    git_repo: GitRepo, tmp_path: Path, monkeypatch, capsys
):
    # (B603) End to end: a sidecar whose component digest was replaced (binding
    # untouched) makes the resume report the component digests as unavailable
    # instead of naming a cause.
    _seed(git_repo, _BLIND_JUDGE)
    git_repo.write("assay.toml", _INSTANCE_LANE)
    git_repo.commit_all("pass an instance-scoped fact through")
    state_dir = tmp_path / "state"

    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-a")
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert len(_candidates(first)) == 1
    component_files = tuple(
        (state_dir / ".diagnostics" / "judge-components").glob("*.json")
    )
    assert len(component_files) == 1
    document = json.loads(component_files[0].read_bytes())
    assert document["components"]["tree"] != "b" * 64
    document["components"]["tree"] = "b" * 64
    component_files[0].write_text(json.dumps(document), encoding="utf-8")
    capsys.readouterr()

    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-b")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0
    assert len(_candidates(second)) == 1
    resume = next(event for event in second if event.get("event") == "resume")
    assert resume["rejected_total"] == 1
    assert resume["judge_mismatch_components_available"] is False
    assert resume["judge_mismatch_components"] == []
    stderr = capsys.readouterr().err
    assert "judge component digests are unavailable" in stderr
    assert "/workspaces/instance-a" not in stderr
    assert "/workspaces/instance-b" not in stderr


def test_legacy_resume_store_without_component_digests_still_rejects_safely(
    git_repo: GitRepo, tmp_path: Path, monkeypatch, capsys
):
    _seed(git_repo, _BLIND_JUDGE)
    git_repo.write("assay.toml", _INSTANCE_LANE)
    git_repo.commit_all("pass an instance-scoped fact through")
    state_dir = tmp_path / "state"

    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-a")
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert len(_candidates(first)) == 1
    component_files = tuple(
        (state_dir / ".diagnostics" / "judge-components").glob("*.json")
    )
    assert len(component_files) == 1
    component_files[0].unlink()
    capsys.readouterr()

    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-b")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0
    assert len(_candidates(second)) == 1
    resume = next(event for event in second if event.get("event") == "resume")
    assert resume["rejected_total"] == 1
    assert resume["judge_mismatch_components_available"] is False
    assert resume["judge_mismatch_components"] == []
    stderr = capsys.readouterr().err
    assert "judge component digests are unavailable" in stderr
    assert "/workspaces/instance-a" not in stderr
    assert "/workspaces/instance-b" not in stderr


def test_resume_over_component_generation_bound_reports_unavailable(
    git_repo: GitRepo, tmp_path: Path, monkeypatch, capsys
):
    _seed(git_repo, _BLIND_JUDGE)
    git_repo.write("assay.toml", _INSTANCE_LANE)
    git_repo.commit_all("pass an instance-scoped fact through")
    state_dir = tmp_path / "state"

    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-a")
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert len(_candidates(first)) == 1
    capsys.readouterr()

    # The direct diagnostic test pins the production cap of 32. Tighten it
    # here so this resume exercises the over-cap run path with one generation.
    monkeypatch.setattr(mutation, "MAX_JUDGE_MISMATCH_GENERATIONS", 0)
    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-b")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")

    assert _resumed(second) == 0
    assert len(_candidates(second)) == 1
    resume = next(event for event in second if event.get("event") == "resume")
    assert resume["rejected_total"] == 1
    assert resume["judge_mismatch_components_available"] is False
    assert resume["judge_mismatch_components"] == []
    assert "judge component digests are unavailable" in capsys.readouterr().err


def test_different_assay_injected_pythonpath_dirs_keep_one_judge_identity(
    tmp_path: Path,
):
    """Liveness and cold-witness prepend run-local plugins for the child.

    Those paths differ across runs, while the consumer's own passthrough
    PYTHONPATH remains identical and must be the only path value folded into
    the judge identity.
    """
    plan = make_plan(
        make_lane(
            argv=("pytest", "tests"),
            env_passthrough=("PYTHONPATH",),
        ),
        passthrough_source={"PYTHONPATH": "/checkout/src"},
    )

    first_liveness_dir = tmp_path / "run-one" / "liveness"
    first_receipt_dir = tmp_path / "run-one" / "receipt"
    first_liveness = liveness.inject_liveness_plugin(
        plan,
        liveness_dir=first_liveness_dir,
        diagnostics=None,
        liveness_policy="true",
    ).plan
    first = mutation_witness.inject_witness_plugin(
        first_liveness,
        plugin_dir=first_receipt_dir,
        liveness_plugin_path=first_liveness_dir / "assay_liveness_plugin.py",
    ).plan

    second_liveness_dir = tmp_path / "run-two" / "liveness"
    second_receipt_dir = tmp_path / "run-two" / "receipt"
    second_liveness = liveness.inject_liveness_plugin(
        plan,
        liveness_dir=second_liveness_dir,
        diagnostics=None,
        liveness_policy="true",
    ).plan
    second = mutation_witness.inject_witness_plugin(
        second_liveness,
        plugin_dir=second_receipt_dir,
        liveness_plugin_path=second_liveness_dir / "assay_liveness_plugin.py",
    ).plan

    assert first.env_effective["PYTHONPATH"] != second.env_effective["PYTHONPATH"]
    assert str(first_receipt_dir) in first.env_effective["PYTHONPATH"].split(os.pathsep)
    assert str(first_liveness_dir) in first.env_effective["PYTHONPATH"].split(os.pathsep)
    assert str(second_receipt_dir) in second.env_effective["PYTHONPATH"].split(os.pathsep)
    assert str(second_liveness_dir) in second.env_effective["PYTHONPATH"].split(os.pathsep)
    assert judge_sha256(tree_sha256="a" * 64, plan=first) == judge_sha256(
        tree_sha256="a" * 64, plan=second
    )

    other_consumer_plan = make_plan(
        make_lane(
            argv=("pytest", "tests"),
            env_passthrough=("PYTHONPATH",),
        ),
        passthrough_source={"PYTHONPATH": "/checkout/other-src"},
    )
    other_liveness = liveness.inject_liveness_plugin(
        other_consumer_plan,
        liveness_dir=first_liveness_dir,
        diagnostics=None,
        liveness_policy="true",
    ).plan
    other = mutation_witness.inject_witness_plugin(
        other_liveness,
        plugin_dir=first_receipt_dir,
        liveness_plugin_path=first_liveness_dir / "assay_liveness_plugin.py",
    ).plan
    assert judge_sha256(tree_sha256="a" * 64, plan=first) != judge_sha256(
        tree_sha256="a" * 64, plan=other
    )


def test_consumer_pythonpath_entry_equal_to_injected_path_is_preserved(
    tmp_path: Path,
):
    liveness_dir = tmp_path / "same-entry"
    lane = make_lane(
        argv=("pytest", "tests"), env_passthrough=("PYTHONPATH",), env={}
    )
    plan = make_plan(
        lane, passthrough_source={"PYTHONPATH": str(liveness_dir)}
    )
    injected = liveness.inject_liveness_plugin(
        plan,
        liveness_dir=liveness_dir,
        diagnostics=None,
        liveness_policy="true",
    ).plan
    assert injected.env_effective["PYTHONPATH"].split(os.pathsep) == [
        str(liveness_dir),
        str(liveness_dir),
    ]

    changed_plan = make_plan(
        lane, passthrough_source={"PYTHONPATH": "/consumer/other"}
    )
    changed = liveness.inject_liveness_plugin(
        changed_plan,
        liveness_dir=liveness_dir,
        diagnostics=None,
        liveness_policy="true",
    ).plan
    assert judge_sha256(tree_sha256="a" * 64, plan=injected) != judge_sha256(
        tree_sha256="a" * 64, plan=changed
    )


def test_rewritten_pythonpath_after_resolution_uses_the_current_value(
    tmp_path: Path,
):
    lane = make_lane(
        argv=("pytest", "tests"), env_passthrough=("PYTHONPATH",), env={}
    )
    plan = make_plan(
        lane, passthrough_source={"PYTHONPATH": "/consumer/original"}
    )
    liveness_dir = tmp_path / "liveness"
    injected = liveness.inject_liveness_plugin(
        plan,
        liveness_dir=liveness_dir,
        diagnostics=None,
        liveness_policy="true",
    ).plan
    rewritten = replace(
        injected,
        env_effective={
            **injected.env_effective,
            "PYTHONPATH": "/consumer/rewritten",
        },
    )
    assert judge_sha256(tree_sha256="a" * 64, plan=injected) != judge_sha256(
        tree_sha256="a" * 64, plan=rewritten
    )


_PYTEST_LANE = _LANE.replace(
    'argv = ["/bin/sh", "tests/judge.sh"]',
    'argv = ["python", "-m", "pytest", "-q", "tests"]',
).replace("env = {}", 'env = { PYTHONDONTWRITEBYTECODE = "1" }')


def test_real_resume_restores_records_across_run_local_liveness_dirs(
    git_repo: GitRepo, tmp_path: Path
):
    _seed(git_repo, _BLIND_JUDGE, lane=_PYTEST_LANE)
    git_repo.write(
        "tests/test_flag.py",
        "from pkg.flags import a\n\ndef test_flag_is_true():\n    assert a is True\n",
    )
    git_repo.commit_all("add pytest judgment for liveness resume")
    state_dir = tmp_path / "state"

    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    first_plan = next(event for event in first if event.get("event") == "plan")
    first_plugin = first_plan["liveness"]["plugin"]
    assert first_plan["liveness"]["active"] is True
    assert first_plugin
    assert len(_candidates(first)) == 1

    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    second_plan = next(event for event in second if event.get("event") == "plan")
    second_plugin = second_plan["liveness"]["plugin"]
    assert second_plan["liveness"]["active"] is True
    assert second_plugin != first_plugin
    assert _resumed(second) == 1
    assert _candidates(second) == []
    assert len(_records(state_dir)) == 1


def test_dropping_a_passthrough_declaration_re_executes(
    git_repo: GitRepo, tmp_path: Path, monkeypatch
):
    """The other side of the same coin: the lane's declared name SET is part
    of the identity, so a lane that stops passing something through is a
    different judge and does not resume."""
    _seed(git_repo, _BLIND_JUDGE)
    git_repo.write("assay.toml", _INSTANCE_LANE)
    git_repo.commit_all("pass an instance-scoped fact through")
    state_dir = tmp_path / "state"

    monkeypatch.setenv("INSTANCE_ROOT", "/workspaces/instance-a")
    _run(git_repo, state_dir, tmp_path / "first.jsonl")

    monkeypatch.delenv("INSTANCE_ROOT")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")
    assert _resumed(second) == 0
    assert len(_candidates(second)) == 1


def test_a_rejected_store_says_so_in_the_progress_stream(
    git_repo: GitRepo, tmp_path: Path
):
    """Round-1 review finding 2. A store whose every record is refused used
    to emit NOTHING -- the `resume` event fired only on a successful resume,
    so "the cache is cold" and "the cache is refused every single run" had
    one identical symptom: silence. `--resume` is a performance feature whose
    failure is invisible by construction unless it is counted."""
    _seed(git_repo, _BLIND_JUDGE)
    state_dir = tmp_path / "state"
    first = _run(git_repo, state_dir, tmp_path / "first.jsonl")
    assert [event for event in first if event.get("event") == "resume"] == [], (
        "a genuinely cold cache must stay silent -- the counter reports "
        "refusals, not first runs"
    )

    git_repo.write("tests/judge.sh", _STRICT_JUDGE)
    git_repo.commit_all("strengthen the suite")
    second = _run(git_repo, state_dir, tmp_path / "second.jsonl")

    resume_events = [event for event in second if event.get("event") == "resume"]
    assert len(resume_events) == 1
    assert resume_events[0]["resumed_total"] == 0
    assert resume_events[0]["rejected_total"] == 1


def test_the_worst_case_record_still_fits_the_readers_own_limit():
    """B071's size argument, re-pinned with `judge_sha256` present: the new
    field is 64 hex characters plus its key, and the worst case a maximal
    crash-tail pair can serialize to must still fit
    `MUTATION_STATE_RECORD_LIMIT`."""
    from assay.runner import COMMAND_TAIL_BYTES, CommandResult

    worst = "\x7f" * COMMAND_TAIL_BYTES
    result = CommandResult.__new__(CommandResult)
    object.__setattr__(result, "plan", make_plan(make_lane()))
    object.__setattr__(result, "stdout_tail", worst)
    object.__setattr__(result, "stderr_tail", worst)
    payload = {
        "schema_version": mutation_store.MUTATION_STATE_SCHEMA_VERSION,
        "candidate_id": "0" * 64,
        "judge_sha256": "0" * 64,
        "path": "infra/db-init/init-scripts/03c-create-workflow-core.sql",
        "operator": "sql:drop-unique",
        "replacement_sha256": "0" * 64,
        "source_sha256": "0" * 64,
        "lineno": 189,
        "description": "UNIQUE -> CHECK (true)",
        "outcome_bucket": "crashed",
        **mutation._crash_diagnostic_tails("crashed", result),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert len(encoded) < mutation_store.MUTATION_STATE_RECORD_LIMIT, len(encoded)


@pytest.mark.parametrize(
    ("fixture_name", "expected_bucket"),
    [
        ("iobench-killed.json", "killed"),
        ("iobench-survived.json", "survived"),
        # B184: synthetic 10.0.1-shape records (no real campaign left them).
        ("synthetic-crashed.json", "crashed"),
        ("synthetic-budget-exceeded.json", "budget_exceeded"),
    ],
)
def test_real_10_0_1_state_records_are_rejected_for_a_new_judge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixture_name: str,
    expected_bucket: str,
):
    """Old campaign records with either terminal bucket become routine cache misses.

    The fixture retains the real persisted record. The source and replacement
    bytes are not part of that format, so a minimal job supplies their recorded
    digests while the terminal evidence and execution provenance are parsed as-is.
    """
    fixture = (
        Path(__file__).parents[1]
        / "fixtures"
        / "mutation-state-10.0.1"
        / fixture_name
    )
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    assert payload["schema_version"] == mutation_store.MUTATION_STATE_SCHEMA_VERSION
    assert payload["outcome_bucket"] == expected_bucket

    job = SimpleNamespace(
        candidate_id=payload["candidate_id"],
        path=payload["path"],
        site=SimpleNamespace(
            operator=payload["operator"],
            replacement=b"fixture-replacement",
            start_byte=payload["start_byte"],
            end_byte=payload["end_byte"],
            apply=lambda original: b"fixture-replacement",
        ),
        original_text="fixture-source",
    )
    real_hashlib = mutation_store.hashlib

    def fixture_hash(data: bytes, *args, **kwargs):
        if data == b"fixture-source":
            digest = payload["source_sha256"]
        elif data == b"fixture-replacement":
            digest = payload["replacement_sha256"]
        else:
            return real_hashlib.sha256(data, *args, **kwargs)
        return SimpleNamespace(hexdigest=lambda: digest)

    monkeypatch.setattr(
        mutation_store, "hashlib", SimpleNamespace(sha256=fixture_hash)
    )
    monkeypatch.setattr(
        mutation_store, "candidate_id", lambda candidate: candidate.candidate_id
    )

    state_root = tmp_path / "state"
    state_root.mkdir()
    (state_root / f"{payload['candidate_id']}.json").write_bytes(fixture.read_bytes())
    current_judge = "f" * 64
    assert payload["judge_sha256"] != current_judge

    try:
        loaded = mutation_store._load_validated_state_record(
            state_root, job, judge=current_judge
        )
    except mutation.MutationStateError as exc:
        pytest.fail(
            "old state record should be REJECTED for its judge mismatch, not "
            f"raise {type(exc).__name__}: {exc}"
        )

    assert loaded is mutation_store._RECORD_REJECTED
