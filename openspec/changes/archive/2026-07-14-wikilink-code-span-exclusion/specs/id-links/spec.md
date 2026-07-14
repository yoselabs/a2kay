# id-links

## ADDED Requirements

### Requirement: Code-span wikilinks are excluded from body link extraction

A `[[wikilink]]` occurring inside a code span — an inline code span (`` `…` ``) or a fenced code
block (```` ``` ```` or `~~~`) — SHALL NOT be extracted as a link. It is a syntax example, not a
reference, so it produces no edge, no pending ref, and no broken-ref finding. Body link extraction
is shared by the graph indexer (edge extraction) and the validation service (ref checks) through a
single code-span-aware scan, so both agree. Wikilinks outside code spans are extracted exactly as
before; frontmatter relation values are unaffected (frontmatter is not markdown-rendered).

#### Scenario: An inline-code wikilink is not a link

- **GIVEN** an entity body containing the text ``the convention is `[[me]]` / `[[Me]]` `` and no
  entity resolving to `me`
- **WHEN** the vault is indexed and `graph.broken_refs()` / `graph.validate_vault()` run
- **THEN** no edge, no pending ref, and no broken-ref finding is produced for `[[me]]` or `[[Me]]`

#### Scenario: A fenced-code wikilink is not a link

- **GIVEN** a body with a fenced block containing `[[example]]` and a real `[[project/136]]` in prose
  outside the block, where `project/136` exists
- **WHEN** the vault is indexed
- **THEN** an edge is created for `[[project/136]]` and none for `[[example]]`

#### Scenario: A real wikilink next to a code example still resolves

- **GIVEN** a body ``rewrites every `[[link]]` when renaming [[person/56]]`` where `person/56` exists
- **WHEN** the vault is indexed
- **THEN** a link edge to `person/56` is created and the code-span `[[link]]` is ignored
