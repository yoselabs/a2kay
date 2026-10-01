## Why

A kind was two files: its schema (`.a2kay/ontology/<kind>.yml`) and a template
(`.a2kay/templates/<kind>.md`). The template repeated what the server writes (`type`, `id`,
`created`), wrote `title: "{{ title }}"` — which rendered a blank title that passed
validation — and otherwise held writing advice (a decision's Y-statement outline, a
project's section headings) and starting values (`status: Proposed`). Owner decision
2026-10-01: the kind's schema is the one definition; templates go.

## What Changes

- **BREAKING (ontology format): no templates.** `EntityType.template`, the `templates/`
  directories of packs and vaults, template loading, and the `has_template`/`template`
  wire fields are removed. A `template` key in a kind file is a meta-schema finding
  (`template:replaced`) and is ignored.
- **New kind key `guidance`**: optional writing advice, returned by `ontology.describe`,
  never written into an entity. The advice the shipped templates carried moves there
  (decision, project, research, person, company, profile, dropped_file, register_item).
- **Starting values become field defaults**: `status` on decision (`Proposed`), project
  (`scoping`), research (`open`), register_item (`open`), dropped_file (`unlinked`).
- **A new entity holds what the caller wrote plus the server-owned keys.** No body
  skeleton; a companion (a project's timeline) is created with an empty body.
- **Companions**: every child kind a composition requires exactly once is emitted, not
  only those that shipped a template.
- `timeline`'s body becomes `optional`: a fresh timeline is empty until something is logged.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ontology-engine`: register and describe without templates; `guidance`; companions.
- `entity-crud`: create writes no template body; companion stamps.
- `bootstrap-ontology`: shipped kinds without templates; no timeline seed.
- `ontology-packs`, `vault-layout`: no `templates/` directory.
- `ingestion-constitution`, `validation-service`: wording that named templates.

## Impact

- Code: `core/schema.py`, `core/meta_schema.py`, `core/layout.py`, `services/ontology_store.py`,
  `services/files/compose.py`, `services/files/store.py`, `services/entity_store_memory.py`,
  `bootstrap/install.py`, `routers/ontology.py`, `wire/models.py`, the packs.
- kay-vault: delete `.a2kay/templates/`, drop `template:` from its kind copies, add the new
  `guidance` and `default`s; doctor exits 0.
- Existing entities are untouched.
