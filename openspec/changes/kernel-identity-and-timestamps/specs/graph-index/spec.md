## ADDED Requirements

### Requirement: The node index carries aliases and legal_name for resolution

The graph indexer SHALL load an entity's `legal_name` and each of its `aliases` from frontmatter into a generic resolution-key index, so each is independently matchable by equality. These are resolution keys, NOT per-field node columns — the field's canonical home is the entity frontmatter; the index is only what link resolution consults, and it is keyed generically (not field-named) so new identity strings never require a schema change. The index is rebuilt with the node on every upsert (replace-all). A reindex over a vault whose entities carry these fields MUST make every value resolvable; an entity without them indexes exactly as before (no keys added).

#### Scenario: Aliases and legal_name are indexed as resolution keys

- **GIVEN** a company entity with `title: Acme`, `legal_name: "Acme Solutions"`, `aliases: ["Acme Co", "AC"]`
- **WHEN** the vault is indexed
- **THEN** the node is resolvable by `Acme`, `Acme Solutions`, `Acme Co`, and `AC`

#### Scenario: Absent identity fields index cleanly

- **GIVEN** a note entity with only `id` and `title`
- **WHEN** the vault is indexed
- **THEN** the node carries no aliases and an empty `legal_name`
- **AND** it remains resolvable by `id` and `title` as before
