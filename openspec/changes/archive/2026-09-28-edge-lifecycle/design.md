## Context

ADR 0039 records the decision. Two reviewer passes converged on it; the rejected
alternatives are listed there.

## Decisions

- **One table.** A separate `pending_ref` table was considered and rejected: once the key is
  `(source, edge_type, key)` with no NULL, the target is not part of identity, and binding is
  an update of one non-key column. Both designs touch one index per bind.
- **Unbind by clearing, not by re-reading files.** Binding is a pure function of `(key, scope,
  graph)`, so clearing the affected targets and re-running the bind step equals re-deriving
  the sources, with no file I/O. `upsert_node` and `delete_node` own it, so no caller can
  forget it.
- **Structural rows carry a key too.** `contained_in` is keyed by the parent's path; an owner →
  inline item edge by the item's identity. They are written bound; deleting their target
  deletes them (a new parent re-derives `contained_in` from the path).
- **Set semantics.** An edge is a claim, not an occurrence: the same name written twice is one
  row with the first span. Two spellings are two rows (needed to unbind one alias) and one
  backlink.
- **Scope comes from the ontology** as `{(source kind, edge_type): kinds}`, built by the
  indexer; the store imports none. An ontology edit reloads and rebuilds (watcher), which
  re-derives everything, so no targeted rebind is needed.

## Risks

- `node_key` grows by three rows per node (type/id, id, title), rewritten only on change. Measured on the owner's vault (1,916 nodes, read-only into memory): full index 30 s → 35 s, the no-op incremental pass unchanged (~18 s, dominated by the walk — a2kay-bwn), identical edge and waiting counts, zero dangling edges.
