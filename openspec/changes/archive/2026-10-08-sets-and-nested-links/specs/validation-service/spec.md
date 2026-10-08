## ADDED Requirements

### Requirement: A set holds each member once

Validation SHALL report `duplicate_member` (severity block) when a `set[...]` field, at any depth
(inside an object or an inline item too), holds two members that name the same thing: two links
naming the same entity in any spelling, two equal strings, or two inline items with the same `id`,
else the same key value. The finding SHALL name the field by its path and the repeated member. It
SHALL apply to a write (a `create` sending a duplicate is refused) and to `a2kay doctor`, which
lints files a hand edit wrote.

#### Scenario: A create with one link twice is refused

- **WHEN** a claim is created with `depends_on: ["claim/1", "[[claim/1]]"]`
- **THEN** the create fails with a `duplicate_member` finding naming `depends_on` and `claim/1`

#### Scenario: A hand-edited duplicate is reported

- **GIVEN** a person file whose `tags` holds `founder` twice
- **WHEN** `a2kay doctor` runs
- **THEN** it lists a `duplicate_member` finding for that person's `tags`

#### Scenario: Two inline items with one key are duplicates

- **WHEN** a note is created with two `statements` items whose `content` is the same
- **THEN** the create fails with a `duplicate_member` finding naming `statements`
