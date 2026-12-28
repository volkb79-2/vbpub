#!/usr/bin/env bash
# The operator entry point contract: `ctl` is a pure pass-through, and every
# operator entry point answers `-h|--help` (the Q4 contract). A pass-through is
# checked by comparing the command `ctl` would run with the backend's own
# --print-command output, normalising only the per-invocation readiness PID.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CTL=${CTL_SCRIPT:-$SCRIPT_DIR/../ctl}
fail() { echo "FAIL: $*" >&2; exit 1; }
norm() { sed -E 's/-[0-9]{8}T[0-9]{6}Z/-STAMP/g' | sed -E 's/-[0-9]{4,}/-PID/g' | sed -E 's/328[0-9]{4}/PID/g'; }

[[ -x $CTL ]] || fail 'ctl is not executable'

out=$(bash "$CTL" --help 2>&1) || fail 'ctl --help did not exit 0'
grep -q 'usage: ctl' <<<"$out" || fail 'ctl --help does not print usage'
for verb in start resume restart job review compact state decisions persistence relaunch relaunch-run send status gate-slots config accounts models doctor harness; do
  grep -qE "^  $verb( |$)" <<<"$out" || fail "ctl --help does not list the $verb verb"
done

# LISTING IS NOT LOADING. A verb can be listed in `ctl --help` and still die before its own
# argument parser ever runs — the backend is loaded first, so an import-time failure (a sibling
# module loaded by path that expects to find itself in `sys.modules`) is invisible to the grep
# above and to every test that only exercises the verb through a fixture. Running each verb's
# own `--help` is the one check that executes a backend's module top-level with no side effects.
for verb in compact decisions persistence relaunch relaunch-run; do
  timeout 20 bash "$CTL" "$verb" --help >/dev/null 2>&1 \
    || fail "ctl $verb --help failed: the verb is listed but its backend does not load"
done

# 1. `ctl start -H pi` is byte-identical to pi-ctl-launch.sh (PID-normalised).
a=$(bash "$CTL" -H pi start --print-command vbpub-assay 2>&1 | norm)
b=$(bash "$SCRIPT_DIR/../pi-ctl-launch.sh" --fresh --print-command vbpub-assay 2>&1 | norm)
[[ $a == "$b" ]] || fail 'ctl start -H pi differs from pi-ctl-launch.sh'

# 2. A backend's own --help passes through unchanged.
a=$(bash "$CTL" send --help 2>&1 | norm)
b=$(bash "$SCRIPT_DIR/../pi-ctl-send.sh" --help 2>&1 | norm)
[[ $a == "$b" ]] || fail 'ctl send --help differs from pi-ctl-send.sh --help'
# accounts is pass-through too: a bare accounts prints the table, an explicit
# argument belongs to account-home.py (--help included).
a=$(bash "$CTL" accounts --help 2>&1 | norm)
b=$("$SCRIPT_DIR/../account-home.py" --help 2>&1 | norm)
[[ $a == "$b" ]] || fail 'ctl accounts --help differs from account-home.py --help'
a=$(bash "$CTL" state prune --help 2>&1 | norm)
b=$(python3 "$SCRIPT_DIR/../ctl-state-prune.py" --help 2>&1 | norm)
[[ $a == "$b" ]] || fail 'ctl state prune --help differs from ctl-state-prune.py --help'

