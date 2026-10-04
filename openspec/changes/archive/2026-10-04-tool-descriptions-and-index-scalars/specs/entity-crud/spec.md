## MODIFIED Requirements

### Requirement: Read returns frontmatter, body, and resolved relations

The system SHALL, on `entity.read(type, id)`, return the entity's frontmatter, body, file path, resolved relations (the entities linking to it and the entities it links to, from the graph index, each listed once in edge order however many edges join the pair), and a `version` content-hash token (per the optimistic-concurrency capability) usable as an `if_version` precondition on subsequent writes. Missing entities return a typed `not_found` error.

#### Scenario: Read includes backlinks

- **GIVEN** entity `(type="project", id="136")` exists and entity `(type="adr", id="0001")` has frontmatter `project: 136`
- **WHEN** `entity.read(type="project", id="136")` is called
- **THEN** the response includes a backlinks list containing the ADR

#### Scenario: Read of missing entity returns typed error

- **WHEN** `entity.read(type="project", id="nonexistent")` is called
- **THEN** the call returns an error with reason `not_found`

#### Scenario: A neighbour joined by two edges is listed once

- **GIVEN** a decision nested under `project/136` whose body also mentions `[[project/136]]`
- **WHEN** `entity.read(type="project", id="136")` and the decision's read are called
- **THEN** the project's backlinks list the decision once
- **AND** the decision's outgoing list names `project/136` once
