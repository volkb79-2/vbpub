# REPORT — `jsonl-metrics.py orient-pi` (2026-12-04)

Package: `orient` a `pi --mode json` run stream, so a pi implementer's orientation
cost (calls, tokens, files read before the first file mutation) is measurable by
the estate's own tool instead of derived by hand.

## Revalidation: current code on the real chain runs

Command that produces the left-hand columns (run from `nyxloom/`, offline,
stdlib only):

```
R=/workspaces/vbpub/artifacts/release-program-20261027/codex/runs
python3 tools/jsonl-metrics.py orient-pi $R/<run>.jsonl
```

The following measurements were produced after quote-aware redirect parsing
and punctuation-aware Bash command splitting were added. `boundary` names the
first recognized mutation; the hand-derived counts below predate that boundary
rule and are not directly comparable.

| run | boundary kind and target | calls | tokens | record/path status |
|---|---|---:|---:|---|
| `cmru-agewindow-20261204` | `edit` — `/workspaces/vbpub/.worktrees/cmru-versions-agewindow/cmru/src/cmru/version_registry.py` | 60 | 60,110 | records and paths complete |
| `cmru-agewindow-20261204-y1` | `bash_write` — `tests/test_versions.py` | 9 | 17,746 | records complete; one unclassified path |
| `cmru-agewindow-20261204-y2` | `edit` — `/workspaces/vbpub/.worktrees/cmru-versions-agewindow/cmru/src/cmru/versions.py` | 32 | 39,012 | records complete; one unclassified path |

All three streams were remeasured on 2026-12-11 with the committed metrics
implementation at `df9bc2ab614d550e627781169e6beaa317236160` (superseded by the
correction below, which includes the wildcard-boundary fix). The exact
`orient-pi --json` summaries matched the table above: the first stream has
complete records and paths; y1 and y2 each have complete records and one named
unclassified path. This binds the values to a source revision rather than only
to the date of the archived transcripts.

These are direct `orient-pi --json` measurements of the three archived run
streams. All have schema version 3, zero malformed records, zero unknown record
types, and no unpaired or orphan tool calls. The incomplete y1/y2 status comes
from one transcript path outside the recognized repository roots in each run;
the record measurement itself is complete.

The older hand counts are recorded in
`.controller-state/PROGRAM-2026-11-24/DECISIONS-versions-age-window-2026-12-04.md`
("Baseline measured today…"). Those counts were gathered before Bash-mediated
  write boundaries were part of the metric. The earlier y1 row was itself wrong:
  it missed a `perl -i` inside a `for …; do` loop and treated a later redirect to
  `/tmp/msg1.txt` as the first write. The punctuation-aware parser moves the
  boundary to call #9 and supersedes that 12-call row. The y2 33-versus-32
  difference remains the historical boundary-count convention: `orient-pi` uses
  the 0-based index of the first edit, so that edit is excluded.

Per-tool split (the line only the pi engine can print — a pi implementer's
orientation cost is essentially bash):

| run | bash | read | files touched |
|---|---|---|---|
| run 1 | 60 calls, ~60,110 tok | — | 23 distinct |
| y1 | 9 calls, ~17,746 tok | — | 2 distinct |
| y2 | 31 calls, ~38,566 tok | 1 call, ~445 tok | 12 distinct |

Per-file and per-tool token figures floor each character count divided by four
separately, so their displayed sums can differ by one token from the run total.

Captured stdout excerpts from the same three `orient-pi` invocations (the
per-file detail is omitted here; the table above reports its count):

```text
cmru-agewindow-20261204: orientation ends at call #60 (first edit/write -> /workspaces/vbpub/.worktrees/cmru-versions-agewindow/cmru/src/cmru/version_registry.py); 60 tool calls before it, 23 distinct files/paths, ~60,110 tokens read (chars/4 estimate)
  mutating bash: 6 calls (first at #64)
  Bash boundary scan is heuristic; unrecognized commands may also write files
  Pi record measurement: complete (schema version 3)
  Path report: 0 unclassified file path(s) reported
  tool split: bash 60 calls ~60,110 tok
cmru-agewindow-20261204-y1: orientation ends at call #9 (first recognized Bash-mediated write -> tests/test_versions.py); 9 tool calls before it, 2 distinct files/paths, ~17,746 tokens read (chars/4 estimate)
  mutating bash: 30 calls (first at #9)
  Bash boundary scan is heuristic; unrecognized commands may also write files
  Pi record measurement: complete (schema version 3)
  Path report: 1 unclassified file path(s) reported
  unclassified file paths from 1 calls:
    /workspaces/vbpub/artifacts/release-program-20261027/codex/runs/cmru-agewindow-20261204.prime.md
  tool split: bash 9 calls ~17,746 tok
cmru-agewindow-20261204-y2: orientation ends at call #32 (first edit/write -> /workspaces/vbpub/.worktrees/cmru-versions-agewindow/cmru/src/cmru/versions.py); 32 tool calls before it, 12 distinct files/paths, ~39,012 tokens read (chars/4 estimate)
  mutating bash: 20 calls (first at #43)
  Bash boundary scan is heuristic; unrecognized commands may also write files
  Pi record measurement: complete (schema version 3)
  Path report: 1 unclassified file path(s) reported
  unclassified file paths from 1 calls:
    /workspaces/vbpub/artifacts/release-program-20261027/codex/runs/cmru-agewindow-20261204-y1.prime.md
  tool split: bash 31 calls ~38,566 tok | read 1 calls ~445 tok
```

