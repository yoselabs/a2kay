# attachment-pipeline Specification

## ADDED Requirements

### Requirement: Document conversion is provided by a standalone package

Document→markdown conversion SHALL be provided by the standalone `convert-md` package (its engine
adapters, fidelity grader, and fallback-chain dispatcher), and that package SHALL NOT import any
`a2kay` module. a2kay SHALL depend on `convert-md` for the conversion mechanism and SHALL retain
only the stub-presentation policy (`render_stub_body`, which prepends a fidelity callout for the
ADR-0021 stub format). Observable conversion behavior and the stub contract are unchanged.

#### Scenario: the conversion package has no a2kay dependency

- **WHEN** the `convert-md` package source is scanned for imports
- **THEN** it imports no `a2kay` module

#### Scenario: a2kay renders the stub via its own policy

- **WHEN** a conversion returns a non-`high` fidelity result
- **THEN** a2kay's `render_stub_body` prepends the fidelity callout to the converted markdown

#### Scenario: conversion behavior is unchanged

- **WHEN** a supported document is converted through a2kay
- **THEN** it produces the same markdown + fidelity result as before the extraction
