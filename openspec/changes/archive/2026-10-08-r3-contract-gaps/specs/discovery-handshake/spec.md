## MODIFIED Requirements

### Requirement: MetaRouter exposes a discovery `intro` verb

The system SHALL expose a top-level `MetaRouter` (slug `meta`) alongside the foundation
routers. It SHALL provide one read verb, `intro`, with the signature
`intro(kind: str | None = None, sections: list[str] | None = None, detail: bool = False)`,
exposed as the MCP tool `intro` and the CLI command `a2kay meta intro`. A name in `sections`
that is not a section SHALL fail `invalid_argument` with `details.argument == "sections"` and
`details.allowed` listing the sections, never be ignored. The MetaRouter MUST NOT exceed the
≤6 top-level router cap.

#### Scenario: intro is registered and callable on all surfaces

- **WHEN** the app is built
- **THEN** the MCP tool list contains `intro`
- **AND** `a2kay meta intro` resolves on the CLI

#### Scenario: intro returns a typed manifest, not a loose dict

- **WHEN** `intro` is called with default arguments
- **THEN** it returns a Pydantic response model (an `IntroResult`) whose fields
  are the requested sections
- **AND** the result validates against the declared response model

#### Scenario: an unknown section is refused

- **WHEN** `intro(sections=["types"])` is called
- **THEN** it fails `invalid_argument` with `details.argument == "sections"` and `details.allowed` including `ontology` and `map`

### Requirement: intro enforces progressive-disclosure token tiers

`intro` SHALL bound its output by tier. At L0 (`detail=False`, the default) the
manifest SHALL target ≈400 tokens: per-section entity lists MUST be truncated to
at most five, and prose sources MUST be summarized or
head-truncated rather than dumped whole. At L1 (`detail=True`) the manifest MAY
expand to ≈1.5K tokens with fuller section bodies. Deeper detail (L2+) SHALL be
obtained through follow-up CRUD/graph verbs, not through `intro`.

#### Scenario: L0 truncates entity lists

- **WHEN** a section has more than five candidate entities
- **AND** `intro` is called with `detail=False`
- **THEN** that section lists at most five entities
- **AND** indicates that more exist (e.g. a truncated/total count)

#### Scenario: detail flag expands bodies

- **WHEN** `intro` is called with `detail=True`
- **THEN** prose sections (`copilot`, `user`) carry fuller content than the L0
  head-truncated form

### Requirement: intro shows open asks

`meta.intro` SHALL offer an `asks` section: the number of open asks at L0, and at L1 (`detail=True`)
the asks themselves (id, question, about, asked_by), oldest first, capped at
five with shown-versus-total. It SHALL report zero when none are open. The
`inbox` and `verification` sections SHALL NOT exist.

#### Scenario: intro counts open asks

- **GIVEN** three open asks
- **WHEN** `meta.intro` is called without `detail`
- **THEN** the `asks` section reports a total of three and lists none

#### Scenario: intro lists open asks at L1

- **GIVEN** three open asks and one answered ask
- **WHEN** `meta.intro(detail=True)` is called
- **THEN** the `asks` section lists the three open asks

## ADDED Requirements

### Requirement: intro stats count inline items apart

`intro.stats` SHALL carry `inline_items`: the items inside entities (a person's employment rows) that
`find` lists as rows of their own kind, when there are any, so that `nodes_total` plus `inline_items`
equals the total of an unfiltered `find`.

#### Scenario: Totals reconcile
- **GIVEN** one company and one person with one employment row
- **WHEN** `intro(sections=["stats"])` and `find(limit=0)` are called
- **THEN** `inline_items` is 1 and `nodes_total + inline_items` equals the find total
