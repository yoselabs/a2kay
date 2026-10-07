## MODIFIED Requirements

### Requirement: A decision exists only when made

`decision` SHALL declare `status` (enum `accepted | superseded | reversed`, default `accepted`), `evidence` (`list[link[claim]]`: the claims it rests on), `chooses` and `refuses` (`list[link[option]]`), `consequences` (string), `revisit_trigger` (string), `executed_by` (`list[link[register_item]]`) and `superseded_by` (`link[decision]`). It SHALL NOT declare `based_on`. A superseded decision SHALL carry `superseded_by`.

#### Scenario: Proposed is not a decision status
- **WHEN** a decision is created with `status: proposed`
- **THEN** the write is refused with reason `invalid_status`

#### Scenario: A decision rests on claims in evidence
- **WHEN** a decision is created with `evidence: ["[[claim/42]]"]`
- **THEN** the write succeeds and claim 42 lists the decision among its backlinks
- **AND** a decision created with `based_on` is refused with reason `undeclared_field`

## ADDED Requirements

### Requirement: A person may say where they are

The kernel `person` SHALL declare an optional `location` (string).

#### Scenario: Location recorded
- **WHEN** a person is created with `location: "Lisbon"`
- **THEN** the write succeeds and raises no validation finding
