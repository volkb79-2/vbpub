#!/usr/bin/env bash
# Shared local configuration and host-table helpers for the controller kit.

controller_help_page() {
  # $1 = a controller entry point (usually "${BASH_SOURCE[0]}"). Prints that
  # script's OWN leading comment block -- the header states its usage, outcomes
  # and exit vocabulary -- so every entry point answers `--help` from the one
  # documentation it already carries instead of a growing per-script copy.
  local file=${1:?controller_help_page needs a script path}
  awk 'NR==1{next} /^#/{sub(/^# ?/,""); if ($0 ~ /^shellcheck /) next; print; next} {exit}' "$file"
}

controller_shell_quote() { # $1 = text: single-quoted for a tmux/shell command string
  printf '%s' "$1" | sed "s/'/'\\\\''/g; s/^/'/; s/\$/'/"
}

controller_pane_exit_shell_hook() { # $1 pane id (%N), $2 cwd, $3 shell command words (CTL_PANE_EXIT_SHELL)
  # CTL-239: a controller pane whose harness exits RETURNS TO A LIVE SHELL instead of staying a
  # dead corpse (remain-on-exit only). The tmux `pane-died` hook fires once when the pane's child
  # exits: it records @vbpub_harness_exited=1 (so a waiter that misses the brief pane_dead=1 can
  # still see the exit), unsets itself, turns remain-on-exit off (so the shell's OWN later exit
  # closes the pane) and respawns the pane with the configured shell in the same cwd.
  # The hook is PANE-scoped (-p) and its target is the LITERAL %N: tmux does not expand #{...}
  # inside set-hook (measured). Pane-scoped works on tmux 3.5a (tester-unified) and 3.7c (cockpit)
  # and fires only for THIS pane in a split window.
  local pane=$1 cwd=$2 shell_command=$3 hook
  [[ $pane =~ ^%[0-9]+$ ]] || { printf 'ERROR: pane exit hook needs a literal pane id (%%N), got %s\n' "$pane" >&2; return 1; }
  [[ -n $shell_command ]] || { echo 'ERROR: CTL_PANE_EXIT_SHELL is empty' >&2; return 1; }
  case $shell_command in
    *';'*|*$'\n'*) printf 'ERROR: CTL_PANE_EXIT_SHELL must be a plain command (no ; or newline): %s\n' "$shell_command" >&2; return 1 ;;
  esac
  # A pane reused from an earlier harness still carries its exit marker: clear it at launch.
  tmux set-option -p -t "$pane" -u @vbpub_harness_exited 2>/dev/null || true
  hook="set-option -p -t $pane @vbpub_harness_exited 1 ; set-hook -p -u -t $pane pane-died ; set-option -w -t $pane remain-on-exit off ; respawn-pane -t $pane -c $(controller_shell_quote "$cwd") -- $shell_command"
  tmux set-hook -p -t "$pane" pane-died "$hook" 2>/dev/null || {
    printf 'ERROR: tmux could not register the pane-died exit hook on %s\n' "$pane" >&2
    return 1
  }
}

controller_pane_harness_exited() { # $1 pane: 0 = its harness exited (dead pane OR respawned shell marker), 1 = no evidence
  local pane=$1 dead marker
  dead=$(tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) || return 1
  [[ $dead == 1 ]] && return 0
  marker=$(tmux display-message -p -t "$pane" '#{@vbpub_harness_exited}' 2>/dev/null) || return 1
  [[ $marker == 1 ]]
}

controller_init_resolve() {
  # $1 = variable name. Replaces its value with the physical path. With CONTROLLER_INIT_READONLY=1 (ctl-doctor.sh) a
  # directory that does not exist keeps its configured spelling, so a read-only caller can still report on it.
  local -n target=$1
  if [[ -n ${CONTROLLER_INIT_READONLY:-} && ! -d $target ]]; then return 0; fi
  target=$(cd -- "$target" && pwd -P)
}

controller_config_line_kind() {
  # Classify one line for BOTH consumers of the configuration grammar: the
  # loader below and ctl-doctor.sh. REPLY is ignored, assignment, or unsupported.
  # For an assignment, the two CONTROLLER_CONFIG_LINE_* globals carry the parser's
  # exact key and raw value; no caller reimplements the assignment regexp.
  local line=$1
  local config_re_assignment='^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$'
  CONTROLLER_CONFIG_LINE_KEY=''
  CONTROLLER_CONFIG_LINE_VALUE=''
  if [[ $line =~ ^[[:space:]]*([#]|[[:space:]]*$) ]]; then
    REPLY=ignored
  elif [[ $line =~ $config_re_assignment ]]; then
    REPLY=assignment
    CONTROLLER_CONFIG_LINE_KEY=${BASH_REMATCH[2]}
    CONTROLLER_CONFIG_LINE_VALUE=${BASH_REMATCH[3]}
  else
    REPLY=unsupported
  fi
}

controller_config_value_is_expandable() {
  # $1 = a configuration value (already stripped of outer quoting), $2 = file,
  # $3 = line number, $4 = key. Refuses text this loader cannot interpret.
  #
  # The grammar is DELIBERATELY narrow, because the alternative is `eval`, and
  # `eval` on a file's text executes it. Both real host files in this estate use
  # parameter expansion only (0 of 47 lines carry `$(`); this refusal is about
  # the shapes a typo produces, not about restricting what hosts write.
  #
  # REFUSED: a heredoc redirect, an inline output redirect, a background `&`, a
  # pipeline outside a substitution, a `;`-separated command list at the top
  # level, and -- since REVIEW-2026-12-14 holistic A9 -- ANY command substitution.
  #
  # WHY SUBSTITUTIONS ARE NOW REFUSED (A9, measured 2026-12-18). This loader used
  # to BLANK `$(...)` and backtick pairs before scanning, on the argument that a
  # value like `CONTROLLER_PROGRAM_DIR=$(git rev-parse --show-toplevel)` must
  # pass. That argument was never exercised: the COMMITTED default
  # (`.env.controller`, 387 lines) carries ZERO substitutions, and the one real
  # host override (`$CONTROLLER_HOME/.env.controller.local`, 45 lines) carries
  # ZERO. Meanwhile the blanking is what let a READ-ONLY command RUN config text:
  # `ctl-doctor.sh` calls `controller_init`, whose `eval` executed a host line
  # containing `$(touch /tmp/canary; echo ran)` -- the file was CREATED, and doctor
  # still printed "host override parses (assignments only)". A read-only command
  # that executes its input is the defect A9 names, and "only variable references"
  # is what this README already promised.
  #
  # `$(...)` inside a SINGLE-QUOTED value stays literal text and is deliberately
  # NOT refused above, because a single-quoted value is never passed to `eval`.
  #
  # Nothing a caller can write here reaches the message: only the file, the
  # line and the key are printed (AGC-30 #9: "report only the file, line and
  # field on failure"), because the text may be the very value that must not
  # appear in a read-only command's output.
  local value=$1 file=$2 line_no=$3 key=$4
  local scrubbed=$value
  # A substitution is refused outright, so this no longer blanks them first.
  # shellcheck disable=SC2016 # the PATTERNS are literal: `$(` and a backtick are what is being matched
  local sub_re='[$][(]' tick_re='`'
  # shellcheck disable=SC2016 # `$(...)` in the MESSAGE is quoted text, not an expansion to perform
  if [[ $scrubbed =~ $sub_re ]]; then
    printf 'controller: ERROR: the value of %s on configuration line %s of %s uses command substitution ($(...)); a controller configuration value may use variable references only -- a read-only command must never execute the text it reads\n' \
      "$key" "$line_no" "$file" >&2
    return 1
  fi
  if [[ $scrubbed =~ $tick_re ]]; then
    printf 'controller: ERROR: the value of %s on configuration line %s of %s uses backtick command substitution; a controller configuration value may use variable references only -- a read-only command must never execute the text it reads\n' \
      "$key" "$line_no" "$file" >&2
    return 1
  fi
  local shape=''
  # Globs, not `=~`: the patterns here are single CHARACTERS, and a `[\ ]\>`-style
  # regexp class both reads as a bracket expression and gets `shellcheck` into a
  # worse mood than a case is.
  case $scrubbed in
    *'<<'*) shape='a heredoc' ;;
    *' > '*) shape='an output redirect' ;;
    *' < '*) shape='an input redirect' ;;
    *'>'*) [[ ${scrubbed%>\*} == *' ' ]] && shape='an output redirect' ;;
    *'<'*) [[ ${scrubbed%<\*} == *' ' ]] && shape='an input redirect' ;;
    *) shape='' ;;
  esac
  if [[ -z $shape && $scrubbed == *'&'* ]]; then shape='a background command'; fi
  if [[ -z $shape ]]; then
    local outside=${scrubbed//\"/}
    if [[ $outside == *'|'* ]]; then shape='a pipeline outside a substitution'; fi
    if [[ $outside == *';'* ]]; then shape='a command list outside a substitution'; fi
  fi
  [[ -z $shape ]] && return 0
  printf 'controller: ERROR: the value of %s on configuration line %s of %s uses %s; this loader supports only variable references inside a value\n' \
    "$key" "$line_no" "$file" "$shape" >&2
  return 1
}

controller_config_precedence_wins() {
  # For the CURRENT line of controller_apply_config_file: is this key still the caller's?
  #
  # True = the caller's exported value wins, so this line must be skipped. Reads
  # `key`, `seen_keys`, `may_replace_defaults` and `origin_keys` from the caller by
  # bash's dynamic scoping (a `local` in the caller is still visible here), which is
  # why it takes no arguments and must stay a function of that loader.
  #
  # It exists as a function, not as a repeated condition, because
  # tests/mutate-sources.py addresses a mutation target by its exact text and refuses
  # a source where that text occurs twice: when this condition was written out at
  # both call sites, the registered lane failed with "expected one mutation target,
  # found 2". One text, two callers.
  #
  # A key already set in the environment is never overwritten, so an explicit caller
  # value always wins. A plain `. file` with `set -a` would clobber it -- silently
  # inverting the precedence an operator expects. The second layer (the host file)
  # must be able to override the committed default set, or it could not change
  # anything the default already names; it may only replace keys whose value CAME
  # from the default set (`CONTROLLER_CONFIG_DEFAULT_KEYS`).
  #
  # An explicitly EMPTY caller value does NOT win (L8 in pi-impl.sh/pi-rpc.sh):
  # `PI_TRANSPORT=` must still take the value from controller.local.env, because
  # otherwise a caller could not clear-and-fall-back, and an empty value would
  # silently mean the wrong transport. `-v` alone is not enough; it treats a
  # set-but-empty variable as a value.
  # RC 0 = THIS LINE APPLIES. RC 1 = the caller's value wins, so skip the line.
  [[ -v $key && -n ${!key-} && $seen_keys != *" $key "* ]] || return 0   # not caller-owned
  (( may_replace_defaults )) || return 1        # caller value wins, no override allowed
  [[ $origin_keys == *" $key "* ]] || return 1  # caller value wins, key not ours to replace
  return 0                    # a DEFAULT-set key: the host file may replace it
}

