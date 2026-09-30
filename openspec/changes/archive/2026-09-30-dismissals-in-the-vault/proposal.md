## Why

A dismissed evidence proposal is a human decision, and today it is stored only in the
`evidence_proposal` table of the graph sidecar (a2kay-3ok). The vault files are not the whole
truth: a lost or rebuilt graph database forgets every dismissal, and the matcher offers the
rejected pairs again. The table is exempted from reindex only to protect that one column.

## What Changes

- The core `statement` kind gains `rejected_evidence` (`list[link[any]]`). Dismissing a proposal
  appends the evidence as a link to that list on the statement item, in the subject entity's
  file, through the entity store, and reindexes that file.
- The indexer turns the field into `rejected_evidence` edges like any link field. The matcher does
  not propose a pair with such an edge, and the pending queue omits it.
- The `evidence_proposal` table holds only pending matches. Its `status` column and the
  `dismissed` state are removed (graph schema v16). Losing the table loses nothing a matching run
  cannot rebuild.
- A rejection travels with the statement item, so editing the statement's `content` keeps it.

## Capabilities

### Modified Capabilities

- `evidence-verification`: a dismissal is written to the vault; the queue is rebuildable.
- `ontology-engine`: `statement` gains `rejected_evidence`.

## Impact

- `admin.dismiss_evidence_proposal` becomes a vault write (CLI-only, as before). Result shape
  unchanged.
- No dismissals exist in any local graph database today (checked 2026-09-30), so no data moves.
