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

### Requirement: Signal fields and statement support

The `signal` type SHALL declare fields `title` (`string`, required), `date` (`datetime`, optional), `status` (`string`, optional), `aliases` (`list[string]`, optional), and `legal_name` (`string`, optional — the standard kernel identity fields shared by every other kind), and SHALL set `supports_statements: true`. The raw observation itself is expressed as the signal's own `statements` entry (or entries), gaining `evidence` (corroboration) and `attributed_to` (who/what said it) for free from the shared canonical statements shape — no signal-specific attribution field is declared.

#### Scenario: Signal requires a title

- **WHEN** `entity.create(type="signal", parent="R121", slug="x")` is called with no `title`
- **THEN** a `required_field` finding is raised

#### Scenario: A signal's observation carries evidence and attribution via statements

- **GIVEN** a `signal` entity
- **WHEN** it is created with `statements: [{content: "Alex mentioned FastMCP 3.x on the 2026-07-06 call", attributed_to: "[[person/12|Alex]]", evidence: []}]`
- **THEN** it validates clean
- **AND** a later `evidence` addition on that statement raises the signal's basis exactly as it would for any other `supports_statements` kind
