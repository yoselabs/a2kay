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
- **`strength` becomes a derived node property.** At index time every node's
  strength is resolved (authored `strength` wins, else its kind's
  `default_strength`, else none) and stored on the node.
- **`basis` is derived on each statement node** as the **max strength over its
  resolved `supported_by` evidence**, floor `asserted`. Pending (unresolved)
  evidence contributes nothing — so a full reindex after evidence lands upgrades
  basis for free (`files canonical, graph derived`). Targeted on-ingest upgrade is
  step 5, not here.
- **`artifact` declares `default_strength: documented`** (it is a source
  document/scan by definition). Other kinds declare none for now; the middle
  `corroborated` tier stays reachable via an authored `strength:` override or a
  future kind default.
- **Schema v9**: two nullable node columns — `strength` (any node) and `basis`
  (statement nodes).

## Impact

- Affected specs: `graph-index` (basis/strength derivation on reified statements),
  `ontology-packs` (new optional `default_strength` on a kind, `strength` field on
  evidence kinds).
- Affected code: `core/schema.py` + `core/meta_schema.py` + `services/ontology_store.py`
  (declare/parse `default_strength`), a new `core/basis.py` (the ranked scale +
  `basis_from_strengths`), `services/graph_store.py` (v9 columns + accessors),
  `services/graph_indexer.py` (resolve strength per node, derive basis per statement),
  `bootstrap/packs/kernel/ontology/artifact.yml` (`default_strength: documented`).
- No change to the authored `statements` shape (still `content` / `link` /
  `evidence`); `basis` remains never-authored, now actually computed.
