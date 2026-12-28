"""Compaction execution: ONE operation id across validated spec, receipt, native request, delivery.

Review step 5 moves the compaction EXECUTION into the shared lifecycle while reusing, never
reimplementing, `scripts/controller/ctl-compact.py`'s validation, rotation, archive and handover
primitives (that script is loaded by path as one module object, the pattern its siblings use).
What this module adds:

* `agctl-compact-operation/1` — one operation id carried across the validated spec, the
  per-session receipt (`receipts/<operation_id>.json` under the write base, atomic through
  `write_atomic`, written under the `ctl-compact` claim), the optional save-only prepared
  receipt `agctl-compact-prepared/1`, the native harness request and its completion;
* a withholding REFUSAL MATRIX: invalid spec, stale plan (a block number that is not the next
  one, or an already-applied payload), interrupted publication (a receipt records the published
  prefix with the exact steps that landed), a receipt from another session, a partial launch
  failure (the files landed but the helper could not start or exited unconfirmed) and a failed
  or ineffective native reset (no confirmed compaction, the footer percent did not drop, or the
  fill was not measured below the threshold). Every outcome reports `landed_steps` — which of
  handover, state, guidance, prompt, decisions_archive and receipt actually landed — and a
  refusal never claims a step it did not cause;
* save-only mode (publication independent of native compaction), and the two DEC-017 recovery
  flows: a FRESH session and a REOPENED pane, both from the newest handover block's FIRST
  ACTION and READ FIRST pointers; DEC-018's declared order and whole-section rotation are the
  reused `append_state_section`'s own guarantees;
* the native request goes through the harness adapter (`harnesses.compact_adapter`): Claude pane
  preflight, helper argv and session-bound hook receipt; Pi idle-footer preflight, helper argv
  and footer-drop / exit receipt; Codex is a DECLARED unsupported capability refusal. The helper
  runner and the pane capture are injectable seams; no live pane is touched here.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from ..config import ConfigError
from ..harnesses import compact_adapter, run_helper, spawn_helper

OPERATION_SCHEMA = "agctl-compact-operation/1"
RECEIPT_SCHEMA = "agctl-compact-receipt/1"
PREPARED_SCHEMA = "agctl-compact-prepared/1"
RECEIPTS_DIR = "receipts"
PREPARED_DIR = "compact-prepared"
COMPACT_MODULE_NAME = "ctl_compact_helpers"

# The publication steps, in the order they land.
STEP_ORDER = ("handover", "state", "decisions_archive", "guidance", "prompt", "receipt")

FRESH_FLOW = "fresh-session"
REOPEN_FLOW = "reopen-pane"

DEFAULT_HELPER_TIMEOUT = 3900
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

_LABEL_RE = re.compile(r"^(?:#+\s*)?(?:FIRST ACTION|READ FIRST)\b")
_READ_FIRST_RE = re.compile(r"^(?:#+\s*)?READ FIRST\b")
_RESUME_RE = re.compile(r"^## RESUME HERE #(\d+)\b")


class CompactionError(Exception):
    """A compaction refusal; callers map it to exit 2 (never a silent partial)."""

    exit_code = 2

    def __init__(self, message: str, *, landed_steps: Sequence[str] = (),
                 operation_id: str | None = None, kind: str = "invalid-spec") -> None:
        super().__init__(message)
        self.landed_steps = list(landed_steps)
        self.operation_id = operation_id
        self.kind = kind


# --- the reused script module: loaded by PATH, one object per process -------------------------


def ctl_compact() -> Any:
    """`scripts/controller/ctl-compact.py` by path, one module object per process.

    The script publishes itself under `SHARED_MODULE_NAME`; a load here after that returns the
    same object, so `Refusal` and `read_caps_cache` are never duplicated.
    """

    registered = sys.modules.get(COMPACT_MODULE_NAME)
    if registered is not None and hasattr(registered, "compact"):
        return registered
    override = os.environ.get("AGCTL_CTL_COMPACT", "")
    if override:
        path = Path(override)
        if not path.is_file():
            raise CompactionError(f"AGCTL_CTL_COMPACT names no file: {path}")
    else:
        from .. import gitstate

        root, detail = gitstate.discover_root(None, Path.cwd())
        if root is None:
            raise CompactionError(
                f"cannot locate scripts/controller/ctl-compact.py: no repository root ({detail}); "
                "set AGCTL_CTL_COMPACT or run inside the checkout")
        path = Path(root) / "scripts" / "controller" / "ctl-compact.py"
        if not path.is_file():
            raise CompactionError(
                f"cannot locate scripts/controller/ctl-compact.py under the repository root {root}")
    spec = importlib.util.spec_from_file_location("agctl_ctl_compact_source", path)
    if spec is None or spec.loader is None:  # pragma: no cover - a .py file always has a loader
        raise CompactionError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:  # pragma: no cover - a broken script, not a compaction state
        sys.modules.pop(spec.name, None)
        raise
    return module


def _configure_ctl(ctl: Any, ctl_defaults: Path | None) -> None:
    """Load the caps/geometry ctl-compact's functions read from their module globals (seam)."""

    if ctl_defaults is None:
        return
    try:
        ctl.read_caps_cache = ctl.read_caps(ctl_defaults)
        ctl.read_geometry_cache = ctl.read_geometry_config(ctl_defaults)
    except ctl.Refusal as error:
        raise CompactionError(str(error), kind="invalid-spec") from None


