## MODIFIED Requirements

### Requirement: Audit log persists as DuckDB sidecar per instance

The system SHALL maintain an append-only audit log in a SQLite file (WAL mode) at `$A2KIT_CONFIG_HOME/a2kay/<instance>/audit.sqlite`. One database per a2kay instance; never shared across instances. The database is not derived — it has no rebuild operation; its loss is logging loss, not data loss. A corrupt audit file is never set aside or rebuilt: the error is reported. Timestamps are stored in UTC and read back as UTC-aware datetimes, and a time filter compares them in time order.

#### Scenario: Two instances have separate audit logs

- **GIVEN** `kay-demo` and `kay-alt` instances both run
- **WHEN** Robin writes an entity to `kay-demo`
- **THEN** the entry appears in `kay-demo`'s audit.sqlite only, not `kay-alt`'s

#### Scenario: A time window filters in time order

- **GIVEN** entries at 09:00, 10:00 and 11:00 UTC
- **WHEN** the log is queried with `since` 09:30 and `until` 10:30 UTC
- **THEN** only the 10:00 entry is returned, with a UTC-aware `ts`

## ADDED Requirements

### Requirement: An existing DuckDB log is migrated once and kept

When an audit log or run history store opens and the previous store's DuckDB file (`audit.duckdb`, `runs.duckdb`) exists beside it, the system SHALL copy every row into the SQLite file in one transaction, SHALL check that the number of rows copied equals the number in the DuckDB file before committing, and SHALL then rename the DuckDB file (and its `.wal`) to `<name>.duckdb.migrated`. It SHALL NOT delete the DuckDB file. When the SQLite file already holds rows, equal counts SHALL be taken as a copy that finished before the rename (the rename is completed); unequal counts SHALL fail the open with an error naming both files and SHALL change neither. A DuckDB file that cannot be read SHALL fail the open with an error naming it. This migration SHALL be the only code that reads DuckDB.

#### Scenario: Rows move and the old file stays
- **GIVEN** an `audit.duckdb` holding three fictional entries and no `audit.sqlite`
- **WHEN** the audit store opens
- **THEN** `audit.sqlite` returns the three entries with the same verbs, principals, args, results and instants
- **AND** `audit.duckdb.migrated` exists and `audit.duckdb` does not

#### Scenario: A copy interrupted before the rename completes
- **GIVEN** an `audit.sqlite` already holding the same number of rows as `audit.duckdb`
- **WHEN** the audit store opens
- **THEN** no row is copied twice and `audit.duckdb` is renamed to `audit.duckdb.migrated`

#### Scenario: Diverged files refuse
- **GIVEN** an `audit.sqlite` holding a different number of rows than `audit.duckdb`
- **WHEN** the audit store opens
- **THEN** it fails with an error naming both files and neither file changes

#### Scenario: Only the migration imports DuckDB
- **WHEN** the import contracts are checked
- **THEN** no module but the legacy migration imports `duckdb`
