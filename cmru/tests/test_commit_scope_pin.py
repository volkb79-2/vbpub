"""Pin the Conventional-Commit SCOPE rule in ``version._bump_from_commits``.

A commit whose scope names a KNOWN project other than the one being bumped
must not raise that project's version. An unrecognised scope keeps the
historical path-based behaviour, so a typo'd or local scope cannot silently
downgrade a breaking change.

Written 2026-12-16 after measuring that main had NO direct test of the
``project_names=`` / ``known_project_names=`` branch: every test on main called
``_bump_from_commits`` with messages only, so the whole filter was unexercised.

Every assertion below was taken from a probe of the REAL function first; a
comment quoting a wrong expectation is how a pin passes for the wrong reason.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from cmru.version import _bump_from_commits, _project_scope_names


# A commit message must carry the COLON: `feat!` alone matches nothing, and
# `_CC_SUBJECT_SCOPE` requires a NON-EMPTY scope (`[^)]+`), so `feat()!:` is
# not a breaking marker either.
CMRU_NAMES = frozenset({"cmru", "cmru-dist"})
KNOWN = frozenset({"cmru", "cmru-dist", "ciu", "ciu-dist"})


def _bump(messages, project_names=CMRU_NAMES, known=KNOWN):
    return _bump_from_commits(
        messages, project_names=project_names, known_project_names=known
    )


# ---------------------------------------------------------------------------
# The filter itself
# ---------------------------------------------------------------------------

def test_a_breaking_change_scoped_to_another_known_project_does_not_bump_this_one():
    # The whole point of the rule: ciu's breaking change is not cmru's.
    assert _bump(["feat(ciu)!: retire the old verb"]) == "patch"


def test_a_breaking_change_scoped_to_this_project_still_bumps_it():
    assert _bump(["feat(cmru)!: retire the old verb"]) == "major"


def test_a_breaking_change_scoped_to_this_project_by_alias_still_bumps_it():
    assert _bump(["feat(cmru-dist)!: retire"]) == "major"


def test_a_multi_scope_feature_counts_when_one_of_its_scopes_is_this_project():
    # `scopes & project_names` -- ANY overlap retains the commit.
    assert _bump(["feat(cmru,ciu)!: retire"]) == "major"


def test_a_multi_scope_change_naming_only_other_projects_is_dropped():
    assert _bump(["feat(ciu,assay)!: retire"]) == "patch"


def test_an_unrecognised_scope_is_retained_so_it_cannot_downgrade_a_break():
    # Documented at version.py:358-360 -- an unknown scope must not silently
    # reduce a breaking change to a patch.
    assert _bump(["feat(bogus)!: retire"]) == "major"


def test_a_scopeless_breaking_change_is_retained():
    assert _bump(["feat!: retire"]) == "major"


def test_scope_matching_is_case_insensitive():
    assert _bump(["feat(CIU)!: retire"]) == "patch"


def test_multi_scope_parts_are_trimmed_before_matching():
    assert _bump(["feat( ciu , cmru )!: retire"]) == "major"


def test_dropping_the_other_project_break_leaves_only_this_projects_feature():
    # NOT "major": the ciu break is dropped, leaving `feat(cmru):` -> minor.
    # This witness catches a mutant that stops filtering entirely.
    assert _bump(["feat(ciu)!: retire", "feat(cmru): add"]) == "minor"


def test_the_filter_runs_only_when_both_name_sets_are_supplied():
    # Fail-safe: a caller passing neither gets the historical behaviour.
    assert _bump_from_commits(["feat(ciu)!: retire"], project_names=CMRU_NAMES) == "major"
    assert _bump_from_commits(["feat(ciu)!: retire"], known_project_names=KNOWN) == "major"


def test_an_empty_scope_is_not_a_breaking_marker_at_all():
    # `_CC_BREAKING` and `_CC_SUBJECT_SCOPE` both require a non-empty scope.
    # Measured, not assumed: this yields patch with no filter involvement.
    assert _bump(["feat()!: retire"]) == "patch"


def test_a_non_conventional_subject_yields_patch():
    assert _bump(["Update the readme"]) == "patch"


# ---------------------------------------------------------------------------
# _project_scope_names -- the candidate set the filter matches against
# ---------------------------------------------------------------------------

def test_scope_names_include_the_id_and_the_declared_scm_dist():
    project = SimpleNamespace(prefix="cmru-v", cwd="cmru", scm_dist="cmru-dist")
    assert _project_scope_names("cmru", project) == frozenset({"cmru", "cmru-dist"})


def test_scope_names_include_the_basename_of_the_cwd():
    # EXACT, not `"demo" in names`. The leaf must DIFFER from both the project
    # id and the prefix stem, or the extra candidate is invisible: with
    # cwd="tools/demo" the basename IS "demo" and the set stays {"demo"}.
    # Measured -- a containment assertion let the whole-path mutant SURVIVE.
    project = SimpleNamespace(prefix="demo-v", cwd="tools/otherdir", scm_dist=None)
    assert _project_scope_names("demo", project) == frozenset({"demo", "otherdir"})


def test_scope_names_fall_back_to_the_project_root_name_when_cwd_is_absent():
    project = SimpleNamespace(project_root=Path("/x/myroot"))
    assert _project_scope_names("demo", project) == frozenset({"demo", "myroot"})


def test_scope_names_with_no_attributes_are_just_the_project_id():
    assert _project_scope_names("demo", SimpleNamespace()) == frozenset({"demo"})


def test_scope_names_derive_the_tag_stem_from_the_prefix_when_scm_dist_is_absent():
    # `prefix[:-2]` is the "strip the trailing -v" branch (version.py:344).
    assert _project_scope_names(
        "demo", SimpleNamespace(prefix="other-v")
    ) == frozenset({"demo", "other"})


def test_scope_names_accept_a_prefix_that_does_not_end_in_dash_v():
    # A prefix outside the `<stem>-v` convention contributes nothing, and None
    # candidates must be dropped rather than become the string "None".
    assert _project_scope_names(
        "demo", SimpleNamespace(prefix="plain")
    ) == frozenset({"demo"})


def test_scope_names_lowercase_every_candidate():
    # Matching later lowercases the scope, so the candidate set must too.
    project = SimpleNamespace(prefix="Demo-v", cwd="Demo", scm_dist="Demo-Dist")
    assert _project_scope_names("demo", project) == frozenset({"demo", "demo-dist"})


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))


# ---------------------------------------------------------------------------
# rollout.py:39 -- `RetainedArtifact` is declared frozen and immutable.
# R2 attempt 4, shard 4: `bool-const-flip True->False` at this site SURVIVED,
# i.e. the 6882-test suite cannot tell a frozen dataclass from a mutable one.
# ---------------------------------------------------------------------------

def test_retained_artifact_refuses_attribute_assignment():
    from dataclasses import FrozenInstanceError
    from pathlib import Path
    from cmru.rollout import RetainedArtifact

    artifact = RetainedArtifact(
        path=Path("artifact"), sha256="0" * 64, version="1.2.3",
        tag="demo-v1.2.3", commit="a" * 40, evidence_path=Path("evidence"),
    )
    with pytest.raises((FrozenInstanceError, AttributeError)):
        artifact.version = "9.9.9"


def test_retained_artifact_declares_the_frozen_flag():
    # A non-frozen dataclass is ALSO hashable (by identity), so a hashability
    # assertion cannot see this mutant. The flag is the decisive witness.
    from cmru.rollout import RetainedArtifact

    assert RetainedArtifact.__dataclass_params__.frozen is True
