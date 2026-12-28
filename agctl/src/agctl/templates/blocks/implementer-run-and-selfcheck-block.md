<!-- block: implementer-run-and-selfcheck-block -->
<!-- source: scripts/controller/implementer-run-and-selfcheck-block.md -->
<!-- block-version: 1 -->
## Running things (binding; replaces older "git/grep/cat/sed only" and "no tests, no gates" sections)
Work iteratively: write, run, read the failure, fix. Do not finish code that has never run.
- In this devcontainer you may run: git, grep, cat, sed and static checks (`shellcheck`, `bash -n`, `git diff --check`).
- Tests run on the test hosts, never here, through this one command (it judges a COMMIT, so commit first; it waits for the
  verdict; run it in the foreground):
  `cd /workspaces/vbpub && CONTROLLER_REMOTE_GATE_HOSTS="v1001 r1002" scripts/controller/remote-gate.sh v1001 @PROJECT@ <lane> <full sha>`
  Lanes for this package: @LANES@. Fallback host: r1002 when v1001 refuses or is unreachable.
  The command prints where its log is (under artifacts/release-program-20261027/logs; a CONTROLLER_LOGS_DIR you set is overridden).
- On a failure read the lane log the command names, fix, commit, run again. Do not rerun an unchanged commit. A host or
  tool failure (not your code) is reported with its exact message, not worked around.
- If the command cannot run from your shell at all, say so in the report with the exact error and finish as PARTIAL.
- Still forbidden: running tests, python or experiment scripts in this devcontainer; docker or ssh by hand;
  `remote-gate.sh cancel`; any kill, trap or signal command or pkill/killall/pgrep probe; tmux; `systemctl`; writing to
  /sys, /proc or cgroups; `git remote`, `git config`, fetch from a path.

## Self-check before DONE (binding)
1. Red first: for each new or changed behaviour test, commit the test before its fix (or with the fix reverted in that
   commit) and run the lane once: it fails for the reason the test names. One red run may cover several tests. Report the
   run id and the failing lines. A test that cannot fail on the old code is rewritten or dropped.
2. Green on the CODE HEAD: every lane above PASSES on the newest commit that touches anything the lane judges — source,
   tests, build inputs. Report the run id and that sha. A docs-only or report-only commit after it needs no lane: prove
   it with `git diff --name-only <code-head>..HEAD -- <the lane's judged paths>` printing nothing, and quote that.
   Do not tabulate your own head's lane run in your report — that row moves the head it certifies and the report never
   converges. Without a PASS on the code head the outcome is PARTIAL, not DONE.
3. Re-read `git diff <base>..HEAD` against each item of this brief: each item done or named as open; every string, path
   and function a test or doc mentions exists (grep it); docs say what the code does.
4. Name what only a VM or a real host can prove. Do not claim it.
