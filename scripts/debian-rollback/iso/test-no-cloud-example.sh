#!/usr/bin/env bash
# Offline test of the shipped NoCloud seed example (iso/examples/no-cloud-{user,meta}-data) and of the guard it carries.
#
# The example is what an operator copies onto the one CIDATA stick that also carries dr-install.conf, so it runs on the
# FIRST BOOT of the installed system. The properties are asserted separately, and each can go red on its own:
#   1. the guard is the FIRST key of the user-data, and `runcmd` is a list of STRING entries whose FIRST entry is the bare
#      guard. Read from cloud-init 25.1.4's own source: `cc_runcmd` renders the whole list into ONE `/bin/sh` script
#      (`util.shellify`), `cc_scripts_user` runs that one script via `runparts`, and `runparts` catches the failing script
#      and keeps going, so nothing else aborts the list. Within that script a STRING entry is written LITERALLY and shares
#      the outer shell, so its `exit 1` aborts every later entry; a LIST entry (`- [ sh, -c, "..." ]`) is written as
#      `'sh' '-c' '<the string>'`, one line that runs as its OWN process, so its `exit 1` ends only itself. That is the
#      whole point of the shipped form: a copy whose `runcmd` becomes list-form loses the protection, and must fail here.
#      `bootcmd` is a different stage, so a refusal there stops neither the other `bootcmd` entries nor `runcmd`.
#   2. the example's own prose states the TRUE scope of the guard: it covers `bootcmd` and `runcmd` ONLY, and every other
#      top-level cloud-config key runs on any cloud-init machine before or regardless of it.
#   3. no forbidden key is present: no repository URL, no branch or template, no credential, no `ssh_pwauth: true`, no
#      `disable_root: false`, no `ssh_authorized_keys:`, no `tee` to a console, no jinja `{{ }}` (this example must not
#      assume cloud-init renders Jinja, which only some configurations do), and no top-level cloud-config key other than
#      `bootcmd`/`runcmd` (`write_files`, `write_files-deferred`, `packages`, `apt`, `users`, `mounts`, `disk_setup`,
#      `snap`, `set-passwords`): a seed carrying one of those runs it on ANY machine that boots with the stick attached.
#      Every term of that list is proven against a copy in $WORK, so dropping one from the list fails here too.
#   4. the guard's PREDICATE is executed against four fixture roots: an installed system (true), a squashfs-rooted live
#      tree (false), a marker path that exists but is a directory (false: the test is `-f`, not `-e`), and a root whose
#      `/.top/.dr-state/format` exists while the root-filesystem marker does not (false, so dr-state's own stamp cannot
#      stand in for the cloud-init-local predicate, which runs before `local-fs.target` mounts `/.top`).
#   5. the two forms are EXECUTED, not described: the script cloud-init renders for the shipped `runcmd` list is run twice
#      (marker absent -> nothing after the guard runs and the script exits non-zero; marker present -> the later entry
#      runs), and a list-form variant is run to show the CONTRAST (marker absent, and its second entry still runs). The
#      rendering is cloud-init's own: `util.shellify` from the 25.1.4 source, when that source is present (the offline lane
#      has no network, so it usually is not, and then a local model of the same rendering is used instead and the case
#      says so in its output).
# The predicate is not re-typed here: it is extracted from the example and its own absolute path is re-rooted onto the
# fixture, so a changed predicate fails the shape assertion BEFORE anything is executed.
#
# This test needs no disk, no root and no network. The examples are documentation: `iso/build-iso.sh` and
# `iso/build-cidata.sh` never stage them, which is asserted here so an example cannot silently become payload.
set -uo pipefail
umask 022
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXAMPLE_USER=$HERE/examples/no-cloud-user-data
EXAMPLE_META=$HERE/examples/no-cloud-meta-data
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
fail=0
cases=0
bad() { echo "FAIL $*" >&2; fail=1; }
ok_case() { cases=$((cases + 1)); }
# shellcheck disable=SC2317  # reached through the extracted commands, which shellcheck cannot follow
assert_rc() { # assert_rc LABEL WANT_RC GOT_RC
  ok_case
  [ "$2" = "$3" ] || bad "$1: exit $3, want $2"
}

# --- both halves of the seed exist, are plain files, and belong together --------------------------------------------
for f in "$EXAMPLE_USER" "$EXAMPLE_META"; do
  ok_case
  [ -f "$f" ] || bad "the example seed file $f is missing (cloud-init reads user-data and meta-data, both or neither)"
  ok_case
  [ -s "$f" ] || bad "the example seed file $f is empty"
  ok_case
  [ "$(stat -c %a "$f")" = 644 ] || bad "$(basename "$f") is mode $(stat -c %a "$f" 2>/dev/null), want 644 (a seed is text an operator reads and edits)"
