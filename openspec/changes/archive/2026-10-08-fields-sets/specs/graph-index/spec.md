## MODIFIED Requirements

### Requirement: Inline items become owned nodes

For each item of a `list[<inline kind>]` or `set[<inline kind>]` field, the graph indexer SHALL derive one node with
`type` equal to the inline kind, `title` equal to the item's `key` value, `path` null, and
`derived_from` equal to the owning entity. The item's scalar fields SHALL be its properties. An
item with no non-empty `key` value SHALL be skipped. The node is derived, never authored, and is
fully re-derived on `admin.reindex`.

#### Scenario: A person's statements each become a node

- **GIVEN** a person whose `statements` holds two items with `content` "Robin works at Acme" and
  "Robin speaks Turkish"
- **WHEN** the vault is indexed
- **THEN** two nodes exist with `type="statement"`, `title` equal to each `content`, `path` null
