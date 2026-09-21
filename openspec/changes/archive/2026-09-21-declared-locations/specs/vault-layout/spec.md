## ADDED Requirements

### Requirement: An entity's location is declared once, in its type

No module SHALL spell the filesystem location of an entity. Where a type's entities live
is declared by that type's `file_pattern`, and code that needs the location SHALL resolve
it from the ontology.

Where a vault's pack does not register the type at all — an identity kernel on a vault
with no `profile` kind is the real case — a single declared fallback SHALL provide the
answer. That fallback SHALL exist in exactly one module.

#### Scenario: Moving a type in the ontology moves the code with it

- **GIVEN** a registered `profile` type whose `file_pattern` places its kernel at one path
- **WHEN** the type's `file_pattern` is changed
- **THEN** every reader of the kernel resolves the new location, with no code change

#### Scenario: A vault without the type still finds its kernel

- **GIVEN** a vault built from a pack that registers no `profile` type
- **WHEN** the kernel's location is resolved
- **THEN** the single declared fallback answers, and the kernel is readable

### Requirement: Derived, config and archived files are one statement each

The system SHALL state in one place which files are derived (machine-written siblings),
which are a2kay's own config tree, and which are retained-but-excluded. The three SHALL be
separately answerable, because they mean different things: a derived file is a2kay's own
output, an archived file is the user's, deliberately parked.

A derived file SHALL be excluded from every derived index, SHALL produce no change event
— so a regenerating job cannot fire itself on its own output — and SHALL NOT be
synchronized.

The archived exclusion SHALL key on the first path segment only, so a directory named
`archive` deeper in the tree is ordinary content.

#### Scenario: A derived file produces no event

- **GIVEN** a job that writes an entity's derived overlay
- **WHEN** the overlay is written
- **THEN** no change event is published, and the job's own trigger does not fire again

#### Scenario: A nested archive folder is ordinary content

- **GIVEN** an entity at a path containing a lower-case `archive` directory below the top level
- **WHEN** the vault is indexed
- **THEN** that entity is indexed normally

#### Scenario: Every walker agrees on what is indexable

- **GIVEN** the graph index, the reconciler and the filesystem watcher
- **WHEN** each decides whether a path is vault content
- **THEN** all three consult the same statement of the rules
