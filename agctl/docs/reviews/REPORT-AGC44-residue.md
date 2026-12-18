# REPORT — AGC-44 residue: `is_sidechain` on both adapters, and a `lifetime` verb

- Worktree: `/workspaces/vbpub/.worktrees/agc44-residue-20261217` (branch `agc44-residue-20261217`)
- Base: `d3a9a0135` · code+docs head: `4361eb54f`; this report is a docs-only commit on top of it
  (docs touch no judged path, so the `run-gate tests` verdict at `4361eb54f` stands; it was
  re-run green on the final head after this report landed)
- Run: `agc44-residue-b-20261217`, route `deepseek-pi-volker`, model `deepseek-v4.1-flash-eco`
  (from the run's `.route`/`.model` records beside the launcher's log)

## 1. What changed and why

### Subtask 1 — `is_sidechain` on every canonical event (AGC-44 want 1)

Both readers now emit `is_sidechain` on **every** event they produce — `session_start`, every
marker (including the `in_place_compaction` marker derived from `compactMetadata`) and every
request, in both `pi_session.py` and `claude_session.py`.

- **Claude: the entry's own flag.** `_sidechain()` reads `isSidechain`, refuses a non-boolean with
  its file:line, and treats an absent key as the main chain. That reading is measured, not assumed
  (see §3.3): main transcripts carry `false` on their user/assistant/system/attachment entries and
  no key on filler entries; subagent transcripts carry `true` on those same four types. The reader
  also refuses one response whose content-block lines mix sidechain and main-chain traffic, because
  one request's scoping must not be a guess. `session_start` takes the flag of the first entry in
  the observed segment that states one, so a subagent transcript's own start says `true`.
- **Pi: measured absence, stated.** Pi records no sidechain field at all (§3.4), so the Pi reader
  emits `is_sidechain: False` on every event and its docstring carries the measurement instead of
  leaving a bare literal.
- **`tool_calls` on every request** (needed by Subtask 2's tool-call count, and it is a fact each
  transcript does carry): Claude's `tool_use` blocks summed over the `message.id` group, Pi's
  `toolCall` blocks on the finalized assistant message. `pending` Pi messages are skipped before
  the count, so a streaming placeholder never counts a call twice.

### Subtask 2 — a `lifetime` verb (AGC-44 want 4)

New `agctl context lifetime` (`verbs.py:239 lifetime_view`, `context/lifetime.py`), emitting
schema `context-lifetime/1`.

**Why a verb inside `agctl context` and not a new top-level command:** it reads exactly the three
inputs `advise` already accepts (`--events`, `--pi-session`, `--claude-session`), needs no
`--config`, no profile and no pricing, and its boundary vocabulary is the one `live.py` already
names. A top-level command would duplicate the input surface and the refusal wording for nothing.

Interval rules, all taken from decision §4g (`docs/design/agctl/DECISION-2026-12-PRODUCT-SHAPE.md`)
rather than invented:

- A lifetime **ends** at `handoff_complete` (a completed self-yield), `in_place_compaction`
  (a self-compaction) or `session_end`. This is §4g's own list: "a self-yield, a self-compaction or
  a session end".
- `preparing_handoff` is deliberately **not** an ender: §4g puts it *inside* the lifetime, and
  closing on it too would report the handoff request as a lifetime of its own.
- An interval opens at a chain's first request (or its first request after the previous end) and
  closes at the next ender; markers carry no tokens, so the interval is measured by its requests.
  An ender before any request closes nothing; consecutive enders close one interval, never one
  plus an empty one; an interval still open at the end of the input is reported `closed: false`
  rather than dropped (a truncated live transcript is a fact about the sample).
- Chains are keyed `(session_id, is_sidechain)`, so a subagent's interval is never pooled with its
  parent's, even when both arrive in one file.
- The group key `(role, model, effort, blocks, task_class)`: `role`/`model` from that chain's own
  `session_start`; **`effort`, `blocks`, `task_class` are the literal `unknown`** with a reason in
  the report's `derivation` (see §8 — this is a measured gap, not a shortcut). `tool_calls` is
  `unknown` when a request omits it (a hand-authored event file can).

Surface: no `--start-point` (the cold-successor invariant belongs to `Observer`, which this verb
does not use; a whole transcript is legitimate input here) and no `--session` filter (the point of
the verb is to report every chain). `--role` is still required for the two transcript adapters.