## First-implementation gate history (superseded)

```
cd /workspaces/vbpub && CONTROLLER_REMOTE_GATE_HOSTS="v1001 r1002" \
  scripts/controller/remote-gate.sh r1002 nyxloom tester-unified <sha>
```

| purpose | sha | run id | verdict |
|---|---|---|---|
| red first (tests only) | `124dd396558834f4e15908db3e31d6d2f4c38ce4` | `rgw-tester-unified-20261204T074614-r1002` | FAIL — `R0: FAIL (first failing test: test_boundary_is_the_first_edit_and_only_pre_edit_calls_count)` |
| implementation | `d4548636e82328e1441e9071b3418a8c46712431` | `rgw-tester-unified-20261204T075953-r1002` | FAIL (same named test — see below) |
| first green | `32f7158a7f1e6e4d556c17954f88988b7173aed1` | `rgw-tester-unified-20261204T080414-r1002` | PASS — `run-gate.commit=32f7158a7f1e6e4d556c17954f88988b7173aed1` |
| red second (self-review witnesses only) | `6a2ea04feee16b7ca424f9272a6419b2a94d7fcf` | `rgw-tester-unified-20261204T082308-r1002` | FAIL — `R0: FAIL (first failing test: test_a_claude_transcript_quoting_pi_event_names_stays_claude)`, `assert not True` on `is_pi_stream` |
| **landed code head** | `2ff5b4aed75063e8493b9b3fdeb765d1827a7a8f` | `rgw-tester-unified-20261204T082724-r1002` | **PASS** — `run-gate.commit=2ff5b4aed75063e8493b9b3fdeb765d1827a7a8f`, `exit_code 0` |
| **HEAD (all three items)** | `bcb84e6f61267d18e97815a3c627191e4f2cb874` | `rgw-tester-unified-20261204T083152-r1002` | **PASS** — `run-gate.commit=bcb84e6f61267d18e97815a3c627191e4f2cb874`, `exit_code 0` |
| report-only commit after it | `753950f28b88b5cb34a0417d9e8ef9d7e1a60802` | `rgw-tester-unified-20261204T083539-r1002` | **PASS** — `run-gate.commit=753950f28b88b5cb34a0417d9e8ef9d7e1a60802`, `exit_code 0` |
| head B (`--help` fix, find. 10) | `09b3623c539a5e72ba2f9ac2fd4749ad592ec2ef` | `rgw-tester-unified-20261204T084401-r1002` | **PASS** — `run-gate.commit=09b3623c539a5e72ba2f9ac2fd4749ad592ec2ef`, `exit_code 0` |

At the time of this 2026-12-04 report update, the diff after **code head B**
`09b3623c5` contained only `docs/AGENT-INFRA-FACTS.md` and this report. That
statement described that historical chain only. The 2026-12-10 follow-up
commits changed code and tests, so those earlier gate results do not establish
the current tool's coverage; the revalidation rows below are the relevant
evidence.

Every run printed its binding line, e.g.

```
commit:   run-gate.commit=124dd396558834f4e15908db3e31d6d2f4c38ce4  (checkout verified on host: 1 line(s))
```

At the first implementation head, the lane ran
`pytest tests -n auto -q -rs --cov=src/nyxloom --cov-branch
--cov-report=json:coverage.json`; it did not judge `tools/jsonl-metrics.py`.
The 2026-12-10 lane adds that exact-file source root, as recorded with the
current gate evidence below.

### What the red run actually proves, honestly

The first red run (`124dd3965588`) failed with
`R0: FAIL (first failing test: test_boundary_is_the_first_edit_and_only_pre_edit_calls_count)`,
and so did the implementation run — the tests declared `monkeypatch`/`capsys`
inside their bodies but not in their signatures, so every CLI-driving witness
raised NameError before any assertion. That commit (`32f7158a7f1e`, green) fixed
only the fixtures.

