#!/usr/bin/env bash
set -euo pipefail
# Run-Gate 25.10.0's exec resolver reads ONLY <git-worktree>/ciu.global.toml
# (CIU-247); the rendered CIU file lives in the project. Create the machine-
# local, gitignored symlink that resolver reads. This is a PREREQUISITE of the
# registered `wpfixture` lane, not a gate step: run it once per worktree after
# the fixture has rendered its ciu.global.toml.
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
project=$(cd -- "$script_dir/../.." && pwd -P)
root=$(git -C "$project" rev-parse --show-toplevel)
relative=$(realpath --relative-to="$root" "$project")
rendered=$project/ciu.global.toml
[[ -f $rendered ]] || {
  printf 'ensure-run-gate-root: %s is missing; run `ciu up --dir %s/tests/wpfixture --healthcheck` first\n' \
    "$rendered" "$relative" >&2
  exit 2
}
link=$root/ciu.global.toml
if [[ -L $link && $(readlink -- "$link") == "$relative/ciu.global.toml" ]]; then
  printf 'ensure-run-gate-root: already correct: %s -> %s\n' "$link" "$relative/ciu.global.toml"
  exit 0
fi
[[ ! -e $link || -L $link ]] || {
  printf 'ensure-run-gate-root: refusing to replace the existing non-symlink %s\n' "$link" >&2
  exit 2
}
ln -sfn "$relative/ciu.global.toml" "$link"
printf 'ensure-run-gate-root: %s -> %s\n' "$link" "$relative/ciu.global.toml"
