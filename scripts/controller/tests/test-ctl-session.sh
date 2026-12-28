#!/usr/bin/env bash
# Tests for `ctl session` (CTL-168): derive WHICH role this session is, what the reader will serve,
# and what --apply does. Every case runs on a THROWAWAY state root -- never the live estate, because
# a test that writes to a live controller directory is how a green run damages real state.
set -uo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
UNDER_TEST=${CTL_SESSION_SCRIPT:-$SCRIPT_DIR/../ctl-session.py}

pass=0
fail=0
ok() { printf 'PASS ctl-session: %s\n' "$1"; pass=$((pass + 1)); }
no() { printf 'FAIL ctl-session: %s\n' "$1"; fail=$((fail + 1)); }
contains() { case $1 in *"$2"*) return 0 ;; *) return 1 ;; esac; }

# A fake estate, fresh per case: <root>/sessions/index.tsv + role dirs, built by the case itself.
# (CTL-186: `UNDER_TEST` takes the same override seam the other lanes' tests use, so a mutant of
# `ctl-session.py` is judged by THIS file rather than by a hard-coded live path.)
root() {
  local dir
  dir=$(mktemp -d)
  printf '%s\n' "$dir"
}

# ctl_session <root> [args...] -- run the verb against a fake root, capture stdout+stderr.
# HERMETIC (CTL-170): every call SCRUBS the ambient carriers. A test that inherits `CTX_TOPIC` from
# the live pane it is running in passes or fails depending on whose terminal ran it -- measured: a
# pane with `CTX_TOPIC` set turned case 1 from UNCONFIGURED into `role: <that topic>`.
ctl_session() {
  local dir=$1
  shift
  env -u CTX_TOPIC -u PI_CTL_NAME -u CTX_MAIN_CONTROLLER python3 "$UNDER_TEST" --state-dir "$dir" "$@" 2>&1
}

# --- 1. UNCONFIGURED: no carrier at all names the candidates and NEVER picks a role ---------
R=$(root)
mkdir -p "$R/alpha" "$R/beta"
printf 'alpha state\n' > "$R/alpha/STATE.md"
printf 'beta state\n' > "$R/beta/STATE.md"
out=$(ctl_session "$R" --session 00000000-0000-0000-0000-000000000000)
if contains "$out" "UNCONFIGURED" && contains "$out" "alpha" && contains "$out" "beta" &&
  ! contains "$out" "role: alpha"; then
  ok "no carrier is UNCONFIGURED and lists candidates (never guesses)"
else
  no "unconfigured path did not name candidates and refuse to pick one: $out"
fi

# --- 2. THE DERIVED ROLE RESOLVES, and a candidate list is not a role --------------------
out=$(ctl_session "$R" --topic alpha --session 11111111-1111-1111-1111-111111111111)
if contains "$out" "role: alpha" && contains "$out" "STATE: present"; then
  ok "--role resolves the role and reports its STATE"
else
  no "--role did not resolve: $out"
fi

# --- 3. THE READER'S GEOMETRY: a registered session dir owns STATE/HANDOFF/DECISIONS --------
R=$(root)
mkdir -p "$R/alpha" "$R/sessions/s-1"
printf 'role dir state\n' > "$R/alpha/STATE.md"
printf 'session state\n' > "$R/sessions/s-1/STATE.md"
printf 'alpha\ts-1\n' > "$R/sessions/index.tsv"
out=$(ctl_session "$R" --topic alpha --session s-1)
if contains "$out" "$R/sessions/s-1" && contains "$out" "session-index"; then
  ok "a registered session directory with STATE.md is the state base (the reader's rule)"
else
  no "the registered session directory did not become the state base: $out"
fi
# The SAME estate with the session row REMOVED falls back to the role directory: both ways.
R=$(root)
mkdir -p "$R/alpha" "$R/sessions/s-1"
printf 'role dir state\n' > "$R/alpha/STATE.md"
printf 'session state\n' > "$R/sessions/s-1/STATE.md"
out=$(ctl_session "$R" --topic alpha --session s-1)
if contains "$out" "$R/alpha" && contains "$out" "role-directory"; then
  ok "without an index row the ROLE directory is the state base (control case)"
else
  no "without a row the role directory was not used: $out"
fi

