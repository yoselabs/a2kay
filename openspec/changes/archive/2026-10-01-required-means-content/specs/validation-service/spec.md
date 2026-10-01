## ADDED Requirements

### Requirement: A required field has content

A field a kind declares `required` SHALL count as missing, and `required_field` SHALL fire,
when the field is absent, `null`, a string that is empty or only whitespace, an empty list or
an empty mapping. `0` and `false` are values and SHALL count as present.

#### Scenario: An empty title is a missing title

- **GIVEN** `project` declares `title` required
- **WHEN** a project is validated with `title: ""`
- **THEN** the result has a `required_field` finding `missing:title`

#### Scenario: Whitespace, null, an empty list and an empty mapping are missing

- **GIVEN** a kind declares required fields `a`, `b`, `c`, `d`
- **WHEN** it is validated with `a: "  "`, `b: null`, `c: []`, `d: {}`
- **THEN** each of the four is a `required_field` finding

#### Scenario: Zero and false are values

- **GIVEN** a kind declares required fields `count` (integer) and `done` (boolean)
- **WHEN** it is validated with `count: 0` and `done: false`
- **THEN** neither is a `required_field` finding

#### Scenario: A create with no title is refused

- **GIVEN** `project` declares `title` required and its template writes `title: "{{ title }}"`
- **WHEN** `entity.create(type="project")` is called with no title
- **THEN** it fails with `required_field` and nothing is written
