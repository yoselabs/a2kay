# graph-index

## REMOVED Requirements

### Requirement: Node title resolves through the kind's label field

**Reason**: This resolved a node's title through the kind's label field and its `name` aliases — read-side compat for the legacy corpus, now rejected. With `title` the single label field on every kind (lean-ontology), the indexer reads `frontmatter.get("title")` directly and correctly for all kinds; no label-field/alias resolution is needed.

**Migration**: None — A2K entities carry `title`; the indexer reads it directly.