# --- 4. THE PLAN IS ALWAYS THE ROLE DIRECTORY, even when the session dir owns STATE ----------
R=$(root)
mkdir -p "$R/alpha" "$R/sessions/s-1"
printf 'role dir state\n' > "$R/alpha/STATE.md"
printf 'session state\n' > "$R/sessions/s-1/STATE.md"
printf 'the plan\n' > "$R/alpha/plan.yaml"
printf 'alpha\ts-1\n' > "$R/sessions/index.tsv"
out=$(ctl_session "$R" --topic alpha --session s-1)
if contains "$out" "PLAN: present at $R/alpha/plan.yaml"; then
  ok "the plan is read from the ROLE directory even when a session dir owns STATE (AGC-43)"
else
  no "the plan was not read from the role directory: $out"
fi

# --- 5. NO SHARED PRIME ANY MORE; a role's OWN prime is the only one ------------------------
# INVERTED DELIBERATELY (2026-12-24, PROGRAM retirement). This arm required the report to name a
# shared programme prime as STALE and tell the role to render its own. That directory is retired and
# the reader serves ONLY `<role>/PRIME.md`, so the report no longer looks for a shared one at all.
# The fixture still CREATES the programme directory and its marker (positive control): if the report
# ever consulted it, 'stale shared' would come back and this arm would fail.
R=$(root)
mkdir -p "$R/alpha" "$R/PROGRAM-2026-11-24"
printf 'role dir state\n' > "$R/alpha/STATE.md"
printf '# stale shared\n' > "$R/PROGRAM-2026-11-24/PRIME-alpha.md"
out=$(ctl_session "$R" --topic alpha)
if ! contains "$out" "stale shared"; then
  ok "PROGRAM-2026-11-24 is retired: the report never names a shared programme prime"
else
  no "the report still consulted the retired programme directory: $out"
fi
printf '# own prime\n' > "$R/alpha/PRIME.md"
out=$(ctl_session "$R" --topic alpha)
if contains "$out" "this role's own PRIME"; then
  ok "a role's own PRIME is reported as winning (CTL-167)"
else
  no "the own prime did not win in the report: $out"
fi

# --- 6. --APPLY creates STATE + prime + record, and is IDEMPOTENT --------------------------
R=$(root)
SID=22222222-2222-2222-2222-222222222222
out=$(ctl_session "$R" --topic gamma --session "$SID" --owns 'gamma/**' --apply)
if contains "$out" "STATE created from the skeleton" && contains "$out" "PRIME rendered" &&
  contains "$out" "role recorded"; then
  ok "--apply creates the STATE, renders the prime and records the role"
else
  no "--apply did not create everything: $out"
fi
if [[ $(cat "$R/sessions/$SID/topic") == gamma ]]; then
  ok "the topic record names the topic"
else
  no "the topic record is wrong: $(cat "$R/sessions/$SID/topic" 2>&1)"
fi
out=$(ctl_session "$R" --topic gamma --session "$SID" --owns 'gamma/**' --apply)
if contains "$out" "STATE kept" && contains "$out" "PRIME kept" && contains "$out" "role recorded"; then
  ok "a second --apply keeps everything (idempotent, never overwrites)"
else
  no "the second --apply rewrote something: $out"
fi

# --- 7. A DIFFERING RECORD IS REFUSED unless --replace-record --------------------------------
R=$(root)
mkdir -p "$R/sessions/$SID"
printf 'delta\n' > "$R/sessions/$SID/topic"
out=$(ctl_session "$R" --topic epsilon --session "$SID" --apply)
if contains "$out" "refusing to rewrite it" && contains "$out" "delta"; then
  ok "a record naming another role is refused, and the refusal names it"
else
  no "a differing record was not refused: $out"
fi
if [[ $(cat "$R/sessions/$SID/topic") == delta ]]; then
  ok "the refused rewrite left the record untouched"
else
  no "the refused rewrite changed the record: $(cat "$R/sessions/$SID/topic")"
fi
out=$(ctl_session "$R" --topic epsilon --session "$SID" --apply --replace-record)
if contains "$out" "role recorded" && [[ $(cat "$R/sessions/$SID/topic") == epsilon ]]; then
  ok "--replace-record rewrites it when stated deliberately"
else
  no "--replace-record did not rewrite: $out"
fi

