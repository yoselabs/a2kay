## Why

A statement's `basis` is derived from its evidence and floors at `asserted` when it has
none (`core/basis.py`, shipped by `evidence-strength-and-basis`). Today nothing ever
raises it: the only way a statement gains evidence is for a human to remember that a
document they just filed happens to prove something they wrote down earlier, find that
statement, and hand-edit its `evidence` list. In practice that does not happen, so
statements accumulate at `asserted` forever and the whole basis ladder — the thing that
makes "I'm sure" distinguishable from "a document proves it" — stays decorative.

This is **step 5, the last unbuilt step**, of the `structured-knowledge-ingestion`
sequence (archived 2026-07-22 as superseded; steps 1–4 and 6 shipped as their own
changes). Its parent decision D2 rejected a per-statement `verify_by` field on the
grounds that we often do not know in advance what would prove a claim, and choosing the
proof can itself be research. The alternative D2 committed to is this: **verification is a
matching process triggered by evidence arrival, not a field stored per statement.**

Two things make now the right time. The `attachment-ingestion` change just shipped the
missing trigger — the drop-folder adopt sweep is literally "a document arrived", and the
`inbox_file` entities it produces are unclassified documents looking for a home. And the
same change established the triage idiom this needs: propose, never auto-apply, and
surface the queue on `intro` + `validate_vault`.

## What Changes

- **Candidate matching, graph-first then search-widened.** On evidence arrival, collect
  open statements (`basis == asserted`) two ways: **graph-local** — statements on the new
  entity's parent, on entities it wikilinks to, and on entities linking to it — and then
  **search-widened** — full-text match of statement `content` against the document's
  projected body, ranked and capped. Graph-local is precise and works before projection
  has run; search covers the case the feature most needs, a contract dropped into the
  inbox with no links yet.
- **Proposals, never silent attachment.** A match produces a *proposed* evidence link,
  persisted with its score and why it matched. It never writes `evidence` and never moves
  `basis`. Auto-attaching above a threshold was rejected: a fuzzy match silently promoting
  a statement from `asserted` to `documented` is exactly the failure mode D1's
  un-fakeable-by-assertion property exists to prevent.
- **The triage surface mirrors the inbox.** An `intro` section so a session raises it
  conversationally ("this contract may support 2 open statements on Acme — attach?"), and
  a `validate_vault` finding so the pending queue is checkable rather than merely
  surfaced. One idiom for both "a file arrived" and "this file may prove something".
- **Accepting a proposal is an ordinary write.** The agent, on the user's say-so, appends
  to the statement's `evidence` list via `entity.update`. Reindex re-derives `basis` from
  the new evidence — no separate basis-mutation path, because `basis` has never been
  authorable.

## Capabilities

### New Capabilities
- `evidence-verification`: candidate matching on evidence arrival (graph-local +
  search-widened, scoped to open statements), persisted proposals carrying score and
  rationale, the accept/dismiss lifecycle, and the agent-facing triage surface. Named as
  the parent sequence named it.

### Modified Capabilities
- `discovery-handshake`: `intro` gains a section for pending evidence proposals.
- `graph-index`: `validate_vault` reports pending proposals; the statement index exposes
  open (`asserted`) statements for matching.

## Impact

- **Code:** a new matching service, a scheduled/triggered job on evidence arrival, a
  proposal store, an `intro` section, a `validate_vault` finding, a CLI verb to list and
  dismiss.
- **Ontology:** none expected — proposals are derived machinery, not vault entities.
- **Sequencing:** consumes the statement primitive, reification, and basis derivation
  (all shipped) and the adopt sweep (shipped). Nothing else waits on it.
- **Inherited open questions** from the parent design, both now closed: **Q6** (match
  scope + confirm surface) is decided above; **Q4** (how a bare assertion is represented
  as evidence) was answered by the shipped code — there is no evidence stub, `basis`
  simply floors at `asserted` when nothing resolves.
- **Note on the L0 budget:** the `intro` manifest ceiling was raised a third time by
  `attachment-ingestion`. Adding another section makes the L0/L1 split overdue rather
  than eventual; this change must keep its section small and should not be read as
  permission to bump the ceiling again.
