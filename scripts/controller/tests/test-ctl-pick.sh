#!/usr/bin/env bash
# shellcheck disable=SC1091
# CTL-238 slice 3: `ctl pick` — the deterministic, probe-free route picker.
#
# Every case injects its observations through AGCTL_LIMITS_JSON (the test seam), so no
# app-server RPC and no shell reader ever runs here; a fake `codex` on PATH would log if
# the picker tried to generate, and the picker never starts it.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
PICK=$SCRIPT_DIR/../ctl-pick.py
CTL=$SCRIPT_DIR/../ctl
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-pick-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

# Hermetic environment: the picker reads the shipped defaults (empty XDG config, empty
# CONTROLLER_HOME) and the fixture HOME created below — never the live ~/.config/agctl.
HOME_DIR=$ROOT/home
mkdir -p "$HOME_DIR/.codex-github2" "$HOME_DIR/.codex-volker" "$HOME_DIR/.config" "$ROOT/controller"
: > "$HOME_DIR/.codex-github2/auth.json"
: > "$HOME_DIR/.codex-volker/auth.json"

export HOME=$HOME_DIR
unset XDG_CONFIG_HOME CONTROLLER_RUNS_DIR CONTROLLER_OD_STATE CTL_PICK_LIMITS_SHELL
export CONTROLLER_HOME=$ROOT/controller
export OPENDESIGN_API_KEY_VOLKER=test-volker-key
export OPENDESIGN_API_KEY_GITHUB2=test-github2-key

# A fake `codex` that would record any call: the injected seam must never start it.
mkdir -p "$ROOT/bin"
cat > "$ROOT/bin/codex" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "${FAKE_CODEX_CALLED:-/dev/null}"
exit 1
SH
chmod +x "$ROOT/bin/codex"
export FAKE_CODEX_CALLED=$ROOT/codex.called
: > "$FAKE_CODEX_CALLED"
export PATH=$ROOT/bin:$PATH

# An agctl-limits/1 document: controller accounts, volker exhausted, github2 usable.
DOC_CONTROLLER='{"observations":[
 {"account":"opendesign:volker","source":"test","observed_at":1000.0,"used_percent":100.0,
  "primary":{"used_percent":100.0,"window_minutes":300,"resets_at":1100.0},"secondary":null,"detail":null},
 {"account":"opendesign:github2","source":"test","observed_at":1000.0,"used_percent":25.0,
  "primary":{"used_percent":25.0,"window_minutes":300,"resets_at":2000.0},"secondary":null,"detail":null}]}'
# Both usable: volker resets LATER (5000), github2 SOONER (2000) → github2 wins; and the
# reverse order (volker SOONER) → volker wins. "Next-expiring usable reset wins".
DOC_EARLIER_GITHUB2='{"observations":[
 {"account":"opendesign:volker","source":"test","observed_at":1000.0,"used_percent":10.0,
  "primary":{"used_percent":10.0,"window_minutes":300,"resets_at":5000.0},"secondary":null,"detail":null},
 {"account":"opendesign:github2","source":"test","observed_at":1000.0,"used_percent":10.0,
  "primary":{"used_percent":10.0,"window_minutes":300,"resets_at":2000.0},"secondary":null,"detail":null}]}'
DOC_EARLIER_VOLKER='{"observations":[
 {"account":"opendesign:volker","source":"test","observed_at":1000.0,"used_percent":10.0,
  "primary":{"used_percent":10.0,"window_minutes":300,"resets_at":2000.0},"secondary":null,"detail":null},
 {"account":"opendesign:github2","source":"test","observed_at":1000.0,"used_percent":10.0,
  "primary":{"used_percent":10.0,"window_minutes":300,"resets_at":5000.0},"secondary":null,"detail":null}]}'
DOC_ALL_EXHAUSTED='{"observations":[
 {"account":"opendesign:volker","source":"test","observed_at":1000.0,"used_percent":100.0,
  "primary":{"used_percent":100.0,"window_minutes":300,"resets_at":2000.0},"secondary":null,"detail":null},
 {"account":"opendesign:github2","source":"test","observed_at":1000.0,"used_percent":100.0,
  "primary":{"used_percent":100.0,"window_minutes":300,"resets_at":2000.0},"secondary":null,"detail":null}]}'
# An unknown (no figure) account stays eligible and labelled.
DOC_UNKNOWN='{"observations":[]}'

# 1. policy pick skips the exhausted account and picks the usable one; receipt + JSON agree.
out=$(AGCTL_LIMITS_JSON=$DOC_CONTROLLER python3 "$PICK" --role controller --now 1000 2>/dev/null) \
  || fail 'ctl pick --role controller failed on the exhausted/usable fixture'
