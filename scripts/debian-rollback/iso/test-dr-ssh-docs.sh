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
# DR-183 and DR-184 are filed, so the two facts this package could not settle or had to decide are in the backlog too
# shellcheck disable=SC2016  # literal id lines with backticks, never an expansion
for term in \
  'DR-183 — The seeded default user keeps cloud-init sudoers and a foreign gecos' \
  'DR-184 — A NoCloud medium cloud-init does not read is accepted and its seed is silently lost'; do
  cases=$((cases + 1))
  grep -Fq -- "$term" "$BACKLOG" || bad "KNOWN_ISSUES_TODO_BACKLOG.md lacks '$term' (a VM-only or design fact must be filed)"
done

if [ "$fail" = 0 ]; then echo "test-dr-ssh-docs: OK ($cases cases)"; fi
exit "$fail"
