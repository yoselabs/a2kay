# signal-kind Specification

## Purpose
The `signal` kind, nested one level under a project or research: the place a small observation lands when it is worth recording but does not yet justify a research or a decision. Supports statements like other subject kinds.

## Requirements

### Requirement: Signal type nested under Project or Research

The system SHALL register the kernel `signal` type with `file_pattern="{parent_path}/signals/{slug}.md"` where `{parent_path}` resolves from the parent context at creation. The `signal` type SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from the parents whose composition includes `signal`. The `signal` type SHALL have `shape: leaf` (no numeric ordinal placeholder — the identity is carried entirely by `{slug}`) and SHALL NOT declare `default_strength` — `asserted` is the system's derived floor for basis when no evidence exists (per `core/basis.py`), not an authored tier, so no kind declares it explicitly; the meta-schema's `default_strength` enum only accepts `corroborated`/`documented` for this reason.

#### Scenario: Signal slot under Research

- **GIVEN** research R121 exists at `Researches/121-mcp-cli-dev-trends/`
- **WHEN** `entity.create(type="signal", parent="R121", slug="Alex-mentioned-fastmcp-3")` is called
- **THEN** the file is created at `Researches/121-mcp-cli-dev-trends/signals/Alex-mentioned-fastmcp-3.md`

#### Scenario: Signal slot under Project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="signal", parent="P136", slug="user-flagged-9999-ceiling")` is called
- **THEN** the file is created at `Projects/136-a2kay/signals/user-flagged-9999-ceiling.md`

#### Scenario: A signal's basis floors at asserted, not corroborated

- **GIVEN** a `signal` entity whose statements set no `evidence`
- **WHEN** its basis is computed
- **THEN** the basis is `asserted` (the system's universal no-evidence floor, not a declared `default_strength`)
- **AND** adding a `documented`-strength `evidence` entry to a statement raises the basis to `documented`, per the existing best-evidence-wins rule

### Requirement: A signal is a dated, attributed observation

`signal` SHALL declare `title` (required), `date` (required), `nature` (enum `experience | ask | assertion | announcement | measurement`), `value` and `unit` (optional), `attributed_to` (`link[person|company]`), `strength`, `status` (enum `live | superseded | withdrawn`, default `live`) and `superseded_by` (`link[signal]`). Where it came from is the base field `derived_from`, what it is about the base field `about`; a signal SHALL NOT declare its own `evidence`. A signal has no expiry.

#### Scenario: A fact about a company
- **WHEN** a signal "Dunder Paper ARR $4.2M" is created with `date: 2025-09-01`, `value: 4200000`, `unit: USD`, `about: ["[[company/12]]"]`
- **THEN** company 12 lists the signal among its backlinks

#### Scenario: A signal needs a date
- **WHEN** a signal is created without `date`
- **THEN** the write is refused with reason `required_field`

#### Scenario: A signal names the source it was said in
- **WHEN** a signal is created with `derived_from: ["[[source/9]]"]`
- **THEN** source 9 lists the signal among its backlinks with `edge_type` `derived_from`
- **AND** a signal created with `evidence` is refused with reason `undeclared_field`
