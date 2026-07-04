# graph-index

## ADDED Requirements

### Requirement: Node title resolves through the kind's label field

When indexing an entity into the graph, the node's title SHALL be resolved through the kind's label field and its declared aliases, not read literally from a `title` frontmatter key. A vault authored with a foreign label vocabulary therefore indexes with correct titles rather than nulls.

#### Scenario: Aliased label indexes a non-null title

- **GIVEN** a kind whose label field declares `aliases: [name]`
- **WHEN** an entity carrying `name:` (and no `title:`) is indexed
- **THEN** the node's title is the value of `name:`

#### Scenario: Canonical label still indexes

- **GIVEN** a kind whose label field is `title` with `aliases: [name]`
- **WHEN** an entity carrying `title:` is indexed
- **THEN** the node's title is the value of `title:` (the canonical key wins over any alias)

#### Scenario: Kind whose label field is display_name indexes from its alias

- **GIVEN** a kind whose label field is `display_name` with `aliases: [name]`
- **WHEN** an entity carrying `name:` (and no `display_name:`) is indexed
- **THEN** the node's title is the value of `name:`
