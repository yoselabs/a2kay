## MODIFIED Requirements

### Requirement: intro assembles a multi-module manifest of entities, not files

`intro` SHALL assemble its result from existing sources only — it MUST NOT introduce new
persisted state. The section taxonomy SHALL be: `copilot` (from `.a2kay/prompt.md`), `user`
(from the profile kernel plus its distilled overlay when present), `map` (the vault's shape and
routes, computed from the graph), `skills` (the `.a2kay/skills/` index), `ontology` (each
registered kind as a routing line with its count) with `empty`, `stats` (`nodes_total`,
`broken_refs` and `unindexed_files`), `constitution` (the ingestion constitution's `global`
rules plus the list of its non-`global` scope headings), and `asks`.

There SHALL be no `where_to_look`, `memory`, `inbox` or `verification` section, and `stats`
SHALL carry no per-kind counts (the menu's `count` is the one enumeration). No section SHALL
carry a vault path: rows name entities by `ref` and `title`.

`stats.nodes_total` SHALL count the entities the caller can see; an inline item SHALL count
with its owner, not on its own, as it does in `stats.sensitive`. `stats.broken_refs` SHALL
count the broken links written by entities the caller can see.

`stats.unindexed_files` SHALL count markdown files in the vault that are not entities (not
indexed as a graph node and not an overlay, feedback record or `.a2kay/` file), so an agent can
tell the owner that content exists which `find` cannot reach.

When `sections` is provided, only the named sections SHALL be assembled. When
`.a2kay/constitution.md` is absent, the `constitution` section SHALL be null.

`intro` SHALL NOT include a git, sync or history element: history is server-owned and its
health is an operator concern (`server-owned-history`).

#### Scenario: default call returns all sections

- **WHEN** `intro` is called with `sections=None`
- **THEN** the result contains `copilot`, `user`, `map`, `skills`, `ontology`, `stats`, and `constitution`
- **AND** it has no `where_to_look`, `memory`, `inbox` or `verification` member

#### Scenario: section filter narrows the manifest

- **WHEN** `intro` is called with `sections=["ontology", "stats"]`
- **THEN** only `ontology` and `stats` are populated
- **AND** unrequested sections are absent or null

#### Scenario: ontology section lists each registered type once

- **WHEN** the vault has types registered in the ontology store
- **THEN** the `ontology` section contains one entry per file kind
- **AND** each entry carries the type name, its `when_to_use` and its count, and no location

#### Scenario: stats reflect the live graph

- **WHEN** the graph holds N entities (inline items not counted) and B broken references
- **THEN** `stats.nodes_total` is N and `stats.broken_refs` is B
- **AND** `stats` has no per-kind list

#### Scenario: stats count markdown that is no entity

- **GIVEN** a vault with two entities and three markdown files that match no kind
- **WHEN** `intro` is called
- **THEN** `stats.unindexed_files` is 3

#### Scenario: constitution section carries the global rules and the scope spine

- **WHEN** `.a2kay/constitution.md` has a `## global` section and a `## statements` section, and `intro` is called
- **THEN** the `constitution` section contains the `global` section body
- **AND** it lists `statements` among the scope headings
- **AND** it does NOT include the full body of non-`global` sections

#### Scenario: absent constitution file yields a null section

- **WHEN** `.a2kay/constitution.md` does not exist and `intro` is called with `sections=None`
- **THEN** the `constitution` section is null
- **AND** no error is raised

#### Scenario: intro carries no history element

- **WHEN** `intro` is called in a git-tracked vault, or in one that is not a git repository
- **THEN** the result has no sync, git or history member
- **AND** the call does not raise
