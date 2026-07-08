## MODIFIED Requirements

### Requirement: intro assembles an IMA-style multi-module manifest

`intro` SHALL assemble its result from existing sources only — it MUST NOT
introduce new persisted state. The default section taxonomy SHALL be: `copilot`
(from `.a2kay/prompt.md`), `user` (from `Profile/me.md` plus
`Profile/me.distilled.md` when present), `memory` (recently-touched entities /
active focus), `skills` (the `.a2kay/skills/` index), `ontology` (each
registered type with its `file_pattern`, summarized to one line), `where_to_look`
(derived from type `file_pattern`s), `stats` (node count per type and total
broken_refs), and `constitution` (the ingestion constitution's `global` rules
plus the list of its non-`global` scope headings, from `.a2kay/constitution.md`).
When `sections` is provided, only the named sections SHALL be assembled. When
`.a2kay/constitution.md` is absent, the `constitution` section SHALL be null (a
missing constitution is not an error).

#### Scenario: default call returns all sections

- **WHEN** `intro` is called with `sections=None`
- **THEN** the result contains `copilot`, `user`, `memory`, `skills`,
  `ontology`, `where_to_look`, `stats`, and `constitution`

#### Scenario: section filter narrows the manifest

- **WHEN** `intro` is called with `sections=["ontology", "stats"]`
- **THEN** only `ontology` and `stats` are populated
- **AND** unrequested sections are absent or null

#### Scenario: ontology section lists each registered type once

- **WHEN** the vault has types registered in the ontology store
- **THEN** the `ontology` section contains one entry per type
- **AND** each entry carries the type name and its `file_pattern`

#### Scenario: stats reflect the live graph

- **WHEN** the graph holds N nodes and B broken references
- **THEN** `stats` reports per-type node counts summing to N
- **AND** `stats` reports a broken_refs total of B

#### Scenario: constitution section carries the global rules and the scope spine

- **WHEN** `.a2kay/constitution.md` has a `## global` section and a `## statements`
  section, and `intro` is called
- **THEN** the `constitution` section contains the `global` section body
- **AND** it lists `statements` among the scope headings
- **AND** it does NOT include the full body of non-`global` sections (those are the
  write-time slice, delivered by `ontology.describe`)

#### Scenario: absent constitution file yields a null section

- **WHEN** `.a2kay/constitution.md` does not exist and `intro` is called with
  `sections=None`
- **THEN** the `constitution` section is null
- **AND** no error is raised
