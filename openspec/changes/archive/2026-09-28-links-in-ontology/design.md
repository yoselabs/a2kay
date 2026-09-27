## Context

ADR 0038 records the decision. This file records how the engine carries it.

## Decisions

### D1 — One grammar for field types, parsed once

`FieldSpec` keeps the authored `type` string and exposes parsed facts: `link_target` (a kind name,
`"any"`, or `None`), `is_list`, `node_kind` (an inline kind, or `None`), `enum_order` (for
`enum[a < b < c]`). Every consumer reads these instead of matching strings.

### D2 — Inline kinds live beside the kinds, not among them

`OntologyStore` loads a `storage: inline` definition into `inline_kinds`, not `schemas`, so every
loop over file kinds (placement, identity, intro's type menu, composition) is untouched. At load a
`list[<inline kind>]` field is expanded in memory: it carries the inline kind's `fields`, `key`
and `node_kind`. Validation, the indexer and search read the expanded field and never look the
inline kind up. The expansion is dropped when a kind is written back.

### D3 — Identity of an inline item

`id` when the item authors one, else its `key` value; the node uri hashes owner uri and that value
(the existing `statement_uri` digest, so a claim without `id` keeps its uri). Items with the same
identity on one owner collapse to one node.

### D4 — Indexing

For each declared link field, each value is an edge named after the field, `authored="wikilink"`
for `[[x]]`, `authored="ref"` for a bare value found in an old file. For each inline-kind field,
each well-formed item is a node (`type` = the inline kind, `title` = key value,
`derived_from` = owner, scalar fields as properties), an owner → item edge named after the field
(`origin="derived"`), and the item's own link fields as edges from the item. A field `default`
is recorded as the node property when the entity leaves the field out.

### D5 — Strict links, tolerant reader

`link_format` (block): a link field value not written `[[…]]`. `link_target` (block): a value
that resolves to an entity whose kind the field does not accept. Both run in `validate_entity`,
so every write path refuses; the indexer still reads what old files hold.

### D6 — Migration

A graph schema step clears every node's `content_hash`, so the next incremental pass re-derives
every entity: renamed edges replace the old ones and `basis` properties go with their nodes.

## Risks

- An agent that queried `supported_by` or `basis` gets nothing. Intro and the constitution name
  the new edges and the reading rule.
