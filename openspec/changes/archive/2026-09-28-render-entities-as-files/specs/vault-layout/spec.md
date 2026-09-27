## ADDED Requirements

### Requirement: The file storage is the one reader of a kind's layout

How an entity is laid out as files — its folder, its file name, zero-padding, a `{n}`
position, and whether its id is written in the name or in frontmatter — SHALL be decided
by the file storage alone. A kind's `file_pattern` and `shape` SHALL remain authored keys in
its ontology file and SHALL be read only by the file storage.

The file storage SHALL answer, for a vault-relative path and its frontmatter, which entity
the file is (type, id, address), by one rule. Every module that walks vault files — the
graph indexer, the search index, the reconciler, the sync gate, the validation gate and
migration provenance — SHALL obtain entities from the file storage rather than matching
patterns or parsing frontmatter itself.

#### Scenario: Sync and the graph name a file the same way

- **GIVEN** a dirty file `Projects/085-acme/README.md` that the graph has not indexed yet
- **WHEN** sync resolves the entity it belongs to
- **THEN** it is project `85`, the same entity the indexer produces for that file

#### Scenario: A walker cannot bypass the rule

- **GIVEN** the import contracts
- **WHEN** a module outside the file storage imports the pattern engine
- **THEN** the architecture check fails
