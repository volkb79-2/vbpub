#!/usr/bin/env bash
# Print the newest RESUME HERE block of the handover file, bounded for a readback.
# Usage: resume-read.sh [role]
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -u
# resume-read.sh [<topic>]
# NO ARGUMENT is enough in a harness terminal (a tmux pane or any terminal that exports the
# session id): the topic is derived, first match, from the env carriers the hook reads (`CTX_TOPIC`,
# then `PI_CTL_NAME`), then the session's RECORDED marker
# `<state>/sessions/<session-id>/topic` read with `CLAUDE_CODE_SESSION_ID` (the id
# the hook receives in its JSON) or `CTL_SESSION_ID` (exported by the launchers), then a working
# directory inside a topic directory (`<state>/<topic>` holding a readable STATE.md). An explicit
# argument always wins and never falls back; an unknown derived name is refused like an unknown
# argument.
# ONE call after a restart or compaction: prints exactly the slices of the state files a restarted
# controller session needs (not whole files), each under a header
#   == <path> [<slice>] (<bytes> B, cap <cap> B) ==
# and truncated at its cap with a visible marker at BOTH ends: the bottom marker says how many bytes
# were dropped, and a truncated HEAD slice also announces the loss at the TOP, naming the headings/keys
# the reader does NOT get (AGC-71; a head slice keeps its START, so without the top notice the first
# screen reads as a complete document). A slice that is within its cap is printed unchanged. A slice
# that cannot be printed keeps the same
# header and says why in the slice word instead of the size: MISSING (no such file),
# SKIPPED ... (a rule suppressed it), none (the file is absent by design, as a role's plan),
# unreadable (the file exists and cannot be read), unavailable (a derivation that had to run
# could not). Read-only: no network (git log reads the local
# origin/main ref, there is no fetch), nothing is written. Exit 0 whenever a role was read (a
# missing file prints a MISSING header and the read goes on), 2 for a
# configuration-load refusal or an unknown or missing role.
#   main                 the distinguished coordinator read: PRIME-main-controller.md; its own
#                        plan file (`<state>/../plan.yaml`); its newest RESUME block; programme
#                        section 8, operator decisions and git/worktrees.
#   <role>               every on-disk .controller-state/<role>/STATE.md role, plus the managed
#                        PI_CTL_NAME alias when it names such a directory. All use the topic slice:
#                        STATE, the role's own plan file (`<state>/<role>/plan.yaml`), [DECISIONS],
#                        newest HANDOFF block, newer successor, PRIME and programme 1-3 headings + 8.
#                        PRIME-<role>.md is preferred; <role>/PRIME.md is the existing fallback.
#                        A role exists only while its STATE.md is readable; unknown names are refused.
# THE PLAN SLICE: the plan path is DERIVED, never spelled here: this script asks
# `hooks/ctx-hooks.py plan-path <role>`, the same function the forced-yield hook uses to decide
# which plan file a session may WRITE. A project controller's plan therefore sits beside its own
# STATE.md and main's stays at the state root's parent: one derivation, two languages, no drift
# (AGC-43; a project controller following the old bare `plan.yaml` wrote MAIN's plan).
# Settings: RESUME_READ_STATE and RESUME_READ_REPO are DERIVED here (nearest
# .controller-state above the current directory, else the one of the checkout holding
# this script; and that checkout, where git runs). Everything else is configuration and
# lives in scripts/controller/.env.controller, which this script loads through
# `controller_load_config` (lib.sh) like every other controller entrypoint: a host may
# override it in controller.local.env and the caller's environment always wins. The
# keys there are RESUME_READ_PROGRAM, RESUME_READ_TOTAL and RESUME_READ_CAP_<SLICE>
# (PRIME, PLAN, BLOCK, UPDATES, DECISIONS, GIT, STATE, SUCCESSOR). `PROGRAM-*/PROGRAM.md` is NOT a
# slice any more (CTL-190): a single-controller-era artifact's `## 1-3.` headings and its section 8
# tail were served to every role on every resume, which is the harm -- a role's world-view is its
# OWN prime and its own state, not another era's programme log.
# OUTPUT BUDGET: the Bash tool turns output above about 30,000 characters into a persisted file with
# a 2 KB preview, so ONE call must stay under it. RESUME_READ_TOTAL is that budget: each cap below is
# scaled down, proportionally and in whole bytes, when the number of slices a role prints times their
# caps would exceed it (a slice that is printed under its cap keeps its bytes, so the output is at
# most the budget plus the headers). Setting it to 0 disables the scaling (the caps apply as written).
# THIS ARITHMETIC IS MIRRORED, ONCE, in `ctl-compact.py` (`fit_caps` / `effective_cap`), because
# `ctl compact`, `ctl persistence` and `ctl-hygiene.sh` must report the cap a successor's read
# ACTUALLY applies - not the declared one (AGC-71/D1: a receipt certified a 2,975 B block against
# 3,000 B while this script printed that block at 2,625 B). This script stays the RUNTIME authority and
# a test pins the two against one role's real geometry.
# Truncation keeps the start of a slice, except for the TAIL slices (the update lines, and STATE when
# it declares a tail direction), which keep the newest end. A cap cuts bytes, so a multi-byte
# character at the cut can be split.

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# AGC-84: the read geometry (state base, handoff base, no-arg topic derivation) has ONE Python
# implementation in agctl/src/agctl/controller/persistence.py exposed through this helper. The
# bash bodies below stay byte-identical FALLBACKS for a tree where the helper is absent (the
# deployed flat/ copy) or cannot run.
GEOMETRY_PY=$SCRIPT_DIR/ctl-read-geometry.py
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
# Configuration only (not controller_init): this read is offline and must create no
# directory. The caps below are config, not literals, so a host can tune one read's
# budget without editing this script.
controller_load_config || exit 2
REPO=${RESUME_READ_REPO:-$(cd -- "$SCRIPT_DIR/../.." && pwd -P)}
# PROGRAM RETIREMENT (2026-12-24): there is no `$PROGRAM` any more. `PROGRAM-2026-11-24/` is
# retired, and the SHARED prime fallback it used to supply is GONE -- every role now reads its
# OWN `<role>/PRIME.md` (rendered by `ctl prime` from the generic template both harnesses use),
# and a role without one is TOLD where one belongs rather than handed a programme-era file.
# `RESUME_READ_PROGRAM` is therefore no longer read; setting it changes nothing (test-pinned).
# Which topics print a HANDOFF block is decided by the FILE, not by a list: a topic
# that keeps a HANDOFF.md with a `## RESUME HERE #N` block gets it, and one without
# keeps its MISSING header. A second hard-coded list drifted from the role derivation
# exactly the way a role table would (a project's HANDOFF.md was silently dropped),
# so the file itself is the authority.
# The output budget: the Bash tool inlines output up to about 30,000 characters and persists anything
# larger (2 KB preview), which turns the "ONE call" orientation into a second Read. The budget covers
# the widest shape that prints WITHOUT scaling (the plain topic: 28,000 B, including the 15,000 B STATE
# cap the operator asked for) and leaves about 1,700 B for the headers and truncation markers a fully
# truncated read carries (one is ~150 B; measured 1,235 B over 8 slices, 2026-12-16), so ONE call stays
# under the inline limit. A shape that adds still more (a topic's DECISIONS.md, its HANDOFF block and
# update lines) is scaled down by fit_caps instead, proportionally.
TOTAL=${RESUME_READ_TOTAL:?RESUME_READ_TOTAL is not set: it comes from scripts/controller/.env.controller (bytes, 28000 in the shipped default)}
# Caps in bytes per slice (about 4 bytes per token: the whole main read stays near 15k tokens).
# STATE.md is the living state of a topic, so it keeps the largest share: MAIN sums to 16,700 B and
# the plain topic to 28,000 B, which IS the budget (so neither is scaled and every cap arrives as
# written). A topic that also prints DECISIONS.md or a HANDOFF block and update lines is scaled down.
CAP_PRIME=${RESUME_READ_CAP_PRIME:?RESUME_READ_CAP_PRIME is not set: it comes from scripts/controller/.env.controller}
# The role's OWN plan file. It is the anchor AGENTS.md names, so it is printed for every role; the
# derivation lives in the hook (see the header) and this script only asks it for the path.
CAP_PLAN=${RESUME_READ_CAP_PLAN:?RESUME_READ_CAP_PLAN is not set: it comes from scripts/controller/.env.controller}
CAP_BLOCK=${RESUME_READ_CAP_BLOCK:?RESUME_READ_CAP_BLOCK is not set: it comes from scripts/controller/.env.controller}
# The OPT-IN headroom for a handover block (operator 2026-12-18, "both ways"). A SIBLING of the cap,
# NEVER passed through fit_caps: it is printed only when RESUME_READ_BLOCK_EXTRA=1, so a role's
# default read is byte-identical to before this existed. An absent knob is 0 (no extra), not a
# failure -- this is the one place an absent default is the SAFE direction.
CAP_BLOCK_EXTRA=${RESUME_READ_CAP_BLOCK_EXTRA:?RESUME_READ_CAP_BLOCK_EXTRA is not set: it comes from scripts/controller/.env.controller}
[[ $CAP_BLOCK_EXTRA =~ ^[0-9]+$ ]] || CAP_BLOCK_EXTRA=0
CAP_UPDATES=${RESUME_READ_CAP_UPDATES:?RESUME_READ_CAP_UPDATES is not set: it comes from scripts/controller/.env.controller}
CAP_DECISIONS=${RESUME_READ_CAP_DECISIONS:?RESUME_READ_CAP_DECISIONS is not set: it comes from scripts/controller/.env.controller}
CAP_GIT=${RESUME_READ_CAP_GIT:?RESUME_READ_CAP_GIT is not set: it comes from scripts/controller/.env.controller}
CAP_STATE=${RESUME_READ_CAP_STATE:?RESUME_READ_CAP_STATE is not set: it comes from scripts/controller/.env.controller}

