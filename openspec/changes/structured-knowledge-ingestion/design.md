<!-- EXPLORATION design (opsx:explore). Converged decisions are marked [DECIDED];
     unresolved forks live in §Open Questions. Not apply-ready. -->

## Context

Surfaced by the companies pilot. K's `acme` frontmatter, verbatim:

```yaml
claims:
  - claim: Robin's employer
    entity: '[[Robin Vale]]'
    since: 2017-04
    confidence: high
  - claim: Contract is $5,500/mo gross USD with 3-year retention clause
    confidence: high
```

A "claim" here is really a *(confidence + since + source)* envelope around an assertion, and the assertions come in shapes: **relational** (→ an object entity), **attribute** (→ a literal), **categorical** (→ concepts). No single flat field captures this without loss, and body prose cannot hold it because narrative can't be reliably parsed back into typed edges. a2kay's current field validation is flat-only (`core/field_schema.py`: `string`/`int`/`bool`/`datetime`/`list[string]`; `additionalProperties` allowed). Existing grounding: `raw_signal` = a converted-attachment (the evidence side); `attachment-projection` turns an uploaded doc (an ID photo) into a markdown entity; `intro` (ADR 0015, `discovery-handshake`) is the connect-time charter.

## Goals / Non-Goals

**Goals:**
- A lean primitive to state a sourced finding on an entity and interconnect it to another — losslessly, with guaranteed structure (validated, not prose).
- Honest epistemics: distinguish *asserted* from *evidenced*; never let a user's say-so masquerade as proof.
- Reactive verification: evidence arriving upgrades what it supports, automatically.
- An ingestion discipline that accrues rules and applies them to every future entity.

**Non-Goals:**
- Implementing anything now (this is exploration).
- A verification-strategy library (how to prove residency/salary/title) — future.
- The generic graph-as-query-surface capability (separate deferred thread) — though attribute-statements will eventually meet it.
- Materiality/importance modeling — a *separate axis* from basis, out of scope here.

## Decisions

**[DECIDED] D1. Basis, not confidence — derived from evidence, best-evidence-wins.**
Replace the flat author-declared `confidence` with `basis`, a *derived* tier: `asserted` < `corroborated` < `documented`. A statement's basis is the **max strength over its linked evidence** (none ⇒ `asserted`). *Why:* a single `confidence: high` collapses and corrupts three different things — "I'm 100% sure of my salary (no invoice)" and "my permit ends... I forget when" both type as `high` yet have opposite standing. Deriving basis from evidence makes it un-fakeable by assertion. The one-dimensionality ("best evidence wins") is a feature: the *statement* stays flat; the nuance (doc type, expiry, who said it) lives on the evidence entities.

**[DECIDED] D2. No `verify_by` field — verification is evidence-driven and reactive.**
Do not make each statement pre-declare how to verify it. We often don't know the right proof, and choosing it can itself be research. Instead: **on document/entity ingest, the AI asks "what open statements could this support?"**, attaches it as evidence, and upgrades `basis`. Verification is a *matching process triggered by evidence arrival*, not stored per statement.

**[DECIDED] D3. Consolidated shape — three authored fields, one derived.**
```yaml
- content:  "Robin's employer"             # the statement (required)
  link:     "[[Robin Vale]]"             # interconnected object entity (optional)
  evidence: ["[[acme-contract-scan]]"]   # links to supporting source entities (optional)
  # basis: documented   ← DERIVED, never authored
```
No `confidence` scalar, no `verify_by`, no `supported_documentally` boolean. Evidence strength lives on the *source* entities (a `raw_signal`/document knows it is a non-expiring ID scan), never duplicated on the statement.

**[DECIDED] D4. Statements are graph-connective.**
`link` and `evidence` are links, so whatever the storage form, the indexer MUST turn them into edges (statement→object, statement→evidence). A statement is never inert; it participates in the graph. This is what lets "what supports this?" and "what does this doc verify?" be graph queries.

**[DECIDED] D5. Body prose is rejected as a storage form.**
Structure must be *guaranteed* (validatable). Frontmatter (YAML + schema) guarantees it; markdown body does not. Anything we will later want as edges enters through a validated format.

**[DECIDED] D6. The ingestion constitution is a living, global ruleset.**
Ingestion is not a one-shot transform; it accrues rules ("elevate this paragraph to a statement", "kind→type", "an uploaded doc re-verifies open statements") that bind **all** future entities. Each ingest may teach a rule → lands in a2kay/`intro` or a backlog → then applies uniformly. Rooting it in `intro` reuses the connect-time charter agents already read.

**[DECIDED] D7. Store as a nested field (A), reify into graph nodes/edges at index time (B) — the A/B fork is dissolved, not chosen.**
Statements are authored as a **nested, validated frontmatter field on their subject entity** — no separate files, so no proliferation of thousands of tiny model files. The **graph indexer derives** a fileless statement *node* per statement plus its edges (`subject ──has_statement──▶ ⟦stmt⟧`, `⟦stmt⟧ ──about──▶ link`, `⟦stmt⟧ ──supported_by──▶ evidence`), and computes `basis` from the linked evidence. This is a2kay's existing law — *files canonical, graph derived* — applied to statements: the same way edges are already derived from frontmatter, rebuilt on reindex. It delivers B's graph-native queryability and "a claim is really an edge" without B's file cost, and A's locality/zero-proliferation without leaving the data inert. The graph projection is refactorable at will (it is derived), *provided* node identity stays consistent — see D8.

