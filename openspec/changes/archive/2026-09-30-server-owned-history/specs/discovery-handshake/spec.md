## MODIFIED Requirements

### Requirement: intro assembles an IMA-style multi-module manifest

`intro` SHALL assemble its result from existing sources only — it MUST NOT
introduce new persisted state. The default section taxonomy SHALL be: `copilot`
(from `.a2kay/prompt.md`), `user` (from `Profile/me.md` plus
`Profile/me.distilled.md` when present), `memory` (recently-touched entities /
active focus), `skills` (the `.a2kay/skills/` index), `ontology` (each
registered type as a routing line), `stats` (node count per **non-empty** type
and total broken_refs), and `constitution` (the ingestion constitution's
`global` rules plus the list of its non-`global` scope headings, from
`.a2kay/constitution.md`).

The `where_to_look` section SHALL NOT appear in the default L0 manifest — each
type's location rides on its `ontology` entry instead — but SHALL be assembled
when named explicitly in `sections` or when `detail` is set, so no caller that
depends on it loses it.

The `stats.per_type` list SHALL include only kinds with a non-zero node count;
`nodes_total` still counts every node. A registered-but-unused kind is already
visible in the `ontology` menu, so a `count: 0` row adds bytes without adding
information.

When `sections` is provided, only the named sections SHALL be assembled. When
`.a2kay/constitution.md` is absent, the `constitution` section SHALL be null (a
missing constitution is not an error).

`intro` SHALL NOT include a git, sync or history element: history is server-owned and
its health is an operator concern.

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
- **AND** `stats.per_type` contains no row whose count is zero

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
- **THEN** the result has no sync, git or history section, as in a git-tracked vault
- **AND** the call does not raise

## REMOVED Requirements

### Requirement: intro surfaces vault sync health and a dirty nudge

**Reason**: History is server-owned and invisible to the consumer; there is nothing for an agent
to run. Its health belongs to the operator.
**Migration**: History health is on `a2kay admin history_status`, `admin.health` and the menu
bar. Clients reading `intro.sync` drop the field.
