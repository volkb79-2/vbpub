#!/usr/bin/env bash
# The CIDATA config image is a credential: it carries dr-install.conf, a config that may set ROOT_PASSWORD in clear
# text. This test proves what iso/build-cidata.sh guarantees about it, the same guarantee iso/build-iso.sh gives its
# ISO (DR-156 applied to the physical-host path): the image is created 0600 from its first byte, inside a fresh 0700
# directory beside --out, its finished mode is read back and anything but 0600 refuses, a failed build leaves an older
# file at --out untouched and no part file, and the exit trap removes only what the build created itself.
#
# Failures are collected instead of stopping the file, so one run names every broken guarantee. Every case runs under an
# explicit `umask 022`: a build that merely inherits a narrow umask from whoever started the test cannot pass here. The
# whole test works inside its own mktemp -d, and every build gets its own TMPDIR subdirectory so a leftover temp tree is
# visible.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
BAD=0
bad() { echo "FAIL $*" >&2; BAD=1; }

CONF=$WORK/dr-install.conf
printf 'HOSTNAME=fixture\nROOT_PASSWORD=s3cret\n' >"$CONF"
TMPDIR_TREE=$WORK/tmp
mkdir -p "$TMPDIR_TREE"
REAL_XORRISO=$(command -v xorriso)
REAL_STAT=$(command -v stat)
REAL_MV=$(command -v mv)
REAL_MKTEMP=$(command -v mktemp)

SAVED_UMASK=$(umask)
umask 022

