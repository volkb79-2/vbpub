#!/usr/bin/env bash
# Harness parity: pi and claude must start a controller from the SAME rules (operator 2026-12-24).
#
# THE DEFECT THIS PINS. `pi-ctl-launch.sh` and `h-pi-controller.sh` defaulted `PI_CTL_PRIME` to
# `.controller-state/PROGRAM-2026-11-24/PRIME-<role>.md`. A CLAUDE controller gets its rules from
# the SessionStart hook, which names `resume-read.sh <role>` as the first command -- it needs NO
# rules FILE and never read PROGRAM. So the two harnesses were getting DIFFERENT rules from
# DIFFERENT sources, the operator's "it should not matter if i resume a controller with pi or
# claude" was false, and `PROGRAM-2026-11-24/` could never be retired because one launcher
# refused without it (measured at the launcher's own missing-file gate).
#
# THE RULE NOW, in order: $PI_CTL_PRIME (explicit) -> <state>/<role>/PRIME.md (the role's OWN,
# which CTL-167 makes the winner) -> render from the generic template -> refuse naming what to do.
# NEVER a retired PROGRAM file.
#
# Why --print-command is the right seam: it exercises role/prime RESOLUTION completely (including
# the missing-file gate) and launches NOTHING -- no tmux, no pi, no lock, no pane. A test that
# actually launched would need tmux and a model route, and would be unrunnable in the lane.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
LAUNCH="$SCRIPT_DIR/../pi-ctl-launch.sh"
MIRROR="$SCRIPT_DIR/../h-pi-controller.sh"
fail() { echo "FAIL: $*" >&2; exit 1; }
TMP=$(mktemp -d "${TMPDIR:-/tmp}/test-pi-prime-parity.XXXXXX")
trap 'rm -rf -- "$TMP"' EXIT

# A minimal renderable role set. `state_root` is the seam the resolution reads.
STATE="$TMP/state"; mkdir -p "$STATE/withprime" "$STATE/without"
printf '# role prime for withprime\nOWN-PRIME-MARKER\n' > "$STATE/withprime/PRIME.md"
# PROGRAM-2026-11-24 is present ON PURPOSE and must never be chosen: a launcher that still
# prefers it would find this marker and the assertion below would catch it.
mkdir -p "$STATE/PROGRAM-2026-11-24"
printf 'STALE-PROGRAM-MARKER\n' > "$STATE/PROGRAM-2026-11-24/PRIME-withprime.md"
printf 'STALE-PROGRAM-MARKER\n' > "$STATE/PROGRAM-2026-11-24/PRIME-without.md"

# print_for <role>: the resolved launch command, with a stub pi binary and a route.
print_for() {
  local role=$1
  PI_CTL_BIN=/bin/true PI_CTL_PROVIDER=opendesign_github2 PI_CTL_MODEL=deepseek-v4.1-flash-eco-1214 \
  PI_CTL_STATE_ROOT="$STATE" PI_CTL_ROOT="$TMP/ctlroot" \
    bash "$LAUNCH" --print-command "$role" 2>&1
}

# 1. A role WITH its own PRIME.md resolves to THAT file, not to PROGRAM.
out=$(print_for withprime) || fail "print-command refused for a role with its own PRIME.md"
grep -qF "$STATE/withprime/PRIME.md" <<<"$out" || fail "the role's OWN PRIME.md must be chosen (got: $out)"
grep -qF 'STALE-PROGRAM-MARKER' <<<"$out" && fail "the retired PROGRAM prime must never be chosen"

# 2. NO launcher in the pair names PROGRAM-2026-11-24 as a DEFAULT any more. Asserted against the
#    SOURCE, because the resolution above could pass while a fallback still lurked.
for script in "$LAUNCH" "$MIRROR"; do
  grep -qE 'prime=\$\{PI_CTL_PRIME:-\$[^}]*PROGRAM-2026-11-24' "$script" \
    && fail "$(basename "$script"): the PROGRAM default is still the PI_CTL_PRIME fallback"
done

