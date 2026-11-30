# assay — design guide (non-normative reasoning)

> **Why this file exists.** `nyxloom-trove/decisions.md` records *what* was
> decided, one line each. This file records *why*, and the abstractions the
> decisions rest on. A decision without its reasoning gets re-litigated or,
> worse, silently widened by someone who never saw the argument against it.
> Written 2026-08-06 from the design session that scoped v1; base revision
> `d87f028b`.

---

## 0. The one invariant

> **assay never renders a judgement it cannot make deterministically.**

Every exclusion in §7 and every tier in §3 follows from this. When a proposal
arrives that does not obviously belong, test it here first.
## Top-level version compatibility

The console entrypoint accepts `assay --version` before a lane is selected.
It uses the package's existing `__version__` source, prints one
`assay <version>` line to stdout, and exits 0. This keeps identity checks
side-effect free while allowing estate tooling to probe all first-party CLIs
with one top-level option.
At every nested parser depth, help, usage, and configuration diagnostics begin
with `ASSAY <version> — declared-lane judge` as line 1, before argparse usage
text. Normal command output is unchanged.

Verdict schema versions name exact evidence contracts. A hard cut has no
upgrade-in-place path because an older artifact cannot acquire provenance it
never recorded; consumers regenerate evidence they need verified under a new
schema. Keep the current and immediately preceding cut's adoption steps in
CONSUMERS so a skipped release still has a concrete upgrade path.

## 1. What assay is, in one paragraph

