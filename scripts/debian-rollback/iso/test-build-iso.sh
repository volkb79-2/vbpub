#!/usr/bin/env bash
# Build tiny synthetic remasters to prove the target bootloader is fixed in
# each ISO payload, independent of dr-install.conf or optional config media.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$WORK/base/boot/grub" "$WORK/base/live"
cat >"$WORK/base/boot/grub/grub.cfg" <<'EOF'
source /boot/grub/config.cfg
# Live boot
menuentry "live" {
  linux /live/vmlinuz-test
  initrd /live/initrd-test
}
EOF
printf 'kernel\n' >"$WORK/base/live/vmlinuz-test"
printf 'initrd\n' >"$WORK/base/live/initrd-test"
# A real Debian live ISO carries /live/filesystem.packages beside /live/filesystem.squashfs: dpkg's own record of every
# package installed in the live root, plain text, one `NAME<TAB>VERSION` line each (a multi-arch medium writes the arch as
# `NAME:amd64`). This synthetic base carries NO squashfs - this test never opens one, and mksquashfs is not installed in
# tester-unified - so this fixture STANDS IN for the list that lives inside it. The check reads the member at its real
# path, so a stock base ISO answers it unchanged; the fixture is only what makes that check runnable here.
# Two entries are the ones a stock Debian 13 live list really carries whose NAME contains `cloud`; they are here so that
# a substring rule on "cloud" would refuse a stock base, which is the wrong comparison (see the check below).
printf '%s\t%s\n' \
  'apt' '3.0.4' \
  'systemd' '257.7-1' \
  'libcloudproviders0:amd64' '0.3.6-2' \
  'fcitx5-module-cloudpinyin:amd64' '5.1.8-1' \
  >"$WORK/base/live/filesystem.packages"
xorriso -as mkisofs -R -J -o "$WORK/base.iso" "$WORK/base" >/dev/null 2>&1
sha256sum "$WORK/base.iso" >"$WORK/base.iso.sha256"
printf 'HOSTNAME=fixture\n' >"$WORK/dr-install.conf"
REAL_XORRISO=$(command -v xorriso)

# --- the live image carries no cloud-init: TWO surfaces, and each check's own witness ---------------------------------
# "The live image carries no cloud-init" is two facts about two surfaces, and neither check sees the other's:
#   (a) no member of the ISO9660 tree is NAMED like cloud-init. `xorriso -find` reads that tree only: the live squashfs
#       is ONE member of it, so nothing INSIDE the live root is visible to a name scan. What it does cover is every
#       separate file the base tree holds plus everything this build stages (/dr, /live/config-hooks,
#       boot/grub/grub.cfg) - exactly the surface "this build adds nothing of cloud-init" is a claim about. It is a NAME
#       FILTER, so a cloud-init under a name without "cloud" in it passes; that residue is (b)'s and the booted target's.
#   (b) the live root's own package list, /live/filesystem.packages, names no cloud-init PACKAGE. That is where a
#       cloud-init in the live root could come from, and it is the only fact about the squashfs' contents that can be read
#       without opening it. The comparison is a NAME PREFIX (`cloud-init`), never a substring: a stock Debian live list
#       carries `libcloudproviders0` and `fcitx5-module-cloudpinyin`, so a substring rule would refuse a stock base.
# Both FAIL CLOSED: `xorriso -find` exits 0 with EMPTY output both when a name is absent and when the search never ran,
# so empty output alone certifies nothing - a search failure or an unreadable package list is UNKNOWN (exit 2), never a
# pass. Both helpers are also run against a throwaway ISO built here in $WORK that DOES carry what each looks for (and,
# for (a), against one under a xorriso that cannot run the search at all), so each is shown able to say all three things.
cloud_named_members() { # cloud_named_members ISO OUT: the tree search; exit 0 when it RAN, OUT gets what it printed
  xorriso -indev "$1" -find / -name '*cloud*' >"$2" 2>/dev/null
}
check_iso_tree_cloud() { # check_iso_tree_cloud ISO MSG -> 0 no cloud-named member, 1 there is one, 2 the search failed
  # CLOUD_TRACE is set only around the loop that judges the images this test BUILT. It records that this helper was
  # actually invoked on that image: a check that is never called certifies nothing, and no assertion about a clean image
  # can tell "the check ran and said clean" from "the check was deleted from the loop". The witnesses below run with it
  # unset, so only the loop's own calls appear in the trace.
  [ -z "${CLOUD_TRACE:-}" ] || printf 'tree %s\n' "$1" >>"$CLOUD_TRACE"
  if ! cloud_named_members "$1" "$2"; then
    echo "the cloud-init search over $1 failed, so its absence is UNKNOWN (the search exits 0 with empty output when it finds nothing, so a failed search must not read as 'no cloud-init')" >"$2"
    return 2
  fi
  grep -q . "$2" && return 1
  return 0
}
check_live_packages() { # check_live_packages ISO MSG LIST -> 0 no cloud-init package, 1 one, 2 unknown
  [ -z "${CLOUD_TRACE:-}" ] || printf 'packages %s\n' "$1" >>"$CLOUD_TRACE"
  if ! xorriso -osirrox on -indev "$1" -extract /live/filesystem.packages "$3" >/dev/null 2>&1; then
    echo "the ISO carries no readable /live/filesystem.packages (the live root's own dpkg record), so whether the live root holds a cloud-init package is UNKNOWN; a stock Debian live ISO carries one" >"$2"
    return 2
  fi
  # An extraction that SUCCEEDED proves a MEMBER of that name exists, not that it is a file: a base whose
  # /live/filesystem.packages is a directory extracts into a directory, and the read below would then fail with awk's own
  # message and no verdict at all. A shape this check cannot read is UNKNOWN, like any other unreadable member.
  if [ ! -f "$3" ]; then
    echo "the ISO's /live/filesystem.packages extracted to something that is not a regular file, so whether the live root holds a cloud-init package is UNKNOWN; a stock Debian live ISO carries that member as a file" >"$2"
    return 2
  fi
  awk -F'\t' '{ name = $1; sub(/:.*$/, "", name); if (name ~ /^cloud-init/) print $1 }' "$3" >"$3.cloud-names"
  if grep -q . "$3.cloud-names"; then
    echo "the live root's package list names a cloud-init package: $(tr '\n' ' ' <"$3.cloud-names"); cloud-init belongs to the INSTALLED system, where the installer adds it, never to this image, whose live root would then read a stick's seed at the live boot" >"$2"
    return 1
  fi
  return 0
}

