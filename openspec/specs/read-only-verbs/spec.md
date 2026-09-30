# read-only-verbs Specification

## Purpose
A verb marked read or list can be called on any surface without changing the vault: the call is read-only from the moment it starts, and the write scope refuses it before any file changes. Derived caches outside the vault (indexes, conversion cache, tokens) are not covered.

## Requirements

### Requirement: A read verb changes nothing in the vault

A verb marked read (or list) SHALL NOT change any file under the vault root, on any surface
(MCP, HTTP API, CLI). If a read verb's call enters the write scope — directly or through a
verb it calls in-process — the system SHALL raise an error of kind `bug` before any file is
written, and SHALL NOT commit. A write verb that calls a read verb in-process SHALL keep
writing as the outer call. Derived state outside the vault (indexes, caches, tokens) is not
covered.

#### Scenario: Every read verb leaves the vault as it was

- **GIVEN** an initialized vault with project "Acme Rollout" and person "Robin Vale"
- **WHEN** every read and list verb is called with valid arguments
- **THEN** no file under the vault root is created, changed or removed, and no commit is made

#### Scenario: A read verb that tries to write is stopped

- **GIVEN** a read verb whose body enters the write scope
- **WHEN** it is called (every surface calls the same wrapped verb)
- **THEN** the call fails with a `bug`-kind error naming the verb, and no file is written

#### Scenario: A write verb may call a read verb

- **WHEN** `update` of person "Robin Vale" reads the entity through a read path and writes it
- **THEN** the update is written and committed