Docs were updated in the same commit, not as a follow-up: `README.md` (the verb, its schema, and
the two new event keys), `docs/DESIGN-GUIDE.md` (the flag's measurement, the three-ender choice,
the `unknown` rule), `docs/CONSUMERS.md` (a paste-ready run with its real output),
`docs/CONTEXT-ECONOMICS.md` (the event keys, the lifetime definition, the schema list),
`CHANGES.md` `[Unreleased]`, and the AGC-44 backlog entry (which keeps the earlier measurement as
its record of what was true before). `examples/context/events.jsonl` gained the now-required
`is_sidechain` on every line.

## 2. Files

| path | change |
|---|---|
| `agctl/src/agctl/context/claude_session.py` | `_sidechain()`, `_tool_calls()`, group members carry (line, counts, tool_calls, sidechain); mixed-chain response refused; `is_sidechain`/`tool_calls` emitted on every event |
| `agctl/src/agctl/context/pi_session.py` | `_tool_calls()`; `is_sidechain: False` on every event with the measurement in the docstring |
| `agctl/src/agctl/context/lifetime.py` (new) | grouping engine + renderer, 252 lines |
| `agctl/src/agctl/context/verbs.py` | `lifetime_view` + the `lifetime` VerbSpec |
| `agctl/tests/context/test_claude_session.py` | 5 new `def test_`; every exact event dict updated |
| `agctl/tests/context/test_pi_session.py` | 2 new `def test_`; exact event dicts updated |
| `agctl/tests/context/test_lifetime.py` (new) | 13 `def test_`, one parametrized ×15 refusals |
| `agctl/tests/context/fixtures/claude-session-lifetimes.jsonl` (new) | synthetic: two main-chain intervals with one subagent request between them |
| docs + `examples/context/events.jsonl` + `CHANGES.md` + `KNOWN_ISSUES_TODO_BACKLOG.md` | as §1 |

No real transcript content is committed, quoted here, or in the commit message: the new fixture is
synthetic (`synthetic-lifetime-session`, `"redacted"`), like the existing `fixtures/*.jsonl`.

## 3. Evidence (command → real output)

### 3.1 Gate — `run-gate tests`, at head `4361eb54f`

```bash
cd /workspaces/vbpub/.worktrees/agc44-residue-20261217/agctl && run-gate tests
```

```
Required test coverage of 100% reached. Total coverage: 100.00%
1013 passed, 1 warning, 20 subtests passed in 12.42s
src/agctl/context/claude_session.py     219      0    146      0   100%
src/agctl/context/lifetime.py           127      0     52      0   100%
src/agctl/context/pi_session.py         140      0     78      0   100%
run-gate: lane 'tests' verdict PASS; exit_code 0; log /tmp/run-gate/lanes/tests/dca8738105db8588640bb9f70319d77d.log
```

**Interpreter and `PYTHONPATH`.** This lane is the registered one; it runs *inside*
`tester-unified:local`, and its own argv (from `agctl/run-gate.toml`) is

```
cd {worktree}/agctl && PYTHONPATH=src:{worktree}/libraries/cli-extended/src \
  PYTHONDONTWRITEBYTECODE=1 /opt/tester-venv/bin/python3 -m pytest tests -q \
  --cov=agctl --cov-branch --cov-fail-under=100 ...
```

so the interpreter is `/opt/tester-venv/bin/python3` and the `PYTHONPATH` is the worktree's own
`src` plus the worktree's `libraries/cli-extended/src`. I did **not** run a bare `pytest` or a
focused `pytest` selection from the cockpit: AGENTS.md forbids executing tests there, and
`/opt/mdt/venv`'s editable agctl `.pth` points at `.worktrees/agc44-fix`, so an unqualified
`pytest` would have graded another tree. The three counterfactuals in §4 were therefore also
verified through this lane, not by pytest selections.

### 3.2 Real CLI acceptance probes (the product, not a test)

```bash
cd .../agctl && PYTHONPATH=src:../libraries/cli-extended/src /opt/mdt/venv/bin/python3 -m agctl \
  context lifetime --claude-session tests/context/fixtures/claude-session-lifetimes.jsonl \
  --role controller
```

