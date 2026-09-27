## ADDED Requirements

### Requirement: Admin writes to entities are entity writes

An admin verb that changes an entity file (`profile_set`, `resync_link_names`) SHALL write
through the entity store — the single-writer scope, validation and reindex — and SHALL
publish a change event for each entity it changed. It SHALL NOT write entity files
directly. Markdown that is no entity SHALL be left untouched by `resync_link_names` and
counted as `skipped_non_entity`.

#### Scenario: Setting the profile fires its triggers

- **GIVEN** a trusted job triggered on `profile.updated`
- **WHEN** `admin.profile_set` changes the kernel
- **THEN** a `profile.updated` change event is published and the graph reflects the new kernel
