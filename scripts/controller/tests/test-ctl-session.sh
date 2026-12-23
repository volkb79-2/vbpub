#!/usr/bin/env bash
# Tests for `ctl session` (CTL-168): derive WHICH role this session is, what the reader will serve,
# and what --apply does. Every case runs on a THROWAWAY state root -- never the live estate, because
# a test that writes to a live controller directory is how a green run damages real state.
set -uo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
UNDER_TEST=$SCRIPT_DIR/../ctl-session.py

pass=0
fail=0
ok() { printf 'PASS ctl-session: %s\n' "$1"; pass=$((pass + 1)); }
no() { printf 'FAIL ctl-session: %s\n' "$1"; fail=$((fail + 1)); }
contains() { case $1 in *"$2"*) return 0 ;; *) return 1 ;; esac; }

# A fake estate, fresh per case: <root>/sessions/index.tsv + role dirs, built by the case itself.
root() {
  local dir
  dir=$(mktemp -d)
  printf '%s\n' "$dir"
}

# ctl_session <root> [args...] -- run the verb against a fake root, capture stdout+stderr.
ctl_session() {
  local dir=$1
  shift
  python3 "$UNDER_TEST" --state-dir "$dir" "$@" 2>&1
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
out=$(ctl_session "$R" --role alpha --session 11111111-1111-1111-1111-111111111111)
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
out=$(ctl_session "$R" --role alpha --session s-1)
if contains "$out" "$R/sessions/s-1" && contains "$out" "session directory s-1"; then
  ok "a registered session directory with STATE.md is the state base (the reader's rule)"
else
  no "the registered session directory did not become the state base: $out"
fi
# The SAME estate with the session row REMOVED falls back to the role directory: both ways.
R=$(root)
mkdir -p "$R/alpha" "$R/sessions/s-1"
printf 'role dir state\n' > "$R/alpha/STATE.md"
printf 'session state\n' > "$R/sessions/s-1/STATE.md"
out=$(ctl_session "$R" --role alpha --session s-1)
if contains "$out" "$R/alpha" && contains "$out" "role directory alpha"; then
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
out=$(ctl_session "$R" --role alpha --session s-1)
if contains "$out" "PLAN: present at $R/alpha/plan.yaml"; then
  ok "the plan is read from the ROLE directory even when a session dir owns STATE (AGC-43)"
else
  no "the plan was not read from the role directory: $out"
fi

# --- 5. A STALE SHARED PRIME IS NAMED AS SUCH, a role's OWN prime wins ---------------------
R=$(root)
mkdir -p "$R/alpha" "$R/PROGRAM-2026-11-24"
printf 'role dir state\n' > "$R/alpha/STATE.md"
printf '# stale shared\n' > "$R/PROGRAM-2026-11-24/PRIME-alpha.md"
out=$(ctl_session "$R" --role alpha)
if contains "$out" "stale shared" && contains "$out" "render one with"; then
  ok "a role with only a shared PRIME is told it is stale and to render its own"
else
  no "the shared-prime case was not reported as stale: $out"
fi
printf '# own prime\n' > "$R/alpha/PRIME.md"
out=$(ctl_session "$R" --role alpha)
if contains "$out" "wins over any shared prime"; then
  ok "a role's own PRIME is reported as winning (CTL-167)"
else
  no "the own prime did not win in the report: $out"
fi

# --- 6. --APPLY creates STATE + prime + record, and is IDEMPOTENT --------------------------
R=$(root)
SID=22222222-2222-2222-2222-222222222222
out=$(ctl_session "$R" --role gamma --session "$SID" --owns 'gamma/**' --apply)
if contains "$out" "STATE created from the skeleton" && contains "$out" "PRIME rendered" &&
  contains "$out" "role recorded"; then
  ok "--apply creates the STATE, renders the prime and records the role"
else
  no "--apply did not create everything: $out"
fi
if [[ $(cat "$R/sessions/$SID/role") == gamma ]]; then
  ok "the role record names the role"
else
  no "the role record is wrong: $(cat "$R/sessions/$SID/role" 2>&1)"
fi
out=$(ctl_session "$R" --role gamma --session "$SID" --owns 'gamma/**' --apply)
if contains "$out" "STATE kept" && contains "$out" "PRIME kept" && contains "$out" "role record kept"; then
  ok "a second --apply keeps everything (idempotent, never overwrites)"
else
  no "the second --apply rewrote something: $out"
fi

# --- 7. A DIFFERING RECORD IS REFUSED unless --replace-record --------------------------------
R=$(root)
mkdir -p "$R/sessions/$SID"
printf 'delta\n' > "$R/sessions/$SID/role"
out=$(ctl_session "$R" --role epsilon --session "$SID" --apply)
if contains "$out" "refusing to rewrite it" && contains "$out" "delta"; then
  ok "a record naming another role is refused, and the refusal names it"
else
  no "a differing record was not refused: $out"
fi
if [[ $(cat "$R/sessions/$SID/role") == delta ]]; then
  ok "the refused rewrite left the record untouched"
else
  no "the refused rewrite changed the record: $(cat "$R/sessions/$SID/role")"
fi
out=$(ctl_session "$R" --role epsilon --session "$SID" --apply --replace-record)
if contains "$out" "role recorded" && [[ $(cat "$R/sessions/$SID/role") == epsilon ]]; then
  ok "--replace-record rewrites it when stated deliberately"
else
  no "--replace-record did not rewrite: $out"
fi

# --- 8. NOTHING IS WRITTEN WITHOUT --apply -------------------------------------------------
R=$(root)
mkdir -p "$R/alpha"
printf 'role dir state\n' > "$R/alpha/STATE.md"
before=$(find "$R" -type f | sort)
out=$(ctl_session "$R" --role gamma --session 33333333-3333-3333-3333-333333333333)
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
printf 'alpha\n' > "$R/sessions/$SID/role"
out=$(env -u CTX_ROLE -u PI_CTL_NAME python3 "$UNDER_TEST" --state-dir "$R" --session "$SID" 2>&1)
if contains "$out" "role: alpha" && contains "$out" "recorded session role"; then
  ok "a recorded role resolves with NO env carrier and NO --role"
else
  no "the recorded carrier did not resolve: $out"
fi

# --- 10. AN EXPLICIT CARRIER BEATS A RECORD (a launcher states a fact) ---------------------
R=$(root)
mkdir -p "$R/alpha" "$R/beta" "$R/sessions/$SID"
printf 'a\n' > "$R/alpha/STATE.md"
printf 'b\n' > "$R/beta/STATE.md"
printf 'alpha\n' > "$R/sessions/$SID/role"
out=$(CTX_ROLE=beta python3 "$UNDER_TEST" --state-dir "$R" --session "$SID" 2>&1)
if contains "$out" "role: beta" && contains "$out" "CTX_ROLE env"; then
  ok "CTX_ROLE beats a recorded role (a launcher's statement wins)"
else
  no "CTX_ROLE did not beat the record: $out"
fi

rm -rf -- "$R" 2>/dev/null
printf 'ctl-session: %d PASS, %d FAIL\n' "$pass" "$fail"
[[ $fail -eq 0 ]]
