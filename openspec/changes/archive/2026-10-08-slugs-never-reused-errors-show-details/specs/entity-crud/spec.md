## ADDED Requirements

### Requirement: A deleted slug id is not given out again

A delete of an entity of a slug-named kind SHALL record its id in `.a2kay/retired-ids.json`, committed
with the delete. A create that mints a slug from the title SHALL skip every recorded one, appending
`-2`, `-3`… A create with an explicit `id` that a deleted entity held SHALL fail `id_exists`.

#### Scenario: A namesake gets another id
- **GIVEN** signal `vendor-blog-post` was deleted
- **WHEN** a signal titled "Vendor blog post" is created with no id
- **THEN** its ref is `signal/vendor-blog-post-2`

#### Scenario: The old id is refused
- **WHEN** a signal is created with `id="vendor-blog-post"`
- **THEN** it fails `id_exists`
