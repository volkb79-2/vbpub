# DECISION — the vocabulary gets an ENUMERATOR, so a console can see a session it was not told about

**Date:** 2026-12-15 · **Status:** BINDING (the console half of AGC-25) · **Owner:** vbpub-agctl
**Implements:** AGC-25's CONSOLE half. **Extends:** DEC-007 (`agctl state emit|show`).

## 1. The gap DEC-007 left

DEC-007 gave the vocabulary a writer and a by-name reader: `state emit` appends one claim to
`$CONTROLLER_HOME/state/<session>.state`, and `state show --session S` returns S's last claim.
Both are correct and both were shipped.

Neither can answer the question a console actually asks. **A consumer had to know every session
id in advance** to read anything: there was no verb that turned the directory into a list. That
is the same failure AGC-23 measured one layer down — the session existed, was intact, and was
**invisible to the one command an operator would use to find it** — and it was the real blocker
behind both consumers AGC-25 names (`ctlstat`'s Progress column, NL-97's compaction-point reader).

## 2. The choice: a read verb in the tool that owns the vocabulary

`agctl state list` prints, for every session file, the last claim that **starts with the prefix
AND parses**, newest first, with `compacts_cheaply` and `awaits_human` per row. `--json` returns
`schema: agctl-state-list/1`.

**Rejected — putting it in `ctl-status.sh`.** `ctl-status.sh` is the read-only controller
snapshot and is the natural operator console, but **`agctl` is not installed in the cockpit**
(measured 2026-12-15: `command -v agctl` exits 1, and it is absent from `/opt/mdt/venv/bin`). A
console that shelled out to an uninstalled binary would break the surface it was meant to
improve. `route-resolve.sh` already answers this exact class of problem with its `AGCTL` seam,
and a seam is not a substitute for a consumer: the verb belongs where the format is owned.

**Rejected — waiting for `ctlstat`.** `ctlstat` is a REQUIREMENTS document
(`docs/design/ctlstat/REQUIREMENTS.md` §15.1) with no executable and no registered lane; the
2026-12-14 foldin review says so in its AGC-25 line. A vocabulary whose only console is a
document nobody has written is the state this item was already in.

## 3. The rule it keeps: two absences are never one answer

This is the property worth the code, and it is where the first draft was wrong **twice**:

* **`Path.glob` SWALLOWS `OSError` and yields nothing.** Measured: a `chmod 000` directory and
  a plain file both return `[]` without raising. The first draft therefore rendered an
  unreadable state directory as *"no session has spoken"* — absence asserted for a read that
  never happened.
* **`iterdir` alone cannot distinguish an ABSENT directory from an UNREADABLE one.** An absent
  `state/` is a real answer (a controller that never emitted has none); a present directory that
  cannot be read is the opposite fact. They are separate branches, and the witnesses pin both.

So: absent → `no session has claimed a state`; present-but-unreadable → `UNKNOWN cannot read
<dir>: <reason>`. A broken session FILE is skipped, never fatal: one half-written claim must not
hide the others (the per-file rule `read` already states).

## 4. Consequences

* AGC-25's vocabulary is **complete**: writer, by-name reader, enumerator. `ctlstat` and NL-97
  become CONSUMERS of `state list`/`show --json` when either is built, and this item no longer
  holds them.
* Rows are ordered by the **claim's own `at`**, and a claim with no `at` sorts LAST — an older
  writer's untimed claim is not evidence of being the most recent one.
* The two answers stay CLAIMS: every consumer still scores file and git evidence beside them.

## 5. What this does NOT claim

Nothing yet *requires* a session to emit (unchanged from DEC-007 §5), and no console has been
built on this verb — `ctlstat` and NL-97 still do not exist. `agctl state list` makes a console
possible and cheap; it does not make one.