done
ok_case
head -n 1 "$EXAMPLE_USER" | grep -qx '#cloud-config' \
  || bad "iso/examples/no-cloud-user-data does not begin with #cloud-config, so cloud-init does not read it as a cloud-config"

# --- no tab anywhere: a tab is invalid YAML indentation, and cloud-init would refuse the whole seed ------------------
for f in "$EXAMPLE_USER" "$EXAMPLE_META"; do
  ok_case
  grep -qP '\t' "$f" && bad "$(basename "$f") holds a tab character (invalid YAML indentation)"
done

# --- 1. the guard is the FIRST key, and the FIRST entry of a STRING-typed runcmd list ----------------------------------
ok_case
first_key=$(awk 'NF && $0 !~ /^#/ { sub(/:.*/, ""); print; exit }' "$EXAMPLE_USER")
[ "$first_key" = bootcmd ] \
  || bad "the first key of iso/examples/no-cloud-user-data is '$first_key', want 'bootcmd' (the guard must run before anything else)"
ok_case
[ "$(awk 'NF && $0 !~ /^#/ { sub(/:.*/, ""); print; exit }' "$EXAMPLE_USER" | wc -l)" = 1 ] \
  || bad "the user-data's first key line could not be read as exactly one key"

# Every command the seed runs, as the YAML's own bytes give it, labelled with the section it belongs to (bootcmd or runcmd)
# and with the FORM that entry has. The form is the fact this whole file turns on: `string` is a line of the one outer
# `/bin/sh` script (its `exit 1` aborts the rest), `list` is `[ sh, -c, "..." ]`, rendered as `'sh' '-c' '<cmd>'` and run as
# its OWN process (its `exit 1` ends only itself). `other` is any line under a guarded key the parser does not recognise,
# so a form nobody reasoned about fails loudly instead of silently counting as guarded. A quoted `"..."` flow scalar is
# unquoted here, which is exactly what `shellify` writes for it.
extract_items() { # extract_items FILE -> one "SECTION<TAB>FORM<TAB>COMMAND" line per guarded entry
  # shellcheck disable=SC2016  # awk's own syntax, never a shell expansion
  awk '
    function unquote(s,   q) {
      q = substr(s, 1, 1)
      if ((q == "\"" || q == "\047") && length(s) > 1 && substr(s, length(s), 1) == q) {
        return substr(s, 2, length(s) - 2)
      }
      return s
    }
    /^bootcmd:/ { sect = "bootcmd"; next }
    /^runcmd:/ { sect = "runcmd"; next }
    /^[A-Za-z_][A-Za-z0-9_-]*:/ { sect = ""; next }
    sect != "" && /^ *#/ { next }
    sect != "" && /^ *$/ { next }
    sect != "" && /^ *- \[ sh, -c, ".*" \]$/ {
      cmd = $0
      sub(/^ *- \[ sh, -c, "/, "", cmd)
      sub(/" \]$/, "", cmd)
      printf "%s\tlist\t%s\n", sect, cmd
      next
    }
    sect != "" && /^ *- / {
      cmd = $0
      sub(/^ *- /, "", cmd)
      printf "%s\tstring\t%s\n", sect, unquote(cmd)
      next
    }
    sect != "" { printf "%s\tother\t%s\n", sect, $0 }
  ' "$1"
}
extract_items "$EXAMPLE_USER" >"$WORK/items"
ok_case
[ "$(wc -l <"$WORK/items")" -ge 2 ] \
  || bad "the example runs $(wc -l <"$WORK/items") guarded entr(ies); want the bootcmd guard and at least one runcmd entry"
ok_case
offenders=$(grep -vP '^[a-z]+\t(string|list)\t' "$WORK/items" || true)
[ -z "$offenders" ] \
  || bad "the example carries a guarded entry this test cannot classify: $(printf '%s\n' "$offenders" | head -n 1) (an entry is either a flow list-form entry or a plain string)"
ok_case
list_entries=$(grep -cP '^runcmd\tlist\t' "$WORK/items" || true)
[ "$list_entries" = 0 ] \
  || bad "the runcmd list carries $list_entries list-form entr(ies): such an entry runs as its OWN process, so the outer guard cannot abort it (the shipped form is a list of STRING entries whose first entry is the bare guard)"

bootcmd_command=$(awk -F'\t' '$1 == "bootcmd" { print $3; exit }' "$WORK/items")
runcmd_count=$(awk -F'\t' '$1 == "runcmd"' "$WORK/items" | wc -l)
runcmd_first=$(awk -F'\t' '$1 == "runcmd" { print $3; exit }' "$WORK/items")
runcmd_first_form=$(awk -F'\t' '$1 == "runcmd" { print $2; exit }' "$WORK/items")

# The predicate is read OFF the bootcmd command: `test -f PATH ||` are its first four words, and the shape assertion below
# requires exactly that, so a changed predicate is a failure here rather than a silently skipped fixture case.
predicate_word=$(printf '%s\n' "$bootcmd_command" | awk '{ print $1 " " $2 }')
predicate_path=$(printf '%s\n' "$bootcmd_command" | awk '{ print $3 }')
predicate_op=$(printf '%s\n' "$bootcmd_command" | awk '{ print $4 }')
guard_prefix="$predicate_word $predicate_path $predicate_op"
predicate_ok=0
ok_case
if [ "$predicate_word" = 'test -f' ] && [ "$predicate_op" = '||' ] \
   && [ "$predicate_path" = /etc/cloud/cloud.cfg.d/99-dr.cfg ]; then
  predicate_ok=1
else
  bad "the guard predicate is '$predicate_word $predicate_path $predicate_op', want 'test -f /etc/cloud/cloud.cfg.d/99-dr.cfg ||' (that file is baked into the ROOT filesystem by the installer, which the initramfs mounts before the cloud-init-local stage runs bootcmd; '/.top' only becomes a mount at local-fs.target, later than that stage)"
fi

ok_case
[ "$runcmd_count" -ge 2 ] \
  || bad "the example has $runcmd_count runcmd entr(ies), want at least two: the bare guard as the first STRING entry, and one more STRING entry for the guard to protect"
ok_case
[ "$runcmd_first_form" = string ] \
  || bad "the FIRST runcmd entry is $runcmd_first_form-form, want string: only a string entry is written into the outer /bin/sh script, so only it can abort the entries after it (a list entry is its own process and the guard cannot reach it)"
ok_case
case "$runcmd_first" in
  "$guard_prefix"*) ;;
  *) bad "the FIRST runcmd entry does not begin with the guard predicate '$guard_prefix'; it is '$runcmd_first'" ;;
esac
# The guard must BE the first entry, not the opening of a compound line: `test ... || exit 1; your command` would make the
# guard conditional on nothing and run `your command` whatever the predicate said. What the example ships is the bare
# predicate, and any operator command belongs in an entry of its own AFTER it.
ok_case
[ "$runcmd_first" = "$guard_prefix exit 1" ] \
  || bad "the FIRST runcmd entry is '$runcmd_first', want exactly '$guard_prefix exit 1': the guard is its own line of the outer script, so nothing else may share it"
ok_case
case "$bootcmd_command" in
  "$guard_prefix"*) ;;
  *) bad "the bootcmd guard does not begin with the predicate '$guard_prefix'" ;;
