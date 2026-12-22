from __future__ import annotations

from cowtree.errors import (
    BackendFailed,
    CowError,
    InspectionFailed,
    LeaseHeld,
    PathRefused,
    RootInvalid,
    SpaceRefused,
)


def test_error_codes_and_optional_backend_context():
    assert CowError.code == "cow"
    assert RootInvalid.code == "root-invalid"
    assert SpaceRefused.code == "space"
    assert PathRefused.code == "path"
    assert BackendFailed.code == "backend"
    assert LeaseHeld.code == "lease"
    assert InspectionFailed.code == "inspection"

    bare = BackendFailed("stat", None)
    assert str(bare) == "backend operation 'stat' failed"
    detailed = BackendFailed("clone", 18, "/input/tree", "unsupported")
    assert str(detailed) == "backend operation 'clone' failed (errno=18) at '/input/tree': unsupported"


def test_inspection_failure_names_the_path_and_preserves_the_os_error():
    denied = PermissionError(13, "Permission denied")
    target = InspectionFailed("the CoW target for 'iso'", "/area/myrepo/downloads/iso", denied, root="/area")
    assert target.errno == 13 and target.error is denied and target.__cause__ is None
    assert str(target) == (
        "cannot inspect the CoW target for 'iso' at '/area/myrepo/downloads/iso' under the configured CoW root "
        "(MDT_COW_ROOT='/area'): EACCES (13): Permission denied; whether it exists is unproven, so plain mode "
        "cannot be assumed"
    )
    root = InspectionFailed("MDT_COW_ROOT", "/area", OSError(116, "Stale file handle"))
    assert str(root) == (
        "cannot inspect MDT_COW_ROOT at '/area': ESTALE (116): Stale file handle; whether it exists is unproven, "
        "so plain mode cannot be assumed"
    )


def test_os_error_text_keeps_an_errno_without_a_symbolic_name_and_a_bare_error():
    from cowtree.errors import _os_error_text

    assert _os_error_text(PermissionError(13, "denied")) == "EACCES (13): denied"
    assert _os_error_text(OSError(4095, "odd")) == "errno 4095: odd"
    assert _os_error_text(OSError()) == ""
