## Context

Owner input: docs/design/ontology-relations.md §2 (the relation model). The decisions in
this change override that draft where they differ. Base fields are merged into every kind by
`core/schema.inherit_fields` (a kind's own declaration of the same name wins) and marked
`inherited`; validation's undeclared-field check also reads `base`.

## Goals / Non-Goals

**Goals:** one spelling per relation across the bundled kinds; generic relations available on
every kind without each kind declaring them; the graph sees them.

**Non-Goals:** migrating values in an existing vault; `core/ontology/ask.yml` (a core kind
with its own `about`, left as is); typed targets for `derived_from` (it is `link[any]`).

## Decisions

- **D1. Base link fields are edges.** `_index_edges_for` skipped any `inherited` field so that
  `extra` never became an edge. It now skips an inherited field only when it is not a link
  field. `extra` is `object`, so it still never becomes an edge; a wikilink inside an inherited
  string (`aliases`) still does not become a `references` edge. `link_scopes` needs no change:
  `link[any]` has no scope entry and binds in every kind.
- **D2. A kind drops its own `about` when it equals base.** claim, signal, question, capture,
  artifact, register_item. A kind keeps an own declaration only when it differs (none do).
- **D3. The concluding entity lists what it rests on.** `evidence` / `counter_evidence` on
  claim, option and decision (decision has no `counter_evidence`). Evidence targets stay typed
  (`link[claim]` on option and decision).
- **D4. Signal provenance is `derived_from`.** The signal's own `evidence`
  (`list[link[source|call|artifact]]`) is removed. Accepted cost: the target-kind check is lost.
- **D5. A refuted claim requires `counter_evidence`.** `refuted_by` duplicated it.
- **D6. Unordered enum spelling.** Company `relationship` is `type: string` + `enum: [...]`:
  the type grammar's `enum[...]` token is ordered (`a < b`) and a comma list does not parse.

## Risks / Trade-offs

- An installed vault's kind files are its own; until the packs are reinstalled the old names
  stay valid there, and after reinstall entities still carrying them are refused on write
  (`undeclared_field`). → A separate vault migration moves the values.
- `derived_from` is also the name of a find row's attribute (the entity holding an inline
  item) and a node column. Different layers, no collision in storage or `where`, but the same
  word means two things on the wire.
- `related` is also a find `match` tier name. Same note.
