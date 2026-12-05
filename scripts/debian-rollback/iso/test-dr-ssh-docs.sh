#!/usr/bin/env bash
# Offline test that the SSH face of the installer is documented where an adopter looks.
#
# The rule this guards (estate doctrine, "User-facing docs are part of the change"): a capability is not shipped when
# its code is green; a public key, option, flag, marker or file name that a consumer must type must appear in the
# documents, and a document that links to another must resolve. Written as a test so it can go red, because "we will
# remember to update the docs" is the check that cannot fail.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT=$(cd "$HERE/.." && pwd)
README=$ROOT/README.md
TODO=$ROOT/TODO.md
ARCH=$ROOT/docs/INSTALLATION-ARCHITECTURE.md
GUIDE=$ROOT/docs/DESIGN-GUIDE.md
BACKLOG=$ROOT/KNOWN_ISSUES_TODO_BACKLOG.md
ARCHIVE=$ROOT/archive/2026-Q4.md
DOCS=("$README" "$TODO" "$ARCH" "$GUIDE" "$BACKLOG")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
fail=0
cases=0
bad() { echo "FAIL $*"; fail=1; }

# --- every closed public vocabulary a consumer must type appears in the docs
# The value is the exact string; the list is what P-rollback-31b introduced (keys, pins, the no-password drop-in)
# plus what P-rollback-cred added (build-time credentials, the document, the first-boot password).
for term in \
  ROOT_SSH_AUTHORIZED_KEY \
  --root-ssh-authorized-key \
  --root-ssh-authorized-key-file \
  DR-AUTOINSTALL-HOSTKEY \
  iso/dr-parse-hostkeys \
  '/root/.ssh/authorized_keys' \
  PasswordAuthentication \
  KbdInteractiveAuthentication \
  PermitRootLogin \
  00-dr-no-password.conf \
  --root-ssh-keys \
  --root-password \
  --root-password-first-boot \
  root-password-mode \
  root-password-hash \
  root-authorized-keys \
  .credentials.md \
  DR-AUTOINSTALL-ROOT-PASSWORD \
  dr-firstboot-password \
  dr-firstboot-password.service \
  /run/issue.d \
  /etc/dr-firstboot-password.pending \
  /etc/profile.d/dr-firstboot-password.sh \
  ROOT_GIB \
  --root-gib; do
  cases=$((cases + 1))
  found=0
  for doc in "${DOCS[@]}"; do
    [ ! -f "$doc" ] || grep -Fq -- "$term" "$doc" || continue
    found=1
    break
  done
  [ "$found" = 1 ] || bad "no document states '$term'"
done

# --- the first-boot facts an operator has to act on are stated, not implied
# The suite the display needs, the console that also shows it, the advice after the first login, and the two ways the
# drop-in can be defeated (all from the series review of P-rollback-cred).
for term in \
  'trixie' \
  'serial console' \
  'passwd' \
  'Match' \
  'sorts before' \
  'replaces'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" || bad "docs/INSTALLATION-ARCHITECTURE.md lacks '$term'"
done
# and the first-boot flag survives the generator until the first interactive root login
cases=$((cases + 1))
grep -Fq 'does not remove the flag' "$ARCH" \
  || bad "the architecture page does not say that the generator keeps the first-boot flag"
cases=$((cases + 1))
grep -Fq 'interactive root' "$ARCH" \
  || bad "the architecture page does not say the first INTERACTIVE root login removes the shown password"

# --- what a password set BEFORE that login means is stated, and so is what the console can do before the first boot
# r4: a password set without an interactive root login is overwritten at the next boot while the flag exists.
for term in \
  'log in interactively first' \
  'is overwritten at the next boot'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" || bad "docs/INSTALLATION-ARCHITECTURE.md does not tell the operator '$term' (r4)"
done
cases=$((cases + 1))
grep -Fq 'must remove the first-boot flag' "$BACKLOG" \
  || bad "DR-154 does not require a later password-setting step to remove the first-boot flag (r4)"
# r5: before the first boot root's password is locked, so only a baked SSH key gets in - the console cannot log in yet
# either, and the first login sets no password. The unproven 0700 claim is gone with it.
cases=$((cases + 1))
grep -Fq 'only a baked SSH key gets in' "$ARCH" \
  || bad "the architecture page does not say only a baked SSH key gets in before the first boot has set a password (r5)"
cases=$((cases + 1))
grep -Fq 'login sets no password' "$ARCH" \
  || bad "the architecture page still implies the first interactive root login sets a password (it sets none, r5)"
for wrong in \
  'keeps the password that login set' \
  'only the console or a baked SSH key' \
  'shows nothing'; do
  cases=$((cases + 1))
  hit=$(grep -rlnF -- "$wrong" "$ARCH" "$GUIDE" "$ROOT/poc/install-btrfs.sh" "$ROOT/iso/build-iso.sh" \
    "$ROOT/poc/test-firstboot-password.sh" 2>/dev/null | tr '\n' ' ')
  [ -z "$hit" ] || bad "the unproven or wrong claim '$wrong' is still stated in: $hit (r5)"
done

# --- every public key type the rule accepts is named as accepted, including the two P-rollback-cred added
for type in ssh-ed25519 ecdsa-sha2-nistp256 ecdsa-sha2-nistp384 ecdsa-sha2-nistp521 ssh-rsa; do
  cases=$((cases + 1))
  grep -Fq -- "$type" "$ARCH" || bad "docs/INSTALLATION-ARCHITECTURE.md does not name the accepted type $type"
done

