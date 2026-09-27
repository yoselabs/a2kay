## MODIFIED Requirements

### Requirement: Numeric ids are padding-insensitive; non-numeric ids are exact

The system SHALL treat an all-digit id as a padding-insensitive integer: an id and a link anchor are canonicalized to the unpadded integer form (`085` and `85` are the **same** identity), so both `[[85]]` and `[[085]]`, and both `[[project/85]]` and `[[project/085]]`, resolve to the one node. A non-numeric id (a slug such as `morgan`, or a letter-prefixed id such as `P095`) is matched **exactly** — it is a distinct identity, not equated to any bare number. This canonicalization applies uniformly to node identity, anchor resolution, bare-id resolution, and the id-mismatch check.

An entity address SHALL canonicalize its id when it is constructed, and SHALL refuse a type or id outside the `kay://` grammar at construction. No code path SHALL be able to hold an address whose numeric id is padded.

#### Scenario: Zero-padded link resolves to unpadded node

- **GIVEN** exactly one node whose canonical id is `85` (folder `Projects/085-x`)
- **WHEN** a body contains `[[085]]` (or `[[project/085]]`)
- **THEN** the link resolves to that node

#### Scenario: Slug id is matched exactly

- **GIVEN** a person node with id `morgan`
- **WHEN** a body contains `[[morgan]]`
- **THEN** it resolves to that node, and no numeric canonicalization is applied

#### Scenario: A padded id cannot be held as an address

- **GIVEN** a caller naming project `085`
- **WHEN** the address is constructed
- **THEN** it names `kay://entity/project/85`, and every verb given `085` answers as it does for `85`

#### Scenario: A malformed address is refused where it is built

- **GIVEN** a type `Project` or an id containing a slash
- **WHEN** an address is constructed from it
- **THEN** construction fails with a URI error, before any lookup runs
