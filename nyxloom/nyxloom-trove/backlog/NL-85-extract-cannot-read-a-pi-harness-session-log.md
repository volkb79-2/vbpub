---
kind: backlog-entry
schema_version: 1
id: NL-85
title: '`nyxloom extract` cannot read a pi harness session log; --format has no pi
  reader'
status: fixed
type: feature
severity: medium
component: session-extract
provenance: vbpub-rollback, 2026-12-05, while reading back the AGC-6 interview from
  a pi-launched session
filed_date: '2026-12-05'
closed_date: '2026-12-09'
closed_reason: Pi is now registered for auto-detected and explicit extract, lossless,
  report, and session-list use; the adapter handles stored sessions and Pi JSON run
  streams, and the CLI supports its readback presets. The 2026-12-09 work adds grammar
  freshness and adapter coverage.
---

## Observed mechanism and reproduction

Measured 2026-12-05 on nyxloom 0.13.0, pi 1.8.0. Every `vbpub-*` pi sub-controller run by
`scripts/controller/pi-ctl-launch.sh` writes its session log to
`${PI_CODING_AGENT_DIR}/sessions/--<cwd-slug>--/<ts>_<uuid>.jsonl` (e.g.
`~/.pi-codex-github2/sessions/--workspaces-vbpub--/2026-12-05T09-45-57-074Z_01a24598-….jsonl`).
The log is pi's own `type: session|model_change|thinking|…` JSONL, keyed by provider/model.

`nyxloom-harness extract --format {claude-code,codex,codex-exec,opencode,reasonix}` offers **no
`pi` reader**. Detection on a real pi log fails outright:

```
$ nyxloom-harness extract --profile operator-review /home/vscode/.pi/agent/sessions/--workspaces-vbpub--/2026-12-05T04-20-33-724Z_01a2446e-….jsonl
error: could not detect a session-log format for …/2026-12-05T04-20-33-724Z_….jsonl; pass --format explicitly (one of: claude-code, codex, codex-exec, opencode, reasonix)
```

The same tool reads a Claude Code transcript correctly (`--format claude-code --preset watch` on
`~/.claude/projects/<project>/<sessionId>.jsonl` produced 2,354 lines and the full AGC-6 interview
for this filing), so the gap is specifically the **pi harness format**.

## Why it matters

- The operator's stated use case is to read back a pi-launched controller's interview and the
  surrounding assistant replies efficiently. Today that requires hand-grepping the raw pi JSONL.
- `agctl` DESGN rev-5 (AGC-6) promises "one parser per harness" and Pi as its **first** adapter;
  a session-extract reader for pi is the same surface, and the controller's `finalize --from-log`
  / `successor-brief` path (`nyxloom extract --successor-brief`) cannot run on a pi session at all.
- pi is now the recommended implementer/reviewer harness, so this is the common case, not an edge.

## Wanted

A `pi` (and, since they share the agent-dir layout, `pi-openai-codex` / `pi-openai-compatible`)
reader: format detection for pi's session schema, message/thinking/tool-call projection consistent
with the claude-code reader, and `--preset watch|successor|review` support, so a pi session reads
back with the same fidelity as a Claude Code one. Distinct from NL-77/NL-78 (pi adapter bugs in an
older tree) — those presuppose a reader; here the reader is absent from the shipped CLI.

See also NL-84 (the same recovery use case, for a Claude Code transcript).
