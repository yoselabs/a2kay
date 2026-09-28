## ADDED Requirements

### Requirement: A blocked write is refused with its findings

When validation of a write returns `block` severity, the write SHALL be refused with
`validation_failed`, whose `details.findings` lists every blocking finding as
`{check, field, reason}` (`field` null when the finding is not about one field). When every
blocking finding is a `link_target` finding, the write SHALL instead be refused with
`link_target_kind`, whose `details` name the `field`, the `ref` written, the kind it
resolved to (`actual_kind`) and the kinds the field accepts (`accepted_kinds`). Nothing is
written in either case.

#### Scenario: Two blocking findings come back together

- **GIVEN** `person` overrides `required_field` and `type_coerce` to block
- **WHEN** a person is created with no `title` and `birthday: "banana"`
- **THEN** the call fails with `validation_failed`
- **AND** `details.findings` holds a `required_field` finding for `title` and a `type_coerce` finding for `birthday`

## MODIFIED Requirements

### Requirement: Child creation is permitted by parent composition

The system SHALL, when creating a child entity under a parent, verify that the parent's composition permits the child: the child type MUST appear in the parent's composition, and for a card-1 child the parent MUST NOT already contain one. A child type not present in the parent's composition MUST be rejected with code `child_type_not_permitted`, `details` naming the `parent_type`, the `child_type` and the `permitted` child types; a second card-1 child MUST be rejected with code `cardinality_exceeded`, `details.scope == "per_parent"` and `details.parent_type`. Severity follows the existing per-type override model.

#### Scenario: Child type not in parent composition rejected

- **GIVEN** `project` composition permits `adr`, `timeline`, `artifact`, `scoping_doc`
- **WHEN** `entity.create` attempts to create a child type not in that set under a project
- **THEN** the call fails with code `child_type_not_permitted` and `details.permitted` listing the four types

#### Scenario: Second card-1 child rejected

- **GIVEN** a project that already contains its required card-1 `timeline`
- **WHEN** a second `timeline` is created under the same project
- **THEN** the call fails with code `cardinality_exceeded` and `details.scope == "per_parent"`

### Requirement: A link points at a kind its field accepts

A link field value whose target is an entity of a kind the field does not accept SHALL produce a
`link_target` finding, which SHALL block a write with code `link_target_kind`. The target is the
link's `type/id` anchor when it has one; a name with no match among the accepted kinds and exactly
one match outside them SHALL be judged by that match. A value that resolves to nothing SHALL NOT
produce one: a forward reference is allowed. A name with several matches among the accepted kinds
is `ambiguous_ref` (id-links), not `link_target`.

#### Scenario: A link to the wrong kind is refused

- **GIVEN** `person.employer: list[link[company]]` and an existing call `intro-call`
- **WHEN** a person is written with `employer: ["intro-call"]`
- **THEN** the write is refused with code `link_target_kind`, `details.field == "employer"`, `details.actual_kind == "call"` and `details.accepted_kinds == ["company"]`

#### Scenario: An anchor at the wrong kind is refused

- **GIVEN** `person.employer: list[link[company]]` and an existing person `person/12`
- **WHEN** a person is written with `employer: ["person/12"]`
- **THEN** the write is refused with code `link_target_kind` and `details.ref == "person/12"`

#### Scenario: A link to a missing entity is allowed

- **WHEN** a person is written with `employer: ["Fabrikam"]` and no such entity exists
- **THEN** no `link_target` finding is produced
