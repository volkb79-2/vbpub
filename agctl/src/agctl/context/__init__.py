"""First-party compaction economics for explicit, read-only context inputs.

Imports are lazy so registering agctl's delegated CLI does not load the model
or event reader before a context verb is selected. Only :func:`read_events`
opens a file, and it opens only the path its caller passes.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS = {
    "Observer": ("live", "Observer"),
    "OrientationStep": ("model", "OrientationStep"),
    "Pricing": ("model", "Pricing"),
    "Scenario": ("model", "Scenario"),
    "Workload": ("model", "Workload"),
    "advise": ("live", "advise"),
    "analyze": ("model", "analyze"),
    "cycle": ("model", "cycle"),
    "forecast": ("model", "forecast"),
    "optimize": ("model", "optimize"),
    "orientation_cost_for_steps": ("model", "orientation_cost_for_steps"),
    "orientation_ledger": ("model", "orientation_ledger"),
    "productive_cost": ("model", "productive_cost"),
    "read_events": ("live", "read_events"),
    "replay": ("boundary", "replay"),
    "reset_cost": ("model", "reset_cost"),
    "scenario_from_dict": ("model", "scenario_from_dict"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute_name = target
    value = getattr(import_module(f"{__name__}.{module_name}"), attribute_name)
    globals()[name] = value
    return value
