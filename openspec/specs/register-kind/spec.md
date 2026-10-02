# register-kind Specification

## Purpose
The `register` container and its `register_item` leaf — the shape for a vault's running lists. A register declares its item semantics as a convention rather than an enforced enum, so a new kind of register needs no schema change.

## Requirements

### Requirement: register container and register_item leaf types

The system SHALL register two kernel types: `register` (`shape: container`,
`file_pattern="{parent_path}/registers/{slug}/README.md"`) and `register_item`
(`shape: leaf`, `file_pattern="{parent_path}/{n:04}-{slug}.md"`, `supports_statements: true`).
A `register` SHALL declare `register_item` in its `children:` (`register_item: "0..n"`).
Valid parents of a `register` are derived from the parents whose composition includes
`register` (`project`, `research`, `stage`). `register_item` ids are per-register sequential
ordinals (`{n:04}`) that are never reused, reusing the same id-authority path as the
`decision` kind.

#### Scenario: register created under a project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="register", parent="P136", slug="risks")` is called
- **THEN** the file is created at `Projects/136-a2kay/registers/risks/README.md`

#### Scenario: register_item nested under a register with stable ordinals

- **GIVEN** a `register` exists at `.../registers/risks/`
- **WHEN** `entity.create(type="register_item", parent=<register>, slug="scope-creep")` is called
- **THEN** the file is created at `.../registers/risks/0001-scope-creep.md` with a mutable `status` field
- **AND** a second item is created as `0002-...`, and ordinals are never reused even if `0001` is later deleted

### Requirement: register declares item semantics as convention, not enforced enum

A `register`'s frontmatter SHALL carry `item_kind` (`string`, e.g. `hypothesis`/`problem`/`lead`)
and `status_vocab` (`list[string]`) as declarative conventions. The engine SHALL NOT validate a
`register_item`'s `status` against its register's `status_vocab` — status vocabularies are
conventions, not enums. "All items of a kind" is answered by querying registers whose `item_kind`
matches, then reaching their contained items.

#### Scenario: hypotheses queried across the vault

- **GIVEN** two registers exist with `item_kind: "hypothesis"`
- **WHEN** `graph_query(type="register", where={item_kind: "hypothesis"})` is called
- **THEN** both registers are returned, and their `register_item` children are reachable via containment

#### Scenario: out-of-vocab status does not error

- **GIVEN** a register with `status_vocab: [open, validated, killed]`
- **WHEN** a `register_item` is created with `status: "parked"`
- **THEN** it validates clean (no enum enforcement); a later lint MAY flag the out-of-vocab status

### Requirement: A register may sit at the root and holds purchases

`register` SHALL be placeable at the root (`Registers/{slug}/README.md`) or under a container. A register with `item_kind: purchase` replaces the purchase list.

#### Scenario: A root task register
- **WHEN** a register "Tasks" with `item_kind: task` is created with no parent
- **THEN** its file is `Registers/tasks/README.md`
