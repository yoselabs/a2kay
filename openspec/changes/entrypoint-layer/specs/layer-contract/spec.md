## ADDED Requirements

### Requirement: Entrypoints are a layer of their own

The import contract SHALL declare an entrypoint layer above the composition root, holding
every module that starts a2kay or drives its verbs from outside: the server, the command
line, the job subprocess and its context, the MCP surface, the desktop supervisor and menu
bar, and the bundled job files. No module below it SHALL import one of them. The transport
primitives those entrypoints and the job spoke client share SHALL be a layer below
services, beside the wire models. The contract SHALL hold with no ignored imports.

#### Scenario: A service cannot reach an entrypoint

- **GIVEN** the import contracts
- **WHEN** a module under `a2kay.services` imports `a2kay.jobsdk`
- **THEN** the architecture check fails

#### Scenario: The contract names no exceptions

- **GIVEN** the stack contract in `pyproject.toml`
- **WHEN** it is read
- **THEN** it has no `ignore_imports`
