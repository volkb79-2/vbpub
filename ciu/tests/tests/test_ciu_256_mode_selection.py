"""CIU-256 — what a mode transition is told the new render selects.

`ciu up --mode` hands Compose the base render plus each rendered mode overlay as
separate ``-f`` arguments, and then removes the previous mode's residue. The set
it may remove is ``everything - (the services compose will create)``, so the
selection must be read off the COMPOSE DOCUMENTS that are about to be handed to
compose.

The released ciu 7.30.0 call site read it off the CIU **configuration** model
instead (``merged.get("services")``), a key that model never carries: services
in a CIU stack are phase entries (``[deploy.phases.<n>] services``). The
selection was therefore always empty, and the sweep removed every container of
the project — including the three compose had just created and waited healthy.

The oracles here are ``engine.rendered_service_names`` itself: its positive
answer, and every INDETERMINATE answer it REFUSES rather than collapsing into
"nothing is selected". ``engine.render_global_chain``-style dictionaries are
deliberately absent from this file: the point is that a config model is never
an input.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import engine  # noqa: E402

BASE = "services:\n  wordpress:\n    image: busybox:1.36\n  db:\n    image: postgres:16\n"
INSTALLER_OVERLAY = "services:\n  installer:\n    image: busybox:1.36\n"
VOLUME_OVERLAY = "volumes:\n  mode-data:\n"


def test_the_selection_is_the_services_of_the_base_render(tmp_path):
    """The positive: what compose will create, read from the rendered text."""
    assert engine.rendered_service_names(BASE) == {"wordpress", "db"}


def test_a_mode_overlay_contributes_its_own_service_to_the_selection():
    """CIU-249's overlays are separate `-f` documents: their services count.

    Reading only the base render would make the overlay's service look like
    residue and remove a container compose had just created.
    """
    assert engine.rendered_service_names(
        BASE, merged_compose_texts=[INSTALLER_OVERLAY, VOLUME_OVERLAY]
    ) == {"wordpress", "db", "installer"}


def test_the_same_service_in_two_documents_is_one_selection_entry():
    """A mode overlay that re-declares a base service adds no second name."""
    assert engine.rendered_service_names(
        BASE, merged_compose_texts=[BASE, INSTALLER_OVERLAY]
    ) == {"wordpress", "db", "installer"}


@pytest.mark.parametrize(
    "text, promise",
    [
        # a document compose itself could not read
        ("services: [\n", "cannot parse the base render"),
        # parsed fine, but not a compose document
        ("- a\n- b\n", "is not a Compose mapping (list)"),
        # a services key of the wrong shape
        ("services: []\n", "`services` is not a mapping (list)"),
        # a document that declares no service at all
        ("volumes:\n  data:\n", "declares no compose service"),
        # the shape the released call site passed silently: an explicit empty set
        ("services: {}\n", "declares no compose service"),
    ],
)
def test_every_indeterminate_render_refuses_instead_of_selecting_nothing(text, promise):
    """THE NEGATIVE that matters: no answer is never "select nothing".

    The sweep reads an empty selection as "the new render selects nothing", and
    then every container of the project is residue. So each of these refuses the
    transition rather than passing ``{}`` on (which is what the 7.30.0 call site
    did with an unparseable model lookup).
    """
    with pytest.raises(engine.ComposeError) as excinfo:
        engine.rendered_service_names(text)
    assert "[CIU-256]" in str(excinfo.value)
    assert promise in str(excinfo.value), str(excinfo.value)


def test_a_merged_overlay_that_cannot_be_read_refuses_by_its_position():
    """An unreadable OVERLAY is refused too, and the message says WHICH one.

    Skipping it would only shrink the selection, and a short selection removes
    containers compose has just created — the same defect one document later.
    """
    with pytest.raises(engine.ComposeError) as excinfo:
        engine.rendered_service_names(BASE, merged_compose_texts=["services: [\n"])
    message = str(excinfo.value)
    assert "cannot parse merged compose document #1" in message
    with pytest.raises(engine.ComposeError) as excinfo:
        engine.rendered_service_names(
            BASE, merged_compose_texts=["", "- a\n- b\n"]
        )
    assert "merged compose document #2 is not a Compose mapping (list)" in str(
        excinfo.value
    )


def test_the_ownership_fragment_keeps_its_tolerant_parse(tmp_path):
    """The deliberate asymmetry: labelling is best-effort, a removal is not.

    ``write_ownership_overlay`` shares the document parse with the selection (CIU-256), but a
    document compose itself would refuse must not stop labels being written for
    the ones that are readable — skipping it costs a label, never a container.
    """
    path = engine.write_ownership_overlay(
        tmp_path, BASE, {"ciu.instance": "abc"},
        merged_compose_texts=["- a\n- b\n", "services: []\n"],
    )
    assert path is not None
    document = path.read_text(encoding="utf-8")
    assert "installer:" not in document
    assert "wordpress:" in document


def test_the_ownership_fragment_propagates_an_unparseable_document(tmp_path):
    """The shared parse did not swallow what the old code did not: a
    malformed base render still raises.

    ``write_ownership_overlay`` builds an OVERLAY; it never repairs a render, and
    compose refuses a file it cannot parse when the `up` runs. So this branch is
    a re-raise, not a skip — the ONE asymmetric case: a document that
    PARSES but is not a mapping is skipped, a document that does not parse is
    an error, exactly as before CIU-256.
    """
    import yaml

    with pytest.raises(yaml.YAMLError):
        engine.write_ownership_overlay(
            tmp_path, "services: [\n", {"ciu.instance": "abc"},
            merged_compose_texts=[BASE],
        )
    assert not (tmp_path / ".ciu").exists()


def test_the_ownership_fragment_writes_nothing_from_a_non_mapping_base(tmp_path):
    """A base render that is not a compose document labels nothing at all.

    It is the ONE case where an overlay alone must not produce a fragment: the
    keyed merge would label services compose never sees.
    """
    assert engine.write_ownership_overlay(
        tmp_path, "- a\n- b\n", {"ciu.instance": "abc"},
        merged_compose_texts=[BASE],
    ) is None