The honest red evidence is therefore a re-run against the pre-pi code, which I
did locally by importing the `HEAD~2` tool and the `HEAD~2` test file and calling
each witness: all eight red, none passing, and for the right reasons —
`AttributeError: module 'oldmetrics' has no attribute 'compute_orientation_pi'`
(six of them), `SystemExit: 2` for the `orient-pi` alias on old argparse. Two
additional witnesses (`test_paths_relative_to_the_stream_cwd_are_classified`,
added with the cwd fix) red the same way. I also checked the two mistakes the
brief names as traps against the live module: counting `tool_execution_update`
partials turns a 2-call/300-char fixture into 3/500, and a single-pass engine
(which costs a call where it sees its start, before its result is read) reports
**0 chars** — exactly what all three real runs reported before the two-pass fix.

## Self-review (before DONE), findings fixed

Read `git diff 248be3e13..HEAD` whole. What it turned up:

1. **Forward-reference costing (product bug, found by running it).** First
   implementation costed a call where it saw its `tool_execution_start`; every
   real stream reported `~0 tokens`. Fixed with the two-pass read (ENDPs first,
   measured and discarded, then calls). This is the single most important line in
   the tool's docstring now.
2. **Absolute paths under the run's own cwd classified as nothing.** The chains
   run in `.worktrees/cmru-versions-agewindow`; `REPO_ROOT_PREFIXES` knows
   `/workspaces/dstdns/` only, so `cat /abs/worktree/x.py` produced no file. Fixed
   by taking the stream's own `session.cwd` as a path prefix
   (`_pi_stream_prefixes`).
3. **cwd-relative paths outside `REPO_TOP_DIRS` classified as nothing** — `cmru/`
   is not in that estate list, so run 1 and y1 originally read 0 files and all
   three reported ~0 distinct paths. The current Pi engine resolves these via
   `_pi_bash_paths` against the stream's `session.cwd`. An earlier generic
   `extract_bash_paths` cwd-acceptance helper was removed as unused; Pi path
   handling stays in its dedicated resolver.
4. **Wording/consistency nits.** `range`→`slice` vocabulary aligned to `orient`;
   `grep|find|ls` contribute cost and a tool-split row but no `per_file` entry,
   matching `compute_orientation`'s Grep/Glob rule; bash events carry
   `Bash:sed`/`Bash:cat` subtool names as the Claude engine prints them; a stray
   blank line inside a signature and a stale comment removed; an unused
   `PI_PARTIAL_TYPES` constant removed (the partials are excluded by the exact-type
   filter, which is the stronger check).
5. **Two witnesses were not witnesses** (`HEAD~2` run proved it): the Claude
   path test passed on pre-pi code, and the auto-detect test relied on an
   AttributeError for its redness. Both now assert `is_pi_stream` and the
   respective engine's own numbers before any output claim.
6. **`--handoff` on a pi stream** was only reachable through the alias; it is now
   covered by a witness that shows one in-scope and one out-of-scope read and
   one declared-but-never-read path.

7. **Auto-detect sniffed the words of a line, not its record type** (successor's
   review of `f4405cf51`). `"tool_execution_start" in line` routed a Claude
   transcript that merely QUOTES those event names — a controller session
   discussing this tool — to the pi engine, which finds no `tool_use` block in the
   Claude shape and reports 0 calls / 0 tokens: an indeterminate routing reported
   as "nothing there", for a fully populated session. Detection now reads only the
   parsed record's `type`; `--help` and CHANGES.md say "record type". Witness: a
   Claude fixture whose first user turn quotes both event names must still yield
   the Claude numbers, while the pi engine would count 0 (`6a2ea04fe` red →
   `2ff5b4aed` green).
8. **A shared bash result was costed once per file it named.** `cat a b` returns
   ONE result covering both files, and the per-file table charged its whole length
   to each — the per-file column doubled. The call's characters now go to the first
   file the command names, the segment's other files are listed at 0 chars, and the
   run total is untouched (it comes from the per-call `tool_split`). Witness pins
   both. Acceptance numbers are byte-identical before and after: this column is not
   part of the boundary/token figures.
9. **Two assertions could not fail.** The no-mutation witness asserted only "no
   file mutation" (true of a tool that never totals anything) and the `--handoff`
   witness passed even with the diff section absent. Both now assert figures and
   the diff section's own lines.

10. **`orient --help` printed no auto-detection text** (caught while verifying
   the docs claim). `sub.add_parser(..., help=...)` feeds only the parent
   command's LIST; a subcommand's `--help` prints `description`, and neither
   `orient` nor `orient-pi` had one. Both now do, and the witness asserts it from
   `--help` (red on `cb6a1e484`, green on `09b3623c5`). The witness flattens
   argparse's wrapping because a 4-space paragraph splits `AUTO-DETECTS` across
   two lines — an assertion on the layout instead of the text would go green on a
   mangled sentence.

Consciously left alone:

- The `else:` branch naming a non-path tool (a pi extension tool) is not
  exercised by a witness: pi's own tool set in these streams is
  bash/read/edit/write only, and inventing a fixture for a shape that does not
  occur would be a test that cannot fail for a real reason.