controller_apply_config_file() {
  # $1 = a KEY=value file. $2 = may_replace_defaults (1 = yes).
  #
  # A key already set in the environment is never overwritten, so an explicit
  # caller value always wins. A plain `. file` with `set -a` would clobber it --
  # silently inverting the precedence an operator expects.
  #
  # The second layer (the host file) must be able to override the committed
  # default set, or `controller.local.env` could not change anything the default
  # already names. It may only replace keys whose value CAME from the default
  # set, which is tracked in `CONTROLLER_CONFIG_DEFAULT_KEYS`; a key the caller
  # exported is still never touched.
  local file=$1 may_replace_defaults=${2:-0} only_keys=${3-} line key value line_no=0 first_token
  local expanded='' ansi_c=0 single_quoted=0 expansion_rc=0
  local config_re_single="^'([^']*)'\$" config_re_double='^"([^"]*)"$'
  local config_re_ansi="^[$]'([^'\\\\]|\\\\.)*'\$"
  local config_ansi_prefix="\$'"
  local error_file=''
  # Recorded, then applied, so a key named TWICE takes the LAST value, exactly as
  # `. file` does -- the host files rely on it (a default line followed by an
  # override line).
  local -a pending_keys=() pending_values=()
  local origin_keys=" ${CONTROLLER_CONFIG_DEFAULT_KEYS-} "
  local idx=0 found=0 seen_keys=' '
  [[ -r $file ]] || return 0
  # shellcheck disable=SC2094 # this loop READS $file; nothing in it writes the config file back
  while IFS= read -r line || [[ -n $line ]]; do
    line_no=$((line_no + 1))
    ansi_c=0 expansion_rc=0 single_quoted=0
    line=${line%$'\r'}
    controller_config_line_kind "$line"
    [[ $REPLY == ignored ]] && continue
    if [[ $REPLY == unsupported ]]; then
      first_token=$line
      first_token=${first_token#"${first_token%%[![:space:]]*}"}
      first_token=${first_token%%[[:space:]]*}
      first_token=${first_token:0:80}
      printf "controller: ERROR: cannot interpret configuration line %s of %s: unsupported shell construct '%s'; only blank/comment and NAME=value assignment lines are supported\\n" \
        "$line_no" "$file" "$first_token" >&2
      [[ -z $error_file ]] || rm -f -- "$error_file"
      return 1
    fi
    key=$CONTROLLER_CONFIG_LINE_KEY
    value=$CONTROLLER_CONFIG_LINE_VALUE
    # An optional key filter (the TOML loader's derivation-class compatibility pass):
    # only the named keys are read; nothing else in the file is interpreted.
    if [[ -n $only_keys && " $only_keys " != *" $key "* ]]; then continue; fi
    # A value that references an EARLIER key in this same file must see it
    # (`CONTROLLER_LOGS_DIR=$CONTROLLER_PROGRAM_DIR/logs` is the real shape), so
    # the expansion below happens line by line as the file is read. Replacing a
    # pending value keeps the position but takes the newest text, which is what
    # makes "last assignment wins" true without breaking forward references.
    if [[ $value =~ $config_re_ansi ]]; then
      # ANSI-C quoting is a shell word, not quotes around a value to strip. Keep
      # its syntax for expansion: the newline test depends on $'...' producing a
      # real newline, exactly as sourcing did.
      ansi_c=1
    elif [[ $value == "$config_ansi_prefix"* ]]; then
      printf 'controller: ERROR: cannot interpret the value of %s on configuration line %s of %s: only one complete ANSI-C quoted word is supported\n' \
        "$key" "$line_no" "$file" >&2
      [[ -z $error_file ]] || rm -f -- "$error_file"
      return 1
    elif [[ $value =~ $config_re_single ]]; then
      # SINGLE QUOTES ARE LITERAL, as in the shell the file is written in. The old
      # loader stripped them and handed the bare text to `eval`, where the shell
      # re-decided the quoting: `A='literal-$HOME'` expanded `$HOME` (measured
      # 2026-15). A literal value has nothing to expand, so it is used as text --
      # no eval, no substitution, no variable reference. It must not later be
      # rejected by the expandable-syntax check either, so it skips it.
      value=${BASH_REMATCH[1]}
      single_quoted=1
    elif [[ $value =~ $config_re_double ]]; then
      value=${BASH_REMATCH[1]}
    fi
    # A KEY THE CALLER ALREADY OWNS IS NEVER EXPANDED (CTL-119, A9). This check
    # used to run AFTER the `eval` below, so a host line for a caller-overridden
    # key still executed its command substitution (and still reported a broken
    # expansion) even though the line was about to be discarded. Evaluating text
    # whose value nobody will ever read is how a read-only inspection executes
    # commands: `ctl-doctor.sh` loads the same file, so a CHECK ran the host
    # file's commands. Refusing-by-precedence must be decided before the text is
    # interpreted, exactly as `continue` below already describes.
    #
    # ONE PREDICATE, TWO CALL SITES. It is a function rather than a repeated
    # condition because tests/mutate-sources.py addresses each mutation target by
    # its exact text and refuses a source where that text appears twice: a copy
    # here and a copy at the assignment point made the registered lane FAIL with
    # "expected one mutation target, found 2". `key` and `seen_keys` are visible
    # inside by bash's dynamic scoping, so the callers pass nothing.
    controller_config_precedence_wins || continue
    # Expand the value exactly as the previous loader did. It sourced the file
    # with `set -a` and `.`, so `PI_SESSION_DIR="$HOME/.pi/agent/sessions"`
    # expanded AT LOAD TIME and every existing host file depends on that. A
    # parser that keeps `$HOME` literal would silently change what those files
    # mean -- the value would still look configured.
    #
    # THE SUPPORTED SYNTAX IS: parameter expansion (`$NAME`, `${NAME}`, plus the
    # usual bash operators) over variables set earlier in this same load, and
    # COMMAND SUBSTITUTION. Nothing else. Measured 2026-15 against every real
    # host file this estate has: 12 parameter references and 0 command
    # substitutions. Anything this loader cannot interpret is REFUSED with its
    # file and line rather than executed (AGC-30 #9: "define the supported
    # expansion syntax").
    #
    # What that syntax must NOT do, each measured on the pre-fix code:
    #   * a SINGLE-QUOTED value must stay literal. It did not: `A='x-$HOME'`
    #     yielded `x-/home/...`, so quotes were being decided by the shell's
    #     word-splitting instead of by the file's author.
    #   * a substitution that FAILS must be refused. It was not:
    #     `A=$(echo x; exit 7)` set A=x and returned 0, because the enclosing
    #     `printf` succeeded. Inside `$(...)` the `exit` left a SUBSHELL; outside
    #     the substitution it is the loader's own command and its status is
    #     `eval`'s status, which is what the check below reads.
    #   * the EXPANSION runs ONCE. It used to run the value twice -- once as a
    #     command-substitution argument, once inside the printf -- so a value's
    #     side effects happened twice.
    # A single-quoted value is literal text; there is no expansion to interpret, so
    # the grammar check does not apply to it (a `|` inside quotes is a pipe
    # CHARACTER, not a pipeline).
    # shellcheck disable=SC2094 # `$file` is passed to be NAMED in a message; this loop reads it and writes nothing
    (( single_quoted )) || controller_config_value_is_expandable "$value" "$file" "$line_no" "$key" \
      || return 1
    if [[ -n $value ]] && (( ! single_quoted )); then
      if [[ -z $error_file ]]; then
        error_file=$(mktemp "${TMPDIR:-/tmp}/controller-config-expand.XXXXXX") || {
          printf 'controller: ERROR: cannot create a temporary file to interpret %s\n' "$file" >&2
          return 1
        }
      fi
      if (( ansi_c == 1 )); then
        # A direct assignment preserves a trailing newline; command substitution
        # would strip it. The strict $'...' shape contains no command to execute.
        eval "expanded=$value" 2>"$error_file" || expansion_rc=$?
      else
        # THE EVAL RUNS IN A SUBSHELL, and `&&` carries its status (AGC-30 #9).
        # Two properties, and the naive fix loses one or the other:
        #   * the SUBSTITUTION'S OWN STATUS must be what is checked. The old shape
        #     ran the value as an ARGUMENT to `printf`, so the thing whose status
        #     was tested was the `printf` -- `A=$(echo x; exit 7)` set A=x and
        #     returned 0.
        #   * an expansion that TERMINATES the shell must not terminate THIS one.
        #     `${VAR:?msg}` does not return non-zero, it exits; run in the main
        #     shell it killed the whole loader (measured 2026-15, caught by test
        #     5h of test-controller-config.sh) instead of refusing with a message.
        # In a subshell the exit ends only that subshell, `&&` short-circuits, and
        # the status arrives here as `expansion_rc` either way.
        # The inner assignment is DOUBLE-QUOTED so a value containing spaces stays
        # one word; `eval` then reads it as a quoted assignment, exactly the shape
        # this transformer is meant to reproduce. Measured on all five shapes this
        # estate uses (2026-15): `$HOME/x` expands, `a b  c` keeps its spaces, a
        # substitution's own exit status (7) survives, `${VAR:?}` exits only the
        # subshell, and a doubly-quoted value still yields its bare text.
        expanded=''
        # shellcheck disable=SC2154 # `inner` is assigned BY the eval on this line
        expanded=$(eval "inner=\"$value\"" && printf '%s' "$inner") 2>"$error_file" \
          || expansion_rc=$?
      fi
      if (( expansion_rc != 0 )); then
        # THE DIAGNOSTIC IS NOT REPEATED (AGC-30 #9). The substituted command has
        # already written its own message to this file, and that message may BE the
        # value -- measured 2026-15: `A=$(echo SECRET >&2; false)` printed the
        # secret from the substitution and then the loader printed it again,
        # because it re-emitted the captured text. The file, line and key identify
        # the line completely; a read-only command's report names no value.
        rm -f -- "$error_file"
        printf 'controller: ERROR: cannot interpret the value of %s on configuration line %s of %s: the expansion printed a diagnostic of its own above, or the shell rejected it; the value is not repeated here\n' \
          "$key" "$line_no" "$file" >&2
        return 1
      fi
      value=$expanded
    fi
    # This file may set a key when it was unset, when it came from the shipped
    # default set (which this layer is allowed to override), or when THIS file
    # already set it (a second assignment in the same file -- last wins). It may
    # never replace a value the CALLER exported, which is the precedence the
    # layering promises.
    #
    # An explicitly EMPTY caller value does NOT win (L8 in pi-impl.sh/pi-rpc.sh):
    # `PI_TRANSPORT=` must still take the value from controller.local.env, because
    # otherwise a caller could not clear-and-fall-back, and an empty value would
    # silently mean the wrong transport. `-v` alone is not enough; it treats a
    # set-but-empty variable as a value.
    #
    # The SAME predicate also runs BEFORE the expansion (see the call above); it is
    # kept here because the loop has advanced since: a key THIS file set on an earlier
    # line is in `seen_keys`, so it must still be assignable here, while the early
    # call could not see it yet. The function is the single source for both.
    controller_config_precedence_wins || continue
    seen_keys+="$key "
    # Assign NOW so a later line in this file can reference it; keep the pending
    # entry so the final applied value is the last one for this key.
    printf -v "$key" '%s' "$value"
    # shellcheck disable=SC2163 # a dynamic name, which shellcheck cannot see through
    export "$key"
    found=0
    for (( idx = 0; idx < ${#pending_keys[@]}; idx++ )); do
      if [[ ${pending_keys[idx]} == "$key" ]]; then
        pending_values[idx]=$value
        found=1
        break
      fi
    done
    if (( found == 0 )); then
      pending_keys+=("$key")
      pending_values+=("$value")
      # BOTH ORIGINS ARE RECORDED FOR EVERY KEY. The default-set record used to
      # exist only for a key the HOST file later overwrote -- it was bookkeeping
      # for the precedence rule, not a provenance record. `agent_role` needs
      # provenance, so a key the committed default set supplied must be
      # remembered even when nothing overrides it; otherwise it looks like the
      # caller's and a genuine `AGENT_ROLE` request collides with the shipped
      # `AGENT_ROLE=implementer` (measured: the resolver refused every review
      # launch until this was fixed).
      if (( may_replace_defaults == 0 )); then
        CONTROLLER_CONFIG_DEFAULT_KEYS="${CONTROLLER_CONFIG_DEFAULT_KEYS-} $key"
        origin_keys+="$key "
      else
        # The HOST layer, which is a DEFAULT for a launch that names none and NOT
        # a request against a run record (pi's L8 rule).
        CONTROLLER_CONFIG_HOST_KEYS="${CONTROLLER_CONFIG_HOST_KEYS-} $key"
      fi
    fi
  done < "$file"
  [[ -z $error_file ]] || rm -f -- "$error_file"
}


controller_source_env_files() {
  # Source the files named by CTL_SOURCE_FILES into the CURRENT shell (`set -a`
  # so they export). Use this where a launcher creates a child whose environment
  # will NOT inherit the caller's: a `tmux new-window` child inherits the tmux
  # SERVER's environment, so a manually created shell sees ~/.env.ai and a pane
  # created by a script does not. Secrets reach the child through the file, never
  # through the command line (ps would show them there).
  local files=${CTL_SOURCE_FILES:?CTL_SOURCE_FILES is not configured (see .env.controller; an empty value sources nothing)}
  local file
  for file in $files; do
    file=${file/#\~/$HOME}
    if [[ ! -r $file ]]; then
      printf 'controller: WARNING: CTL_SOURCE_FILES entry is unreadable: %s\n' "$file" >&2
      continue
    fi
    set -a
    # shellcheck disable=SC1090
    . "$file"
    set +a
  done
}

controller_config_source() {
  # The staged switch for the host configuration source. Prints `legacy` or `toml`.
  # Default `toml` since 2026-12-29 (flipped after the CONFIGURATION.md canary
  # steps 1-5 passed: the shell launchers read the typed host override
  # ~/.config/agctl/controller.toml, or AGCTL_CONTROLLER_TOML, through the agctl
  # projection). `AGCTL_CONTROLLER_CONFIG_SOURCE` selects explicitly; the rollback
  # override `AGCTL_CONTROLLER_CONFIG_LEGACY=1` forces `legacy` regardless (a host
  # can always step back without editing anything else). An unknown value is a
  # REFUSAL (return 2), never a silent choice.
  local source=${AGCTL_CONTROLLER_CONFIG_SOURCE-}
  if [[ ${AGCTL_CONTROLLER_CONFIG_LEGACY-} == 1 ]]; then
    source=legacy
  fi
  if [[ -z $source ]]; then
    source=toml
  fi
  case $source in
    legacy|toml) printf '%s\n' "$source" ;;
    *) printf 'controller: ERROR: AGCTL_CONTROLLER_CONFIG_SOURCE must be legacy or toml (got %s)\n' "$source" >&2; return 2 ;;
  esac
}

controller_config_live_dir() {
  # The live-config home: $XDG_CONFIG_HOME/agctl, else ~/.config/agctl (the same
  # rule agctl.config.live_config_dir applies).
  local xdg=${XDG_CONFIG_HOME:-}
  if [[ -n $xdg ]]; then printf '%s/agctl\n' "${xdg%/}"; else printf '%s/.config/agctl\n' "$HOME"; fi
}

controller_config_host_toml_path() {
  # The ONE host override controller.toml: explicit AGCTL_CONTROLLER_TOML, else the
  # live-config home's controller.toml. Never $CONTROLLER_HOME/controller.toml.
  local live
  if [[ -n ${AGCTL_CONTROLLER_TOML:-} ]]; then printf '%s\n' "$AGCTL_CONTROLLER_TOML"; return 0; fi
  live=$(controller_config_live_dir)
  printf '%s/controller.toml\n' "$live"
}

controller_config_derivation_keys() {
  # Names the derivation-class keys the committed .env.controller still supplies in
  # TOML mode: they are NOT controller.toml settings (their owners are the route,
  # provider and account registries), so the typed projection does not carry them
  # and the launchers must keep the committed labels/homes until AGC-84 replaces
  # launcher decisions (REVIEW-2026-12-28b trap: 22 derivation keys). Emitted from
  # the key map so the list cannot drift from the map.
  local agctl_src
  agctl_src=$(controller_agctl_src) || return 1
  python3 -I - "$agctl_src" <<'PY'
import sys

sys.path.insert(0, sys.argv[1])
from agctl import controller_config as cc

km = cc.load_key_map()
print(" ".join(e.env for e in km.entries if e.klass == cc.CLASS_DERIVATION))
PY
}

controller_config_load_projection() {
  # Load the TOML-source configuration as shell variables. Runs the stdlib-only
  # projection (`python3 -m agctl.controller_config projection --format nul --layers`)
  # from THIS checkout's agctl/src (the cockpit's installed agctl resolves the main
  # checkout, so the path is pinned like `ctl config`). The producer's TEMP-FILE
  # output is consumed ONLY after its exit status is checked: command substitution
  # would drop NUL bytes, and a failed producer must refuse BEFORE anything is read.
  #   * Records are `KEY=value` NUL-terminated; a value may contain newlines, so the
  #     split is at the FIRST `=`.
  #   * `@layer=KEY:<wheel|host|env>` records follow the values and supply the
  #     provenance (`CONTROLLER_CONFIG_DEFAULT_KEYS` / `CONTROLLER_CONFIG_HOST_KEYS`).
  #   * Caller precedence is preserved: a set-and-non-empty caller value wins.
  local lib_dir agctl_src out tmp rc key value layer only_keys
  lib_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || return 1
  agctl_src=$(controller_agctl_src) || return 1
  if [[ ! -f $agctl_src/agctl/controller_config.py ]]; then
    printf 'controller: ERROR: controller.toml requires the agctl source beside this kit (%s is missing)\n' "$agctl_src/agctl/controller_config.py" >&2
    return 2
  fi
  tmp=$(mktemp "${TMPDIR:-/tmp}/controller-config-projection.XXXXXX") || {
    printf 'controller: ERROR: cannot create a temporary file for the configuration projection\n' >&2
    return 2
  }
  python3 -I - "$agctl_src" >"$tmp" 2>"$tmp.err" <<'PY'
import sys

sys.path.insert(0, sys.argv[1])
from agctl import config as ag_config
from agctl import controller_config as cc
from agctl.config import ConfigError

try:
    snap = cc.snapshot(warn=lambda _message: None)
    km = cc.load_key_map()
    chunks = [cc.null_projection(snap, km)]
    for item in snap.fields:
        if item.env is None:
            continue
        entry = km.by_env(item.env)
        if entry is None or entry.klass != cc.CLASS_SETTING or entry.toml != item.key:
            continue
        if item.value is None:
            continue
        chunks.append(f"@layer={item.env}:{item.layer}".encode("utf-8") + b"\x00")
    sys.stdout.buffer.write(b"".join(chunks))
    sys.stdout.buffer.flush()
except ConfigError as error:
    print(f"controller: ERROR: controller configuration refused: {error}", file=sys.stderr)
    raise SystemExit(2)
PY
  rc=$?
  if (( rc != 0 )); then
    sed 's/^/controller: ERROR: /' "$tmp.err" >&2
    rm -f -- "$tmp" "$tmp.err"
    return 2
  fi
  rm -f -- "$tmp.err"
  local -A layers=()
  while IFS= read -r -d '' out; do
    [[ $out == @layer=* ]] || continue
    out=${out#@layer=}
    layers[${out%%:*}]=${out#*:}
  done < "$tmp"
  # The derivation-class keys still come from the committed .env.controller; the
  # caller wins over them and they count as the committed default layer.
  only_keys=$(controller_config_derivation_keys) || { rm -f -- "$tmp"; return 2; }
  if [[ -r $lib_dir/.env.controller && -n $only_keys ]]; then
    controller_apply_config_file "$lib_dir/.env.controller" 0 "$only_keys" || { rm -f -- "$tmp"; return 2; }
  fi
  while IFS= read -r -d '' out; do
    [[ $out == @layer=* ]] && continue
    key=${out%%=*}
    value=${out#*=}
    [[ $key =~ ^[A-Z][A-Z0-9_]*$ ]] || continue
    # Caller wins: a set-and-non-empty caller value is never replaced. An explicitly
    # EMPTY caller value does not win (L8): the snapshot's env layer already applied
    # its empty=inherit/clear rule, and the projection carries that effective value.
    if [[ -v $key && -n ${!key-} && ${layers[$key]-} != env ]]; then continue; fi
    layer=${layers[$key]-wheel}
    printf -v "$key" '%s' "$value"
    # shellcheck disable=SC2163 # a dynamic key name, which shellcheck cannot see through
    export "$key"
    if [[ $layer == host ]]; then
      CONTROLLER_CONFIG_HOST_KEYS="${CONTROLLER_CONFIG_HOST_KEYS-} $key"
    else
      CONTROLLER_CONFIG_DEFAULT_KEYS="${CONTROLLER_CONFIG_DEFAULT_KEYS-} $key"
    fi
  done < "$tmp"
  rm -f -- "$tmp"
  return 0
}

controller_load_config() {
  # Load the controller's configuration, centralised and layered. Precedence,
  # lowest first:
  #
  #   1. `scripts/controller/.env.controller` -- the COMMITTED default set. The
  #      default is estate policy, so it is versioned and reviewable in one place
  #      instead of scattered as inline `${VAR:-literal}` fallbacks.
  #   2. `$CONTROLLER_HOME/.env.controller.local` -- the host's overrides, never
  #      committed (a host owns its machines, gate slots and account homes). The
  #      LEGACY name `$CONTROLLER_HOME/controller.local.env` is read too, once,
  #      with a WARNING; the new name wins when both exist. An explicit
  #      `CONTROLLER_CONFIG_HOST_FILE` replaces the search entirely.
  #   3. The caller's real environment, which always wins.
  #
  # STAGED SWITCH (REVIEW-2026-28b row 3): `AGCTL_CONTROLLER_CONFIG_SOURCE=toml`
  # switches the host layer to the ONE typed host override `~/.config/agctl/controller.toml`
  # (or explicit `AGCTL_CONTROLLER_TOML`), read through agctl's typed snapshot
  # projection. In that mode:
  #   * a host TOML SHADOWS any legacy host file with a WARNING naming both; the two
  #     are NEVER merged (one key, two files would be ambiguous);
  #   * a host carrying ONLY a legacy `.env.controller.local` / `controller.local.env`
  #     / explicit legacy file is REFUSED (return 2) naming the old path, the
  #     destination and `agctl config import-preview`; bootstrap/external keys come
  #     from the caller environment;
  #   * `AGCTL_CONTROLLER_CONFIG_LEGACY=1` rolls back to this legacy path.
  # The default is `toml` since 2026-12-29 (canary steps 1-5 passed; legacy is the
  # rollback, not the default).
  #
  # A missing default set is reported, not tolerated silently: without it a script
  # would fall back to whatever literal it still carries, which is the sprawl this
  # replaced.
  # A readable file that contains a line the assignment parser cannot interpret,
  # or an assignment whose value expansion fails, is a fatal load (return 2).
  # Entrypoints exit 2; report-oriented callers may capture the status and
  # diagnostic. Skipping it would let the caller continue on defaults after
  # only partly reading the file.
  local lib_dir defaults_file host_file legacy_file source toml_host
  lib_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || return 0
  defaults_file=$lib_dir/.env.controller
  host_file=${CONTROLLER_CONFIG_HOST_FILE:-"${CONTROLLER_HOME:-$HOME/controller}/.env.controller.local"}
  legacy_file=${CONTROLLER_HOME:-$HOME/controller}/controller.local.env
  source=$(controller_config_source) || return 2
  if [[ $source == toml ]]; then
    toml_host=$(controller_config_host_toml_path)
    # Which legacy host file exists, if any: an explicit CONTROLLER_CONFIG_HOST_FILE
    # wins the search exactly as the legacy loader does.
    local legacy_present=''
    if [[ -n ${CONTROLLER_CONFIG_HOST_FILE:-} ]]; then
      [[ -e $host_file ]] && legacy_present=$host_file
    elif [[ -e $host_file ]]; then
      legacy_present=$host_file
    elif [[ -e $legacy_file ]]; then
      legacy_present=$legacy_file
    fi
    if [[ -e $toml_host ]]; then
      if [[ -n $legacy_present ]]; then
        printf 'controller: WARNING: %s SHADOWS the legacy host file %s; the legacy file is ignored and the two are never merged (remove it, or set AGCTL_CONTROLLER_CONFIG_LEGACY=1 to roll back)\n' "$toml_host" "$legacy_present" >&2
      fi
      controller_config_load_projection || return 2
      return 0
    fi
    if [[ -n $legacy_present ]]; then
      printf 'controller: ERROR: this host carries ONLY the legacy host file %s; the TOML configuration source requires ~/.config/agctl/controller.toml (or AGCTL_CONTROLLER_TOML)\n' "$legacy_present" >&2
      # shellcheck disable=SC2016 # the backticks and $-names are prose in the message, not expansions
      printf 'controller: ERROR: export it to the caller environment, import the setting keys with `agctl config import-preview` (read-only) and write ~/.config/agctl/controller.toml; bootstrap/external keys (CONTROLLER_HOME/REPO/PROGRAM_DIR, CONTROLLER_HOSTS_FILE, CONTROLLER_REMOTE_GATE_HOSTS, CODEX_HOME_*, ...) come from the caller environment, never from controller.toml; rollback: AGCTL_CONTROLLER_CONFIG_LEGACY=1\n' >&2
      return 2
    fi
    controller_config_load_projection || return 2
    return 0
  fi
  if [[ -r $defaults_file ]]; then
    controller_apply_config_file "$defaults_file" 0 || return 2
  else
    printf 'controller: WARNING: the committed default set is missing: %s\n' "$defaults_file" >&2
  fi
  if [[ -r $host_file ]]; then
    # The host file overrides the shipped default, so it may replace a key that ONLY
    # the default set provided. The caller's own environment still wins over both:
    # only origin=default values are eligible for replacement here.
    controller_apply_config_file "$host_file" 1 || return 2
  elif [[ -e $host_file ]]; then
    printf 'controller: WARNING: the host config file is unreadable: %s\n' "$host_file" >&2
  elif [[ -z ${CONTROLLER_CONFIG_HOST_FILE:-} && -r $legacy_file ]]; then
    # The old name is still honoured for one release: a host that upgrades the kit
    # must not silently lose its gate slots and account homes. The warning names
    # both files so the fix is a `mv`, not a search.
    printf 'controller: WARNING: %s uses the LEGACY host-file name; move it to %s (the legacy name is read for one release)\n' "$legacy_file" "$host_file" >&2
    controller_apply_config_file "$legacy_file" 1 || return 2
  fi
  if [[ -z ${CONTROLLER_CONFIG_HOST_FILE:-} && -e $host_file && -e $legacy_file ]]; then
    printf 'controller: WARNING: ignoring the LEGACY host file %s; the new name wins: %s\n' "$legacy_file" "$host_file" >&2
  fi
  return 0
}

# ---- owner-derived defaults ------------------------------------------------
# Three settings are NOT in `.env.controller`, and this is their ONE statement
# of why (the file's own header repeats it for a reader who is looking there).
# They are DERIVATIONS, not literal fallbacks, so nothing invents a policy
# value in the middle of a script either way:
#
#   RUN_GATE_PROFILE -- owned by `gate-run.sh`. A committed value would be exported
#     into every child of every controller command, and `chain-run.sh` must pass
#     the environment through UNTOUCHED (test-chain-run.sh fails if a lane is told
#     `profile=off` when nobody set it), so the shipped value is an accessor and
#     the key stays unset.
#   CONTROLLER_GATE_SLOTS -- a HOST-owned resource limit (`lib.sh` already owns the
#     slot-lock rule below). 2 is right for the controller devcontainer's 8 GiB
#     slice and wrong for a bigger host; a host sets it in `controller.local.env`,
#     and `ctl-doctor.sh` must still be able to report that nobody configured it.
#     Both readers take the shipped value from here, so they cannot drift.
#   E021_SOFT / E021_HARD -- the implementer yield thresholds. Their default is
#     the typed controller configuration (`context.worker.*`), because TWO readers must agree: the bash launchers
#     (`codex-impl.sh` and `pi-impl.sh`) render the thresholds the agent is TOLD,
#     and `pi-ctx-extension.js` ENFORCES them. A number in this file or in a
#     script would recreate exactly the second source of truth this kit exists
#     to remove.
controller_run_gate_profile_default() {
  printf 'off\n'
}

controller_gate_slots_default() {
  printf '2\n'
}

controller_agctl_src() {
  # The agctl source root for typed controller-config reads. `readlink -f` resolves a
  # symlinked lib.sh (a copied-dir fixture symlinking it) to the checkout kit; a host
  # `AGCTL_SRC` overrides for a copied kit directory that has no agctl/src beside it.
  local lib_file
  if [[ -n ${AGCTL_SRC:-} ]]; then printf '%s\n' "$AGCTL_SRC"; return 0; fi
  lib_file=$(readlink -f -- "${BASH_SOURCE[0]}") || return 1
  printf '%s\n' "$(dirname -- "$lib_file")/../../agctl/src"
}

controller_template_helper() {
  # The template helper (`ctl-templates.py`) living in this kit directory. `readlink -f`
  # resolves a symlinked lib.sh to the checkout kit, like controller_agctl_src above.
  local lib_file
  lib_file=$(readlink -f -- "${BASH_SOURCE[0]}") || return 1
  printf '%s\n' "$(dirname -- "$lib_file")/ctl-templates.py"
}

controller_rules_text() {
  # Usage: controller_rules_text <rule_file> <var-name>
  # Sets <var-name> to the delivered rule paragraph selected by the role the flat file
  # names (implementer-prompt-rules.md / review-prompt-rules.md /
  # series-review-prompt-rules.md), composed through the packaged blocks by
  # `ctl-templates.py rules <role> <workflow>`. The flat `scripts/controller/*.md` files
  # are the no-agctl fallback/rollback: when the helper or the agctl source is not
  # beside this kit (a deployed flat tree), OR the helper cannot answer (non-empty
  # output is the only acceptance), the flat file is read unchanged.
  local rule_file=$1 target=$2 helper out role workflow rc=0
  helper=$(controller_template_helper) || helper=''
  role=''
  workflow=''
  case ${rule_file##*/} in
    implementer-prompt-rules.md) role=implementer workflow=implement ;;
    review-prompt-rules.md) role=reviewer workflow=review ;;
    series-review-prompt-rules.md) role=series-reviewer workflow=series-review ;;
  esac
  if [[ -n $helper && -r $helper && -n $role ]]; then
    # The trailing `x` sentinel keeps the helper's final newline through command
    # substitution; the helper's own exit status is preserved (the last command
    # is `exit $rc`, never the sentinel printf), so a refusal or an absent agctl
    # source falls through to the flat file rather than certifying empty text.
    out=$(python3 -I "$helper" rules "$role" "$workflow" 2>/dev/null; rc=$?; printf 'x'; exit "$rc") || rc=$?
    if [[ $rc == 0 ]]; then
      out=${out%x}
      if [[ -n $out ]]; then printf -v "$target" '%s' "$out"; return 0; fi
    fi
  fi
  out=''
  IFS= read -r -d '' out < "$rule_file" || :
  printf -v "$target" '%s' "$out"
}

controller_yield_block_text() {
  # Usage: controller_yield_block_text <yield_block_file> <run> <prime> <soft> <hard> <var-name>
  # Sets <var-name> to the rendered E-021 yield block for this run: the packaged block
  # through `ctl-templates.py yield ...`, else the flat file with its four placeholders
  # substituted (QUOTED, because bash 5.2 expands an unquoted `&` to the matched text).
  local block_file=$1 run=$2 prime=$3 soft=$4 hard=$5 target=$6 helper out rc=0
  helper=$(controller_template_helper) || helper=''
  if [[ -n $helper && -r $helper ]]; then
    out=$(python3 -I "$helper" yield "$run" "$prime" "$soft" "$hard" 2>/dev/null; rc=$?; printf 'x'; exit "$rc") || rc=$?
    if [[ $rc == 0 ]]; then
      out=${out%x}
      if [[ -n $out ]]; then printf -v "$target" '%s' "$out"; return 0; fi
    fi
  fi
  out=''
  IFS= read -r -d '' out < "$block_file" || :
  out=${out//@E021_RUN@/"$run"}
  out=${out//@E021_PRIME@/"$prime"}
  out=${out//@E021_SOFT@/"$soft"}
  out=${out//@E021_HARD@/"$hard"}
  printf -v "$target" '%s' "$out"
}

controller_policy_threshold() {
  # $1 = a policy key (the legacy flat dotted path, soft_tokens /
  # hard_tokens / controller.compact_at_tokens / texts.soft / readback.budget_tokens, or
  # the controller.toml dotted key itself). Prints the value from the typed controller
  # snapshot (agctl.controller_config; caller env > host controller.toml > wheel
  # defaults), or fails with a reason on stderr. `python3 -I` keeps the caller's
  # PYTHONPATH and user site out of the read, like the other reads in the kit. A
  # missing, invalid or unusable policy is a REFUSAL, not a silent zero: the caller
  # turns the failure into a launch refusal.
  local key=${1:?controller_policy_threshold needs a key} agctl_src value
  agctl_src=$(controller_agctl_src) || return 1
  if [[ ! -f $agctl_src/agctl/controller_config.py ]]; then
    printf 'controller: ERROR: controller policy requires the agctl source beside this kit (%s is missing; set AGCTL_SRC for a copied kit)\n' "$agctl_src/agctl/controller_config.py" >&2
    return 1
  fi
  value=$(python3 -I - "$agctl_src" "$key" <<'PY'
import sys

sys.path.insert(0, sys.argv[1])
key = sys.argv[2]
try:
    from agctl import controller_config as cc
    from agctl.config import ConfigError
except Exception as error:  # noqa: BLE001 - any import failure is the same refusal
    raise SystemExit(f"cannot import agctl.controller_config: {error}")
try:
    snap = cc.snapshot(warn=lambda _message: None)
except ConfigError as error:
    raise SystemExit(f"controller configuration refused: {error}")

WORKER = ("soft_tokens", "hard_tokens", "step_tokens", "window_reserve_tokens",
          "hard_grace_calls", "hard_max_blocked")


def translate(name):
    if name in WORKER:
        return "context.worker." + name
    if name.startswith("controller.") or name.startswith("texts."):
        return "context." + name
    if name in ("readback_budget_tokens", "readback_tail_prose_tokens"):
        return "readback." + name[len("readback_"):]
    if name.startswith("readback.") or name.startswith("context.") or name.startswith("relaunch."):
        return name
    return None


dotted = translate(key)
if dotted is None:
    raise SystemExit(f"unknown controller policy key {key!r}")
try:
    value = snap.value(dotted)
except KeyError:
    raise SystemExit(f"controller policy key {dotted!r} is not in the schema")
if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
    raise SystemExit(f"controller.{key}: {dotted} must be a positive integer (got {value!r})")
if value > 999999999:
    raise SystemExit(f"controller.{key}: {dotted} must be at most 9 digits (got {value})")
print(value)
PY
) || return 1
  [[ $value =~ ^[0-9]{1,9}$ ]] || {
    printf '%s is not a 1-9 digit positive integer (got %s)\n' "$key" "$value" >&2
    return 1
  }
  printf '%s\n' "$value"
}

controller_policy_keepalive_window() {
  # $1/$2 = provider and requestedModel from the same assistant record.
  # Returns `<first eligible age> <last eligible age>`, or `unknown` when the
  # route has no empirical policy. The observations are the typed snapshot's
  # `context.keepalive.observed.<provider>.<model>.<leaf>` leaves (caller env >
  # host controller.toml > wheel defaults). A REAL assistant record carries NO
  # `provider` field (measured: 65 transcripts, 24,117 assistant records, provider
  # on none), so an absent provider (`unknown` or empty) is the production shape and
  # does not refuse the route: the model then resolves ONLY when exactly one
  # provider claims it, and an unclaimed or multiply-claimed model stays `unknown`.
  # A provider that IS present is looked up exactly and never falls back to the
  # model-only rule. Malformed policy is an error, never a guessed default. The
  # response timestamp margin is deducted from the observed safe age before
  # deriving the window.
  local provider=${1-} model=${2-} agctl_src window
  if [[ -z $model ]]; then printf 'unknown\n'; return 0; fi
  agctl_src=$(controller_agctl_src) || return 1
  if [[ ! -f $agctl_src/agctl/controller_config.py ]]; then
    printf 'controller: ERROR: keepalive policy requires the agctl source beside this kit (%s is missing; set AGCTL_SRC for a copied kit)\n' "$agctl_src/agctl/controller_config.py" >&2
    return 1
  fi
  window=$(python3 -I - "$agctl_src" "$provider" "$model" <<'PY'
import sys

sys.path.insert(0, sys.argv[1])
provider, model = sys.argv[2:4]
try:
    from agctl import controller_config as cc
    from agctl.config import ConfigError
except Exception as error:  # noqa: BLE001 - any import failure is the same refusal
    raise SystemExit(f"cannot import agctl.controller_config: {error}")
try:
    snap = cc.snapshot(warn=lambda _message: None)
except ConfigError as error:
    raise SystemExit(f"controller configuration refused: {error}")
prefix = "context.keepalive.observed."
LEAVES = ("observed_safe_ping_age_seconds", "response_anchor_margin_seconds", "window_seconds")
entries = {}
for item in snap.fields:
    if not item.key.startswith(prefix):
        continue
    rest = item.key[len(prefix):]
    leaf = rest.rsplit(".", 1)[-1]
    if leaf not in LEAVES or "." not in rest:
        continue
    owner = rest[: -(len(leaf) + 1)]
    provider_name, _, model_name = owner.partition(".")
    rows = entries.setdefault(provider_name, {}).setdefault(model_name, {})
    rows[leaf] = item.value
if provider not in ("", "unknown"):
    # An exact route: a provider the record names is never widened to a model-only guess.
    entry = entries.get(provider, {}).get(model)
else:
    # The production shape: no provider on the record. Accept the model only when ONE provider
    # claims it; zero claimants or a second claimant is unknown, never a guessed window.
    claimants = [name for name, rows in entries.items() if model in rows]
    if len(claimants) != 1:
        print("unknown")
        raise SystemExit(0)
    provider = claimants[0]
    entry = entries[provider][model]
if entry is None:
    print("unknown")
    raise SystemExit(0)
values = tuple(entry.get(leaf) for leaf in LEAVES)
if any(type(value) is not int or value < 0 or value > 999999999 for value in values):
    raise SystemExit(f"controller.keepalive.observed.{provider}.{model} has invalid age values")
safe_age, response_margin, width = values
last_age = safe_age - response_margin
first_age = last_age - width
if safe_age <= 0 or response_margin >= safe_age or width <= 0 or first_age <= 0:
    raise SystemExit(f"controller.keepalive.observed.{provider}.{model} has an unusable ping window")
print(first_age, last_age)
PY
) || return 1
  [[ $window == unknown || $window =~ ^[0-9]{1,9}[[:space:]][0-9]{1,9}$ ]] || {
    printf 'invalid keepalive policy result for %s/%s: %s\n' "$provider" "$model" "$window" >&2
    return 1
  }
  printf '%s\n' "$window"
}

controller_init() {
  : "${HOME:?HOME must be set}"
  CONTROLLER_HOME=${CONTROLLER_HOME:-"$HOME/controller"}
  local requested_run_token=${CONTROLLER_RUN_TOKEN-} requested_run_token_set=0
  [[ -v CONTROLLER_RUN_TOKEN ]] && requested_run_token_set=1
  controller_load_config || return 2
  if (( requested_run_token_set == 1 )); then
    CONTROLLER_RUN_TOKEN=$requested_run_token
    export CONTROLLER_RUN_TOKEN
  else
    unset CONTROLLER_RUN_TOKEN
  fi
  CONTROLLER_HOME=${CONTROLLER_HOME:-"$HOME/controller"}
  # The configured spellings (before symlinks are resolved) are kept for ctl-doctor.sh: the resolved paths below no
  # longer show that a directory lives behind a symlink.
  [[ $CONTROLLER_HOME == /* ]] || CONTROLLER_HOME=$PWD/$CONTROLLER_HOME
  CONTROLLER_HOME_CONFIGURED=$CONTROLLER_HOME
  controller_init_resolve CONTROLLER_HOME
  CONTROLLER_LOGS_DIR=${CONTROLLER_LOGS_DIR:-"$CONTROLLER_HOME/logs"}
  CONTROLLER_RUNS_DIR=${CONTROLLER_RUNS_DIR:-"$CONTROLLER_HOME/runs"}
  [[ $CONTROLLER_LOGS_DIR == /* ]] || CONTROLLER_LOGS_DIR=$CONTROLLER_HOME/$CONTROLLER_LOGS_DIR
  [[ $CONTROLLER_RUNS_DIR == /* ]] || CONTROLLER_RUNS_DIR=$CONTROLLER_HOME/$CONTROLLER_RUNS_DIR
  CONTROLLER_LOGS_DIR_CONFIGURED=$CONTROLLER_LOGS_DIR
  CONTROLLER_RUNS_DIR_CONFIGURED=$CONTROLLER_RUNS_DIR
  # AGC-48: create the LOGS dir and the RESOLVED runs dir, and NOTHING else. `$CONTROLLER_HOME/runs`
  # used to be created here unconditionally, so a home whose CONTROLLER_RUNS_DIR points elsewhere got
  # a DECOY directory that no launch ever wrote to -- and a watcher armed on the obvious path watched
  # three-day-old `.done` markers while 1,972 current runs lived in the configured dir. A directory
  # this function does not write to must not be created by it.
  [[ -n ${CONTROLLER_INIT_READONLY:-} ]] || mkdir -p -- "$CONTROLLER_LOGS_DIR" "$CONTROLLER_RUNS_DIR"
  controller_init_resolve CONTROLLER_LOGS_DIR
  controller_init_resolve CONTROLLER_RUNS_DIR
  local script_dir
  script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
  CONTROLLER_REPO=${CONTROLLER_REPO:-$(cd -- "$script_dir/../.." && pwd -P)}
  CONTROLLER_HOSTS_FILE=${CONTROLLER_HOSTS_FILE:-"$CONTROLLER_HOME/hosts.local.json"}
  [[ $CONTROLLER_HOSTS_FILE == /* ]] || CONTROLLER_HOSTS_FILE=$CONTROLLER_HOME/$CONTROLLER_HOSTS_FILE
  if [[ $CONTROLLER_REPO != /* && -d $CONTROLLER_REPO ]]; then
    CONTROLLER_REPO=$(cd -- "$CONTROLLER_REPO" && pwd -P)
  fi
  export CONTROLLER_HOME CONTROLLER_LOGS_DIR CONTROLLER_RUNS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
  export CONTROLLER_HOME_CONFIGURED CONTROLLER_LOGS_DIR_CONFIGURED CONTROLLER_RUNS_DIR_CONFIGURED
}

# ---- local gate slots ------------------------------------------------------
# gate-run.sh and ctl-doctor.sh share this rule, so it is defined once. CONTROLLER_GATE_SLOTS (1..8, default 2) is the number
# of local gate slots. Slot 1 is the file CONTROLLER_GATE_LOCK and slot 2 is the file CONTROLLER_GATE2_LOCK (both names are
# unchanged, so existing env files keep working); slot N >= 3 is the file gate<N>.lock in CONTROLLER_GATE_LOCK_DIR when that is
# set, else in the directory that holds CONTROLLER_GATE_LOCK. The callers check that CONTROLLER_GATE_LOCK (and a set
# CONTROLLER_GATE_LOCK_DIR) is an absolute path before they ask for a derived slot.
controller_gate_derived_lock() {
  local number=${1:-} dir=${CONTROLLER_GATE_LOCK_DIR:-}
  [[ $number =~ ^[3-8]$ ]] || return 2
  [[ -n $dir ]] || dir=$(dirname -- "${CONTROLLER_GATE_LOCK:-}")
  printf '%s/gate%s.lock\n' "${dir%/}" "$number"
}

# ---- run-name ownership ----------------------------------------------------
# One controller run name is owned by one live wrapper at a time. Everything a
# run owns is keyed by its NAME (`<run>.done`, `.jsonl`, `.err`, `.events`,
# `.live`, `.last.txt`, `.wt`, `.route`, `.thread`), so two wrappers on one name
# interleave on the same files with no error and a reader sees one job's
# completion as the other job's result.
#
# The lock is a kernel `flock` on `<runs-dir>/<name>.lock`, never a pid test: it
# is released when the last process holding the descriptor dies, so a wrapper
# that is TERMed, KILLed or OOM-killed cannot strand it, and a recycled pid
# cannot inherit it - PROVIDED every child the wrapper starts closes its copy of
# the descriptor. A child that forked from the wrapper inherits the open file
# description, and an agent (or a daemon the agent leaves behind) can outlive
# the wrapper by hours; `controller_close_ownership_fds` is therefore called
# immediately before every exec of a child (pi-impl.sh, codex-impl.sh), so a
# killed wrapper leaves the name claimable straight away and a child can never
# hold a name hostage. The lock file itself records who STARTED the name last (the
# wrapper pid, its start epoch, the pid's own kernel start time and the boot id;
# written by controller_run_record_owner once a launch is real, never by a refused
# one) so a reader can still name the owner after it died. A claimed name whose
# launch never got that far has an empty lock file or still carries the previous
# owner's record; only the kernel lock says whether a wrapper holds it right now.
#
# A claim NEVER bypasses a live owner, not even with CONTROLLER_RUN_FORCE=1:
# force is offered only as the supported way to RETIRE the records of a dead
# owner, and it archives them instead of deleting them.
CONTROLLER_RUN_LOCK_FD=''
CONTROLLER_RUN_PREVIOUS_OWNER=''
CONTROLLER_RUN_LOCK_PATH=''

controller_run_record_extensions() {
  # 'mode' is the pi run mode record (pi-impl.sh writes <name>.mode: 'review' or
  # 'implementer'). It is listed here so a forced reuse RETIRES it like the other
  # name-owned records; a run of the same name never silently inherits the
  # previous run's mode.
  # 'prime.md' is the E-021 priming brief a pi implementer writes when it yields
  # (the YIELD block in implementer-yield-block.md names <runs-dir>/<name>.prime.md).
  # A successor of the SAME name must not read the previous run's position as its
  # own, so it is an evidence record like the rest: a new-mode launch refuses it
  # and CONTROLLER_RUN_FORCE=1 retires it instead of overwriting it.
  # 'ctl' (a DIRECTORY) and 'control.journal' are the pi RPC transport's control
  # channel (P-plat-3B(a)): the inbox and results a running pi accepts commands
  # from, and its audit journal. A name reused for a NEW run must not inherit the
  # previous run's queued commands or their answers, so both are retired like the
  # other records. Existence checks use `-e` so directories move whole as well.
  printf '%s\n' 'done' 'jsonl' 'err' 'events' 'live' 'last.txt' 'wt' 'route' 'thread' 'mode' 'autoresume.log' 'prime.md' 'control.journal' 'ctl'
}

controller_pid_alive() {
  # $1 pid. 0 = this pid is alive *on this machine*, answered without trusting
  # `kill -0` alone.
  #
  # Why not `kill -0`: a pid namespace is a different VIEW of the same kernel, and
  # `kill(2)` resolves a number in the CALLER's namespace. A checker running inside
  # a namespace (a controller's sandboxed tool shell, any `pi-pidns-bash` call) gets
  # ESRCH for a host pid that is perfectly alive -- while `/proc/<pid>` still lists
  # it, because that procfs is the host's. Measured 2026-12-05: `/proc/250996` read
  # `Name: bash`, `State: S (sleeping)` and its start ticks resolved, yet
  # `kill -0 250996` answered "No such process" in the same shell. Reading that as
  # "gone" is the estate's absence-for-emptiness defect: "I could not signal it"
  # certified as "it does not exist".
  #
  # So liveness is answered from procfs (which is not namespace-scoped for a host
  # procfs) and `kill -0` is only a fallback for a procfs that is absent. A pid
  # number that is present is not enough on its own either -- a recycled number is
  # a different process -- so callers that recorded `pid_start_ticks` should
  # compare it, as controller_run_claim and job-check.sh do.
  local pid=${1:-} live_state='' proc_root
  [[ $pid =~ ^[0-9]+$ ]] || return 1
  # The procfs root is overridable ONLY so a check can construct the namespace case
  # deterministically (a pid that the root lists while `kill -0` cannot reach it).
  # Production never sets it; an unset or empty value is the real `/proc`.
  proc_root=${CONTROLLER_PROC_ROOT:-/proc}
  if [[ -r $proc_root/$pid/stat ]]; then
    # A zombie has ended and merely waits to be collected, so it is not alive.
    IFS= read -r live_state < "$proc_root/$pid/stat" 2>/dev/null || live_state=''
    case ${live_state##*) } in
      Z* | X*) return 1 ;;
    esac
    return 0
  fi
  kill -0 "$pid" 2>/dev/null
}

controller_pid_start_ticks() {
  # Field 22 of /proc/<pid>/stat, the kernel's own pid-reuse discriminator.
  local pid=${1:-} stat_line='' rest='' field='' index=0
  [[ -n $pid && -r /proc/$pid/stat ]] || { printf '%s' '-'; return 1; }
  IFS= read -r stat_line < "/proc/$pid/stat" || { printf '%s' '-'; return 1; }
  rest=${stat_line##*\) }
  for field in $rest; do
    index=$((index + 1))
    if (( index == 20 )); then printf '%s' "$field"; return 0; fi
  done
  printf '%s' '-'
  return 1
}

controller_run_claim() {
  # $1 run name. 0 = this invocation owns the name; 2 = refused (a live owner
  # holds it, or the lock cannot be opened).
  local name=${1:-} runs=${CONTROLLER_RUNS_DIR:-} lock owner_pid started started_utc ticks='' rc=0
  [[ -n $name && -n $runs ]] || { echo 'controller: controller_run_claim needs a run name and CONTROLLER_RUNS_DIR' >&2; return 2; }
  controller_run_release
  CONTROLLER_RUN_PREVIOUS_OWNER=''
  CONTROLLER_RUN_LOCK_PATH=''
  lock=$runs/$name.lock
  # Append, never truncate: a truncating open would erase the record of the very
  # owner this claim is about to refuse on.
  if ! exec {CONTROLLER_RUN_LOCK_FD}>>"$lock"; then
    CONTROLLER_RUN_LOCK_FD=''
    echo "controller: cannot open the run-name lock: $lock" >&2
    return 2
  fi
  flock -n "$CONTROLLER_RUN_LOCK_FD"
  rc=$?
  if (( rc != 0 )); then
    if (( rc == 1 )); then
      read -r owner_pid started started_utc ticks < <(sed -n 's/^pid=\([0-9]*\) started_epoch=\([0-9]*\) started_utc=\([0-9T:-]*Z\) pid_start_ticks=\([0-9-]*\).*/\1 \2 \3 \4/p' "$lock" 2>/dev/null)
      echo "controller: run name '$name' is already owned by pid ${owner_pid:-<unknown>}${started_utc:+ (started $started_utc)}" >&2
      echo "  lock: $lock" >&2
      echo "  one run name carries one run: wait for that wrapper, use a different run name, or retire the owner's records explicitly (CONTROLLER_RUN_FORCE=1, refused while an owner is alive)" >&2
      exec {CONTROLLER_RUN_LOCK_FD}>&-
      CONTROLLER_RUN_LOCK_FD=''
      return 2
    fi
    exec {CONTROLLER_RUN_LOCK_FD}>&-
    CONTROLLER_RUN_LOCK_FD=''
    echo "controller: run-name lock failed ($lock, flock exit $rc)" >&2
    return 2
  fi
  # Keep the record the previous owner left behind (it is dead: the kernel
  # released its flock) so a forced retirement can archive that identity.
  CONTROLLER_RUN_PREVIOUS_OWNER=$(head -n 1 "$lock" 2>/dev/null || true)
  # The claim itself does NOT write the owner record: the name is held from here
  # on, but an invocation that then refuses (a name that already has evidence,
  # an unreadable prompt, a bad route) must not overwrite the identity of the
  # owner it refused on - a later forced retire would archive the refuser and
  # lose the real previous owner. The record is written by the caller once its
  # own preflight passed (controller_run_record_owner).
  CONTROLLER_RUN_LOCK_PATH=$lock
  return 0
}

controller_run_record_owner() {
  # Write THIS invocation's identity into the claimed name's lock file. Call it
  # only after the claim succeeded AND the caller's own preflight passed; a
  # refusal before this point leaves the previous owner's identity readable.
  local lock=${CONTROLLER_RUN_LOCK_PATH:-} started started_utc ticks self_stat self_pid self_rest launch_token=''
  local -a self_fields=()
  if [[ ${CONTROLLER_RUN_TOKEN:-} =~ ^[A-Za-z0-9-]{1,64}$ ]]; then launch_token=$CONTROLLER_RUN_TOKEN; fi
  unset CONTROLLER_RUN_TOKEN
  [[ -n $lock ]] || return 1
  started=$(date -u +%s)
  started_utc=$(date -u -d "@$started" +%Y-%m-%dT%H:%M:%SZ)
  # Inside pi-pidns-bash, $$ is the namespace PID while /proc is the outer
  # procfs. Read this shell's procfs identity in the current shell: command
  # substitution would create a child whose visible identity is different.
  if IFS= read -r self_stat < "${CONTROLLER_SELF_STAT:-/proc/self/stat}" 2>/dev/null; then
    self_pid=${self_stat%% *}
    self_rest=${self_stat##*) }
    read -r -a self_fields <<< "$self_rest"
    if [[ $self_pid =~ ^[0-9]+$ && ${self_fields[19]:-} =~ ^[0-9]+$ ]]; then
      ticks=${self_fields[19]}
    else
      self_pid=$$
      ticks=$(controller_pid_start_ticks "$self_pid") || ticks='-'
    fi
  else
    self_pid=$$
    ticks=$(controller_pid_start_ticks "$self_pid") || ticks='-'
  fi
  printf 'pid=%s started_epoch=%s started_utc=%s pid_start_ticks=%s boot_id=%s' \
    "$self_pid" "$started" "$started_utc" "$ticks" "$(cat /proc/sys/kernel/random/boot_id 2>/dev/null || printf '%s' '-')" > "$lock"
  [[ -z $launch_token ]] || printf ' launch_token=%s' "$launch_token" >> "$lock"
  printf '\n' >> "$lock"
  return 0
}

controller_run_release() {
  local fd=${CONTROLLER_RUN_LOCK_FD:-}
  [[ $fd =~ ^[0-9]+$ ]] || return 0
  eval "exec $fd>&-" 2>/dev/null || :
  CONTROLLER_RUN_LOCK_FD=''
  CONTROLLER_RUN_LOCK_PATH=''
  return 0
}

controller_close_ownership_fds() {
  # Close the ownership descriptor in THIS process (the child an invocation is
  # about to exec into): the lock belongs to the wrapper that claimed the name,
  # never to the agent or the sidecar it starts. The kernel releases the flock
  # when the wrapper dies, so a killed wrapper leaves the name claimable and a
  # child that long outlives its wrapper cannot hold the name hostage.
  local fd=${CONTROLLER_RUN_LOCK_FD:-}
  [[ $fd =~ ^[0-9]+$ ]] || return 0
  eval "exec $fd>&-" 2>/dev/null || :
  return 0
}

controller_run_owner_pid() {
  # Print the recorded owner pid of a run name, or nothing when the record is
  # absent or unreadable. This is a RECORD, not a liveness test: the caller
  # decides whether that pid is alive. The record lives in the name's own lock
  # file, which every claim rewrites, so it names the most recent owner (the one
  # whose .done may be missing).
  local name=${1:-} runs=${CONTROLLER_RUNS_DIR:-} pid=''
  [[ -n $name && -n $runs ]] || return 1
  pid=$(sed -n 's/^pid=\([0-9][0-9]*\).*/\1/p' "$runs/$name.lock" 2>/dev/null | head -n 1)
  [[ -n $pid ]] || return 1
  printf '%s\n' "$pid"
}

controller_run_retire_records() {
  # Move one run name's whole record set into retired/<name>/<utc-stamp>/ so the
  # name can be reused deliberately. Nothing is deleted: a retired record stays
  # readable, and the caller prints the identity it retired. Some record
  # extensions are directories (`ctl` and, for legacy names, `.review`), so
  # every test here is an existence test and the move is `mv` without `-f`: a
  # directory moves whole and a second `mv` into the same archive would nest.
  local name=${1:-} keep_review=${2:-0} runs=${CONTROLLER_RUNS_DIR:-} stamp archive extension found=0
  [[ -n $name && -n $runs && ( $keep_review == 0 || $keep_review == 1 ) ]] || return 2
  # Use the same shape check as resume: legacy material is preserved as review
  # evidence, a regular .review is the receipt, and symlinks are anomalies.
  inspect_review_material "$runs" "$name" || return 2
  stamp=$(date -u +%Y%m%dT%H%M%S)
  archive=$runs/retired/$name/$stamp
  while IFS= read -r extension; do
    [[ -e $runs/$name.$extension ]] || continue
    if (( found == 0 )); then mkdir -p -- "$archive" || return 2; fi
    found=1
    mv -- "$runs/$name.$extension" "$archive/" || return 2
  done < <(controller_run_record_extensions)
  # Review material and receipts are lifecycle records but cannot be part of the
  # preflight extension list: h-pi-review creates them before its pi-impl child
  # claims the run name. The wrapper passes keep_review=1 for those CURRENT
  # artifacts; direct forced reuse archives stale review evidence here.
  if (( keep_review == 0 )); then
    for extension in review review-d; do
      [[ -e $runs/$name.$extension ]] || continue
      if (( found == 0 )); then mkdir -p -- "$archive" || return 2; fi
      found=1
      mv -- "$runs/$name.$extension" "$archive/" || return 2
    done
  fi
  (( found == 1 )) || return 1
  # Name the identity that was retired; nothing about the old owner is lost.
  if [[ -n ${CONTROLLER_RUN_PREVIOUS_OWNER:-} ]]; then
    printf '%s\n' "$CONTROLLER_RUN_PREVIOUS_OWNER" > "$archive/PREVIOUS-OWNER.txt" || return 2
  fi
  printf '%s\n' "$archive"
  return 0
}

usage_retry_text() {
  python3 - "$@" <<'PY'
import json
import re
import sys

reset_pattern = re.compile(
    r"try again at\s+("
    r"[A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?,\s+\d{4}\s+\d{1,2}:\d{2}(?:\s*[AP]M)?"
    r"|\d{1,2}:\d{2}(?:\s*[AP]M)?"
    r")",
    re.IGNORECASE,
)


def error_text(value):
    if isinstance(value, dict):
        return str(value.get("message") or "")
    return str(value or "")


gateway_402 = re.compile(
    r"unexpected status 402 Payment Required: \[code=insufficient_balance\].*?"
    r"\bresets at (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)",
    re.DOTALL,
)


def gateway_text_reset(event):
    # Codex renders the gateway 402 as plain text on a final error/turn.failed
    # event; the "Reconnecting..." retries are deliberately not matched.
    if not isinstance(event, dict) or event.get("type") not in ("error", "turn.failed"):
        return None
    message = event.get("message")
    if message is None and isinstance(event.get("error"), dict):
        message = event["error"].get("message")
    match = gateway_402.match(message) if isinstance(message, str) else None
    return match.group(1) if match else None


def coding_plan_reset(value):
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, dict):
            if current.get("code") == "insufficient_balance":
                details = current.get("details")
                if isinstance(details, dict) and isinstance(details.get("reset_at"), str):
                    return details["reset_at"]
            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)
    return None


def pi_error_reset(event):
    if not isinstance(event, dict) or event.get("type") not in ("message_start", "message_end"):
        return None
    message = event.get("message")
    if (
        not isinstance(message, dict)
        or message.get("role") != "assistant"
        or message.get("stopReason") != "error"
    ):
        return None
    error_message = message.get("errorMessage")
    if not isinstance(error_message, str):
        return None
    match = re.match(r"^\s*402:\s*(\{.*\})\s*$", error_message, re.DOTALL)
    if match is None:
        return None
    try:
        return coding_plan_reset(json.loads(match.group(1)))
    except ValueError:
        return None


last_retry = None
last_error = ""
coding_plan_retry = None
for path in sys.argv[1:]:
    try:
        source = open(path, encoding="utf-8", errors="replace")
    except OSError:
        continue
    with source:
        for line in source:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            reset_at = gateway_text_reset(event) or coding_plan_reset(event) or pi_error_reset(event)
            if reset_at is not None:
                coding_plan_retry = reset_at
            event_type = event.get("type") if isinstance(event, dict) else None
            if event_type == "turn.started":
                last_retry = None
                last_error = ""
            elif event_type == "error":
                last_error = error_text(event.get("error") or event)
            elif event_type == "turn.failed":
                message = error_text(event.get("error")) or last_error
                if re.search(r"hit your usage limit", message, re.IGNORECASE):
                    match = reset_pattern.search(message)
                    last_retry = match.group(1).strip() if match else "unknown"
                else:
                    last_retry = None

if coding_plan_retry is not None:
    print(coding_plan_retry)
    raise SystemExit(0)

if last_retry is None:
    raise SystemExit(1)
print(last_retry)
PY
}

usage_retry_epoch() {
  local iso
  iso=$(usage_retry_iso "${1-}") || return 1
  date -d "$iso" +%s 2>/dev/null
}

usage_retry_iso() {
  local retry=${1-} normalized
  if [[ $retry =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?Z$ ]]; then
    date -u -d "$retry" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null
    return $?
  fi
  [[ $retry =~ ^[A-Za-z]{3,9}[[:space:]]+[0-9]{1,2}(st|nd|rd|th)?, ]] || return 1
  normalized=$(printf '%s\n' "$retry" | sed -E 's/([0-9]{1,2})(st|nd|rd|th),/\1,/')
  date -d "$normalized" +%Y-%m-%dT%H:%M:%S 2>/dev/null
}

controller_config_error() {
  printf 'controller: %s\n' "$*" >&2
  return 1
}

controller_flag_state() {
  # ONE boolean vocabulary for the kit's on/off switches; the value is CLASSIFIED, never tested
  # for mere non-emptiness (a bare `-n` test treats `0` as ON, which is how a caller who wrote
  # `=0` to disable a check would silently enable it). `$1` is the KEY name (the variable must
  # already be loaded by controller_load_config). Prints `on` or `off`; an unrecognised value
  # prints why and fails with 2, so the caller refuses instead of guessing.
  #
  # Accepted: on 1 true yes | off 0 false no (and unset/empty, the documented default).
  # Whitespace and case are ignored. Anything else is a configuration error.
  local key=${1:?controller_flag_state needs a key name} value
  value=${!key-}
  value=${value//[[:space:]]/}
  case ${value,,} in
    ''|0|false|no|off) printf 'off\n'; return 0 ;;
    1|true|yes|on) printf 'on\n'; return 0 ;;
  esac
  controller_config_error "$key=$value is not a boolean (use on/1/true/yes, or off/0/false/no; unset means off)"
  return 2
}

controller_validate_host_alias() {
  local host=${1-}
  [[ $host =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] && return 0
  printf 'controller: invalid host alias: %q\n' "$host" >&2
  return 2
}

controller_host_list() {
  local file=${1:-$CONTROLLER_HOSTS_FILE}
  [[ -f $file ]] || { controller_config_error "host table missing: $file"; return 1; }
  python3 - "$file" <<'PY'
import json, re, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    hosts = data["hosts"]
    if not isinstance(hosts, dict):
        raise ValueError("hosts must be an object")
    for name in hosts:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError(f"invalid host alias: {name!r}")
        print(name)
except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
    print(f"controller: invalid host table: {exc}", file=sys.stderr)
    sys.exit(2)
PY
}

controller_host_scalar() {
  local host=$1 key=$2 file=${3:-$CONTROLLER_HOSTS_FILE}
  controller_validate_host_alias "$host" || return 2
  [[ -f $file ]] || { controller_config_error "host table missing: $file"; return 1; }
  python3 - "$file" "$host" "$key" <<'PY'
import json, sys
try:
    row = json.load(open(sys.argv[1], encoding="utf-8"))["hosts"][sys.argv[2]]
    value = row[sys.argv[3]]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{sys.argv[3]} must be a non-empty string")
    print(value)
except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
    print(f"controller: host {sys.argv[2]!r}: {exc}", file=sys.stderr)
    sys.exit(2)
PY
}

controller_host_argv() {
  local destination=$1 host=$2 key=$3 file=${4:-$CONTROLLER_HOSTS_FILE}
  local tmp
  local -n output=$destination
  output=()
  controller_validate_host_alias "$host" || return 2
  [[ -f $file ]] || { controller_config_error "host table missing: $file"; return 1; }
  tmp=$(mktemp "$CONTROLLER_HOME/.host-argv.XXXXXX") || return 1
  if ! python3 - "$file" "$host" "$key" > "$tmp" <<'PY'
import json, sys
try:
    value = json.load(open(sys.argv[1], encoding="utf-8"))["hosts"][sys.argv[2]][sys.argv[3]]
    if not isinstance(value, list) or not value or not all(isinstance(part, str) and part for part in value):
        raise ValueError(f"{sys.argv[3]} must be a non-empty string array")
    for part in value:
        sys.stdout.buffer.write(part.encode() + b"\0")
except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
    print(f"controller: host {sys.argv[2]!r}: {exc}", file=sys.stderr)
    sys.exit(2)
PY
  then
    rm -f -- "$tmp"
    return 1
  fi
  while IFS= read -r -d '' part; do output+=("$part"); done < "$tmp"
  rm -f -- "$tmp"
  [[ ${#output[@]} -gt 0 ]]
}

controller_host_lanes() {
  local host=$1 file=${2:-$CONTROLLER_HOSTS_FILE}
  controller_validate_host_alias "$host" || return 2
  [[ -f $file ]] || { controller_config_error "host table missing: $file"; return 1; }
  python3 - "$file" "$host" <<'PY'
import json, sys
try:
    row = json.load(open(sys.argv[1], encoding="utf-8"))["hosts"][sys.argv[2]]
    lanes = row.get("queue_lanes", [])
    if not isinstance(lanes, list) or not all(
        isinstance(x, str) and x.count("|") == 1 and "\n" not in x and "\r" not in x
        and all(part.strip() for part in x.split("|", 1))
        for x in lanes
    ):
        raise ValueError("queue_lanes entries must each be one non-empty project|lane pair")
    print("\n".join(lanes))
except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
    print(f"controller: host {sys.argv[2]!r}: {exc}", file=sys.stderr)
    sys.exit(2)
PY
}

# --- review adjudication, shared by every review entry point (A4/AGC-10) ------
#
# `review_trailer` is the ONE route -> commit-trailer mapping. It lived as a
# private `case` in BOTH `h-codex-review.sh` and `h-claude-review.sh` (whose
# comments claimed they read `job-check.sh`'s mapping -- they did not), which is
# the CTL-126 duplication hazard exactly: three spellings of one fact, and only
# `job-check.sh`'s was exercised by a test. `job-check.sh` keeps its OWN
# `trailer_mode`/`trailer`/`trailer_pattern` case because it needs the mode for
# routes `any` and `none`, which no review route has; the SINGLE-trailer routes
# here must agree with it, and `tests/test-review-adjudication.sh` pins that
# agreement rather than trusting two copies to stay in step.
review_trailer() {
  case $1 in
    sol) printf 'Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>' ;;
    luna) printf 'Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>' ;;
    claude) printf 'Co-Authored-By: Claude Code <noreply@anthropic.com>' ;;
    deepseek|deepseek-volker|deepseek-github2|deepseek-pi|deepseek-pi-volker|deepseek-pi-github2|opencode)
      printf 'Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>' ;;
    *) return 1 ;;
  esac
}

# `trailer_shape_from_model` is the MODEL -> trailer-shape join (AGC-53). The run, not the route, is
# the durable identity: route and model are two vocabularies with no join (`openai-codex-github2`
# runs `gpt-6-luna`), so a route-keyed trailer map ships a FALSE fact and a later model change in
# the agent dir would invalidate it silently. `h-pi-job.sh` records the model it actually launched
# with; this maps that recorded model onto `review_trailer`'s shapes, and returns 1 -- a REFUSAL,
# never a guess -- for a model it does not know.
trailer_shape_from_model() {
  case $1 in
    gpt-6-luna) printf 'luna' ;;
    gpt-6-sol) printf 'sol' ;;
    # `-eco` is a TIER of the same DeepSeek model, not a different one: the registry declares
    # `deepseek-v4.1-flash-eco-1214` as the route's model (`agctl/src/agctl/routes.defaults.toml:42`) and
    # it is PI_MODEL's value in `.env.controller:51,121`, so it is the ESTATE DEFAULT. Refusing it
    # made the audit fail closed on the commonest run in the estate rather than on an unknown.
    # BOTH ids stay here: this maps a RECORDED run's model name, and older runs carry the old id.
    deepseek-v4.1-flash|deepseek-v4.1-flash-eco|deepseek-v4.1-flash-eco-1214) printf 'deepseek' ;;
    ''|unknown) return 1 ;;
    *) return 1 ;;
  esac
}

# `trailer_shape_from_route` is the ROUTE -> trailer-shape join, kept ONLY for a run that recorded
# no `.model` (launched before the record existed; AGC-50's `.transport` is the pattern). It answers
# the shape the ROUTE implies for the single-trailer routes, and refuses on `openai-codex-*` because
# that route's model is the AGENT DIR's fact, not the route's -- a caller with no recorded model
# cannot audit a subscription route honestly, and saying so beats inventing a trailer (AGC-53).
trailer_shape_from_route() {
  case $1 in
    luna|sol|claude|deepseek|deepseek-volker|deepseek-github2|deepseek-pi|deepseek-pi-volker|deepseek-pi-github2|opencode)
      printf '%s' "$1" ;;
    *) return 1 ;;
  esac
}

