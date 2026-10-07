## MODIFIED Requirements

### Requirement: Every kind inherits the base kind's fields

The system SHALL ship a core `base` definition whose fields every registered kind inherits. It
SHALL declare the fields the engine reads on every entity — `title` (string), `aliases`
(`list[string]`) and `legal_name` (string) — `extra` of type `object`, in which any key may be
stored, and three link fields, each `list[link[any]]` and optional: `about` (what the entity is
about or serves), `related` (see also, no direction claimed) and `derived_from` (where it came
from: made from, or said in). A kind MAY declare a field of the same name to override an
inherited one. Inherited fields SHALL NOT be written into a kind's file. `base` is not a kind: no
entity has type `base`, and it does not appear in `intro`. Nothing inside `extra` becomes an
edge. An inherited link field SHALL be an edge whose `edge_type` is the field name, exactly as a
declared one.

#### Scenario: A kind has extra without declaring it

- **GIVEN** a kind `project` whose definition does not mention `extra`
- **WHEN** a project is written with `extra: {k_source: "Projects/114-Planet Express/README.md"}`
- **THEN** it validates without an `undeclared_field` finding

#### Scenario: A base link field is an edge on a kind that does not declare it

- **GIVEN** a kind `person` whose definition does not mention `related`
- **WHEN** a person is written with `related: ["[[project/7]]"]`
- **THEN** `project/7`'s backlinks list the person with `edge_type` `related`

### Requirement: A kind may require a field when another field has a value

A kind MAY declare conditions: when one or more fields hold given values, it requires fields (`require`), at least one of several fields (`require_one_of`), a body section (`require_section`), or forbids values (`disallow`). A field counts only when it has content. A violation SHALL be refused with reason `required_field`, `missing_section`, or `invalid_status` / `invalid_value`, naming the condition that fired. `ontology.describe` SHALL list a kind's conditions.

#### Scenario: Refuted needs counter-evidence
- **GIVEN** `claim` declares "when status is refuted, counter_evidence is required"
- **WHEN** a claim is set to `status: refuted` without `counter_evidence`
- **THEN** the write is refused with reason `required_field`
