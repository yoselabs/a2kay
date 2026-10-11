---
id: 0039
title: An edge is a reference as written; binding only sets its target
statement: An edge is one reference as written, keyed by (source, edge_type, key); origin never changes; binding only sets target_uri; node changes unbind affected references; links bind among accepted kinds.
concerns: [node-model]
status: accepted
decided_by: Alex
updated: 2026-09-27
---

# 0039 — An edge is a reference as written; binding only sets its target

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

## History

- 2026-09-27: decided (Alex, architecture review candidate 7; converged over three rounds with a second reviewer).