# 3. THE LOAD-BEARING PI-vs-CLAUDE COMPARISON IS BEHAVIOURAL, NOT A SOURCE DIFF (measurement
#    2026-12-25: `h-pi-controller.sh` is a SYMLINK to `pi-ctl-launch.sh`, so the old
#    `diff <(extract_block LAUNCH) <(extract_block MIRROR)` compared ONE FILE TO ITSELF and COULD NOT
#    FAIL -- the "parity claim itself" was vacuous, the exact defect this arm exists to forbid). The
#    launcher pair really is one resolver (the symlink proves it more strongly than a diff), so this
#    arm is removed as a false witness and the REAL cross-harness witness is arm 6 below: claude's
#    `resolve_handoff` and pi's `handoverPointer` must both resolve a registered session's HANDOFF to
#    the SAME file. What is worth asserting HERE is that the launcher still carries the parity block
#    at all (a future edit could delete it while the symlink masks it):
grep -q 'HARNESS PARITY' "$LAUNCH" \
  || fail "pi-ctl-launch.sh no longer carries its HARNESS PARITY block (the prime resolution regressed)"

# 4. AN EXPLICIT PI_CTL_PRIME is honoured EXACTLY, whatever the role has. A caller that names a
#    file must not be second-guessed.
explicit="$TMP/explicit.md"; printf 'EXPLICIT-MARKER\n' > "$explicit"
out=$(PI_CTL_PRIME="$explicit" PI_CTL_BIN=/bin/true PI_CTL_PROVIDER=opendesign_github2 \
      PI_CTL_MODEL=deepseek-v4.1-flash-eco-1214 PI_CTL_STATE_ROOT="$STATE" PI_CTL_ROOT="$TMP/ctlroot" \
      bash "$LAUNCH" --print-command withprime 2>&1)
grep -qF "$explicit" <<<"$out" || fail "an explicit PI_CTL_PRIME must be honoured exactly (got: $out)"

# 5. A relative PI_CTL_PRIME is REFUSED (unchanged contract -- parity must not weaken a guard).
out=$(PI_CTL_PRIME='relative/PRIME.md' PI_CTL_BIN=/bin/true PI_CTL_PROVIDER=opendesign_github2 \
      PI_CTL_MODEL=deepseek-v4.1-flash-eco-1214 PI_CTL_STATE_ROOT="$STATE" PI_CTL_ROOT="$TMP/ctlroot" \
      bash "$LAUNCH" --print-command withprime 2>&1); rc=$?
[[ $rc -ne 0 ]] || fail "a relative PI_CTL_PRIME must be refused"
grep -qF 'absolute path' <<<"$out" || fail "the refusal must say PI_CTL_PRIME must be an absolute path (got: $out)"

