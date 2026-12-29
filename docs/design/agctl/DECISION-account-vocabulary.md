# DECISION 2026-12-18 — provider / account / harness vocabulary (operator's authoritative shape)

Status: **ACCEPTED by the operator 2026-12-18**, verbatim in `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md`
"CTL-149 ADDENDUM — THE OPERATOR ANSWERED THE OPEN DESIGN QUESTIONS, and the answers are BINDING"
(that addendum is the binding record; this file gives the vocabulary a canonical home under
`docs/design/agctl/`, because the addendum is a controller backlog entry). Recovered 2026-12-25 from
the old `agctl` controller state (`.controller-state/agctl/STATE-archive.md:2310-2330`, `:2574-2598`;
the role state is archived — see `DECISION-controller-state-root.md`).

## The operator's words (verbatim, 2026-12-18)

> "for the providers we have: anthropic / openai / opendesign / openrouter / for accounts (only useful
> in combination with a provider): anthropic:none, openai:[volker,github2], opendesign:[volker,github2],
> openrouter:[volker,github2] / harnesses: claude, pi, codex (while codex probably offers least
> functionality so prefer other harness)"

Clarifications the operator gave when asked:

- **`anthropic:none` is an EMPTY SET, not an account named "none".** `anthropic` is a listed, USABLE
  provider (we ship sample/default configs), but no subscription exists on this host, so it has no
  accounts; once one exists it "would get a name like `volker`".
- **`volker` / `github2` are OPERATOR IDENTITIES differentiated per provider, never global account
  ids** — *"i used names as identifiers relating to the email used in the account name. i just needed
  to differentiate accounts at a provider."* A bare id is ambiguous across providers and must REFUSE.
- **Credential home is PER HARNESS under one account key**: one account key `provider/account` carries
  `[[account.credential]]` blocks, one per harness — the openai `github2` subscription's credential
  home is `~/.codex-github2` for the `codex` harness and `~/.pi-codex-github2` for the `pi` harness
  (pi keys `auth.json` by provider id), per `agctl/src/agctl/accounts.defaults.toml`; the old
  `~/.codex2` home was deleted 2026-12-25 (the operator ruling is the ACCOUNT-HOME migration record,
  `scripts/controller/docs/ACCOUNT-HOME-MIGRATION-2026-12-25.md`, and `harness-audit` DEC-010).
  **The harness is an axis of the CREDENTIAL, not of the identity.** 9 label rows
  collapse to 6 keys.
- **`openrouter` is DECLARED NOW, honestly unready**: zero credentials on this host, accounts report the
  credential-not-ready status, no route uses it yet.
- **Harness is pluggable**, independent of provider/account/model — see
  `DECISION-2026-12-22-agctl-owns-the-session.md`; `codex` offers least functionality, so prefer
  another harness when a route can run elsewhere.

## The boundary that is NOT a decision to build

**agctl today ASSUMES a harness exists and is pre-configured with logged-in accounts**: it reads
`auth_home` / `key_var` and reports readiness; it NEVER creates credentials or config dirs. The
operator wants a later capability that starts from one default harness install and helps create the
per-provider config dirs that let one harness talk to several providers. That is a new capability and
its own ticket, not a refactor of the route registry (stated 2026-12-18; see
`DECISION-2026-12-22-agctl-owns-the-session.md` §3).

## Related records

- `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` **CTL-149 ADDENDUM** (binding operator answers;
  the implementation branch `agc149-identity-axes` is NOT merged — 6 ahead / 312 behind at
  `b3de7bbd9`; its T1–T3/T5/T6 are superseded by the AGC-84 handle reframe).
- `DECISION-route-selection-and-roles-20261213.md` §9 (harness is `provider/account/model`, effort an
  attribute, chosen at launch).
- `DECISION-2026-12-22-agctl-owns-the-session.md` (the handle, pluggable harness, boundary §3).