# --- one cross-harness role (AGC-10) -----------------------------------------
#
# `AGENT_ROLE` is the ONE selector for every harness; it answers the operator's
# question — "wouldn't the role be used for claude or pi in the same way?" — with
# yes (record `DECISION-route-selection-and-roles-20261213.md` §3, §11.5). Before
# this, one concept had THREE spellings: `PI_RUN_MODE`, `CODEX_RUN_MODE` and
# `CLAUDE_JOB_ROLE`. Each of them remains an ALIAS for one release (they appear
# in `.env.controller`, `CONFIGURATION.md`, the tests and operator habit), then
# retires; a launcher that reads its alias and finds `AGENT_ROLE` disagrees
# refuses instead of guessing which one the operator meant.
#
# The roles are the record's four: `implementer`, `reviewer`, `series-reviewer`,
# `controller`. `review` is accepted as an alias of `reviewer` (it is the older
# spelling, not a fifth role). A role is a PROMPT, never a sandbox (operator
# 2026-12-13, record §12.1), so nothing here narrows a harness's tools.
#
# `agent_role_rank` is the only thing a launch needs to compare roles with: a
# later request may NARROW a recorded run (reviewer -> implementer) and may not
# WIDEN one, because a reviewer holds the same write authority as an implementer
# plus the authority to fix the tree it reviews. A rank is not a privilege
# ladder: the same rank for `reviewer` and `series-reviewer` says only that
# neither may be silently downgraded to `implementer`.
AGENT_ROLE_ALIAS_VAR=''
agent_role_alias_var() {
  # $1 = harness. Sets AGENT_ROLE_ALIAS_VAR to the harness's one-release alias.
  case $1 in
    pi) AGENT_ROLE_ALIAS_VAR=PI_RUN_MODE ;;
    codex) AGENT_ROLE_ALIAS_VAR=CODEX_RUN_MODE ;;
    claude) AGENT_ROLE_ALIAS_VAR=CLAUDE_JOB_ROLE ;;
    *) printf 'agent_role: unknown harness: %s\n' "$1" >&2; return 2 ;;
  esac
}