- `PI_RESULT_TOOLS` includes `grep|find|ls` though no measured stream used them
  pre-edit; they are cheap and named by the brief.
- `REPO_TOP_DIRS` itself is untouched — extending that estate list changes the
  CLAUDE engine's classification, which this package does not own.

## Docs

- `nyxloom/CHANGES.md` `[Unreleased]` `### Added`: one entry for the pi engine,
  auto-detection, the alias, partial-snapshot rule, and `--handoff`/`--json`
  reuse. The original implementation did not move R1; the current lane now
  declares `tools/jsonl-metrics.py` as an exact-file source root.
- `tools/jsonl-metrics.py`: module docstring gains the pi run-stream schema and
  the `orient` line. The `--help` text states the auto-detection and how to force
  the pi engine: `sub.add_parser(help=...)` only feeds the parent command's LIST,
  so the *subcommand's* `--help` needed a `description` (finding 10); it now has
  one, and a witness asserts it from `--help` itself.
- **`docs/AGENT-INFRA-FACTS.md` §4 gained one bullet** (commit `e24c5c264`, a
  repo-root file and not lane-judged): the orientation cost is measurable with
  `python3 nyxloom/tools/jsonl-metrics.py orient <run.jsonl>`; the pi engine costs
  `tool_execution_end` results and ignores `tool_execution_update` partials;
  `orient-pi` forces the engine. At that first implementation head, the lane
  covered only `src/nyxloom`; the current lane also judges
  `tools/jsonl-metrics.py` as an exact-file source root.
- **The brief's quoted premise did not exist and nothing was "corrected".**
  `.controller-state/PROGRAM-2026-11-24/DECISIONS-versions-age-window-2026-12-04.md:336`
  carries the "no pi-aware orientation metric" sentence; `docs/AGENT-INFRA-FACTS.md`
  did not, and still does not claim it. The controller confirmed this (amendment,
  08:14Z) and directed option (b), the added bullet above. So the file now says
  where the metric IS, and no sentence about a missing metric was invented.

## Open questions, settled

- **y2: hand 33 calls vs tool 32.** Settled: the tool is right. The first `edit`
  is call index 32 and does not count as orientation — the same convention `orient`
  has always used for Claude — while the hand count folded the boundary edit into
  its total. Tokens agree because both sides attribute the same result lengths to
  the same pre-boundary calls. No tool change; this report states the convention.
- **The `docs/AGENT-INFRA-FACTS.md` premise.** Settled by the controller
  (amendment 08:14Z): that sentence was controller prose, never committed text, so
  nothing was removed; option (b) added the bullet above.

## Outcome

SUPERSEDED by the follow-up review. The table above records the first
implementation's historical gate runs, but their R1 PASS did not measure
`tools/jsonl-metrics.py`: the lane covered only `src/nyxloom`. The reported
12-witness count was also stale (the test file had 13 functions at that head),
and the claim that no later code changed was false. Those results remain as
history and are not acceptance evidence for the current tool.

## Revalidation status — 2026-12-10

The Volker reviews of the Bash boundary detector returned FIX-FIRST twice. The
first found that quoted `>` text in an `awk` or `grep` read pattern could be
mistaken for a redirect. The follow-up moved both public redirect consumers to
one quote-aware scanner. The second review found the scanner was still missing
looped writers and semicolon chains; the shared lexer now splits punctuation,
unwraps common shell wrappers and control words, and follows nested `bash -c`
and `find -exec` commands. Redirect scanning also descends into their nested
`-c` script text, including unspaced operators; witnesses cover nested shell
redirects, quoted and malformed operators, looped `perl -i`, `sed` chains,
wrapper commands, and gate detection. The remeasured y1 stream now stops at its
first recognized write to `tests/test_versions.py` at call #9. Unmatched shell
punctuation is trimmed from parsed paths; this fixes the known false suffix
without claiming the archived runs' distinct-path counts changed. Redirect
targets and tokenized command segments are each computed once per mutation scan
and reused by the ordinary write extractor. Keeping those two purpose-specific
scans avoids coupling quote-aware redirect parsing to command semantics; a
single recursive walker would reduce the number of scanners, but would combine
two distinct parsing rules that currently have separate behavioral witnesses.

Previous registered gate on code head `26aba68f671b1335a2401700fc6d73d0d91a5eea`
(before the second Volker review) passed:

| run id | result | R1 scope |
|---|---|---|
| `rgw-tester-unified-20261210T142635-v1001` | PASS — R0 and R1 | 3,190/3,190 changed executable lines; 880/880 branches |

The gate resolved its merge base to `591d94871790196649da1a29bb8a28a947ded09a`
on `v1001` and judged `src` plus the exact-file source root
`tools/jsonl-metrics.py`. That result is superseded by the re-review below.

Prior tester-unified gate for the quote-aware redirect scanner, command lexer,
and wrapper handling (superseded by the status and anomaly follow-ups below):

