## ADDED Requirements

### Requirement: A derived store with drifted indexes is rebuilt from the vault

When the graph or search store raises DuckDB's index-drift failure, a2kay SHALL NOT try to repair the file. On start, a drift hit while indexing SHALL set the graph file aside (`<file>.corrupt-<stamp>`, its WAL too) and index the whole vault into a fresh one. While serving, a drift SHALL mark the store for rebuild and fail the call with `DerivedStoreDamagedError` (reason `index_drift`); the next start SHALL set a marked store aside before opening it.

#### Scenario: Drift on start heals
- **GIVEN** a graph store whose indexing raises the index-drift failure
- **WHEN** a2kay starts
- **THEN** the old file is kept as `graph.duckdb.corrupt-<stamp>` and every entity is readable from the rebuilt store

#### Scenario: Drift while serving asks for a restart
- **WHEN** an index update raises the index-drift failure
- **THEN** the call fails with reason `index_drift`, and the next start rebuilds that store
