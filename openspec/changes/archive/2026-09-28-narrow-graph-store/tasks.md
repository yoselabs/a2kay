## 1. Dead surface
- [x] 1.1 Delete `resolution_keys_for`, `list_pending_for`, `promote_pending`, `resolve_pending` and the two `RefResolver` methods; `pending_link_texts`, `bind_pending` and `container_at_path` turned out to be internal helpers of the live binding path, so they became private instead

## 2. Feature SQL leaves storage
- [x] 2.1 `schema_suggestions.MentionClusters` returns `MentionCluster`; graph router maps it
- [x] 2.2 Strength rollup moves to `graph_statement_index`
- [x] 2.3 `EvidenceProposalStore` built in `app`, injected; `GraphStore.proposals` deleted

## 3. Narrow interfaces
- [x] 3.1 `GraphReads`, `GraphWrites`; read-only callers annotated `GraphReads`
- [x] 3.2 `props_for` returns `{key: [values]}` (a list field is one row per element; a flat mapping would drop values); `Retrieval` docstring narrowed

## 4. Done
- [x] 4.1 `openspec validate narrow-graph-store --strict`; `make check`
