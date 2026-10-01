## Why

A kind's `fields:` are advisory today: the field schema accepts any extra key, so every one of
kay-vault's 1218 entities carries keys its kind never declared — migration leftovers (`of`,
`opened`, `sources_note`), duplicates (`kind`, `name`), real data nobody declared (`statements` on
139 decisions, which is therefore never indexed) and free-form rows (health registers). An agent
can write any key and nothing objects, so a key the ontology does not support looks like data
(Alex, 2026-09-30: "we should not allow AI agents to write fields which do not exist").

The ontology also spells relations two ways. `required_relations`/`allowed_relations` list the
kinds a parent contains, and one-way-to-store-children made those children files only; the one
remaining non-child relation (`person → profile`) is what a link field already is. And a link can
name one kind or `any`, so "a company or a person" cannot be said.

## What Changes

- **A base kind.** `core/ontology/base.yml` declares fields every kind inherits. It holds one:
  `extra: object`, where any key may be stored — migration provenance, per-entity data a kind has
  no field for. Nothing in `extra` is indexed as an edge.
- **`undeclared_field` (block).** A frontmatter key that is neither a field of the kind (own or
  inherited) nor a server-owned key is refused on write and reported by the doctor. Server-owned
  keys (`type`, `id`, `created`, `updated`, `parent`, `attachments`, `projection`,
  `projection_status`) stay exempt until `entity-is-fields-and-meta` moves them to `meta`.
- **`children:` replaces `required_relations`/`allowed_relations`.** A kind lists the kinds it
  contains with a cardinality: `children: {timeline: "1", decision: "0..n"}`. A relation that is
  not a child is a link field. The old keys are meta-schema findings naming the replacement.
- **Union links.** `link[company|person]` and `list[link[project|stage]]` accept any of the named
  kinds; resolution is narrowed to them and `link_target` checks against them.

## Capabilities

### Modified Capabilities

- `ontology-engine`: base kind, `children:`, union links.
- `validation-service`: `undeclared_field`.

## Impact

- Packs: every `required_relations`/`allowed_relations` block becomes `children:`; `person →
  profile` becomes a `profile: link[profile]` field.
- kay-vault reports every undeclared key once this lands; `vault-kind-fields` (the next change)
  declares, moves or drops them.
- Order: after a2kay-dhl moves `statement` to the kernel pack.