# --- 8. NOTHING IS WRITTEN WITHOUT --apply -------------------------------------------------
R=$(root)
mkdir -p "$R/alpha"
printf 'role dir state\n' > "$R/alpha/STATE.md"
before=$(find "$R" -type f | sort)
out=$(ctl_session "$R" --topic gamma --session 33333333-3333-3333-3333-333333333333)
after=$(find "$R" -type f | sort)
if [[ $before == "$after" ]] && contains "$out" "Nothing was written"; then
  ok "a report without --apply writes nothing"
else
  no "a report without --apply changed the tree"
fi

# --- 9. THE RECORDED CARRIER: no --role, no env, but a record on disk resolves --------------
R=$(root)
mkdir -p "$R/alpha" "$R/sessions/$SID"
printf 'role dir state\n' > "$R/alpha/STATE.md"
printf 'alpha\n' > "$R/sessions/$SID/topic"
out=$(env -u CTX_TOPIC -u PI_CTL_NAME python3 "$UNDER_TEST" --state-dir "$R" --session "$SID" 2>&1)
if contains "$out" "role: alpha" && contains "$out" "recorded session role"; then
  ok "a recorded topic resolves with NO env carrier and NO --topic"
else
  no "the recorded carrier did not resolve: $out"
fi

# --- 10. AN EXPLICIT CARRIER BEATS A RECORD (a launcher states a fact) ---------------------
R=$(root)
mkdir -p "$R/alpha" "$R/beta" "$R/sessions/$SID"
printf 'a\n' > "$R/alpha/STATE.md"
printf 'b\n' > "$R/beta/STATE.md"
printf 'alpha\n' > "$R/sessions/$SID/topic"
out=$(env -u PI_CTL_NAME CTX_TOPIC=beta python3 "$UNDER_TEST" --state-dir "$R" --session "$SID" 2>&1)
if contains "$out" "role: beta" && contains "$out" "CTX_TOPIC env"; then
  ok "CTX_TOPIC beats a recorded topic (a launcher's statement wins)"
else
  no "CTX_TOPIC did not beat the record: $out"
fi

# --- 10b. TOPIC-ONLY RENAME: the REMOVED legacy carriers have NO effect --------------------
# A `CTX_ROLE` env carrier is IGNORED (the recorded topic decides, and `--topic`'s source label
# is the only env source that can win), and a legacy `<session>/role` marker is IGNORED (no
# topic resolved at all -> UNCONFIGURED). Without these arms the rename could be silently reverted.
out=$(env -u CTX_TOPIC -u PI_CTL_NAME CTX_ROLE=beta python3 "$UNDER_TEST" --state-dir "$R" --session "$SID" 2>&1)
if contains "$out" "role: alpha" && ! contains "$out" "CTX_ROLE"; then
  ok "legacy CTX_ROLE env is IGNORED (the recorded topic decides)"
else
  no "legacy CTX_ROLE still had an effect: $out"
fi
R=$(root)
mkdir -p "$R/alpha" "$R/legacy" "$R/sessions/$SID"
printf 'a\n' > "$R/alpha/STATE.md"
printf 'l\n' > "$R/legacy/STATE.md"
printf 'legacy\n' > "$R/sessions/$SID/role"
out=$(env -u CTX_TOPIC -u PI_CTL_NAME python3 "$UNDER_TEST" --state-dir "$R" --session "$SID" 2>&1)
if contains "$out" "UNCONFIGURED"; then
  ok "a legacy <session>/role marker is IGNORED (no topic resolved -> UNCONFIGURED)"
else
  no "a legacy <session>/role marker still resolved: $out"
fi
# and the controller-namespace `--role` flag is REFUSED by the parser now (argparse exits 2)
out=$(env -u CTX_TOPIC -u PI_CTL_NAME python3 "$UNDER_TEST" --state-dir "$R" --role alpha 2>&1)
if contains "$out" "unrecognized arguments"; then
  ok "the controller-namespace --role flag is REFUSED (only --topic remains)"
else
  no "the removed --role flag was still accepted: $out"
fi

