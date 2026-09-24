## MODIFIED Requirements

### Requirement: The gate evaluates dirty nodes for new block violations

The system SHALL expose gate evaluation that, given a set of relative entity paths, reads each node from disk, runs `validate_entity`, keeps only block-severity results, and returns those whose `(path, check)` is not grandfathered by the baseline. Warn-severity results SHALL NOT be returned by the gate. The evaluation SHALL read the on-disk file (not a cached index) so an out-of-band edit is seen.

An unresolved `[[wikilink]]` in a document **body** SHALL NOT be a gate violation. A body link is a mention — prose naming something — not a declared relation, and the store does not constrain a free-text column. Such a link SHALL still be reported as a warn-severity `broken_ref` by `validate_vault` and returned by `graph.broken_refs()`, with its position and suggested targets, so it remains visible without being a commit failure. This also makes an imported vault usable: a migrated Obsidian vault carries body links to notes that were never migrated, and each of those is a report line, not a blocker.

#### Scenario: Only block-severity, non-baselined violations are returned

- **GIVEN** a dirty node with one warn-severity finding and one new block-severity finding
- **WHEN** the gate evaluates it
- **THEN** only the block-severity finding is returned as a new violation

#### Scenario: A dangling body mention does not block

- **GIVEN** a node whose body contains `[[nothing-by-this-name]]`, resolving to no entity
- **AND** no baseline entry for that node
- **WHEN** the gate evaluates it
- **THEN** no violation is returned

#### Scenario: The same dangling mention is still reported

- **GIVEN** that same node
- **WHEN** `validate_vault` runs
- **THEN** the report contains a warn-severity `broken_ref` naming the link, its position, and any suggested targets