**[DECIDED] D8. Reified statement-node identity MUST be deterministic across reindex.**
A statement-node has no backing file; it is projected from its parent's frontmatter every reindex. Its node identity MUST therefore be a deterministic function of `(subject uri, statement)` (e.g. subject uri + a stable content hash or authored key), so edges and query results are stable run-to-run and a re-projection never orphans or duplicates. This is the machine-checkable form of Robin's "as long as it is consistent, we are good."

**[DECIDED] D9. Nested object validation is built regardless.**
The `field_schema` engine gains an object/record type token with validated sub-fields (jsonschema supports it natively). Needed by D7 to validate the nested `statements` value, and wanted independently — a2kay will carry nested data elsewhere. This is the *first* build in the sequence; the primitive cannot be validated without it.

## The central fork — how the statement is stored (A vs B)

Nested validation is *buildable* (jsonschema supports it), so this is a fair fight, not a foregone conclusion.

```
  A. Nested validated field on the entity        B. Reified statement-ENTITY (one .md each)
  ───────────────────────────────────────        ────────────────────────────────────────
  company.frontmatter.statements: [ {...} ]       Statements/<slug>.md  (subject/link/evidence
  structure guaranteed by a NEW object/record       as flat frontmatter links)
    type token in field_schema (build)            structure guaranteed by FLAT fields (no engine
  locality: statements live with their subject      change); links resolve to edges natively
  graph edges: only if the indexer parses the     graph edges: FREE (subject/object/evidence are
    nested value                                    ordinary links → edges)
  proliferation: none                             proliferation: acme ⇒ ~8 small files
  query "all statements about X": read X's fm     query "all statements about X": typed backlinks
  reuse: bespoke to entities that declare it      reuse: uniform; any entity can be a subject
```

| | A — nested field | B — reified entity |
|---|---|---|
| Field-engine change | **yes** (object/record token) | no |
| Auto-graph (edges) | no (indexer must parse) | **yes** (links are edges) |
| Provenance as links | awkward inside a nested value | **native** |
| Locality with subject | **yes** | via backlinks |
| File count | minimal | one per statement |
| "a claim is really an edge" (Robin) | modeled as data | **modeled as a reified edge** |

Neither is chosen. B fits a2kay's grain (entities + edges), needs no engine change, and makes basis/evidence/verification graph-native; A keeps locality and zero proliferation but needs nested validation and doesn't auto-graph. The pull is toward B, but A is viable and Robin flagged nested validation as independently critical — so the engine work may be worth doing regardless.

## Risks / Trade-offs

- **[B proliferation]** → many tiny files; mitigate by making statements cheap to create and query (typed backlinks), and only promoting *sourced* findings to statements, not every sentence.
- **[A needs a nested type system]** → scope creep into the validation engine; but nested validation is wanted elsewhere too, so it may be a shared investment, not a tax on this feature alone.
- **[basis derivation needs an evidence-strength ranking]** → an open fork (below); a wrong ranking mis-grades everything.
- **[reactive verification is an AI judgment]** → matching "what does this doc support?" is fuzzy; needs a human-in-the-loop confirm, mirroring the migration gate posture (never silent).
- **[constitution drift]** → an accruing ruleset can rot; needs the rules to be inspectable and versioned (in `intro`/a registry), not tribal.

## Open Questions

1. ~~A vs B~~ — **RESOLVED (D7/D8/D9):** store as nested field, reify to graph nodes/edges at index; build nested validation; deterministic node identity.
2. ~~Naming~~ — **RESOLVED: `statement`.** Neutral, no collision with `raw_signal` (the evidence side), doesn't presuppose the assertion is contested. The nested field is `statements:`; the reified graph node is a `statement`.
3. **Evidence-strength ranking** — the ordered scale behind `basis` (unsure-verbal < firm-verbal < third-party-mention < authoritative-doc < non-expiring-authoritative-doc?). Where does it live — on the evidence kind, computed, or a small table? *(Robin: "not sure" — parked.)*
4. **How is a bare assertion represented as evidence?** If a user just says it (no document), is the statement's mere existence the `asserted` floor, or is there a lightweight "asserted-by/when/hedged" evidence stub?
5. **Where exactly does the constitution live and how does it accrue** — `intro` prose only, or `intro` + a machine-readable rules registry? Rule vs backlog split criteria?
6. **Reactive-verification trigger mechanics** — on every ingest, what scopes the "which open statements?" search (by linked entity? by content match?) and how is the human confirm surfaced?

## Proper sequence (Robin: "let's do it in a proper sequence")

```
  1. nested object validation      field_schema gains an object/record token (D9)
     └─ prerequisite; nothing below can validate without it
  2. the statement primitive       nested `statements` field on a subject + its schema
     └─ naming locked first (Q2)
  3. reify in the graph            indexer derives statement nodes + edges (D7) w/
     └─ deterministic identity (D8), basis from evidence
  4. evidence-strength + basis      the ranking (Q3) + basis derivation
  5. reactive verification         ingest a doc → match open statements → upgrade (D2, Q6)
  6. ingestion constitution        accruing global rules rooted in intro (D6, Q5)
```

Each step becomes its own implementation change (own specs/tasks) as its forks resolve. The companies pilot resumes after step ~3–4: `acme`/`contoso-capital` statements migrate straight into the primitive.

## Migration Plan

Exploration only — no build until steps above are proposed individually. The companies pilot (19 clean companies) can proceed independently at any time; `acme`/`contoso-capital` wait for step 3–4.