agent_role_origin() {
  # Prints where the named role key's value came from: `caller`, `host`,
  # `default`, or `unset`.
  #
  # This is the question that decides whether a disagreement is a real one, and it
  # is not a formality. `.env.controller` ships `CODEX_RUN_MODE=implementer` and
  # `CLAUDE_JOB_ROLE=implementer`, so "both selectors are set" is true on every
  # host with nothing typed. A shipped default disagreeing with `AGENT_ROLE` is
  # the migration itself, not a conflict. A HOST file's value is likewise a
  # default for launches that name none, which is pi's long-standing L8 rule -- so
  # neither may block `AGENT_ROLE`. Only the CALLER's own export can conflict.
  #
  # `controller_load_config` records both non-caller origins
  # (`CONTROLLER_CONFIG_DEFAULT_KEYS`, `CONTROLLER_CONFIG_HOST_KEYS`), so this
  # asks that record instead of re-deriving precedence. A caller value is restored
  # by a launcher AFTER the load (pi's capture/restore of PI_RUN_MODE does exactly
  # this), and a restored caller value re-exports WITHOUT touching either record,
  # so a key in a record stays that record's origin.
  local name=$1
  [[ -n ${!name+x} ]] || { printf 'unset'; return 0; }
  case " ${CONTROLLER_CONFIG_DEFAULT_KEYS-} " in
    *" $name "*) printf 'default'; return 0 ;;
  esac
  case " ${CONTROLLER_CONFIG_HOST_KEYS-} " in
    *" $name "*) printf 'host'; return 0 ;;
  esac
  printf 'caller'
}