# --- 11. A REFUSED --apply WRITES NOTHING (the earlier version created the role FIRST) --------
R=$(root)
SID2=44444444-4444-4444-4444-444444444444
mkdir -p "$R/sessions/$SID2"
printf 'delta\n' > "$R/sessions/$SID2/topic"
before=$(find "$R" | sort)
ctl_session "$R" --topic epsilon --session "$SID2" --apply >/dev/null 2>&1
after=$(find "$R" | sort)
if [[ $before == "$after" ]]; then
  ok "a refused --apply leaves the tree EXACTLY as it was (validated before any write)"
else
  no "a refused --apply wrote something: $(diff <(printf '%s' "$before") <(printf '%s' "$after") | head -3)"
fi

# --- 12. ESTATE DIRECTORIES ARE NOT ROLES (project_roles excludes them, so --apply must too) --
for reserved in sessions handovers PROGRAM-2026-11-24; do
  R=$(root)
  out=$(ctl_session "$R" --topic "$reserved" --session 55555555-5555-5555-5555-555555555555 --apply)
  if contains "$out" "not a controller role"; then
    ok "refuses to create a role inside the estate directory '$reserved'"
  else
    no "accepted '$reserved' as a role: $out"
  fi
done

[[ $fail -eq 0 ]] || exit 1

# --- 13. CTL_SESSION_DIR IS HONOURED ONLY WHEN IT IS THE ROLE'S REGISTERED ROW (CTL-206, 4th consumer) --
# The report used to honour the export UNCONDITIONALLY, citing "the reader honours it before the index".
# CTL-205/206 made the READER refuse an export that is not one of the role's own `sessions/index.tsv`
# rows, because `pi-ctl-launch.sh:340` exports a fresh UNREGISTERED `sessions/<id>` on every pi pane.
# Two arms, because each fails on a different wrong implementation: (a) the export IS the role's
# registered row -> honoured, named CTL_SESSION_DIR; (b) the export is NOT registered -> refused, the
# role's own directory wins -- the exact case the old unconditional honour got wrong (measured on a
# fixture: reader opened `sessions/reg-5678/HANDOFF.md` #3 while the report said `state_base=ext-1234`).
R=$(root)
mkdir -p "$R/alpha" "$R/sessions/pi-row" "$R/sessions/stray-export"
printf 'a\n' > "$R/alpha/STATE.md"
printf 'pi state\n' > "$R/sessions/pi-row/STATE.md"
printf 'stray\n' > "$R/sessions/stray-export/STATE.md"
printf 'alpha\tpi-row\n' > "$R/sessions/index.tsv"
out=$(CTL_SESSION_DIR="$R/sessions/pi-row" env -u CTX_TOPIC -u PI_CTL_NAME \
  python3 "$UNDER_TEST" --state-dir "$R" --topic alpha 2>&1)
if contains "$out" "$R/sessions/pi-row" && contains "$out" "CTL_SESSION_DIR"; then
  ok "CTL_SESSION_DIR is the base when it IS the role's registered index row (CTL-206)"
else
  no "a registered CTL_SESSION_DIR was not honoured: $out"
fi
out=$(CTL_SESSION_DIR="$R/sessions/stray-export" env -u CTX_TOPIC -u PI_CTL_NAME \
  python3 "$UNDER_TEST" --state-dir "$R" --topic alpha 2>&1)
if contains "$out" "$R/alpha" && ! contains "$out" "$R/sessions/stray-export"; then
  ok "an UNREGISTERED CTL_SESSION_DIR is refused; the role's own dir wins (CTL-206, as the reader does)"
else
  no "an unregistered CTL_SESSION_DIR was honoured (the reader would refuse it): $out"
fi
rm -rf -- "$R" 2>/dev/null