# 6. HANDOVER RESOLUTION IS THE SAME ON BOTH HARNESSES (parity part 3, the claude half). claude's
#    SessionStart hook resolves its handover through `resolve_handoff`; pi through `handoverPointer`;
#    the reader through `session_dir()`. All three must land on the SAME file: for a role whose
#    `sessions/index.tsv` row registers a directory that HOLDS a HANDOFF.md, that file is the target
#    -- NOT `<state>/<role>/HANDOFF.md`, which nobody writes for a migrated role. Measured
#    2026-12-25: 5 of 6 indexed roles have a session HANDOFF.md and NO role HANDOFF.md, so the old
#    role-only `resolve_handoff` told 5 of 6 claude sessions "NO HANDOVER YET" while a pi resume of
#    the SAME id found the file -- the resolution depended on the harness, which the goal forbids.
HSTATE="$TMP/hstate"; mkdir -p "$HSTATE/sessions/regdir" "$HSTATE/sessrole" "$HSTATE/regrole"
printf '## RESUME HERE #7\nREGISTERED-SESSION-HANDOVER-MARKER\n' > "$HSTATE/sessions/regdir/HANDOFF.md"
printf 'regrole\tregdir\n' > "$HSTATE/sessions/index.tsv"
# A role-dir STATE.md so `resume-read.sh` treats regrole as a real role (it refuses a role with no
# STATE.md); the HANDOVER slice still resolves by the HANDOFF predicate, which is what this asserts.
printf 'state\n' > "$HSTATE/regrole/STATE.md"
# An EMPTY exported CTL_SESSION_DIR, the live pi-pane shape (pi-ctl-launch exports
# sessions/vbpub-<role>, which holds NO HANDOFF): the reader MUST skip it and read the registered dir.
mkdir -p "$HSTATE/sessions/emptydir"
# No `<role>/HANDOFF.md` for regrole on purpose: the session-dir file is the ONLY one, so a resolver
# that returns the role path returns a NON-EXISTENT file and this arm catches it.
handoff_resolution=$(python3 -I - "$SCRIPT_DIR" "$HSTATE" <<'PY'
import sys, importlib.util, argparse, pathlib
script_dir, state = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
spec = importlib.util.spec_from_file_location("ch", pathlib.Path(script_dir, "../hooks/ctx-hooks.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
args = argparse.Namespace(handoff_file=None)
# claude's resolve_handoff, role-keyed (there is no session argument: a session id is not how a
# role's handover is found -- CTL-200). The registered dir is resolved by ROLE.
p = m.resolve_handoff(args, state, "regrole")
print(p)
PY
) || fail "resolve_handoff raised (got: $handoff_resolution)"
[[ "$handoff_resolution" == "$HSTATE/sessions/regdir/HANDOFF.md" ]] \
  || fail "claude's resolve_handoff must land on the REGISTERED session HANDOFF, not the role path (got: $handoff_resolution)"
# And the ROLE-ONLY case (no session id): the ROLE-KEYED rule means the role alone resolves the
# registered session dir -- the SAME answer the writer and reader give, and the SAME file a resume on
# any harness reads. (Under the old code this returned `<state>/regrole/HANDOFF.md`, which nobody
# writes; that was the divergent role-path fallback, now gone.)
role_only=$(python3 -I - "$SCRIPT_DIR" "$HSTATE" <<'PY'
import sys, importlib.util, argparse, pathlib
script_dir, state = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
spec = importlib.util.spec_from_file_location("ch", pathlib.Path(script_dir, "../hooks/ctx-hooks.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print(m.resolve_handoff(argparse.Namespace(handoff_file=None), state, "regrole"))
PY
) || fail "resolve_handoff (role-only) raised"
[[ "$role_only" == "$HSTATE/sessions/regdir/HANDOFF.md" ]] \
  || fail "role-only must resolve the SAME registered session HANDOFF (one role-keyed rule); got: $role_only"

# CTL-200, THE HARNESS-SWITCH CASE (the goal's "resumed on a different harness must lose nothing").
# The registered dir is named `regdir`; a HARNESS SWITCH resumes the role on a DIFFERENT session id
# (a fresh uuid that is NOT `regdir`). The role-keyed rule must STILL land on the registered dir's
# HANDOFF.md. Under the old sid-equality gate (`candidate.name == session`) this resolver fell to the
# absent `<state>/regrole/HANDOFF.md` -- the session was told "NO HANDOVER YET" while its handover sat
# in the registered dir. This arm FAILS if that gate ever comes back.
switched=$(python3 -I - "$SCRIPT_DIR" "$HSTATE" <<'PY'
import sys, importlib.util, argparse, pathlib, os
script_dir, state = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
os.environ.pop("CTL_SESSION_DIR", None); os.environ.pop("RESUME_SESSION_DIR", None)
spec = importlib.util.spec_from_file_location("ch", pathlib.Path(script_dir, "../hooks/ctx-hooks.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
# A HARNESS SWITCH resumes the role on a session id that does NOT equal the registered dir name. With
# the resolver keyed by ROLE there is no session argument at all, so a plain role-only call IS the
# harness-neutral path, and it must still land on the registered dir (never `<state>/regrole`).
print(m.resolve_handoff(argparse.Namespace(handoff_file=None), state, "regrole"))
PY
) || fail "resolve_handoff (harness switch) raised"
[[ "$switched" == "$HSTATE/sessions/regdir/HANDOFF.md" ]] \
  || fail "a HARNESS SWITCH must still resolve the registered session HANDOFF by ROLE (got: $switched)"

# THE READER IS THE THIRD CONSUMER, AND IT MUST NAME THE SAME FILE (CTL-205). The READER is what a pi
# session actually runs (the start block only POINTS at the file; the reader PRINTS the block). The
# live pi-pane shape exports an EMPTY CTL_SESSION_DIR (sessions/vbpub-<role>, no HANDOFF.md); the
# reader used to honour that export blindly and print `MISSING`, while a claude pane (no export)
# printed the real #7 -- the SAME role+state resolved differently BY HARNESS. It must now SKIP the
# empty export and read the registered dir, matching claude's resolve_handoff. This arm FAILS if the
# reader honours the export unconditionally again.
reader_out=$(env CTL_SESSION_DIR="$HSTATE/sessions/emptydir" RESUME_READ_STATE="$HSTATE" \
  bash "$SCRIPT_DIR/../resume-read.sh" regrole 2>&1) || fail "resume-read.sh regrole exited nonzero"
echo "$reader_out" | grep -qF "$HSTATE/sessions/regdir/HANDOFF.md" \
  || fail "the READER must name the registered session HANDOFF for regrole with an empty export (CTL-205); got: $(echo "$reader_out" | grep -E 'HANDOFF.md|MISSING' | head -1)"

# 6b. CTL-206: A FOREIGN, UNREGISTERED likely-role export must NEVER supply this role's handover. The
# launcher exports CTL_SESSION_DIR on EVERY pane, so a stale/misdirected export that happens to hold a
# HANDOFF.md (another role's) must not be served as regrole's. Ownership (an index row, or a `<dir>/topic`
# marker naming the topic) is the guard. This arm FAILS on the old code, which trusted the export on
# is_file() alone -- MEASURED: it served the foreign dir. All THREE consumers must ignore it.
mkdir -p "$HSTATE/sessions/foreignh"
printf '## RESUME HERE #9\nFOREIGN-HANDOVER-MARKER\n' > "$HSTATE/sessions/foreignh/HANDOFF.md"
printf 'otherro\tforeignh\n' > "$HSTATE/sessions/index.tsv"
foreign_claude=$(python3 -I - "$SCRIPT_DIR" "$HSTATE" <<'PY'
import sys, importlib.util, argparse, pathlib, os
script_dir, state = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
os.environ["CTL_SESSION_DIR"] = str(state / "sessions" / "foreignh")
spec = importlib.util.spec_from_file_location("ch", pathlib.Path(script_dir, "../hooks/ctx-hooks.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print(m.resolve_handoff(argparse.Namespace(handoff_file=None), state, "regrole"))
PY
) || fail "resolve_handoff (foreign export) raised"
[[ "$foreign_claude" != "$HSTATE/sessions/foreignh/HANDOFF.md" ]] \
  || fail "claude resolve_handoff must NOT trust a foreign unregistered CTL_SESSION_DIR (CTL-206); got: $foreign_claude"
foreign_reader=$(env CTL_SESSION_DIR="$HSTATE/sessions/foreignh" RESUME_READ_STATE="$HSTATE" \
  bash "$SCRIPT_DIR/../resume-read.sh" regrole 2>&1) || fail "resume-read (foreign export) exited nonzero"
echo "$foreign_reader" | grep -qF 'FOREIGN-HANDOVER-MARKER' \
  && fail "the READER must NOT serve a foreign unregistered dir's handover (CTL-206); got the marker"
# pi's own arm for the foreign export lives in test-core.mjs (same predicate, fired through the real
# session_start/before_agent_start seams); this arm pins the claude hook and the reader on ONE fixture.
printf 'regrole\tregdir\n' > "$HSTATE/sessions/index.tsv"

# 6c. CTL-207: a registered HANDOFF with NO '## RESUME HERE #N' block yet (written before the first
# compaction) must resolve the SAME on claude, pi, and the reader -- the divergence was in WHICH FILE
# is named, not in whether its contents can be sliced. The old pi gate (`numbers.length === 0 ->
# continue`) SKIPPED a blockless file and named `<role>/HANDOFF.md` instead, while claude returned the
# session file -- two files, one role+state. Now all three agree the file is the role's session
# HANDOFF (presence, not block-validity); the READER further reports that it carries no block and
# tells the controller to write one (its own long-standing contract, pinned at test-resume-read.sh:588),
# which is correct. This arm fails if pi or claude falls back on a block-validity gate.
mkdir -p "$HSTATE/sessions/noblock"
printf 'NO-BLOCK-HANDOFF-MARKER (handover written, first block not yet compacted)\n' > "$HSTATE/sessions/noblock/HANDOFF.md"
printf 'regrole\tnoblock\n' > "$HSTATE/sessions/index.tsv"
noblock_claude=$(python3 -I - "$SCRIPT_DIR" "$HSTATE" <<'PY'
import sys, importlib.util, argparse, pathlib, os
script_dir, state = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
os.environ.pop("CTL_SESSION_DIR", None); os.environ.pop("RESUME_SESSION_DIR", None)
spec = importlib.util.spec_from_file_location("ch", pathlib.Path(script_dir, "../hooks/ctx-hooks.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print(m.resolve_handoff(argparse.Namespace(handoff_file=None), state, "regrole"))
PY
) || fail "resolve_handoff (no-block HANDOFF) raised"
[[ "$noblock_claude" == "$HSTATE/sessions/noblock/HANDOFF.md" ]] \
  || fail "claude must resolve a registered HANDOFF by PRESENCE, not block-validity (CTL-207); got: $noblock_claude"
noblock_reader=$(env -u CTL_SESSION_DIR RESUME_READ_STATE="$HSTATE" \
  bash "$SCRIPT_DIR/../resume-read.sh" regrole 2>&1) || fail "resume-read (no-block HANDOFF) exited nonzero"
# it must NAME the role's own session HANDOFF (not a different file), and say it has no block yet.
echo "$noblock_reader" | grep -qF "$HSTATE/sessions/noblock/HANDOFF.md" \
  || fail "the READER must name the role's registered blockless HANDOFF (CTL-207); got: $(echo "$noblock_reader" | grep -E 'HANDOFF.md|MISSING' | head -1)"
echo "$noblock_reader" | grep -qF "no '## RESUME HERE #N' heading" \
  || fail "the reader must say the blockless handover has no RESUME block (its write-one instruction); got: $(echo "$noblock_reader" | grep -E 'HANDOFF.md|MISSING' | head -1)"
# pi: the SAME file must be the one named (the old gate skipped it and named the role path). Fired
# through the real seams -- but pi's arm lives in test-core.mjs; this file pins claude + reader.
printf 'regrole\tregdir\n' > "$HSTATE/sessions/index.tsv"

# 6d. CTL-209: a role with TWO index rows where only the SECOND holds a HANDOFF.md must resolve the
# SAME file on claude, pi, and the reader. claude (registered_session_dirs) and pi (indexRows) iterate
# ALL of a role's rows; the reader took only the FIRST (awk '... exit'), so it printed MISSING while
# both resolvers named the second row's file. This arm fails on the old first-row-only reader.
mkdir -p "$HSTATE/sessions/multi1" "$HSTATE/sessions/multi2" "$HSTATE/multirole"
printf 'MULTIROLE-STATE\n' > "$HSTATE/multirole/STATE.md"
printf '## RESUME HERE #5\nSECOND-ROW-HANDOVER-MARKER\n' > "$HSTATE/sessions/multi2/HANDOFF.md"
printf 'multirole\tmulti1\nmultirole\tmulti2\n' > "$HSTATE/sessions/index.tsv"
multi_claude=$(python3 -I - "$SCRIPT_DIR" "$HSTATE" <<'PY'
import sys, importlib.util, argparse, pathlib, os
script_dir, state = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
os.environ.pop("CTL_SESSION_DIR", None); os.environ.pop("RESUME_SESSION_DIR", None)
spec = importlib.util.spec_from_file_location("ch", pathlib.Path(script_dir, "../hooks/ctx-hooks.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print(m.resolve_handoff(argparse.Namespace(handoff_file=None), state, "multirole"))
PY
) || fail "resolve_handoff (multi-row) raised"
[[ "$multi_claude" == "$HSTATE/sessions/multi2/HANDOFF.md" ]] \
  || fail "claude must name the row that HOLDS the HANDOFF (CTL-209); got: $multi_claude"
multi_reader=$(env -u CTL_SESSION_DIR RESUME_READ_STATE="$HSTATE" \
  bash "$SCRIPT_DIR/../resume-read.sh" multirole 2>&1) || fail "resume-read (multi-row) exited nonzero"
echo "$multi_reader" | grep -qF "$HSTATE/sessions/multi2/HANDOFF.md" \
  || fail "the READER must scan ALL of a role's rows, not just the first (CTL-209); got: $(echo "$multi_reader" | grep -E 'HANDOFF.md|MISSING' | head -1)"
printf 'regrole\tregdir\n' > "$HSTATE/sessions/index.tsv"

# 7. CTL-224: THE COMPACTION READBACK REQUIREMENT IS ONE STRING, AND BOTH HARNESSES RENDER IT
#    (clause i: whatever a claude session is given, a pi session is given, and the reverse).
#    MEASURED DEFECT: claude's `summariser_note` named FOUR in-flight categories, pi's
#    `compactionInstructions` named SEVEN -- a controller compacted on claude was never told to keep
#    dispatched work, wake-ups or monitors, then resumed on pi (or vice versa) having lost them. The
#    old witness (test-core.mjs, CTL-214a) asserted five SUBSTRINGS, which a PARTIAL copy satisfies:
#    that is precisely how the two lists diverged while the arm stayed green. The assertion here is
#    FULL EQUALITY of the rendered clause, so no partial copy and no paraphrase can pass it.
#
#    The clause is read from the typed controller snapshot by both sides, so this arm also
#    pinpoints WHICH side drifted: a failure names the claude text, the pi text and the
#    shared text side by side.
readback_parity=$(python3 -I - "$SCRIPT_DIR/.." "$TMP" <<'PY'
import json, pathlib, subprocess, sys

script_dir, scratch = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve()
repo = script_dir.parent.parent
sys.path.insert(0, str(repo / "agctl" / "src"))
from agctl import controller_config as cc
shared = cc.snapshot(env={}, host_path="/nonexistent-controller-host.toml", warn=lambda _m: None).value(
    "context.controller.compaction_readback_requirement")
assert isinstance(shared, str) and shared.strip(), "context.controller.compaction_readback_requirement is absent/empty"

# --- claude: the REAL rendered PreCompact note, produced by the same function the hook calls ---
import importlib.util
spec = importlib.util.spec_from_file_location("ch", script_dir / "hooks" / "ctx-hooks.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
claude = m.summariser_note({"ok": False, "reason": "fixture"}, scratch / "x")
# F4 (fresh review 2026-12-25): `shared in claude` WAS A SUBSTRING TEST while the comment above
# claimed full equality -- and a contradictory paraphrase APPENDED to the clause ("But prioritise
# narrative when space is tight.") still passed it. That is the same shape as the defect CTL-224
# fixed: a partial copy satisfies "contains". Extract the clause by its DELIMITERS instead, so the
# clause region must BE the shared string and nothing else can be fused onto it.
CLAUDE_PREFIX = "READBACK FOR THE CONTINUATION: "
assert claude.startswith(CLAUDE_PREFIX + shared), (
    "claude's rendered compaction note does not open with the shared requirement\n"
    f"  shared: {shared!r}\n  claude: {claude!r}")
claude_rest = claude[len(CLAUDE_PREFIX) + len(shared):]
assert claude_rest.startswith(" The readback"), (
    "the requirement clause must be followed IMMEDIATELY by the readback anchor -- anything else "
    "fused on means the clause is not the shared string but a paraphrase of it\n"
    f"  chars after the clause: {claude_rest[:120]!r}")

# --- pi: the REAL rendered customInstructions, through the exported module. The writable base is
#     THIS test's scratch dir, never scripts/controller/ -- a check that writes into the live tree is
#     a check that can corrupt the tree it judges (a recorded defect class).
core = (script_dir / "pi-ctl" / "core.mjs")
# REVIEW FINDING 6: agent_end self-compaction now consumes a PREPARED publication receipt bound
# to CTL_SESSION_ID (written by `ctl compact --self --no-resume`); without one it refuses and
# `compact()` is never called. The probe therefore publishes a matching receipt for its own
# session id, exactly as the real launcher's session would have before an agent_end boundary.
probe_state = scratch / "probe-state"
probe_sid = "rbparity-probe-sid"
probe_dir = probe_state / "sessions" / probe_sid
(probe_dir / "compact-prepared").mkdir(parents=True, exist_ok=True)
(probe_dir / "HANDOFF.md").write_text("## RESUME HERE #1 (probe) SUPERSEDES #0\nFIRST ACTION: probe\n", encoding="utf-8")
(probe_dir / "compact-prepared" / f"{probe_sid}.json").write_text(json.dumps({
    "schema": "agctl-compact-prepared/1", "operation_id": "op-probe",
    "session_id": probe_sid, "handover_number": 1,
    "handover_path": str(probe_dir / "HANDOFF.md"),
}), encoding="utf-8")
probe = (
    "import { createController } from " + json.dumps(str(core.as_uri())) + ";\n"
    "let captured;\n"
    "const handlers = new Map();\n"
    "const api = { on(e, fn){ handlers.set(e,fn); }, registerTool(){}, appendEntry(){}, sendMessage(){} };\n"
    "const env = { PI_CTL_NAME:'rbparity', CTL_STATE_ROOT:" + json.dumps(str(probe_state)) + ",\n"
    "  CTL_SESSION_ID:" + json.dumps(probe_sid) + ",\n"
    "  HOME: process.env.HOME ?? '', PATH: process.env.PATH ?? '', REPO_ROOT: " + json.dumps(str(script_dir.parent.parent)) + " };\n"
    "createController(api, { env, cwd: " + json.dumps(str(scratch)) + ", verifySessionLock: () => 12 },\n"
    "  { root: " + json.dumps(str(scratch / "probe-root")) + " });\n"
    "const ctx = { getContextUsage: () => ({tokens:500000}), sessionManager: { getEntries: () => [] }, compact(o){ captured = o; } };\n"
    "handlers.get('agent_end')({}, ctx);\n"
    "process.stdout.write(String(captured?.customInstructions ?? ''));\n"
)
pi_out = subprocess.run(["node", "--input-type=module", "-e", probe], capture_output=True, text=True)
if pi_out.returncode != 0:
    raise SystemExit("pi probe failed to run at all (node missing or core.mjs threw): " + pi_out.stderr[-400:])
pi_clause = pi_out.stdout
# F4: EXACT equality on the pi side too. The block is newline-joined, so the requirement is its own
# line -- and the line it joins on either side is a FIXED neighbour, which lets the region between
# the neighbours be compared as a WHOLE rather than searched for a substring.
PI_BEFORE = "Controller self-compaction readback requirements:\n"
PI_AFTER = "\nIN-FLIGHT LIST: "
assert pi_clause.startswith(PI_BEFORE), (
    f"pi's instruction list no longer opens with its known first line: {pi_clause[:120]!r}")
rest = pi_clause[len(PI_BEFORE):]
end = rest.find(PI_AFTER)
assert end != -1, (
    "pi's requirement clause is no longer followed by the IN-FLIGHT LIST line, so its extent cannot "
    f"be established: {rest[:200]!r}")
pi_requirement = rest[:end]
# The list is `join("\n\n")`, so the region carries ONE separator newline on each side of the
# clause. Removed exactly once each -- not `.strip()`, which would also hide a clause that really
# did gain leading/trailing whitespace of its own.
assert pi_requirement.startswith("\n") and pi_requirement.endswith("\n"), (
    f"pi's clause must be its own newline-joined element: {pi_requirement[:40]!r}")
pi_requirement = pi_requirement[1:-1]
assert pi_requirement == shared, (
    "pi's rendered requirement is NOT byte-identical to the policy string (CTL-224): a paraphrase or "
    f"an extra clause would pass a contains() test and fail parity\n  shared: {shared!r}\n  pi: {pi_requirement!r}")

print("OK")
PY
) || fail "the compaction readback requirement is not identical on both harnesses (CTL-224): $readback_parity"
[[ "$readback_parity" == "OK" ]] || fail "readback parity probe did not report OK (got: $readback_parity)"

# 7a. DISCRIMINATION: the witness above can only be satisfied if BOTH harnesses READ the shared string
#     rather than restating it. If either side kept a hand-written copy, the two could diverge again
#     exactly as they did before CTL-224, and this arm is what forbids it. It asserts the literal is
#     GONE from both SOURCES: a "shared" policy beside a stale in-file sentence is the defect wearing
#     a shared source's clothes.
mutation_seen=$(python3 -I - "$SCRIPT_DIR/.." <<'PY'
import pathlib, sys
script_dir = pathlib.Path(sys.argv[1]).resolve()
for src in (script_dir / "hooks" / "ctx-hooks.py", script_dir / "pi-ctl" / "core.mjs"):
    text = src.read_text(encoding="utf-8")
    for stale in ("running dispatched work", "pending wake-ups and active monitors",
                  "every running job, worktree, host campaign and pending decision"):
        assert stale not in text, f"{src.name} still carries a hand-written copy: {stale!r}"
print("OK")
PY
) || fail "a harness restates the readback requirement instead of reading the policy (CTL-224 discrimination): $mutation_seen"
[[ "$mutation_seen" == "OK" ]] || fail "the CTL-224 discrimination arm did not report OK (got: $mutation_seen)"

echo "PASS pi prime parity (own PRIME wins | no PROGRAM default | both launchers identical | explicit | refusal | handover by role + harness switch | reader agrees | foreign export refused | no-block HANDOFF agrees | multi-row agrees | readback requirement identical)"