agent_role() {
  # Usage: role=$(agent_role <harness> <default> [agent_role_caller_set] [alias_caller_set])
  # Prints the canonical role. Returns 2, with a message on stderr, for a role it
  # does not know or for two selectors that really disagree.
  #
  # The two optional 0/1 arguments carry what a launcher KNOWS and the key-based
  # provenance cannot: whether the caller exported that name. It matters for the
  # set-but-EMPTY case, and the reason is a real one. An empty caller value does
  # not win in the loader (L8: a caller can clear-and-fall-back), so a host file
  # then fills the variable and pi RESTORES the empty caller value afterwards.
  # The variable is then the caller's again while the key still sits in the host
  # record -- measured, and it made an explicitly empty `PI_RUN_MODE=` read as a
  # host value instead of the refusal it must be. A launcher that captures the
  # caller's environment before the load passes 1 here and the ambiguity is gone.
  #
  # Precedence, highest first: `AGENT_ROLE`, the harness's alias from the CALLER
  # or the HOST file, the committed default set's alias (ignored when
  # `AGENT_ROLE` is set), the caller's <default>. `AGENT_ROLE` beating a shipped
  # `CODEX_RUN_MODE=implementer` is deliberate and is why this is a migration, not
  # a precedence puzzle.
  local harness=${1:?agent_role needs a harness} default=${2:?agent_role needs a default role}
  local role_caller_known=${3-} alias_caller_known=${4-}
  local role_value='' role_origin='' alias_value='' alias_origin=''
  agent_role_alias_var "$harness" || return 2
  role_origin=$(agent_role_origin AGENT_ROLE)
  case $role_origin in unset|default|host|caller) ;; *) return 2 ;; esac
  [[ $role_origin == unset ]] || role_value=$AGENT_ROLE
  alias_origin=$(agent_role_origin "$AGENT_ROLE_ALIAS_VAR")
  case $alias_origin in unset|default|host|caller) ;; *) return 2 ;; esac
  [[ $alias_origin == unset ]] || alias_value=${!AGENT_ROLE_ALIAS_VAR}
  # A launcher's own capture outranks the inference, in both directions. A
  # NON-EMPTY value needs only the capture (the value itself says the caller
  # named something); an EMPTY one needs the capture AND a non-empty value to
  # prove a request, because `VAR=` is the documented clear-and-fall-back and
  # must not become a refusal just because a launcher noticed it.
  case $role_caller_known in
    1) role_origin=caller ;;
    0) [[ $role_origin == caller ]] && role_origin=host ;;
  esac
  case $alias_caller_known in
    1) alias_origin=caller ;;
    0) [[ $alias_origin == caller ]] && alias_origin=host ;;
  esac

  # A conflict needs TWO REQUESTS, and a request means the CALLER exported it.
  # Everything else is a default somebody shipped and `AGENT_ROLE` may simply
  # win over it. This distinction is not cosmetic: `.env.controller` sets
  # `AGENT_ROLE=implementer`, so without it a caller's `PI_RUN_MODE=review` --
  # the documented way to launch a pi review -- would be refused as a conflict
  # with a line nobody typed (measured, and it broke every review launch).
  if [[ $role_origin == caller ]] && [[ $alias_origin == caller ]] \
    && [[ $(agent_role_canonical "$role_value") != "$(agent_role_canonical "$alias_value")" ]]; then
    printf 'AGENT_ROLE=%s and %s=%s name two different roles; remove one (AGENT_ROLE is the name that remains)\n' \
      "$role_value" "$AGENT_ROLE_ALIAS_VAR" "$alias_value" >&2
    return 2
  fi

  # A caller's export beats any default, whichever name it used. A value the
  # caller NAMED and we cannot read is a REFUSAL, not a fall-through: falling
  # back to the default would turn a typo into a launch under the wrong role,
  # which is the "default substitutes for a fact" failure the mode grammar
  # already refuses elsewhere.
  if [[ $role_origin == caller && -n $role_value ]]; then
    agent_role_canonical "$role_value" || return 2
    return 0
  fi
  # A caller who exported the alias as EMPTY is REFUSED, not defaulted. This is
  # pi-impl.sh's long-standing rule ("an explicit empty value stays empty and is
  # refused below"): `PI_RUN_MODE=` is a launch that said something unusable, and
  # reading it as "unspecified" would let a typo-shaped configuration run under
  # whatever the host file happens to name.
  if [[ $alias_origin == caller && -z $alias_value ]]; then
    printf '%s is set but empty: name a role, or unset it to take the configured default\n' \
      "$AGENT_ROLE_ALIAS_VAR" >&2
    return 2
  fi
  if [[ $role_origin == caller && -z $role_value ]]; then
    printf 'AGENT_ROLE is set but empty: name a role, or unset it to take the configured default\n' >&2
    return 2
  fi
  if [[ $alias_origin == caller && -n $alias_value ]]; then
    agent_role_canonical "$alias_value" || return 2
    return 0
  fi
  # No caller request: `AGENT_ROLE` is the canonical name and wins over an alias
  # from the host file or the shipped default set.
  if [[ $role_origin != unset ]]; then
    agent_role_canonical "$role_value"
    return
  fi
  if [[ $alias_origin != unset ]]; then
    agent_role_canonical "$alias_value"
    return
  fi
  agent_role_canonical "$default"
}