no_part_left() { # no_part_left LABEL DIR: no part image and no private build directory survives beside the output
  local label=$1 dir=$2 stray
  for stray in "$dir"/*.part; do
    [ -e "$stray" ] || continue
    bad "$label: a part image survived beside the output: $(basename "$stray")"
  done
  for stray in "$dir"/.dr-cidata.*; do
    [ -e "$stray" ] || continue
    bad "$label: a private build directory survived beside the output: $(basename "$stray")"
  done
}
no_tmp_left() { # no_tmp_left LABEL: the TMPDIR subdirectory the build was given holds nothing afterwards
  local label=$1 left
  left=$(find "$TMPDIR_TREE" -mindepth 1 -print 2>/dev/null | head -n 5 | tr '\n' ' ')
  [ -z "$left" ] || bad "$label: the build left something in its TMPDIR: $left"
}
cdbuild() { # cdbuild LABEL [ARGS...] -> $WORK/LABEL.out/.err; sets CDBUILD_RC
  local label=$1; shift
  # called from a condition, so a refused build reports its status instead of ending the test under set -e
  CDBUILD_RC=0
  TMPDIR="$TMPDIR_TREE" "$HERE/build-cidata.sh" --config "$CONF" "$@" \
    >"$WORK/$label.out" 2>"$WORK/$label.err" || CDBUILD_RC=$?
}
cd_member() { # cd_member IMAGE MEMBER OUT -> exit 0 when the member was extracted
  xorriso -osirrox on -indev "$1" -extract "$2" "$3" >/dev/null 2>&1
}
older_at() { # older_at LABEL PATH TEXT: an older file at --out a failed build must not touch
  printf '%s\n' "$3" >"$2"
  chmod 644 "$2"
}

# --- the success case: the image is 0600, carries the config byte for byte, and leaves nothing behind ----------------
SUCCESS=$WORK/success
mkdir -p "$SUCCESS"
cdbuild success --out "$SUCCESS/cidata.img"
[ "$CDBUILD_RC" = 0 ] || bad "success: build failed ($(tr '\n' ' ' <"$WORK/success.err"))"
[ -f "$SUCCESS/cidata.img" ] || bad "success: the build wrote no image"
[ "$(stat -c %a "$SUCCESS/cidata.img")" = 600 ] \
  || bad "success: the image mode is $(stat -c %a "$SUCCESS/cidata.img" 2>/dev/null), want 600 under a caller's umask 022"
cd_member "$SUCCESS/cidata.img" /dr-install.conf "$WORK/success.conf" || bad "success: no /dr-install.conf in the image"
cmp -s "$CONF" "$WORK/success.conf" || bad "success: /dr-install.conf differs from the input config"

# --- ONE medium carries BOTH: the install config and cloud-init's NoCloud seed, at the image's TOP LEVEL ---------------
# dr-autoinstall reads dr-install.conf from the medium's top level and cloud-init reads user-data/meta-data from the
# medium's top level: the same stick serves both, so both must be there, named exactly, unrenamed.
USER_DATA=$WORK/seed-user-data
META_DATA=$WORK/seed-meta-data
cat >"$USER_DATA" <<'SEED'
#cloud-config
bootcmd:
  - [ sh, -c, "test -e /etc/dr-installed || exit 1" ]
runcmd:
  - [ sh, -c, "echo this is the operator's own command" ]
SEED
printf 'instance-id: iid-l2\nlocal-hostname: host-l2\n' >"$META_DATA"
BOTH=$WORK/both
mkdir -p "$BOTH"
cdbuild both --out "$BOTH/cidata.img" --user-data "$USER_DATA" --meta-data "$META_DATA"
[ "$CDBUILD_RC" = 0 ] || bad "both: build failed ($(tr '\n' ' ' <"$WORK/both.err"))"
[ -f "$BOTH/cidata.img" ] || bad "both: the build wrote no image"
[ "$(stat -c %a "$BOTH/cidata.img")" = 600 ] \
  || bad "both: the image mode is $(stat -c %a "$BOTH/cidata.img" 2>/dev/null), want 600 (a user-data can hold a password hash)"
for member in dr-install.conf user-data meta-data; do
  cd_member "$BOTH/cidata.img" "/$member" "$WORK/both.$member" \
    || bad "both: the medium carries no /$member at its top level"
done
cmp -s "$CONF" "$WORK/both.dr-install.conf" || bad "both: /dr-install.conf differs from the input config"
cmp -s "$USER_DATA" "$WORK/both.user-data" || bad "both: /user-data differs from the input file"
cmp -s "$META_DATA" "$WORK/both.meta-data" || bad "both: /meta-data differs from the input file"
# the members are files at the TOP LEVEL, not wrapped in a directory: cloud-init looks for /user-data on the medium
top=$(xorriso -osirrox on -indev "$BOTH/cidata.img" -find / -maxdepth 1 -type f 2>/dev/null | tr -d "'" | sed 's#^/##' | LC_ALL=C sort | tr '\n' ' ')
[ "$top" = "dr-install.conf meta-data user-data " ] \
  || bad "both: the medium's top-level files are '$top', want exactly the three names"
no_part_left both "$BOTH"
no_tmp_left both

# --- NOTHING validates the seed: these bytes are not this product's, so no rule of dr-plan or dr-install.conf applies to
# them -----------------------------------------------------------------------------------------------------------------------------
# The medium is an install config first (dr-plan --check-config sees dr-install.conf and nothing else), and cloud-init is
# the only reader of the two seed files. A build that grew a seed check of its own would refuse a perfectly good seed for
# a reason this product is not entitled to have, and one that it only half checks would be a false certification. The
# test is that a seed dr-plan refuses on several counts still images byte for byte: an unknown key (the first refusal),
# a duplicate key, a value with a non-ASCII byte, a line the yaml/jinja shape of cloud-init does not share, and a
# `ROOT_PASSWORD` in clear text, which is ordinary in a config and meaningless in a seed.
BADSEED=$WORK/hostile-user-data
printf 'ROOT_PASSWORD=leaked\nUNKNOWN_KEY=1\nUNKNOWN_KEY=2\nHOSTNAME=h\xc3\xa9\n# {{ jinja }}\n' >"$BADSEED"
BADMETA=$WORK/hostile-meta-data
printf 'instance-id: x\nlocal-hostname: y\n' >"$BADMETA"
HOSTILE=$WORK/hostile
mkdir -p "$HOSTILE"
cdbuild hostile --out "$HOSTILE/cidata.img" --user-data "$BADSEED" --meta-data "$BADMETA"
[ "$CDBUILD_RC" = 0 ] \
  || bad "hostile: the build refused a seed that only fails the INSTALL CONFIG rules ($(tr '\n' ' ' <"$WORK/hostile.err")); a seed is cloud-init's, not this product's, so nothing here may validate it"
cd_member "$HOSTILE/cidata.img" /user-data "$WORK/hostile.user-data" || bad "hostile: no /user-data in the image"
cmp -s "$BADSEED" "$WORK/hostile.user-data" \
  || bad "hostile: /user-data differs from the input file; the seed must be imaged byte for byte, never parsed and rewritten"
no_part_left hostile "$HOSTILE"
no_tmp_left hostile

# --- the seed options are OPTIONAL: without them the medium is exactly what it was before -----------------------------
# A build with no --user-data/--meta-data is the install-only medium this product has always shipped. A file list that
# grew a seed member, or one that lost the config, has to fail here.
PLAIN=$WORK/plain
mkdir -p "$PLAIN"
cdbuild plain --out "$PLAIN/cidata.img"
[ "$CDBUILD_RC" = 0 ] || bad "plain: build failed ($(tr '\n' ' ' <"$WORK/plain.err"))"
top=$(xorriso -osirrox on -indev "$PLAIN/cidata.img" -find / -maxdepth 1 -type f 2>/dev/null | tr -d "'" | sed 's#^/##' | LC_ALL=C sort | tr '\n' ' ')
[ "$top" = "dr-install.conf " ] \
  || bad "plain: a build with no seed options carries '$top', want exactly 'dr-install.conf'"
no_part_left plain "$PLAIN"
no_tmp_left plain

# --- only one of the two seed files is allowed: cloud-init needs both, and half a seed is a defect -------------------
ONEHALF=$WORK/onehalf
mkdir -p "$ONEHALF"
cdbuild onehalf --out "$ONEHALF/cidata.img" --user-data "$USER_DATA"
[ "$CDBUILD_RC" != 0 ] || bad "onehalf: a build with --user-data and no --meta-data succeeded (cloud-init needs both names)"
grep -Fq -- '--meta-data' "$WORK/onehalf.err" \
  || bad "onehalf: the refusal does not name --meta-data: $(tr '\n' ' ' <"$WORK/onehalf.err")"
[ ! -e "$ONEHALF/cidata.img" ] || bad "onehalf: a refused build left an image at --out"

# --- a seed path that is a symlink, a directory or unreadable is refused BY NAME -------------------------------------
# The seed files are credentials now (a user-data may carry a password hash or a provider token), so the build never
# follows a link, never images a directory, and never reads a file it cannot read.
MISSING=$WORK/no-such-seed
cdbuild missing-user-data --out "$WORK/missing.img" --user-data "$MISSING" --meta-data "$META_DATA"
[ "$CDBUILD_RC" != 0 ] || bad "missing-user-data: a build with a nonexistent --user-data succeeded"
grep -Fq -- "$MISSING" "$WORK/missing-user-data.err" \
  || bad "missing-user-data: the refusal does not name the path: $(tr '\n' ' ' <"$WORK/missing-user-data.err")"
SYMLINK=$WORK/link-user-data
ln -s "$USER_DATA" "$SYMLINK"
cdbuild symlink-user-data --out "$WORK/link.img" --user-data "$SYMLINK" --meta-data "$META_DATA"
[ "$CDBUILD_RC" != 0 ] || bad "symlink-user-data: a build followed a symlink as --user-data"
grep -Fq -- "$SYMLINK" "$WORK/symlink-user-data.err" \
  || bad "symlink-user-data: the refusal does not name the link: $(tr '\n' ' ' <"$WORK/symlink-user-data.err")"
DIRSEED=$WORK/dir-seed
mkdir -p "$DIRSEED"
cdbuild dir-user-data --out "$WORK/dir.img" --user-data "$DIRSEED" --meta-data "$META_DATA"
[ "$CDBUILD_RC" != 0 ] || bad "dir-user-data: a build imaged a directory as --user-data"
grep -Fq -- "$DIRSEED" "$WORK/dir-user-data.err" \
  || bad "dir-user-data: the refusal does not name the directory: $(tr '\n' ' ' <"$WORK/dir-user-data.err")"
# dr-autoinstall finds the config medium by the CIDATA label and by nothing else, so one wrong -V on the writer makes
# the whole image useless on the physical host while every other assertion here still passes.
VOLID=$(xorriso -indev "$SUCCESS/cidata.img" -pvd_info 2>/dev/null \
  | awk '/^Volume Id[[:space:]]*:/ { sub(/^Volume Id[[:space:]]*:[[:space:]]*/, ""); print }')