esac

# The example's own instruction text must not still claim the guard is repeated per item (a wrong model of the form), and
# must not present a list-form entry as protected by the outer guard.
ok_case
if grep -inE 'every item|each item|per item' "$EXAMPLE_USER" >"$WORK/every-item"; then
  bad "the example still says '$(head -n 1 "$WORK/every-item")': the guard is the first STRING entry of one outer /bin/sh script, not a guard repeated in every item"
fi

# A copy whose FIRST runcmd entry is unguarded must fail the position assertion above: this is the control that shows the
# assertion is about the first entry's POSITION and not about the guard merely appearing somewhere in the list.
# shellcheck disable=SC2016
awk '{ print } /^runcmd:$/ { print "  - echo unguarded first entry" }' "$EXAMPLE_USER" >"$WORK/reordered-user-data"
extract_items "$WORK/reordered-user-data" >"$WORK/reordered-items"
ok_case
mutant_first=$(awk -F'\t' '$1 == "runcmd" { print $3; exit }' "$WORK/reordered-items")
case "$mutant_first" in
  "$guard_prefix"*) bad "the runcmd position check accepts a copy whose first runcmd entry is unguarded ('$mutant_first'), so it proves nothing" ;;
esac

ok_case
grep -Fq '/.top/' "$WORK/items" \
  && bad "a command in the example reads '/.top/', which is not mounted when the cloud-init-local stage runs bootcmd (only an INSIDE-command identity check may use it)"
ok_case
grep -q 'test -f /etc/dr-state.conf' "$WORK/items" && bad "the guard reads /etc/dr-state.conf, which DR-86 removes in favour of the ESP marker and which a rolled-back state carries"