agent_role_canonical() {
  # Prints the canonical role for any accepted spelling. Every caller maps through
  # here so no two places can disagree about what `review` means.
  case $1 in
    implementer|reviewer|series-reviewer) printf '%s' "$1" ;;
    review) printf '%s' reviewer ;;
    *)
      printf 'AGENT_ROLE must be implementer, reviewer or series-reviewer (controller is not a job role), got %s\n' \
        "$1" >&2
      return 2
      ;;
  esac
}

agent_role_rank() {
  # Prints a role's rank for a widen/narrow comparison. Unknown roles are a
  # refusal, never a default rank: a rank is what decides whether a resume may
  # change authority, so a guess here is a silent authority change.
  case $1 in
    implementer) printf '0' ;;
    reviewer|review|series-reviewer) printf '1' ;;
    *)
      printf 'agent_role_rank: unknown role: %s\n' "$1" >&2
      return 2
      ;;
  esac
}
#
#
# These three helpers lived inside `h-pi-review.sh` until 2026-12-14. They are
# moved here UNCHANGED (same names, same contract) so every review wrapper can
# adjudicate with the same code instead of growing a second copy: the design is
# `docs/DESIGN-REVIEW-ADJUDICATION-2026-12-14.md` (unit 4's A4).
#
# CALLER CONTRACT for `marker_is_ours` and `read_run_outcome` (dynamic scope,
# which is why they take no arguments):
#   `marker`        absolute path of the run's `<run>.done`
#   `marker_before` `stat -c %y` of that path before the launch, or the word
#                  `absent` when it did not exist. A marker whose mtime did not
#                  change belongs to an EARLIER run of the name; stamping a fact
#                  onto it would record a launch that never started (r1 #7).
# `read_run_outcome` additionally sets the caller's `run_outcome` to the class
# word from line 1, or the empty string.
#
# `record_tree_state` takes the worktree as $1 and sets the seven TREE_*
# globals in the caller's scope.
TREE_HEAD=''
TREE_SYMHEAD=''
TREE_STATUS=''
TREE_INDEX=''
TREE_EXCLUDE=''
TREE_UNTRACKED=''
TREE_DIFF=''
# shellcheck disable=SC2034 # the TREE_* globals are SET inside this function and
# READ by the caller after it returns (the same dynamic-scope contract as
# `marker_before` / `run_outcome`). shellcheck cannot see a reader in another
# file, so the suppression belongs on the function that performs the writes.
record_tree_state() {
  local wt=$1 head symhead status index exclude untracked diff path
  head=$(git -C "$wt" --no-optional-locks rev-parse HEAD 2>/dev/null) || return 1
  # The symbolic HEAD: a branch switch at the same commit moves this and nothing
  # else, so `rev-parse HEAD` alone would certify a tree that is now on a
  # scratch branch (the next fix round would commit onto it).
  if symhead=$(git -C "$wt" --no-optional-locks symbolic-ref -q HEAD 2>/dev/null); then
    :
  else
    symhead=DETACHED
  fi
  status=$(git -C "$wt" --no-optional-locks status --porcelain=v1 -uall 2>/dev/null) || return 1
  # The index ENTRY flags (`-v`, not just `-s`): `--assume-unchanged` and
  # `--skip-worktree` hide a tracked edit from both `status` and `diff HEAD`.
  index=$(git -C "$wt" --no-optional-locks ls-files -s -v -z 2>/dev/null |
    git hash-object --stdin 2>/dev/null) || return 1
  # `info/exclude` is the other way to hide new files from `status`. It is read
  # through --git-path. NOTE: `info/exclude` belongs to the REPOSITORY, not to one
  # worktree, so in a linked worktree this resolves to the common dir's file and
  # another session editing it would flag a review (a false alarm, the safe
  # direction). An absent file is recorded as absent rather than as empty.
  path=$(git -C "$wt" --no-optional-locks rev-parse --git-path info/exclude 2>/dev/null) || return 1
  [[ $path == /* ]] || path=$wt/$path
  if [[ -e $path ]]; then
    exclude=$(git hash-object -- "$path" 2>/dev/null) || return 1
  else
    exclude=ABSENT
  fi
  # The CONTENT of pre-existing untracked files: `?? f` has the same status line
  # before and after, so an edit to a file the implementer left behind would
  # otherwise escape. Every path is hashed (sorted, so the digest is stable); a
  # list that cannot be read is a failed record, never an empty one.
  untracked=$(git -C "$wt" --no-optional-locks ls-files -o --exclude-standard -z 2>/dev/null |
    xargs -0 -r git -C "$wt" --no-optional-locks hash-object -- 2>/dev/null |
    git hash-object --stdin 2>/dev/null) || return 1
  # `diff HEAD` covers staged and unstaged tracked changes in one value; `--binary`
  # keeps the bytes (not the patch text) the thing that is hashed. Every config
  # hook that could rewrite the output is disabled: an external driver or a
  # textconv attribute is not part of the tree being compared.
  diff=$(git -C "$wt" --no-optional-locks diff --no-ext-diff --no-textconv --no-color HEAD --binary 2>/dev/null |
    git hash-object --stdin 2>/dev/null) || return 1
  TREE_HEAD=$head
  TREE_SYMHEAD=$symhead
  TREE_STATUS=$status
  TREE_INDEX=$index
  TREE_EXCLUDE=$exclude
  TREE_UNTRACKED=$untracked
  TREE_DIFF=$diff
  return 0
}

# Did THIS invocation write the name's completion marker? A marker that existed
# before the launch belongs to an earlier run of the name, and appending to it
# would record a fact about a launch that never started (r1 #7).
# shellcheck disable=SC2154 # `marker` and `marker_before` are the caller's
# dynamic-scope contract (stated in the section header above); their reader is
# this file, their writer is the wrapper.
marker_is_ours() {
  local now
  now=$(stat -c %y -- "$marker" 2>/dev/null || printf 'absent')
  [[ $marker_before == absent && $now != absent ]] && return 0
  [[ $marker_before != absent && $now != "$marker_before" ]] && return 0
  return 1
}

# The outcome class the job wrapper recorded for THIS launch: line 1 of the
# marker, which is `<run>.done`'s historical `EXIT=<n> OUTCOME=<class>`. A
# marker that is not ours belongs to an earlier invocation of the name and
# answers nothing about this run.
# shellcheck disable=SC2154 # `marker` is the caller's contract (see above).
read_run_outcome() {
  local first
  run_outcome=''
  marker_is_ours || return 1
  first=$(head -n 1 "$marker" 2>/dev/null) || return 1
  case $first in
    *OUTCOME=*) run_outcome=${first#*OUTCOME=} ;;
    *) return 1 ;;
  esac
  run_outcome=${run_outcome%%[[:space:]]*}
  [[ -n $run_outcome ]] || return 1
  return 0
}

# --- step 2 of the same design: did the REVIEWER change the tree? -------------
#
# `record_tree_state` alone cannot tell a Codex/Claude review whether a changed
# tree is a defect: those harnesses hold write authority and the operator
# (2026-12-13) EXPLICITLY allows a reviewer to make easy fixes under its own
# trailer. Pi's answer -- any change is REVIEW-MODIFIED-TREE and therefore RED
# -- is right for pi (a shell-less, writer-less reader) and wrong here.
#
# So the comparison is split: WHAT moved comes from `record_tree_state`, and WHO
# moved it comes from the commits the reviewer added. `reviewer_commits_added`
# returns the commits reachable from HEAD that were not reachable from the
# recorded before-state, and `reviewer_commits_foreign` among those ONLY the
# ones whose trailer is NOT the reviewer's route trailer. An empty foreign set
# with a changed tree means "the reviewer fixed things under its own trailer".
#
# The trailer table is NOT restated here: `job-check.sh:95-120` already owns the
# route -> exact-trailer mapping (including `any`'s allowed SET and `none`), and a
# second literal copy is the duplicate-definition hazard that halted a lane
# (CTL-126). A caller passes the ONE expected trailer line it knows.
#
# Usage: reviewer_commits_added <worktree> <before-head>
#        reviewer_commits_foreign <worktree> <trailer-line> [commit...]
# The second form reads its commits from stdin when none are given (one sha per
# line), so a caller can pipe the first form into it.
reviewer_commits_added() {
  # $1 worktree, $2 the HEAD recorded before the launch. Prints one sha per line.
  local wt=$1 before=$2
  [[ -n $wt && -n $before ]] || return 2
  git -C "$wt" --no-optional-locks rev-list "$before..HEAD" 2>/dev/null || return 1
}

reviewer_commits_foreign() {
  # $1 worktree, $2 the reviewer's expected trailer line (exact, as job-check's
  # table spells it). $3.. are commits; with none, they are read from stdin.
  # Prints, one per line, every commit whose body does NOT carry that trailer.
  local wt=$1 trailer=$2 sha body
  shift 2
  [[ -n $wt && -n $trailer ]] || return 2
  # NOT `commits`: job-check.sh keeps a SCALAR `commits` of its own, and the
  # suite's shellcheck follows `# shellcheck source=lib.sh` and analyses this
  # file INLINED into the caller -- a same-named array here is then a real
  # SC2178/SC2128 collision (measured: the lane failed on it). A distinct name
  # keeps the two files' variables from colliding when one is sourced by the
  # other, which is what following the directive models.
  local -a foreign_candidates=("$@")
  if (( ${#foreign_candidates[@]} == 0 )); then
    local line
    while IFS= read -r line; do
      [[ -n $line ]] && foreign_candidates+=("$line")
    done
  fi
  for sha in "${foreign_candidates[@]}"; do
    [[ -n $sha ]] || continue
    body=$(git -C "$wt" --no-optional-locks log -1 --format=%B "$sha" 2>/dev/null) || {
      # A commit whose body cannot be read is FOREIGN, not clean: the safe
      # direction for a verdict is to doubt, never to certify.
      printf '%s\n' "$sha"
      continue
    }
    [[ $body == *"$trailer"* ]] || printf '%s\n' "$sha"
  done
  return 0
}

# Write the review's verdict line beside the job wrapper's own `EXIT=` line.
# `review_verdict_line <marker> <word>` appends `<word>` to the marker only when
# THIS invocation wrote that marker (the `marker_is_ours` contract above) or the
# name had none at all, so a verdict can never be stamped onto an earlier
# run's record. Returns 2 when the marker belongs to an earlier invocation and
# nothing was written -- the caller must report that rather than claim success.
review_verdict_line() {
  local marker_path=$1 word=$2
  [[ -n $marker_path && -n $word ]] || return 2
  if marker_is_ours; then
    printf '%s\n' "$word" >> "$marker_path" || return 2
    return 0
  fi
  if [[ $marker_before == absent ]]; then
    # No marker of its own: record the verdict alone rather than leaving the run
    # with no evidence, the same shape h-pi-review.sh uses for a budget stop.
    printf 'EXIT=5 OUTCOME=%s\n' "$word" > "$marker_path" || return 2
    return 0
  fi
  return 2
}

# --- review completion is the REVIEW OWNER's receipt, not the child's .done ---
#
# The child job wrapper (`h-pi-job.sh:1921`) writes `EXIT=<rc> OUTCOME=<class>`
# as `%s.done` the instant the reviewer's own process settles. `h-pi-review.sh`
# launches that child in the BACKGROUND and adjudicates only afterwards: it
# compares the reviewed tree and saves the report, and only then can it append
# `REVIEW-MODIFIED-TREE` / `REVIEW-NO-REPORT` / `REVIEW-BUDGET` /
# `REVIEW-NOT-SETTLED` beside line 1. Between those two moments a reader that
# decides on the marker's PRESENCE reports a clean finish for a review that is
# about to be refused (AGC-30 #4). `job-check.sh` already scans the WHOLE
# marker, so its final record was never wrong; the defect is the WINDOW and the
# presence-based readers (`job-status.sh finish`, `runs.py state()`,
# `ctl-status.sh`).

# The receipt `<run>.review`, in the runs dir beside `<run>.done`. Writers use
# this single derivation; readers spell the same short suffix because it is the
# path a controller checks. A writer using another form would silently strand
# every review from its readers.
review_receipt_path() {
  local runs_dir=$1 name=$2
  [[ -n $runs_dir && -n $name ]] || return 2
  printf '%s/%s.review\n' "$runs_dir" "$name"
}

# The review MATERIAL directory, `<run>.review-d/`, beside the receipt
# `<run>.review`. The two shared a name until AGC-38: a directory and a file
# cannot, and the collision failed silently in three places at once. The receipt
# keeps the short name -- the path a reader spells -- and the material takes the
# longer one. `-d` is invisible to runs.py's extension scan, which skips directories.
review_material_path() {
  local runs_dir=$1 name=$2
  [[ -n $runs_dir && -n $name ]] || return 2
  printf '%s/%s.review-d\n' "$runs_dir" "$name"
}

# Classify either spelling of review state in one place. A .review regular file
# is the receipt; a .review directory is legacy material; .review-d must be a
# directory. Symlinks are always anomalies: test -L before -e, resolve for
# diagnostics even when dangling, and never trust the target.
review_path_kind() {
  local path=${1:-} base resolved=''
  review_path_class=''
  review_path_resolved=''
  [[ -n $path ]] || return 2
  base=${path##*/}
  if [[ -L $path ]]; then
    resolved=$(readlink -m -- "$path" 2>/dev/null || :)
    review_path_class=anomaly
    review_path_resolved=$resolved
    return 0
  fi
  if [[ ! -e $path ]]; then
    review_path_class=absent
    return 0
  fi
  case $base in
    *.review)
      if [[ -f $path ]]; then review_path_class=receipt
      elif [[ -d $path ]]; then review_path_class=legacy-material
      else review_path_class=anomaly
      fi
      ;;
    *.review-d)
      if [[ -d $path ]]; then review_path_class=material
      else review_path_class=anomaly
      fi
      ;;
    *) return 2 ;;
  esac
}

