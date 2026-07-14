# graph-index

## MODIFIED Requirements

### Requirement: contained_in and contains expose folder edges

The system SHALL maintain a `contained_in` / `contains` edge for every entity nested inside
another entity's folder. For example, an ADR file under `Projects/P136/decisions/` has a
`contained_in: P136` edge. Conversely, `graph.contains(type, id)` lists the nested entities and
by default rolls up **transitively** through nested containers (a `stage`, or a `register` under
a stage), so a top container reaches its grandchildren; a one-level (direct-children-only) mode
remains available for callers that need it. The transitive rollup is a bounded recursive descent
over the `contained_in` edge (containment depth is shallow — project → stage → register → item).

#### Scenario: Project lists its ADRs

- **GIVEN** 5 ADR files exist under `Projects/136-a2kay/decisions/`
- **WHEN** `graph.contains(type="project", id="136")` is called
- **THEN** all 5 ADR entities are returned

#### Scenario: containment rolls up through a stage

- **GIVEN** project P134 has a stage `02-poc-pitch` that directly contains 3 decisions
- **WHEN** `graph.contains(type="project", id="134")` is called with the default transitive rollup
- **THEN** the stage AND its 3 decisions are all returned
- **AND** the same query in one-level mode returns only the stage