# The one PROVABLE relief a controller can take when STATE is over its cap (CTL-153/CTL-156). It is
# stated, not prescribed: the tool knows that a pointer stub whose body is in the archive is removable,
# and it knows NOTHING about which of a controller's own sections are obsolete. The operator's binding
# rule (docs/design/agctl/DECISION-2026-12-22-state-is-judgement-not-quota.md) is that the second
# question is the CONTROLLER's; the old advice here ("shorten it to what the next session needs")
# presented a mechanical edit as the required course, which is the thing that was rejected.
STATE_RELIEF_SENTENCE='Only ONE relief is mechanical: "ctl persistence --release" removes pointer stubs whose bodies are provably in the archive. Which of your own sections to retire is YOUR judgement, not a byte count --- move one with "ctl persistence --move", or keep them.'
CAP_SUCCESSOR=${RESUME_READ_CAP_SUCCESSOR:?RESUME_READ_CAP_SUCCESSOR is not set: it comes from scripts/controller/.env.controller}
# Decisions are NOT state: a binding decision outlives the STATE section it was written in, so it
# is printed from its own file (DECISION-decisions-vs-state-20261214.md). Its cap is generous on
# purpose: the point is that a successor reads the rules that still bind without re-deriving them.
CAP_DECISION_FILE=${RESUME_READ_CAP_DECISION_FILE:?RESUME_READ_CAP_DECISION_FILE is not set: it comes from scripts/controller/.env.controller}