# --- 14. CTL-186: `main` reports the PRIME IT ACTUALLY READS, and the shared file is a FALLBACK --
# The report called the programme file main's OWN prime ("the shared PRIME-main-controller.md"), and
# `if role != "main"` meant `main` could never be told it was reading a stale shared prime -- so the
# one warning this report exists to give was structurally impossible for main. Three arms, because
# each fails on a different wrong implementation: (a) own file present -> the OWN path is named;
# (b) own file absent, shared present -> the STALE wording, naming the shared path, is printed;
# (c) neither -> "NONE (own or shared)" and the render advice, not a path that does not exist.
R=$(root)
mkdir -p "$R/main" "$R/PROGRAM-2026-11-24"
printf 'state\n' > "$R/main/STATE.md"
printf '## 1. A\n## 2. B\n## 3. C\n' > "$R/PROGRAM-2026-11-24/PROGRAM.md"
printf 'SHARED\n' > "$R/PROGRAM-2026-11-24/PRIME-main-controller.md"
# INVERTED (2026-12-24, PROGRAM retirement): arm (b) used to require the STALE-shared warning and
# the shared path. The shared fallback no longer exists, so (b) now requires the OPPOSITE, with the
# same fixture as a positive control: the PROGRAM prime is ON DISK above, so naming it would fail.
out=$(ctl_session "$R" --topic main)
if ! contains "$out" "stale" && ! contains "$out" "PROGRAM-2026-11-24/PRIME-main-controller.md"; then
  ok "CTL-186(b): a main with no own prime is NOT handed the retired shared one"
else
  no "CTL-186(b): the report still named the retired shared prime: $out"
fi
printf 'OWN\n' > "$R/main/PRIME.md"
out=$(ctl_session "$R" --topic main)
if contains "$out" "PRIME: " && contains "$out" "$R/main/PRIME.md" && contains "$out" "this role's own PRIME"; then
  ok "CTL-186(a): main's OWN PRIME.md is reported as its own"
else
  no "CTL-186(a): main's own prime was not reported as its own: $out"
fi
rm -f "$R/main/PRIME.md" "$R/PROGRAM-2026-11-24/PRIME-main-controller.md"
out=$(ctl_session "$R" --topic main)
# Assert the PRIME LINE specifically, not a bare `MISSING`: `MISSING` also appears in the PLAN line
# of EVERY report (`PLAN: MISSING at …`), so `contains MISSING` was GREEN REGARDLESS of the PRIME row
# it was written to pin (measured 2026-12-25 by review -- the arm was vacuous). The exact absent-prime
# text is `PRIME: NONE (own or shared) -- render one with …`.
if contains "$out" "PRIME: NONE (own or shared)"; then
  ok "CTL-186(c): with neither prime, the PRIME line says NONE rather than naming a missing path"
else
  no "CTL-186(c): the PRIME line was not 'NONE (own or shared)': $out"
fi
rm -rf -- "$R" 2>/dev/null

# --- 15. CTL-188: the reporter resolves a main's PRIME exactly as the reader does -----------------
# The reader serves `<state>/<role>/PRIME.md` then `$state/$PROGRAM/PRIME-<role>.md`, and NEVER a
# session directory's PRIME.md. The report used to resolve main through the session base, so with a
# session dir holding a prime but no STATE.md the reader served the session file while the report
# named main's -- the INVERSE of the warning the report exists to give. Two arms here: (a) the report
# names `<root>/main/PRIME.md` when the session dir has one that the reader will NOT serve; (b) the
# stale-shared fallback names the CONFIGURED programme dir, not the alphabetically-first glob.
R=$(root)
# `ctl_session` SCRUBS ambient carriers (CTL-170), and PROGRAM retirement removed the CONFIGURED
# programme dir (`RESUME_READ_PROGRAM`) entirely (2026-12-24), so there is no configured dir to read
# from `.env.controller`. The two arms below therefore use FIXED LITERAL programme-directory NAMES,
# not the (now empty, comment-only) `RESUME_READ_PROGRAM` value: an empty variable turned the
# assertion path into `$R//PRIME-main-controller.md`, a double slash that is NEVER printed, so the arm
# was GREEN ON THE BUG it was written to forbid (measured 2026-12-25 by review: the pre-change
# configured-dir code printed `PROGRAM-2026-11-24/PRIME-main-controller.md` and the arm still passed).
# Both directories are REAL files on disk, so "neither is named" is a real absence assertion.
PROGRAM_CONFIGURED=PROGRAM-CONFIGURED-2026
PROGRAM_GLOB_FIRST=PROGRAM-000-ELSEWHERE
mkdir -p "$R/main" "$R/sessions/s1" "$R/$PROGRAM_GLOB_FIRST" "$R/$PROGRAM_CONFIGURED"
printf 'state\n' > "$R/main/STATE.md"
printf 'main prime\n' > "$R/main/PRIME.md"
printf 'session prime the reader DOES NOT serve\n' > "$R/sessions/s1/PRIME.md"
printf 'main\tfake\n' > "$R/sessions/index.tsv"
out=$(ctl_session "$R" --topic main)
if contains "$out" "$R/main/PRIME.md"; then
  ok "CTL-188(a): the report names the file the READER serves, not a session dir's prime"
