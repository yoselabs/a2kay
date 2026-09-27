## Why

Claims and their evidence are ontology, yet the engine hard-codes them: `supports_statements`
injects a fixed `statements` field, `STATEMENT_RELATIONS` names four edge types, `default_strength`
is a one-field default, and `basis` is computed and stored by the indexer from a fixed
`STRENGTH_TIERS` ladder. About 30 sites in 9 modules know these words. The ontology cannot say
"this field is a link", "each item of this list is a node" or "this field has a default", so the
engine says it instead (ADR 0038).

## What Changes

- **BREAKING** Field types `link[<kind>|any]`, `list[link[<kind>|any]]`, `list[<inline kind>]`,
  `enum[a < b < c]`; a field may declare `default`.
- **BREAKING** A kind may be `storage: inline` with a `key` field; it has no file of its own. Its
  items live in an owner's frontmatter and are indexed as nodes owned by that entity.
- `statement` becomes a core kind (inline, key `content`); kinds declare
  `statements: list[statement]`. The packs' `supports_statements` / `default_strength` become a
  `statements` field and a `strength` field with a `default`.
- **BREAKING** Link values are written `[[target]]`; a bare value, or a target of the wrong kind,
  is refused on write (`link_format`, `link_target`).
- **BREAKING** Edges are named after their field: `has_statement`→`statements`,
  `about`→`link`, `supported_by`→`evidence`.
- **BREAKING** `basis` is no longer stored. Evidence verification decides "open" from edges.
- `supports_statements` and `default_strength` are meta-schema findings naming their replacement.

## Capabilities

### Modified Capabilities

- `ontology-engine`: link, inline-kind and ordered-enum field types; field defaults; inline kinds;
  `statement` as a core kind; the statements flag is removed.
- `graph-index`: edges from declared link fields and inline items, named after the field; field
  defaults as node properties; no stored basis; no strength canonicalisation.
- `validation-service`: `link_format` and `link_target` checks.
- `evidence-verification`: "open" is computed from `evidence` edges, not a `basis` property.

## Impact

- Graph schema: one migration step forces a full re-derivation.
- Wire: edge type names change; `statement` nodes no longer carry `basis`.
- Packs: `kernel` and `k` ontology files rewritten to the new keys.
- No vault data migration: no entity in the owner's vault uses `statements`.