# The caps a role's slices are printed under, scaled to fit the output budget: main prints PRIME,
# its plan, block, update lines, the last decision sections and the git log; a topic prints STATE,
# its plan, [DECISIONS], [its HANDOFF block and update lines], the successor and PRIME. Every cap
# listed here is a slice that IS printed, so each is counted; a slice that may not be printed (a
# topic's DECISIONS.md) is counted by the caller only when the file exists (see read_topic).
# CTL-190: `PROGRAM.md`'s headings and section 8 are NOT here -- that slice is gone.
fit_caps() {
  local total=0 cap scale=0
  for cap in "$@"; do total=$((total + cap)); done
  if [[ -z ${TOTAL//[0-9]/} && $TOTAL -gt 0 && $total -gt $TOTAL ]]; then
    scale=$((total - TOTAL))
  fi
  for cap in "$@"; do
    printf '%s\n' "$((cap - (cap * scale + total - 1) / total))"
  done
}

usage() {
  local state=$1 requested=${2-} roles
  roles=$(role_names "$state" | paste -sd '|' -)
  echo "usage: ${0##*/} <${roles}>" >&2
  # A FAILED READ MUST SAY HOW TO FIX IT. The two prerequisites are not guessable --
  # a new project has no STATE.md yet, and a state directory that does not exist
  # cannot be named -- so an operator who is STARTING a project sees only this usage
  # line and cannot tell that the missing piece is the file. Measured 2026-12-15:
  # the operator made the directory, ran this, and got the usage text.
  if [[ -n $requested ]]; then
    echo "  '${requested}' is not a readable role. To START one, write .controller-state/${requested}/STATE.md" >&2
    echo "  first -- that file is what makes the role real, and its absence is how a typo is refused." >&2
    echo "  Then rerun this. A new controller needs no repo edit and no list entry." >&2
  fi
}

# handoff_base <role> <state>: the directory whose HANDOFF.md the reader serves (CTL-205/206/207).
# ONE predicate for the HANDOVER slice across ALL consumers (claude's resolve_handoff, pi's
# handoverPointer, and this reader): a directory owns the handover iff it BELONGS to the role (an
# _owns check -- one of the role's index rows, never a `<dir>/topic` marker) AND it HOLDS
# a HANDOFF.md. Both halves matter: the export and the index row are CANDIDATES, not authorities --
# each is honoured only when it actually has the file AND the dir is the role's (this reader used to
# honour CTL_SESSION_DIR blindly, and `pi-ctl-launch.sh` exports an empty sessions/vbpub-<role> dir
# that holds NO HANDOFF, so a pi pane printed `MISSING` while a claude pane printed the real #101 --
# the SAME role resolved differently BY HARNESS, the clause this goal forbids, MEASURED 2026-12-25).
# The ORDER mirrors session_dir(): the launcher export first (ownership-checked), then the role row,
# then the role directory (the fallback, which may itself carry a HANDOFF for an un-migrated role).
# STATE/DECISIONS keep their own STATE.md-gated `base` -- only the HANDOVER slice uses this predicate,
# because a migrated role's STATE and a session dir's HANDOFF can legitimately identify different dirs.
# _owns <dir> <role> <state>: TRUE iff <dir> IS one of <role>'s registered `sessions/index.tsv` rows --
# OWNERSHIP BY REGISTRATION, never by a `<dir>/topic` marker (pi's recordRoleForSession stamps the marker into
# WHATEVER CTL_SESSION_DIR was exported, so a marker check trusts a foreign export; MEASURED
# 2026-12-25) and never by the export itself. Any OTHER dir -- a stale/misdirected export, a foreign
# pane's dir -- is not owned, so it can never supply another role's handover (CTL-206, CTL-187 class).
_owns() {
  # OWNERSHIP IS REGISTRATION, never a `<dir>/topic` marker: pi's recordRoleForSession writes the
  # marker into WHATEVER CTL_SESSION_DIR was exported, so a foreign/stale export gets this role's
  # marker stamped into it and a marker-based check would trust the dir it must refuse (MEASURED
  # 2026-12-25). `sessions/index.tsv` is the authoritative row (CTL-187's precedent).
  local d=$1 r=$2 st=$3 reg_role reg_dir row real realreg idx=$3/sessions/index.tsv
  real=$(realpath -m -- "$d" 2>/dev/null || printf '%s' "$d")
  [[ -r $idx ]] || return 1
  while IFS=$'\t' read -r reg_role reg_dir; do
    [[ $reg_role == "$r" && -n $reg_dir ]] || continue
    case $reg_dir in /*) row=$reg_dir ;; *) row=$st/sessions/$reg_dir ;; esac
    realreg=$(realpath -m -- "$row" 2>/dev/null || printf '%s' "$row")
    [[ $realreg == "$real" ]] && return 0
  done < "$idx"
  return 1
}

handoff_base() {
  local role=$1 state=$2 dir sdir helper_dir
  if [[ -f $GEOMETRY_PY ]]; then
    helper_dir=$(python3 -I "$GEOMETRY_PY" handoff "$role" "$state" 2>/dev/null) || helper_dir=
    if [[ -n $helper_dir ]]; then printf '%s\n' "$helper_dir"; return; fi
  fi
  # EXPLICIT AND IT WINS -- but existence-gated (CTL-221): a RESUME_HANDOFF_DIR naming a dir with
  # NO HANDOFF.md is SERVED BLINDLY here (MISSING header) while claude (ctx-hooks.py:791), pi
  # (core.mjs:2073) and the writer (ctl-compact.handoff_base) all SKIP it and fall through to the
  # role row -- four consumers, two rules on one env. The reader now SKIPS a non-file override too,
  # so all four agree: an override selects a handover only when a handover is there.
  if [[ -n ${RESUME_HANDOFF_DIR:-} && -e ${RESUME_HANDOFF_DIR}/HANDOFF.md ]]; then printf '%s\n' "$RESUME_HANDOFF_DIR"; return; fi
  # The export and the index row are CANDIDATES (each honoured only when it actually holds a
  # HANDOFF.md), and the export is honoured ONLY when it BELONGS to this role (_owns): pi exports
  # CTL_SESSION_DIR on EVERY pane, so a stale/misdirected export must not supply another role's
  # handover (CTL-206). Presence, NOT a RESUME-block validity, selects the file, so claude/pi/reader
  # agree before the first block exists (CTL-207). The role row itself is OWNER by definition, so it
  # needs no _owns call.
  if [[ -n ${CTL_SESSION_DIR:-} && -e ${CTL_SESSION_DIR}/HANDOFF.md ]] && _owns "${CTL_SESSION_DIR}" "$role" "$state"; then
    printf '%s\n' "$CTL_SESSION_DIR"; return
  fi
  if [[ -n ${RESUME_SESSION_DIR:-} && -e ${RESUME_SESSION_DIR}/HANDOFF.md ]] && _owns "${RESUME_SESSION_DIR}" "$role" "$state"; then
    printf '%s\n' "$RESUME_SESSION_DIR"; return
  fi
  # Resolve the ROLE ROW directly, NOT via session_dir(): session_dir re-honours CTL_SESSION_DIR
  # unconditionally and would hand back the same empty export this function just rejected.
  local index=$state/sessions/index.tsv
  if [[ -r $index ]]; then
    # EVERY row of the role, not just the FIRST: claude's registered_session_dirs and pi's indexRows
    # both iterate ALL of a role's rows and name the first one that HOLDS a HANDOFF.md, so taking only
    # the first `exit`-ing row made the reader print MISSING for a role whose 2nd row is the real
    # handover while both resolvers named it (CTL-209; no such shape exists in today's index -- one row
    # per role -- but nothing pins that, and a disagreement is cheap to remove here).
    while IFS=$'\t' read -r reg_role reg_dir; do
      [[ $reg_role == "$role" && -n $reg_dir ]] || continue
      case $reg_dir in /*) sdir=$reg_dir ;; *) sdir=$state/sessions/$reg_dir ;; esac
      if [[ -e $sdir/HANDOFF.md ]]; then printf '%s\n' "$sdir"; return; fi
    done < "$index"
  fi
  printf '%s\n' "$state/$role"
}

state_dir() {
  if [[ -n ${RESUME_READ_STATE:-} ]]; then printf '%s\n' "$RESUME_READ_STATE"; return; fi
  local dir=$PWD
  while [[ -n $dir && $dir != / ]]; do
    if [[ -d $dir/.controller-state ]]; then printf '%s\n' "$dir/.controller-state"; return; fi
    dir=$(dirname -- "$dir")
  done
  printf '%s\n' "$REPO/.controller-state"
}

TMP=$(mktemp "${TMPDIR:-/tmp}/resume-read.XXXXXX") || exit 1
trap 'rm -f -- "$TMP"' EXIT

# omitted_names <cap>: the headings and top-level keys the reader does NOT get, as a short list.
# "46 B omitted" tells a reader nothing about whether the missing part matters; a plan whose whole
# operative body (goal:/in_flight:/ready:/later:) begins past the cut is the measured case (a 16,746 B
# plan.yaml under a 1,312 B cap showed only front matter). Naming the headings is the fact that
# makes the loss actionable. Bounded to five, and each shortened, so the notice stays one line; it is
# a HEADER line and it is NOT counted against the slice's cap.
#
# A LINE IS NAMED ONLY IF IT IS STRUCTURE. The first shape matched any `key:` line and then set a
# sticky flag, so every line after it -- including BODY text that happened to carry a colon -- was
# echoed verbatim into a header ABOVE the cut: the notice leaked the very content the cap exists to
# withhold (measured 2026-12-18, `BODY-SECRET-BELOW-CUT` printed in the notice). So each name is
# decided on its OWN line, with no stickiness, and a line that is neither a `## ` heading nor a
# column-0 key is never printed.
omitted_names() {
  local cap=$1
  tail -c "+$((cap + 1))" -- "$TMP" | awk '
    function name(line) {
      line = length(line) > 48 ? substr(line, 1, 47) "..." : line
      gsub(/[[:space:]]+$/, "", line)
      out = out (count > 1 ? ", " : "") "\"" line "\""
    }
    /^## / { if (++count <= 5) name($0); next }
    /^[A-Za-z_][A-Za-z0-9_.-]*[[:space:]]*:/ { if (++count <= 5) name($0); next }
    END { printf "%s", out }'
}

# emit <path> <slice> <cap> <head|tail>: the slice text is in $TMP; print header, text, truncation marker.
#
# A HEAD SLICE ANNOUNCES ITS LOSS AT THE TOP AS WELL AS THE BOTTOM (AGC-71). The bottom marker alone
# is honest only to a reader who reaches the bottom, and a slice's first screen is exactly what a
# skimming successor uses as its briefing: the measured case lost a plan's entire operative body
# below a cut that looked like a complete front-matter document. A slice WITHIN its cap prints
# exactly what it always did (header, then the text, nothing else).
emit() {
  local path=$1 slice=$2 cap=$3 mode=${4:-head} extra=${5:-0} bytes pct names
  bytes=$(wc -c < "$TMP")
  bytes=${bytes//[[:space:]]/}
  printf '== %s [%s] (%s B, cap %s B) ==\n' "$path" "$slice" "$bytes" "$cap"
  if (( bytes <= cap )); then
    cat -- "$TMP"
  elif [[ $mode == tail ]]; then
    printf '[... TRUNCATED: the first %s B of this slice are omitted (cap %s B); read the file for them ...]\n' "$((bytes - cap))" "$cap"
    tail -c "$cap" -- "$TMP"
    echo
  else
    pct=$(( (cap * 100 + bytes / 2) / bytes ))
    names=$(omitted_names "$cap")
    printf '[... TRUNCATED: only the first %s B of this %s B slice are shown below (%s%%); the rest of this file is NOT shown%s -- read the file for it ...]\n' \
      "$cap" "$bytes" "$pct" "${names:+ (omitted below: $names)}"
    head -c "$cap" -- "$TMP"
    printf '\n[... TRUNCATED: %s B omitted after the first %s B (cap); read the file for the rest ...]\n' "$((bytes - cap))" "$cap"
    # BOTH WAYS (operator 2026-12-18): when the caller asked for the fuller handover read, print the
    # tail this cap cut INSTEAD no -- the header line above still states the declared cap, so the
    # judgement a successor reads is unchanged and only the accommodation is added. Bounded by the
    # EXTRA knob (a sibling of the cap, deliberately NOT in fit_caps), so this can never grow a
    # role's default read. Nothing is invented: these are the bytes already in the file.
    if [[ ${RESUME_READ_BLOCK_EXTRA:-} == 1 && $extra == 1 ]]; then
      printf '[... EXTRA (opt-in): the %s B after the cap, from the same file ...]\n' "$((bytes - cap))"
      tail -c +"$((cap + 1))" -- "$TMP" | head -c "$CAP_BLOCK_EXTRA"
      printf '\n[... EXTRA ended: at most %s B beyond the %s B cap ...]\n' "$CAP_BLOCK_EXTRA" "$cap"
    fi
  fi
}

missing() { printf '== %s [%s] MISSING ==\n' "$1" "$2"; }

# whole_file <path> <slice> <cap>
whole_file() {
  if [[ -r $1 ]]; then cat -- "$1" > "$TMP"; emit "$1" "$2" "$3"; else missing "$1" "$2"; fi
}

# decisions_slice <path> <cap>: DECISIONS.md by its DECLARED order (DEC-018, R7). The block's
# `decisions-order: descending` (every live file is newest-first) keeps today's head slice; an
# `ascending` declared file gets the TAIL slice (the newest entries); no block -> unchanged
# whole_file head slice. An invalid declared value refuses the slice, like STATE.
decisions_slice() {
  local file=$1 cap=$2 order raw
  if [[ ! -r $file ]]; then missing "$file" "DECISIONS (binding; valid until revoked or changed)"; return; fi
  order=""
  if fm_first_line_is_block "$file" DECISIONS; then
    raw=$(front_matter_get "$file" decisions-order)
    case $raw in
      ascending|descending) order=$raw ;;
      *)
        printf '== %s [DECISIONS] INVALID-ORDER ==\n' "$file"
        printf 'DECISIONS.md declares an INVALID decisions-order. The reader serves NEITHER end: there is no safe end to serve.\n'
        printf 'valid values: ascending (newest decision LAST), descending (newest decision FIRST)\n'
        printf 'offending line: # decisions-order: %s\n' "$raw"
        return ;;
    esac
  fi
  if [[ $order != ascending ]]; then
    whole_file "$file" "DECISIONS (binding; valid until revoked or changed)" "$cap"
    return
  fi
  cat -- "$file" > "$TMP"
  emit "$file" "DECISIONS (declared: decisions-order ascending; newest at the END)" "$cap" tail
}

# ── DEC-018: the DECLARED-ORDER front-matter (DECISION-state-front-matter-20261225) ──────────
# Read from the FIRST 2 KB only. The block is the tool's; when it is present and valid it DECLARES
# the order (`state-order: ascending|descending`; DECISIONS.md: `decisions-order:`); the date
# heuristics below remain the FALLBACK for a hand-authored file with no block (today's behaviour).
# An INVALID declared state-order REFUSES the slice (there is no safe end to serve); a declared
# order whose heading seqs are non-monotonic still SERVES the declared end and NAMES the violating
# seqs in the WARN (serve-and-name). `state-layout` is ADVISORY: named in the WARN, never used to
# decide the slice.
fm_first_line_is_block() { # <file> <STATE|DECISIONS>: 0 when the first line is that block's header
  local first
  first=$(head -c 2048 -- "$1" 2>/dev/null | head -n 1)
  [[ $first == "# ── $2 front-matter (written by ctl; do not edit) "* ]]
}

front_matter_get() { # <file> <key>: the key's value (comment stripped); empty when absent
  head -c 2048 -- "$1" 2>/dev/null | awk -v k="$2" '
    NR == 1 { next }
    /^# ─+$/ { exit }
    index($0, "# " k ":") == 1 {
      line = $0
      sub("^# " k ": *", "", line)
      sub(/[[:space:]]*#.*$/, "", line)
      sub(/[[:space:]]+$/, "", line)
      print line
      exit
    }'
}

# state_declared_order <file>: prints `ascending`/`descending` when the block declares one of the
# two valid values; `invalid:<raw>` for any other value (or a missing state-order key); nothing
# when there is no STATE front-matter block at all.
state_declared_order() {
  fm_first_line_is_block "$1" STATE || return 0
  local value
  value=$(front_matter_get "$1" state-order)
  case $value in
    ascending|descending) printf '%s' "$value" ;;
    *) printf 'invalid:%s' "$value" ;;
  esac
}

# state_seq_violations <file> <order>: heading seqs that break the declared order, comma-joined.
state_seq_violations() {
  head -c 4096 -- "$1" 2>/dev/null >/dev/null  # readability only
  awk -v ord="$2" '
    /^## / && $0 ~ / seq [0-9]+$/ {
      line = $0
      sub(/^.* seq /, "", line)
      n = line + 0
      if (seen && ((ord == "ascending" && n <= prev) || (ord == "descending" && n >= prev))) {
        out = out (bad++ ? "," : "") n
      }
      prev = n; seen = 1
    }
    END { printf "%s", out }' "$1" 2>/dev/null
}

# invalid_state_order_slice <file> <raw>: REFUSE the slice, serve NEITHER end (R4). No safe end
# exists when the file's own declaration is not one of the two valid values.
invalid_state_order_slice() {
  printf '== %s [STATE] INVALID-ORDER ==\n' "$1"
  printf 'STATE.md declares an INVALID state-order. The reader serves NEITHER end: there is no safe end to serve.\n'
  printf 'valid values: ascending (newest section LAST), descending (newest section FIRST)\n'
  printf 'offending line: # state-order: %s\n' "$2"
  printf 'Fix the block (or run "ctl state edit --plan --declare-order ascending|descending" to repair it).\n'
}

# state_direction_clause <file>: the WARN clause -- `declared: state-order X; state-layout: Y` when
# declared, else the INFERRED admission (the hand-authored fallback).
state_direction_clause() {
  local order layout
  order=$(state_declared_order "$1")
  if [[ $order == ascending || $order == descending ]]; then
    layout=$(front_matter_get "$1" state-layout)
    printf '(declared: state-order %s%s)' "$order" "${layout:+; state-layout: $layout}"
  else
    printf '(direction INFERRED from heading dates, not declared)'
  fi
}

# state_body_direction <file>: WHICH END of a STATE.md is the NEWEST, derived from the FILE.
#
# THE DEFECT THIS EXISTS FOR (CTL-156): `ctl compact`'s `append_state_section` writes the newest
# section at the END, while `whole_file` served STATE as a HEAD slice -- so over cap a successor got
# the OLDEST entries and lost the newest, which is exactly where the goal, the in-flight identifiers
# and the next action live. Reproduced: a 7-section fixture served 1-5 and omitted 6-7.
#
# WHY THE DIRECTION IS DERIVED RATHER THAN FIXED: two authoring styles live in this estate. A
# `ctl compact` STATE is chronological with newest LAST; a hand-curated one legitimately keeps a
# standing `## GOAL STATUS` / `## OPEN OPERATOR DECISIONS` block at the TOP with its log below. A
# blind tail slice would cut exactly that standing block, and a blind head slice cuts the goal. So:
#
#   1. If the `## ` headings carry a comparable timestamp, the END holding the MAXIMUM is the newest
#      end -- that is the file stating its own direction, and it wins over any positional guess.
#   2. Otherwise fall back to the ordering the file EXHIBITS: a file whose headings read as newer
#      toward the bottom is served from the bottom. When neither holds, the head is served (the
#      shape every other slice in this reader uses) and the notice says so.
#
# Prints one of: `tail` (newest is at the END), `head` (newest is at the TOP), `standing` (a standing
# block at the top must be kept AND the newest log entries are wanted -- both ends are served).
state_body_direction() {
  local file=$1 stamps first last
  # CTL-223: THE ORDER IS THE FILE'S OWN DECLARATION WHEN IT HAS ONE.
  #
  # `ctl compact` stamps each section it writes with a monotonic `seq N` ending the heading, so a
  # machine-written file states its own order and this function does not have to infer it from the
  # heading's date. The markers are monotonic in FILE order for an appended file, which is what
  # `ctl compact` writes; a file whose seq markers DESCEND was authored newest-first by a controller
  # (or by a verb that hoists), and that is equally a declaration. Inferring from dates instead is
  # CTL-222/CTL-223's defect class: same-day sections tie, mixed files fool the comparison, and
  # `assay/STATE.md` has no dated heading at all so it never got a real answer.
  #
  # HAND-CURATED FILES ARE UNCHANGED. No markers -> the date heuristics below run exactly as before,
  # byte for byte (with the standing-block check FIRST, which is where it already sat, so its answer
  # is identical too -- verified on every live role STATE: none changed). That is the deliberate
  # split: the reader serves a DECLARED order where one EXISTS and INFERS (as it always has) where
  # none does -- it never refuses a file that predates the marker, and it never guesses silently in
  # the presence of a declaration.
  local seqs
  # `match()` with a `$`-anchored alternation silently matched NOTHING here (measured: the first
  # version of this extractor printed no line for a heading that plainly ended ` seq 2`, so every
  # file fell through to the date heuristic and the declared order was never read). The `~` idiom
  # below is the one this shell actually honours, and `sub` trims to the integer.
  seqs=$(awk '
    /^## / {
      line = $0
      if (line ~ / seq [0-9]+$/) {
        sub(/^.* seq /, "", line)
        print line
      }
    }' "$file" 2>/dev/null)
  # A STANDING BLOCK at the top: a heading whose body is not a date-stamped log entry and which sits
  # above the first dated one. It must be served whatever end the log runs from.
  #
  # F3 (fresh review 2026-12-25): THIS IS COMPUTED BEFORE THE MARKER IS CONSULTED, BECAUSE STANDING
  # OUTRANKS THE MARKER. A standing block is the file telling the reader its own shape -- a brief at
  # the top and a log under it -- and the `standing` direction serves BOTH ends (head share + tail
  # share), so it is correct for an ascending log, a descending log and a same-date one alike. Leaving
  # the marker check ABOVE this computation is what let one `/compact` stamp drop the standing block
  # on a hand-curated file (measured on live text: `core`, `rollback`, `wp-aio` `standing -> tail`;
  # every `/compact` stamps ONE section, so this is the path every role takes). A `seq_count >= 2`
  # threshold does NOT fix it: after the SECOND compaction the markers ascend and the file flips to
  # `tail` again, dropping the same block -- measured here, which is why the precedence is inverted
  # rather than merely re-thresholded.
  stamps=$(awk '
    /^## / {
      if (match($0, /[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]/)) {
        print substr($0, RSTART, RLENGTH)
      } else {
        print "-"                     # a heading with no timestamp is not comparable
      }
    }' "$file" 2>/dev/null)
  local standing=0
  first=$(printf '%s\n' "$stamps" | awk 'NF && $0 != "-" { print; exit }')
  last=$(printf '%s\n' "$stamps" | awk 'NF && $0 != "-" { v=$0 } END { print v }')
  # The FIRST undated heading above the first dated one is a standing block: hand-curated STATES put
  # `## GOAL STATUS` there, and the log below it runs from oldest to newest.
  #
  # B2 (fresh review, 2026-12-25): THE DATED HEADING MUST NOT BE A PRECONDITION. The old form opened
  # with `if [[ -n $first && -n $last ]]`, i.e. it only looked for a standing block when at least one
  # `## ` heading carried a date. MEASURED: `edge`, `platform`, `truenas`, `ciu` and (before its
  # rewrite) `assay` have ZERO dated headings, so `standing` stayed 0, the CTL-223 marker branch
  # answered instead, and after the SECOND `ctl compact` append the reader returned `tail` -- cutting
  # the standing block off the head. On `truenas` the omitted text was literally
  # `## GOAL STATUS: CLEARED by the operator ~19:12Z. Do not resume closing A7 on your own initiative.`
  # -- an operator directive a successor must not miss. Their current `head` was a date-fallback
  # ACCIDENT, not a classification, so "no live file changed" was true of the file NOW and false of
  # the file AFTER the next compaction. The rule is shape, not dates: ANY undated `## ` heading
  # sitting above dated ones (or above the whole undated body) is a standing block.
  if [[ $(printf '%s\n' "$stamps" | awk 'NF && $0 == "-" { n++ } END { print n+0 }') -gt 0 ]]; then
    local first_dated_index undated_before
    if [[ -n $first ]]; then
      first_dated_index=$(printf '%s\n' "$stamps" | awk 'NF && $0 != "-" { print NR; exit }')
      undated_before=$(printf '%s\n' "$stamps" | awk -v u="$first_dated_index" 'NR < u && NF && $0 == "-" { n++ } END { print n+0 }')
    else
      # NO dated heading anywhere: every heading is undated, so the standing-block question is just
      # "is there more than one undated heading above the log?" -- and serving BOTH ends is the safe
      # answer for any order, which is exactly what `standing` means.
      undated_before=$(printf '%s\n' "$stamps" | awk 'NF && $0 == "-" { n++ } END { print n+0 }')
      (( undated_before > 1 )) || undated_before=0
    fi
    (( undated_before > 0 )) && standing=1
  fi
  # STANDING WINS, whatever the markers say. Both ends are served, which is correct for every order.
  (( standing )) && { printf 'standing'; return; }
  # DEC-018: THE DECLARED ORDER (the front-matter block) answers before any inference. Only the two
  # valid values reach here; `state_slice` refuses an invalid one before calling this.
  local declared_order
  declared_order=$(state_declared_order "$file")
  case $declared_order in
    ascending) printf 'tail'; return ;;
    descending) printf 'head'; return ;;
  esac
  if [[ -n $seqs ]]; then
    # A direction is a claim about ORDER BETWEEN sections, and ONE point cannot make one: with a
    # single marker the ascending loop is trivially true (no comparison ever ran), so the reader
    # would return `tail` for a newest-FIRST file that had been compacted once. So the marker only
    # speaks when at least TWO exist to be compared; below that the date heuristics below answer,
    # unchanged. (`ctl compact` writes alternating sections, so a genuinely machine-ordered file
    # passes this threshold immediately.)
    local seq_count
    seq_count=$(printf '%s\n' "$seqs" | awk 'NF { n++ } END { print n+0 }')
    if (( seq_count >= 2 )); then
      local seq_first seq_last ascending=1 descending=1 s prev=0
      seq_first=$(printf '%s\n' "$seqs" | head -1)
      seq_last=$(printf '%s\n' "$seqs" | tail -1)
      while IFS= read -r s; do
        (( s > prev )) || ascending=0
        (( prev > 0 && s >= prev )) && descending=0
        prev=$s
      done <<< "$seqs"
      if (( ascending )); then printf 'tail'; return; fi
      if (( descending )); then printf 'head'; return; fi
      # A MIXED seq ORDER is the case CTL-223 was filed for. Neither end is provably newest, so
      # serve the end the HIGHEST seq is nearest -- the reader's job is to serve the newest it CAN
      # identify, and the WARN that accompanies the slice names the omission, so nothing is lost
      # silently.
      if (( seq_last > seq_first )); then printf 'tail'; else printf 'head'; fi
      return
    fi
  fi
  # The date heuristics: unchanged for a file with no markers, and the fallback for the transient
  # single-marker window. An unreadable file yields no stamps and serves the head, the shape every
  # other slice in this reader uses.
  if [[ -z $first || -z $last ]]; then printf 'head'; return; fi
  # Every case that is NOT "the newest is at the END" serves the TOP: newest-FIRST authoring (the
  # top IS the newest) and a single dated section or all-equal stamps (nothing to choose from) both
  # land there. A previous draft spelled these as two branches printing the same word, which mutation
  # testing exposed as an EQUIVALENT mutant -- removing one changed no test, because both said `head`.
  if [[ $last > $first ]]; then
    printf 'tail'
    return
  fi
  # EQUAL stamps on two or more sections = SEVERAL COMPACTIONS IN ONE DAY, and the AUTOMATED writer
  # (`ctl compact`'s `append_state_section`) APPENDS the newest. The date alone cannot tell, but the
  # writer's convention can: the newest is at the END. Serving the HEAD here (what this function did
  # -- its own comment said "all-equal stamps ... land there") silently DROPPED a compaction's own
  # section from the successor's read. MEASURED 2026-12-25 on this role's STATE.md: every heading
  # carried `2026-12-25`, so the direction fell to `head` and the section `ctl compact` had just
  # appended sat in the omitted end. A SINGLE dated section keeps `head` below (one section served
  # whole within cap is the same either way, and the standing-block carve-out above still wins).
  local dated_count
  dated_count=$(printf '%s\n' "$stamps" | awk 'NF && $0 != "-" { n++ } END { print n+0 }')
  if [[ $last == "$first" && $dated_count -ge 2 ]]; then
    printf 'tail'
    return
  fi
  printf 'head'
}

# state_slice <path> <cap>: serve STATE.md by the direction the FILE declares, and SAY which end it
# served. Every branch prints the same header + cap notice, so a caller cannot tell a direction fix
# from a style change except by the sentence that names the end.
state_slice() {
  local file=$1 cap=$2 dir bytes pct
  if [[ ! -r $file ]]; then missing "$file" "STATE"; return; fi
  # DEC-018 (R4): a declared state-order that is NOT one of the two valid values REFUSES the slice
  # (serves neither end) -- checked before the cap test, because there is no safe answer at any size.
  local declared_order
  declared_order=$(state_declared_order "$file")
  if [[ $declared_order == invalid:* ]]; then
    invalid_state_order_slice "$file" "${declared_order#invalid:}"
    return
  fi
  cat -- "$file" > "$TMP"
  bytes=$(wc -c < "$TMP"); bytes=${bytes//[[:space:]]/}
  if (( bytes <= cap )); then emit "$file" "STATE" "$cap"; return; fi
  dir=$(state_body_direction "$file")
  local clause violation_note=""
  clause=$(state_direction_clause "$file")
  if [[ $declared_order == ascending || $declared_order == descending ]]; then
    local bad_seqs
    bad_seqs=$(state_seq_violations "$file" "$declared_order")
    [[ -n $bad_seqs ]] && violation_note=" (seq violation: non-monotonic heading seq(s) $bad_seqs in declared order $declared_order)"
  fi
  case $dir in
    tail)
      pct=$(( ((bytes - cap) * 100 + bytes / 2) / bytes ))
      printf 'WARN STATE.md is %s B, cap %s B: the file is CHRONOLOGICAL (newest at the END), so the reader served the NEWEST end and omitted the OLDEST %s B (%s%%). %s%s\n' \
        "$bytes" "$cap" "$((bytes - cap))" "$pct" "$clause" "$violation_note"
      printf 'WARN    What to do: this is a CONTROLLER judgement. %s\n' "$STATE_RELIEF_SENTENCE"
      printf '== %s [STATE -- served the NEWEST end (%s), omitted the OLDEST %s B] (%s B, cap %s B) ==\n' \
        "$file" "$dir" "$((bytes - cap))" "$bytes" "$cap"
      # The OLDEST headings the reader is about to cut, named in a header ABOVE the body, so the
      # reader does not have to reach a footer to learn that history exists.
      local omitted
      omitted=$(head -c "$((bytes - cap + 1))" -- "$TMP" | awk '
        /^## / { n = length($0) > 48 ? substr($0, 1, 47) "..." : $0; out = out (c++ ? ", " : "") "\"" n "\"" }
        END { printf "%s", out }')
      [[ -n $omitted ]] && printf 'WARN    the omitted OLDEST end begins: %s\n' "$omitted"
      printf '[... TRUNCATED: the OLDEST %s B of this %s B slice are omitted (cap %s B); read the file for them ...]\n' \
        "$((bytes - cap))" "$bytes" "$cap"
      tail -c "$cap" -- "$TMP"
      printf '\n[... TRUNCATED: %s B omitted above the NEWEST %s B (cap); read the file for the rest ...]\n' \
        "$((bytes - cap))" "$cap"
      ;;
    standing)
      # BOTH ENDS: the standing block at the TOP is the brief; the newest log entries at the END are
      # the recent work. Serving only one of them loses a different half of what a successor needs.
      local head_cap tail_cap
      head_cap=$(( cap / 3 ))
      tail_cap=$(( cap - head_cap ))
      printf 'WARN STATE.md is %s B, cap %s B: the file is HAND-CURATED (a standing block at the TOP, the log newest at the END), so the reader served BOTH ends and omitted the middle %s B. %s%s\n' \
        "$bytes" "$cap" "$((bytes - cap))" "$clause" "$violation_note"
      printf 'WARN    What to do: this is a CONTROLLER judgement. %s\n' "$STATE_RELIEF_SENTENCE"
      printf '== %s [STATE -- served the standing header AND the NEWEST log end, omitted the middle %s B] (%s B, cap %s B) ==\n' \
        "$file" "$((bytes - cap))" "$bytes" "$cap"
      printf '[... TRUNCATED: the standing header, %s B of %s (cap) ...]\n' "$head_cap" "$bytes"
      head -c "$head_cap" -- "$TMP"
      printf '\n[... TRUNCATED: the middle %s B are omitted ...]\n' "$((bytes - cap))"
      tail -c "$tail_cap" -- "$TMP"
      printf '\n[... TRUNCATED: %s B omitted between the header and the newest entries ...]\n' "$((bytes - cap))"
      ;;
    *)
      # HEAD: either the file is authoring newest-FIRST (the top IS the newest) or it carries no
      # dated headings at all, so there is nothing to derive from. Both serve the top, and both say
      # so -- the sentence is the same, the reason differs, and a successor deserves the reason.
      pct=$(( (cap * 100 + bytes / 2) / bytes ))
      if [[ $dir == head ]]; then
        printf 'WARN STATE.md is %s B, cap %s B: the file is NEWEST-FIRST (the top IS the newest), so the reader served the NEWEST end (head) and omitted the OLDEST %s B (%s%%). %s%s\n' \
          "$bytes" "$cap" "$((bytes - cap))" "$pct" "$clause" "$violation_note"
      else
        printf 'WARN STATE.md is %s B, cap %s B: no dated headings told the reader which end is newest, so it served the TOP and omitted %s B (%s%%). %s%s\n' \
          "$bytes" "$cap" "$((bytes - cap))" "$pct" "$clause" "$violation_note"
      fi
      printf 'WARN    What to do: this is a CONTROLLER judgement. %s\n' "$STATE_RELIEF_SENTENCE"
      printf '== %s [STATE -- served the NEWEST end (%s), omitted %s B] (%s B, cap %s B) ==\n' \
        "$file" "$dir" "$((bytes - cap))" "$bytes" "$cap"
      # The omitted tail's `## ` headings, named in a header ABOVE the body: the mirror of the tail
      # branch's notice. Without it an over-cap newest-first file silently withheld its old sections
      # -- a successor told only a byte count cannot know there is history to open.
      local omitted
      omitted=$(tail -c "+$((cap + 1))" -- "$TMP" | awk '
        /^## / { n = length($0) > 48 ? substr($0, 1, 47) "..." : $0; out = out (c++ ? ", " : "") "\"" n "\"" }
        END { printf "%s", out }')
      [[ -n $omitted ]] && printf 'WARN    the omitted OLDEST end begins: %s\n' "$omitted"
      head -c "$cap" -- "$TMP"
      printf '\n[... TRUNCATED: %s B omitted after the served end (cap); read the file for the rest ...]\n' \
        "$((bytes - cap))"
      ;;
  esac
}

# plan_slice <role> <state>: the role's OWN plan file, at the path ONE derivation returns
# (`hooks/ctx-hooks.py plan-path <role>`, the same function the forced-yield hook uses to decide
# which plan file this role may WRITE). The plan is git-ignored state, so an absent file is a
# NAMED line and the read goes on -- never a failure, never silence, and never another role's plan.
# Three outcomes, and they are distinct on purpose (absence is not emptiness, and neither is a
# derivation that could not run): the text (size form), `none` (no such file), `unreadable`
# (the file exists and cannot be read), `unavailable` (the derivation itself failed).
plan_slice() {
  local role=$1 state=$2 file
  file=$(python3 "$SCRIPT_DIR/hooks/ctx-hooks.py" plan-path "$role" --state-dir "$state" </dev/null 2>/dev/null)
  if [[ -z $file ]]; then
    printf '== plan [PLAN] unavailable ==\nplan: unavailable for role %s (hooks/ctx-hooks.py plan-path failed)\n' "$role"
  elif [[ -r $file ]]; then
    whole_file "$file" "PLAN (the plan this role owns)" "$CAP_PLAN"
  elif [[ -e $file ]]; then
    printf '== %s [PLAN] unreadable ==\nplan: unreadable at %s\n' "$file" "$file"
  else
    printf '== %s [PLAN] none ==\nplan: none at %s\n' "$file" "$file"
  fi
}

# block_end <file> <start-line>: the LAST line of the RESUME block that begins at <start-line>.
# CTL-189: the boundary is the next `## RESUME HERE #N` heading or the next LEVEL-1 `# ` heading
# -- NEVER a bare `## `. `FIRST ACTION:` and `READ FIRST:` are the two labels a handover is
# REQUIRED to carry (the controller-handover skill, and `ctx-hooks.py` parses them), and a
# controller that writes them as `## FIRST ACTION` / `## READ FIRST` section headings -- the
# documented shape -- had a 4,308 B block on this estate served as 295 B, with NO warning,
# because the heading that INTRODUCES the first action was itself read as the block's end.
# The `# ` boundary is what closes `ciu`'s block correctly at the `ctl compact` archive marker
# line; a level-2-only terminator would swallow it.
block_end() {
  local file=$1 start=$2 hard
  # A BLOCK'S STYLE IS READ FROM ITS OWN TEXT, never from a list of headings a controller might
  # invent (`## STATE`, `## IN FLIGHT` …): such a list would DRIFT from what a writer does. The
  # signal used is the BLOCK CONTRACT's own two labels -- `FIRST ACTION` and `READ FIRST` are
  # mandatory and machine-parsed, so their presence AS HEADINGS identifies the divider style
  # without knowing any of the writer's other section names:
  #   DIVIDER style (`## FIRST ACTION` / `## READ FIRST` headings): every `## …` is CONTENT, and
  #   only the next RESUME block or the next LEVEL-1 `# ` ends it. This is the style that was
  #   served as 295 B of 4,308 B before CTL-189.
  #   PLAIN style (the two labels as bare `FIRST ACTION:` / `READ FIRST:` lines -- the
  #   controller-handover template itself): the next `## …` still ends it, so a sibling section
  #   that follows a block stays out of the block.
  # Two passes, because "the block" is what the style decides: the PERMISSIVE end bounds the first
  # read, and the style is decided on that region.
  hard=$(awk -v s="$start" '
    NR > s && (/^## RESUME HERE #[0-9]+/ || /^# /) { print NR - 1; done = 1; exit }
    { last = NR }
    END { if (!done) print last }
  ' "$file")
  if sed -n "${start},${hard}p" -- "$file" | grep -qE '^## +(FIRST ACTION|READ FIRST)'; then
    printf '%s\n' "$hard"
  else
    awk -v s="$start" '
      NR > s && (/^## RESUME HERE #[0-9]+/ || /^# / || /^## /) { print NR - 1; done = 1; exit }
      { last = NR }
      END { if (!done) print last }
    ' "$file"
  fi
}

# resume_block <handoff> <label>: the newest `## RESUME HERE #N` block, then the `(#N ...)` update lines.
resume_block() {
  local file=$1 start end number
  if [[ ! -r $file ]]; then missing "$file" "newest RESUME HERE block"; return; fi
  # The HIGHEST-numbered block, not the last one in the file: a handover that lists
  # newest-first is as legitimate as one that appends (platform appends, a project
  # trove may prepend), and "#N is newest" is the block's own claim. Ties (the same
  # number twice) keep the later line, which is the old behaviour.
  start=$(grep -nE '^## RESUME HERE #[0-9]+' -- "$file" | awk -F: '{n=$0; sub(/^[^#]*## RESUME HERE #/, "", n); sub(/[^0-9].*$/, "", n); if (n+0 >= best) { best=n+0; line=$1 } } END { print line }')
  if [[ -z $start ]]; then missing "$file" "newest RESUME HERE block (no '## RESUME HERE #N' heading)"; return; fi
  number=$(sed -n "${start}p" -- "$file" | sed -E 's/^## RESUME HERE #([0-9]+).*/\1/')
  end=$(block_end "$file" "$start")
  sed -n "${start},${end}p" -- "$file" > "$TMP"
  # the 5th arg marks THIS slice eligible for the opt-in headroom (the 2nd arg is a LABEL, not a
  # kind -- an earlier condition matched on the label and therefore never fired)
  emit "$file" "newest RESUME HERE #$number block, lines $start-$end" "$CAP_BLOCK" head 1
  awk -v s="$start" -v e="$end" -v n="$number" \
    'NR >= s && NR <= e { next } $0 ~ ("^\\(#" n "[ )]") { print }' "$file" > "$TMP"
  if [[ -s $TMP ]]; then emit "$file" "update lines (#$number ...)" "$CAP_UPDATES" tail
  else printf '== %s [update lines (#%s ...)] none ==\n' "$file" "$number"; fi
}

last_sections() { # last_sections <file> <count>
  local file=$1 count=$2
  if [[ ! -r $file ]]; then missing "$file" "last $count sections"; return; fi
  awk -v c="$count" '{ line[NR] = $0 } /^## / { heads[++h] = NR }
    END { s = (h >= c) ? heads[h - c + 1] : 1; for (i = s; i <= NR; i++) print line[i] }' "$file" > "$TMP"
  emit "$file" "last $count '## ' sections" "$CAP_DECISIONS" tail
}

git_slices() {
  git -C "$REPO" log --oneline -8 origin/main > "$TMP" 2>&1
  emit "$REPO" "git log --oneline -8 origin/main" "$CAP_GIT"
  printf '%s\n' "$(git -C "$REPO" worktree list 2>/dev/null | wc -l | tr -d '[:space:]')" > "$TMP"
  emit "$REPO" "worktree count (git worktree list)" 16
}

# `state_oversize` is GONE (CTL-156). Its one job -- the over-cap WARN -- moved INTO `state_slice`,
# because the warning must name the end the reader served and cannot be written by a function that
# never sees the direction. Deleting it rather than leaving it is deliberate: a dead function still
# carries its advice, and the advice it carried ("shorten it to what the next session needs") is
# exactly the mechanical instruction the operator rejected. The doctrine now lives in the one place
# that prints it.

read_main() {
  local state=$1
  # Every slice main prints, scaled to the output budget in one step.
  mapfile -t caps < <(fit_caps "$CAP_PRIME" "$CAP_PLAN" "$CAP_BLOCK" "$CAP_UPDATES" "$CAP_DECISIONS" "$CAP_GIT")
  CAP_PRIME=${caps[0]} CAP_PLAN=${caps[1]} CAP_BLOCK=${caps[2]} CAP_UPDATES=${caps[3]}
  CAP_DECISIONS=${caps[4]} CAP_GIT=${caps[5]}
  # A `main` READS ITS OWN PRIME TOO (CTL-186). CTL-167 gave every PROJECT role "a role's own
  # PRIME.md WINS"; `read_main` never got that branch and went straight at the programme directory,
  # so a corrected `main/PRIME.md` was IGNORED forever (measured: both files present -> the shared
  # one served, the own one served 0 times). That mattered beyond main: retiring PROGRAM-2026-11-24
  # begins by rendering main's prime, and that render could not take effect until this branch
  # existed. The base is resolved the way the handoff below resolves it (a registered session
  # directory owns the role's files), and the SHARED file stays the FALLBACK for a `main` that has
  # not been primed yet -- printing its path when neither exists, so a role with no prime is still
  # told WHERE one would live.
  # MAIN'S PRIME FOLLOWS THE SAME RULE AS EVERY OTHER ROLE (CTL-188): the role's OWN directory, then
  # the CONFIGURED programme file. NO SESSION DIRECTORY. That is not an oversight to restore -- it is
  # what `read_topic` already does for twelve roles (`$state/<topic>/PRIME.md` then
  # `$state/$PROGRAM/PRIME-<topic>.md`), and taking a session dir here was MY embellishment in
  # CTL-186, which produced BOTH of the defects that followed:
  #   CTL-187 -- `session_dir` honours CTL_SESSION_DIR before the index and the pi launchers export
  #   it on EVERY pane, so main read ANOTHER role's PRIME as its own rules (reproduced);
  #   CTL-188 -- the reporter never agreed about which file that was, so it could print the INVERSE
  #   of its own warning, and the remedy it printed was a file the reader ignored.
  # One rule, the same predicate on both sides, and no ambient carrier decides what MAIN reads.
  if [[ -r $state/main/PRIME.md ]]; then
    whole_file "$state/main/PRIME.md" "PRIME" "$CAP_PRIME"
  else
    whole_file "$state/main/PRIME.md" "PRIME" "$CAP_PRIME"   # MISSING header: say where one lives
  fi
  plan_slice main "$state"
  # main reads its OWN handoff when a session directory is registered; CTL-163 moved the fallback
  # out of the state ROOT: a `main` is a role like every other, so its handover is
  # `<state>/main/HANDOFF.md`. The old root `<state>/HANDOFF.md` is the frozen pre-migration lineage
  # and is MIGRATED (preserve-first), never read as a live role's handover.
  local main_dir
  main_dir=$(handoff_base main "$state")
  if [[ -n $main_dir && -e $main_dir/HANDOFF.md ]]; then
    resume_block "$main_dir/HANDOFF.md"
  else
    resume_block "$state/main/HANDOFF.md"
  fi
  # CTL-190: NO `PROGRAM.md` slice is served. `$state/$PROGRAM/PROGRAM.md`'s `## 1-3.` headings and
  # its section 8 tail used to be printed here and in `read_topic`; both are gone. They were ONE
  # artifact of the single-controller era (binding decisions, a T0-T7 owners table and a 187 KB
  # append-only milestone log) and serving it gave every current role a 2026-11-24 world-view as its
  # orientation. The file itself is preserved verbatim at
  # docs/design/controller-instrumentation/PROGRAM-2026-11-24-FROZEN.md; a role's orientation is its
  # OWN prime, plan, handover and state, all of which are printed above.
  # CTL-163 (operator decision 2026-12-23): main's decisions are its OWN, beside its STATE.md. The
  # 152 KB root `operator-decisions.md` was an ESTATE-WIDE operator log from the main-controller era
  # (measured: 123 sections spanning ~14 projects), so a NEW main writes `<state>/main/DECISIONS.md`
  # and never inherits that contamination. The old file is frozen history at
  # `<state>/main/DECISIONS-FROZEN-ARCHIVE.md`; it is still printed because there is no live main
  # today and the frozen records are the only decision surface that exists for it.
  last_sections "$state/main/DECISIONS-FROZEN-ARCHIVE.md" 3
  git_slices
}

read_topic() {
  local state=$1 topic=$2 successor
  # A topic HANDOFF.md is printed when it HAS a RESUME block; when it is absent or has
  # none, the MISSING header is printed instead, so a reader always learns which it was.
  # The file decides; there is no list of which topics "have a handoff".
  # A HANDOFF slice is printed when the topic HAS a HANDOFF.md (the file decides, not a
  # list of topic names: a project trove's handoff was silently dropped by the old
  # hard-coded handoff list). A registered topic without the file keeps its
  # historical silent behaviour; a derived PROJECT role always reports its slice, so a
  # restarting session is told "no HANDOFF.md here" instead of silently getting nothing.
  # Every topic slice includes the HANDOFF, printed as the newest RESUME block or as a
  # MISSING header, so a restarting session always learns which it was. There is no list
  # of which topics "have a handoff": the old hard-coded one silently dropped a project
  # trove's handoff, and a list is the thing that drifted.
  # A registered session directory owns this role's STATE/HANDOFF/HANDOVER;
  # the central topic directory is frozen durable history and is only read when
  # the session has no such file (e.g. before the first migration).
  local base=$state/$topic
  local sdir helper_base
  helper_base=
  if [[ -f $GEOMETRY_PY ]]; then
    helper_base=$(python3 -I "$GEOMETRY_PY" state-dir "$topic" "$state" 2>/dev/null) || helper_base=
  fi
  if [[ -n $helper_base && -e $helper_base/STATE.md ]]; then
    base=$helper_base
  else
  # STATE/DECISIONS take the SAME ownership-gated predicate the HANDOVER slice already uses
  # (CTL-219). `session_dir` honoured CTL_SESSION_DIR UNCONDITIONALLY, and the pi launcher exports a
  # fresh, UNREGISTERED dir on every pane (`pi-ctl-launch.sh:342`), so a pi pane that exported an
  # empty dir skipped the role's own registered state row and served `<role>/STATE.md` instead:
  # MEASURED 2026-12-25 on live `cmru`, the reader served `.controller-state/cmru/STATE.md` (144,558 B)
  # on a pi pane and `sessions/1b51f133.../STATE.md` (7,836 B) on a claude pane -- the same role, two
  # files BY HARNESS, the exact CTL-205/206 class that was closed for the HANDOVER but left open here.
  # Order mirrors `handoff_base`: the export only when it BELONGS to this role (_owns), else the role's
  # own registered index row that holds a STATE.md, else the role directory.
  if [[ -n ${CTL_SESSION_DIR:-} && -e ${CTL_SESSION_DIR}/STATE.md ]] && _owns "${CTL_SESSION_DIR}" "$topic" "$state"; then
    sdir=$CTL_SESSION_DIR
  elif [[ -n ${RESUME_SESSION_DIR:-} && -e ${RESUME_SESSION_DIR}/STATE.md ]] && _owns "${RESUME_SESSION_DIR}" "$topic" "$state"; then
    sdir=$RESUME_SESSION_DIR
  else
    local index=$state/sessions/index.tsv reg_role reg_dir row
    sdir=
    if [[ -r $index ]]; then
      while IFS=$'\t' read -r reg_role reg_dir; do
        [[ $reg_role == "$topic" && -n $reg_dir ]] || continue
        case $reg_dir in /*) row=$reg_dir ;; *) row=$state/sessions/$reg_dir ;; esac
        [[ -e $row/STATE.md ]] && { sdir=$row; break; }
      done < "$index"
    fi
  fi
  if [[ -n $sdir && -e $sdir/STATE.md ]]; then base=$sdir; fi
  fi
  # The decision cap belongs in the budget ONLY when the slice is printed. Counting it
  # unconditionally scaled every other slice down by its share (STATE 15000 -> 13032 on a
  # tree with no DECISIONS.md), which is a silent cut nobody asked for: a successor read
  # less state than the operator's 15 kB cap allows, and the oversize warning compares
  # against the scaled cap so it stayed quiet too.
  local decision_cap=0
  [[ -e $base/DECISIONS.md ]] && decision_cap=$CAP_DECISION_FILE
  mapfile -t caps < <(fit_caps "$CAP_STATE" "$CAP_PLAN" "$CAP_BLOCK" "$CAP_UPDATES" "$CAP_SUCCESSOR" "$CAP_PRIME" "$decision_cap")
  CAP_STATE=${caps[0]} CAP_PLAN=${caps[1]} CAP_BLOCK=${caps[2]} CAP_UPDATES=${caps[3]} CAP_SUCCESSOR=${caps[4]}
  CAP_PRIME=${caps[5]} CAP_DECISION_FILE=${caps[6]}
  # STATE is served by the DIRECTION THE FILE DECLARES (CTL-156), not by a fixed end: see
  # `state_body_direction`. `state_slice` prints the same header and cap notice every other slice
  # does, and states in that header which end it served and what it omitted.
  state_slice "$base/STATE.md" "$CAP_STATE"
  # The plan is the anchor AGENTS.md names for a controller, so it is printed for a project
  # role as well as for main -- at the path DERIVED for this role, which is beside its own
  # STATE.md and never main's `<state>/../plan.yaml` (AGC-43).
  plan_slice "$topic" "$state"
  # Decisions survive STATE rotation, so a successor reads them from their own file. Absent is
  # normal (a topic with no DECISIONS.md keeps its decisions in its handoff + STATE for now).
  if [[ -e $base/DECISIONS.md ]]; then
    decisions_slice "$base/DECISIONS.md" "$CAP_DECISION_FILE"
  fi
  # The HANDOVER slice resolves its OWN directory by the HANDOFF predicate (CTL-205), NOT the
  # STATE.md-gated `base` above: a session dir can own a role's HANDOFF without owning its STATE
  # (main's own live shape: sessions/01a264ab has HANDOFF=Y STATE=N), and the reader must then read
  # the handover the SAME consumers (claude resolve_handoff, pi handoverPointer) name.
  local hbase
  hbase=$(handoff_base "$topic" "$state")
  resume_block "$hbase/HANDOFF.md"
  successor=$hbase/HANDOVER.md
  [[ -e $successor ]] || successor=$state/handovers/vbpub-$topic-successor.md
  if [[ ! -e $successor ]]; then missing "$successor" "successor handover"
  elif [[ ! -e $state/$topic/STATE.md || $successor -nt $state/$topic/STATE.md ]]; then
    whole_file "$successor" "successor handover (newer than STATE.md)" "$CAP_SUCCESSOR"
  else printf '== %s [successor handover] SKIPPED (not newer than STATE.md) ==\n' "$successor"; fi
  # PRIME lives in the programme directory for a registered topic; a project
  # sub-controller keeps it beside its own STATE.md, so accept both rather than
  # make a project role copy its primer into a shared directory it does not own.
  # A ROLE'S OWN PRIME WINS, AND THAT ORDER WAS BACKWARDS (CTL-167). The test used to be
  # `[[ -r $shared || ! -e $local ]]`, i.e. the SHARED `PROGRAM-*/PRIME-<role>.md` won whenever it
  # existed and a role's own `PRIME.md` was a mere fallback. MEASURED: seven roles read their prime
  # from the dead main-era PROGRAM dir, and writing a corrected `<role>/PRIME.md` beside their state
  # did NOT change what they read -- the stale shared file still won. A prime compacted to a
  # role's own STATE ("fills only its own paths", CTL-167) can never take effect while the more
  # SPECIFIC file loses to the more general one.
  #
  # Specificity decides, the same way `resume-read.sh:project_role` already resolves roles: the
  # role's own directory is the authoritative one, and the shared programme file is the FALLBACK
  # for a role that has not been primed yet. The `else` prints the SHARED path when neither exists,
  # so a role with no prime is still told WHERE one would live.
  # PROGRAM RETIREMENT (2026-12-24): the shared `$state/$PROGRAM/PRIME-<topic>.md` fallback is GONE.
  # Measured before removing it: every role already has its OWN `PRIME.md` (rendered by `ctl prime`
  # from the generic template both harnesses use) and `main` has `main/PRIME.md`, so the fallback
  # served NOBODY -- while it kept a retired single-controller-era directory as a LIVE read target,
  # which is the defect (a role was told its rules lived in the programme file). A role with no
  # prime is now told where one would live, and how to make one.
  if [[ -r $state/$topic/PRIME.md ]]; then
    whole_file "$state/$topic/PRIME.md" "PRIME" "$CAP_PRIME"
  else
    whole_file "$state/$topic/PRIME.md" "PRIME" "$CAP_PRIME"   # MISSING header: say where one lives
  fi
  # CTL-190: the `## 1-3.` headings and the section 8 tail of `$state/$PROGRAM/PROGRAM.md` are NO
  # LONGER SERVED here either. They were ONE single-controller-era artifact -- 2026-11-24 binding
  # decisions, a T0-T7 owners table and a 187 KB append-only log -- and every role was handed it on
  # every resume, which told a `core` or `edge` controller about topical owners and a merge
  # discipline that predate per-role state. Preserved verbatim (not deleted) at
  # docs/design/controller-instrumentation/PROGRAM-2026-11-24-FROZEN.md. A role's orientation is its
  # OWN prime, plan, state, handover and decisions, all printed above.
}

# state_file_is_readable <path>: role registration requires an actual readable regular file.
# Reject every symlink, even one whose target is inside the tree: following a link makes it
# possible for STATE.md to point outside the state root, and resolving that safely is not needed
# for this contract. The directory check below is also deliberate; `-r` alone accepts directories.
state_file_is_readable() {
  [[ ! -L $1 && -f $1 && -r $1 ]]
}

# The topic a PANE was launched under, harness-neutrally (AGC-36). `CTX_TOPIC` is the
# cross-harness carrier the HOOK reads first (ctx-hooks.py resolve_plan_role), and the
# launchers export it plain. `PI_CTL_NAME` is the managed-pane alias (pi-era spelling) -- read,
# never required. One concept, one unprefixed name, one alias that names a PANE, not a topic.
ctl_role_name() { printf '%s\n' "${CTX_TOPIC:-${PI_CTL_NAME:-}}"; }

# project_role <role> <state>: one predicate for both selection and the usage list.
# Every role is derived from a readable regular STATE.md on disk. A pane may name itself
# by its pipeline name (the `vbpub-<project>` alias); a direct directory name works in
# every context.
project_role() {
  local role=$1 state=$2 name suffix
  name=$(ctl_role_name)
  case $role in ''|.|..|*/*) return 1 ;; esac
  # The PANE's own name is an alias for its project: vbpub-<project> -> <project>.
  if [[ -n $name && $role == "$name" ]]; then
    suffix=${name#vbpub-}
    if [[ -n $suffix && $suffix != . && $suffix != .. && $suffix != */* && ! -L $state/$suffix && -d $state/$suffix ]] &&
      state_file_is_readable "$state/$suffix/STATE.md"; then
      printf '%s\n' "$suffix"; return 0
    fi
  fi
  # Otherwise the role IS the directory name, when its STATE.md is a readable regular file.
  if [[ ! -L $state/$role && -d $state/$role ]] && state_file_is_readable "$state/$role/STATE.md"; then
    printf '%s\n' "$role"; return 0
  fi
  return 1
}

# role_names <state>: advertise exactly the disk roles `project_role` accepts, plus the managed
# pane alias when it resolves to a real STATE.md.
# CTL-163 item 2: NO role is prepended by name. `main` used to head this list unconditionally
# (`local -a roles=(main)`), which advertised a reader for a role that need not exist -- and a
# `main` is "a controller like every other, just having different tasks" (operator 2026-12-23), so
# whether it is listed is the FILE's question, not the NAME's. `read_main` is still the read main
# gets; this line only decides whether the name is ADVERTISED, and a `main` with a readable
# `STATE.md` is advertised by the loop below like any other role.
role_names() {
  local state=$1 state_file role name
  local -a roles=()
  shopt -s nullglob
  for state_file in "$state"/*/STATE.md; do
    role=${state_file%/STATE.md}
    role=${role##*/}
    if project_role "$role" "$state" >/dev/null; then roles+=("$role"); fi
  done
  name=$(ctl_role_name)
  if [[ -n $name ]] && project_role "$name" "$state" >/dev/null; then
    roles+=("$name")
  fi
  printf '%s\n' "${roles[@]}" | awk '!seen[$0]++'
}

