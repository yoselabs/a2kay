# Tasks — Type identifier convention

Behavior-preserving mechanical refactor. Guard: `make check` green (no carve-outs) + graph reindex node/edge counts identical to pre-change. No delta specs; baseline specs have zero `entity_type`.

## 1. Python identifier `entity_type` → `type_`

- [ ] 1.1 Data classes / models: `EntityURI.entity_type`→`type_` (+ `build(entity_type,…)`→`build(type_,…)`, regex capture-group name, `str(EntityURI)` unchanged), `Node.entity_type`→`type_`, `EntitySummary`, `EntityRef.entity_type`, and every classifier field in `routers/responses.py`. Confirm the emitted URI STRING and all wire/JSON keys stay `type` (values/aliases unchanged).
- [ ] 1.2 Verb params: `entity_type: Annotated[str, Field(alias="type")]` → `type_: Annotated[str, Field(alias="type")]` in `routers/entity.py` and any other aliased verb. Wire key stays `type`; internal callers switch to `type_=`.
- [ ] 1.3 `services/*` (graph_indexer, validation, ontology_store, entity_reader, jobs/ctx) and `routers/*` (+ helpers): rename every `entity_type` param/field/local to `type_`. `services/jobs/ctx.py` transport remap `type`→`entity_type` becomes `type`→`type_`.
- [ ] 1.4 `core/links.py`, `core/file_pattern.py`, `core/schema.py` (`_schema(entity_type)`, `_uri(entity_type,…)`, `child_type`/`parent_type` are NOT `entity_type` — leave; only the bare entity classifier local named `entity_type` → `type_`).
- [ ] 1.5 Update ALL tests/fixtures: `entity_type=`→`type_=`, `.entity_type`→`.type_`, `EntityURI(entity_type=…)`→`EntityURI(type_=…)`.
- [ ] 1.6 Grep-verify: no `entity_type` identifier remains in `src` or `tests` (only the DB migration guard string literal `"entity_type"`, see task 2).

## 2. DuckDB `node` column `entity_type` → `type`

- [ ] 2.1 `graph_store.py`: rename the `node` column in `_SCHEMA_SQL` (`entity_type TEXT`→`type TEXT`) and every SQL read/write (INSERT/SELECT/ON CONFLICT/UPDATE). DuckDB accepts unquoted `type` (verified) — no quoting needed, but confirm each statement parses.
- [ ] 2.2 Migration: bump `SCHEMA_VERSION` 4→5. Add a guarded `if "entity_type" in cols and "type" not in cols: ALTER TABLE node RENAME COLUMN entity_type TO type`. Retarget the historical `kind` guard so a pre-okf DB lands on `type` directly (`if "kind" in cols and "type" not in cols: … RENAME COLUMN kind TO type`). Node table has no secondary index → no index drop/recreate.
- [ ] 2.3 Delete `_QUERY_WHERE_COLUMN = {"type": "entity_type"}` (now identity); simplify the `query` verb's where-column resolution so wire `type` maps to column `type` directly (keep the whitelist of allowed filter fields intact).
- [ ] 2.4 Failing-then-green migration test: a `node` table built with the old `entity_type` column migrates in place to `type`; reindex node/edge counts identical to pre-rename.

## 3. Glossary

- [ ] 3.1 `docs/glossary.md`: in the **Type** and **EntityType** entries, replace the "`entity_type` (Python identifier)" framing with `type_` (trailing-underscore convention, as `list_`); update the "naming conventions" table row and the one-line law so the classifier reads `type` (`type_` in code) — remove any wording that treats `entity_type` as a distinct spelling worth preserving.

## 4. Verify

- [ ] 4.1 `make check` green, no carve-outs (`type_` is not a builtin — no `flake8-builtins` allowance).
- [ ] 4.2 Reindex a fixture vault; node/edge counts identical to pre-change. Confirm the MCP tool schema for `create` still exposes the param as `type` (alias intact) and frontmatter still persists `type:`.
- [ ] 4.3 No test-file leaks; tests use `tmp_path`.
- [ ] 4.4 Grep-confirm: the only surviving `entity_type` string in `src` is the migration-guard column literal; `edge_type` untouched.