else
  no "CTL-188(a): the report did not name main's own prime: $out"
fi
rm -f "$R/main/PRIME.md"
printf 'AAA\n' > "$R/$PROGRAM_GLOB_FIRST/PRIME-main-controller.md"
printf 'ZZZ\n' > "$R/$PROGRAM_CONFIGURED/PRIME-main-controller.md"
out=$(ctl_session "$R" --topic main)
# INVERTED (2026-12-24): with no own prime there is NO fallback to name, so the report must name
# NEITHER programme dir. Both exist on disk above, so this is a real absence assertion.
if ! contains "$out" "$R/$PROGRAM_CONFIGURED/PRIME-main-controller.md" && ! contains "$out" "$R/$PROGRAM_GLOB_FIRST/PRIME-main-controller.md"; then
  ok "CTL-188(b): no programme directory is named any more (the fallback is retired)"
else
  no "CTL-188(b): the report still named a retired programme prime: $out"
fi
# ... and (b) must DISCRIMINATE, or it passes against the pre-CTL-188 glob too (measured: with the
# own prime present both versions name the same file, and with only one programme dir the glob picks
# the right one by luck). So the missing-half arm is the one that separates them: no own prime on the
# session-dir path AND an alphabetically-first programme dir that is NOT the configured one.
printf 'AAA shared\n' > "$R/$PROGRAM_GLOB_FIRST/PRIME-main-controller.md"
out=$(ctl_session "$R" --topic main)
# INVERTED (2026-12-24): the glob-vs-configured discrimination is moot once no fallback is read at
# all -- the same requirement now, asserted on the arm that used to separate two WRONG answers, so
# neither the glob-first dir nor the configured one can reappear unnoticed.
if ! contains "$out" "$R/$PROGRAM_GLOB_FIRST/PRIME-main-controller.md" && ! contains "$out" "$R/$PROGRAM_CONFIGURED/PRIME-main-controller.md"; then
  ok "CTL-188(b2): neither the glob-first nor the configured programme dir is named"
else
  no "CTL-188(b2): a programme dir came back: $out"
fi
rm -rf -- "$R" 2>/dev/null

# --- 15. CTL-212: the HANDOVER base is the READER's (HANDOFF-gated), not the STATE base ----------
# The report set handoff_base = state_base for every role and re-derived it ONLY for `main`, but the
# two are DIFFERENT predicates (CTL-205): state_base is STATE.md-gated, the reader's handoff_base is
# HANDOFF.md-gated and falls back to <role>. So for a registered row that holds a HANDOFF but NO
# STATE (main's OWN live shape: sessions/01a264ab STATE=N HANDOFF=Y), the report said the handover
# was absent while the reader printed it -- and the onboarding skill tells the model to TRUST the
# report for exactly that. This arm FAILS on the old `handoff_base = base` code.
R=$(root)
mkdir -p "$R/splitrole" "$R/sessions/splitrow"
printf 'state\n' > "$R/splitrole/STATE.md"
printf '## RESUME HERE #4\nSPLIT-ROW-HANDOVER\n' > "$R/sessions/splitrow/HANDOFF.md"
printf 'splitrole\tsplitrow\n' > "$R/sessions/index.tsv"
out=$(env -u CTX_TOPIC -u PI_CTL_NAME -u CTL_SESSION_DIR python3 "$UNDER_TEST" --state-dir "$R" --topic splitrole 2>&1)
if contains "$out" "$R/sessions/splitrow/HANDOFF.md" && contains "$out" 'HANDOFF'; then
  ok "CTL-212: the report names the READER's HANDOVER (the row holding it), not the STATE base"
else
  no "CTL-212: the report named the wrong handover (or none) for a split STATE/HANDOFF role: $out"
fi
rm -rf -- "$R" 2>/dev/null

