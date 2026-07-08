# Evidence strength + derived basis

## Why

Step 3 (`reify-statements`) reified each `statements[]` entry into a fileless
graph node with `has_statement` / `about` / `supported_by` edges, but it deferred
the epistemics: a reified statement carries no `basis`, so a say-so assertion and
a contract-backed finding are today indistinguishable in the graph. The parent
sequence (`structured-knowledge-ingestion`, D1) calls for **honest, un-fakeable
basis**: a statement's standing must be *derived from its evidence*, never
author-declared. Step 4 is the ranking (Q3) + the derivation.

## What Changes

- **A ranked evidence-strength scale** — `corroborated < documented` — with a
  basis floor of `asserted` (no evidence). Each ontology kind may declare a
  `default_strength`; an evidence entity may override it with an authored
  `strength:` field (kind-default-plus-override, per the step-4 decision).
- **`strength` becomes a canonicalized node property.** Built on the generic
  `node_prop` store (`generic-node-properties`) — no new schema. At index time each
  node's effective strength is resolved (authored `strength` if a known tier wins,
  else its kind's `default_strength`, else none) and written as the `strength`
  property, so a kind default surfaces as a queryable prop, not just the raw
  authored value.
- **`basis` is a derived property on each statement node**, the **max strength over
  its resolved `supported_by` evidence**, floor `asserted`, written via `set_prop`.
  Pending (unresolved) evidence contributes nothing — so a full reindex after
  evidence lands upgrades basis for free (`files canonical, graph derived`).
  Targeted on-ingest upgrade is step 5, not here.
- **`artifact` declares `default_strength: documented`** (it is a source
  document/scan by definition). Other kinds declare none for now; the middle
  `corroborated` tier stays reachable via an authored `strength:` override or a
  future kind default.
- **No graph schema change** — `strength`/`basis` ride the generic `node_prop`
  table, queryable via `query(where={basis: "documented"})` with zero engine churn.

## Impact

- Depends on `generic-node-properties` (the `node_prop` store + `set_prop`).
- Affected specs: `graph-index` (strength canonicalization + basis derivation on
  reified statements), `ontology-packs` (new optional `default_strength` on a kind,
  `strength` field on evidence kinds).
- Affected code: `core/schema.py` + `core/meta_schema.py` + `services/ontology_store.py`
  (declare/parse `default_strength`), a new `core/basis.py` (the ranked scale +
  `basis_from_strengths`), `services/graph_indexer.py` (canonicalize strength per node,
  derive basis per statement via `set_prop`),
  `bootstrap/packs/kernel/ontology/artifact.yml` (`default_strength: documented`).
- No change to the authored `statements` shape (still `content` / `link` /
  `evidence`); `basis` remains never-authored, now actually computed. No graph
  schema migration.