```
synthetic-lifetime-session sidechain=no: interval 1 seq 2-6 closed by handoff_complete; 2 requests, tool_calls 2; fresh 30 cache_read 10 cache_write 0 output 3; role=controller model=synthetic-lifetime-model effort=unknown blocks=unknown task_class=unknown
synthetic-lifetime-session sidechain=no: interval 2 seq 9-10 closed by handoff_complete; 1 requests, tool_calls 0; fresh 30 cache_read 0 cache_write 0 output 3; role=controller model=synthetic-lifetime-model effort=unknown blocks=unknown task_class=unknown
synthetic-lifetime-session sidechain=yes: interval 3 seq 7-8 closed by handoff_complete; 1 requests, tool_calls 1; fresh 5 cache_read 0 cache_write 0 output 1; role=unknown model=unknown effort=unknown blocks=unknown task_class=unknown
EXIT=0
```

Two main-chain resume→yield intervals with their own token counts, the subagent's interval
reported separately (`sidechain=yes`), and the subagent's `role`/`model` are `unknown` because a
sidechain interleaved into a main-chain transcript has no `session_start` of its own — the parent's
identity is not borrowed for it.

```bash
... -m agctl context lifetime --events examples/context/events.jsonl
```

```
impl-1 sidechain=no: interval 1 seq 1-37 closed by handoff_complete; 28 requests, tool_calls unknown; ...
impl-2 sidechain=no: interval 2 seq 1-37 closed by handoff_complete; 28 requests, tool_calls unknown; ...
impl-3 sidechain=no: interval 3 seq 1-37 closed by handoff_complete; 28 requests, tool_calls unknown; ...
impl-live sidechain=no: interval 4 seq 1-63 open; 52 requests, tool_calls unknown; ...
EXIT=0
```

This probe is the interpreter/path pair named in the command line (`/opt/mdt/venv/bin/python3` with
the worktree's own `src` first) — used for inspection only, never as a gate.

### 3.3 Measurement: Claude's `isSidechain` (keys only, no content)

```bash
python3 - <<'PY'   # over ~/.claude/projects/**/*.jsonl
… collect entry type × isSidechain, and location of every `isSidechain: true`
PY
```

```
subagent files 984
isSidechain true in MAIN transcripts by type {}            # 832,298 records in 65 main files
isSidechain true in SUBAGENT files by type {'user': 57148, 'attachment': 24993,
                                            'assistant': 91288, 'system': 9}
```

A representative subagent file carries `parentUuid`, `isSidechain`, `agentId`, `type`, `message`,
`uuid`, `sessionId`, … with `isSidechain` values `{True: 210, None: 85}` — i.e. every
message-bearing entry states `true`, and the filler entries state nothing. This is why "absent =
main chain" is a measurement and not a default.

```bash
python3 - <<'PY'   # tool_use blocks per message.id group, one main transcript
PY
# groups with tool_use 5073 — tool_use per group [(1, 4155), (2, 763), (3, 124), (4, 15), (5, 8), (6, 3), (7, 1), (8, 1), (9, 1), (10, 1), (11, 1)]
python3 - <<'PY'   # assistant `effort` / `perTurnEffort` presence
PY
# effort {'high': 38038, 'None': 13}   perTurnEffort {'high': 18850, 'None': 19201}
```

### 3.4 Measurement: Pi records no sidechain field

```bash
python3 - <<'PY'   # 12 real ~/.pi/agent/sessions/**/*.jsonl
PY
# records 3433
# types {'session': 12, 'model_change': 12, 'thinking_level_change': 12, 'message': 3378,
#        'context_edit': 3, 'custom_message': 9, 'compaction': 7}
# keys containing side/sub/agent/thread/child/parent: {'parentId': 227199}
# assistant blocks {'text': 41, 'toolCall': 17, 'thinking': 7}; roles {..., 'toolResult': 17}
# pi assistant (stopReason, toolCall blocks): ('toolUse','n=1') 19, ('stop','n=0') 2,
#     ('error','n=0') 8, ('aborted','n=0') 1
# pi toolResult has toolName {True: 19}
```

`parentId` is the entry-tree link inside one session (every message entry carries it), not a
subagent marker; there is no `isSidechain`-like key to read.

### 3.5 The R0/R1/R3 lane was **not** measured, and why

```bash
run-gate assay --allow-dirty
```

```
assay: NO_MEASUREMENT/DIRTY_TREE: 1 unignored uncommitted file(s) in
  /workspaces/vbpub/.worktrees/agc44-residue-20261217/agctl -- ... Affected: BRIEF.md
run-gate: lane 'assay' verdict FAIL; exit_code 3; reason DIRTY_TREE; commit 4361eb54f
```

`BRIEF.md` is an untracked file at the **repository root**, outside `agctl/`; the brief forbids me
to edit anything outside `agctl/`, and `run-gate --allow-dirty` does not forward `--allow-dirty`
to assay. So no R-level claim is made for this head. `run-gate tests` PASS is the lane evidence;
the R lane needs a tree without that file (the controller can commit/remove it).

## 4. Counterfactuals (each mutation applied, the lane run, the file restored by inverting the
replacement and verifying its sha256; all three reverted exactly)

