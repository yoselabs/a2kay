## ADDED Requirements

### Requirement: Core model and storage adapters are import contracts

The import contracts SHALL forbid the core model modules (addresses, kinds, field types,
the entity and document values, errors) from importing core file I/O, layout, or runtime
modules, and SHALL forbid the storage adapters (graph store, audit store) from importing
any other service except their own schema module. Every module a contract names SHALL
exist.

#### Scenario: The model reaching into file I/O fails the gate

- **GIVEN** `core/entity.py`
- **WHEN** it imports `a2kay.core.frontmatter_io`
- **THEN** `lint-imports` reports the contract broken

#### Scenario: A renamed module does not leave a contract holding vacuously

- **WHEN** a contract names a module that does not exist
- **THEN** the layer-contract tests fail naming it