CLOUD_TRACE=$WORK/cloud-trace
: >"$CLOUD_TRACE"
for bootloader in grub systemd-boot; do
  out="$WORK/debian-rollback-$bootloader.iso"
  "$HERE/build-iso.sh" --base "$WORK/base.iso" --out "$out" --bootloader "$bootloader" \
    --config "$WORK/dr-install.conf" >"$WORK/build-$bootloader.out"
  xorriso -osirrox on -indev "$out" -extract /dr/target-bootloader "$WORK/marker" >/dev/null 2>&1
  [ "$(cat "$WORK/marker")" = "$bootloader" ] \
    || { echo "FAIL $bootloader: ISO carries target '$(<"$WORK/marker")'" >&2; exit 1; }
  xorriso -osirrox on -indev "$out" \
    -extract /dr/files/usr/local/sbin/dr-state "$WORK/launcher-$bootloader" >/dev/null 2>&1
  cmp -s "$HERE/../files/usr/local/sbin/dr-state" "$WORK/launcher-$bootloader" \
    || { echo "FAIL $bootloader: ISO launcher differs from the files payload" >&2; exit 1; }
  [ -x "$WORK/launcher-$bootloader" ] \
    || { echo "FAIL $bootloader: ISO launcher lost its executable mode" >&2; exit 1; }
  for member in \
    /dr/files/etc/apt/apt.conf.d/80dr-state \
    /dr/files/etc/kernel/postinst.d/zz-dr-state \
    /dr/files/etc/kernel/postrm.d/zz-dr-state \
    /dr/files/usr/local/sbin/dr-state \
    /dr/files/usr/local/lib/dr-state/dr_state/core.py; do
    line=$(xorriso -indev "$out" -lsl "$member" 2>/dev/null || true)
    printf '%s\n' "$line" | awk '$2 == 1 && $3 == 0 && $4 == 0 { ok = 1 } END { exit !ok }' \
      || { echo "FAIL $bootloader: $member is not root-owned: '$line'" >&2; exit 1; }
  done
  xorriso -osirrox on -indev "$out" \
    -extract /dr/files/usr/local/lib/dr-state/dr_state/core.py "$WORK/core-$bootloader" >/dev/null 2>&1
  cmp -s "$HERE/../files/usr/local/lib/dr-state/dr_state/core.py" "$WORK/core-$bootloader" \
    || { echo "FAIL $bootloader: ISO runtime differs from the files payload" >&2; exit 1; }
  for pair in \
    "etc/apt/apt.conf.d/80dr-state:644" \
    "etc/kernel/postinst.d/zz-dr-state:755" \
    "etc/kernel/postrm.d/zz-dr-state:755"; do
    path=${pair%:*}; want=${pair##*:}
    extracted="$WORK/hook-$bootloader-${path//\//_}"
    xorriso -osirrox on -indev "$out" -extract "/dr/files/$path" "$extracted" >/dev/null 2>&1
    cmp -s "$HERE/../files/$path" "$extracted" \
      || { echo "FAIL $bootloader: ISO hook $path differs from the files payload" >&2; exit 1; }
    [ "$(stat -c %a "$extracted")" = "$want" ] \
      || { echo "FAIL $bootloader: ISO hook $path mode is $(stat -c %a "$extracted"), want $want" >&2; exit 1; }
  done
  xorriso -osirrox on -indev "$out" -extract /boot/grub/grub.cfg "$WORK/grub.cfg" >/dev/null 2>&1
  grep -q '/live/vmlinuz-test' "$WORK/grub.cfg"
  # exactly one linux line is the unattended entry, it is the one carrying noeject, and nothing else does
  # shellcheck disable=SC2016  # $0 is awk's own record, never a shell expansion
  awk '
    /^[[:space:]]*linux[[:space:]]/ {
      if ($0 ~ / dr\.mode=auto /) {
        auto++
        if ($0 !~ / noeject /) bad = 1
      } else if ($0 ~ / noeject /) bad = 1
    }
    END { exit !(auto == 1 && !bad) }' "$WORK/grub.cfg" \
    || { echo "FAIL $bootloader: want one linux line with dr.mode=auto and noeject and no other linux line with noeject" >&2; exit 1; }

  # The live image must carry NO cloud-init: it is the stock Debian live tree with only this build's additions, so the
  # installed system's cloud-init arrives from the installer and never from here (an image that shipped it would read the
  # CIDATA seed at the LIVE boot, before anything installed, the very thing the seed example's guard exists for). The two
  # checks below cover the two surfaces described above; neither claim may be read as the other's.
  # `xorriso -find` prints each path wrapped in single quotes, so the marker control matches the line as that tool
  # writes it (`'/dr/target-bootloader'`), not the bare path. It proves this image's tree listing is real and non-empty;
  # it is not a control for the cloud-name search, whose own witnesses are below.
  xorriso -indev "$out" -find / -type f >"$WORK/iso-files" 2>/dev/null \
    || { echo "FAIL $bootloader: the ISO's own file listing failed" >&2; exit 1; }
  grep -Fqx -- "'/dr/target-bootloader'" "$WORK/iso-files" \
    || { echo "FAIL $bootloader: the ISO file listing does not name '/dr/target-bootloader', the marker this build just wrote, so the tree listing is not reading this image" >&2; exit 1; }
  # (a) no tree member named like cloud-init
  CLOUD_RC=0
  check_iso_tree_cloud "$out" "$WORK/cloud-tree-$bootloader.txt" || CLOUD_RC=$?
  [ "$CLOUD_RC" = 0 ] \
    || { echo "FAIL $bootloader: $(cat "$WORK/cloud-tree-$bootloader.txt")" >&2; exit 1; }
  # (b) the live root's package list names no cloud-init package. The comparison only holds if that list is the base's
  # OWN, so the member read back out of the ISO must still be byte-identical to the base tree's copy: a build that started
  # staging a package list of its own would be judged on its own list instead, and its live root would not be the base's.
  CLOUD_RC=0
  check_live_packages "$out" "$WORK/cloud-pkg-$bootloader.txt" "$WORK/cloud-pkg-$bootloader.packages" || CLOUD_RC=$?
  [ "$CLOUD_RC" = 0 ] \
    || { echo "FAIL $bootloader: $(cat "$WORK/cloud-pkg-$bootloader.txt")" >&2; exit 1; }
  cmp -s "$WORK/base/live/filesystem.packages" "$WORK/cloud-pkg-$bootloader.packages" \
    || { echo "FAIL $bootloader: the ISO's /live/filesystem.packages is not the base tree's own copy, so the package check above judged a list this build put there rather than the live root's; this build must add nothing to the live root" >&2; exit 1; }
done
# Both checks were invoked, ON the image this loop built, for BOTH bootloaders. Without this, deleting either call above
# would leave the suite green: an image carrying cloud-init would then ship with no check at all, and every assertion that
# remains is about a clean image, which a removed check reports just as quietly as a passing one.
# The images are DISCOVERED from what the loop produced, not listed again here: a third bootloader added to the loop is
# then covered without anyone remembering to extend this assertion.
# The images this test is FOR are both there: this file exists to prove the target bootloader is fixed in an ISO payload
# for EACH declared bootloader, so a loop narrowed to one of them must not leave the suite green with the other unbuilt.
for bootloader in grub systemd-boot; do
  [ -f "$WORK/debian-rollback-$bootloader.iso" ] \
    || { echo "FAIL no ISO was built for the $bootloader target, so this suite no longer covers that bootloader at all" >&2; exit 1; }
done
# ... and the set to trace is read from what the loop actually produced, so a THIRD bootloader added there is covered
# without anyone remembering to extend this assertion. (An unmatched glob would name a file that does not exist; the two
# readable ISOs asserted just above rule that out for every bootloader declared today.)
IMAGES=$(printf '%s\n' "$WORK"/debian-rollback-*.iso)
for iso in $IMAGES; do
  for surface in tree packages; do
    grep -Fqx -- "$surface $iso" "$CLOUD_TRACE" \
      || { echo "FAIL $(basename "$iso"): the '$surface' check was not run on it, so that image's cloud-init absence is UNCHECKED; the trace holds: $(tr '\n' ' ' <"$CLOUD_TRACE")" >&2; exit 1; }
  done
done
[ "$(wc -l <"$CLOUD_TRACE")" = "$(( 2 * $(printf '%s\n' "$IMAGES" | wc -l) ))" ] \
  || { echo "FAIL the cloud-init checks ran $(wc -l <"$CLOUD_TRACE") times over the images this test built, want two (a tree scan and a package-list read) per image; the trace holds: $(tr '\n' ' ' <"$CLOUD_TRACE")" >&2; exit 1; }
unset CLOUD_TRACE


# --- each of the two live-image checks is shown to be able to say its other answer -------------------------------------
# Every branch of both helpers is exercised here on a throwaway ISO built in $WORK. Two of them are otherwise unreachable: an
# ISO that carries a cloud-named member, and a search that cannot run. Without these, the loop above only says the checks
# printed their pass line - and a check whose only outcome is "clean" certifies nothing about the image.
witness_iso() { # witness_iso NAME [PATH...]: an ISO at $WORK/witness-NAME.iso holding /boot/marker and the given paths
  local name=$1 dir; shift
  dir=$WORK/witness-$name
  rm -rf -- "$dir"
  mkdir -p "$dir/boot"
  printf 'a witness\n' >"$dir/boot/marker"
  local rel
  for rel in "$@"; do
    mkdir -p "$(dirname "$dir/$rel")"
    printf 'staged\n' >"$dir/$rel"
  done
  xorriso -as mkisofs -R -J -o "$WORK/witness-$name.iso" "$dir" >/dev/null 2>&1
}
# (a) the SAME `-find / -name '*cloud*'` invocation the check uses, pointed at a KNOWN MATCH. It must report the path in
# xorriso's own quoting (`'/usr/lib/python3/dist-packages/cloudinit'`), which is the line shape the check's grep must be
# able to match: that quoting is what a rule written as `grep -q '^cloud'` would miss.
witness_iso cloudpos usr/lib/python3/dist-packages/cloudinit
cloud_named_members "$WORK/witness-cloudpos.iso" "$WORK/witness-cloudpos.out" \
  || { echo "FAIL witness-cloudpos: the cloud-init search failed on a known-good witness ISO" >&2; exit 1; }
grep -Fqx -- "'/usr/lib/python3/dist-packages/cloudinit'" "$WORK/witness-cloudpos.out" \
  || { echo "FAIL witness-cloudpos: the search did not report '/usr/lib/python3/dist-packages/cloudinit' on an ISO that carries it: $(tr '\n' ' ' <"$WORK/witness-cloudpos.out")" >&2; exit 1; }
witness_ok() { # witness_ok LABEL WANT: the helpers answer WANT for that witness ISO (0 none, 1 present, 2 unknown)
  local label=$1 want=$2 rc=0
  case "$label" in
    cloudpos|cloudpos-staged|cloudnone)
      check_iso_tree_cloud "$WORK/witness-$label.iso" "$WORK/witness-$label.txt" || rc=$? ;;
    *)
      check_live_packages "$WORK/witness-$label.iso" "$WORK/witness-$label.txt" "$WORK/witness-$label.packages" || rc=$? ;;
  esac
  [ "$rc" = "$want" ] \
    || { echo "FAIL witness-$label: the check answered $rc, want $want: $(cat "$WORK/witness-$label.txt" 2>/dev/null)" >&2; exit 1; }
}
# the fail branch fires on a known match, both as the package's own directory and as a path this build might stage
witness_iso cloudpos-staged dr/cloud-init-test
witness_iso cloudnone
witness_ok cloudpos 1
witness_ok cloudpos-staged 1
witness_ok cloudnone 0
# a search that cannot be run is UNKNOWN (2), never a pass: a failing xorriso must not read as "no cloud-init"
mkdir -p "$WORK/cloudfail-bin"
cat >"$WORK/cloudfail-bin/xorriso" <<STUB
#!/bin/sh
# a cloud-name search that cannot be run; every other xorriso call runs for real
case "\$*" in *-name*cloud*) echo 'xorriso: stub failure for the cloud-init search' >&2; exit 1 ;; esac
exec "$REAL_XORRISO" "\$@"
STUB
chmod +x "$WORK/cloudfail-bin/xorriso"
CLOUD_RC=0
PATH="$WORK/cloudfail-bin:$PATH" check_iso_tree_cloud "$WORK/witness-cloudnone.iso" "$WORK/witness-cloudfail.txt" \
  || CLOUD_RC=$?
[ "$CLOUD_RC" = 2 ] \
  || { echo "FAIL witness-cloudfail: a failing cloud-init search answered $CLOUD_RC, want 2 (UNKNOWN), so it reads as a pass" >&2; exit 1; }
grep -qF 'is UNKNOWN' "$WORK/witness-cloudfail.txt" \
  || { echo "FAIL witness-cloudfail: the message does not say the answer is unknown: $(cat "$WORK/witness-cloudfail.txt")" >&2; exit 1; }
