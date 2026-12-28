# DECISION 2026-12-27 — `ctl start` vs `ctl resume`, controller TOPIC, prose seed, pane targeting

Status: **ACCEPTED by the operator 2026-12-27** (two interview rounds; the operator's own words are
quoted VERBATIM below, because they are the authority and a paraphrase is not). EXTENDS
`DECISION-2026-12-22-agctl-owns-the-session.md` §3 (pane reuse-vs-create was left to the handle
path; the ctl layer now settles the contract) and refines `DECISION-controller-state-root.md`
(the layout key is a controller **topic**, not the high-level operational role). The state-file
migration stays deferred to the combined front-matter migration (`DECISION-state-front-matter-20261225.md`).

## 0. The one-line shape

**`ctl start` starts a FRESH harness conversation bound to a controller TOPIC (which owns the
persisted state files); `ctl resume` continues the SAME old conversation. A controller topic is a
persistence namespace, not the high-level operational role.** The operator is usually sitting in the
tmux pane that shall be used, so that pane is the DEFAULT launch target; the optional prose readback
of an old session is pasted into the composer and left for the operator to submit.

## 1. Why the verbs were unclear (the operator's trigger)

Operator, verbatim:

> i think we need to clarify the meaning of the verbs. my use case is: a operator is already in tmux
> pane that shall be used and wants to resume there work on a existing controller role - so to resume
> work from existing state files, just a new session in the chosen harness should be started.
> optionally a ols session id could be given so that a prose readback could be generated/appended/
> included in the new session to carry over some prose context. either `ctl` already uses
> `nyxloom-harness extract` internally, or we should use this now.
> practical: start new claude session on provider opendesign, account volker, controller role
> `harness-audit` (to reference old persistence files) , old session to read prose from is
> `bc079ddf-465c-4dc9-9859-074d7825c501`.
> update the scripts doc to clarify. also allow start/creation in existing pane or create new tmux
> pane beforehand. if changes are needed in the scripts, do it. interview me as needed. make
> holistic/larger changes, so all things stay aligned.

The ambiguity it exposes: before this decision `ctl start -H claude` opened a detached window and
`ctl resume` meant "continue the old Claude conversation"; "resume the work from the state files"
is NONE of those — it is a fresh conversation seeded from persistence/prose. That is now `ctl start`.

## 2. Verbs (operator answer 1, round 1)

| verb | meaning |
|---|---|
| `ctl start` | a **NEW** harness conversation for a controller **topic**: reads the topic's persisted STATE/HANDOFF/PRIME, auto-creates them if the topic is new, registers the new session id, optionally pastes bounded prose from an OLD session (`--prose-from OLD-ID`) into the composer UNSENT. |
| `ctl resume` | continue the **SAME** old conversation: claude `--resume <id>` (id positional/`--resume=ID`, or resolved from `--topic` via `sessions/index.tsv`); pi resumes the recorded session. No prose seeding on resume. |

`claude` fresh start uses the harness's own `--session-id <uuid>` so the pre-registered session dir
equals the harness session id (the SessionStart hook resolves the topic, and `ctl compact`/state
reads work out of the box). Resume never passes `--session-id`.

## 3. Prose seed — what it is, and that it is NOT submitted (operator answer 2, round 1)

Operator, verbatim:

> 2, put the read prose into quotes '```' and prepend with 'Below you you find the last
> prose/summaries from the last session. We will continue its work in the context of your
> controller role <...>:', do not send off the prompt, let the operator type its own
> instructions after the quote block.

Mechanics, binding:

1. **One extractor only.** The bounded prose is rendered by the SAME mechanism `ctl resume-prose`
   uses (`nyxloom-harness extract <transcript> --format <fmt> --prose-only --max-words N` with the
   measured byte refit, whole records, overshoot noted). No second extractor.
2. **Saved artifact.** The wrapped block is written under the NEW session dir as `seed-prose.md`.
3. **Delivered into the composer UNSENT.** After the new harness is idle/ready, it is pasted with
   `tmux load-buffer` + `paste-buffer -p -t PANE` — **no Enter / no submit**. The operator types its
   own instructions after the quote block and presses Enter. A report says "pasted unsent", never
   "submitted".
