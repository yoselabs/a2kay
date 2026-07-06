## MODIFIED Requirements

### Requirement: Search index stays fresh on a2kay writes

The system SHALL keep the search index consistent with the vault for writes performed through a2kay's own verbs: each `entity.create`, `entity.update`, `entity.delete`, and `entity.move` SHALL incrementally update the search index for the file(s) it touched, so an agent's own edits are immediately searchable without a full reindex. (Out-of-band edits remain a reconcile/reindex concern.)

#### Scenario: A created entity is immediately searchable

- **WHEN** `entity.create` writes a new entity with distinctive content
- **THEN** a subsequent `search` for that content returns the new entity without a manual reindex

#### Scenario: A deleted entity stops appearing in search

- **WHEN** `entity.delete` removes an entity
- **THEN** a subsequent `search` for its former content no longer returns it

#### Scenario: A moved entity is searchable at its new path

- **WHEN** `entity.move` relocates an entity
- **THEN** a subsequent `search` returns it at its new path and not the old one