# (b) the package list: a cloud-init entry is caught; a list carrying only the stock cloud-SUBSTRING names passes; and one
# with no /live/filesystem.packages at all is UNKNOWN, not clean. (Whether the member is the base tree's OWN copy is a
# separate assertion in the loop above: that is a fact about this build, not about the parser, so it is not one of the
# helper's outcomes.)
witness_pkgs() { # witness_pkgs LABEL CONTENT -> $WORK/witness-LABEL.iso carrying /live/filesystem.packages of CONTENT
  local label=$1 content=$2 dir=$WORK/witness-pkg-src-$1
  rm -rf -- "$dir"
  mkdir -p "$dir/live"
  printf '%s\n' "$content" >"$dir/live/filesystem.packages"
  xorriso -as mkisofs -R -J -o "$WORK/witness-$label.iso" "$dir" >/dev/null 2>&1
}
witness_pkgs pkg-hit "$(printf 'apt\t3.0.4\ncloud-init\t25.1.4-1\n')"
witness_pkgs pkg-substring "$(printf 'libcloudproviders0:amd64\t0.3.6-2\nfcitx5-module-cloudpinyin:amd64\t5.1.8-1\n')"
rm -rf -- "$WORK/witness-pkg-nolist-src"
mkdir -p "$WORK/witness-pkg-nolist-src/boot"
printf 'no package list here\n' >"$WORK/witness-pkg-nolist-src/boot/marker"
xorriso -as mkisofs -R -J -o "$WORK/witness-pkg-nolist.iso" "$WORK/witness-pkg-nolist-src" >/dev/null 2>&1
witness_ok pkg-hit 1
witness_ok pkg-substring 0
witness_ok pkg-nolist 2
# ... and a member that exists but is a DIRECTORY: xorriso extracts it successfully, so an extraction result alone would
# read as a file that happens to be empty. It is a member this check cannot read, hence UNKNOWN.
rm -rf -- "$WORK/witness-pkg-dirmember-src"
mkdir -p "$WORK/witness-pkg-dirmember-src/live/filesystem.packages"
printf 'inside a directory member\n' >"$WORK/witness-pkg-dirmember-src/live/filesystem.packages/inner"
xorriso -as mkisofs -R -J -o "$WORK/witness-pkg-dirmember.iso" "$WORK/witness-pkg-dirmember-src" >/dev/null 2>&1
witness_ok pkg-dirmember 2

if "$HERE/build-iso.sh" --base "$WORK/base.iso" --out "$WORK/no-choice.iso" >"$WORK/missing.out" 2>&1; then
  echo "FAIL build without --bootloader unexpectedly succeeded" >&2
  exit 1
fi
grep -q -- '--bootloader is required' "$WORK/missing.out"

# --- build options: the root SSH key file and the root password mode (contract 2 and 3 of P-rollback-cred) ----------
# Every build below writes a real ISO, so the payload and the credentials document are read back from the artifacts
# rather than from the build's own claims. Nothing here touches a disk or this machine's /etc.
BAD=0
bad() { echo "FAIL $*" >&2; BAD=1; }
KEY_ED='AAAAC3NzaC1lZDI1NTE5AAAAIexampleEdKeyBase64Pad='
NIST521_B64='AAAAE2VjZHNhLXNoYTItbmlzdHA1MjEAAAAIbmlzdHA1MjEAAACFBAC'
for ((i = 0; i < 43; i++)); do NIST521_B64+='AAAA'; done
NIST521_B64+='AAA=='
# an authorised_keys style file: a comment, a blank line, a CRLF line, and two accepted types
two_keys() { # two_keys FILE
  {
    printf '%s\r\n' '# operator keys for the unattended ISO'
    printf '\n'
    printf '%s\n' "ssh-ed25519 $KEY_ED operator@laptop"
    printf '%s\r\n' "ecdsa-sha2-nistp521 $NIST521_B64 operator@host.example.net-dot"
  } >"$1"
}