# session_recorded_topic <state>: the topic THIS harness session was recorded under, when no
# argument or env carrier names one. `ctl-session-dir.sh`, `ctl-session.py --apply` and
# `ctl-start.py` write `<state>/sessions/<session-id>/topic`; that marker is the only record
# (a legacy `role` marker is ignored). The session id is the harness's own:
# CLAUDE_CODE_SESSION_ID (the id the hook JSON carries) or CTL_SESSION_ID (exported by the
# pi/claude launchers; CTL_SESSION_ID wins, as in ctl-session-dir.sh). A malformed id or
# marker is refused, never repaired.
session_recorded_topic() {
  local state=$1 id marker value main_name
  id=${CTL_SESSION_ID:-${CLAUDE_CODE_SESSION_ID:-}}
  case $id in ''|.|..|*/*) return 0 ;; esac
  [[ $id =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || return 0
  main_name=${CTX_MAIN_CONTROLLER:-}
  [[ -n $main_name ]] || main_name=vbpub-main-controller
  marker=topic
  value=
  [[ -f $state/sessions/$id/$marker && -r $state/sessions/$id/$marker ]] || return 0
  value=$(cat -- "$state/sessions/$id/$marker" 2>/dev/null) || return 0
  value=${value//[[:space:]]/}
  [[ -n $value ]] || return 0
  [[ $value == main || $value == "$main_name" ]] && value=main
  if [[ $value =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then printf '%s\n' "$value"; fi
  return 0
}

# cwd_topic_name <state>: when the caller's working directory is inside a topic directory, that
# directory names the topic (no argument, no carrier, no session record). Only a direct child of
# the state root holding a readable regular STATE.md qualifies -- the same predicate
# `project_role` uses -- so a random directory named like a topic is never guessed.
cwd_topic_name() {
  local state=$1 state_real dir name
  state_real=$(realpath -m -- "$state" 2>/dev/null) || return 0
  dir=$(realpath -m -- "$PWD" 2>/dev/null) || return 0
  while [[ -n $dir && $dir != / && $dir != "$state_real" ]]; do
    if [[ $(dirname -- "$dir") == "$state_real" ]]; then
      name=${dir##*/}
      if [[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && ! -L $dir ]] && state_file_is_readable "$dir/STATE.md"; then
        printf '%s\n' "$name"
      fi
      return 0
    fi
    dir=$(dirname -- "$dir")
  done
}