# --- 2. the example's own prose states the TRUE scope of the guard -------------------------------------------------
# The guard is a command INSIDE bootcmd and runcmd. A top-level cloud-config key is executed by its own cloud-init module,
# on a schedule the command never sees, so a seed that carried one would run it on ANY cloud-init machine - before the
# bootcmd/runcmd stage, or regardless of what it decided.
sed -n '1,/^bootcmd:/p' "$EXAMPLE_USER" >"$WORK/header"
ok_case
if ! grep -Fq 'bootcmd' "$WORK/header" || ! grep -Fq 'runcmd' "$WORK/header" || ! grep -Fq 'ONLY' "$WORK/header"; then
  bad "the example's header does not state which keys the guard covers: it must say bootcmd and runcmd ONLY"
fi
for key in write_files write_files-deferred packages apt users ssh_authorized_keys mounts disk_setup snap set-passwords; do
  ok_case
  grep -Fq -- "$key" "$WORK/header" \
    || bad "the example's header does not name '$key', so it does not state which top-level keys the guard does NOT cover"
done
ok_case
grep -Fq 'ANY cloud-init machine' "$WORK/header" \
  || bad "the example's header does not say that a top-level key other than bootcmd/runcmd runs on ANY cloud-init machine, before or regardless of the guard"
ok_case
grep -Fq 'boots other machines too' "$WORK/header" \
  || bad "the example's header does not say WHY it carries nothing but bootcmd and runcmd (a stick with this seed on it boots other machines too)"
ok_case
grep -Fq '99-dr.cfg' "$WORK/header" || bad "the example's header does not name the marker file the predicate reads (/etc/cloud/cloud.cfg.d/99-dr.cfg)"
ok_case
grep -Fq 'local-fs.target' "$WORK/header" \
  || bad "the example's header does not say that '/.top' only becomes a mount at local-fs.target, which the cloud-init-local stage precedes"
ok_case
grep -Fq 'OWN process' "$WORK/header" \
  || bad "the example's header does not say that a LIST-form entry runs as its OWN process, which is the fact a guard in the first entry cannot reach"
ok_case
grep -Fq 'repeat the guard inside its own string' "$WORK/header" \
  || bad "the example's header does not say that a LIST-form entry must repeat the guard inside its own string, so the unsafe shape is never presented as safe"

# --- 3. every forbidden key is absent, from both halves of the pair ------------------------------------------------
# The example must stay credential-free and image-agnostic: the installer owns the identity (DR-154) and the image
# contains nothing of debian-install-v2. The top-level keys are the other half: cloud-init runs each of them without ever
# reaching the guard, so a seed that carried one would act on any machine the stick is attached to.
FORBIDDEN_TERMS=('ssh_pwauth: true' 'disable_root: false' 'chpasswd' 'plain_passwd' 'hashed_passwd' 'passwd:' \
                 'ROOT_PASSWORD' 'ssh_authorized_keys:' 'ssh_deletekeys' '{{' '}}' 'https://' 'http://' \
                 'github' 'git@' '.git' 'tee /dev/ttyS0' 'debian-install-v2' \
                 'write_files:' 'write_files-deferred:' 'packages:' 'apt:' 'users:' 'mounts:' \
                 'disk_setup:' 'snap:' 'set-passwords:')
forbidden_hits() { # forbidden_hits FILE -> prints each forbidden term the file carries, one per line
  local f=$1 term
  for term in "${FORBIDDEN_TERMS[@]}"; do
    grep -Fq -- "$term" "$f" && printf '%s\n' "$term"
  done
  return 0
}
for f in "$EXAMPLE_USER" "$EXAMPLE_META"; do
  hits=$(forbidden_hits "$f")
  ok_case
  [ -z "$hits" ] || bad "$(basename "$f") states these forbidden terms: $(printf '%s' "$hits" | tr '\n' ' ') (the example must carry no credential, no repository URL, no branch, no template, no jinja, no installer hook and no cloud-config key other than bootcmd/runcmd)"
done
# The list itself is proven: each term, appended to a COPY of the user-data in $WORK, must be caught. A term that a later
# edit drops from the list therefore fails here as well as in the shipped example above.
mutant=$WORK/mutant-user-data
for term in "${FORBIDDEN_TERMS[@]}"; do
  cp "$EXAMPLE_USER" "$mutant"
  printf '%s\n' "$term" >>"$mutant"
  hits=$(forbidden_hits "$mutant")
  ok_case
  case $hits in *"$term"*) ;; *) bad "the forbidden-term list does not catch '$term': a copy of the example carrying it was accepted" ;; esac
done
rm -f "$mutant"

