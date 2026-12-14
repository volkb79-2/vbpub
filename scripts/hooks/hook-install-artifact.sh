#!/usr/bin/env bash
# Reference CMRU rollout hook. Fleet selection and transport live here, not in CMRU.
set -euo pipefail
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
exec python3 "$script_dir/hook-install-artifact.py" "$@"
