## Why

Step 2 gave subject entities a validated `statements:` field, but those statements are
inert data trapped in one file's frontmatter — you cannot ask the graph "what is
claimed about Robin?" or "what does this contract verify?". Design D4/D7 require that a
statement's `link` and `evidence` become real edges so those become graph queries, and
D8 requires the derived statement node to have a deterministic, reindex-stable identity.
This is the point where "a claim is really an edge" (Robin) becomes true.

## What Changes

- The graph indexer derives, for every entry in a subject's `statements:` field, a
  **fileless `statement` node** plus its edges:
  - `subject ──has_statement──▶ ⟦stmt⟧` (structural, `origin=derived`)
  - `⟦stmt⟧ ──about──▶ link` (the interconnected object entity)
  - `⟦stmt⟧ ──supported_by──▶ evidence[*]` (the supporting source entities)
- The statement node's identity is a **deterministic function of `(subject uri, content)`**
  (D8), so a re-projection never orphans or duplicates, and content edits produce a new
  (correct) identity.
- `about`/`supported_by` targets route through the existing **pending → resolve → promote**
  path, so evidence that does not exist yet is recorded as a pending edge and auto-binds
  when the evidence entity later lands. This is the substrate step 5 (reactive
  verification) builds on — no new resolution machinery.
- A subject's previously-derived statement nodes are **owner-scoped cleaned** before
  re-derivation (a new `derived_from` node column), so editing or removing a statement
  leaves no orphan node or edge. Graph stays fully rebuildable and consistent (D8).
- Derived nodes are **never link-resolution targets** (a statement's `content` as `title`
  must not accidentally satisfy a `[[wikilink]]`).

Out of scope (later steps, unchanged here): `basis` derivation from evidence strength
(step 4), the reactive-verification matching/confirm UX (step 5), the ingestion
constitution (step 6), and migrating `acme`/`contoso-capital`'s real claims (waits for
step 3–4).

## Capabilities

### New Capabilities

_None._ Statement reification is a new behavior of the existing graph indexer, not a new
capability surface.

### Modified Capabilities

- `graph-index`: the indexer gains statement-node reification (new node type `statement`
  with deterministic identity, three new edge types, owner-scoped cleanup, and
  derived-node exclusion from link resolution).

## Impact

- **Code**: `services/graph_indexer.py` (derive statement nodes/edges per subject),
  `services/graph_store.py` (add `derived_from` column + schema bump v7→v8; owner-scoped
  node delete; exclude derived nodes from `resolve`), `core/uri.py` if the `statement`
  synthetic URI needs a builder.
- **Data**: graph sidecar schema migrates in place (guarded `ADD COLUMN`, mirroring the
  `content_hash`/`projection_status` precedent); no vault files change; a reindex
  re-derives everything.
- **Downstream**: `graph.query`/`backlinks`/`walk` immediately see statement nodes and
  the new edge types; step 4 will read `supported_by` edges to compute `basis`.
