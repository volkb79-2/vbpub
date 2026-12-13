"""Closed vocabularies published by the session-family usage report schema.

The report schema (`schemas/session-family-usage-v1.schema.json`) declares
these values as enums. They live here as string enums so production emission
sites name a member instead of repeating a literal. `REPORT_ENUMS` maps every
schema JSON Pointer that declares an enum to its `StrEnum`; duplicate schema
paths intentionally reuse `Client` and `Role`. A test discovers every enum node
in the published schema, compares each value set exactly, and requires every
`StrEnum` defined here to appear in the map. JSON serialization is unchanged: a
`StrEnum` member is the same string the literal used to be.
"""

from __future__ import annotations

from enum import StrEnum


class IssueCode(StrEnum):
    """Every issue code the report schema accepts."""

    AMBIGUOUS_CLAUDE_USAGE = "ambiguous_claude_usage"
    CONFLICTING_CLAUDE_USAGE = "conflicting_claude_usage"
    DUPLICATE_CLAUDE_USAGE = "duplicate_claude_usage"
    DUPLICATE_FILE_ALIAS = "duplicate_file_alias"
    DUPLICATE_MEMBER = "duplicate_member"
    DUPLICATE_RUN = "duplicate_run"
    DUPLICATE_SIDECAR_ID = "duplicate_sidecar_id"
    DUPLICATE_SUBAGENT_ID = "duplicate_subagent_id"
    INCOMPLETE_CLAUDE_FAMILY = "incomplete_claude_family"
    INVALID_SUBAGENT_TRANSCRIPT = "invalid_subagent_transcript"
    MALFORMED_SIDECAR = "malformed_sidecar"
    MALFORMED_SOURCE_RECORD = "malformed_source_record"
    MISSING_FAMILY_ENTRY = "missing_family_entry"
    MISSING_MEMBER_CWD = "missing_member_cwd"
    MISSING_PARENT = "missing_parent"
    MISSING_PI_SESSION = "missing_pi_session"
    MISSING_PRIMARY = "missing_primary"
    MISSING_PRIMARY_ID = "missing_primary_id"
    MISSING_PROJECT_METADATA = "missing_project_metadata"
    MISSING_RUN_LOG = "missing_run_log"
    MISSING_SESSION_ID = "missing_session_id"
    MISSING_SIDECAR = "missing_sidecar"
    MISSING_SUBAGENT_TRANSCRIPT = "missing_subagent_transcript"
    NO_USAGE_RECORDED = "no_usage_recorded"
    ORPHAN_SIDECAR = "orphan_sidecar"
    PARENT_CYCLE = "parent_cycle"
    PATH_RESOLUTION_FAILED = "path_resolution_failed"
    PRIMARY_IDENTITY_MISMATCH = "primary_identity_mismatch"
    RUN_SOURCE_RELOCATED = "run_source_relocated"
    RUNS_DIR_UNAVAILABLE = "runs_dir_unavailable"
    UNLISTED_REQUESTED_SUBAGENT = "unlisted_requested_subagent"
    UNIDENTIFIED_CLAUDE_USAGE = "unidentified_claude_usage"
    UNREADABLE_CLAUDE_PROJECT_STORE = "unreadable_claude_project_store"
    UNREADABLE_CLAUDE_STORE = "unreadable_claude_store"
    UNREADABLE_CLAUDE_STORE_ENTRY = "unreadable_claude_store_entry"
    UNREADABLE_CLAUDE_TRANSCRIPT = "unreadable_claude_transcript"
    UNREADABLE_CODEX_TRANSCRIPT = "unreadable_codex_transcript"
    UNREADABLE_FAMILY_ENTRY = "unreadable_family_entry"
    UNREADABLE_LAUNCH_TRANSCRIPT = "unreadable_launch_transcript"
    UNREADABLE_OPENCODE_STORE = "unreadable_opencode_store"
    UNREADABLE_PI_SESSION = "unreadable_pi_session"
    UNREADABLE_PI_STORE = "unreadable_pi_store"
    UNREADABLE_PRIMARY = "unreadable_primary"
    UNREADABLE_RUN_LOG = "unreadable_run_log"
    UNREADABLE_SESSION = "unreadable_session"
    UNREADABLE_SIDECAR = "unreadable_sidecar"
    UNREADABLE_SUBAGENT_DIRECTORY = "unreadable_subagent_directory"
    UNREADABLE_SUBAGENT_TRANSCRIPT = "unreadable_subagent_transcript"
    UNRESOLVED_RUN_PATH = "unresolved_run_path"
    UNSUPPORTED_RUN_LOG = "unsupported_run_log"
    UNSUPPORTED_SESSION_SOURCE = "unsupported_session_source"


class Role(StrEnum):
    """Report session roles."""

    CONTROLLER = "controller"
    CONTROLLER_RUN = "controller-run"
    CODEX_RUN = "codex-run"
    SESSION = "session"
    SUBAGENT = "subagent"


class FamilyStatus(StrEnum):
    """Family completeness statuses."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    INDETERMINATE = "indeterminate"


class IssueDisposition(StrEnum):
    """Issue dispositions."""

    INFORMATIONAL = "informational"
    PARTIAL = "partial"
    INDETERMINATE = "indeterminate"


class ContextPointKind(StrEnum):
    """Parent context-curve point kinds."""

    SAMPLE = "sample"
    COMPACTION = "compaction"
    FINAL = "final"


class CompactionStatus(StrEnum):
    """Why the latest compaction is or is not claimed as the latest."""

    NONE = "none"
    AVAILABLE = "available"
    TIMEZONE_UNQUALIFIED = "timezone-unqualified"
    MISSING_OR_INVALID_TIMESTAMP = "missing-or-invalid-timestamp"


class Client(StrEnum):
    """Session clients."""

    CLAUDE = "claude"
    CODEX = "codex"
    CODEX_EXEC = "codex-exec"
    OPENCODE = "opencode"
    PI = "pi"
    REASONIX = "reasonix"


class SourceFormat(StrEnum):
    """Source transcript formats."""

    CLAUDE_CODE = "claude-code"
    CODEX = "codex"
    CODEX_EXEC = "codex-exec"
    OPENCODE = "opencode"
    PI = "pi"
    REASONIX = "reasonix"


# Every JSON Pointer in the published report schema whose node declares an
# `enum`. The schema deliberately reuses `Client` for the family and session
# client and `Role` for the session and compaction role, so a class may appear
# at more than one path.
REPORT_ENUMS: dict[str, type[StrEnum]] = {
    "/properties/last_compaction_status": CompactionStatus,
    "/$defs/family/properties/client": Client,
    "/$defs/family/properties/status": FamilyStatus,
    "/$defs/issue/properties/code": IssueCode,
    "/$defs/issue/properties/disposition": IssueDisposition,
    "/$defs/session/properties/role": Role,
    "/$defs/session/properties/client": Client,
    "/$defs/session/properties/source_format": SourceFormat,
    "/$defs/contextPoint/properties/kind": ContextPointKind,
    "/$defs/compaction/properties/role": Role,
}
