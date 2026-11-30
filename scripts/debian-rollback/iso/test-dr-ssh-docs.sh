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
DOCS=("$README" "$TODO" "$ARCH" "$GUIDE" "$BACKLOG")
fail=0
cases=0
bad() { echo "FAIL $*"; fail=1; }

# --- every closed public vocabulary a consumer must type appears in the docs
# The value is the exact string; the list is only what P-rollback-31b introduced.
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
  00-dr-no-password.conf; do
  cases=$((cases + 1))
  found=0
  for doc in "${DOCS[@]}"; do
    [ ! -f "$doc" ] || grep -Fq -- "$term" "$doc" || continue
    found=1
    break
  done
  [ "$found" = 1 ] || bad "no document states '$term'"
done

# --- the three public key types the rule accepts are named as accepted types
for type in ssh-ed25519 ecdsa-sha2-nistp256 ssh-rsa; do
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

# --- the backlog carries the two items this package files, and their ids are unique
cases=$((cases + 1))
grep -qx '## DR-146 — The generated root password marker lands in every serial log' "$BACKLOG" \
  || bad "backlog item DR-146 is missing"
cases=$((cases + 1))
grep -qx '## DR-147 — DR-80'"'"'s cloud image regenerates the recorded host-key pins' "$BACKLOG" \
  || bad "backlog item DR-147 is missing"
cases=$((cases + 1))
dupes=$(grep -o '^## DR-[0-9]*' "$BACKLOG" | sort | uniq -d)
[ -z "$dupes" ] || bad "duplicate backlog ids: $dupes"

if [ "$fail" = 0 ]; then echo "test-dr-ssh-docs: OK ($cases cases)"; fi
exit "$fail"
