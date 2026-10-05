## ADDED Requirements

### Requirement: A call links the people, companies and projects it involved

The bundled `call` kind SHALL declare `people` as `list[link[person]]`, `companies` as
`list[link[company]]` and `projects` as `list[link[project]]`, so each value is an edge whose
`edge_type` is the field name. `participants` SHALL stay `list[string]`: the speaker labels the
transcript carries, never a link.

#### Scenario: A person linked from a call has the call as a backlink

- **GIVEN** a person `Robin Vale` and a call whose `people` holds `[[person/1|Robin Vale]]`
- **WHEN** the call is indexed
- **THEN** the call has an outgoing edge of type `people` to the person
- **AND** the person's backlinks include the call

#### Scenario: Speaker labels stay text

- **WHEN** a call is written with `participants: ["Speaker 1", "Robin"]`
- **THEN** the write is accepted and no edge is made from `participants`

### Requirement: A research carries its verdict and tags; a project its tags

The bundled `research` kinds (kernel and k) SHALL declare `verdict: string` (the
one-paragraph answer) and `tags: list[string]`. The bundled `project` kinds SHALL declare
`tags: list[string]`.

#### Scenario: verdict and tags are fields, not extra

- **WHEN** a research is created with `verdict` and `tags`
- **THEN** the write is accepted with no `undeclared_field` finding
- **AND** `verdict` is a queryable property of the research

### Requirement: The bundled kinds keep their domain time

The bundled `call` (`recorded_at`), `capture` (`arrived_at`), `decision`, `journal`, `signal`
and `register_item` (`date`) and `source` (`date`, `fetched`) kinds SHALL declare `time:`.

#### Scenario: Each bundled time key is present

- **WHEN** the kernel pack is loaded
- **THEN** each of those kinds declares the `time:` field(s) named above
