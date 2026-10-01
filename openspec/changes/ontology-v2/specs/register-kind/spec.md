## ADDED Requirements

### Requirement: A register may sit at the root and holds purchases

`register` SHALL be placeable at the root (`Registers/{slug}/README.md`) or under a container. A register with `item_kind: purchase` replaces the purchase list.

#### Scenario: A root task register
- **WHEN** a register "Tasks" with `item_kind: task` is created with no parent
- **THEN** its file is `Registers/tasks/README.md`
