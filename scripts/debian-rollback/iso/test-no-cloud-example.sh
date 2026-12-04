#!/usr/bin/env bash
# Offline test of the shipped NoCloud seed example (iso/examples/no-cloud-{user,meta}-data) and of the guard it carries.
#
# The example is what an operator copies onto the one CIDATA stick that also carries dr-install.conf, so it runs on the
# FIRST BOOT of the installed system. Three properties are asserted, and each can go red on its own:
#   1. the guard is the FIRST key of the user-data and is repeated in every runcmd item (cloud-init runs each bootcmd and
#      each runcmd item as its own command, so a guard in bootcmd alone does not stop a runcmd item);
#   2. no forbidden key is present: no repository URL, no branch or template, no root password, no `ssh_pwauth: true`, no
#      `disable_root: false`, no `ssh_authorized_keys`, no `tee` to a console, and no jinja `{{ }}` (this example must not
#      assume cloud-init renders Jinja, which only some configurations do);
#   3. the guard's PREDICATE is executed against three fixtures: an installed system (true), the live ISO's root (false),
#      and a top-level subvolume whose dr-state control directory exists but has no format file (false, so a directory
#      that merely exists cannot satisfy it).
# The predicate is not re-typed here: it is extracted from the example and only its `/.top` prefix is re-rooted onto the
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

# --- 1. the guard is the FIRST key, and every runcmd item repeats it -----------------------------------------------
ok_case
first_key=$(awk 'NF && $0 !~ /^#/ { sub(/:.*/, ""); print; exit }' "$EXAMPLE_USER")
[ "$first_key" = bootcmd ] \
  || bad "the first key of iso/examples/no-cloud-user-data is '$first_key', want 'bootcmd' (the guard must run before anything else)"
ok_case
[ "$(awk 'NF && $0 !~ /^#/ { sub(/:.*/, ""); print; exit }' "$EXAMPLE_USER" | wc -l)" = 1 ] \
  || bad "the user-data's first key line could not be read as exactly one key"

# Every command the seed runs, as the YAML's own bytes give it: one flow-sequence item per line, `[ sh, -c, "..." ]`.
extract_items() { sed -n 's/^ *- \[ sh, -c, "\(.*\)" \]$/\1/p' "$1"; }
extract_items "$EXAMPLE_USER" >"$WORK/items"
ok_case
[ "$(wc -l <"$WORK/items")" -ge 2 ] \
  || bad "the example runs $(wc -l <"$WORK/items") guarded command(s); want the bootcmd guard and at least one runcmd item"
ok_case
guard_count=$(grep -c '^test -f /.top/.dr-state/format ||' "$WORK/items")
[ "$guard_count" = "$(wc -l <"$WORK/items")" ] \
  || bad "$guard_count of $(wc -l <"$WORK/items") commands begin with the guard predicate 'test -f /.top/.dr-state/format ||' (each item runs on its own, so each needs it)"
ok_case
grep -q 'test -f /etc/dr-state.conf' "$WORK/items" && bad "the guard reads /etc/dr-state.conf, which DR-86 removes in favour of the ESP marker and which a rolled-back state carries"

# --- 2. every forbidden key is absent, from both halves of the pair ------------------------------------------------
# The example must stay credential-free and image-agnostic: the installer owns the identity (DR-154) and the image
# contains nothing of debian-install-v2.
for f in "$EXAMPLE_USER" "$EXAMPLE_META"; do
  for term in 'ssh_pwauth: true' 'disable_root: false' 'chpasswd' 'plain_passwd' 'hashed_passwd' 'passwd:' \
              'ROOT_PASSWORD' 'ssh_authorized_keys' 'ssh_deletekeys' '{{' '}}' 'https://' 'http://' \
              'github' 'git@' '.git' 'tee /dev/ttyS0' 'debian-install-v2' 'install-btrfs'; do
    ok_case
    grep -Fq -- "$term" "$f" \
      && bad "$(basename "$f") states '$term': the example must carry no credential, no repository URL, no branch, no template, no jinja and no installer hook"
  done
done

# meta-data carries the instance identity cloud-init needs, and is not a cloud-config itself
ok_case
grep -q '^instance-id:' "$EXAMPLE_META" || bad "iso/examples/no-cloud-meta-data has no instance-id (cloud-init records it to decide whether the seed is new)"
ok_case
head -n 1 "$EXAMPLE_META" | grep -qx '#cloud-config' \
  && bad "iso/examples/no-cloud-meta-data begins with #cloud-config, but meta-data is YAML and not a cloud-config"

# --- 3. the guard's predicate, executed on three fixtures ---------------------------------------------------------
# A fixture root stands in for `/`: the extracted command's `/.top` prefix is re-rooted onto it, and the shape assertion
# above already requires the predicate to be exactly the tested path, so nothing else is rewritten.
FIX_INSTALLED=$WORK/installed
FIX_LIVE=$WORK/live
FIX_PARTIAL=$WORK/partial
mkdir -p "$FIX_INSTALLED/.top/.dr-state" "$FIX_LIVE" "$FIX_PARTIAL/.top/.dr-state"
printf '1\n' >"$FIX_INSTALLED/.top/.dr-state/format"   # what dr-state writes on the top-level subvolume (FORMAT)
# shellcheck disable=SC2016  # the literal path in the example's own command, never an expansion of it
run_item() { # run_item LABEL FIXTURE COMMAND -> sets ITEM_RC
  local label=$1 fix=$2 command=$3 mapped
  mapped=${command//\/.top\//$fix/.top/}
  [ "$mapped" != "$command" ] \
    || bad "$label: the command did not contain '/.top/', so this case could not re-root it onto a fixture"
  ITEM_RC=0
  sh -c "$mapped" >"$WORK/$label.out" 2>"$WORK/$label.err" || ITEM_RC=$?
}
index=0
while IFS= read -r command; do
  index=$((index + 1))
  run_item "installed-$index" "$FIX_INSTALLED" "$command"
  assert_rc "installed-$index" 0 "$ITEM_RC"
  run_item "live-$index" "$FIX_LIVE" "$command"
  assert_rc "live-$index" 1 "$ITEM_RC"
  run_item "partial-$index" "$FIX_PARTIAL" "$command"
  assert_rc "partial-$index" 1 "$ITEM_RC"
done <"$WORK/items"

# the bootcmd item says WHY it did nothing on a system this product did not install
grep -qF 'not installed by dr-state' "$WORK/live-1.err" \
  || bad "the bootcmd guard does not say on the console why it refused (nothing named 'not installed by dr-state'): $(tr '\n' ' ' <"$WORK/live-1.err")"

# --- the example is documentation: no build stages it, and no build reads a seed it was not handed -----------------
for build in "$HERE/build-iso.sh" "$HERE/build-cidata.sh"; do
  ok_case
  grep -q 'examples' "$build" && bad "$(basename "$build") names iso/examples: the example seed must not be staged into any image (the installed image carries nothing of debian-install-v2, and build-cidata images only what --user-data/--meta-data name)"
done

if [ "$fail" = 0 ]; then echo "test-no-cloud-example: OK ($cases cases)"; fi
exit "$fail"
