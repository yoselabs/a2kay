## MODIFIED Requirements

### Requirement: Writes are serialized at the single shared store handle

a2kay SHALL serialize all writes through the one set of store handles the owner opened, shared
by the spoke and the public listener (a single write-lock / write-task), so a job-write and an
agent-write cannot interleave and corrupt the store. Each write SHALL be a short, per-file
transaction, and a long-running job SHALL NOT hold the write path across its whole span. The
write serialization SHALL apply to every writer (spoke jobs and public agents alike).

#### Scenario: Concurrent writers do not corrupt the store

- **WHEN** a spoke job-write and a public agent-write target the store at the same
  time
- **THEN** the writes are applied one at a time through the serialized write path
  and the store remains consistent

#### Scenario: A long job releases the writer between units

- **GIVEN** a job that writes many files under one lease
- **WHEN** it persists results
- **THEN** each file is written in its own short transaction and the writer is
  released between files, so public callers are not starved
