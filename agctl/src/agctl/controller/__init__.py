"""Shared controller lifecycle surface (review row 2: `agctl/controller/lifecycle.py`).

The stable surface exported here is the typed resolved launch specification and its ONE
builder (`build_launch_spec`, which calls `selection.select` internally), plus the durable
handle store and operations. Placement (a handle) and dry resolution go through the SAME
builder so the handle's chosen tuple can never drift from `agctl select`'s answer (AGC-84).
"""

from .handles import (
    PROTOCOL_VERSION,
    HandleError,
    HandleStore,
    exit_handle,
    handles_dir,
    start,
    state,
    steer,
)
from .lifecycle import (
    CREDENTIAL_REFERENCE_SCHEMA,
    HARNESS_PREFERENCE,
    OPERATIONS,
    ROLES,
    SESSION_KINDS,
    Credential,
    Inputs,
    LaunchRequest,
    LaunchSpec,
    build_launch_spec,
)

__all__ = [
    "CREDENTIAL_REFERENCE_SCHEMA",
    "Credential",
    "HARNESS_PREFERENCE",
    "HandleError",
    "HandleStore",
    "Inputs",
    "LaunchRequest",
    "LaunchSpec",
    "OPERATIONS",
    "PROTOCOL_VERSION",
    "ROLES",
    "SESSION_KINDS",
    "build_launch_spec",
    "exit_handle",
    "handles_dir",
    "start",
    "state",
    "steer",
]