[ "$VOLID" = CIDATA ] \
  || bad "success: the image's volume label is '$VOLID', want exactly CIDATA (dr-autoinstall finds the medium by that label only)"
# Two tools answer two different questions, and both are needed for the ONE stick: `xorriso -pvd_info` above reports the
# ISO's own primary-volume-descriptor field, which is what the writer set; `blkid` reports what a BLOCK-DEVICE probe reads
# off the finished bytes, the labelled filesystem dr-autoinstall actually mounts. A defect in the published PVD against
# the real volume header would leave -pvd_info green and blkid empty. cloud-init's NoCloud datasource reads only a vfat
# or ISO9660 volume, so the TYPE is asserted too: an image that stopped being ISO9660 keeps its label and loses its seed
# silently (DR-184). blkid needs no root for a regular file.
BLKID_TYPE=$(blkid -o export "$SUCCESS/cidata.img" 2>/dev/null | sed -n 's/^TYPE=//p')
[ "$BLKID_TYPE" = iso9660 ] \
  || bad "success: blkid reads the finished image's filesystem TYPE as '$BLKID_TYPE', want 'iso9660' (cloud-init's NoCloud datasource reads a seed from vfat or iso9660 only; -pvd_info reports the label the writer set and not the filesystem type)"
BLKID_LABEL=$(blkid -o export "$SUCCESS/cidata.img" 2>/dev/null | sed -n 's/^LABEL=//p')
[ "$BLKID_LABEL" = CIDATA ] \
  || bad "success: blkid reads the image's LABEL as '$BLKID_LABEL', want exactly CIDATA (a block-device probe is what dr-autoinstall's listing sees)"