| sha | run id | result | coverage |
|---|---|---|---|
| `5e862509a5532ad3bb304b3d026f77a1ee63a633` | `rgw-tester-unified-20261210T150928-v1001` | R0 PASS; R1 FAIL `UNCOVERED_LINES` | 3,269/3,282 lines; 923/938 branches |
| `10015e1bb13a575285d5f85a4f3c587fb6b9190e` | `rgw-tester-unified-20261210T151437-v1001` | R0 PASS; R1 FAIL `UNCOVERED_BRANCHES` | 3,282/3,282 lines; 937/938 branches |
| `c3fecb7fb0f2ec0129385394c4b67695c3058f6f` | `rgw-tester-unified-20261210T151814-v1001` | R0 PASS; R1 PASS | 3,282/3,282 lines; 938/938 branches |

Each run was bound to its listed commit on `v1001` and resolved the same
`591d94871790196649da1a29bb8a28a947ded09a` merge base. The last run judged 10
files, including the exact-file source root `tools/jsonl-metrics.py`; no lines
or branches were missing, excluded, or unclassified. Later follow-ups split
record completeness from path classification, flag unmeasured result shapes and
duplicate starts, and classify cwd-relative bare filenames. Their gate evidence
follows.

| sha | run id | result | coverage |
|---|---|---|---|
| `63baf7e9cd016cdf0d95da1be83dd101f97439a3` | `rgw-tester-unified-20261210T153423-v1001` | R0 PASS; R1 PASS | 3,326/3,326 lines; 960/960 branches |

This run resolved base `591d94871790196649da1a29bb8a28a947ded09a` and judged
10 files, including the exact-file source root `tools/jsonl-metrics.py`. No
lines or branches were missing, excluded, or unclassified.

The nested-script depth cap and `find -exec` target rendering were added after
that gate. The first gate after those changes exposed two uncovered branches;
the test-only follow-up covered both, and the final run judged this exact head:

| sha | run id | result | coverage |
|---|---|---|---|
| `80d4c04a49f98376f0d049cee3ea0568a156be1d` | `rgw-tester-unified-20261210T160537-v1001` | R0 PASS; R1 FAIL `UNCOVERED_LINES` | 3,366/3,368 lines; 979/982 branches |
| `676a0875075e8d9903e8a1509676380f45d3db34` | `rgw-tester-unified-20261210T161014-v1001` | R0 PASS; R1 PASS | 3,368/3,368 lines; 982/982 branches |

Both runs resolved merge base `591d94871790196649da1a29bb8a28a947ded09a`.
The final verdict has no missing, excluded, or unclassified lines or branches.

Review follow-up on scan reuse and status wording:

| sha | run id | result | coverage |
|---|---|---|---|
| `5c01b4d5f8d3743b2b54c53bde42dcc9d3836c73` | `rgw-tester-unified-20261210T165145-v1001` | R0 PASS; R1 FAIL `UNCOVERED_LINES` | 3,374/3,380 lines; 976/978 branches |
| `b4105d5ff9145e6a505ca3a151d7a2299aebc06a` | `rgw-tester-unified-20261210T165638-v1001` | R0 FAIL `COMMAND_FAILED` (`test_extract_bash_writes_uses_shared_scans`); R1 PASS | 3,380/3,380 lines; 978/978 branches |
| `bb19f28bfcd4178e9ee8e685cdbeef54d5da8131` | `rgw-tester-unified-20261210T170013-v1001` | R0 PASS; R1 PASS | 3,380/3,380 lines; 978/978 branches |

All three runs resolved the same merge base above. The failed R1 witness was
added after the first row; the second row's command failure was a fixture using
an extensionless path, which the ordinary extractor intentionally filters.
The final green run judged the scan reuse and boundary cap at `bb19f28bf` with
no missing, excluded, or unclassified lines or branches.
## What only a real host / VM can prove

- That the gate image's Python reads a 90k-line stream in acceptable time on a
  loaded host (the lane proves correctness, not throughput).
- Nothing VM-level: this tool is offline, stdlib-only and touches no VM, host
  signal, docker or network path. The devcontainer ran it read-only over the
  controller's existing artifacts.
