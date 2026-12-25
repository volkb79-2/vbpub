#!/usr/bin/env bash
set -uo pipefail
# AGC-31: the RESOLVER that turns a decided registry route id into the launcher tuple.
#
# The properties that matter, in the order they matter:
#   1. the tuple comes from the ROUTE REGISTRY and never from `.env.controller` (a default
#      used as a destination is the defect the resolver exists to correct);
#   2. an account is translated from the fact that SELECTS it — a `key_var` names pi's
#      provider token, an `auth_home` names an agent directory — never by rewriting a name;
#   3. a route this kit cannot execute is a REFUSAL naming both halves, never a silent
#      fallback to pi's default (which would relaunch onto the account being escaped);
#   4. LEGALITY is checked before a pane is touched, and an UNDECIDED probe is not reported
#      as an illegal effort;
#   5. nothing here writes, launches or types — it is a translator.
#
# The SUBJECT is a seam: without it a mutation run would judge the REAL script and a
# mutant would "survive" while this test passed for the wrong reason (the measured cost of
# hard-coded TARGETs in test-ctl-restart-check.sh and test-route-relaunch.sh).
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TARGET=${ROUTE_RESOLVE_SCRIPT:-$SCRIPT_DIR/../route-resolve.sh}
[[ -x $TARGET ]] || { echo "FAIL: $TARGET is not executable (the lane's ctl-hygiene check wants 100755)" >&2; exit 1; }
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-route-resolve.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

BIN=$ROOT/bin
mkdir -p "$BIN"
CALLS=$ROOT/calls.log

# A fake `agctl`: `routes --json --route ID` prints the fixture route, `providers --json`
# prints the fixture providers, `preflight` exits with $FAKE_PREFLIGHT_RC. It records its
# argv so the test can assert WHICH id was asked for and that a pane-touching verb never ran.
cat > "$BIN/agctl" <<'SH'
#!/usr/bin/env bash
printf 'AGCTL %s\n' "$*" >> "$CALLS"
case ${1-} in
  routes)
    [[ -r ${FAKE_ROUTES_JSON:-} ]] || exit 2
    cat -- "$FAKE_ROUTES_JSON"
    exit "${FAKE_ROUTES_RC:-0}" ;;
  providers)
    [[ -r ${FAKE_PROVIDERS_JSON:-} ]] || exit 2
    cat -- "$FAKE_PROVIDERS_JSON"
    exit 0 ;;
  preflight)
    printf '%s\n' "${FAKE_PREFLIGHT_MSG:-preflight detail}" >&2
    exit "${FAKE_PREFLIGHT_RC:-0}" ;;
esac
exit 2
SH
chmod +x "$BIN/agctl"
# The resolver must reach the SAME agctl for preflight; a separate seam exists so a test can
# prove which program was consulted, and by default it is the one above.
cat > "$BIN/preflight" <<'SH'
#!/usr/bin/env bash
printf 'PREFLIGHT %s\n' "$*" >> "$CALLS"
printf '%s\n' "${FAKE_PREFLIGHT_MSG:-preflight detail}" >&2
exit "${FAKE_PREFLIGHT_RC:-0}"
SH
chmod +x "$BIN/preflight"

write_routes() { # $1 = JSON body for the one route row
  python3 - "$ROOT" "$1" <<'PY'
import json, sys, os
root, body = sys.argv[1], sys.argv[2]
row = json.loads(body)
doc = {"schema": "agctl-routes/1", "registry": f"{root}/routes.toml",
       "providers_registry": f"{root}/providers.toml", "routes": [] if row is None else [row]}
open(os.path.join(root, "routes.json"), "w", encoding="utf-8").write(json.dumps(doc))
PY
}
write_providers() { # $1 = JSON body for the one provider row
  python3 - "$ROOT" "$1" <<'PY'
import json, sys, os
root, body = sys.argv[1], sys.argv[2]
row = json.loads(body)
doc = {"schema": "agctl-providers/1", "registry": f"{root}/providers.toml",
       "providers": [] if row is None else [row]}
open(os.path.join(root, "providers.json"), "w", encoding="utf-8").write(json.dumps(doc))
PY
}

# One route row whose account is selected by a key_var (the opendesign shape).
ROUTE_KEYVAR='{"id":"od-eco","provider":"opendesign","account":"volker","model":"deepseek-v4.1-flash-eco-1214","effort":{"value":"high","stated_by":"route"},"harnesses":["pi"]}'
PROVIDER_KEYVAR='{"id":"opendesign","kind":"openai-compatible","api_dialect":"openai-compatible","base_url":"https://amr-link.open-design.ai/v1","accounts":[{"id":"volker","auth_home":null,"key_var":"OPENDESIGN_API_KEY_VOLKER","env_file":"~/.env.ai"}],"documented_default_effort":{"value":"xhigh","inherited":false}}'
# One route row whose account is selected by an agent directory (the subscription shape).
ROUTE_AUTHHOME='{"id":"impl-github2-luna","provider":"openai-codex","account":"github2","model":"gpt-6-luna","effort":{"value":"xhigh","stated_by":"route"},"harnesses":["pi"]}'
PROVIDER_AUTHHOME='{"id":"openai-codex","kind":"openai-subscription","api_dialect":"openai-codex","base_url":null,"accounts":[{"id":"github2","auth_home":"/home/x/.pi-codex-github2","key_var":null,"env_file":null}],"documented_default_effort":{"value":"xhigh","inherited":false}}'

