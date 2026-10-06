## ADDED Requirements

### Requirement: A count describes only what the caller can see

Every count an agent receives SHALL be computed over the same visible set as the rows it
describes. A count SHALL NOT include an entity the caller's visibility withholds, except the
explicit `withheld` and `sensitive` fields, which count private matches and withheld entities
by level as their own names say:

- `read.link_counts` SHALL count only the children and links the caller can see, so its
  children count equals `find(parent=…, transitive=False).total` and the row's `children`;
- `intro.stats.broken_refs` SHALL count the broken links the same caller's `graph.broken_refs`
  lists, which leaves out links written by withheld entities;
- `intro.stats.nodes_total` plus the sum of `intro.stats.sensitive` SHALL equal the CLI's
  `nodes_total`.

#### Scenario: A withheld child is not counted by read

- **GIVEN** a normal project with two normal decisions and one restricted decision under it
- **WHEN** an agent calls `read(ref=<the project>)`
- **THEN** `link_counts` counts 2 children
- **AND** `find(parent=<the project>, transitive=False).total` is 2 and the project's row says `children: 2`

#### Scenario: A broken link written by a restricted entity is not counted

- **GIVEN** a restricted note and a normal note, each with one broken wikilink
- **WHEN** an agent calls `intro(sections=["stats"])`, and `graph.broken_refs` lists under the same principal
- **THEN** `stats.broken_refs` is 1 and the listing has 1 row
- **AND** the CLI counts and lists 2

#### Scenario: The stats partition the entities

- **GIVEN** a normal company and a private person holding one inline employment item
- **WHEN** the CLI and an agent each call `intro(sections=["stats"])`
- **THEN** the CLI's `nodes_total` is 2
- **AND** the agent's `nodes_total` is 1 and its `sensitive` is `{private: 1}`
