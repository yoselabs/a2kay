# ingestion-constitution Specification

## Purpose
`.a2kay/constitution.md` is the home for cross-cutting ingestion judgment — the prose rules about how to read a source that no schema can express. Each top-level heading names a scope (the literal `global`, or a field name), and a read service parses the file into global plus scoped sections for whoever is ingesting. The file is indexer-skipped: never in the graph, never in search, never in stats, never an ontology entity. Bootstrap seeds it and will not overwrite a live one.

## Requirements

### Requirement: The ingestion constitution is a scope-keyed prose artifact

The system SHALL treat `.a2kay/constitution.md` as the home for cross-cutting ingestion
judgment rules. The file is markdown; each top-level `##` heading names a **scope**: the
literal `global`, or a field name (e.g. `statements`, `strength`). The body under a
heading is free prose holding one or more rules. The file is indexer-skipped (like
`*.distilled.md` and `.a2kay/feedback/`): it MUST NOT be indexed into the graph or search,
MUST NOT appear in `stats`, and MUST NOT be treated as an ontology entity. It is
git-committed and human-authored; the system never auto-mutates it.

#### Scenario: constitution file is not indexed as an entity

- **GIVEN** `.a2kay/constitution.md` exists in the vault
- **WHEN** the vault is reindexed
- **THEN** no graph node is created for the constitution file
- **AND** it does not appear in `stats` node counts

### Requirement: A read service parses the constitution into global plus scoped sections

The system SHALL provide a read-only service that parses `.a2kay/constitution.md` into its
`global` section body and a map of `{scope_heading: body}` for each non-`global` `##`
section. The service is stateless — it re-reads the file per call and derives nothing.
When the file is absent it SHALL return an empty result (no error). Headings other than
`global` are matched verbatim against field names by consumers; the parser does not
validate that a heading corresponds to a real field.

#### Scenario: parse splits global from scoped sections

- **GIVEN** `.a2kay/constitution.md` contains a `## global` section and a `## statements`
  section
- **WHEN** the constitution is parsed
- **THEN** the result exposes the `global` body separately
- **AND** the result maps `statements` to its section body

#### Scenario: absent file parses to empty

- **WHEN** `.a2kay/constitution.md` does not exist
- **THEN** the parse result is empty
- **AND** no error is raised

### Requirement: Bootstrap seeds the constitution without overwriting a live one

A bootstrap pack MAY ship a `constitution.md` seed. `install_bootstrap` SHALL copy it to
`.a2kay/constitution.md` using the same skip-if-exists rule as other pack payload: an
existing file is skipped (never overwritten) unless `force=True`. Across a pack `extends`
chain, a later pack's seed overrides an earlier one in the copy plan (consistent with
the ontology payload). When no pack in the chain ships a seed, no constitution file
is created (the surfaces treat its absence as null).

#### Scenario: seed installed into a fresh vault

- **GIVEN** a pack ships a `constitution.md` seed
- **AND** the target vault has no `.a2kay/constitution.md`
- **WHEN** `install_bootstrap` runs for that pack
- **THEN** `.a2kay/constitution.md` is created from the seed
- **AND** the copied path is reported in the install result

#### Scenario: existing constitution is preserved

- **GIVEN** the target vault already has a `.a2kay/constitution.md`
- **WHEN** `install_bootstrap` runs without `force`
- **THEN** the existing file is left unchanged
- **AND** the path is reported as skipped

### Requirement: The seeded constitution carries the pilot's statement rules

The shipped constitution seed SHALL include a `## global` section (may be an empty
placeholder) and a `## statements` section stating, at minimum, the two rules the
companies pilot froze: (1) a source's stated confidence never becomes `basis` — it folds
into `content` prose as tone, and `basis` derives only from resolved evidence; (2) a
temporal qualifier folds into `content` until a structured temporal field exists.

#### Scenario: seed contains the statements scope with both rules

- **WHEN** the shipped constitution seed is parsed
- **THEN** it exposes a `statements` scope section
- **AND** that section states confidence does not become basis
- **AND** that section states a temporal qualifier folds into content

### Requirement: The owner's CLI replaces the constitution

`ontology constitution_set(body)` SHALL be on the CLI surface only, SHALL replace
`.a2kay/constitution.md` with `body` inside the vault write scope, so the change is committed
like any vault write, and SHALL return `changed`, false when `body` equals the stored text, in
which case nothing is written. A vault with no constitution path SHALL refuse it.

#### Scenario: A new rule is written and committed

- **WHEN** `constitution_set(body=<text with a new rule>)` is called from the CLI
- **THEN** `.a2kay/constitution.md` holds that text and the result says `changed: true`

#### Scenario: The same text again changes nothing

- **WHEN** it is called again with the same body
- **THEN** the result says `changed: false`
