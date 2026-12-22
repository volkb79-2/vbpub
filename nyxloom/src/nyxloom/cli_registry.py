"""Declarative command registries for Nyxloom's installed CLIs.

The cli-extended registries own parsing, help, and dispatch. Domain handlers
remain in :mod:`nyxloom.cli`; this module only declares their public grammar
and applies the invocation boundary around them.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from typing import Any

try:
    from cli_extended import (
        ArgumentSpec,
        CliFailure,
        CliIdentity,
        CliRegistry,
        OptionSpec,
        PromptCancelled,
        VerbGroup,
        VerbSpec,
    )
except ImportError as exc:
    raise ImportError(
        "nyxloom could not load the cli-extended runtime package. Its installed "
        "metadata may be present while its package files are missing or incomplete. "
        "Install the official cli-extended wheel after upgrading Nyxloom, using "
        "`python -m pip install --force-reinstall <path-to-trusted-cli_extended-wheel>`. "
        "For the Nyxloom 0.10.0 to 0.10.1 upgrade, see the dependency repair steps "
        "in nyxloom/docs/CONSUMERS.md."
    ) from exc

from . import __version__, backlog_entries, cli, findings
from .harness_errors import SearchUsageError
from .session_extract import presets as presets_mod
from .session_extract.usage_report import DEFAULT_USAGE_REPORT_EVERY


def _identity(command: str) -> CliIdentity:
    return CliIdentity(
        name="NYXLOOM",
        version=__version__,
        long_name="files-first control plane for role-separated AI-assisted development",
        command=command,
    )


def _traceback_option() -> OptionSpec:
    return OptionSpec(
        ("--traceback",),
        "show a traceback for an unexpected command failure",
        group="DEBUGGING",
        parser_kwargs={"action": "store_true"},
    )


def _finding_field(value: str) -> str:
    """Validate finding KEY=VALUE syntax during parsing, before any dispatch."""
    key, separator, _field_value = value.partition("=")
    if not separator or not key:
        raise argparse.ArgumentTypeError(
            "--field must be KEY=VALUE with a non-empty KEY"
        )
    return value


def _nonempty_path(value: str) -> str:
    """Reject an explicitly empty path instead of treating it as unset."""
    if not value:
        raise argparse.ArgumentTypeError("path must not be empty")
    return value


def _positive_int(value: str) -> int:
    """Parse a positive integer option before command dispatch."""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def _arg(
    name: str,
    description: str,
    *,
    metavar: str | None = None,
    **parser_kwargs: Any,
) -> ArgumentSpec:
    return ArgumentSpec(name, description, metavar=metavar, parser_kwargs=parser_kwargs)


# The `extract` option groups, in help order. Every extract option belongs to
# exactly one of them (pinned by tests/test_cli_extract_groups.py).
_G_SOURCE = "Source & range"
_G_CONTENT = "Content selection"
_G_RENDER = "Rendering & compression"
_G_DERIVED = "Derived sections"
_G_OUTPUT = "Output"
EXTRACT_GROUPS = (_G_SOURCE, _G_CONTENT, _G_RENDER, _G_DERIVED, _G_OUTPUT)


def _opt(
    flags: str | Sequence[str],
    description: str,
    *,
    group: str = "OPTIONS",
    **parser_kwargs: Any,
) -> OptionSpec:
    if isinstance(flags, str):
        flags = (flags,)
    if "default" not in parser_kwargs:
        action = parser_kwargs.get("action", "store")
        if action == "store_true":
            parser_kwargs["default"] = False
        elif action == "store_false":
            parser_kwargs["default"] = True
        elif not parser_kwargs.get("required", False):
            parser_kwargs["default"] = None
    return OptionSpec(tuple(flags), description, group=group, parser_kwargs=parser_kwargs)


def _invoke(
    handler: Callable[[Any], int],
    *,
    fields: Mapping[str, Any] | None = None,
    bootstrap: bool = False,
    validate: Callable[[Any], None] | None = None,
) -> Callable[[Any, Any], int]:
    """Adapt an existing Nyxloom handler to cli-extended's runtime boundary."""

    def run(args: Any, runtime: Any) -> int:
        args.runtime = runtime
        for name, value in (fields or {}).items():
            setattr(args, name, value)
        if validate is not None:
            validate(args)
        cli._bootstrap_logging(args, persist=bootstrap)
        try:
            return handler(args)
        except (CliFailure, PromptCancelled, KeyboardInterrupt, SystemExit):
            raise
        except SearchUsageError as exc:
            print(f"error: {exc}", file=runtime.output.stderr)
            return 2
        except Exception as exc:  # census: process-boundary translation (P112)
            if bool(getattr(args, "traceback", False)):
                raise
            print(f"error: {exc}", file=runtime.output.stderr)
            return 1

    return run


def _verb(
    name: str,
    description: str,
    handler: Callable[[Any], int] | None = None,
    *,
    arguments: Sequence[ArgumentSpec] = (),
    options: Sequence[OptionSpec] = (),
    fields: Mapping[str, Any] | None = None,
    group: str = VerbGroup.EXPLORATION.value,
    mutating: bool = False,
    interactive: bool = False,
    expensive: bool = False,
    include_json: bool = False,
    include_progress: bool = False,
    bootstrap: bool = False,
    validate: Callable[[Any], None] | None = None,
    delegate: Any = None,
    examples: Sequence[str] = (),
) -> VerbSpec:
    callback = None
    if handler is not None:
        callback = _invoke(
            handler,
            fields=fields,
            bootstrap=bootstrap,
            validate=validate,
        )
    return VerbSpec(
        name=name,
        description=description,
        group=group,
        arguments=tuple(arguments),
        options=tuple(options),
        handler=callback,
        delegate=delegate,
        mutating=mutating,
        interactive=interactive,
        expensive=expensive,
        include_json=include_json,
        include_progress=include_progress,
        confirmation_required=False if mutating else None,
        examples=tuple(examples),
    )


def _registry(
    prog: str,
    description: str,
    *,
    getting_started: Sequence[str] = (),
    bootstrap: bool = False,
) -> CliRegistry:
    return CliRegistry(
        _identity(prog.split()[0]),
        prog=prog,
        description=description,
        getting_started=getting_started,
        global_options=(_traceback_option(),),
        logging_logger="nyxloom" if bootstrap else "nyxloom.cli",
    )


def _leaf(
    prog: str,
    name: str,
    description: str,
    handler: Callable[[Any], int],
    *,
    arguments: Sequence[ArgumentSpec] = (),
    options: Sequence[OptionSpec] = (),
    fields: Mapping[str, Any] | None = None,
    bootstrap: bool = False,
    mutating: bool = False,
    interactive: bool = False,
    expensive: bool = False,
    include_json: bool = False,
    include_progress: bool = False,
    validate: Callable[[Any], None] | None = None,
    examples: Sequence[str] = (),
) -> VerbSpec:
    del prog
    return _verb(
        name,
        description,
        handler,
        arguments=arguments,
        options=options,
        fields=fields,
        bootstrap=bootstrap,
        mutating=mutating,
        interactive=interactive,
        expensive=expensive,
        include_json=include_json,
        include_progress=include_progress,
        validate=validate,
        examples=examples,
    )


def _group(
    prog: str,
    name: str,
    description: str,
    children: Sequence[VerbSpec],
) -> VerbSpec:
    nested = _registry(f"{prog} {name}", description)
    for child in children:
        nested.register(child)
    return _verb(name, description, delegate=nested.build())


def _doctor_guard(args: Any) -> None:
    liveness = getattr(args, "liveness", False)
    rebuild = getattr(args, "rebuild", False)
    write = getattr(args, "write", False)
    if liveness and (rebuild or write):
        raise CliFailure(
            "--liveness cannot be combined with --rebuild or --write",
            exit_code=2,
            show_help=True,
        )
    if write and not rebuild:
        raise CliFailure(
            "--write requires --rebuild",
            exit_code=2,
            show_help=True,
        )


def _backlog_new_guard(args: Any) -> None:
    if not args.title and not getattr(args, "interactive", False):
        raise CliFailure(
            "TITLE is required unless --interactive is used",
            exit_code=2,
            show_help=True,
        )