# CTL-220: RESUME_HANDOFF_DIR is the EXPLICIT view override the reader applies FIRST (resume-read.sh
# :210) and the old `handoff_base_for` honoured before the rows -- but CTL-215's shared
# `handoff_base(honour_exports=True)` initially handled CTL_SESSION_DIR/RESUME_SESSION_DIR and
# DROPPED the RESUME_HANDOFF_DIR arm, so the report regressed to the row while the reader served the
# override. This arm asserts the report names the override, proving the arm is back.
R=$(root)
mkdir -p "$R/ovrole" "$R/sessions/ovrow" "$R/overdir"
printf 'state\n' > "$R/ovrole/STATE.md"
printf '## RESUME HERE #2\nROW-HANDOVER\n' > "$R/sessions/ovrow/HANDOFF.md"
printf '## RESUME HERE #9\nOVERRIDE-HANDOVER\n' > "$R/overdir/HANDOFF.md"
printf 'ovrole\tovrow\n' > "$R/sessions/index.tsv"
out=$(env -u CTX_TOPIC -u PI_CTL_NAME -u CTL_SESSION_DIR RESUME_HANDOFF_DIR="$R/overdir" python3 "$UNDER_TEST" --state-dir "$R" --topic ovrole 2>&1)
if contains "$out" "$R/overdir/HANDOFF.md"; then
  ok "CTL-220: the report honours RESUME_HANDOFF_DIR (the explicit override the reader serves)"
else
  no "CTL-220: the report ignored RESUME_HANDOFF_DIR and named the row, not the reader's override: $out"
fi
# ... and an override naming a dir with NO HANDOFF.md falls through to the row (existence-gated).
mkdir -p "$R/emptyov"
out=$(env -u CTX_TOPIC -u PI_CTL_NAME -u CTL_SESSION_DIR RESUME_HANDOFF_DIR="$R/emptyov" python3 "$UNDER_TEST" --state-dir "$R" --topic ovrole 2>&1)
if contains "$out" "$R/sessions/ovrow/HANDOFF.md" && ! contains "$out" "$R/emptyov/HANDOFF.md"; then
  ok "CTL-220: a non-file override falls through to the row (existence-gated, as claude+pi+reader)"
else
  no "CTL-220: a non-file override was not skipped: $out"
fi
rm -rf -- "$R" 2>/dev/null

# --- 16. CTL-227: `--apply` REGISTERS the new session dir in sessions/index.tsv -------------
# Without the row the new session was unowned (role marker only), so `ctl compact --self` wrote
# the ROLE dir. The new session must own the seeded STATE (write_base = the session dir).
R=$(root)
SID3=66666666-6666-6666-6666-666666666666
out=$(ctl_session "$R" --topic zeta --session "$SID3" --apply)
if contains "$out" "session registered: zeta" && grep -qxF $'zeta\t'"$SID3" "$R/sessions/index.tsv" 2>/dev/null; then
  ok "CTL-227: --apply registers the new session dir in sessions/index.tsv"
else
  no "CTL-227: --apply did not register the session: $out"
fi
if [[ -f $R/sessions/$SID3/STATE.md ]] && contains "$out" "seeded STATE.md"; then
  ok "CTL-227: the role STATE is seeded into the session dir so the row owns it"
else
  no "CTL-227: the new session did not receive the seeded STATE: $out"
fi
out=$(ctl_session "$R" --topic zeta --session "$SID3" --json 2>&1)
if contains "$out" "\"state_base\": \"$R/sessions/$SID3\"" && contains "$out" "session-index"; then
  ok "CTL-227: the report's state_base is the registered session dir"
else
  no "CTL-227: state_base did not resolve to the session dir: $out"
fi
# An UNREGISTERED session dir stays refused (CTL-206 control: a bare marker, no row, no ownership).
R2=$(root)
mkdir -p "$R2/eta" "$R2/sessions/unreg"
printf 'eta state\n' > "$R2/eta/STATE.md"
printf 'eta\n' > "$R2/sessions/unreg/topic"
out=$(CTL_SESSION_DIR="$R2/sessions/unreg" ctl_session "$R2" --topic eta 2>&1)
if contains "$out" "$R2/eta" && ! contains "$out" "$R2/sessions/unreg"; then
  ok "CTL-206 control: an unregistered session dir stays unowned (role dir wins)"
else
  no "CTL-206 control: an unregistered dir became the base: $out"
fi

printf 'ctl-session: %d PASS, %d FAIL\n' "$pass" "$fail"
[[ $fail -eq 0 ]]
