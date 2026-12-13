# KI-158 controller follow-up

`scripts/controller/**` is rollback-owned, so apply the patch below to
`scripts/controller/release-from-wt.sh`. It reads a no-default `RELEASE_DRAIN_ROOT`, removes the ineffective pre-release archive, and verifies every drained path remains beneath that root.
Apply the zero-context diff with `git apply --unidiff-zero`.

```diff
diff --git a/scripts/controller/release-from-wt.sh b/scripts/controller/release-from-wt.sh
--- a/scripts/controller/release-from-wt.sh
+++ b/scripts/controller/release-from-wt.sh
@@ -5 +5 @@
-# Usage: release-from-wt.sh <worktree> <log-name-or-absolute-path> [--venv <path>] [--no-archive|--archive-evidence] -- <cmru release args...>
+# Usage: release-from-wt.sh <worktree> <log-name-or-absolute-path> [--venv <path>] -- <cmru release args...>
@@ -14 +14 @@
-[[ $# -ge 4 ]] || { echo "usage: $0 <worktree> <log-name-or-absolute-path> [--venv <path>] [--no-archive|--archive-evidence] -- <cmru release args...>" >&2; exit 2; }
+[[ $# -ge 4 ]] || { echo "usage: $0 <worktree> <log-name-or-absolute-path> [--venv <path>] -- <cmru release args...>" >&2; exit 2; }
@@ -20 +19,0 @@
-archive_mode=auto
@@ -24,2 +22,0 @@
-    --no-archive) archive_mode=off; shift ;;
-    --archive-evidence) archive_mode=on; shift ;;
@@ -32,0 +30,7 @@
+drain_root=${RELEASE_DRAIN_ROOT:?RELEASE_DRAIN_ROOT is not set: configure the durable release-evidence directory in controller host configuration}
+drain_root=$(realpath -e -- "$drain_root") || { echo "RELEASE_DRAIN_ROOT does not exist: $drain_root" >&2; exit 2; }
+[[ -d $drain_root ]] || { echo "RELEASE_DRAIN_ROOT is not a directory: $drain_root" >&2; exit 2; }
+if [[ $drain_root == "$worktree" || $drain_root == "$worktree/"* ]]; then
+  echo "RELEASE_DRAIN_ROOT must be outside the removable release worktree: $drain_root" >&2
+  exit 2
+fi
@@ -41,29 +44,0 @@
-branch=$(git -C "$worktree" branch --show-current 2>/dev/null || true)
-if [[ $archive_mode == auto && $branch == rel-* ]] || [[ $archive_mode == on ]]; then
-  short=$(git -C "$worktree" rev-parse --short HEAD) || exit 2
-  archive_name=${branch//\//_}
-  archive_root=$CONTROLLER_HOME/releases-archive
-  archive=$archive_root/${archive_name:-detached}-$short-$(date -u +%Y%m%dT%H%M%SZ)-$$
-  mapfile -t projects < <(git -C "$worktree" ls-tree --name-only -d HEAD)
-  found=0
-  for project in "${projects[@]}"; do
-    for kind in logs artifacts evidence; do
-      [[ -e $worktree/$project/$kind ]] && found=1
-    done
-  done
-  if (( found )); then
-    mkdir -p -- "$archive_root"
-    mkdir -- "$archive"
-    for project in "${projects[@]}"; do
-      for kind in logs artifacts evidence; do
-        source_dir=$worktree/$project/$kind
-        if [[ -e $source_dir ]]; then
-          mkdir -p -- "$archive/$project"
-          cp -a -- "$source_dir" "$archive/$project/$kind"
-        fi
-      done
-    done
-    printf 'evidence archive: %s\n' "$archive"
-  fi
-fi
-
@@ -92 +67,9 @@
-if cmru release "$@" >> "$log" 2>&1; then rc=0; else rc=$?; fi
+release_args=("$@")
+for arg in "${release_args[@]}"; do
+  [[ $arg != --drain-root && $arg != --drain-root=* ]] || continue
+  echo "release-from-wt.sh supplies --drain-root from RELEASE_DRAIN_ROOT; remove the caller option" >&2
+  exit 2
+done
+release_args=(--drain-root "$drain_root" "${release_args[@]}")
+
+if cmru release "${release_args[@]}" >> "$log" 2>&1; then rc=0; else rc=$?; fi
@@ -93,0 +76,16 @@
+if (( rc == 0 )); then
+  if grep -Fq '[WARN] Release evidence was retained only' "$log"; then
+    printf 'DRAIN_VERIFY=FAIL no-durable-destination\n' >> "$log"
+    exit 2
+  fi
+  verified=0
+  while IFS= read -r drained; do
+    [[ -n $drained ]] || continue
+    if [[ $drained != "$drain_root/"* || ! -e $drained ]]; then
+      printf 'DRAIN_VERIFY=FAIL missing-or-outside-root path=%s\n' "$drained" >> "$log"
+      exit 2
+    fi
+    verified=$((verified + 1))
+  done < <(sed -n 's/^.*\[INFO\] Drained release output: //p' "$log")
+  printf 'DRAIN_VERIFY=PASS root=%s paths=%s\n' "$drain_root" "$verified" >> "$log"
+fi
```