4. **Fencing.** The block is wrapped in a code fence longer than the longest backtick run inside the
   prose (normal case ```` ``` ````); the prose is not truncated.
5. **Transcript resolution** is by explicit session id (`--prose-from`/`--session-id`) across the
   claude, pi and codex transcript stores; codex prose-only works. Refusals stay loud (`EMPTY`,
   transcript missing, no recorded id naming `sessions/index.tsv`).
6. **`--prose-from` + `--ignore-tmux` REFUSES**: without a pane composer the prose cannot be
   delivered unsent; it is never silently dropped or re-routed to a system prompt.

## 4. Pane targeting (operator answer 3, round 1) — verbatim

> Current pane by default, optional `--pane %N|<paneName>` starts in the existing pane or its name,
> optional `--new-window` create a new window/pane to start the harness in. `Current pane by
> default` does require to be already running in a pane, if not, stop with error unless
> `--ignore-tmux` is given, print WARN with list of unavailable functionlality due to
> environemnt limitation ,then start harness directly ion this shell. when outside tmux,
> `--pane %N|<paneName>` and `--new-window` cause error as well. be sure to update docs /script
> holistically with this new mechanism, so we dont keep contradictory things.

The contract, binding for the claude and pi controller launchers:

- **Default target = the caller's CURRENT tmux pane (`$TMUX_PANE`).** Outside tmux, without
  `--ignore-tmux`, it is an ERROR (exit 2, nothing started).
- **`--pane %N|<name>`** targets an existing pane by pane id or tmux-resolvable target/name. A
  targeted pane may be replaced ONLY when it is dead (`pane_dead=1`) OR its `pane_current_command`
  is one of the configured shells (`CTL_PANE_SHELL_COMMANDS` in `.env.controller`). A live pane
  running another program (claude, pi, codex, node, ...) is REFUSED (exit 2) — including the
  current pane; a launcher never replaces a live harness pane.
- **`--new-window`** creates a new detached window in the caller's tmux session (named
  `vbpub-<topic>` unless `--name`). Outside tmux it is an ERROR.
- **`--ignore-tmux`** (also deliberate inside tmux): the three choices above still refuse outside
  tmux; with the flag the launcher prints a WARN listing what is unavailable without a tmux pane
  (prose seeding into the composer, pane survival/`remain-on-exit`, pane read/steer/restart/
  `compact --self`) and runs the harness directly in this shell (exec).
- **`remain-on-exit on`** is set on the targeted window for every path, so an exited harness leaves
  a readable, respawnable pane (AGC-22).
- The claude readiness probe (idle prompt box, NBSP-normalised, exit-3 classifications) is kept;
  prose is pasted only once the harness is ready and the composer empty.
- This settles the "reuse-versus-create of a pane" item left open in
  `DECISION-2026-12-22-agctl-owns-the-session.md` §3: create/replace only a dead or idle-shell
  pane; a live agent pane is refused. The future `agctl` placement path inherits the same rule.

## 5. `role` is reserved; the controller namespace is `topic` (operator answer 4, round 1)

Operator, verbatim:

> `role` is reserved for the high level operational mode controller/implementer/reviewer/
> series-reviewer, usually `ctl start` would start a controller to work on a topic: lets use `topic`
> instead of the old `role` name, similar to a project, but we could want to use several controllers
> to work on projects parts ,the all need their own state persistence in their own directory. e.g.
> `--topic agctl-unify` would work in `.controller-state/<topicName>/`.

- **`-r|--role implementer|reviewer|series-reviewer`** at the ctl level stays the high-level
  operational mode (`AGENT_ROLE`), unchanged.
- **A topic** is the controller persistence namespace: `.controller-state/<topic>/` (STATE/plan/
  HANDOFF/DECISIONS/PRIME) plus the session registry; several controllers may work on parts of one
  project, each with its own topic directory.
- `ctl start`/`ctl resume` take `--topic NAME`; the former controller-namespace `--role` was a
  temporary CLI alias, REMOVED 2026-12-28 (topic-only: `--role` for the controller namespace is
  now refused; `-r|--role implementer|reviewer|series-reviewer` at the ctl level stays).

## 6. Unknown topic auto-creates; `ctl new` is removed (operator answer 8, round 2)

`ctl start --topic X` on an absent topic creates `STATE.md` from the packaged skeleton
(`agctl/src/agctl/templates/controller-state.md`, front-matter header required), renders `PRIME.md`
from the generic template (`ctl-prime.py`) when absent (never overwriting), creates/registers the
new session dir through the ONE writer `ctl-compact.py:register_session` and writes the `topic`
marker. An existing topic's STATE/HANDOFF/DECISIONS/PRIME is never rewritten by a start.
`ctl new` is REMOVED as an operator verb; its creation code is owned by `ctl-start.py`.

## 7. Harness scope and boundaries (operator answer 6, round 2)

- **Claude: full** (fresh `--session-id`, resume `--resume`, current-pane/`--pane`/`--new-window`/
  `--ignore-tmux`, `--prose-from`).
- **Pi: aligned** (fresh vs recorded-session resume, same pane contract, `--topic`, `--prose-from`
  pasted unsent after pi readiness; lock/ready-token contract unchanged).
- **Codex:** `ctl start -H codex` stays the codex-tmux implementer path, not a controller harness;
  *superseded 2026-12-28 by CTL-236*: `ctl -H codex start` is now a topic-bound codex controller
  launcher (`codex-window.sh`, no brief paste; `resume` not implemented — fresh session with
  `--prose-from`);
  no controller resume. Its transcripts are still readable for prose extraction.
- **OpenCode:** refused for controller start/resume (`ctl harness` table says so).

## 8. Terminology depth: rename internals, NO live data migration (operator answer 7, round 2)

Operator, verbatim:

> 1+2 but do not migrate live state / other controller/session data yet. keep this for later.
> we also have older migration pending for state file syntax change (introducing frontmatter i
> think), lets migrate everything later together.

> UPDATE 2026-12-28 (topic-only): the transitional compatibility described in this section is
> REMOVED at the operator's direction ("remove legacy compat `role` things, only `topic` now, also
> in tests, parameters, docs"). Launchers export `CTX_TOPIC` only; readers read `CTX_TOPIC`,
> `PI_CTL_NAME` and the recorded `<state>/sessions/<id>/topic` only. The legacy `CTX_ROLE` env
> carrier and `<session>/role` marker are ignored (witnessed by tests), and the controller-namespace
> `--role` flags are refused. The recorded decision above is unchanged history.
- **Env:** launchers export `CTX_TOPIC` only (`CTX_ROLE` removed 2026-12-28).
- **Session marker:** writers write `<state>/sessions/<id>/topic`; readers read `topic` only (the
  legacy `role` marker is ignored, removed 2026-12-28). Ownership remains by `sessions/index.tsv`
  REGISTRATION, never by the marker (CTL-206).
- **`sessions/index.tsv` format is unchanged** (`topic<TAB>dir`), one row per topic newest wins.
- **`PI_CTL_NAME`** stays the managed-pane alias.
- User-facing CLI/docs say "topic"; the live `.controller-state/` data (role markers, role-named
  index rows) is NOT migrated now — it is read through the legacy fallbacks until the combined
  migration (front-matter + marker/env) runs.

## 9. What this does NOT decide

- **When the live migration runs** — deferred by the operator to the combined state-syntax
  migration; the readers' legacy fallbacks are what makes the deferral safe.
- **The `agctl` successor verb and the handle path** — `agctl` still owns placement/selection as
  `DECISION-2026-12-22-agctl-owns-the-session.md` says; when `agctl` starts a controller it must
  honour this contract: fresh-vs-resume meaning, topic namespace (`.controller-state/<topic>/`),
  prose paste unsent, and the dead-or-shell-only pane rule.
- **Whether `codex` ever becomes a controller harness** — still deferred (DESIGN §8).

## 10. Implementation map (what changed in the scripts)

- `scripts/controller/ctl` — `start` (claude: `claude-window.sh`; pi: `pi-ctl-launch.sh --fresh`),
  `resume` (claude: `claude-window.sh --resume`; pi: `--resume`), `new` arm removed; help text.
- `scripts/controller/ctl-start.py` — NEW owner of topic ensure/registration/seed-prose (was
  `ctl-new.py`, deleted).
- `scripts/controller/claude-window.sh` — start/resume semantics, pane contract, `--prose-from`
  paste-unsent, readiness preserved.
- `scripts/controller/pi-ctl-launch.sh` (+ `pi-ctl-wait.sh`, `pi-ctl-pane.sh`, `pi-ctl/core.mjs`) —
  aligned fresh/resume, pane contract, `--prose-from`, `CTX_TOPIC`/`topic` marker.
- `scripts/controller/ctl-resume-prose.py` — `--session-id` explicit-id mode, codex store lookup,
  reusable bounded render.
- `scripts/controller/hooks/ctx-hooks.py` — `CTX_TOPIC` then `PI_CTL_NAME`; marker `topic` only
  (topic-only, 2026-12-28: `CTX_ROLE` and the `role` marker removed).
- `scripts/controller/.env.controller` — `CTL_PANE_SHELL_COMMANDS` (no inline defaults in scripts).
- `ctl-session.py`, `ctl-session-dir.sh`, `ctl-compact.py`, `ctl-persistence.py`, `ctl-state-*.py`,
  `resume-read.sh`, `pi-ctl/core.mjs`, README/docs/skills/tests updated in the same change.