# 3. config names the layer that is read; accounts lists labels.
out=$(bash "$CTL" config 2>&1) || fail 'ctl config failed'
grep -q 'committed default:' <<<"$out" || fail 'ctl config does not name the committed default'
grep -q 'host override:' <<<"$out" || fail 'ctl config does not name the host override'
# Step 1 (shadow): `ctl config` also reports the effective agctl snapshot (layer + source
# per key). A `true` seam proves the reporting line: the shell layers still print and the
# snapshot is reported UNAVAILABLE, never silently dropped.
out=$(CTL_CONFIG_AGCTL=false bash "$CTL" config 2>&1) || fail 'ctl config failed with the agctl seam'
grep -q 'effective snapshot: UNAVAILABLE' <<<"$out" || fail 'ctl config did not report an unavailable agctl snapshot'
grep -q 'host override:' <<<"$out" || fail 'ctl config lost the shell layers when agctl was unavailable'
# A seam that prints a snapshot is appended after the shell layers, and receives `config show`.
seamdir=$(mktemp -d "${TMPDIR:-/tmp}/ctl-config-seam.XXXXXX")
printf '%s\n' '#!/usr/bin/env bash' 'printf "SNAPSHOT-MARKER %s\\n" "$*"' > "$seamdir/agctl-seam"
chmod +x "$seamdir/agctl-seam"
out=$(CTL_CONFIG_AGCTL="$seamdir/agctl-seam" bash "$CTL" config 2>&1) || fail 'ctl config failed with a printing seam'
grep -q 'SNAPSHOT-MARKER config show' <<<"$out" || fail 'ctl config did not delegate config show to the agctl seam'
rm -rf -- "$seamdir"
out=$(bash "$CTL" accounts 2>&1) || fail 'ctl accounts failed'
[[ $(grep -c '	' <<<"$out") -ge 4 ]] || fail 'ctl accounts does not list the registry'
out=$(bash "$CTL" harness 2>&1) || fail 'ctl harness failed'
grep -q '^pi ' <<<"$out" || fail 'ctl harness does not name pi'

