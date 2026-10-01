## ADDED Requirements

### Requirement: A project says where it came from and what research it used

The kernel and k packs' `project` and the kernel's `stage` SHALL declare `research`
(`list[link[research]]`). The k pack's `project`, where `company` exists, SHALL also declare
`origin` (`link[company|person]`: who brought it) and `client` (`link[company]`: who it is for,
when that differs). A project with no `origin` is the owner's own.

#### Scenario: A presale brought by a company for a client

- **WHEN** a project is written with `origin: "[[company/59|Acme Consulting]]"` and `client: "[[company/85|Stark Assurance]]"`
- **THEN** it validates, and the graph has an `origin` edge to company/59 and a `client` edge to company/85

#### Scenario: Research used in one stage is a backlink on the research

- **GIVEN** a stage with `research: ["[[research/152|Agent harnesses]]"]`
- **WHEN** backlinks of research/152 are listed
- **THEN** the stage is among them

### Requirement: A person's employment keeps its history

The k pack's `person` SHALL declare `employment: list[employment]`, where `employment` is a k-pack
inline kind (`key: company`) with `id`, `company` (`link[company]`, required), `role` (string),
`since` and `until` (strings, an ISO date or month). An item with no `until` is current employment.

#### Scenario: Current and past employers

- **GIVEN** a person with two `employment` items, one with `until: 2025-11` and one without
- **WHEN** the person is indexed
- **THEN** both companies are linked from the person, and the item without `until` is the current one

### Requirement: Decisions carry statements

The kernel pack's `decision` SHALL declare `statements: list[statement]`.

#### Scenario: A decision's statement is indexed

- **GIVEN** a decision with one statement item
- **WHEN** the vault is indexed
- **THEN** a statement node owned by the decision exists