**A — Claude request flag hardcoded `False`** (`"is_sidechain": request_sidechain,` →
`"is_sidechain": False,`):

```
E       assert [(False, 'han...complete', 2)] == [(False, 'han...complete', 1)]
E         At index 1 diff: (False, 'handoff_complete', 2) != (False, 'handoff_complete', 1)
E         Right contains one more item: (True, 'handoff_complete', 1)
FAILED tests/context/test_claude_session.py::test_every_canonical_event_states_its_sidechain_and_only_the_subagent_says_true
FAILED tests/context/test_claude_session.py::test_a_subagent_transcript_states_the_sidechain_on_its_own_session_start
FAILED tests/context/test_lifetime.py::test_claude_sidechain_fixture_reports_parent_and_sidechain_intervals_separately
FAILED tests/context/test_lifetime.py::test_lifetime_verb_reads_a_claude_transcript_and_keeps_the_sidechain_apart
run-gate: lane 'tests' verdict FAIL; exit_code 1
```

**B — chains pooled by `session_id` only** (`chains.setdefault((session_id, sidechain), [])`
→ `chains.setdefault((session_id, False), [])`):

```
E       assert [(False, 'han...complete', 1)] == [(False, 'han...complete', 1)]
E         At index 2 diff: (False, 'handoff_complete', 1) != (True, 'handoff_complete', 1)
E       assert [(False, 2), ...), (False, 1)] == [(False, 2), ...1), (True, 1)]
FAILED tests/context/test_lifetime.py::test_claude_sidechain_fixture_reports_parent_and_sidechain_intervals_separately
FAILED tests/context/test_lifetime.py::test_lifetime_verb_reads_a_claude_transcript_and_keeps_the_sidechain_apart
run-gate: lane 'tests' verdict FAIL; exit_code 1
```

**C — `effort` guessed from the model name** (`"effort": GROUP_UNKNOWN,` →
`"effort": model if role is not None else GROUP_UNKNOWN,`):

```
E       AssertionError: assert {'role': 'rev...unknown', ...} == {'role': 'rev...unknown', ...}
E         Differing items:
E         {'effort': 'synthetic-model'} != {'effort': 'unknown'}
FAILED tests/context/test_lifetime.py::test_undeliverable_grouping_components_are_reported_as_unknown_not_guessed
FAILED tests/context/test_lifetime.py::test_render_names_each_interval_and_its_grouping_key
run-gate: lane 'tests' verdict FAIL; exit_code 1
```

`all reverted: True` — each file's sha256 matched the pre-mutation hash after the run.

## 5. Test counts

- Lane at head: **1013 passed, 1 warning, 20 subtests passed**, **100.00%** line+branch
  (the warning is present in this suite and was not investigated; it is not a failure and I make
  no claim about whether it predates this change).
- New: `test_lifetime.py` 13 `def test_` (15 parametrized refusal cases inside one of them),
  `test_claude_session.py` 43 → 48 `def test_`, `test_pi_session.py` +2. Collected-test delta is
  **35** (12 lifetime functions + 14 extra parametrizations + 5 claude + 4 claude parametrizations
  + 2 pi — counted from the lane's collected total of 1013; I did **not** re-run the lane at
  `d3a9a0135`, so the base total (978) is derived, not measured).

## 6. Self-review (done before this report, on the whole diff)

Findings I fixed:

1. The first `group_lifetimes` version appended closed intervals to the output **and** to the
   per-chain list, so a closed interval was emitted twice. Fixed to collect per chain and extend
   once; the fixture test (3 intervals, not 6) is the witness.
2. `model` was gated on `role is not None` (`"model": model if role is not None else ...`) — both
   are set together, so it was equivalent but read like a typo. Now `model if model is not None`.
3. `_event_key()` was a generic "required field" reader used for exactly one field, whose message
   ("no {field}; a lifetime cannot be scoped without it") is only true for `is_sidechain`.
   Removed; `_sidechain_flag()` states it directly.