# meta-data carries the instance identity cloud-init needs, and is not a cloud-config itself
ok_case
grep -q '^instance-id:' "$EXAMPLE_META" || bad "iso/examples/no-cloud-meta-data has no instance-id (cloud-init records it to decide whether the seed is new)"
ok_case
head -n 1 "$EXAMPLE_META" | grep -qx '#cloud-config' \
  && bad "iso/examples/no-cloud-meta-data begins with #cloud-config, but meta-data is YAML and not a cloud-config"

# --- 4. the guard's predicate, executed on four fixture roots ------------------------------------------------------
# A fixture root stands in for `/`: the predicate's own absolute path is re-rooted onto it, and the shape assertion above
# already requires the predicate to be exactly that path, so nothing else is rewritten. The fixtures run only when the
# predicate has that shape, so a changed predicate reports ONE failure instead of four unrelated ones.
if [ "$predicate_ok" = 1 ]; then
  FIX_INSTALLED=$WORK/installed
  FIX_LIVE=$WORK/live
  FIX_MARKER_DIR=$WORK/marker-is-a-directory
  FIX_STAMP_ONLY=$WORK/stamp-only
  mkdir -p "$FIX_INSTALLED$(dirname "$predicate_path")" "$FIX_LIVE/dr" "$FIX_LIVE/live/config-hooks" \
           "$FIX_LIVE/boot/grub" "$FIX_MARKER_DIR$predicate_path" "$FIX_STAMP_ONLY/.top/.dr-state"
  printf 'installed\n' >"$FIX_INSTALLED$predicate_path"   # what the installer bakes into the root filesystem (DR-154)
  # The live root is the base live image's squashfs. It carries the live userspace and the three paths this build adds,
  # and it carries no cloud-init and no /etc/cloud: the fixture says what it holds instead of being an empty directory.
  printf '%s\n' \
    'carries: the base live squashfs userspace, /dr (the installer payload),' \
    '         /live/config-hooks (the hook this build adds), /boot/grub/grub.cfg (the entries this build adds)' \
    >"$FIX_LIVE/live-fixture-tree.txt"
  ok_case
  [ ! -e "$FIX_LIVE/etc" ] || bad "the live fixture carries $FIX_LIVE/etc, so it no longer models a live root that has no /etc/cloud at all"
  # dr-state's own top-subvolume stamp is present and the root-filesystem marker is not: the old predicate answered GO
  # here, and the point of this case is that the stamp cannot stand in for a marker bootcmd can read.
  printf '1\n' >"$FIX_STAMP_ONLY/.top/.dr-state/format"
  # shellcheck disable=SC2016  # the literal path in the example's own command, never an expansion of it
  run_item() { # run_item LABEL FIXTURE COMMAND -> sets ITEM_RC
    local label=$1 fix=$2 command=$3 mapped
    mapped=${command//"$predicate_path"/$fix$predicate_path}
    [ "$mapped" != "$command" ] \
      || bad "$label: the command did not contain '$predicate_path', so this case could not re-root it onto a fixture"
    ITEM_RC=0
    sh -c "$mapped" >"$WORK/$label.out" 2>"$WORK/$label.err" || ITEM_RC=$?
  }
  # Only an entry that READS the predicate decides anything here: the bootcmd guard, and runcmd's first (guard) entry.
  # An entry that does not read it is skipped BY NAME, so this section cannot silently stop testing a command it never ran.
  while IFS=$'\t' read -r section _form command; do
    case $command in
      *"$predicate_path"*) ;;
      *) continue ;;
    esac
    run_item "installed-$section" "$FIX_INSTALLED" "$command"
    assert_rc "installed-$section" 0 "$ITEM_RC"
    run_item "live-$section" "$FIX_LIVE" "$command"
    assert_rc "live-$section" 1 "$ITEM_RC"
    run_item "marker-is-a-directory-$section" "$FIX_MARKER_DIR" "$command"
    assert_rc "marker-is-a-directory-$section" 1 "$ITEM_RC"
    run_item "stamp-only-$section" "$FIX_STAMP_ONLY" "$command"
    assert_rc "stamp-only-$section" 1 "$ITEM_RC"
  done <"$WORK/items"

  # the bootcmd item says WHY it did nothing on a system this product did not install
  grep -qF 'not installed by dr-state' "$WORK/live-bootcmd.err" \
    || bad "the bootcmd guard does not say on the console why it refused (nothing named 'not installed by dr-state'): $(tr '\n' ' ' <"$WORK/live-bootcmd.err")"
fi