# Resume and retirement share this validation: a receipt is not material, both
# directory spellings are review evidence, and every unexpected shape refuses
# rather than letting a review resume with implementer tools.
inspect_review_material() {
  local runs_dir=$1 name=$2 path before_state
  [[ -n $runs_dir && -n $name ]] || return 2
  review_material_present=0
  for path in "$runs_dir/$name.review" "$runs_dir/$name.review-d"; do
    review_path_kind "$path" || return 2
    case $review_path_class in
      absent | receipt) continue ;;
      legacy-material | material) ;;
      anomaly)
        if [[ -L $path ]]; then
          printf 'cannot establish review mode: review path is a symlink: %s (resolves to %s)\n' \
            "$path" "${review_path_resolved:-unresolved}" >&2
        else
          printf 'cannot establish review mode: review path is not a supported receipt or material directory: %s\n' \
            "$path" >&2
        fi
        return 2
        ;;
    esac
    if [[ ! -r $path || ! -x $path ]]; then
      printf 'cannot establish review mode: review material directory is unreadable or not searchable: %s\n' \
        "$path" >&2
      return 2
    fi
    before_state=$path/before-state.txt
    if [[ -e $before_state || -L $before_state ]]; then
      if [[ -L $before_state || ! -f $before_state || ! -r $before_state ]]; then
        printf 'cannot establish review mode: review before-state is unreadable or not a regular file: %s\n' \
          "$before_state" >&2
        return 2
      fi
    fi
    # shellcheck disable=SC2034 # exported result read by h-pi-job and retirement logic
    review_material_present=1
  done
}

# The owner side, BEFORE the child is launched: claim the name's receipt with a
# PENDING state, so a poll taken while the child runs reads NOT-ADJUDICATED
# rather than either "finished" (wrong) or "no record at all" (indistinguishable
# from a run that never started). `<what>` is what the review is of -- printed
# by the readers, so a pending row says WHICH review it awaits.
review_receipt_pending() {
  local path=$1 what=${2:-} pid='' ticks=''
  [[ -n $path ]] || return 2
  review_path_kind "$path" || return 2
  [[ $review_path_class == absent ]] || {
    printf 'cannot claim review receipt path that is not absent: %s (%s)\n' \
      "$path" "$review_path_class" >&2
    return 2
  }
  # The wrapper's OWN pid, not `$$`: every helper is called from a function, so
  # `$$` would be the shell that started the wrapper and a subshell's pid would
  # answer for a process that has already gone. BASHPID is the process the
  # receipt's reader will actually ask /proc about.
  # shellcheck disable=SC3028 # BASHPID is bash's own, and this file is bash
  pid=${BASHPID:-$$}
  ticks=$(controller_pid_start_ticks "$pid" 2>/dev/null || printf '%s' '-')
  if printf 'STATE=PENDING\nOWNER_PID=%s\nOWNER_START_TICKS=%s\nWHAT=%s\n' "$pid" "$ticks" "$what" > "$path"; then
    return 0
  else
    local rc=$?
    # Bash reports the concrete redirection error (including its OS reason) on
    # stderr; add the receipt path here as a stable caller-facing diagnostic.
    printf 'cannot write review receipt %s (status %s)\n' "$path" "$rc" >&2
    return "$rc"
  fi
}