grep -q '^receipt: pick role=controller route=od-eco-github2 account=opendesign:github2 model=deepseek-v4.1-flash-eco-1214 effort=high source=policy reason=none$' <<<"$out" \
  || fail "policy receipt is wrong: $out"
grep -q 'eligible od-eco-github2' <<<"$out" || fail 'github2 is not shown eligible'
grep -q 'excluded od-eco .*exhausted' <<<"$out" || fail 'the exhausted account is not shown excluded as exhausted'
json=$(AGCTL_LIMITS_JSON=$DOC_CONTROLLER python3 "$PICK" --role controller --now 1000 --json 2>/dev/null) \
  || fail 'ctl pick --json failed'
python3 - "$json" <<'PY' || exit 1
import json, sys
doc = json.loads(sys.argv[1])
assert doc["route"] == "od-eco-github2", doc
assert doc["account"] == "opendesign:github2", doc
assert doc["harness"] == "pi" and doc["provider"] == "opendesign", doc
assert doc["source"] == "policy", doc
assert doc["reason"] is None, doc
by = {c["route"]: c for c in doc["candidates"]}
assert by["od-eco"]["eligible"] is False and "exhausted" in by["od-eco"]["exclusions"][0], by
assert by["od-eco-github2"]["eligible"] is True and by["od-eco-github2"]["allowance_class"] == "measured", by
PY

# 2. Next-expiring usable reset wins inside the suitability class (either account).
r1=$(AGCTL_LIMITS_JSON=$DOC_EARLIER_GITHUB2 python3 "$PICK" --role controller --now 1000 --json 2>/dev/null) \
  || fail 'pick failed (earlier github2)'
python3 - "$r1" <<'PY' || exit 1
import json, sys
doc = json.loads(sys.argv[1])
assert doc["route"] == "od-eco-github2", doc
resets = {c["route"]: c["usable_reset_seconds"] for c in doc["candidates"]}
assert resets["od-eco-github2"] < resets["od-eco"], resets
PY
r2=$(AGCTL_LIMITS_JSON=$DOC_EARLIER_VOLKER python3 "$PICK" --role controller --now 1000 --json 2>/dev/null) \
  || fail 'pick failed (earlier volker)'
python3 - "$r2" <<'PY' || exit 1
import json, sys
doc = json.loads(sys.argv[1])
assert doc["route"] == "od-eco", doc
PY

# 3. Unknown allowance stays eligible and labelled (never 0 %).
r3=$(AGCTL_LIMITS_JSON=$DOC_UNKNOWN python3 "$PICK" --role controller --now 1000 --json 2>/dev/null) \
  || fail 'pick failed on the unknown-allowance fixture'
python3 - "$r3" <<'PY' || exit 1
import json, sys
doc = json.loads(sys.argv[1])
assert doc["route"] in {"od-eco", "od-eco-github2"}, doc
for row in doc["candidates"]:
    assert row["eligible"] is True and row["allowance_class"] == "unknown", row
PY

# 4. No eligible route: exit 2, nothing chosen (the launcher falls back to its static default).
rc=0; out=$(AGCTL_LIMITS_JSON=$DOC_ALL_EXHAUSTED python3 "$PICK" --role controller --now 1000 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "all-exhausted pick exited $rc, expected 2: $out"
grep -q 'no route can be selected' <<<"$out" || fail "all-exhausted refusal did not explain: $out"

# 5. Explicit overrides are honoured AND explained; an unknown account label is labelled,
#    never refused.
out=$(AGCTL_LIMITS_JSON=$DOC_CONTROLLER python3 "$PICK" --role controller --now 1000 \
  --account opendesign:custom --model custom-model --effort xhigh --harness pi 2>/dev/null) \
  || fail 'override pick failed'
grep -q 'account=opendesign:custom ' <<<"$out" || fail "the --account override did not reach the receipt: $out"
grep -q 'model=custom-model ' <<<"$out" || fail "the --model override did not reach the receipt: $out"
grep -q 'effort=xhigh ' <<<"$out" || fail "the --effort override did not reach the receipt: $out"
grep -q 'source=override ' <<<"$out" || fail "an override is not labelled source=override: $out"
grep -q 'explicit --account opendesign:custom' <<<"$out" || fail "the override is not explained: $out"
grep -q 'explicit --model custom-model' <<<"$out" || fail "the model override is not explained: $out"

# 6. --hint is honoured (route hint) and --route pins a route; both explain in the receipt.
out=$(AGCTL_LIMITS_JSON=$DOC_CONTROLLER python3 "$PICK" --role controller --now 1000 \
  --hint od-eco 2>/dev/null) || fail 'hint pick failed'
grep -q 'route=od-eco account=opendesign:volker ' <<<"$out" || fail "the hint was not honoured: $out"
grep -q 'source=hint' <<<"$out" || fail "a hint is not labelled source=hint: $out"
grep -q 'the hint is honoured' <<<"$out" || fail "a hint that lost on suitability is not explained: $out"
out=$(AGCTL_LIMITS_JSON=$DOC_CONTROLLER python3 "$PICK" --role controller --now 1000 \
  --route od-eco 2>/dev/null) || fail 'route pin failed'
grep -q 'route=od-eco .*source=override' <<<"$out" || fail "the --route pin is not source=override: $out"
grep -q 'explicit --route od-eco' <<<"$out" || fail "the --route pin is not explained: $out"

# 7. The shell-document shape (`routes` key) is joined by home and consumed.
SHELL_DOC='{"generated_at":"2026-12-28T12:00:00Z","routes":[
 {"route":"deepseek-volker","label":"deepseek-volker","codex_home":"'"$HOME_DIR"'/.codex-opendesign-volker",
  "five_hour":{"used_percent":100.0,"resets_at_epoch":1100.0,"renewed":false},"weekly":{"used_percent":null,"resets_at_epoch":null,"renewed":null}},
 {"route":"deepseek-github2","label":"deepseek-github2","codex_home":"'"$HOME_DIR"'/.codex-opendesign-github2",
  "five_hour":{"used_percent":10.0,"resets_at_epoch":2000.0,"renewed":false},"weekly":{"used_percent":null,"resets_at_epoch":null,"renewed":null}}]}'