iso_member() { # iso_member ISO MEMBER OUT -> exit 0 when the member exists and was extracted
  xorriso -osirrox on -indev "$1" -extract "$2" "$3" >/dev/null 2>&1
}
no_part_left() { # no_part_left LABEL DIR: no half-written ISO and no private build directory survives beside an output
  local label=$1 dir=$2 stray
  for stray in "$dir"/*.part; do
    [ -e "$stray" ] || continue
    bad "$label: a part ISO survived beside the output: $(basename "$stray")"
  done
  for stray in "$dir"/.dr-iso.*; do
    [ -e "$stray" ] || continue
    bad "$label: a private ISO build directory survived beside the output: $(basename "$stray")"
  done
}
build() { # build LABEL [ARGS...] -> $WORK/LABEL.out, .err; sets BUILD_RC
  local label=$1; shift
  # called from a condition, so a refused build reports its status instead of ending the test under set -e
  BUILD_RC=0
  "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub "$@" \
    >"$WORK/$label.out" 2>"$WORK/$label.err" || BUILD_RC=$?
}

# default mode: first-boot, no key file, a plain document
two_keys "$WORK/keys.authorized"
build default-mode --out "$WORK/default.iso"
[ "$BUILD_RC" = 0 ] || bad "default-mode: build failed ($(tr '\n' ' ' <"$WORK/default-mode.err"))"
iso_member "$WORK/default.iso" /dr/root-password-mode "$WORK/mode-default" || bad "default-mode: no /dr/root-password-mode in the ISO"
[ "$(cat "$WORK/mode-default")" = first-boot ] || bad "default-mode: root-password-mode is '$(cat "$WORK/mode-default" 2>/dev/null)', want first-boot"
if iso_member "$WORK/default.iso" /dr/root-password-hash "$WORK/hash-default"; then bad "default-mode: a fixed password hash was staged for first-boot"; fi
if iso_member "$WORK/default.iso" /dr/root-authorized-keys "$WORK/keys-default"; then bad "default-mode: a key file was staged without --root-ssh-keys"; fi
[ -f "$WORK/default.iso.credentials.md" ] || bad "default-mode: no credentials document beside the ISO"
[ "$(stat -c %a "$WORK/default.iso.credentials.md")" = 600 ] || bad "default-mode: the document mode is $(stat -c %a "$WORK/default.iso.credentials.md"), want 600"
grep -qx 'Target bootloader: grub' "$WORK/default.iso.credentials.md" || bad "default-mode: the document does not name the target bootloader"
grep -qF "ISO sha256: $(sha256sum "$WORK/default.iso" | cut -d' ' -f1)" "$WORK/default.iso.credentials.md" \
  || bad "default-mode: the document does not carry the ISO's sha256"
grep -qF "ISO file: default.iso" "$WORK/default.iso.credentials.md" || bad "default-mode: the document does not name the ISO file"
grep -qF 'Source: first boot' "$WORK/default.iso.credentials.md" || bad "default-mode: the document does not say the password comes from the first boot"
grep -qx '  none' "$WORK/default.iso.credentials.md" || bad "default-mode: the document does not say that no key is baked in"
grep -qF 'PasswordAuthentication no' "$WORK/default.iso.credentials.md" 2>/dev/null \
  || grep -qi 'password login is refused' "$WORK/default.iso.credentials.md" \
  || bad "default-mode: the document does not say SSH password login is refused"
grep -qF 'credentials: ' "$WORK/default-mode.out" || bad "default-mode: the build did not print the document's path"
no_part_left default-mode "$WORK"
# The document must describe what the installed system now does with a seed: the operator reads this file, not the
# source, so a document that stayed silent about cloud-init would leave the one stick and its seed unfindable. The three
# facts named are the medium (one stick, both purposes), the option pair that builds it, and the seedless line.
for term in 'cloud-init' 'ONE CIDATA medium carries both purposes' 'build-cidata.sh --user-data' \
            'ONE console line' 'nothing of debian-install-v2' 'NO-CLOUD SEED RUN ON THE FIRST BOOT'; do
  grep -qF -- "$term" "$WORK/default.iso.credentials.md" \
    || bad "default-mode: the credentials document does not state '$term' (the installed system carries cloud-init and the same stick's seed)"
done

# the key file: comments, a blank line and CRLF are skipped; both accepted types are staged in the given order
build with-keys --out "$WORK/keys.iso" --root-ssh-keys "$WORK/keys.authorized"
[ "$BUILD_RC" = 0 ] || bad "with-keys: build failed ($(tr '\n' ' ' <"$WORK/with-keys.err"))"
iso_member "$WORK/keys.iso" /dr/root-authorized-keys "$WORK/keys-staged" || bad "with-keys: no /dr/root-authorized-keys in the ISO"
[ "$(wc -l <"$WORK/keys-staged")" = 2 ] || bad "with-keys: the staged key file holds $(wc -l <"$WORK/keys-staged") lines, want 2"
[ "$(sed -n 1p "$WORK/keys-staged")" = "ssh-ed25519 $KEY_ED operator@laptop" ] || bad "with-keys: the first staged key is not the first accepted line"
[ "$(sed -n 2p "$WORK/keys-staged")" = "ecdsa-sha2-nistp521 $NIST521_B64 operator@host.example.net-dot" ] \
  || bad "with-keys: the second staged key lost its CRLF or its comment"
grep -qF "$KEY_ED" "$WORK/keys.iso.credentials.md" || bad "with-keys: the document does not carry the baked public key"
grep -qF "$NIST521_B64" "$WORK/keys.iso.credentials.md" || bad "with-keys: the document does not carry the nistp521 key"
if grep -qF '# operator keys' "$WORK/keys.iso.credentials.md"; then bad "with-keys: a comment line of the key file became a baked key"; fi

# a key file with a bad line refuses, names the line number, and never echoes the line
printf '%s\n' "ssh-ed25519 $KEY_ED ok@host" 'ssh-ed25519 not-a-key' >"$WORK/keys.bad-line"
build bad-line --out "$WORK/bad-line.iso" --root-ssh-keys "$WORK/keys.bad-line"
[ "$BUILD_RC" != 0 ] || bad "bad-line: a key file with a bad line was accepted"
grep -q 'line 2' "$WORK/bad-line.err" || bad "bad-line: the refusal does not name line 2 ($(tr '\n' ' ' <"$WORK/bad-line.err"))"
if grep -qF 'not-a-key' "$WORK/bad-line.err"; then bad "bad-line: the refusal echoed the line"; fi
[ ! -e "$WORK/bad-line.iso" ] || bad "bad-line: a refused build left an ISO"
[ ! -e "$WORK/bad-line.iso.credentials.md" ] || bad "bad-line: a refused build left a credentials document"
# a key file with no key line at all refuses too
printf '%s\n' '# only comments' '' >"$WORK/keys.empty"
build empty-keys --out "$WORK/empty-keys.iso" --root-ssh-keys "$WORK/keys.empty"
[ "$BUILD_RC" != 0 ] || bad "empty-keys: a key file with no key line was accepted"
if iso_member "$WORK/empty-keys.iso" /dr/root-authorized-keys "$WORK/empty-staged"; then bad "empty-keys: a refused build still staged a key file"; fi

# The EXIT trap removes only what this run created. A caller with an exported ISO_STAGE (the private ISO directory) must
# never lose that directory to a failing build: the build fails after the trap is armed and before it creates a private
# directory of its own, and the caller's directory and its file survive. Every path the trap removes is initialised
# empty in build-iso.sh before the trap is armed.
export ISO_STAGE="$WORK/sentinel-iso-stage"
mkdir -p "$ISO_STAGE"
printf 'caller data\n' >"$ISO_STAGE/keep-me"
printf 'BOGUS_KEY=x\n' >"$WORK/dr-install-bogus.conf"
build trap-sentinel --out "$WORK/trap-sentinel.iso" --config "$WORK/dr-install-bogus.conf"
[ "$BUILD_RC" != 0 ] || bad "trap-sentinel: a config with an unknown key was accepted"
grep -q 'unknown key' "$WORK/trap-sentinel.err" \
  || bad "trap-sentinel: the build did not fail for the config reason this case needs: $(tr '\n' ' ' <"$WORK/trap-sentinel.err")"
[ -d "$ISO_STAGE" ] \
  || bad "trap-sentinel: the failing build removed the caller's ISO_STAGE directory $ISO_STAGE, which it never created"
[ -f "$ISO_STAGE/keep-me" ] \
  || bad "trap-sentinel: the caller's file inside ISO_STAGE was removed by a build that never wrote there"
no_part_left trap-sentinel "$WORK"
unset ISO_STAGE

# fixed mode: 12 characters from A-Z0-9, the staged hash verifies against them, the plaintext is nowhere but the document
build fixed-mode --out "$WORK/fixed.iso" --root-password fixed
[ "$BUILD_RC" = 0 ] || bad "fixed-mode: build failed ($(tr '\n' ' ' <"$WORK/fixed-mode.err"))"
iso_member "$WORK/fixed.iso" /dr/root-password-mode "$WORK/mode-fixed" || bad "fixed-mode: no /dr/root-password-mode in the ISO"
[ "$(cat "$WORK/mode-fixed")" = fixed ] || bad "fixed-mode: root-password-mode is '$(cat "$WORK/mode-fixed" 2>/dev/null)', want fixed"
iso_member "$WORK/fixed.iso" /dr/root-password-hash "$WORK/hash-fixed" || bad "fixed-mode: no /dr/root-password-hash in the ISO"
FIXED_PW=$(sed -n 's/^Root password: //p' "$WORK/fixed.iso.credentials.md")
[ "${#FIXED_PW}" = 12 ] || bad "fixed-mode: the document's password is ${#FIXED_PW} characters, want 12"
case "$FIXED_PW" in *[!A-Z0-9]*) bad "fixed-mode: the password has a character outside A-Z0-9" ;; esac
[ -n "$FIXED_PW" ] || bad "fixed-mode: the document carries no password"
if [ -n "$FIXED_PW" ]; then
  salt=$(cut -d'$' -f3 "$WORK/hash-fixed")
  [ -n "$salt" ] || bad "fixed-mode: the staged hash is not a sha512-crypt hash"
  want=$(printf '%s' "$FIXED_PW" | openssl passwd -6 -salt "$salt" -stdin)
  [ "$want" = "$(cat "$WORK/hash-fixed")" ] || bad "fixed-mode: the staged hash does not verify against the document's password"
  # the plaintext exists on the document and nowhere else: not in the build's output, not inside the ISO
  for f in "$WORK/fixed-mode.out" "$WORK/fixed-mode.err"; do
if grep -qF "$FIXED_PW" "$f"; then bad "fixed-mode: the plaintext appears in $(basename "$f")"; fi
  done
  xorriso -osirrox on -indev "$WORK/fixed.iso" -extract /dr "$WORK/fixed-dr" >/dev/null 2>&1 \
    || bad "fixed-mode: cannot extract /dr from the ISO"
if grep -rqF "$FIXED_PW" "$WORK/fixed-dr"; then bad "fixed-mode: the plaintext appears inside the ISO payload"; fi
  [ "$(grep -rlF "$FIXED_PW" "$WORK" 2>/dev/null | grep -v '\.credentials\.md$' | head -n1)" = "" ] \
    || bad "fixed-mode: the plaintext appears in a file other than the credentials document"
fi

# --root-password together with a config that sets a password refuses (the config would win at install time)
printf 'HOSTNAME=fixture\nROOT_PASSWORD=s3cret\n' >"$WORK/dr-install-pw.conf"
build exclusive --out "$WORK/exclusive.iso" --root-password first-boot --config "$WORK/dr-install-pw.conf"
[ "$BUILD_RC" != 0 ] || bad "exclusive: --root-password with a password-setting config was accepted"
grep -q 'ROOT_PASSWORD' "$WORK/exclusive.err" || bad "exclusive: the refusal does not name the key the config sets"
if grep -qF 's3cret' "$WORK/exclusive.err"; then bad "exclusive: the refusal echoed the config's password"; fi
[ ! -e "$WORK/exclusive.iso" ] || bad "exclusive: a refused build left an ISO"
# without the option such a config still builds and its password wins at install time
build config-pw --out "$WORK/config-pw.iso" --config "$WORK/dr-install-pw.conf"
[ "$BUILD_RC" = 0 ] || bad "config-pw: a config that sets ROOT_PASSWORD was refused without --root-password ($(tr '\n' ' ' <"$WORK/config-pw.err"))"
grep -qF 'ROOT_PASSWORD' "$WORK/config-pw.iso.credentials.md" || bad "config-pw: the document does not say the config's password wins"
if grep -qF 's3cret' "$WORK/config-pw.iso.credentials.md"; then bad "config-pw: the document copied the config's password"; fi

# a failed build leaves no document, and a stale document of the same --out never survives a newer ISO
build fails-late --out "$WORK/fails.iso" --root-ssh-keys "$WORK/no-such-key-file"
[ "$BUILD_RC" != 0 ] || bad "fails-late: a missing key file was accepted"
[ ! -e "$WORK/fails.iso.credentials.md" ] || bad "fails-late: a failed build wrote a document"
printf 'stale\n' >"$WORK/stale.iso.credentials.md"
build stale-doc --out "$WORK/stale.iso"
[ "$BUILD_RC" = 0 ] || bad "stale-doc: build failed ($(tr '\n' ' ' <"$WORK/stale-doc.err"))"
if grep -qx 'stale' "$WORK/stale.iso.credentials.md"; then bad "stale-doc: an earlier build's document survived beside the newer ISO"; fi
grep -qF "ISO file: stale.iso" "$WORK/stale.iso.credentials.md" || bad "stale-doc: the document beside the ISO does not describe it"

# --- an ISO that embeds a secret is a credential, created 0600 from its first byte (DR-156) -------------------------
# The image carries the crypt(3) hash of a `fixed` root password and/or the whole embedded install config (which may
# set ROOT_PASSWORD in clear text), while the credentials document beside it is 0600. So a build that embeds either
# payload is a credential: it is created inside a fresh 0700 directory beside --out, the part file is 0600 from the
# first byte, the build reads the mode back, and the document carries exactly one claim line that agrees with the mode.
# A build that embeds neither keeps the caller's umask. Every case below runs under the same explicit `umask 022`, so a
# build that kept 0644 for a secret cannot pass by inheriting a narrow umask from whoever started the test.
SAVED_UMASK=$(umask)
umask 022
claim_count() { # claim_count DOC -> how many claim lines the document carries
  grep -c '^ISO is a credential: ' "$1" 2>/dev/null || true
}
credential_case() { # credential_case LABEL OUT CLAIM MODE [BUILD_ARGS...]
  local label=$1 out=$2 claim=$3 mode=$4; shift 4
  build "$label" --out "$out" "$@"
  [ "$BUILD_RC" = 0 ] || { bad "$label: build failed ($(tr '\n' ' ' <"$WORK/$label.err"))"; return; }
  local doc=$out.credentials.md
  [ -f "$doc" ] || { bad "$label: no credentials document beside the ISO"; return; }
  grep -qxF "ISO is a credential: $claim" "$doc" || bad "$label: the document does not carry 'ISO is a credential: $claim'"
  # the claim must be the line directly after the ISO sha256 line: it is a fact about that image, not a loose remark
  [ "$(grep -A1 '^ISO sha256: ' "$doc" | sed -n 2p)" = "ISO is a credential: $claim" ] \
    || bad "$label: the claim line does not directly follow the ISO sha256 line"
  [ "$(claim_count "$doc")" = 1 ] || bad "$label: the document carries $(claim_count "$doc") claim lines, want exactly 1"
  [ "$(stat -c %a "$out")" = "$mode" ] || bad "$label: the ISO mode is $(stat -c %a "$out"), want $mode"
  no_part_left "$label" "$(dirname "$out")"
}
printf 'HOSTNAME=fixture\n' >"$WORK/dr-install-plain.conf"
credential_case cred-plain "$WORK/cred-plain.iso" 'no (no password hash and no install config embedded)' 644
credential_case cred-keys "$WORK/cred-keys.iso" 'no (no password hash and no install config embedded)' 644 \
  --root-ssh-keys "$WORK/keys.authorized"
credential_case cred-fixed "$WORK/cred-fixed.iso" 'yes (root password hash), file mode 0600' 600 --root-password fixed
credential_case cred-config "$WORK/cred-config.iso" 'yes (embedded install config), file mode 0600' 600 \
  --config "$WORK/dr-install-plain.conf"
credential_case cred-both "$WORK/cred-both.iso" 'yes (root password hash, embedded install config), file mode 0600' 600 \
  --root-password fixed --config "$WORK/dr-install-plain.conf"
# a non-secret build keeps the caller's umask, proven under a umask that is neither 022 nor 077: forcing 0644 (or
# fixing the mode to 022) on non-secret images would widen an operator's umask 077 and must fail here
umask 027
nonsecret_umask027() { # nonsecret_umask027 LABEL OUT
  local label=$1 out=$2
  build "$label" --out "$out"
  [ "$BUILD_RC" = 0 ] || { bad "$label: build failed ($(tr '\n' ' ' <"$WORK/$label.err"))"; return; }
  [ "$(stat -c %a "$out")" = 640 ] \
    || bad "$label: the ISO mode under umask 027 is $(stat -c %a "$out"), want 640 (the build did not keep the caller's umask)"
  no_part_left "$label" "$(dirname "$out")"
}
nonsecret_umask027 umask027-plain "$WORK/umask027-plain.iso"

# --- the secure-boot build option: the marker is staged CONDITIONALLY, and a chain this installer cannot make signed
# is refused
# `--secure-boot` fixes the target boot CHAIN at build time exactly as `--bootloader` fixes the loader: the payload
# carries /dr/secure-boot = yes, and an image built without the option carries NO such member (not one holding "no"),
# because dr-autoinstall reads the member's PRESENCE as the chain and every image built before this option existed must
# keep meaning what it meant then. The chain is named in the credentials document, which is what an operator reads.
build secure-boot --out "$WORK/secure-boot.iso" --secure-boot
[ "$BUILD_RC" = 0 ] || bad "secure-boot: build failed ($(tr '\n' ' ' <"$WORK/secure-boot.err"))"
iso_member "$WORK/secure-boot.iso" /dr/secure-boot "$WORK/secure-boot-marker" || bad "secure-boot: no /dr/secure-boot in the ISO"
[ "$(cat "$WORK/secure-boot-marker")" = yes ] || bad "secure-boot: /dr/secure-boot is '$(cat "$WORK/secure-boot-marker" 2>/dev/null)', want yes"
[ "$(wc -l <"$WORK/secure-boot-marker")" = 1 ] || bad "secure-boot: the staged marker is not exactly one line"
grep -qx 'Target boot chain: signed-shim' "$WORK/secure-boot.iso.credentials.md" \
  || bad "secure-boot: the credentials document does not say 'Target boot chain: signed-shim'"
grep -qF 'Secure Boot: this ISO installs the SIGNED chain' "$WORK/secure-boot.out" \
  || bad "secure-boot: the build does not tell the operator on its console that the image installs the signed chain"
# the live entries carry the firmware sentence: what an operator on a Secure-Boot-ON host has to do (nothing) is stated
# where they read the boot menu, not only in the credentials document
iso_member "$WORK/secure-boot.iso" /boot/grub/grub.cfg "$WORK/secure-boot-grub.cfg" \
  || bad "secure-boot: no /boot/grub/grub.cfg in the ISO"
grep -qF 'Secure-Boot-ON' "$WORK/secure-boot-grub.cfg" \
  || bad "secure-boot: the live boot menu does not carry the Secure-Boot firmware sentence"
# the unsigned build: no member at all, and the document names the chain it really installs
if iso_member "$WORK/default.iso" /dr/secure-boot "$WORK/secure-boot-absent"; then
  bad "default-mode: a /dr/secure-boot member was staged without --secure-boot ('$(cat "$WORK/secure-boot-absent" 2>/dev/null)')"
fi
grep -qx 'Target boot chain: os' "$WORK/default.iso.credentials.md" \
  || bad "default-mode: the credentials document does not say 'Target boot chain: os'"
grep -qF 'installs the UNSIGNED chain' "$WORK/default-mode.out" \
  || bad "default-mode: the build does not tell the operator on its console that the image installs the unsigned chain"
if grep -qE '(^|[^[:alpha:]])SIGNED chain([^[:alpha:]]|$)' "$WORK/default-mode.out"; then
  bad "default-mode: the unsigned build's console output claims it installs the SIGNED chain"
fi
# this installer builds no signed systemd-boot chain; Debian's own `systemd-boot-efi-amd64-signed` is the input of a
# chain we do not build. The refusal names both options, produces no image and no document, and mirrors install-btrfs.sh's
# own wording for the same rule.
build secure-boot-systemd-boot --out "$WORK/secure-boot-systemd-boot.iso" --secure-boot --bootloader systemd-boot
[ "$BUILD_RC" != 0 ] || bad "secure-boot-systemd-boot: --secure-boot with --bootloader systemd-boot was accepted"
grep -qF -- '--secure-boot needs --bootloader grub' "$WORK/secure-boot-systemd-boot.err" \
  || bad "secure-boot-systemd-boot: the refusal does not name '--secure-boot needs --bootloader grub' ($(tr '\n' ' ' <"$WORK/secure-boot-systemd-boot.err"))"
grep -qF -- 'systemd-boot' "$WORK/secure-boot-systemd-boot.err" \
  || bad "secure-boot-systemd-boot: the refusal does not name systemd-boot"
[ ! -e "$WORK/secure-boot-systemd-boot.iso" ] || bad "secure-boot-systemd-boot: a refused build left an ISO"
[ ! -e "$WORK/secure-boot-systemd-boot.iso.credentials.md" ] || bad "secure-boot-systemd-boot: a refused build wrote a credentials document"
no_part_left secure-boot-systemd-boot "$WORK"
# the plain grub build stays the unsigned chain: --bootloader grub alone must never stage the secure-boot marker
if iso_member "$WORK/umask027-plain.iso" /dr/secure-boot "$WORK/secure-boot-plain"; then
  bad "plain-grub: a /dr/secure-boot member was staged for a build that did not ask for Secure Boot"
fi
grep -qx 'Target boot chain: os' "$WORK/umask027-plain.iso.credentials.md" \
  || bad "plain-grub: the credentials document does not say 'Target boot chain: os'"
# r4: the umask restore is kept; the value the test just assigned needs no comparison and the helper above already checks
# for leftovers, so the second call after it is gone.
umask "$SAVED_UMASK"
umask 022
# after a yes line the document states the limit of the mode: a copy does not keep it
for label in cred-fixed cred-config cred-both; do
  grep -qF 'a copy does not keep the file mode' "$WORK/$label.iso.credentials.md" \
    || bad "$label: the document does not warn that a copy of the ISO loses the 0600 mode"
done
if grep -qF 'a copy does not keep the file mode' "$WORK/cred-plain.iso.credentials.md"; then
  bad "cred-plain: the document warns about the mode of an ISO that is not a credential"
fi
# a secret build over an older, wider file at --out ends up 0600: the rename carries the new file's mode
printf 'older iso bytes\n' >"$WORK/cred-over.iso"
chmod 644 "$WORK/cred-over.iso"
credential_case cred-over "$WORK/cred-over.iso" 'yes (root password hash), file mode 0600' 600 --root-password fixed

# The mode must exist at the FIRST BYTE, not after the writer returned, and the image must lie in the build's OWN
# private directory beside --out. A stub in front of the ISO writer runs the real writer and records, BEFORE returning to
# the build: the mode of the file it produced, the mode of that file's directory, and both paths. Each case builds into
# a subdirectory of the work directory that is explicitly chmod 755, so a build that writes $OUT.part straight beside
# --out (or chmods a file it inherited) cannot pass the directory-mode and directory-path assertions by inheriting the
# test's own 0700 mktemp directory.
REAL_STAT=$(command -v stat)
mkdir -p "$WORK/writer-bin"
cat >"$WORK/writer-bin/xorriso" <<STUB
#!/bin/sh
# runs the real writer, then records what the WRITER created (the ISO, its directory and both paths) before the build
# continues: line 1 file mode, line 2 directory mode, line 3 file path, line 4 directory path
"$REAL_XORRISO" "\$@"
rc=\$?
outdev=""
prev=""
for a in "\$@"; do
  if [ "\$prev" = -outdev ]; then outdev=\$a; fi
  prev=\$a
done
if [ "\$rc" = 0 ] && [ -n "\$outdev" ] && [ -e "\$outdev" ]; then
  "$REAL_STAT" -c %a "\$outdev" >"\$WRITER_RECORD"
  "$REAL_STAT" -c %a "\$(dirname "\$outdev")" >>"\$WRITER_RECORD"
  printf '%s\\n' "\$outdev" >>"\$WRITER_RECORD"
  printf '%s\\n' "\$(dirname "\$outdev")" >>"\$WRITER_RECORD"
fi
exit \$rc
STUB
chmod +x "$WORK/writer-bin/xorriso"
OUT_BASENAME=part-owner.iso
first_byte_case() { # first_byte_case LABEL BUILD_ARGS... -> the writer's own record is checked against the build
  local label=$1; shift
  local outdir=$WORK/first-byte-$label record=$WORK/first-byte.record-$label
  local file_mode dir_mode part_path part_dir rc=0
  mkdir -p "$outdir"
  chmod 755 "$outdir" || { bad "first-byte-$label: cannot set 755 on the case's output directory"; return; }
  [ "$(stat -c %a "$outdir")" = 755 ] \
    || { bad "first-byte-$label: the case's output directory is $(stat -c %a "$outdir"), not 755, so this case could not prove that the build made its own private directory"; return; }
PATH="$WORK/writer-bin:$PATH" WRITER_RECORD="$record" \
    "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub --out "$outdir/$OUT_BASENAME" "$@" \
    >"$WORK/first-byte-$label.out" 2>"$WORK/first-byte-$label.err" || rc=$?
  [ "$rc" = 0 ] || { bad "first-byte-$label: build failed ($(tr '\n' ' ' <"$WORK/first-byte-$label.err"))"; return; }
  [ -f "$record" ] || { bad "first-byte-$label: the writer stub never recorded anything (no part ISO was written)"; return; }
  file_mode=$(sed -n 1p "$record")
  dir_mode=$(sed -n 2p "$record")
  part_path=$(sed -n 3p "$record")
  part_dir=$(sed -n 4p "$record")
  [ "$file_mode" = 600 ] \
    || bad "first-byte-$label: the writer created the ISO mode $file_mode, want 600 (a mode set only after the writer returned must fail this case)"
  [ "$dir_mode" = 700 ] \
    || bad "first-byte-$label: the writer's directory is mode $dir_mode, want 700 (a build with no private directory, or one that inherits its directory's mode, must fail this case)"
  [ "$part_dir" != "$outdir" ] \
    || bad "first-byte-$label: the writer wrote the part ISO straight into the --out directory $outdir instead of a private directory inside it"
  [ "$(dirname "$part_dir")" = "$outdir" ] \
    || bad "first-byte-$label: the writer's private directory $part_dir is not inside the --out directory $outdir (a directory elsewhere makes the final move a copy)"
  [ "$(basename "$part_path")" = "$OUT_BASENAME.part" ] \
    || bad "first-byte-$label: the part ISO is named $(basename "$part_path"), want $OUT_BASENAME.part"
  no_part_left "first-byte-$label" "$outdir"
}
# a secret build of each kind: the hash of a `fixed` password, and a --config-only build whose first-boot password comes
# from the config. A build that narrows the umask only for `fixed` must fail the --config case.
first_byte_case fixed --root-password fixed
first_byte_case config --config "$WORK/dr-install-plain.conf"

# The mode is READ BACK: a filesystem that answers a wider mode for the part ISO must fail the build, must leave the
# part ISO nowhere, and must leave the older ISO and its document exactly as they were (they describe the older image).
mkdir -p "$WORK/mode-bin"
cat >"$WORK/mode-bin/stat" <<STUB
#!/bin/sh
# a mode read that yields a wider mode for the part ISO than the file has
part=0
for a in "\$@"; do
  case \$a in *.iso.part) part=1 ;; esac
done
if [ \$part = 1 ]; then echo 644; exit 0; fi
exec "$REAL_STAT" "\$@"
STUB
chmod +x "$WORK/mode-bin/stat"
OLD_PERM=$WORK/perm.iso
printf 'older iso bytes\n' >"$OLD_PERM"
printf 'older document\n' >"$OLD_PERM.credentials.md"
BUILD_RC=0
PATH="$WORK/mode-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub --out "$OLD_PERM" \
  --root-password fixed >"$WORK/readback.out" 2>"$WORK/readback.err" || BUILD_RC=$?
[ "$BUILD_RC" != 0 ] || bad "readback: a wider mode for the secret part ISO did not fail the build"
grep -qF 'not 0600' "$WORK/readback.err" \
  || bad "readback: the refusal does not name the part file's mode: $(tr '\n' ' ' <"$WORK/readback.err")"
# the refusal must name the mode it actually read, not only the mode it wanted
grep -qF 'is mode 644' "$WORK/readback.err" \
  || bad "readback: the refusal does not name the mode it read (644): $(tr '\n' ' ' <"$WORK/readback.err")"
grep -qF 'although it embeds a secret' "$WORK/readback.err" \
  || bad "readback: the refusal does not say the ISO embeds a secret: $(tr '\n' ' ' <"$WORK/readback.err")"
grep -qF 'perm.iso' "$WORK/readback.err" || bad "readback: the refusal does not name the part file"
[ "$(cat "$OLD_PERM")" = 'older iso bytes' ] || bad "readback: the previous ISO was replaced by a refused build"
[ "$(cat "$OLD_PERM.credentials.md")" = 'older document' ] || bad "readback: the previous document was disturbed by a refused build"
no_part_left readback "$WORK"
umask "$SAVED_UMASK"

# --- the credentials document never outlives the ISO it describes (review M3/m6) ------------------------------------
# The document's checksum is a fact about the ISO that is already in place, so it is computed before the document is
# written and outside any `|| ...` group: a failing sha256sum must FAIL the build instead of producing a document with an
# empty checksum. What must never happen is a document describing one image sitting beside another: so the old document
# is removed immediately before the new ISO is moved into place.
# (a) no previous output: a checksum failure leaves neither an ISO, a document, a temp document nor OUT.part.
mkdir -p "$WORK/sum-bin"
# The stub fails only for the ISO's own .part checksum (the credentials line); the base-ISO check runs earlier and must
# still pass, so this case really reaches the credentials step before failing.
cat >"$WORK/sum-bin/sha256sum" <<'STUB'
#!/bin/sh
case "$*" in *sum-new.iso.part*) exit 1 ;; esac
exec /usr/bin/sha256sum "$@"
STUB
chmod +x "$WORK/sum-bin/sha256sum"
BUILD_RC=0
PATH="$WORK/sum-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub --out "$WORK/sum-new.iso" \
  >"$WORK/sum-fails.out" 2>"$WORK/sum-fails.err" || BUILD_RC=$?
[ "$BUILD_RC" != 0 ] || bad "sum-fails: a failing sha256sum did not fail the build"
grep -q 'sha256' "$WORK/sum-fails.err" || bad "sum-fails: the failure does not name the checksum: $(tr '\n' ' ' <"$WORK/sum-fails.err")"
[ ! -e "$WORK/sum-new.iso" ] || bad "sum-fails: a refused build left an ISO"
[ ! -e "$WORK/sum-new.iso.credentials.md" ] || bad "sum-fails: a document exists although the ISO checksum could not be computed"
no_part_left sum-fails "$WORK"
# (b) a previous ISO and its document exist. A checksum failure must leave that pair exactly as it was (both describe
# the older image) and must not leave a temp document behind.
OLD_ISO=$WORK/older.iso
OLD_DOC=$OLD_ISO.credentials.md
printf 'older iso bytes\n' >"$OLD_ISO"
printf 'older document\n' >"$OLD_DOC"
cat >"$WORK/sum-bin/sha256sum" <<'STUB'
#!/bin/sh
case "$*" in *older.iso.part*) exit 1 ;; esac
exec /usr/bin/sha256sum "$@"
STUB
chmod +x "$WORK/sum-bin/sha256sum"
BUILD_RC=0
PATH="$WORK/sum-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub --out "$OLD_ISO" \
  >"$WORK/sum-fails-old.out" 2>"$WORK/sum-fails-old.err" || BUILD_RC=$?
[ "$BUILD_RC" != 0 ] || bad "sum-fails-old: a failing sha256sum did not fail the build"
[ "$(cat "$OLD_ISO")" = 'older iso bytes' ] || bad "sum-fails-old: the previous ISO was replaced by a failed build"
[ "$(cat "$OLD_DOC")" = 'older document' ] || bad "sum-fails-old: the previous document was disturbed by a failed build"
no_part_left sum-fails-old "$WORK"
for stray in "$WORK"/*.credentials.md.tmp.*; do
  [ ! -e "$stray" ] || bad "a temporary credentials document survived: $(basename "$stray")"
done
# (c) a successful build over the same --out replaces BOTH, so the pair stays consistent
build replaces-old --out "$OLD_ISO"
[ "$BUILD_RC" = 0 ] || bad "replaces-old: build failed ($(tr '\n' ' ' <"$WORK/replaces-old.err"))"
if grep -qx 'older document' "$OLD_DOC"; then bad "replaces-old: the older document survived beside the newer ISO"; fi
grep -qF "ISO sha256: $(sha256sum "$OLD_ISO" | cut -d' ' -f1)" "$OLD_DOC" \
  || bad "replaces-old: the document beside the ISO does not carry that ISO's sha256"
[ "$(stat -c %a "$OLD_DOC")" = 600 ] || bad "replaces-old: the new document mode is $(stat -c %a "$OLD_DOC"), want 600"
no_part_left replaces-old "$WORK"
# (d) a failure while the NEW document is produced leaves the older ISO AND its document exactly as they were: the old
# document may only go once its replacement is completely written, immediately before the new ISO takes its place. A
# credentials document describes one image, so losing the old one without having the new one is how a `fixed` build
# destroys the only copy of its password. Stubbed mktemp, no signal.
printf 'older iso bytes\n' >"$OLD_ISO"
printf 'older document\n' >"$OLD_DOC"
mkdir -p "$WORK/docmktemp-bin"
cat >"$WORK/docmktemp-bin/mktemp" <<'STUB'
#!/bin/sh
case "$*" in *credentials.md.tmp*) echo 'mktemp: stub failure for the credentials document' >&2; exit 1 ;; esac
exec /usr/bin/mktemp "$@"
STUB
chmod +x "$WORK/docmktemp-bin/mktemp"
BUILD_RC=0
PATH="$WORK/docmktemp-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub --out "$OLD_ISO" \
  >"$WORK/doc-fails.out" 2>"$WORK/doc-fails.err" || BUILD_RC=$?
[ "$BUILD_RC" != 0 ] || bad "doc-fails: a failing credentials-document creation did not fail the build"
grep -qF 'cannot create the credentials document' "$WORK/doc-fails.err" \
  || bad "doc-fails: the failure is not the one this case stubs: $(tr '\n' ' ' <"$WORK/doc-fails.err")"
[ "$(cat "$OLD_ISO")" = 'older iso bytes' ] || bad "doc-fails: the previous ISO was replaced by a failed build"
[ "$(cat "$OLD_DOC")" = 'older document' ] \
  || bad "doc-fails: the previous document was removed although the new one was never written, so the old ISO lost its only description"
no_part_left doc-fails "$WORK"
# (e) a failed move of the NEW document leaves no document of the older build beside the new ISO: the old document is
# removed before the new ISO appears, so it can never sit beside an image it does not describe. Without that removal the
# older document survives an interrupted build. Stubbed mv (in its own bin directory, so case (d)'s mktemp stub cannot
# mask it), no signal.
printf 'older iso bytes\n' >"$OLD_ISO"
printf 'older document\n' >"$OLD_DOC"
mkdir -p "$WORK/docmv-bin"
cat >"$WORK/docmv-bin/mv" <<'STUB'
#!/bin/sh
case "$*" in *credentials.md*) echo 'mv: stub failure for the credentials document' >&2; exit 1 ;; esac
exec /usr/bin/mv "$@"
STUB
chmod +x "$WORK/docmv-bin/mv"
BUILD_RC=0
PATH="$WORK/docmv-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub --out "$OLD_ISO" \
  >"$WORK/doc-move-fails.out" 2>"$WORK/doc-move-fails.err" || BUILD_RC=$?
[ "$BUILD_RC" != 0 ] || bad "doc-move-fails: a failing move of the credentials document did not fail the build"
grep -qF 'cannot move the credentials document into place' "$WORK/doc-move-fails.err" \
  || bad "doc-move-fails: the build did not reach the document's move, so this case proves nothing: $(tr '\n' ' ' <"$WORK/doc-move-fails.err")"
[ ! -e "$OLD_DOC" ] \
  || bad "doc-move-fails: the older document survived a build whose replacement could not be moved into place"
no_part_left doc-move-fails "$WORK"
for stray in "$WORK"/*.credentials.md.tmp.*; do
  [ ! -e "$stray" ] || bad "doc-move-fails: a temporary credentials document survived: $(basename "$stray")"
done

# --- an EMPTY config password is not a config password (review m4) -------------------------------------------------
printf 'HOSTNAME=fixture\nROOT_PASSWORD=\n' >"$WORK/dr-install-pw-empty.conf"
build empty-config-pw --out "$WORK/empty-pw.iso" --config "$WORK/dr-install-pw-empty.conf"
[ "$BUILD_RC" = 0 ] || bad "empty-config-pw: an empty ROOT_PASSWORD= was refused or broke the build ($(tr '\n' ' ' <"$WORK/empty-config-pw.err"))"
grep -qF 'Source: first boot' "$WORK/empty-pw.iso.credentials.md" \
  || bad "empty-config-pw: the document names the config's empty password as the source instead of the first boot"
printf 'HOSTNAME=fixture\nROOT_PASSWORD_HASH=\n' >"$WORK/dr-install-hash-empty.conf"
build empty-config-hash --out "$WORK/empty-hash.iso" --config "$WORK/dr-install-hash-empty.conf"
# An empty hash is not silently treated as "no password": dr-plan applies its crypt-hash rule to the value and refuses
# the config by name, so the build refuses too (loud, before anything is remastered).
[ "$BUILD_RC" != 0 ] || bad "empty-config-hash: an empty ROOT_PASSWORD_HASH= was accepted as a config password"
grep -q 'ROOT_PASSWORD_HASH is not a crypt hash' "$WORK/empty-config-hash.err" \
  || bad "empty-config-hash: the refusal does not name the hash rule: $(tr '\n' ' ' <"$WORK/empty-config-hash.err")"
[ ! -e "$WORK/empty-hash.iso.credentials.md" ] || bad "empty-config-hash: a refused build wrote a credentials document"
# the document also says a CIDATA config replaces the embedded one (dr-autoinstall:137-153)
grep -qF 'REPLACES the config embedded at build time' "$WORK/empty-pw.iso.credentials.md" \
  || bad "the credentials document does not say a CIDATA config replaces the embedded one"
# ... and what REFUSES the install instead of being skipped (review m5): a labelled medium that cannot be mounted or has
# no top-level dr-install.conf, more than one labelled medium, and a config that sets nothing. Without those sentences a
# labelled medium with no config reads as "no CIDATA config", which the document then says falls back to the embedded one.
for term in 'more than one labelled medium' 'a config that sets nothing'; do
  grep -qF -- "$term" "$WORK/empty-pw.iso.credentials.md" \
    || bad "the credentials document does not say '$term', so it still reads as if every labelled medium were used"
done

# --- the first-boot display is trixie-only (review M2) ---------------------------------------------------------------
printf 'HOSTNAME=fixture\nSUITE=bookworm\n' >"$WORK/dr-install-bookworm.conf"
build bookworm-firstboot --out "$WORK/bookworm-firstboot.iso" --config "$WORK/dr-install-bookworm.conf"
[ "$BUILD_RC" != 0 ] || bad "bookworm-firstboot: a first-boot image for an embedded SUITE=bookworm was accepted"
grep -q 'SUITE=bookworm' "$WORK/bookworm-firstboot.err" || bad "bookworm-firstboot: the refusal does not name the suite"
grep -q 'first boot' "$WORK/bookworm-firstboot.err" || bad "bookworm-firstboot: the refusal does not name the first-boot mode"
[ ! -e "$WORK/bookworm-firstboot.iso" ] || bad "bookworm-firstboot: a refused build left an ISO"
# a FIXED image is fine with the same config
build bookworm-fixed --out "$WORK/bookworm-fixed.iso" --config "$WORK/dr-install-bookworm.conf" --root-password fixed
[ "$BUILD_RC" != 0 ] && bad "bookworm-fixed: a fixed image with an embedded SUITE=bookworm was refused ($(tr '\n' ' ' <"$WORK/bookworm-fixed.err"))"
# and so is a config that sets a password (it wins at install time), with any suite
printf 'HOSTNAME=fixture\nSUITE=bookworm\nROOT_PASSWORD=s3cret\n' >"$WORK/dr-install-bookworm-pw.conf"
build bookworm-configpw --out "$WORK/bookworm-configpw.iso" --config "$WORK/dr-install-bookworm-pw.conf"
[ "$BUILD_RC" != 0 ] && bad "bookworm-configpw: a config password with SUITE=bookworm was refused ($(tr '\n' ' ' <"$WORK/bookworm-configpw.err"))"

# an unknown password mode and a non-file key path are refused by name
build bad-mode --out "$WORK/bad-mode.iso" --root-password sometimes
[ "$BUILD_RC" != 0 ] || bad "bad-mode: an invalid --root-password value was accepted"
grep -q -- '--root-password must be first-boot or fixed' "$WORK/bad-mode.err" || bad "bad-mode: the refusal does not name the accepted values"
build key-dir --out "$WORK/key-dir.iso" --root-ssh-keys "$WORK"
[ "$BUILD_RC" != 0 ] || bad "key-dir: a directory was accepted as a key file"
grep -q -- '--root-ssh-keys' "$WORK/key-dir.err" || bad "key-dir: the refusal does not name the option"

if "$HERE/build-iso.sh" --base "$WORK/base.iso" --out "$WORK/no-choice2.iso" >"$WORK/missing2.out" 2>&1; then
  echo "FAIL build without --bootloader unexpectedly succeeded" >&2
  exit 1
fi
grep -q -- '--bootloader is required' "$WORK/missing2.out"
if "$HERE/build-iso.sh" --base "$WORK/base.iso" --out "$WORK/bad-choice.iso" --bootloader zfs \
    >"$WORK/invalid.out" 2>&1; then
  echo "FAIL build with an invalid --bootloader unexpectedly succeeded" >&2
  exit 1
fi
grep -q -- '--bootloader must be grub or systemd-boot' "$WORK/invalid.out"

# --- a base ISO that already carries /dr is refused (DR-161) -------------------------------------------------------
# xorriso merges a mapped tree into the base's tree, so every /dr member the new staging tree does not overwrite survives
# from the base: an earlier build's /dr/root-authorized-keys (dr-autoinstall passes those keys to the installer while the
# new document says none) and its /dr/dr-install.conf (read as the ISO-embedded config) would be shipped by a build whose
# document describes only the new payload. The base is meant to be a stock Debian live ISO, so a root that holds /dr is
# refused before anything is created or written, and absence of /dr must follow from a successful root listing.
TREE=""
new_base_tree() { # new_base_tree LABEL: a copy of the usable base tree at $WORK/tree-LABEL, sets TREE
  TREE=$WORK/tree-$1
  rm -rf -- "$TREE"
  cp -a "$WORK/base" "$TREE"
}
base_build() { # base_build LABEL BASE [ARGS...] -> $WORK/LABEL.out, .err; sets BUILD_RC
  local label=$1 base=$2; shift 2
  BUILD_RC=0
  "$HERE/build-iso.sh" --base "$base" --bootloader grub --out "$WORK/$label.iso" "$@" \
    >"$WORK/$label.out" 2>"$WORK/$label.err" || BUILD_RC=$?
}
# A base with /dr/root-password-hash: the hash an unattended ISO stages, so a build over it may ship a password hash
# nobody chose at this build time.
new_base_tree dr-hash
mkdir -p "$TREE/dr"
# shellcheck disable=SC2016  # the literal $ of a hash shape, not a substitution
printf '%s\n' '\$6\$dr161\$notarealhash' >"$TREE/dr/root-password-hash"
xorriso -as mkisofs -R -J -o "$WORK/base-dr-hash.iso" "$TREE" >/dev/null 2>&1
base_build dr-hash "$WORK/base-dr-hash.iso" --allow-unverified
[ "$BUILD_RC" != 0 ] || bad "dr-hash: a base ISO whose /dr holds a root password hash was accepted"
grep -qF '/dr' "$WORK/dr-hash.err" || bad "dr-hash: the refusal does not name /dr: $(tr '\n' ' ' <"$WORK/dr-hash.err")"
grep -qF 'stock Debian live ISO' "$WORK/dr-hash.err" \
  || bad "dr-hash: the refusal does not say the base must be a stock Debian live ISO: $(tr '\n' ' ' <"$WORK/dr-hash.err")"
[ ! -e "$WORK/dr-hash.iso" ] || bad "dr-hash: a refused build left an ISO"
[ ! -e "$WORK/dr-hash.iso.credentials.md" ] || bad "dr-hash: a refused build wrote a credentials document"
no_part_left dr-hash "$WORK"
# A base whose /dr holds ONLY the baked root SSH keys: dr-autoinstall passes those key lines to the installer, so they
# would open root logins on the installed target while the new document says none.
new_base_tree dr-keys
mkdir -p "$TREE/dr"
printf '%s\n' "ssh-ed25519 $KEY_ED old@earlier-build" >"$TREE/dr/root-authorized-keys"
xorriso -as mkisofs -R -J -o "$WORK/base-dr-keys.iso" "$TREE" >/dev/null 2>&1
base_build dr-keys "$WORK/base-dr-keys.iso" --allow-unverified
[ "$BUILD_RC" != 0 ] || bad "dr-keys: a base ISO whose /dr holds only root-authorized-keys was accepted"
grep -qF '/dr' "$WORK/dr-keys.err" || bad "dr-keys: the refusal does not name /dr: $(tr '\n' ' ' <"$WORK/dr-keys.err")"
[ ! -e "$WORK/dr-keys.iso.credentials.md" ] || bad "dr-keys: a refused build wrote a credentials document"
# An earlier output of this script is the ordinary way a /dr-bearing base appears (--allow-unverified accepts it). A
# refusal must leave the older ISO and document at --out exactly as they are: they describe the image already installed.
cp "$WORK/default.iso" "$WORK/base-real-output.iso"
printf 'older iso bytes\n' >"$WORK/dr-old.iso"
printf 'older document\n' >"$WORK/dr-old.iso.credentials.md"
base_build dr-real "$WORK/base-real-output.iso" --out "$WORK/dr-old.iso" --allow-unverified
[ "$BUILD_RC" != 0 ] || bad "dr-real: an earlier output of build-iso.sh was accepted as --base"
grep -qF '/dr' "$WORK/dr-real.err" || bad "dr-real: the refusal does not name /dr: $(tr '\n' ' ' <"$WORK/dr-real.err")"
[ "$(cat "$WORK/dr-old.iso")" = 'older iso bytes' ] || bad "dr-real: the previous ISO was replaced by a refused build"
[ "$(cat "$WORK/dr-old.iso.credentials.md")" = 'older document' ] \
  || bad "dr-real: the previous document was disturbed by a refused build"
no_part_left dr-real "$WORK"
# An EXACT name match, not a substring: a root directory called drivers is an ordinary payload directory, not /dr.
new_base_tree drivers
mkdir -p "$TREE/drivers"
printf 'a driver\n' >"$TREE/drivers/thing.bin"
xorriso -as mkisofs -R -J -o "$WORK/base-drivers.iso" "$TREE" >/dev/null 2>&1
base_build drivers "$WORK/base-drivers.iso" --allow-unverified
[ "$BUILD_RC" = 0 ] || bad "drivers: a base whose root holds a directory 'drivers' (no 'dr') was refused ($(tr '\n' ' ' <"$WORK/drivers.err"))"
iso_member "$WORK/drivers.iso" /dr/target-bootloader "$WORK/drivers-marker" || bad "drivers: the build produced no /dr/target-bootloader"
# The name matches whatever the entry IS, not only a directory: a regular file /dr is a leftover of an earlier build
# just like the directory, xorriso keeps it (the mapped tree has no /dr file to overwrite it with), and a listing
# restricted to directories (`-find ... -type d`) would accept such a base.
new_base_tree dr-file
printf 'a leftover regular file\n' >"$TREE/dr"
xorriso -as mkisofs -R -J -o "$WORK/base-dr-file.iso" "$TREE" >/dev/null 2>&1
base_build dr-file "$WORK/base-dr-file.iso" --allow-unverified
[ "$BUILD_RC" != 0 ] || bad "dr-file: a base ISO whose root entry 'dr' is a regular file was accepted"
grep -qF 'already carries /dr' "$WORK/dr-file.err" \
  || bad "dr-file: the refusal does not say the base already carries /dr: $(tr '\n' ' ' <"$WORK/dr-file.err")"
[ ! -e "$WORK/dr-file.iso" ] || bad "dr-file: a refused build left an ISO"
[ ! -e "$WORK/dr-file.iso.credentials.md" ] || bad "dr-file: a refused build wrote a credentials document"
no_part_left dr-file "$WORK"
# A refused base creates NOTHING: the decision is made before the first mkdir, so a --scratch directory that does not
# exist yet is still absent afterwards. A base check moved below `mkdir -p "$SCRATCH_PARENT"` leaves that directory
# behind and this assertion catches it.
base_build no-create "$WORK/base-dr-hash.iso" --allow-unverified --scratch "$WORK/scratch-never-made"
[ "$BUILD_RC" != 0 ] || bad "no-create: a base ISO carrying /dr was accepted"
[ ! -e "$WORK/no-create.iso" ] || bad "no-create: a refused build left an ISO"
[ ! -e "$WORK/scratch-never-made" ] \
  || bad "no-create: a refused base created the --scratch directory $WORK/scratch-never-made, although it refuses before it creates anything"
no_part_left no-create "$WORK"
# The listing fails closed, in both directions: a listing command that fails refuses, and so does one that succeeds with
# EMPTY output. A parse that matched nothing must never be read as "the base has no /dr".
listing_stub() { # listing_stub NAME BODY: a xorriso stub that handles only the base root listing (args carry -find)
  mkdir -p "$WORK/$1-bin"
  cat >"$WORK/$1-bin/xorriso" <<STUB
#!/bin/sh
case "\$*" in
  *-find*)
$2
    ;;
esac
exec "$REAL_XORRISO" "\$@"
STUB
  chmod +x "$WORK/$1-bin/xorriso"
}
listing_stub list-fail "echo 'xorriso: stub failure for the base root listing' >&2; exit 1"
BUILD_RC=0
PATH="$WORK/list-fail-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub \
  --out "$WORK/list-fail.iso" >"$WORK/list-fail.out" 2>"$WORK/list-fail.err" || BUILD_RC=$?
[ "$BUILD_RC" != 0 ] || bad "list-fail: a failing base root listing did not fail the build"
# the exit status itself is the reason here: the `/boot` guard below cannot stand in for it, because a listing that FAILS
# is not the same fact as a listing that succeeds and parses to nothing
grep -qF 'could not be listed' "$WORK/list-fail.err" \
  || bad "list-fail: the refusal does not say the base could not be listed: $(tr '\n' ' ' <"$WORK/list-fail.err")"
grep -qF 'xorriso failed on -indev' "$WORK/list-fail.err" \
  || bad "list-fail: the refusal does not name the failing listing command: $(tr '\n' ' ' <"$WORK/list-fail.err")"
[ ! -e "$WORK/list-fail.iso" ] || bad "list-fail: a refused build left an ISO"
[ ! -e "$WORK/list-fail.iso.credentials.md" ] || bad "list-fail: a refused build wrote a credentials document"
no_part_left list-fail "$WORK"
listing_stub list-empty "exit 0"
BUILD_RC=0
PATH="$WORK/list-empty-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub \
  --out "$WORK/list-empty.iso" >"$WORK/list-empty.out" 2>"$WORK/list-empty.err" || BUILD_RC=$?
[ "$BUILD_RC" != 0 ] || bad "list-empty: an empty base root listing was read as a base without /dr"
grep -qF 'could not be listed' "$WORK/list-empty.err" \
  || bad "list-empty: the refusal does not say the base could not be listed: $(tr '\n' ' ' <"$WORK/list-empty.err")"
grep -qF 'does not name /boot' "$WORK/list-empty.err" \
  || bad "list-empty: the refusal is not the parse guard (it does not say the listing names no /boot): $(tr '\n' ' ' <"$WORK/list-empty.err")"
[ ! -e "$WORK/list-empty.iso" ] || bad "list-empty: a refused build left an ISO"
no_part_left list-empty "$WORK"

# --- a listing LARGER than the pipe buffer: the decision must not depend on printf's write timing -------------------
# `grep -q` exits at its first match. Under `set -o pipefail` a `printf` that is still writing the rest of a large listing
# then gets SIGPIPE, the pipeline reports that (non-zero) status although grep matched, and the `if` reads it as "no
# match". That is one shape and two outcomes: a base carrying /dr would be ACCEPTED, and a stock base whose /boot is the
# last line would be REFUSED. Both listings below are about 1 MB, far over any pipe buffer, so the timing is not a race
# here: /dr first with /boot last must be refused for /dr, /boot first with the filler behind it must be built.
listing_stub list-big-dr "echo /dr; awk 'BEGIN { s = \"\"; while (length(s) < 100) s = s \"x\"; for (i = 0; i < 10000; ++i) print s }'; echo /boot; exit 0"
BUILD_RC=0
PATH="$WORK/list-big-dr-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub \
  --out "$WORK/list-big-dr.iso" >"$WORK/list-big-dr.out" 2>"$WORK/list-big-dr.err" || BUILD_RC=$?
[ "$BUILD_RC" != 0 ] || bad "list-big-dr: a base ISO whose root listing names /dr (first, in a listing larger than the pipe buffer) was accepted"
grep -qF 'already carries /dr' "$WORK/list-big-dr.err" \
  || bad "list-big-dr: the refusal does not say the base already carries /dr: $(tr '\n' ' ' <"$WORK/list-big-dr.err")"
[ ! -e "$WORK/list-big-dr.iso" ] || bad "list-big-dr: a refused build left an ISO"
[ ! -e "$WORK/list-big-dr.iso.credentials.md" ] || bad "list-big-dr: a refused build wrote a credentials document"
no_part_left list-big-dr "$WORK"
listing_stub list-big-good "echo /boot; awk 'BEGIN { s = \"\"; while (length(s) < 100) s = s \"x\"; for (i = 0; i < 10000; ++i) print s }'; exit 0"
BUILD_RC=0
PATH="$WORK/list-big-good-bin:$PATH" "$HERE/build-iso.sh" --base "$WORK/base.iso" --bootloader grub \
  --out "$WORK/list-big-good.iso" >"$WORK/list-big-good.out" 2>"$WORK/list-big-good.err" || BUILD_RC=$?
[ "$BUILD_RC" = 0 ] || bad "list-big-good: a stock base whose root listing is larger than the pipe buffer (/boot first) was refused ($(tr '\n' ' ' <"$WORK/list-big-good.err"))"
[ -e "$WORK/list-big-good.iso" ] || bad "list-big-good: the build left no ISO"
iso_member "$WORK/list-big-good.iso" /dr/target-bootloader "$WORK/list-big-good-marker" \
  || bad "list-big-good: the build produced no /dr/target-bootloader"
no_part_left list-big-good "$WORK"

[ "$BAD" = 0 ] || exit 1
echo "test-build-iso: OK"