# 4. Usage refusals are exit 2 and start nothing.
bash "$CTL" nonsense >/dev/null 2>&1; [[ $? -eq 2 ]] || fail 'an unknown verb was not exit 2'
bash "$CTL" -H opencode start >/dev/null 2>&1; [[ $? -eq 2 ]] || fail 'opencode start was not refused with 2'
# AGC-29: the JOB arm used to run opencode-impl.sh against the operator's removal decision.
# Assert BOTH the exit code and the WORDS, so a future arm that refuses for an unrelated
# reason (a mistyped argument) cannot pass by exiting 2 alone.
rc=0; out=$(bash "$CTL" -H opencode job /tmp/x /tmp/y zz 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "opencode job exited $rc, not the refusal's 2"
grep -qi 'REMOVED' <<<"$out" || fail "opencode job was refused without saying it is REMOVED: $out"
grep -q 'ctl -H pi' <<<"$out" || fail 'the opencode refusal does not name what works instead'
bash "$CTL" -H pi restart >/dev/null 2>&1; [[ $? -eq 2 ]] || fail 'restart without --compact/--new was not refused with 2'
# AGC-80: BOTH modes together must be refused FOR THAT REASON, not merely exit 2. The old defect
# also exited 2 here (it ran the helper, which then refused a missing operand), so an assertion
# that checks only the CODE passes on the defect -- the assertion has to read the refusal.
out=$(bash "$CTL" -H pi restart --compact --new 2>&1); rc=$?
[[ $rc -eq 2 ]] || fail "restart with BOTH --compact and --new exited $rc, not 2: $out"
grep -q 'mutually exclusive' <<<"$out" || fail "restart accepted both modes and failed for another reason: $out"
grep -q -- '--compact' <<<"$out" || fail 'the conflict refusal does not name the mode it discarded'
# A REPEATED flag is one intent, not a conflict: it must get PAST the flag parser (it then fails
# on the missing operand, which is a different refusal and proves the parser accepted it).
out=$(bash "$CTL" -H pi restart --new --new 2>&1); rc=$?
grep -q 'mutually exclusive' <<<"$out" && fail "a REPEATED --new was refused as a conflict: $out"
[[ $rc -eq 2 ]] || fail "restart --new --new exited $rc, not the operand refusal's 2"
bash "$CTL" -H slack job >/dev/null 2>&1; [[ $? -eq 2 ]] || fail 'an unknown harness was not refused with 2'
# MINOR 8: the PUBLIC verb owns the mode. A selector that contradicts the verb is refused HERE
# (nothing started), for pi and claude alike, in both directions; the direct scripts keep their
# own argument handling for compatibility.
for pair in "-H pi start --resume --print-command vbpub-assay" \
            "-H claude start --resume --print-command" \
            "-H pi resume --fresh --print-command vbpub-assay" \
            "-H claude resume --fresh --print-command" \
            "-H claude resume --new --print-command"; do
  # shellcheck disable=SC2086 # the fixture words are split on purpose
  rc=0; out=$(bash "$CTL" $pair 2>&1) || rc=$?
  [[ $rc -eq 2 ]] || fail "contradictory mode '$pair' was not refused with 2 (rc=$rc): $out"
  grep -qi 'start was given\|resume was given' <<<"$out" \
    || fail "contradictory mode '$pair' did not name the contradiction: $out"
done
# The correct spelling still works and reaches the fresh launch (a --print-command, no side effects).
bash "$CTL" -H pi start --print-command vbpub-assay >/dev/null 2>&1 || fail 'ctl -H pi start --print-command broke'

# 4b. The cross-harness ROLE (AGC-10). `-r` must reach the launcher as
# `AGENT_ROLE`, the one name `agent_role` resolves, and an unusable role must be
# refused rather than handed to a launcher that would start under a default.
# What `ctl` must do is put the role in the CHILD's environment, and the only
# honest way to see that is a backend that reports it. `ctl doctor` dispatches to
# `ctl-doctor.sh` beside it, so a throwaway copy of the kit with an env-printing
# stub in that slot witnesses the export exactly, with no real launcher involved.
stubdir=$(mktemp -d "${TMPDIR:-/tmp}/ctl-role-stub.XXXXXX")
cp -- "$CTL" "$stubdir/ctl"
# The stub prints ITS OWN environment -- the single quotes are deliberate (the
# `%%` and `${...}` must reach the stub unexpanded), which shellcheck cannot see
# from here. Written through a quoted heredoc so the intent is explicit and the
# SC2016 suppression is attached to the text it is about.
cat > "$stubdir/ctl-doctor.sh" <<'STUB'
#!/usr/bin/env bash
printf 'AGENT_ROLE=%s\n' "${AGENT_ROLE-<unset>}"
STUB
chmod +x "$stubdir/ctl-doctor.sh"
out=$(cd "$stubdir" && bash ./ctl -r series-reviewer doctor 2>&1) \
  || fail 'the stub-backend ctl doctor failed'
[[ $out == 'AGENT_ROLE=series-reviewer' ]] \
  || fail "ctl did not hand the role to its child: $out"
# And the older spelling reaches the child canonically, so a reader of the
# child's environment sees one vocabulary rather than two.
out=$(cd "$stubdir" && bash ./ctl -r review doctor 2>&1) || fail 'the review alias run failed'
[[ $out == 'AGENT_ROLE=reviewer' ]] || fail "ctl did not canonicalise 'review': $out"
# No -r: nothing is set, and the backend decides its own default.
out=$(cd "$stubdir" && env -u AGENT_ROLE bash ./ctl doctor 2>&1) || fail 'the no-role run failed'
[[ $out == 'AGENT_ROLE=<unset>' ]] || fail "ctl set a role nobody asked for: $out"
rm -rf -- "$stubdir"
# The flag is a ROLE, not free text: `bogus` must die here, not at the launcher.
rc=0; out=$(bash "$CTL" -r bogus -H pi job /tmp/x /tmp/y zz 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "ctl accepted the role 'bogus' (exit $rc)"
grep -qi 'AGENT_ROLE' <<<"$out" || fail "the role refusal does not name AGENT_ROLE: $out"
bash "$CTL" -r >/dev/null 2>&1; [[ $? -eq 2 ]] || fail 'a bare -r was not refused with 2'

# 5. Every operator entry point answers --help with its own header, exit 0.
entries=(pi-ctl-launch.sh pi-impl.sh codex-impl.sh opencode-impl.sh pi-review.sh codex-review.sh
  codex-tmux.sh codex-window.sh claude-window.sh pi-compact-resume.sh pi-new-resume.sh compact-resume.sh clear-resume.sh
  pi-ctl-send.sh pi-ctx.sh pi-run-ctl.sh codex-models.sh ctl-status.sh ctl-limits.sh ctl-hygiene.sh
  ctl-doctor.sh job-check.sh job-status.sh resume-read.sh resume-usage-limited.sh hx.sh
  gate-run.sh remote-gate.sh chain-run.sh push-image.sh release-from-wt.sh start-after.sh
  skills-sync.sh account-home.py ctl-start.py ctl-state-prune.py ctl-persistence.py)
for entry in "${entries[@]}"; do
  command=(bash)
  [[ $entry == *.py ]] && command=(python3)
  out=$(timeout 10 "${command[@]}" "$SCRIPT_DIR/../$entry" --help </dev/null 2>&1)
  rc=$?
  [[ $rc -eq 0 ]] || fail "$entry --help exited $rc"
  n=$(printf '%s\n' "$out" | grep -c '[^[:space:]]')
  (( n >= 1 )) || fail "$entry --help printed nothing"
done

# 6. The SAFE-ALIAS names resolve to their script (naming scheme: h-<harness>-<role>).
alias_pairs=(h-pi-controller.sh:pi-ctl-launch.sh h-pi-pane.sh:pi-ctl-pane.sh
  h-pi-send.sh:pi-ctl-send.sh h-pi-ctx.sh:pi-ctx.sh h-pi-compact.sh:pi-compact-resume.sh
  h-pi-new.sh:pi-new-resume.sh h-codex-window.sh:codex-tmux.sh h-codex-models.sh:codex-models.sh
  h-pi-runctl.sh:pi-run-ctl.sh
  pi-impl.sh:h-pi-job.sh codex-impl.sh:h-codex-job.sh opencode-impl.sh:h-opencode-job.sh
  pi-review.sh:h-pi-review.sh codex-review.sh:h-codex-review.sh
  compact-resume.sh:h-claude-compact.sh clear-resume.sh:h-claude-new.sh)
for pair in "${alias_pairs[@]}"; do
  link=${pair%%:*} target=${pair#*:}
  [[ -L $SCRIPT_DIR/../$link ]] || fail "$link is not a symlink"
  [[ $(readlink "$SCRIPT_DIR/../$link") == "$target" ]] || fail "$link does not point at $target"
  bash "$SCRIPT_DIR/../$link" --help >/dev/null 2>&1 || fail "$link --help failed"
done

# AGC-38: material paths use `.review-d`; `.review` is reserved for the receipt.
material_scripts=(lib.sh h-pi-review.sh h-pi-job.sh job-check.sh job-status.sh ctl-status.sh)
for script in "${material_scripts[@]}"; do
  path=$SCRIPT_DIR/../$script
  if grep -nE 'REVIEW_MATERIAL_DIR=.*\.review($|["/])|inspect_review_material.*\.review(["/]|$)|<run>\.review/' "$path"; then
    fail "$script still spells review material at the receipt suffix"
  fi
done
for script in lib.sh h-pi-review.sh h-pi-job.sh; do
  grep -qF '.review-d' "$SCRIPT_DIR/../$script" \
    || fail "$script does not name the review material suffix .review-d"
done
runs_source=$SCRIPT_DIR/../../../agctl/src/agctl/runs.py
extensions_line=$(grep '^EXTENSIONS = ' "$runs_source") || fail 'agctl runs.py has no EXTENSIONS declaration'
[[ $extensions_line == *'"review"'* ]] || fail 'agctl no longer recognizes the review receipt extension'
[[ $extensions_line != *'"review-d"'* ]] || fail 'agctl must not recognize the .review-d material directory as an extension'
grep -qF 'def _review_path_kind(path: Path)' "$runs_source" \
  || fail 'agctl does not classify review path entries before the generic scan'
grep -qF 'mode = path.lstat().st_mode' "$runs_source" \
  || fail 'agctl review classification follows symlinks or misses dangling entries'
grep -qF 'review_receipt_kind' "$runs_source" \
  || fail 'agctl does not surface receipt and legacy-material classifications'

# 7. `ctl harness` is a COPY of the dispatcher's `case $verb` arms, and it printed
#    `claude  job -  review -` while `ctl:106`/`ctl:113` dispatch both. A copy that
#    is only asserted once ("it names pi") cannot catch that. Derive every row from
#    the SOURCE: grep the arm for each (verb, harness) pair, and the table must agree
#    with it in both directions -- a dispatch the table denies, and a dispatch the
#    table promises that does not exist.
ctl_src=$CTL
out=$(bash "$CTL" harness 2>&1) || fail 'ctl harness failed'
for harness_name in pi codex claude opencode; do
  row=$(grep -E "^$harness_name +" <<<"$out") || fail "ctl harness has no row for $harness_name"
  # Column order in the table is fixed; read it by name rather than by position guessing.
  # shellcheck disable=SC2034 # the five column names ARE used: `${!verb_name}` is an indirect expansion
  read -r _col_h pane resume job review restart <<<"$row"
  for verb_name in resume job review restart; do
    col=${!verb_name}
    # Does the dispatcher RUN something for this harness under this verb? A `refuse` arm is
    # NOT a dispatch: it is the opposite, the harness being turned away with a message. AGC-29
    # measured this: the job arm used to `run opencode-impl.sh`, and because this derivation
    # counted any arm line as "dispatched", the table and the dispatcher agreed with each
    # other while both contradicted the removal decision. Counting a refusal as a dispatch is
    # how that stayed green, so the arm's ACTION is now what decides.
    dispatched=no
    if awk -v v="  $verb_name)" -v h="      $harness_name)" '
         index($0, v) == 1 {inv=1; next}
         inv && /^  [a-z][a-z0-9_]*)/ {inv=0}
         inv && index($0, h) == 1 && $0 !~ /[; ]refuse / {found=1; exit}
         END {exit !found}' "$ctl_src"; then
      dispatched=yes
    fi
    # The table spells "not dispatched" two ways: `no` in the resume column and
    # `-` everywhere else. Both mean the same thing to a reader.
    case $col in
      no|-) table=no ;;
      *) table=yes ;;
    esac
    [[ $dispatched == "$table" ]] \
      || fail "ctl harness says $harness_name $verb_name=$col but the dispatcher's arms say dispatched=$dispatched"
  done