run_resolve() { # extra argv after the route id; env from the caller
  : > "$CALLS"
  ROUTE_RESOLVE_AGCTL="$BIN/agctl" ROUTE_RESOLVE_PREFLIGHT="$BIN/preflight" \
    FAKE_ROUTES_JSON="$ROOT/routes.json" FAKE_PROVIDERS_JSON="$ROOT/providers.json" \
    CALLS="$CALLS" bash "$TARGET" "$@" 2>"$ROOT/stderr"
}

# 1. A key_var route RESOLVES, and every field comes from the registry.
write_routes "$ROUTE_KEYVAR"; write_providers "$PROVIDER_KEYVAR"
rc=0; out=$(FAKE_PREFLIGHT_RC=0 run_resolve od-eco) || rc=$?
(( rc == 0 )) || { cat "$ROOT/stderr" >&2; fail "a key_var route must resolve, got $rc"; }
printf '%s' "$out" > "$ROOT/tuple.json"
python3 - "$ROOT/tuple.json" <<'PY' || { cat "$ROOT/stderr" >&2; cat "$ROOT/tuple.json" >&2; fail 'the resolved tuple is not the one the registry declares'; }
import json, sys
doc = json.load(open(sys.argv[1], encoding="utf-8"))
# The token is the SERVICE (the provider id) plus the ACCOUNT half of the key variable:
# measured against pi 2026-12-15, `OPENDESIGN_API_KEY_VOLKER` IS `opendesign_volker`.
assert doc["route"] == "od-eco", doc
assert doc["provider"] == "opendesign_volker", doc
assert doc["account"] == "volker", doc
assert doc["model"] == "deepseek-v4.1-flash-eco-1214", doc
assert doc["effort"] == "high" and doc["thinking"] == "high", doc
assert doc["harness"] == "pi", doc
assert doc["quit_verb"] == "/quit", doc
PY
# The id is resolved BY ID through the loader, and legality is asked of the TRANSLATED token.
grep -qF -- 'routes --json --route od-eco' "$CALLS" || { cat "$CALLS" >&2; fail 'the registry was not asked for this route id'; }
grep -qF -- '--provider opendesign_volker --model deepseek-v4.1-flash-eco-1214 --effort high' "$CALLS" \
  || { cat "$CALLS" >&2; fail 'preflight was not asked about the translated tuple'; }
# ... and it is a TRANSLATOR: no pane-touching program ran.
! grep -q 'tmux\|send-keys\|RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'the resolver touched a pane'; }

# 2. An agent-directory account now RESOLVES (AGC-32): pi-ctl-launch.sh takes --agent-dir and
#    puts it in the pane environment, so the subscription shape has an executor. The tuple must
#    carry the DIR, because the dir -- not the provider -- is what names that account: two
#    subscription accounts can share a provider and a model. This used to refuse with 4.
write_routes "$ROUTE_AUTHHOME"; write_providers "$PROVIDER_AUTHHOME"
rc=0; out=$(FAKE_PREFLIGHT_RC=0 run_resolve impl-github2-luna) || rc=$?
(( rc == 0 )) || { cat "$ROOT/stderr" >&2; fail "an agent-directory route must now resolve, got $rc"; }
grep -qF '"agent_dir": "/home/x/.pi-codex-github2"' <<<"$out" \
  || { echo "$out" >&2; fail 'the resolved tuple did not carry the AGENT DIRECTORY (the account selector)'; }
grep -qF '"provider": "openai-codex"' <<<"$out" \
  || { echo "$out" >&2; fail 'the subscription provider token was not the declared provider id'; }
# The DIR is what the legality probe is asked about: probing the api-key default would report
# legality for an account this launch is not going to use.
grep -qF -- '--agent-dir /home/x/.pi-codex-github2' "$CALLS" \
  || { cat "$CALLS" >&2; fail 'preflight was not asked about the AGENT DIRECTORY this route selects'; }
