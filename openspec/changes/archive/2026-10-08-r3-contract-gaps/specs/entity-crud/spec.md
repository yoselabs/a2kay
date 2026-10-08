## ADDED Requirements

### Requirement: A title is one line

`create` and `update` SHALL refuse a `title` holding a line break, `invalid_argument` naming `title`.

#### Scenario: A two-line title
- **WHEN** a capture is created titled "first\nsecond"
- **THEN** the create is refused and nothing is written

### Requirement: A same-title create warns

A create SHALL succeed and carry a `same_title:` warning naming the other entities of the same kind
whose title is the same, ignoring case.

#### Scenario: A second capture titled "Same"
- **GIVEN** a capture titled "Same"
- **WHEN** another capture titled "Same" is created
- **THEN** it is created with a `same_title:` warning naming the first

### Requirement: A capture is stamped on arrival

A create of a kind that declares `arrived_at` SHALL set it to the create time when the caller gives none.

#### Scenario: A capture created with no arrival time
- **WHEN** a capture is created without `arrived_at`
- **THEN** a read shows `arrived_at`
