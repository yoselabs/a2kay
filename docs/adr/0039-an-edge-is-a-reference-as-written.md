# ADR 0039 — An edge is a reference as written; binding only sets its target

**Date:** 2026-09-27
**Status:** Accepted (Alex, architecture review candidate 7; converged over three rounds with a second reviewer)
**Y-statement:** In the context of a graph `edge` table whose `origin` meant both "bound yet?" and "how it was made", whose UNIQUE key held a NULL on every row, and whose binding overwrote the text a link was written with — facing duplicate edges for two spellings of one target, links left bound to deleted nodes, links left bound after a namesake made them ambiguous (so incremental indexing disagreed with a rebuild), and `link[company]` fields matched against every kind — we decided that **an edge is one reference as written, identified by `(source, edge_type, key)`**, where `key` is what it names in the form resolution compares; that **`origin` says how the edge was made and never changes**; that **binding sets `target_uri` and unbinding clears it, nothing else**; that **a node which appears, disappears or changes what it answers to unbinds every reference that could now bind differently**, and the same pass binds them again; and that **a link field binds only among the kinds it accepts** — accepting one full re-derivation on upgrade and three more `node_key` rows per node, because binding is then a pure function of the files, the ontology and the graph as it is now.

## Decision

1. `edge(source_uri, edge_type, key, text, origin, target_uri, source_span)`, UNIQUE `(source_uri, edge_type, key)`, every part set. `origin ∈ {wikilink, frontmatter_ref, contained_in, derived}`. A waiting reference has no `target_uri`. `authored`, `confidence` and `target_name_text` are gone.
2. `core.uri.resolution_key` normalizes what a link names; `core.uri.node_keys` gives what a node answers to (`type/id`, id, title, aliases, legal name) through the same function. `node_key` stores them; `resolve` is one lookup on it.
3. `upsert_node` (when a node's keys change, including when it is new) and `delete_node` clear the target of every written reference bound to that node or naming one of its old or new keys. `delete_node` drops structural edges pointing at it. The pass's bind step then binds whatever has exactly one match.
4. The indexer builds `{(source kind, edge_type): kinds}` from the ontology and hands it to the bind step; the store imports no ontology.
5. An edge is a claim, not an occurrence: a name written twice is one row. Backlinks, walks and node queries report a linked pair once.

## Rejected

- **A separate table for waiting references.** Once the target is out of the key, it only moves rows between tables; both designs touch one index per bind.
- **Unbinding by re-reading the source files.** Binding is a pure function of `(key, scope, graph)`, so clearing the target and re-binding is the same result with no file I/O.
- **Naming folder-nesting edges after the children relation.** No field declares them, and every consumer reads `contained_in`.
- **A node column for the parent.** It would dangle on deletion exactly as edges did.
- **Case-insensitive titles and edge properties.** Later, each with its own trigger; nothing in this schema blocks them.