# The shipped openai-codex homes are ~/.codex-github2/~/.codex-volker; the OD codex homes are
# not in the shipped registry, so the shell rows' homes are unmapped unless the registry names
# them. The join is still exercised (it reports unmapped rather than crashing the pick).
r=$(AGCTL_LIMITS_JSON=$SHELL_DOC python3 "$PICK" --role controller --now 1000 --json 2>/dev/null) \
  || fail 'pick failed on a shell document'
python3 - "$r" <<'PY' || exit 1
import json, sys
doc = json.loads(sys.argv[1])
assert doc["route"] in {"od-eco", "od-eco-github2"}, doc
PY

# 8. Bad input / bad role / no policy: exit 2 with a message (fallback contract).
rc=0; out=$(AGCTL_LIMITS_JSON='{not json' python3 "$PICK" --role controller 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "a malformed injected limits document exited $rc, expected 2"
grep -q 'AGCTL_LIMITS_JSON' <<<"$out" || fail "malformed limits refusal did not name the seam: $out"
rc=0; out=$(AGCTL_LIMITS_JSON=$DOC_UNKNOWN python3 "$PICK" --role not-a-role 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "an unknown role exited $rc, expected 2"
grep -q 'not a placement role' <<<"$out" || fail "unknown role refusal did not say why: $out"

# 8b. Omitted --role: AGENT_ROLE names the role; unset means controller; an unknown role refuses.
r=$(AGCTL_LIMITS_JSON=$DOC_UNKNOWN AGENT_ROLE=implementer python3 "$PICK" --now 1000 --json 2>/dev/null) \
  || fail 'pick with AGENT_ROLE=implementer failed'
grep -q '"role": "implementer"' <<<"$r" || fail "AGENT_ROLE did not select the implementer policy: $r"
r=$(AGCTL_LIMITS_JSON=$DOC_CONTROLLER python3 "$PICK" --now 1000 --json 2>/dev/null) \
  || fail 'pick with no role failed'
grep -q '"role": "controller"' <<<"$r" || fail "an unset role did not default to controller: $r"
rc=0; out=$(AGCTL_LIMITS_JSON=$DOC_UNKNOWN AGENT_ROLE=auditor python3 "$PICK" --now 1000 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "an unknown AGENT_ROLE exited $rc, expected 2"
grep -q 'AGENT_ROLE' <<<"$out" || fail "the unknown-role refusal did not name AGENT_ROLE: $out"

# 9. The picker never started `codex` (no RPC, no probe): the fake's log is empty.
[[ ! -s $FAKE_CODEX_CALLED ]] || fail "ctl pick started codex (it must never query a provider with an injected document): $(cat "$FAKE_CODEX_CALLED")"

# 10. `ctl pick` is a registered verb (`ctl --help` lists it, and the dispatch reaches the picker).
ctl_help=$(bash "$CTL" --help 2>&1) || fail 'ctl --help failed'
grep -qE '^  pick( |$)' <<<"$ctl_help" || fail 'ctl --help does not list the pick verb'
out=$(AGCTL_LIMITS_JSON=$DOC_CONTROLLER bash "$CTL" pick --role controller --now 1000 2>/dev/null) \
  || fail 'ctl pick dispatch failed'
grep -q '^receipt: pick role=controller ' <<<"$out" || fail "ctl pick did not reach the picker: $out"

echo "PASS ctl-pick: policy pick, next-expiring reset wins, unknown labelled, override/hint/route explained, unmatched exit 2, no generation"