4. A test wrote a throwaway fixture into `tests/context/fixtures/` (it would have shown up in
   `git status`); it now uses `tmp_path`.
5. Test name said Pi "cannot see" tool calls while the assertion was the measured `0` of a
   fixture with no calls; renamed to say what it proves.

Consciously left:

- `render_lifetimes` prints `1 requests` (no pluralisation). Cosmetic; the JSON is the contract.
- `lifetime_view` wraps a grouping `ValueError` with the input path, so the message is
  `path: session 'x' seq N: …` while an adapter refusal is `file:line: …`. The canonical event's
  identity is `(session_id, seq)`, so seq is the right anchor for a hand-authored file; not merged.
- Interval numbering in the JSON is positional across chains; a consumer should key on
  `(session_id, is_sidechain, start_seq)`, not on the index.

## 7. What the brief and the backlog get wrong (measured)

1. **The brief's gate lane does not exist for this project.** `agctl/run-gate.toml` declares
   `tests` (fast, registered) and `assay` (the R0/R1/R3 lane). `suite` is `estate-lint`'s lane.
   I ran `tests` (and attempted `assay`, refused on the untracked root `BRIEF.md`, §3.5).
2. **AGC-44's "245-line `read_claude_session_events`" matches nothing measured.** At
   `d3a9a0135`, `claude_session.py` is **390 lines** (`read_claude_session_events` is ~130 of
   them). After this change the file is 466 lines and `read_claude_session_events` ~180.
3. **AGC-44's "WIRED at `verbs.py:162` (`--claude-session`)" conflates an import with the option.**
   Base `verbs.py:162` is `from .claude_session import read_claude_session_events` inside
   `advise_view`; the `("--claude-session",)` `OptionSpec` is at base line **399**. Both exist, so
   the claim is true in substance and wrong as a citation.
4. **AGC-44's "43 `def test_` entries" for `test_claude_session.py` was right** (base 43, now 48).
5. **The brief's claim that the Pi adapter "lacks [is_sidechain] too, so the parity claim is
   half-made" is right, but the reason matters:** Pi has no sidechain concept to read (measured in
   §3.4), so parity here is "the same key with a measured constant", not "the same capability".
6. **AGC-44's MEASURED SCHEMA block is right that `isSidechain` marks subagent traffic, and needs
   one modern qualifier:** on this host's current Claude version (984 files) subagents are written
   as **separate** `<sessionId>/subagents/agent-*.jsonl` files where *every* message entry is
   `true`; the interleaved inline-sidechain shape the entry describes is the older layout. My
   fixture covers the interleaved shape precisely because it is the one where scoping matters.
7. **A real vocabulary inconsistency the entry does not mention:** `context/transcript.py`'s
   `AGCTL_STATE` marker patterns have no `session_end` line, so **neither transcript adapter can
   emit `session_end`** — only a hand-authored event file can — even though `live.MARKERS` and
   `examples/context/events.jsonl` carry it. The lifetime verb treats `session_end` as an ender for
   that vocabulary; the adapters' inability to emit it is recorded in the backlog's remainder.

## 8. Left undone, and the risks I am accepting

- **`effort` is not emitted, so the lifetime key is 2/5 real.** This is the one substantive gap.
  Claude records `effort` on 38,038 of 38,051 assistant entries and Pi records
  `message.thinkingLevel`; emitting it (one named rule per adapter, e.g. "the effort of the
  interval's first request, `unknown` when they disagree") is the next unit, and it is recorded in
  AGC-44's remainder rather than guessed here. A fabricated effort would pool exactly the
  distributions §4g says must stay apart, which is worse than `unknown`.
- **`blocks` and `task_class` are not recoverable at all** from either transcript; they need an
  out-of-band input (a caller-supplied key) before the comparison §4g describes is complete.
- **No cross-key pooling/aggregation is implemented** (want 4's "compare them"): the verb reports
  the intervals and the key; grouping and comparing is the consumer's step, and a per-key summary
  should land with `effort` so it never averages across a fabricated component.
- **`is_sidechain` on Pi is a constant.** If a later Pi version records subagent/thread links, the
  reader must read them; the docstring's measurement is the trigger for revisiting it.
- The `tests` lane's 100% coverage floor covers the new modules; the R lane (`assay`) has not
  judged this head (§3.5).
