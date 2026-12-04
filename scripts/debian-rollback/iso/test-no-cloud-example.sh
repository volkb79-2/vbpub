#!/usr/bin/env bash
# Offline test of the shipped NoCloud seed example (iso/examples/no-cloud-{user,meta}-data) and of the guard it carries.
#
# The example is what an operator copies onto the one CIDATA stick that also carries dr-install.conf, so it runs on the
# FIRST BOOT of the installed system. The properties are asserted separately, and each can go red on its own:
#   1. the guard is the FIRST key of the user-data, and it is the FIRST command of the FIRST `runcmd` item. `bootcmd`
#      and the `runcmd` list are TWO separate shells (two temp files), so a refusal in `bootcmd` does not stop the
#      `runcmd` list; within `runcmd` it is ONE `/bin/sh` script (`cc_runcmd` writes the whole list into one file that
#      `cc_scripts_user` runs), so an `exit 1` in item 1 ends every later item, and item 1 is what protects the rest.
#      A copy whose first `runcmd` item is not guarded must fail here.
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
#      stand in for the bootcmd predicate, which runs before `local-fs.target` mounts `/.top`).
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

# --- 1. the guard is the FIRST key, and the FIRST command of the FIRST runcmd item ------------------------------------
ok_case
first_key=$(awk 'NF && $0 !~ /^#/ { sub(/:.*/, ""); print; exit }' "$EXAMPLE_USER")
[ "$first_key" = bootcmd ] \
  || bad "the first key of iso/examples/no-cloud-user-data is '$first_key', want 'bootcmd' (the guard must run before anything else)"
ok_case
[ "$(awk 'NF && $0 !~ /^#/ { sub(/:.*/, ""); print; exit }' "$EXAMPLE_USER" | wc -l)" = 1 ] \
  || bad "the user-data's first key line could not be read as exactly one key"

# Every command the seed runs, as the YAML's own bytes give it: one flow-sequence item per line, `[ sh, -c, "..." ]`,
# labelled with the section it belongs to (bootcmd or runcmd) so the two shells stay distinguishable.
extract_items() { # extract_items FILE -> one "SECTION<TAB>COMMAND" line per `[ sh, -c, "..." ]` item
  # shellcheck disable=SC2016  # awk's own syntax, never a shell expansion
  awk '
    /^bootcmd:/ { sect = "bootcmd"; next }
    /^runcmd:/ { sect = "runcmd"; next }
    /^[A-Za-z_][A-Za-z0-9_-]*:/ { sect = ""; next }
    sect != "" && /^ *- \[ sh, -c, ".*" \]$/ {
      cmd = $0
      sub(/^ *- \[ sh, -c, "/, "", cmd)
      sub(/" \]$/, "", cmd)
      printf "%s\t%s\n", sect, cmd
    }' "$1"
}
extract_items "$EXAMPLE_USER" >"$WORK/items"
ok_case
[ "$(wc -l <"$WORK/items")" -ge 2 ] \
  || bad "the example runs $(wc -l <"$WORK/items") guarded command(s); want the bootcmd guard and at least one runcmd item"

bootcmd_command=$(awk -F'\t' '$1 == "bootcmd" { print $2; exit }' "$WORK/items")
runcmd_count=$(awk -F'\t' '$1 == "runcmd"' "$WORK/items" | wc -l)
runcmd_first=$(awk -F'\t' '$1 == "runcmd" { print $2; exit }' "$WORK/items")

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
  bad "the guard predicate is '$predicate_word $predicate_path $predicate_op', want 'test -f /etc/cloud/cloud.cfg.d/99-dr.cfg ||' (that file is baked into the ROOT filesystem by the installer, which the initramfs mounts before cloud-init-local runs bootcmd; '/.top' only becomes a mount at local-fs.target, later than bootcmd)"
fi

ok_case
[ "$runcmd_count" -ge 1 ] \
  || bad "the example has $runcmd_count runcmd item(s), want at least one (the guard is the FIRST command of item 1)"
ok_case
case "$runcmd_first" in
  "$guard_prefix"*) ;;
  *) bad "the FIRST runcmd item does not begin with the guard predicate '$guard_prefix' (one /bin/sh script runs the whole runcmd list, so only item 1's refusal protects the later commands); item 1 is '$runcmd_first'" ;;
esac
ok_case
case "$bootcmd_command" in
  "$guard_prefix"*) ;;
  *) bad "the bootcmd guard does not begin with the predicate '$guard_prefix'" ;;
esac

# The example's own instruction text must not still claim the guard is repeated per item: one shell runs the whole list.
ok_case
if grep -inE 'every item|each item|per item' "$EXAMPLE_USER" >"$WORK/every-item"; then
  bad "the example still says '$(head -n 1 "$WORK/every-item")': one /bin/sh script runs the whole runcmd list, so the guard belongs first in item 1, not in every item"
fi

# A copy whose FIRST runcmd item is unguarded must fail the position assertion above: this is the control that shows the
# assertion is about item 1's POSITION and not about the guard merely appearing somewhere in the list.
# shellcheck disable=SC2016
awk '{ print } /^runcmd:$/ { print "  - [ sh, -c, \"echo unguarded first item\" ]" }' "$EXAMPLE_USER" >"$WORK/reordered-user-data"
extract_items "$WORK/reordered-user-data" >"$WORK/reordered-items"
ok_case
mutant_first=$(awk -F'\t' '$1 == "runcmd" { print $2; exit }' "$WORK/reordered-items")
case "$mutant_first" in
  "$guard_prefix"*) bad "the runcmd position check accepts a copy whose first runcmd item is unguarded ('$mutant_first'), so it proves nothing" ;;
esac

ok_case
grep -Fq '/.top/' "$WORK/items" \
  && bad "a command in the example reads '/.top/', which is not mounted when bootcmd runs (only an INSIDE-command identity check may use it)"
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
  || bad "the example's header does not say that '/.top' only becomes a mount at local-fs.target, which bootcmd precedes"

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
  while IFS=$'\t' read -r section command; do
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

# --- the example is documentation: no build stages it, and no build reads a seed it was not handed -----------------
for build in "$HERE/build-iso.sh" "$HERE/build-cidata.sh"; do
  ok_case
  grep -q 'examples' "$build" && bad "$(basename "$build") names iso/examples: the example seed must not be staged into any image (the installed image carries nothing of debian-install-v2, and build-cidata images only what --user-data/--meta-data name)"
done

if [ "$fail" = 0 ]; then echo "test-no-cloud-example: OK ($cases cases)"; fi
exit "$fail"
