## ADDED Requirements

### Requirement: Frontmatter id is authoritative over the path-captured id

The system SHALL derive a node's identity by preferring the **frontmatter `id`** over the id captured from the file path. The precedence order is: frontmatter `id`, then the `{id}` path capture, then the `{slug}` capture, then the file stem. A node that carries a frontmatter `id` therefore keeps its identity across an out-of-band folder rename (the path changes, the id does not), and re-indexing recognizes it as the same node. A node without a frontmatter `id` (a light kind keyed purely by path) is unaffected and still derives its id from the path.

#### Scenario: Out-of-band folder rename preserves identity

- **GIVEN** a node at `Projects/152-x/README.md` with frontmatter `id: 152`
- **WHEN** the folder is renamed out-of-band to `Projects/153-x/` and the vault is reindexed
- **THEN** the node still has id `152` (from frontmatter), not `153` (from the new path)

#### Scenario: Path-derived id still works without frontmatter id

- **GIVEN** a light-kind file whose frontmatter has no `id` and whose pattern captures `{id}` from the path
- **WHEN** it is classified
- **THEN** its id is taken from the path capture (unchanged behavior)
