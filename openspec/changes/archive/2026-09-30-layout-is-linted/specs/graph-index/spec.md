## MODIFIED Requirements

### Requirement: Folder/path id is authoritative over the frontmatter id

The system SHALL derive a node's identity by preferring the **`{id}` captured from the file path** (the folder/name) over the frontmatter `id`. The precedence order is: the `{id}` path capture, then the frontmatter `id`, then the `{slug}` capture, then the file stem. The chosen source is **canonicalized** — an all-digit id keys on its unpadded integer form (`085` → `85`) — so a padded folder and a bare-integer frontmatter id are one identity. The folder is the authoritative, human-navigated source of truth; a frontmatter `id` beside it is a second copy that validation reports (ADR 0036). A type whose `file_pattern` captures no `{id}` (keyed by slug/path only) falls through to the frontmatter id, then the slug.

#### Scenario: Folder id wins over a disagreeing frontmatter id

- **GIVEN** a node at `Projects/052-x/README.md` with frontmatter `id: 42`
- **WHEN** it is classified
- **THEN** its identity is `52` (the canonical folder id), not `42` (the frontmatter id)
- **AND** the disagreement is surfaced as an `id_written_twice` finding (per validation-service)

#### Scenario: Numeric identity ignores zero-padding

- **GIVEN** a node in folder `Projects/085-x` with frontmatter `id: 85`
- **WHEN** it is classified
- **THEN** its identity is the canonical `85` (the padded folder and the bare-integer frontmatter id are the same node)

#### Scenario: Slug rename keeps identity; only renumber changes it

- **GIVEN** a node at `Projects/085-a2kay/README.md` with identity `85`
- **WHEN** the folder is renamed out-of-band to `Projects/085-a2kay-engine/` (slug only, `{id}` unchanged) and the vault is reindexed
- **THEN** the node still has id `85` (the `{id}` capture is unchanged, so id-anchored links stay valid)

#### Scenario: Frontmatter id used when the pattern captures no path id

- **GIVEN** a type whose `file_pattern` captures no `{id}` but whose file has a frontmatter `id`
- **WHEN** it is classified
- **THEN** its id is taken from the frontmatter id (then slug), canonicalized

