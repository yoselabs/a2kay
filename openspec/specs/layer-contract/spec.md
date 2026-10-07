# layer-contract Specification

## Purpose
Keeps a2kay's own modules in a stated order, so that where a piece of code belongs
is a question with an answer rather than a matter of taste. Two rules carry it: the
import direction between layers (`app` > `routers` > `services` > `wire` > `core`),
and a named allowlist for the few modules permitted to read and write markdown
directly. Both are checked by import-linter on every `make check`, and every
exception is written down beside its reason rather than tolerated silently.

## Requirements

### Requirement: The layer stack is declared and enforced

The system SHALL declare its internal layers as an ordered, enforced contract:
`a2kay.app` above `a2kay.routers` above `a2kay.services` above `a2kay.wire` above
`a2kay.core`. A module SHALL import only from its own layer or below.

Every exception SHALL be named individually, with the reason written beside it. A layer
crossing that is deliberate is a decision and SHALL read as one; a layer crossing that is
accidental SHALL fail the gate.

#### Scenario: The contract runs as part of the gate

- **GIVEN** the repository at any commit
- **WHEN** the architecture lint runs
- **THEN** the layers contract is evaluated, and it is kept

#### Scenario: A new upward import fails

- **GIVEN** a module in `a2kay.services`
- **WHEN** it is edited to import from `a2kay.routers` without a named exception
- **THEN** the architecture lint reports a broken contract

### Requirement: Wire models sit below the layer that serves them

Response and summary models SHALL live in `a2kay.wire`, not in a verb module. A model
returned by a verb SHALL be importable by anything that has to name the shape a verb
returns, without importing the verb.

A verb module SHALL NOT be the declaration site of a model another layer needs.

#### Scenario: A service names what a verb returns

- **GIVEN** the job runtime, which must declare the types the entity verbs return
- **WHEN** it imports those models
- **THEN** it imports them from `a2kay.wire` and imports no router module to do so

### Requirement: Config-home resolution is substrate

Resolving a2kay's config base directory SHALL live in `a2kay.core`. The vault layout SHALL resolve
its config root without importing any service. Nothing SHALL read or move a config tree from a
former location (`$A2KIT_CONFIG_HOME`, `~/.config/a2kit`).

#### Scenario: The vault layout resolves its derived tree

- **GIVEN** a vault layout being constructed with no explicit config root
- **WHEN** it resolves the default
- **THEN** it reads the config home from `a2kay.core`, and imports no service module

#### Scenario: A former config tree is left alone

- **GIVEN** `~/.config/a2kit/a2kay/default/` exists and the a2kay config home does not hold that instance
- **WHEN** the vault layout resolves
- **THEN** nothing under `~/.config/a2kit` is moved or read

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

### Requirement: Documentation states what the code does about git

Module documentation SHALL NOT state that a2kay runs no git commands. Under `serve` the server
commits every vault write, commits out-of-band edits in batches, and pushes to the remote;
documentation SHALL say so, and SHALL name the setting that decides whether it pushes
(`history.remote`, environment `A2KAY_HISTORY_REMOTE`).

#### Scenario: A reader asks whether a2kay touches git

- **GIVEN** the vault layout module's documentation
- **WHEN** it describes the git-ready files it writes
- **THEN** it states that the server commits every write and pushes when `history.remote` is
  `auto`, and names the environment variable that turns pushing off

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

### Requirement: Operator work runs in services

An operator verb's work — reading or writing vault files, running git, computing a result
from the vault — SHALL be callable as a service without its router. The router SHALL only
translate arguments and results, publish change events, and audit. A service SHALL return
the wire model when its result has the same fields, rather than a copy of it.

#### Scenario: The baseline is seeded without the admin router

- **GIVEN** a vault with one file whose frontmatter does not parse
- **WHEN** `ValidationService.seed_baseline` runs over it
- **THEN** the baseline file maps that file to `frontmatter_parse`

#### Scenario: Link names are re-synced without the admin router

- **GIVEN** a note linking `[[project/199|Old Name]]` to a project titled "Acme Rollout"
- **WHEN** `link_names.resync_link_names` runs
- **THEN** the note reads `[[project/199|Acme Rollout]]` and the note is reported changed

#### Scenario: Sync answers in the wire model

- **GIVEN** a vault repository with one unpushed commit
- **WHEN** the history service's status runs (the operator answer that replaced `sync.synchronize`)
- **THEN** it returns the wire history status model with one unpushed commit, without the admin router

### Requirement: The domain entity layer names no file

The import contracts SHALL forbid the domain entity (`core.entity`), the entity store
interface, the in-memory entity store, the routers, the job SDK and the bundled jobs from
importing the markdown document value (`core.document`), markdown file I/O
(`core.frontmatter_io`) or the file-pattern engine (`core.file_pattern`). Those belong to
the file storage, which parses a file into an entity and renders an entity into a file.

Modules outside this set that still import them — the file storage itself, the feedback
store and the validation gate over files that are not entities, and the core modules that
compute versions and read kind layouts — are outside this contract; narrowing them further
belongs to a later change.

#### Scenario: A router reaching for the document fails the gate

- **GIVEN** a router module
- **WHEN** it imports `a2kay.core.document`
- **THEN** `lint-imports` reports the contract broken

#### Scenario: The memory store holds no document

- **GIVEN** the in-memory entity store
- **WHEN** it imports `a2kay.core.document` or `a2kay.core.frontmatter_io`
- **THEN** `lint-imports` reports the contract broken

#### Scenario: The contract names only modules that exist

- **WHEN** the contract names a module that does not exist
- **THEN** the layer-contract tests fail naming it
