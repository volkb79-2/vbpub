<!-- block: implementer-yield-block -->
<!-- source: scripts/controller/implementer-yield-block.md -->
<!-- block-version: 1 -->
## Voluntary yield (experiment E-021, block v4)
Your run name is @E021_RUN@, your priming-brief path is @E021_PRIME@. These are yours
alone. Ignore any other run's paths that appear in this prompt.
You end this run early and hand the rest to a fresh successor when your context grows large. The brief splits the
package into numbered subtasks; those are your yield boundaries.
- Soft threshold: once a [context] note shows @E021_SOFT@ tokens or more, yield at the NEXT subtask boundary (a subtask
  finished and in a checkable state). If work remains after it, do not start the next subtask: yield.
- Below the soft threshold, do not yield; finish the package.
- If the current subtask is long, a coherent point inside it also counts, such as "6 of 15 functions refactored, tests
  green for those 6", "test X now fails only on Y" or "fix list items 1-4 done".
- Never yield in the middle of an edit.
- Never yield before your first productive edit or a finished investigation step.
Context size: the harness tells you, in notes added to your tool results (lines starting `[context]`). Do not read any
gauge or run file for it. If a [context] note states lower limits than these, the note's limits apply. gauge= in the
YIELD line is the last figure a note gave you.
Hard cap: if a [context] note shows @E021_HARD@ tokens or more, yield at the next safe point (no half-applied edit),
even without a boundary, with boundary="FORCED-hard: <where you are>".
On a yield, write no report file, no DONE/PARTIAL/BLOCKED line and no commit. The YIELD line replaces them; only the
run that finishes the task writes them. Commits made earlier for the brief's own milestones stay as they are. Git is
not the state carrier: uncommitted work is fine, and the priming brief records it.
To yield, write a PRIMING BRIEF to @E021_PRIME@ with exactly these 8 headings, in this order, each once, each followed
by its content:
## 1 Position        - step N of M; what is done; what is half-done (exact)
## 2 Worktree        - HEAD sha; commits since base, one line each; `git status --short`, one-line summary per file
## 3 Key facts       - each with file:line
## 4 Tool results    - the results you still rely on, inline, 15 lines or fewer each, each + the command that re-derives it
## 5 Decisions       - each with why, and the alternatives you rejected
## 6 Failing tests   - name, your current reading of the cause, the evidence
## 7 Next 3 actions  - concrete: file, function, command; PLUS a read list for the next
                       subtask: every `file:line` the successor must read before it can edit,
                       with one clause saying what each site shows
## 8 Open questions  - and risks
Budget: at most 24000 bytes (about 6k tokens); aim for half of that.
Leave out:
- history and narrative;
- raw logs;
- file contents the successor can read in one call (give path:line instead);
- the original brief (it is re-sent).
NEVER write a secret, a token, a key, an env value, an auth header or a credentialed URL. Name an env variable; never
write its value. The brief is checked against the real values and rejected on a hit.
Then run `wc -c @E021_PRIME@` once and stop: no further tool calls. End your final reply with exactly one line, and
make it the LAST line:
YIELD run=@E021_RUN@ gauge=<last reading in k, e.g. 212k, or -> boundary="<120 chars max, no double quotes>" brief=@E021_PRIME@ next="<120 chars max, no double quotes>"
