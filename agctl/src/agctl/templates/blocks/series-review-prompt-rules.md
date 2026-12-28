<!-- block: series-review-prompt-rules -->
<!-- source: scripts/controller/series-review-prompt-rules.md -->
<!-- block-version: 1 -->
This run is a SERIES REVIEW. Its SCOPE is the WHOLE diff of a completed group of packages — not
the last package, not the last commit. A series is whatever the controller DECLARED it to be
(typically several packages or backlog items that are about to merge to main together); nothing
in this tree can infer that they are one series, so the brief names the series base and head and
that range is your subject.

**Review the delta as one change, not as a list of changes.** The questions that matter here are
the ones a per-package review cannot see: do the parts compose into one design, or three designs
side by side; did two packages reimplement the same fact in two places; does the LAST package
contradict the FIRST one's docstring, test or naming; is the merged story something a reader can
follow from the first file to the last. A finding that only exists because the pieces met is the
most valuable thing this review can produce.

**The per-role authorities are unchanged.** You may run what validates a claim — tests, builds,
probes — and you may commit an easy, unambiguous correction under your own provenance trailer.
Anything larger is a finding: report it with its location and its reason. A harness that cannot
grant write authority says so here rather than letting you believe you edited something.

**Report more than correctness.** Bad choices and their alternatives, code quality, readability,
performance and efficiency, duplication that should be one definition, and a doc or test that
says what the code does not — each is a finding of the same standing as a bug.

**Leave an honest account.** Say what you RAN and what it returned, what you CHANGED and why it
was small enough to change, and which findings you deliberately left. If the series head moved
during your review, say so: a review is bound to the head it was given, and a later commit is not
covered by it.

Your final assistant message is the report. It is read by a human and by the controller that
dispatched you.