# The owner side, AFTER the receipt is written: clear pending. Called on EVERY
# path out of the wrapper, including the success path, so the readers' rule is
# exactly "a receipt exists and no pending receipt exists". The receipt is ONE
# file (`<run>.review`) under a single suffix, because `runs.py`'s record scanner
# keys each run name on a set EXTENSIONS and a second suffix would split a
# review across two names. AGC-38 keeps that short receipt spelling by moving the
# bulky material directory to `<run>.review-d/`; the scanner skips directories.
# A pi-impl child may ignore the receipt and material that its review wrapper
# created for THIS launch only when the receipt names its exact live parent, the
# parent's /proc command line identifies this controller's review wrapper, and
# that wrapper's third positional argument matches this receipt's run name. The
# wrapper identity and run name are derived from kernel argv plus the path; no
# caller-writable receipt field or environment flag can establish ownership.
review_receipt_owned_by_parent() {
  local path=$1 parent_pid=${PPID:-} owner_pid='' owner_ticks='' state='' token live_ticks
  local wrapper_script='' expected_wrapper='' run_name='' arg index=2
  # NOT 'positional': that name is a global SCALAR in pi-run-ctl.sh and
  # pi-ctl-send.sh, which source this file. A same-named local ARRAY here made
  # the linter report the positional counter increment in those scripts as an
  # array/scalar type conflict (SC2178/SC2128), failing the registered 'suite'
  # lane shellcheck stage on a run where neither script had changed at all.
  local -a parent_argv=() positional_args=()
  [[ -n $path && $parent_pid =~ ^[0-9]+$ && -f $path && ! -L $path && -r $path ]] || return 1
  while IFS= read -r token; do
    case $token in
      STATE=*) state=${token#STATE=} ;;
      OWNER_PID=*) owner_pid=${token#OWNER_PID=} ;;
      OWNER_START_TICKS=*) owner_ticks=${token#OWNER_START_TICKS=} ;;
    esac
  done < "$path" || return 1
  [[ $state == PENDING && $owner_pid == "$parent_pid" && $owner_ticks =~ ^[0-9]+$ ]] || return 1
  live_ticks=$(controller_pid_start_ticks "$parent_pid" 2>/dev/null) || return 1
  [[ $live_ticks == "$owner_ticks" ]] || return 1

  # Receipt fields are caller-writable, so PID/ticks alone prove only that the
  # caller named its own live parent. The trusted fact is the parent's kernel
  # command line: it must be this controller's review wrapper, and that wrapper
  # must have received this receipt's run name as its third positional argument.
  # The second check prevents another concurrent review wrapper from lending
  # its live identity to a receipt for a different run.
  mapfile -d '' -t parent_argv < "/proc/$parent_pid/cmdline" 2>/dev/null || :
  (( ${#parent_argv[@]} >= 5 )) || return 1
  wrapper_script=${parent_argv[1]}
  case ${wrapper_script##*/} in h-pi-review.sh | pi-review.sh) ;; *) return 1 ;; esac
  expected_wrapper=$(readlink -f -- "$(dirname -- "${BASH_SOURCE[0]}")/h-pi-review.sh" 2>/dev/null) || return 1
  wrapper_script=$(readlink -f -- "$wrapper_script" 2>/dev/null) || return 1
  [[ $wrapper_script == "$expected_wrapper" ]] || return 1

  while (( index < ${#parent_argv[@]} )); do
    arg=${parent_argv[index]}
    case $arg in
      --report | --base | --implementer-run | --account)
        (( index += 2 ))
        ;;
      --report=* | --base=* | --implementer-run=* | --account=*)
        (( index += 1 ))
        ;;
      *) positional_args+=("$arg"); (( index += 1 )) ;;
    esac
  done
  (( ${#positional_args[@]} == 3 )) || return 1
  run_name=${path##*/}
  [[ $run_name == *.review ]] || return 1
  run_name=${run_name%.review}
  [[ ${positional_args[2]} == "$run_name" ]]
}

review_receipt_clear() {
  local path=$1
  [[ -n $path ]] || return 2
  rm -f -- "$path"
}

# The reader side: is this run's review still un-adjudicated? Prints one word,
# always, so a caller never has to guess what "no output" meant:
#   none      no pending receipt: adjudication is over (or none was ever begun)
#   pending   the review owner claimed the name and has not published a verdict
#   orphaned  the owner is gone (a killed wrapper; a death nothing else survives)
# The owner is decided the way every other owner record is decided -- from
# `/proc` and the recorded start ticks, never a bare `kill -0`, so a recycled
# pid cannot answer for this review.
review_receipt_state() {
  local path=$1 pid='' ticks='' line token
  [[ -e $path ]] || { printf 'none\n'; return 0; }
  line=$(head -n 1 "$path" 2>/dev/null) || line=''
  # The first line is the state word; the fields below it are read by key.
  while IFS= read -r token; do
    case $token in
      OWNER_PID=*) pid=${token#OWNER_PID=} ;;
      OWNER_START_TICKS=*) ticks=${token#OWNER_START_TICKS=} ;;
    esac
  done < "$path"
  if [[ $pid =~ ^[0-9]+$ ]]; then
    local live=''
    # The helper prints `-` (not empty) when /proc cannot answer, so `-` is "the
    # owner is not there", never a tick set that happens to differ.
    live=$(controller_pid_start_ticks "$pid" 2>/dev/null || printf '%s' '-')
    if [[ ! $live =~ ^[0-9]+$ ]]; then
      printf 'orphaned\n'
      return 0
    fi
    # A recorded tick set that no longer matches the kernel's is a recycled pid:
    # the review's owner is gone even though the number answers for a stranger.
    if [[ $ticks =~ ^[0-9]+$ && $live != "$ticks" ]]; then
      printf 'orphaned\n'
      return 0
    fi
  fi
  printf 'pending\n'
  return 0
}

controller_host_api_check() {
  # The provider control-panel identity check for ONE host, run through the OPTO-IN switch
  # (CONTROLLER_HOST_API_CHECK_REQUIRED, classified by controller_flag_state). Every caller
  # (`hx.sh`, `host-sat-queue.sh`, `remote-gate.sh`) reads the ONE switch here, so no entry point
  # keeps a private opinion about when the provider API is consulted. Off is the default: the
  # on-host `guard` in the host table proves the host's identity on every remote command, and an
  # answered SSH proves DNS/address and liveness (operator decision 2026-12-10: a provider outage
  # must not block host access).
  local host=$1 state
  state=$(controller_flag_state CONTROLLER_HOST_API_CHECK_REQUIRED) || return 2
  [[ $state == on ]] || return 0
  local -a command=()
  controller_host_argv command "$host" api_check || return 2
  (cd -- "$CONTROLLER_HOME" && "${command[@]}")
}

# --- step 3 of the same design: adjudicate a review that MAY write -----------
#
# `h-pi-review.sh` can be its own wrapper because pi review holds no write tool:
# the tree cannot move, so any change is a defect. `h-codex-review.sh` and
# `h-claude-review.sh` wrap harnesses that DO hold write authority, and the
# operator (2026-12-13) explicitly allows an easy fix under the reviewer's own
# trailer. They were `exec` shims until 2026-12-14: an `exec` cannot run code
# after its child settles, so neither could adjudicate anything at all and a
# tree-modifying or unsettled review read GREEN to every consumer.
#
# This is the ONE implementation both now use. Steps 1-2 built its pieces:
# `record_tree_state` (what moved), `read_run_outcome` (how it settled),
# `reviewer_commits_added` / `reviewer_commits_foreign` (WHO moved it), and
# `review_verdict_line` (where the verdict belongs).
#
# Usage: review_adjudicate <worktree> <marker> <before-head> <before-state-digest>
#                          <route-trailer> <launch-rc>
#   <marker>                the run's `<run>.done`; `marker_before` must be set
#                           by the caller before its launch (the lib contract).
#   <before-head>           HEAD recorded before the launch.
#   <before-state-digest>   a digest of the WHOLE recorded state before the
#                           launch (`review_tree_digest` produces one), so any
#                           leg moving -- not just HEAD -- is seen.
#   <route-trailer>         the reviewer's exact trailer line, from
#                           job-check.sh's one mapping. An EMPTY value means the
#                           caller could not name one: then no change can be
#                           attributed to the reviewer and any change is foreign.
#   <launch-rc>             the child's exit status.
# Exit: 0 clean (settled success, no foreign change); 4 REVIEW-MODIFIED-TREE;
#       2 REVIEW-NO-REPORT; 6 REVIEW-NOT-SETTLED; otherwise the launch status.
#       NO-REPORT is NOT a settled-failure class here (CTL-146): it names an
#       absent --report FILE, and `<run>.last.txt` carries the review text on
#       every launcher path, so the text test below decides. Without that,
#       a review with complete text exited 6 and wrote no verdict at all.
# The verdict is ALSO written beside the marker's `EXIT=` line; a caller that
# only reads the exit status still gets the class printed on stderr.
review_tree_digest() {
  # One value covering every leg `record_tree_state` records, so an adjudicator
  # can compare a whole before/after state instead of re-listing the legs (the
  # list is the recorder's, and a second copy of it is the duplication hazard
  # this file exists to avoid).
  local wt=$1
  record_tree_state "$wt" || return 1
  printf '%s\n%s\n%s\n%s\n%s\n%s\n%s\n' \
    "$TREE_HEAD" "$TREE_SYMHEAD" "$TREE_STATUS" "$TREE_INDEX" \
    "$TREE_EXCLUDE" "$TREE_UNTRACKED" "$TREE_DIFF" | git hash-object --stdin 2>/dev/null
}

review_adjudicate() {
  local wt=$1 marker_file=$2 before_head=$3 before_digest=$4 trailer_line=$5 launch_rc=$6
  local after_digest='' moved=0 foreign='' outcome=''
  [[ -n $wt && -n $marker_file ]] || return 2
  if ! after_digest=$(review_tree_digest "$wt"); then
    # The after-state cannot be read: the guarantee can no longer be certified.
    # That is a modification verdict, never a pass (the same rule h-pi-review.sh
    # applies to its own unreadable after-state).
    review_verdict_line "$marker_file" REVIEW-MODIFIED-TREE
    echo 'REVIEW-MODIFIED-TREE: the reviewed worktree state can no longer be read' >&2
    return 4
  fi
  [[ $after_digest == "$before_digest" ]] || moved=1

  # WHO moved it. A commit under the reviewer's own trailer is an ALLOWED easy
  # fix; anything else is foreign. An empty trailer names no reviewer, so every
  # added commit is foreign -- doubt, never certify.
  if (( moved )); then
    foreign=$(reviewer_commits_added "$wt" "$before_head" 2>/dev/null |
      reviewer_commits_foreign "$wt" "${trailer_line:-no-trailer-exists}" 2>/dev/null || true)
    # A tree that moved with NO new commits and no trailer is a working-tree
    # edit, which no trailer can authorise.
    [[ -n $foreign ]] || foreign=''
    # ONE place decides the tree verdict. An earlier draft had three branches
    # that each wrote REVIEW-MODIFIED-TREE and returned 4 with a different
    # message; a mutant of any one of them SURVIVED because the others caught
    # the same case (an equivalence survivor, CTL-126). Collapsing them means a
    # mutant of this single decision is a real failure.
    added=$(git -C "$wt" --no-optional-locks rev-list "$before_head..HEAD" 2>/dev/null)
    if [[ -z $foreign ]] && [[ -n $trailer_line ]] && [[ -n $added ]]; then
      : # every added commit carries the reviewer's own trailer: an ALLOWED fix
    else
      local reason='the review changed the worktree without committing it under its own trailer'
      if [[ -n $foreign ]]; then
        reason="the review changed the tree with a commit that is not its own: $foreign"
      elif [[ -z $trailer_line ]]; then
        reason='the review changed the tree and no reviewer trailer was named, so no change can be its own'
      fi
      review_verdict_line "$marker_file" REVIEW-MODIFIED-TREE || true
      printf 'REVIEW-MODIFIED-TREE: %s\n' "$reason" >&2
      return 4
    fi
    review_verdict_line "$marker_file" REVIEW-FIXED-TREE || true
    echo "REVIEW-FIXED-TREE: the review changed the tree only under its own trailer${trailer_line:+ ($trailer_line)}" >&2
  fi

  # HOW it settled. A settled success class with review text is the only clean
  # path; everything else earns a verdict so no reader sees the run as green.
  read_run_outcome || outcome=''
  outcome=${run_outcome:-}
  if (( launch_rc != 0 )); then
    echo "the review ended with launch exit $launch_rc (class ${outcome:-unknown})" >&2
    return "$launch_rc"
  fi
  # The SETTLED-SUCCESS classes are each harness's own vocabulary, and they
  # differ: pi and Claude write SUCCESS / UNCOMMITTED, while codex-impl.sh writes
  # CODE-EXIT for ANY exit-0 run that left no --report (a review is not given one,
  # because the reviewer writes its own text). So the test is not a hardcoded
  # whitelist -- it is "the child exited 0 AND settled in a class that is not a
  # known failure" -- which is both harness-agnostic and strictly narrower than
  # the launch status alone.
  #
  # CTL-146: `NO-REPORT` is NOT in that list, deliberately. Its name states a
  # fact about the --report FILE -- codex-impl.sh mints it when a `--report` path
  # was given and the child wrote nothing there -- while `codex_extract_last_text`
  # writes the child's last `agent_message` to `<run>.last.txt` on EVERY launch
  # path. A consumer reads the class as a verdict on the WORK, so keeping it here
  # made a review with complete text on disk exit 6 REVIEW-NOT-SETTLED, which is
  # a false failure AND (measured 2026-12-23) left no verdict in the marker at
  # all. The text is the report: the --report-file question is settled AFTER it,
  # by the caller that owns that path (pi-review.sh) or by a reader of the class.
  case $outcome in
    CONTEXT-FULL | TOOL-CALL-NO-TEXT | INCOMPLETE | ERROR | \
    USAGE-LIMIT | EMPTY-COMPLETION | EMPTY-COMPLETION-RETRIES-EXHAUSTED | \
    USAGE-LIMIT-RETRIES-EXHAUSTED | CONTEXT-BLOCKED | HUNG-TOOL)
      review_verdict_line "$marker_file" REVIEW-NOT-SETTLED || true
      echo "REVIEW-NOT-SETTLED: the review settled in class $outcome, which is a failure class, not a success" >&2
      return 6
      ;;
    *)
      if [[ ! -s ${CONTROLLER_RUNS_DIR:-}/$(basename -- "$marker_file" .done).last.txt ]]; then
        # CTL-146: say BOTH facts when they differ, so a reader can tell "the
        # reviewer said nothing" from "the --report file you asked for is
        # absent". The class name alone conflated them, which is the ticket.
        if [[ $outcome == NO-REPORT ]]; then
          # NO-REPORT is about the --report FILE, so there may still be live
          # text elsewhere -- exactly AGC-64's defect, and finalising
          # REVIEW-NO-REPORT would certify a review whose body is on disk. Stop
          # and record it as unsettled with the pointer, never as clean and
          # never as a final "the reviewer said nothing".
          review_verdict_line "$marker_file" REVIEW-NOT-SETTLED || true
          echo 'REVIEW-NOT-SETTLED: the review settled in class NO-REPORT with no text in <run>.last.txt' >&2
          echo '  NO-REPORT names an absent --report FILE, not an absent review: check <run>.prime.md and the worktree'"'"'s own commits before concluding anything (AGC-64)' >&2
          return 6
        fi
        review_verdict_line "$marker_file" REVIEW-NO-REPORT || true
        echo "REVIEW-NO-REPORT: the review settled in class ${outcome:-unknown} with no review text" >&2
        return 2
      fi
      return 0
      ;;
  esac
}

# ---- CTL-238: the limit-aware route picker seam for the job/review wrappers --
#
# The picker (`ctl-pick.py`, probe-free: it reads allowances and never generates)
# names the route/model/effort for ONE placement role. These three helpers are the
# single seam the job wrappers call, so the "may the picker run?" rule and the
# receipt format cannot drift between harnesses. The picker is OPTIONAL: a
# refusal, a malformed/absent picker, `CTL_PICK=off`, a resume or a caller-named
# route key always leaves the wrapper's configured static default in place.
controller_pick_query() {
  # Usage: controller_pick_query <role> <mode> <explicit>
  #   role      the canonical placement role (implementer|reviewer|series-reviewer)
  #   mode      the wrapper's launch mode (`new` may pick; any other mode keeps its route)
  #   explicit  1 when the CALLER named a route/model/effort/account key, else 0
  # Prints the picker's JSON object on stdout and returns 0 when it answered;
  # returns 1 when the static default stays (silent for a deliberate skip:
  # CTL_PICK=off, a resume, a caller-explicit value; ONE explanation line on
  # stderr when the picker was consulted and refused); returns 2 for a malformed
  # CTL_PICK (the caller refuses the launch).
  local role=$1 mode=$2 explicit=$3
  local lib_dir pick_enabled pick_out pick_err pick_why
  lib_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
  pick_enabled=${CTL_PICK:?CTL_PICK is not configured (see .env.controller)}
  case $pick_enabled in
    on|off) ;;
    *) printf 'ERROR: CTL_PICK=%s; use on or off\n' "$pick_enabled" >&2; return 2 ;;
  esac
  if [[ $pick_enabled == off || $mode != new || $explicit == 1 ]]; then
    return 1
  fi
  pick_err=''
  pick_err=$(mktemp "${TMPDIR:-/tmp}/ctl-pick-stderr.XXXXXX") || pick_err=''
  pick_out=''
  if [[ -n $pick_err ]] && pick_out=$(python3 "$lib_dir/ctl-pick.py" --role "$role" --json 2>"$pick_err") && [[ -n $pick_out ]]; then
    rm -f -- "$pick_err"
    printf '%s\n' "$pick_out"
    return 0
  fi
  pick_why=''
  if [[ -n $pick_err && -r $pick_err ]]; then pick_why=$(<"$pick_err"); fi
  [[ -n $pick_err ]] && rm -f -- "$pick_err"
  pick_why=${pick_why//$'\n'/ }
  pick_why=${pick_why:0:400}
  # A picker failure is never a launch failure: the static default stays.
  printf 'ctl-pick: the picker refused for role %s (%s); keeping the configured static default\n' \
    "$role" "${pick_why:-not executable or empty answer}" >&2
  return 1
}

controller_pick_field() {
  # Usage: controller_pick_field <json> <key> -- one field of the picker's JSON object.
  python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get(sys.argv[2], ""))' "$1" "$2" 2>/dev/null
}

controller_pick_receipt() {
  # Usage: controller_pick_receipt <json> -- the canonical `receipt: pick ...` line.
  python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print("receipt: pick role={} route={} account={} model={} effort={} source={} reason={}".format(d.get("role",""),d.get("route",""),d.get("account",""),d.get("model",""),d.get("effort",""),d.get("source",""),d.get("reason") or "none"))' "$1" 2>/dev/null
}
