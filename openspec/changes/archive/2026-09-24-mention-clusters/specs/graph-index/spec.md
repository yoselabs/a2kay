## ADDED Requirements

### Requirement: Mention clusters surface relations the schema has no field for

The system SHALL, on `graph.mention_clusters(min_sources?)`, return body-mention edges grouped by `(source type, target type)`, excluding any pair of entities that already has a typed edge between them. `contained_in` and `has_statement` do not count as typed for this purpose: both are structural projections, not a relation an author declared.

Each row SHALL carry `source_type`, `target_type`, `sources` (distinct mentioning entities), `of_type` (entities of the source type in the vault), `coverage` (`sources / of_type`), `mentions`, and `per_source` (`mentions / sources`). Rows with fewer than `min_sources` distinct sources (default 5) SHALL be omitted. Rows SHALL be ordered by `coverage` descending, then `per_source` ascending.

The two ratios are reported separately and SHALL NOT be combined into a single score: a missing field shows as high coverage with `per_source` near 1 (most entities of the type name exactly one target), while ordinary prose cross-referencing shows as many targets per source. Which of the two a cluster is remains a human judgement, and this verb informs it rather than making it.

#### Scenario: A one-to-one relation written in prose is surfaced

- **GIVEN** 10 `register_item` entities exist and 6 of them each mention exactly one `person` in their body
- **AND** no `register_item` declares a relation to a `person`
- **WHEN** `graph.mention_clusters(min_sources=5)` is called
- **THEN** a row exists with `source_type=register_item`, `target_type=person`, `sources=6`, `of_type=10`, `coverage=0.6`, `per_source=1.0`

#### Scenario: An already-modelled pair is not reported

- **GIVEN** a note whose body mentions `[[project/136]]` and whose frontmatter also declares `about: [[project/136]]`
- **WHEN** `graph.mention_clusters` is called
- **THEN** that mention does not contribute to any row

#### Scenario: Containment does not count as already-modelled

- **GIVEN** a child entity whose body mentions its own parent, with no declared relation between them
- **WHEN** `graph.mention_clusters` is called
- **THEN** that mention still contributes, because `contained_in` is derived from the path rather than authored

#### Scenario: The long tail is suppressed

- **GIVEN** a `(source type, target type)` pair with 2 distinct mentioning entities
- **WHEN** `graph.mention_clusters(min_sources=5)` is called
- **THEN** no row for that pair is returned

#### Scenario: An unresolved mention has no target type and is excluded

- **GIVEN** a body mention of a name that resolves to no entity, stored with `origin='pending'`
- **WHEN** `graph.mention_clusters` is called
- **THEN** it contributes to no row