done


# --- CTL-133 WITNESS: `ctl state prune` must ARCHIVE what it removes ---------------------------
# The verb DELETED the sections it removed and archived nothing, while `ctl compact` preserves by
# default -- two verbs with the same effect on a state file, one reversible, one not. The operator's
# rule (2026-12-23): "prune must use explicit override, otherwise forbidden ... we must not use
# mechanical stupid actions on high level information." A removal that cannot be recovered is
# exactly that. Both halves are asserted: the marked text is ABSENT from STATE.md AND PRESENT in
# STATE-archive.md, so "archive nothing" fails and "remove nothing" fails too.
PRUNE_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-prune-archive.XXXXXX")
mkdir -p "$PRUNE_ROOT/topic"
printf '## 2026-12-23T01:00Z -- old\nPRUNE-ARCHIVE-MARKER-OLD\n\n## 2026-12-23T02:00Z -- mid\nmid-body\n\n## 2026-12-23T03:00Z -- new\nnewest-body\n' \
  > "$PRUNE_ROOT/topic/STATE.md"
prune_plan=$(bash "$CTL" state prune --state-dir "$PRUNE_ROOT/topic" --plan heading-ts:2026-12-23T01:00Z) \
  || { rm -rf -- "$PRUNE_ROOT"; fail 'ctl state prune --plan failed'; }