no_part_left success "$SUCCESS"
no_tmp_left success

# --- an older, wider file at --out is replaced by the new image, which is 0600 -------------------------------------
OVER=$WORK/over
mkdir -p "$OVER"
older_at over "$OVER/cidata.img" 'older image bytes'
cdbuild over --out "$OVER/cidata.img"
[ "$CDBUILD_RC" = 0 ] || bad "over: build failed ($(tr '\n' ' ' <"$WORK/over.err"))"
[ "$(stat -c %a "$OVER/cidata.img")" = 600 ] \
  || bad "over: the replaced image mode is $(stat -c %a "$OVER/cidata.img" 2>/dev/null), want 600 (a rename carries the new file's mode)"
no_part_left over "$OVER"
no_tmp_left over

# --- the mode exists at the FIRST BYTE and inside a private directory beside --out ---------------------------------
# A stub in front of the writer runs the real xorriso and records, BEFORE the build continues, the mode of the file it
# produced, the mode of that file's directory and both paths. The output directory is explicitly 755: a build that writes
# <--out>.part straight beside --out, or in a directory that only inherits the test's own mode, cannot pass both the
# directory-mode and the directory-path assertion.
mkdir -p "$WORK/writer-bin"
cat >"$WORK/writer-bin/xorriso" <<STUB
#!/bin/sh
# runs the real writer, then records what the WRITER created (the image, its directory and both paths) before the build
# continues: line 1 file mode, line 2 directory mode, line 3 file path, line 4 directory path
"$REAL_XORRISO" "\$@"
rc=\$?
outfile=""
prev=""
for a in "\$@"; do
  if [ "\$prev" = -o ]; then outfile=\$a; fi
  prev=\$a