# --- normalized inputs ---------------------------------------------------------------------


@dataclass(frozen=True)
class Spec:
    """A validated compaction payload: the four elements and the optional decision ids."""

    block: str
    guidance: str
    prompt: str
    section: str
    decision_ids: tuple[str, ...]

    @property
    def guidance_mode(self) -> str:
        return "bare" if not self.guidance.strip() else "typed"

    def texts(self) -> dict[str, str]:
        texts = {"handover block": self.block, "resume prompt": self.prompt,
                 "STATE section": self.section}
        if self.guidance_mode == "typed":
            texts["guidance"] = self.guidance
        return texts


def parse_spec(ctl: Any, payload: str, *,
               bases: Sequence[tuple[str, Path]] | None = None) -> Spec:
    """Validate a `=== SECTION ===` payload through the reused parser (never re-implemented).

    Every refusal here is an exit-2 caller-content refusal decidable before a byte is written:
    missing/duplicated/unknown markers, an empty handover, prompt or STATE section, content
    checks (duplicate text, missing referenced path, no first action), invalid/duplicated
    decision ids. `bases` is handed to `check_texts` unchanged (the commit-relative path bases
    `ctl compact` derives from the state dir; None keeps the script's own default).
    """

    try:
        sections = ctl.parse_spec(payload)
    except ctl.Refusal as error:
        raise CompactionError(str(error), kind="invalid-spec") from None
    block = sections["HANDOVER"] + "\n"
    guidance = sections["GUIDANCE"] + "\n"
    prompt = sections["PROMPT"] + "\n"
    section = sections["STATE"] + "\n"
    if not block.strip():
        raise CompactionError("the handover block is empty; a handover block with nothing in it "
                              "is not a block")
    if not prompt.strip():
        raise CompactionError("the resume prompt is empty; a compacted session would never be "
                              "re-primed")
    if not section.strip():
        raise CompactionError("the STATE section is empty; nothing would be recorded")
    decision_ids: list[str] = []
    if "DECISIONS" in sections:
        for number, raw in enumerate(sections["DECISIONS"].splitlines(), start=1):
            candidate = raw.strip()
            if not candidate:
                continue
            if not ctl.DECISION_ID_RE.fullmatch(candidate):
                raise CompactionError(
                    f"spec line === DECISIONS === + {number}: {candidate!r} is not a decision id")
            if candidate in decision_ids:
                raise CompactionError(
                    f"=== DECISIONS === line {number}: {candidate} appears twice; one payload "
                    "cannot archive the same entry twice")
            decision_ids.append(candidate)
    spec = Spec(block=block, guidance=guidance, prompt=prompt, section=section,
                decision_ids=tuple(decision_ids))
    try:
        ctl.check_texts(spec.texts(), spec.prompt,
                        bases=list(bases) if bases is not None else None)
    except ctl.Refusal as error:
        raise CompactionError(str(error), kind="invalid-spec") from None
    return spec


# --- write targets and receipts -------------------------------------------------------------


def _validate_id(value: str, what: str) -> str:
    if not ID_RE.fullmatch(value):
        raise CompactionError(f"invalid {what} {value!r}: a plain name, not a path")
    return value


