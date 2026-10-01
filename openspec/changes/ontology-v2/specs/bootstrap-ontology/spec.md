## ADDED Requirements

### Requirement: The kernel ships the v2 kind set

The kernel pack SHALL ship `source`, `call`, `artifact`, `signal`, `claim`, `option`, `decision`, `question`, `probe`, `register`, `register_item`, `capture`, `journal`, `project`, `research`, `person` and `company`, each with a `when_to_use` rule that names the neighbour it must not be confused with. It SHALL NOT ship `statement`, `scoping_doc`, `note`, `timeline`, `stage`, `purchase_list` or `dropped_file`.

#### Scenario: Removed kinds are absent
- **GIVEN** a vault installed with the kernel pack
- **WHEN** the ontology loads
- **THEN** none of `statement`, `scoping_doc`, `note`, `timeline`, `stage`, `purchase_list`, `dropped_file` is a kind

### Requirement: A project has a horizon

`project` SHALL declare `horizon` (enum `ongoing | bounded`, default `bounded`), `part_of` (`link[project]`) and `stakeholders` (`list[object]` with `person` (`link[person]`) and `role` (string)). An ongoing project SHALL NOT take the status `done`.

#### Scenario: An ongoing project cannot be done
- **WHEN** a project with `horizon: ongoing` is updated to `status: done`
- **THEN** the write is refused with reason `invalid_status`

#### Scenario: A bounded project inside an ongoing one
- **WHEN** a project "Apartment move" is created with `part_of: "[[project/135]]"`
- **THEN** project 135 lists it among its backlinks

### Requirement: A person may carry a relationship block

`person` SHALL accept an optional `relationship` object with `status`, `trust` and `influences` (`list[link[person|company]]`).

#### Scenario: Relationship recorded
- **WHEN** a person is created with `relationship: {status: active, trust: high}`
- **THEN** the write succeeds and the relationship is returned on read

### Requirement: A decision exists only when made

`decision` SHALL declare `status` (enum `accepted | superseded | reversed`, default `accepted`), `based_on` (`list[link[claim]]`), `chooses` and `refuses` (`list[link[option]]`), `consequences` (string), `revisit_trigger` (string), `executed_by` (`list[link[register_item]]`) and `superseded_by` (`link[decision]`). A superseded decision SHALL carry `superseded_by`.

#### Scenario: Proposed is not a decision status
- **WHEN** a decision is created with `status: proposed`
- **THEN** the write is refused with reason `invalid_status`

## REMOVED Requirements

### Requirement: Project type requires Timeline
**Reason**: `timeline` is removed; 231 of 235 were an empty skeleton and git plus change events hold history.
**Migration**: Dated lines go to `journal`; the conversion deletes empty timelines and moves the rest into journals.

### Requirement: Note type is the default fallback
**Reason**: `note` folds into `artifact` (ontology-v2 D6).
**Migration**: Root documents are `artifact` placed under `Docs/`.

### Requirement: Timeline, Artifact, ScopingDoc patterns
**Reason**: `timeline` and `scoping_doc` are removed.
**Migration**: `artifact` is the one document kind we author; see "The kernel ships the v2 kind set".

### Requirement: Project and Research allow Signal and PurchaseList children
**Reason**: `purchase_list` becomes a register.
**Migration**: The conversion maps each purchase list to a register with `item_kind: purchase`.

### Requirement: Decisions carry statements
**Reason**: `statement` is removed.
**Migration**: A decision links the claims it rests on through `based_on`.
