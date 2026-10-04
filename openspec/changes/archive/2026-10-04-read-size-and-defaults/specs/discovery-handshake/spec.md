## MODIFIED Requirements

### Requirement: intro degrades gracefully when sources are missing or stubs

`intro` SHALL NOT fail when optional sources are absent or are unregenerated
stubs. When `Profile/me.distilled.md` or a `context` overlay does not exist or is
a placeholder stub, `intro` SHALL fall back to the hand-authored kernel
(`Profile/me.md`, `.a2kay/prompt.md`) or omit the affected sub-content. A vault
with no profile, no skills, and no custom prompt SHALL still produce a valid
manifest (ontology + stats + the prompt stub).

#### Scenario: missing profile does not error

- **WHEN** `Profile/me.md` does not exist
- **THEN** `intro` returns a valid manifest whose `user` section has status `missing` (or `fallback`) and a `fix`
- **AND** no exception is raised

#### Scenario: stub distilled overlay falls back to kernel

- **WHEN** `Profile/me.distilled.md` is absent or a placeholder stub
- **AND** `Profile/me.md` exists
- **THEN** the `user` section is sourced from the kernel `me.md`

#### Scenario: empty vault still introduces itself

- **WHEN** the vault has only the bootstrap ontology and the prompt stub
- **THEN** `intro` returns a manifest with populated `ontology`, `stats`, and
  `copilot` sections

## ADDED Requirements

### Requirement: intro says who the owner is, or why it cannot

The `user` section SHALL carry `status`, one of:

- `ok`: the profile kernel exists; the section carries its `ref` (`profile/me`), `name` (its
  title), `aliases`, and its body (the regenerated overlay's when that is real), as `text`;
- `fallback`: no kernel, and exactly one person tagged `self`; the section carries that
  person's `ref` and title only, never its other fields or body;
- `missing`: neither.

When the status is not `ok`, the section SHALL carry `fix`, naming the
`entity_create(type="profile", id="me", ...)` call and saying to ask the owner first. Absent
values SHALL be left out of the section, not sent as null.

#### Scenario: the profile kernel answers

- **GIVEN** a profile `me` titled "Robin Vale" with alias "Robin" and a body
- **WHEN** the `user` section is built
- **THEN** its status is `ok`, `ref` is `profile/me`, `name` is "Robin Vale", `aliases` is `["Robin"]`, and it has no `fix`

#### Scenario: a self-tagged person is shown by ref and title only

- **GIVEN** no profile and person `17` "Sable Northwind" tagged `self`, whose body holds a private note
- **WHEN** the `user` section is built
- **THEN** its status is `fallback`, `person` is `{ref: person/17, title: Sable Northwind}`, it has no `text` or `aliases`, and the private note appears nowhere in it
- **AND** its `fix` names `entity_create`

#### Scenario: no owner says so

- **GIVEN** no profile and no person tagged `self`
- **WHEN** the `user` section is built
- **THEN** its status is `missing` and its `fix` names `entity_create(type="profile", id="me"`

### Requirement: intro's recent entities follow the server's updated stamp

`memory.recent` SHALL list file-backed entities newest first by the graph's `updated` stamp,
missing stamps last, ties by uri, each row carrying its `updated`. It SHALL NOT use file
modification times. Derived inline nodes SHALL be neither listed nor counted in
`recent_total`.

#### Scenario: recent ignores file mtime

- **GIVEN** projects `1`, `2` and `3` stamped `updated` 2026-03-01, 2026-09-01 and 2026-06-01
- **WHEN** `memory.recent` is built
- **THEN** it lists `2`, `3`, `1`, and the first row's `updated` is `2026-09-01T00:00:00Z`

#### Scenario: inline items are not recent entities

- **GIVEN** a person with an inline `employment` item
- **WHEN** `memory.recent` is built
- **THEN** no row is the employment item and `recent_total` excludes it

### Requirement: The intro menu carries each kind's count

Each `ontology` row SHALL carry `count`, the kind's number of entities, from the same
enumeration as the menu. An inline kind SHALL NOT be a row; it SHALL be counted under its
owner as `items` (`{field, kind, count}`), left out when there are none. Every registered
file kind SHALL keep its row, and the result SHALL name the kinds with no entity in `empty`.

#### Scenario: menu rows carry counts and zero kinds are listed as empty

- **GIVEN** one project, one company, and one person with one `employment` item
- **WHEN** the menu is built
- **THEN** `project` and `person` have `count` 1, `employment` is not a row, `person.items` is `[{field: employment, kind: employment, count: 1}]`
- **AND** `profile` is in `empty`