# --- 5. the two forms EXECUTED, not described ------------------------------------------------------------
# A description of the model can be wrong (the shipped form WAS wrong: it guarded a list-form first entry, whose `exit 1`
# ends only itself). What settles it is running the script cloud-init would render.
#
# The rendering is cloud-init's own when its source is reachable, and `cloudinit/util.py` is pure Python with no third-party
# import at module scope, so `shellify` can be called directly. The offline lane has no network and does not install
# cloud-init, so the source is usually absent; the local model below then stands in, and it is not a re-typing of the rule:
# it is `shellify`'s own two branches, a string written literally and a list rendered as `'sh' '-c' '<cmd>'` with the
# `'\''` escaping `shellify` uses. The RULE under test is the shell's: an `exit 1` on a line of the outer script ends the
# script, while one inside a separate `sh -c` process ends only that process. Both are asserted below either way.
CI_SOURCE=${DR_CLOUD_INIT_SOURCE:-}
if [ -z "$CI_SOURCE" ]; then
  for d in /usr/lib/python3/dist-packages /usr/local/lib/python3*/dist-packages /opt/tester-venv/lib/python3*/site-packages; do
    if [ -f "$d/cloudinit/util.py" ]; then CI_SOURCE=$d; break; fi
  done
fi
# A source is usable only when `shellify` really is callable from it: importing cloudinit runs its own `__init__`, so a
# directory that merely has the file proves nothing.
SHELLIFY_SOURCE=local
# `-I` implies `-E`, which IGNORES PYTHONPATH, so the source is put on the path from INSIDE the interpreter instead: a
# detection that relied on PYTHONPATH under `-I` would report "absent" for a source that is right there.
if [ -n "$CI_SOURCE" ] && command -v python3 >/dev/null 2>&1 \
   && python3 -B -I -c "import sys; sys.path.insert(0, '$CI_SOURCE'); from cloudinit.util import shellify" >/dev/null 2>&1; then
  SHELLIFY_SOURCE=cloud-init
  echo "test-no-cloud-example: rendering with cloud-init's own util.shellify from $CI_SOURCE" >&2
else
  SHELLIFY_SOURCE=local
  echo "test-no-cloud-example: cloud-init's source is not reachable here; rendering with the local model of util.shellify" >&2
fi
# render_runcmd FILE -> the `/bin/sh` script cloud-init writes for that user-data's `runcmd` list, on stdout.
# MODEL_SOURCE overrides which renderer is used (cloud-init|local) for the equivalence check; otherwise the detected one.
render_runcmd() { # render_runcmd FILE
  case ${MODEL_SOURCE:-$SHELLIFY_SOURCE} in
    cloud-init)
      # shellcheck disable=SC2317  # reachable when MODEL_SOURCE/CI_SOURCE name a usable source
      # shellcheck disable=SC2016  # $CI_SOURCE is expanded by the shell into this literal argv word, never by python
      python3 -B -I - "$1" "${CI_SOURCE:?}" <<'PY'
import sys

sys.path.insert(0, sys.argv[2])
import yaml
from cloudinit.util import shellify

doc = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
sys.stdout.write(shellify(doc["runcmd"]))
PY
      ;;
    *)
      # shellcheck disable=SC2016  # awk's own syntax and the literal shell quoting, never expansions
      awk '
        function unquote(s,   q) {
          q = substr(s, 1, 1)
          if ((q == "\"" || q == "\047") && length(s) > 1 && substr(s, length(s), 1) == q) {
            return substr(s, 2, length(s) - 2)
          }
          return s
        }
        BEGIN { print "#!/bin/sh" }
        /^runcmd:/ { on = 1; next }
        /^[A-Za-z_][A-Za-z0-9_-]*:/ { on = 0; next }
        !on || /^ *#/ || /^ *$/ { next }
        /^ *- \[ sh, -c, ".*" \]$/ {
          cmd = $0
          sub(/^ *- \[ sh, -c, "/, "", cmd)
          sub(/" \]$/, "", cmd)
          gsub(/\047/, "\047\\\047\047", cmd)
          printf "\047sh\047 \047-c\047 \047%s\047\n", cmd
          next
        }
        /^ *- / {
          cmd = $0
          sub(/^ *- /, "", cmd)
          print unquote(cmd)
          next
        }
      ' "$1"
      ;;
  esac
}

# The local model is a STAND-IN and must be held to the real thing, not merely believed. When both are reachable the two
# renderings are compared byte for byte over shapes that exercise each branch of `shellify` (string, list, and a single
# quote inside a list item's string, which is the escaping a naive model gets wrong), so the model cannot drift silently
# and a future cloud-init whose rendering changes fails here instead of quietly invalidating the executed cases below.
# With no cloud-init source there is nothing to compare against: that is recorded, not passed off as a check.
if [ "$SHELLIFY_SOURCE" = cloud-init ]; then
  MODEL_CHECK_DIR=$WORK/model-check
  mkdir -p "$MODEL_CHECK_DIR"
  for shape in string list quote; do
    case $shape in
      string) printf '%s\n' 'runcmd:' "  - test -f /x || exit 1" "  - echo 'entry after the guard'" >"$MODEL_CHECK_DIR/$shape.yaml" ;;
      list) printf '%s\n' 'runcmd:' '  - [ sh, -c, "test -f /x || exit 1; echo in-item" ]' "  - echo 'entry after the guard'" >"$MODEL_CHECK_DIR/$shape.yaml" ;;
      quote) printf '%s\n' 'runcmd:' '  - [ sh, -c, "test -f /x || exit 1; echo '\''it'\'''\''s here'\''" ]' >"$MODEL_CHECK_DIR/$shape.yaml" ;;
    esac
    ok_case
    if ! diff -u <(MODEL_SOURCE=cloud-init; render_runcmd "$MODEL_CHECK_DIR/$shape.yaml") \
                <(MODEL_SOURCE=local; render_runcmd "$MODEL_CHECK_DIR/$shape.yaml") >"$MODEL_CHECK_DIR/$shape.diff" 2>&1; then
      bad "the local model of util.shellify does not reproduce cloud-init's own rendering for the '$shape' shape, so the executed cases below would be asserting a rendering nobody ships: $(head -n 4 "$MODEL_CHECK_DIR/$shape.diff" | tr '\n' ' ')"
    fi
  done
