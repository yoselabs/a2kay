# Tasks — Lean ontology

Tests-first. Whole-codebase `make check` green, no carve-outs. Stays in `kind` terms (the `kind`→`type` rename is a separate follow-up).

## 1. Revert field aliases (undo a2kay-frontmatter-field-aliases)

- [x] 1.1 Delete the 6 alias test files: `tests/core/test_field_aliases.py`, `tests/services/test_ontology_store_aliases.py`, `tests/services/test_graph_indexer_aliases.py`, `tests/routers/test_entity_list_aliases.py`, `tests/services/test_validation_required_aliases.py`, `tests/bootstrap/test_ontology_aliases.py`.
- [x] 1.2 `core/schema.py`: remove `FieldSpec.aliases` and the `field_value`, `field_present`, `label_field` functions (and the now-unused `Any` import if it becomes unused).
- [x] 1.3 `core/meta_schema.py`: remove the `aliases` field property.
- [x] 1.4 `services/ontology_store.py`: remove `aliases` round-trip in `_field_to_yaml`/`_field_from_yaml`.
- [x] 1.5 `services/graph_indexer.py`: revert title extraction to `title = doc.frontmatter.get("title")`; drop the `field_value`/`label_field` import.
- [x] 1.6 `routers/entity.py`: revert `list_` summary title to `doc.frontmatter.get("title")`; drop the `field_value`/`label_field` import.
- [x] 1.7 `services/validation.py`: revert `_check_required_fields` to `f.required and f.name not in frontmatter`; drop the `field_present` import.
- [x] 1.8 `bootstrap/ontology/*.yml`: remove every `aliases: [name]` line (all 10 kinds).

## 2. One label field — title everywhere

- [x] 2.1 Failing test: an indexed/listed `person` (and `profile`) authored with `title:` gets that title; `bootstrap/ontology/person.yml` and `profile.yml` declare a `title` field, not `display_name`.
- [x] 2.2 `bootstrap/ontology/person.yml`, `profile.yml`: rename the `display_name` field to `title`.
- [x] 2.3 `bootstrap/templates/person.md`, `profile.md`: rename `display_name:` frontmatter key to `title:`.
- [x] 2.4 Update any test/fixture that constructs a `person`/`profile` with `display_name` to use `title`.

## 3. Despeculate (S3/S4/S5/S6)

- [x] 3.1 `core/schema.py`: remove `KindSchema.ignore_as_extraction_target` (S3); remove `FieldSpec.widget_hint`, `FieldSpec.description`, `KindSchema.display_priority` (S4). Keep `FieldSpec.enum`.
- [x] 3.2 `services/ontology_store.py`: remove round-trip for the S3/S4 fields. `core/meta_schema.py`: remove any `widget_hint` property.
- [x] 3.3 `routers/responses.py` + `routers/ontology.py`: drop `widget_hint`/`description`/`display_priority` from `KindDescription`/`describe`; add `when_to_use` to the describe output.
- [x] 3.4 Failing test then removal: `routers/entity.py` — remove the `convert` verb, its `allowed_conversions` check, the container→leaf childless-downgrade guard, and `ConvertResult` usage; remove `allowed_conversions` from `KindSchema` + its round-trip. Assert (in the mcp-surface test) `convert` exists on no surface. Verify `infer_shape`/`effective_shape`/shape-consistency check remain intact.
- [x] 3.5 Delete convert tests (kind-change). (The binary `conversion.convert()` and `upload` are untouched — B2's concern.)
- [x] 3.6 `core/schema.py`: remove the explicit `on_create_emit` override handling only if it is dead; keep the composition-derived auto-emit behavior unchanged (S6). If `on_create_emit` is still consumed by derivation glue, leave that path; only drop the unused explicit-declaration branch. — LEFT INTACT: the explicit branch is NOT dead (still round-trips + exercised by `test_explicit_on_create_emit_does_not_double_emit` and `test_ontology_router.py`); derived auto-emit unchanged.

## 4. Required when_to_use trigger + intro menu

- [x] 4.1 Failing tests: (a) a kind registered without `when_to_use` fails the meta-schema; (b) `when_to_use` round-trips through ontology YAML; (c) `intro` output pairs each shipped kind with its trigger and carries no per-kind field schema.
- [x] 4.2 `core/schema.py`: add `when_to_use: str = ""` to `KindSchema`. `core/meta_schema.py`: require `when_to_use` (non-empty string) on every kind. `services/ontology_store.py`: round-trip it.
- [x] 4.3 `bootstrap/ontology/*.yml`: author a one-line `when_to_use` on all 10 kinds.
- [x] 4.4 `routers/meta.py` (intro): add the kind menu (name + `when_to_use`), no field schemas. (Also dropped the now-redundant `file_pattern` from the L0 intro `KindLine` — `where_to_look` covers locations — to keep the L0 manifest under its size ceiling.)

## 5. MCP-surface invariant

- [x] 5.1 Update the surface test(s): drop `convert`/`exists` from the operator-verbs assertion; assert `convert` (and `exists`, `next_id`) exist on no surface. The eleven MCP tools are unchanged.

## 6. Verify

- [x] 6.1 `make check` green, no carve-outs, no new lint/type errors.
- [x] 6.2 Confirm the ontology round-trips (dump→load) are stable after field add/removes.
- [x] 6.3 No test-file leaks; tests use `tmp_path` only.