done
if [ "\$rc" = 0 ] && [ -n "\$outfile" ] && [ -e "\$outfile" ]; then
  "$REAL_STAT" -c %a "\$outfile" >"\$WRITER_RECORD"
  "$REAL_STAT" -c %a "\$(dirname "\$outfile")" >>"\$WRITER_RECORD"
  printf '%s\n' "\$outfile" >>"\$WRITER_RECORD"
  printf '%s\n' "\$(dirname "\$outfile")" >>"\$WRITER_RECORD"
fi
exit \$rc
STUB
chmod +x "$WORK/writer-bin/xorriso"
FIRST_DIR=$WORK/first-byte
mkdir -p "$FIRST_DIR"
chmod 755 "$FIRST_DIR" || bad "first-byte: cannot set 755 on the case's output directory"
[ "$(stat -c %a "$FIRST_DIR")" = 755 ] \
  || bad "first-byte: the case's output directory is $(stat -c %a "$FIRST_DIR"), not 755, so this case could not prove the build made its own private directory"
FIRST_NAME=cidata-owner.img
FIRST_RECORD=$WORK/first-byte.record
CDBUILD_RC=0
PATH="$WORK/writer-bin:$PATH" WRITER_RECORD="$FIRST_RECORD" TMPDIR="$TMPDIR_TREE" \
  "$HERE/build-cidata.sh" --config "$CONF" --out "$FIRST_DIR/$FIRST_NAME" \
  >"$WORK/first-byte.out" 2>"$WORK/first-byte.err" || CDBUILD_RC=$?
[ "$CDBUILD_RC" = 0 ] || bad "first-byte: build failed ($(tr '\n' ' ' <"$WORK/first-byte.err"))"
if [ -f "$FIRST_RECORD" ]; then
  file_mode=$(sed -n 1p "$FIRST_RECORD")
  dir_mode=$(sed -n 2p "$FIRST_RECORD")
  part_path=$(sed -n 3p "$FIRST_RECORD")
  part_dir=$(sed -n 4p "$FIRST_RECORD")
  [ "$file_mode" = 600 ] \
    || bad "first-byte: the writer created the image mode $file_mode, want 600 (a mode set only after the writer returned must fail this case)"
  [ "$dir_mode" = 700 ] \
    || bad "first-byte: the writer's directory is mode $dir_mode, want 700 (a build with no private directory, or one that inherits its directory's mode, must fail this case)"
  [ "$part_dir" != "$FIRST_DIR" ] \
    || bad "first-byte: the writer wrote the part image straight into the --out directory $FIRST_DIR instead of a private directory inside it"
  [ "$(dirname "$part_dir")" = "$FIRST_DIR" ] \
    || bad "first-byte: the writer's private directory $part_dir is not inside the --out directory $FIRST_DIR (a directory elsewhere makes the final move a copy)"
  [ "$(basename "$part_path")" = "$FIRST_NAME.part" ] \
    || bad "first-byte: the part image is named $(basename "$part_path"), want $FIRST_NAME.part"
else
  bad "first-byte: the writer stub never recorded anything (no part image was written)"
fi
no_part_left first-byte "$FIRST_DIR"
no_tmp_left first-byte

# --- the mode is READ BACK: a filesystem that answers a wider mode must fail the build -----------------------------
# The stat stub answers 644 for the part image only, so the base/config checks and the final size line are unaffected. The
# older image and document at --out belong to an older build and must stay exactly as they are; nothing may be left beside
# them and the temp tree must be gone.
mkdir -p "$WORK/mode-bin"
cat >"$WORK/mode-bin/stat" <<STUB
#!/bin/sh
# a mode read that yields a wider mode for the part image than the file has
part=0
for a in "\$@"; do
  case \$a in *.part) part=1 ;; esac
done
if [ \$part = 1 ]; then echo 644; exit 0; fi
exec "$REAL_STAT" "\$@"
STUB
chmod +x "$WORK/mode-bin/stat"
READ=$WORK/readback
mkdir -p "$READ"
older_at readback "$READ/cidata.img" 'older image bytes'
printf 'older document\n' >"$READ/keep-me"
CDBUILD_RC=0
PATH="$WORK/mode-bin:$PATH" TMPDIR="$TMPDIR_TREE" \
  "$HERE/build-cidata.sh" --config "$CONF" --out "$READ/cidata.img" \
  >"$WORK/readback.out" 2>"$WORK/readback.err" || CDBUILD_RC=$?