# derived_role_name <state>: the topic a NO-ARGUMENT read is for. Order: the env carriers the
# hook reads (`CTX_TOPIC`, then `PI_CTL_NAME`), then the session's
# recorded marker, then a cwd inside a topic directory. Carriers win over the record so a
# launcher-stated fact beats a stale record (`ctx-hooks.py:resolve_plan_role`'s rule).
derived_role_name() {
  local state=$1 name helper_rc=1
  if [[ -f $GEOMETRY_PY ]]; then
    name=$(python3 -I "$GEOMETRY_PY" derive-topic "$state" 2>/dev/null); helper_rc=$?
    # exit 0: the helper answered (empty = nothing derives); exit 2: evidence CONFLICT, a
    # refusal never guessed. Any other status falls through to the bash body below.
    if [[ $helper_rc -eq 0 || $helper_rc -eq 2 ]]; then printf '%s\n' "$name"; return 0; fi
  fi
  name=$(ctl_role_name)
  if [[ -n $name ]]; then printf '%s\n' "$name"; return 0; fi
  name=$(session_recorded_topic "$state")
  if [[ -n $name ]]; then printf '%s\n' "$name"; return 0; fi
  cwd_topic_name "$state"
}

# read_prime <state> <role>: what a controller needs BEFORE it has ever been handed over (AGC-41).
#
# This is NOT a read of the role's own slices -- there are none yet. It emits the half a new
# controller genuinely needs: WHERE ITS STATE GOES, the DOCTRINE POINTERS (pointers, not content:
# the estate holds hundreds of .md per subtree, so an enumeration would be the 12 KB guidance
# AGC-39 measured as its own defect), the WORKFLOW LOOP, and -- the part that matters -- WHAT IS
# MISSING, named. It must never print another role's material: substituting main's first action
# is the exact misdirection AGC-41 was filed for.
read_prime() {
  # THREE statements, not one `local a=$1 b=$2 c=$a/$b`: bash expands EVERY word of the command
  # BEFORE assigning any of them, so a combined declaration computes `$base` from the OUTER
  # variables. Measured here: it produced `<state>/--prime/PROMPT.md` -- the ROLE was still the
  # literal `--prime` from `role=${1:-}` at the top of this script. A single-line declaration
  # reads as idiomatic and is silently wrong.
  local state=$1 role=$2
  local base=$state/$role
  local prompt_file=$base/PROMPT.md
  # shellcheck disable=SC2016 # the backticked words are literal PROSE for a new controller (a command NAME to look up, not an expansion), exactly the case h-pi-review.sh:502 disables for
  {
    printf 'PRIME — starting a controller for project %s (agctl, AGC-41)\n\n' "$role"
    printf 'You have %s. Nothing below is another project'"'"'s material.\n\n' \
      "$([[ -e $base/STATE.md ]] && echo 'a STATE.md already' || echo 'NO STATE.md yet')"
    printf 'WHAT EXISTS vs WHAT IS MISSING\n'
    if [[ -e $base/STATE.md ]]; then printf '  PRESENT  %s/STATE.md\n' "$role"
    else printf '  MISSING  %s/STATE.md — this is the file that MAKES the role real; nothing else creates it\n' "$role"; fi
    if [[ -e $base/plan.yaml ]]; then printf '  PRESENT  %s/plan.yaml (the anchor you re-read at every boundary)\n' "$role"
    else printf '  MISSING  %s/plan.yaml — write it; a controller with no persisted plan cannot survive a compaction\n' "$role"; fi
    if [[ -e $base/HANDOFF.md ]]; then printf '  PRESENT  %s/HANDOFF.md\n' "$role"
    else printf '  MISSING  %s/HANDOFF.md — expected: you have never been handed over. `ctl compact` writes it.\n' "$role"; fi
    [[ -e $base/DECISIONS.md ]] || printf '  MISSING  %s/DECISIONS.md — optional; binding decisions outlive state, so a durable one goes here\n' "$role"
    printf '\nWHERE YOUR STATE GOES\n  %s/  (STATE.md, plan.yaml, HANDOFF.md, DECISIONS.md)\n' "$role"
    printf '  This directory IS the role. Its existence is what makes `resume-read.sh %s` work; there is no repo edit and no list entry to add.\n' "$role"
    printf '\nDOCTRINE POINTERS (pointers, not content — the estate holds HUNDREDS of .md per subtree)\n'
    printf '  %s/AGENTS.md or CLAUDE.md — this project'"'"'s own operating contract; read it FIRST and it WINS over anything here\n' "$role"
    printf '  scripts/controller/doctrine-manifest.yaml — WHICH prompt file is authoritative, and whether a wrapper appends it or you paste it (AGC-42)\n'
    local prompt=$prompt_file
    if [[ -e $prompt ]]; then printf '  %s — the package-local prime; it WINS over this generic output\n' "$prompt"
    else printf '  (no %s — nothing more specific exists, so the pointers above are all you get)\n' "$prompt"; fi
    printf '  controller-handover skill (`ctl compact`) — the WRITE side: it produces the handover this verb cannot\n'
    printf '\nWORKFLOW LOOP\n'
    printf '  1. read your plan; 2. take ONE package at a time (implement, witness, gate, merge, push);\n'
    printf '  3. at a boundary, re-read the plan and the gate result; 4. pre-compaction, `ctl compact` writes handover+state+prompt.\n'
    printf '  A verification claim is a HYPOTHESIS until run. A test needs a NEGATIVE and a POSITIVE control.\n'
  }
}

