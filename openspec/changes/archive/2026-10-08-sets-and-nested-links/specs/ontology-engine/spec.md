## ADDED Requirements

### Requirement: A link inside an object is a link

A link field declared among an `object` field's sub-fields (`person.relationship.influences`) SHALL
be read, resolved, checked and anchored exactly like a top-level link field: a bracketed link to no
entity, or to a kind the field does not take, refuses the write; a name that binds is stored
anchored; a read shows it as `{ref, title}`. It SHALL NOT be an edge: an object's sub-field may be
withheld from a read (field sensitivity), and an edge would show it in the target's backlinks.

#### Scenario: A link to nothing inside an object is refused

- **WHEN** a person is updated with `add={"relationship": {"influences": ["[[person/nobody]]"]}}`
- **THEN** the update fails with `link_not_found` and nothing is written

#### Scenario: A name inside an object binds and reads as a link

- **GIVEN** a person "Robin Vale"
- **WHEN** another person is updated with `add={"relationship": {"influences": ["Robin Vale"]}}`
- **THEN** the file holds `[[person/robin-vale|Robin Vale]]` and a read shows `{ref: "person/robin-vale", title: "Robin Vale"}`

#### Scenario: A link inside an object is no backlink

- **WHEN** the same update is written
- **THEN** `person/robin-vale` has no backlink named `influences`