[ "$CDBUILD_RC" != 0 ] || bad "readback: a wider mode for the credential image did not fail the build"
grep -qF 'is mode 644' "$WORK/readback.err" \
  || bad "readback: the refusal does not name the mode it read (644): $(tr '\n' ' ' <"$WORK/readback.err")"
grep -qF 'not 0600' "$WORK/readback.err" \
  || bad "readback: the refusal does not name the mode it wanted (0600): $(tr '\n' ' ' <"$WORK/readback.err")"
[ "$(cat "$READ/cidata.img")" = 'older image bytes' ] || bad "readback: the previous image was replaced by a refused build"
no_part_left readback "$READ"
no_tmp_left readback

# --- a writer that fails leaves no part file and does not touch an older image at --out ------------------------------
mkdir -p "$WORK/wfail-bin"
cat >"$WORK/wfail-bin/xorriso" <<'STUB'
#!/bin/sh
# a writer that writes some bytes and then fails
for a in "$@"; do
  case $prev in -o) printf 'half an image\n' >"$a" ;; esac
  prev=$a
done
echo 'xorriso: stub failure' >&2
exit 1
STUB
chmod +x "$WORK/wfail-bin/xorriso"
WFAIL=$WORK/wfail
mkdir -p "$WFAIL"
older_at wfail "$WFAIL/cidata.img" 'older image bytes'
CDBUILD_RC=0
PATH="$WORK/wfail-bin:$PATH" TMPDIR="$TMPDIR_TREE" \
  "$HERE/build-cidata.sh" --config "$CONF" --out "$WFAIL/cidata.img" \
  >"$WORK/wfail.out" 2>"$WORK/wfail.err" || CDBUILD_RC=$?
[ "$CDBUILD_RC" != 0 ] || bad "wfail: a failing writer did not fail the build"
grep -qF 'xorriso failed' "$WORK/wfail.err" || bad "wfail: the failure does not say the writer failed: $(tr '\n' ' ' <"$WORK/wfail.err")"
[ "$(cat "$WFAIL/cidata.img")" = 'older image bytes' ] || bad "wfail: the previous image was replaced by a failed build"
no_part_left wfail "$WFAIL"
no_tmp_left wfail

# --- a file that was already at <out>.part is not this build's to remove, after a success and after a failure (m1) ---
# The build creates its part image inside its own private directory, so a file at <--out>.part belongs to somebody else.
# A case for the success path alone would pass a `rm -f "$OUT.part"` in the build; a failing build reaches that line
# too, so both are covered here.
PARTKEEP=$WORK/partkeep
mkdir -p "$PARTKEEP"
printf 'a foreign part file\n' >"$WORK/partkeep.want"
cp "$WORK/partkeep.want" "$PARTKEEP/cidata.img.part"
cdbuild partkeep --out "$PARTKEEP/cidata.img"
[ "$CDBUILD_RC" = 0 ] || bad "partkeep: build failed ($(tr '\n' ' ' <"$WORK/partkeep.err"))"
cmp -s "$WORK/partkeep.want" "$PARTKEEP/cidata.img.part" \
  || bad "partkeep: a successful build changed a file it did not create at <out>.part"
no_tmp_left partkeep
PARTFAIL=$WORK/partfail
mkdir -p "$PARTFAIL"
cp "$WORK/partkeep.want" "$PARTFAIL/cidata.img.part"
printf 'an older image\n' >"$PARTFAIL/cidata.img"
CDBUILD_RC=0
PATH="$WORK/wfail-bin:$PATH" TMPDIR="$TMPDIR_TREE" \
  "$HERE/build-cidata.sh" --config "$CONF" --out "$PARTFAIL/cidata.img" \
  >"$WORK/partfail.out" 2>"$WORK/partfail.err" || CDBUILD_RC=$?
