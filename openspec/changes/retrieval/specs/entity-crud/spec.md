## ADDED Requirements

### Requirement: Metadata reads never open a document

A read whose every answer is already held by a derived index SHALL be served from that
index, and SHALL NOT open an entity's file. The module that serves such reads SHALL hold
no vault root, so that reading a file from it is not possible rather than merely
discouraged.

Listing a type's entities SHALL be such a read: its uri, type, id, title and path are all
index columns.

#### Scenario: Listing a type reads no file

- **GIVEN** a vault with entities of a registered type
- **WHEN** `entity.list` is called for it
- **THEN** the page is served from the index and no entity file is opened

#### Scenario: An unregistered type is still an error

- **GIVEN** a type name that is not registered
- **WHEN** `entity.list` is called for it
- **THEN** it is refused as an unknown type, rather than answered with an empty page

### Requirement: The listing verb and the graph query agree

`entity.list` and `graph.query` SHALL return the same rows for the same type, including
the same id for every entity. Where an entity's frontmatter id and its path-derived id
disagree, both verbs SHALL report the path-derived one, per ADR 0032.

#### Scenario: Both verbs report the same rows

- **GIVEN** several entities of one type
- **WHEN** both verbs are asked for that type
- **THEN** they return the same set of uri/type/id/title/path rows

#### Scenario: A padded folder reports the folder's id

- **GIVEN** an entity in a folder named `085` whose frontmatter declares `id: 85`
- **WHEN** either verb lists that type
- **THEN** both report the canonical id `85`, derived from the path

### Requirement: Listing pages in path order and its cursor resumes

`entity.list` SHALL order by vault-relative path and SHALL key its cursor on that path,
so a cursor issued before the listing moved onto the index still resumes in the right
place. Pagination SHALL be keyset, never offset.

#### Scenario: A cursor resumes without repeating or dropping

- **GIVEN** more entities of a type than one page holds
- **WHEN** the first page's cursor is used to fetch the next
- **THEN** the second page shares no entity with the first, and the two together are in path order
