## MODIFIED Requirements

### Requirement: intro assembles an IMA-style multi-module manifest

`intro` SHALL assemble its result from existing sources only — it MUST NOT
introduce new persisted state. The default section taxonomy SHALL be: `copilot`
(from `.a2kay/prompt.md`), `user` (from `Profile/me.md` plus
`Profile/me.distilled.md` when present), `memory` (recently-touched entities /
active focus), `skills` (the `.a2kay/skills/` index), `ontology` (each
registered type as a routing line), `stats` (node count per type and total
broken_refs), and `constitution` (the ingestion constitution's `global` rules
plus the list of its non-`global` scope headings, from `.a2kay/constitution.md`).

The `where_to_look` section SHALL NOT appear in the default L0 manifest — each
type's location rides on its `ontology` entry instead — but SHALL be assembled
when named explicitly in `sections` or when `detail` is set, so no caller that
depends on it loses it.

When `sections` is provided, only the named sections SHALL be assembled. When
`.a2kay/constitution.md` is absent, the `constitution` section SHALL be null (a
missing constitution is not an error).

#### Scenario: default call returns all sections

- **WHEN** `intro` is called with `sections=None`
- **THEN** the result contains `copilot`, `user`, `memory`, `skills`,
  `ontology`, `stats`, and `constitution`
- **AND** `where_to_look` is absent

#### Scenario: where_to_look is still available when asked for

- **WHEN** `intro` is called with `sections=["where_to_look"]`
- **THEN** the `where_to_look` section is populated

#### Scenario: section filter narrows the manifest

- **WHEN** `intro` is called with `sections=["ontology", "stats"]`
- **THEN** only `ontology` and `stats` are populated
- **AND** unrequested sections are absent or null

#### Scenario: ontology section lists each registered type once

- **WHEN** the vault has types registered in the ontology store
- **THEN** the `ontology` section contains one entry per type
- **AND** each entry carries the type name and its location

#### Scenario: stats reflect the live graph

- **WHEN** the graph holds N nodes and B broken references
- **THEN** `stats` reports per-type node counts summing to N
- **AND** `stats` reports a broken_refs total of B

#### Scenario: constitution section carries the global rules and the scope spine

- **WHEN** `.a2kay/constitution.md` has a `## global` section and a `## statements`
  section, and `intro` is called
- **THEN** the `constitution` section contains the `global` section body
- **AND** it lists `statements` among the scope headings
- **AND** it does NOT include the full body of non-`global` sections (those are the
  write-time slice, delivered by `ontology.describe`)

#### Scenario: absent constitution file yields a null section

- **WHEN** `.a2kay/constitution.md` does not exist and `intro` is called with
  `sections=None`
- **THEN** the `constitution` section is null
- **AND** no error is raised

#### Scenario: intro reports a non-repo vault without erroring

- **WHEN** `intro` is called in a vault that is not a git repository
- **THEN** the sync element marks the vault as not git-tracked
- **AND** the call does not raise

### Requirement: intro surfaces the available types with their when_to_use triggers

The `intro` verb SHALL surface the registered entity types as a routing menu: each
type's name paired with its `when_to_use` trigger and the location its files live in.
This is a prescriptive routing aid — it tells the agent *when* to reach for a type and
*where* it goes — and deliberately does not carry per-type field/schema detail (that
stays behind `ontology.describe`).

Structural write-time detail — a type's `shape`, its `required_relations` count, and its
`composition` cardinalities — SHALL be omitted at L0 and returned at L1 (`detail=True`).
Choosing a kind needs the trigger; shaping the entity needs the structure, and that is a
later step with its own verb.

The menu reflects the currently registered types, so a vault that adds or overrides a
type sees it here.

#### Scenario: intro lists each type with its trigger

- **WHEN** `intro` is invoked on a fresh instance
- **THEN** its output includes each shipped type paired with that type's `when_to_use`
  trigger and the location its files live in
- **AND** it does not include per-type field schemas

#### Scenario: structural detail is L1-only

- **WHEN** `intro` is invoked without `detail`
- **THEN** no type entry carries `shape`, `required_relations`, or `composition`
- **WHEN** `intro` is invoked with `detail=True`
- **THEN** every type entry carries them

## ADDED Requirements

### Requirement: The L0 manifest stays inside a bounded budget

The default (L0) `intro` manifest SHALL serialize below a fixed char ceiling, and the
registered-type menu SHALL account for less than 60% of it. The share is asserted
alongside the total because a bare total records only *that* the budget broke; the
share attributes *what* broke it, which is what three successive ceiling raises failed
to do.

#### Scenario: the default manifest fits the budget

- **GIVEN** a vault with the shipped ontology and entities present
- **WHEN** `intro` is called with no arguments
- **THEN** the serialized result is below the ceiling
- **AND** the `ontology` section is less than 60% of it