[ "$CDBUILD_RC" != 0 ] || bad "partfail: a failing writer did not fail the build"
cmp -s "$WORK/partkeep.want" "$PARTFAIL/cidata.img.part" \
  || bad "partfail: a failed build changed a file it did not create at <out>.part"
[ "$(cat "$PARTFAIL/cidata.img")" = 'an older image' ] || bad "partfail: the previous image was replaced by a failed build"
no_tmp_left partfail

# --- a failure after the writer (the move into place) leaves no part file and an older image untouched ---------------
mkdir -p "$WORK/mv-bin"
cat >"$WORK/mv-bin/mv" <<STUB
#!/bin/sh
case "\$*" in *part*) echo 'mv: stub failure for the image' >&2; exit 1 ;; esac
exec "$REAL_MV" "\$@"
STUB
chmod +x "$WORK/mv-bin/mv"
MVFAIL=$WORK/mvfail
mkdir -p "$MVFAIL"
older_at mvfail "$MVFAIL/cidata.img" 'older image bytes'
CDBUILD_RC=0
PATH="$WORK/mv-bin:$PATH" TMPDIR="$TMPDIR_TREE" \
  "$HERE/build-cidata.sh" --config "$CONF" --out "$MVFAIL/cidata.img" \
  >"$WORK/mvfail.out" 2>"$WORK/mvfail.err" || CDBUILD_RC=$?
[ "$CDBUILD_RC" != 0 ] || bad "mvfail: a failing move into place did not fail the build"
[ "$(cat "$MVFAIL/cidata.img")" = 'older image bytes' ] || bad "mvfail: the previous image was replaced by a failed build"
no_part_left mvfail "$MVFAIL"
no_tmp_left mvfail

# --- the exit trap removes only what this run created ---------------------------------------------------------------
# A caller with an exported CIDATA_STAGE (the private image directory) must never lose that directory to a failing build.
# The mktemp stub fails only for the temp-tree template (`<TMPDIR>/cidata.XXXXXX`); a build that reads its own directory
# out of the caller's environment would remove the sentinel instead of dying at the temp tree.
mkdir -p "$WORK/trap-bin"
cat >"$WORK/trap-bin/mktemp" <<STUB
#!/bin/sh
for a in "\$@"; do
  case \$a in
    */cidata.XXXXXX) echo 'mktemp: stub failure for the temp tree' >&2; exit 1 ;;
  esac
done
exec "$REAL_MKTEMP" "\$@"
STUB
chmod +x "$WORK/trap-bin/mktemp"
export CIDATA_STAGE="$WORK/sentinel-cidata-stage"
mkdir -p "$CIDATA_STAGE"
printf 'caller data\n' >"$CIDATA_STAGE/keep-me"
TRAPDIR=$WORK/trap
mkdir -p "$TRAPDIR"
CDBUILD_RC=0
PATH="$WORK/trap-bin:$PATH" TMPDIR="$TMPDIR_TREE" \
  "$HERE/build-cidata.sh" --config "$CONF" --out "$TRAPDIR/cidata.img" \
  >"$WORK/trap.out" 2>"$WORK/trap.err" || CDBUILD_RC=$?
[ "$CDBUILD_RC" != 0 ] || bad "trap-sentinel: a failing mktemp for the temp tree did not fail the build"
grep -qF 'stub failure for the temp tree' "$WORK/trap.err" \
  || bad "trap-sentinel: the build did not fail at the temp tree, so this case proves nothing: $(tr '\n' ' ' <"$WORK/trap.err")"
[ -d "$CIDATA_STAGE" ] \
  || bad "trap-sentinel: the failing build removed the caller's CIDATA_STAGE directory $CIDATA_STAGE, which it never created"
[ -f "$CIDATA_STAGE/keep-me" ] \
  || bad "trap-sentinel: the caller's file inside CIDATA_STAGE was removed by a build that never wrote there"
unset CIDATA_STAGE
no_part_left trap-sentinel "$TRAPDIR"
no_tmp_left trap-sentinel

umask "$SAVED_UMASK"
[ "$BAD" = 0 ] || exit 1
echo "test-build-cidata: OK"