role=${1:-}
# --prime <role>: emit what a NEW controller needs, and name what is missing (AGC-41).
if [[ ${1-} == --prime ]]; then
  state=$(state_dir)
  prime_role=${2:-}
  if [[ -z $prime_role || ! $prime_role =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
    echo "--prime needs a plain role name (letters, digits, dot, underscore, dash)" >&2; exit 2
  fi
  # CTL-163 item 2: `main` is NOT refused by name. This used to refuse it because it "already
  # has a handover and a PRIME file", which was a statement about the old layout, not about the
  # role: a `main` is a controller like every other (operator 2026-12-23), so if it has no
  # STATE.md yet, `--prime main` must be able to SAY that it has none. `read_prime` emits only
  # WHAT EXISTS vs WHAT IS MISSING and the doctrine pointers -- it never prints a PRIME or a
  # handover of its own -- so naming a role here cannot substitute another role's material.
  read_prime "$state" "$prime_role"
  exit 0
fi
if [[ $role == main && $# -eq 1 ]]; then read_main "$(state_dir)"; exit 0; fi
state=$(state_dir)
if [[ $# -eq 1 ]] && derived=$(project_role "$role" "$state"); then
  # The existing topic slice already handles project roles: it reads local PRIME.md only
  # when PRIME-<role>.md is absent. PROJECT_ROLE_TOPIC was not read by read_topic.
  read_topic "$state" "$derived"; exit 0
fi
# NO ARGUMENT: derive the topic from the session itself (carrier -> recorded topic marker
# for this session id -> a cwd inside a topic directory). An explicit argument stays the
# authority and never falls back; an unknown derived name refuses like an unknown argument.
if [[ $# -eq 0 ]]; then
  role=$(derived_role_name "$state")
  if [[ -n $role ]]; then
    if [[ $role == main ]]; then read_main "$state"; exit 0; fi
    if derived=$(project_role "$role" "$state"); then read_topic "$state" "$derived"; exit 0; fi
  fi
fi
usage "$state" "$role"
exit 2