def write_targets(ctl: Any, state_dir: Path, role: str, *,
                  names: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Resolve every write target the way `ctl compact` does (the reader's base, distinct names).

    Raises `CompactionError` (`invalid-spec`) on a redirected/colliding/escaping target before a
    byte changes, and on a missing state directory or unwritable base.
    """

    supplied = names or {}
    target_names = {
        "handoff": supplied.get("handoff", "HANDOFF.md"),
        "state": supplied.get("state", "STATE.md"),
        "archive": supplied.get("archive", "STATE-archive.md"),
        "guidance": supplied.get("guidance", "compact-guidance.txt"),
        "prompt": supplied.get("prompt", "compact-prompt.txt"),
        "log": supplied.get("log", "compact-launch.log"),
    }
    if not state_dir.is_dir():
        raise CompactionError(f"missing state directory: {state_dir}")
    if role:
        _validate_id(role, "role")
        write_role, role_source = role, "--topic"
    else:
        write_role, role_source = ctl.derive_role(state_dir)
    write_base, write_base_source = ctl.compact_write_base(state_dir, write_role)
    if not write_base.is_dir() or not os.access(write_base, os.W_OK):
        raise CompactionError(f"the directory holding this role's files is not writable: "
                              f"{write_base}")
    overrides: dict[str, Path] = {}
    if write_role:
        handoff_dir, handoff_source = ctl.handoff_base(state_dir, write_role)
        if handoff_dir.resolve() != write_base.resolve():
            overrides["handoff"] = handoff_dir
    try:
        targets = ctl.resolve_write_targets(write_base, target_names, bases=overrides)
    except ctl.Refusal as error:
        raise CompactionError(str(error)) from None
    return {
        "role": write_role,
        "role_source": role_source,
        "write_base": write_base,
        "write_base_source": write_base_source,
        "handoff_source": handoff_source if write_role else write_base_source,
        "targets": targets,
    }


def _receipt_path(write_base: Path, operation_id: str) -> Path:
    return write_base / RECEIPTS_DIR / f"{_validate_id(operation_id, 'operation id')}.json"


def read_receipt(write_base: Path, operation_id: str) -> dict[str, Any] | None:
    """The per-session receipt for `operation_id`, or None when no receipt exists."""

    path = _receipt_path(write_base, operation_id)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as error:
        raise CompactionError(f"cannot read the compaction receipt {path}: {error}",
                              kind="interrupted-publication") from None
    if not isinstance(payload, dict) or payload.get("schema") != RECEIPT_SCHEMA:
        raise CompactionError(f"{path}: not a {RECEIPT_SCHEMA} receipt",
                              kind="interrupted-publication")
    if payload.get("operation_id") != operation_id:
        raise CompactionError(
            f"{path}: receipt operation id {payload.get('operation_id')!r} does not match its "
            f"file name {operation_id!r}", kind="interrupted-publication")
    return payload


def _write_receipt(ctl: Any, write_base: Path, receipt: dict[str, Any]) -> Path:
    path = _receipt_path(write_base, str(receipt["operation_id"]))
    ctl.write_atomic(path, json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    return path


def _landed_from_receipt(receipt: Mapping[str, Any]) -> list[str]:
    recorded = receipt.get("landed_steps")
    rows = recorded if isinstance(recorded, list) else []
    return [step for step in STEP_ORDER if step in rows]


def _check_receipt(write_base: Path, operation_id: str, receipt: dict[str, Any] | None, *,
                   role: str, session_id: str | None) -> str | None:
    """Inspect an existing receipt for `operation_id` BEFORE any write.

    Returns `None` for a fresh operation, `"replay"` for a COMPLETE receipt naming the same
    session and role (the same operation id is not re-applied), or raises:
    * a receipt naming ANOTHER session or role → wrong-session refusal;
    * a receipt recording a published prefix (no `completed: true`) → interrupted-publication
      refusal naming exactly the steps that landed.
    """

    if receipt is None:
        return None
    landed = _landed_from_receipt(receipt)
    recorded_session = receipt.get("session_id")
    recorded_role = receipt.get("role")
    if (session_id is not None and recorded_session is not None
            and recorded_session != session_id):
        raise CompactionError(
            f"the receipt for operation {operation_id!r} belongs to session "
            f"{recorded_session!r}, not this session {session_id!r}",
            landed_steps=landed, operation_id=operation_id, kind="wrong-session")
    if recorded_role is not None and role and recorded_role != role:
        raise CompactionError(
            f"the receipt for operation {operation_id!r} belongs to role {recorded_role!r}, "
            f"not this role {role!r}",
            landed_steps=landed, operation_id=operation_id, kind="wrong-session")
    if receipt.get("completed") is True:
        return "replay"
    native = receipt.get("native")
    if (isinstance(native, dict) and native.get("kind") == "launched-detached"
            and "receipt" in landed):
        # A detached launch is neither confirmed nor failed: every step landed and the helper
        # was started. Re-invoking the SAME operation id must not launch a second helper, so it
        # is reported as a replay (nothing re-applied) rather than as an interrupted prefix.
        return "replay"
    missing = [step for step in STEP_ORDER if step not in landed]
    raise CompactionError(
        f"the receipt for operation {operation_id!r} records an INTERRUPTED PUBLICATION: the "
        f"landed steps are {', '.join(landed) or 'none'}; not landed: {', '.join(missing)}. The "
        "published prefix is the recovery: do not retry the same block number, write the next "
        "block number or follow the recovery pointers from the handover.",
        landed_steps=landed, operation_id=operation_id, kind="interrupted-publication")


# --- recovery pointers (DEC-017's two flows) -------------------------------------------------


def newest_handover_block(text: str) -> str:
    """The highest-numbered `## RESUME HERE #N` block of a HANDOFF text (plain or divider style).

    The same selection the reader makes: highest number wins, a tie goes to the later line. The
    block ends at the next block header or a `# ` line; in the divider style (`## FIRST ACTION`
    headings) sibling `## ` headings are CONTENT, in the plain style they end the block.
    """

    lines = text.splitlines(keepends=True)
    headers = [(index, int(match.group(1))) for index, line in enumerate(lines)
               if (match := _RESUME_RE.match(line))]
    if not headers:
        return ""
    start, _number = max(headers, key=lambda pair: (pair[1], pair[0]))
    hard = len(lines)
    for index in range(start + 1, len(lines)):
        if _RESUME_RE.match(lines[index]) or lines[index].startswith("# "):
            hard = index
            break
    region = lines[start:hard]
    divider = any(re.match(r"^## +(?:FIRST ACTION|READ FIRST)\b", line) for line in region)
    if not divider:
        for index in range(start + 1, hard):
            if lines[index].startswith("## "):
                hard = index
                break
    return "".join(lines[start:hard])


def recovery_pointers(handoff_text: str) -> dict[str, str]:
    """The FIRST ACTION and READ FIRST lines of the newest handover block (DEC-017 pointers).

    Both shapes are read: bare `FIRST ACTION: text` / `READ FIRST: ...` lines, and the divider
    style's `## FIRST ACTION` / `## READ FIRST` headings with their text on the following lines.
    The READ FIRST list runs from its label to the next non-label `## ` heading or FIRST ACTION
    label (blank lines inside it are layout, not a terminator). Missing labels come back empty
    (never invented); `recovery_flows` reports that absence.
    """

    lines = newest_handover_block(handoff_text).splitlines()
    first_action = ""
    read_first: list[str] = []
    reading = False
    for index, line in enumerate(lines[1:], start=1):
        if not reading and _LABEL_RE.match(line) and line.lstrip("# ").startswith("FIRST ACTION"):
            head, _, rest = line.partition(":")
            if rest.strip():
                first_action = rest.strip()
            else:
                for later in lines[index + 1:]:
                    if later.startswith("#"):
                        break
                    if later.strip():
                        first_action = later.strip()
                        break
            continue
        if reading:
            if line.startswith("## ") and not _LABEL_RE.match(line):
                break
            if _LABEL_RE.match(line) and line.lstrip("# ").startswith("FIRST ACTION"):
                break
            if line.strip():
                read_first.append(line.strip())
        elif _READ_FIRST_RE.match(line):
            reading = True
            read_first.append(line.strip())
    return {"first_action": first_action, "read_first": "\n".join(read_first).strip()}


def recovery_flows(handoff_text: str, prompt_path: str) -> dict[str, Any]:
    """DEC-017's TWO recovery flows, both from the same FIRST ACTION + READ FIRST pointers.

    * `fresh-session`: a new harness session reads `resume-read.sh <role>`, which serves the
      handover block's FIRST ACTION and READ FIRST lines.
    * `reopen-pane`: the compacted pane is reopened and the resume prompt file is pasted; its
      FIRST ACTION names the handover block and the same READ FIRST list.
    A block carrying NEITHER label is reported as not ready (`pointers_ready: False`) rather
    than given invented pointers.
    """

    pointers = recovery_pointers(handoff_text)
    ready = bool(pointers["first_action"] or pointers["read_first"])
    return {
        "pointers_ready": ready,
        "first_action": pointers["first_action"],
        "read_first": pointers["read_first"],
        "flows": {
            FRESH_FLOW: "resume-read.sh <role> serves the handover's FIRST ACTION and READ FIRST; "
                        "read the newest block first",
            REOPEN_FLOW: f"paste the resume prompt file {prompt_path}, whose FIRST ACTION names "
                         "the handover block and its READ FIRST list",
        },
    }


# --- plan (the dry, read-only step) ---------------------------------------------------------


def _strip(text: str) -> str:
    return text.rstrip("\n") + "\n"


def plan(ctl: Any, state_dir: Path, payload: str, *, operation_id: str, role: str = "",
         session_id: str | None = None, names: Mapping[str, str] | None = None,
         ctl_defaults: Path | None = None, rotate: bool = True) -> dict[str, Any]:
    """Validate the spec, resolve the targets, and PLAN every element (writes NOTHING).

    A refusal here is decidable before a byte on disk changes: invalid spec, redirected or
    colliding target, a stale plan (handover #N not the next one, or an already-applied
    payload), an unretirable decision id, a receipt from another session, or an operation id
    whose earlier run was a COMPLETE operation (reported as `replay`).
    """

    _validate_id(operation_id, "operation id")
    _configure_ctl(ctl, ctl_defaults)
    info = write_targets(ctl, state_dir, role, names=names)
    targets = info["targets"]
    spec = parse_spec(ctl, payload, bases=ctl.referenced_path_bases(state_dir))
    decision_ids = list(spec.decision_ids)
    if decision_ids:
        try:
            ctl.decisions_module().plan_archive_entries(
                info["write_base"] / "DECISIONS.md",
                info["write_base"] / "DECISIONS-archive.md", decision_ids)
        except ctl.Refusal as error:
            raise CompactionError(str(error)) from None
    receipt = read_receipt(info["write_base"], operation_id)
    replay = _check_receipt(info["write_base"], operation_id, receipt, role=info["role"],
                            session_id=session_id)
    if replay == "replay":
        return {"replay": receipt, "info": info, "spec": spec}
    has_decisions = os.path.exists(info["write_base"] / "DECISIONS.md")
    try:
        handover = ctl.prepend_handover_block(targets["handoff"], spec.block, write=False,
                                              role=info["role"] or "topic",
                                              has_decisions=has_decisions)
        state_result = ctl.append_state_section(
            targets["state"], spec.section, targets["archive"],
            info["write_base"] / "DECISIONS.md", write=False, rotate=rotate)
    except ctl.Refusal as error:
        raise CompactionError(str(error), kind="stale-plan") from None
    defaults = ctl_defaults if ctl_defaults is not None else ctl.SCRIPT_DIR / ".env.controller"
    try:
        dispositions = ctl.decision_dispositions(info["write_base"], Path(defaults))
    except ctl.Refusal as error:
        raise CompactionError(str(error), kind="invalid-spec") from None
    return {
        "replay": None, "info": info, "spec": spec, "handover": handover,
        "state": state_result, "has_decisions": has_decisions,
        "decision_ids": decision_ids, "decision_dispositions": dispositions,
    }


# --- publication (the writes, recorded in the receipt) ---------------------------------------


def _publish(ctl: Any, planned: dict[str, Any], operation_id: str, *,
             session_id: str | None, role: str,
             rotate: bool = True) -> tuple[list[str], dict[str, Any], dict[str, Any]]:
    """Apply the planned elements under the claim and return (landed_steps, receipt, details).

    The receipt is written BEFORE the first element (`completed: false`, `landed_steps: []`) and
    updated after each landed step, so an interruption leaves a record of the EXACT steps that
    landed on disk.
    """

    info = planned["info"]
    targets = info["targets"]
    spec: Spec = planned["spec"]
    write_base = info["write_base"]
    landed: list[str] = []
    receipt: dict[str, Any] = {
        "schema": RECEIPT_SCHEMA,
        "operation_id": operation_id,
        "role": info["role"],
        "session_id": session_id,
        "started_at": ctl.now_utc(),
        "completed": False,
        "guidance_mode": spec.guidance_mode,
        "handover_number": None,
        "landed_steps": landed,
        "targets": {name: str(path) for name, path in targets.items()},
    }
    _write_receipt(ctl, write_base, receipt)

    def step(name: str) -> None:
        landed.append(name)
        receipt["landed_steps"] = list(landed)
        _write_receipt(ctl, write_base, receipt)

    try:
        with ctl.claimed(write_base):
            handover = ctl.prepend_handover_block(targets["handoff"], spec.block,
                                                  role=info["role"] or "topic",
                                                  has_decisions=planned["has_decisions"])
            receipt["handover_number"] = int(handover.get("written") or 0)
            step("handover")
            state_result = ctl.append_state_section(
                targets["state"], spec.section, targets["archive"],
                write_base / "DECISIONS.md", rotate=rotate)
            step("state")
            archived: list[dict[str, Any]] = []
            if planned["decision_ids"]:
                archive_plan = ctl.decisions_module().plan_archive_entries(
                    write_base / "DECISIONS.md", write_base / "DECISIONS-archive.md",
                    planned["decision_ids"])
                archived = ctl.decisions_module().apply_archive_entries(archive_plan)
                step("decisions_archive")
            if spec.guidance_mode == "typed":
                ctl.write_atomic(targets["guidance"], _strip(spec.guidance))
                step("guidance")
            ctl.write_atomic(targets["prompt"], _strip(spec.prompt))
            step("prompt")
    except (ctl.Refusal, OSError) as error:
        receipt["error"] = str(error)
        _write_receipt(ctl, write_base, receipt)
        raise CompactionError(
            f"publication failed after steps {', '.join(landed) or 'none'}: {error}",
            landed_steps=landed, operation_id=operation_id, kind="interrupted-publication",
        ) from None
    receipt["state"] = state_result
    receipt["handover"] = handover
    receipt["decisions_archived"] = len(archived)
    receipt["decisions_archived_rows"] = archived
    return landed, receipt, {"handover": handover, "state": state_result,
                             "decisions_archived": archived}


def _report(ctl: Any, info: Mapping[str, Any], planned: Mapping[str, Any],
            details: Mapping[str, Any], *, state_dir: Path, payload_source: str | None,
            handover_path: str | None, fold: Mapping[str, Any] | None,
            guidance_mode: str) -> dict[str, Any]:
    """The reader-facing report facts `ctl compact` carries (element checks + read geometry).

    Reuses the script's own `file_report` and `geometry_report` so the numbers a caller compares
    against caps stay the script's arithmetic. `decision_dispositions` and the fold are carried in
    from the planning half (computed BEFORE any write, as the script does).
    """

    targets = info["targets"]
    role = info["role"]
    reported: dict[str, Path] = {"resume_prompt": targets["prompt"]}
    if guidance_mode == "typed":
        reported["guidance"] = targets["guidance"]
    in_memory: dict[str, tuple[str, str]] = {}
    if handover_path is None:
        in_memory["handover_block"] = (payload_source or "<payload>", planned["spec"].block)
    else:
        reported["handover_block"] = Path(handover_path)
    try:
        elements = ctl.file_report(reported, targets["prompt"], in_memory)
        plan_path = ctl.plan_file_for(state_dir, role)
        has_decisions = planned["has_decisions"]
        handover = details["handover"]
        state_result = details["state"]
        geometry_entries: list[tuple[str, str, str, int]] = [
            ("handoff_block", str(targets["handoff"]), "block", handover["block_bytes"]),
            ("state", str(targets["state"]), "state", state_result["bytes"]),
        ]
        absent: list[str] = []
        if plan_path.is_file():
            geometry_entries.append(("plan", str(plan_path), "plan",
                                     len(plan_path.read_bytes())))
        else:
            absent.append(str(plan_path))
        if role != "main" and has_decisions:
            decisions_path = info["write_base"] / "DECISIONS.md"
            geometry_entries.append(("decisions", str(decisions_path), "decision_file",
                                     len(decisions_path.read_bytes())))
        read_geometry = ctl.geometry_report(role, has_decisions, geometry_entries)
    except ctl.Refusal as error:
        raise CompactionError(str(error), kind="invalid-spec") from None
    read_geometry["role_source"] = info["role_source"]
    read_geometry["absent_files"] = absent
    return {"elements": elements, "read_geometry": read_geometry,
            "decision_dispositions": planned["decision_dispositions"], "fold": fold}


def _prepared_receipt(ctl: Any, write_base: Path, operation_id: str, *, session_id: str,
                      role: str, handover_number: int, targets: Mapping[str, Path]) -> Path:
    """The save-only prepared receipt (`agctl-compact-prepared/1`), shape of `ctl-compact.py`."""

    name = f"{session_id}.json" if ID_RE.fullmatch(session_id) else "invalid.json"
    path = write_base / PREPARED_DIR / name
    ctl.write_atomic(path, json.dumps({
        "schema": PREPARED_SCHEMA,
        "operation_id": operation_id,
        "session_id": session_id,
        "role": role,
        "prepared_at": ctl.now_utc(),
        "handover_number": handover_number,
        "handover_path": str(targets["handoff"]),
        "state_path": str(targets["state"]),
        "prompt_path": str(targets["prompt"]),
    }, indent=2, sort_keys=True) + "\n")
    return path


def _finalize(ctl: Any, write_base: Path, receipt: dict[str, Any], landed: list[str], *,
              completed: bool) -> Path:
    """Record `receipt` (step) and close the operation as completed or incomplete."""

    if "receipt" not in landed:
        landed.append("receipt")
    receipt["landed_steps"] = list(landed)
    receipt["completed"] = completed
    receipt["completed_at"] = ctl.now_utc()
    return _write_receipt(ctl, write_base, receipt)


# --- native request (adapter boundary) -------------------------------------------------------


def _helper_path(adapter: Any, root: str | Path | None) -> Path:
    override = os.environ.get("AGCTL_COMPACT_HELPER", "")
    if override:
        return Path(override)
    if root is None:
        from .. import gitstate

        discovered, detail = gitstate.discover_root(None, Path.cwd())
        if discovered is None:
            raise CompactionError(
                f"cannot locate the {adapter.COMPACT_HELPER} helper: no repository root ({detail}); "
                "pass root or set AGCTL_COMPACT_HELPER", kind="partial-launch-failure")
        root = discovered
    path = Path(root) / "scripts" / "controller" / adapter.COMPACT_HELPER
    if not path.is_file():
        raise CompactionError(f"the compaction helper is missing: {path}",
                              kind="partial-launch-failure")
    return path


def native_request(
    ctl: Any,
    harness: str,
    *,
    pane: str,
    targets: Mapping[str, Path],
    guidance_mode: str,
    session_id: str | None,
    root: str | Path | None = None,
    capture: Callable[[str], str] | None = None,
    controller_home: str | Path | None = None,
    runner: Callable[..., tuple[int, str, str]] = run_helper,
    timeout: int = DEFAULT_HELPER_TIMEOUT,
    detached: bool = False,
    spawn: Callable[..., int] | None = None,
    helper: str | Path | None = None,
) -> dict[str, Any]:
    """Ask the harness adapter to run the native compaction helper and return the raw facts.

    * A harness whose adapter does not declare `compact` (Codex) refuses here with the adapter's
      named obstacle: a DECLARED unsupported capability.
    * The pane preflight happens BEFORE the request; a busy/unknown pane refuses here (exit 3
      refusal type) without typing anything.
    * The helper receives `COMPACT_RESUME_SESSION_ID` (the session-bound Claude receipt) and the
      controller home for its receipt directory; `runner` is the injected runner seam and the
      result is the facts `judge_native` decides on, never a confirmed claim by itself.
    """

    adapter = compact_adapter(harness)
    helper_path = Path(helper) if helper is not None else _helper_path(adapter, root)
    if not helper_path.is_file():
        raise CompactionError(f"the compaction helper is missing: {helper_path}",
                              kind="partial-launch-failure")
    if harness == "claude":
        facts = adapter.compact_preflight(ctl, pane)
    else:
        facts = adapter.compact_preflight(ctl, pane, capture=capture)
    guidance_arg = str(targets["guidance"]) if guidance_mode == "typed" else ""
    argv = adapter.compact_argv(str(helper_path), pane=pane, guidance=guidance_arg,
                                prompt=str(targets["prompt"]), log=str(targets["log"]))
    environment = dict(os.environ)
    environment["COMPACT_RESUME_SESSION_ID"] = session_id or environment.get(
        "CLAUDE_CODE_SESSION_ID", "")
    if controller_home is not None:
        environment["CONTROLLER_HOME"] = str(controller_home)
    context: dict[str, Any] = {"argv": argv, "pane": pane, "preflight": facts,
                               "receipt_before": "", "receipt_after": "",
                               "session_id": session_id or ""}
    receipt_path = None
    if harness == "claude":
        home = (Path(controller_home) if controller_home is not None
                else Path.home() / "controller")
        receipt_path = home / "compact-receipts" / f"{pane}.json"
        try:
            context["receipt_before"] = receipt_path.read_text(encoding="utf-8")
        except OSError:
            context["receipt_before"] = ""
    if detached:
        launcher = spawn if spawn is not None else spawn_helper
        try:
            pid = launcher(argv, environment, timeout)
        except OSError as error:
            context["exit_code"] = None
            context["launch_error"] = str(error)
            context["stderr"] = ""
            return context
        context["exit_code"] = None
        context["launched_pid"] = int(pid)
        context["stderr"] = ""
        return context
    try:
        exit_code, _stdout, stderr = runner(argv, environment, timeout)
    except OSError as error:
        context["exit_code"] = None
        context["launch_error"] = str(error)
        context["stderr"] = ""
        return context
    context["exit_code"] = exit_code
    context["stderr"] = stderr
    if receipt_path is not None:
        try:
            context["receipt_after"] = receipt_path.read_text(encoding="utf-8")
        except OSError:
            context["receipt_after"] = ""
    return context


def judge_native(
    harness: str, context: Mapping[str, Any], *,
    fill_tokens: int | None = None, fill_threshold: int | None = None,
    before_percent: float | None = None, after_percent: float | None = None,
    min_drop: float | None = None, ratio: float | None = None,
) -> dict[str, Any]:
    """Judge a native request's raw context into confirmed / kind of failure.

    `kind` is None when confirmed, else a named class: `partial-launch-failure` (the helper
    could not be launched, or exited without confirming), `ineffective-reset` (the helper
    exited 0 but the reset did not take: the fill was not measured below the threshold or the
    footer percent did not drop), `wrong-session` (the changed receipt names another session)
    or `unconfirmed-fallback` (the Pi helper's exit-9 fallback sent the prompt unconfirmed).
    """

    adapter = compact_adapter(harness)
    if context.get("launched_pid") is not None:
        return {"confirmed": None, "kind": "launched-detached",
                "detail": "the helper was launched DETACHED; its completion is not observed by "
                          "this call (watch the helper log and the pane's own receipt)",
                "launched_pid": context.get("launched_pid"), "argv": context.get("argv", [])}
    if context.get("exit_code") is None:
        return {"confirmed": False, "kind": "partial-launch-failure",
                "detail": f"the helper could not be launched: {context.get('launch_error')}",
                "launch_error": str(context.get("launch_error"))}
    merged = dict(context)
    for key, value in (("fill_tokens", fill_tokens), ("fill_threshold", fill_threshold),
                       ("before_percent", before_percent), ("after_percent", after_percent),
                       ("min_drop", min_drop), ("ratio", ratio)):
        if value is not None:
            merged[key] = value
    try:
        verdict = adapter.compact_confirmed(merged)
    except ConfigError as error:
        raise CompactionError(str(error)) from None
    if verdict.get("confirmed"):
        return {"confirmed": True, "kind": None, "detail": str(verdict.get("detail", ""))}
    detail = str(verdict.get("detail", ""))
    if verdict.get("wrong_session"):
        kind = "wrong-session"
    elif verdict.get("fallback") is True:
        kind = "unconfirmed-fallback"
    elif harness == "pi" and (context.get("exit_code") in (0, 4, 8)
                              or "fill" in detail or "drop" in detail):
        kind = "ineffective-reset"
    else:
        kind = "partial-launch-failure"
    return {"confirmed": False, "kind": kind, "detail": detail}


# --- the one operation -----------------------------------------------------------------------


def compact(
    ctl: Any,
    state_dir: str | Path,
    payload: str,
    *,
    operation_id: str,
    harness: str = "claude",
    pane: str = "",
    role: str = "",
    session_id: str | None = None,
    save_only: bool = False,
    names: Mapping[str, str] | None = None,
    ctl_defaults: Path | None = None,
    helper_root: str | Path | None = None,
    capture: Callable[[str], str] | None = None,
    controller_home: str | Path | None = None,
    runner: Callable[..., tuple[int, str, str]] = run_helper,
    timeout: int = DEFAULT_HELPER_TIMEOUT,
    detached: bool = False,
    spawn: Callable[..., int] | None = None,
    helper: str | Path | None = None,
    rotate: bool = True,
    payload_source: str | None = None,
    handover_path: str | None = None,
    fold: Mapping[str, Any] | None = None,
    fill_tokens: int | None = None,
    fill_threshold: int | None = None,
    before_percent: float | None = None,
    after_percent: float | None = None,
    min_drop: float | None = None,
    ratio: float | None = None,
) -> dict[str, Any]:
    """ONE compaction operation: validate → plan → publish → native request → outcome.

    Validate-before-write: an unsupported harness (Codex), an invalid spec, a stale plan, a
    wrong-session receipt or an interrupted-publication receipt refuses here with
    `landed_steps == []` before a byte changes. A complete receipt for the same operation id
    and session is REPORTED as `replayed: true` with nothing re-applied.

    Publication is complete BEFORE the native request. A native failure (preflight refusal,
    launch failure, unconfirmed fallback, ineffective reset) never hides the publication: the
    result reports `completed` false/true, the `native` verdict with its kind, and the full
    `landed_steps`. `save_only=True` publishes only (independent of native compaction) and
    writes the `agctl-compact-prepared/1` receipt when a session id is known.
    """

    state_dir = Path(state_dir).expanduser()
    _validate_id(operation_id, "operation id")
    if not save_only:
        compact_adapter(harness)  # unsupported harness refuses BEFORE any write
    planned = plan(ctl, state_dir, payload, operation_id=operation_id, role=role,
                   session_id=session_id, names=names, ctl_defaults=ctl_defaults,
                   rotate=rotate)
    info = planned["info"]
    targets = info["targets"]
    spec: Spec = planned["spec"]
    replay = planned["replay"]
    if replay is not None:
        return {
            "schema": OPERATION_SCHEMA, "operation_id": operation_id, "replayed": True,
            "completed": replay.get("completed") is True, "role": info["role"],
            "write_base": str(info["write_base"]),
            "landed_steps": _landed_from_receipt(replay),
            "receipt_path": str(_receipt_path(info["write_base"], operation_id)),
            "handover_number": replay.get("handover_number"),
            "prepared_receipt": replay.get("prepared_receipt"),
            "recovery": replay.get("recovery"),
            "decisions_archived": replay.get("decisions_archived_rows", []),
            "write_base_source": replay.get("write_base_source", ""),
            "handoff_source": replay.get("handoff_source", ""),
            "elements": replay.get("elements", {}),
            "read_geometry": replay.get("read_geometry", {}),
            "decision_dispositions": replay.get("decision_dispositions", {}),
            "fold": replay.get("fold"),
            "native": {"confirmed": None, "kind": "replayed",
                       "detail": "this operation id already ran; nothing was re-applied",
                       "launched_pid": (replay.get("native") or {}).get("launched_pid")},
        }
    landed, receipt, details = _publish(ctl, planned, operation_id,
                                        session_id=session_id, role=info["role"],
                                        rotate=rotate)
    recovery = recovery_flows(targets["handoff"].read_text(encoding="utf-8"),
                              str(targets["prompt"]))
    handover_number = int(details["handover"].get("written") or 0)
    archived_rows = details["decisions_archived"]
    # The report facts `ctl compact` carries beside this operation (element checks, geometry,
    # dispositions, fold). They are recorded in the receipt so the script can rebuild its
    # reader-facing receipt from the ONE operation without re-deriving any of it.
    report = _report(ctl, info, planned, details, state_dir=state_dir,
                     payload_source=payload_source, handover_path=handover_path,
                     fold=fold, guidance_mode=spec.guidance_mode)
    receipt["elements"] = report["elements"]
    receipt["read_geometry"] = report["read_geometry"]
    receipt["decision_dispositions"] = report["decision_dispositions"]
    receipt["fold"] = report["fold"]
    receipt["write_base_source"] = info["write_base_source"]
    receipt["handoff_source"] = info["handoff_source"]
    receipt["caller_state_dir"] = str(state_dir)
    receipt["recovery"] = recovery
    if save_only:
        prepared_path = None
        if session_id:
            prepared_path = str(_prepared_receipt(
                ctl, info["write_base"], operation_id, session_id=session_id,
                role=info["role"], handover_number=handover_number, targets=targets))
        receipt["prepared_receipt"] = prepared_path
        receipt_path = _finalize(ctl, info["write_base"], receipt, landed, completed=True)
        return {
            "schema": OPERATION_SCHEMA, "operation_id": operation_id, "replayed": False,
            "completed": True, "mode": "save-only", "role": info["role"],
            "write_base": str(info["write_base"]), "landed_steps": landed,
            "receipt_path": str(receipt_path), "handover_number": handover_number,
            "prepared_receipt": prepared_path,
            "recovery": recovery,
            "native": {"confirmed": None, "kind": "save-only",
                       "detail": "save-only: nothing was typed and no harness compaction ran"},
            "decisions_archived": archived_rows, "write_base_source": info["write_base_source"],
            "handoff_source": info["handoff_source"], "fold": report["fold"],
            "elements": report["elements"], "read_geometry": report["read_geometry"],
            "decision_dispositions": report["decision_dispositions"],
        }
    if not pane:
        native = {"confirmed": False, "kind": "partial-launch-failure",
                  "detail": "no pane was given: nothing was typed; the published files and the "
                            "recovery pointers are the restart path"}
    else:
        try:
            context = native_request(
                ctl, harness, pane=pane, targets=targets, guidance_mode=spec.guidance_mode,
                session_id=session_id, root=helper_root, capture=capture,
                controller_home=controller_home, runner=runner, timeout=timeout,
                detached=detached, spawn=spawn, helper=helper)
        except (CompactionError, ctl.Refusal) as error:
            native = {"confirmed": False, "kind": getattr(error, "kind", "partial-launch-failure"),
                      "detail": str(error)}
        else:
            native = judge_native(
                harness, context, fill_tokens=fill_tokens, fill_threshold=fill_threshold,
                before_percent=before_percent, after_percent=after_percent, min_drop=min_drop,
                ratio=ratio)
            if context.get("launched_pid") is not None:
                native["launched_pid"] = context["launched_pid"]
                native["argv"] = context.get("argv", [])
                native["pane"] = context.get("pane", "")
    if native.get("kind") == "launched-detached":
        # Neither confirmed nor failed: the publication is complete and the helper was started
        # DETACHED. `completed` stays false (nothing observed completion), and the receipt carries
        # the native verdict while `_check_receipt` treats this full prefix as a replay.
        receipt["native"] = native
        receipt_path = _finalize(ctl, info["write_base"], receipt, landed, completed=False)
        return {
            "schema": OPERATION_SCHEMA, "operation_id": operation_id, "replayed": False,
            "completed": None, "mode": "detached", "role": info["role"],
            "write_base": str(info["write_base"]), "landed_steps": landed,
            "receipt_path": str(receipt_path), "handover_number": handover_number,
            "recovery": recovery, "native": native,
            "decisions_archived": archived_rows, "write_base_source": info["write_base_source"],
            "handoff_source": info["handoff_source"],
            "prepared_receipt": None, "fold": report["fold"],
            "elements": report["elements"], "read_geometry": report["read_geometry"],
            "decision_dispositions": report["decision_dispositions"],
        }
    receipt["native"] = native
    completed = native["confirmed"] is True
    receipt_path = _finalize(ctl, info["write_base"], receipt, landed, completed=completed)
    return {
        "schema": OPERATION_SCHEMA, "operation_id": operation_id, "replayed": False,
        "completed": completed, "mode": "native", "role": info["role"],
        "write_base": str(info["write_base"]), "landed_steps": landed,
        "receipt_path": str(receipt_path), "handover_number": handover_number,
        "recovery": recovery, "native": native,
        "decisions_archived": archived_rows, "write_base_source": info["write_base_source"],
        "handoff_source": info["handoff_source"], "prepared_receipt": None,
        "fold": report["fold"], "elements": report["elements"],
        "read_geometry": report["read_geometry"],
        "decision_dispositions": report["decision_dispositions"],
    }
