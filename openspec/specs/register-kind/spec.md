# register-kind Specification

## Purpose
The `list` container and its `list_item` leaf — the shape for a vault's running lists. A list declares the fields its items carry, and its items are checked against them, so a new kind of list needs no schema change. (The capability keeps its old name; the kinds were `register` and `register_item` until 2026-10.)

## Requirements

### Requirement: list container and list_item leaf types

The system SHALL register two kernel types: `list` (`shape: container`,
`file_pattern="{parent_path}/lists/{slug}/README.md"`) and `list_item`
(`shape: leaf`, `file_pattern="{parent_path}/{n:04}-{slug}.md"`, `supports_statements: true`).
A `list` SHALL declare `list_item` in its `children:` (`list_item: "0..n"`).
Valid parents of a `list` are derived from the parents whose composition includes
`list` (`project`, `research`, `stage`). `list_item` ids are per-list sequential
ordinals (`{n:04}`) that are never reused, reusing the same id-authority path as the
`decision` kind.

#### Scenario: list created under a project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="list", parent="P136", slug="risks")` is called
- **THEN** the file is created at `Projects/136-a2kay/lists/risks/README.md`

#### Scenario: list_item nested under a list with stable ordinals

- **GIVEN** a `list` exists at `.../lists/risks/`
- **WHEN** `entity.create(type="list_item", parent=<list>, slug="scope-creep")` is called
- **THEN** the file is created at `.../lists/risks/0001-scope-creep.md` with a mutable `status` field
- **AND** a second item is created as `0002-...`, and ordinals are never reused even if `0001` is later deleted

### Requirement: list declares item semantics as convention, not enforced enum

A `list`'s frontmatter SHALL carry `item_kind` (`string`, e.g. `hypothesis`/`problem`/`lead`)
and `status_vocab` (`list[string]`) as declarative conventions. The engine SHALL NOT validate a
`list_item`'s `status` against its list's `status_vocab` — status vocabularies are
conventions, not enums. "All items of a kind" is answered by querying lists whose `item_kind`
matches, then reaching their contained items.

#### Scenario: hypotheses queried across the vault

- **GIVEN** two lists exist with `item_kind: "hypothesis"`
- **WHEN** `graph_query(type="list", where={item_kind: "hypothesis"})` is called
- **THEN** both lists are returned, and their `list_item` children are reachable via containment

#### Scenario: out-of-vocab status does not error

- **GIVEN** a list with `status_vocab: [open, validated, killed]`
- **WHEN** a `list_item` is created with `status: "parked"`
- **THEN** it validates clean (no enum enforcement); a later lint MAY flag the out-of-vocab status

### Requirement: A list may sit at the root and holds purchases

`list` SHALL be placeable at the root (`Lists/{slug}/README.md`) or under a container. A list with `item_kind: purchase` replaces the purchase list.

#### Scenario: A root task list
- **WHEN** a list "Tasks" with `item_kind: task` is created with no parent
- **THEN** its file is `Lists/tasks/README.md`

### Requirement: A list declares its item fields and its items are validated against them

A `list` SHALL declare `item_fields`: a list of `{name, type, required?, enum?}`, each a field a `list_item` of that
list may carry beyond the kind's own. A `list_item` write SHALL refuse a value that does not fit its declared type
(`wrong_type`), a field the list does not declare (`undeclared_field`, naming the allowed names) and a required item
field left out (`required_field`). A field name has one type across the vault: an `item_fields` entry whose name some
kind types differently is refused (`field_type_clash`).

#### Scenario: A groceries list with a required quantity
- **GIVEN** a list declaring `quantity` (`int`, required) and `store` (`string`)
- **WHEN** an item is created with `quantity: "two"`
- **THEN** it is refused with `wrong_type` on `quantity`