def _usage_share(value: str) -> float:
    from .session_extract.usage import parse_share_percent

    try:
        return parse_share_percent(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _usage_top(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("top N must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("top N must be a positive integer")
    return parsed


def _usage_report_guard(args: Any) -> None:
    report_format = getattr(args, "usage_format", "table")
    if getattr(args, "flat", False) and getattr(args, "depth", None) is not None:
        raise CliFailure(
            "--flat and --depth are mutually exclusive",
            exit_code=2,
            show_help=True,
        )
    depth = getattr(args, "depth", None)
    if depth is not None and depth < 0:
        raise CliFailure("--depth must be zero or greater", exit_code=2, show_help=True)
    if report_format in {"html", "pdf"} and not getattr(args, "out", None):
        raise CliFailure(
            f"--format {report_format} requires --out FILE",
            exit_code=2,
            show_help=True,
        )
    if (getattr(args, "top", None) is not None or getattr(args, "group_by", None) is not None) and report_format not in {"json", "html"}:
        raise CliFailure(
            "--top and --group-by configure chart data; use --format json|html or `nyxloom usage charts`",
            exit_code=2,
            show_help=True,
        )


def _resync_guard(args: Any) -> None:
    if getattr(args, "apply_content_merges", False) and not getattr(args, "apply", False):
        raise CliFailure(
            "--apply-content-merges requires --apply",
            exit_code=2,
            show_help=True,
        )


def _capability_refresh_guard(args: Any) -> None:
    if getattr(args, "dry_run", False) and getattr(args, "emit_findings", False):
        raise CliFailure(
            "--emit-findings cannot be combined with --dry-run",
            exit_code=2,
            show_help=True,
        )


def _extract_guard(args: Any) -> None:
    """Reject incoherent extraction syntax before reading a session source."""
    message = cli._validate_render_and_follow_flags(args)
    if message is not None:
        raise CliFailure(message, exit_code=2, show_help=True)
    if getattr(args, "stall_check", False):
        if getattr(args, "format", None) not in (None, "codex", "codex-exec"):
            raise CliFailure(
                "--stall-check reads Codex runs only; use --format codex or codex-exec",
                exit_code=2,
                show_help=True,
            )
        ignored = (
            "opencode_session", "epochs", "since", "since_file", "until",
            "max_compactions", "max_lifecycle_markers", "max_time_minutes",
            "follow", "interval", "bell", "on_attention", "notify_project",
            "attention_min_chars", "profile", "answer_length", "max_checkpoints",
            "checkpoints", "max_words", "budget_tokens", "goal_prompt", "goal_file",
            "state_file", "tail_prose_tokens", "include_thinking", "show_api_errors",
            "show_compaction_content", "tool_calls", "tool_errors",
            "agent_comms", "agent_launch_pattern",
            "show_tool_calls", "show_tool_call_intent", "prose_only", "no_prose",
            "strip_stale_wakeups", "redact_pattern", "strip_cd_prefix",
            "no_strip_cd_prefix", "path_aliases", "edit_calls", "read_calls",
            "effect_calls", "timestamps", "timestamp_gap_minutes", "blank_lines",
            "insert_blank_lines", "gap_marker", "min_gap_records",
            "show_gap_source", "show_timestamps", "timestamp_format",
            "extract_metadata", "ledger", "effect_pattern",
            "no_default_effect_patterns", "stop_state", "no_ledger",
            "no_stop_state", "preset", "successor_brief", "order",
            "brief_max_chars", "task", "task_file", "jsonl",
            "render_markdown", "highlight", "color",
        )
        for attr in ignored:
            value = getattr(args, attr, None)
            if value not in (None, False):
                flag = "--" + attr.replace("_", "-")
                raise CliFailure(
                    f"--stall-check is a read-only report check and cannot be combined with {flag}",
                    exit_code=2,
                    show_help=True,
                )


        if getattr(args, "expect_file", None) is None and (
            getattr(args, "report_min_bytes", None) is not None
            or getattr(args, "report_max_pending_markers", None) is not None
        ):
            raise CliFailure(
                "--report-min-bytes/--report-max-pending-markers need --expect-file",
                exit_code=2,
                show_help=True,
            )
        if (getattr(args, "report_min_bytes", None) or 0) < 0:
            raise CliFailure("--report-min-bytes must be non-negative",
                             exit_code=2, show_help=True)
        if (getattr(args, "report_max_pending_markers", None) or 0) < 0:
            raise CliFailure("--report-max-pending-markers must be non-negative",
                             exit_code=2, show_help=True)
    if not getattr(args, "stall_check", False) and (
        getattr(args, "expect_file", None) is not None
        or getattr(args, "report_min_bytes", None) is not None
        or getattr(args, "report_max_pending_markers", None) is not None
    ):
        raise CliFailure(
            "--expect-file/--report-min-bytes/--report-max-pending-markers need --stall-check",
            exit_code=2,
            show_help=True,
        )
    if getattr(args, "since", None) and getattr(args, "since_file", None):
        raise CliFailure(
            "--since and --since-file are mutually exclusive",
            exit_code=2,
            show_help=True,
        )
    if getattr(args, "include_subagents", False) and (
        getattr(args, "follow", False)
        or getattr(args, "since", None) is not None
        or getattr(args, "since_file", None) is not None
        or getattr(args, "until", None) is not None
        or getattr(args, "ledger", False)
        or getattr(args, "stop_state", False)
        or getattr(args, "successor_brief", False)
        or getattr(args, "no_prose", False)
    ):
        raise CliFailure(
            "--include-subagents emits a complete family and cannot be combined with "
            "follow, range cursors, ledger, stop-state, successor-brief, or --no-prose",
            exit_code=2,
            show_help=True,
        )
    if getattr(args, "task", None) is not None and getattr(args, "task_file", None) is not None:
        raise CliFailure(
            "--task and --task-file are mutually exclusive",
            exit_code=2,
            show_help=True,
        )
    if getattr(args, "tool_calls", None) is not None and (
        getattr(args, "show_tool_calls", False) or getattr(args, "show_tool_call_intent", False)
    ):
        raise CliFailure(
            "--tool-calls replaces the deprecated --show-tool-calls/--show-tool-call-intent; "
            "pass only one spelling",
            exit_code=2,
            show_help=True,
        )
    brief = getattr(args, "successor_brief", False)
    from .session_extract import presets as presets_mod

    if brief and getattr(args, "preset", None) not in (None, "successor"):
        raise CliFailure("--successor-brief implies --preset successor and cannot be combined "
                         f"with --preset {args.preset}", exit_code=2, show_help=True)
    pname = presets_mod.preset_name(args)
    eff = lambda attr, default=None: presets_mod.effective(args, attr, default)  # noqa: E731
    budget_tokens = eff("budget_tokens")
    if getattr(args, "budget_tokens", None) is not None and pname != "readback":
        raise CliFailure(
            "--budget-tokens is the primary control of --preset readback",
            exit_code=2,
            show_help=True,
        )
    if budget_tokens is not None and budget_tokens < 1:
        raise CliFailure("--budget-tokens must be positive", exit_code=2, show_help=True)
    tail_prose = eff("tail_prose_tokens")
    layout_knobs = any(
        getattr(args, attr, None) not in (None, False)
        for attr in ("goal_prompt", "goal_file", "state_file", "tail_prose_tokens")
    )
    if layout_knobs and pname != "readback":
        raise CliFailure(
            "--goal-prompt/--goal-file/--state-file/--tail-prose-tokens shape the "
            "readback layout and require --preset readback",
            exit_code=2,
            show_help=True,
        )
    if tail_prose is not None and tail_prose < 0:
        raise CliFailure("--tail-prose-tokens must be non-negative", exit_code=2,
                         show_help=True)
    if pname == "readback" and getattr(args, "max_words", None) is not None:
        raise CliFailure(
            "--preset readback uses --budget-tokens as its primary control; "
            "--max-words belongs to the other profiles",
            exit_code=2,
            show_help=True,
        )
    if getattr(args, "agent_launch_pattern", None) and eff("agent_comms", "off") == "off":
        raise CliFailure(
            "--agent-launch-pattern needs --agent-comms summary or full",
            exit_code=2,
            show_help=True,
        )
    # `successor` here means "one finished document with the whole-session
    # ledger"; the fixed-span presets (successor, review, ledger) all are.
    successor = brief or pname == "successor"
    fixed_preset = pname is not None and presets_mod.PRESETS[pname].fixed_span
    for on, off, flag in (("ledger", "no_ledger", "--ledger/--no-ledger"),
                          ("stop_state", "no_stop_state", "--stop-state/--no-stop-state"),
                          ("strip_cd_prefix", "no_strip_cd_prefix",
                           "--strip-cd-prefix/--no-strip-cd-prefix"),
                          ("prose_only", "no_prose", "--prose-only/--no-prose")):
        if getattr(args, on, False) and getattr(args, off, False):
            raise CliFailure(f"{flag} are contradictory", exit_code=2, show_help=True)
    prose_only = bool(eff("prose_only", False))
    no_prose = bool(eff("no_prose", False))
    calls_on = (
        eff("tool_calls") not in (None, "none")
        or getattr(args, "show_tool_calls", False)
    )
    if not calls_on:
        for attr, flag in (("edit_calls", "--edit-calls"), ("read_calls", "--read-calls"),
                           ("effect_calls", "--effect-calls")):
            if getattr(args, attr, None) is not None:
                raise CliFailure(f"{flag} needs --tool-calls (or a preset that sets it)",
                                 exit_code=2, show_help=True)
    if getattr(args, "no_strip_cd_prefix", False) and not successor:
        raise CliFailure("--no-strip-cd-prefix only applies with --preset successor "
                         "(or --successor-brief, which implies it)",
                         exit_code=2, show_help=True)
    if getattr(args, "jsonl", False) and not prose_only:
        raise CliFailure("--jsonl needs --prose-only (or --preset watch)", exit_code=2, show_help=True)
    if getattr(args, "jsonl", False) and getattr(args, "json", False):
        raise CliFailure("--jsonl and --json are different outputs; pick one",
                         exit_code=2, show_help=True)
    if getattr(args, "json", False) and pname is not None:
        raise CliFailure(
            f"--preset {pname} emits {'JSON lines via --jsonl' if prose_only else 'one text document'}"
            f" and cannot be combined with --json", exit_code=2, show_help=True)
    if prose_only:
        for conflict, flag in (
            (no_prose, "--no-prose"),
            (brief, "--successor-brief"),
            (eff("ledger", False), "--ledger"),
            (eff("stop_state", False), "--stop-state"),
            (eff("tool_calls") not in (None, "none") or getattr(args, "show_tool_calls", False),
             "--tool-calls/--show-tool-calls"),
            (any(getattr(args, a, None) is not None
                 for a in ("edit_calls", "read_calls", "effect_calls", "path_aliases")),
             "--edit-calls/--read-calls/--effect-calls/--path-aliases"),
            (getattr(args, "task", None) is not None or getattr(args, "task_file", None) is not None,
             "--task/--task-file"),
        ):
            if conflict:
                raise CliFailure(f"--prose-only (--preset watch) keeps only operator and assistant "
                                 f"prose and cannot be combined with {flag}",
                                 exit_code=2, show_help=True)
    if no_prose:
        for conflict, flag in (
            (getattr(args, "follow", False), "--follow"),
            (brief, "--successor-brief"),
            (getattr(args, "task", None) is not None or getattr(args, "task_file", None) is not None,
             "--task/--task-file"),
        ):
            if conflict:
                raise CliFailure(f"--no-prose (--preset ledger) emits only the derived sections "
                                 f"and cannot be combined with {flag}",
                                 exit_code=2, show_help=True)
        if not (eff("ledger", False) or eff("stop_state", False)):
            raise CliFailure("--no-prose with neither --ledger nor --stop-state would print nothing",
                             exit_code=2, show_help=True)
    if getattr(args, "timestamp_gap_minutes", None) is not None:
        if eff("timestamps") != "gaps":
            raise CliFailure("--timestamp-gap-minutes only applies with --timestamps gaps",
                             exit_code=2, show_help=True)
        if args.timestamp_gap_minutes < 0:
            raise CliFailure("--timestamp-gap-minutes must be non-negative",
                             exit_code=2, show_help=True)
    if getattr(args, "follow", False):
        for attr, bad, flag in (("edit_calls", "collapse", "--edit-calls collapse"),
                                ("read_calls", "collapse", "--read-calls collapse"),
                                ("timestamps", "gaps", "--timestamps gaps")):
            if getattr(args, attr, None) == bad:
                raise CliFailure(f"{flag} needs a fixed span and cannot be combined with --follow",
                                 exit_code=2, show_help=True)
    if not brief:
        for attr, flag in (("order", "--order"), ("brief_max_chars", "--brief-max-chars")):
            if getattr(args, attr, None) is not None:
                raise CliFailure(f"{flag} only applies with --successor-brief", exit_code=2, show_help=True)
    else:
        for conflict, flag in (
            (getattr(args, "task", None) is not None or getattr(args, "task_file", None) is not None,
             "--task/--task-file (use --order)"),
            (getattr(args, "stop_state", False), "--stop-state (always included)"),
        ):
            if conflict:
                raise CliFailure(
                    f"--successor-brief emits one markdown document and cannot be combined "
                    f"with {flag}",
                    exit_code=2,
                    show_help=True,
                )
    if successor or fixed_preset:
        for conflict, flag in (
            (getattr(args, "follow", False), "--follow"),
            (getattr(args, "json", False), "--json"),
        ):
            if conflict:
                raise CliFailure(
                    f"--successor-brief/--preset {pname or 'successor'} emit one fixed-span "
                    f"document (collapse and ledger need the whole span) and cannot be "
                    f"combined with {flag}",
                    exit_code=2,
                    show_help=True,
                )
    if getattr(args, "brief_max_chars", None) is not None and args.brief_max_chars < 0:
        raise CliFailure("--brief-max-chars must be non-negative", exit_code=2, show_help=True)
    if (getattr(args, "effect_pattern", None) or getattr(args, "no_default_effect_patterns", False)) \
            and not (eff("ledger", False) or successor):
        raise CliFailure(
            "--effect-pattern/--no-default-effect-patterns only apply with --ledger "
            "or --successor-brief",
            exit_code=2,
            show_help=True,
        )
    if getattr(args, "follow", False) and getattr(args, "strip_stale_wakeups", False):
        raise CliFailure(
            "extract --follow cannot be combined with --strip-stale-wakeups: "
            "the trailing-run transform requires a fixed, complete span",
            exit_code=2,
            show_help=True,
        )
    if getattr(args, "json", False):
        if getattr(args, "ledger", False):
            raise CliFailure(
                "--ledger has no JSON equivalent yet -- text mode only",
                exit_code=2,
                show_help=True,
            )
        text_only = (
            "--blank-lines" if getattr(args, "blank_lines", None) is not None else None,
            "--gap-marker" if getattr(args, "gap_marker", None) is not None else None,
            "--min-gap-records" if getattr(args, "min_gap_records", None) is not None else None,
            "--ledger" if getattr(args, "ledger", False) else None,
            "--stop-state" if getattr(args, "stop_state", False) else None,
            "--show-gap-source" if getattr(args, "show_gap_source", False) else None,
            "--task" if getattr(args, "task", None) is not None else None,
            "--task-file" if getattr(args, "task_file", None) is not None else None,
            "--render-markdown" if getattr(args, "render_markdown", False) else None,
            "--highlight" if getattr(args, "highlight", False) else None,
            "--show-timestamps" if getattr(args, "show_timestamps", None) is not None else None,
            "--timestamps" if getattr(args, "timestamps", None) is not None else None,
            "--timestamp-format" if getattr(args, "timestamp_format", None) is not None else None,
            "--extract-metadata" if getattr(args, "extract_metadata", None) is not None else None,
            "--color/--no-color" if getattr(args, "color", None) is not None else None,
        )
        requested = [flag for flag in text_only if flag is not None]
        if requested:
            raise CliFailure(
                f"{', '.join(requested)} only affect text-mode rendering and cannot be combined with --json",
                exit_code=2,
                show_help=True,
            )


def _search_guard(args: Any) -> None:
    def reject(message: str) -> None:
        # Guard rejection runs before cmd_search, so clear the prior result set here.
        query = " ".join(getattr(args, "words", ()))
        warning = cli._save_empty_search_handle_state(query, "failed-usage")
        if warning:
            runtime = getattr(args, "runtime", None)
            output = getattr(runtime, "output", None)
            cli._warn_saved_handles_may_be_stale(
                warning, stderr=getattr(output, "stderr", None),
            )
        raise CliFailure(message, exit_code=2, show_help=True)

    limit = getattr(args, "limit", None)
    if limit is not None and limit < 0:
        reject("--limit must be zero or a positive integer")
    no_index = getattr(args, "no_index", False)
    if no_index and getattr(args, "fast", False):
        reject("--no-index cannot be combined with --fast")
    if getattr(args, "all", False) and getattr(args, "limit", None) is not None:
        reject("--all cannot be combined with --limit")
    if getattr(args, "json", False) and getattr(args, "table", False):
        reject("--json cannot be combined with --table")
    view = getattr(args, "view", "sessions")
    if view == "hits":
        if no_index or getattr(args, "fast", False):
            reject("--view hits requires the indexed projection; it cannot use --no-index or --fast")
        if getattr(args, "table", False):
            reject("--table applies only to --view sessions")
        if getattr(args, "include_subagents", False):
            reject("--include-subagents applies only to --view sessions; hit scopes include family members")
        if getattr(args, "include_current", False):
            reject("--include-current applies only to --view sessions; hit scopes select sources explicitly")
        if getattr(args, "sort_by", "best") != "best":
            reject("--sort-by applies only to --view sessions")
        if getattr(args, "phrase", None) is not None:
            reject("--phrase applies only to --view sessions")
        if any(getattr(args, name, None) is not None for name in (
            "on", "from_date", "to_date", "active_on", "date_order",
        )):
            reject("date filters apply only to --view sessions")
        if getattr(args, "explain", False):
            reject("--explain applies only to --view sessions")
        if getattr(args, "word_match", "any") != "any" or getattr(args, "term_match", "exact") != "exact":
            reject("--word-match and --term-match apply only to --view sessions")
    elif any((
        getattr(args, "scope", None), getattr(args, "project_dir", None),
        getattr(args, "session_ref", None), getattr(args, "extra", None),
        getattr(args, "literal", False), getattr(args, "case_sensitive", False),
        getattr(args, "context", 0), getattr(args, "record_type", None),
    )):
        reject("record scopes, regex, context, and record-type filters require --view hits")
    elif getattr(args, "role", None) not in (None, "user", "assistant", "any"):
        reject("session view --role must be user, assistant, or any")


def _extract_report_guard(args: Any) -> None:
    if getattr(args, "detailed", False) and getattr(args, "report_type", None) not in (None, "csv"):
        raise CliFailure(
            "--detailed is a legacy alias for --type csv and cannot be combined with another --type",
            exit_code=2,
            show_help=True,
        )
    if getattr(args, "report_type", None) == "csv" and getattr(args, "json", False):
        raise CliFailure(
            "--type csv selects CSV output and cannot be combined with --json",
            exit_code=2,
            show_help=True,
        )


def _options_project_id() -> OptionSpec:
    return _opt("--project-id", "Registered project id", metavar="PROJECT_ID")


def _local_backlog_group() -> VerbSpec:
    prog = "nyxloom"
    common_project = _options_project_id()
    new_options = (
        common_project,
        _opt("--type", "Entry type", choices=("feature", "bugfix", "docs", "cleanup", "decision", "enhancement"), default=None),
        _opt("--severity", "Entry severity", choices=("low", "medium", "high"), default=None),
        _opt("--priority", "Entry priority", type=int, default=None),
        _opt("--component", "Owning component", default=None),
        _opt("--context-estimate", "Estimated context size", choices=("small", "medium", "large"), default=None),
        _opt("--folds-into", "Related managed entry", default=None),
        _opt("--provenance", "Where this entry came from", default=None),
        _opt("--filed-by", "Filer's name", dest="filed_by", default=None),
        _opt("--spec-owner", "Owning spec's name", dest="spec_owner", default=None),
        _opt("--body-from", "Read the entry body from this file", dest="body_from", metavar="FILE", default=None),
        _opt("--interactive", "Prompt for entry metadata", action="store_true"),
    )
    children = [
        _leaf(
            prog,
            "new",
            "Create a managed backlog entry.",
            cli.cmd_backlog_new,
            arguments=(_arg("title", "One-line entry title", nargs="?"),),
            options=new_options,
            fields={"backlog_cmd": "new"},
            mutating=True,
            interactive=True,
            validate=_backlog_new_guard,
            examples=("nyxloom backlog new 'Add cache metrics'", "nyxloom backlog new --interactive"),
        ),
        _leaf(
            prog,
            "edit",
            "Interactively edit a managed entry's authorable metadata.",
            cli.cmd_backlog_edit,
            arguments=(_arg("entry_id", "Managed entry id", metavar="ENTRY_ID"),),
            options=(common_project,),
            fields={"backlog_cmd": "edit"},
            mutating=True,
            interactive=True,
        ),
        _leaf(prog, "promote", "Promote an inbox item into the managed backlog.", cli.cmd_backlog_promote,
              arguments=(_arg("inbox_id", "Inbox item id", metavar="INBOX_ID"),), options=(common_project,),
              fields={"backlog_cmd": "promote"}, mutating=True),
        _leaf(prog, "note", "Append a dated update to an entry.", cli.cmd_backlog_note,
              arguments=(_arg("entry_id", "Managed entry id", metavar="ENTRY_ID"), _arg("text", "Note text")),
              options=(common_project,), fields={"backlog_cmd": "note"}, mutating=True),
        _leaf(prog, "set-status", "Apply a typed status transition.", cli.cmd_backlog_set_status,
              arguments=(_arg("entry_id", "Managed entry id", metavar="ENTRY_ID"),
                         _arg("status", "New status", choices=("open", "carved", "fixed", "withdrawn", "obsolete"))),
              options=(common_project, _opt("--reason", "Transition reason", default=None)),
              fields={"backlog_cmd": "set-status"}, mutating=True),
        _leaf(prog, "list", "List managed backlog entries without writing files.", cli.cmd_backlog_list,
              options=(common_project, _opt("--status", "Filter by status", metavar="STATUS",
                                            choices=backlog_entries.STATUSES, default=None)),
              fields={"backlog_cmd": "list"}),
        _leaf(prog, "show", "Show one managed backlog entry.", cli.cmd_backlog_show,
              arguments=(_arg("entry_id", "Managed entry id", metavar="ENTRY_ID"),), options=(common_project,),
              fields={"backlog_cmd": "show"}),
        _leaf(prog, "index", "Regenerate the managed backlog index.", cli.cmd_backlog_index,
              options=(common_project,), fields={"backlog_cmd": "index"}, mutating=True),
    ]
    return _group(prog, "backlog", "Manage project-local managed backlog entries.", children)


def _usage_report_group() -> VerbSpec:
    prog = "nyxloom"
    anchor_group = _group(f"{prog} usage", "anchor", "Record or list private account-usage display readings.", (
        _leaf(
            prog, "add", "Store one explicitly observed usage percentage and reset time.",
            cli.cmd_usage_anchor_add,
            options=(
                _opt("--kind", "Account limit shown by the UI", required=True, choices=("five_hour", "weekly")),
                _opt("--at", "When the displayed percentage was observed (timezone-aware ISO-8601)", required=True, metavar="TIMESTAMP"),
                _opt("--percent", "Displayed percentage from 0 through 100", required=True, type=float, metavar="PERCENT"),
                _opt("--reset-at", "Displayed next reset time (timezone-aware ISO-8601)", required=True, metavar="TIMESTAMP"),
                _opt("--source", "UI source for the reading", required=True, choices=("settings-usage", "account-usage-page")),
                _opt("--coverage-assumption", "Whether the reading covers only this machine or all account usage", required=True, choices=("local-only-lower-bound", "all-account-usage-observed")),
                _opt("--anchor-file", "Private state file override", metavar="FILE", default=None),
            ),
            examples=("nyxloom usage anchor add --kind five_hour --at 2026-10-28T18:15:00Z --percent 96 --reset-at 2026-10-28T20:00:00Z --source settings-usage --coverage-assumption local-only-lower-bound",),
            mutating=True,
        ),
        _leaf(
            prog, "list", "List stored account-usage display readings.",
            cli.cmd_usage_anchor_list,
            options=(_opt("--anchor-file", "Private state file override", metavar="FILE", default=None),),
        ),
    ))
    return _group(prog, "usage", "Analyze local Claude Code usage metadata.", (
        _leaf(
            prog,
            "report",
            "Attribute raw tokens, experimental weights and API-equivalent USD to sessions and nested subagents.",
            cli.cmd_usage_report,
            options=(
                _opt("--since", "Start at a duration before --until or now, or an ISO-8601 timestamp", required=True),
                _opt("--until", "Exclusive ISO-8601 end timestamp; omitted means the invocation time", default=None),
                _opt("--project", "Select sessions with this recorded cwd or unique cwd basename", default=None),
                _opt("--session", "Select one exact Claude Code session id", default=None),
                _opt("--format", "Report encoding", dest="usage_format", choices=("table", "json", "csv", "html", "pdf"), default="table"),
                _opt("--out", "Write a private report file; required for HTML and PDF", metavar="FILE", default=None),
                _opt("--depth", "Maximum visible tree depth (root is depth 0)", type=int, default=None),
                _opt("--min-share", "Fold smaller subtrees below this raw-token percentage", type=_usage_share, default=0.0),
                _opt("--flat", "Rank visible nodes as a flat list (cannot combine with --depth)", action="store_true"),
                _opt("--sort", "Sibling sort key; cost means raw token units in this iteration", choices=("cost", "start", "dur", "calls", "peak", "out"), default="cost"),
                _opt("--no-labels", "Omit session titles and subagent topic labels", action="store_true"),
                _opt("--weights", "TOML prices and experimental weights override", metavar="FILE", default=None),
                _opt("--anchor-file", "Private usage anchor file; defaults to the XDG state file", metavar="FILE", default=None),
                _opt("--top", "Number of chart groups and agents before the residual other group", type=_usage_top, default=None),
                _opt("--group-by", "Cost bucket grouping in chart data", choices=("agent", "topic", "model", "effort", "session"), default=None),
            ),
            validate=_usage_report_guard,
            examples=(
                "nyxloom usage report --since 24h",
                "nyxloom usage report --since 2026-10-27T00:00:00Z --format json --out usage.json",
                "nyxloom usage report --since 24h --format html --out usage.html",
                "nyxloom usage report --since 24h --format pdf --no-labels --out usage.pdf",
                "nyxloom usage report --since 24h --format json --top 12 --group-by agent",
                "nyxloom usage report --since 24h --project /path/to/project --flat --sort calls",
            ),
        ),
        _leaf(
            prog,
            "charts",
            "Write joined context, swim-lane, weighted-cost and composition chart data as JSON.",
            cli.cmd_usage_charts,
            options=(
                _opt("--since", "Start at a duration before --until or now, or an ISO-8601 timestamp", required=True),
                _opt("--until", "Exclusive ISO-8601 end timestamp; omitted means the invocation time", default=None),
                _opt("--project", "Select sessions with this recorded cwd or unique cwd basename", default=None),
                _opt("--session", "Select one exact Claude Code session id", default=None),
                _opt("--top", "Number of chart groups and agents before the residual other group", type=_usage_top, default=12),
                _opt("--group-by", "Cost bucket grouping", choices=("agent", "topic", "model", "effort", "session"), default="agent"),
                _opt("--no-labels", "Omit session titles and subagent topic labels", action="store_true"),
                _opt("--weights", "TOML prices and experimental weights override", metavar="FILE", default=None),
                _opt("--anchor-file", "Private usage anchor file; defaults to the XDG state file", metavar="FILE", default=None),
                _opt("--out", "Write private usage-charts-v1 JSON to this file", metavar="FILE", required=True),
            ),
            examples=(
                "nyxloom usage charts --since 24h --out usage-charts.json",
                "nyxloom usage charts --since 7d --group-by model --top 12 --out model-charts.json",
                "nyxloom usage charts --since 24h --no-labels --out anonymous-charts.json",
            ),
        ),
        _leaf(
            prog, "prices", "Show dated API-equivalent prices and diagnose cost-state fit.",
            cli.cmd_usage_prices,
            options=(
                _opt("--fit", "Attempt a guarded diagnostic fit against cost-state snapshots", action="store_true"),
                _opt("--weights", "TOML prices and experimental weights override", metavar="FILE", default=None),
                _opt("--format", "Output encoding", dest="usage_prices_format", choices=("text", "json"), default="text"),
            ),
            examples=("nyxloom usage prices", "nyxloom usage prices --fit --format json"),
        ),
        _leaf(
            prog, "windows", "Show observed-reset sessions, fixed weekly resets and a separate rolling analysis window.",
            cli.cmd_usage_windows,
            options=(
                _opt("--since", "Start of history for observed resets and threshold events; duration or ISO-8601 timestamp", default="24h"),
                _opt("--until", "Exclusive history end; the rolling view is the trailing five hours ending here", default=None),
                _opt("--weights", "TOML prices and experimental weights override", metavar="FILE", default=None),
                _opt("--anchor-file", "Private state file override", metavar="FILE", default=None),
                _opt("--format", "Output encoding", dest="usage_windows_format", choices=("text", "json"), default="text"),
            ),
            examples=("nyxloom usage windows", "nyxloom usage windows --since 7d --format json"),
        ),
        anchor_group,
        _leaf(
            prog, "calibrate", "Fit local weighted usage to explicit UI readings under stated coverage assumptions.",
            cli.cmd_usage_calibrate,
            options=(
                _opt("--weights", "TOML prices and experimental weights override", metavar="FILE", default=None),
                _opt("--anchor-file", "Private state file override", metavar="FILE", default=None),
                _opt("--format", "Output encoding", dest="usage_calibrate_format", choices=("text", "json"), default="text"),
            ),
            examples=("nyxloom usage calibrate", "nyxloom usage calibrate --format json"),
        ),
    ))


def primary_cli():
    """Build the local project-authoring and Claude Code usage CLI."""
    registry = _registry(
        "nyxloom",
        "Local Nyxloom project authoring and Claude Code usage analytics.",
        getting_started=(
            "nyxloom lint", "nyxloom backlog list",
            "nyxloom usage report --since 24h", "nyxloom --help",
        ),
    )
    registry.register(_leaf("nyxloom", "lint", "Lint the current project's configured handoffs, or explicit handoff paths.",
                            cli.cmd_lint_local,
                            arguments=(_arg("path", "Handoff Markdown paths; omit to discover this project", metavar="HANDOFF_FILE", nargs="*"),),
                            examples=("nyxloom lint", "nyxloom lint nyxloom-trove/handoffs/example.md")))
    registry.register(_leaf("nyxloom", "init", "Scaffold a Nyxloom trove in a project folder.", cli.cmd_init,
                            arguments=(_arg("project_folder", "Target project folder", metavar="PROJECT_FOLDER"),),
                            mutating=True))
    registry.register(_leaf("nyxloom", "onboard", "Run the local project onboarding flow.", cli.cmd_onboard,
                            arguments=(_arg("project_folder", "Target project folder", metavar="PROJECT_FOLDER"),),
                            options=(
                                _opt("--maturity", "Project maturity", choices=("empty", "partial", "mature"), default="empty"),
                                _opt("--docs", "Whether project docs exist", choices=("present", "absent"), default="absent"),
                                _opt("--mode", "Onboarding mode", choices=("derive-from-code", "code-good-docs-absent", "greenfield-define-it"), default="greenfield-define-it"),
                                _opt("--scan-path", "Path for a later AI scan; repeatable", action="append", dest="scan_paths", metavar="SCAN_PATH", default=None),
                                _opt("--scan", "Run the read-only assessment scan", action="store_true"),
                                _opt("--questionnaire", "Run the guided questionnaire", action="store_true"),
                                _opt("--check-gate", "Check whether the project declares a gate", action="store_true", dest="check_gate"),
                                _opt("--scaffold-gate", "Write a reviewable gate skeleton when none is declared", action="store_true", dest="scaffold_gate"),
                            ), mutating=True))
    registry.register(_local_backlog_group())
    registry.register(_usage_report_group())
    return registry.build()


def harness_cli():
    """Build the host-independent AI-harness session CLI."""
    from .session_extract.record_projection import RECORD_TYPES

    registry = _registry(
        "nyxloom-harness",
        "Inspect and extract AI-harness session data. No Nyxloom host state is initialized.",
        getting_started=(
            "nyxloom-harness extract-sessions codex",
            "nyxloom-harness extract-usage SESSION_ID --json",
            "nyxloom-harness search 'cli-extended gate backlog'",
            "nyxloom-harness extract SESSION_ID",
        ),
    )
    extraction_path = _arg("path", "Session file, store, directory, or supported session id", metavar="SESSION_LOG")
    common_follow = (
        _opt(
            ("--follow", "-f"), "Follow new session records",
            group=_G_SOURCE, action="store_true",
        ),
        _opt(
            "--interval", "Follow polling interval in seconds",
            group=_G_SOURCE, type=float, default=None,
        ),
        _opt("--bell", "Ring when attention is needed", group=_G_SOURCE, action="store_true"),
        _opt("--on-attention", "Attention notification behavior", group=_G_SOURCE, default=None),
        _opt("--notify-project", "Nyxloom project for attention notifications", group=_G_SOURCE, default=None),
        _opt(
            "--attention-min-chars", "Minimum attention message size",
            group=_G_SOURCE, type=int, default=None,
        ),
    )
    registry.register(_leaf("nyxloom-harness", "extract", """Create a structured, resumable session extract. The default operator-review profile selects the newest epoch and applies its checkpoint and word limits; --profile all includes ordinary prose across the available epochs. Explicit selection controls override profile defaults.

With --follow, Nyxloom prints a one-shot prefix and then reads only appended payload plus bounded prefix/tail fingerprints for rewrite detection. Unchanged polls read no content; there is no whole-file rescan. Follow-only controls require --follow, fixed-span and task-banner controls cannot be combined with it, and JSON output is unsupported while following.

""" + presets_mod.help_paragraph(), cli.cmd_extract,
        arguments=(extraction_path,),
        options=(
            # (a) Source & range: where the transcript comes from and which span of it.
            _opt(
                "--opencode-session", "Select an OpenCode session id",
                group=_G_SOURCE, default=None,
            ),
            _opt(
                "--include-subagents",
                "Extract the complete resolved parent family; default remains the selected transcript only",
                group=_G_SOURCE, action="store_true",
            ),
            _opt(
                "--format", "Session source format", group=_G_SOURCE,
                choices=("claude-code", "codex", "codex-exec", "opencode", "pi", "reasonix"),
                default=None,
            ),
            _opt(
                "--epochs", "Select epochs: N, A:B, or all",
                group=_G_SOURCE, default=None,
            ),
            _opt(
                "--since",
                "Start after this source marker, strictly after an ISO-8601 timestamp "
                "with offset, or at a relative duration such as 5h or 90m",
                group=_G_SOURCE, default=None,
            ),
            _opt(
                "--since-file", "Read the last marker from a prior extract",
                group=_G_SOURCE, default=None,
            ),
            _opt("--until", "Stop at this source marker", group=_G_SOURCE, default=None),
            _opt(
                ("--max-compactions", "--max-lifecycle-markers"), "Maximum lifecycle markers",
                group=_G_SOURCE, type=int, default=None,
            ),
            _opt(
                "--max-time-minutes", "Maximum source time span",
                group=_G_SOURCE, type=int, default=None,
            ),
            *common_follow,
            # (b) Content selection: which events are kept at all.
            _opt(
                "--profile", "Extraction profile", group=_G_CONTENT,
                choices=("all", "operator-review"), default=None,
            ),
            _opt(
                ("--answer-length", "--long-threshold"), "Long answer threshold",
                group=_G_CONTENT, type=int, default=None,
            ),
            _opt(
                ("--max-checkpoints", "--checkpoints"), "Maximum checkpoints",
                group=_G_CONTENT, type=int, default=None,
            ),
            _opt(
                "--max-words", "Maximum output words",
                group=_G_CONTENT, type=int, default=None,
            ),
            _opt(
                "--budget-tokens",
                "Readback's primary limit: estimated rendered characters divided by four; "
                "requires --preset readback (whose default is 50000)",
                group=_G_CONTENT, type=int, default=None,
            ),
            _opt(
                "--goal-prompt",
                "Readback layout: prepend the session's first genuine user prompt as the "
                "goal anchor (harness framing and slash-command wrappers excluded); "
                "requires --preset readback",
                group=_G_CONTENT, action="store_true",
            ),
            _opt(
                "--goal-file",
                "Readback layout: pin the goal anchor from this file instead of the "
                "session's first prompt; requires --preset readback",
                group=_G_CONTENT, default=None,
            ),
            _opt(
                "--state-file",
                "Readback layout: embed this living state file verbatim (bounded by "
                "--budget-tokens, truncated at a paragraph boundary with a marker) as the "
                "STATE section after the goal anchor and before the recent prose; "
                "requires --preset readback",
                group=_G_CONTENT, default=None,
            ),
            _opt(
                "--tail-prose-tokens",
                "Readback layout: estimated tokens of the NEWEST user/assistant prose of the "
                "session at build time, after the --since marker (complete records; 0 "
                "disables the tail); "
                "requires --preset readback (whose default is 10000)",
                group=_G_CONTENT, type=int, default=None,
            ),
            _opt(
                "--agent-comms",
                "Include agent communication in extract events: off (default), summary, "
                "or full (Claude Code Agent/Task/SendMessage and task notifications)",
                group=_G_CONTENT, choices=("off", "summary", "full"), default=None,
            ),
            _opt(
                "--agent-launch-pattern",
                "Bash launcher whose run output is associated as agent communication; "
                "repeatable; defaults to codex-impl.sh and opencode-impl.sh",
                group=_G_CONTENT, action="append", default=None,
            ),
            _opt("--include-thinking", "Include model thinking", group=_G_CONTENT, action="store_true"),
            _opt("--show-api-errors", "Show API error records", group=_G_CONTENT, action="store_true"),
            _opt(
                "--show-compaction-content", "Show compaction content",
                group=_G_CONTENT, action="store_true",
            ),
            _opt(
                "--tool-calls",
                "Tool-call rendering (Claude Code): none (default), intent (the call's own "
                "description), intent-or-call (intent, else the one-line truncated call), "
                "call (one-line truncated call); results are never shown",
                group=_G_CONTENT, choices=("none", "intent", "intent-or-call", "call"), default=None,
            ),
            _opt(
                "--tool-errors",
                "Render FAILED tool results truncated, independent of --tool-calls "
                "(Claude Code): show (default) or hide",
                group=_G_CONTENT, choices=("show", "hide"), default=None,
            ),
            _opt(
                "--show-tool-calls",
                "Deprecated alias: tool-name labels (use --tool-calls)",
                group=_G_CONTENT, action="store_true",
            ),
            _opt(
                "--show-tool-call-intent",
                "Deprecated alias: add intent to the --show-tool-calls labels (use --tool-calls)",
                group=_G_CONTENT, action="store_true",
            ),
            _opt(
                "--prose-only",
                "Keep ONLY operator messages and assistant prose, one timestamped block each "
                "(interviews kept compactly: question line, then the operator's answer; "
                "no tool calls/results, compaction or interrupt markers, gap notes or "
                "cursor comments); coloured per --color/--no-color; works with --follow",
                group=_G_CONTENT, action="store_true",
            ),
            _opt(
                "--no-prose",
                "Drop every event and keep only the derived sections (--ledger, --stop-state) "
                "(Claude Code)",
                group=_G_CONTENT, action="store_true",
            ),
            _opt("--strip-stale-wakeups", "Remove stale wakeup events", group=_G_CONTENT, action="store_true"),
            _opt(
                "--redact-pattern", "Additional redaction regular expression; repeatable",
                group=_G_CONTENT, action="append", default=None,
            ),
            # (c) Rendering & compression: how the kept events are written.
            _opt(
                "--strip-cd-prefix",
                "Drop a leading `cd X &&` / `cd X;` from rendered calls, before truncation "
                "(Claude Code)",
                group=_G_RENDER, action="store_true",
            ),
            _opt(
                "--no-strip-cd-prefix",
                "With --preset successor: keep the leading `cd X &&` (turns its default off)",
                group=_G_RENDER, action="store_true",
            ),
            _opt(
                "--path-aliases",
                "Shorten known roots in rendered calls/errors/paths, before truncation: "
                "comma list of `auto` (worktree -> $WT, scratchpad session dir -> $SCRATCH, "
                "repo -> $REPO, detected from the transcript), `none`, `NAME=/path` "
                "(later entries override) (Claude Code)",
                group=_G_RENDER, metavar="SPEC", default=None,
            ),
            _opt(
                "--edit-calls",
                "Edit/Write calls (needs --tool-calls): show (default), collapse (one line per "
                "consecutive same-file run, `edited F xN: intents`), omit (Claude Code)",
                group=_G_RENDER, choices=("show", "collapse", "omit"), default=None,
            ),
            _opt(
                "--read-calls",
                "Read-only tools/Bash (needs --tool-calls): show (default) or collapse into "
                "`oriented: N reads` (Claude Code)",
                group=_G_RENDER, choices=("show", "collapse"), default=None,
            ),
            _opt(
                "--effect-calls",
                "Outside-effect Bash commands (needs --tool-calls): mode (default, rendered "
                "like any call) or always (print the call even in intent mode) (Claude Code)",
                group=_G_RENDER, choices=("always", "mode"), default=None,
            ),
            _opt(
                "--timestamps",
                "Timestamp policy: all (default, per --show-timestamps), gaps (only first "
                "event, boundaries and after a gap), none",
                group=_G_RENDER, choices=("all", "gaps", "none"), default=None,
            ),
            _opt(
                "--timestamp-gap-minutes",
                "With --timestamps gaps: the gap, in minutes, that earns a timestamp "
                "(default 5)",
                group=_G_RENDER, type=int, default=None,
            ),
            _opt(
                ("--blank-lines", "--insert-blank-lines"), "Blank lines between extract sections",
                group=_G_RENDER, type=int, default=None,
            ),
            _opt(
                "--gap-marker", "Gap marker style", group=_G_RENDER,
                choices=("full", "inline", "inline2", "inline-short", "none"), default=None,
            ),
            _opt(
                "--min-gap-records", "Minimum records represented by a gap marker",
                group=_G_RENDER, type=int, default=None,
            ),
            _opt("--show-gap-source", "Show source range for gaps", group=_G_RENDER, action="store_true"),
            _opt(
                "--show-timestamps", "Timestamp placement", group=_G_RENDER,
                choices=("pre", "post", "both", "none"), default=None,
            ),
            _opt("--timestamp-format", "Timestamp display format", group=_G_RENDER, default=None),
            _opt(
                "--extract-metadata", "Metadata placement", group=_G_RENDER,
                choices=("pre", "post", "both"), default=None,
            ),
            # (d) Derived sections: blocks computed from the whole session.
            _opt(
                "--ledger",
                "Include source event ledger: per-boundary lines plus a whole-session ledger "
                "with external effects and agent-control calls (Claude Code)",
                group=_G_DERIVED, action="store_true",
            ),
            _opt(
                "--effect-pattern",
                "Extra regex marking a Bash command as an external effect; repeatable",
                group=_G_DERIVED, action="append", default=None,
            ),
            _opt(
                "--no-default-effect-patterns",
                "Use only --effect-pattern regexes for the external-effects ledger bucket",
                group=_G_DERIVED, action="store_true",
            ),
            _opt(
                "--stop-state",
                "Append a Stop state section: cause, last assistant text, in-flight call "
                "(Claude Code, Codex rollouts, and codex-exec streams)",
                group=_G_DERIVED, action="store_true",
            ),
            _opt(
                "--stall-check",
                "Emit only a mechanical Codex stall verdict: ok, intent-only-ending, "
                "tool-call-as-text, empty-run, or ended-mid-wait",
                group=_G_DERIVED, action="store_true",
            ),
            _opt(
                "--expect-file",
                "With --stall-check: also require this delivery report to exist and not be a skeleton",
                group=_G_DERIVED, metavar="PATH", default=None,
            ),
            _opt(
                "--report-min-bytes",
                "With --expect-file: minimum report size (default 1500 bytes)",
                group=_G_DERIVED, type=int, default=None,
            ),
            _opt(
                "--report-max-pending-markers",
                "With --expect-file: maximum pending/skeleton markers (default 3)",
                group=_G_DERIVED, type=int, default=None,
            ),
            _opt(
                "--no-ledger", "Turn off the ledger a preset enables",
                group=_G_DERIVED, action="store_true",
            ),
            _opt(
                "--no-stop-state", "Turn off the Stop state section a preset enables",
                group=_G_DERIVED, action="store_true",
            ),
            _opt(
                "--preset", presets_mod.option_help(),
                group=_G_DERIVED, choices=tuple(presets_mod.PRESETS), default=None,
            ),
            _opt(
                "--successor-brief",
                "Emit ONE markdown document to prime a fresh agent: original brief, extract "
                "(implies --preset successor), whole-session ledger, stop state, then --order "
                "(Claude Code)",
                group=_G_DERIVED, action="store_true",
            ),
            _opt(
                "--order", "With --successor-brief: the successor's order, TEXT or @FILE",
                group=_G_DERIVED, default=None,
            ),
            _opt(
                "--brief-max-chars",
                "With --successor-brief: inline the original brief up to this many chars "
                "(default 6000), else its path + sha256",
                group=_G_DERIVED, type=int, default=None,
            ),
            _opt("--task", "Task context text", group=_G_DERIVED, default=None),
            _opt("--task-file", "Read task context from a file", group=_G_DERIVED, default=None),
            # (e) Output: the form of the whole document.
            _opt("--json", "Emit structured JSON output", group=_G_OUTPUT, action="store_true"),
            _opt(
                "--jsonl",
                "With --prose-only (--preset watch): one JSON object per line, "
                '{"v": 1, "ts", "role": "operator"|"assistant", "text", "agent"?}, a stable '
                "versioned format for the VS Code extension; works with --follow",
                group=_G_OUTPUT, action="store_true",
            ),
            _opt("--render-markdown", "Render Markdown", group=_G_OUTPUT, action="store_true"),
            _opt("--highlight", "Highlight terminal output", group=_G_OUTPUT, action="store_true"),
        ), fields={"cmd": "extract"}, validate=_extract_guard,
        examples=presets_mod.example_lines()))

    registry.register(_leaf(
        "nyxloom-harness",
        "search",
        "Find matching Claude Code, Codex, OpenCode, and Pi sessions with private incremental indexing, field-aware ranking, date and phrase filters, useful cards, and family grouping.",
        cli.cmd_search,
        arguments=(
            _arg(
                "words", "One or more words to find in session transcripts",
                metavar="WORD", nargs="+",
            ),
        ),
        options=(
            _opt("--view", "Search sessions (default) or normalized record hits", group="SEARCH MODE", choices=("sessions", "hits"), default="sessions"),
            _opt("--sort-by", "Result order; with --active-on, break breadth ties", group="RESULT ORDER", choices=("best", "date"), default="best"),
            _opt("--word-match", "Require any or all query words", group="WORD MATCH", choices=("any", "all"), default="any"),
            _opt("--term-match", "Match exact words or words beginning with each query word", group="WORD MATCH", choices=("exact", "prefix"), default="exact"),
            _opt("--phrase", "Require this exact contiguous phrase after whitespace normalization", group="WORD MATCH", metavar="TEXT"),
            _opt("--role", "Session view: user, assistant, or any; hit view: normalized projection role", group="WORD MATCH", choices=("user", "assistant", "any", "operator", "tool", "agent", "system", "document", "metadata")),
            _opt(
                "--include-synthetic",
                "Include synthetic summaries, skill injections, command echoes, and harness-injected context records",
                group="WORD MATCH", action="store_true",
            ),
            _opt("--on", "Restrict matching records to this UTC calendar day", group="DATE FILTERS", metavar="DATE"),
            _opt("--from", "Include matching records from this UTC date", group="DATE FILTERS", dest="from_date", metavar="DATE"),
            _opt("--to", "Include matching records through this UTC date", group="DATE FILTERS", dest="to_date", metavar="DATE"),
            _opt("--active-on", "Rank by operator discussion breadth on this UTC date; --sort-by breaks ties", group="DATE FILTERS", metavar="DATE"),
            _opt("--date-order", "Interpret ambiguous dotted dates", group="DATE FILTERS", choices=("dmy", "mdy")),
            _opt("--limit", "Maximum results; 0 shows every result", group="RESULT ORDER", type=int),
            _opt("--all", "Show every matching result", group="RESULT ORDER", action="store_true"),
            _opt("--include-subagents", "Print subagent sessions separately instead of grouping by family", group="SESSION SOURCE", action="store_true"),
            _opt("--scope", "Hit view source scope; repeat to combine current, project, family, default-stores, codex-run-logs, or extra", group="SESSION SOURCE", choices=("current", "project", "family", "default-stores", "codex-run-logs", "extra"), action="append", default=None),
            _opt("--project-dir", "Project directory for --scope project or --scope codex-run-logs", group="SESSION SOURCE", metavar="DIR"),
            _opt("--session-ref", "Session path or id for --scope family", group="SESSION SOURCE", metavar="SESSION"),
            _opt("--extra", "Additional file or directory for hit search; repeatable", group="SESSION SOURCE", metavar="PATH", action="append", default=None),
            _opt("--literal", "Treat the hit pattern as literal text instead of a regular expression", group="WORD MATCH", action="store_true"),
            _opt("--case-sensitive", "Make hit matching case-sensitive (default is case-insensitive)", group="WORD MATCH", action="store_true"),
            _opt("--context", "Hit view: include up to N normalized neighboring records on each side", group="WORD MATCH", type=int, default=0),
            _opt("--record-type", "Hit view: match only these normalized record types; repeatable", group="WORD MATCH", choices=tuple(sorted(RECORD_TYPES)), action="append", default=None),
            _opt("--explain", "Include per-field ranking evidence", group="RESULT ORDER", action="store_true"),
            _opt("--reindex", "Rebuild the local search index from source transcripts", group="SEARCH MODE", action="store_true"),
            _opt("--no-index", "Use the basic streaming search without a persistent index; indexed filters are unavailable.", group="SEARCH MODE", action="store_true"),
            _opt("--fast", "Decode and tokenize candidate serialized records; metadata can match. Requires ASCII queries and explicit Codex/Claude selection; bypasses the index.", group="SEARCH MODE", action="store_true"),
            _opt("--include-current", "Include the session running this search", group="SESSION SOURCE", action="store_true"),
            _opt("--client", "Limit search to a harness client; repeat to select several", group="SESSION SOURCE", choices=("codex", "claude", "opencode", "pi"), action="append", default=None),
            _opt("--source-root", "Search this harness data directory or OpenCode database; repeat to add roots", group="SESSION SOURCE", metavar="PATH", action="append", default=None),
            _opt("--json", "Emit structured session cards", group="OUTPUT", action="store_true"),
            _opt("--table", "Print the legacy metadata table", group="OUTPUT", action="store_true"),
        ),
        include_progress=True,
        validate=_search_guard,
        examples=(
            "nyxloom-harness search debian iso cloud qcow",
            "nyxloom-harness search debian iso cloud qcow --term-match prefix --word-match all",
            "nyxloom-harness search debian iso cloud qcow --client codex --source-root ~/.codex/sessions",
            "nyxloom-harness search debian iso cloud qcow --fast --client codex",
            "nyxloom-harness search debian iso cloud qcow --no-index --client codex",
        ),
    ))
    registry.register(_leaf(
        "nyxloom-harness",
        "show",
        "Show a local indexed session by ID, a file-backed source path, or a last indexed-search handle such as #1.",
        cli.cmd_show,
        arguments=(
            _arg("session", "Session ID, indexed file-backed source path, or last indexed-search result handle", metavar="SESSION|#N"),
        ),
        options=(
            _opt("--json", "Emit the bounded session sheet as JSON", group="OUTPUT", action="store_true"),
        ),
        examples=(
            "nyxloom-harness show '#1'",
            "nyxloom-harness show 019d1f2c-7a8b-7c61-a477-8b1740af1a02 --json",
        ),
    ))
    lossless_options = (
        _opt("--opencode-session", "Select an OpenCode session id", default=None),
        _opt("--format", "Session source format", choices=("claude-code", "codex", "pi", "opencode", "reasonix"), default=None),
        _opt("--since", "Start after this source marker", default=None),
        _opt("--since-file", "Read the last marker from a prior extract", default=None),
        _opt("--until", "Stop at this source marker", default=None),
        _opt("--highlight", "Highlight terminal output", action="store_true"),
        *common_follow,
    )
    registry.register(_leaf("nyxloom-harness", "extract-lossless", """Print recovered source prose and available thinking without selection or windowing. Output remains verbatim; --redact-pattern is not accepted. Pi emits only source-backed text/thinking and stored summaries, never tool calls or bookkeeping as prose.

With --follow, Nyxloom prints a one-shot prefix and then reads only appended payload plus bounded prefix/tail fingerprints for rewrite detection. Unchanged polls read no content; there is no whole-file rescan. Follow-only controls require --follow, and fixed-span controls cannot be combined with it.""", cli.cmd_extract_lossless,
        arguments=(extraction_path,), options=lossless_options, fields={"cmd": "extract-lossless"}, validate=_extract_guard))
    registry.register(_leaf("nyxloom-harness", "extract-debug", "Inspect extraction classification and window decisions.", cli.cmd_extract_debug,
        arguments=(extraction_path,), fields={"cmd": "extract-debug"}, options=(
            _opt("--opencode-session", "Select an OpenCode session id", default=None),
            _opt("--format", "Session source format", choices=("claude-code", "codex", "pi", "opencode", "reasonix"), default=None),
            _opt("--profile", "Extraction profile", choices=("all", "operator-review"), default=None),
            _opt(("--max-checkpoints", "--checkpoints"), "Maximum checkpoints", type=int, default=None),
            _opt(("--answer-length", "--long-threshold"), "Long answer threshold", type=int, default=None),
            _opt("--max-words", "Maximum output words", type=int, default=None),
            _opt("--include-thinking", "Include model thinking", action="store_true"),
            _opt(("--max-compactions", "--max-lifecycle-markers"), "Maximum lifecycle markers", type=int, default=None),
            _opt("--max-time-minutes", "Maximum source time span", type=int, default=None),
            _opt("--epochs", "Select epochs: N, A:B, or all", default=None),
            _opt("--show-api-errors", "Show API error records", action="store_true"),
            _opt("--show-compaction-content", "Show compaction content", action="store_true"),
            _opt("--show-tool-calls", "Show tool call details", action="store_true"),
            _opt("--show-tool-call-intent", "Show tool call intent", action="store_true"),
            _opt("--since", "Start after this source marker", default=None),
            _opt("--since-file", "Read the last marker from a prior extract", default=None),
            _opt("--until", "Stop at this source marker", default=None),
            _opt("--min-gap-records", "Minimum records represented by a gap marker", type=int, default=None),
            _opt("--gap-marker", "Gap marker style", choices=("full", "inline", "inline2", "inline-short", "none"), default=None),
            _opt(("--blank-lines", "--insert-blank-lines"), "Blank lines between extract sections", type=int, default=None),
            _opt("--show-timestamps", "Timestamp placement", choices=("pre", "post", "both", "none"), default=None),
            _opt("--timestamp-format", "Timestamp display format", default=None),
            _opt("--extract-metadata", "Metadata placement", choices=("pre", "post", "both"), default=None),
            _opt("--render-markdown", "Render Markdown", action="store_true"),
            _opt("--highlight", "Highlight terminal output", action="store_true"),
            _opt("--strip-stale-wakeups", "Remove stale wakeup events", action="store_true"),
            _opt("--redact-pattern", "Additional redaction regular expression; repeatable", action="append", default=None),
            _opt("--ledger", "Include source event ledger", action="store_true"),
        ), validate=_extract_guard))
    registry.register(_leaf("nyxloom-harness", "extract-report", "Generate a session cost and timeline report. report-sheet is the default; report-detailed prints a readable row per rendered event; csv is the spreadsheet format. Pi retains recorded usage/cost dimensions and leaves missing values unknown. Its ↳agents rows are aggregates; use extract-usage for per-session family accounting. --detailed remains an alias for --type csv.", cli.cmd_extract_report,
        arguments=(extraction_path,), fields={"cmd": "extract-report"}, options=(
            _opt("--opencode-session", "Select an OpenCode session id", default=None),
            _opt("--format", "Session source format", choices=("claude-code", "codex", "pi", "opencode"), default=None),
            _opt("--type", "Report format", dest="report_type", choices=("report-sheet", "report-detailed", "csv"), default=None),
            _opt("--detailed", "Include detailed report fields", action="store_true"),
            _opt("--json", "Emit structured JSON output", action="store_true"),
        ), validate=_extract_report_guard))
    registry.register(_leaf("nyxloom-harness", "extract-usage", "Report content-free token usage, context growth, compactions, and model/day totals for a session family. Linked run logs can be Claude transcripts, Pi streams, Codex rollouts, or codex exec --json; --runs-dir resolves linked names from an alternate directory by filename and ignores unrelated files. OpenCode run streams are partial unsupported sources.", cli.cmd_extract_usage,
        arguments=(extraction_path,), fields={"cmd": "extract-usage"}, options=(
            _opt("--opencode-session", "Select an OpenCode session id", default=None),
            _opt("--format", "Session source format", choices=("claude-code", "codex", "pi", "opencode"), default=None),
            _opt("--runs-dir", "Resolve linked run-log names from this directory; ignore unrelated files", metavar="DIR", type=_nonempty_path, default=None),
            _opt("--every", "Sample the parent context curve every N assistant calls", type=_positive_int, default=DEFAULT_USAGE_REPORT_EVERY),
            _opt("--json", "Emit structured JSON output", action="store_true"),
        )))
    registry.register(_leaf("nyxloom-harness", "extract-sessions", "Discover sessions and available lineage; Pi can list session files from a store or match a project's recorded cwd, but its results are flat because it records no parent/child agent relationships.", cli.cmd_extract_sessions,
        arguments=(_arg("path", "Harness name or session path", metavar="TOOL_OR_SESSIONS_PATH"),), fields={"cmd": "extract-sessions"}, options=(
            _opt("--format", "Session source format", choices=("claude-code", "codex", "pi", "opencode"), default=None),
            _opt("--recurse", "Recurse into nested session folders; an omitted value means true", nargs="?", const="true", choices=("true", "false"), default="true"),
            _opt("--json", "Emit structured JSON output", action="store_true"),
        )))
    return registry.build()


def _ctl_project_group() -> VerbSpec:
    return _group("nyxloomctl", "project", "Manage the host project registry.", (
        _leaf("nyxloomctl", "add", "Register a project with the local host.", cli.cmd_project_add,
              arguments=(_arg("id", "Short registry id", metavar="PROJECT_ID"), _arg("root", "Project root", metavar="PROJECT_ROOT")),
              fields={"project_cmd": "add"}, bootstrap=True, mutating=True),
        _leaf("nyxloomctl", "list", "List locally registered projects.", cli.cmd_project_list,
              fields={"project_cmd": "list"}, bootstrap=True),
    ))


def _ctl_group(name: str, description: str, children: Sequence[VerbSpec]) -> VerbSpec:
    return _group("nyxloomctl", name, description, children)


def operator_cli():
    """Build the local host-control and operator CLI."""
    registry = _registry(
        "nyxloomctl",
        "Local Nyxloom host administration and operator workflows. No HTTP client is used.",
        getting_started=("nyxloomctl doctor", "nyxloomctl status", "nyxloomctl project list"),
    )
    registry.register(_ctl_project_group())
    registry.register(_leaf("nyxloomctl", "lint", "Lint handoffs for all host-registered projects.", cli.cmd_lint_registered,
                            bootstrap=True, examples=("nyxloomctl lint",)))
    registry.register(_leaf("nyxloomctl", "doctor", "Check registered project and host health.", cli.cmd_doctor,
        bootstrap=True, validate=_doctor_guard, options=(
            _opt("--project-id", "Registered project id", metavar="PROJECT_ID", default=None),
            _opt("--rebuild", "Show state replay differences", action="store_true"),
            _opt("--write", "Write replayed state files", action="store_true"),
            _opt("--liveness", "Run the fast service liveness checks", action="store_true"),
        )))
    registry.register(_leaf("nyxloomctl", "status", "Show current task states for registered projects.", cli.cmd_status,
        bootstrap=True, options=(_opt("--project-id", "Registered project id", metavar="PROJECT_ID", default=None),)))
    registry.register(_leaf("nyxloomctl", "resync", "Compare recorded task state with project and Git evidence.", cli.cmd_resync,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"),), bootstrap=True,
        validate=_resync_guard, mutating=True, options=(
            _opt("--apply", "Apply high-confidence state transitions", action="store_true"),
            _opt("--apply-content-merges", "Also apply lower-confidence content-merge evidence", action="store_true"),
        )))
    registry.register(_leaf("nyxloomctl", "render", "Regenerate the host dashboard files.", cli.cmd_render, bootstrap=True, mutating=True))
    registry.register(_leaf("nyxloomctl", "migrate-store", "Migrate a project's event store to SQLite.", cli.cmd_migrate_store,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"),), bootstrap=True, mutating=True))
    registry.register(_leaf("nyxloomctl", "daemon", "Run the daemon in the foreground.", cli.cmd_daemon,
        bootstrap=False, mutating=True, expensive=True))
    registry.register(_ctl_group("auth", "Manage local HTTP operator credentials.", (
        _leaf("nyxloomctl", "show", "Show the current operator identity and credential.", cli.cmd_auth,
              fields={"auth_cmd": "show"}, bootstrap=True),
        _leaf("nyxloomctl", "bootstrap", "Create the initial local operator credential.", cli.cmd_auth,
              fields={"auth_cmd": "bootstrap"}, bootstrap=True, mutating=True,
              options=(_opt("--operator", "Operator id", default=None),)),
        _leaf("nyxloomctl", "rotate", "Rotate the local operator credential.", cli.cmd_auth,
              fields={"auth_cmd": "rotate"}, bootstrap=True, mutating=True,
              options=(_opt("--operator", "Operator id", default=None), _opt("--force", "Recover a rejected credential store", action="store_true"))),
    )))
    registry.register(_leaf("nyxloomctl", "tick", "Run one daemon work pass.", cli.cmd_tick,
        bootstrap=True, mutating=True, options=(_opt("--project-id", "Restrict work to a registered project", default=None),)))
    registry.register(_leaf("nyxloomctl", "decide", "Record an explicit decision response.", cli.cmd_decide,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"), _arg("decision_id", "Decision id", metavar="DECISION_ID")),
        options=(_opt("--choose", "Chosen decision", required=True), _opt("--note", "Optional decision note", default=None)), bootstrap=True, mutating=True))
    registry.register(_leaf("nyxloomctl", "discuss", "Show the command to discuss a pending decision.", cli.cmd_discuss,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"), _arg("decision_id", "Decision id", metavar="DECISION_ID")), bootstrap=True))
    registry.register(_leaf("nyxloomctl", "intake", "Advance one local project intake conversation.", cli.cmd_intake,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"), _arg("intake_id", "Intake conversation id", metavar="INTAKE_ID"), _arg("message", "Message to the intake agent")), bootstrap=True, mutating=True, expensive=True))
    registry.register(_ctl_group("intake-bridge", "Poll the configured intake bridge once.", (
        _leaf("nyxloomctl", "poll", "Poll one bridge batch and process at most one intake turn.", cli.cmd_intake_bridge_poll,
              arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"),),
              options=(_opt("--transport", "Bridge transport", choices=("mmctl", "rest"), default=None),),
              bootstrap=True, mutating=True, expensive=True),
    )))
    registry.register(_leaf("nyxloomctl", "reject", "Return a merge-ready task to rework.", cli.cmd_reject,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"), _arg("task", "Task id", metavar="TASK_ID")),
        options=(_opt("--note", "Optional rejection note", default=None),), bootstrap=True, mutating=True))
    registry.register(_leaf("nyxloomctl", "merge", "Record a manually completed merge.", cli.cmd_merge,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"), _arg("task", "Task id", metavar="TASK_ID")),
        options=(_opt("--commit", "Merge commit SHA", default=None), _opt("--force", "Override the pre-merge gate refusal", action="store_true")),
        bootstrap=True, mutating=True))
    registry.register(_leaf("nyxloomctl", "pause", "Pause a project or a task.", cli.cmd_pause,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"), _arg("task", "Task id; omit for project pause", metavar="TASK_ID", nargs="?")), bootstrap=True, mutating=True))
    registry.register(_leaf("nyxloomctl", "resume", "Resume a paused project or task.", cli.cmd_resume,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"), _arg("task", "Task id; omit for project resume", metavar="TASK_ID", nargs="?")),
        options=(_opt("--force", "Resume despite a failed or drifting project scan", action="store_true"),), bootstrap=True, mutating=True))
    registry.register(_leaf("nyxloomctl", "leases", "Show host mutex lease holders.", cli.cmd_leases, bootstrap=True))
    registry.register(_leaf("nyxloomctl", "digest", "Show project notifications after an optional cursor.", cli.cmd_digest,
        arguments=(_arg("project_id", "Registered project id", metavar="PROJECT_ID"),),
        options=(_opt("--since", "Only notifications after this sequence", metavar="SEQ", type=int, default=None),), bootstrap=True))
    registry.register(_leaf("nyxloomctl", "events", "Dump or follow a registered project's event stream.", cli.cmd_events,
        arguments=(_arg("project_id", "Project id or event-store key", metavar="PROJECT_ID"),), bootstrap=True,
        options=(_opt("--since", "Only events after this sequence", metavar="SEQ", type=int, default=None),
                _opt("--type", "Filter by event type", metavar="EVENT_TYPE", default=None),
                _opt("--tail", "Follow appended events", action="store_true"),
                _opt("--json", "Explicit JSONL output", action="store_true"))))
    registry.register(_ctl_group("free-models", "Discover and refresh free model routing data.", (
        _leaf("nyxloomctl", "list", "Discover free models across enabled sources.", cli.cmd_free_models_list,
              fields={"free_models_cmd": "list"}, bootstrap=True, expensive=True,
              options=(_opt("--source", "Restrict discovery to one source", default=None),)),
        _leaf("nyxloomctl", "refresh", "Refresh the managed free model routes block.", cli.cmd_free_models_refresh,
              fields={"free_models_cmd": "refresh"}, bootstrap=True, mutating=True, expensive=True,
              options=(_opt("--source", "Restrict discovery to one source", default=None), _opt("--dry-run", "Compute changes without writing", action="store_true"))),
    )))
    registry.register(_ctl_group("capability-map", "Refresh the local model capability catalog.", (
        _leaf("nyxloomctl", "refresh", "Rebuild the capability catalog from benchmark sources.", cli.cmd_capability_map_refresh,
              fields={"capability_map_cmd": "refresh"}, bootstrap=True, mutating=True, expensive=True,
              validate=_capability_refresh_guard,
              options=(_opt("--dry-run", "Compute without writing", action="store_true"),
                       _opt("--emit-findings", "Record crossover findings under a registered project", metavar="PROJECT_ID", default=None))),
    )))
    registry.register(_ctl_group("route", "Validate configured routes and provider reachability.", (
        _leaf("nyxloomctl", "doctor", "Validate routes and optionally probe providers.", cli.cmd_route_doctor,
              fields={"route_cmd": "doctor"}, bootstrap=True, expensive=True,
              options=(_opt("--no-probe", "Validate schema only; do not contact providers", action="store_true"),)),
    )))
    registry.register(_ctl_group("finding", "Record or list host findings.", (
        _leaf("nyxloomctl", "record", "Record a finding for a registered project.", cli.cmd_finding_record,
              fields={"finding_cmd": "record"}, bootstrap=True, mutating=True,
              options=(_opt("--project-id", "Registered project id", required=True),
                       _opt("--kind", "Finding kind", choices=tuple(findings.FINDING_KINDS), required=True),
                       _opt("--title", "One-line finding title", required=True), _opt("--body", "Finding body", default=""),
                       _opt("--field", "Typed field KEY=VALUE; repeatable", type=_finding_field,
                            action="append", default=[]),
                       _opt("--task-id", "Associated task id", default=None),
                       _opt("--severity", "Severity label", choices=findings.SEVERITIES, default="info"))),
        _leaf("nyxloomctl", "list", "List recorded findings.", cli.cmd_finding_list,
              fields={"finding_cmd": "list"}, bootstrap=True,
              options=(_opt("--project-id", "Project key or id", default=None),
                       _opt("--kind", "Finding kind", choices=tuple(findings.FINDING_KINDS), default=None))),
    )))
    return registry.build()
