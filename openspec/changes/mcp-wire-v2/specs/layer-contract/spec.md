## MODIFIED Requirements

### Requirement: Markdown file I/O is reachable only from a declared allowlist

Outside `a2kay.core`, only `a2kay.services.files` SHALL import `a2kay.core.frontmatter_io`,
`a2kay.core.document` or `a2kay.core.file_pattern`. The architecture lint SHALL enforce this for
every package outside `core` (the app, routers, services, wire, bootstrap, CLI, MCP, owner,
serve and job SDK), with no allowlist entry outside `a2kay.services.files`. Inside `core`, the
existing "core model never imports core I/O or runtime" contract still governs.

The contract is the third wire-v2 contract test: a knowledge engine whose consumers see
entities keeps its knowledge of markdown files in one package, so a storage word cannot leak
back onto the wire through a module that happens to hold a document.

#### Scenario: The allowlist admits exactly today's importers

- **GIVEN** the contract as stated
- **WHEN** the architecture lint runs
- **THEN** the contract is kept, and its only allowed importers are modules under `a2kay.services.files`

#### Scenario: A new direct reader is refused

- **GIVEN** a router or service module outside `a2kay.services.files`
- **WHEN** it is edited to import `frontmatter_io`, `document` or `file_pattern`
- **THEN** the architecture lint reports a broken contract
