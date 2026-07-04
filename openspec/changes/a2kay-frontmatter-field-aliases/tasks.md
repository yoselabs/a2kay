# Tasks — Frontmatter field aliases

Tests-first throughout. Whole-codebase `make check` MUST be green with no carve-outs.

## 1. Core: FieldSpec.aliases + resolver primitives

- [x] 1.1 Write failing tests in `tests/core/test_field_aliases.py`: `field_value` (canonical wins, first-present-alias, both-absent→None, declared-order for multi-alias), `field_present` (canonical OR alias key existence, incl. `title: null` counts present, both-absent→False), `label_field` (title-declared→title, display_name-only→display_name, neither→None).
- [x] 1.2 Add `aliases: tuple[str, ...] = ()` to `FieldSpec` in `core/schema.py` (mirror `enum`: frozen, tuple-typed).
- [x] 1.3 Add pure functions `field_value(frontmatter, fieldspec)`, `field_present(frontmatter, fieldspec)`, `label_field(schema)` to `core/schema.py`; export as needed. Tests from 1.1 pass.

## 2. Ontology YAML round-trip

- [x] 2.1 Write failing tests in `tests/services/test_ontology_store_aliases.py`: a kind with `aliases: [name]` on a field dumps the key and reloads it as a tuple; a field with no aliases omits the key from the dumped YAML.
- [x] 2.2 `_field_to_yaml` emits `aliases` (as a list) only when non-empty; `_field_from_yaml` coerces a loaded `aliases` list to a tuple (same pattern as `enum`). Tests pass.

## 3. Read-side routing sites

- [x] 3.1 Write failing tests: graph indexer titles an entity from its aliased label (`tests/services/test_graph_indexer_aliases.py`) — `name:`→title for a title-kind and for a `display_name`-kind, canonical `title:` still wins.
- [x] 3.2 Route `graph_indexer.py` title extraction through `label_field` + `field_value` (fallback to `fm.get("title")` when the kind declares no label field).
- [x] 3.3 Write failing test: `entity.py` `list_` summary titles from the aliased label (`tests/routers/test_entity_list_aliases.py`).
- [x] 3.4 Route `entity.py` `list_` summary title through the same `label_field` + `field_value` resolution.
- [x] 3.5 Write failing tests: `_check_required_fields` does not flag an alias-present required field, still flags when absent under all keys, and is unchanged for canonical-only kinds (`tests/services/test_validation_required_aliases.py`).
- [x] 3.6 Change `_check_required_fields` presence test to `field_present(frontmatter, f)`.

## 4. Bootstrap ontology declarations

- [x] 4.1 Write a failing test in `tests/bootstrap/test_ontology_aliases.py`: after install, the eight title-kinds carry `aliases: [name]` on `title` and `person`/`profile` carry it on `display_name`; an entity authored with `name:` indexes with a non-null title and raises no `missing:` required-field finding for its label.
- [x] 4.2 Add `aliases: [name]` to the `title` field in `note.yml`, `artifact.yml`, `raw_signal.yml`, `timeline.yml`, `scoping_doc.yml`, `adr.yml`, `research.yml`, `project.yml`.
- [x] 4.3 Add `aliases: [name]` to the `display_name` field in `person.yml`, `profile.yml`.

## 5. Verify

- [x] 5.1 `make check` green, no carve-outs, no new lint/type errors.
- [x] 5.2 Confirm no write-path change: `create` still writes the canonical `title:`/`display_name:` (a create test asserts the on-disk key is canonical, not `name`).
- [x] 5.3 Confirm no test-file leaks into the repo (tests use `tmp_path` only).
