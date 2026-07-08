## Context

Parent sequence `structured-knowledge-ingestion`, step 4 ("evidence-strength +
basis"). Step 3 laid the `supported_by` edges through the pending→resolve path;
this step gives them meaning. The parent design decides the *what* (D1 basis not
confidence, best-evidence-wins; D3 strength lives on evidence entities, not the
statement; D7 basis is derived at index time). Its Open Question Q3 — *where the
strength ranking lives* — was parked ("Robin: not sure") and is resolved here.

## Goals / Non-Goals

**Goals**
- A ranked strength scale and a deterministic `basis = max(strength over resolved
  evidence)`, floor `asserted`, recomputed on reindex.
- Strength un-fakeable by the statement: it is a property of the *evidence* node
  (kind default, optionally overridden on the evidence), never authored on the
  statement.

**Non-Goals**
- Targeted, incremental on-ingest re-verification (evidence file lands → upgrade
  only the statements it supports, without a full reindex) — that is step 5.
- A verification-strategy library (how to *prove* a claim) — future.
- Materiality/importance — a separate axis (parent Non-Goals).
- Surfacing `basis` in a rich query/describe UI beyond storing + round-trip — a
  minimal read accessor is in scope; presentation is later.

## Decisions

**D1. The scale — `corroborated < documented`, with `asserted` as the basis floor.**
Two evidence tiers plus an evidenceless floor. `asserted` = a statement with no
resolved evidence (pure say-so). `corroborated` = a non-authoritative source (a
verbal/third-party mention). `documented` = an authoritative source document.
Stored as free text, ranked by `core/basis.py::STRENGTH_TIERS =
("asserted", "corroborated", "documented")` (ascending). `asserted` is valid as a
basis value but is the weakest evidence-strength (contributes nothing above floor).

**D2. Strength = kind default, overridden by an authored `strength:` field.**
Resolution order for any node's strength: (1) an authored `strength` field on the
entity if present and a known tier; else (2) its kind's `default_strength` if
declared; else (3) none. This honors parent-D3 ("the evidence knows it is a
non-expiring scan") with zero mandatory authoring — an `artifact` is `documented`
by kind default; a weak artifact can author `strength: corroborated`. Rejected
alternatives: *kind-default-only* (can't distinguish a notarized doc from a rough
draft), *presence-only binary* (drops the middle tier D1 wants).

**D3. `strength` is a canonicalized generic property (no new schema).** Built on
`generic-node-properties`'s `node_prop` store. In pass 1 the indexer resolves each
node's effective strength — authored `strength` if a known tier, else the kind's
`default_strength`, else none — and `set_prop`s it as the `strength` property. This
canonicalizes: a kind default (e.g. `artifact` ⇒ `documented`) surfaces as a queryable
`strength` prop even though it was never authored, and basis derivation is a plain
lookup of a `supported_by` target's `strength` prop. An out-of-tier authored value is
left as the raw auto-projected prop and simply ignored by basis (unknown token).

**D4. `basis` is a derived property on statement nodes (no new schema).**
`basis = basis_from_strengths(strength of each resolved supported_by target)`, i.e. the
strongest tier or `asserted` when there is no resolved evidence. Computed in the edge
pass (pass 2), where `supported_by` targets are resolved, then written via
`set_prop(stmt_uri, "basis", …)`. Always written (including the `asserted` floor) so it
is explicit and queryable. Only statement nodes get a `basis` prop.

**D5. Reactivity is reindex-driven, not incremental (step-4 boundary).** Because
strength+basis are recomputed whenever a subject is reindexed, a full reindex after
an evidence file lands upgrades the affected statements automatically — the
`files canonical, graph derived` law. Step 4 does **not** add an on-ingest trigger
that upgrades a subject when *its evidence* (a different file) changes; that
targeted reactivity is step 5. Documented here so the boundary is explicit, not a
gap.

**D6. `default_strength` is an optional kind property; only `artifact` declares it.**
Added to the meta-schema as an optional enum (`corroborated`/`documented`), parsed
by the ontology codec into `EntityType.default_strength`. Only `artifact`
(`source_role: source` — a document/scan) declares `documented` now. Person/company
defaults are an ontology decision deferred (not guessed in code); the override keeps
the full range reachable meanwhile.

## Risks / Trade-offs

- **[Coarse defaults]** only `artifact` is pre-ranked; other evidence needs an
  authored override to exceed `asserted`. Accepted: honest under-claiming beats a
  guessed default that over-grades. Kinds gain defaults as the ontology matures.
- **[Reindex-only reactivity]** an evidence file landing does not upgrade basis
  until the *subject* is reindexed. Bounded to step 4 by D5; step 5 closes it.
- **[Strength as free text]** an authored `strength:` outside the known tiers is
  ignored (treated as no override) rather than erroring. Keeps the indexer
  crash-free (mirrors step-3 defensive parsing); validation can warn later.

## Migration Plan

No graph schema change — `strength`/`basis` are generic `node_prop` rows
(`generic-node-properties`), populated on reindex. The companies pilot's
`acme`/`contoso-capital` statements gain real basis on their next index once step 4
lands.

## Open Questions

- Person/company/other kind `default_strength` values — deferred to an ontology
  pass (D6), not blocking.
- Whether an authored out-of-tier `strength` should warn in validation — deferred
  (D-risk), out of scope for the index path.
