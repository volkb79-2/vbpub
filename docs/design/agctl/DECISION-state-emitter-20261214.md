# DECISION — the state word is emitted by a verb the session calls, never by a hook

**Date:** 2026-12-14 · **Status:** BINDING (operator: *"ok on `state emit`"*) · **Owner:** vbpub-agctl
**Implements:** AGC-25's remainder (DEC-005's emitter). **Narrows:** agctl's "writes no file" claim.

## 1. The problem the emitter answers

`agctl/src/agctl/state.py` defines one closed vocabulary — `STATE session=… at=… phase=…
next="…"` — and the two questions a mechanical reader actually asks: *is compaction cheap
here?* and *is this waiting on a human?* `ctlstat`'s Progress column and NL-97 both had to
guess from git and files because **nothing ever emitted the tag.** The vocabulary was
implemented, tested, and unusable.

## 2. The choice, and the one rejected

**Emit takes operator input; it does not take a hook.** A `Stop` hook fires every turn and
knows one fact: a turn ended. It cannot distinguish an idle boundary from a session
blocked on a decision, so a hook-written phase would be an invented claim — precisely what
`state.py`'s own docstring forbids ("`parse` returns exactly that shape — a claim with the
fields a caller needs to check it — and never a conclusion"). A vocabulary whose only writer
guesses is worse than no vocabulary, because it looks authoritative.

So the writer is a verb the session calls when it knows its own phase:

```
agctl state emit --phase AT-BOUNDARY --next "AGC-13 landed; next is the emitter verb"
agctl state show --session <id> --json
```

## 3. The shape on disk

One file per session, `$CONTROLLER_HOME/state/<session>.state`, append-only, one claim
per line. Two sessions in one file would interleave and the "last line wins" rule would
then answer about whichever wrote last; a per-session file makes the rule true.

`state show` reads the last line that **starts with the prefix AND parses**, walking
backwards. That is deliberate: a reader can arrive mid-append and see a truncated
`STATE session=s at=2026-12-14T0`, which is an incomplete write and must be skipped, never
raised on and never returned half-formed. `phase=unknown` is a real answer for a session
that never spoke; the default phase would claim work is happening.

## 4. Consequences

* **agctl is no longer purely read-only.** `state emit` and `job register|event` write, so
  the CLI description now names them instead of repeating a claim that would be quietly
  false. Every other verb still takes no lock and reaches no host.
* **The tag corroborates, never replaces, file and git evidence.** `state show --json`
  reports `compacts_cheaply` / `awaits_human` and labels them as claims.
* **The three validations happen before any write:** the closed phase set, `next`
  ≤ 120 characters with no double quote and no newline (the claim IS one line), and the
  `--at` stamp shape. A refusal is exit 2 and names the alternatives.
* **The consumer that exists is `agctl estate --header`.** The estate header now carries the
  caller's own claim as one `PHASE` line, so the hook that injects it shows where THIS session
  stands. `ctlstat`'s "Progress column" and NL-97 are named in the older docs but were never
  built; that is a separate unit, and this decision does not claim them.

## 5. What this does NOT claim

Nothing in the tool yet *requires* a session to emit. The estate's guidance asks for it at
a boundary; whether a launcher can enforce it is AGC-14's mechanism question, not this one.
An absent tag stays `unknown`, and a reader must render it as such.