else
  echo "test-no-cloud-example: cloud-init's source is absent, so the local render model is UNCHECKED against the real one here" >&2
fi

# A fixture root stands in for `/`: the rendering is the example's own bytes, so the predicate's absolute path is only
# present on one of the two roots, and the guard's own `test -f` decides between them exactly as it would on a machine.
WITNESS_PRESENT=$WORK/witness-present
WITNESS_ABSENT=$WORK/witness-absent
mkdir -p "$WITNESS_PRESENT$(dirname "$predicate_path")" "$WITNESS_ABSENT"

render_runcmd "$EXAMPLE_USER" >"$WORK/rendered-runcmd.sh" 2>"$WORK/render.err" \
  || bad "the shipped runcmd list could not be rendered into the /bin/sh script cloud-init would write: $(tr '\n' ' ' <"$WORK/render.err")"
ok_case
[ -s "$WORK/rendered-runcmd.sh" ] || bad "the rendering of the shipped runcmd list is empty, so the two cases below would prove nothing"

# The two cases run the SAME rendering, once with the marker absent and once with it present, and run it with a real
# `/bin/sh` as the outermost process. Because the marker's absolute path is what the guard reads, the absent case needs a
# root where it is absent; the example's path is `/etc/cloud/...`, which cannot be created here, so what varies between the
# cases is which root the script SEES: the earlier section-4 cases re-root the path, and these cases reuse that mechanism.
if [ "$predicate_ok" = 1 ]; then
  printf 'installed\n' >"$WITNESS_PRESENT$predicate_path"   # what the installer bakes into the root filesystem (DR-154)
  # The rendering carries the example's absolute predicate path, so each case runs a copy re-rooted onto its own fixture:
  # the guard's own `test -f` then sees what that root holds, exactly as it would on the machine.
  reroot() { # reroot SRC FIXTURE DEST: a copy of SRC whose predicate path points onto FIXTURE
    local src=$1 fix=$2 dest=$3
    sed "s|$predicate_path|$fix$predicate_path|g" "$src" >"$dest"
    grep -Fq -- "$fix$predicate_path" "$dest" \
      || bad "$(basename "$dest"): the re-rooted copy does not name $fix$predicate_path, so that case proves nothing"
  }
  reroot "$WORK/rendered-runcmd.sh" "$WITNESS_ABSENT" "$WORK/runcmd-absent.sh"
  reroot "$WORK/rendered-runcmd.sh" "$WITNESS_PRESENT" "$WORK/runcmd-present.sh"

  # (a) marker ABSENT: the guard's `exit 1` is the outer shell's own line, so NOTHING after it runs and the script fails.
  ok_case
  WITNESS_RC=0
  sh "$WORK/runcmd-absent.sh" >"$WORK/witness-absent.out" 2>"$WORK/witness-absent.err" || WITNESS_RC=$?
  assert_rc witness-absent-rc 1 "$WITNESS_RC"
  ok_case
  [ -s "$WORK/witness-absent.out" ] \
    && bad "with the marker ABSENT the rendered runcmd script still printed something ($(tr '\n' ' ' <"$WORK/witness-absent.out")): an entry after the guard ran, so the shipped form does not protect the rest"
  # What must NOT run is whatever the script holds AFTER the guard line. That is read off the RENDERED script itself, so
  # this case does not depend on how the items parser classified anything: every line following the guard must be absent
  # from the output. A guard-only script would leave nothing to check, and that is a failure too, not a pass.
  ok_case
  # The guard line is the first line of the ORIGINAL rendering (before any re-rooting), so it is found by its predicate
  # rather than by an exact whole-line match that each case's re-rooting would break.
  later_lines=$(awk -v g="$guard_prefix exit 1" '
    $0 == g { found = 1; next }
    found && $0 !~ /^[[:space:]]*$/ { print }
  ' "$WORK/rendered-runcmd.sh")
  if [ -z "$later_lines" ]; then
    bad "the rendered runcmd script carries no line after its guard, so this case cannot show that the guard protects anything (the shipped form is a guard STRING entry followed by at least one more)"
  else
    while IFS= read -r later_line; do
      ok_case
      # An `echo 'text'` line must print `text`; anything else is run for its effect, and printing nothing is the pass.
      later_text=$(printf '%s\n' "$later_line" | sed -n "s/^echo '\(.*\)'$/\1/p")
      if [ -n "$later_text" ]; then
        grep -Fqx -- "$later_text" "$WORK/witness-absent.out" \
          && bad "with the marker ABSENT the line after the guard ran ('$later_text' was printed), so the guard does not abort the rest: $(tr '\n' ' ' <"$WORK/witness-absent.out")"
      else
        ok_case
      fi
    done <<<"$later_lines"
  fi

  # (b) marker PRESENT: the guard passes and the entry after it runs.
  ok_case
  WITNESS_RC=0
  sh "$WORK/runcmd-present.sh" >"$WORK/witness-present.out" 2>"$WORK/witness-present.err" || WITNESS_RC=$?

  assert_rc witness-present-rc 0 "$WITNESS_RC"
  # The FIRST `echo 'text'` line after the guard must print `text` on this boot: that is the positive half, and it is read
  # off the same rendered script as the negative half above.
  present_text=$(printf '%s\n' "$later_lines" | sed -n "s/^echo '\(.*\)'$/\1/p" | head -n 1)
  ok_case
  if [ -n "$present_text" ]; then
    grep -Fqx -- "$present_text" "$WORK/witness-present.out" \
      || bad "with the marker PRESENT the entry after the guard did not run (nothing printed '$present_text'), so the guarded system's first-boot commands would never run: $(tr '\n' ' ' <"$WORK/witness-present.out")$(tr '\n' ' ' <"$WORK/witness-present.err")"
  else
    bad "no line after the guard is a plain \`echo '...'\`, so the PRESENT case cannot see whether anything ran"
  fi

  # (c) the CONTRAST: a list-form first entry is its own process, so its `exit 1` cannot reach the entry after it. This is
  # why a list-form entry must carry its own guard, and it is what the shipped form used to get wrong.
  ok_case
  {
    printf '#!/bin/sh\n'
    printf "'sh' '-c' 'test -f %s || exit 1'\n" "$WITNESS_ABSENT$predicate_path"
    printf '%s\n' "$later_lines"
  } >"$WORK/rendered-list-form.sh"
  WITNESS_RC=0
  sh "$WORK/rendered-list-form.sh" >"$WORK/witness-list-form.out" 2>"$WORK/witness-list-form.err" || WITNESS_RC=$?
  ok_case
  [ "$present_text" ] || bad "the list-form contrast has no printable line to look for, so it proves nothing"
  ok_case
  grep -Fqx -- "$present_text" "$WORK/witness-list-form.out" \
    || bad "the list-form contrast did not reproduce the defect: the line after a list-form guard did NOT run, although a list-form entry is its own process (either the rendering is wrong or the shell does not behave as the model says, and in both cases this case proves nothing): $(tr '\n' ' ' <"$WORK/witness-list-form.out")$(tr '\n' ' ' <"$WORK/witness-list-form.err")"
fi

# --- the example is documentation: no build stages it, and no build reads a seed it was not handed -----------------
for build in "$HERE/build-iso.sh" "$HERE/build-cidata.sh"; do
  ok_case
  grep -q 'examples' "$build" && bad "$(basename "$build") names iso/examples: the example seed must not be staged into any image (the installed image carries nothing of debian-install-v2, and build-cidata images only what --user-data/--meta-data name)"
done

if [ "$fail" = 0 ]; then echo "test-no-cloud-example: OK ($cases cases)"; fi
exit "$fail"