- That a pi run in a **fresh** worktree with a `session.cwd` outside
  `/workspaces/vbpub` classifies paths correctly (the fixture proves the
  mechanism on a synthetic cwd; only a real external checkout proves the
  estate's prefixes do not shadow it).

## Review follow-up and integrated acceptance — 2026-12-11

The read-only Pi Open Design Volker review `nyx-metrics-pi-volker-20261211-01`
was bound to `dc9182179a69be09f14796d242a4726dc15a6c41` (route
`deepseek-pi-volker`; report `/tmp/nyxloom-series-reviews/metrics-volker.review.md`).
It found the stored-session compaction misclassification, Bash writer spellings
missed by the mutation scan, false-zero fallback for unrecognized JSONL, an
overstated first-target label, duplicate malformed-record counts, an uncaught
handoff read error, and printer dispatch based on Pi-only fields. All seven
behavioral findings are covered by regression witnesses and fixed in the
integrated tree: compaction markers no longer identify run streams; `perl` and
`sed` in-place option clusters and `git -C … commit` are recognized; unsupported
JSONL is refused while a zero-call Claude transcript remains valid; the boundary
label no longer calls its displayed target first; malformed records count by
physical record; handoff read errors are concise; and printer behavior follows
the explicit engine field. The review also called for this report to carry the
current receipts and for `estate-lint/suite` to run. Its design recommendation
to consider a shared Claude/Pi Bash path classifier remains a non-blocking
follow-up; the existing classifiers have separate witnesses and ownership.

The tester-unified lane's `2g` memory declaration was a repo-owned hard cap and
has been removed from `nyxloom/run-gate.toml`; the final tester lane log has no
Docker `--memory` option. The `session-extract` lane retains its separate `2g`
declaration for the cgprofile observer. Admission weight is 4096 MiB, and the
host owns actual resource limits.

The review's exact-head estate-lint attempt on `dc9182179a69be09f14796d242a4726dc15a6c41`
(`rgw-suite-20261211T065848-v1001`) failed on two stale estate-level facts:
`mdt-vsc-companion` is level 6, not level 5, and the bootstrap guide omitted
that level. Feature-branch commit `b88e0a551` corrected the assertion and guide;
the integrated `estate-lint/suite` receipt below passes.

| scope | commit | run id | result |
|---|---|---|---|
| Red-first review witnesses | `162a4bcb9a533acfc8860f68bc03affd8955ecdf` | `rgw-tester-unified-20261211T070837-v1001` | FAIL at the new stored-session compaction witness (expected before the fix) |
| Metrics review implementation | `d93a612c4c47e124e1eada21137265bc7f20aeb2` | `rgw-tester-unified-20261211T071539-v1001` | R0 PASS; R1 `UNCOVERED_LINES` in Git option parsing; covered by the following test-only commit |
| Metrics review code head | `364c6fdf998c3e9cd794aeda85cd90a0741903b4` | `rgw-tester-unified-20261211T072001-v1001` | R0 PASS; R1 PASS, 896/896 executable lines and 390/390 branches |
| Integrated NL-62/63 and metrics series | `a13cf6d8ff97e2c7c173d8da541a3db98ef55686` | `rgw-tester-unified-20261211T072441-v1001` | R0 PASS; R1 PASS, 4,659/4,659 executable lines and 1,362/1,362 branches across 16 files |
| Integrated estate dependency suite | `a13cf6d8ff97e2c7c173d8da541a3db98ef55686` | `rgw-suite-20261211T072801-v1001` | PASS |

The tester lane used comparison base `44167c3593e7045139dee89824a732c8c074519b`.
These are local acceptance receipts; the series has not been pushed. The
separate final series review and final controller review are recorded in the
subsequent handoff evidence.

## Correction: archived-stream remeasurement after wildcard-boundary fix

The earlier remeasurement cited `df9bc2ab614d550e627781169e6beaa317236160`,
which predates the wildcard mutation-boundary fix. I reran all four archived
`cmru-agewindow-20261204*.jsonl` streams with `orient --json` from the current
metrics source, committed in `798970b00`. The exact source blob is
`ac537dacfa5553d7d6067fd3c323c2df65826e46`.

| stream | boundary | orientation calls | tokens | records | paths |
|---|---|---:|---:|---|---|
| `cmru-agewindow-20261204` | `edit`, call 60 | 60 | 60,110 | complete | complete |
| `cmru-agewindow-20261204-y1` | `bash_write`, call 9 | 9 | 17,746 | complete | one unclassified `.prime.md` path |
| `cmru-agewindow-20261204-y2` | `edit`, call 32 | 32 | 39,012 | complete | one unclassified `.prime.md` path |
| `cmru-agewindow-20261204-y3` | `edit`, call 35 | 35 | 27,063 | complete | one unclassified `.prime.md` path |

All four are Pi schema version 3 with zero malformed records, unknown record
types, unpaired calls, or orphan tool outcomes. The three streams in the
original table retain their counts under the wildcard-boundary implementation;
y3 is included here because it is also present in the archive.

## NL-62/NL-63 series review follow-up (2026-12-11)

Pi Open Design Volker resumed the same review session (`nyx-search-series-volker-20261211-02`, route `deepseek-pi-volker`) and reviewed exact head `3bca3ea2e664fcbf9401ad53853b52fd0de72f39` against `bbab5f204c9f230e0dbc58d11dbeb2bda88d2a62`. The pre/post head and worktree status matched. Verdict: **CLEAR, no blocking findings**. The report is retained at `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyx-search-series-volker-20261211-02.last.txt`.

| Finding | Follow-up review | Resolution in `eda3d84a2` / `5d486d722` |
|---|---|---|
| F1: malformed Pi header wording and listing strictness | Fixed; reviewer found an adjacent single-file gap (N1) | One adapter validator now requires a nonblank id and cwd plus an integer version. Store, root, and single-file listing refuse malformed headers with a path-specific diagnostic. |
| F2: family diagnostics conflated with skipped stores | Fixed; reviewer asked that partial coverage remain machine-detectable | Scope diagnostics remain separate from skipped stores; either now yields exit 3 and JSON `complete: false`. |
| F3: remeasurement cited a pre-wildcard metrics revision | Fixed; reviewer found the earlier paragraph still looked authoritative | The earlier citation is marked as superseded by the correction below it. |
| F4: memory-cap wording | Fixed | The report distinguishes the tester-unified lane from the session-extract lane's cgprofile declaration. |
| F5: Pi aliases deduplicated by path | Fixed | Physical identity and distinct session ids remain in the dedupe key; hard-link and filesystem-error cases are covered. |
| F6: project scope's controller run logs were undocumented | Fixed in the CLI reference; the consumer guide still needed the same note | Both guides now state that project scope includes selected families' recorded controller launch logs. |
| N1: blank Pi cwd accepted by direct-file listing | Fixed | Blank and whitespace-only cwd values are rejected on direct-file and store-listing paths. |
| N2: absent optional stores made normal default searches partial | Fixed | Missing default stores are omitted; a missing explicitly selected client remains skipped. |

The review also identified that partial or indeterminate family discovery had no process-status signal. The implementation uses exit 3 for incomplete coverage while preserving the distinct diagnostic channel, and exposes `complete` in JSON. The remaining recommendation to unify the Claude and Pi Bash read-path classifiers is a separate design follow-up; this series did not change those established adapter boundaries.

Tester-unified on `5d486d7226a01918fc1304b336ae9ddf9d7e1dcc`, base `44167c3593e7045139dee89824a732c8c074519b`, passed R0 and R1: 4,771/4,771 executable lines and 1,386/1,386 branches (`rgw-tester-unified-20261211T091813-v1001`).

## Codex2 series-review follow-up — 2026-12-11

Codex2 GPT-6-Sol medium reviewed the complete series at exact head
`302036aa64fb0887e809c30635149c670bc1421a`, compared with
`44167c3593e7045139dee89824a732c8c074519b`. It returned three blockers:

| Finding | Resolution |
|---|---|
| Tool-call IDs were stored on Claude content records but the record matcher searched metadata only on metadata-only rows. | Content records now search their associated `tool_call_id`; the matching value appears in the hit. Broad lineage fields remain limited to metadata-only rows so a session ID does not return one hit per message, preserving the existing metadata-search contract. Regression witnesses cover both behaviors. |
| A discovered Claude child transcript disappearing during strict resolution was silently omitted, leaving the family apparently complete. | The resolver now records a path-specific `missing_subagent_transcript` partial issue. The disappearing-child witness asserts the named issue and partial family status. |
| Family extraction sorted ISO timestamp strings, which misorders different UTC offsets. | Event ordering now parses timestamps to UTC instants, treats naive timestamps as UTC, and places malformed or missing timestamps last with deterministic tie-breakers. The regression witness covers offset, naive, and malformed values for both selected and full event lists. |

The first tester-unified run after the fixes exposed the existing metadata-only
session-ID contract: matching every allowlisted field on every content row made
`test_record_hit_search_matches_declared_metadata_fields` return a repeated
hit. The matcher was narrowed by record kind; the existing contract and new
tool-call witness then passed. A subsequent R1 run identified uncovered
timestamp-normalization branches, which the added naive and malformed timestamp
cases covered.

| scope | commit | run id | result |
|---|---|---|---|
| Initial blocker-fix gate | `5f00d47bf0be98fd97b6e89be47872c342e73d18` | `rgw-tester-unified-20261211T094415-v1001` | R0 failed at the then-existing metadata-only session-ID assertion; this exposed the record-kind search boundary. |
| Matcher boundary adjustment | `671b944d63d0a3d3726e66062704e1332bf129cb` | `rgw-tester-unified-20261211T094829-v1001` | R0 passed; R1 reported the still-uncovered naive/invalid timestamp branches in `cli.py`. |
| Final blocker-fix code and witnesses | `548e6c409a4edd5337f284feca729efc5205ea20` | `rgw-tester-unified-20261211T095223-v1001` | R0 PASS; R1 PASS, 4,805/4,805 executable lines and 1,386/1,386 branches. Comparison base: `44167c3593e7045139dee89824a732c8c074519b`. |
| Estate dependency suite | `548e6c409a4edd5337f284feca729efc5205ea20` | `rgw-suite-20261211T095548-v1001` | PASS. |

## Perl/sed parser follow-up and integrated acceptance — 2026-12-11

Pi Open Design Volker resumed the same review session
(`01a263d3-d896-7361-84af-afc700773cd5`, route `deepseek-pi-volker`) and reviewed
the metrics topic at `d3dcb4cfa4d709bd46933e28ebc6f3c40c89e371` against base
`44167c3593e7045139dee89824a732c8c074519b`. Verdict: **non-blocking, clear**;
N3/N4/R3 are fixed, the Perl/sed operand cases distinguish the prior defects,
and the reviewer found no new false positive or false negative. The captured
final report is `/tmp/nyxloom-series-reviews/metrics-volker-review-04.md` (also
in controller run `nyx-metrics-pi-volker-20261211-04.last.txt`). The direct
resume's optional `--report` check ended `NO-REPORT`; its final message was
captured from the run record. Before/after head and status are identical in the
paired review evidence files.

The reviewer recommended consolidating the duplicate Perl/sed scan. Commit
`4cbbdae6272a456bee76596a4923826b657ade02` now parses those operands once per
mutation-boundary scan, removes the test-only boolean wrapper, corrects the
mutation helper documentation, and records the behavior in `CHANGES.md`.
Backlog entries NL-62 and NL-63 are closed as fixed in
`242e44a429cbf4261842066951050a2bb94b4b49`.

| scope | commit | run id | result |
|---|---|---|---|
| Red-first Perl/sed boundary and handoff witnesses | `2c0d2d0561d05ff3d7a1541ba5df7efba542a50c` | `rgw-tester-unified-20261211T113650-v1001` | Expected R0 failure at the new N3/N4/R3 cases; R1 PASS, 959/959 executable lines and 422/422 branches. |
| Parser implementation before coverage witnesses | `dddf52706d4df69c79a635b593065785556ee23e` | `rgw-tester-unified-20261211T114911-v1001` | R0 PASS; R1 exposed uncovered parser lines and branches; addressed by the following test-only commit. |
| Metrics topic with parser witnesses | `d3dcb4cfa4d709bd46933e28ebc6f3c40c89e371` | `rgw-tester-unified-20261211T115542-v1001` | R0 PASS; R1 PASS, 1,094/1,094 executable lines and 490/490 branches. |
| Integrated series before cleanup | `dd074cabc23e88c7518aa05705f3bfa0b8f58fa8` | `rgw-tester-unified-20261211T120117-v1001` | R0 PASS; R1 PASS, 5,021/5,021 executable lines and 1,492/1,492 branches. |
| Final integrated series code | `4cbbdae6272a456bee76596a4923826b657ade02` | `rgw-tester-unified-20261211T121059-v1001` | R0 PASS; R1 PASS, 5,021/5,021 executable lines and 1,492/1,492 branches across 16 files. |
| Integrated estate dependency suite | `4cbbdae6272a456bee76596a4923826b657ade02` | `rgw-suite-20261211T121445-v1001` | PASS; 18 tests passed and strict validation checked 48 projects / 164 lanes with zero failures or warnings. |

All tester runs used comparison base `44167c3593e7045139dee89824a732c8c074519b`.
The estate suite reached its second step, `run-gate lanes --check --all
--strict`; the earlier NL-62/63 estate-fact failure is resolved in the
integrated tree.

## Final Codex2 series-review follow-up — 2026-12-11

The targeted Codex2 GPT-6-Sol review at `5d25d92eab85e203ae3cc06098702109636ed2fa`
found one remaining Pi source-kind blocker: the classifier missed skipped
stream-only lifecycle events such as `session_start`. The regression now
exercises a Pi `session` header, `session_start`, and `compaction_end` through
`search_record_hits`; the stored-session case contains the shared header and
`compaction_end` only. The classifier uses the full declared stream-only
vocabulary, excludes ambiguous `compaction_end` from discrimination, and
documents that files with no distinguishing record fall back to the stored
classification.

The final Codex2 GPT-6-Sol review used route `sol`, effort `medium`, and was
bound to `a3704585e5c2e571726f6916ee95b2f859e0dbe7`. Verdict: **non-blocking**;
the remaining finding is closed, with no new blockers. The review notes that
an `unknown` source kind would express ambiguous partial files more accurately
if consumers later need that distinction. Captured report:
`/tmp/nyxloom-series-reviews/codex2-sol-medium-recheck-20261211-07.review.txt`.

The first Pi regression attempt queried summary prose although the index
deliberately emits a generic compaction marker; that test was corrected. A
test-only follow-up then confirmed the missing `session_start` discriminator
before it was added. The exact final head passed the registered remote
`tester-unified` lane on `v1001`, base
`44167c3593e7045139dee89824a732c8c074519b`: R0 PASS; R1 PASS, 5,090/5,090
executable lines and 1,500/1,500 branches. Receipt:
`rgw-tester-unified-20261211T133123-v1001`.