# A RELATIVE auth_home is REFUSED, because it resolves against the pane's cwd and would select a
# DIFFERENT ACCOUNT -- the silent-wrong-account defect AGC-31 exists to stop.
write_providers "$(printf '%s' "$PROVIDER_AUTHHOME" | python3 -c 'import json,sys
doc = json.load(sys.stdin)
doc["accounts"][0]["auth_home"] = "relative/.pi-codex-github2"
print(json.dumps(doc))')"
rc=0; run_resolve impl-github2-luna > /dev/null || rc=$?
(( rc == 4 )) || { cat "$ROOT/stderr" >&2; fail "a RELATIVE agent directory must refuse with 4, got $rc"; }
grep -qF 'relative/.pi-codex-github2' "$ROOT/stderr" || { cat "$ROOT/stderr" >&2; fail 'the relative-dir refusal did not name the path'; }

# 3. A route that does not admit pi is refused with 4 rather than handed to pi's launcher.
write_routes '{"id":"claude-route","provider":"opendesign","account":"volker","model":"deepseek-v4.1-flash-eco-1214","effort":{"value":"high","stated_by":"route"},"harnesses":["claude"]}'
write_providers "$PROVIDER_KEYVAR"
rc=0; run_resolve claude-route > /dev/null || rc=$?
(( rc == 4 )) || { cat "$ROOT/stderr" >&2; fail "a non-pi route must refuse with 4, got $rc"; }
! grep -qF -- '--provider' "$CALLS" || { cat "$CALLS" >&2; fail 'a non-pi route reached preflight'; }

# 4. An UNDECLARED id is the LOADER's refusal (agctl routes exits 2), passed through as 2.
write_routes 'null'; write_providers "$PROVIDER_KEYVAR"
rc=0; FAKE_ROUTES_RC=2 run_resolve no-such-route > /dev/null || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "an undeclared route must refuse with 2, got $rc"; }
grep -qF "no-such-route" "$ROOT/stderr" || fail 'the refusal did not name the undeclared id'

# 5. An INCOMPLETE tuple never becomes a launch: half a route is not a route.
write_routes '{"id":"half","provider":"opendesign","account":"volker","model":"","effort":{"value":"high","stated_by":"route"},"harnesses":["pi"]}'
rc=0; run_resolve half > /dev/null || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "an incomplete tuple must refuse with 2, got $rc"; }
grep -qi 'incomplete' "$ROOT/stderr" || { cat "$ROOT/stderr" >&2; fail 'the incomplete tuple was not named as such'; }

# 6. An account the provider registry does not resolve is refused, never guessed.
write_routes "$ROUTE_KEYVAR"; write_providers '{"id":"opendesign","kind":"openai-compatible","api_dialect":"openai-compatible","base_url":null,"accounts":[{"id":"someoneelse","auth_home":null,"key_var":"OTHER_KEY","env_file":null}],"documented_default_effort":{"value":"xhigh","inherited":false}}'
rc=0; run_resolve od-eco > /dev/null || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "an unresolvable account must refuse with 2, got $rc"; }
! grep -q 'PREFLIGHT' "$CALLS" || fail 'an unresolvable account reached preflight'

# 7. An ILLEGAL effort (preflight exits 2) is a refusal BEFORE a pane is touched.
write_routes "$ROUTE_KEYVAR"; write_providers "$PROVIDER_KEYVAR"
rc=0; FAKE_PREFLIGHT_RC=2 run_resolve od-eco > /dev/null || rc=$?
(( rc == 5 )) || { cat "$ROOT/stderr" >&2; fail "an illegal effort must refuse with 5, got $rc"; }
grep -qF 'ILLEGAL' "$ROOT/stderr" || { cat "$ROOT/stderr" >&2; fail 'the illegal effort was not named'; }
[[ ! -s $ROOT/stdout ]] || fail 'an illegal effort produced a tuple anyway'

# 8. An UNDECIDED probe (preflight exits 1) is exit 6, NOT an illegal effort: unreachable is
#    not unsupported, and the two must not collapse into one verdict.
rc=0; FAKE_PREFLIGHT_RC=1 run_resolve od-eco > /dev/null || rc=$?
(( rc == 6 )) || { cat "$ROOT/stderr" >&2; fail "an undecided probe must exit 6, got $rc"; }
grep -qi 'undecided\|could not decide' "$ROOT/stderr" || { cat "$ROOT/stderr" >&2; fail 'the undecided probe was not distinguished from an illegal effort'; }

# 9. Arguments are refused by name before any program runs.
rc=0; bash "$TARGET" 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "a missing route id must refuse with 2, got $rc"
grep -q 'usage:' "$ROOT/stderr" || fail 'the usage line was not printed'
rc=0; bash "$TARGET" od-eco --nope 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "an unknown option must refuse with 2, got $rc"

echo 'PASS route resolve: a key_var route resolves the launcher tuple from the REGISTRY; an agent-directory route RESOLVES carrying its dir as the account selector while a RELATIVE dir refuses (AGC-32); a non-pi route refuses naming both halves; an undeclared id passes the loader refusal through; an incomplete tuple, an unresolvable account, an illegal effort and an undecided probe each refuse with their own code; no pane-touching program ever runs'
