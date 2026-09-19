## ADDED Requirements

### Requirement: The kernel describes a recorded conversation

The kernel pack SHALL ship a top-level `call` kind for one recorded conversation, so a
recording can be retained as a fact independently of any project it touches.

`call` SHALL be a leaf whose `file_pattern` is `Calls/{yyyy}/{mm}/{slug}.md`, the slug being
the recording's UTC start instant. Identity is therefore the instant, so re-importing the
same recording resolves to the same entity rather than minting a second one.

`call` SHALL declare `body: expected` — the transcript is the type's content, and an empty
body means a stub.

`call` SHALL declare `supports_statements`, so a claim made during a call carries
`attributed_to` and can be cited as `evidence` by an entity that reads it.

A `call` SHALL refer to projects, people and companies through plain reference fields,
never through `allowed_relations`. A declared relation is composition — it would assert
that the referenced entity is a *child* of the call — whereas a call refers to a subject
it does not contain.

#### Scenario: A call with no project is still a whole entity

- **GIVEN** a `call` whose frontmatter names no project
- **WHEN** it is created and validated
- **THEN** it is valid, and its path is derived from its own date rather than a parent's

#### Scenario: The transcript is the content

- **GIVEN** a `call` created with an empty body
- **WHEN** it is validated
- **THEN** a `body_policy` finding reports the missing transcript

#### Scenario: A referenced project is not a child

- **GIVEN** the kernel `call` schema
- **WHEN** its composition is read
- **THEN** it is empty — no type is a child of a call

### Requirement: Date-derived placeholders read a date prefix

The `{yyyy}` and `{mm}` placeholders SHALL be derived from a `YYYY-MM-DD` **prefix** of the
entity's slug or id, where the prefix is followed by a separator or the end of the string,
rather than from an id that is exactly `YYYY-MM-DD`.

This lets a dated identity carrying more than the date — a recording's UTC start instant —
thread into a dated folder, while every id that is exactly a date continues to resolve
identically.

#### Scenario: An instant-identified entity threads into its month

- **GIVEN** a type whose pattern declares `{yyyy}/{mm}` and an id of `2026-08-20_16-30-33Z`
- **WHEN** its path is resolved
- **THEN** `yyyy` is `2026` and `mm` is `08`

#### Scenario: A date-only id is unchanged

- **GIVEN** a `journal` whose id is `2026-08-20`
- **WHEN** its path is resolved
- **THEN** it resolves exactly as it did before this change

#### Scenario: A near-miss does not derive

- **GIVEN** an id of `2026-08-201`
- **WHEN** its path is resolved
- **THEN** no `yyyy`/`mm` is derived from it
