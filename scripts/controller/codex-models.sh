#!/usr/bin/env bash
set -u
# codex-models.sh [--home PATH] [--json] [--efforts]
# Query the Codex model catalog from the CONSOLE (no TUI): the app-server's `model/list`
# JSON-RPC over stdio. The TUI's `/model` picker shows DISPLAY names and only the server's
# default page; this prints the SLUG `-m` takes, the display name, the default reasoning
# effort and the effort levels the model actually accepts.
#
# --home PATH   CODEX_HOME to ask (default $HOME/.codex2; the two homes are different
#               ChatGPT accounts and their catalogs differ)
# --json        one document on stdout: {"home":..., "models":[{id,displayName,...}]}
# --efforts     also print each model's supported reasoning efforts
#
# The handshake needs the three messages spaced in time: sent in one burst, the server
# processes initialize and the pipe closes before model/list is answered (measured).
#
# Exit codes: 0 the catalog was read; 2 bad arguments or no answer (server refused, auth
# problem, or a codex without the experimental app-server); 3 the answer carried no
# `model/list` result.
home=${HOME}/.codex2
json=0 efforts=0
while (( $# )); do
  case $1 in
    --home) home=${2:-}; shift 2 || { echo "usage: ${0##*/} [--home PATH] [--json] [--efforts]" >&2; exit 2; } ;;
    --json) json=1; shift ;;
    --efforts) efforts=1; shift ;;
    -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
command -v codex >/dev/null 2>&1 || { echo "ERROR codex not found in PATH" >&2; exit 2; }
out=$( { printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"clientInfo":{"name":"codex-models","version":"1"}}}'
          sleep 1
          printf '%s\n' '{"jsonrpc":"2.0","method":"initialized","params":{}}'
          sleep 1
          printf '%s\n' '{"jsonrpc":"2.0","id":2,"method":"model/list","params":{"limit":50}}'
          sleep 3
        } | CODEX_HOME=$home timeout 25 codex app-server --stdio 2>/dev/null ) || {
  echo "ERROR the app-server did not answer for CODEX_HOME=$home" >&2; exit 2; }
[[ -n $out ]] || { echo "ERROR no answer from the app-server (CODEX_HOME=$home)" >&2; exit 2; }
python_code=$(cat <<'PY'
import json, os, sys
home, as_json, want_efforts = sys.argv[1], sys.argv[2] == "1", sys.argv[3] == "1"
models = None
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        msg = json.loads(line)
    except json.JSONDecodeError:
        continue
    if msg.get("id") == 2 and isinstance(msg.get("result"), dict):
        models = msg["result"].get("data") or []
if models is None:
    print("ERROR the answer carried no model/list result", file=sys.stderr)
    sys.exit(3)
rows = [{
    "id": m.get("id") or m.get("model"),
    "displayName": m.get("displayName"),
    "defaultReasoningEffort": m.get("defaultReasoningEffort"),
    "supportedReasoningEfforts": [e.get("reasoningEffort") for e in (m.get("supportedReasoningEfforts") or [])],
    "hidden": m.get("hidden", False),
} for m in models]
if as_json:
    print(json.dumps({"home": home, "models": rows}, indent=1))
    sys.exit(0)
print(f"CODEX_HOME={home}: {len(rows)} models")
for r in rows:
    line = f"  {r['id']:20} {('[' + r['displayName'] + ']') if r['displayName'] else '':22} default effort={r['defaultReasoningEffort']}"
    if r["hidden"]:
        line += "  (hidden from the picker)"
    print(line)
    if want_efforts and r["supportedReasoningEfforts"]:
        print("      efforts: " + ", ".join(r["supportedReasoningEfforts"]))
PY
)
printf '%s' "$out" | python3 -c "$python_code" "$home" "$json" "$efforts"
