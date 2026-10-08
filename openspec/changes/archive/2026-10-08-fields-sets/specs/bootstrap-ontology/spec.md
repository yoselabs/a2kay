## MODIFIED Requirements

### Requirement: A call keeps its calendar event

The kernel `call` kind SHALL declare `event_title` and `organiser` (strings, as the invite named
them). The event's attendees SHALL go into `participants` (`set[string]`, plain names, never links);
`people` keeps the matched persons.

#### Scenario: A call from an invite
- **WHEN** a call is created with `event_title`, `organiser` and two `participants`
- **THEN** a read returns them as written

### Requirement: A call links the people, companies and projects it involved

The bundled `call` kind SHALL declare `people` as `set[link[person]]`, `companies` as
`set[link[company]]` and `projects` as `set[link[project]]`, so each value is an edge whose
`edge_type` is the field name. `participants` SHALL be `set[string]`: the speaker labels the
transcript carries, never a link.

#### Scenario: A person linked from a call has the call as a backlink

- **GIVEN** a person `Robin Vale` and a call whose `people` holds `[[person/1|Robin Vale]]`
- **WHEN** the call is indexed
- **THEN** the call has an outgoing edge of type `people` to the person
- **AND** the person's backlinks include the call

#### Scenario: Speaker labels stay text

- **WHEN** a call is written with `participants: ["Speaker 1", "Robin"]`
- **THEN** the write is accepted and no edge is made from `participants`

### Requirement: A decision exists only when made

`decision` SHALL declare `status` (enum `accepted | superseded | reversed`, default `accepted`), `evidence` (`set[link[claim]]`: the claims it rests on), `chooses` and `refuses` (`set[link[option]]`), `consequences` (string), `revisit_trigger` (string), `executed_by` (`set[link[register_item]]`) and `superseded_by` (`link[decision]`). It SHALL NOT declare `based_on`. A superseded decision SHALL carry `superseded_by`.

#### Scenario: Proposed is not a decision status
- **WHEN** a decision is created with `status: proposed`
- **THEN** the write is refused with reason `invalid_status`

#### Scenario: A decision rests on claims in evidence
- **WHEN** a decision is created with `evidence: ["[[claim/42]]"]`
- **THEN** the write succeeds and claim 42 lists the decision among its backlinks
- **AND** a decision created with `based_on` is refused with reason `undeclared_field`

### Requirement: A person may carry a relationship block

`person` SHALL accept an optional `relationship` object with `status`, `trust` and `influences` (`set[link[person|company]]`).

#### Scenario: Relationship recorded
- **WHEN** a person is created with `relationship: {status: active, trust: high}`
- **THEN** the write succeeds and the relationship is returned on read

### Requirement: A person's employment keeps its history

The k pack's `person` SHALL declare `employment: set[employment]`, where `employment` is a k-pack
inline kind (`key: company`) with `id`, `company` (`link[company]`, required), `role` (string),
`since` and `until` (strings, an ISO date or month). An item with no `until` is current employment.

#### Scenario: Current and past employers

- **GIVEN** a person with two `employment` items, one with `until: 2025-11` and one without
- **WHEN** the person is indexed
- **THEN** both companies are linked from the person, and the item without `until` is the current one

### Requirement: A project carries its tags

The bundled `project` kinds SHALL declare `tags: set[string]`.

#### Scenario: Tags are a field, not extra

- **WHEN** a project is created with `tags: [pilot]`
- **THEN** the write is accepted with no `undeclared_field` finding

### Requirement: A project says where it came from and what research it used

The kernel and k packs' `project` and the kernel's `stage` SHALL declare `research`
(`set[link[research]]`). The k pack's `project`, where `company` exists, SHALL also declare
`origin` (`link[company|person]`: who brought it) and `client` (`link[company]`: who it is for,
when that differs). A project with no `origin` is the owner's own.

#### Scenario: A presale brought by a company for a client

- **WHEN** a project is written with `origin: "[[company/59|Acme Consulting]]"` and `client: "[[company/85|Stark Assurance]]"`
- **THEN** it validates, and the graph has an `origin` edge to company/59 and a `client` edge to company/85

#### Scenario: Research used in one stage is a backlink on the research

- **GIVEN** a stage with `research: ["[[research/152|Agent harnesses]]"]`
- **WHEN** backlinks of research/152 are listed
- **THEN** the stage is among them