prune_id=$(sed -n 's/^plan: /plan: /p' <<<"$prune_plan" | tail -1 | sed 's/plan: //')
[[ -n $prune_id ]] || { rm -rf -- "$PRUNE_ROOT"; fail 'ctl state prune printed no plan id'; }
bash "$CTL" state prune --state-dir "$PRUNE_ROOT/topic" --apply "$prune_id" heading-ts:2026-12-23T01:00Z \
  >/dev/null 2>&1 || { rm -rf -- "$PRUNE_ROOT"; fail 'ctl state prune --apply failed'; }
[[ $(grep -c 'PRUNE-ARCHIVE-MARKER-OLD' "$PRUNE_ROOT/topic/STATE.md") == 0 ]] \
  || { rm -rf -- "$PRUNE_ROOT"; fail 'prune did not remove the selected section (witness for the ARCHIVE half is meaningless)'; }
[[ $(grep -c 'PRUNE-ARCHIVE-MARKER-OLD' "$PRUNE_ROOT/topic/STATE-archive.md") == 1 ]] \
  || { rm -rf -- "$PRUNE_ROOT"; fail 'CTL-133: ctl state prune DELETED the section and archived NOTHING (it must preserve the removed text in STATE-archive.md)'; }
rm -rf -- "$PRUNE_ROOT"

echo "PASS ctl: verbs listed, pass-through byte-identical, config/accounts/harness answer, refusals exit 2, $((${#entries[@]}+2)) help pages exit 0, harness table matches the dispatcher, prune archives what it removes"