# --- the reason the drop-in sorts first is stated, not only the file name
for term in first 00-dr-no-password; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" || bad "the architecture page lacks '$term' (the reason the drop-in sorts first)"
done
for term in PermitRootLogin prohibit-password; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" || bad "the architecture page lacks '$term' (PermitRootLogin stays at Debian's default)"
done

# --- only parsed pins are stored with a base; the raw log is not
cases=$((cases + 1))
grep -Fq 'only the parsed pins' "$ARCH" || bad "the architecture page does not say only parsed pins are stored"
cases=$((cases + 1))
grep -Fq 'raw install log' "$ARCH" || bad "the architecture page does not warn about storing the raw install log"

# --- the README links to the section that carries the rules, and that section exists
cases=$((cases + 1))
grep -Fq 'SSH on the installed target' "$README" || bad "README.md does not point at the SSH section"
cases=$((cases + 1))
grep -qx '### SSH on the installed target' "$ARCH" || bad "the section README.md names does not exist"

# --- cross-document links that name a local file resolve (P-rollback-31b's own references)
for pair in \
  "README.md:docs/INSTALLATION-ARCHITECTURE.md" \
  "README.md:docs/DESIGN-GUIDE.md" \
  "TODO.md:docs/INSTALLATION-ARCHITECTURE.md" \
  "docs/INSTALLATION-ARCHITECTURE.md:DESIGN-GUIDE.md" \
  "docs/INSTALLATION-ARCHITECTURE.md:ROLLBACK-RECOVERY.md"; do
  from=${pair%%:*}; to=${pair#*:}
  cases=$((cases + 1))
  if [ ! -f "$ROOT/$(dirname "$from")/$to" ]; then
    bad "$from links to $to, which does not exist"
  fi
done

# --- the code these documents name exists
for path in iso/dr-parse-hostkeys iso/dr-plan iso/dr-autoinstall poc/install-btrfs.sh poc/build-seed.sh poc/seed/user-data; do
  cases=$((cases + 1))
  for doc in "${DOCS[@]}"; do
    grep -Fq -- "$path" "$doc" || continue
    [ -f "$ROOT/$path" ] || bad "'$path' is named in $(basename "$doc") but does not exist"
    break
  done
done

# --- the backlog carries the items this package files, and their ids are unique
# The headings are read from a here-document so they can be compared byte for byte (backticks and all) instead of being
# re-quoted in bash.
cat >"$WORK/backlog-ids" <<'IDS'
DR-149 — The key rule accepts truncated or type-mismatched keys
DR-150 — `sshd_include_state` is case-sensitive and ignores `Match`
DR-151 — The secrecy tests do not record `openssl` arguments and read only `/dr` of the ISO
DR-152 — Nothing says how many root keys were baked in
DR-153 — A failing first-boot generator shows nothing on the console
DR-154 — The cloud-init step must keep `ssh_deletekeys: false` and settle `ssh_pwauth`, `disable_root` and its default user
DR-155 — vm-lab serial captures should redact the first-boot password block
DR-157 — Install markers print before the suite refusal
DR-158 — The host-key parser can pin a damaged key
DR-159 — The NoCloud serial log may carry host-key lines the parser refuses
DR-163 — A directory at `--out` receives the file, and the build reports success
DR-164 — A failed base listing hides why it failed
DR-165 — `INDEX.md` is stale: it lists no entry newer than DR-132
DR-166 — The target fingerprint compares equal when `lsblk` fails
DR-167 — A listing with exit 0 and no rows, or with empty mount columns, reads as free
DR-168 — dr-plan matches TARGET_DISK as a regex, and the final refusal omits busy and unreadable disks
DR-169 — `chmod 700` on the private build directory may refuse every build on a default vfat mount
DR-170 — install-btrfs.sh keeps the slow (quadratic) mount-state substitution
DR-171 — Installer guard test gaps: an extracted block's POSITION is never pinned, and several assertions never went red
DR-172 — Unchecked steps in the disk exclusion: an `awk` over the disk list, and a booted-medium fallback to a partition name
DR-173 — Review text nits: two SIGPIPE comments, DR-166's example, DR-165's sentence
DR-174 — Media are listed once: a medium that appears after the listing is never seen, and a label whose probe is not done reads as empty
DR-175 — Review text nits: timing figures that measured another input, and an assertion that cannot fail
DR-176 — A monitor and keyboard cannot see or answer the unattended entry's typed confirmation
DR-177 — A line typed before the question appears is read as the answer
DR-178 — A run by hand asks on the caller's terminal, and that is not proven in a guest
DR-179 — The two-media refusal has no test for one device listed under two whole-disk names
DR-180 — The no-seed console line has never been seen on a real serial console
DR-181 — Whether sshd keeps `00-dr-no-password.conf` over cloud-init's drop-in is unproven
DR-146 — The generated root password marker lands in every serial log
DR-147 — DR-80's cloud image regenerates the recorded host-key pins
DR-148 — The API-key build option has no consumer yet
IDS
while IFS= read -r entry; do
  cases=$((cases + 1))
  grep -Fqx "## $entry" "$BACKLOG" || bad "backlog item $entry is missing"
done <"$WORK/backlog-ids"
cases=$((cases + 1))
grep -qx '## DR-146 — The generated root password marker lands in every serial log' "$BACKLOG" \
  || bad "backlog item DR-146 is missing"
cases=$((cases + 1))
grep -qx '## DR-147 — DR-80'"'"'s cloud image regenerates the recorded host-key pins' "$BACKLOG" \
  || bad "backlog item DR-147 is missing"
cases=$((cases + 1))
grep -qx '## DR-148 — The API-key build option has no consumer yet' "$BACKLOG" \
  || bad "backlog item DR-148 is missing"
cases=$((cases + 1))
dupes=$(grep -o '^## DR-[0-9]*' "$BACKLOG" | sort | uniq -d)
[ -z "$dupes" ] || bad "duplicate backlog ids: $dupes"

# --- the backlog entries that carry this work say what REMAINS (subtask 4 of the hand-run package): DR-178's title and body name
# the caller's terminal and the guest proof that is still missing, and DR-175 records the 2026-12-01 cursor-query
# observation that this package adds to its terminal-reply follow-up. Each term is in the backlog and in NO other place,
# so deleting the sentence fails here (the other doc terms cannot cover for it).
# shellcheck disable=SC2016  # literal backlog phrases with backticks, never expansions
for term in "A run by hand asks on the caller's terminal, and that is not proven in a guest" \
            'any `DR_AUTOINSTALL_UNIT` value other than exactly' 'on the new pseudo-terminal carry a typed line' ; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$BACKLOG" || bad "KNOWN_ISSUES_TODO_BACKLOG.md lacks '$term' (DR-178 says what remains of a run by hand)"
done
cases=$((cases + 1))
grep -Fq -- 'the driver answered them at once from its own end of the local socket' "$BACKLOG" \
  || bad "DR-175 does not record the 2026-12-01 cursor-query observation (both queries came before the question, answered at once, line accepted)"

# --- the backlog's `file:line` citations are NOT pinned here on purpose (series review m3). A line number in a test is
# a second copy of a fact that lives in the installer: the 15 numbers a pin loop carried never read the citations from
# the backlog, so they passed for citations that were already wrong, pinned uncited lines, and broke the lane on any
# edit above them. The citations are re-verified by hand against the final `iso/dr-autoinstall` instead, and what a
# document SAYS is guarded by the term checks above and below.

# --- DR-146 is closed by what this package shipped, and the archive carries its one line
cases=$((cases + 1))
grep -A2 -x '## DR-146 — The generated root password marker lands in every serial log' "$BACKLOG" \
  | grep -Fq '**State:** closed' \
  || bad "DR-146 is not marked closed (its heading line must stay as it is)"
cases=$((cases + 1))
grep -q '^DR-146 | ' "$ARCHIVE" || bad "archive/2026-Q4.md has no one-line record for DR-146"

# --- DR-156 is closed by this package (the ISO that embeds a secret is created 0600): its entry left the backlog and
# the archive carries its one line with the fix commit and the UTC close date. A close that lost the entry without an
# archive line would make the item vanish silently, so both halves are asserted.
cases=$((cases + 1))
grep -q '^## DR-156 ' "$BACKLOG" && bad "DR-156 is still an open backlog entry although this package closed it"
cases=$((cases + 1))
grep -q '^DR-156 | A built ISO is world-readable although it may carry a password hash | 1d6fb12b0 | 2026-11-30$' "$ARCHIVE" \
  || bad "archive/2026-Q4.md has no one-line record for DR-156 (fix commit 1d6fb12b0, closed 2026-11-30)"

# --- DR-162 is closed by this package (the two mount checks and the candidate list refuse/decide without a pipeline over
# lsblk or the list): its entry left the backlog and the archive carries its one line with the fix commit and the UTC
# close date.
# shellcheck disable=SC2016  # the literal backticks in the entry's title, never a command substitution
ENTRY162='A mounted disk can read as not mounted when `lsblk` is still writing'
cases=$((cases + 1))
grep -q '^## DR-162 ' "$BACKLOG" && bad "DR-162 is still an open backlog entry although this package closed it"
cases=$((cases + 1))
grep -q "^DR-162 | $ENTRY162 | a34ee300b | 2026-11-30\$" "$ARCHIVE" \
  || bad "archive/2026-Q4.md has no anchored one-line record for DR-162 (fix commit a34ee300b, closed 2026-11-30)"

# --- DR-160 and DR-161 are closed by this package (the CIDATA image is a credential, a /dr-bearing base is refused):
# both entries left the backlog and the archive carries their one line with the fix commit and the UTC close date.
cases=$((cases + 1))
grep -q '^## DR-160 ' "$BACKLOG" && bad "DR-160 is still an open backlog entry although this package closed it"
cases=$((cases + 1))
grep -q '^## DR-161 ' "$BACKLOG" && bad "DR-161 is still an open backlog entry although this package closed it"
cases=$((cases + 1))
grep -q '^DR-160 | The CIDATA image holds the install config under the caller'"'"'s umask | e8a024d74 | 2026-11-30$' "$ARCHIVE" \
  || bad "archive/2026-Q4.md has no anchored one-line record for DR-160 (fix commit e8a024d74, closed 2026-11-30)"
cases=$((cases + 1))
grep -q '^DR-161 | A base ISO that already carries /dr keeps old secrets | a93289d05 | 2026-11-30$' "$ARCHIVE" \
  || bad "archive/2026-Q4.md has no anchored one-line record for DR-161 (fix commit a93289d05, closed 2026-11-30)"

# --- the credentials document describes an ISO build, so the build options and their staged payload are documented
for term in 'first-boot' 'fixed' '0600'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" || bad "docs/INSTALLATION-ARCHITECTURE.md lacks '$term' (the password modes and the document's mode)"
done

# --- the limits of the guarantee are stated, not implied (review m5/B4, r1): a filesystem without POSIX modes, a separate
# --scratch that is never checked, the read-back being about the FINISHED part file only, and the leftovers of a killed
# build or an older version of the script.
for term in 'POSIX modes' 'is not checked at all' '.dr-iso.*' 'a later build' 'the finished part file'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" || bad "docs/INSTALLATION-ARCHITECTURE.md lacks '$term' (the limits of the 0600 guarantee)"
done
for term in 'POSIX modes' '.dr-iso.*' 'the finished part file'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$README" || bad "README.md lacks '$term' (the limits of the 0600 guarantee)"
done
# the read-back does not turn a writer that ignores the umask into a refusal (review m1)
for term in 'refuses a filesystem that does not apply that' 'repairs'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" || bad "docs/INSTALLATION-ARCHITECTURE.md lacks '$term' (what the read-back does and does not prove)"
done
cases=$((cases + 1))
grep -Fq 'ignores the umask' "$GUIDE" \
  || bad "docs/DESIGN-GUIDE.md does not say that a writer that ignores the umask is not turned into a refusal"

# --- a config medium that announces itself is USED or the install is REFUSED (D41, D42) ----------------------------------
# The label counts in any letter case, a medium so labelled that cannot be mounted or has no top-level dr-install.conf
# REFUSES the install (it is not skipped in favour of the embedded or URL config), more than one such medium REFUSES the
# install (exactly one may be attached), a cloud-init NoCloud seed (also labelled cidata) or an old disk with that label
# refuses it too unless it still holds the top-level file (an old medium that has it IS USED, however old, when it is the
# only labelled one), and a config that sets nothing is refused as well (D42).
for doc in "$ARCH" "$README"; do
  for term in 'in any letter case' 'refuses the install' 'Attach exactly one' 'NoCloud seed' 'however old' 'sets nothing'; do
    cases=$((cases + 1))
    grep -Fq -- "$term" "$doc" \
      || bad "$(basename "$doc") lacks '$term' (the config medium is used or the install is refused, D41/D42)"
  done
done
# the rule that was superseded must be gone everywhere: a warning-then-first-by-name claim is false now
for doc in "$README" "$ARCH" "$GUIDE"; do
  cases=$((cases + 1))
  grep -Fq 'first by device name' "$doc" \
    && bad "$(basename "$doc") still says the first medium by device name is used (D41 superseded that rule)"
done
cases=$((cases + 1))
grep -Fq 'in any letter case' "$ROOT/iso/build-cidata.sh" \
  || bad "iso/build-cidata.sh does not say that the label counts in any letter case (D41)"
cases=$((cases + 1))
grep -Fq 'D41' "$GUIDE" || bad "docs/DESIGN-GUIDE.md has no D41 decision for the config medium"
cases=$((cases + 1))
grep -Fq 'D42' "$GUIDE" || bad "docs/DESIGN-GUIDE.md has no D42 decision for a config that sets nothing"
# `udevadm settle` only drains what the kernel has already queued; a stick that appears after the single listing is not
# seen, and the documents must not promise otherwise (review m4)
cases=$((cases + 1))
grep -Fq 'appears after' "$GUIDE" \
  || bad "docs/DESIGN-GUIDE.md does not say that a stick appearing after the listing is not seen (D41)"
cases=$((cases + 1))
grep -q 'cannot mount the CIDATA medium' "$ROOT/iso/dr-autoinstall" \
  || bad "iso/dr-autoinstall no longer refuses with 'cannot mount the CIDATA medium', which the documents describe"

# --- the CIDATA config medium carries a config that may hold a password, so it is a credential too (DR-160) -------------
# The operator no longer has to build it under a narrower umask by hand: the script does it, in the same way the ISO build
# does. The document names that file, its private directory and the exact claim, and the README names the script an
# adopter runs.
cases=$((cases + 1))
grep -Fq 'every CIDATA image is a credential' "$ARCH" \
  || bad "the architecture page does not say that every CIDATA image is a credential (DR-160)"
cases=$((cases + 1))
grep -Fq '.dr-cidata.' "$ARCH" \
  || bad "the architecture page does not name the CIDATA image's private build directory .dr-cidata.* (DR-160)"
cases=$((cases + 1))
grep -Fq 'build-cidata.sh' "$README" \
  || bad "README.md does not name iso/build-cidata.sh (the CIDATA config image)"
# the leftovers of a killed build hold the clear password of a `fixed` build too, so both documents say what a rebuilt
# --out and a /dr-bearing base mean for it (D40)
for doc in "$ARCH" "$README"; do
  for term in '.credentials.md.tmp.' 'replaces the earlier credentials document' 'a base ISO that already carries /dr'; do
    cases=$((cases + 1))
    grep -Fq -- "$term" "$doc" \
      || bad "$(basename "$doc") lacks '$term' (the credentials document override and the base /dr refusal, D40)"
  done
done

# --- the override of the credentials document happens in the LAST moves of a build, so the documents must send the
# reader to save a `fixed` password before ANY rebuild, not only before a successful one. build-iso.sh removes the old
# document just before it moves the new ISO into place: a build that fails in those two moves loses it as well, and if
# the document move fails no ISO is left at --out.
for doc in "$ARCH" "$README"; do
  cases=$((cases + 1))
  grep -Fq -- 'before any rebuild' "$doc" \
    || bad "$(basename "$doc") does not say to save a fixed root password before any rebuild (the old credentials document is removed before the new ISO is moved into place, so a failed build can lose it too)"
done

# --- the ISO is a credential when it embeds a secret (DR-156): the architecture page states the claim, the mode it
# creates, and that a copy loses it; the README says the same thing where an adopter chooses the build options.
for term in 'ISO is a credential' 'ISO is a credential: yes' 'ISO is a credential: no' 'a copy does not keep the file mode' \
            "keeps the caller's umask" 'two forms'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" || bad "docs/INSTALLATION-ARCHITECTURE.md lacks '$term' (the ISO's credential status)"
done
for term in 'ISO is a credential' "keeps the caller's umask"; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$README" || bad "README.md lacks '$term' (the ISO's credential status)"
done

# --- the decision D40 itself is written down, both halves: the document override that is kept simple on purpose, and
# the base /dr refusal that is a refusal instead of a cleanup.
for term in 'kept simple on purpose' 'REFUSED instead of cleaned'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$GUIDE" || bad "docs/DESIGN-GUIDE.md lacks '$term' (D40, the override and the base /dr refusal)"
done

# --- the typed confirmation: where the question appears, and the guest runs that recorded it ------------------------
# For the unattended entry (no install config) the installer asks `ERASE <disk>` on the console named LAST on its boot
# line, and a getty for that same line reads what is typed; a run by hand asks on its own terminal. The 2026-12-01 VM run showed the login prompt swallowing part of the answer; the
# fix stops that getty for the question. The pages record those runs, the documents say where the question appears and
# that a monitor user does not see it, and none of them claims that a fix which came after a run was proven in a guest.
VM_PAGE=$ROOT/docs/RESULTS-VM-ISO-2026-12-01.md
cases=$((cases + 1))
[ -f "$VM_PAGE" ] || bad "docs/RESULTS-VM-ISO-2026-12-01.md is missing (the 2026-12-01 VM run is not recorded)"
for term in '2026-12-01' '3377adb1e' '96d665e6ebd59147844210ccfe747c60881da237976ce5e7cce64002d2510b4a' \
            'TCG' 'OVMF' 'not proven in a VM' 'ERASE vda'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$VM_PAGE" 2>/dev/null \
    || bad "docs/RESULTS-VM-ISO-2026-12-01.md lacks '$term' (the 2026-12-01 VM run)"
done
# the page must not carry anything about the host it ran on or anything that is a credential
for stale in '/home/' '/srv/' '/workspaces/' 'rollback-vm' 'dev-background.slice' 'dev-gates.slice' \
             'credentials.md' 'id_ed25519' 'BEGIN OPENSSH'; do
  cases=$((cases + 1))
  grep -Fq -- "$stale" "$VM_PAGE" 2>/dev/null \
    && bad "docs/RESULTS-VM-ISO-2026-12-01.md names '$stale': the page must carry no host path, name, address, user, key path or credential"
done
# it is linked from both places an adopter looks
cases=$((cases + 1))
grep -Fq 'RESULTS-VM-ISO-2026-12-01.md' "$README" || bad "README.md does not link the 2026-12-01 VM results page"
cases=$((cases + 1))
grep -Fq 'RESULTS-VM-ISO-2026-12-01.md' "$ARCH" \
  || bad "the architecture page's evidence map does not link the 2026-12-01 VM results page"
# --- the typed confirmation's own guest run (R1-R4, R3b/R3c/R3d), which also recorded the hand-run failure --------
# That page records one guest run of the confirmation: the boot entry answers its question, and a run by hand under
# `sudo` from a serial login did not, on the code before the fix: the command ran on /dev/pts/0 while the installer read
# the serial console, and that `sudo`'s relay took the typed line is marked inferred there. Every fact on the page comes
# from that run; the hand-run fix of this package came after it.
CONFIRM_PAGE=$ROOT/docs/RESULTS-VM-CONFIRM-2026-12-01.md
cases=$((cases + 1))
[ -f "$CONFIRM_PAGE" ] || bad "docs/RESULTS-VM-CONFIRM-2026-12-01.md is missing (the typed confirmation's guest run is not recorded)"
for term in '2026-12-01' '2b42fc4a2' '3ea9ee4ec25e18e02aa058f1591ad8ced919af95b09f041c4957e0829e840682' \
            'TCG' 'OVMF' 'sudo' '/dev/pts/0' 'ERASE vda' 'ERASE vdb' 'EEd' 'R3b' 'R3c' 'R3d' \
            'not proven in a guest' 'the hand-run fix' 'Inferred, not observed' 'MemAvailable' \
            'a real serial line' 'monitor console'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$CONFIRM_PAGE" 2>/dev/null \
    || bad "docs/RESULTS-VM-CONFIRM-2026-12-01.md lacks '$term' (the typed confirmation's guest run)"
done
# the page must not carry anything about the host it ran on or anything that is a credential, and no login name either
for stale in '/home/' '/srv/' '/workspaces/' 'rollback-vm' 'dev-background.slice' 'dev-gates.slice' \
             'credentials.md' 'id_ed25519' 'BEGIN OPENSSH' '192.168' 'v1001' 'r1002'; do
  cases=$((cases + 1))
  grep -Fq -- "$stale" "$CONFIRM_PAGE" 2>/dev/null \
    && bad "docs/RESULTS-VM-CONFIRM-2026-12-01.md names '$stale': the page must carry no host path, name, address, user, key path or credential"
done
# it is linked from both places an adopter looks
cases=$((cases + 1))
grep -Fq 'RESULTS-VM-CONFIRM-2026-12-01.md' "$README" || bad "README.md does not link the 2026-12-01 typed-confirmation results page"
cases=$((cases + 1))
grep -Fq 'RESULTS-VM-CONFIRM-2026-12-01.md' "$ARCH" \
  || bad "the architecture page's evidence map does not link the 2026-12-01 typed-confirmation results page"
# where the question appears, and what it does while it waits (D43). Each page carries the sentence in its own words,
# so each page's terms name a phrase ONLY that page has: a term both pages share (or one a page already carried before
# this package, such as the `115200` of the installed kernel command line, or `run by hand` in step 5) is satisfied by a
# place the rule is not about, and removing the sentence from ONE page then leaves the test green (series review F3).
for term in 'For the unattended boot entry the typed confirmation appears' 'only on the console named LAST on the boot line' \
            'the question lives on the serial console' '**does not see the question**' \
            "stops that console's login prompt" 'asks on the terminal it was started from' \
            'stops no login prompt' 'After a refusal, reboot to be'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$README" \
    || bad "README.md lacks '$term' (where the typed confirmation appears, and what it does, D43)"
done
for term in 'on the console named LAST on the kernel' 'serial console at 115200 baud' \
            '**does not see the question**' "installer stops that console's" \
            'asks on the terminal it was started from' 'reboot to be asked again'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ARCH" \
    || bad "the architecture page lacks '$term' (where the typed confirmation appears, and what it does, D43)"
done
cases=$((cases + 1))
grep -Fq 'D43' "$GUIDE" || bad "docs/DESIGN-GUIDE.md has no D43 decision for the typed confirmation"
cases=$((cases + 1))
grep -Fq 'the getty can start later' "$GUIDE" \
  || bad "D43 does not name the rejected single-early-stop alternative (the getty can start later)"
cases=$((cases + 1))
grep -Fq 'asking on the monitor' "$GUIDE" \
  || bad "D43 does not name the rejected asking-on-the-monitor alternative"
# each page states the HAND-RUN rule in its own words, so removing it from one page fails: the README names the refusal,
# the architecture page names the device a hand run asks on and marks what `sudo` does with the typed line as inferred
cases=$((cases + 1))
grep -Fq 'It refuses when it has' "$README" \
  || bad "README.md does not say that a hand run without a terminal is refused (D43)"
cases=$((cases + 1))
grep -Fq 'CONFIRM_TTY=/dev/tty' "$ARCH" \
  || bad "the architecture page does not name the terminal a hand run asks on (D43)"
# D43 also carries the reason of the hand-run rule and the alternative rejected instead of it
cases=$((cases + 1))
grep -Fq 'A run by hand asks on its own terminal' "$GUIDE" \
  || bad "D43 does not state that a run by hand asks on its own terminal"
cases=$((cases + 1))
grep -Fq 'keeping the console read for a run by hand and only documenting' "$GUIDE" \
  || bad "D43 does not name the rejected keep-reading-the-console alternative"
# an old disk or NoCloud seed WITHOUT the top-level file refuses the install; one that still holds it is used (R3).
# Each of the three places carries its own qualification, so each gets its own term, present in ONE place only: a term
# shared by two places covers for the other one, so removing the qualification from either leaves the test green (F3).
for doc in "$README" "$ARCH"; do
  for term in 'without a top-level' 'however old' 'it is the only labelled medium'; do
    cases=$((cases + 1))
    grep -Fq -- "$term" "$doc" \
      || bad "$(basename "$doc") does not qualify the old-disk sentence with '$term' (R3)"
  done
done
for entry in "$README|without a top-level \`dr-install.conf\` therefore refuses the install too" \
             "$ARCH|carrying that label **without a top-level" \
             "$ARCH|with that label **without a top-level"; do
  doc=${entry%%|*}; term=${entry#*|}
  cases=$((cases + 1))
  grep -Fq -- "$term" "$doc" \
    || bad "$(basename "$doc") does not carry its own old-disk qualification '$term' (R3: one term per place, so removing it from this place fails)"
done

# --- DR-154 is closed by L2: the entry stays (its heading bytes are pinned above) and says closed, and the archive
# carries its one line with the fix commit and the UTC close date -----------------------------------------------
# A close that only flipped the state would leave the four values unpinned; a close that lost the archive line would let
# the item vanish silently. Every half is asserted here, and the values themselves are pinned in the offline cloud-init
# test (poc/test-install-btrfs-cloud-init.sh), so deleting a value from install-btrfs.sh still fails the lane.
cases=$((cases + 1))
# shellcheck disable=SC2016  # the literal backlog heading, never an expansion
grep -A2 -x '## DR-154 — The cloud-init step must keep `ssh_deletekeys: false` and settle `ssh_pwauth`, `disable_root` and its default user' "$BACKLOG" \
  | grep -Fq '**State:** closed' \
  || bad "DR-154 is not marked closed (its heading line must stay as it is)"
cases=$((cases + 1))
# shellcheck disable=SC2016  # the literal archive line, never an expansion
grep -qx 'DR-154 | The cloud-init step must keep `ssh_deletekeys: false` and settle `ssh_pwauth`, `disable_root` and its default user | b986e7769 | 2026-12-04' "$ARCHIVE" \
  || bad "archive/2026-Q4.md has no one-line record for DR-154 (fix commit b986e7769, closed 2026-12-04)"
# the close paragraph must keep the requirement this item does NOT discharge
cases=$((cases + 1))
grep -Fq 'a later step that itself sets a root password must remove the first-boot flag' "$BACKLOG" \
  || bad "DR-154's close does not keep the forward requirement (a later password-setting step must remove the flag)"

# --- the two VM-only facts this package cannot prove are filed, not implied -----------------------------------
# A package that names an unprovable fact only in its report leaves a claim that dies with the report.
# shellcheck disable=SC2016  # literal id lines with backticks, never an expansion
for term in \
  'DR-180 — The no-seed console line has never been seen on a real serial console' \
  'DR-181 — Whether sshd keeps `00-dr-no-password.conf` over cloud-init'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$BACKLOG" || bad "KNOWN_ISSUES_TODO_BACKLOG.md lacks '$term' (a VM-only fact must be filed)"
done

# --- the seed's guard and the medium's filesystem are stated in the documents, not only in the code -----------------
# `test-no-cloud-example.sh` pins the example's own bytes; these terms pin what the three documents tell an OPERATOR,
# because an adopter never reads the example's source. Each term is a behaviour that a false document could hide: the
# guard's scope (bootcmd and runcmd only, one /bin/sh list), the safe predicate and why the stamp is not it, the live
# image carrying no cloud-init, the filesystems cloud-init reads a seed from, and the two default-user values this
# installer leaves alone (DR-183).
for doc in "$GUIDE" "$README"; do
  # shellcheck disable=SC2016  # literal document phrases with backticks, never expansions
  for term in 'their guard covers `bootcmd` and `runcmd` ONLY' 'ONE `/bin/sh` script' 'STRING entry' 'test -f /etc/cloud/cloud.cfg.d/99-dr.cfg'; do
    cases=$((cases + 1))
    grep -Fq -- "$term" "$doc" \
      || bad "$(basename "$doc") lacks '$term' (the seed's guard covers bootcmd and runcmd only, its runcmd is a STRING-entry list, and its predicate is the marker the installer bakes into the root filesystem)"
  done
  # The form rule is the one fact that was WRONG in the shipped documents (they said a list-form first entry's `exit 1`
  # ended the whole list, which it does not), and the phrase alone does not pin it: each document must say that a LIST entry
  # runs as its own process. This term can only describe the true model, so a document reverting to the old wording fails.
  cases=$((cases + 1))
  if ! grep -Fqi -- 'own process' "$doc"; then
    bad "$(basename "$doc") does not say that a LIST-form runcmd entry runs as its OWN process, so a reader cannot tell why such an entry must carry its own guard (the old wording claimed the whole list was one shell, which is false for a list-form entry)"
  fi
done
for doc in "$GUIDE" "$README" "$ARCH"; do
  cases=$((cases + 1))
  grep -Fq -- 'reads only a vfat or ISO9660 volume' "$doc" \
    || bad "$(basename "$doc") lacks 'reads only a vfat or ISO9660 volume' (the medium's filesystem decides whether cloud-init reads the seed at all)"
done
cases=$((cases + 1))
# shellcheck disable=SC2016  # a literal document phrase with backticks, never an expansion
grep -Fq -- 'carries no `/etc/cloud` at all' "$ARCH" \
  || bad "docs/INSTALLATION-ARCHITECTURE.md does not say that the live image carries no /etc/cloud at all"
cases=$((cases + 1))
# shellcheck disable=SC2016  # a literal document phrase with backticks, never an expansion
grep -Fq 'passwordless `sudo` rule' "$README" \
  || bad "README.md does not say that the seeded default account keeps cloud-init's passwordless sudo (DR-183)"
# DR-183's first version blamed the wrong distro: it said the sudo value was cloud-init's own default and that
# "cloud-init's sudo template inserts the value as written", so the rule named `ubuntu` and the gecos stayed `Ubuntu`.
# Debian's packaged /etc/cloud/cloud.cfg already names `debian` and writes the gecos `Debian`, so both claims were
# false about this distro. The rule's VALUE is therefore pinned as correct, and the ACCOUNT is pinned as unproven: a
# document that reverts to asserting which account the rule names fails here, which is what makes DR-183's parked state
# (the decision made, the observation still missing) a load-bearing statement rather than a prose decoration.
# THE CHECKS BELOW ARE SCOPED TO THE ROW OR PARAGRAPH THAT MAKES THE CLAIM, and that scope is the point: a term searched
# across a whole 40k-line design guide is satisfied by some unrelated row, so "the guide states X" would be the message
# while the code only proved "the guide contains the word somewhere". D44 is the row, and `paragraph_around` is the
# README block, so a claim that disappears from the place a reader finds it fails here.
d44=$WORK/d44-row
# shellcheck disable=SC2016  # a literal row label, never an expansion
awk '/^\| D44 \|/ { print }' "$GUIDE" >"$d44"
cases=$((cases + 1))
[ -s "$d44" ] || bad "docs/DESIGN-GUIDE.md has no D44 row, so nothing documents the seed medium's identity contract any more"
paragraph_around() { # paragraph_around FILE ANCHOR -> the blank-line-delimited block containing ANCHOR
  # `exit` in the main rule still runs END, so flush() clears its state before leaving: without that the block is printed
  # twice (once from the blank-line rule, once from END), and a doubled passage is a passage a later term check cannot
  # trust to be the one block it thinks it is reading.
  awk -v anchor="$2" '
    function flush() { if (buf != "" && found && !done) { print buf; done = 1 } buf = ""; found = 0 }
    /^[[:space:]]*$/ { flush(); if (done) exit }
    { if (done) next; buf = (buf == "" ? $0 : buf "\n" $0); if (index($0, anchor)) found = 1 }
    END { flush() }' "$1"
}
# Anchor on the sentence that carries the item id, so the block is the seeded-default-user passage itself.
paragraph_around "$README" 'DR-183' >"$WORK/readme-dr183"
cases=$((cases + 1))
[ -s "$WORK/readme-dr183" ] || bad "README.md has no passage mentioning DR-183, so the seeded default account's state is not documented where an adopter reads it"
# Each of these three is a fact an OPERATOR's decision depends on: the rule's VALUE, the file whose ACCOUNT settles it,
# and the word saying that account is unproven. Dropping any one of them turns DR-183's settled decision into a silent
# claim about who gets passwordless sudo.
for pair in "$d44:D44 row of docs/DESIGN-GUIDE.md" "$WORK/readme-dr183:README.md's seeded-default passage"; do
  file=${pair%%:*}; label=${pair#*:}
  for term in 'ALL=(ALL) NOPASSWD:ALL' '90-cloud-init-users' 'unproven' 'Debian'; do
    cases=$((cases + 1))
    grep -Fq -- "$term" "$file" \
      || bad "$label lacks '$term' (DR-183: Debian's packaged cloud.cfg already names \`debian\` with the gecos \`Debian\`, the inherited rule's value is \`ALL=(ALL) NOPASSWD:ALL\`, which account it lands against is settled only by /etc/sudoers.d/90-cloud-init-users on a booted target, and that account is unproven)"
  done
done
# The merge model itself, pinned on D44 alone because that row is where it is argued: the installer's block RESTATES
# Debian's own values (a cloud.cfg.d file is merged ahead of cloud.cfg) rather than replacing a foreign default user.
cases=$((cases + 1))
grep -Fq -- 'restates' "$d44" \
  || bad "the D44 row does not say the installer's default_user RESTATES Debian's own values, which is the corrected model (the claim that it replaces cloud-init's default user was false for this distro; DR-183)"
# The four assertions DR-183's first version made, each FALSE about Debian and re-stated in several spellings: that a sudo
# "template" inserts the value as written, that the rule therefore names cloud-init's own account `ubuntu`, that the default
# user therefore replaces its distro's, and that the surviving gecos is `Ubuntu`. These are prose, so the list is a
# spelling-level guard and cannot be exhaustive (there is no behaviour to execute here: the fact is a file on a booted
# target, which is exactly what DR-183's Wanted asks for); what it does pin is that every spelling the first version used
# stays out of the LIVE prose an operator reads. The BACKLOG is deliberately NOT scanned: it records that the first
# correction was itself wrong, which means quoting those spellings — the same shape DR-182 uses for its own first
# correction — so scanning it would forbid the record of the error while proving nothing about what an operator is told.
for pair in "$d44:D44 row of docs/DESIGN-GUIDE.md" "$WORK/readme-dr183:README.md's seeded-default passage"; do
  file=${pair%%:*}; label=${pair#*:}
  cases=$((cases + 1))
  if grep -Fq -- 'Ubuntu' "$file"; then
    bad "$label carries a capital 'Ubuntu'; Debian's packaged cloud.cfg writes the gecos 'Debian', so a foreign gecos is back in the text (DR-183)"
  fi
  # The passage must tell a reader WHAT to check and that it is UNCHECKED: the file
  # (`/etc/sudoers.d/90-cloud-init-users`, checked above) plus the words `booted target` and `unproven`.
  cases=$((cases + 1))
  grep -Fqi -- 'booted target' "$file" \
    || bad "$label does not say the account is unproven on a BOOTED TARGET, so the derived answer would read as observed fact instead of the source reading it is (DR-183)"
  # LIMIT, stated rather than hidden: whether the passage still DERIVES the answer (from `write_sudo_rules` building
  # '<the account being created> <rule>', where the account created is Debian's own `debian`) is NOT checked here. A
  # grep for the two halves cannot tell "the derivation was dropped" from "the word `debian` also appears in the next
  # sentence about the gecos", and a pin that cannot fail is worse than no pin, so it is deliberately absent. What
  # covers that claim is the STRUCTURAL check in `poc/test-install-btrfs-cloud-init.sh`: it requires the installer's
  # default_user block to set exactly name/lock_passwd/shell, which is what makes the account being created Debian's
  # own `debian` in the first place. Five mutants were run against that check (adding gecos, adding sudo, adding
  # groups, removing lock_passwd, sudo: false) and every one of them failed it.
done
# shellcheck disable=SC2016  # literal document phrases with backticks, never expansions
for wrong in \
  'sudo template' \
  'own account `ubuntu`' \
  'the account therefore replaces' \
  'replaces cloud-init' \
  'gecos `Ubuntu`' \
  'foreign gecos'; do
  cases=$((cases + 1))
  hit=$(grep -rlnF -- "$wrong" "$GUIDE" "$README" "$ROOT/poc/install-btrfs.sh" 2>/dev/null | tr '\n' ' ')
  [ -z "$hit" ] || bad "the wrong claim '$wrong' is still stated as live prose in: $hit (Debian's packaged cloud.cfg already names the account 'debian' with the gecos 'Debian', so no template inserts cloud-init's own 'ubuntu' account or gecos; DR-183)"
done
# --- which STAGE which key belongs to is named, because the two answers differ (DR-183's neighbour, L1) ---------------
# The installer's comments used to say the datasource_list makes cloud-init "wait for no network" — true of the SEARCH but
# not of the stage: `bootcmd` is the cloud-init-local stage (cloud-init-local.service: Wants=/Before=network-pre.target, and
# no network-online dependency at all), while `runcmd` is the config stage (cloud-config.service: Wants=/After=
# network-online.target), so runcmd DOES wait for network-online. A comment that gives one answer for both keys stops an
# operator from knowing whether a command in `runcmd` may fetch something. Both halves of that distinction are pinned here,
# as prose, because the claim IS prose: the file it describes is written by the installer, and the units it names are
# Debian's, so there is no behaviour of this repository to execute.
for pair in \
  'cloud-init-local.service:the cloud-init-local stage (which carries bootcmd)' \
  'network-pre.target:the stage before the network exists' \
  'cloud-config.service:the config stage (which carries runcmd)' \
  'network-online.target:the stage that waits for network-online'; do
  term=${pair%%:*}; what=${pair#*:}
  cases=$((cases + 1))
  grep -Fq -- "$term" "$ROOT/poc/install-btrfs.sh" \
    || bad "poc/install-btrfs.sh does not name '$term', so it does not say which unit runs $what (bootcmd is cloud-init-local and runs before any network; runcmd is cloud-config and waits for network-online)"
done
# And the AFFIRMATIVE half, checked at EVERY site that mentions network-online rather than somewhere in the file: without
# this, a comment could name both units and still claim runcmd does NOT wait, which is the same wrong answer in a new
# spelling, and a whole-file grep for the positive phrase would pass on the one site that still says it right.
# The two halves are deliberately asymmetric: a NEGATION is wrong at ANY site (an operator who reads that one comment is
# told the opposite), while the AFFIRMATIVE only has to be stated SOMEWHERE, because a comment may legitimately name
# `Wants=/After=network-online.target` without repeating "and therefore runcmd waits".
cases=$((cases + 1))
# shellcheck disable=SC2016  # the installer's literal text, never an expansion here
awk '
  # A "site" is one LINE that names network-online.target, widened by its wrapped continuation. Per-line rather than
  # whole-file, because a whole-file grep for the positive phrase passes as long as ONE site still says it right, even
  # after another site was changed to say the opposite. Negation is matched case-insensitively (a revert spells it "NOT").
  { line[NR] = $0 }
  END {
    sites = 0; neg = 0; afirm = 0
    for (i = 1; i <= NR; i++) {
      if (line[i] !~ /network-online/) continue
      sites++
      ctx = line[i]
      if (line[i+1] ~ /network-online/) ctx = ctx " " line[i+1]
      if (line[i-1] ~ /network-online/) ctx = line[i-1] " " ctx
      low = tolower(ctx)
      if (low ~ /not wait|never wait|waits for no|no network/) neg = 1
      if (low ~ /(does|do) wait for network-online/) afirm = 1
    }
    if (sites == 0) exit 25
    if (neg) exit 26
    if (!afirm) exit 27
    exit 0
  }' "$ROOT/poc/install-btrfs.sh"
# Capture the status in a variable: inside `if ! awk ...`, `$?` is the status of the NEGATION (always 0), so a case built
# on it would report the catch-all message for every failure. This is the estate's "read the exit status from the job,
# never from the wrapper" rule, and it cost this test one round of wrong messages before it was caught.
awk_rc=$?
case $awk_rc in
  0) ;;
  25) bad "poc/install-btrfs.sh never names network-online.target, so it does not say which stage waits for the network (cloud-config.service carries runcmd and is Wants=/After=network-online.target)" ;;
  26) bad "poc/install-btrfs.sh says at one site that runcmd does NOT wait for network-online; cloud-config.service is Wants=/After=network-online.target, so runcmd DOES wait, and a reader of the other site is told the opposite" ;;
  *) bad "poc/install-btrfs.sh names network-online.target but never says that runcmd DOES wait for it (awk exit $awk_rc), so an operator cannot tell whether a runcmd command may fetch anything" ;;
esac
# The two spellings of the claim that was wrong: that the SEARCH's lack of network use says something about the STAGE.
for wrong in 'waits for no network' 'does no network-discovery'; do
  cases=$((cases + 1))
  hit=$(grep -rlnF -- "$wrong" "$ROOT/poc/install-btrfs.sh" 2>/dev/null | tr '\n' ' ')
  [ -z "$hit" ] || bad "the claim '$wrong' is back in: $hit (it is true of the datasource SEARCH but false of the stage: runcmd is the config stage, and cloud-config.service is Wants=/After=network-online.target, so it does wait for network-online)"
done
# --- the live image's two "no cloud-init" facts are stated on the surface each one is true of (L2) ----------------
# The build can prove two different things and neither implies the other: no member of the ISO filesystem is NAMED after
# cloud-init (`xorriso -find` over the image's tree, which covers what the build stages and every separate file the base
# ships, but nothing inside the squashfs), and the live root's own package record `/live/filesystem.packages` lists no
# cloud-init PACKAGE (where a cloud-init INSTALLED in the live root appears). A document that stated one as the other would
# tell an operator the squashfs was inspected when it was not, which is exactly the false certification this estate's
# check rule is about. Both surfaces are therefore required in every document that makes the claim, in the passage that
# makes it: the D44 row, the README's seeded-default passage, and the architecture's "On the M2 Live ISO" section.
# A passage is FLATTENED to one line before any term is looked for: every document here wraps its prose, so a term pinned
# across a line break would fail on a correct sentence and prove nothing about a wrong one. Whitespace is collapsed; the
# text is not touched.
flatten() { # flatten FILE OUT
  tr '\n' ' ' <"$1" | tr -s ' ' >"$2"
}
passage_has() { # passage_has LABEL FILE TERM... -> every TERM must appear in FILE (one grep each, so the message names it)
  local label=$1 file=$2 term flat
  shift 2
  flat=$file.flat
  flatten "$file" "$flat"
  for term in "$@"; do
    cases=$((cases + 1))
    grep -Fq -- "$term" "$flat" \
      || bad "$label lacks '$term' (the live image's no-cloud-init claim must name the surface it was checked on: a tree scan is not a package-list read, and neither one looks inside the squashfs)"
  done
}
paragraph_around "$ARCH" 'filesystem.packages' >"$WORK/arch-live-passage"
cases=$((cases + 1))
[ -s "$WORK/arch-live-passage" ] \
  || bad "docs/INSTALLATION-ARCHITECTURE.md has no passage naming /live/filesystem.packages, so the live image's package-level fact is nowhere stated"
for pair in \
  "$d44:D44 row of docs/DESIGN-GUIDE.md" \
  "$WORK/readme-dr183:README.md's seeded-default passage" \
  "$WORK/arch-live-passage:docs/INSTALLATION-ARCHITECTURE.md's live-image passage"; do
  file=${pair%%:*}; label=${pair#*:}
  passage_has "$label" "$file" 'filesystem.packages' 'named after cloud-init' 'squashfs'
done
# And the LIMIT has to be stated, not implied: a passage that named both surfaces without saying the squashfs is not read
# leaves an operator free to conclude the live root's files were verified. The bare word `squashfs` (required above) does
# not settle that - a passage can name it while claiming it was covered - so the pin is the sentence that states the limit,
# in one spelling used by all three documents: "Neither check looks inside the squashfs". This is a spelling-level guard,
# like the revocation list above: prose has no behaviour to execute here, and what it pins is that the sentence stating the
# limit is where a reader of the claim will find it, rather than in a comment in the test that made it.
for pair in \
  "$d44:D44 row of docs/DESIGN-GUIDE.md" \
  "$WORK/readme-dr183:README.md's seeded-default passage" \
  "$WORK/arch-live-passage:docs/INSTALLATION-ARCHITECTURE.md's live-image passage"; do
  file=${pair%%:*}; label=${pair#*:}
  cases=$((cases + 1))
  flatten "$file" "$file.flat"
  grep -Fq -- 'Neither check looks inside the squashfs' "$file.flat" \
    || bad "$label does not say what the two checks do NOT reach (the squashfs' own contents), so a reader can take the package list for an inspection of the live root's files"
done

# The documents' statement of DR-183's state is DERIVED from the backlog's own `**State:**` line, not restated beside it: the
# backlog is the authority for the state, and a passage that named DR-183 but called the account settled (or closed) would tell
# an operator a booted target had confirmed what no boot has read back. Reading the state from the authority is the only way
# this can fail on a real disagreement; a grep for "open" alone would pass on any neighbouring sentence that happened to use
# the word. What is asserted is the invariant the operator's decision leaves: the item must NOT be `open` (the decision is
# made, so an `open` entry would put an operator question back on the table that this operator already answered), and the
# passages must carry the backlog's OWN state word rather than a stale spelling of their own.
dr183_state=$(awk '
  /^## DR-183 / { on = 1; next }
  on && /^## / { exit }
  # The state is the WORD after the marker: the line continues with a `·`-separated list (severity, owner, links), and a
  # match on the separator bytes would depend on which awk is installed. The first word is enough: the values are `open`,
  # `closed` and `parked`, one word each. (No apostrophe may appear in this comment: it sits inside a single-quoted awk program.)
  on && /^\*\*State:\*\*/ { sub(/^\*\*State:\*\*[[:space:]]*/, ""); print $1; exit }
' "$BACKLOG")
cases=$((cases + 1))
[ -n "$dr183_state" ] \
  || bad "DR-183 has no '**State:**' line, so the documents' own statement of its state has no authority to derive from"
cases=$((cases + 1))
# NOT `parked` spelled out here: the state is derived, and any of the settled words passes. What must not pass is `open`, the
# one word that would say an operator question is still owed an answer.
[ "$dr183_state" != open ] \
  || bad "DR-183's backlog state is 'open', want a settled state (the operator decided on 2026-12-04 that this install keeps Debian's own passwordless sudo default; an 'open' entry offers that settled decision back as a question for the operator, which the passages below no longer do)"
for pair in \
  "$d44:D44 row of docs/DESIGN-GUIDE.md" \
  "$WORK/readme-dr183:README.md's seeded-default passage"; do
  file=${pair%%:*}; label=${pair#*:}
  flatten "$file" "$file.flat"
  cases=$((cases + 1))
  # The state word must be attached to the ITEM ID, not merely present in the passage: each document states the pair in its
  # own phrasing ("unproven (DR-183, parked)", "parked in DR-183"), so the rule is adjacency in EITHER order within a short
  # window. That is what a reader takes away, and it is derived from the backlog's state rather than from a spelling of the
  # sentence - prose wording is free, the id-and-state pair is not.
  state_ok=$(awk -v id='DR-183' -v st="$dr183_state" '{
    line = $0
    n = split(line, parts, id)
    if (n < 2) { print "no"; exit }
    # every occurrence of the id: the state word must sit within 60 characters of one of them
    rest = line
    found = 0
    while ((i = index(rest, id)) > 0) {
      near = substr(rest, (i - 60 < 1 ? 1 : i - 60), 120)
      if (index(near, st)) { found = 1; break }
      rest = substr(rest, i + length(id))
    }
    print (found ? "yes" : "no")
  }' "$file.flat")
  [ "$state_ok" = yes ] \
    || bad "$label does not attach DR-183's backlog state ('$dr183_state') to the item (want the word within 60 characters of 'DR-183', in either order): the passage and the backlog would then say two different things about a fact no boot has settled"
  # Adjacency alone passes on a passage carrying BOTH words ("unproven (DR-183, open), now parked"), which is exactly the
  # stale framing this fix removed; so each spelling of the old state pair is refused by name. These are the spellings the
  # rewrite found in the live prose, not a grammar of English: a new phrasing of "the question is open" is prose to reword
  # rather than a behaviour to pin, and the adjacency rule is what catches a passage that drops the state entirely.
  for stale in 'DR-183, open' 'open in DR-183' "DR-183's open state" 'DR-183 leaves open' "DR-183's open question" 'the open part'; do
    cases=$((cases + 1))
    ! grep -Fq -- "$stale" "$file.flat" \
      || bad "$label still carries the stale framing '$stale': the operator's decision is made (this install keeps Debian's own passwordless sudo default), so DR-183 is parked for one observation on a booted target and the prose must not offer that question again"
  done
done

# DR-183 and DR-184 are filed, so the two facts this package could not settle or had to decide are in the backlog too
# shellcheck disable=SC2016  # literal id lines with backticks, never an expansion
for term in \
  "DR-183 — Which account the seeded default user's passwordless sudo rule names is unproven" \
  'DR-184 — A NoCloud medium cloud-init does not read is accepted and its seed is silently lost'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$BACKLOG" || bad "KNOWN_ISSUES_TODO_BACKLOG.md lacks '$term' (a VM-only or design fact must be filed)"
done

if [ "$fail" = 0 ]; then echo "test-dr-ssh-docs: OK ($cases cases)"; fi
exit "$fail"