assay answers **HOW TO JUDGE** a change. It reads a project's declared lanes,
runs one declared command, judges the result against declared rigor levels,
and emits one machine-readable verdict per lane per commit. It does not choose
what to run (the project's lane file does) and it does not choose where to run
(an environment tool such as `ciu` does). It is a stand-alone library and CLI
with **zero runtime dependencies** — stdlib only.

## 2. Why it exists: four copies, and each one is the sole holder of something

`coverage_gate.py` exists four times across the estate and every copy has
diverged. The usual DRY argument is not the point; the *evidence* is:

| Copy | Lines | Sole holder of |
|---|---|---|
| `dstdns/scripts/coverage_gate.py` | 823 | multi-line-statement attribution (`statement_spans` + `attribute_line` + the `unclassified` third bucket, incl. decorators and match-case patterns); comma-separated multi-prefix `--source`; the `_is_test_path` skip |
| `topos/tools/coverage_gate.py` | 316 | directory-boundary prefix matching (`topos/src/topos` must not match `topos/src/topos_evil`); `_validate_cov_record` — malformed coverage JSON raises instead of yielding a silent green |
| `srdm/tools/covergate` (Go) | ~1000 | the `NoCode` bucket (a file with zero instrumentable functions leaves the ratio rather than counting uncovered); a `Considered` count so a 0/0 pass explains itself; block→line expansion with executed-wins-on-overlap; an already-parameterised `Evaluate(added, coverage, sourcePrefix, ext, failUnder, isTestFile, hasCode)` |
| `nyxloom/src/nyxloom/coverage_gate.py` | 472 | nothing — now a strict subset of dstdns's Python behaviour |

Two corrections to the P90 handoff's inventory, recorded because they change
what "take the union" means:

1. `--allow-excluded` and the NO-MEASUREMENT guard are **not** dstdns-only.
   nyxloom has both (`e03b0715`, `c7da4416`); srdm has NO-MEASUREMENT
   (`checkMeasurable`, `exitNoMeasurement = 3`). The handoff's 455-line figure
   predates them.
2. **topos is thinnest by line count and still holds two checks nobody else
   has.** "Thinnest" is not "least", and an extraction that treats it as the
   floor loses real behaviour.

**The union contains a policy contradiction, not only feature gaps.** topos's
failure text ends *"or mark a genuinely unreachable line with `# pragma: no
cover`"* — the exact act nyxloom and dstdns fail the gate for. A merged tool
must pick a side. assay resolves it by making `allow_excluded` a **required**
per-lane field, so each project states its position at adoption instead of
inheriting whichever copy it happened to fork.

**srdm's Go rewrite is the sharpest signal in the set.** A consumer needed the
capability badly enough to build it again in another language rather than adopt
a tool it could not consume standalone. The lesson is about *adoption cost*: a
capability priced at "install a library, write a config file" gets adopted; one
priced at "adopt an orchestrator first" gets re-implemented. That is observed
history, not theory.

And srdm's `Evaluate` signature is the strongest evidence the adapter boundary
is real: a Go author, working independently, factored out exactly the
parameters (`ext`, `isTestFile`, `hasCode`, `sourcePrefix`) that a
`LanguageAdapter` protocol needs. Two independent discoveries of the same seam.

## 3. The three tiers of evidence

The current rigor ladder and which levels are reachable per language are
defined by **SPEC RIG-010**, **SPEC RIG-020** and **SPEC RIG-040**. The
discussion here explains why those levels ask different questions.

assay carries evidence in three tiers. Conflating them is how a testing tool
grows into a policy engine or an LLM harness.

| Tier | assay's role | Determinism | Examples |
|---|---|---|---|
| **1 — COMPUTED** | derives the verdict itself, in-process | full | R0–R3: coverage, canary, mutation, serial/parallel parity, fail-before/pass-after |
| **2 — ADJUDICATED** | **invokes, or consumes the declared structured output of,** a declared third-party tool, and applies that tool's own decision | deterministic *given the tool* | SAST, SBOM/vulnerability, license, DAST, accessibility budget, visual regression, image provenance (B004) |
| **3 — ATTESTED** | ledgers evidence produced entirely elsewhere: validates shape, binds to commit, checks staleness — **never verifies** | none, and the artifact says so | adversarial review, production replay, ClusterFuzzLite findings |

Tier 2 does not violate §0: the judgement is the *tool's*, and assay's
contribution is either a declared threshold or a declared mapping from the
tool's own closed vocabulary to an outcome — both deterministic. The hazard
to watch is a missing or crashed scanner — that must be `ERROR` or
`NO_MEASUREMENT`, **never** `PASS`.

**"Invokes" is not the only Tier-2 shape, and B004's adjudicator is the
reason this table says "or consumes" now.** A-030 forbids assay orchestrating
infrastructure, and at S3/S4 assay runs *inside* a container where the tool
that would need invoking (`ciu`, talking to the docker socket) is not even
reachable. So B004's `judge.evidence[].source = "adjudicated"` entry never
invokes anything: the caller's own harness runs `ciu provenance --json`
*before* the lane starts and writes its output to a declared path
(`judge.adjudication_dir`); assay reads that ALREADY-PRODUCED document,
parses it against ciu's closed schema, and renders ciu's own decision — never
assay's — as the Tier-2 evidence entry. The judgement is still the tool's
either way, which is what keeps this Tier-2, not Tier-1: assay is not
deciding whether the images matched, only relaying and binding-to-commit a
decision `ciu` already made.

Tier 3 exists because the alternative is worse than it looks. TESTING-
METHODOLOGY is explicit that *"a runner cannot infer intent"* and that *"review
judges meaning"*. If assay simply ignores non-mechanical evidence, a verdict
artifact showing R0+R1+R2 green reads as *"this change is fine"* when the only
method that could have caught the defect never ran. **That is the 0/0-is-100%
bug at the level of the evidence table**, and it deserves the same guard.

What makes an attestation more than a rubber stamp — all of it mechanical:

- it names the commit it reviewed, which must be the commit under test or an
  ancestor of it; an unrelated or descendant commit cannot satisfy the record;
- it records its producer (model id or human identity), so a consumer can weigh
  it;
- assay diffs the paths the attestation claims to have reviewed between an
  ancestor attested commit and the commit under test. Byte-identical reviewed
  paths remain current; a changed reviewed path renders
  `NO_MEASUREMENT/STALE_ATTESTATION`. **assay cannot judge a review, but it can
  prove a review is stale.**
- the evidence entry always carries `verified_by_assay: false`. assay never upgrades an
  attestation.

The lane declares Tier-3 input under HOW, not as another rigor level (A-209):
`judge.attestation_dir` names one contained project-relative input directory
and `judge.evidence` is the ordered closed list of `(source,key)` identities.
Tier 2's `judge.adjudication_dir` (B004) is the same shape, one field over,
for `source = "adjudicated"` entries: PER-SOURCE, not a single toggle —
`attestation_dir` is present iff `judge.evidence` declares at least one
`source = "attested"` entry, `adjudication_dir` iff it declares at least one
`source = "adjudicated"` entry, and a lane may declare both dirs, one, or
neither. No location is ever derived. Every pair is legal even on R0-only
because external evidence and computed rigor are separate axes; declaring
either does not make R0 consume coverage/mutation/canary policy.

Asynchronous `PENDING` evidence is deferred until claim-level enforcement is
designed. It is not a seventh outcome hidden inside an evidence entry.

## 3a. Why the rigor levels are not redundant — three techniques, three defect classes

The most common objection to R2 and R3 is "we already have 100% coverage". The
answer is not that coverage is bad; it is that **the three techniques detect
disjoint classes of defect, and none of them finds the others'.**

| technique | the question it answers | the defect it alone catches |
|---|---|---|
| **R1 — coverage** | did this line *run*? | code no test exercises at all |
| **R2 — mutation** | would anything *notice* if this line were wrong? | assertions that execute the right code and prove nothing about it |
| **R3 — canary** | does the harness *report* a failure it was given? | a suite whose failures never reach the verdict |

That middle row is the one consumers underestimate, so it is worth a measured
example from this estate's own tooling rather than a hypothetical. A release
tool's change set reached a passing suite at **100% statement and branch
coverage** and its mutation campaign still found **six surviving mutants** —
one of them in the single line deciding whether a pinned version was stale.
Coverage was never wrong; it was answering a different question.

**Two shapes account for most survivors, and one of them is not a test defect.**

**A weak assertion.** Asserting an exception's *type* proves nothing when two
different causes raise the same type — a mutant that skipped one `raise` fell
through to a second, raised the same class, and the test passed. Assert what
distinguishes the causes, or arrange for the mutated path to *succeed* where the
correct path refuses.

**An equivalent mutant, which no test can kill.** Given

```python
if   pinned == highest:  ...   # current
elif pinned <  highest:  ...   # stale
```

the `elif` is reachable only when the values differ, so `<` and `<=` are
semantically identical there. No assertion can separate them.

**This is a defect in the code's shape, not a gap in the tests, and it is the
exact mirror of A-124/A-131.** There, a branch that cannot fire is a defect
wearing thoroughness as a disguise. Here, an *operator that cannot matter* is
the same defect — a redundant guard has made the comparison non-discriminating.
The repair is to restructure so every operator discriminates (lead with `<`,
then `>`, let equality fall to `else`), after which the ordinary equality test
kills both mutants. Coverage cannot see either defect; only mutation can.

This is also why `ALL_MUTANTS_EQUIVALENT` is a loud `INCONCLUSIVE` terminal and
not a pass: a run in which every mutant was provably inert has told you nothing
about your tests, and saying so is the only honest available answer.

## 4. The boundary with ciu, and why they are not one tool

D7's split is WHERE (ciu) / WHAT (the project) / HOW (a testing library).
Merging assay into ciu was considered and rejected. The ergonomic argument for
merging turns out to be empty — `ciu test --lane package` reads identically
whether the tools are merged or whether `ciu test` resolves WHERE and reads
assay's verdict artifact. What remains:

**The decisive argument is topological, and it is visible in ciu's own gate
today:**

```
docker run … tester-unified:local  bash -c 'cd {worktree}/ciu && pytest && python -m …coverage_gate …'
└─────────── ciu, OUTSIDE ───────────┘        └────────── assay, INSIDE ──────────┘
```

The coverage gate must sit next to the coverage artifact and the source tree —
inside the container. ciu issues `docker run` — outside it. Merging means
either shipping a container orchestrator into every test image, or splitting
the merged tool back in half at runtime. That is a boundary in the runtime
topology, not a preference.

Supporting arguments: ciu's dependency closure would grow with every technique
a consumer adopts (D7's own point); ciu changes when Docker/cgroups/compose
change while assay changes when a method is added, so merging couples two
independent release rhythms; and srdm/netcup-api-filter would have to adopt an
orchestrator to get a coverage floor.

This boundary remains one-way by construction. A lane may declare an optional
`environment_command` probe: `assay run` executes that zero-exit argv in the
invoking environment *before* repository, snapshot, or lane work and refuses on
failure. The probe lets a lane name "this command is meaningful here" without
giving assay container mechanics or letting a wrong dependency closure
masquerade as a product failure.

The refusal keeps ONE distinction (B032/A-321): a probe that exhausts its own
preflight cap reports `BUDGET_EXCEEDED`/`LANE_TIMEOUT` (exit 4), because gates
routinely retry a timeout and hard-fail a config error, and collapsing the two
makes them do the wrong thing on a real timeout. Every other probe failure -- a
missing binary, a nonzero exit, a signal death -- means the same actionable
thing and keeps rendering `ERROR`/`BAD_LANE_CONFIG` (exit 2). What separates
those is written to stderr as free text rather than widening the closed
reason-code vocabulary (A-138/A-170): the refusal names the lane, the cause, and
the declared wrapper to run via, which is what B010 asked for and what
`8a2a4731` shipped as 0 bytes. The cap itself is `runner.PROBE_BUDGET_SECONDS`
(30 s), applied as `execute_plan`'s `timeout=` argument -- the value it actually
reads -- so a hung probe can no longer spend the lane's whole declared budget
before the lane's own command starts.

Note also that ciu's gate currently reaches into a sibling project's source
tree — `PYTHONPATH=../nyxloom/src python -m nyxloom.coverage_gate` — which is
the concrete defect assay's existence deletes.

**The reciprocal discipline, taken from D7's own closing line:** if ciu ever
needs to grow a rigor score, or assay ever needs to grow a network name, the
split was drawn wrong — **reopen this note rather than widening either tool.**

## 5. Defaults doctrine (dstdns AGENTS §4.2a), applied

> *A default is legitimate only when it is a policy choice that is correct in
> the absence of information. It is a hazard the moment it substitutes for a
> fact that exists somewhere else.* Prefer **DERIVE**, then **READ**, then
> **FAIL**. Never invent.

This is not decoration; it changed four v1 decisions.

**`source_roots` is required, with no default.** All four copies ship anti-
pattern #1 — a literal standing in for a fact that lives authoritatively in the
project's layout: `default="src/nyxloom"`, `default="topos/src/topos"`,
`DEFAULT_SOURCE = "libs/common/src,applications/controller/src,…"`,
`-source internal -module srdm`. If any is wrong it measures the wrong tree and
**passes**. A library cannot ship any of them; it must read them.

### File-scoped source roots

**A nonexistent `source_roots` path fails at load time.** Apply the §4.2a test
— *if this is wrong, does anything fail loudly?* A typo'd source root matches
no changed file, so the gate returns 0/0 PASS forever. That is a laundering
gate, and none of the four copies guards it. Each entry may name an existing
directory or one existing regular file. A file entry selects exactly that
declared path and must reach it without traversing a symlink; declare its
resolved in-project path directly. This keeps the Git diff spelling aligned
with exact-file selection. Sibling files and sibling symlinks pointing to it
stay outside scope. Directory containment uses resolved paths, so an
in-project directory symlink can still name a directory root. Both forms
resolve under the project root, and an absent path or a path escaping through
`..` or a symlink refuses.

**An exact-file root must also exist as a regular tracked file at the judged
commit.** Config loading sees the invoking checkout, while R1/R2 execute from
the committed snapshot. An ignored or untracked local file can therefore pass
load-time existence checks but disappear from that snapshot; if Assay then
drops its file key, a changed-lines lane can measure nothing and return 0/0
PASS. Before the lane command starts, Assay checks the exact Git tree entry and
refuses with `ERROR`/`BAD_LANE_CONFIG` unless it is a regular file. Commit
the file or declare a tracked source path.

The ingested R2 path applies the same boundary to report keys before resolving
them: a report naming a sibling symlink cannot turn the resolved target into
evidence for an exact-file root.

**Coverage format is READ and cross-checked by DERIVATION.** The lane declares
it (it is a fact of the lane's own argv: `--cov-report=json` vs `lcov`), and
assay sniffs the artifact (`mode:` → go-cover, `{"files":` → coverage.py JSON,
`SF:` → lcov, `<coverage` → cobertura, `"statementMap"` →
`coverage-istanbul-json`) and **refuses on mismatch**. A lane whose
argv changed format and was not updated fails loudly instead of mis-parsing.

**`_derive_test_command` is deleted, not ported.** nyxloom's mutation gate maps
`src/<mod>.py → tests/test_<mod>.py`. That is a naming convention, not a
language fact, and it is anti-pattern #2 verbatim — the consumer inventing on
absence. The lane declares the argv; mutation runs that. This is a deletion for
doctrine, not for aligning copies, and it is the one place v1 deliberately does
not take the union.

**`env` is declared-only, with an explicit `env_passthrough` allowlist.** The
first proposal was "augment the ambient environment", which is quietly
incoherent: at S3 the lane runs in a container, where the host shell's
environment is *already* not inherited — Docker supplies the image's `ENV` plus
explicit `-e`. "Augment" would make the same lane file mean different things at
S1 and S3. The base comes from the execution context (a fact of WHERE), never a
value assay invents. A bare `argv[0]` is accepted only when `PATH` appears
explicitly in `env` or `env_passthrough`; otherwise the lane fails to load with
`BAD_LANE_CONFIG`. This prevents Python/libc's implementation-default executable
search from becoming an undeclared input. An argv containing `/` needs no PATH.

**Project-wide passthrough defaults are explicit policy (B140).** A lane file
may declare `[defaults].env_passthrough` once to list common allowed names. The
effective lane list is the defaults followed by the lane's own list, with
duplicates removed while preserving first occurrence. A lane may omit its own
`env_passthrough` key only when `[defaults]` is present; a missing project
table never causes Assay to invent names. Names in the effective list must not
also appear in that lane's fixed `env`. No built-in passthrough list exists.
The verdict records the effective names as `env_passthrough`, including names
that were allowed but absent from the invoking environment; `env_effective`
continues to record only values that were actually present. This wire addition
is verdict schema v14.

**`env_required` is the subset whose ABSENCE refuses the lane (A-254).** A
passthrough name that is not set is silently dropped — `env_effective` copies a
name only when the source has it — which is correct for an optional input and
actively wrong for an *identity*. A lane that passes a container image revision
or an instance id through in order to RECORD it in the artifact otherwise emits
a clean `PASS` carrying no identity at all, and nothing anywhere says so: the
absence of a value read as the absence of a requirement, which is A-025's rule
broken one layer down.

Naming a passthrough variable in `env_required` makes it a precondition. The
refusal is `ERROR`/`BAD_LANE_CONFIG`, decided **before any Git work**, so a
dirty tree cannot mask a missing identity; a name in `env_required` that
`env_passthrough` does not declare is refused at *load*, because no environment
could ever satisfy it. This is what lets an environment invariant hold by
construction rather than by hope:

```toml
schema_version = 2

[lanes.integration]
scope = "S3"
rigor = ["R0"]
enforcement = "gate"
argv = ["pytest", "tests/integration", "-q"]
env = {}
env_passthrough = ["PATH", "CIU_INSTANCE_ID", "CIU_IMAGE_REVISION"]
env_required    = ["CIU_INSTANCE_ID", "CIU_IMAGE_REVISION"]
budget = "20m"
allow_argv_append = false
```

### Redacting passthrough environment values (B142)

On every outcome where the lane resolved, including refusals (A-036),
`env_effective` keeps each present passthrough name with the fixed value
`"<passthrough>"`. The sibling
`env_effective_passthrough_sha256` maps exactly those present names to the
full SHA-256 of the value's original environment bytes. On POSIX, UTF-8
`surrogateescape` preserves bytes that are not valid UTF-8. Names allowed but
absent remain in `env_passthrough`, but have no `env_effective` or digest
entry. Fixed `env` values and infrastructure facts remain recorded as before.
The child process still receives the original environment value; output is
redacted before it is retained or serialized. If stdout or stderr contains an
exact passthrough value, masking happens before the tail is truncated or serialized.
This prevents a command that echoes a DSN across the tail boundary from
leaving its remaining credential characters in the verdict. The same
pre-truncation masking applies to crashed-candidate tails saved in mutation
resume state, failed environment-probe diagnostics, and the Go
statement-position helper's stderr refusal.

This is a recorded fingerprint, not verification of the environment. A
subsequent run with a different value produces a different digest, which a
consumer can compare across verdicts. `assay verify` checks the artifact's
marker, key set and digest format; it does not have the live environment and
cannot tell whether a digest matches the original process input. The hash is
unkeyed SHA-256, so a low-entropy or guessable secret may be recovered by
trying candidate values. It is for equality/change comparison, not secrecy or
authentication; do not treat it as a password-hashing scheme.

The digest field was added before the first v14 release. The v15 schema keeps
that finalized field shape; no consumer has to distinguish the earlier draft.

Two caveats that matter:

* **`env_effective` is recorded, not verified.** The marker and digest say
  what value the producer read, but assay does not compare it with an external
  expected identity. This is transparency, not a claim — see §3 on what makes
  something evidence.
* **Never put raw secrets in declared `env`.** Those values are committed in
  the lane file and remain verbatim in verdicts; only values arriving through
  `env_passthrough` receive the marker and fingerprint. Exact echoes of those
  passthrough values in command-output tails are masked as well.
* **(B025) One exception, flagged rather than silent.** A refusal whose OWN
  cause is an unresolvable infrastructure declaration cannot safely record
  the real `env_effective` — neither the infrastructure fact nor any
  `env_passthrough` name could be completed — so it falls back to exactly
  `lane.env` (a true, if partial, subset) and sets a sibling top-level
  `env_effective_incomplete: true`. Every other verdict, including every
  other refusal, implicitly means `false`; this is the one case where
  "every outcome where the lane resolved" is honest about `env_effective`
  only alongside that flag.

### A whole-target `target` names a regular file, never a directory (A-260)

B005's whole-target judge (§6) applies this same doctrine one layer down, and
the applied form is stricter than `source_roots` because the failure mode is
worse. `source_roots` fails loudly at load time when it names a path that does
not exist; a `whole_target` `target` must additionally refuse the shape that
*does* exist but silently under-measures.

A draft of B005 let a target name a directory, expanding it to every
adapter-recognised source file beneath it, with the anti-vacuity guard applied
to the expansion rather than to each declared file. That is anti-pattern #2 —
the *consumer* (the expansion) inventing coverage for files it never actually
checked are measured. Concretely: a directory expanding to 36 files, of which
one appears in the coverage artifact, **passes** — the other 35 go silently
unjudged, which is `--cov`'s own vacuity hole with a first-class judge wrapped
around it, precisely the hole B005 exists to close. The rule was withdrawn
before shipping (see `nyxloom-trove/W1-CARVE-branch-coverage-and-whole-target.md`
§5's Declaration bullet, kept struck through rather than deleted, so the next
proposal to relax this starts from why the last one failed rather than from a
blank page).

What ships instead: `evaluate._resolve_whole_target` refuses a non-regular-file
target — a directory, a symlink, anything but a tracked regular source file
under a declared source root — with `ERROR`/`BAD_LANE_CONFIG` naming it. A
target present in `targets` but absent from the coverage artifact, or present
with zero executable lines, is `NO_MEASUREMENT`/`TARGET_NOT_MEASURED` rather
than a vacuous 0/0 PASS — the anti-vacuity guarantee that is the entire point
of B005: **every declared target is either measured, or the lane refuses**,
never silently absent from what was judged. The accepted cost is real: a
consumer owning 25 modules names 25 paths, and a file somebody adds is not
judged until it is declared — the honest failure direction, since an
undeclared file is visibly missing from `targets`, where an unmeasured file
under directory expansion was invisibly present.

### An unbounded R2 baseline remains caller-watched (A-457)

For a native R2 lane with `budget = "unbounded"`, the pre-sweep baseline
still runs with `timeout=None`. `budget_per_candidate` bounds one mutant
command; the first baseline may also pay cold-cache, fixture-setup, and
first-run compilation costs that later mutant invocations do not. Reusing its
bound for that startup work can stop a healthy lane. Assay does not add a
`budget_per_baseline` key or give `budget` a second meaning. The caller owns
stall detection, consistent with the rest of the unbounded-lane policy.

With `--progress`, the baseline's `command_running` heartbeat is the signal
for that external watch. The heartbeat is observability only: it neither
sets a timeout nor changes the verdict, and `assay verify` does not read it.
The real-run test pins `timeout=None` for the baseline and the declared bound
for each mutant. README describes the feature; [CONSUMERS](CONSUMERS.md#budget--unbounded-the-recommended-shape-for-a-long-mutation-lane-b067)
shows the invocation.

## 6. The verdict contract

The current outcome and exit mapping, reason vocabulary and rollup are defined
by **SPEC VER-010**, **SPEC VER-020** and **SPEC VER-030**. A consumer applies
the lane's enforcement policy (**SPEC VER-100**) and the dirty-path rule
(**SPEC CON-075**). The rationale below explains why the verdict has separate
machine-readable and human-readable channels.

### Six outcomes

| Exit | Outcome | Meaning | Already exists as |
|---|---|---|---|
| 0 | `PASS` | verdict rendered, floor cleared | all four copies |
| 1 | `FAIL` | verdict rendered, adverse | all four copies |
| 2 | `ERROR` | assay broke — bad config, unreadable artifact, exec failure | `CoverageGateError` (3 copies) |
| 3 | `NO_MEASUREMENT` | preconditions make any verdict vacuous | `NoMeasurementError` (3 copies) |
| 4 | `BUDGET_EXCEEDED` | lane ran, exceeded its declared budget | `gate_runner`'s 124 sentinel |
| 5 | `INCONCLUSIVE` | ran; instrument rendered no judgement | `gate_canary.inconclusive`, `INCONCLUSIVE_NO_MUTANTS` |

The six outcome categories were not invented—each already existed as a concept
somewhere in the estate. V4 adds reason names only where a now-reachable fact
would otherwise collapse into a different category. Every non-zero outcome is
not a pass; whether it blocks is the consumer's application of enforcement.
The split drives diagnosis and retry policy.

A required `reason_code` names the cause without proliferating exit codes. The
enumeration is **closed** — an implementer that needs a code not listed here
must stop and ask, never invent one:

| Outcome | `reason_code` |
|---|---|
| `PASS` | the key is **omitted**, not null. A pass has no cause to name. |
| `FAIL` | `UNCOVERED_LINES`, `UNCOVERED_BRANCHES`, `EXCLUDED_LINES`, `UNCLASSIFIED_LINES`, `MUTANTS_SURVIVED`, `CANARY_SURVIVED`, `COMMAND_FAILED`, `RED_FIRST_UNPROVEN` |
| `ERROR` | `GIT_FAILED`, `UNREADABLE_ARTIFACT`, `FORMAT_MISMATCH`, `BAD_LANE_CONFIG`, `EXEC_FAILED`, `OUTPUT_WRITE_FAILED`, `MUTATION_DISCOVERY_FAILED` |
| `NO_MEASUREMENT` | `DIRTY_TREE`, `HEAD_CHANGED`, `BASE_IS_HEAD`, `EMPTY_COVERAGE`, `BRANCH_UNAVAILABLE`, `TARGET_NOT_MEASURED`, `MISSING_ATTESTATION`, `STALE_ATTESTATION`, `MISSING_EXTERNAL_TOOL`, `PROVENANCE_UNVERIFIED`, `CGROUP_OBSERVATION_UNAVAILABLE` |
| `BUDGET_EXCEEDED` | `LANE_TIMEOUT`, `MUTANT_LIMIT_EXCEEDED`, `SNAPSHOT_LIMIT_EXCEEDED`, `CANDIDATE_HUNG` |
| `INCONCLUSIVE` | `NO_MUTANTS`, `MUTATION_UNSUPPORTED`, `CANARY_INCONCLUSIVE`, `ALL_MUTANTS_EQUIVALENT` |

**Two codes join the table at schema v10 (Wave D), and both are RESERVED —
the pattern `MISSING_EXTERNAL_TOOL` set (A-013/A-086/A-144): a code lands in
the bump the project is already paying and its producer renders it later, for
free, rather than costing a second cut of its own.**

- **`NO_MEASUREMENT`/`PROVENANCE_UNVERIFIED`** (B004/A-276/A-430) — assay
  could not establish WHICH artifact the lane's tests ran against: the
  adjudicated image-provenance document is absent, unreadable, carries an
  unaccepted `schema_version`, or reports a mismatch. Payload-free; the
  discriminating detail lives in the input document and in the claim's
  `detail`. **A mismatch is `NO_MEASUREMENT` and never `FAIL`**: it says the
  measurement's subject is unknown, not that the code is bad, and a `FAIL`
  would let a consumer read "the code is bad" off a deployment fact.
- **`NO_MEASUREMENT`/`CGROUP_OBSERVATION_UNAVAILABLE`** (B148/A-494) — native
  R2 has selected candidates, but the process cannot inspect the full cgroup
  v2 ancestor hierarchy B145 requires. Assay retains completed R0/R1 claims
  and reports only R2 as unavailable; independent R3 can still run. A
  missing or uncomparable candidate-time resource window is optional telemetry
  after preflight and does not abort the R2 campaign; WP1 classifies the
  candidate from its termination evidence.
- **`FAIL`/`RED_FIRST_UNPROVEN`** (F015/M7, A-433 as amended by A-434 under
  DA-R18) — the R4 red-first (`fail-before/pass-after`) claim's judged
  refusal: assay materialised both commits and ran the declared tests on
  both, and the property did not hold. Either the test PASSED at the broken
  commit (it does not discriminate the fix) or it did not PASS at HEAD; WHICH
  is read off the claim's two recorded outcomes and its `detail`. It is a
  judged **`FAIL`**, not a `NO_MEASUREMENT`, because both runs completed and
  assay therefore measured something — `CANARY_SURVIVED` one rung down.
  Deliberately not `COMMAND_FAILED`: that is R0's statement about the LANE's
  declared command, R3 likewise maps neither of its own two runs onto it, and
  on a claim whose before-run is *expected* to fail a bare `COMMAND_FAILED`
  could not say which side failed. Every failure of the MECHANISM itself
  (snapshot, overlay, deadline, unreadable output) keeps the code its own
  substrate already raises.

**A third code joins the table without a schema-version bump (B091/RW-33,
additive under v11):**

- **`BUDGET_EXCEEDED`/`CANDIDATE_HUNG`** — a `LivenessRunner`-classified
  idle stall for a native R2 mutation candidate: no `test`/`session_finish`
  progress AND no process-tree CPU growth (or a `session_finish` seen with
  the process still alive 30s later and no event/output progress for a full
  30s grace). Distinct from `LANE_TIMEOUT`'s genuine
  elapsed-budget expiry so `mutation._classify_mutant_result` can report
  `hung` as a bucket separate from `budget_exceeded` — the two score
  identically (both excluded from `killed/(killed+survived)`) but are never
  the same sentence (RW-33: a CPU-spinning mutant is NOT hung, it hits the
  ordinary budget ceiling instead). Raised only via
  `assay.liveness.LivenessHungExpired`, a `subprocess.TimeoutExpired`
  subclass; every other `process_runner` never raises it, so this code is
  unreachable for R0/R1/R3 and every non-liveness R2 call site.

#### Liveness pressure and resource evidence (B107)

An idle event gap is not enough to call a candidate `hung`: scheduler,
memory, I/O, or cgroup-quota stalls can produce the same quiet event stream.
The runner samples process-tree CPU together with cumulative PSI for the
visible host and candidate cgroup, plus the candidate cgroup's CPU throttle
counters. These are aggregate counters, not a measurement of this process's
lost runtime, so the monitor does not prorate them into estimated candidate
time. A `hung` result requires a complete time-aligned trace and a full
eligible idle/CPU window with no observed pressure. Any positive pressure or
throttle delta freezes the liveness and CPU-growth clocks for that poll
interval. An unreadable source or counter reset also starts a fresh idle
evidence window at the next usable observation; only unchanged, well-formed
observations advance it. This intentionally errs toward an
incomplete candidate instead of allowing host load to choose a functional
mutation result.
The live process-tree CPU sum can decrease when a descendant exits. A decrease
breaks comparison with earlier CPU readings, so both the monitor and cached
evidence validator restart the trailing CPU window there; subtracting across
that boundary could falsely certify a busy candidate as quiet.
The validator also derives idle time from the retained trace's first and last
eligible timestamps and checks event/output counts throughout. It refuses a
cached `hung` claim if the trace omits those counts, shows intervening
progress, or claims more idle time than it retains.

The independent configured per-candidate wall budget still bounds the run.
If it expires before a clean, complete liveness window is available, the
candidate is `budget_exceeded` and the mutation lane is incomplete; resource
pressure cannot turn it into `killed`, `survived`, or `hung`. Each stopped
candidate retains `liveness_resource_evidence` in its progress and mutation
state records: the decision, eligible/wall elapsed times, candidate-tree CPU
samples, counter deltas, and the complete resource snapshots. The trace is
bounded at 1024 samples; once truncated, that idle interval cannot certify a
hang, and a configured-budget expiry remains incomplete. Cached `hung`
records without a structurally valid complete trace are refused and rerun.

#### Per-candidate resource, phase and startup evidence (B111, AP-6)

Every candidate records `phase_seconds` (`materialize`, `command`, `integrity`,
`teardown`, the worker's own monotonic split); a liveness candidate also
records `startup_seconds` (`to_session_start`, `to_first_test`). Both are
Assay's own clock.

**Resource numbers are not Assay's (B206, assay 12).** Assay used to sample a
candidate's process tree itself (`cpu_seconds`, `peak_rss_bytes`,
`write_bytes`, `judge_rss_bytes`); that duplicated the cgprofile observer, and
the numbers carried no record of their source or why they were missing. The
observer is now the single source. For every started native candidate the
process that spawns the root (the isolated window host, or the coordinator for
an injected in-process runner) sends `window-open` right after spawn and
`window-close` after the root exits and before it is reaped, so the daemon reads
exact CPU; the root is a child subreaper, so orphaned grandchildren stay in its
tree. The reply becomes the candidate's `resource-profile/1` object: `status`
(`MEASURED`, `PARTIAL`, `NO_MEASUREMENT`), one `reason` code when there is no
measurement, `wall_seconds` (Assay's own clock, always present), and the
daemon's `metrics`, `missing` reasons, `sources`, `context` and `attribution`.

There is no fallback and no second sampler. If the observer is absent, refuses,
errors, or does not speak contract 3, the profile is `NO_MEASUREMENT` with the
reason, and the lane runs and judges unchanged. The coordinator owns the
run-wide policy (`ProfileCollector`): contract support is asked once, three
consecutive failures stop the asking, and each candidate's exchange is a plain
JSON record sent back over the window-host protocol. The only `/proc` read
left in liveness is the CPU progress of the process tree (`/proc/<pid>/stat`),
a control input for hang detection that is never recorded; a source test pins
that no module other than the observer client reads `/proc/*/io`, `statm`,
`smaps`, `memory.peak` or `io.stat`. The B107/B145 pressure and limit reads of
the liveness monitor are control inputs of the same kind and are unchanged.

The `candidate` progress event carries `profile`, `worker_count` and, for a
killed candidate, `first_failing_test` beside `phase_seconds` and
`startup_seconds`; the state record's `resources` map carries only the phase
and startup fields and gains `profile`, `worker_count` and
`first_failing_test`; and `profile-<lane>.jsonl` next to the progress file holds
one profile per candidate. The baseline `test` events carry the tests' own
`setup_s`/`teardown_s`. The monitor writes a `<events>.resources.json` sidecar
(`format`, `spawned_at`) on every exit path. Profiles never enter a
classification, a bucket or the `judge_sha256` inputs, and the verdict carries
only counts of them (`judgment.r2.profile`); they exist so a campaign can be
sized from measurement rather than from the declared budget.

#### Native R2 cgroup resource-limit events (B145)

A candidate that reaches a process or memory limit has not shown that the test
suite caught a mutant. Before native R2 starts candidates, Assay requires a
verified cgroup v2 path through the hierarchy root. It prefers its local view;
when that view specifically proves ancestors are hidden, an explicitly
configured peer-bound observer may provide the complete ancestry. No other
local-reader failure falls back to a remote view. The sampler reads
`/proc/thread-self/cgroup`, because a worker thread in a threaded cgroup v2
subtree can have a different cgroup from the process leader; `/proc/self/cgroup`
would identify the wrong execution context. The capability guard likewise
reads `/proc/thread-self/status`: Linux capabilities are per-thread, and
`/proc/self/status` reports the main thread's sets. Assay selects the hierarchy
mount ID from `/proc/self/mountinfo`, then checks the mount ID of the opened
hierarchy and each opened control file through `/proc/self/fdinfo`. It reads
control bytes from the same checked file descriptor. This catches a later
overmount on a parent path as well as one directly covering a sampled cgroup
path.

Keep three questions distinct. R2's mutation result asks whether the tests
detect the changed behavior. B145's event samples ask whether process or memory
limit enforcement could have disrupted that test command, so an infrastructure
failure is not scored as a mutant kill. They are not a resource-usage profile;
CPU time, peak memory, and pressure measurements belong to separate runtime
and liveness evidence.

#### The check reads the commit, never the checkout (B525)

An explicit test-file argv is a promise R2 has no way to keep: the list is
what runs against every mutant, and a test added later outside it silently
contributes nothing. B525 makes that visible, and three choices are worth
stating rather than rediscovering.

**Why the judged commit's manifest, not the working tree.** The question is
"which tests COULD notice this line", and the honest source is the tree R2
measures. The prepared snapshot's manifest answers it from committed objects,
so a test file the lane's own command created during the run cannot enter the
answer -- which is exactly the file that would make the check meaningless.
Reading a test file goes through the same fail-closed blob reader the mutation
targets already use.

**Why warn by default, refuse only on request.** A lane may deliberately run
one file against one target class, and a check that refused would break a
healthy, intentional lane. The warning names the file, the target it reaches
and the two remedies, and the run's outcomes are untouched.
`strict_test_selection` exists for the lane author who wants the omission to be
a hard error, and the loader refuses it where the check cannot run at all so it
never becomes a switch that does nothing; on an argv with no positional test
file it is accepted and has nothing to check.

**Why static AST imports and only the four documented forms.** A transitive
walk would need the whole import graph of the repository and would still miss
dynamic imports; a name-based scan would match comments and strings. Static
syntax is the strongest claim the check makes without pretending to know more
than it does, and the consumer guide lists what it cannot see:
indirect and relative imports, wrapped argv, other languages, ingested lanes,
filters, and merged shard results.

The message text is pinned in one module
(:mod:`assay.selection_check`), and both the tests and the consumer guide
quote it, so the wording a consumer greps for cannot drift from the wording a
run prints.

#### Native and ingested R2 campaign features

Language support does not by itself determine who owns a mutation campaign;
the `judgment.r2.producer` value does. Python and SQL are currently registered
for native R2, so Assay creates and executes each candidate. They share the
same resumable candidate state, `--rejudge` controls for survivors or other
selected outcomes, candidate progress records, and candidate-local cgroup
event evidence. The language adapters differ in how they find and rewrite
mutation sites; the campaign executor and its attribution rules are shared.

JavaScript/TypeScript R2 is an ingested path. The lane's external tool runs the
campaign and produces the report; Assay validates and scores that completed
report. Assay therefore cannot resume or rejudge the external tool's
candidates, emit their per-candidate progress, or bracket each candidate with
its own cgroup event samples. The external producer owns retries and any
per-candidate measurements it offers. Go R2 is not registered and has no such
campaign path.

Other diagnostics remain command-dependent even within native R2. The
pytest-backed liveness plugin can provide owner-test progress (`test` events,
`tests_completed`) and sampled process-tree CPU/RSS for a supported pytest
command; it does not make those fields a guarantee for every language or test
runner. Native R2's cgroup `pids.events` and `memory.events` checks instead
protect the mutation result from limit interference. Neither mechanism is a
substitute for cgprofile's separate lane resource profile.

#### Native R2 parallel candidate windows

Native candidates share the lane cgroup and event counters, so a counter
increment inside overlapping candidate windows cannot be attributed to one
candidate alone. PR1b keeps that uncertainty conservative: the coordinator's
`LimitLedger` snapshots counters at each window boundary, and every window
whose sequence range overlaps an event receives that event, including events
reported only by a visible ancestor. AP-1 precedence keeps PASS as
`survived`; a failing candidate with an overlapping positive limit event is
`crashed`. A window with no overlapping event follows the existing
termination classification. Thus parallel work may conservatively reduce
mutation credit, but cannot turn an observed resource-limit failure into a
`killed` result.

The native lane may declare `judge.mutation.jobs_max` (with `jobs` as a config
alias). When declared, it caps `assay run --jobs N`; Assay never derives N
from the host. An omitted ceiling remains absent from the loaded lane and its
declaration round-trip; execution still defaults to one worker, so values
above one require an explicit ceiling. Values above 1 require a prepared workspace
that advertises `cheap_clone` and the PR1a isolated command-window host. The
bounded scheduler submits at most N windows, writes candidate progress and
state on the coordinator in candidate-index order, and keeps resume identity
independent of N. WP7's end-of-sweep retry remains serial. Native pilots still
require `--pilot-jobs 1`; `--jobs` is refused with `--candidates-file`.

Verdict schema v20 records the campaign's maximum worker count as
`judgment.r2.jobs` with the matching attribution (`serial` for one worker,
`overlap-conservative` for more) and the candidates per worker count as
`judgment.r2.worker_counts`. Resume identity deliberately does not include the
worker count, so a candidate result may be reused at a different count; each
state record therefore stores the `worker_count` that produced it, and the
verdict derives the maximum and the per-count totals over resumed and executed
records (B203, closed by v18). Progress retains its run and worker events for
resume revalidation. See the
[v18-to-v19 consumer migration](CONSUMERS.md#migration-notes-v18-to-v19).

WP8 also removes the host-varying `cleanup_seconds` from process-tree evidence,
records the leader signal and identities of outliving descendants, and carries
the completed suite's underlying outcome when cleanup discovers a leak. The
candidate remains `crashed`: retaining the diagnostic outcome must not turn an
unclean process tree into mutation credit. `canary_attempt.cause` records
`receipt`, `absent`, or null, so verification can re-derive the R3 attempt.

### Candidate outcome errors and process-tree leaks (B251)

The command result and the process-tree result answer different questions. If
the leader exits normally, Assay has a completed command outcome even when
descendants remain alive; the final mutation bucket is still `crashed` because
the process tree was not clean. The window-host protocol preserves that
underlying command outcome across its worker boundary. A timeout or liveness
stop is incomplete execution, so it keeps `budget_exceeded` or `hung` after
cleanup and has no completed `underlying_outcome`.

Final candidate projection is isolated per candidate. If validation of one
native candidate's `MutantOutcome` raises `ValueError`, Assay records that
candidate in `crashed`, with `candidate_error.reason_code = EXEC_FAILED` and
the bounded exception text, then continues the ordered sweep. The candidate
counts in `total` and remains in the final verdict. A projection failure earns
no kill credit because the outcome could not be validated. The optional
`candidate_error` field is native-only and legal only in `crashed`; its message
is capped at 2048 UTF-8 bytes. This is the narrow diagnostic needed to preserve
the failure without turning one candidate's validation defect into a lane-wide
abort. Validate the final candidate outcome before its first mutation-state
write, so the crashed bucket and error evidence are committed together; resume
never trusts a pre-projection bucket. Judge identity `/15` makes the known
pre-fix `/14` completed-leak record a cache miss; current malformed records
still fail structural checks. The one exception is a malformed diagnostic
`resources` value, which alone makes a record a cache miss (B186).

Assay samples `pids.events` and `memory.events` at the candidate cgroup, and
samples `pids.events.local` and `memory.events.local` at every visible active
ancestor. A finite `pids.max` or `memory.max` requires its regular event file
and effective local event evidence: the `.local` file, or the regular file
when verified mount options make it local. It also samples unlimited active ancestors because a finite limit
can exist higher in the chain. `memory.events:max` counts attempts to exceed
the memory boundary, including attempts where reclaim succeeds and the OOM
path does not run. Assay retains this as resource telemetry but does not
invalidate a candidate from this counter alone; `oom`, `oom_kill`, or
`oom_group_kill` evidence does. Bounded pilots record `max` events without
turning them into mutation failures.
`oom_kill` also captures a global
OOM kill in the candidate when its own `memory.max` is unlimited. Assay must
inspect ancestors because an ancestor can impose a stricter effective limit
than the candidate's own cgroup reports. For example, a leaf with
`pids.max = max` can still have a fork refused when an ancestor's finite
`pids.max` is reached.

In each candidate window, Assay uses the candidate's ordinary event files and
candidate-local event files, then the ancestors' local event files. A positive
candidate `pids.events:max`, `memory.events:oom`, `oom_kill`, or
`oom_group_kill` delta is evidence for the shared termination classifier; a
clean PASS remains final, while a non-clean test failure with the event becomes
infrastructure-affected. The observed event takes precedence over a
report-backed FAIL, even when the current run has a clean failed-call witness.
A `memory.events:max` delta remains
telemetry because the kernel can satisfy the allocation through reclaim. The
local sample also
covers an increment between sequential reads of the regular and local files.
A sibling can change a shared ancestor's hierarchical count without changing
that ancestor's local count, so that hierarchical-only change does not
invalidate an unaffected candidate. A positive local failure-relevant event at
an ancestor with no candidate event counts conservatively as a limit hit for
that candidate. This may include an event from other work sharing the ancestor,
but the candidate window overlapped a real limit event, so Assay withholds kill
credit. `memory.events:max` remains telemetry, including at ancestors, and is
excluded from this attribution rule.
The candidate's ordinary event file
becomes local when `pids_localevents` or `memory_localevents` is enabled. For
each active controller in that mode, Assay requires the candidate cgroup to
have no child cgroups, so the local file still covers its execution; an
inactive controller's mount option alone does not block a candidate. The
cgprofile observer uses contract 2 to provide both scopes to a private
cgroup namespace. Assay refuses contract 1 because that response cannot
distinguish a sibling's subtree event from a shared ancestor's own limit event.
Contract 2 is the only supported resource-observer contract; the daemon's
separate control protocol remains contract 1. The mount mode and event-file
availability are bound across before/after samples. See the
[Linux cgroup v2 documentation](https://docs.kernel.org/admin-guide/cgroup-v2.html)
for the event and localevents semantics. Every visible cgroup2 mount
exposing the sampled hierarchy must be read-only. Assay also checks the
underlying `cgroup.procs` inode permissions on the candidate cgroup and every
ancestor. A read-only mount alone cannot stop `CLONE_INTO_CGROUP` from moving a
candidate into an existing child; the kernel checks inode permissions without
the mount's read-only flag. Assay refuses when candidate credentials or
capabilities can write those files, and refuses overmounts that shadow a
sampled path. A hidden ancestor is still a refusal unless the caller explicitly
supplies the separate observer-only endpoint described in
[`CONSUMERS.md`](CONSUMERS.md#native-r2-resource-limit-observation-b145).
Availability is capability-based rather than a fixed kernel-version check:
Assay probes local event files and mount options because distributions can
backport interfaces and mount configuration changes event scope. When neither
a local event file nor its verified localevents option is available, preflight
withholds only R2 and preserves completed R0/R1 claims.
The candidate and ancestor-local comparison is the sole event classifier;
there is no separate gate-wide `memory.events` OOM check around a candidate,
because that aggregate can include an unrelated sibling's event. A positive
event in an ancestor's own local counter with no positive candidate delta is
conservatively counted against the candidate, including when that candidate
counter is unavailable throughout the stable window. The event may be shared
with other work, but the command window overlapped a real limit event. The
exception is `memory.events:max`, which remains telemetry at every level. A
hierarchical-only ancestor delta still does not count, because it can originate
in a sibling subtree.

The cgroup path, mount identity, controller-file presence and localevents mode
form the window identity. A change to that identity makes the window
unobserved. Configured `pids.max` and `memory.max` values are compared
separately: a value change does not invalidate monotonic event counters, so
the candidate keeps its resource evidence and progress carries one advisory
line plus the additive `resource_limit_changes` field. Every `candidate`
progress event includes this field, as an empty list when no values changed.
Counter attribution selects active event files independently of whether either
configured limit is finite.

For each started full candidate command, Assay tries to read the selected
counters immediately before and after it. If the lane stops before a full
command starts, that candidate remains `budget_exceeded` and may carry a
shared zero-duration sample taken after already-submitted work finishes.
Replacement materialization or a saved-witness replay may already have run;
the shared sample does not describe that earlier work or prove it did not
happen.

After the required pre-candidate capability probe succeeds, a missing endpoint
or an uncomparable window is telemetry with status `unobserved`. Assay records
the reason in the private mutation state and candidate progress stream, emits
one advisory line, omits `resource_limit_evidence` from that candidate's v20
verdict entry, and continues the campaign. An identity change reports the
specific cgroup index, path or mount, controller file, or observation-mode
field that changed. A configured limit-value change leaves the window
observed; progress reports its old and new values in `resource_limit_changes`.
The candidate is classified with `termination.classify()`: a PASS with an
exited leader remains `survived`, while a PASS with a signaled leader is
`crashed`. A bare nonzero exit without resource evidence is `crashed`, because
the missing window cannot rule out a limit-caused failure. The report exception
is narrow: only a current-run pytest failed-call witness with session and
process exit status 1, paired with a clean process-tree leader exit, counts as
`killed` without resource evidence. This is the complete structured report
exception for an unobserved window, as §2 specifies; a shell-wrapped signal
status such as 137 is not such a report. Process, timeout, and other
infrastructure outcomes keep their classifier buckets. Any positive
failure-relevant event in the candidate or an ancestor's own local counter
makes a non-PASS candidate `crashed`, with or without a failed-call report. A
positive `memory.events:max` delta alone stays telemetry.

A positive event during a completed witness-prefix replay discards the replay
and falls back to the full command, which receives its own resource window. A
replay execution error propagates and does not trigger this fallback. The full
hierarchy preflight remains fail-closed: an
unavailable local view or explicit observer after R0/R1 preserves those claims
and marks only R2 as unmeasured before any candidate starts. Empty or
unsupported candidate sets do not require observation, and inventory failures
remain typed refusals rather than empty-set results. Worker
creation failure at the executor boundary yields a payload-free
`ERROR/EXEC_FAILED`, so a `RuntimeError` such as `can't start new thread`
cannot escape the verdict path. This contract observes cgroup v2 events; it
does not detect per-process limits such as `RLIMIT_NPROC` or `RLIMIT_AS`.

`assay verify` independently checks the evidence shape, subtraction, and
bucket. An omitted candidate resource field is valid after preflight for a
PASS, and for a `killed` result only when its current-run failed-call witness
proves the normal test failure. Any positive failure-relevant delta on a
`killed` entry is rejected even when a witness is present. Resume state carries an explicit unobserved
marker and reason; a cached bare nonzero FAIL without the witness is rejected
and rerun as `crashed`. Records with no evidence form or with contradictory
terminal evidence are also refused for reuse. In particular, an old `crashed`
record for a PASS under a limit event fails revalidation and the candidate is
rerun. The
B145 worker guard advanced the judge identity to `/7`, B114 cold-witness
identity inputs advanced it to `/8`, the RG-89 observer policy advanced it to
`/9`, and B155's event-scope attribution advances it to `/10`; older records
are cold starts. The mutation-state schema number
does not change: this is a change in what the judge identity covers, not the
record's outer shape. The v15 verdict shape adds B145's execution evidence
only to native outcomes; ingested mutation reports do not claim local
execution counters.

#### Host cgprofile socket endpoints

The host endpoint record owns the socket location. Assay's registered
launchers read `CGPROFILE_OBSERVER_SOCKET` from their process environment; a
launcher that duplicates the socket path or translates it for a container
creates a second fact that can silently drift from the service owner. Assay
therefore binds the endpoint's parent directory read-only at the identical
path and passes the same socket path as `ASSAY_RESOURCE_OBSERVER_SOCKET`. The
observer-enabled Assay lanes declare that value as `required-env`, so a missing
endpoint refuses before the lane command starts. No fixed path or allowlist is
needed. Run-Gate's environment reader and lane passthrough are WP-E3; the
Netcup runner's export is WP-R1. Those caller integrations are separate work
and are not added here.

The separate control endpoint is never mounted for observation. Assay's host
launchers do not mount or stat it; Run-Gate carries the control-GID preflight
because Run-Gate opens that endpoint for control requests.

Systemd owns the per-level directories as `root:root`; the socket file's GID
grants access. Assay's observer launch guard verifies uid 0, gid 0, and a safe
mode on the observer directory, then reads the observer GID from the socket
inode. The launch guard reads the host Docker GID from the strict
`ASSAY_GATE_HOST_DOCKER_GID` override first, then `MDT_HOST_DOCKER_GID` from
host-setup. Each selected value must be a positive decimal GID, and a malformed
override refuses instead of falling through. The Docker API socket's GID is
not an authority for the host Docker group: a proxy or relay may use a separate
access group. The endpoint directory is not a GID source; the level
directories are `root:root 0755`. The observer socket GID
must be nonzero and different from Docker. Run-Gate also requires the observer
and control socket GIDs to differ. Updated clients have no fallback for an
earlier socket layout.

#### Assay release gate delegation

CMRU keeps its release transaction on the controller so signing, tagging,
building, publishing and credentials remain there. Only the two Assay gate
commands move to the selected cut-over test host, which is the fastest path to
reuse the host's registered Run-Gate lane and tester environment without
moving the release workflow. `tools/release-gate.sh` uses the existing
`remote-gate.py` bundle path, runs attached, and accepts the result only when
the runner's `meta.json` SHA matches `CMRU_RELEASE_GATE_COMMIT` and
`result.json` says `PASS`. A failed lane keeps its own exit code; a mismatched
commit is an infrastructure refusal.

A delegated lane takes 6-50 minutes and prints nothing on its own while the
wrapper holds the attached connection, so the wrapper writes progress rather
than leaving the wait silent: CMRU 7.5.0 ends a step that printed nothing for
`runner.no_progress_timeout_seconds` (1800 s by default), which killed one
release's silent 30-minute wait although the lane's budget is 5 h. Moving that
number would hide the fact that a healthy long lane is indistinguishable from
a hung one, so the wrapper prints one line per interval and leaves the
default alone. The interval is a setting (`ASSAY_RELEASE_GATE_HEARTBEAT_S`,
30-1500 s, default 300 s) with a refusal outside the range rather than a
silent clamp, and that refusal is one line of the same combined message as
the host settings: an invalid interval and an unset host must not cost two
attempts either. The heartbeat must not become a second waiter: it is a separate
subshell with its own interruptible sleep, the main `wait` keeps reaping the
child so the exit status still reaches the caller unchanged, and the cancel
path stops it before it cancels the remote run.

That cancellation window has two microsecond-wide races, and each leaves a
heartbeat `sleep` holding the caller's pipe for up to one interval (cmru's
procio waits 2 s for the drain and then logs an abandoned holder): between the
heartbeat's `sleep ... &` fork and the `sleep_pid=$!` that records it, and
between the wrapper's fork of the heartbeat subshell and the `heartbeat_pid=$!`
that records it. The first one is closed from inside the subshell, and what
closed it had to be corrected twice. The trap first named `${!:-}`, but a
subshell INHERITS `$!` from its parent, and the pid the wrapper had just recorded
was the `remote-gate.py` child (`remote_gate_pid`), so a TERM in the very first
window would have signalled the run the trap exists to protect. Consuming the
inherited pid with a placeholder child closed that window, and still left `${!:-}`
naming the sleep a finished iteration had already reaped: a freed number the
kernel may by then have handed to an unrelated process. The trap now takes its
targets from the subshell's own job table (`jobs -p`), never from `$!`. That table
is empty before the loop's first fork, names the sleep while it is a live job
(including the window before `sleep_pid=$!` records it), and is empty again once
`wait` has reaped it, so the trap can signal a job this loop still owns or nothing
at all -- and, when the loop is waiting on its sleep, exactly that sleep, which a
test proves by watching it go. The second race is closed by the wrapper: it records
`heartbeat_pid` while the two signals are deferred
through a `heartbeat_starting` flag the handler already uses for the launch
window, so no signal is dropped either. A test that cancels while the remote
`cancel` call is held open pins that no beat survives the cancel: with the
heartbeat stopped, the wrapper prints nothing at all during that hold. A second
test pins the pre-first-fork window by holding the heartbeat inside its own
trap builtin, and a third pins the opposite direction: the trap still kills the
live sleep the loop is waiting on, so the pipe is not held for an interval.

The trap reads `jobs -p` through process substitution and has no fork-free fallback
or cleanup path if that fork cannot start. In that case, a live `sleep` can survive
until its current interval ends (up to 1500 s).

A wrapper killed by `SIGKILL` cannot stop that heartbeat, so the loop's own
`kill -0 "$parent_pid"` guard is the fallback: it ends the loop within one
iteration, which means at most one more line can reach the caller's still-open
pipe before the subshell exits.

The two non-load settings, the host table and the output directory, had no
source at all: the wrapper inherited `remote-gate.py`'s cockpit-specific
defaults (`~/.config/remote-gate/hosts.json`, one programme directory), which
need not exist, while the estate's real values live in the controller's
configuration. Resolving them here from that configuration is the choice over
copying them into `cmru.toml`: the controller file is the one place that
already owns them (`scripts/controller/remote-gate.sh` reads the same two
values), so a copy would drift. The controller configuration is read with
`CONTROLLER_INIT_READONLY=1` and `set -uo pipefail` (no `-e`, matching
remote-gate.sh:24), because a release gate must not create or rewrite
controller configuration and a controller file whose bare probe fails must
not be reported as unreadable. It is read ONLY while one of `REMOTE_GATE_HOSTS`
and `REMOTE_GATE_OUT` is unset: an explicit pair outranks that file anyway, and
making a broken `controller.local.env` block a stated value would withdraw the
one escape hatch the refusal text offers. An unreadable configuration is
reported as its own problem, quoting the reader's last error line instead of
discarding it, rather than falling through to a default. Explicit `REMOTE_GATE_*`
values win and are refused when unusable: a stated value is a fact, and a
fallback that silently replaces it would hide the mistake. The host keeps no
default for the different reason that it is a load decision. All findings are
reported in one refusal because the earlier behaviour (one refusal per attempt)
made every missing setting cost a full release attempt, and each line names the
source that supplied the value (a problem without its source is a refusal that
sends the operator to the wrong file). A temporary file that cannot be created
while the defaults are read is reported as its own reason too
(`cannot create a temporary file for the remote-gate.py defaults import`),
because the module was never imported and naming an empty default would send
the operator to `DEFAULT_HOSTS` for a failure that has nothing to do with it.
`remote-gate.py`'s defaults are loaded
once, in the main shell, instead of once per value in a `$(...)` that can never
keep its loaded flag. The combined refusal covers the remote host's settings
only -- host selector, interval, host table, output directory and `HOME`; a
`local` host execs the local lane and never reads them. The CMRU commit binding
and a missing `remote-gate.py` stay separate refusals with their own exit codes,
but the two are judged at different points: the missing file is checked before
the settings (the wrapper cannot even locate the module it would import
defaults from), while the CMRU commit binding is judged after them, so a run
outside CMRU hears about its settings first.

#### Native R2 cgroup observation (B148/A-494)

B145's full cgroup reader is the capability probe; a shallow check for a
visible `0::/` path would certify the wrong thing. `assay run` reaches this
check after its R0/R1 measurements and before the first native R2 candidate.
If observation is unavailable, the R2 claim records
`NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE`; completed R0/R1 claims remain,
and independent R3 can still run. The probe uses the same local-first reader as
candidate sampling; only a specific hidden-ancestor refusal may consult the
caller's explicitly configured observer-only socket. This lets test containers
retain private cgroup namespaces without turning the full host hierarchy into
their interface. Assay does not choose a Docker cgroup namespace or add a lane
override for this fact. This no-measurement result is limited to the pre-
candidate capability check. Once candidate execution begins, a missing sample
or identity-changed window is unobserved telemetry; configured limit-value
changes preserve the window. Positive ancestor-local failure events count as
limit hits for the candidate when its own counter is zero, while
`memory.events:max` remains telemetry. The campaign continues and classifies
from the termination result and any observed event. A PASS with a signaled
leader is `crashed`; a PASS with an exited leader remains `survived`. A
process-tree cleanup failure keeps precedence over a counter-read failure
because an unclosed command window leaves cleanup unknown.

The top-level Assay rollup gives `NO_MEASUREMENT` precedence over a budget
stop or product failure, so an R2 observer refusal can hide an independent R1
or R3 result in that one field. Run-Gate checks the claims and external
evidence before mapping it: an isolated R2 refusal becomes infrastructure
`ERROR`, an independent budget stop remains `BUDGET_EXCEEDED`, and an
independent product failure or inconclusive claim remains `FAIL`. Malformed
claim or evidence records are `ERROR`.

The refusal does not apply to ingested R2, unsupported discovery, an empty
candidate selection, or a discovery result over `max_mutants`; those cases
have no native candidate command that can be submitted. Candidate discovery
failure keeps its own typed R2 reason; a failed discovery is not evidence that
the candidate set is empty. `assay plan` reports whether the current selection
requires observation and the probe result. `assay lanes --json`
reports ambient availability with `applies_to =
"conditional_native_r2_candidates"`; it does not claim that an unplanned lane
will refuse.

### Cold-witness R2 (B114)

The ordinary mutation policy asks each candidate to run the full declared
suite. B105 made that cost prohibitive: its first ordered 15 candidates took
hundreds of seconds each, and the opening prefix was not a representative
sample. B114 adds an explicit native-Python R2 policy that can stop a mutant
after the first verified test-call failure. That is an existential witness
that the mutation changes behavior. It does not claim that later tests passed:
they are reported as unrun and may independently fail, hang, or crash.

The shortcut is safe only when the run proves it is still judging the declared
suite. Assay derives the no-coverage mutation command from the lane argv by
removing only recognized coverage options and appending
`-p no:pytest_cov`. It keeps test selection and order. The coverage and
no-coverage baselines must collect the same ordered node IDs. That collection
equality crosses command variants; hook and runtime proofs are command-local. A
cold candidate matches the no-coverage R2 baseline, and a declared fallback
matches the coverage baseline. The two baseline hook fingerprints intentionally
differ because pytest-cov is loaded only by the declared command. Each baseline
must finish its complete suite with both the pytest session and process exit
status equal to zero; a hook cannot mask a baseline failure. The lifecycle
check accepts pytest's built-in hooks and the exact
reviewed Hypothesis 6.169.0 hooks only when their source digest, distribution
ownership, plugin identity, function and wrapper flags match. The declared
fallback also recognizes only pytest-cov 7.1.0 with its reviewed module source
digest. These are code identities, not just names: another version or changed
module source cannot establish a cold kill or survivor. The runtime fingerprint
also binds installed plugin versions. Every candidate records its command
variant and runtime collection/hook evidence. A cold kill also binds the failed
node to its index in the ordered manifest and to the actual started-test
prefix. A passing cold attempt is a survivor only after the complete
transformed no-coverage R2 command and its proof finish. An uncertain cold
attempt gets one fresh full declared-command attempt. A declared fallback
supplies a result only when its
call failure or full pass is proven against the coverage baseline. A fallback
kill requires a verified failed-call witness and declared-command evidence that
matches that baseline. The witness may be any node in the attempt's started
prefix because a full pytest retry can continue after the failing call. With
pytest-cov present, its exact reviewed hooks must be the only unsupported hooks
and must match that baseline. The ordinary full-suite behavior remains the
default when the option is absent.

The reviewed Hypothesis 6.169.0 hooks are admitted by exact module digest,
distribution version, callable identity, and wrapper flags. Its collection
hook can add a marker that affects `-m` selection, so a real-child oracle
compares the ordered collection digest between coverage and no-coverage runs.
The call-hook oracle exercises both a passing generated test and a generated
example failure; the report-hook oracle checks that call and teardown outcomes
still match their exceptions. A changed Hypothesis version or source remains
unsupported until the same review and behavioral checks are repeated.

Unsupported-hook diagnostics are separate from witness evidence. Assay parses
the sorted hook-name field against the closed pytest-hook vocabulary even when
other receipt facts are incomplete. Malformed or missing names are reported
as unavailable; names never repair a receipt, prove a witness, or enter
verdict JSON.

Witness admission also checks pytest configuration before injecting its
plugin. It checks recognized config files in pytest's documented precedence
order ([pytest 9.0 configuration docs](https://docs.pytest.org/en/9.0.x/reference/customize.html)):
`pytest.toml`, `.pytest.toml`, `pytest.ini`, `.pytest.ini`,
`pyproject.toml`, `tox.ini`, then `setup.cfg`. The TOML readers handle
`[pytest]` `addopts` in the pytest 9 TOML files, native `[tool.pytest]`
`addopts`, and the existing `[tool.pytest.ini_options]` form. Because Assay
does not reproduce pytest's complete root-directory search, it checks every
recognized config on both the lexical and resolved current-directory ancestor
chains and on directories named by test-path arguments, including resolved
paths. This covers a symlinked command directory even when argv has no
positional test path. An xdist setting or malformed config makes the
cold witness unavailable. Unresolved path selectors and `--pyargs` also refuse
the optimization because their config search cannot be established. The
declared full suite remains the fallback. The argument reader separates
recognized option values (such as a `-k` expression or `-p` plugin name) from
test-path selectors; an unknown option arity, `--rootdir`, or `--confcutdir`
refuses the optimization rather than guessing which config pytest will load.
A missing positional selector is unresolved even when it is a bare name with
no slash. This catches pytest 9's higher-precedence TOML files even when a
lower-precedence `pyproject.toml` appears harmless.

Pytest's built-in HookImpl callables are captured before its initial conftests
load. Built-ins created later during startup are accepted only when their
plugin class and source callable match objects captured at that early point.
Assay checks the live HookImpl against that exact registration before
collection, so replacing a callable while keeping its module, path, qualname
and fingerprint text unchanged makes the attempt unsupported.

The same rule covers Assay's generated receipt hooks: their HookImpls,
functions, code objects and globals are captured before candidate conftests
load. Reviewed Hypothesis and pytest-cov callables are also pinned by code
object, so changing `function.__code__` in place cannot retain trust through an
unchanged function identity or fingerprint. A candidate-only `pytest_configure`
replacement of the receipt hook is therefore unsupported before a cold result
can be classified.

When liveness is active, Assay captures six pinned hooks from the exact
materialized `assay_liveness_plugin` registrations: `pytest_configure`,
`pytest_runtest_logstart`, `pytest_runtest_logreport`,
`pytest_runtest_logfinish`, `pytest_sessionfinish` and `pytest_unconfigure`.
They must come from the selected plugin path and retain the same HookImpl,
function, code object and globals. This closes a same-module/path substitution
that could otherwise alter a test report before the witness hook sees it while
leaving the displayed hook fingerprint unchanged. Collection compares all
six registrations; the registry monitor then checks each hook as pytest calls
it. A mismatch disables both cold and replay proof.

`pytest_runtest_logstart` is on that list because of P4/S2, and the failure it
would cause without being there is worth stating: the liveness plugin's
`test_start` record dates the per-test CPU bound's window, but the hook itself
lives in `HOOK_FINGERPRINT_HOOKS`, where an untrusted implementation marks the
BASELINE unsupported. The visible result was not "one hook is ignored" but
"cold witness: coverage baseline unsupported pytest hooks:
pytest_runtest_logstart", refusing the whole lane. A hook the plugin registers
must therefore be in the pin set, and
`tests/core/test_mutation_witness_unit.py` now derives the set from the plugin
itself so the two cannot drift apart again.

The private receipt travels over a per-attempt bounded, length-framed pipe.
The parent drains it while pytest runs and accepts exactly one complete
frame. The plugin closes its writer at `pytest_sessionfinish`; any extra frame
or trailing bytes invalidate the capture, so a later `pytest_unconfigure` hook
cannot rewrite the captured bytes or add another accepted claim. The ordered
manifest remains a sidecar because it can be much larger;
Assay reads it through the bounded no-follow regular-file reader and checks its
digest against the receipt before using node IDs.

The root `tests/conftest.py::pytest_sessionfinish` hook has one compatibility
exception because Assay's B105 archive hook is inert when
`ASSAY_B105_COVERAGE_SOURCE`, `ASSAY_B105_COVERAGE_ARCHIVE_DIR`,
`ASSAY_B105_SOURCE_COMMIT`, and `ASSAY_B105_SOURCE_TREE` are all absent. The
exception is path-based and therefore also applies to consumer projects with
that root hook. It must preserve pytest's session exit status; if it changes
the status, Assay refuses to use the receipt to prove a kill or survivor.
Every other unreviewed hook keeps the proof unavailable.

These proofs were introduced in v15 and remain in the current v20 verdict,
where they are checked independently by `assay verify`. B105 adds a separate
source-bound check: it reads the lane
argv and pytest configuration from the judged Git commit, independently
recomputes the command transform, validates the ordered manifest sidecar and
checks that the verdict's campaign binding matches the persisted deadline.
The deadline includes the commit, tree, tool version, selected wheel digest
and ordered R2 plan. Resume and retry spend the same absolute budget, so a
restarted process cannot silently receive a fresh campaign allowance. The
ordinary release lane stays R0-only;
B105's full qualification is still gated on the later bounded-pilot decision.
For B105, the selected commit timestamp normalizes wheel archive mtimes through
`SOURCE_DATE_EPOCH`. A retry checks an existing deadline's wheel digest before
installing the run closure or starting lane work, then checks the persisted
deadline again after campaign initialization. In report checking, D1-D4 run
before R2 plan parsing; only after those bindings pass does the checker parse
the plan and compare its ordered digest. The report, plan, tester-unified
receipt, deadline and manifest are read through bounded, no-follow regular-file
descriptors: final-component symlinks and special files are refused, and
concurrent file growth cannot make a checker read unbounded input. Report, plan
and receipt limits are 64 MiB, 16 MiB and 4 KiB. Receipt validation remains
first, followed by report validation and the plan-independent deadline checks
before plan parsing. A two-clone artifact test also rebuilds the exact same
commit with different checkout mtimes and requires identical wheel digests.

#### Liveness process-group cleanup

Each native R2 candidate is launched in its own session/process group while
Assay temporarily acts as a Linux child subreaper. Process-group signaling is
the fast path, but it cannot reach a descendant that calls `setsid()` or
double-forks. After the candidate leader is waited by its exact PID, Assay
enumerates, kills and reaps adopted descendants by PID before it reads the
after-counters or starts another candidate; it signals and waits only for
known direct child PIDs and never uses `waitpid(-1)`, which could steal an
unrelated child's status. R2 candidates are serial so their event windows do
not overlap. If a candidate otherwise completes with descendants, Assay cleans
them up, records that candidate as `crashed` with process-tree evidence, and
continues; it cannot count as killed or survived. A timeout or `hung` result
keeps its own non-kill classification when cleanup succeeds, including when
that cleanup reaps descendants. A baseline leak refuses the lane because the
test command itself did not terminate cleanly. Failure
to enumerate, kill, reap, or prove the child set empty is lane-fatal and no
candidate result is written. This closes the PID leak that can otherwise
accumulate until the gate cgroup reaches `pids.max`.
The verifier also checks the evidence's internal counts: a window cannot claim
more signalled descendants than descendants observed outliving its leader.

#### Native R2 process-tree isolation is process-wide

Linux's child-subreaper setting belongs to the Assay process, not one thread.
The process-tree window serializes Assay's own windows, temporarily enables
subreaper mode, and refuses to start if the process already has children. That
check cannot coordinate with unrelated threads that spawn children later: the
kernel may reparent those children to Assay during the candidate window, where
the cleanup code could mistake them for candidate descendants. A caller that
embeds native R2 must run it in an isolated process or guarantee that no other
thread can spawn children until the window ends. The command-line path provides
that process boundary for ordinary use. The CLI resets an inherited ignored
`SIGCHLD` disposition before starting subprocesses, because an ignored
disposition can make Python report a false successful child exit. The native
window independently checks the kernel `SigIgn` mask before enabling the
subreaper. A fresh CLI process also cannot inherit `SA_NOCLDWAIT`: Linux
`execve` resets caught signal handlers and their flags. In-process embedders
are outside the supported boundary and must not ignore `SIGCHLD`, enable
`SA_NOCLDWAIT`, or call `waitpid(-1)` while a window runs. If cleanup cannot prove there are no
children left, Assay keeps subreaper mode enabled and refuses another native
R2 window in that process.

Native R2 selects `ProcessTreeProcessRunner` when the caller uses Assay's
default runner. The injected `process_runner` is a low-level seam for tests and
special integrations; a completed native candidate from that seam must carry
valid `process_tree_evidence`. Assay refuses to classify a candidate when the
proof is absent. Supplying evidence alone does not make an unsafe runner safe:
the injected runner must provide the same isolated launch, cleanup, and
after-cleanup counter ordering.

#### Liveness session-finish grace

RW-57 permits the post-`session_finish` branch to expire only after the full
30 s grace has no event or stdout/stderr growth **and** the process tree's
CPU has stayed below the quiet threshold over the complete trailing CPU
window. xdist workers and their controller append to one events file; the
first worker's finish does not mean the candidate finished. Later events or
output growth reset the idle clock, and CPU growth keeps a candidate
incomplete even if event/output has stopped. Such a candidate reaches its
configured budget rather than receiving a false `hung` result. The same
pressure-aware CPU evidence governs the calibrated idle branch.

#### Liveness process identity and xdist parsing (B097)

The materialized plugin copies each hook record before adding its timestamp,
the producer's positive integer `os.getpid()` as `pid`, and the non-empty
`PYTEST_XDIST_WORKER` value as optional descriptive metadata. The parser never
turns that worker label into identity and never performs process lookup.

When the relevant records carry usable pids, test records are read from the
process owning the first `session_start` (the xdist controller's event
timeline), preserving repeated records rather than deduplicating by `nodeid`.
The monitor separately passes the actual candidate `proc.pid`, and only that
pid's stamped `session_finish` arms the post-finish grace. Baseline timestamps
are partitioned by pid, each partition is ordered by its event timestamp, and
the maximum per-process gap is calibrated; the leading gap comes from the
owner of the first `session_start`.

This is deliberately fail-compatible with old side files. If the records
needed for a result omit pid or contain a boolean, non-integer, or non-positive
pid, the parser keeps the existing merged interpretation and retains every
valid record. Mixed identity sets do not silently drop evidence. The change is
side-file/parser behavior only: no schema number, warning, or public liveness
policy changes, and the RW-49/D3 calibration still ends at `session_finish`.

**(B026 N-4, decided 2026-08-25) A refusal's diagnosis is `reason_code`
alone — never a free-text field — and that is deliberate, not an
oversight, even though it produces a three-way asymmetry a consumer must
know about:**

- `assay run` refused **before** output reservation (a bad `--operators`
  value) prints a one-line diagnostic to stderr and writes **no** artifact
  (A-181).
- `assay run` refused **after** output reservation but before the command
  runs (a bad `--shard`, an unresolvable infrastructure declaration) writes
  a real, schema-valid artifact and prints **nothing** to stderr — the
  artifact's `reason_code` is the only cause a consumer gets.
- `assay plan`'s equivalent refusals still raise `LaneConfigError`, printed
  via `main()`'s own handler — a third shape again.

No single invocation gives a consumer both the exit code and a free-text
cause. Closing this would mean either widening the closed `ReasonCode`
enum above (a **deliberate**, non-quick decision per A-138/A-170 — every
consumer's own schema copy would have to accept the new member) or
plumbing a detail string out of `run_lane`, whose public return type is
`Verdict` alone, through every caller that treats it as such. Both are real
API commitments, not one-line fixes; a consumer that needs the cause
today already has it — the reason vocabulary above is closed precisely so
every member is a real, previously-decided fact, and `BAD_LANE_CONFIG`
already says enough to know which lane-declaration class of problem this
is even without the free-text string a `LaneConfigError` would have
carried.

**(B053/DA-D2, schema v10 — this is now PARTLY superseded, and the part that
changed is exactly the part B026 N-4 called a real API commitment rather than
a quick fix.)** Wave D pays both commitments, deliberately and in one cut:

- the CLI prints ONE stderr line `assay: {outcome}/{reason_code}: {message}`
  through a single handler at the `run` command's boundary, and the same text
  goes to the library `diagnostics` stream, so a library caller gets it
  without stderr (phase 1);
- the same text is byte-copied onto the refusing claim as **`claim.detail`**
  (A-428), bounded at 2048 UTF-8 bytes with B014's truncation convention
  (`detail_dropped_bytes`), present on NON-PASS claims only.

**How the byte copy is guaranteed structurally, not by convention (A-439).**
`announce_refusal` RETURNS the bounded sentence it just printed, and the
conversion site passes that value straight into the `Claim` it is building —
one expression, one site, one reading of `str(exc)`. A site that wanted the
line and the field to disagree would have to compose the message twice on
purpose. The two sites that cannot take the return value directly — the
deferred equivalence-artifact refusal, whose announcement happens later, and
the R3 claim an R2 orchestration fault also refuses, which must not print a
second line — call `verdict.refusal_detail(str(exc))`, which is literally the
expression `announce_refusal` evaluates, on the same error object.
`refuse_lane` takes the value as one `RefusalDetail` rather than as a text/
count pair, because a truncated sentence with no count and a count with no
sentence are both documents the model refuses: one value cannot be
half-threaded through a call chain.

What did NOT change, and must not be read as changed: **`detail` is
DECLARED, NOT VERIFIED** (A-230a, `producer_tool`'s own words). Assay copies
that text and never parses it; the model and `assay verify` check the
presence rule and the byte bound and never the content. The closed
`(status, reason_code)` pair remains the ONLY machine-readable statement in
the document (A-138/A-170), and a consumer that pattern-matches `detail` is
reading diagnosis as policy. A structured detail was rejected for precisely
that reason: `reason_code` is already the structured surface, and a second
one would re-open the vocabulary A-138/A-170 shut.

### R0 failure diagnostics and coverage fail-fast warning

**A-489 (B146) extends the existing unstructured `claim.detail` field.** When
the R0 command fails and the retained output tail names a recognized test,
Assay stores `R0 command failed; first failing test: NAME` on the R0 claim.
The concise CLI summary reports the same first failure. If a post-run
refusal replaces that claim (for example, the failing command also dirties
the tree), `detail` retains both the failure diagnostic and refusal text in
one bounded string; the stderr refusal line is unchanged. The headline and
closed `(status, reason_code)` pair remain unchanged, so the verdict can still
be `NO_MEASUREMENT/DIRTY_TREE`. No reason code, field or schema shape is
added. `detail` remains declared-not-verified; consumers must not parse it or
use it as policy, and `assay verify` checks only its existing non-PASS and
byte-bound rules.

Lane validation also warns on stderr when a declared coverage lane invokes
pytest directly or through Python's initial `-m pytest` form with an effective
nonzero failure limit from `--maxfail`, `--exitfirst`, or `-x` (including
short-option clusters). `--maxfail=0` clears an earlier fail-fast setting, and
later settings take precedence. Tokens after `python -c` or a script path are
not interpreted as pytest options. Early stopping can leave a coverage artifact
incomplete. This is advisory and does not invalidate the lane;
machine-readable stdout is unchanged. Unknown pytest/plugin option grammars
are left unclassified rather than guessed.

### R0 may judge a verified-complete test report instead of the exit code (B078)

By default, R0 decides the wrapped command's outcome from its raw exit code
alone: 0 is `PASS`, anything else is `FAIL`/`COMMAND_FAILED` (A-073 — never
`EXEC_FAILED`, and never a universal `PASS`). **That default does not change,
and a lane that declares nothing new is governed by it exactly as before.**

It has one measured blind spot. A test framework's own internal machinery can
set the process's exit code independently of whether any test failed:
run-gate RG-45 reproduced it 5/5 against vitest 3.2.7, whose
worker↔orchestrator RPC heartbeat (hardcoded 60s, no config path) trips under
host-wide CPU contention, is thrown as an unhandled error, and sets
`process.exitCode = 1` *after* the reporter has already written a complete,
all-green report. R0's response to that observation was correct; the
observation itself was wrong.

A lane may therefore opt in to a second, more truthful input:

<!-- assay-doc-example:skip reason="the [lanes.X.result_report] table alone, shown beside the prose that defines it; CONSUMERS.md carries the complete loadable lane" -->
```toml
[lanes.package.result_report]
format = "vitest-json"
path = "vitest-report.json"
```

`format` is closed against the shipped reader registry
(`assay.result_reports.RESULT_REPORT_FORMATS`) — today, `vitest-json` and
`cargo-mutants-outcomes`. The latter reads a DIRECTORY (cargo-mutants'
`<out>/mutants.out`) that the runner reserves once and reads once for both R0 and
R2, so it is declarable only beside `judge.mutation.format =
"cargo-mutants-outcomes"` (see CONSUMERS "Rust R2 lanes (cargo-mutants)").
`path` is relative to the directory the lane's command **runs in** (its `cwd`
when it declares one), because that is what the runner's own `--outputFile`
resolves against.

**Verified complete** is the bar a present report must clear before it may
participate at all:

- it parses as the declared format's own shape;
- it carries that format's own "this run finished" marker (vitest: a
  top-level `success` field — its PRESENCE, never its value, since `success`
  is computed by the same orchestrator whose internal error is the defect);
- it reports a total test count greater than zero — a report that measured
  nothing is `NO_MEASUREMENT` territory, not something to wave through.

Only then does the report's own failure count decide, and it decides in
**both** directions: zero reported failures is a `PASS` whatever the process
exited with, and one or more is a `FAIL`/`COMMAND_FAILED` whatever it exited
with. Reading the report at all means reading it as the ground truth, not as
a one-directional escape hatch.

Every other state — no declaration, no file, a truncated write, the wrong
shape, an unsafe object at the path, a report that measured nothing — falls
back to A-073 on the exit code alone. **Absence is never evidence for a
pass**: "the file was not written" is exactly the signature of the genuine
crash (a hard kill, an OOM-kill, a segfault) that A-073 must keep failing
loudly on. The asymmetry is the safety property — every fallback can cost a
`PASS`, never grant one.

The report is reserved and armed before the command runs
(`safeio.reserve_output`), the same discipline the coverage artifact and the
ingested mutation report already get, and for a sharper version of the same
reason: the crash that stops a report from being written is also the crash
that leaves the *previous* run's all-green report sitting at the declared
path.

**What this does not change.** `Outcome`/`EXIT_CODES` is untouched (A-021):
assay's own exit code for a report-verified-clean run is `PASS` (0) at the
source, so every consumer's gate keeps trusting it exactly as it does today.
No new `ReasonCode` — `COMMAND_FAILED` still means "the lane's wrapped
command failed", and B078 changes only WHEN it fires. The exit code itself is
not added to the verdict either (it never was a field there); what a
report-driven `PASS` does carry is the command's output tails, which an
ordinary green run omits — so a `PASS` bearing `result_stdout_tail` is itself
the signature of an overridden exit code.

**Which executions consult it, exhaustively.** The lane's own R0 command, and
nothing else. That is three call sites, one per lane shape: `execute_command`
(the R0 step and public API), `run_lane`'s direct branch (an R0-only lane),
and `_run_prepared_lane`'s baseline unit (every lane declaring R1, R2 or R3 —
its `CommandResult` is what `build_r0_claim` turns into the R0 claim). Every
other execution of the lane's argv keeps `execute_plan`'s `result_report=None`
default: a mutation candidate, whose whole signal is whether one full
declared-order suite run fails (native R2 can run bounded concurrent windows
with conservative event attribution under B157); R3's canary halves, whose
control/transform outcome answers "did injecting this defect change the
judgement" rather than "did the wrapped suite pass"; and the
`environment_command` probe, which is not the lane command at all.
`tests/parsers/result_reports/test_result_report_wiring_sweep.py` pins that list mechanically —
every call site either passes the argument or carries a written reason for
not doing so.

**Residual risk, named rather than hidden.** A verified-complete report proves
the reporter hook ran and wrote a coherent summary. It does not prove nothing
went wrong in the narrow window after that write and before the process
exited. That window is not closed with a per-framework stderr-signature
allowlist: one would be needed per language, each would need re-checking
against every upstream wording change, and RG-44 (a case-sensitivity mismatch
in run-gate's own `GONE_SIGNALS` match) demonstrated that cost live. A real
incident traced *into* that window — proven, not suspected — is what a
stricter bar would need as evidence.

### Bounded command-output tails

A non-PASS terminal that captured process output may carry four optional
top-level fields: two 64 KiB UTF-8 tails (`result_stdout_tail`,
`result_stderr_tail`) and their paired head-side dropped-byte counts. Empty
tails mean "captured and empty"; absent tails mean no command-output evidence
applies. The bound is measured after decoding because `subprocess.run(text=True)`
is the production boundary; undecodable bytes are already replacement characters
by then. This is diagnosis, not proof: claim status still comes from exit status,
declared artifacts, and the existing rigor pipeline.

**(B027) The one path `text=True` does not decode for you is a timeout.**
`subprocess.TimeoutExpired.stdout`/`.stderr` is `bytes`, not `str`, even under
`text=True` — CPython does not run the exception path through the same
text-decode step a normal `communicate()` return gets. The timeout handler
tolerantly decodes (`errors="replace"`, matching the policy above) before
building the tail, so a mutant-induced timeout reaches `BUDGET_EXCEEDED`/
`LANE_TIMEOUT` with a real verdict artifact rather than an uncaught
`AttributeError`. A caller reserving `--verdict-json` must still check the
invoking `assay` process's own exit status, not artifact presence alone, to
tell a fresh terminal from a stale one left by an earlier run at the same
path — a non-zero exit means whatever is on disk did not come from this
invocation.

**(A-277) `ALL_MUTANTS_EQUIVALENT` was missing from this table from the moment
v5 introduced it (A-223d) until wave 2 found it.** It fires when `killed +
survived == 0` while `equivalent` is non-empty — every mutant the analysis
produced turned out to be semantically identical to the original, so the suite
was never given anything to catch. That is not a pass: rendering it green is
A-026/A-035's 0-of-0-is-100% bug, which is why it has its own terminal rather
than folding into `NO_MUTANTS`. The two differ in what they say about the
analysis — `NO_MUTANTS` means discovery found no site to mutate, this means it
found sites and every one of them was inert.

The omission is worth recording rather than quietly fixing, because this table
declares itself **closed** and tells implementers to stop and ask for anything
not listed — so for two schema versions it was authoritative and wrong. A-270's
vocabulary check (§16) originally derived four vocabularies and not this one;
`test_every_reason_code_is_documented` now closes that, which is the only
reason the next omission will be caught by the gate instead of by a reader.

**(wave-1) Three additions, each a distinct new terminal, not a repurposed
old one.** `UNCOVERED_BRANCHES` ranks identically to `UNCOVERED_LINES` in the
outcome precedence but is never the same sentence: "which mechanism refused"
is the distinction this project exists to keep, one layer up from B001's own
false-PASS story. `BRANCH_UNAVAILABLE` and `TARGET_NOT_MEASURED` are
`NO_MEASUREMENT`, not `ERROR` — the lane is well-formed and the command ran
cleanly; what is missing is measurability of a *declared* thing (branch data,
or one named target), the same category `DIRTY_TREE`/`BASE_IS_HEAD` already
occupy. See the two subsections below for why each exists.

The outcome set stays fixed while the reason vocabulary grows only for named,
reachable terminals. The field is required on every non-PASS outcome, so a
consumer switching on `reason_code` never has to special-case an outcome that
lacks one.

### Nailing NO MEASUREMENT — the guard is what is *absent*

`"0/0 changed executable lines covered (100.0%)"` reads identically whether the
gate measured everything and found nothing, or measured nothing at all. Three
distinct causes produce the second, and they are not all tree-state:

| Cause | What it really is | Guarded by |
|---|---|---|
| uncommitted changes under the source roots | tree state | 3 of 4 copies |
| `base` resolves to HEAD | **ref resolution** — the tree is fine | 3 of 4 copies |
| coverage artifact well-formed but zero files | the measurement itself was vacuous | **none of the four** |

So `DIRTY_TREE` would name only the first and `WRONG_TREE` would misname the
second. What they share is the switchable fact: *no delta was measured, so no
percentage means anything.* **`NO_MEASUREMENT` outranks `FAIL` in the rollup
because in all three cases the delta being judged is not the delta under test.**

**When `outcome == NO_MEASUREMENT`, the coverage block is omitted entirely, not
zeroed.** Emitting `{"covered": 0, "executable": 0, "pct": 100.0}`
beside it rebuilds the exact ambiguity one layer up: a consumer reading `pct`
and ignoring `outcome` gets `100.0`. The existing copies avoid this only
incidentally (they never reach `evaluate`). Making it a schema rule — *no
percentage exists unless a measurement produced one* — is what stops the bug
returning through the artifact.

The mirror case matters as much: a **legitimate** 0/0 pass *does* emit the
numbers, plus srdm's `considered` count so it explains itself — *"3 changed
file(s) under the roots, none contributing executable non-test lines (0/0)"*.
Identical strings for the two cases is what started all of this.

**P20 makes “artifact absent” explicit and binds output to one invocation
(A-174).** A clean command that produces no declared coverage file is
`NO_MEASUREMENT/EMPTY_COVERAGE`, the same truthful absence as a well-formed
profile containing zero files. It is not an unreadable artifact and may not be
replaced by a stale pre-run file. The runner reserves the project-relative
output before execution, unlinks an unchanged prior regular file only after all
refusals pass, and consumes the new output exactly once through its held parent
descriptor. Reads are nonblocking, regular-file-only, no-follow, and bounded to
16 MiB before UTF-8 decoding. A path precheck followed by `read_text` is not
equivalent: it can reopen a swapped parent/object and has no work bound.

**Post-command dirt precedes every higher-rigor judgment (A-175).** The initial
clean-tree guard proves what existed before the command; it says nothing about
what the command left behind. Immediately after the command, before consuming
coverage or starting R1/R2/R3, Assay checks the whole Git-visible repository.
If it is dirty, the real R0 command claim remains when higher rigors exist and
all declared higher claims become `NO_MEASUREMENT/DIRTY_TREE`; an R0-only lane
uses that terminal on R0 itself. Assay never cleans the consumer tree to make a
claim true. P22 lands the committed-object snapshot substrate those executions
run on (below); P23 moves baseline/repeated execution onto it, which is the
boundary that also removes ignored/untracked inputs from those executions.

**A snapshot is proven leaf-for-leaf before yield.** The committed manifest is
the write contract: after materialization, every non-omitted regular-file entry
must exist as a regular file and every symlink entry as a symlink. This is in
addition to clean status and index-tree equality; it catches a future writer
regression even for a path Git status could not report. Untracked caller residue
such as `__pycache__/` is not part of the commit and therefore never enters the
snapshot.

### A replaced output directory is named, not folded into EMPTY_COVERAGE

**(B049/A-408.)** P20's held-parent-descriptor discipline above buys the
TOCTOU cover that a re-open by name cannot, and it has one blind spot: a
tool that does `rm -rf <dir> && mkdir <dir> && write <artifact>` — Vitest's
own default `coverage.clean = true`, and a common build-step convention far
beyond it — writes a complete artifact into a *different* inode that merely
answers to the same path. The held descriptor still refers to the orphaned
original, so `consume()`'s basename lookup raises `FileNotFoundError` and
returns `None`. Every caller reads that `None` as the truthful absence
above: `NO_MEASUREMENT`/`EMPTY_COVERAGE` for a coverage read, a `crashed`
mutant for `mutation.py`'s absent read. Both messages then assert a
checkable falsehood over an artifact that was complete on disk at the
declared path the whole time — the exact "a check is only as strong as what
it actually compares" shape AGENTS.md names, one layer down: the *absence*
being reported is real, but the *conclusion drawn from it* is not.

The fix is one `fstat` on a descriptor the reservation already owns:
`st_nlink == 0` is the exact, name-free witness that this directory inode
has been unlinked while an open descriptor keeps it alive. It is checked at
`consume()` time, so it costs nothing during the command and, unlike a
re-open by name, adds **no new TOCTOU surface at all** — which is why it,
rather than B049's option (1), is what ships. The refusal is
`ERROR`/`UNREADABLE_ARTIFACT`, a value the frozen schema already reserves
for "an object that exists but cannot be trusted … or a race the caller's
own reservation already detected": no new reason code, no schema change
(A-138/A-170).

Because the check lives in `OutputReservation.consume` itself, every
reserved artifact inherits it by construction — the coverage read, the SQL
R2 `equivalence_artifact`, the ingested mutation report, and `mutation.py`'s
per-mutant equivalence and kill-signal reads. Rejected alternatives, from
B049's own list: re-opening the parent chain by name (loses the P20 cover
this module exists to provide), and documenting the constraint only (which
says nothing about tools other than Vitest that share the convention). The
`clean: false` guidance stays in README/CONSUMERS as a *recommendation* —
it keeps the lane on the fast path — but forgetting it is now diagnosable
rather than silently mis-diagnosed.

### Every refusal says WHY, exactly once, through one emitter (B053/A-409)

The closed `(outcome, reason_code)` vocabulary is a wire contract and stays
one (A-138/A-170): a consumer switches on it without parsing prose, and no
free-text field is added to the document for this. But every layer that
refuses already *composes* a sentence — which artifact, which declaration,
which target — and that sentence was thrown away at the moment the
`AssayError` became a refusal `Claim` or `Verdict`. The operator was left
with `ERROR`/`BAD_LANE_CONFIG` and a guess.

`runner.announce_refusal(exc, *, diagnostics)` is the one emitter. It writes
exactly `assay: {outcome}/{reason_code}: {message}` and nothing else, to the
caller's own `diagnostics` stream — the same stream `environment_command`'s
probe refusal (A-322) and B033's whole-target note already use. `assay.cli`
passes its own stderr, so the CLI gets the line for free; a library caller
passes its own stream and assay never touches the process's stderr.

**Why one emitter called at ~15 conversion sites, and not one `try` at the
CLI boundary.** The obvious shape — wrap the `run` command in a handler and
print whatever escapes — cannot see the defect. `assay.runner` converts an
`AssayError` into a refusal claim or verdict at ~15 places and RETURNS a
document; almost nothing propagates to the CLI. A boundary handler would
therefore print for the handful of structural errors that DO escape (which
already printed, from `cli.py`'s own two prints) and stay silent for exactly
the refusals B053 filed. Both of those CLI prints are now calls to the same
emitter, because two spellings of one line is how the two drift apart.

**Exactly once.** The call belongs where the error becomes a claim or a
verdict, not where it is caught and stored: a coverage-read failure on a lane
that declares no R1 never becomes a claim at all, and announcing it would be
a line with no document behind it. Where one error refuses two levels — an R2
orchestration fault also refuses R3 — it is announced at the first only.

**The emitter's contract is a MESSAGE, not an exception (DA-R3/A-414).** The
first landing of this rule left five sites out — `DIRTY_TREE` (twice),
`HEAD_CHANGED`, `MISSING_EXTERNAL_TOOL`, the `env_required` refusal and the
bad-`--shard` refusal — because each called `refuse_lane`/`refuse_all` with a
bare `(status, reason_code)` literal and there was no `AssayError` whose
message could be copied. That reasoning was backwards. Every one of those
sites *holds the fact* at the moment it refuses: the offending paths from
`git.dirty_paths`, the two disagreeing revisions, the tool that is not on
`PATH`, the unset variable, the spec the operator typed. Composing the
sentence there is composing it at the point of knowledge, which is what §5
asks for; the thing §5 forbids is inventing text somewhere the fact is *not*
known. Each of the five now builds an `AssayError` for the message and hands
it to the same emitter, so **every refusal reachable through `assay run`
prints exactly one line, without qualification.**

**A line about a refusal the verdict does not carry is worse than silence
(DA-R4/A-414).** One early-R2 refusal is decided before the lane's own
command outcome is known: the baseline declared an `equivalence_artifact` and
did not write it (A-279). If the command then FAILED, claim assembly discards
that early claim in favour of the command's own — so announcing at the point
the early claim is built printed a sentence a consumer could not reconcile
with the document in its hand. The announcement is deferred to the point
where the surviving claim is CHOSEN. Deferred for that one site only: every
other early-R2 refusal is decided inside the `result.outcome is PASS` guard
and cannot be superseded, so no general deferred-print buffer exists — a
buffer would make "announced exactly once" a property of a mechanism instead
of a property of each site.

The per-claim `detail` field (DA-D2 (c)) is a separate, later decision: it
puts this text ON the wire, which is a schema change and belongs to a cut.

### A self-contradictory coverage record is one FILE's defect (B054/A-410)

A-405 established the rule for a Go file whose `//line` directive makes its
recorded positions virtual: refuse it if the lane judges it, ignore it if the
lane does not, because code outside the judged set is invisible to the
verdict by construction. B054 is the same rule reached from JavaScript.

`@vitest/coverage-istanbul` statically instruments every file a
`coverage.include` glob matches, including files no test imports, and for an
ordinary braceless single-statement `if` it can write a `branchMap` arc on a
line the same record's `statementMap`/`s` never classifies. Refusing the
whole artifact for that made ONE never-executed file cost every other file's
correct data — the exact inverse of what `changed_lines` mode promises a
consumer adopting coverage incrementally.

**Where the fix could NOT follow A-405, and what that forced.**
`line_directive_remapped` is a DERIVED property: it reads `blocks`, which
every rebuild carries, so a stored flag could never disagree with its
records. A contradicting arc has no such anchor — the arc must be dropped
(`FileCoverage` refuses construction otherwise) and once dropped there is
nothing left to derive from. So `contradictory_branch_lines` is STORED, and
the two rebuild sites in `statement_attribution` carry it explicitly, with a
comment saying why a rebuild that forgot it would launder a defective record
into a clean one. The rejected alternative was a `(profile, defects)` parser
return: it changes the signature every format's parser shares in order to
carry a fact only one format can produce.

**`branches` stays a `BranchCoverage`, never `None`, even when every arc was
dropped.** `None` means "this FORMAT cannot express arcs at all" (A-008).
Saying that about an istanbul artifact would be false, and would silently
change the profile's branch capability.

**No wire field.** The not-judged set is invisible by construction, so an
`excluded_files` list on the verdict would put a fact on the wire that no
consumer asks for and that the north star says is not part of the judgment.
The file stays nameable in three places instead: the diagnostics line, the
refusal message when it IS judged, and the field itself.

### A lane that runs out of time still produces a document (B028/A-415)

`LaneDeadline.remaining()` raises `BUDGET_EXCEEDED`/`LANE_TIMEOUT` the moment
the lane-wide budget is spent, and it is the ONE seam every timing check in
this codebase reads through — about sixteen call sites across `runner.py`,
`mutation.py` and `canary.py`. A raise from any of them used to escape
uncaught on the direct-R0 dispatch, so a lane whose command simply outlived
`budget_seconds` exited 4 with **nothing written to a reserved
`--verdict-json`**: assay said "you ran out of time" on stderr and handed the
consumer no document saying it. That is the same defect B025 fixed for a
narrower cause, and P17's rule — every post-HEAD-resolution terminal path
emits a complete artifact — covers both.

**One outer catch per dispatch entry point, never one per call site.** The
sixteen timing checks are a moving target; the two entry points are not. A
wrapper per call site is a rule every future timing check has to remember,
and the ones added since B025 was written did not. `_run_higher_rigor_lane`
already had its boundary (a single `try` spanning base resolution, the
scratch root and the whole snapshot block) and was measured correct before
anything was changed; the direct-R0 tail now has the matching one.

**What exists at the moment of the timeout is the design question**, and the
answer is: whatever the command left. If the command already ran, its result
is real evidence — argv, timing, output tails — and the verdict keeps it,
carrying the refusing pair as the R0 claim. If the deadline expired before it
ran, there is no result to assemble from and `refuse_lane` builds the
complete refusal artifact exactly as every other pre-work refusal does.

**A timeout is never relabelled.** When cleanup after a completed run fails,
A-193/A-194 replace the highest higher-rigor claim with `ERROR`/`GIT_FAILED`.
If that cleanup failed *because the lane ran out of time*, `GIT_FAILED` names
a Git failure that did not happen and buries the one actionable fact. The
cleanup-failure path is unchanged in shape and now carries the refusing
error's own pair. Every other cause keeps `GIT_FAILED`.

### Mutation resume and sharding (B012)

Mutation state lives outside each ephemeral replacement snapshot. One bounded
JSON record per completed candidate is keyed by the same deterministic digest as
the plan; resume treats an absent record as pending and refuses a stale source
identity rather than sampling changed source with an old result. A stale
`schema_version` is the one required field NOT folded into that digest, so it
gets the opposite disposition (B021): treated as absent and silently rerun, a
routine format bump never fails the whole lane the way a genuinely tampered
record does. **A record also carries `judge_sha256` (B088): the identity of
what JUDGED the candidate** — the content digest of the judged commit's own
tree, plus the resolved argv, the lane's declared `env` by value, the NAMES
of infrastructure facts and the names plus SHA-256 value fingerprints of
present `env_passthrough` values (B142), the cwd, the project prefix, the
declared `link_paths` and assay's own version. The
candidate digest answers "is this the same mutation", which is the right
question for skipping re-generation and the wrong one for skipping
re-execution; conflating them let a test-only fix land and `--resume` replay
the stale `survived` verdict for a mutant the strengthened suite kills. It is
deliberately not folded into the candidate digest — a record's filename must
stay the mutation's identity so one shared `--state-dir` keeps working — and
both its absence (a pre-B088 record) and a mismatch are cache misses, checked
*after* every tamper check so a routine test edit cannot mask corruption.
A new Assay build re-executes resumed campaign state because the Assay version
is part of the judge identity. Each `candidate` progress event also carries
`resource_limit_changes`, including an empty list when unchanged.

The judge-component sidecar at `.diagnostics/judge-components/<judge>.json`
only explains a judge mismatch; a missing, unreadable or malformed sidecar
never decides record acceptance, and only degrades that explanation. Schema
`/3` binds the stored components to the judge with a checksum, so damage or a
sidecar copied from another judge cannot name a false cause. It is a checksum,
not a recomputation of the judge identity, because that would need the
environment values the sidecar deliberately never stores (B602, B603).
Older sidecars -- a `/2` document, or a `/1` file at the legacy
`judges/<judge>/judge-components.json` path -- are read as absent.
The decoded JSON root is validated before required fields are read: only an
object can be a state record. A present `null`, scalar, or array is an
`ERROR`/`UNREADABLE_ARTIFACT`, preserving a structured refusal instead of
letting a type error escape without a verdict.
Decoder resource refusals also use this boundary: a file within the byte
limit can still exceed the decoder's integer-conversion or nesting limits.
Those limits are preserved and their refusal remains a structured error.
Shards assign by keyed digest of the candidate ID. Their merge is
a manifest-level set proof: exact index coverage, one schema/lane/commit/count,
and duplicate-free IDs—not bucket-count arithmetic.
Flexible campaigns now feed one `mutation_store.combine` pipeline: strict shard
proofs first, then one bounded owner manifest whose designated flat record per
candidate is validated and materialized before own-store resume, then the
existing exact-id import chain and carry-forward. These are per-source policies
with fixed per-candidate precedence, so old flag combinations retain their
event and clock order while a manifest makes the owner, rather than local store
age, the authority for every planned candidate.

### One provenance object and advisory locus (B561/WP2)

One optional `provenance` object names import, carry or replay; its absence is fresh, and verdict v21 projects it unchanged.
Schema 2 stores only import metadata beside that object, and schema-1 blocks are read by derivation and never written.
Malformed provenance makes the candidate re-judge without failing the lane; malformed locus metadata is dropped, counted, and exact-id resume continues.
See [the consumer contract and field table](CONSUMERS.md#carry-finished-records-across-a-judge-change-b530).

### Carry forward earlier-judge records (B561/WP3a)

Carry-forward is a conservative lookup across whole-tree judge changes:
survivors are carried with canonical provenance, while every prior kill is
re-run in full. Locus matching is advisory, so ambiguity falls back to fresh
execution and can only add work, never hide a survivor. Shards apply the lookup
to their own jobs and the strict merge preserves the provenance.
See [the consumer contract](CONSUMERS.md#carry-forward-earlier-judge-results-b561wp3a).

### Mutation state store boundary (B566)

`mutation.py` owns site discovery and execution; `mutation_store.py` owns persisted records,
generations, validation, effective judge, provenance, merge/shard/carry helpers, and terminal classification.
The import edge is one way; the store's `mutation` references are annotation-only.
`RecordContext` groups shared record-judge facts; run-specific parameters stay explicit.

### Serial tail retries for native R2 (B179)

After the first sweep, Assay retries once, serially, each candidate executed in
that invocation whose result is `crashed`, per-candidate `budget_exceeded`, or
`hung`. Reaching the campaign-deadline mask closes the retry phase; masked and
never-started candidates are outside the retry set. Every candidate therefore
gets its first attempt before remaining campaign time is spent on retries. Each
retry uses the same runner and classifier; its result replaces the first result
in the final buckets and overwrites that candidate's state record using the
existing schema. The additive `candidate_retry` progress event records
`candidate_id`,
`first_bucket`, and `final_bucket`.

This ordering reserves the initial campaign budget for full candidate coverage
and keeps resource-event windows serial. A retry result is evidence from the
current invocation, so `--resume` reuses a matching cached `crashed` record
without starting another retry. Use `--resume --rejudge-outcome crashed` when an
operator intends to execute those saved candidates again; a rejudged candidate
can receive the same one retry if its fresh result remains unresolved.

A tail retry is admitted on the lane remainder, never on a reserve: with
`budget_per_candidate_seconds` unset, or the liveness watch armed, any positive
lane remainder admits it, while a set budget with an unarmed watch needs
`remaining >= budget`. The lane deadline already bounds the attempt; a reserve
would be a guessed host-specific number. A cut-off retry is never counted killed
or survived: the sweep raises `BUDGET_EXCEEDED`/`LANE_TIMEOUT` and saves no record
for that attempt, with or without an armed watch (an armed attempt's command
deadline is the whole remainder, so a command that times out has spent the lane);
pinned by `tests/core/test_mutation_executor_bound.py`.

### Non-qualifying candidate pilots (B118)

`assay run --candidates-file` measures a selected subset of a native R2 plan.
That subset cannot support the lane's normal qualification claim, so pilot mode
prints a separate JSON summary and never writes a verdict artifact. A standard
verdict is the input to verification and downstream release decisions; omitting
it prevents a partial candidate inventory from being mistaken for a complete
PASS. The summary says `qualifying: false` and reports each bucket, selected
candidate, and any unresolved ID. Schema `/2` also retains the cold-witness R2
command and its coverage/R2 baselines when present. A registered gate retains
the ordered R2 collection manifest separately: the report checker compares its
count and digest with the baseline, then binds each candidate's collection
facts and failed-call witness to that collection. This prevents a fabricated
node ID or unrelated collection digest from turning a pilot result green.
When a pilot is incomplete, `claim_diagnostics` carries each non-pass
claim's bounded `detail` and `detail_dropped_bytes`. The text is diagnostic;
claim status and reason code remain the machine-readable outcome.

Exit code **6** is intentionally outside the ordinary `EXIT_CODES` map. It
means the selected pilot inventory completed, regardless of whether R2 passed
or found survivors. It does not change the lane's verdict vocabulary or turn a
survivor into a pass. Incomplete pilots return the underlying refusal or
failure code, and a non-completed PASS is converted to ERROR.

Pilot runs omit R3 because the selected R2 sample is exploratory; it cannot
establish the lane-wide canary claim. They do persist one ordinary mutation
state record per completed candidate, so an interrupted sample can resume.
The `PILOT-STATE` sentinel binds that store to the plan-ordered selection and
lane. A different selection, lane, or pre-existing non-pilot store refuses.
Keep pilot state separate from qualifying campaign state; the later state
import workflow refuses this sentinel. The standalone selector bounds seeds
to 128 printable ASCII characters and checks that its output fits the same
1 MiB limit the run command accepts. Assay takes a nonblocking exclusive
`flock` on the admitted state-directory descriptor from preflight through the
run. It also takes a path lock under a private directory in the system `/tmp`,
independent of `TMPDIR`, so processes using different temporary-directory
settings still lock the same requested state path. This lock survives
replacement of the store's parent. The descriptor `flock` coordinates callers
that reach the same directory inode through independent clones or path aliases.
If the store or its parent is renamed, the open descriptor keeps the old store
locked; the path identity check refuses certification if the requested path
now names a different directory. All state-record reads and writes use that
admitted descriptor. After building a pilot summary, Assay re-reads and
validates `PILOT-STATE`, then checks the path identity immediately before
printing the result. Progress output cannot name the sentinel, a mutation
record, or another link to a state file.

The standalone selector runs Git with a closed configuration environment and
checks that Git reports the supplied repository root. It requires a clean
checkout, verifies the plan's commit and tree, reads candidate source bytes
from those immutable Git objects, and checks the source hashes before
selection. It pins both output parent directories before collision checks;
atomic writes stay relative to those descriptors even if a parent symlink is
later redirected. The selector stages both outputs, rechecks commit, tree and
status immediately before publishing, replaces the candidates file first,
then publishes the digest-bound report as the commit marker. Each row's
`source_sha256` and each known-hard scanner span are checked against the exact
committed bytes and declared function/operator. A candidate with any bucket
can be resumed only when its terminal command facts agree with that bucket;
legacy or contradictory records are re-executed. The selector takes
nonblocking `flock` locks on both pinned output-parent directory descriptors,
ordered by device and inode. A selector writing in either directory refuses
until the current publication finishes. Directory-inode locks coordinate
symlink aliases and do not depend on `TMPDIR`. It checks the requested parent
identity before and after publishing. A parent retarget that is still present
at either check returns an error; a transient retarget restored before the
post-check can complete with the pair written through the pinned descriptors.
Exit 2 can occur after a complete pair was written, so consumers use the pair
only after exit 0. See the [pilot command and
summary example](CONSUMERS.md#run-a-non-qualifying-native-r2-pilot-b118).

### Selective reuse replays a current failure witness (B106)

`--resume` and `--reuse-from` answer different questions. Resume may reuse a
completed outcome only when its judge identity still matches, including the
current command and judging tree. A test-only fix changes that identity, so
ordinary resume correctly re-executes the campaign. `--reuse-from` handles the
costly case where source and tests changed: it uses a prior result only to
choose a test node worth replaying, never to carry an old kill into the new
verdict.

The prior artifact must be a current-verifier-accepted v20, complete,
unsharded native campaign. Each candidate ID commits to the canonical path,
operator, source-file digest, byte span, and full mutated-file digest. On the
new run Assay passes the current R0 baseline first, rediscovers the complete
candidate inventory from the current snapshot, and runs the current pytest
command with full collection and ordering. For an unchanged candidate whose
prior outcome was killed and recorded a call-phase failure witness, Assay may
stop that current run after the same node fails in the call phase. The current
receipt must show the node occurred exactly once, no earlier or auxiliary
failure, pytest session status 1, and child status 1. That fresh result is the
current kill evidence; the prior verdict digest and node ID explain why that
point was tried.

Any uncertainty gets a new full-suite process and a freshly materialized
candidate snapshot: missing or repeated node, setup/teardown failure, changed
candidate ID, malformed receipt, unsupported command, xdist, custom loop,
untrusted lifecycle hook, or mismatched status. Survivors, crashes, hangs,
timeouts, equivalents, and candidates absent from the prior plan always run
fully. A v12 or v13 prior verdict is read only as a bounded JSON envelope
and version; either is a cold start, and both remain rejected by
`assay verify`.

The narrower alternatives fail in opposite ways. Reusing a kill because
mutated bytes match ignores the new tests and command. Deselecting all tests
after the prior witness changes collection seen by session fixtures and
plugins. Instead, the current suite is fully collected and ordered, and only
its ordinary sequential runner stops after a verified current failure. The
feature initially supports a direct `pytest` executable or `python -m pytest`;
other launchers keep the full-run path. Shards are refused with this option so
one artifact cannot imply a complete campaign from a selected slice. Any
nonempty `PYTEST_ADDOPTS` disables replay because `-o` can replace the project's
configured addopts. See the
[worked consumer example](CONSUMERS.md#reusing-killed-native-mutants-after-the-baseline-b106).

### Rejudge help follows the canonical vocabulary (B096)

`assay.verdict.MUTATION_BUCKETS` is the one owner of mutation outcome bucket
names. The `--rejudge-outcome` help is built from that tuple at parser
construction time, so a future canonical bucket cannot be accepted by the
runtime while remaining absent from the operator-facing help. The CLI-only
`error` convenience spelling stays outside the tuple and is described
separately as an alias for canonical `crashed`; it must never become a verdict
or resume-state bucket. The parser and runtime therefore share the canonical
source without making the alias look like a second canonical outcome.

**(B094/A-458) An unknown or stale `--rejudge` id is bad input, not corrupt
state.** Candidate IDs are checked against the current selected candidates
before resume records are loaded. The current set exists only after the lane
baseline has passed and mutation discovery has run, so the CLI cannot use the
early `--rejudge` syntax preflight for this check. The check raises
`ERROR`/`BAD_LANE_CONFIG` through the existing whole-lane refusal, which puts
the same pair on every declared rigor level and is accepted by `assay verify`.
That choice deliberately discards any already-measured R0 or R1 result. `assay
verify` now ALSO accepts an R2-only `BAD_LANE_CONFIG` beside a passing baseline
(the shape B525's `strict_test_selection` refusal produces), so this path was
not changed: the existing verifier contract already admits this refusal. Actual unreadable or corrupt records still report
`ERROR`/`UNREADABLE_ARTIFACT`, and a valid id still drops and re-executes
only its matching record.

### Git dubious ownership and safe directory (B081)

Git's dubious-ownership fatal line is retained as evidence, but its following
`safe.directory` instruction is removed from assay's refusal. The child
environment replaces ambient Git configuration, sets
`GIT_CONFIG_NOSYSTEM=1`, and points `GIT_CONFIG_GLOBAL` at `/dev/null` (A-173),
so Git cannot read the configuration that command would write. The diagnostic
names the ownership mismatch and directs the operator to run assay as the
repository owner or fix the tree's ownership/uid mapping. It does not disable
Git's ownership protection with a command-line exception. As with B068, this
probe runs only after bootstrap fails; the linked-worktree diagnostic keeps
precedence, healthy resolution never consults it, and other Git failures pass
through unchanged. See the [consumer remedy](CONSUMERS.md#b081-ownership-remedy).

### Git auto-maintenance stays disabled at the boundary (B147)

Assay replaces the environment of its Git children and disables system and
global Git configuration. An image-level `gc.autoDetach=false` therefore does
not reach those children. Assay pins `maintenance.auto=false`,
`maintenance.autoDetach=false`, and `gc.autoDetach=false` with command-level
configuration on bootstrap, substantive, and P22 Git invocations. The first
disables automatic maintenance. Git documents `gc.autoDetach` as a fallback
when `maintenance.autoDetach` is unset ([Git configuration reference](https://git-scm.com/docs/git-config)),
so Assay pins both detach settings to `false` and does not rely on
repository-local config precedence. This keeps
automatic Git work from outliving a bounded command, consuming the gate's
process budget, or changing a repository while a judge is reading it. Real-Git
boundary tests set each repository-local value to `true` and check that Assay
still observes `false`.

### Filtered native-R2 judge identity (B092)

Some repositories deliberately keep generated reports and trove evidence in
the judged Git tree. Those paths are not part of the test suite, but B088's
whole-tree `judge_sha256` quite correctly invalidates every mutation record
when any tracked path changes. B092 makes that policy explicit rather than
guessing from filenames: native R2 may declare
`judge.mutation.identity_exclude` as a list of relative POSIX path globs.

The loader rejects empty patterns, backslashes, NULs, absolute paths, and `.`,
`..` components, then normalizes the remaining spellings. Matching is one
deterministic lexical rule: case-sensitive `fnmatch` against normalized
Git-tree-relative POSIX paths. It runs over the already frozen manifest used
by `SnapshotRepository`, including its declared omitted leaves; it never walks
the local filesystem or filters mutation candidates, argv, environment, cwd,
project prefix, links, or anything outside the tree.

The omitted key is the compatibility path and retains the B088
`assay-snapshot-tree/2` serialization byte-for-byte. A present key uses a
separate `assay-snapshot-tree/3-identity-exclude` domain and includes the
normalized declarations in sorted, length-prefixed form before serializing
the remaining entries. Consequently an explicit empty list excludes nothing
but is intentionally distinct from omission, while reordering equivalent
patterns is not an identity change. This is an opt-in native-R2 policy and
needs no lane-schema bump; its declaration is recorded by the lane's normal
resolved configuration and the resulting digest is shared by resume readers
and state-record writers.

### Mutation score's excluded buckets (B098)

The score arithmetic remains `killed / (killed + survived)`. The canonical
`MUTATION_BUCKETS` vocabulary also reports `crashed`, `budget_exceeded`,
`equivalent`, and `hung`; all four are excluded from that denominator because
they do not measure whether the test suite caught a valid, completed mutant.
The names belong in the public score contract even when a particular lane has
none of those outcomes. `crashed` is not silently folded into an absent
payload, and `hung` remains its own diagnostic bucket rather than being
renamed `budget_exceeded`.

### Why a hang is `hung` and never `killed` (P4)

A candidate ended by the idle rule, CPU-without-progress bound, or per-test CPU
bound is bucketed `hung`. It is never `killed`, however it was stopped. The
separate no-progress wall backstop is a fatal `BUDGET_EXCEEDED`/`LANE_TIMEOUT`
with no candidate bucket or stored candidate result; it is not `hung` and does
not become `budget_exceeded`. It applies to armed watches after four times the
CPU-without-progress bound without a completed event. Until the resource
comparator has classified an interval as `clear` or `stalled`, it measures
plain wall time; after that it uses the idle rule's `liveness_clock`, where
only `clear` intervals advance. A `stalled` interval (positive host or
cgroup CPU, memory or I/O pressure, or cgroup CPU-throttle deltas) and an
`unknown` interval (unavailable, incomplete, reset or mismatched snapshots)
are ineligible. Later unreadable pressure intervals do not restore the wall
fallback, so sustained pressure can delay or prevent the stop. Candidate CPU
readability is not required. If pressure data is never comparable, a candidate
starved by host load can still be stopped after four times the bound when CPU
is readable but no completed event arrives. This ends the sweep as an
unclassified lane timeout and cannot distinguish host starvation from a
candidate stall.
The lane deadline and the CPU/per-test bounds
still win when they fire first. This is a decision, not an artifact of the
code path, and it is worth stating plainly because the rest of the
mutation-tooling world reports the opposite.

An event stream breaks after at least one record has been read if the file is
replaced (device/inode change), truncated, vanishes, or cannot be read; its
first appearance is not a break. From the detecting poll, the
CPU-without-progress `hung` bound, the per-test bound, and the no-progress wall
stop are disarmed for the rest of that candidate run, even if the file returns.
The candidate budget then binds through the same path used when candidate CPU
is unreadable. With `budget_per_candidate = "none"`, only the lane deadline
remains. The idle rule keeps its origin/main current-file counting: a vanished
file reads as zero and an empty return is not progress. Detection uses
device/inode and length, not content comparison; a same-inode rewrite that is
not shorter than the reader's offset between polls looks like an append, so
candidate code can forge progress (B585).

The reasoning is what each bucket *claims*. `killed` asserts that the suite
EXERCISED the mutant and failed on it: a specific test observed the changed
behaviour and objected. A hang proves something weaker and different -- the
mutant did not finish -- and that claim holds whether or not any test would
have caught it. Folding a hang into `killed` would let a mutant that loops
forever collect kill credit without one assertion ever running against it, so
`killed/(killed+survived)` would rise for exactly the mutants a suite is
weakest at judging. `hung` is therefore excluded from that denominator, beside
`crashed`, `budget_exceeded` and `equivalent`.

The comparison to the field is deliberate rather than accidental:

* **PIT (Java)** treats a per-mutant time limit as *detected*: `TIMED_OUT`
  is reported alongside `KILLED` and counted as caught.
* **Stryker (JS/TS)** does the same with its `timeoutMS`; a timeout is
  counted with `Killed`.
* **cargo-mutants (Rust)** keeps them apart: `Timeout` is its own outcome,
  separate from `Caught`.

Assay follows cargo-mutants' structure, and the reason is the one above: with
five buckets and a stated denominator, a consumer can decide for itself how to
weigh a hang. Folding it into `killed` would take that decision away silently.

**The counter-argument is settled as a v21 rule, and P4 does not implement it.**
A CPU-based bound that the unmutated BASELINE satisfies is a statement about
the mutant (a suite that finishes inside the bound, a mutant that does not),
which is exactly PIT's and Stryker's position. The operator DECIDED on
2026-11-26 that a load-independent (CPU-based) timeout counts as DETECTED, with
its own per-candidate `timeout_kind` -- `endless-loop` only with stack
evidence, otherwise the bound that fired. That is a verdict-schema change (a
new closed-vocabulary value, a new score rule, a new `assay analyze` reading,
and a decision about whether `hung` survives beside it), so it belongs to the
v21 cut and not to P4: P4 changes no schema and no verdict vocabulary, and a
hang from any bound it adds stays `hung`. B582 records the decided rule and the
three conditions it applies under (the candidate was ended by a CPU-based
bound rather than the idle rule, the baseline completed inside the same bound,
and the bound is assay's derived formula rather than a declared wall clock);
an idle hang and a wall-budget expiry stay NON-detected. Until v21 lands, this
package's behaviour is what is described above: `hung`, and nothing else.

#### P4 candidate visibility is not tamper-proof

The liveness events file is writable by the candidate it judges, and the
materialized pytest plugin lives outside the candidate snapshot. Candidate code
can read the absolute events path from its environment and append forged
progress records, which can defeat the CPU bounds while it spins; it can also
rewrite the plugin file for a later candidate. P4's event stream is a liveness
signal, not an authenticated boundary against hostile candidate code. Backlog
B585 records the trust limitation and a future protected-path or authenticated
record design.

### Why the runtime matrix is generated from code (P4/S4)

The README's language matrix answered "which rigor levels are registered" and
said nothing about *what watches a candidate while it runs* -- which, after P4,
is the question a lane author actually has to answer before declaring
`budget_per_candidate`, `liveness` or a shard. It also carried a cell that had
become false without anyone noticing: the SQL row claimed SQL shared Python's
`hung` results, and `hung` is unreachable on a SQL lane because liveness is
injected only for a Python/pytest adapter (`runner.py:5081`) with a pytest argv
(`liveness.py:argv_invokes_pytest`). Nothing failed when that cell went stale,
which is the defect shape this estate treats as the most expensive one: a
document that certifies a capability no code path can produce.

So the matrix has ONE source, `src/assay/mutation_runtime.py`, and
`render_markdown()` prints the README block between two marker comments.
`tests/core/test_mutation_runtime_matrix.py` compares the rendered block against
the README byte for byte, refuses a missing or duplicated marker, derives the
set of languages that must have a row from
`assay.cli._built_in_registry` (so a newly registered R2 language cannot ship
undocumented), and carries two must-fail controls: an edited README block, and
a mutated row whose render must differ. The rejected alternative was a
hand-written README section plus a parallel list in the test -- two sources that
drift, with a check that could not fail for the right reason.

Two cells are deliberately dull, because the honest answer is that nothing
exists: an ingested JavaScript or Rust campaign has no assay candidate watch,
store, resume or shard, and assay sets none of those tools' timeouts. The
module says so in words rather than leaving a blank a reader would fill with an
assumption. The matrix is also NOT exported through `assay-capabilities/2`:
that output is a closed schema, so publishing this table there is a `/3` bump,
not an additive tweak.

### Infrastructure fact injection (B013)

Infrastructure declarations are resolved at the plan boundary, in the invoking
process, before repository or snapshot work. The two closed sources are the
ambient environment and rendered CIU state; both are explicit, bounded, and fail
loudly on absence, emptiness, or a malformed dotted path. Injection is
declared-only: an injected name cannot collide with fixed or passthrough names
— enforced both at lane-load time and, since B022, again at plan-resolution
time, so a `Lane` built without going through the loader cannot reach the
runtime unprotected — and no ambient value reaches the child unless the
infrastructure table names it. A resolved value is also bounded in length
(`MAX_INFRASTRUCTURE_VALUE_BYTES`, B022): a value this large would otherwise
fail late and opaquely at `E2BIG` on exec instead of refusing by name.

### Rollup precedence

`ERROR > NO_MEASUREMENT > BUDGET_EXCEEDED > FAIL > INCONCLUSIVE`, and `PASS`
only when every declared claim passed. `ERROR` and `NO_MEASUREMENT` outrank
`FAIL` because they invalidate everything computed beneath them.
`BUDGET_EXCEEDED` outranks `FAIL` because the run was truncated, so the finding
may be partial.

### Computed rigor and external evidence are separate axes

TESTING-METHODOLOGY's thesis is *"record the evidence actually obtained rather
than reducing quality to one coverage percentage."* A lane declaring
`["R0","R1","R2"]` can pass R0, pass R1 and be `INCONCLUSIVE` on R2; a scalar
verdict flattens that into a lie. `claims[]` therefore carries exactly one
**computed** entry per `declared_rigor` level.

Adjudicated and attested evidence are not rigor levels. The sibling
`declared_evidence[]` and `evidence[]` arrays are keyed by the explicit pair
`(source, key)` and must cover each other exactly. Thus *"adversarial-review was
declared but rendered no judgement"* cannot look like *"adversarial-review was
never declared"*, and no external review is forced into a fictitious R3 slot.
The attested branch records `producer`, `attested_commit`, and `reviewed_paths`
when an attestation was obtained, while always recording
`verified_by_assay: false`. The `"adjudicated"` source value was reserved in
v2 (A-034/A-078); B004 (v10) is the first real integration, and it adds a
REGISTRY (`assay.adjudication.ADJUDICATORS`), not a payload — `Evidence`'s
adjudicated branch has no payload slot at all (`producer`/`attested_commit`/
`reviewed_paths` are refused on it), so ciu's own decision is relayed as
`(status, reason_code)` alone, always with `verified_by_assay: false`.

### Transparency of what actually ran

The verdict records `argv_declared`, `argv_appended`, `argv_effective`,
`env_declared` and `env_effective` on **every** outcome — with one flagged
exception (B025, §"Inject infrastructure facts" above): a refusal whose OWN
cause is an unresolvable infrastructure declaration records `env_effective`
as `lane.env` alone, paired with `env_effective_incomplete: true`, since
the real value could not be safely completed. A run with a non-empty
`argv_appended` sets `argv_modified: true`, and the lane must carry
`allow_argv_append` explicitly for appending to be permitted at all. **assay
never derives flags** — they come from the lane or the caller, never from assay
inspecting the diff. Deriving them would be impact-based selection, which is
the caller's domain (§7).

**Repeated rigor consumes one immutable effective command plan (A-155).**
The declared/appended/effective argv and declared/effective environment are
not merely audit fields on R0: they are the process inputs for every mutant
and both canary halves. Re-reading `Lane` inside a scratch directory loses
caller appends and resolved passthrough values, producing a judgment about a
different command than the artifact records. Relocation changes only the
snapshot root beneath the plan's project-relative working-directory identity.

**Git itself is a controlled input (A-173).** Assay resolves one absolute Git
executable from the caller's declared `PATH`, supplies a replacement environment
with no ambient repository/config/object selectors, ignores replacement refs,
and anchors substantive commands with explicit resolved `--git-dir` and
`--work-tree` values. `-C` alone is not an identity boundary: a repository-local
`core.worktree` can redirect topology, and a replace ref can rewrite the object
graph without changing the displayed ref spelling. Diff additionally disables
external diff and textconv execution; commit disables configured signing in
addition to all hooks. All output remains raw bytes until the
single UTF-8 decoder, so locale and universal-newline behavior cannot silently
change path or patch identity.

### Repeated execution runs on committed objects, not the working tree (A-161/A-184–A-187)

P22 lands `assay.isolation`, the substrate R2/R3 repeated execution is built
on. The claim it exists to make attackable: *assay can prepare one bounded,
inert, byte-faithful repository seed from a full commit and use it concurrently
for independent base and replacement repositories without ever returning to
consumer-controlled Git state.*

#### The optional CoW workspace affects storage, not snapshot identity

Higher-rigor lanes may use the same-repository `cowtree` library when
`MDT_COW_ROOT` is present. `cowtree.detect()` validates the existing root,
caller ownership and mount table; Assay activates it only for a btrfs area
with the btrfs backend. A valid area with another backend (XFS reflink, or
btrfs without unprivileged subvolume deletion) keeps the plain copy path and
prints one advisory line: the optimization does not apply, which is not a
lane failure. The initial seed is ingested into the leased run.
Assay never hardlinks Git objects or shares an alternate. When the run advertises
`cheap_clone`, `_ensure_template` builds and verifies one exact base worktree,
then seals it. The template is never handed to a lane command: fixed mtimes
could make generated bytecode stale. Each baseline or replacement unit gets
its own `Run.clone_tree` clone. The clone's Git replacement is applied through
the shared `_apply_replacement` step; Assay unlinks and rewrites the changed
file so Git sees fresh stat data, verifies the clone, and only then plants that
unit's declared links. The sealed template and each unit clone are removed on
their respective close paths. If cheap tree cloning is unavailable, the
existing packed-object `Run.clone_file` path remains. With no configured area,
the filesystem copy path remains and cowtree emits its single INFO notice. An
invalid configured area, space refusal or failed clone is an `ERROR/EXEC_FAILED`
with the refusal detail carried on the claim.

Admission uses the validated manifest's regular-file sizes and the seed pack
sizes; the per-clone estimate uses the full materialized tree, and the live
clone bound comes from the lane's declared jobs plus the one prepared baseline
workspace. A reflink or tree clone does not change the bytes Assay judges, the
manifest digest, the child commit identity, or the Git checks; it changes only
how each independent materialization occupies storage. With no CoW area, the
pre-CW8 copy path and its verdict buckets remain unchanged.

**Why the commit rather than the tree.** Copying the working tree carries
whatever happens to be lying in it — a stale coverage artifact from a previous
run, a build cache, a FIFO — and makes repeatability depend on facts the
recorded commit does not contain. Copying only `project_root` is worse: a
monorepo project whose tests read a tracked sibling passes in the real
repository and fails in every mutant. The snapshot therefore reconstructs the
exact SHA-1 object set for the judged commit, preserving repository topology
and project prefix, and nothing that is merely present on disk. By default
that set is a deliberately shallow commit-plus-resolved-base seed; a lane
that needs ancestry explicitly opts into the complete reachable closure with
`snapshot_history = "full"` below.

**Why a prepared seed rather than a snapshot function.** The obvious stateless
`materialize_snapshot(spec)` shape leaves exactly two implementations once full
history is required: re-pack the whole closure per repeated unit, or share the
source through an alternate or hardlink. The first multiplies cost by the
mutant count (the live vbpub closure measured 26,074 objects / 273,578,621
uncompressed bytes at the P21 anchor, behind a ~22 MiB pack); the second
destroys isolation. `prepare_snapshot` transfers once into an unexposed private
seed; `SnapshotRepository` then serves concurrent independent contexts from it.
Removing the source `.git` after preparation must change nothing — that is both
the security boundary and the performance property.

**Why raw objects rather than a checkout.** `git checkout` and `git archive`
both execute a committed `filter` driver, and checkout additionally runs hooks.
The carver's tracer witnessed exactly this: a real `git archive` executed the
hostile filter and still produced no private repository, while raw object
transfer executed nothing. Assay therefore parses raw tree objects itself
(`<mode> SP <name> NUL <20-byte-oid>`) and writes blob bytes directly. Supported
modes are exactly tree, regular, executable and symlink; a gitlink, any other
mode, a `.git` component, a duplicate path, a non-UTF-8 name, or a symlink that
does not resolve **lexically** inside the snapshot root is `ERROR/GIT_FAILED`
before any seed is exposed. Symlink containment is decided lexically on purpose:
`Path.resolve()` would answer about the host filesystem and would accept a link
that only escapes once its target exists.

**External and incomplete source topologies are refused, not worked around.**
Clearing ambient `GIT_ALTERNATE_OBJECT_DIRECTORIES` is insufficient, because a
repository-local `objects/info/alternates` file is repository *content* and
still participates. P22 refuses a non-empty or non-regular alternates file,
grafts, shallow, partial-clone/promisor, and non-SHA-1 stores, and adds
`GIT_NO_LAZY_FETCH=1` plus disabled commit-graph/multi-pack-index for this trust
boundary. An *empty* alternates file is ordinary and is not refused: the rule is
about content, not existence.

**(B226) The filesystem-only half of that refusal runs BEFORE any git child.**
The bootstrap `rev-parse --absolute-git-dir` is itself the hazard: git opens
`objects/info/alternates` there, so a writer-less FIFO in that path blocks the
child in `wait_for_partner` regardless of the deadline the runner carries —
measured on a bare host as nine such children, 15–28 hours old, every one on a
FIFO-alternates repository, two still blocking their pytest. So for the
ordinary `<repo_top>/.git` directory layout, where the common directory is known
from the marker walk that never asks git, the alternates/grafts/shallow checks
run first and refuse in milliseconds with the same `ERROR`/`GIT_FAILED`. The
bootstrap resolution is ALSO bounded by the caller's P22 deadline, which covers
the layouts (gitfile, linked worktree, `core.worktree`) whose common directory
is only knowable by asking git. Both halves are needed and neither substitutes
for the other: prompt refusal handles the plain case, the deadline bounds every
other case, and an unbounded lane's `math.inf` remainder is correctly "no
timeout" for the ones the filesystem cannot classify. A `.git` FILE therefore
never has the filesystem rules applied to it — `<gitfile>/objects/info/alternates`
cannot exist, so a check there would certify a repository it never inspected.

**Every bound is fixed and refuses its own limit+1** — objects, tree entries,
per-path bytes, total path bytes, blob bytes, total object bytes, and
transferred pack bytes — as `BUDGET_EXCEEDED/SNAPSHOT_LIMIT_EXCEEDED`, never a
truncated or partially-runnable tree. Entry and total-path bounds are separate
from the object bound because one blob may be referenced by arbitrarily many
paths. The pack is relayed through assay so its compressed size is *counted*
rather than trusted, and `pack-objects` runs without `--revs` so the transferred
set cannot differ from the set assay inventoried.

**Replacement is repo-top-relative, whole-blob, and deterministic.** A
replacement path names a tracked regular blob in the prepared commit even when
`project_prefix` is not `.` — re-interpreting it under the project root is the
false-PASS this boundary is written against. `expected` is compared byte-for-byte
with the committed blob first; a mismatch, absent path or non-regular target is
`ERROR/MUTATION_DISCOVERY_FAILED`, because a frozen mutation site that no longer
names the syntax it claimed is a discovery failure, not a snapshot failure. The
child is written with `commit-tree` under a fixed `Assay <assay@invalid>`
identity at 946684800 +0000 with fixed message bytes, so identical inputs give
an identical OID on any host and under any consumer's ambient author. All
materialized paths get fixed modes and a fixed mtime for the same reason: git
records none of them, so anything taken from the clock would make two snapshots
of one commit differ.

**The lane budget stays singular (A-160).** Every P22 call takes the caller's
current *remaining* lane seconds and converts them once into one internal
monotonic deadline; there is no default or unbounded timeout, and expiry kills
the process group assay owns and renders `BUDGET_EXCEEDED/LANE_TIMEOUT`. P23
prepares once per lane and passes remaining seconds before every call, so
neither package can silently reset the budget.

### Higher rigor consumes the prepared seed; it never re-derives it (A-188–A-196)

P23 is the sole caller of `assay.isolation` for R1/R2/R3 lanes. `run_lane`
resolves one `CommandPlan` and one `LaneDeadline` (A-193) before it opens
`isolation.prepare_snapshot`, then materializes one baseline repository plus
one independent repository per mutant and per canary half from that single
prepared seed — direct R0-only lanes never touch P22 and keep the pre-P22
live-tree path (A-189). There is no fallback in either direction: a lane that
declares R1, R2 or R3 cannot silently run against the live tree just because a
snapshot bound was tight, and a direct lane is never routed through P22 for
"extra" rigor it did not declare.

**Snapshot data is addressed by path, never by OID (A-191).** Mutation source
bytes are read through `SnapshotRepository.read_regular_file` at the tracked
repo-top-relative path, and whole expected/replacement blobs are handed to
`materialize_replacement` the same way — never through a cache keyed by blob
OID. Two paths that happen to share one blob remain two independent reads and
two independent replacements; collapsing them by content would silently drop
one path's mutant.

**A disposable snapshot is not a license to leave dirt (A-195).** Every unit
whose result is used — baseline, each executed mutant, and both canary
halves — is checked once for uncommitted changes and, on a clean tree, for a
moved `HEAD`, against that unit's own expected commit. `DIRTY_TREE` and
`HEAD_CHANGED` stop further use of that unit's result; every live child closes
before the prepared seed it came from, and a `AssayError` raised inside a unit
is never papered over by a normal-exit `RuntimeError` from the surrounding
cleanup — the first real error is the one the verdict remembers.

**Scratch and pack-space cost is bounded by formula, not by a free-space
probe (A-194).** A prepared seed is transferred exactly once per lane. For `U`
attempted units (baseline plus every mutant plus both canary halves that
actually run), total pack-write I/O across the lane is bounded by
`(U + 1) * max_pack_bytes` — the one-time seed transfer plus one independent
pack per unit. Peak simultaneous pack space is bounded by
`(1 + max(1, jobs)) * max_pack_bytes` — the seed plus at most `jobs` live
children at once, since P23's continuous work queue keeps at most `jobs`
candidate futures in flight. A finished candidate frees a slot immediately;
the queue does not wait for a slow earlier candidate before submitting the
next one. The conservative bound on
materialized tree size for one live child is `max_entries * max_blob_bytes`.
Hardlinking a child to the seed to avoid this cost is forbidden — it would
destroy the isolation P22 exists to provide. There is no preflight free-space
check: querying available bytes ahead of a write cannot promise the write will
still fit by the time it happens, so a real scratch I/O failure is left to
surface as P22's own `ERROR/GIT_FAILED` rather than being predicted and
pre-empted by a guess.

**A symbolic `judge.base` is resolved before any snapshot exists.** P22 never
preserves refs or branch names — only the reachable closure of one resolved
commit. A lane's declared `judge.base` (a branch name, `HEAD~1`, or similar)
is therefore resolved once, against the consumer's real repository, through
the same merge-base computation `git.resolve_base` already performs for the
direct path — never a bare `rev-parse` against the symbolic name. Resolving
only the ref and not the merge-base would fail whenever the base branch has
commits the prepared commit's history does not: the snapshot only ever
contains one commit's closure, so a diverged base is unreachable inside it
unless the *merge-base* (necessarily an ancestor of the prepared commit) is
what gets baked into the snapshot's own diff and canary judgments.

### Binding the effective judge policy (v3)

A percentage alone does not let an independent consumer re-derive a status:
schema v2 recorded `Coverage.pct` but not the `fail_under`/`allow_excluded`
policy that turned it into `PASS`/`FAIL`, nor the full resolved comparison
commit the diff was measured against — a post-series adversarial review
found `assay verify` accepting a `PASS` claim reporting 0% coverage as a
direct consequence. Schema v3 adds top-level `scope`/`enforcement` (already
static `Lane` attributes, present whenever a lane resolved, exactly like
`argv_declared`) and a `judgment` object recording the resolved policy
behind whichever claims rendered a real computed judgment. `judgment.r1`
is present if and only if the R1 claim carries a `coverage` payload — an
independent consumer with a coverage percentage and no policy learns
nothing more from it than schema v2 already gave them.

`judgment.r2`/`r3` were reserved, closed shapes at v3's own introduction,
on the reasoning that R2 and R3 *status* is already re-derivable from
`Mutation`'s and `CanaryResult`'s own fields alone. P18 and P19's CLI
wiring populated them, and **A-148 then extended the same
if-and-only-if rule to both** (`Verdict._check_judgment_matches_claims`,
and independently in `verify.py`): presence agrees with the payload-bearing
claim in both directions, every operator a mutation payload names must be
one `judgment.r2.operators` declared, and a canary payload's `mechanism`
must be the one `judgment.r3` records. Re-derivable *status* was never the
question — what the policy record adds is which policy produced it, and a
recorded fact tied to nothing is exactly the "take it on trust" gap this
schema exists to close. **One field remains untied and deliberately so:
`judgment.r3.target` (A-152).** `CanaryResult` carries no target, so no
rule inside v3 could witness it being wrong; closing it needed a
`canary.target` field and therefore a v4 migration, which A-138 makes a
consumer's decision rather than a producer's. **P21 landed it: `canary.target`
exists, and `Verdict` plus the raw verifier now require it to EQUAL
`judgment.r3.target`.** A-152/A-O18 are closed.

**v4 IS the current contract (A-157/A-170), landed by P21 as the one
pre-adoption migration.** It adds that canary target; all killed-mutant
identities (a count cannot prove which sites or operators were killed); a
required recorded `max_mutants` plus the `candidate_count` that makes a
pre-submission refusal provable; an explicit `reported`/`unavailable`
exclusion capability; and model/raw-verifier parity for the closed operator
vocabulary and the time interval. It also names the output-write,
mutation-limit, mutation-discovery, capability-absence, head-moved,
snapshot-limit and missing-tool terminals. Exactly one schema is active in a
released build: producers emit v4 only, and v1-v3 are rejected with a single
version diagnostic rather than upgraded in place.

**Layer ownership is explicit, and no layer is credited with a relation it
cannot express (A-182).** The shipped JSON Schema owns every LOCALLY
expressible rule -- enums, ranges, requiredness, string grammar, and
reason/payload conditionals inside one object. It does NOT own cross-object
arithmetic (`candidate_count` against `judgment.r2.max_mutants`), cross-object
equality (`canary.target` against `judgment.r3.target`), or temporal ordering
(`ended >= started`): Draft 2020-12 has no `$data`, so saying "all three
layers reject" would be another hollow contract. Those live in the Python
model AND, independently worded, in `assay.verify`'s raw-document checks.
`assay.verify` therefore imports neither `assay.guards` nor `assay.records`
(`tests/core/test_trust_boundary.py`, B129).

**The cap owns its discovery seam (A-180).** P21 cannot truthfully record
`max_mutants` while an adapter first materializes an unbounded tuple containing
one full mutated source file per candidate. The v4 migration therefore also
lands the common/Python `MutationSite` protocol: selected operators plus a
remaining `max+1` capacity in, a bounded ordered tuple of UTF-8 byte-span and
replacement descriptors out. Full replacement text is materialized only for a
submitted unit. Outcome identity is built directly from that syntax site; a
minimal diff of original and replacement files is not equivalent (`<` to `<=`
looks like a zero-width insertion, and shared suffixes shrink token spans).
P23 consumes this seam for snapshot execution; P29 implements it for Go.

**Validation layers claim only what they can express (A-182).** Schema, model,
and raw verifier independently close local v4 grammar and vocabulary. The model
and raw verifier independently enforce target equality, max+1 arithmetic,
cross-bucket identity uniqueness, and parsed timestamp order; Draft 2020-12 has
no `$data` relation with which to pretend those cross-object comparisons are in
the schema. Timestamp order compares offset-aware instants, never serialized
strings. A foreign v1-v3 document is rejected with one version-only diagnostic
before any current-shape check.

**A judged status carries the payload it judged.** Re-derivation only bites
where there is something to re-derive, so the cheapest evasion of it is not
a contradictory payload but no payload: a `PASS` claim with its `coverage` /
`mutation` / `canary` block simply deleted leaves the rollup in perfect
agreement and nothing to check. So the model refuses to construct one at
every level where a producer proves it impossible — R1 `PASS`/`FAIL`,
R2 `PASS` and the two mutation-only reason codes, and any R3 status that is
a *judgement of* a canary rather than a report that the canary machinery
never ran. This is the same discipline as A-025's "absent means unknowable,
empty means known-and-empty", read in the other direction: a status that
claims knowledge must say what it knows it from.

### Consumption without linking

Versioned JSON plus a **JSON Schema shipped as data**, so ciu, a CI system or
nyxloom validates against a file rather than importing a package. The artifact
carries `schema_version: 8` (an integer, bumped on any breaking shape change),
`assay_version`, and — when the running build can identify itself — the
optional `judge_provenance` block (B018/A-327).

**`assay_version` names a version; `judge_provenance` names a build.** Any
process can print a version string, so a consumer that resolved a judge
artifact, verified its digest and then received a verdict had nothing binding
the second to the first (CIU's V8 testing-gate proposal §11.3 is the concrete
ask). `judge_provenance` records the distribution name, exact version,
artifact kind (`wheel`/`zipapp` — a release publishes both, with different
digests, so the kind is recorded rather than guessed), digest algorithm, and
the artifact's own lowercase sha256. It is derived per invocation form from a
handle that form actually exposes, each MEASURED rather than assumed: a
zipapp's `zipimport.zipimporter.archive` is hashed directly; a wheel install
reports the sha256 the installer wrote into PEP 610 `direct_url.json`, which
is the only statement about the wheel that survives its own installation. A
process whose imported code lies outside the distribution it found is refused
too — reporting an installed wheel's digest for source imported over it would
be a record that is not absent but false, which is worse.

**The field is optional and its absence is meaningful, which is the whole
design.** A source checkout has no build artifact; hashing `src/` and calling
the result an artifact digest is exactly the laundering the field exists to
prevent, so an unidentifiable invocation records NOTHING — never four of five
fields — and announces the reason on the diagnostics stream. Making the
identity mandatory instead would have forced either an invented digest or a
tool that cannot run from a checkout at all. A consumer that genuinely needs
the binding says so per invocation with `assay run
--require-judge-provenance`, which refuses before any lane work rather than
producing evidence it cannot attribute.

**A version bump is a migration for the consumer, never an upgrade by the
producer.** `assay verify` refuses any `schema_version` but its own, with a
single diagnostic naming the version and nothing else — it does not read the
rest of a foreign artifact, because every later complaint would be a
consequence of the version rather than an independent defect (a v2 artifact
otherwise reports a bare `KeyError` on a v3 field its producer had never
heard of, and a v3 artifact would report four missing v4 fields). The version
check therefore runs BEFORE required-field or foreign-shape inspection. It
never coerces, defaults, or in-place upgrades a stale artifact: an artifact
records what one run of one assay judged, so the only honest way to obtain a
v4 verdict is to produce one.

nyxloom's existing `GateResult` is a strict subset: six REQUIRED fields
(`gate_id`, `phase`, `commit`, `exit_code`, `started`, `ended`) plus an
optional `environment` — verified against `nyxloom/src/nyxloom/types.py`, which
also carries optional `artifacts` and `output_tail`. So nyxloom consumes the
artifact by reading six keys and may read a seventh; an implementer must not
read "six keys" as licence to omit `environment`.

**Emitted on every outcome, including `ERROR`.** Precedent: the remote-mutation-
audit reference already requires `events.jsonl` and `summary.json` *"even when
a baseline, mutant, or teardown fails."* Without it, a consumer cannot
distinguish "assay errored" from "assay never ran", and the second is a
transport failure that must fail closed.

The physical output channel is the one exception nobody can wish away: if the
declared destination cannot be reserved, Assay cannot put an artifact there.
P21 detects that before running the lane, emits a stable
`OUTPUT_WRITE_FAILED` diagnostic/exit, and never invents a fallback path.
The reservation is descriptor-owned and leaves no persistent sibling temp
across consumer execution (A-181): it proves parent write access with a
create/remove probe, holds the observed absent-or-regular destination identity,
then revalidates and atomically replaces from a fresh temp after the lane. A
relative verdict path belongs to the CLI process cwd, not to the measured
project. An object that appears or changes after reservation is preserved and
the process exits ERROR; it is never overwritten to make emission succeed.

### Two R1 modes, one claim per lane (A-260)

R1 always answers "is this measured?", but wave 1 lets a lane pick *which*
lines the question is about: `judge.mode = "changed_lines"` (absent means
this — the only mode that existed before wave 1, so no existing lane needs an
edit) measures the `base..HEAD` diff; `mode = "whole_target"` measures one or
more explicitly declared files (§5, above), with no base and no diff at all.

**`mode` is a LANE-level scope, read by R1 and R2 alike (A-325).** A lane
declaring `mode = "whole_target"` and `judge.targets` scopes BOTH tiers to
those declared files: R1 asserts its floor over them, and R2 mutates them
whole instead of scoping mutation to the `base..HEAD` diff. That is why
`judge.base` is refused as inert config on a whole-target lane of any rigor
and any language, and why `judgment.resolved.base` is absent from a
whole-target verdict — no tier resolved a comparison commit. A declared target
that fails a containment gate (outside `source_roots`, absent at the judged
commit, inside an excluded directory, not adapter-recognised source, or a test
path) is REFUSED `ERROR`/`BAD_LANE_CONFIG` at both tiers, naming the target
and the gate on the diagnostics stream; neither tier silently narrows the
declared set, because a PASS over a silently narrowed set is the vacuity hole
this mode exists to close.

**This is a MODE of the one R1 claim, not a second rigor level, and not an
"R1.5".** `claims[]` carries exactly one computed entry per `declared_rigor`
level ("Computed rigor and external evidence are separate axes", above), and
`_check_claims_cover_declared_rigor` enforces one claim per level as a closed
invariant. Inventing a second R1 shape would either break that invariant or
require a new level nobody asked assay to define, for a mode switch that
changes only *which lines feed the same arithmetic*, not what kind of evidence
is produced. A consumer wanting both a changed-line gate and a whole-module
floor declares **two lanes**, each with its own one claim; the verdict
distinguishes them by `judgment.r1.mode`, required in the artifact even though
optional in the lane file — the lane file records what a human declared, the
artifact records what actually judged, and that asymmetry is `judgment`'s
whole reason for existing (P16).

`judge.base` is forbidden under `whole_target`, full stop (A-325 — this
paragraph previously carved out "unless the lane also declares R2", which was
already false when `whole_file_r2` shipped). A whole-target claim resolves no
diff at any tier, so recording a `base` would imply a comparison that never
happened. `JUDGE_FIELDS_BY_RIGOR` stays the single source for this — the
required-field set becomes mode-dependent rather than duplicated into a second
table — and an `R0,R1,R2` lane in whole-target mode declares no `base` and
records none.

**And at schema v8, the artifact can finally CHECK all of that for an `R0,R2`
lane (B035/A-329).** A-325's correction was right and incomplete in one
specific way: it wrote the rule to the part the document could witness, and
for a lane declaring no R1 that part was empty. `judgment.r1.mode` was on the
wire; `judgment.r2` had no `mode` at all, so nothing distinguished a
diff-based R2 (which must carry a base) from a whole-target one (which must
not) — and the shape with no R1 is not a corner case, it is every SQL lane,
including dstdns's `cw2b_schema`. Both halves therefore went unenforced
exactly where they mattered most, and a diff-based `R0,R2` verdict that
omitted the base it was scoped against was accepted by 2.4.2 where 2.4.1 had
refused it.

`judgment.r2` now records `mode` (required, like R1's) and `targets`
(required, non-empty, unique and sorted iff `mode = "whole_target"`, forbidden
otherwise — R1's contract word for word). The model, `verify.py`'s raw layer
and the packaged schema each read the lane's mode off `r1` if present and off
`r2` otherwise, and enforce `base` required-or-forbidden for every shape.
Where BOTH tiers are present their modes must agree and their target sets must
be equal: one judgment records one lane's scope, and an ambiguous premise
cannot carry a rule. `targets` also closes B035's smaller half — a
whole-target verdict names mutated files only through `mutation.*[].path`, so
without it a declared target that legitimately produced zero mutation sites is
indistinguishable from one that was never considered.

This is the one thing in the v7→v8 cut that *required* a bump rather than a
widening, and the reason is mechanical rather than semantic: the packaged
schema sets `additionalProperties: false` on the `judgment.r2` object, so a
released consumer holding a v7 copy would reject any document carrying the new
keys. B014's own 6→7 bump turned on the identical fact.

**Who supplies the base is separable from whether one is required
(B019/A-328).** `judge.base_source = "request"` lets a lane require
changed-line judging while delegating the base's IDENTITY to the invoking gate
request (`assay run --request-base REF`), so one static lane declaration stays
correct across every branch and worktree while an orchestrator owns branch
awareness. The request-supplied value is not a second code path: it is a
second *source* for the same argument, resolved by the same
`_resolve_declared_base` merge-base contract and recorded once in
`judgment.resolved.base`, so nothing downstream can tell which owner supplied
it — and nothing downstream needs to. The two owners are mutually exclusive
and every disagreement is refused by name, applying A-062's inert-config rule
rather than inventing a precedence order: whichever side lost a precedence
contest would be configuration nothing reads. `base_source` is itself refused
wherever `judge.base` would be (R0/R3-only lanes, whole-target lanes), because
a policy about an inert field is inert.

### Branch coverage is judged whenever the artifact reports it (A-258)

Not opt-in, and deliberately so: a changed line that is a branch source with
an untaken arc lowers `pct` in *every* lane whose coverage artifact carries
branch data, including a lane that declared R1 before wave 1 shipped. The
alternative — judge branches only when a lane explicitly asks — was rejected
because it inverts who is trusted with the floor: the *artifact* already
measured the arc, and reporting a line-only PASS over data that disagrees is
exactly the laundering this project exists to remove. This is also why the
change lands with a schema major bump (v6) rather than quietly inside v5: it
changes what PASS **means** for an existing R1 lane whose argv already passes
`--cov-branch`, which is a compatibility fact a reader needs before upgrading,
not an implementation detail.

`pct` becomes the COMBINED line+branch percentage the moment branches are
present — `(covered + branches_covered) / (executable + branches_total)`,
exactly `coverage.py`'s own `summary.percent_covered` under `--cov-branch`.
`covered`/`executable` stay line-only and the branch side gets its own two
integers, so a consumer can re-derive `pct` from the payload alone rather than
trusting a pre-combined number. When branch capability is `"unavailable"`,
`branches_total` is 0 and the formula degenerates to today's line-only value
with no special case.

A floor missed purely because of branches renders `FAIL`/`UNCOVERED_BRANCHES`,
never `UNCOVERED_LINES`: which mechanism refused is exactly the distinction
this project exists to keep (the reason-code table, above; B001's false-PASS
story one layer up).

### `require_branch` governs absence, never presence (A-259)

`judge.require_branch` (default `false`, legal on any R1 lane) guards against
exactly one failure: an argv edit that quietly drops `--cov-branch`, turning a
line+branch gate into a line-only gate that still says PASS, with nothing in
the verdict admitting the rigor dropped. With it `true`, an artifact whose
branch capability is `"unavailable"` renders `NO_MEASUREMENT`/
`BRANCH_UNAVAILABLE` — payload-free, decided before any evaluation, beside
`check_empty_coverage` in the same guard sequence rather than inside the
arithmetic, because "can this even be measured" is a measurability question,
not something the four-way union should have to special-case.

It is asymmetric on purpose. `require_branch` never *demotes* a capable
artifact: when branches ARE reported, they are always judged (A-258, above) —
there is no lane-level opt-out of real evidence the artifact already
produced. The flag only ever answers "is it acceptable for this lane to fall
back to line-only", never "should branch data count when present". Naming it
`require_branch` rather than, say, `judge_branches`, is deliberate: the
latter would read as a toggle over presence, which is the exact silent
downgrade this key exists to forbid.

### `allow_test_path_targets` overrides a claim about LAYOUT, never about a filename (B074)

Assay's adapters each carry a test-path convention, and it fuses two different
claims: *this file is named like a test* (`test_foo.py`, `conftest.py`,
`foo.test.ts`, `bar_test.go`) and *this file sits under a directory named like
a test tree* (`tests/`, `__tests__/`). Fusing them is right where paths arrive
from a **diff** — the changed-line sweep and its R2 sibling — because nobody
has vouched for a swept path, and grading the tests is the vacuity
`whole_target` exists to close.

A `judge.targets` entry is not a swept path. It is an explicit, reviewed,
per-lane declaration, and the fused rule silently equates "sits under a
directory named `tests/`" with "is test code" — a repository-layout assumption
assay was making on the consumer's behalf, and one that is measurably false
where deployed helper libraries live under a test tree (harness modules
`COPY`-ed into a container image and run as a real service). Such code has no
test runner of its own, so it is precisely the code most likely to accumulate
unexercised branches, and it was ungradeable by `whole_target` at all.

`judge.allow_test_path_targets = true` (default `false`, legal only on an R1
lane in `whole_target` mode) lets the lane assert "the paths I named are
library code despite their location". Three properties make it a narrow
override rather than a hole:

* **It splits the convention rather than suspending it.** Only the DIRECTORY
  half is overridable. `_is_test_filename` asks the adapter about the path's
  bare *basename* — a basename has no directory segments, so a positive means
  a filename branch fired, for every adapter shipped and any future one,
  without the core re-deriving any language's rule. A target that names itself
  a test is refused with the flag exactly as without it.
* **It governs both whole-target tiers, or it would let them disagree.** R1's
  `evaluate._resolve_whole_target` and R2's `runner._mutation_targets_whole`
  resolve the *same* declared list one tier apart. A flag reaching only one
  would make a single declaration mean two things, and would leave the
  motivating consumer coverage-gradeable but never mutation-gradeable. There
  is no safety asymmetry to justify a split: mutation runs in an ephemeral
  snapshot, never in the consumer's tree.
* **It is auditable.** The effective policy is recorded as
  `judgment.r1.allow_test_path_targets`, so a reviewer reading the artifact
  alone sees that a graded target was one assay would otherwise have refused.
  R1 is required for exactly this reason — it is the tier that writes that
  field, and an R2-only lane would relax its gate with nothing in the verdict
  admitting it.

The field is a DECLARATION, like `allow_excluded` and `require_branch` beside
it: a lane that sets it and happens to name no test path still records `true`,
because what the verdict answers is "what policy judged", not "was the
relaxation exercised". It is emitted only when true, which is what makes it
additive to schema v11 rather than a version cut — a pre-B074 loader refuses
the key as surplus judge config, so no older assay can emit it at all.

### Snapshot selection: an affirmative materialisation boundary, not a sandbox (B006a)

Every R1/R2/R3 lane now declares `[lanes.X.isolation]` — required the moment
a lane claims R1, R2 or R3, refused on an R0-only lane, with no default and
no inference from where `assay.toml` happens to sit (inferring it was
considered and rejected: it would silently re-scope every existing R1+
consumer, whose lane files all sit in subdirectories, so a lane whose tests
read a sibling path would begin failing for a reason nothing in its config
mentions — the exact failure class this item exists to remove).

`snapshot_selection` is closed to two values. `"repository"` materialises the
whole resolved commit, as every R1+ lane has always run. `"repository-minus-
unsafe-symlinks"` additionally omits exactly the declared, commit-validated
symlink leaves that P22's existing hermeticity guard ("Repeated execution
runs on committed objects", above) would otherwise refuse for the WHOLE tree
regardless of `source_roots` — one tracked absolute symlink anywhere in a
monorepo (Topos's deliberate `/etc/passwd` fixtures, in this estate) used to
fail every R1+ lane in every unrelated project permanently. The exact
property, quoted rather than paraphrased because a paraphrase drifts toward a
stronger claim than the mechanism delivers:

> For each higher-rigor unit using omission mode, assay initially hands the
> command a private worktree in which every declared, commit-validated
> P22-unsafe symlink is absent and every other P22-supported tracked path
> from the resolved commit is materialised.

**What this is not, stated because a security-adjacent claim that overstates
its mechanism is worse than no claim.** It is not a project ownership
boundary — safe symlinks and ordinary files under sibling projects remain
materialised, so CMRU's repository-root reads (`cmru.project.sample.toml`,
`cmru.release.sh`) need no declaration at all. It is not a confidentiality,
filesystem, execution or network sandbox: the executed command is still a
bare `subprocess.run(cwd=snapshot.project_root)`, and a mount-namespace or
Landlock sandbox — which would deliver that stronger property — is **rejected
here, not deferred** (§7, below, and A-030); that property belongs to the
execution environment, never to this library. And it does not remove the
omitted symlink's blob from the private Git object closure: `git show
HEAD:<omitted path>` still reads its target string, and a command that clears
the `skip-worktree` bit itself (`git checkout`, `git worktree add`) can
restore an omitted leaf — measured, not theoretical, and unavoidable once
B006.3's own requirement to retain the complete resolved commit is honoured.
What assay guarantees is narrower and provable: *it* never materialises the
path.

An earlier draft of this design (`nyxloom-trove/W1-CARVE-branch-coverage-and-
whole-target.md` §1, marked dead in place rather than deleted) instead scoped
the snapshot to a declared project prefix plus an explicit `inputs`
allowlist. It failed three independent adversarial reviews — 8, then 9, then
11 blocking findings, diverging rather than converging — because a finite
`inputs` list cannot prove it enumerates every real dependency (CMRU's own
suite reads repository-root files no source-root scoping would have found),
and because relaxing a directory-shaped input to expand automatically
reopened the exact per-file vacuity hole B005 exists to close, one mechanism
over. The shape that shipped instead omits only symlink leaves P22 would
already refuse, so it can never hide a source file, a test, or a B005 target
— the vacuity guarantee stays structurally shut without an enumeration anyone
has to keep complete by hand.

### Snapshot history and seed limits (B101)

The default seed is the judged commit and, when the runner resolved a
comparison base before snapshot preparation, that base commit as well. Both
are written as exact entries in the private Git `shallow` file. This is a
chosen boundary, not an incomplete source: the source checkout must still be
full, non-shallow, non-promisor, alternates-free, and SHA-1-backed. A missing
or malformed source boundary remains `ERROR`/`GIT_FAILED`; the deliberate
shallow file exists only in the private seed and each materialization.

This default is safe for assay's own snapshot work because the materialized
repository has no refs or tags and P1 resolves base handling before the
snapshot exists. It does not promise ancestry to a consumer command. A lane
that runs `git log`, `git rev-list` over history, `git show <old>:path`,
`git archive <old>`, or another ancestry walk declares the lane-level opt-in:

<!-- assay-doc-example:skip reason="fragment -- the complete loadable B101 lane is in CONSUMERS.md; this shows only the isolation keys" -->
```toml
schema_version = 2

[lanes.unit.isolation]
snapshot_selection = "repository"
snapshot_history = "full"
```

`shallow` is the closed-vocabulary default and `full` is the only opt-in;
unknown values fail at lane load with `ERROR`/`BAD_LANE_CONFIG`. The full
mode preserves the former history-bearing behavior and its source-side
refusals. In either mode the seed is transferred from the exact inventoried
OID set, and every materialization recreates the same boundary before any
verification or child-closure walk. Baseline `rev-list --count HEAD` is 1 in
shallow mode; a replacement child is 2 (child plus its boundary).

Snapshot ceilings are a project-level policy in the lane file, with shipped
defaults when `[isolation.limits]` is absent:

<!-- assay-doc-example:skip reason="fragment -- this is the project-level limits table; the complete loadable lane is in CONSUMERS.md" -->
```toml
schema_version = 2

[isolation]
dirty_ignore = ["nyxloom-trove/**", ".assay/**"]

[isolation.limits]
max_objects = 100000
max_total_object_bytes = 1073741824
max_total_tree_blob_bytes = 536870912
max_pack_bytes = 536870912
```

Every limit field is a positive integer. Byte fields are uncompressed logical
bytes. `max_total_object_bytes` counts the exact seed object set (and each
replacement's own closure); `max_total_tree_blob_bytes` counts unique blob
objects in the judged commit's tree and may not exceed the overall object
ceiling. Pack bytes remain a separate transfer bound. Limits are project-wide
because a lane-specific ceiling would let otherwise identical lanes choose
different private object-transfer policy and make `assay plan` disagree with
`assay run`; an older assay fails closed on the new top-level table, so the
consumer must repin before committing it.

### Snapshot dirty-tree policy (B102)

The project-level `[isolation].dirty_ignore` list reuses B092's normalized,
repo-top-relative POSIX glob grammar. It is read from the lane file that the
operator supplied, never from `.git/info/exclude` or another unversioned
source. A matching path is recorded as `ignored_dirty_paths`; it is not folded
into a clean-tree claim.

The loaded `assay.toml` is a protected input even when a glob matches it and
even when `--allow-dirty` is supplied. The loader reads that file from the
working tree, so allowing its edit would let an uncommitted policy choose the
rules for a verdict labelled with a different commit. This wave keeps lane
loading on the working tree and fails `NO_MEASUREMENT/DIRTY_TREE`; switching to
committed-blob loading is a separate design with different operator semantics.

`assay run --allow-dirty` and `assay plan --allow-dirty` admit only unignored
pre-existing dirt for R1+ snapshot lanes. The verdict records those paths as
`overridden_dirty_paths` in a v12 `worktree_integrity` object. R0 and in-place
lanes retain their strict/pre-post policy because an override there would need
a separate pre/post dirty-set proof. `assay verify` accepts a structurally
valid marker but warns; release receipt consumers refuse non-empty override
lists by default. `run-gate --allow-dirty` remains an independent outer
clean-tree policy and is not forwarded to assay.

### Liveness side-file placement (B093)

Native R2 liveness still records plugin identity and `tests_completed` in the
verdict/progress evidence, but the plugin and per-candidate side files are
created under a temporary directory outside the live checkout for the complete
higher-rigor run. Cleanup occurs after the progress evidence has been read.
This is a relocation/cleanup decision rather than a load-time warning: the
next run cannot inherit `.assay/liveness` residue and falsely refuse its
snapshot preflight, while the verdict retains the evidence needed for review.

**A duplicated compatibility fact, stated here because it is the reason a
consumer cannot silently straddle both versions.** The lane schema bump to 2
is separate from verdict schema v6: it is a hard cut for the same reason v6
is — interpreting an old missing `[isolation]` table as repository mode would
give one `schema_version` two meanings (the prohibited shadowing default, §5
above), and an old binary cannot parse the new table regardless. A v2 assay
refuses a v1 lane file's now-required table; a v1-pinned assay cannot read a
v2 file's `[isolation]` table at all. See the consumer guide's ordered
adoption step for the commit-ordering consequence this creates.

## 7. What assay must never become

| Creep | The line |
|---|---|
| **a test runner** | never discovers, selects, orders, parallelises or retries tests. Executes one declared argv and reads what it produced. Flags may be *appended by the caller* and are recorded verbatim (§6); they are never *derived* by assay. |
| **a CI system** | no scheduling, triggers, queues or webhooks. Impact-based lane selection belongs to the caller. |
| **a reporting dashboard** | no history, trends, storage, server or cross-run aggregation. One artifact, one lane, one commit. Anything longitudinal consumes those artifacts; assay never retains them. |
| **a coverage tool** | never instruments, traces, or computes a coverage percentage itself — it only judges numbers a real coverage tool already produced. `mode = "whole_target"` (§6, above) lets a lane assert a floor over an explicitly DECLARED file rather than only a diff, but the file list is a lane's own declaration, never a discovered or globbed set, and the percentage is still `coverage.py`'s own arithmetic re-consumed, not re-derived. An undeclared floor over the whole project stays `coverage --fail-under`'s job. |
| **an LLM-mediated reviewer** | Tier 3 exists precisely so this stays out. A model dependency makes the gate non-deterministic, and a non-deterministic gate is not a gate. |
| **a policy engine** | Tier 2 applies a *declared threshold* to structured output. No expressions, rule DSLs or conditionals. If a lane needs a rule language, that rule belongs in the tool being adjudicated. |
| **an environment tool** | no container, network, image, instance or provisioning knowledge, permanently. `[…where]` is data assay parses and never interprets. |

## 8. Adoption: the ratchet argument

**Changed-line coverage is a ratchet, not an audit.** netcup-api-filter sits at
30.17% global line coverage and can still adopt `fail_under = 100.0` on
*changed* lines on day one, without writing a single test for legacy code — it
binds only what a diff touches. So "ciu/cmru/mdt need more tests generally"
does not gate adoption, and adoption is the mechanism that stops that debt
growing.

The line:

- **in scope for adoption:** declare `assay.toml`; swap the gate argv; verify
  the new verdict matches the old on the same commits; record the canary result.
- **out of scope:** writing tests to raise global coverage.
- **the bridge:** the canary result *at adoption* measures each project's floor.
  A project whose gate does not reject the import-break canary has a LAUNDERS
  finding — diagnostic output of adoption, and the ranked input to separate
  per-project remediation packages.

> **Adoption declares and verifies; it does not remediate.** Conflating the two
> is how adoptions stall — each consumer becomes an open-ended test-writing
> project instead of a bounded swap.

## 9. Self-hosting without circularity

If a bug made assay return `PASS` unconditionally, an assay-gates-assay setup
would sail through. **The independent oracle is pytest, not assay**: a suite of
fixture projects, each carrying its expected verdict artifact, asserted by
pytest — which knows nothing about assay's verdict logic. A universal-PASS bug
fails every fixture assertion at once. `assay verify` (canary against assay's
own lane) is a useful second layer but is **not independent**, and must be
documented as such rather than presented as the proof.

Bootstrap on a clean checkout is two ordered steps answering different
questions:

```
git clone && pip install -e .[test]
pytest                      # proves assay is RIGHT — no assay-as-gate involved
assay run --lane package    # proves this CHANGE is covered — uses assay
```

No circularity: the first establishes correctness, the second establishes
coverage of a diff. assay's own lane argv *is* `pytest`, so the gate
transitively re-runs its own independent oracle.

**Ordinary release lane: `tester-unified`, R0-only.** A `local` bare-pytest lane was considered
and rejected — *"greens from the interactive cockpit are explicitly not a ship
signal"*, and a cockpit lane manufactures exactly that pathway. The standalone
claim is instead proven **inside** the gated suite: a test builds a clean venv,
installs only assay, and asserts `assay run` works against a fixture project.
That is O1 discharged mechanically, with no cockpit-green pathway. Bare
`pytest` remains a documented developer convenience and explicitly **not**
evidence.

**Two test trees (B123, A-476).** Judge tests (`tests/`, and the analysis
package's own `analysis/tests/`) are tests whose outcome depends on `src/assay`
running; they are what the B105 qualification lanes collect and mutate against.
Tooling tests (`gate/tests/`) test the gate script, the B105 checker, the wheel
and zipapp, packaging and the lane configuration itself; they run in the
`tester-unified` lane, which names both trees (`pytest tests gate/tests`) and
overrides `pythonpath` to test the installed wheel (A-130). `gate/tests` is a
package (its `support.py` loads the judge `tests/conftest.py` on demand under
the module name `assay_judge_conftest`), so its `from conftest import` never
competes with the judge's; a judge test may not import from it, and a layout
test enforces that.

### Scoped tooling-test lanes

The `tooling-tests` Run-Gate lane runs the B105 checker, release-gate,
distribution, self-qualification and self-lane launcher tests, the cgroup-parent
probe tests, the changed-tests lane tests, the changelog fold preflight test and
the lane coverage check itself, plus the public-docs waiver-window test in the
declared `tester-unified` image, and accepts pytest selectors for faster
diagnosis. The exact list is the lane's `argv` in `run-gate.toml`; a `gate/tests`
file (`test_*.py` or `*_test.py`) the lane does not run must be listed in
`gate/tests/test_gate_lane_coverage.py`, which fails when a file is in neither.
Only a positional argument of the lane's `-m pytest` line counts as run; any
other pytest option than `-q` and `-p` (`--ignore` and `--deselect` included)
or a shell operator on that line fails the check. So does anything that would make
that reading unreliable: a here-document, a shell block or function,
`PYTEST_ADDOPTS`, any other form of pytest invocation, pytest `addopts` or an
extra pytest configuration file, and a collection hook in a gate `conftest.py`. Each exclusion has a reason
kind from a closed set and a one-line reason, and a file nobody has evaluated
yet names the open backlog entry that owns the evaluation (B639). These are the
three failure groups that
escaped the 12.1.0 pre-merge set and were caught only by the registered release
gate. The lane emits ordinary pytest output only: it does not create an Assay
verdict, coverage claim, or registered-gate receipt. This provides a supported
way to exercise a narrow harness change without opening a cockpit pytest path
and presenting a partial suite as qualification. The
`hang-test-contention` lane repeats the hung-Docker fixture case 20 times with
a sibling CPU burner in the same container; the readiness handshake makes the
fixture independent of elapsed host time.

### The changed-tests lane (B573)

`tooling-tests` runs a hand-maintained file list plus the caller's selectors.
That covers the contract tests a harness edit can break, and it deliberately
stays a fixed list. What it cannot cover is a file that did not exist when the
list was written: the file `tests/core/test_mutation_carry_forward.py` (added in
P-assay-06/WP3a) passed every `tooling-tests` run and failed 8 tests the first
time the host full-suite qualification lane ran it. Every subsequent fix round
paid a lane round trip to learn the same thing. No short pre-merge lane selected
new test files at all: the lanes that run whole suites already did, namely the
release-sized `tester-unified` (`assay/assay.toml` runs `pytest tests gate/tests`)
and the host `self-qualification-provisional` lane, which runs the whole suite.

The `changed-tests` lane closes that gap by asking git rather than a list. Its
`argv` runs `tools/changed-tests-select.sh {worktree} {base}` and feeds the
result to pytest, which is why the pin test asserts that a `{base}` token is
present and that no fixed test-file list is: the selection is the lane's whole
content.

Why the selection is a script and not three lines of lane text:

- **The merge-base, not the base.** `<base>...HEAD` is the question "what did
  THIS branch change". A commit that landed on the base branch after the fork is
  not this branch's change, and must not drag its test files into the run.
- **Deletions and renames.** A deleted test file is not run (it does not exist),
  and a renamed one is run under its new path: `--no-renames --diff-filter=d`.
- **Fixtures are input, not tests.** `tests/fixtures/` holds test INPUT; naming a
  fixture `test_*.py` is legal there and must not make the lane run it.
- **Failing closed is the whole point.** The lane exists because a selection
  failure must not read as "nothing to run". The script captures each git call
  into a variable and checks its status; the lane captures the script's stdout
  the same way (`selected="$(bash ...)"`) rather than through a process
  substitution, whose reader's status is what `set -e` would see. An unknown
  base, an unrelated history, or a tree that is not a repository exits non-zero
  with NO list, which fails the lane. Only a genuine empty diff is exit 0 with
  empty output, and the lane prints that it ran nothing.
- **Path quoting is pinned, not inherited.** `-c core.quotePath=false` keeps a
  non-ASCII filename as itself instead of git's octal-escaped quoted form, which
  pytest would then be handed as a filename that does not exist.

Why a `command` lane and not an Assay lane: there is no verdict to judge and
nothing to mutate. The lane runs files and reports pytest's status. A green run
creates no verdict, no coverage claim, and no registered-gate receipt, which is
why it is diagnostic pre-merge evidence rather than a qualification.

Limits, stated rather than papered over. The lane selects FILE PATHS, so a change
to a `conftest.py`, a shared helper, a fixture, or `src/assay` selects nothing
and the lane passes having run nothing; those remain `tooling-tests`' and the
release lanes' job. It runs in `tester-unified`, so a test that depends on the
host qualification environment can behave differently there. And it does not
replace `tooling-tests`: a branch that only edits a test already on the fixed
list still needs that lane, and an edit in one file can break a contract test in
another.

### Unprivileged host-slice preflight for tester-unified

The registered outer driver verifies that `CGROUP_PARENT_DEV_GATES` names a
loaded, instantiated, resource-configured slice before starting gate probes.
Its short verifier runs in the trusted interactive slice, with a private
cgroup namespace, a quarter-CPU and 128 MiB cap, no capabilities, and no
network. When a RAM
reservation is requested, it attempts to mount exactly one host `memory.stat`
file read-only; if that mount fails, it retries without it and admits on the raw
headroom. It never mounts a cgroupfs tree or changes the cgroup namespace. It
queries the host system manager through the
mounted system-bus socket as UID 1003, using only `GetUnit` and
`GetProperty` calls for `LoadState`, `FragmentPath`, and the slice's
`ControlGroup`. The driver deliberately does not mount
`/run/systemd/private`: `systemctl` uses that local private transport even
when `DBUS_SYSTEM_BUS_ADDRESS` is set, and that socket would provide broader
manager authority. The verifier instead gives `busctl` the system-bus address
explicitly and never runs workload code in this container. A miss, unreadable
bus, missing cgroup, or all-default resource knobs refuses before the suite;
there is no transient-slice or Docker-unconfined fallback.

### Full-source self-qualification (B105)

The separate `self-qualification` gate is deliberately invoked only when a
complete R0-R3 qualification is intended. It runs inside the same dedicated
`tester-unified` image as the release lane and does not turn each release into
a full-source mutation campaign. `assay.toml` names every production Python
file under `src/assay` literally, applies whole-target line and branch coverage
with a 100% floor, currently runs all four native Python mutation operators
unsharded and serially, and performs an import-break canary. A drift test fails
if a new production file is absent from that declaration. Its gate builds the
selected commit as a wheel from a private exact-OID clone using the committed
hash-locked offline build closure. The installed wheel provides the outer
Assay CLI and child `assay` commands with real `judge_provenance`; the pytest
command separately imports `src/assay` from the isolated baseline or mutant
snapshot, rather than from the wheel in the invoking worktree. Otherwise
coverage could be empty and mutants would not be the code the suite loaded.
The B105 lanes collect `tests/` only (B123), take their import paths from
pyproject's own `pythonpath = ["src", "analysis/src"]` and carry no
`--override-ini` (a `-o` token makes a lane ineligible for the mutation
witness); `gate/tests/test_self_lane.py` pins the exact argv of every lane.
The two B105 `run-gate.toml` entries run a bare-host Assay wrapper before the
inner lane. The generic run-gate tester container uses a private cgroup
namespace; the wrapper establishes the host-side admission facts and the
observer-only socket before launching its bounded child.
`tools/self-qualification-container.sh` derives the host workspace root with
`findmnt`; the cgroup helper verifies both the interactive probe parent and
the gates slice through the host system bus before using them. The cockpit has
no host systemd bus or host cgroup namespace, so the MDT host-side
`initializeCommand` verifies the interactive, background, and gates slices
before Docker creates the cockpit. At runtime, the helper reads the kernel
hostname, checks Docker's full ID, configured hostname, running state and
actual `CgroupParent`, then compares mount and PID namespaces through
`docker exec` to bind that lookup to the cockpit itself. Its first read-only
system-bus query is a tightly capped bootstrap container under the already
verified interactive tier. The gates slice is not used until both unit
identities and installed fragments are verified. It also checks the gates
slice's loaded systemd properties and at least 2 GiB of point-in-time RAM
headroom through the host system bus.
The wrapper launches the detached `tester-unified` runner in that slice with
`--cgroupns=private`, `--init`, network disabled, explicit CPU and memory
bounds, the read-only resource-observer socket, and the whole workspace root mounted at both its physical host
path and `/workspaces/vbpub`. Mounting the workspace root keeps a linked
worktree's nested path and shared Git directory available in the container. It
verifies the container's ID, ownership token, cgroup,
limits, mounts and environment before waiting on that ID; the Docker wait
status and an inner success marker are both required. This keeps the namespace
choice at the gate boundary. Assay itself still refuses when a selected native
candidate cannot observe its cgroup hierarchy, and does not select a namespace
for external consumers.
For an R2 lane the driver runs `assay plan` first, writes
`.assay/plan-<lane>.json`, and hands it to `tools/b105_report_check.py
--plan-json`. The checker refuses (B111), in order and after its own
argument, receipt, provenance and scope checks: a plan file that cannot be
read or whose structure is invalid, a plan made at another commit or tree than
`--expected-commit`/`--expected-tree`, a plan that is not `ok`, is sharded or
disagrees with its own count, a report that is sharded, and a report whose R2
candidate ids are not exactly the plan's. A partial or foreign R2 campaign can
therefore never be accepted as the full one. No collected judge test
reads history or tags (A-475), so both B105 lanes use the shallow snapshot
default (`snapshot_history = "shallow"`, B128): the lanes declare no
`judge.base`, so the seed carries only the judged commit, and
`tests/core/test_snapshot_history_shallow.py` proves a shallow baseline
snapshot cannot resolve `HEAD~1` (an R2 mutant or R3 canary child's `HEAD~1`
is the judged commit itself). Snapshot refs and tags are intentionally not
copied.

The checker parses its bounded report once, checks B105's source bindings, and
then applies the shipped `verify_document` validation to that same object
before acceptance. This avoids treating an earlier `assay verify` read as
evidence for different bytes read later by the checker. A complete R2 result
also requires the six terminal outcome buckets to contain every candidate in
the ordered plan exactly once. Candidate counts alone cannot distinguish
complete classification from a missing result paired with a duplicate or
foreign one.

**S1: the same-commit `tester-unified` receipt.** The full lane refuses to
start unless the registered `tester-unified` gate passed at the very commit and
tree it is about to judge. After a green container, and only if HEAD and its
tree are unchanged, `tools/tester-unified-gate.sh` writes
`assay/.assay/registered-gate/tester-unified.json` (exactly
`{"schema_version": 1, "lane": "tester-unified", "commit": …, "tree": …}`) and
prints `ASSAY_REGISTERED_GATE_RECEIPT=<path>`; it removes any old receipt at
every launch and again on any non-zero exit after launch, so a red run leaves none,
even one the container wrote itself. The full lane's driver checks it
first (`b105_report_check.py --receipt-only`, phase
`require-same-commit-tester-unified-pass`), and the checker refuses a full
report without a matching receipt. The preflight lane needs none. Run
`run-gate tester-unified` before `run-gate self-qualification`, in the same
worktree and with no commit in between: any later commit, a docs-only or merge
commit included, needs a fresh `tester-unified` run first.

#### Host load and verdicts

Assay separates direct limit evidence from pressure telemetry. Failure-relevant
evidence is a positive pids or OOM event in the candidate's counters or a
visible ancestor's own local counter; `memory.events:max` alone remains
telemetry because reclaim can satisfy an allocation. An ancestor's aggregate
counter is not attributed to the command. A configured `pids.max` or
`memory.max` value change preserves the sampled window, while a missing sample
or changed cgroup identity after preflight makes that R2 window unobserved.
`ContentionObservation.status == "clear"` means direct counters were sampled;
it does not mean no limit event occurred. PSI and CPU throttling are pressure
telemetry, not direct limit evidence. The detailed counter contract is in
[Native R2 cgroup resource-limit events](#native-r2-cgroup-resource-limit-events-b145).

| Evidence or condition | R0 | R1 | R2 | R3 | Credit or blocking effect |
|---|---|---|---|---|---|
| Completed PASS with an exited leader, including a direct event or unavailable resource sample | PASS | Apply the ordinary coverage judgment | `survived` | PASS | A completed pass keeps its credit. |
| Judgeable failure without a failure-relevant event | `FAIL/COMMAND_FAILED` | Apply the ordinary coverage judgment | `killed` only with a current-run pytest failed-call witness and clean leader exit | Import-break still needs its receipt | Functional-failure credit requires the evidence each rigor owns. |
| Failed result with a direct failure-relevant limit event | `ERROR/EXEC_FAILED`; limit evidence takes precedence over a report failure or self-signal | Inherits the non-judgeable R0 termination as `ERROR/EXEC_FAILED` | `crashed` | `INCONCLUSIVE` for the affected failed half | No R2 kill or R3 caught credit; R0 blocks. |
| Failed result terminated by an external signal, or failed with required direct-counter evidence unavailable | `ERROR/EXEC_FAILED`, with deterministic signal or observation detail | Inherits `ERROR/EXEC_FAILED`; a `NOT_RUN` baseline is also an error | External termination is `crashed`; an unobserved window follows the next row | `INCONCLUSIVE` | Infrastructure cannot earn functional-failure credit. |
| R2 candidate window becomes unavailable or changes identity after preflight | — | — | Continue as unobserved; `killed` requires ordinary exit 1, a current-run pytest failed-call witness and a clean leader exit; other failures are `crashed` | — | Unobserved telemetry does not abort the campaign or create kill credit by itself. |
| Self-inflicted fatal signal such as `SIGSEGV`, with no direct limit event | `FAIL/COMMAND_FAILED` | Apply the ordinary coverage judgment from the judgeable R0 run | `crashed` | `INCONCLUSIVE` | R0 records a functional failure; R2 and R3 grant no credit. |
| PSI or CPU-throttling pressure without a failure-relevant event | Does not change verdict | Does not change verdict | Pauses the pressure-adjusted liveness clock; the absolute campaign budget still applies | Does not change verdict | Pressure alone neither blocks nor grants credit. |

Timeouts and hangs keep their existing incomplete outcomes. A failed R0 with
measured PSI or CPU throttling prints one advisory line. `command_finished`
progress records the resource window, and causal infrastructure evidence may
appear in deterministic claim detail; pressure telemetry never enters verdict
fields, command tails or canary descriptions. `execute_command()` applies the
R0 mapping by default for library callers. Import-break R3 also requires its
injected statement's matching receipt; see
[R3 import-break receipt attribution](#r3-import-break-receipt-attribution).
For R2 witness-prefix fallback and serial retry, see
[serial tail retries](#serial-tail-retries-for-native-r2-b179).

B105 admission verifies the gates cgroup and reserves 2 GiB of point-in-time
memory headroom. The five qualification lanes share a Run-Gate lock and a
Git-common-directory lock. Docker names do not decide admission, and no
host-wide quiet window is required. Observer sampling is lane-scoped: the
observer socket changes a nested lane only when that lane's resolved
environment declares it.

The full B105 R0–R3 Assay invocation has a 5-hour failure-only lane budget
after a separately bounded 60-minute R0/R1 preflight. B114 persists one
campaign deadline across preflight, resume and retry; a retry must not reset
the campaign clock.
The in-container driver command is wrapped with a 7h30m timeout; its clock
starts only after run-gate/container startup and stops before outer evidence
collection. Nyxloom applies a separate 8-hour outer failsafe. These outer
limits leave time for cleanup and do not replace the campaign deadline.
Expiry is incomplete, never a candidate
outcome or qualification pass. Candidate classification remains independent
of host load and scheduling. The gate records the exact source commit/tree,
runs `assay verify` on the result, and prints a success marker only after both
checks pass. Its report and captured gate log are retained with the source
revision.

The latest full-source attempt completed only 15 of 3,760 candidates before
it was stopped; an earlier attempt stopped after 38 completions. Neither
provides B105 qualification. B114's cold-witness and persisted-deadline work
is available, but B118's bounded pilot and go/no-go decision remain before
another full attempt: target completion within 6 hours, never exceed the
8-hour watchdog, and do not increase the approved RAM envelope. Until the
full verifier-accepted report exists, this separate lane has no qualification
claim and is not part of the ordinary R0 release gate.

The standalone `self-qualification-preflight` lane has a 75-minute run-gate
budget and a 90-minute Nyxloom timeout; the Assay lane remains capped at 60
minutes. The outer reserve covers admission, startup, and evidence collection.

The registered `self-qualification-preflight` lane runs the same R0 test
command and whole-source R1 coverage declaration without R2 or R3. The full
gate runs it first and verifies its report; if R0 or R1 fails, the controller
stops before launching the long mutation campaign. Operators can also invoke
the preflight directly while bringing coverage to its required floor. The
gate copies coverage.py's raw JSON arcs out of the disposable baseline
snapshot into `.assay/coverage-self-qualification-preflight-snapshots/`, so
each unvisited branch has a reviewable source/destination arc rather than only
a line-level summary. Each attempt gets a reserved directory that remains in
place across retries; its filename carries the captured source commit and tree.
A corrected commit gets a separate archive, and a repeated attempt cannot
replace evidence with different coverage data. Equivalence for one attempt
ignores only coverage.py's generated timestamp. The full mutation lane does
not export per-mutant coverage to this archive directory.

#### Provisional release qualification B169 B170

The provisional lane records R2 as owed; it is not a substitute for an R2 result,
and it is not a per-version waiver. CMRU runs Assay's `run-tests` step in its isolated release
transaction after preparing the dated `CHANGES.md` heading and before creating
the release tag. The step runs the ordinary self-hosted release gate, then
the `self-qualification-provisional` Run-Gate lane: full-source R0 and R1 (100% whole-
target line and branch coverage) plus the R3 canary, with R2 omitted. A
successful run records `.assay/mutation-postponed-assay.json` as `provisional`;
it never asserts an R2 pass, and the full `self-qualification` lane remains the
way to produce R2 evidence.
The marker's `cmru_release_gate_version_bound` boolean records whether the
protected CMRU transaction version was received and matched (`true`); `false`
means no transaction binding was applied.

The gate checks the first H2 release heading after `## [Unreleased]` because
the release tag does not exist when CMRU runs `run-tests`. It refuses a
malformed or unsupported first heading without searching historical sections,
and requires the heading to match CMRU's protected planned transaction version.
Any release is R0/R1 plus R3 and an independent review. R2 runs asynchronously
on the latest release. There is no per-version waiver window. Release tags are
not consulted. The full `self-qualification` lane remains the way to produce R2
evidence on demand.

The bare-host wrapper removes an old postponement marker before its own
dirty-tree and host-admission checks. Run-Gate can refuse admission before the
wrapper starts; that refusal leaves prior evidence in place. The JSON marker
alone does not establish a current result: consumers require successful
Run-Gate completion bound to the same source tree. This keeps prior evidence
available without presenting it as the result of a refused invocation.

The provisional lane has a 210-minute Run-Gate budget after the ordinary
self-hosted gate. Run-Gate's `resources.shared` lock serializes Assay lanes;
the release transaction does not hold a host-wide gate lock. Other projects'
gates may run concurrently, subject to the verified B105 cgroup and 2 GiB
launch reserve. `ASSAY_GATE_ALLOW_SHARED_HOST=1` is a compatibility no-op.

Coverage.py's default exclusions are too broad for this claim: they silently
remove Protocol method bodies and `TYPE_CHECKING` blocks from the denominator.
The self-qualification suite replaces those defaults with the explicit
`pragma: no cover` marker and executes every Protocol stub. Its reviewed map
records four annotation-only import blocks plus two narrow selector-cleanup
race branches in
`tests/fixtures/b105-coverage-exclusions.json`. The gate compares the raw
coverage report's complete `excluded_lines` map with that checked-in inventory
before preserving it. A new exclusion, a removed one, or a moved line fails
the gate until the map and its reason are reviewed together. The imports exist
only for static type checking and would introduce runtime import cycles; the
selector branches catch descriptors already removed by the OS or selector
during process cleanup. The 100% floor remains in force for all executable
source lines and branches.

```bash
cd assay
run-gate self-qualification
```

The invocation is failure-bounded, but the current B105 campaign is not yet
qualified: do not treat a timeout, partial report, or resumed partial attempt
as a pass. B110 must first make the complete R0–R3 run fit the measured budget.

The [consumer guide](CONSUMERS.md#assays-own-full-source-self-qualification-b105)
shows how to preserve the log and inspect the report. Decision A-462 records
why this separate lane supersedes A-133's former permanent R0-only limit while
leaving the ordinary release lane unchanged.

### Registered B110 pilot and survivor-screen lanes (B118 P7b)

The separately registered `b110-pilot` and `b110-screen` lanes measure native
R2 work without claiming qualification. Both use the B105 bare-host launcher
and its verified, detached `tester-unified` child so they retain the host
cgroup visibility required by selected native candidates.

The pilot initializes its two-hour campaign after exact-source wheel setup and
before planning or selection. Campaign initialization, planning, selection,
Assay execution, report checking, final source/deadline checks and completion
markers share a hard 90-minute per-invocation cap. Planning and selection are
also bounded by the remaining campaign deadline. Assay execution and evidence
checks use only the time left after setup and selection; a timeout allows at
most 30 seconds for process termination.
The persisted two-hour campaign remains the absolute bound across retries. The
selector binds the chosen subset to the current plan, commit, tree and source
bytes. The run uses one serial pilot job, cold witnesses, resume and the
pilot-specific state directory. Candidate cgroup-event windows share counters,
so they cannot overlap without making attribution ambiguous. The launcher keeps
the admitted `.assay` directory open and gives Assay proc-fd paths rooted at
that descriptor. Assay follows only the kernel-owned descriptor link, then
opens each child without following symlinks; this preserves the admitted
directory identity across
campaign setup and R2 execution. Exit 6 alone is not completion evidence: an
independent checker recomputes the selection and validates the source-bound
summary, per-candidate state, progress stream, resumed dispositions, two-hour
campaign deadline, 90-minute attempt window, wheel identity and resource-limit
evidence. The summary records the current sweep's `judge_sha256` captured in
memory; the checker requires the candidates progress event and every state
record to match it. The `/2` summary also carries the effective declared and
transformed R2 command, configuration digest, and coverage/R2 baselines. The
retained `.assay/r2-manifest-b110-pilot.txt` is part of the checked artifact
set; candidate collection facts and kill witnesses must match those baselines
and collected test nodes. The checker requires elapsed and phase measurements
in progress and compares CPU/RSS/phase/startup values with resumable state. It
writes a SHA-256 manifest over the validated files. The
host copies those bytes into
`.assay/b110-pilot-evidence/`, checks the exact inventory and content digests,
and atomically publishes that directory as the retained evidence snapshot.
Files and directories in the snapshot are made read-only. A separate
`.assay/b110-pilot-evidence.receipt.json` binds the source, manifest and
snapshot-index digests. After validating a successful run-gate transcript, the
host writes `.assay/b110-pilot-evidence.attestation.json`, binding the snapshot
digest to the transcript run ID and content digest. This durable success
binding remains usable after run-gate replaces a same-commit pass history entry
with a later completed failure. A pending receipt is written before the
snapshot is published and removed only after the snapshot and final receipt
verify. If the process stops in between, the next attempt moves the pending
marker, snapshot, receipt, attestation and any staging directory under
`.assay/b110-pilot-evidence-incomplete/`; none of that material enters the
validated archive. After writing all completion markers, the host reopens the
published snapshot, rechecks its contents and identities, and checks both
deadlines again. Marker text, including the gate-completion line, is
provisional; a post-marker expiry or changed snapshot returns a failed gate,
and the registered command's exit status remains the pass signal. The original
files remain resume state and are not authoritative evidence after
publication. On retry, a persisted success attestation is checked against the
owner-only run-gate transcript outside the judged worktree. This lets the host
recover the successful transcript even after a later same-commit failure
replaces run-gate's latest-history entry. A retry checks and archives prior
evidence before source-cleanliness and later host-admission checks, so those
refusals cannot replace the pass before the host secures its transcript
binding. Any earlier host refusal exits 3, which the lane maps to
`ERROR`/history-ineligible; an eligible pass therefore remains available for
retry. Once prior evidence is archived or quarantined, later refusals can be
recorded without losing that evidence. Before that sidecar exists, the host opens and validates one bounded
snapshot of `.run-gate/history.json`, then searches its `b110-pilot` records
for an eligible successful lane record for the same commit and worktree. A
well-formed ineligible latest record with `commit: null` is ignored as a
candidate while earlier eligible history remains usable. It does not reopen
the mutable store through the
`run-gate history` verb: the transcript lookup uses exactly the bytes that
passed preflight. The host compares the receipt's snapshot digest with the
owner-only transcript. The transcript must contain both the provisional
snapshot digest and a host-generated digest marker emitted only after the
final snapshot check. After this check, the host saves the durable attestation
before attempting to archive the snapshot. It stages the snapshot, receipt,
attestation and a read-only copy of the exact verified transcript together
under `.assay/b110-pilot-evidence-incomplete/`. The version-2 attestation names
that copy as `b110-pilot-run-gate.log` and binds its content digest. The host
checks the staged copy immediately before publishing the set into
`.assay/b110-pilot-evidence-archive/<entry>/` with one atomic no-replace
directory rename. If a failed post-publication check cannot use the incomplete
area, the unverified bundle moves under the private
`.assay/b110-pilot-evidence-unverified/` fallback or a private
collision-resistant sibling. This
makes the archive independent of later changes to the external log path while
keeping the transcript and attestation visible together. If the history store
or transcript cannot be read or validated before the attestation exists, the
host leaves the live evidence untouched and returns exit 3. An explicit
absence of a successful transcript,
a valid successful transcript that proves a different digest, an invalid
receipt, or an interrupted publication is preserved in the incomplete
directory before a fresh attempt. If that path is unavailable or unsafe, prior
evidence quarantine and archive withdrawal use the private unverified-evidence
fallback or a private collision-resistant sibling; the quarantine marker names
the selected destination. The host bounds history output, transcript reads,
snapshot hashing and copying. The transcript protects this comparison from the nested
tester container, which cannot rewrite the host's external evidence directory;
it is not a cryptographic signature against a host user with access to that
directory. Quarantine checks the moved device and inode for files and
symlinks as well as directories; a replacement race fails closed. The outer
attempt log is retained as diagnostics and is not in the evidence manifest.
Survivors and
other non-passing outcomes remain measurement results. A campaign refusal,
timeout failsafe, resource-limit event or incomplete exit cannot be certified
by the wrapper. The run-gate 2h20m outer bound
includes a planned build/venv allowance of at most 10 minutes, pending
measurement by the registered gate, plus the campaign and timeout cleanup
margins.

The survivor screen plans the full current inventory, removes any prior
verdict before planning, then runs with cold witnesses and resume state. The
Assay lane's 5h budget is its effective work limit; its 7h10m timeout is a
failure-only failsafe, followed by a 7h15m container wait and 7h30m run-gate
command timeout under the 8h run-gate budget. It has no campaign deadline: a
retry resumes its same-tree state, while a new commit has a distinct state
identity. Run stdout and stderr are retained in
`.assay/b110-screen-run.log`; the driver calls `assay verify` and the
independent `b110_screen_report_check.py`, which also requires the verdict's
exit code to match the actual `assay run` status. The checker requires R0 and
R1 PASS, a native R2 payload with candidate IDs matching the full ordered plan,
no R2 `LANE_TIMEOUT`, and an R2 status of `PASS` or `FAIL`. An R2 `ERROR`,
`BUDGET_EXCEEDED` or `INCONCLUSIVE` status cannot complete the screen. A
complete screen may contain survivors and may therefore retain a nonzero Assay
run exit; the outer gate records completion of the measurement, not an R2 pass.
The screen checker applies `verify_document` to the same bounded report object
it uses for the lane, exit-status and plan checks, and requires all six
terminal outcome buckets to cover the current plan exactly once. This binds
the report's structural validity and its full candidate accounting to one
snapshot of the file.
The screen is not B105 evidence except through B119's import path, whose use
for pre-deadline records awaits the operator's D7 decision. See the [registered consumer commands and
artifacts](CONSUMERS.md#registered-pilot-and-survivor-screen-gates).

Loop guards (B113, A-466). Time never classifies a candidate (A-464), so a
mutant that spins must fail by itself: a CPU-spinning candidate keeps the
liveness monitor's `cpu_growing` true and would otherwise burn its whole
per-candidate budget. Scanner cursors therefore advance through
`errors.require_advance`, one shared comparison that one test kills, and a
stalled or rewound cursor raises `AssertionError`, an ordinary test failure and
so an ordinary kill. The `git.py` pipe-drain loop's exit test deliberately has
no mutable comparison (the overflow exit is a separate `if overflowed:` after
the `for`), so no mutant of that exit test can make the drain block forever. The wait loop after it keeps its mutable test; the drain test refuses a wait on the overflowing child before its group is killed, so those mutants fail at once instead of idling into `hung`. The per-component
`test_*_scanner_progress_guards.py` files also kill their own target mutants
textually under R2 (the anchor stops matching), so those kills are not evidence
that the guards work; their effect shows in the other scanner tests failing
fast instead of spinning. The historical real-clock liveness tests a watchdog
would have protected no longer exist (CD3).

**Zero runtime dependencies** (stdlib only: `tomllib`, `json`,
`xml.etree.ElementTree`, `ast`, `re`, `subprocess`, `pathlib`, `argparse`) makes
that scratch-venv test trivially offline. assay consumes coverage.py's *output*
and never imports it; likewise pytest.

## 10. Fixture projects, and the Go toolchain constraint

Fixtures are hello-world projects carried in assay's own test data, each with an
expected verdict artifact covering all six outcomes and every `reason_code`.

- **Committed static data:** real source files plus **pre-generated** coverage
  artifacts (coverage.py JSON, cobertura XML, `go test -coverprofile` output,
  and — B036 — two real `vitest run --coverage` documents, one per provider,
  produced outside this repository from the committed `tests/fixtures/coverage/
  probe-js` project; assay's suite needs no Node toolchain for the same reason
  it needs no Go one).
  Parsing a profile and injecting a canary into Go source are pure text
  operations, so **assay's suite does not invoke Go**. The standard vbpub
  `tester-unified` image now includes Go for downstream Go consumers; the
  missing-tool preflight test explicitly simulates an environment without it.
- **Runtime-materialised git fixtures:** dirty-tree, base-is-HEAD and
  merge-commit cases are `git init`'d into `tmp_path` at test time. Committing a
  git repo inside a git repo is the alternative, and it is worse.
- A documented regeneration script for a host that *does* have Go, so profiles
  are reproducible rather than mystery bytes.
- **A disposable copy of real srdm is the abstraction proof (A-159).** Tiny
  modules keep parser failures legible; P26–P28 additionally run the installed
  product over selected changes in `shared-ramdisk-depot-manager` and compare
  R1 with its independent `tools/covergate`. This validates a real module,
  repository nesting and package topology without migrating or editing srdm.

**Go stays out of the interactive cockpit.** The cockpit remains without a Go
toolchain, so its local result cannot stand in for the isolated gate or drift
from the build image. The standard vbpub `tester-unified` image now includes a
pinned Go toolchain for consumers with Go R1 lanes. Assay's ordinary suite
still does not invoke Go, and its missing-tool test simulates the absent-Go
case explicitly. srdm's `gate/Dockerfile` `unit` target (generic:
`golang:1.25`, run-uid identity, prewarmed std cache, `GOTOOLCHAIN=local`,
caches outside the bind mount) remains the basis for its purpose-built
`vbpub/tester-unified-go`; srdm's `e2e` target (systemd-in-Docker, privileged —
genuinely srdm-specific) layers on top of it; and a `tools/go` wrapper gives
local ergonomics against that image's *pinned* version.

## 11. Where language-specificity actually lives

The core is language-free. Everything language-bound is confined to leaves, and
the split runs along **two independent axes** — which is why parsing does not
live in the adapter.

**Format and language are not the same axis.** TypeScript emits lcov *or*
cobertura *or* Istanbul JSON. lcov is emitted by C, C++, Rust, PHP and
TypeScript. Python emits coverage.py JSON *or* lcov *or* cobertura. Binding a
parser to an adapter copies the lcov parser into every adapter that can emit
lcov — the four-copies divergence, one layer down. So: **a parser registry keyed
by format, and a `LanguageAdapter` keyed by language.**

B036 is that claim landing twice over. `coverage-istanbul-json` — istanbul's
own `coverage-final.json`, emitted natively by nyc/istanbul, by Jest, and by
BOTH of Vitest's coverage providers — was added as a fifth FORMAT with no
language attached, and the `javascript` adapter was added as a fourth LANGUAGE
covering `.js`/`.jsx`/`.ts`/`.tsx` with no format attached. Neither change
touched the other's module, the protocol, the core, or the registry.

The registry's output type carries one distinction the current copies lack:

```
FileCoverage(executed, missing, excluded: frozenset[int] | None,
             branches: BranchCoverage | None)
```

`None` ≠ empty set. coverage.py has `excluded_lines`; a Go cover profile has no
such concept. Without the distinction, a Go lane reports *"0 changed lines
excluded by pragma — verified"* when the format simply cannot say. That is the
NO-MEASUREMENT discipline one level down, and it falls out for free.

**`branches` (wave-1, A-257) keeps exactly the same discipline one field
over.** `BranchCoverage(by_line: Mapping[int, tuple[int, int]])` — source line
to `(covered_arcs, total_arcs)` — is `None` when the format cannot express
branch arcs at all (a Go cover profile: statement counts, no arcs, ever;
`go-cover`'s parser sets it unconditionally and a test asserts that as a
*measured* property of the format, not an omission that later looks like an
oversight, A-O16). `coverage-istanbul-json` is the case that made this a THREE-way distinction
rather than a two-way one (A-344): the format HAS a `branchMap`, but its real
producers disagree about what that map means — on one source file
`@vitest/coverage-istanbul` reports 6 arcs across 3 typed branch nodes while
`@vitest/coverage-v8` reports 4 single-location "branches" that are really
v8's own executed/unexecuted ranges. Through schema v8 a lane declared the
format and never the producer, so this format reported `None`
unconditionally: a number whose meaning depends on an undeclared fact is the
`declared_unverified`-class lie.

**Since v9 the producer IS declared (B045), and the parser takes it.** For a
producer in `vocabulary.ARC_BEARING_COVERAGE_PRODUCERS` — today exactly
`istanbul` — the arcs are read; for every other producer, and for an
undeclared one, `branches` stays `None`. The parameter is on all five
parsers' `parse(text, *, producer)` signature, keyword-only with no default,
so a caller that forgets it gets a `TypeError` rather than a silently
arc-less profile. This does NOT make the capability sniffable: the producer
is a *declaration*, checked against the artifact only in the fail-closed
direction — a v8-range document declared as `istanbul` is REFUSED
(`ERROR`/`UNREADABLE_ARTIFACT`) on its first `"branch"`-typed entry rather
than being read as something it is not.

Alongside the arcs, `branches` is a `BranchCoverage` with an EMPTY `by_line` for a real
branch-tracking artifact's file that happens to have no branches — the exact
trap `lcov` proves is real: `coverage.py` emits `BRF`/`BRH` for one file and
nothing at all for a branch-free sibling in the SAME artifact, so capability
is decided once for the whole artifact, never per file (a per-file rule would
call that single, correct artifact "mixed" and refuse it).

**An artifact's branch DETAIL is authoritative over its capability METADATA
(A-265), and disagreement is a refusal, never a silent resolution either
way.** The obvious alternative — "trust the metadata" — has a false-PASS hole:
an artifact whose `meta.branch_coverage` is absent or `false` but whose arc
arrays are genuinely present would read as `"unavailable"`, silently
discarding real branch evidence, and a lane with `require_branch = false`
would then report a line-only PASS over an artifact that had measured
branches all along — making A-258's "judged whenever reported" false in
exactly the case metadata is wrong. **Arc identities are validated for
uniqueness and executed/missing disjointness BEFORE aggregation into per-line
`(covered, total)` counts**, because aggregation throws the identities away:
a tampered artifact that simply repeats one covered arc inflates the
numerator, and once the (also tampered) stated totals are bumped to match, no
per-line check downstream can tell — the same reasoning `FileCoverage`
already applies to its three independent executed/missing/excluded arrays as
adversarial input (above).

Adapter surface (pure where it can be — nyxloom's `inject_*` currently writes
the file; in assay they return text, so adapters are testable with no
filesystem):

```
name, source_globs, excluded_dir_names, requires_span_attribution, external_tools
is_test_path(rel)                      has_executable_code(rel, text)
normalize_coverage_key(key)            normalize_coverage_text(text)
statement_spans(text) -> spans | None
inject_import_break(text)              inject_uncovered_line(text)
generate_mutation_sites(text, lines, operators, limit) -> sites | UNSUPPORTED
```

Five adapters implement it today, and each reaches only the rigor levels this
build actually wires it to (§7 — an adapter existing is not a capability):

| `judge.language` | reached here | notes |
|---|---|---|
| `python` | R1, R2, R3 | the reference adapter; `requires_span_attribution = True` (coverage.py's multi-line-statement gap, recovered by a real AST walk) |
| `sql` | R2 only | a stdlib lexer over DDL; no coverage tool exists for it, so no R1, and A-192 forbids R3 without R1 |
| `javascript` | R1, R2 by ingestion (B046), R3 canary (B087) | `.js`/`.jsx`/`.ts`/`.tsx` under one name (A-340). The lane runs Stryker and Assay judges its report; native `generate_mutation_sites` remains `UNSUPPORTED`. The existing import-break and uncovered-line injectors use the shared isolated R3 runner and have local real-Vitest oracles; import-break expects a clean `COMMAND_FAILED`, while uncovered-line expects `UNCOVERED_LINES`. Both dstdns canaries were qualified under Assay 9.0.0/schema v15, with retained verdicts and verifier transcripts for that release |
| `go` | R1 only (A-394) | requires the real Go toolchain for source-derived statement positions (A-217); R2 and R3 have no producer path and are not registered |
| `rust` | R1 (B243), R2 by ingestion (B245) | changed-line LCOV judgment; the adapter normalizes stable cargo-llvm-cov's marker-only zero branch totals before the shared parser. R2 is only the ingested `cargo-mutants-outcomes` report (mutation format and R0 result-report format; the lane runs cargo-mutants with `--test-tool nextest` and the `{assay.changed_diff}` argv placeholder), with no native `generate_mutation_sites`; hostobs has a hand-run consumer lane, but no release gate runs it. R3 is not registered |

### R3 import-break receipt attribution

A nonzero exit with `COMMAND_FAILED` alone does not prove that the transformed
statement ran: a static checker or an unrelated import can fail before the
target is evaluated. For `import-break`, only the transformed command receives
`ASSAY_CANARY_RECEIPT`; the injected statement writes its per-attempt nonce
before raising. Assay reads at most 65 bytes, compares the exact nonce, and
removes the private receipt directory in `finally`. The isolated runner keeps
that directory outside the snapshot; the legacy Python entry point uses the
system temporary directory instead of placing it beside the caller's repo.
Stdout and stderr are never part of attribution.

The control attempt retains its raw judgeable result: `PASS` or `FAIL`. A clean
control `FAIL` is still recorded as `FAIL`, while the overall canary attempt is
`INCONCLUSIVE` because its baseline is not known-good.

The injected statements stay compact for the source formats they enter.
Python uses one physical line and inserts after a PEP 263 encoding cookie, so a
cookie on line one or two keeps its recognized position and tracebacks gain one
line. JavaScript/TypeScript uses a one-line IIFE preceded by `// @ts-ignore`,
so missing Node ambient types do not make a TypeScript checker reject the
transform before tests execute. A lane that runs lint or type-check before the
test process should use `uncovered-line` when R1 is declared; without receipt
execution, `import-break` is honestly `INCONCLUSIVE`.

**B087 registers both adapter transforms through the shared isolated canary
runner.** `import-break` appends a top-level throw, which module evaluation
reaches when tests import the target; a clean `COMMAND_FAILED` is its expected
result. `uncovered-line` appends a leading-semicolon wrapper call that returns
an anonymous function without calling it; the wrapper has no target-global
reads or generated module binding, and the function body's lines remain
uncovered. The runner checks `UNCOVERED_LINES` for that mechanism after a
passing control. The live R3 oracles cover ESM and CommonJS; a separate Vitest
fixture replay confirms the body lines remain missing under both Istanbul
and V8 artifacts. Both dstdns canaries were qualified under Assay 9.0.0/schema
v15; their retained verdicts and verifier transcripts document that release.
The report at
`nyxloom-trove/reports/B087-js-r3-qualification.md` records their scope and
evidence. That consumer evidence is distinct from the integrated Assay release
gate. No verdict or schema rule changed.

**`javascript` needs no span attribution, and that too was measured rather
than assumed (A-342).** Istanbul's `statementMap` carries each statement's own
`[start.line, end.line]` EXTENT, so the parser expands a multi-line statement
across its own lines — innermost extent wins, ties resolve by max count —
recovering exactly the interior lines rule 3b exists to recover, from the
artifact rather than from a re-parse. Python needs an AST walk for the same
recovery only because `coverage.py`'s artifact does not carry extents. The
rule is load-bearing and not a refinement: in real
`@vitest/coverage-istanbul` output an `if` statement's extent has count 1
while its own never-taken `return` inside it has count 0, so a go-cover-style
"executed wins" merge would report a provably-unexecuted line as covered.

This does **not** mean every line is classified, and A-342's original wording
saying so was corrected by its own round-1 review: a line no statement extent
covers at all, with no supported default-argument node — a plain function
signature or function-level closing brace under the babel instrumenter, a
comment under any of them — stays unclassified and takes rule 4. Measured:
23 such non-comment lines in the original committed istanbul fixture,
against 29 statement start lines and 54 lines classified after expansion.

### Shared records and guard predicates (B129)

The full-source mutation campaign pays for every repeated judge rule once per
copy, so B129 collapses the repeats that are safe to share. `assay.records`
holds the two record decorators (`record`, frozen and keyword-only;
`positional_record`), so the frozen/`kw_only` flags exist once instead of at
every dataclass. `assay.guards` holds the pure predicates that had been
spelled out inline (strict int, finite/positive/at-least numbers, the
lowercase sha256 hex test, the aware-datetime test). Both are core leaf
modules with stdlib imports only, so adapters and parsers may use them; each
has its own boundary-value test file (`tests/core/test_guards.py` kills every
helper mutant alone). Producer-side helpers in `verdict.py`
(`claim_for`, `claim_carries`, `_require_policy_iff_attempted`) and same-side
clusters in git, isolation, liveness_resources, verdict, runner, mutation,
cli, evaluate and coverage were factored the same way. A helper never raises
where the inline code did not and never reorders evaluation; the
characterization tests in `tests/core/test_w10_characterization_*.py` pin the
accept/refuse verdict and the exact message of every rewritten site.

**The verify boundary stays raw (A-182).** `assay.verify` re-derives every rule
independently of the producer, so it imports nothing from `guards` or
`records`, and it does not use the producer-only verdict helpers;
`candidate_identity.py`, which `verify` imports, stays dependency-free.
`tests/core/test_trust_boundary.py` pins the exact set of names `verify.py`
imports, the defining module of every name bound in `vars(assay.verify)`
(which catches a re-export through `verdict`), that the leaves import no
`assay` module, and that no other module imports a `_`-prefixed name from
`verify`. Cross-boundary twins (canary/verify, mutation_witness/verify, the
two `_check_judgment_matches_claims`) stay written out on both sides.

**Records are checked by object, not spelling.** `tests/core/test_dataclass_contract.py`
resolves each class decorator to `dataclasses.dataclass`, `record` or
`positional_record` and compares it with `tests/fixtures/dataclass-contract.json`;
every `src/assay` dataclass is at module level with exactly one of the two
decorators, and the `__dataclass_transform__` values are pinned. The fixture
is regenerated with `cd assay && PYTHONPATH=src:tests python
tests/core/test_dataclass_contract.py > tests/fixtures/dataclass-contract.json`,
committed with the source change; a diff in it is a reviewed contract change,
not a routine update.

**Measured effect (`nyxloom-trove/reports/wave-a/W10-dry-LOG.md`, R11 scripts).**
Mutation candidates in `src/assay` went from 3733 to 3367 (bool-const-flip
493 to 339, boolop-swap 973 to 835, compare-swap 2128 to 2053, falsy-swap 139
to 140), and the T1 removable union from 385 to 82. The two new modules add 28
candidates (guards 22, records 6), which the two lanes' `targets` now list.

### Default-argument signature lines (B080, A-456)

For an arc-bearing producer, a `default-arg` node on a statement-less line
supplies additional classification evidence **only when an arm of that same
branch is attributed to the node's physical line** (operator ruling A-459).
Attribution uses the existing per-arm location/fallback rule; an arc from
another branch does not qualify it. The parser maps a qualifying `loc.start`
to the unique function satisfying `fnMap.decl.start <= node < fnMap.loc.start`,
comparing `(line, column)` positions. The body starts at `loc.start`; matching
inside the body misses the parameters, and line-only matching is ambiguous
for three of the six measured consumer sites. The exact function's `f[id]`
classifies the node line: positive is executed, zero is missing. Statements
retain priority; multiple nodes on one otherwise unclassified line combine
by maximum function count. `fnMap` and `f` stay unread when no such node needs
classification, including when the node has no matching arm. Missing,
malformed, or ambiguous required metadata refuses
`ERROR/UNREADABLE_ARTIFACT`.

The default's `b[id]` count measures how often the default applied. A function
called with an explicit value has an executed signature and an uncovered
default branch, so that count cannot substitute for `f[id]`. The arcs are
preserved. Merely relaxing the model invariant was rejected because the
evaluator only tallies arcs on classified lines. B′ (drop only zero-count
defaults) and D (drop every statement-less default) lose measurable branch
coverage and were rejected. B054's braceless-`if` isolation remains unchanged,
including zero-count branches; the independent missing-line/nonzero-arc
invariant still holds. The evaluator and model need no changes.

**Known gap and rejected broader alternative (A-459).** If the node starts on
line 34 but its default expression's arm starts on line 35, no matching arc
exists and line 34 stays unclassified. Existing arc aggregation and B054
disposition remain unchanged. In the hostile regression, line 35 also has a
statement (a return inside an immediately invoked arrow used as the default),
so a diff touching only 34 already passed at 0/0. The broader A-456 rule
classifies 34 from function calls even without a matching arc, changing that
PASS to 1/1. It can measure additional multiline default signatures, but changes
previously-PASS numbers. The operator chose the narrower rule on 2026-09-24
to retain compatibility. This is a documented classification gap; no branch
count is invented or moved onto the signature line.

The measured consumer artifact gains six executable lines: ChartCard 54→55,
DataTable 105→108, StatCard 1→2, StatTile 37→38. A changed-lines lane judging
one of these files previously refused, even when its edited lines lay away
from the default; an out-of-diff file contributes no lines or arcs to that
lane's number. Thus previously-PASS numbers do not change. Previously-refused
whole-target lanes can now judge these lines and their preserved arcs. The
ChartCard coordinates and counts are retained in the committed
`coverage-istanbul-json.default-arg-signature.json` fixture.

**Format is one axis; PRODUCER TRUSTWORTHINESS turns out to be a third one
(A-346).** Two producers of `coverage-istanbul-json` disagree not only about
what `branchMap` means (above) but about whether a line ran at all:
`@vitest/coverage-v8` reports never-executed lines as executed after any
conditional expression, measured on two major versions, while
`@vitest/coverage-istanbul` is correct on every case measured. Nothing in the
document distinguishes a true execution count from a false one, so this is not
guardable in a parser and deliberately is not guarded — sniffing the producer
from the artifact's shape is the §5 declaration-versus-sniffing collapse. It
is handled where an undeclarable fact has to be handled: in the documentation
that tells a consumer which producer to run, with committed witness artifacts
and a test that fails if the defect is ever fixed. B040.

### Go statement positions come from the SOURCE, never from the profile (A-217/A-239/A-397)

Every other adapter in this project is pure text processing. The Go one shells
out, and that asymmetry is worth the paragraph it costs, because it is the one
place where "confine language-specificity to a leaf" stopped being enough.

**The problem is an impossibility proof, not a rough edge.** A `go test
-coverprofile` record is `<path>:<startLine>.<startCol>,<endLine>.<endCol>
<numStmts> <count>` — a positional EXTENT plus a statement CARDINALITY, and
never the statements' own positions. The shipped parser expanded that extent
with `range(start, end + 1)`, which reports function signatures, closing
braces, `case` labels and continuation lines as executable code. That is not
merely imprecise: two gofmt-clean files (`carve-assets/P27/witness/collision-colA.go`
and `collision-colB.go`) compile under the pinned toolchain and emit a
byte-identical profile while their statements begin on different lines —
`{4,6}` versus `{4,5}`. A rule reading only the profile is a function of the
profile; identical input forces identical output; the two correct answers
differ; so **every profile-only rule is wrong on at least one of them.**

**Three options were considered; the operator ruled option 2.** (1) A better
line-range heuristic — excluded by the proof above, and its cost is not
confined to the permissive direction: a brace-only diff inside an untested
function reports 0/1 and FAILs at `fail_under = 100.0` where statement truth
is 0/0. (2) A source-side oracle. (3) A column-granular verdict field — a
schema migration owned elsewhere, and forbidden here. Full reasoning: A-217.

**Why the oracle is a Go subprocess and not a Python parser.** The algorithm
that PRODUCES those blocks is `cmd/cover`'s own instrumenter, and A-217's
implementation note is "adapt, do not invent". Assay ships that segmentation
verbatim (`assay/helpers/go/stmtpos/`, stdlib-only, no `require` lines, run
under `GOPROXY=off`) and runs it with the real toolchain. The rejected
alternative — a hand-written Python approximation of Go's grammar — is not
comparable to P08's hand-written Go lexer, and the difference is the direction
of failure: `has_executable_code` may be conservative, so a wrong answer there
is a false FAIL that fails closed, whereas a wrong statement position is a
wrong published verdict with no fail-closed direction at all.

**Why a NEW protocol hook, not `statement_spans`.** `statement_spans` is
called ONLY for lines that fell into no coverage bucket (A-097/A-101, frozen).
It gates in the wrong direction — it RESCUES lines nothing claimed, whereas Go
needs to DEMOTE lines a block claimed wrongly — and its type is line-only,
while the entire reason this hook exists is that `28.22,29.2` and `29.2,31.3`
are two different blocks a line-only key would fuse. So `statement_blocks` is
a fourth deliberate extension, added by the package that proved the need
(A-084), with `requires_statement_attribution` as its gate (A-397).

**Why the join is on the whole extent, never positional containment.**
`cmd/cover` ends a block at the START position of its own last statement, so
consecutive blocks genuinely SHARE a position. A statement beginning at a
shared position belongs to the first block only: a closed interval matches
both, a half-open one matches neither. The structure is not recoverable from
positions, so the oracle reports each block's own statement list and the join
is on the block (A-391).

**Why a disagreement refuses instead of guessing.** The instrumenter is
deterministic, so re-running it over the same source must reproduce the same
extents. Every disagreement therefore means something real — a profile from a
different revision than the source, a file edited between the run and the
judgment, a different toolchain — and attributing anyway would publish a
verdict about lines that are not the lines that ran. DERIVE / READ / **FAIL**,
at its third branch. (It also turned the toolchain delta between the frozen
witnesses and this wave's probe from an assumption into a measurement: all
eight profiles joined exactly, which they could not have done had the
instrumenter changed.)

**Why the correction is a GUARD, not a step someone remembers.** An
uncorrected block profile parses cleanly, produces well-formed line sets and
yields a plausible percentage — it is simply about the wrong lines. That is
the **masked default** in its purest form: rendered harmless by every context
that runs the correction, and therefore invisible to testing, surfacing only
on the path that skips it. So `CoverageProfile.statement_attributed` has
exactly one producer (the join itself), and `evaluate_coverage`/
`evaluate_targets` refuse when an adapter requires attribution and the profile
reports it never happened (A-392). Two alternatives were rejected: emitting
EMPTY line sets until corrected fails loudly but with the wrong sentence,
reporting `NO_MEASUREMENT` over a complete artifact — "absence for emptiness",
a false certification rather than a missing one; and relying on the runner's
call order is not a check at all.

**A guard with a way around it is not a guard (A-406).** The paragraph above
was true and the guard was still bypassable, because the runner had one branch
that set `statement_attributed = True` without any oracle: "this profile
carries no block extents at all, so it is already statement truth, vacuously".
That reads as harmless until you notice `judge.language` and
`judge.coverage.format` are independent by design. A Go lane may declare
`format = "lcov"`, and lcov CONVERTED from a Go coverprofile carries exactly
the naive block expansion this whole section exists to refuse — signatures,
closing braces and `case` labels as executable lines — and arrives with no
blocks, so the vacuous branch marked it attributed and the guard passed it.
No oracle ran and no `helpers` entry was written; nothing said so.

The branch is deleted. A language judged from block extents is now refused at
CONFIG LOAD if its declared format carries none — `ERROR`/`BAD_LANE_CONFIG`,
naming the language, the format and `go-cover` with its producers — so the
lane never runs; and the runner keeps a second, independent refusal for a
library caller that hand-builds a `Lane`. The case the deleted branch sounded
like it was protecting, an EMPTY profile, was never its case at all: that
terminates one step earlier at `check_empty_coverage`, `NO_MEASUREMENT`/
`EMPTY_COVERAGE`, and is now pinned by a test that also asserts no `helpers`
entry and not a PASS. The general lesson is the one this project keeps
relearning: a branch whose comment explains why it is safe deserves the same
scrutiny as one that has no comment, because the explanation is where the
unexamined assumption lives.

**What it does NOT fix, recorded rather than glossed.** An uncovered statement
sharing a physical LINE with a covered one is still promoted to `executed` —
`lit.go`'s `f := func() int { return 7 }` carries two counted statements that
both genuinely begin on line 4, and the line did run. That is line
granularity's own limit, which coverage.py shares; removing it needs a
column-granular wire field. Asserted as unfixed by a test, so a future change
that does fix it goes red rather than quietly contradicting this paragraph
(A-393, backlog B055).

**A guessed fact about `cmd/cover` that `cmd/cover` disproved, and what the
correction cost (A-405).** The parser and both block types asserted that "a
1-based source position is never below 1" about all four coordinates of a
cover record. That is true of the LINE and false of the COLUMN. `go/token`
gives a position remapped by a `//line file:line` directive that names no
column `Column == 0` by design, and `cmd/cover` says so itself, in the comment
that introduces the `dedup` helper (go1.25.14, `cover.go:1055-1060`):
"positions can repeat when there is a line directive that does not specify
column information … See issues #27530 and #30746. Tests are
TestHtmlUnformatted and TestLineDup." So the toolchain both documents the case
and names the corpus that exercises it — and assay refused that corpus's real
profile with "column number 0 in '100.0' is not positive". This is the exact
class of defect §5's *cite a source for every convention* exists to prevent,
found in the wave built to remove it, by an adversarial reviewer who ran the
toolchain instead of reading the code.

The invariant is now stated truly, with the citation, at all three sites. The
interesting half is what to DO with such a file, because relaxing the bound
alone would have been worse than the refusal it replaced. A `//line`-remapped
file's records name the DIRECTIVE's line numbers: Go's own `TestLineDup`
fixture is 24 lines long and its profile reports lines 100 to 105. `git diff`
names physical lines. So a permissive parser plus an unchanged evaluator gives
a file that measures 0 executable of 0 changed and disappears into a clean
percentage — the laundering gate this section's own guard exists to close, and
the north star's "0/0 is never 100%".

The disposition is the north star's other rule, applied literally: *pre-existing
code outside the diff is invisible to the verdict by construction, because it
is not what is under review.* A remapped file is flagged per FILE (any record
with a zero column flags it; within such a file physical and virtual positions
are indistinguishable, so the conservative direction is the only honest one).
If the lane does not judge it — no changed line inside `source_roots`, not a
declared target — it is IGNORED: its records contribute nothing and the lane
proceeds, which is what stops one goyacc-generated file from taking down R1
for a whole project. If the lane DOES judge it, the lane refuses
`ERROR`/`BAD_LANE_CONFIG`, naming `//line` as the cause, the file, and the
remedy. `BAD_LANE_CONFIG` rather than `UNREADABLE_ARTIFACT` because nothing is
wrong with the artifact — it is byte-for-byte what `go test` wrote — and
blaming it would send a consumer to re-run tests over a lane-configuration
fault, the same misdirection `go_modfile._refuse` was written to avoid.

**The oracle is STAGED out of the artifact, and that is a consequence of how
assay is installed rather than a convenience (A-403).** `go run .` takes a
working DIRECTORY, so the first design resolved the helper's location from
`__file__` and reasoned that "a wheel install always materialises package data
as real files". True — and the shipped **zipapp** is not a wheel install. Its
package data are zip members, `is_file()` answers False, and the adapter
refused with "assay's Go statement-position oracle is missing from the
installation" for an oracle the archive contained all along. That is the
install path that matters most: a Go gate image built on `golang:1.25` has an
interpreter but no pip and no ensurepip, so the zipapp is the ONLY way assay
gets in (A-402), which makes the shape that could not run the oracle the shape
every Go consumer runs. The files are now read through `importlib.resources`
— the same call `verdict.schema_text` already used for the shipped JSON Schema
— and written into a `TemporaryDirectory` for the duration of the call, on ONE
path for every installation shape. The single path is the load-bearing half:
a branch taken only inside a zipapp would never be exercised by the registered
gate, which installs a wheel, so the consumer's own path would be proven by
nothing but an opt-in qualification run.

**Which toolchain judged a verdict is recorded, and the ROLE is the runner's
to name (B047 item 5, A-397).** A Go lane's verdict carries a `helpers[]`
entry — `role: "statement-positions"`, `tool: "go"`, the resolved path, and an
`identity` the toolchain reported about ITSELF from inside the program it
compiled. The adapter layer returns a `HelperInvocation` carrying no role at
all: `statement_blocks` is the only protocol method that produces one, so
which of `HELPER_ROLES` it belongs to is a fact of the CALL SITE. An adapter
that could name its own role could claim `mutation-sites` from a coverage
hook, and the schema's correspondence rule would then demand an R2 payload for
work that produced an R1 one — a refusal naming the wrong thing. That
correspondence rule (`verdict.supported_helper_roles`) has exactly one
definition, read both by `Verdict`'s own validation and by the runner, for the
reason A-385/A-367 give about coverage keys: two copies can disagree, and the
disagreement's shape here is a verdict the producer built and the schema then
refuses with an uncaught `ValueError`.

### A Go lane's module path is DERIVED from its `go.mod`, never declared (A-404)

§5's defaults doctrine names four copies' worth of anti-pattern #1, and one of
the four is `covergate`'s own `-source internal -module srdm`: *a literal
standing in for a fact that lives authoritatively in the project's layout … A
library cannot ship any of them; it must read them.* When the Go adapter
became reachable through the CLI, that flag came back wearing a new name.

The mechanics force the question. A Go cover profile keys every record by the
package's IMPORT path — `<module path>/<dir>/<file>.go` — while `git diff`
names the same file relative to the repository top. Something must supply the
module path, and no fixture layout dodges it: an import path is the module
path plus the directory, so the key equals the repo-relative path only for an
empty module path, which `go.mod` forbids. **Every** real Go module hits this,
and the failure is not loud: an unstripped key resolves to a file that does
not exist, under no source root, so the lane measures nothing and — but for
the oracle's own file-existence check — would have measured 0/0 and PASSED.
That is the laundering gate §5 opens with, arrived at from the other side.

Three shapes were on the table and the difference between them is doctrine,
not taste. A **declared lane key** (`judge.module_path`) had the most recent
precedent — A-328 added `judge.base_source` as an optional key with no
lane-schema bump — and is the one rejected: A-007's selection rule asks *whose
fact is this*, and answers by observing that the coverage FORMAT is a fact of
the lane's own argv (so it is declared, and sniffed as a cross-check) while
the module path is a fact of `go.mod`. A-328 is not a counter-precedent
either: `base_source` delegates a fact that genuinely is the caller's — which
base this gate request compares against — and A-328's own reasoning, *refuse
precedence between two sources of one fact, because whichever loses is config
nothing reads*, argues against a declared key sitting beside a derivation. A
restatement-that-must-agree would catch nothing here, because `go test` read
the same `go.mod`. A **per-lane registry** was rejected on measurement:
`_built_in_registry` is read by the lane inventory (A-349), by the docs gate
(A-400) and by every language resolution.

What landed is **derivation, through one narrow protocol member**.
`LanguageAdapter.for_project(repo_top, project_root)` returns the adapter to
use for that project; every adapter but Go returns `self`, and `GoAdapter`
returns a copy carrying the module path parsed out of the nearest `go.mod` at
or above the project root. The core calls it once per lane, at the one point
where it holds both anchors and before anything reads the profile, so the key
join, the statement oracle and both evaluate modes are handed the same object
— the alternative, binding for one consumer and not the others, would
recreate the two-spellings drift A-385/A-367 rule against inside the fix for
it. The core still does not know what a `go.mod` is.

Three consequences are stated rather than left to be met:

* **The parser reads the `module` directive and nothing else.** Its lexical
  rules — `//` comments only, `/* */` a syntax error, bare or `"`-quoted
  arguments and never backquoted, an identifier ending at `//` — are
  transcribed from `go1.25.14`'s own vendored
  `golang.org/x/mod/modfile/{read.go,rule.go}`, read inside the gate image
  rather than recalled. A general `go.mod` parser would be a second
  implementation of a file format assay cannot keep in step with a toolchain
  it does not ship.
* **A project root in no Go module refuses `ERROR`/`BAD_LANE_CONFIG`** — an
  existing code, chosen because a Go judge declared over a directory that is
  not a Go module is a lane/tree mismatch, the same shape as `evaluate.py`'s
  "the project root is not contained by its own repository". A new reason code
  would have been an enum widening, and the enum is closed (A-050).
* **A profile key outside the derived module refuses**, naming the key, the
  derived module path and the `go.mod` it came from. This replaces a
  misattributed message that blamed staleness ("the profile and the working
  tree are not the same revision") for what was an unstripped prefix; the
  staleness message survives for its actual subject, a key that IS under the
  module and still names no file. One Go module per lane, `cwd` is that
  module's root, and no `go.work` support: nested modules never appear in
  `go test ./...`'s own output, and a project root above several modules
  surfaces as this refusal rather than as a silent partial measurement.

### Mutation is source-oriented

An Assay mutation adapter describes a change to **tracked source bytes**; it
does not mutate a running language environment. The adapter receives current
file text, changed physical lines, the selected operator vocabulary, and a
remaining candidate bound. It returns small byte-span `MutationSite`
descriptors. The language-free core applies one descriptor to one immutable
committed-object snapshot and runs the lane's one already-declared command plan
against that snapshot.

This boundary applies even when the language's tests need substantial external
state. P34's SQL/DDL adapter (below) learns SQL syntax through a stdlib-only
lexer — never a parser, never a helper process — and replaces a constraint or
trigger declaration in tracked DDL; the project's declared command then
provisions a fresh test database and applies that mutated schema. Assay and
the adapter do not receive a DSN, connect to the database, choose an image, or
manage rollback. Those facts remain project/environment-owned inputs to the
declared command. A component that instead introspects and mutates a live
database is a separate producer whose structured result may be consumed as
Tier-2 adjudicated evidence; it is not a `LanguageAdapter` shortcut around the
source/snapshot contract.

**Ingested R2 (B046, schema v9): the same sentence with the producer
substituted.** For a language Assay ships no mutation engine for, R2 may be
computed over a report a foreign mutation tool wrote — and this is not a new
trust boundary, it is the one R1 has always had. R1 ingests foreign evidence
by construction: the lane's argv runs a coverage tool inside the private
snapshot, the tool writes an artifact at a declared path, and Assay reads it
through a FORMAT-keyed registry and computes the judgment. Ingested R2 is that
paragraph with "mutation" substituted. Assay never invokes the tool itself and
never accepts a report it did not watch being produced: the lane's own argv
runs it inside the snapshot, so the report is bound to the resolved commit
exactly as `coverage-final.json` is (A-161), and the declared artifact is held
through the same single-owner reservation, so a committed or stale report
cannot satisfy the path.

**Three non-repudiation tiers, and the third is the one that binds the
evidence to the commit** (B046 for the first two, B052/DA-D5 for the third).
*Identity*: the report's `projectRoot` must equal the directory the lane's
command ran in. *Anchoring*: every `files` key must resolve under a declared
source root, inside this snapshot. *Content*: for every measured file, the
committed blob is read back through `SnapshotRepository.read_regular_file` —
the same prepared commit the command ran against — and compared with the
`source` the report embeds. The first two say the report is about this
checkout; only the third says it is about this **commit's content**, which is
the property Assay's own committed-object snapshot exists to make checkable
and the only one that closes "an artifact from an earlier state of the same
tree".

It earns its place because Assay does not quote that text, it **computes from
it**: every mutant's byte span comes from `_line_byte_offsets(source)` and
`lines_without_candidates` walks it line by line, so a report about different
text yields positions spelled with this commit's paths and wrong about this
commit's files. The comparison's normalisation is STATED, because what a
comparison folds away is what it has decided not to be evidence about: line
endings folded to `\n`, one trailing newline ignored, everything else
byte-exact. A mismatch is `ERROR`/`UNREADABLE_ARTIFACT` naming the file and
the three causes (stale / rewritten-in-flight / foreign) with the one remedy.
**Rejected:** a warning (a fact nobody reads — AGENTS §4.2a's inert-config
rule one layer up); an opt-out key (the lane switching off the check that
judges it); recording the mismatch on the wire (it would archive, under
Assay's name, a document Assay has already decided not to trust — and there
is no field for "the evidence text was not the commit's" precisely because
there is no verdict in which that text is still evidence). **The
rewritten-in-flight case is refused deliberately, not collaterally**: mutants
applied to transpiled or reformatted text carry that text's line numbers, and
a formatter writing back into the tree would trip `DIRTY_TREE` on the next run
anyway, so this is consistent with what Assay already does one layer up rather
than a new severity.

**Scope stays Assay's computation, never the tool's.** The foreign tool
mutated whatever its own configuration told it to; which of those mutants
COUNTS is decided by Assay's own rule — under `changed_lines` a mutant counts
iff its start line is an added line of the resolved diff, under
`whole_target` iff its file is a declared target. Reading the tool's own score
would be judging by a scope the lane never declared.

**The tier statement, which is the whole reason this is expressible at all.**
A verdict distinguishes Tier-1-computed-natively from
Tier-1-computed-over-ingested-evidence, and it does so in the document rather
than in a consumer's assumptions: `judgment.r2.producer` is required and is
either `native` or `ingested`, and it FORKS the object. Under `ingested`,
`jobs`, `max_mutants`, `operators` and `equivalence_artifact` are **forbidden**
— they are Assay's own policy, and Assay chose none of it for a run it did not
orchestrate. Filling them from the report would put the foreign tool's
configuration on the wire under Assay's name, the same declared-versus-verified
conflation A-230a keeps `helpers[]` clean of. The producer's own identity is
recorded in `judgment.r2.producer_tool`, copied verbatim from the report and
documented as **declared by artifact, not verified** — it is not a `helpers[]`
entry, because `helpers[]` records tools Assay itself invoked.

**`judgment.r2.discarded` used to stand beside `producer_tool` in exactly that
tier. Since schema v12 it does not, and how it got out is the more useful
half of the story** (B051/DA-D4/DA-R26, completed by **B070**).

Assay always *derived* the fact at ingest — it lists the report's own
`CompileError`/`RuntimeError` mutants, DA-D4's `listed` semantics, never
`encountered`. What it could not do was re-derive it in `assay verify`, and
the reason was a **missing quantity, not a missing check**: as a bare COUNT, a
discarded mutant was outside the document it would have to be derived from. It
was in no mutation bucket; it was in neither `candidate_count` nor `total`,
which were both the bucket sum and which `Mutation`'s own arithmetic then
required to be *equal* outside the limit sentinel; and its line was absent
from `lines_without_candidates`, correctly, because the tool *did* produce a
candidate there. A truthful document with 900 discarded mutants was
byte-indistinguishable from a truthful one with 0. Every upper bound that
would have refused an inflated count (`discarded <= total`, `<=
candidate_count`) would equally have refused the honest high-discard report
the field exists to surface — which is why DA-R26 rejected one, and why the
field spent v9 and v10 saying "declared, not verified" out loud in three
places rather than claiming an audit it did not perform.

v11 supplies the quantity instead of the clamp. `discarded` LISTS the mutants,
with the same identity a bucketed one carries, so three re-derivations exist
that did not before: identity **disjointness** from all five buckets (a
discarded mutant was never run, so it cannot also have an outcome), the
**line rule** against `lines_without_candidates` (the exact converse of that
field's own), and the **fifth-disposition arithmetic**
`candidate_count - total == len(discarded)`. That last one is the load-bearing
one, and it is the reason the change cost a schema version rather than being a
defect fix: `Mutation._check_arithmetic` FORBADE that difference, so the fix
was not "add a check" but "revise a rule written when the buckets were the
only dispositions in existence". `candidate_count` keeps its meaning (what
discovery observed) and `total` keeps its own (what was attempted); what is
new is that a candidate can be observed and never attempted, and that the
residual must be accounted for — by `judgment.r2.discarded`'s length under
`ingested`, and by nothing at all under `native`, which has no discard
concept. An inflated list now refuses by name; the honest 900-discard report
passes, because 905 − 5 *is* 900.

**One half stays exactly where it was**, and the guide says so for the same
reason it said the whole thing before: a tool that drops candidates *before*
reporting them at all emits a document indistinguishable from one that never
generated them. Nothing in any artifact assay receives witnesses that. It
remains A-230a's declared-by-artifact tier, and a green bar must not be read
as saying otherwise. What never changed either way is that this field carries
no judgment weight: these mutants never enter the mutation buckets, so the
score's denominator is unaffected by construction.

**And the verification is INTERNAL consistency, which is a real thing but a
bounded one.** The list is re-derived against the payload it sits beside,
never against the foreign tool's original report, so a producer that inflates
`discarded` and moves `candidate_count` to match still passes — exactly as a
producer that fabricates a `killed` entry and increments `total` always has.
That is the tier every `Mutation` bucket lives in and v11 does not pretend to
leave it. What v11 ends is narrower and worth saying plainly: the case where
`discarded` could contradict the document it sits in and no check could tell.

**One consequence had to be fixed after the fact, and it is worth recording
because it is the same mistake in miniature.** Making `candidate_count` count
the discarded mutants put an ingested payload under `MAX_CANDIDATE_CEILING`
(`max_mutants + 1`) — a ceiling documented as a defence against a malicious
*declared* cap, which an ingested lane does not have. While `candidate_count`
was the bucket sum the conflation was invisible; the moment it was not, a
truthful report started being refused for discarding too much: DA-R26's own
route 3, at a higher threshold and misattributed to a field the lane never
declared. The ceiling is now producer-aware — native payloads keep
`max_mutants + 1`, enforced where the producer is visible, and an ingested
payload is bounded by the document ceiling that already governs how much
assay will read. The transferable lesson is that a bound inherited from
another producer's policy is a bound waiting to refuse the wrong document.

**The cost sentence, kept because it is the transferable lesson.** Adding
this quantity before 5.0.0 shipped would have been free — it would have ridden
the v10 cut that was already breaking the wire. The design question surfaced
mid-cut, the window closed, and it became a v11 bump with its own hard cut,
its own `W7` generation and its own migration notes. That is not a mistake
anyone made; it is what a design question surfacing mid-cut costs.

The operators
the tool actually applied are not lost by any of this: they are on the wire,
one per mutant, namespaced under a prefix Assay owns (`stryker:<mutatorName>`,
admitted by an open pattern branch beside the three closed per-language enums)
so a foreign name can never be confused for a native one.

Consequently, R2 judges the selected mutation catalogue over the changed
tracked source in scope. It never silently upgrades itself into a whole-project
or whole-deployed-schema audit. Language-specific operator catalogues and an
R2-without-R1 adapter remain explicit product-design questions, not values an
adapter may invent locally (A-215).

Execution is observable without becoming a second verdict. When the caller asks
for it with `assay run --progress PATH` (B031/A-320), R2 appends a compact
NDJSON event to PATH after the baseline and after every candidate completes.
The destination is the CONSUMER's, never derived: `8a2a4731` wrote
`.assay/<lane>.progress.jsonl` into the live worktree unconditionally, which
broke assay's own clean-tree precondition on the very next run of the same
lane, and interpolated an unvalidated lane name while doing it. Nor does the
verdict name the destination back: the caller chose it, the same way it chooses
`--verdict-json`'s, and the one grammar a verdict path field can carry
(repo-tree-relative) can only express the location this design forbids. An
optional
`judge.mutation.budget_per_candidate` bounds one candidate's command; its
timeout uses the existing `budget_exceeded` bucket rather than widening the
closed reason-code vocabulary. The separate `assay plan` command performs the
same discovery against a private commit snapshot and emits deterministic
candidate identities and runtime estimates, but never runs the lane command or
a mutant.

`UNSUPPORTED` is adapter-wide capability absence, never invalid source or an
unrecognised individual construct. It renders as payload-free
**`INCONCLUSIVE/MUTATION_UNSUPPORTED`**, never green; a supported analysis that
finds zero sites instead renders `INCONCLUSIVE/NO_MUTANTS` with an exact
zero/zero mutation payload (A-183). This absent-versus-empty distinction keeps
“we cannot analyse this language” from masquerading as measured evidence that
nothing was mutable. Python raises the typed discovery failure for invalid
syntax; SQL raises the analogous `MutationDiscoveryError` for an unterminated
string, dollar quote or block comment (below); Go returns `UNSUPPORTED` until
P29 lands its helper.

Adapters **may** shell out (Go's `has_executable_code` genuinely needs to parse
Go), but must declare it in `external_tools` so a lane's prerequisites are
checkable up front; a missing tool is `NO_MEASUREMENT` for that check, never a
guess. Note srdm's asymmetry, learned the hard way: a wrong `true` causes a
**false failure** (its first run flagged 94 lines across four comment-only
`doc.go` files), a wrong `false` causes a **silent excuse**.

Path normalisation splits across both axes and belongs on both sides: the
prefix-boundary reconciliation (topos's fixed `_rel_to_source`) is universal and
lives in the core; the language-specific prefix strip (Go's module path,
srdm's `stripModulePrefix`) is an adapter hook.

### Two path grammars, not one — deliberately (A-271)

`judge.targets` and `isolation.unsafe_symlink_omissions` refuse a
non-canonical spelling outright at load — `./x`, `x//y`, `x/`, an interior
`.` — while `safeio.reserve_output` (the coverage artifact, and any
CLI-supplied destination) accepts and normalises the same shapes. A-145
requires every boundary to say WHICH spelling it speaks (project-relative vs
repo-top-relative); it does not require every boundary to reject a
non-canonical form, and this is the deliberate asymmetry rather than an
inconsistency to "fix" into uniformity.

The strictness has one specific job: `targets` and
`unsafe_symlink_omissions` are **lists that get aggregated or compared for
exactness**. `src/good.py` and `src//good.py` are two distinct strings naming
one file — a raw-string uniqueness check accepts both, and TOML's own
`uniqueItems`-style schema check accepts both, so a whole-target lane would
count one well-covered target TWICE, inflating the aggregate enough to carry
a poorly covered sibling over the floor. That is a false PASS reachable from
a plausible typo, and `unsafe_symlink_omissions` is strict for the identical
structural reason: it is compared for exactness against the materialised
skip-worktree set, and a spelling that "means" the same path but does not
match it byte-for-byte silently fails to omit anything.

The coverage artifact has no such exposure. It is exactly ONE path, aggregated
with nothing else, and `PurePosixPath` normalisation is lexical with no
traversal risk — every actually escaping form (`..`, absolute, a symlinked
component) is still refused loudly regardless. Tightening it would also reach
the CLI's `--verdict-json`, where `./out.json` is an idiomatic, harmless
spelling; refusing it would be user-hostile for a safety property that path
has no way to lose. Measured before ruling, not asserted: no live lane in the
estate uses a `./`-prefixed spelling today, so accepting it costs nothing real.

### SQL/DDL mutation: a stdlib lexer, not a database connection

**Why a lexer and not a parser or an external helper.** No SQL parser or
linter exists on this host or inside the shared gate image, so route (ii) —
add a dependency to the shared test image — starts by re-risking every other
project's gate before locating a single byte span, which A-005's
zero-runtime-dependency claim exists to make unnecessary. What the seven
operators need is not grammar; it is knowing which bytes are *code* — a bare
keyword regex over raw file bytes produces phantom matches inside comments,
string literals and dollar-quoted bodies (measured: 13.3% phantom over a real
316KB DDL corpus, and every real `ON DELETE RESTRICT` site in that corpus was
a phantom under the naive rule). The fix is a two-phase *mask*, not a parser:
walk the source once, classify every byte as code or not-code, and recurse
exactly one level into each dollar-quoted body — real projects put their
idempotent DDL there, and a body left opaque loses real sites, including both
of a real corpus's only two `ON DELETE RESTRICT` foreign keys. A parser would
buy nothing further, because none of the seven operators needs to know what
*kind* of statement it is in — only where its own span starts and ends.

**Operator names describe the effect on the predicate.**
`sql:widen-check-in` appends a member to `IN (...)` only for homogeneous
string literals on declared `text`, unbounded `varchar`, or `name` columns without an
explicit `COLLATE`, or unsigned integer literals on a declared bounded integer
column. Fixed-length `CHAR` types are excluded because PostgreSQL ignores
trailing-space differences in their comparisons. The integer is chosen inside
the column's range and outside the current list. For integer-literal
`NOT IN (...)` on a declared bounded integer column, the adapter removes one
uniquely listed excluded member, which widens the accepted set. String
equality depends on the column's type and collation: for example, `CHAR(n)`
ignores trailing spaces, so two source-distinct strings can compare equal.
String `NOT IN` lists and integer lists with unknown or approximate column
types therefore have no site. A singleton, empty, duplicate-only, or
non-literal `NOT IN` list is also not a site because no safe removal can
widen it while preserving valid SQL (A-486).
`sql:drop-check` deliberately covers both table `CHECK (...)` constraints
and policy `WITH CHECK (...)` predicates, replacing either expression with
`true`. Keeping the operator IDs stable avoids a public lane-vocabulary
change while making the effect explicit (A-486).

**Fail closed, not fail open.** An unterminated string, dollar quote, or
block comment raises `MutationDiscoveryError` (`ERROR`/
`MUTATION_DISCOVERY_FAILED`) rather than silently discovering sites in the
valid prefix of a file real PostgreSQL would refuse outright. A discovery
routine that degrades gracefully on malformed input turns a measurement gap
into evidence that looks clean.

**`language = "sql"` resolves at R2 only.** There is no SQL R1 (DDL has no
coverage tool to report changed-line execution against) and no SQL R3 (A-192
forbids a canary without R1 to attribute it against) — settled by the same
rigor-ladder discipline that governs every other language, not a gap SQL
happens to have. That single registry fact is also what makes
`has_executable_code`/`normalize_coverage_key`/`statement_spans`/
`inject_import_break`/`inject_uncovered_line` provably unreachable through
the shipped CLI: nothing at R0 or R1 or R3 ever resolves an adapter for a
language this build's one registry entry names R2-only, so none of those
five methods is ever called — they raise `NotImplementedError` rather than
carry dead logic.

**What this buys you, stated exactly, and what it does not.** For each
mutant it reports, assay proves that exactly one byte span of one tracked,
changed DDL file — located outside every comment, string literal and quoted
identifier, at both the outer and the dollar-quoted lexical level — was
replaced by a recorded replacement, and classifies that mutant using only the
project-declared command's exit status and the bytes of the two files the
lane itself declared. That is mechanical, and it is the whole claim. It does
**not** give you:

1. Proof that a mutant is valid DDL (a widened integer `IN`-list with a
   string literal is DDL real PostgreSQL refuses; nothing in assay can tell
   that from a mutant the tests happened to kill).
2. Proof that the operator name matches what actually changed in the
   database catalog (`sql:drop-check` and `sql:widen-check-in` produce an
   *empty* delta over `pg_constraint`'s names — only a schema dump sees the
   change).
3. Proof that each mutant was judged against an isolated database (a mutant
   applied to a database that already carries the un-mutated schema exits
   0 with the mutation never having happened — the next subsection is the
   refusal that converts that into an honest terminal rather than a false
   pass).
4. Verification of a kill's cause (with kill attribution `declared`, assay
   records verbatim whatever string the project's own command wrote; it
   never checks that string against the mutation that produced it).
5. A whole-schema audit (sites come only from changed lines in tracked files
   under the declared `source_roots`, further bounded by `max_mutants`).
6. Any connection to a database, ever (A-215): no DSN, no catalog read, no
   provisioned image.

### Mutant classification needs more than exit status (the equivalence artifact)

Every other language's R2 classification reads exit status alone: the
command passed, so the mutant survived; it failed, so it was killed. That
mapping is silently wrong for SQL, because a non-zero exit from a DDL apply
command does not mean "a test caught the mutation" — it can mean "the
mutated DDL was never valid in the first place" (a widened `IN`-list against
the wrong literal type, measured to fail with `invalid input syntax for
type integer`), which is not a kill, it is a **crashed mutant an exit-status
mapping would misreport as a kill**.

So when — and only when — a lane declares
`judge.mutation.equivalence_artifact`, classification becomes a function of
`(exit outcome, artifact presence, artifact bytes)` rather than exit status
alone:

| exit outcome | equivalence artifact | bucket | why |
|---|---|---|---|
| `PASS` | absent | `crashed` | the lane declared an artifact its command did not write; nothing was measured |
| `PASS` | present, **≠** baseline | `survived` | the mutated schema was built and the suite did not notice |
| `PASS` | present, **=** baseline | `equivalent` | the mutant provably changed nothing |
| `FAIL` | present, ≠ baseline | `killed` | the mutated schema was built, and something refused it |
| `FAIL` | present, = baseline | `equivalent` | it never mutated (residue, or a never-firing guard); the failure is about something else |
| `FAIL` | absent | `crashed` | the schema never got built — an invalid mutant, **not a kill** |

Two properties matter more than any one row. **The table contains zero SQL
knowledge** — exit status, file presence, byte equality, nothing else — so
it stays in the language-free core rather than becoming a SQL special case.
And **it is inert for every existing lane**: with no `equivalence_artifact`
declared, the original exit-status-only mapping applies completely
unchanged, so no Python lane's verdict moves by one bit — a property this
package proves with a byte-identical-verdict test rather than asserting it.

**Why `equivalence_artifact` is REQUIRED on a SQL lane rather than optional.**
The tempting shape is "opt in, like everything else". Rejected, because the
two failure modes are not symmetric. Without it, the single most likely way
a real consumer gets isolation wrong — a mutant applied to a database that
already carries the previous run's residue — surfaces as `survived`, and
`survived` is an assertion about *the consumer's own test suite* that is
false: assay would say "no test asserts this constraint" about a constraint
that was never actually removed. That is worse than a missing feature; it is
exactly the class of false statement this whole project exists to remove.
With the artifact declared, the identical run is `equivalent` instead, and if
every mutant lands there the claim is loud and non-green —
`INCONCLUSIVE`/`ALL_MUTANTS_EQUIVALENT` — rather than a quiet false pass.

### The consumer command order is one token wide: apply, dump, then test (A-279)

**Requirement.** A SQL lane's project-declared command must write
`equivalence_artifact` **after the schema has been fully and successfully
applied, and regardless of whether the test step that follows passes or
fails.** The canonical shape is:

```
apply && dump && test
```

**never** `apply && test && dump`.

**Consequence of getting the order backwards.** A kill *is* the test step
exiting non-zero. Under `apply && test && dump`, shell `&&` short-circuits
the instant `test` fails, so `dump` never runs. assay's own
`safeio.reserve_output(...).arm()` has already unlinked any pre-existing
artifact file before the command started, so the equivalence artifact is now
simply absent. The classification table above reads `(FAIL, absent)` as
`crashed`, never `killed` — and `judge_mutation` ranks `crashed` above every
other bucket, so **one such mutant renders the entire lane
`ERROR`/`EXEC_FAILED`.** The feature's headline outcome — a real kill — could
never be produced under this ordering, and the very first mutant a
consumer's suite genuinely caught turns the lane red for a reason that reads
as "assay is broken" rather than "your command is ordered wrong".

This is not a hypothetical failure mode; it is measured on the shipped CLI,
not merely reasoned about. `nyxloom-trove/carve-assets/W3/MANIFEST.md`
freezes two repositories, identical in DDL, lane and mutant, differing only
in this one ordering, both driven through the real `assay run`:

| consumer command | `killed` | `crashed` | lane outcome |
|---|---|---|---|
| `apply && dump && test` | **1** | 0 | `PASS`, exit 0 |
| `apply && test && dump` | **0** | 1 | `ERROR`/`EXEC_FAILED`, exit 2 |

assay cannot verify this ordering itself — it sees two files, not a
pipeline — which is exactly why it is documented as a requirement with its
consequence rather than left to be discovered the first time a real kill
turns a lane red. See
[the consumer guide](CONSUMERS.md#the-command-order-is-one-token-wide-apply-dump-then-test-a-279)
for the worked shape, including how to make the companion `pg_dump`
reproducibility obligation red-on-violation in your own gate rather than
trusted silently.

### How the SQL adapter is qualified against a real PostgreSQL (A-480, B126)

The mask/lexer tests prove which bytes assay replaces; only a real catalog can
say the replacement *means* something. The gate proves that with assay's own
material and no consumer checkout. After the ordinary registered
`tester-unified` suite exits green, the outer driver starts a second, dedicated
`tester-unified` container for SQL qualification. Its cgroup namespace stays
private; the read-only resource-observer socket provides the runner's verified
ancestor counters when B145 proves the local namespace hides them. Only this
phase receives the Docker socket, which it uses to run the pinned PostgreSQL
fixture. The driver mounts the exact-OID clone of the gated commit and runs
`gate/python/qualify_sql.py` there with the image's Python 3.14 interpreter. A
red ordinary tester ends the script first, so PostgreSQL never runs after a red
tester. The phase prints `ASSAY_GATE_PHASE=sql-qualified` between the tester
and the receipt.

**Inputs, all in the repository.** The schema is
`tests/fixtures/mutation/sql/qualification/01-schema.sql` (sha256 pinned in
`qualify_sql.py`); its `-- [Knn]` tags name the rows of
`gate/python/fixtures/sql/matrix.json`, one row per mutation site (24 rows:
`K01`-`K25`, `K12` unused). The image is
`postgres:18-alpine@sha256:d3e1620b530c944afa6e887d22eb899824da68e19c52024bf98f5220c88a65b2`
(PostgreSQL 18.6), pinned by digest and **never pulled**: an absent image is an
inconclusive run. One PostgreSQL container runs at a time, `--network none`, `--cpus 1`,
`--memory 512m`, on a 256 MiB tmpfs data directory, in the gate's own cgroup
slice. Its `run-gate-assay-sql-<pid>-<epoch>` name and ownership label support
cleanup and reconciliation. Docker's `--cidfile` records the container ID
only when this run creates it; all fixture operations and the outer cleanup
address that ID, so renaming
the fixture cannot redirect cleanup to a replacement at its old name. The SQL
scratch directory has sticky write/search permission for the tester UID but
does not allow listing. A random per-run ownership label binds both SQL
container IDs to this invocation. `postgres.launch-attempted` distinguishes a
confirmed prelaunch refusal, whose clone can be discarded, from an ambiguous
postlaunch result without an ID, whose recovery evidence must be preserved. A
planted cidfile or stale `postgres.removed` marker cannot authorize removal or
discard recovery evidence. The SQL runner
has its own cidfile and is also waited on and removed by ID; a container name
conflict leaves the existing container untouched. Its host repository and Docker socket use Docker's
`--mount` bind form, which refuses a missing daemon-side source instead of
creating a phantom directory. Cleanup is attempted on every
path, including SIGTERM, and an unconfirmed removal keeps the gate red. Docker
name snapshots do not determine admission. The SQL runner and fixture have
bounded container operations and their own cgroup limits; the harness
classifies command timeout, setup loss and incomplete witness as inconclusive.
The legacy `--allow-shared-host` option is accepted as a no-op.
The PostgreSQL fixture and qualification runner are removed with bounded
Docker calls before the gate writes its receipt or prints its completion
marker. A failed removal keeps the gate red and triggers the outer cleanup
retry. The registered 5h outer timeout covers the sequential 60m tester and
analysis lanes, the B145 probes and the SQL runner's 80m failsafe, with cleanup
time remaining.

**Two derivations, no assertion of the consumer's.** Each row's mutant is
applied to a fresh database and its bucket is *derived*, never trusted: the
apply/dump/test command runs the row's probe files, and (1) no dump means
`crashed`, (2) a dump equal to the baseline dump means `equivalent`, (3) exit 0
means `survived`, (4) a failing probe run whose kill signal names the row means
`killed`, (5) anything else is an error. The derived bucket must equal the
matrix's `expected`. The same matrix is then checked again, row by row, against
the verdict of a **real `assay run`** over a disposable repository whose lane
runs the same probes (the witness), and the normalized verdict is compared with
the committed `expected/sql-r2-witness.json`. An incomplete witness (hung or
budget-exceeded entries, `LANE_TIMEOUT`) is inconclusive and is checked before
the FAIL requirement.

**Hazard constructs are measured separately from the matrix (B132).** Candidate
scope may be changed-lines or whole-target, but safety context scans every
tracked, recognized, non-test SQL source under `judge.source_roots`, including
unchanged files, before generating sites. This is required because the command
applies a DDL corpus while the candidate list is only a sampling policy. A lane
must declare roots covering its complete applied DDL corpus. The context links
both `UNIQUE USING INDEX` and `PRIMARY KEY USING INDEX` references across files,
collects column declarations and types across files, marks columns with any
`ALTER COLUMN ... TYPE` change unknown for literal widening, and tracks
explicit column collations. It retains type modifiers, so bounded `varchar(n)`
is not mistaken for unbounded `varchar`; the fixed widening sentinel may not
fit the former. Because the scan does not resolve ordered DDL, finding a
`DROP TABLE` invalidates that table's type facts, including facts from a later
recreate. A table rename or schema move invalidates facts for both names.
Unknown or
conflicting types do not establish a safe widening. `CREATE TABLE AS` query
results are not type-inferred; only an explicit parenthesized column list in
that statement supplies type facts, so a later table cannot donate its type.
`CREATE TABLE IF NOT EXISTS` supplies no type facts because the statement may
be a no-op. An unqualified declaration is also not attributed to a
schema-qualified target because Assay does not resolve the session's
`search_path`.
Cross-file type facts are used for `ALTER TABLE` checks only when the table
reference is schema-qualified; an unqualified ALTER target may bind to a
different same-named table depending on the session path. An inline check is
bound to the column declarations in its own `CREATE TABLE` statement. Bare
built-in type spellings are refused when source declares a same-named user
type. Unqualified `CREATE TYPE` and `CREATE DOMAIN` names retain possible
temporary-schema provenance across later path changes; a catalog-first path
is not enough unless it explicitly places `pg_temp` after `pg_catalog`. An
unknown initial creation schema keeps unqualified table row types possibly
temporary until source proves a non-temporary schema is first. A missing path
entry does not make a later `pg_temp` unreachable unless an earlier schema is
known to exist. An earlier schema counts as known only when the source proves
the current role can use it: a plain `CREATE SCHEMA name` does, while
`SET SCHEMA 'name'` may silently skip a missing or inaccessible name, and
`CREATE SCHEMA IF NOT EXISTS` may leave existing access unchanged. Revoking
schema `USAGE`, changing its owner, or changing the effective role can
invalidate the proof. Revoking `USAGE` from `PUBLIC` leaves the creator's
direct privilege intact; `REVOKE GRANT OPTION FOR USAGE` leaves ordinary
`USAGE` intact. A transaction-local role expires at transaction end, with
commit restoring the session role and rollback restoring prior role and
schema facts. If source cannot establish whether a named grantee is the current
schema owner, Assay treats the revocation as potentially removing access. The
scan follows schema mutations inside a transaction for later statements;
commit keeps them and rollback restores the prior facts. This prevents `tenant, pg_temp`
from being certified as permanent when PostgreSQL skips `tenant` and creates
a temporary row type. Such unqualified table row type names join the shadow
set. An
earlier session-level `SET search_path` proves `pg_catalog` first
only when it precedes the column's `CREATE TABLE` declaration. For an
`ALTER TABLE` check, type resolution evidence comes from that original column
declaration, while unsafe path changes before the candidate are also
conservatively refused. A later catalog-first setting cannot prove how an
earlier declaration resolved; a later `RESET` or `set_config` does not
retroactively invalidate an earlier candidate. A static `SET SCHEMA` to a
non-temporary schema preserves PostgreSQL's implicit `pg_catalog`-first type
lookup but does not establish that the named schema exists or is usable for
object creation; `SET SCHEMA 'pg_temp'` remains unsafe because temporary types
can shadow built-ins.
Unresolved schema values, updates to `pg_settings.search_path`, and unknown or
computed `set_config` setting names are treated as path changes. Dynamic
`EXECUTE` in dollar-quoted executable text is an unknown path writer. Ordinary
`UPDATE ... SET` assignments are not
path configuration, but a targeted `pg_settings` update is. Path settings
inside an explicit transaction, including `SET LOCAL`, do not establish a
resolution fact because rollback or transaction end can restore another path.
`SET` clauses on functions, procedures, or routines and `ALTER ROUTINE ... RESET`
configure those routines rather than the migration session. `ALTER ROLE`,
`ALTER USER`, `ALTER DATABASE`, and
`ALTER SYSTEM` settings also do not change the current session. A `set_config`
call that changes or may change `search_path` also makes unqualified lookup
unsafe. A `SET` or `RESET` in executable dollar-quoted routine text is
conservatively unsafe because calling that routine can change the session
path. `RESET search_path`, `RESET ALL`, and `DISCARD ALL` make path resolution
unsafe because the connection-specific default is unknown. PostgreSQL gives
the temporary schema
precedence over `pg_catalog` for type lookup unless the path explicitly lists
`pg_temp` after `pg_catalog`. A matching temporary table or view name is
refused unless that ordering is set before the declaration; a local or later
setting cannot prove it. Renaming a temporary table, view or
named type carries the same ambiguity, including across source files. A plain
view that reads a temporary table is temporary too. Explicit `pg_catalog`
qualification is an unambiguous control. An unnamed unique index has no source-derived name, so when index
attachments are present the adapter skips it rather than guessing PostgreSQL's
generated identity.
Array suffixes stay in the resolved type, so arrays are not treated as scalar
text or integer columns. An unqualified table name that could resolve to a temporary relation
or an explicit `pg_temp` name has no widening site because the scanner does
not model session or search-path state. String `IN` widening
refuses explicitly collated columns because the adapter cannot prove a
generated literal is distinct under an arbitrary collation. The qualification
appends one focused SQL construct
at a time. Cases with a generated site or a historical comparison rewrite
run a construct-specific assertion through the same apply/dump/test script;
a no-site case without a comparison rewrite asserts the focused site count.
The
script writes an `apply`, `dump`, or `test` phase receipt before entering each
phase. A current adapter-generated site that fails during apply or dump is a
qualification error; it cannot be reported as a mutation crash or kill. The
historical comparison rewrite may be recorded as `crashed` only when it fails
during apply with its exact pinned SQLSTATE. Behavior probes exercise the
construct itself: duplicate values for uniqueness, partial-null and deferred
foreign keys, column-specific `SET NULL`, and null inserts for `NOT NULL`
cases. This avoids relying on unrelated matrix tests to classify a changed
catalog. `UNIQUE USING INDEX` and `PRIMARY KEY USING INDEX` are linked pairs:
changing the constraint alone leaves the index enforcing uniqueness, while
changing the index alone makes the attachment invalid, so neither half is a
one-site mutation. Enum string
checks and ambiguous equality cases are refused when the scanner cannot prove
the relevant type. For `sql:drop-not-null`, an explicit `NOT NULL` on identity,
serial, or inline primary-key columns is removed as an equivalent mutation
when the constraint is unnamed and has no `NO INHERIT` modifier. Named and
table-level `NOT NULL` constraints and `NO INHERIT` forms produce no site
because a partial replacement would leave invalid SQL.

**The residue premise, now a loud failure.** The old premise was that a mutant
re-applied onto a database that already carries the schema silently does
nothing. The qualification schema is deliberately not idempotent (`CREATE DOMAIN
posint` twice fails), so the harness records the opposite as a control
(**O4-residue**): on one database the unmutated apply exits 0, then the `K01`
mutant exits non-zero with no dump (`crashed`). A second control (**M11**) is a
hand-built naive string widen of an integer `IN` list that PostgreSQL refuses
(`crashed`). The `pg_dump` trap is a third (**O5**): two dumps without
`--restrict-key` differ.

**Which cases exist (the dedupe rule).** A case is kept only if it differs from
every kept one in replacement form, span shape (recogniser branch; text after
it), enclosing object, lexical context (top level, executed or inert `DO`),
catalog effect (A-289) or bucket (one deliberate survivor per replacement
branch). Names, types and trigger timing do not count. The rows are the
representatives of the 13 classes into which the 171 sites of the former
consumer corpus fall; the class map is
`nyxloom-trove/reports/wave-a/W5-REPORT.md`. `K02` and `K25` survive by design
(a `DEFAULT` hides the dropped `NOT NULL`; no realistic test inserts
`__assay_widened__`), and `K09` is equivalent (an inert guard).

**Exit codes.** 0 with `ASSAY_SQL_QUALIFIED=1` on stdout; 1 a failed premise;
3 inconclusive (docker unavailable, image absent, readiness failsafe, a timeout, a name in use, docker
environment lost mid-run, an incomplete witness), which the gate
passes through as its own exit 3 with `ASSAY_GATE_INCONCLUSIVE=sql-qualification
— rerun` and no receipt.

### Component boundaries and test layout

The judge (`src/assay`) is one package with named components, and
`tests/core/test_import_contracts.py` enforces how they may import each other.
It is a stdlib `ast` walk over every module (module level, function level and
`TYPE_CHECKING` imports alike), not a linter dependency. The components are
`core` (everything not listed below, including `assay.adapters` and
`assay.adapters.base`), one `adapter.<lang>` per language adapter (`python`,
`javascript`, `go`, `sql`, each with its helper modules), three parser families
(`parsers.coverage`, `parsers.mutation`, `parsers.result_reports`), the `cli`
composition root and the temporary `analysis` module. The rules:

- `cli` may import anything; it is where adapters are registered.
- An adapter may import only the core leaf modules `adapters.base`, `errors`,
  `mutation`, `safeio`, `statement_attribution`, `records` and `guards`, plus
  its own component. It never imports another adapter or the rest of core.
- A parser family may import only `errors`, `vocabulary`, `records` and
  `guards`, plus its own component.
- Core imports parsers only through their model surface
  (`coverage_parsers.model`, `mutation_parsers`, `mutation_parsers.model`,
  `result_reports`); `assay.coverage` alone dispatches to the individual
  coverage-format modules.
- Core never imports an adapter.

Test files live in the folder their name implies: `tests/adapters/<lang>/` for
tests named `test_adapters_<lang>_*` or naming a language,
`tests/parsers/coverage/`, `tests/parsers/mutation/` and
`tests/parsers/result_reports/` for the parser tests, and `tests/core/` for
everything else. The rule and its explicit exceptions are `expected_dir` in the
same test file; it also requires unique test basenames and forbids extra
`__init__.py` or `conftest.py` files (only `tests/conftest.py` exists).
Fixtures stay in `tests/fixtures/`, and moved tests reach them through
`TESTS_ROOT` and `PROJECT_ROOT` from `tests/conftest.py`, not through their own
`__file__`. The `tests/` root holds only `conftest.py`, `fixtures/` and `__init__`-free
`*_support.py` helpers shared across component folders (CD23): the
tooling tests moved to `gate/tests/` (B123), and the same test file forbids a
judge test from importing `gate` or requesting the wheel-building `standalone`
fixture. The layout is organization only: it claims nothing about which tests
kill which mutants.

### Rust adapter status and tier design

B243 registers Assay's pure-Python Rust adapter at R1. Rust lanes declare
`language = "rust"`, line-granular LCOV, and changed-line mode; their argv runs
`cargo llvm-cov` in the pinned `tester-unified-rust` image. Assay reuses the
shared LCOV parser. The adapter only normalizes the stable producer's complete
zero `BRF`/`BRH` pairs when no `BRDA` exists, so branch capability is
`unavailable`; a `require_branch` lane refuses rather than accepting an
available-but-empty result. R1 qualification uses real nextest, libtest, and
cargo-llvm-cov output from an offline fixture crate.

Hostobs still owns its 90% line / 85% region per-crate floors, and it has ALSO
adopted the consumer lane this design asks for: `hostobs/assay.toml
[lanes.assay-r1]` declares whole-target R1 over the 33 `src` files of its four
functional crates at a 95.0% line floor (measured 96.0377% at head `3b46df06`,
floored one full point down; the per-crate floors stay stricter and are checked
in the lane's own argv). `selftest` is kept rather than replaced, deliberately:
it is the enforced baseline that runs in the Rust image, and two lanes judging
the same measured command is redundancy the estate can afford.

hostobs's lane is a `kind = "command"` lane, so it needs no image change: assay is
stdlib-only, the judge runs from the mounted worktree's own `assay/src` with
`PYTHONPATH`, and nothing is installed. The rejected shape, `kind = "assay"`,
and the reason it fails there (Run-Gate source-installs assay with `pip`, and
`tester-unified-rust` ships `python3` alone) are filed as B549, with the smallest
fix being `python3-pip python3-venv`; the Rust image stays offline and locked,
so B549's image change remains the answer only for consumers that insist on the
install shape. The hostobs lane was proven through Run-Gate, not in throwaway
copies: the same 33 targets return `PASS` at 15100/15723 with branch capability
`unavailable`, and `FAIL/UNCOVERED_LINES` at 14777/15723 when one kernel test
file is deleted (committed in a temporary worktree, because the lane requires a
clean tree) while nextest stays green. This keeps the shared parser reusable for
every language that emits LCOV.

The lane tiers separate the expensive evidence by event. T1 uses sequence
[`lint`, `assay-r1`]. T2 `gate` uses [`lint`, `assay-r3`, `conformance`] and
omits `assay-r1`; Assay's release-time whole-project R1 floor is part of
`assay-r3`. A lane declares one canary `mechanism`, so T2 runs the test-break
(import-break) canary and the uncovered-line probe remains a separate T3 lane.
This avoids running two probes of one instrument at every release.

Rust R2 uses ingested `cargo-mutants` outcomes rather than a new Assay-owned
mutator. D8 places its diff-scoped campaign at asynchronous T3 against the
latest release, with the previous release tag as its base. It never gates a
merge or release; survivors become backlog items. Rust R2 not yet adopted
(Assay's ingestion, R-3b, is implemented as B245 U0-U5c; the hostobs T3 lane,
U8, is pending) is recorded once as a known issue, with no per-release waiver.

Dependencies stay out of Git because a repository vendor tree would duplicate
the crate cache: `tester-unified-rust` carries the cache built from
`Cargo.lock` by `cargo fetch --locked`, and lanes run `--offline --locked` with
a precheck that names any missing crate. The detailed adoption contract is in
[`Rust methodology`](RUST-METHODOLOGY.md); the consumer steps are in
[`CONSUMERS.md`](CONSUMERS.md#rust-lanes-r1).

The stable-Rust `BRF:0`/`BRH:0` normalizer is producer-specific, is consumed by
the registered adapter, and has tests against the measured R-0 artifact and
real Rust-image output. The generic LCOV parser keeps its branch evidence
rules. Rust R2 is not adopted yet and remains a known issue rather than a
per-release waiver.

## 12. Lane file structure = D7's three questions, literally

The file's shape carries the boundary rather than asserting it in prose. Top
level is **WHAT** (the project's own declaration), `[…judge]` is **HOW** (assay
reads it), `[…where]` is **WHERE** (an environment tool reads it). A project
adopting only assay writes no `where`; one adopting only ciu writes no `judge`.

```toml
schema_version = 2

[defaults]
env_passthrough = ["PATH"]

[lanes.package]
scope = "S1"
rigor = ["R0","R1","R2","R3"]
enforcement = "gate"
argv = ["pytest", "tests/unit", "-q", "--cov-report=json:cov.json"]
env = { MOCK_MODE = "true" }
budget = "5m"
allow_argv_append = false

[lanes.package.isolation]
snapshot_selection = "repository"

[lanes.package.judge]
language = "python"
source_roots = ["libs/common/src", "applications/controller/src", "scripts"]
fail_under = 100.0
allow_excluded = false
base = "origin/main"
coverage = { format = "coverage-py-json", artifact = "cov.json" }
mutation = { jobs = 1, max_mutants = 200, operators = ["python:compare-swap","python:boolop-swap","python:bool-const-flip","python:falsy-swap"] }
canary = { mechanism = "uncovered-line", target = "libs/common/src/pkg/mod.py" }
attestation_dir = ".assay/attestations"
evidence = [{source = "attested", key = "adversarial-review"}]

[lanes.package.where]
service = "test-runner"
instance = "worktree"
```

**Declared rigor is enforced, not merely recorded.** `R1` in its default
`changed_lines` mode makes all six of `judge.{coverage, fail_under,
allow_excluded, source_roots, language, base}` required to load (`base`
resolves nothing and is instead FORBIDDEN under `mode = "whole_target"` with
no R2 declared — above, "Two R1 modes, one claim per lane"); `R2` additionally
requires `judge.mutation`; `R3` additionally requires `judge.canary`. A lane
claiming R1 with no coverage config fails at parse time.
Each of those three sub-tables is CLOSED, and each is cross-checked at load
time against the vocabulary its own module owns: `coverage.format` against
`assay.coverage.FORMAT_REGISTRY` (A-068), `mutation.operators` against
`assay.mutation.MUTATION_OPERATORS`, and `canary.mechanism` against
`assay.canary.CANARY_MECHANISMS` (P19). `canary` declares exactly one
`mechanism` and then **exactly one of** a project-relative `target` or the
ORDERED `targets` list (1..8, duplicates refused) with its CLOSED
`aggregation` (`"any"`/`"all"`) — B007/A-432, schema v10, additive:
`LANE_SCHEMA_VERSION` stays 2 and a lane that declared `target` loads
byte-unchanged. Through v9 only the singular spelling existed, because the
verdict contract carried a single canary payload and collapsing several
results into it would have reported a judgement nobody made; v10 keeps that
rule PER PROBE and lifts the claim to an ordered ARRAY of them, one
`canary.attempts[]` entry per declared target, so nothing is collapsed. The
`aggregation` is required once more than one probe is named and forbidden
when one is — with a single probe `any` and `all` denote the same function,
so recording one would record a policy the lane never stated, and its
absence is the checkable statement. The bound of 8 is MEASURED (~2.76 s of
materialisation per target, against the smallest documented lane budget),
not chosen. **A declared `uncovered-line` canary only ever reaches its own
expected reason on a lane that also declares R1** (A-150): `UNCOVERED_LINES`
comes from the R1 evaluation and from nowhere else, so an R0+R3 lane can
report that mechanism as having survived and never as having been caught.
**Scope stays an unverifiable declared claim** — assay cannot check S1-vs-S2 —
but naming it is precisely what made dstdns's gap visible, so it is required and
honest about being a claim.

**Every lane declares R0 (A-154), in canonical order (A-192).** R2 and R3
execute variants of the declared command and therefore have no honest meaning
without its baseline identity; making that baseline implicit would omit a claim
Assay actually ran. R1/R2/R3 remain independently selectable after R0 — but
`rigor` is an *ordered subsequence* of `R0,R1,R2,R3`, refused at load time
otherwise. `R0,R2` and `R0,R1,R3` load; `R2`, `R1,R0` and `R0,R3,R2` do not.
"R0 is present and first" alone would leave a declaration order different from
the fixed order the runner executes and constructs claims in, which is either
an artifact-order mismatch or an implementer's choice about which of the two
wins. An `uncovered-line` R3 lane also declares R1 because only R1 can produce
its expected `UNCOVERED_LINES` cause — that prerequisite is checked at load
too, not discovered at run time.

**One budget covers the lane (A-160/A-212).** CLI starts its singular monotonic
deadline before resolving HEAD. It spans attestation reads/Git checks,
repository bootstrap and cleanliness, snapshot construction, baseline,
evaluation, every mutant, and both canary halves; it is not reset per
subprocess or per Git command. `max_mutants` is the independent deterministic
work-cardinality ceiling. Repeated executions start from the resolved commit's
tracked Git objects with the complete repository topology and project prefix
(A-161), never a working-tree copy containing ignored stale evidence. Ignored
or untracked files are not implicit command inputs; a declared ignored
attestation record is separately consumed once through its bounded safe-input
boundary before execution.

Note the consequence, because it is easy to get backwards: an **R0-only lane
without external evidence has no `[judge]` table at all**, and therefore
declares no `source_roots`, `fail_under` or `allow_excluded`. An R0-only lane may
instead carry exactly the both-present `attestation_dir`/`evidence` pair
(A-209), because those fields consume Tier-3 evidence rather than claiming a
computed rigor. Every computed judge field remains inert and forbidden on R0.
The five R1 fields are conditionally required, not unconditionally required.
A-018's "required per-lane field" means *per-lane rather than a global CLI
flag* — it does not mean "at the lane's top level".

**Closed vocabularies**, so a loader can reject rather than guess:

| Field | Values |
|---|---|
| `scope` | `S0` `S1` `S2` `S3` `S4` (TESTING-METHODOLOGY §Axis 1) |
| `rigor` | an R0-led ordered subsequence of `R0` `R1` `R2` `R3` (§Axis 2, A-192) — never an arbitrary list |
| `enforcement` | `gate` `advisory` |
| `judge.coverage.format` | a key the parser registry knows (§11) |
| `budget` | a duration string, **parsed at load**, not merely present — a malformed budget discovered at run time is a failure the config layer could have caught |

**`source_roots` are relative to the directory containing `assay.toml`** — the
project root, not the repo root. Each root can be an existing directory or a
single existing file. When a file is named, membership means that exact path;
neighboring packages and files do not enter the lane's scope. The lane file
must not need to know where it sits inside a monorepo, and a project that gets
vendored one level deeper should not silently start measuring nothing.
Reconciling that against git's own
spellings (`git diff --relative` is cwd-relative; `git status --porcelain` is
always repo-top-relative) is exactly what the core's prefix-boundary normaliser
is for — see §11, and note that nyxloom's copy routes status paths through the
normaliser for this reason while dstdns's does not.

**A lane file declares what exists, not a target architecture.** dstdns's
methodology table names five lanes; its own honest-state paragraph records that
only two are declared and that `package` runs at S1, not S2. So dstdns's file
carries **two** lanes and the other three stay in the doc until they are real.
That is the honest-state discipline mechanised rather than restated.

**Matrix lanes are two lanes, not a `matrix` field.** netcup-api-filter's
`[gates.unit]` runs the same argv against `test-runner:local` and
`test-runner:py39` in a bash `for` loop. They have genuinely different WHERE and
can render different verdicts; a loop that hides which image failed is the same
opacity being removed.

## 13. Adoption order, and what each consumer proves

Each consumer qualifies its own use of assay in its own gate, and assay's
gate tests assay only (A-475). Assay's registered gate no longer runs any
other project's tree: the Topos P25 harness and the CMRU B006(a) harness are
retired, so nothing here claims that a consumer has adopted assay. Adoption
packages live in each consumer's own trove, after its active wave permits a
stable input revision. Pinned Topos still commits three absolute `/etc/passwd`
symlinks as security-test fixtures, which the A-186 committed-object boundary
refuses for every higher-rigor lane; that precondition is Topos-owned (prefer
constructing the hostile links under `tmp_path`).

| # | Consumer | Proves |
|---|---|---|
| 1 | **topos** | **faithful replacement, mechanically** — the only migration where old and new gate run side by side on the same commits and are required to agree. Its two unique behaviours must survive, so "did we take the union correctly?" stops being a review question |
| 2 | **ciu** | deletes the `PYTHONPATH=../nyxloom/src` cross-project hack; first R3 consumer, since its gate already declares `canary-verified` |
| 3 | **dstdns** | the elaborated copy, five source roots; `webapp-ui-react` is the eventual TypeScript forcing function. Its 255-failure narrowing must not be perturbed |
| later | **netcup-api-filter** | standalone adoption in the lived sense, plus **cobertura** (it emits `coverage.xml`, not coverage.py JSON) and three lanes at three scopes |
| later | **cmru**, **mdt** | near-mechanical after ciu; mdt unconfirmed (no `tests/` tree found) |
| separate | **srdm** | Go adapter validated by fixture; srdm's own migration is an independent decision hinging on whether Python enters its toolchain |

topos precedes netcup because netcup has no coverage gate today, so a correct
verdict and a plausible one are indistinguishable there — no baseline. Doing
topos first means later adoptions are backed by a tool already proven faithful,
rather than being where you discover it is not.

**"Adapter validated" ≠ "consumer migrated."** The P90 handoff conflates them.
The Go adapter is proven against committed fixtures; srdm migrating is a
separate call.

## 14. Versioned wheel distribution (P24)

A-198–A-201 close the last unversioned corner: before P24, every wheel built
in `tester-unified` was `0.0.0`, because `setuptools-scm` was never part of
the build closure and setuptools silently falls through to a placeholder when
no plugin supplies a real version. A placeholder version is unsafe for a real
consumer to depend on — it cannot distinguish one release from the next — so
this is a distribution-safety fix, not a cosmetic one.

**The five-wheel closure is exact, not "whatever the resolver picks."**
`[build-system].requires` names `setuptools==84.0.0`, `wheel==0.47.0`,
`setuptools-scm==10.0.5`, `packaging==26.3`, `vcs-versioning==2.2.4` — the
*complete* transitive closure (`wheel` and `setuptools-scm` both need
`packaging`; `setuptools-scm` also needs `vcs-versioning`), hash-bound in
`gate/distribution/build-requirements.txt` and installed with pip's
`--no-index --require-hashes` from a committed wheelhouse. A network-disabled
resolver cannot invent a missing transitive dependency, so the old
three-package declaration was never a real closure — it built only because the
ambient interpreter's own bare `setuptools` was reachable via `PYTHONPATH`,
which is exactly the cockpit-green pathway §9 already rejects for the
standalone claim, recurring one layer down in the *build* tools instead of the
*runtime* ones.

**Four identities, one honest producer each:**

| source shape | identity | is it a release? |
|---|---|---|
| clean, tracked, tagged `assay-v1.2.3` | exactly `1.2.3` | yes — the only shape a release manifest may describe |
| same tree, one tracked mutation after the tag | `setuptools-scm`'s own `.dev…+g….d…` | no — a clean manifest must refuse it |
| tracked `pyproject.toml` + `src/**`, no `.git` at all | the declared `fallback_version = "0.1.0"` | no — a source-distribution witness only |
| the real, untagged vbpub clone (what the gate actually builds) | `setuptools-scm`'s own non-placeholder development identity | no — self-hosting development build |

None of these is a manual version file, an environment pretend-version
variable, or `0.0.0`. `src/assay/__init__.py`'s `importlib.metadata.version`
read (with its `0+unknown` source-import fallback) is untouched by any of
this — a wheel's version is a build-time fact about bytes on disk, never a
runtime guess.

**The gate builds from a private clone, never the live worktree.** A `cp -a`
of `src/**` followed by `git add` is not the same as `git ls-files` — it also
picks up whatever `__pycache__`/`*.egg-info`/`build/` residue happens to sit
in the working tree, and a *reproducible* contaminated wheel is still
contaminated (P24's own first probe did exactly this: a byte-identical but
582,556-byte wheel instead of the correct 232,651 bytes). So the registered
gate and release builder record the worktree's exact HEAD OID, make a
`--no-local --no-checkout` clone of the worktree itself (no hardlinks/alternates
back to the caller's object store), sparse-check out `assay/` and the sibling
`libraries/cowtree/` source used by the wheel, and check out that exact OID
detached — verifying the clone's own HEAD before building. Ignored residue in
the caller's tree structurally cannot reach a clone built from committed
objects.

**Verification is not installation.** `gate/distribution/release_wheel.py` is
a standalone, stdlib-only tool a consumer runs *before* Assay is installed:
`manifest` derives a closed four-field JSON document
(`schema_version`/`filename`/`version`/`sha256`) from one already-built
release wheel; `verify` re-derives the same facts (streamed sha256, then the
wheel's own bounded METADATA — exactly one `assay-<version>.dist-info/
METADATA` member, `Name`/`Version` re-checked independently of the hash) and,
only on success, prints one PEP 508 requirement line:

```
assay @ file:///abs/path/assay-1.2.3-py3-none-any.whl --hash=sha256:<64hex>
```

A separate check followed by an ordinary `pip install <path>` has a check/use
race — nothing stops the bytes at that path from changing between the two
opens. Feeding the verifier's own line into `pip install --no-index
--require-hashes -r <that file>` closes the gap: pip rechecks the identical
sha256 against the bytes it actually opens, so verification and installation
are bound to the same artifact by construction rather than by discipline.

**Two venvs for the wheel, not one.** `build-venv` gets the hash-checked
five-wheel closure and nothing else; `run-venv` gets the built wheel installed
with `--no-index --no-deps` and nothing else. The build closure never leaks
into the runtime venv's `sys.path`, so "zero runtime dependencies" is checked
against the *installed* artifact (`importlib.metadata.requires("assay")`,
extras aside) rather than merely asserted from the pinned `dependencies = []`
in `pyproject.toml`.

**And a third for the linter (B024/A-417).** The gate lints its own source: a
phase after the suite runs `pyflakes` over the private clone's `src/assay` and
emits `ASSAY_GATE_PHASE=pyflakes-clean`. The obvious place to put a linter is
one of the two venvs that already exist, and both are wrong. `run-venv` would
add a package to the environment whose whole job is to show that the installed
artifact needs nothing; `build-venv` would add a sixth wheel to a closure whose
five-pin assertion is a claim about *what can enter the wheel* — the assertion
would still pass, while quietly meaning less. So the linter gets `lint-venv`,
built from its own one-wheel wheelhouse
(`gate/distribution/lint-{requirements.txt,wheelhouse/,wheelhouse-manifest.json}`)
installed the same way the build closure is, `--no-index --require-hashes`.
pyflakes was fetched once on a networked host and committed; it is pure Python
with no dependencies, so that closure is one 63 KB file and needs no platform
matrix. The gate's network-disabled ingress is unchanged.

Two smaller choices in the same phase, for the same reason the wheel is built
from a clone: it lints the **private exact-OID clone**, so a gitignored stray
`.py` in the caller's worktree can neither redden the phase nor launder it;
and it runs **after** the suite, because a linter that reddens the gate before
the tests have spoken buys a five-second answer at the cost of the one the
reviewer needs. The rule set is pyflakes' whole rule set, which is exactly the
F-rule set other tools re-implement — undefined names, unused imports and
locals, redefinitions, placeholder-free f-strings — so there is no rule
selection to configure and none to drift. Scope is `src/assay` **and**
`tests/`: it was `src/assay` alone while `tests/` carried 31 findings, on a
recorded measurement rather than on taste, and it widened when B062 swept
them. `tests/fixtures/` is pruned out permanently and by name, because
`tests/fixtures/mutation/python/broken.py` is a *deliberately* unparseable
file the mutation suite needs in order to prove how assay reports a source
file it cannot parse — pyflakes can never pass over it, so a fixture tree is
not a place this phase can judge. pyflakes has no exclude flag, so the prune
is an explicit `find` file list, and the phase **refuses** an empty one:
otherwise a renamed or absent `tests/` would silently shrink the scope back
while still emitting the clean marker.

## 15. Cross-project qualification belongs to the consumer (A-475)

Consumers qualify their own use of assay in their own gates; assay's gate
tests assay only (A-475). The P25 Topos harness, its 1.2.5 release-wheel
smoke and the B006(a) CMRU harness are retired and no longer executed. Their
historical carve assets stay in `nyxloom-trove/carve-assets/` as history
(A-477), and nothing in the product changed.

---

## 16. Where documentation lives, and why it merges with the code (A-270)

§11 says where language-specificity lives. This says where *knowledge about the
product* lives, for the same reason: when a question has no single home, every
document grows a partial answer and they drift apart.

**Three documents, one job each.**

| document | its one job |
|---|---|
| **`README.md`** | **WHAT** assay does — the user-facing feature surface. A reader deciding whether assay solves their problem stops here. |
| **`docs/DESIGN-GUIDE.md`** (this file) | **WHY** it does it that way — choices, rejected alternatives, implementation reasoning, and the arguments that must not be re-had. |
| **`docs/CONSUMERS.md`** | **HOW** to adopt it — worked examples and real use cases, in a form an adopter can paste. |

The boundaries are load-bearing in both directions. A README that argues its
own rationale becomes a second, diverging design guide — and it had already
started. A design guide that lists features becomes a second, staler README.
So: **a README feature links here rather than re-arguing; this file explains
rather than enumerating; CONSUMERS.md shows rather than describes.**

**Documentation merges with the change, not after it.** A capability is not
shipped when its code is green; it is shipped when someone who does not know it
exists can find it, understand why it works that way, and adopt it. Any work
item that adds, removes or changes a user-facing capability, a public config
key, a closed vocabulary value, or a compatibility fact is **incomplete until
all three are in sync**, and each such work item names the affected documents in
its own file list — a doc obligation that is not written down is a doc
obligation that is skipped.

**Three checks make this a test rather than an intention**, because "we will
remember" is exactly the check that cannot fail, and a check that cannot fail is
this project's most expensive recurring defect (A-124, A-131):

1. every TOML example in all three documents **parses with the shipped loader**
   and declares the current `LANE_SCHEMA_VERSION`;
2. every value of every **closed public vocabulary a consumer must type** —
   `isolation.snapshot_selection`, `judge.mode`, the rigor levels, the coverage
   `format` registry, the closed `ReasonCode` vocabulary (A-277), and
   (P34/A-287) `judge.mutation.operators` scoped to every REGISTERED
   language's own catalogue — appears in at least one of the three, so a
   capability cannot ship undocumented;
3. every DESIGN-GUIDE anchor the README links to **resolves**.

A documentation example is a claim, and A-232 applies to it unchanged: it is
evidence only if something executed it.

**Why this is a ruling and not a habit.** Wave 1's plan went through a carve,
three failed adversarial review rounds, a complete recarve and an independent
review — and every one of them missed that this README's headline bullet said
"changed-line coverage, *not* whole-project coverage" while the wave was
shipping precisely the whole-target mode that sentence denies, and that
`CONSUMERS.md` appeared in no work item at all while its adoption steps had gone
stale against a newly mandatory `[isolation]` table. The trove documents were
immaculate throughout, because the process touches them daily. The documents
facing a human adopter were touched only when someone remembered, and nobody
did.

---

## 17. CLI output is human by default, and JSON is explicit

Commands should explain their result to an operator when run in a terminal and
offer a machine format when a script asks for one. Assay follows that rule:
human-readable output is the default; `--json` opts into a structured document.
This keeps terminal use legible and makes machine consumption visible in the
command line that creates a file or feeds another program.

`assay plan` historically emitted JSON by default while `assay lanes` required
`--json`. That split made a plan redirect look like a plain CLI command even
though its output was a data artifact, and made the two inventory commands
behave differently. Assay 10 normalizes `plan` to the same explicit format
choice. Internal scripts and examples use `assay plan --json`; interactive
operators can omit it. The complete candidate identity rows remain available
only in JSON so a terminal summary does not dump a potentially large campaign.

## Appendix — arguments considered and rejected

| Proposal | Rejected because |
|---|---|
| `lanes.toml` (tool-neutral filename) | ciu reads nothing today; `ciu test` is a sketch, explicitly *"does not exist today"*. Naming for an absent consumer is the same "implies capability it does not have" failure, applied to a filename. Neutrality is preserved in the *schema* (`[…where]`), not the name. |
| `pyproject.toml [tool.assay.lanes]` | srdm is Go and has no `pyproject.toml`; fails language-independence on day one. |
| Merge assay into ciu | §4 — the container boundary. Ergonomics are identical either way. |
| ciu declares assay an optional extra | D7 explicitly forbids ciu importing the testing library; an optional import is still a link that hardens. |
| `env` augments the ambient environment | Incoherent at S3, where the container already does not inherit it. Same lane file would mean different things at different scopes. |
| A `local` bare-pytest gated lane | Manufactures a cockpit-green pathway. The standalone claim is proven *inside* the isolated gate instead. |
| Go toolchain in the devcontainer | Same cockpit hazard, plus version drift from the build container; unblocks nothing (fixtures ship pre-generated). |
| Keep `_derive_test_command` | §4.2a anti-pattern #2. The lane declares the argv. |
| Flat verdict with optional detail blocks | *"R2 declared but rendered no judgement"* becomes indistinguishable from *"R2 never declared"*. |
| Fold `BUDGET_EXCEEDED` into `ERROR` | A slow lane and a broken lane get the same code and the same retry policy. |
| Rename `NO_MEASUREMENT` to `DIRTY_TREE` | Names only one of its three causes; `BASE_IS_HEAD` is ref resolution, not tree state. A required `reason_code` gives the specificity without proliferating exit codes. |


## Review evidence analysis

### Bounded live gate snapshot (B100)

`assay analyze report` takes one read-only snapshot of the explicit
`--verdict`, `--progress`, and `--log` inputs for each named lane. The caller
supplies the full expected commit. A verifier-valid verdict with that commit
sets the lane status: `PASS` with exit 0 is `pass`; any other valid terminal
verdict is `fail`. A verdict's referenced evidence paths are listed as labels
and are never opened implicitly.

With no verdict, a progress file can say `running` only when its latest event
has a parseable timestamp no more than 120 seconds old and is not terminal.
That boundary is twice the shipped 60-second heartbeat period. A stale stream,
an absent timestamp, a terminal event without a verdict, or malformed complete
record is `evidence_error`. One malformed final JSONL fragment without a
newline is ignored as an interrupted append. A stale but otherwise valid
optional progress file remains visible and does not overturn a valid verdict.

The command does not poll or sleep. JSON output follows
`schemas/analysis-report.schema.json`; text starts with one status line per
sorted lane. Every supplied regular file is fully hashed and its byte count
and resolved path are retained. Logs contribute only matching diagnostic
lines from their last 64 KiB; even a `PASS`, `FAIL`, or `ERROR` line cannot
create or repair a verdict. Error records are limited by `--max-errors` (0–10,
default 5) and each displayed record is capped at 512 characters. Truncation
and the full log fingerprint let a controller decide whether to inspect the
artifact separately.

The exit code is 0 when all lanes pass, 1 when at least one lane fails and
none has an evidence error, 2 when any lane has an evidence error, and 3 when
running is the highest-priority status present (including a mix of passing and
running lanes). Mixed results use `evidence_error > fail > running > pass`.
A missing path is not evidence of a
running job, and a child log is never promoted to a status source. These rules
keep one controller call useful without introducing a watcher, a log parser
that guesses tool semantics, or another durable report artifact.

Use this after the gate has returned or while it is running; the command
returns immediately either way:

<!-- assay-analysis-example -->
```bash
assay analyze report --expected-commit "$REVIEW_HEAD" \
  --verdict r2 "$WORKTREE/.assay/verdict-r2.json" \
  --progress r2 "$WORKTREE/.assay/progress-r2.jsonl" \
  --log r2 "$GATE_LOG" --format json
```

P4 and P5 run-gate reviews repeatedly needed the same operations: archive logs,
check exact Git identities, read the job's exit separately from the launching
process, validate verdicts, and distinguish resumed work from newly judged
mutants. P4 already provided the repository-owned `tester-unified/run` launcher
and its transport records. `assay analyze` consumes those records instead of
reimplementing Docker launch, namespace translation, cgroup admission, or exit
transport. It also produces simple recorded-command evidence for other drivers.
The common library lives in the shipped Assay package: wheel, zipapp and source
consumers use the same implementation, with no new runtime dependency.

<!-- assay-analysis-example -->
```bash
assay analyze receipt --worktree "$WORKTREE" --expected-head "$REVIEW_HEAD" \
  --tester-run selftest "$LAUNCH_EVIDENCE" \
  --verdict r2 "$WORKTREE/.assay/verdict-r2.json" \
  --progress r2 "$WORKTREE/.assay/progress-r2.jsonl" \
  --output "$WORKTREE/.assay/review-receipt.json"
```

There is no inferred review commit and no automatic directory search. The
controller's expected full HEAD is explicit, while the current tree and root
are derived through Assay's existing sanitized, bounded Git boundary, including
its protection against environment/configuration redirects and personal ignore
rules hiding dirty source files. Missing files, duplicate names/JSON keys, malformed records, stale
identities, dirty worktrees, inconsistent wait/job statuses and corrupt archives
fail loudly. New archives and receipt files are never overwritten. Recorded-job
and receipt outputs within the inspected worktree must be untracked and ignored
by repository `.gitignore` rules; create them
outside the worktree otherwise. This keeps review telemetry out of the judged
source. `record` does not choose a container or resource policy: execute it in
the approved test environment or explicitly name the approved launcher command.

Collection hashes the copied bytes. Inspection hashes the same bytes it parses,
including CRLF; it does not parse one read and fingerprint a later read. A
`collect --receipt` archive selects all fingerprinted inputs from the receipt
and refuses changed bytes, removing the need for a second hand-maintained
file list. Arbitrary supplementary files still require explicit names.
Binary job output is retained byte-for-byte and decoded with visible escapes
for marker inspection; structured JSON and identity records require UTF-8. A
relocated archive is checked against its own manifest, not the original source
paths. These are integrity checks, not producer authentication: replacing both
a manifest and its files can defeat them. A receipt checks Git before and after
inspection, but cannot prove the tree stayed unchanged during a historical job
from its two endpoint snapshots. Recorded-command evidence contains argv, not
a complete reproducible environment. Preserve image/tool identities separately
when the review contract requires them.

Launcher inspect records are labelled `launcher-pre-wait`; they are not final
Docker/OOM evidence. Their recorded configuration is compared with launcher
metadata, but analysis does not query the host or certify a loaded cgroup unit.
The launcher owns those acceptance probes. Historical P4 evidence naming an
older product HEAD must not be rebound to a later administrative/current HEAD;
use standalone launcher/verdict/progress inspection with that historical expected commit,
or inspect an actual checkout of the recorded commit.

Verdict inspection delegates schema, rollup and behavioral consistency to
`assay verify`'s implementation. A valid ERROR artifact is successfully inspected
with its recorded nonzero exit intact. Progress summaries retain every matching
run, ordered line references, event counts and milestone payloads; no end event
means no recorded terminal event, not an invented PASS. Missing optional counts
are not filled with zero. Even a recorded `end` or `verdict_written` event does
not replace validation of the referenced verdict. Receipts have no review
verdict: ordinary green gates can coexist with an adversarial blocker, as they
did for P5's malformed resume record.

Analysis archives, receipts and progress summaries use their own
`schema_version = 1`; lane and verdict schema versions are unchanged. Default
JSON output is for machine consumption; `verdict --format text` is the concise
human view. For adverse outcomes it also displays existing captured stdout/stderr
tails and dropped-byte counts, so an already captured test failure need not be
rerun to see its diagnosis. Absent capture fields remain absent.
Assay's own gate consumes this view on failure and preserves its red status;
it no longer executes the failed suite a second time for diagnostic output.
Unknown archive schema versions refuse. Analysis validation errors
exit 1 with an explanation on stderr and no success JSON. `record` returns the
job's exit (a signal becomes 128 plus its number at the CLI boundary; the
negative subprocess status is preserved in `record.json`). If the command
cannot start or capture is interrupted, partial files remain for diagnosis;
receipt inspection refuses incomplete records. A command that dirties or
moves the checkout is recorded as observed and cannot obtain a matching clean
receipt. None of these operations silently edits a provider or an expected
artifact toward green.

Archive and receipt shape contracts ship as Draft 2020-12 JSON Schemas in
`assay/schemas/analysis-{archive,receipt}.schema.json`. Tests validate actual
outputs from both recording adapters, ERROR verdicts and partial progress,
and reject invented review verdicts, malformed Git IDs and boolean byte counts.
Runtime checks remain stdlib domain checks; no JSON-Schema engine is injected
into the runtime dependency closure.

**Parser identity.** The root and subcommand parsers share one versioned diagnostic formatter. This ties copied help or refusal output to the metadata-backed Assay build without coupling Assay to another estate tool.

### Package boundary (A-478)

`assay analyze` lives in its own top-level package, `assay_analysis`
(`analysis/src/assay_analysis/`: `cli.py`, `evidence.py`, `plan_estimate.py`, `rigor_export.py`), shipped in the same
wheel and zipapp as `assay`. Analysis reads evidence and never judges: it
never decides ACCEPT or REJECT, and it was 317 of the 3,760 B105 mutation
candidates, so scoring it as judge code inflated the judge's own cost without
protecting any verdict.

- **Dependency is one way.** `assay_analysis` imports `assay` public names;
  `assay` never imports `assay_analysis` except inside `cli._analysis_cli`,
  the lazy seam shared by `analyze` and `capabilities`. Every other `assay`
  command runs without the package loaded. A contract test pins that
  `_analysis_cli` is the only importer.
- **Private-name rule.** Analysis may not use a private (underscore) judge
  name. The allowlist, `ALLOWED_PRIVATE_JUDGE_NAMES`, exists and stays empty
  (CD18): anything analysis needs becomes a public judge name.
- **B105 scope is named.** `tools/b105_report_check.py::verify_scope`
  refuses a report whose source roots are not exactly `src/assay`, whose
  R1 (and R2) targets are not exactly the tracked `src/assay` sources, whose
  R3 targets lie outside `src/assay/`, or that names an analysis target; an
  accepted report says
  `scope=src/assay out_of_scope=analysis/src/assay_analysis:A-478`.
- **Own lane, staged R2 claim.** Analysis keeps its R0+R1 whole-target lane
  (`analysis`, tests in `analysis/tests/`, 100% line and branch) and adds a
  separate `analysis-r2` whole-target lane. B131's registered gate runs only a
  bounded non-qualifying pilot; a full analysis R2 qualification remains a
  later stage decided from measured pilot data. See
  [the B131 pilot design](#analysis-package-r2-pilot-b131).
- **Schemas** stay in `src/assay/schemas/`; documented paths do not move.
- The undocumented `import assay.analysis` is removed. A source checkout
  needs both `src` and `analysis/src` on `PYTHONPATH`.

### Plan estimates bind lane and commit

`assay plan` keeps its declared-budget estimate and only prints a stderr hint;
the measured projection is `assay analyze plan-estimate`
(`analysis/src/assay_analysis/plan_estimate.py`). It reads the plan's JSON
(which carries `lane`, `commit` and `tree`) and one progress stream with a
completed baseline, binds them through lane and commit, and prints `baseline_s`,
`per_candidate_s` and the projected worker and wall hours. It imports no judge
name, never classifies a candidate, and exits `2` on unusable input. A selected
progress run from another lane is refused even when it shares the same commit;
the result repeats the matched lane. Ingested R2 reports do not expose Assay's
candidate inventory, so `assay plan` returns a named unsupported result and
`plan-estimate` forwards that reason instead of manufacturing a count or a
forecast. Consumers size the first ingested run from their existing CI job
ceiling, then use observed elapsed time when revisiting that policy (see the
[consumer procedure](CONSUMERS.md#size-an-ingested-javascript-r2-campaign-b137)).

### Mutation campaign closeout (B108 phase 1)

`assay analyze campaign <lane>` (`analysis/src/assay_analysis/campaign.py`,
schema `analysis-campaign.schema.json`) is a read-only, deterministic reader
over five inputs: the committed lane file, Assay's own plan reconstructed from
it through the public `cli.plan_jobs`, one progress stream, an optional verified
verdict, and an optional mutation state directory. It imports no private judge
name (CD18), judges nothing, and every estimate it prints is diagnostic.

- **Counting rule (CD20, CD40).** A candidate is counted once, as its latest
  recorded bucket, however many appended runs (`--resume`, `--rejudge`,
  B106 reuse) mention it. A bucket that changed between runs is listed under
  `reclassified`, never counted twice and never hidden; a state record whose
  bucket disagrees with the latest progress event is `reclassified` with
  source `state_vs_progress`, and one that disagrees with the verdict is an
  `evidence_error` naming the file. In every evidence mode the order is: shape
  validation; the current-judge rule (a record written under another
  `judge_sha256` is stale and counts nothing); removal of unverified `hung`
  records from the store view; only then the verdict comparison and the
  reconciliation. A removed record is never an `evidence_error` or
  `reclassified`. A `hung` row shows B107's liveness decision and evidence
  status read-only. With a verdict, the verdict's six buckets decide; without
  one, the status is never `complete` (`no_verdict` is a blocker).
- **Exit codes and why 3 diverges from A-460.** `0` complete PASS, `1`
  complete and not PASS, `2` evidence error, `3` incomplete. A-460's `report`
  uses `3` for `running`: a live, current, nonterminal progress run inside a
  freshness window, a judgment about the clock. `campaign` has no clock rule and
  no live state; its `3` is `incomplete`, a post-hoc property of the evidence
  (no verdict, no `--command-exit`, an unexhausted inventory, an unreconciled
  state store, a terminal event that disagrees, an unreverified coverage
  artifact, or a shard from a multi-shard campaign that has not been merged).
  The names of the reasons are `complete_blockers`. Both commands
  keep `2` for evidence that cannot be trusted, and neither lets a log decide.
- **`errors[].source` vocabulary.** `arguments`, `lane`, `verdict`, `plan`,
  `progress`, `input`, `state`, `coverage`: the input that was refused, so a
  controller can act without parsing the message. `--command-exit` without a
  `--verdict` is an `arguments` evidence error (CD55).
- **Shape.** JSON is closed and schema-validated; `--format text` prints a
  summary whose `projection (diagnostic)` line appears only with `--project`.
  Adverse candidates are paged (`--outcome`, `--path-prefix`, `--offset`,
  `--limit`) and always carry `matching_total` and `next_offset`. The optional
  state directory scan is capped at 50,000 entries, 10,000 matching records
  and 64 MiB of record bytes. A complete JSON report is capped at 16 MiB; if
  unpaged run or reclassification history exceeds that limit, analysis returns
  a named `evidence_error` rather than silently truncating evidence. Progress
  input remains capped at 64 MiB and 10,000 runs.
  Refusal JSON has a 64 KiB cap and each input-derived error detail has a
  768-character cap; details are truncated while retaining the failure kind,
  so a duplicate key or other input-derived detail cannot bypass the output
  cap.
- **`qualifying` is scope metadata.** `true` means analysis uses the whole
  requested scope rather than a selected pilot or shard. It does not mean the
  campaign is complete, passed, or acceptable. The flag remains true for lanes
  without an R2 declaration and for plan-only ingested analysis before a
  verdict exists. Read `status`, `verdict`, and
  `complete_blockers` for those conclusions. A report can be
  `qualifying: true` with `status: incomplete` or a non-PASS verdict. A native
  lane whose verified verdict lacks `judgment.r2` has no established native
  inventory: it remains `incomplete` with `inventory_not_exhausted`, and is not
  `qualifying`. A matching terminal event and observed command exit prove the
  command ended, not that the R2 inventory ran. Inventory without a native plan
  requires an explicit ingested producer on a lane configured with a mutation
  report format.
- **A single shard is the whole plan.** The `0/1` selection contains every
  candidate in the deterministic inventory, so a complete and reconciled
  `0/1` campaign can qualify just like an unsharded campaign. A shard from a
  multi-shard fan-out remains non-qualifying until the complete campaign is
  assembled; its selected slice is not the whole plan.
- **Projection contract.** `--project-jobs` is an explicit read-only runtime
  projection and does not select the worker count for `assay run`. For native
  R2 it may be any count from 1 through the lane's `jobs_max`; an omitted
  ceiling permits only the one-worker default. Fixed
  overhead's `other` component is measured up to the first candidate's
  completion, less that candidate's own `elapsed_seconds`, so its runtime is
  counted once in the candidate-cost projection instead of again as fixed
  cost. For actual execution, set `judge.mutation.jobs_max` and choose
  `--jobs N`; the candidate-window rationale explains how shared cgroup
  counters are attributed.

#### Continuing a truncated list

The four `adverse` lists and `candidate_details` say when they are bounded:
`matching_total` is the exact number of matching candidates before the cap, and
`next_offset` is `null` only when the page reached the end. They share
one ordering (path, line, candidate id), so `adverse.<bucket>.next_offset` is
also the `--offset` that `--outcome <bucket>` pages on in `candidate_details`.
Following it visits every remaining record once, with `matching_total`
unchanged. `unresolved` (never-started `budget_exceeded` candidates after a
lane timeout) is a convenience subset with an exact `matching_total` but no
`next_offset`; its members are also `budget_exceeded` rows, so
`--outcome budget_exceeded` pages all of them. The `adverse` lists ignore
`--path-prefix`, so continue with `--outcome` and `--offset` only, without a
prefix. A cap never turns the unseen part into zero.

#### Analyze a bounded pilot

Schema v2 accepts `--plan-json` and `--selection-file` together for the B110
and analysis-R2 selector reports. The raw plan bytes must match the selector's
`plan_sha256`; the plan must match the current commit, tree, lane and complete
unsharded inventory; selected IDs must be unique, in-plan and in plan order;
and the `candidates` progress event's `selection_sha256` must match the report.
Both files are read through Assay's bounded no-follow reader and their
fingerprints are retained in the output. Supplying either file without the
other, combining a selection with a verdict, or projecting a native pilot with
a worker count above the lane's declared `mutation.jobs_max` (or the
one-worker default when omitted) is refused.
The B110 and B131 report checkers independently validate the v17
`process_tree_evidence` object from every native candidate state record and
pass it into the terminal-result classifier. A killed, survived or equivalent
result requires an exited leader and zero outliving descendants; timeout and
hung records must prove the corresponding timeout-killed leader.

A selected sample is a measurement, not a whole-plan judgment. Its report is
always `status: incomplete`, `qualifying: false`, with no verdict and exit 3,
even if every selected candidate has a disposition. The selected count,
outcomes, progress and diagnostic projection remain useful, but they cannot
establish that unselected candidates were tested or that the lane qualifies.
The independent pilot checker remains the authority for whether a pilot's
evidence completed and verified. This boundary is recorded in [A-490](../nyxloom-trove/decisions.md).

### Analysis-package R2 pilot (B131)

The analysis package has a separate `analysis-r2` lane because B105 judges
`src/assay`, not `analysis/src/assay_analysis`. Keep the existing `analysis`
R0/R1 lane and B105's target scope unchanged. B131 first adds a bounded,
non-qualifying pilot; it does not make full analysis R2 a release requirement.

The pilot derives its inventory from the exact unsharded `assay plan
analysis-r2` result. Its deterministic selector chooses one candidate from
every candidate-bearing file/operator stratum, includes the full census of the
rare `python:falsy-swap` operator, then fills to a default sample of up to 40 from
the ranked remainder in plan order. If the selected size cannot cover the
required strata and rare-operator census, the selector refuses instead of
silently reducing coverage. It never reuses B105's candidate count or GO
thresholds.

The registered `analysis-r2-pilot` gate runs the selected sample with cold
witnesses, resumable state, a progress stream and one persisted campaign
deadline. The `/2` summary records the effective R2 command and its collection
baselines. `.assay/r2-manifest-analysis-r2-pilot.txt` is retained and checked
against the R2 baseline; candidate collection evidence and failed-call
witnesses must resolve to those baseline facts and manifest nodes. The checker
also requires candidate elapsed and phase evidence and binds CPU/RSS/phase/
startup measurements between progress and resumable state. The host binds the
selection and completed exit-6 summary to the clean source commit/tree, plan
bytes, wheel identity, candidate file, state, progress and B145 resource
evidence. The checker records an attestation over each file's content and
filesystem identity, including single-link status, and rechecks the entire set
after validation. After the judge container exits, the host compares the
attested identities and contents again before the registered gate reports
success. After the evidence scan, it rechecks the judged commit/tree and clean
worktree, then confirms the two-hour campaign deadline is still active. The
outer launcher repeats the Git check immediately before its completion marker.
This second boundary catches replacement or mutation after the inner checker
runs. The campaign deadline name includes the source commit; the
registered host runner prints its resolved path in the lane output because
declaring the containing `.assay` directory does not disclose a child file.
Each native state record's v17 process-tree evidence is validated and supplied
to terminal-result classification; a pilot cannot count a kill or survivor
from a bucket label whose process window is absent or inconsistent.
No verdict is written: a completed sample
is a measurement, while timeout, partial state, host refusal or resource limit
is incomplete. Only measurements from this pilot may set an analysis-specific
worker envelope, full-run budget and GO policy; a separate stage must add and
qualify a full-plan gate if the pilot justifies one. The pasteable in-repo
invocation is in [CONSUMERS.md](CONSUMERS.md#run-the-analysis-package-r2-pilot-b131).
