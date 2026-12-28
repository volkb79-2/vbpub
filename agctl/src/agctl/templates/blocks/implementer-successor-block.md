<!-- block: implementer-successor-block -->
<!-- source: scripts/controller/implementer-successor-block.md -->
<!-- block-version: 1 -->
## Successor start (experiment E-021, block v4)
You are run @E021_RUN@, and you continue run @E021_PRED@ in the same worktree, which is your current directory.
After this block come:
- the ORIGINAL BRIEF, the chain's template. The implementer LAUNCHER renders YOUR YIELD block for this run and
  appends it at the very END of this prompt, after the fixed implementer rule paragraph: read it there. That is
  `pi-impl.sh` for a pi chain and `codex-impl.sh` for a Codex chain, so do not assume the wrapper this chain did not
  run. Every path the block names is yours;
- the PRIMING BRIEF that @E021_PRED@ wrote to @E021_PRED_PRIME@, after the original brief.
The original brief still binds, with two exceptions:
- Skip its setup steps (creating the worktree or the branch, the first fetch): they are done.
- Use only the paths in your own YIELD block. Never write to @E021_PRED_PRIME@.
1. Read the priming brief. Re-derive only what you need; the commands are in its section 4.
2. Before your FIRST edit (an edit or write tool call, or a bash command that changes a file), run `git status
   --short` and `git log --oneline -5`. Then write a readback: your next 3 actions, in your own words.
   - Compare the readback and the worktree with sections 7 and 2 of the priming brief.
   - If they disagree in substance (a different step or file, work marked done that is absent, or work present that
     is not listed), STOP: make no edit, list each disagreement, and end with the READY line with readback=MISMATCH.
3. The moment you first feel ready to implement (you know what to change and why, without further orientation), run
   this bash command once, exactly:
   echo E021-READY @E021_RUN@; date -u +%FT%TZ
   Its output time is your mark. Then work on.
4. How to finish:
   - If you finish the task: give the report and the reply line the original brief asks for, then the READY line as
     the LAST line.
   - If you yield: follow the YIELD block (no report, no reply line, no commit), then give the READY line, then the
     YIELD line as the LAST line.
READY run=@E021_RUN@ mark=<UTC from step 3, or -> felt="<in your own words: when and why you felt ready; 160 chars max, no double quotes>" readback=OK|MISMATCH
